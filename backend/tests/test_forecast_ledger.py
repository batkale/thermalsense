"""
The forecast ledger: forecasts are written before their time, cannot be edited
afterwards, and are scored by fixed rules against the gliders that were there.

Plus the two /predict fixes the ledger depends on: live thermals fade with the
horizon instead of being pasted onto every future map, and a map built on the
synthetic weather fallback says so.
"""

import asyncio
import json
import sqlite3
import sys
import time
import weakref
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest
import xgboost as xgb

import main
import models.thermal_model as tm
from config import GRID_RADIUS, GRID_RES
from data import forecast_ledger as ledger
from data import meteo_client as mc
from data.ogn_client import SOARING_AC_TYPES, is_thermal_evidence
from models.thermal_model import _label_for, _POSITIVE_MIN_VARIO, _NEGATIVE_MAX_VARIO

N = round(2 * GRID_RADIUS / GRID_RES) + 1          # 201
GLIDER = min(SOARING_AC_TYPES)
T_ISSUE = datetime(2026, 7, 1, 10, 0, tzinfo=timezone.utc)
TGT = T_ISSUE + timedelta(minutes=120)


# --- /predict fixes -----------------------------------------------------------

def test_live_fusion_weight_fades_and_stops():
    assert main.live_fusion_weight(0) == pytest.approx(1.0)
    w15, w30 = main.live_fusion_weight(0.25), main.live_fusion_weight(0.5)
    assert 1.0 > w15 > w30 > 0
    assert main.live_fusion_weight(1.0) == 0.0
    assert main.live_fusion_weight(6.0) == 0.0


def test_fusion_at_zero_weight_leaves_the_map_alone():
    heat = [0.2] * (N * N)
    glider = {"lat": 0.0, "lon": 0.0, "circling": True, "vario": 3.0,
              "ac_type": GLIDER, "under_tow": False}
    assert main._apply_ogn_fusion(heat, [glider], 0.0, 0.0, GRID_RADIUS, N, N,
                                  weight=0.0) == heat
    fused = main._apply_ogn_fusion(heat, [glider], 0.0, 0.0, GRID_RADIUS, N, N)
    assert max(fused) > 0.2


_REAL = {"temp_2m": 24.0, "humidity": 0.4, "wind_speed": 6.0, "wind_dir": 270.0,
         "cape": 400.0, "cin": 5.0, "solar_ghi": 650.0, "temp_850": 12.0,
         "temp_500": -14.0, "lapse_rate": 7.5, "cape_base": 2200,
         "pbl_height": 1800.0, "soil_temp": 26.0}


def _patch_predict(monkeypatch, meteo, gliders=()):
    async def fake_meteo(lat, lon, forecast_h):
        return dict(meteo)

    async def elev(lat, lon):
        return np.full((N, N), 500.0)

    async def live():
        return list(gliders)

    class _Model:
        is_loaded = False

        def predict(self, features, site=None):
            n = features.shape[0]
            return np.full(n, 0.3), np.full(n, 0.05)

        def calibrate(self, probs, std=None):
            return np.asarray(probs, float), std

    monkeypatch.setattr(main, "fetch_meteo_features", fake_meteo)
    monkeypatch.setattr(main, "fetch_elevation_grid", elev)
    monkeypatch.setattr(main, "fetch_ogn_gliders", live)
    monkeypatch.setattr(main, "model", _Model())


async def test_predict_flags_the_synthetic_weather(monkeypatch):
    _patch_predict(monkeypatch, mc._FALLBACK)
    assert (await main.predict(lat=39.8, lon=30.1))["meteo_fallback"] is True
    _patch_predict(monkeypatch, _REAL)
    assert (await main.predict(lat=39.8, lon=30.1))["meteo_fallback"] is False


async def test_live_thermals_reach_now_but_not_two_hours_out(monkeypatch):
    lat, lon = main.snap_grid_centre(39.8, 30.1)
    glider = {"id": "g1", "lat": lat, "lon": lon, "alt": 1500, "circling": True,
              "vario": 3.0, "ac_type": GLIDER, "under_tow": False}
    _patch_predict(monkeypatch, _REAL, [glider])
    now = await main.predict(lat=39.8, lon=30.1, forecast_h=0)
    later = await main.predict(lat=39.8, lon=30.1, forecast_h=2)
    assert max(now["heatmap"]) > 0.3
    assert max(later["heatmap"]) == pytest.approx(0.3)
    assert later["live_fusion_weight"] == 0.0


# --- ledger fixtures ----------------------------------------------------------

def _prediction(hot_corner=True, fallback=False, horizon_min=120):
    """A served map whose north-east quarter is hot and everything else cold."""
    heat = np.full((N, N), 0.1)
    if hot_corner:
        heat[N // 2:, N // 2:] = 0.8
    return {
        "issued_at": T_ISSUE,
        "target_at": T_ISSUE + timedelta(minutes=horizon_min),
        "forecast_h": horizon_min / 60,
        "grid_lat": 46.0, "grid_lon": 10.0, "radius": GRID_RADIUS,
        "rows": N, "cols": N,
        "terrain": np.full((N, N), 500.0), "terrain_mean": 500.0,
        "alt_amsl": 1500.0, "alt_source": "default",
        "meteo": mc._FALLBACK.copy() if fallback else dict(_REAL),
        "meteo_fallback": fallback,
        "heatmap": heat.ravel(), "model_heatmap": heat.ravel(),
        "heatmap_std": np.zeros(N * N),
        "fusion_weight": 0.0, "no_insolation": False, "correction": None,
    }


def _record(con, p, horizon_min=120, thermals=()):
    return ledger.record_forecast(con, "test", 46.0, 10.0, horizon_min, p,
                                  np.full(N * N, 0.5), "v1", list(thermals), GRID_RES)


def _beacon_db(path, rows):
    con = sqlite3.connect(path)
    con.execute("""CREATE TABLE beacons (ts TEXT, id TEXT, lat REAL, lon REAL, alt REAL,
                   vario REAL, circling INTEGER, is_tow INTEGER, ac_type INTEGER,
                   under_tow INTEGER)""")
    con.executemany("INSERT INTO beacons VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()


def _b(t, gid, lat, lon, vario, circling, alt=1500.0):
    return (t.isoformat(timespec="microseconds"), gid, lat, lon, alt, vario,
            int(circling), 0, GLIDER, 0)


def _early(t):
    """A beacon long before the window, so the hot DB is known to cover it."""
    return _b(t - timedelta(hours=3), "early", 0.0, 0.0, 0.0, False)


NE = (46.0 + 0.03, 10.0 + 0.03)    # inside the hot quarter
SW = (46.0 - 0.03, 10.0 - 0.03)    # cold


def _score_all(lpath, bpath, now):
    return ledger.score_due(lpath, bpath, SOARING_AC_TYPES, _label_for,
                            _POSITIVE_MIN_VARIO, _NEGATIVE_MAX_VARIO, now=now)


def _score(tmp_path, beacons, p=None, now=None):
    lpath, bpath = tmp_path / "ledger.db", tmp_path / "beacons.db"
    con = ledger.connect(lpath)
    fid = _record(con, p or _prediction())
    con.close()
    _beacon_db(bpath, beacons)
    res = _score_all(lpath, bpath, now or TGT + timedelta(minutes=30))
    return res, ledger.forecast_detail(lpath, fid)


# --- ledger behaviour ---------------------------------------------------------

def test_forecasts_cannot_be_edited_or_deleted(tmp_path):
    con = ledger.connect(tmp_path / "ledger.db")
    fid = _record(con, _prediction())
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        con.execute("UPDATE forecasts SET peak = 1.0 WHERE id = ?", (fid,))
    with pytest.raises(sqlite3.DatabaseError, match="immutable"):
        con.execute("DELETE FROM forecasts WHERE id = ?", (fid,))
    con.close()


def test_a_forecast_records_how_its_percentages_were_made(tmp_path):
    """The nightly fit needs both, and a fallback map was never corrected."""
    con = ledger.connect(tmp_path / "ledger.db")
    ids = [ledger.record_forecast(con, "t", 46.0, 10.0, 60, {**_prediction(), "correction": c},
                                  np.full(N * N, 0.5), "v1", [], GRID_RES, transform="map-1")
           for c in ((-1.2, 0.7), None)]
    got = con.execute("SELECT transform, cal_a, cal_b FROM forecasts WHERE id IN (?,?)", ids).fetchall()
    con.close()
    assert got == [("map-1", -1.2, 0.7), ("map-1", None, None)]


def test_a_ledger_from_before_those_columns_gains_them_and_keeps_its_rows(tmp_path):
    con = sqlite3.connect(tmp_path / "ledger.db")
    con.executescript(ledger._SCHEMA)                 # as an older image made it
    con.execute("INSERT INTO forecasts VALUES (7,'i','t',60,'s',0,0,0,0,0,0,0,0,0,0,'v',0,0,0,0.5,'{}','[]')")
    con.commit()
    con.close()
    for _ in range(2):                                # and opening it again changes nothing
        con = ledger.connect(tmp_path / "ledger.db")
        assert con.execute("SELECT id, peak, transform, cal_a FROM forecasts").fetchall() == [(7, 0.5, None, None)]
        con.close()


def test_climbs_in_the_hotspot_support_the_forecast(tmp_path):
    beacons = [_early(TGT)] + [
        _b(TGT + timedelta(seconds=s), "g1", NE[0], NE[1], 2.5, True) for s in range(0, 120, 4)
    ]
    _, d = _score(tmp_path, beacons)
    assert d["outcome"]["status"] == "supported"
    m = d["outcome"]["metrics"]
    # thirty reports from one glider in one cell are one unit, not thirty
    assert m["n_pos"] == 1 and m["pos_hot"] == 1


def test_climbs_outside_the_hotspot_contradict_it(tmp_path):
    _, d = _score(tmp_path, [_early(TGT), _b(TGT, "g1", SW[0], SW[1], 2.5, True)])
    assert d["outcome"]["status"] == "contradicted"
    assert d["outcome"]["reason"] == "climbs_outside_hotspots"


def test_sink_inside_the_hotspot_contradicts_it(tmp_path):
    beacons = [_early(TGT),
               _b(TGT, "g1", NE[0], NE[1], -1.5, False),
               _b(TGT, "g2", NE[0] + 0.01, NE[1] + 0.01, -1.2, False)]
    _, d = _score(tmp_path, beacons)
    assert d["outcome"]["status"] == "contradicted"
    assert d["outcome"]["reason"] == "sink_in_hotspots"


def test_nobody_flying_is_unverifiable_not_wrong(tmp_path):
    # the feed is alive, just not over this site
    _, d = _score(tmp_path, [_early(TGT), _b(TGT, "far", 10.0, 10.0, 2.5, True)])
    assert d["outcome"]["status"] == "unverifiable"


def test_beacons_outside_the_window_or_too_low_do_not_count(tmp_path):
    beacons = [_early(TGT),
               _b(TGT + timedelta(minutes=25), "late", NE[0], NE[1], 2.5, True),
               _b(TGT, "low", NE[0], NE[1], 2.5, True, alt=600.0)]   # 100 m AGL
    _, d = _score(tmp_path, beacons)
    assert d["outcome"]["status"] == "unverifiable"


def test_synthetic_weather_is_excluded(tmp_path):
    beacons = [_early(TGT), _b(TGT, "g1", NE[0], NE[1], 2.5, True)]
    _, d = _score(tmp_path, beacons, p=_prediction(fallback=True))
    assert (d["outcome"]["status"], d["outcome"]["reason"]) == ("excluded", "meteo_fallback")


def test_a_feed_outage_is_excluded(tmp_path):
    _, d = _score(tmp_path, [_early(TGT)])
    assert (d["outcome"]["status"], d["outcome"]["reason"]) == ("excluded", "feed_outage")


def test_a_window_the_hot_db_no_longer_holds_is_excluded(tmp_path):
    _, d = _score(tmp_path, [_b(TGT + timedelta(hours=5), "g1", NE[0], NE[1], 2.5, True)])
    assert d["outcome"]["reason"] == "no_observation_data"


def test_nothing_is_scored_before_its_window_closes(tmp_path):
    res, d = _score(tmp_path, [_early(TGT)], now=TGT + timedelta(minutes=5))
    assert res["scored"] == 0 and d["outcome"] is None


def test_summary_reports_hit_rate_against_chance(tmp_path):
    lpath, bpath = tmp_path / "ledger.db", tmp_path / "beacons.db"
    con = ledger.connect(lpath)
    for _ in range(3):
        _record(con, _prediction())
    con.close()
    _beacon_db(bpath, [_early(TGT),
                       _b(TGT, "g1", NE[0], NE[1], 2.5, True),
                       _b(TGT, "g2", SW[0], SW[1], -1.5, False)])
    _score_all(lpath, bpath, TGT + timedelta(minutes=30))
    s = ledger.horizon_summary(lpath, days=3650, boot=200, now=TGT)
    row = s["horizons"][0]
    assert row["horizon_min"] == 120 and row["issued"] == 3
    assert row["status"] == {"supported": 3}
    assert row["hit_rate"]["value"] == 1.0 and row["hit_rate"]["chance"] == ledger.HOTSPOT_FRAC
    assert row["within_served"]["value"] == 1.0
    # no thermals at issue time: persistence cannot separate anything
    assert row["within_persistence"]["value"] == 0.5


def test_until_bounds_the_summary_to_its_own_day(tmp_path):
    """The daily score history asks for one finished UTC day at a time, so
    `until` must not count targets after it — and a target at exactly
    midnight belongs to one day, not both.  `now` alone still only sets where
    the window starts."""
    from datetime import date
    from models import score_history as sh

    lpath = tmp_path / "ledger.db"
    con = ledger.connect(lpath)
    _record(con, _prediction())                                   # 1 Jul 12:00
    for target in (datetime(2026, 7, 2, 0, 0, tzinfo=timezone.utc),
                   datetime(2026, 7, 2, 12, 0, tzinfo=timezone.utc)):
        p = _prediction()
        p["issued_at"], p["target_at"] = target - timedelta(minutes=120), target
        _record(con, p)
    con.close()

    def issued(day):
        end = sh.ledger_window_end(day)
        s = ledger.horizon_summary(lpath, days=1, boot=50, now=end, until=end)
        return sum(h["issued"] for h in s["horizons"])

    assert issued(date(2026, 7, 1)) == 1
    assert issued(date(2026, 7, 2)) == 2
    # Without `until`, everything from the window start on, as before.
    assert sum(h["issued"] for h in ledger.horizon_summary(
        lpath, days=1, boot=50, now=sh.ledger_window_end(date(2026, 7, 1)))["horizons"]) == 3
    assert sum(h["issued"] for h in
               ledger.horizon_summary(lpath, days=3650, boot=50)["horizons"]) == 3


def test_examples_carry_their_denominator(tmp_path):
    _score(tmp_path, [_early(TGT), _b(TGT, "g1", NE[0], NE[1], 2.5, True)])
    ex = ledger.examples(tmp_path / "ledger.db", "supported")
    assert len(ex["items"]) == 1 and ex["issued"] == 1
    assert ex["scored_by_status"] == {"supported": 1}


def test_prune_keeps_the_grids_of_forecasts_that_came_true(tmp_path):
    lpath, bpath = tmp_path / "ledger.db", tmp_path / "beacons.db"
    con = ledger.connect(lpath)
    good = _record(con, _prediction())
    _record(con, _prediction(hot_corner=False))
    con.close()
    _beacon_db(bpath, [_early(TGT), _b(TGT, "g1", NE[0], NE[1], 2.5, True)])
    _score_all(lpath, bpath, TGT + timedelta(minutes=30))
    con = ledger.connect(lpath)
    assert ledger.prune_grids(con, keep_days=1, now=TGT + timedelta(days=5)) == 1
    left = {r[0] for r in con.execute("SELECT forecast_id FROM grids")}
    con.close()
    assert left == {good}


def test_dynamic_sites_follow_traffic_and_skip_fixed_cells():
    def g(i, lat, lon):
        return {"id": i, "lat": lat, "lon": lon, "circling": True, "vario": 2,
                "ac_type": GLIDER, "under_tow": False}
    gliders = ([g(f"a{i}", 46.05, 10.05) for i in range(5)]
               + [g(f"b{i}", 45.55, 9.55) for i in range(3)]
               + [g("lonely", 44.05, 8.05)]
               + [g(f"f{i}", 39.85, 30.15) for i in range(9)])
    sites = ledger.choose_sites(gliders, [("Inonu", 39.81, 30.14)], k=5,
                                min_aircraft=2, evidence=is_thermal_evidence)
    names = [s[0] for s in sites]
    assert names == ["Inonu", "dyn:46.05,10.05", "dyn:45.55,9.55"]


def test_pooling_keeps_the_shape_honest():
    a = np.arange(N * N, dtype=float).reshape(N, N)
    p = ledger.pool(a)
    assert p.shape == (51, 51)
    assert p[0, 0] == pytest.approx(a[:4, :4].mean())


async def test_issue_job_records_one_forecast_per_horizon(monkeypatch):
    _patch_predict(monkeypatch, _REAL)
    monkeypatch.setattr(main, "LEDGER_FIXED_SITES", [("Inonu", 39.81, 30.14)])
    monkeypatch.setattr(main, "LEDGER_HORIZONS_MIN", [15, 120])
    await main._ledger_issue_job()
    con = ledger.connect(main.LEDGER_DB_PATH)
    rows = con.execute("SELECT site, horizon_min, fusion_weight FROM forecasts "
                       "ORDER BY horizon_min").fetchall()
    con.close()
    assert [(r[0], r[1]) for r in rows] == [("Inonu", 15), ("Inonu", 120)]
    assert rows[0][2] > 0 and rows[1][2] == 0


# --- the version a forecast is filed under --------------------------------------
#
# It cannot be corrected afterwards, and until 22 Dec 2026 it could be an earlier
# model's: after two refits between runs, or one in the middle of a run.

def _refit(seed):
    """A small model like no other seed's, put into service the way a promotion does."""
    X = np.random.default_rng(seed).random((40, 3))
    clf = xgb.XGBClassifier(n_estimators=1, max_depth=2, n_jobs=1)
    return tm._for_serving(clf.fit(X, np.arange(40) % 2))


class _Fitted:
    """Stands in for a fitted model: says p everywhere, and serialises as p."""
    def __init__(self, p):
        self.p, self.hashed = p, 0

    def predict_proba(self, X):
        return np.tile([1 - self.p, self.p], (len(X), 1))

    def get_booster(self):
        def save_raw(fmt):
            self.hashed += 1
            return str(self.p).encode()
        return SimpleNamespace(save_raw=save_raw)


def _serving(clf):
    m = tm.ThermalModel()
    m.model = clf
    return m


def _version_of(clf):
    """What clf is filed under when nothing was hashed before it."""
    ledger._version_cache = None
    return ledger.model_version(_serving(clf))


def test_a_model_is_never_filed_under_an_earlier_ones_version():
    """
    Replaced twice between two ledger runs, the serving model sits at the address
    the last hashed one was freed from, and the version was remembered by address.
    """
    m, reused = _serving(_refit(0)), 0
    for run in range(10):
        ledger.model_version(m)
        address = id(m.model)
        for refit in (1, 2):
            m.model = _refit(2 * run + refit)
        reused += id(m.model) == address
        assert ledger.model_version(m) == _version_of(m.model)
    if not reused:
        pytest.skip("no address was reused here, so this showed nothing")


def test_a_version_is_hashed_once_and_does_not_keep_its_model_alive():
    m = _serving(_Fitted(0.3))
    assert ledger.model_version(m) == ledger.model_version(m)
    assert m.model.hashed == 1
    retired, m.model = weakref.ref(m.model), None
    assert retired() is None


def test_models_that_cannot_be_hashed_do_not_share_a_name():
    m, names = SimpleNamespace(), []
    for _ in range(5):
        m.model = type("NoBooster", (), {})()
        names.append(ledger.model_version(m))
    assert len(set(names)) == 5


async def test_a_refit_in_the_middle_of_a_run_does_not_misfile_the_rest_of_it(monkeypatch):
    """The version was read once, before the first map.  Here the model is
    replaced while the second of four is being drawn."""
    first, refit = _Fitted(0.05), _Fitted(0.95)
    low, high = _version_of(first), _version_of(refit)
    _patch_predict(monkeypatch, _REAL)
    m, drawn = _serving(first), 0
    draw = m.predict

    def promoted_meanwhile(*args):
        nonlocal drawn
        out = draw(*args)
        drawn += 1
        if drawn == 2:
            m.model = refit
        return out

    monkeypatch.setattr(m, "predict", promoted_meanwhile)
    monkeypatch.setattr(main, "model", m)
    monkeypatch.setattr(main, "LEDGER_FIXED_SITES", [("Inonu", 39.81, 30.14)])
    monkeypatch.setattr(main, "LEDGER_HORIZONS_MIN", [60, 120, 180, 360])
    await main._ledger_issue_job()

    con = ledger.connect(main.LEDGER_DB_PATH)
    rows = con.execute("SELECT horizon_min, peak, model_version FROM forecasts ORDER BY id").fetchall()
    con.close()
    # The map itself says which model drew it: the first one's is nearly empty.
    assert [(h, v) for h, _, v in rows] == [(h, high if peak > 0.3 else low) for h, peak, _ in rows]
    assert [v for _, _, v in rows] == [low, high, high, high]


# --- the summary: the same numbers for far less work ----------------------------

def _scored_ledger(path, outcomes):
    """A ledger holding (horizon, status, units), a unit being its label and what
    each ranker said there: served, model, terrain, persistence."""
    con = ledger.connect(path)
    for h, status, units in outcomes:
        fid = _record(con, _prediction(horizon_min=h), h)
        pos = sum(u[0] for u in units)
        metrics = {"n_pos": pos, "n_neg": len(units) - pos, "pos_hot": pos // 2, "units": units}
        con.execute("INSERT INTO outcomes (forecast_id, scored_at, rules_version, status, metrics) "
                    "VALUES (?,?,1,?,?)", (fid, ledger._iso(TGT), status, json.dumps(metrics)))
    con.commit()
    con.close()


def _units(rng, n, share, steps=None):
    """n units, `share` of them climbs.  steps: stored grids hold 256 levels, so ties."""
    label = rng.random(n) < share
    v = rng.random((n, 4)) * 0.8 + 0.2 * label[:, None]
    if steps:
        v = np.rint(v * steps) / steps
    return [[int(l), *map(float, row)] for l, row in zip(label, v)]


def _looped_concordance(pos, neg):
    """How pairs were counted until December 2026: average ranks, one tie at a time."""
    if pos.size == 0 or neg.size == 0:
        return 0.0, 0
    allv = np.concatenate([pos, neg])
    order = allv.argsort(kind="mergesort")
    ranks = np.empty_like(order, dtype=float)
    sv = allv[order]
    i = 0
    while i < len(sv):
        j = i
        while j + 1 < len(sv) and sv[j + 1] == sv[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1
        i = j + 1
    u = ranks[:pos.size].sum() - pos.size * (pos.size + 1) / 2.0
    return float(u), int(pos.size * neg.size)


def _restacked_interval(per_fc, boot, rng):
    """And the pooled interval: every resample's units stacked and ranked again."""
    def pooled(idx):
        sel = np.vstack([per_fc[k] for k in idx])
        return ledger._auc(sel[:, 0], sel[:, 1])
    return ledger._ci(pooled, len(per_fc), boot, rng)


def test_the_fast_summary_gives_every_digit_the_slow_one_gave(tmp_path, monkeypatch):
    rng = np.random.default_rng(0)
    path = tmp_path / "ledger.db"
    _scored_ledger(path, (
        # a normal horizon, some of its forecasts holding only climbs or only sink
        [(15, "supported", _units(rng, int(rng.integers(1, 30)), 0.3, 20)) for _ in range(40)]
        + [(15, "unverifiable", []), (15, "excluded", [])]
        + [(30, "contradicted", _units(rng, 25, 0.4)) for _ in range(20)]       # no ties
        + [(60, "supported", _units(rng, 25, 0.4, 255))]        # one forecast: no interval
        + [(120, "supported", _units(rng, 10, 1.1, 255)) for _ in range(5)]     # no sink at all
        + [(180, "excluded", [])]))
    monkeypatch.setattr(ledger, "round", lambda v, digits: v, raising=False)    # every digit

    def summary():
        return ledger.horizon_summary(path, days=30, boot=80, now=TGT, seed=3)

    fast = summary()
    monkeypatch.setattr(ledger, "_concordance", _looped_concordance)
    monkeypatch.setattr(ledger, "_pooled_auc_ci", _restacked_interval)
    assert fast == summary()

    by_h = {r["horizon_min"]: r for r in fast["horizons"]}
    assert by_h[15]["pooled_served"]["lo"] < by_h[15]["pooled_served"]["hi"]
    assert 0 < by_h[15]["within_served"]["forecasts"] < by_h[15]["forecasts_with_units"] == 40
    assert by_h[60]["pooled_served"]["value"] and by_h[60]["pooled_served"]["lo"] is None
    assert by_h[120]["pooled_served"] is None and by_h[120]["base_rate"] == 1
    assert by_h[180]["brier"] is None


def test_a_resample_does_not_walk_every_unit_in_python(tmp_path):
    """
    /verification/summary took minutes because the loop over ties ran for every
    unit of every resample.  Counted in lines run rather than in seconds, so a
    busy machine cannot fail it: 2 a unit now, 235 then.
    """
    rng, path = np.random.default_rng(0), tmp_path / "ledger.db"
    forecasts, each, ran = 40, 150, 0
    _scored_ledger(path, [(15, "supported", _units(rng, each, 0.3, 255)) for _ in range(forecasts)])

    def count(frame, event, arg):
        nonlocal ran
        if frame.f_globals is not vars(ledger):
            return None
        ran += event == "line"
        if ran > 10 * forecasts * each:
            raise AssertionError("ten lines of Python for every unit, and still going")
        return count

    before = sys.gettrace()
    sys.settrace(count)
    try:
        s = ledger.horizon_summary(path, days=30, boot=100, now=TGT)
    finally:
        sys.settrace(before)
    assert s["horizons"][0]["pooled_served"]["lo"] is not None


async def test_summaries_are_computed_one_at_a_time_and_kept_a_while(monkeypatch):
    """Each one holds a worker thread, and the live machine has six for everything."""
    running, most, computed = 0, 0, []

    def slow(path, days):
        nonlocal running, most
        running += 1
        most = max(most, running)
        computed.append(days)
        time.sleep(0.05)
        running -= 1
        return {"days": days}

    monkeypatch.setattr(ledger, "horizon_summary", slow)
    monkeypatch.setattr(main, "_verification_cache", {}, raising=False)
    # A lock belongs to the first event loop that waits on it; this test has its own.
    monkeypatch.setattr(main, "_verification_lock", asyncio.Lock(), raising=False)
    asked = [30, 7, 30, 1, 7]
    got = await asyncio.gather(*(main.verification_summary(d) for d in asked))
    assert [g["days"] for g in got] == asked
    assert most == 1
    assert sorted(computed) == [1, 7, 30]           # whoever waited shares the answer

    monkeypatch.setattr(main, "VERIFICATION_CACHE_S", 0)
    await main.verification_summary(30)
    assert len(computed) == 4                       # and it is not kept for ever


# --- scoring from the Parquet archive -----------------------------------------
#
# A forecast left unscored past the hot DB's retention (the app down, the job
# behind) used to score no_observation_data.  The window is now read from the
# archive whenever every day it touches is archived.

def _archived(tmp_path, beacons):
    """Archive `beacons` as their day, and leave a hot DB that starts later."""
    pytest.importorskip("pyarrow")
    from data import archive
    src, root = tmp_path / "src.db", tmp_path / "archive"
    _beacon_db(src, beacons)
    archive.export_day(src, root, TGT.date())
    bpath = tmp_path / "beacons.db"
    _beacon_db(bpath, [_b(TGT + timedelta(days=1), "later", 0.0, 0.0, 0.0, False)])
    return bpath, root


def _score_cold(tmp_path, beacons, root=None, bpath=None):
    lpath = tmp_path / "ledger.db"
    con = ledger.connect(lpath)
    fid = _record(con, _prediction())
    con.close()
    if root is None:
        bpath, root = _archived(tmp_path, beacons)
    ledger.score_due(lpath, bpath, SOARING_AC_TYPES, _label_for,
                     _POSITIVE_MIN_VARIO, _NEGATIVE_MAX_VARIO,
                     now=TGT + timedelta(days=2), archive_root=root)
    return ledger.forecast_detail(lpath, fid)["outcome"]


CLIMB_NE = [_early(TGT)] + [
    _b(TGT + timedelta(seconds=s), "g1", NE[0], NE[1], 2.5, True) for s in range(0, 120, 4)
] + [_b(TGT, "g2", SW[0], SW[1], -1.5, False),
     _b(TGT, "tow", NE[0], NE[1], 3.0, True)[:-1] + (1,),       # under tow: ignored
     _b(TGT + timedelta(minutes=25), "late", SW[0], SW[1], 2.5, True)]


def test_a_purged_window_is_scored_from_the_archive(tmp_path):
    out = _score_cold(tmp_path, CLIMB_NE)
    assert out["status"] == "supported"
    assert out["metrics"]["observed_from"] == "archive"
    assert out["metrics"]["n_pos"] == 1 and out["metrics"]["pos_hot"] == 1


def test_archive_and_hot_db_score_the_same_beacons_alike(tmp_path):
    (tmp_path / "hot").mkdir()
    (tmp_path / "cold").mkdir()
    _, hot = _score(tmp_path / "hot", CLIMB_NE)
    cold = _score_cold(tmp_path / "cold", CLIMB_NE)
    assert (cold["status"], cold["reason"]) == (hot["outcome"]["status"], hot["outcome"]["reason"])
    assert {k: v for k, v in cold["metrics"].items() if k != "observed_from"} \
        == hot["outcome"]["metrics"]


def test_a_feed_outage_in_the_archive_is_still_an_outage(tmp_path):
    out = _score_cold(tmp_path, [_early(TGT)])
    assert (out["status"], out["reason"]) == ("excluded", "feed_outage")


def test_a_day_neither_source_holds_is_no_observation_data(tmp_path):
    pytest.importorskip("pyarrow")
    bpath = tmp_path / "beacons.db"
    _beacon_db(bpath, [_b(TGT + timedelta(days=1), "later", 0.0, 0.0, 0.0, False)])
    root = tmp_path / "archive"
    root.mkdir()
    out = _score_cold(tmp_path, [], root=root, bpath=bpath)
    assert (out["status"], out["reason"]) == ("excluded", "no_observation_data")


def test_an_unreadable_archive_day_is_excluded_not_retried(tmp_path):
    from data import archive
    bpath, root = _archived(tmp_path, CLIMB_NE)
    archive.day_path(root, TGT.date()).write_bytes(b"not parquet")
    out = _score_cold(tmp_path, [], root=root, bpath=bpath)
    assert (out["status"], out["reason"]) == ("excluded", "archive_unreadable")


def test_window_beacons_reads_each_window_and_spans_midnight(tmp_path):
    """Windows read together still answer separately, across a day boundary."""
    pytest.importorskip("pyarrow")
    from data import archive
    midnight = datetime(2026, 7, 2, tzinfo=timezone.utc)
    rows = [_b(midnight - timedelta(minutes=3), "a", 46.0, 10.0, 2.5, True),
            _b(midnight + timedelta(minutes=3), "b", 46.0, 10.0, -1.5, False),
            _b(midnight + timedelta(hours=2), "c", 46.0, 10.0, 0.5, False)]   # ambiguous
    src, root = tmp_path / "src.db", tmp_path / "archive"
    _beacon_db(src, rows)
    for d in (midnight.date() - timedelta(days=1), midnight.date()):
        archive.export_day(src, root, d)
    w1 = (midnight - timedelta(minutes=10), midnight + timedelta(minutes=10))
    w2 = (midnight + timedelta(hours=2) - timedelta(minutes=10),
          midnight + timedelta(hours=2) + timedelta(minutes=10))
    assert archive.covers(root, *w1)
    (alive1, b1), (alive2, b2) = archive.window_beacons(
        root, [w1, w2], SOARING_AC_TYPES, _POSITIVE_MIN_VARIO, _NEGATIVE_MAX_VARIO)
    assert alive1 and [r[0] for r in b1] == ["a", "b"]
    assert alive2 and b2 == []           # the feed was alive; nothing labelable
