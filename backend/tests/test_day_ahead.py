"""evaluation/day_ahead.py: the columns it swaps in, and which run answers which variant."""

from datetime import datetime, timedelta, timezone

import numpy as np

from data.meteo_client import HOURLY_VARS, _hist_record
from evaluation import day_ahead as da
from pipeline.feature_engineering import build_feature_matrix

VALS = [21.0, 40, 12.0, 250, 300, 650, -20, 12.0, -14.0, 1600, 25.0]


def test_meteo_columns_are_the_ones_build_feature_matrix_writes():
    rec = _hist_record({k: [v] for k, v in zip(HOURLY_VARS, VALS)}, 0)
    F = build_feature_matrix(rec, np.full((201, 201), 900.0),
                             dt=datetime(2026, 9, 1, 12, tzinfo=timezone.utc),
                             lat_bounds=(39.7, 39.8), lon_bounds=(30.0, 30.1), alt_amsl=1500)
    assert np.allclose(F[0, da.METEO_COLS], da.meteo_columns(np.array(VALS)))


def test_each_variant_reads_its_own_run_and_hour():
    t = datetime(2026, 10, 2, 13, 27, tzinfo=timezone.utc)
    h = t.replace(minute=0)
    D = h.date()
    stamp = lambda x: int(x.timestamp())
    same = {stamp(h): np.array(VALS)}
    prev = {stamp(h): np.array(VALS) + 1, stamp(h - timedelta(days=1)): np.array(VALS) + 2}
    runs = {(46.5, 8.0, D): same, (46.5, 8.0, D - timedelta(days=1)): prev}
    w = da.weather_for_rows([(46.5, 8.0)], [t], runs)
    assert w["gfs_same"][0, 0] == VALS[0]
    assert w["forecast"][0, 0] == VALS[0] + 1      # issued the day before
    assert w["yesterday"][0, 0] == VALS[0] + 2     # the day before, same hour


def test_a_missing_run_is_nan_not_a_number():
    t = datetime(2026, 10, 2, 13, tzinfo=timezone.utc)
    w = da.weather_for_rows([(46.5, 8.0)], [t], {})
    assert all(np.isnan(w[v]).all() for v in da.VARIANTS)


def test_slots_reads_suffixed_and_plain_keys_and_keeps_none_as_nan():
    h = {"time": [0, 3600]}
    for k in da.HOURLY:
        h[f"{k}_{da.MODEL}"] = [1.0, None]
    s = da._slots({"hourly": h})
    assert s[0][0] == 1.0 and np.isnan(s[3600]).all()
    assert da._slots(None) == {} and da._slots({"error": True}) == {}
