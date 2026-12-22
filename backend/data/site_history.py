"""
Where gliders have climbed before, and where they only sank.

The model scores the weather and the shape of the ground.  This adds the one
thing neither can say: what aircraft actually found at a spot on earlier days.

**The count.**  One vote per aircraft, per ~200 m square, per day: a climb if
it climbed there at all that day, a sink if it only sank flying straight — the
two halves of the training label.  A day is counted once, when the beacon
archive has written it, and the counts outlive the beacons.

**The number.**  grid_term() returns log-odds for every cell of a map, which
ThermalModel.predict adds to the model's own:

    0.075 * h(200 m) + 0.10 * h(1000 m)
    h(s) = ln((climbs + K p) / (sinks + K (1 - p))) - ln(p / (1 - p))

climbs and sinks are the votes around the cell under a Gaussian of width s.
Where nobody has flown h is exactly 0: unknown, never "bad".

**Why votes start FLOOR_M above the lowest point flown.**  44% of "sinking"
beacons belong to an aircraft that lands within 15 minutes.  Those mark where
the airfield is, not where the air is dead, and approaches are flown with the
airbrakes out.  Counted from 200 m above the ground, most of what the history
added came from beside airfields.  Climbs and sinks share the floor, so
neither side is favoured, and it is measured from the lowest labelled beacon
of that 0.1-degree square that day, so it needs no elevation lookup.

**Measured 22 Dec 2026**, weights fitted on the archive to 5 Nov, both
aircraft of a pair at least 500 m up, against hill position alone: +0.007
[+0.005, +0.009] within a map; +0.005 [+0.002, +0.007] more than 2 km from any
landing field.  On live forecasts of 17 Nov - 22 Dec: +0.005 [+0.001, +0.009].

The image ships a seed (config.SITE_HISTORY_SEED), built from the 52 archived
days the weights were measured with; the live node's own archive starts later.
Rebuild it from backend/ with `python -m data.site_history`.
"""

from __future__ import annotations

import logging
import math
import sqlite3
import threading
import time
from pathlib import Path

import numpy as np

from data import archive

log = logging.getLogger(__name__)

# --- The rule: change any of these and bump RULE, or old and new votes mix ----
RULE = 1
PER_DEG = 500                 # squares per degree: 0.002 deg, ~223 m north-south
FLOOR_M = 300.0               # votes count from here above the day's lowest point
MIN_ALT_M, MAX_ALT_M = -100.0, 15_000.0   # the feed's plausible range (_admit)

# --- What the map makes of the counts -----------------------------------------
SCALES = ((200.0, 0.075), (1000.0, 0.10))  # (Gaussian width in metres, weight)
PRIOR_CLIMB = 0.15            # climb share of all votes, so "average" is 0
PRIOR_VOTES = 3.0             # votes of doubt before a spot's own record counts

_TILE = 50                    # squares per side of a 0.1-degree tile
_IN_TILE = _TILE * _TILE
_TILE_COLS = 3600
_SPAN = 1801 * _TILE_COLS * _IN_TILE       # more than any square's number
_SQUARE_M = 111_320.0 / PER_DEG
_SLICE = 100_000              # beacons decoded at a time

# Numbered tile by tile, so one map's squares sit together on disk: reading a
# window is one short range per row of tiles.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS squares (
    square INTEGER PRIMARY KEY,
    climbs INTEGER NOT NULL,
    sinks  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS days (
    day    TEXT PRIMARY KEY,
    climbs INTEGER NOT NULL,
    sinks  INTEGER NOT NULL,
    source TEXT NOT NULL
);
"""

_update_lock = threading.Lock()


# --- Counting -----------------------------------------------------------------
def _number(row: np.ndarray, col: np.ndarray) -> np.ndarray:
    """One integer per square, from its row (from 90 S) and column (from 180 W)."""
    tile = (row // _TILE) * _TILE_COLS + col // _TILE
    return tile * _IN_TILE + (row % _TILE) * _TILE + col % _TILE


def _by_square(path: Path, ac_types, pos_min_vario: float, neg_max_vario: float):
    """
    The highest point each aircraft sank and climbed at in each square of a day.

    Yields (vote, top, tile, low) for one slice of the file at a time: `vote`
    numbers an aircraft and square, `top` is (highest sinking, highest
    climbing) per vote, `low` the lowest beacon per tile.  The floor is only
    known once the whole day has been read, and these are all it needs.
    """
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    known: dict[str, int] = {}
    with pq.ParquetFile(path) as day:
        for b in day.iter_batches(_SLICE, use_threads=False, columns=[
                "id", "lat", "lon", "alt", "vario", "circling", "ac_type", "under_tow"]):
            f = pc.field
            climb = (f("circling") == 1) & (f("vario") > pos_min_vario)
            sink = (f("circling") == 0) & (f("vario") < neg_max_vario)
            b = b.filter((climb | sink) & f("ac_type").isin(list(ac_types)) & (f("under_tow") == 0)
                         & (f("alt") > MIN_ALT_M) & (f("alt") < MAX_ALT_M))
            if b.num_rows == 0:
                continue
            lat, lon, alt = (b.column(c).to_numpy().astype(float) for c in ("lat", "lon", "alt"))
            climbed = b.column("circling").to_numpy().astype(np.int64)
            ids = b.column("id").dictionary_encode()
            who = np.array([known.setdefault(i, len(known)) for i in ids.dictionary.to_pylist()],
                           dtype=np.int64)[ids.indices.to_numpy()]

            row = np.floor(lat * PER_DEG).astype(np.int64) + 90 * PER_DEG
            col = (np.floor(lon * PER_DEG).astype(np.int64) + 180 * PER_DEG) % (360 * PER_DEG)
            square = _number(row, col)
            vote, at = np.unique(who * _SPAN + square, return_inverse=True)
            top = np.full((2, len(vote)), -np.inf)
            np.maximum.at(top, (climbed, at), alt)
            tile, at = np.unique(square // _IN_TILE, return_inverse=True)
            low = np.full(len(tile), np.inf)
            np.minimum.at(low, at, alt)
            yield vote, top, tile, low
    pa.default_memory_pool().release_unused()    # or it keeps ~100 MB for next time


def day_votes(path: Path, ac_types, pos_min_vario: float,
              neg_max_vario: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    (squares, climbs, sinks) of one archived day, squares ascending.

    Never holds the day: a busy one is 8M beacons, and counting it whole took
    1.2 GB, more than the live node has to spare.  This way it is ~80 MB of
    data, ~170 MB with what the allocator holds on to.
    """
    slices = list(_by_square(path, ac_types, pos_min_vario, neg_max_vario))
    if not slices:
        none = np.zeros(0, dtype=np.int64)
        return none, none, none
    vote, top, tile, low = (np.concatenate(part, axis=-1) for part in zip(*slices))

    tiles, at = np.unique(tile, return_inverse=True)
    lowest = np.full(len(tiles), np.inf)
    np.minimum.at(lowest, at, low)
    ground = lowest[np.searchsorted(tiles, vote % _SPAN // _IN_TILE)]
    sank, climbed = top - ground >= FLOOR_M

    # One vote per aircraft and square: any climb outweighs its sinks there.
    up = sank | climbed
    vote, at = np.unique(vote[up], return_inverse=True)
    won = np.zeros(len(vote), dtype=bool)
    won[at[climbed[up]]] = True
    squares, at = np.unique(vote % _SPAN, return_inverse=True)
    climbs = np.bincount(at[won], minlength=len(squares))
    return squares, climbs, np.bincount(at, minlength=len(squares)) - climbs


def connect(path: Path | str) -> sqlite3.Connection:
    """Open for writing; counts made under another rule are dropped."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=30)
    con.execute("PRAGMA journal_mode=WAL")       # a day being added never blocks a map
    if con.execute("PRAGMA user_version").fetchone()[0] not in (0, RULE):
        log.warning("[history] counted under another rule: starting again")
        con.executescript("DROP TABLE IF EXISTS squares; DROP TABLE IF EXISTS days;")
    con.executescript(_SCHEMA + f"PRAGMA user_version = {RULE};")
    return con


def _pairs(*columns, step: int = 50_000):
    """Rows for executemany, turned into Python objects a slice at a time."""
    for i in range(0, len(columns[0]), step):
        yield from zip(*(c[i:i + step].tolist() for c in columns))


def add_day(con: sqlite3.Connection, day: str, squares, climbs, sinks,
            source: str = "archive") -> None:
    """Count one day, whole or not at all.  A day already counted raises."""
    with con:
        con.execute("INSERT INTO days VALUES (?,?,?,?)",
                    (day, int(climbs.sum()), int(sinks.sum()), source))
        con.executemany(
            "INSERT INTO squares VALUES (?,?,?) ON CONFLICT(square) DO UPDATE SET "
            "climbs = climbs + excluded.climbs, sinks = sinks + excluded.sinks",
            _pairs(squares, climbs, sinks))


def import_seed(con: sqlite3.Connection, seed: Path) -> int:
    """Fill an empty store from the file that ships with the image.  Days taken."""
    with np.load(seed, allow_pickle=False) as z:
        if int(z["rule"]) != RULE:
            log.warning(f"[history] seed uses rule {int(z['rule'])}, not {RULE}: ignored")
            return 0
        squares = np.cumsum(z["gap"])
        climbs, sinks = z["climbs"], z["sinks"]
        days = [(str(d), int(c), int(s), "seed")
                for d, c, s in zip(z["days"], z["day_climbs"], z["day_sinks"])]
    with con:
        con.executemany("INSERT INTO days VALUES (?,?,?,?)", days)
        con.executemany("INSERT INTO squares VALUES (?,?,?)", _pairs(squares, climbs, sinks))
    return len(days)


def update(db_path: Path, archive_root: Path, ac_types, pos_min_vario: float,
           neg_max_vario: float, seed: Path | None = None, budget_s: float = 120) -> dict:
    """
    Count every archived day not counted yet, newest first.  Sync: use a thread.

    Stops at budget_s and carries on next time.  A day that cannot be read is
    logged and tried again, and holds up no other.
    """
    if not _update_lock.acquire(blocking=False):
        return {"days_added": 0, "days_left": 0, "days_seeded": 0}
    con = None
    try:
        t0 = time.monotonic()
        con = connect(db_path)
        seeded = 0
        if seed is not None and Path(seed).exists() \
                and con.execute("SELECT 1 FROM days LIMIT 1").fetchone() is None:
            seeded = import_seed(con, Path(seed))
        counted = {d for d, in con.execute("SELECT day FROM days")}
        archived = archive.archived_days(archive_root) if archive.available() else ()
        todo = sorted((d for d in archived if d.isoformat() not in counted), reverse=True)
        added = tried = 0
        for day in todo:
            if time.monotonic() - t0 > budget_s:
                break
            tried += 1
            try:
                add_day(con, day.isoformat(), *day_votes(
                    archive.day_path(archive_root, day), ac_types, pos_min_vario, neg_max_vario))
                added += 1
            except Exception as exc:
                log.warning(f"[history] {day}: {type(exc).__name__}: {exc}")
        return {"days_added": added, "days_left": len(todo) - tried, "days_seeded": seeded}
    finally:
        if con is not None:
            con.close()
        _update_lock.release()


# --- Reading ------------------------------------------------------------------
def _window(con: sqlite3.Connection, r0: int, r1: int, c0: int, c1: int):
    """Climbs and sinks of rows r0..r1 and columns c0..c1, as two dense arrays."""
    out = np.zeros((2, r1 - r0 + 1, c1 - c0 + 1))
    for tr in range(r0 // _TILE, r1 // _TILE + 1):
        got = con.execute(
            "SELECT square, climbs, sinks FROM squares WHERE square BETWEEN ? AND ?",
            ((tr * _TILE_COLS + c0 // _TILE) * _IN_TILE,
             (tr * _TILE_COLS + c1 // _TILE + 1) * _IN_TILE - 1)).fetchall()
        if not got:
            continue
        a = np.array(got, dtype=np.int64)
        tile, inside = a[:, 0] // _IN_TILE, a[:, 0] % _IN_TILE
        r = (tile // _TILE_COLS) * _TILE + inside // _TILE - r0
        c = (tile % _TILE_COLS) * _TILE + inside % _TILE - c0
        ok = (r >= 0) & (r < out.shape[1]) & (c >= 0) & (c < out.shape[2])
        out[0, r[ok], c[ok]], out[1, r[ok], c[ok]] = a[ok, 1], a[ok, 2]
    return out


def _weights(at: np.ndarray, first: int, last: int, metres: float, width: float) -> np.ndarray:
    """Gaussian weight of squares first..last at each position, cut at 3 widths."""
    d = (at[:, None] - (np.arange(first, last + 1) + 0.5)) * metres
    return np.where(np.abs(d) <= 3 * width, np.exp(-0.5 * (d / width) ** 2), 0.0)


def grid_term(db_path: Path, lat0: float, lon0: float, res: float,
              rows: int, cols: int) -> np.ndarray:
    """
    Log-odds per map cell from past flights, row by row like the heatmap.

    Cell (r, c) is at (lat0 + r*res, lon0 + c*res).  All zeros while there is
    nothing counted.  ~5 ms: the smoothing is two small matrix products, so
    nothing is cached.
    """
    if not Path(db_path).exists():
        return np.zeros(rows * cols)
    y = (lat0 + np.arange(rows) * res + 90) * PER_DEG
    x = (lon0 + np.arange(cols) * res + 180) * PER_DEG
    north = _SQUARE_M
    east = _SQUARE_M * max(math.cos(math.radians(lat0 + rows * res / 2)), 0.1)
    reach = 3 * max(w for w, _ in SCALES)
    r0, r1 = max(0, int(y[0] - reach / north)), int(y[-1] + reach / north)
    c0 = max(0, int(x[0] - reach / east))
    c1 = min(360 * PER_DEG - 1, int(x[-1] + reach / east))
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
    try:
        climbs, sinks = _window(con, r0, r1, c0, c1)
    finally:
        con.close()
    term = np.zeros((rows, cols))
    for width, weight in SCALES:
        wy, wx = _weights(y, r0, r1, north, width), _weights(x, c0, c1, east, width)
        up = wy @ climbs @ wx.T + PRIOR_VOTES * PRIOR_CLIMB
        down = wy @ sinks @ wx.T + PRIOR_VOTES * (1 - PRIOR_CLIMB)
        term += weight * (np.log(up / down) - math.log(PRIOR_CLIMB / (1 - PRIOR_CLIMB)))
    return term.ravel()


def stats(db_path: Path) -> dict:
    """Coverage and size, for /training/status.  Never counts the big table."""
    if not Path(db_path).exists():
        return {"days": 0}
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
    try:
        n, first, last, climbs, sinks = con.execute(
            "SELECT COUNT(*), MIN(day), MAX(day), SUM(climbs), SUM(sinks) FROM days").fetchone()
    finally:
        con.close()
    return {"days": n, "first_day": first, "last_day": last, "climbs": climbs,
            "sinks": sinks, "bytes": Path(db_path).stat().st_size}


# --- Building the seed ----------------------------------------------------------
def build_seed(archive_root: Path, out: Path, ac_types, pos_min_vario: float,
               neg_max_vario: float) -> dict:
    """Count every archived day into one compact file for the image."""
    days = sorted(archive.archived_days(archive_root))
    votes = [day_votes(archive.day_path(archive_root, d), ac_types, pos_min_vario, neg_max_vario)
             for d in days]
    squares, at = np.unique(np.concatenate([v[0] for v in votes]), return_inverse=True)
    climbs, sinks = (np.bincount(at, weights=np.concatenate([v[k] for v in votes])).astype(np.uint16)
                     for k in (1, 2))
    np.savez_compressed(          # gaps, not numbers: they compress to a third
        out, rule=RULE, gap=np.diff(squares, prepend=0),
        climbs=climbs, sinks=sinks, days=np.array([d.isoformat() for d in days]),
        day_climbs=np.array([v[1].sum() for v in votes]),
        day_sinks=np.array([v[2].sum() for v in votes]))
    return {"days": len(days), "squares": len(squares), "climbs": int(climbs.sum()),
            "sinks": int(sinks.sum()), "bytes": Path(out).stat().st_size}


if __name__ == "__main__":
    import config
    from data.ogn_client import SOARING_AC_TYPES
    from models.thermal_model import _NEGATIVE_MAX_VARIO, _POSITIVE_MIN_VARIO
    print(build_seed(config.ARCHIVE_DIR, config.SITE_HISTORY_SEED, SOARING_AC_TYPES,
                     _POSITIVE_MIN_VARIO, _NEGATIVE_MAX_VARIO))
