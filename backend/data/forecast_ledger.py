"""
Forecast ledger: write a forecast down before its time, score it after.

Why this exists
---------------
The offline benchmark (evaluation/) scores the model given the weather that
actually happened at each sample.  That measures where, inside one hour and one
patch of ground, the model puts the lift.  It never asks whether a map issued
two hours ahead came true, and it cannot: the meteo columns are constant across
a grid, so a wrong weather forecast leaves the within-grid ranking almost
untouched while making the map wrong about whether there is lift at all.  The
only way to know how skill falls with the horizon is to issue forecasts, keep
them, and check them against what gliders later did.  That is this file.

The cycle
---------
1. **Issue** (every LEDGER_ISSUE_EVERY_MIN): for each site and each horizon in
   LEDGER_HORIZONS_MIN, build the exact map /predict would serve and write it
   here with everything needed to judge it later — model version, the weather
   it was given, whether that weather was the synthetic fallback, how much of
   the live thermals were blended in, and where gliders were circling at issue
   time (the persistence baseline).
2. **Wait** until the target time plus the match window has passed.
3. **Score** against the beacons logged around the target time, with rules
   fixed in this file and versioned (RULES_VERSION).  A forecast gets exactly
   one of four statuses:

   * ``supported``     at least half of the observed climbs fell in the map's
                       top HOTSPOT_FRAC of cells
   * ``contradicted``  climbs were observed but mostly outside the hotspots,
                       or only sink was observed and some of it inside them
   * ``unverifiable``  not enough soaring traffic to say either way
   * ``excluded``      the forecast or the observation is not fit to judge:
                       synthetic weather, a feed outage, or the beacons for the
                       window are in neither the hot DB nor the Parquet archive
                       (a window the hot DB has purged is read from the archive)

   Nobody flying somewhere is not evidence of no thermal, which is why
   ``unverifiable`` exists and why it is reported, not dropped.

Integrity
---------
Forecast rows cannot be updated or deleted — SQLite triggers refuse it — so a
forecast cannot be quietly improved after its outcome is known.  Outcomes live
in their own table.  Grids are the only thing ever pruned (after
LEDGER_GRID_KEEP_DAYS), and never for a forecast that came true: those are the
gallery.

What a single "supported" means
-------------------------------
Little on its own.  With one observed climb, a map with no skill at all lands it
in the top 20% one time in five.  The horizon summary therefore reports, per
horizon, a within-forecast pairwise score with a bootstrap interval for the
served map, the model alone, "terrain" (hill position and past flights, no
model) and persistence, plus the hotspot hit rate against its chance level.
Examples are for showing; the summary is the claim.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import sqlite3
import uuid
import weakref
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from data import archive

log = logging.getLogger(__name__)

# --- Rules: change any of these and bump RULES_VERSION ------------------------
RULES_VERSION = 1
POOL = 4                     # fine cells per stored cell side: 50 m -> ~200 m
MATCH_WINDOW_MIN = 10        # beacons within +/- this of the target time count
SETTLE_MIN = 5               # beacons are batch-written; let the last batch land
HOTSPOT_FRAC = 0.20          # "the map said here": its top 20% of cells
SUPPORT_SHARE = 0.5          # share of observed climbs that must be in hotspots
MIN_NEG_IN_HOTSPOT = 2       # sink-only forecasts need this much sink in hotspots
MIN_AGL = 200.0              # same floor as training (_MIN_SAMPLE_AGL)
MAX_AGL = 3000.0             # above this a climb is rarely a thermal
MAX_UNITS_STORED = 300       # per forecast, to keep outcome rows small


# --- Storage ------------------------------------------------------------------
_SCHEMA = """
CREATE TABLE IF NOT EXISTS forecasts (
    id             INTEGER PRIMARY KEY,
    issued_at      TEXT NOT NULL,
    target_at      TEXT NOT NULL,
    horizon_min    INTEGER NOT NULL,
    site           TEXT NOT NULL,
    lat            REAL NOT NULL,
    lon            REAL NOT NULL,
    grid_lat       REAL NOT NULL,
    grid_lon       REAL NOT NULL,
    radius         REAL NOT NULL,
    grid_res       REAL NOT NULL,
    rows           INTEGER NOT NULL,
    cols           INTEGER NOT NULL,
    alt_amsl       REAL NOT NULL,
    alt_agl        REAL NOT NULL,
    model_version  TEXT NOT NULL,
    meteo_fallback INTEGER NOT NULL,
    no_insolation  INTEGER NOT NULL,
    fusion_weight  REAL NOT NULL,
    peak           REAL NOT NULL,
    meteo          TEXT NOT NULL,
    thermals       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fc_target  ON forecasts(target_at);
CREATE INDEX IF NOT EXISTS idx_fc_horizon ON forecasts(horizon_min, target_at);

CREATE TRIGGER IF NOT EXISTS forecasts_no_update BEFORE UPDATE ON forecasts
BEGIN SELECT RAISE(ABORT, 'forecasts are immutable'); END;
CREATE TRIGGER IF NOT EXISTS forecasts_no_delete BEFORE DELETE ON forecasts
BEGIN SELECT RAISE(ABORT, 'forecasts are immutable'); END;

CREATE TABLE IF NOT EXISTS grids (
    forecast_id INTEGER PRIMARY KEY REFERENCES forecasts(id),
    prow        INTEGER NOT NULL,
    pcol        INTEGER NOT NULL,
    served      BLOB NOT NULL,
    model       BLOB NOT NULL,
    terrain     BLOB NOT NULL,
    elev        BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS outcomes (
    forecast_id   INTEGER PRIMARY KEY REFERENCES forecasts(id),
    scored_at     TEXT NOT NULL,
    rules_version INTEGER NOT NULL,
    status        TEXT NOT NULL,
    reason        TEXT,
    metrics       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_out_status ON outcomes(status);
"""


# How a forecast's percentages were made: the model's SERVED_TRANSFORM and the
# (a, b) of its last step (NULL on the physics fallback, which is not
# corrected).  data/calibration.py fits on them.  Added to an existing table,
# which the triggers allow: older rows read NULL, and an older image after a
# rollback simply does not write them.
_ADDED = (("transform", "TEXT"), ("cal_a", "REAL"), ("cal_b", "REAL"))


def connect(path: Path | str) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=30)
    con.executescript(_SCHEMA)
    have = {r[1] for r in con.execute("PRAGMA table_info(forecasts)")}
    for name, kind in _ADDED:
        if name not in have:
            try:
                con.execute(f"ALTER TABLE forecasts ADD COLUMN {name} {kind}")
            except sqlite3.OperationalError as exc:     # another job got there first
                if "duplicate column" not in str(exc):
                    raise
    return con


def _iso(dt: datetime) -> str:
    # Microseconds always, so string order is time order — the beacon DB writes
    # datetime.isoformat(), which includes them whenever they are non-zero.
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")


def pool(arr: np.ndarray, f: int = POOL) -> np.ndarray:
    """Block mean over f x f cells, edge-padded so 201 cells pool to 51."""
    r, c = arr.shape
    pr, pc = (-r) % f, (-c) % f
    a = np.pad(arr.astype(float), ((0, pr), (0, pc)), mode="edge")
    return a.reshape(a.shape[0] // f, f, a.shape[1] // f, f).mean(axis=(1, 3))


def _enc_prob(a: np.ndarray) -> bytes:
    return zlib.compress(np.clip(np.rint(np.asarray(a) * 255), 0, 255).astype(np.uint8).tobytes())


def _dec_prob(b: bytes, shape) -> np.ndarray:
    return np.frombuffer(zlib.decompress(b), dtype=np.uint8).reshape(shape) / 255.0


def _enc_elev(a: np.ndarray) -> bytes:
    return zlib.compress(np.rint(np.asarray(a)).astype(np.int16).tobytes())


def _dec_elev(b: bytes, shape) -> np.ndarray:
    return np.frombuffer(zlib.decompress(b), dtype=np.int16).reshape(shape).astype(float)


# The model hashed last, and its version.  The model itself, held weakly so that a
# retired one can go, and never its id: Python gives a freed object's id to a
# later one.  Until 22 Dec 2026 the id was compared, and a model promoted two
# refits after the last hash was filed under that hash.
_version_cache: tuple[weakref.ref, str] | None = None


def model_version(model) -> str:
    """Short content hash of the serving booster, or 'physics' without one.

    Hashing is ~10 ms for a 1 MB booster and is cached on object identity: a
    promotion replaces the object, so a new model always gets a new hash.

    The model's SERVED_TRANSFORM goes into the hash too: the same booster draws
    a different map once what is added to it changes, and a forecast's version
    has to say which.
    """
    global _version_cache
    clf = getattr(model, "model", None)
    if clf is None:
        return "physics"
    if _version_cache and _version_cache[0]() is clf:
        return _version_cache[1]
    try:
        raw = bytes(clf.get_booster().save_raw("json"))
        tag = str(getattr(model, "SERVED_TRANSFORM", "")).encode()
        v = hashlib.sha1(raw + tag).hexdigest()[:12]
    except Exception:
        v = f"obj{uuid.uuid4().hex[:12]}"       # a name no other model will get
    _version_cache = (weakref.ref(clf), v)
    return v


# --- Issue --------------------------------------------------------------------
def choose_sites(gliders: list[dict], fixed: list[tuple[str, float, float]],
                 k: int, min_aircraft: int, evidence) -> list[tuple[str, float, float]]:
    """Fixed sites plus the k busiest 0.1-degree cells right now.

    Busy means distinct soaring aircraft airborne at issue time — known before
    the target, so choosing on it cannot leak the outcome.  A dynamic cell that
    duplicates a fixed site's cell is dropped.
    """
    def cell(lat, lon):
        return (math.floor(lat * 10), math.floor(lon * 10))

    counts: dict[tuple[int, int], set] = {}
    for g in gliders:
        if not evidence(g):
            continue
        airborne = g.get("circling") or (g.get("speed_kmh") or 0) > 30
        if not airborne:
            continue
        counts.setdefault(cell(g["lat"], g["lon"]), set()).add(g.get("id"))
    taken = {cell(lat, lon) for _, lat, lon in fixed}
    ranked = sorted(((len(ids), c) for c, ids in counts.items()
                     if len(ids) >= min_aircraft and c not in taken), reverse=True)
    dynamic = [(f"dyn:{(c[0] + 0.5) / 10:.2f},{(c[1] + 0.5) / 10:.2f}",
                (c[0] + 0.5) / 10, (c[1] + 0.5) / 10) for _, c in ranked[:k]]
    return list(fixed) + dynamic


def record_forecast(con: sqlite3.Connection, site: str, lat: float, lon: float,
                    horizon_min: int, p: dict, place: np.ndarray | None,
                    version: str, thermals: list[dict], grid_res: float,
                    transform: str | None = None) -> int:
    """
    Write one forecast (from main.compute_prediction) and its pooled grids.

    place is the map with no model and no weather in it, 0 to 1 per cell: hill
    position and past flights.  It is the "terrain" baseline in every summary
    (until 22 Dec 2026 that was the hand-written terrain formula).
    """
    rows, cols = p["rows"], p["cols"]
    served = pool(np.asarray(p["heatmap"], float).reshape(rows, cols))
    model_only = pool(np.asarray(p["model_heatmap"], float).reshape(rows, cols))
    terr = (pool(np.asarray(place, float).reshape(rows, cols))
            if place is not None else np.zeros_like(served))
    elev = pool(np.asarray(p["terrain"], float))
    m = p["meteo"]
    meteo = {k: (round(float(v), 3) if isinstance(v, (int, float)) else v)
             for k, v in m.items()}
    cal_a, cal_b = p["correction"] or (None, None)
    cur = con.execute(
        """INSERT INTO forecasts (issued_at, target_at, horizon_min, site, lat, lon,
               grid_lat, grid_lon, radius, grid_res, rows, cols, alt_amsl, alt_agl,
               model_version, meteo_fallback, no_insolation, fusion_weight, peak,
               meteo, thermals, transform, cal_a, cal_b)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (_iso(p["issued_at"]), _iso(p["target_at"]), int(horizon_min), site, lat, lon,
         p["grid_lat"], p["grid_lon"], p["radius"], grid_res, rows, cols,
         float(p["alt_amsl"]), float(p["alt_amsl"] - p["terrain_mean"]),
         version, int(bool(p["meteo_fallback"])), int(bool(p["no_insolation"])),
         float(p["fusion_weight"]), float(np.max(served)) if served.size else 0.0,
         json.dumps(meteo), json.dumps(thermals), transform, cal_a, cal_b),
    )
    fid = cur.lastrowid
    con.execute(
        "INSERT INTO grids (forecast_id, prow, pcol, served, model, terrain, elev) "
        "VALUES (?,?,?,?,?,?,?)",
        (fid, served.shape[0], served.shape[1], _enc_prob(served),
         _enc_prob(model_only), _enc_prob(np.clip(terr, 0, 1)), _enc_elev(elev)),
    )
    con.commit()
    return fid


def prune_grids(con: sqlite3.Connection, keep_days: int, now: datetime | None = None) -> int:
    """Drop grids past keep_days, except for forecasts that came true."""
    now = now or datetime.now(timezone.utc)
    cutoff = _iso(now - timedelta(days=keep_days))
    cur = con.execute(
        """DELETE FROM grids WHERE forecast_id IN (
               SELECT f.id FROM forecasts f LEFT JOIN outcomes o ON o.forecast_id = f.id
               WHERE f.target_at < ? AND (o.status IS NULL OR o.status != 'supported'))""",
        (cutoff,),
    )
    con.commit()
    return cur.rowcount


# --- Score --------------------------------------------------------------------
def _percentile_of(values: np.ndarray, grid: np.ndarray) -> np.ndarray:
    """Mid-rank percentile of each value within the grid, 0..1."""
    flat = np.sort(grid.ravel())
    lo = np.searchsorted(flat, values, side="left")
    hi = np.searchsorted(flat, values, side="right")
    return (lo + hi) / 2.0 / flat.size


def _haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def build_units(fc: dict, grids: dict, beacons: list[tuple], label_for) -> list[dict]:
    """Turn beacons into scoring units: one per (aircraft, stored cell).

    A glider circling in one thermal reports dozens of times; counting each
    report would let a single climb outvote a dozen independent ones.  So
    every aircraft contributes at most one unit per ~200 m cell, positive if it
    climbed there at all.
    """
    rows, cols = fc["rows"], fc["cols"]
    lat0 = fc["grid_lat"] - fc["radius"]
    lon0 = fc["grid_lon"] - fc["radius"]
    res = fc["grid_res"]
    elev = grids["elev"]
    pr, pc = elev.shape
    units: dict[tuple, dict] = {}
    for gid, lat, lon, alt, vario, circling in beacons:
        r = (lat - lat0) / res
        c = (lon - lon0) / res
        if not (-0.5 <= r <= rows - 0.5 and -0.5 <= c <= cols - 0.5):
            continue
        label = label_for(bool(circling), float(vario))
        if label is None:
            continue
        i = min(pr - 1, max(0, int(round(r)) // POOL))
        j = min(pc - 1, max(0, int(round(c)) // POOL))
        agl = alt - elev[i, j]
        if not (MIN_AGL <= agl <= MAX_AGL):
            continue
        key = (gid, i, j)
        u = units.get(key)
        if u is None:
            units[key] = {"id": gid, "i": i, "j": j, "label": label,
                          "lat": round(lat, 5), "lon": round(lon, 5), "agl": round(agl)}
        elif label > u["label"]:
            u.update(label=label, lat=round(lat, 5), lon=round(lon, 5), agl=round(agl))
    return list(units.values())


def score_forecast(fc: dict, grids: dict | None, units: list[dict]) -> tuple[str, str | None, dict]:
    """Status, reason and metrics for one forecast.  Pure: no I/O."""
    if fc["meteo_fallback"]:
        return "excluded", "meteo_fallback", {}
    if fc["no_insolation"]:
        return "excluded", "no_insolation", {}
    if grids is None:
        return "excluded", "grid_missing", {}

    served, model_g, terr = grids["served"], grids["model"], grids["terrain"]
    pr, pc = served.shape
    lat0 = fc["grid_lat"] - fc["radius"]
    lon0 = fc["grid_lon"] - fc["radius"]
    step = fc["grid_res"] * POOL
    thermals = fc["thermals"]

    rows_out = []
    for u in units:
        i, j = u["i"], u["j"]
        clat = lat0 + (i + 0.5) * step
        clon = lon0 + (j + 0.5) * step
        if thermals:
            d = float(np.min(_haversine_km(clat, clon,
                                           np.array([t["lat"] for t in thermals]),
                                           np.array([t["lon"] for t in thermals]))))
            persist = -d
        else:
            persist = 0.0
        rows_out.append([u["label"], float(served[i, j]), float(model_g[i, j]),
                         float(terr[i, j]), round(persist, 3), u["lat"], u["lon"],
                         u["agl"], u["id"]])

    labels = np.array([r[0] for r in rows_out], dtype=int)
    served_v = np.array([r[1] for r in rows_out], dtype=float)
    pct = _percentile_of(served_v, served) if len(served_v) else np.array([])
    hot = pct >= 1.0 - HOTSPOT_FRAC
    n_pos = int((labels == 1).sum())
    n_neg = int((labels == 0).sum())
    pos_hot = int((hot & (labels == 1)).sum())
    neg_hot = int((hot & (labels == 0)).sum())

    metrics = {
        "n_pos": n_pos, "n_neg": n_neg,
        "n_aircraft": len({r[8] for r in rows_out}),
        "pos_hot": pos_hot, "neg_hot": neg_hot,
        "hotspot_frac": HOTSPOT_FRAC,
        # label, served, model, terrain, persistence, lat, lon, agl, served pct
        "units": [r[:8] + [round(float(p), 3)] for r, p in
                  zip(rows_out[:MAX_UNITS_STORED], pct[:MAX_UNITS_STORED])],
    }
    if n_pos >= 1:
        if pos_hot / n_pos >= SUPPORT_SHARE:
            return "supported", None, metrics
        return "contradicted", "climbs_outside_hotspots", metrics
    if neg_hot >= MIN_NEG_IN_HOTSPOT:
        return "contradicted", "sink_in_hotspots", metrics
    return "unverifiable", "too_little_traffic", metrics


def _load_grids(con, fid: int) -> dict | None:
    row = con.execute("SELECT prow, pcol, served, model, terrain, elev FROM grids "
                      "WHERE forecast_id = ?", (fid,)).fetchone()
    if row is None:
        return None
    shape = (row[0], row[1])
    return {"served": _dec_prob(row[2], shape), "model": _dec_prob(row[3], shape),
            "terrain": _dec_prob(row[4], shape), "elev": _dec_elev(row[5], shape)}


_FC_COLS = ("id, issued_at, target_at, horizon_min, site, lat, lon, grid_lat, grid_lon, "
            "radius, grid_res, rows, cols, alt_amsl, alt_agl, model_version, "
            "meteo_fallback, no_insolation, fusion_weight, peak, meteo, thermals")


def _fc_dict(row) -> dict:
    keys = [k.strip() for k in _FC_COLS.split(",")]
    d = dict(zip(keys, row))
    d["meteo"] = json.loads(d["meteo"])
    d["thermals"] = json.loads(d["thermals"])
    return d


def _archive_observations(archive_root, windows: dict[str, tuple[datetime, datetime]],
                          soaring_types, pos_min_vario: float, neg_max_vario: float,
                          ) -> dict[str, tuple[bool, list[tuple]] | None]:
    """(alive, beacons) per target from the Parquet archive; None if unreadable.

    Grouped by the target's UTC day, so a backlog after an outage reads each
    day once and holds one day's labelable beacons at a time.
    """
    by_day: dict = {}
    for target, w in windows.items():
        by_day.setdefault(w[0].astimezone(timezone.utc).date(), []).append(target)
    out: dict[str, tuple[bool, list[tuple]] | None] = {}
    for day, targets in sorted(by_day.items()):
        try:
            res = archive.window_beacons(archive_root, [windows[t] for t in targets],
                                         soaring_types, pos_min_vario, neg_max_vario)
            out.update(zip(targets, res))
        except Exception as exc:
            log.warning(f"[ledger] archive unreadable for {day}: {exc}")
            out.update((t, None) for t in targets)
    return out


def score_due(ledger_path, beacon_db_path, soaring_types, label_for,
              pos_min_vario: float, neg_max_vario: float,
              now: datetime | None = None, limit: int = 500,
              archive_root=None) -> dict:
    """Score every forecast whose window has closed.  Sync: run in a thread.

    Forecasts sharing a target time share one beacon query, so the hot DB is
    read once per window rather than once per site and horizon.

    A window the hot DB no longer holds is read from the Parquet archive at
    `archive_root` when every day it touches is archived, so a forecast left
    unscored past the retention window (the app down, the job behind) is still
    judged.  Only a window neither holds is `no_observation_data`.  A window
    the archive cannot read is `archive_unreadable`, final like every outcome:
    left unscored it would come back first in every batch and hold up the rest.
    """
    now = now or datetime.now(timezone.utc)
    closed_before = _iso(now - timedelta(minutes=MATCH_WINDOW_MIN + SETTLE_MIN))
    con = connect(ledger_path)
    try:
        due = [_fc_dict(r) for r in con.execute(
            f"""SELECT {_FC_COLS} FROM forecasts f
                WHERE target_at < ? AND NOT EXISTS
                      (SELECT 1 FROM outcomes o WHERE o.forecast_id = f.id)
                ORDER BY target_at LIMIT ?""", (closed_before, limit))]
        if not due:
            return {"scored": 0}

        by_target: dict[str, list[dict]] = {}
        for fc in due:
            by_target.setdefault(fc["target_at"], []).append(fc)

        counts: dict[str, int] = {}
        hot_first = None
        db_ok = Path(beacon_db_path).exists()
        bcon = None
        if db_ok:
            bcon = sqlite3.connect(f"file:{beacon_db_path}?mode=ro", uri=True, timeout=30)
            first = bcon.execute("SELECT MIN(ts) FROM beacons").fetchone()[0]
            hot_first = first

        def _window(target):
            t = datetime.fromisoformat(target)
            return (t - timedelta(minutes=MATCH_WINDOW_MIN),
                    t + timedelta(minutes=MATCH_WINDOW_MIN))

        def _hot_covers(t0: str) -> bool:
            return bcon is not None and hot_first is not None and hot_first <= t0

        try:
            # Windows the hot DB has already purged, read from the archive in
            # one pass per day before the loop.
            cold: dict[str, tuple[bool, list[tuple]] | None] = {}
            if archive_root is not None and archive.available():
                days = archive.archived_days(archive_root)
                wanted = {}
                for target in by_target:
                    w = _window(target)
                    if (not _hot_covers(_iso(w[0]))
                            and archive.covers(archive_root, *w, days=days)):
                        wanted[target] = w
                if wanted:
                    cold = _archive_observations(archive_root, wanted, soaring_types,
                                                 pos_min_vario, neg_max_vario)
            placeholders = ",".join("?" * len(soaring_types))
            labelable = (f"((circling = 1 AND vario > {pos_min_vario}) OR "
                         f"(circling = 0 AND vario < {neg_max_vario}))")
            for target, fcs in by_target.items():
                w = _window(target)
                t0, t1 = _iso(w[0]), _iso(w[1])
                beacons, reason, source = [], None, None
                if target in cold:
                    source = "archive"
                    if cold[target] is None:
                        reason = "archive_unreadable"
                    else:
                        alive, beacons = cold[target]
                        if not alive:
                            reason = "feed_outage"
                elif not _hot_covers(t0):
                    reason = "no_observation_data"
                else:
                    alive = bcon.execute("SELECT 1 FROM beacons WHERE ts >= ? AND ts <= ? "
                                         "LIMIT 1", (t0, t1)).fetchone()
                    if alive is None:
                        reason = "feed_outage"
                    else:
                        beacons = bcon.execute(
                            f"""SELECT id, lat, lon, alt, vario, circling FROM beacons
                                WHERE ts >= ? AND ts <= ? AND ac_type IN ({placeholders})
                                  AND under_tow = 0 AND {labelable}""",
                            (t0, t1, *sorted(soaring_types))).fetchall()
                for fc in fcs:
                    if reason:
                        status, why, metrics = "excluded", reason, {}
                    else:
                        grids = _load_grids(con, fc["id"])
                        units = build_units(fc, grids, beacons, label_for) if grids else []
                        status, why, metrics = score_forecast(fc, grids, units)
                        if source:
                            metrics = {**metrics, "observed_from": source}
                    con.execute(
                        "INSERT INTO outcomes (forecast_id, scored_at, rules_version, "
                        "status, reason, metrics) VALUES (?,?,?,?,?,?)",
                        (fc["id"], _iso(now), RULES_VERSION, status, why,
                         json.dumps(metrics, separators=(",", ":"))))
                    counts[status] = counts.get(status, 0) + 1
                con.commit()
        finally:
            if bcon is not None:
                bcon.close()
        return {"scored": len(due), **counts}
    finally:
        con.close()


# --- Summarise ----------------------------------------------------------------
def _concordance(pos: np.ndarray, neg: np.ndarray) -> tuple[float, int]:
    """Pairs where a positive outranks a negative (ties half), and pair count.

    Mann-Whitney U: for each positive, the negatives below it and half of those
    level with it, which is what average ranks over ties come to.  Exact, since
    it only adds whole and half numbers.  Until December 2026 the ranks were
    averaged in a Python loop, which a month of forecasts ran 300 times over
    every unit of a horizon: /verification/summary took minutes.
    """
    neg = np.sort(neg)
    twice = neg.searchsorted(pos, "left") + neg.searchsorted(pos, "right")
    return float(twice.sum() / 2.0), int(pos.size * neg.size)


def _auc(labels: np.ndarray, scores: np.ndarray) -> float | None:
    c, n = _concordance(scores[labels == 1], scores[labels == 0])
    return c / n if n else None


def _ci(stat_fn, n_items: int, boot: int, rng) -> tuple[float | None, float | None]:
    if n_items < 2:
        return None, None
    vals = []
    for _ in range(boot):
        idx = rng.integers(0, n_items, n_items)
        v = stat_fn(idx)
        if v is not None:
            vals.append(v)
    if len(vals) < boot // 2:
        return None, None
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def _pooled_auc_ci(per_fc: list, boot: int, rng) -> tuple[float | None, float | None]:
    """
    Bootstrap interval of the pooled AUC, resampling whole forecasts.

    The same resamples as _ci(lambda idx: _auc(stack of per_fc[idx]), ...) and
    the same statistic, without re-stacking and re-sorting every unit each
    time: a resample that draws forecast f k times is that forecast's units at
    weight k, and a weighted Mann-Whitney over values sorted once is the AUC
    of the stacked copy (ties half).  The draws come from the same rng calls,
    so the interval is the one the stacking version gave.
    """
    n_fc = len(per_fc)
    if n_fc < 2:
        return None, None
    from scipy.sparse import csr_matrix
    lengths = np.array([len(a) for a in per_fc])
    allu = np.vstack(per_fc)
    labels = allu[:, 0]
    fc_of = np.repeat(np.arange(n_fc), lengths)
    uniq, inv = np.unique(allu[:, 1], return_inverse=True)
    # Units per (forecast, distinct value), positives and negatives apart, so a
    # resample's weighted counts per value are one sparse product with the
    # number of times each forecast was drawn.
    shape = (len(uniq), n_fc)
    P = csr_matrix((labels, (inv, fc_of)), shape=shape)
    N = csr_matrix((1.0 - labels, (inv, fc_of)), shape=shape)
    vals = []
    for _ in range(boot):
        idx = rng.integers(0, n_fc, n_fc)
        w = np.bincount(idx, minlength=n_fc).astype(float)
        pw, nw = P @ w, N @ w
        n = pw.sum() * nw.sum()
        if n:
            below = np.cumsum(nw) - nw
            vals.append(float(((pw * below).sum() + 0.5 * (pw * nw).sum()) / n))
    if len(vals) < boot // 2:
        return None, None
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


_RANKERS = {"served": 1, "model": 2, "terrain": 3, "persistence": 4}


# Outcomes read per query by the summary, ~2.6 KB each.
_SUMMARY_PAGE = 500


def _judged(con: sqlite3.Connection, since: str, horizon: int,
            until: str = "9999") -> tuple[dict, list, np.ndarray]:
    """
    One horizon's scored forecasts, as the numbers the scorecard is made of:
    how many had each status, the units of every judged one (one array each:
    label, then the _RANKERS columns), and their (n_pos, n_neg, pos_hot).

    A page at a time, keeping only those numbers.  The stored metrics decode to
    about eight times their size as Python objects, and every horizon's used to
    be decoded at once: by December 2026 that was over 1 GB for one request, in
    a container capped at 3.5.  Pages rather than one long cursor because an
    open read blocks the job that writes the next forecasts.
    """
    status_counts: dict[str, int] = {}
    units, tallies = [], []
    after = (since, 0)                      # ids start at 1, so target_at >= since
    while rows := con.execute(
            """SELECT f.target_at, f.id, o.status, o.metrics
               FROM forecasts f JOIN outcomes o ON o.forecast_id = f.id
               WHERE f.horizon_min = ? AND (f.target_at, f.id) > (?, ?)
                 AND f.target_at <= ?
               ORDER BY f.target_at, f.id LIMIT ?""",
            (horizon, *after, until, _SUMMARY_PAGE)).fetchall():
        after = rows[-1][:2]
        for _, _, status, metrics in rows:
            status_counts[status] = status_counts.get(status, 0) + 1
            if status not in ("supported", "contradicted", "unverifiable"):
                continue
            m = json.loads(metrics)
            if m.get("units"):
                units.append(np.array([x[:5] for x in m["units"]], dtype=float))
                tallies.append((m["n_pos"], m["n_neg"], m["pos_hot"]))
    return status_counts, units, np.array(tallies, dtype=int).reshape(-1, 3)


def horizon_summary(ledger_path, days: float = 30, boot: int = 1000,
                    now: datetime | None = None, seed: int = 0,
                    until: datetime | None = None) -> dict:
    """Per-horizon scorecard over the last `days` of scored forecasts.

    within_*  : pairwise score inside each forecast (does the map put climbs
                above sink on the same map), pooled over forecasts.  Where.
    pooled    : the served probability ranked across every unit of every
                forecast at that horizon.  Where *and* whether — this is the
                column a wrong weather forecast moves.
    hit_rate  : share of observed climbs inside the hotspots; chance is
                HOTSPOT_FRAC.
    Intervals are 95% bootstrap over forecasts, never over units, because the
    units of one forecast share its weather and are not independent.

    `until` bounds the window above, inclusive: the daily score history asks
    for one finished UTC day at a time.  Left out, nothing changes — `now` only
    sets where the window starts, and `issued` keeps counting forecasts still
    waiting for their target, as /verification/summary always has.
    """
    now = now or datetime.now(timezone.utc)
    since = _iso(now - timedelta(days=days))
    until = _iso(until) if until is not None else "9999"
    rng = np.random.default_rng(seed)
    con = connect(ledger_path)
    try:
        horizons = [h for (h,) in con.execute(
            "SELECT DISTINCT horizon_min FROM forecasts WHERE target_at >= ? "
            "AND target_at <= ? ORDER BY horizon_min", (since, until)).fetchall()]
        return {"days": days, "rules_version": RULES_VERSION, "hotspot_frac": HOTSPOT_FRAC,
                "horizons": [_horizon_row(con, since, h, boot, rng, until) for h in horizons]}
    finally:
        con.close()


def _horizon_row(con: sqlite3.Connection, since: str, h: int, boot: int, rng,
                 until: str = "9999") -> dict:
    """One line of the scorecard; its arrays are gone before the next is read.

    `until` is the inclusive upper bound horizon_summary passes for a past
    `now`; "9999" (any ISO time sorts below it) leaves the window open."""
    status_counts, judged, tallies = _judged(con, since, h, until)
    # Counted after the outcomes were read, so scored can never exceed issued.
    issued = con.execute("SELECT COUNT(*) FROM forecasts WHERE horizon_min = ? "
                         "AND target_at >= ? AND target_at <= ?",
                         (h, since, until)).fetchone()[0]
    row = {"horizon_min": h, "issued": issued, "scored": sum(status_counts.values()),
           "status": status_counts,
           "units_pos": int(tallies[:, 0].sum()),
           "units_neg": int(tallies[:, 1].sum()),
           "forecasts_with_units": len(judged)}

    # within-forecast concordance per ranker, from forecasts with climb and sink
    per = {name: [] for name in _RANKERS}
    for u in judged:
        pos, neg = u[u[:, 0] == 1], u[u[:, 0] == 0]
        if len(pos) and len(neg):
            for name, col in _RANKERS.items():
                per[name].append(_concordance(pos[:, col], neg[:, col]))
    for name in _RANKERS:
        if per[name]:
            arr = np.array(per[name])
            point = arr[:, 0].sum() / arr[:, 1].sum()
            lo, hi = _ci(lambda idx: arr[idx, 0].sum() / arr[idx, 1].sum(),
                         len(arr), boot, rng)
            row[f"within_{name}"] = {"value": round(point, 3),
                                     "lo": None if lo is None else round(lo, 3),
                                     "hi": None if hi is None else round(hi, 3),
                                     "forecasts": len(arr)}
        else:
            row[f"within_{name}"] = None

    # hotspot hit rate
    hits = tallies[tallies[:, 0] > 0][:, [2, 0]].astype(float)     # pos_hot, n_pos
    if hits.size:
        lo, hi = _ci(lambda idx: hits[idx, 0].sum() / hits[idx, 1].sum(),
                     len(hits), boot, rng)
        row["hit_rate"] = {"value": round(hits[:, 0].sum() / hits[:, 1].sum(), 3),
                           "lo": None if lo is None else round(lo, 3),
                           "hi": None if hi is None else round(hi, 3),
                           "chance": HOTSPOT_FRAC}
    else:
        row["hit_rate"] = None

    # pooled across forecasts (where + whether), Brier, base rate
    if judged:
        allu = np.vstack([u[:, :2] for u in judged])
        per_fc = np.split(allu, np.cumsum([len(u) for u in judged[:-1]]))
        judged.clear()                      # its other columns are done with
        labels, probs = allu[:, 0].astype(int), allu[:, 1]
        auc = _auc(labels, probs)
        lo, hi = _pooled_auc_ci(per_fc, min(boot, 300), rng)
        row["pooled_served"] = None if auc is None else {
            "value": round(auc, 3),
            "lo": None if lo is None else round(lo, 3),
            "hi": None if hi is None else round(hi, 3)}
        row["brier"] = round(float(np.mean((probs - labels) ** 2)), 4)
        row["base_rate"] = round(float(labels.mean()), 3)
        row["mean_forecast"] = round(float(probs.mean()), 3)
    else:
        row["pooled_served"] = row["brier"] = row["base_rate"] = row["mean_forecast"] = None
    return row


def examples(ledger_path, status: str = "supported", horizon_min: int | None = None,
             limit: int = 20) -> dict:
    """Most recent forecasts with a given status, with the denominator beside them."""
    con = connect(ledger_path)
    try:
        q = (f"SELECT {', '.join('f.' + c.strip() for c in _FC_COLS.split(','))}, "
             "o.status, o.reason, o.metrics, (g.forecast_id IS NOT NULL) "
             "FROM forecasts f JOIN outcomes o ON o.forecast_id = f.id "
             "LEFT JOIN grids g ON g.forecast_id = f.id WHERE o.status = ?")
        args: list = [status]
        if horizon_min is not None:
            q += " AND f.horizon_min = ?"
            args.append(horizon_min)
        q += " ORDER BY f.target_at DESC LIMIT ?"
        args.append(limit)
        items = []
        for r in con.execute(q, args).fetchall():
            fc = _fc_dict(r[:22])
            m = json.loads(r[24])
            items.append({k: fc[k] for k in ("id", "issued_at", "target_at", "horizon_min",
                                             "site", "grid_lat", "grid_lon", "model_version",
                                             "peak", "fusion_weight")}
                         | {"status": r[22], "reason": r[23], "has_grid": bool(r[25]),
                            "n_pos": m.get("n_pos"), "n_neg": m.get("n_neg"),
                            "pos_hot": m.get("pos_hot")})
        dq = "SELECT o.status, COUNT(*) FROM outcomes o JOIN forecasts f ON f.id = o.forecast_id"
        dargs: list = []
        if horizon_min is not None:
            dq += " WHERE f.horizon_min = ?"
            dargs.append(horizon_min)
        denominator = dict(con.execute(dq + " GROUP BY o.status", dargs).fetchall())
        issued = con.execute(
            "SELECT COUNT(*) FROM forecasts" + (" WHERE horizon_min = ?" if horizon_min is not None else ""),
            dargs).fetchone()[0]
    finally:
        con.close()
    return {"items": items, "issued": issued, "scored_by_status": denominator}


def forecast_detail(ledger_path, fid: int) -> dict | None:
    """One forecast as recorded, its outcome, and its stored grid for replay."""
    con = connect(ledger_path)
    try:
        row = con.execute(f"SELECT {_FC_COLS} FROM forecasts WHERE id = ?", (fid,)).fetchone()
        if row is None:
            return None
        fc = _fc_dict(row)
        out = con.execute("SELECT scored_at, rules_version, status, reason, metrics "
                          "FROM outcomes WHERE forecast_id = ?", (fid,)).fetchone()
        grids = _load_grids(con, fid)
    finally:
        con.close()
    step = fc["grid_res"] * POOL
    detail = {**fc, "outcome": None, "grid": None}
    if out:
        detail["outcome"] = {"scored_at": out[0], "rules_version": out[1],
                             "status": out[2], "reason": out[3], "metrics": json.loads(out[4])}
    if grids:
        detail["grid"] = {
            "rows": grids["served"].shape[0], "cols": grids["served"].shape[1],
            "lat_min": fc["grid_lat"] - fc["radius"], "lon_min": fc["grid_lon"] - fc["radius"],
            "cell_deg": step,
            "served": np.round(grids["served"], 3).ravel().tolist(),
            "model": np.round(grids["model"], 3).ravel().tolist(),
        }
    return detail
