"""evaluation/surface_flux.py and evaluation/kk7.py: the parts that run without a network."""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from datetime import datetime, timezone

import numpy as np
import pytest

from evaluation import kk7, surface_flux as sf


# ---------------------------------------------------------------------------
# surface_flux
# ---------------------------------------------------------------------------

def _series(start_ts, hours, shf, lhf, sm0=0.2, sm1=0.25, vpd=1.0):
    t = start_ts + np.arange(hours) * 3600.0
    v = np.column_stack([np.full(hours, shf), np.full(hours, lhf), np.full(hours, sm0),
                         np.full(hours, sm1), np.full(hours, vpd)])
    return t, v


def test_fluxes_are_flipped_to_upward_and_the_fraction_follows():
    t0 = datetime(2026, 8, 1, 6, tzinfo=timezone.utc).timestamp()
    series = {(39.75, 30.0): _series(t0, 12, shf=-400.0, lhf=-100.0)}
    row_t = datetime(2026, 8, 1, 11, 20, tzinfo=timezone.utc)
    out = sf.columns_from(series, [(39.75, 30.0)], [row_t])[0]
    c = dict(zip(sf.COLUMNS, out))
    assert c["shf"] == pytest.approx(400.0) and c["lhf"] == pytest.approx(100.0)
    assert c["shf_3h"] == pytest.approx(400.0)
    assert c["ef"] == pytest.approx(0.2)
    assert c["sm_0_1"] == pytest.approx(0.2) and c["vpd"] == pytest.approx(1.0)


def test_no_fraction_when_the_ground_gives_almost_nothing():
    t0 = datetime(2026, 10, 1, 0, tzinfo=timezone.utc).timestamp()
    series = {(0.0, 0.0): _series(t0, 24, shf=-5.0, lhf=-5.0)}
    out = sf.columns_from(series, [(0.0, 0.0)], [datetime(2026, 10, 1, 12, tzinfo=timezone.utc)])
    assert np.isnan(out[0, sf.COLUMNS.index("ef")])


def test_a_row_outside_any_fetched_cell_is_unknown():
    out = sf.columns_from({}, [(1.0, 1.0)], [datetime(2026, 10, 1, 12, tzinfo=timezone.utc)])
    assert np.isnan(out).all()


def test_the_request_stays_under_the_ten_variable_weight():
    assert len(sf.HOURLY) <= 10


# ---------------------------------------------------------------------------
# kk7
# ---------------------------------------------------------------------------

_KML = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
  <Placemark><name>87%</name><Point><coordinates>30.100,39.800,0</coordinates></Point></Placemark>
  <Placemark><name>spot</name><description>probability 40 %</description>
    <Point><coordinates>30.130,39.800</coordinates></Point></Placemark>
  <Placemark><name>no number</name><Point><coordinates>29.120,36.550,1200</coordinates></Point></Placemark>
  <Placemark><name>a line, not a hotspot</name><LineString><coordinates>1,2 3,4</coordinates></LineString></Placemark>
</Document></kml>"""


def test_read_kml_takes_points_and_their_strength():
    s = kk7.read_kml(_KML)
    assert s.shape == (3, 3)
    assert s[0].tolist() == pytest.approx([39.8, 30.1, 0.87])
    assert s[1, 2] == pytest.approx(0.40)
    assert s[2, 2] == 1.0, "a hotspot without a number counts as one"


def test_columns_near_and_far():
    s = kk7.read_kml(_KML)
    out = kk7.columns_for(np.array([39.8, 45.0]), np.array([30.1, 10.0]), s)
    near, w, mx, n = out[0]
    assert near == pytest.approx(0.0, abs=1.0)
    assert mx == pytest.approx(0.87)
    assert n == 2, "the second spot is ~2.6 km east"
    assert w == pytest.approx(0.87 + 0.40 * np.exp(-2560 / 500), rel=0.05)
    assert np.isnan(out[1, 0]) and out[1, 1:].tolist() == [0.0, 0.0, 0.0], \
        "no flights there is unknown, not cold"


def test_kk7_fetches_nothing():
    """robots.txt disallows ClaudeBot from the site and every crawler from /api/."""
    src = open(kk7.__file__, encoding="utf-8").read()
    assert "httpx" not in src and "urllib" not in src and "requests" not in src
