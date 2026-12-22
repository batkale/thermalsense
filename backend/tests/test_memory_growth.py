"""
What the process still holds after the work is done.

On 22 Dec 2026 the live app held 2.4 GB of anonymous memory, 17 days after a
restart at 0.3, with caches that come to about 0.75 when full.  Two things no
counter looked at are pinned here: XGBoost's copy of a retired model's output on
every thread that had used it, and one request that decoded a month of forecast
outcomes at once.  The tests that weigh or trace them fail on the code that ran
that day.  The third, freed memory the C allocator keeps, is a setting (MALLOC_*
in the Dockerfile) and shows only on Linux, in memory_mb.heap.
"""

import gc
import json
import re
import sys
import threading
import time
import tracemalloc
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import xgboost as xgb

import main
import models.thermal_model as tm
from config import GRID_RADIUS, GRID_RES
from data import forecast_ledger as ledger
from data import meteo_client as mc
from data import ogn_client as oc
from models import score_history
from models.xgb_thread import in_own_thread
from pipeline.feature_engineering import FEATURE_COUNT

N = round(2 * GRID_RADIUS / GRID_RES) + 1          # 201
NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# XGBoost keeps its last result per (thread, model) until the thread ends
# ---------------------------------------------------------------------------

# The booster calls that leave something in the calling thread's store: every
# use of GetThreadLocal() in XGBoost 3.2's src/c_api/c_api.cc.
_LEAVES_A_COPY = ("XGBoosterPredict", "XGBoosterSaveModelToBuffer", "XGBoosterSerializeToBuffer",
                  "XGBoosterSaveJsonConfig", "XGBoosterGetAttr", "XGBoosterGetStrFeatureInfo",
                  "XGBoosterEvalOneIter", "XGBoosterFeatureScore", "XGBoosterSlice")


@pytest.fixture
def booster_calls(monkeypatch):
    """Which thread makes each of those calls, whoever makes it."""
    calls, lib = [], xgb.core._LIB

    class Recorder:
        def __getattr__(self, name):
            fn = getattr(lib, name)
            if not name.startswith(_LEAVES_A_COPY):
                return fn

            def recorded(*args):
                calls.append((name, threading.current_thread()))
                return fn(*args)
            return recorded

    monkeypatch.setattr(xgb.core, "_LIB", Recorder())
    return calls


def _wait_for_threads_to_end(threads) -> None:
    deadline = time.monotonic() + 3
    for t in set(threads) - {threading.current_thread()}:
        t.join(timeout=max(0.0, deadline - time.monotonic()))


def _outlived(calls) -> set:
    """The recorded calls whose thread is still there once the work is over."""
    _wait_for_threads_to_end(t for _, t in calls)
    return {(name, t.name) for name, t in calls if t.is_alive()}


def _gateable_buffer(m):
    """Enough mixed-label (day, cell) groups that a fit is scored and promoted."""
    rng = np.random.default_rng(0)
    n = 4000
    X = rng.random((n, FEATURE_COUNT))
    group = np.arange(n) // 20
    X[:, 0], X[:, 1] = 45.0 + (group % 20) * 0.5, 8.0 + (group // 20) * 0.5
    a = 2 * np.pi * (100 + group % 50) / 365
    X[:, 17], X[:, 18] = np.sin(a), np.cos(a)
    X[:, 21] = 800.0
    X[:, 5], X[:, 6], X[:, 19] = 20.0, 0.3, 3000.0
    y = (X[:, 3] + 0.5 * rng.random(n) > 0.75).astype(int)
    m._buffer_X, m._buffer_y = list(X), y.tolist()


async def test_no_xgboost_call_runs_on_a_thread_that_stays(monkeypatch, booster_calls):
    """
    The whole life of a model: refitted and scored against the one in service,
    served, recorded in the ledger, read for the status page, copied for the
    daily score history and scored there the next day.

    The event loop's thread and asyncio's pool threads last as long as the app.
    Any of these calls made there keeps its result for good, once per model.
    """
    m = tm.ThermalModel()
    _gateable_buffer(m)

    async def one_glider():
        return [{"id": "G1", "lat": 46.8, "lon": 11.2, "alt": 2000.0, "vario": 2.5,
                 "circling": True, "ac_type": 1, "is_tow": False, "under_tow": False,
                 "speed_kmh": 90}]

    async def no_sample(*a, **k):
        return None                    # what training gets when a forecast fails

    async def weather(lat, lon, forecast_h=0, strict=False):
        return {"temp_2m": 24.0, "humidity": 0.4, "wind_speed": 6.0, "wind_dir": 270.0,
                "cape": 400.0, "cin": 5.0, "solar_ghi": 650.0, "temp_850": 12.0,
                "temp_500": -14.0, "lapse_rate": 7.5, "cape_base": 2200,
                "pbl_height": 1800.0, "soil_temp": 26.0}

    async def elevation(lat, lon, *a, **k):
        return np.full((N, N), 500.0)

    monkeypatch.setattr(oc, "fetch_ogn_gliders", one_glider)
    monkeypatch.setattr(mc, "fetch_meteo_features", no_sample)
    monkeypatch.setattr(main, "fetch_ogn_gliders", one_glider)
    monkeypatch.setattr(main, "fetch_meteo_features", weather)
    monkeypatch.setattr(main, "fetch_elevation_grid", elevation)
    monkeypatch.setattr(main, "model", m)
    monkeypatch.setattr(main, "LEDGER_FIXED_SITES", [("Inonu", 39.81, 30.14)])
    monkeypatch.setattr(main, "LEDGER_HORIZONS_MIN", [15])
    monkeypatch.setattr(tm, "_MC_SAMPLES", 2)
    monkeypatch.setattr(tm, "_MIN_BENCH_GROUPS", 5)

    for _ in range(2):                       # the second fit meets a serving model
        m._buffer_changed = True
        await m.retrain()
    assert m.last_fit["outcome"] in ("accepted", "rejected") and m.last_fit["delta"]
    await main.compute_prediction(39.81, 30.14, None, 0)
    await main._ledger_issue_job()
    status = await main.training_status()
    assert status["model"]["benchmark_score"] is not None

    # The daily score history: the copy taken the night before a day, beside a
    # buffer that does not hold it yet, then that day scored by it.  29 May is
    # day-of-year 149, the last of the 50 the buffer's groups cycle through.
    day = date(2026, 5, 29)
    full = (m._buffer_X, m._buffer_y)
    keys = score_history._doy_keys(m._buffer_X)
    m._buffer_X = [r for r, k in zip(full[0], keys) if k != score_history.doy_key(day)]
    m._buffer_y = [v for v, k in zip(full[1], keys) if k != score_history.doy_key(day)]

    def at(moment):
        class Fixed(datetime):
            @classmethod
            def now(cls, tz=None):
                return moment
        monkeypatch.setattr(main, "datetime", Fixed)

    at(datetime(2026, 5, 28, 23, 55, tzinfo=timezone.utc))
    await main._score_snapshot_job()
    m._buffer_X, m._buffer_y = full
    at(datetime(2026, 5, 30, 3, 0, tzinfo=timezone.utc))
    await main._score_history_job()
    # A record, or the job failed and only logged it: a scorer or baseline
    # renamed under it, as _terrain_multiplier was on 22 Dec 2026.
    assert [r["day"] for r in score_history.read_history(main.SCORE_HISTORY_PATH)] \
        == ["2026-05-29"]

    made = {name for name, _ in booster_calls}
    assert {"XGBoosterPredictFromDense", "XGBoosterSaveModelToBuffer",
            "XGBoosterGetAttr"} <= made, "the calls this test is about did not happen"
    assert _outlived(booster_calls) == set()


def _private_mb() -> float | None:
    """This process's own memory; None where neither Linux nor Windows says."""
    if sys.platform == "linux":
        with open("/proc/self/status") as f:
            return next(int(l.split()[1]) for l in f if l.startswith("RssAnon")) / 1024
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (k, ctypes.c_size_t) for k in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
                    "PrivateUsage")]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        get = ctypes.windll.kernel32.K32GetProcessMemoryInfo
        get.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        get(wintypes.HANDLE(-1), ctypes.byref(c), c.cb)
        return c.PrivateUsage / 2**20
    return None


async def test_retired_models_give_their_memory_back():
    """
    The same thing weighed rather than traced: 25 models each asked for a
    million values, then dropped.  Left on a pool thread that is 100 MB.
    """
    if _private_mb() is None:
        pytest.skip("no way to read this process's memory here")
    X = np.random.default_rng(0).random((1_000_000, 1), dtype=np.float32)
    y = (X[:200, 0] > 0.5).astype(int)
    models = [xgb.XGBClassifier(n_estimators=1, max_depth=1, n_jobs=1).fit(X[:200], y)
              for _ in range(25)]
    await in_own_thread(models[0].predict_proba, X)          # first-use costs
    gc.collect()
    before = _private_mb()
    for clf in models:
        await in_own_thread(clf.predict_proba, X)
    del clf, models
    gc.collect()
    _wait_for_threads_to_end(t for t in threading.enumerate() if t.name.startswith("xgb"))
    assert _private_mb() - before < 40


def test_the_allocator_settings_carry_the_names_glibc_reads():
    """A misspelt one is ignored without a word: two end in an underscore, one does not."""
    # From this file, not from main.__file__: that one goes through "tests/.." when
    # the whole suite runs, and the test then skipped itself without a word.
    dockerfile = Path(__file__).resolve().parents[2] / "Dockerfile"
    if not dockerfile.exists():
        pytest.skip("no Dockerfile beside this copy of the backend")
    env = [l for l in dockerfile.read_text(encoding="utf-8").splitlines() if not l.startswith("#")]
    assert dict(re.findall(r"(MALLOC_\w+)=(\d+)", "\n".join(env))) == {
        "MALLOC_ARENA_MAX": "2", "MALLOC_MMAP_THRESHOLD_": "131072",
        "MALLOC_TRIM_THRESHOLD_": "131072"}


# ---------------------------------------------------------------------------
# One working copy per prediction, and the same numbers as fifty
# ---------------------------------------------------------------------------

def test_reusing_the_work_array_changes_no_pass(monkeypatch):
    """Every pass starts from the real features; no noise carries over."""
    features = np.random.default_rng(1).random((50, FEATURE_COUNT)) + 1.0
    untouched = features.copy()
    seen = []

    def scorer(X):
        seen.append(X.copy())
        return np.column_stack([1 - X[:, 9], X[:, 9]])

    m = tm.ThermalModel()
    m.model = SimpleNamespace(predict_proba=scorer)
    real_rng = np.random.default_rng
    monkeypatch.setattr(tm.np.random, "default_rng", lambda *a: real_rng(7))
    m.predict(features)

    rng = real_rng(7)
    assert len(seen) == tm._MC_SAMPLES
    for got in seen:
        want = untouched.copy()                 # what a fresh copy per pass gave
        for col, kind, scale in tm._MC_NOISE:
            noise = rng.standard_normal() * scale
            want[:, col] = want[:, col] * (1.0 + noise) if kind == "rel" else want[:, col] + noise
        assert np.array_equal(got, want)
    assert np.array_equal(features, untouched)


# ---------------------------------------------------------------------------
# The ledger summary reads a month of outcomes without holding it
# ---------------------------------------------------------------------------

def _ledger_with(path, n, units_each=80, horizons=(15, 60)) -> int:
    """n scored forecasts; returns the size of their stored metrics in bytes."""
    rng = np.random.default_rng(0)
    con = ledger.connect(path)
    forecasts, outcomes = [], []
    for i in range(n):
        at = ledger._iso(NOW - timedelta(minutes=10 * (n - i)))
        label = (rng.random(units_each) < 0.3).astype(int)
        r = np.round(rng.random((units_each, 4)), 4)
        units = [[int(l), *map(float, row[:3]), -float(row[3]), 47.12345, 11.12345, 900, 0.5]
                 for l, row in zip(label, r)]
        metrics = {"n_pos": int(label.sum()), "n_neg": int(units_each - label.sum()),
                   "pos_hot": int(label.sum()) // 3, "units": units}
        status = ("supported", "contradicted", "unverifiable")[i % 3]
        forecasts.append({
            "id": i + 1, "issued_at": at, "target_at": at, "horizon_min": horizons[i % len(horizons)],
            "site": "s", "lat": 47, "lon": 11, "grid_lat": 47, "grid_lon": 11, "radius": .05,
            "grid_res": .0005, "rows": 201, "cols": 201, "alt_amsl": 1500, "alt_agl": 1000,
            "model_version": "v", "meteo_fallback": 0, "no_insolation": 0, "fusion_weight": 0,
            "peak": .5, "meteo": "{}", "thermals": "[]"})
        outcomes.append((i + 1, at, 1, status, None, json.dumps(metrics, separators=(",", ":"))))
    cols = list(forecasts[0])                  # by name: the table may gain columns
    con.executemany(f"INSERT INTO forecasts ({','.join(cols)}) "
                    f"VALUES ({','.join(':' + c for c in cols)})", forecasts)
    con.executemany("INSERT INTO outcomes (forecast_id, scored_at, rules_version, status, reason, "
                    "metrics) VALUES (?,?,?,?,?,?)", outcomes)
    con.commit()
    con.close()
    return sum(len(o[5]) for o in outcomes)


def test_the_ledger_summary_does_not_hold_what_it_reads(tmp_path):
    """
    /verification/summary is a public GET.  Decoding everything first took eight
    times the size of the stored metrics: over 1 GB for the 30 days to
    22 Dec 2026, in a container capped at 3.5.
    """
    path = tmp_path / "ledger.db"
    stored = _ledger_with(path, 900)
    assert stored > 3_000_000
    gc.collect()
    tracemalloc.start()
    try:
        s = ledger.horizon_summary(path, days=30, boot=2, now=NOW)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert [h["scored"] for h in s["horizons"]] == [450, 450]
    # About 1x here, where one page is half a horizon; 0.5x on 8,000 forecasts.
    assert peak < 2 * stored, f"peak {peak / 2**20:.1f} MB for {stored / 2**20:.1f} MB stored"


def test_the_ledger_summary_reads_past_its_page_size(tmp_path, monkeypatch):
    """Whatever the page size, every outcome is counted once — also when many
    forecasts share a target time and a page ends between them."""
    path = tmp_path / "ledger.db"
    _ledger_with(path, 60, units_each=6)
    con = ledger.connect(path)
    con.execute("DROP TRIGGER forecasts_no_update")
    con.execute("UPDATE forecasts SET target_at = ? WHERE id > 20", (ledger._iso(NOW),))
    con.commit()
    con.close()
    whole = ledger.horizon_summary(path, days=30, boot=50, now=NOW)
    assert [(h["issued"], h["scored"]) for h in whole["horizons"]] == [(30, 30), (30, 30)]
    for page in (1, 7, 30):
        monkeypatch.setattr(ledger, "_SUMMARY_PAGE", page)
        assert ledger.horizon_summary(path, days=30, boot=50, now=NOW) == whole


# ---------------------------------------------------------------------------
# The archived-weather cache: bounded in memory, complete on disk
# ---------------------------------------------------------------------------

def _hour(i):
    return mc._hist_key(47.0, 13.0, NOW + timedelta(hours=i))


def test_archived_weather_is_bounded_in_memory_and_none_is_lost(monkeypatch):
    monkeypatch.setattr(mc, "_HIST_KEEP", 20)
    for i in range(130):
        mc._hist_cache_put(_hour(i), {"cape": float(i)})
        # At most what is waiting for the next write is held on top of the limit.
        assert len(mc._hist_cache) <= 20 + mc._HIST_FLUSH_EVERY
    mc.flush_historical_cache(force=True)
    assert [mc._hist_cache_get(_hour(i))["cape"] for i in range(130)] == list(range(130))
    assert len(mc._hist_cache) == 20
    assert mc.cache_status()["archived_on_disk"] == 130

    # A restart indexes the file without loading it.
    mc._hist_cache.clear()
    mc._hist_loaded = False
    assert mc._hist_cached(_hour(3)) and mc._hist_cache == {}
    assert mc._hist_cache_get(_hour(3)) == {"cape": 3.0}
    assert len(mc._hist_cache) == 1


def test_a_record_waiting_to_be_written_is_never_dropped(monkeypatch):
    """Dropping one would lose it, and the write that expects it would fail."""
    monkeypatch.setattr(mc, "_HIST_KEEP", 2)
    for i in range(10):
        mc._hist_cache_put(_hour(i), {"cape": float(i)})
    assert not mc._hist_path().exists() and len(mc._hist_cache) == 10
    mc.flush_historical_cache(force=True)
    mc._hist_cache.clear()
    assert [mc._hist_cache_get(_hour(i))["cape"] for i in range(10)] == list(range(10))


def test_a_cached_hour_that_cannot_be_read_back_is_fetched_again():
    """The file replaced underneath the app: a miss, never another hour's weather."""
    for i in range(3):
        mc._hist_cache_put(_hour(i), {"cape": float(i)})
    mc.flush_historical_cache(force=True)
    mc._hist_cache.clear()
    lines = mc._hist_path().read_bytes().splitlines(keepends=True)
    mc._hist_path().write_bytes(lines[1] + lines[0])
    assert mc._hist_cache_get(_hour(0)) is None
    assert not mc._hist_cached(_hour(0))


# ---------------------------------------------------------------------------
# And a number that reports each of them
# ---------------------------------------------------------------------------

def test_heap_stats_tell_held_from_freed_but_kept():
    libc = SimpleNamespace(mallinfo2=lambda: main._Mallinfo2(
        uordblks=700 * 2**20, fordblks=1300 * 2**20, hblkhd=90 * 2**20))
    assert main._heap_stats(libc) == {"in_use": 700, "held_free": 1300, "mapped": 90}
    # Anywhere without glibc the figure is missing, not an error.
    assert main._heap_stats(SimpleNamespace()) is None


@pytest.mark.skipif(sys.platform != "linux", reason="glibc only")
def test_heap_stats_read_the_real_allocator():
    assert set(main._heap_stats()) == {"in_use", "held_free", "mapped"}


async def test_status_reports_what_the_feed_and_the_weather_caches_hold(monkeypatch):
    async def no_gliders():
        return []

    monkeypatch.setattr(main, "fetch_ogn_gliders", no_gliders)
    monkeypatch.setattr(oc, "_beacon_buffers", {"A": [{}] * 3, "B": [{}] * 4})
    mc._hist_cache_put(_hour(0), {"cape": 1.0})
    out = await main.training_status()
    assert out["feed"]["in_memory"]["trail_points"] == 7
    assert out["meteo_api"]["cached"]["archived_in_memory"] == 1
    assert out["meteo_api"]["total"] >= 0                  # the quota figures are still there
