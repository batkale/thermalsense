"""
Served probabilities have the fit's class weighting taken back out.

fit_and_gate trains with scale_pos_weight = neg/pos, which multiplies every
output's odds by that weight: on 27 Nov 2026 the ledger's maps averaged 0.48
where 25% of aircraft were climbing.  calibrate_probs divides the odds back
down, reading the weight off the booster itself, and compute_prediction applies
it last so that no ranking anywhere changes.
"""

import numpy as np
import pytest
import xgboost as xgb

import main
from config import GRID_RADIUS, GRID_RES
from data import forecast_ledger as ledger
from data.ogn_client import SOARING_AC_TYPES
from models.thermal_model import ThermalModel, calibrate_probs, prior_weight

N = round(2 * GRID_RADIUS / GRID_RES) + 1


def _weighted(p, w):
    """What scale_pos_weight=w does to a calibrated probability p."""
    return w * p / (w * p + 1 - p)


def test_the_correction_is_the_exact_inverse_of_the_weighting():
    p = np.linspace(0, 1, 101)
    for w in (1.0, 2.5, 3.13, 6.5):
        back, _ = calibrate_probs(_weighted(p, w), w)
        assert np.allclose(back, p, atol=1e-12)


def test_the_correction_keeps_every_ranking_and_both_ends():
    p = np.random.default_rng(0).random(5000)
    out, _ = calibrate_probs(p, 3.13)
    assert np.array_equal(np.argsort(p, kind="stable"), np.argsort(out, kind="stable"))
    ends, _ = calibrate_probs([0.0, 1.0], 3.13)
    assert ends.tolist() == [0.0, 1.0]
    same, _ = calibrate_probs([0.2, 0.7], 1.0)
    assert same.tolist() == [0.2, 0.7]


def test_the_spread_is_carried_through_the_same_map():
    p, s = np.array([0.1, 0.4, 0.8]), np.array([0.02, 0.05, 0.01])
    _, out = calibrate_probs(p, 3.0, s)
    h = 1e-6
    slope = (calibrate_probs(p + h, 3.0)[0] - calibrate_probs(p - h, 3.0)[0]) / (2 * h)
    assert np.allclose(out, s * slope, rtol=1e-5)


def _imbalanced(n=6000, seed=0):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 4))
    logit = -2.2 + 1.2 * X[:, 0] - 0.8 * X[:, 1]
    y = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    return X, y


def _fit(X, y, w):
    return xgb.XGBClassifier(n_estimators=80, max_depth=3, learning_rate=0.1,
                             scale_pos_weight=w, random_state=0).fit(X, y)


def test_the_weight_is_read_off_the_booster_and_survives_a_save(tmp_path):
    X, y = _imbalanced(800)
    clf = _fit(X, y, 4.2)
    assert prior_weight(clf) == pytest.approx(4.2, rel=1e-6)
    path = tmp_path / "m.json"
    clf.save_model(path)
    back = xgb.XGBClassifier()
    back.load_model(path)
    assert prior_weight(back) == pytest.approx(4.2, rel=1e-6), \
        "a model saved before the correction existed must be corrected without a refit"
    assert prior_weight(_fit(X, y, 1.0)) == 1.0

    class _Stub:                                   # no booster: left alone
        def predict_proba(self, X):
            return np.column_stack([1 - np.full(len(X), 0.5), np.full(len(X), 0.5)])
    assert prior_weight(_Stub()) == 1.0


def test_a_weighted_fit_reads_its_base_rate_back_once_corrected():
    X, y = _imbalanced()
    w = (len(y) - y.sum()) / y.sum()
    weighted, plain = _fit(X, y, w), _fit(X, y, 1.0)
    Xt, yt = _imbalanced(seed=1)
    raw = weighted.predict_proba(Xt)[:, 1]
    fixed, _ = calibrate_probs(raw, prior_weight(weighted))
    base = yt.mean()
    assert raw.mean() > 2 * base                   # the defect
    assert fixed.mean() == pytest.approx(base, abs=0.03)
    assert np.mean((fixed - yt) ** 2) < np.mean((raw - yt) ** 2)
    # and lands where a fit that was never weighted lands
    assert fixed.mean() == pytest.approx(plain.predict_proba(Xt)[:, 1].mean(), abs=0.03)


def test_the_physics_fallback_is_not_touched():
    m = ThermalModel()
    assert m.model is None
    out, std = m.calibrate([0.32, 0.88], [0.1, 0.2])
    assert out.tolist() == [0.32, 0.88] and std.tolist() == [0.1, 0.2]


def test_a_served_version_names_the_transform():
    X, y = _imbalanced(400)
    m = ThermalModel()
    m.model = _fit(X, y, 3.0)
    ledger._version_cache = None
    with_tag = ledger.model_version(m)
    ledger._version_cache = None
    m.SERVED_TRANSFORM = ""                        # what the booster alone hashed to
    without = ledger.model_version(m)
    ledger._version_cache = None
    assert with_tag != without


async def test_predict_calibrates_after_the_fusion_and_keeps_its_ranking(monkeypatch):
    """The map a user sees is the uncorrected map, fused, then corrected."""
    W = 3.0
    lat, lon = main.snap_grid_centre(39.8, 30.1)
    glider = {"id": "g1", "lat": lat, "lon": lon, "alt": 1500, "circling": True,
              "vario": 3.0, "ac_type": min(SOARING_AC_TYPES), "under_tow": False}
    ramp = np.linspace(0.05, 0.7, N * N)

    async def meteo(lat, lon, forecast_h):
        return {"temp_2m": 24.0, "humidity": 0.4, "wind_speed": 6.0, "wind_dir": 270.0,
                "cape": 400.0, "cin": 5.0, "solar_ghi": 650.0, "temp_850": 12.0,
                "temp_500": -14.0, "lapse_rate": 7.5, "cape_base": 2200,
                "pbl_height": 1800.0, "soil_temp": 26.0}

    async def elev(lat, lon):
        return np.full((N, N), 500.0)

    async def live():
        return [glider]

    class _Model:
        def predict(self, features):
            return ramp.tolist(), np.full(len(ramp), 0.04).tolist()

        def calibrate(self, probs, std=None):
            return calibrate_probs(probs, W, std)

    monkeypatch.setattr(main, "fetch_meteo_features", meteo)
    monkeypatch.setattr(main, "fetch_elevation_grid", elev)
    monkeypatch.setattr(main, "fetch_ogn_gliders", live)
    monkeypatch.setattr(main, "model", _Model())

    p = await main.compute_prediction(39.8, 30.1, None, 0.0)
    fused = np.array(main._apply_ogn_fusion(ramp.tolist(), [glider], p["grid_lat"], p["grid_lon"],
                                            p["radius"], N, N, weight=p["fusion_weight"]))
    assert p["fusion_weight"] == 1.0 and not np.allclose(fused, ramp), "the glider must fuse"
    assert np.allclose(p["heatmap"], calibrate_probs(fused, W)[0])
    assert np.allclose(p["model_heatmap"], calibrate_probs(ramp, W)[0])
    assert np.array_equal(np.argsort(p["heatmap"], kind="stable"),
                          np.argsort(fused, kind="stable"))
    assert np.mean(p["heatmap"]) < np.mean(fused)
