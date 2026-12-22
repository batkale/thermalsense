"""
Where gliders climbed before: one vote per aircraft, square and day, counted
once from the archive, and turned into log-odds the map can add.
"""

import sqlite3
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest

import config
import main
from config import GRID_RADIUS, GRID_RES
from data import archive, site_history as sh
from data.ogn_client import SOARING_AC_TYPES
from models.thermal_model import _NEGATIVE_MAX_VARIO, _POSITIVE_MIN_VARIO

pytestmark = pytest.mark.skipif(not archive.available(), reason="pyarrow not installed")

GLIDER, TOWPLANE = min(SOARING_AC_TYPES), 2
DAY = date(2026, 8, 1)
N = round(2 * GRID_RADIUS / GRID_RES) + 1
LAT, LON = 47.051, 13.051                     # the middle of a square and a tile
RULES = (SOARING_AC_TYPES, _POSITIVE_MIN_VARIO, _NEGATIVE_MAX_VARIO)
FLOOR = ("low", LAT, LON, 500.0, -1.0, 0)     # the lowest point flown that day


def _archive(root, day, rows):
    """rows: (id, lat, lon, alt, vario, circling[, type[, under tow]])"""
    root.mkdir(parents=True, exist_ok=True)
    db = root.parent / f"b{day}.db"
    con = sqlite3.connect(db)
    con.execute("""CREATE TABLE beacons (ts TEXT, id TEXT, lat REAL, lon REAL, alt REAL,
                   vario REAL, circling INT, is_tow INT, ac_type INT, under_tow INT)""")
    t0 = datetime(day.year, day.month, day.day, 11, tzinfo=timezone.utc)
    con.executemany("INSERT INTO beacons VALUES (?,?,?,?,?,?,?,0,?,?)", [
        ((t0 + timedelta(seconds=i)).isoformat(), *r[:6],
         r[6] if len(r) > 6 else GLIDER, r[7] if len(r) > 7 else 0)
        for i, r in enumerate(rows)])
    con.commit()
    con.close()
    archive.export_day(db, root, day)


def _votes(tmp_path, rows):
    root = tmp_path / "arch"
    _archive(root, DAY, rows)
    return sh.day_votes(archive.day_path(root, DAY), *RULES)


def test_one_vote_per_aircraft_and_square_and_a_climb_wins(tmp_path):
    rows = [FLOOR]
    rows += [("a", LAT, LON, 1500.0, -1.0, 0)] * 9 + [("a", LAT, LON, 1500.0, 3.0, 1)] * 2
    rows += [("b", LAT, LON, 1500.0, -1.0, 0)] * 5
    rows += [("a", LAT + 0.01, LON, 1500.0, -1.0, 0)]           # five squares north
    squares, climbs, sinks = _votes(tmp_path, rows)
    assert np.all(np.diff(squares) > 0)
    assert sorted(zip(climbs.tolist(), sinks.tolist())) == [(0, 1), (1, 1)]


def test_only_what_the_training_label_counts_is_counted(tmp_path):
    rows = [FLOOR,
            ("weak", LAT, LON, 1500.0, 1.0, 1), ("glide", LAT, LON, 1500.0, -0.3, 0),
            ("tug", LAT, LON, 1500.0, 3.0, 1, TOWPLANE), ("towed", LAT, LON, 1500.0, 3.0, 1, GLIDER, 1),
            ("bad", LAT, LON, 40_000.0, 3.0, 1)]
    assert [v.sum() for v in _votes(tmp_path, rows)[1:]] == [0, 0]


def test_flights_near_the_ground_do_not_count_either_way(tmp_path):
    """Approaches would mark every airfield as dead air."""
    rows = [FLOOR,
            ("lands", LAT, LON, 500.0 + sh.FLOOR_M - 1, -2.0, 0),
            ("winch", LAT, LON, 500.0 + sh.FLOOR_M - 1, 3.0, 1),
            ("flies", LAT, LON, 500.0 + sh.FLOOR_M, -2.0, 0)]
    _, climbs, sinks = _votes(tmp_path, rows)
    assert (climbs.sum(), sinks.sum()) == (0, 1)


def test_a_day_nobody_flew_is_counted_as_empty(tmp_path):
    assert [len(v) for v in _votes(tmp_path, [("t", LAT, LON, 900.0, 3.0, 1, TOWPLANE)])] == [0, 0, 0]


@pytest.mark.parametrize("beacons", [1, 7, 100_000])
def test_a_day_read_in_slices_gives_the_votes_of_the_whole_day(tmp_path, monkeypatch, beacons):
    """
    A busy day read whole took 1.2 GB. Read in slices, the floor is unknown
    until the last one and an aircraft is cut across several: the plain count
    below is the rule as the module states it.
    """
    rng = np.random.default_rng(3)
    rows = [(f"g{rng.integers(6)}", 47.001 + 0.05 * rng.integers(4), 13.001 + 0.002 * rng.integers(3),
             float(rng.integers(5, 13) * 100), -1.0 + 4.0 * (up := int(rng.random() < 0.3)), up)
            for _ in range(400)]
    where = lambda r: (round((r[1] - 47.001) / 0.05), round((r[2] - 13.001) / 0.002))
    lowest = {}
    for r in rows:
        tile = where(r)[0] // 2                       # two of these squares to a 0.1-degree tile
        lowest[tile] = min(lowest.get(tile, 1e9), r[3])
    votes = {}
    for r in rows:
        if r[3] - lowest[where(r)[0] // 2] >= sh.FLOOR_M:
            votes[r[0], where(r)] = votes.get((r[0], where(r)), 0) or r[5]
    climbs = sum(votes.values())
    assert 0 < climbs < len(votes)

    monkeypatch.setattr(sh, "_SLICE", beacons)
    squares, up, down = _votes(tmp_path, rows)
    assert (len(squares), up.sum(), down.sum()) == (
        len({at for _, at in votes}), climbs, len(votes) - climbs)


def _update(tmp_path, **kw):
    return sh.update(tmp_path / "h.db", tmp_path / "arch", *RULES, **kw)


def _climbs(n, lat=LAT, lon=LON, vario=3.0):
    return [FLOOR] + [(f"g{i}", lat, lon, 1500.0, vario, int(vario > 0)) for i in range(n)]


def test_a_day_is_counted_once(tmp_path):
    for k in range(3):
        _archive(tmp_path / "arch", DAY + timedelta(days=k), _climbs(4))
    assert _update(tmp_path)["days_added"] == 3
    assert _update(tmp_path) == {"days_added": 0, "days_left": 0, "days_seeded": 0}
    s = sh.stats(tmp_path / "h.db")
    assert (s["days"], s["climbs"], s["first_day"], s["last_day"]) == (3, 12, "2026-08-01", "2026-08-03")
    con = sqlite3.connect(tmp_path / "h.db")
    assert con.execute("SELECT climbs, sinks FROM squares").fetchall() == [(12, 0)]
    con.close()


def test_a_time_budget_leaves_the_rest_for_the_next_run(tmp_path):
    for k in range(2):
        _archive(tmp_path / "arch", DAY + timedelta(days=k), _climbs(1))
    assert _update(tmp_path, budget_s=-1) == {"days_added": 0, "days_left": 2, "days_seeded": 0}
    assert _update(tmp_path)["days_added"] == 2


def test_an_unreadable_day_holds_up_no_other_and_is_tried_again(tmp_path):
    root = tmp_path / "arch"
    for k in range(2):
        _archive(root, DAY + timedelta(days=k), _climbs(1))
    broken = archive.day_path(root, DAY + timedelta(days=1))
    good = broken.read_bytes()
    broken.write_bytes(b"not parquet")
    assert _update(tmp_path)["days_added"] == 1
    broken.write_bytes(good)
    assert _update(tmp_path)["days_added"] == 1


def test_the_seed_fills_an_empty_store_and_its_days_are_not_counted_again(tmp_path):
    root, seed = tmp_path / "arch", tmp_path / "seed.npz"
    for k in range(2):
        _archive(root, DAY + timedelta(days=k), _climbs(3) + _climbs(2, lat=LAT + 0.02, vario=-1.0))
    made = sh.build_seed(root, seed, *RULES)
    assert (made["days"], made["climbs"], made["sinks"]) == (2, 6, 4)

    assert _update(tmp_path)["days_added"] == 2                      # counted from the archive
    r = sh.update(tmp_path / "s.db", root, *RULES, seed=seed)       # or taken from the seed
    assert (r["days_seeded"], r["days_added"]) == (2, 0)
    read = lambda p: sqlite3.connect(p).execute("SELECT * FROM squares ORDER BY 1").fetchall()
    assert read(tmp_path / "s.db") == read(tmp_path / "h.db")
    assert sh.update(tmp_path / "s.db", root, *RULES, seed=seed)["days_seeded"] == 0


def test_counts_made_under_another_rule_are_dropped(tmp_path, monkeypatch):
    _archive(tmp_path / "arch", DAY, _climbs(4))
    _update(tmp_path)
    monkeypatch.setattr(sh, "RULE", sh.RULE + 1)
    assert _update(tmp_path)["days_added"] == 1
    assert sh.stats(tmp_path / "h.db")["climbs"] == 4


def _map(tmp_path, lat=LAT, lon=LON):
    return sh.grid_term(tmp_path / "h.db", lat - GRID_RADIUS, lon - GRID_RADIUS,
                        GRID_RES, N, N).reshape(N, N)


def test_unknown_ground_says_nothing(tmp_path):
    assert not _map(tmp_path).any()                                  # no store at all
    _archive(tmp_path / "arch", DAY, _climbs(4))
    _update(tmp_path)
    assert not _map(tmp_path, lat=20.0).any()                        # nobody ever here


def test_climbs_raise_the_map_where_they_were_and_sinks_lower_it(tmp_path):
    north, east = LAT + 0.025, LON + 0.025
    _archive(tmp_path / "arch", DAY, _climbs(6, lat=north, lon=east)
             + [(f"s{i}", LAT - 0.025, LON - 0.025, 1500.0, -1.5, 0) for i in range(9)])
    _update(tmp_path)
    m = _map(tmp_path)
    r, c = np.unravel_index(m.argmax(), m.shape)
    assert abs(r - (north - LAT + GRID_RADIUS) / GRID_RES) <= 3      # north up, east right,
    assert abs(c - (east - LON + GRID_RADIUS) / GRID_RES) <= 3       # within the square's size
    assert m.max() > 0.1 and m[N // 4, N // 4] < -0.05


def test_the_term_is_the_formula_measured(tmp_path):
    """At a square's own centre the kernel is 1, so the votes enter whole."""
    _archive(tmp_path / "arch", DAY, _climbs(5) + [("s", LAT, LON, 1500.0, -1.5, 0)])
    _update(tmp_path)
    got = sh.grid_term(tmp_path / "h.db", LAT, LON, GRID_RES, 1, 1)[0]
    k, p = sh.PRIOR_VOTES, sh.PRIOR_CLIMB
    h = np.log((5 + k * p) / (1 + k * (1 - p))) - np.log(p / (1 - p))
    assert got == pytest.approx(h * sum(w for _, w in sh.SCALES), rel=1e-6)


def test_a_map_across_the_date_line_or_a_pole_still_answers(tmp_path):
    _archive(tmp_path / "arch", DAY, _climbs(1))
    _update(tmp_path)
    for lat, lon in ((-17.0, 179.99), (-17.0, -179.99), (89.99, 0.0), (-89.99, 0.0)):
        assert np.isfinite(_map(tmp_path, lat, lon)).all()


async def test_the_map_is_drawn_without_history_when_it_cannot_be_read(tmp_path):
    config.SITE_HISTORY_DB.write_bytes(b"this is not a database")
    assert not main._site_term(LAT, LON, 5, 5).any()


async def test_the_hourly_job_counts_what_the_archive_has_just_written(tmp_path):
    _archive(config.ARCHIVE_DIR, DAY, _climbs(6))
    await main._site_history_job()
    s = (await main.training_status())["site_history"]
    assert (s["days"], s["climbs"]) == (1, 6)
    assert main._site_term(LAT - GRID_RADIUS, LON - GRID_RADIUS, N, N).max() > 0.1
