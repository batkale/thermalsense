"""
From the map's score to the percentage people read.

The fit weights climbs up to half its rows, so its raw chances read about twice
what happens.  One line on the log-odds, fitted nightly to scored forecasts,
puts the finished map on the scale of what was seen, and changes no ranking.
"""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
import xgboost as xgb

import config
import main
from config import GRID_RADIUS, GRID_RES
from data import calibration as cal
from data import forecast_ledger as ledger
from data.ogn_client import SOARING_AC_TYPES
from models.thermal_model import ThermalModel, odds_line

N = round(2 * GRID_RADIUS / GRID_RES) + 1
TAG = ThermalModel.SERVED_TRANSFORM
NOW = datetime(2026, 12, 20, 3, 40, tzinfo=timezone.utc)


# --- the line itself ------------------------------------------------------------

def test_the_line_keeps_every_ranking_and_can_be_undone():
    p = np.random.default_rng(0).uniform(0.001, 0.999, 5000)
    out, _ = odds_line(p, *cal.DEFAULT)
    assert np.array_equal(np.argsort(p, kind="stable"), np.argsort(out, kind="stable"))
    a, b = cal.DEFAULT
    assert np.allclose(odds_line(out, -a / b, 1 / b)[0], p, atol=1e-9)
    assert np.allclose(odds_line(p, 0.0)[0], p)


def test_a_certain_no_or_yes_can_still_be_moved():
    low, high = odds_line([0.0, 1.0], 2.0)[0]
    assert 0 < low < 0.01 and 0.99 < high < 1


def test_the_spread_is_carried_through_the_same_line():
    p, s, h = np.array([0.1, 0.4, 0.8]), np.array([0.02, 0.05, 0.01]), 1e-6
    for args in (cal.DEFAULT, (np.array([0.3, 0.0, -0.4]), 1.0)):
        slope = (odds_line(p + h, *args)[0] - odds_line(p - h, *args)[0]) / (2 * h)
        assert np.allclose(odds_line(p, *args, std=s)[1], s * slope, rtol=1e-5)


# --- the model's side -------------------------------------------------------------

def _fitted(n=400, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 4))
    y = (rng.random(n) < 1 / (1 + np.exp(1.5 - X[:, 0]))).astype(int)
    return xgb.XGBClassifier(n_estimators=10, max_depth=3, scale_pos_weight=3.0).fit(X, y)


def test_the_physics_fallback_is_not_touched():
    m = ThermalModel()
    assert m.model is None
    out, std = m.calibrate([0.32, 0.88], [0.1, 0.2])
    assert out.tolist() == [0.32, 0.88] and std.tolist() == [0.1, 0.2]


def test_a_trained_model_uses_the_numbers_it_was_given():
    m = ThermalModel()
    m.model = _fitted()
    assert m.correction == cal.DEFAULT
    m.correction = (-1.0, 0.5)
    assert np.allclose(m.calibrate([0.2, 0.7])[0], odds_line([0.2, 0.7], -1.0, 0.5)[0])


def test_a_served_version_names_the_transform():
    m = ThermalModel()
    m.model = _fitted()
    ledger._version_cache = None
    with_tag = ledger.model_version(m)
    ledger._version_cache = None
    m.SERVED_TRANSFORM = "something else"
    without = ledger.model_version(m)
    ledger._version_cache = None
    assert with_tag != without


_METEO = {"temp_2m": 24.0, "humidity": 0.4, "wind_speed": 6.0, "wind_dir": 270.0,
          "cape": 400.0, "cin": 5.0, "solar_ghi": 650.0, "temp_850": 12.0,
          "temp_500": -14.0, "lapse_rate": 7.5, "cape_base": 2200,
          "pbl_height": 1800.0, "soil_temp": 26.0}


async def test_the_map_is_the_score_then_live_thermals_then_the_line(monkeypatch):
    """And history reaches the model as one number per cell."""
    lat, lon = main.snap_grid_centre(39.8, 30.1)
    glider = {"id": "g1", "lat": lat, "lon": lon, "alt": 1500, "circling": True,
              "vario": 3.0, "ac_type": min(SOARING_AC_TYPES), "under_tow": False}
    ramp, past = np.linspace(0.05, 0.7, N * N), np.linspace(-0.2, 0.2, N * N)
    seen = {}

    async def meteo(lat, lon, forecast_h):
        return dict(_METEO)

    async def elev(lat, lon):
        return np.full((N, N), 500.0)

    async def live():
        return [glider]

    class _Model:
        is_loaded, correction = True, (-1.1, 0.6)

        def predict(self, features, site=None):
            seen["site"] = site
            return ramp.tolist(), np.full(len(ramp), 0.04).tolist()

        def calibrate(self, probs, std=None):
            return odds_line(probs, *self.correction, std)

    monkeypatch.setattr(main, "fetch_meteo_features", meteo)
    monkeypatch.setattr(main, "fetch_elevation_grid", elev)
    monkeypatch.setattr(main, "fetch_ogn_gliders", live)
    monkeypatch.setattr(main, "model", _Model())
    monkeypatch.setattr(main.site_history, "grid_term", lambda *a: past)

    p = await main.compute_prediction(39.8, 30.1, None, 0.0)
    fused = np.array(main._apply_ogn_fusion(ramp.tolist(), [glider], p["grid_lat"], p["grid_lon"],
                                            p["radius"], N, N, weight=p["fusion_weight"]))
    assert p["fusion_weight"] == 1.0 and not np.allclose(fused, ramp), "the glider must fuse"
    assert np.allclose(p["heatmap"], odds_line(fused, -1.1, 0.6)[0])
    assert np.allclose(p["model_heatmap"], odds_line(ramp, -1.1, 0.6)[0])
    assert seen["site"] is past and p["site"] is past and p["correction"] == (-1.1, 0.6)


# --- the nightly fit ---------------------------------------------------------------

def _ledger(path, truth=(-1.0, 0.5), shown_with=cal.DEFAULT, forecasts=400, days=14,
            units=12, tag=TAG, seed=0):
    """A ledger whose climbs follow `truth`, shown to people through `shown_with`."""
    rng = np.random.default_rng(seed)
    con = ledger.connect(path)
    for k in range(forecasts):
        target = NOW - timedelta(days=1 + k % days, seconds=k)
        score = np.clip(rng.normal(-0.6, 1.2) + rng.normal(0, 0.6, units), -5, 5)
        shown = 1 / (1 + np.exp(-(shown_with[0] + shown_with[1] * score)))
        climbs = rng.random(units) < 1 / (1 + np.exp(-(truth[0] + truth[1] * score)))
        con.execute(
            f"INSERT INTO forecasts VALUES ({','.join('?' * 25)})",
            (k + 1, target.isoformat(), target.isoformat(timespec="microseconds"), 60, "t",
             0, 0, 0, 0, .05, .0005, 201, 201, 0, 0, "v", 0, 0, 0, 0, "{}", "[]", tag, *shown_with))
        con.execute("INSERT INTO outcomes VALUES (?,?,?,?,?,?)", (
            k + 1, NOW.isoformat(), 1, "supported", None,
            json.dumps({"units": [[int(c), round(float(s), 4)] for c, s in zip(climbs, shown)]})))
    con.commit()
    con.close()


def _refit(tmp_path, current=cal.DEFAULT, **kw):
    _ledger(tmp_path / "l.db", **kw)
    return cal.refit(tmp_path / "l.db", tmp_path / "c.json", TAG, current, now=NOW)


def test_the_fit_finds_the_line_the_climbs_follow(tmp_path):
    r = _refit(tmp_path, forecasts=1500, units=20)
    assert r["outcome"] == "fitted"
    assert (r["a"], r["b"]) == (pytest.approx(-1.0, abs=0.08), pytest.approx(0.5, abs=0.08))
    assert cal.load(tmp_path / "c.json", TAG) == (r["a"], r["b"])
    assert r["seen"] > r["said"]          # the old line said less than was seen


def test_what_was_shown_is_traced_back_to_the_score_behind_it(tmp_path):
    """Two nights with different numbers, one truth: the same answer."""
    a = _refit(tmp_path, forecasts=1500, units=20, shown_with=(-0.8, 0.9))
    (tmp_path / "2").mkdir()
    b = _refit(tmp_path / "2", forecasts=1500, units=20, shown_with=(-1.6, 0.5))
    assert (a["a"], a["b"]) == (pytest.approx(b["a"], abs=0.02), pytest.approx(b["b"], abs=0.02))


@pytest.mark.parametrize("short", [dict(forecasts=cal.MIN_FORECASTS - 1), dict(days=cal.MIN_DAYS - 1),
                                   dict(truth=(-9.0, 0.5)), dict(tag="an older map")])
def test_too_little_to_go_on_changes_nothing(tmp_path, short):
    r = _refit(tmp_path, current=(-1.1, 0.6), **short)
    assert (r["outcome"], r["a"], r["b"]) == ("too_little", -1.1, 0.6)
    assert not (tmp_path / "c.json").exists()


def test_a_fit_that_lands_far_off_is_refused(tmp_path):
    r = _refit(tmp_path, current=(-1.1, 0.6), truth=(1.5, 0.5))
    assert (r["outcome"], r["a"], r["b"]) == ("out_of_range", -1.1, 0.6)
    assert not (tmp_path / "c.json").exists()


def test_a_big_ledger_is_thinned_evenly_over_the_horizons(tmp_path, monkeypatch):
    """Ids run through the horizons in order, so every k-th would drop some."""
    monkeypatch.setattr(cal, "MAX_FORECASTS", 200)
    _ledger(tmp_path / "l.db", forecasts=600, units=2)
    con = ledger.connect(tmp_path / "l.db")
    kept = [i for i, in con.execute("SELECT id FROM forecasts WHERE (id * 2654435761) % 4294967296 < ?",
                                    (int(200 / 600 * 2 ** 32),))]
    con.close()
    got = list(cal._forecasts(tmp_path / "l.db", TAG, "2026-01-01"))
    assert len(got) == len(kept) == pytest.approx(200, abs=10)
    share = np.bincount(np.array(kept) % 6, minlength=6) / len(kept)
    assert share.min() > 0.12 and share.max() < 0.21


def test_saved_numbers_for_another_map_or_out_of_reach_are_ignored(tmp_path):
    path = tmp_path / "c.json"
    assert cal.load(path, TAG) == cal.DEFAULT
    for d in ({"transform": "older", "a": -1.1, "b": 0.6}, {"transform": TAG, "a": 5, "b": 0.6},
              {"transform": TAG, "a": -1.1}, {"transform": TAG, "a": float("nan"), "b": 0.6}):
        path.write_text(json.dumps(d))
        assert cal.load(path, TAG) == cal.DEFAULT
    path.write_text(json.dumps({"transform": TAG, "a": -1.1, "b": 0.6}))
    assert cal.load(path, TAG) == (-1.1, 0.6)


async def test_the_nightly_job_serves_what_it_fitted(tmp_path, monkeypatch):
    _ledger(main.LEDGER_DB_PATH, forecasts=1500, units=20, days=14)
    monkeypatch.setattr(main, "model", ThermalModel())
    monkeypatch.setattr(cal, "DAYS", 10_000)          # the fixture's dates are fixed
    await main._calibration_job()
    assert main.model.correction[0] == pytest.approx(-1.0, abs=0.08)
    s = (await main.training_status())["percentages"]
    assert (s["a"], s["b"]) == main.model.correction and s["last_refit"]["outcome"] == "fitted"
    assert cal.load(config.CALIBRATION_PATH, TAG) == main.model.correction
