from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks, HTTPException, Header, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from contextlib import asynccontextmanager
from typing import Annotated
import secrets
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import asyncio, ctypes, json, logging, time
import config
import numpy as np
from datetime import datetime, timezone, timedelta
from data.ogn_client      import fetch_ogn_gliders, start_ogn_stream, fetch_glider_track, drain_beacon_buffers, beacon_cursor, is_thermal_evidence, flush_beacons, purge_old_beacons
from data import meteo_client, terrain_client, landcover_client
from data.meteo_client    import fetch_meteo_features
from data.landcover_client import fetch_landcover_fine
from data.terrain_client  import fetch_elevation_grid, fetch_elevation_point, fetch_elevation_batch, snap_grid_centre, cached_elevation, coarse_lattice
from pipeline.feature_engineering import build_feature_matrix
from models.thermal_model import (ThermalModel, _MIN_SOLAR_GHI, _label_for, hill_term, odds_line,
                                  _POSITIVE_MIN_VARIO, _NEGATIVE_MAX_VARIO)
from models.xgb_thread import in_own_thread
from data import calibration, site_history
from data import forecast_ledger as ledger
from models import score_history
from data.ogn_client      import SOARING_AC_TYPES
from config import (UPDATE_INTERVAL, WS_FRAME_INTERVAL, GRID_RES, GRID_RADIUS, CORS_ORIGINS, ADMIN_TOKEN,
                    STATIC_DIR, DATA_DIR, BEACON_RETENTION_DAYS, PREDICT_CONCURRENCY,
                    MIN_FREE_DISK_GB, MIN_RETENTION_DAYS, ENABLE_LANDCOVER,
                    DB_PATH, ARCHIVE_DIR, NIGHTLY_SEED_LIMIT,
                    ENABLE_NIGHTLY_SEED, LIVE_FUSION_TAU_MIN, LIVE_FUSION_MAX_MIN,
                    ENABLE_FORECAST_LEDGER, LEDGER_DB_PATH, LEDGER_ISSUE_EVERY_MIN,
                    LEDGER_HORIZONS_MIN, LEDGER_FIXED_SITES, LEDGER_DYNAMIC_SITES,
                    LEDGER_MIN_AIRCRAFT, LEDGER_METEO_CEILING, LEDGER_GRID_KEEP_DAYS,
                    ENABLE_SCORE_HISTORY, SCORE_SNAPSHOT_DIR, SCORE_HISTORY_PATH,
                    SCORE_COMPARE_DAYS, SCORE_SNAPSHOT_KEEP_DAYS, XGB_FIT_THREADS)
from pathlib import Path
import shutil

# Without this the app's own loggers inherit root's WARNING level, so every
# progress line from the long-running seed/retrain jobs is silently dropped and
# a multi-minute rebuild looks indistinguishable from a hang.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)

SEED_TIMEOUT = 4 * 3600   # seconds; see _seed_job for why this is generous

log = logging.getLogger(__name__)
model = ThermalModel()
scheduler = AsyncIOScheduler()
_training_lock = asyncio.Lock()

async def _retrain_job():
    """Scheduled job: fetch fresh OGN data and retrain the model."""
    # locked() is only a hint — acquire without blocking so a seed holding the
    # lock for hours makes this skip the cycle rather than queue up behind it.
    try:
        await asyncio.wait_for(_training_lock.acquire(), timeout=0.1)
    except asyncio.TimeoutError:
        log.info("[train] already running, skipping")
        return
    try:
        log.info("[train] starting scheduled retrain")
        # Hard cap: must finish before the next scheduled fire
        await asyncio.wait_for(model.retrain(), timeout=UPDATE_INTERVAL - 30)
    except asyncio.TimeoutError:
        log.warning("[train] retrain timed out — will retry next cycle")
    except Exception as e:
        log.error(f"[train] failed: {e}")
    finally:
        _training_lock.release()

def _seed_data_dir() -> None:
    """Copy the image's bundled model + buffer into DATA_DIR on first run.

    In the container DATA_DIR is a mounted volume, which starts empty and
    shadows whatever the image baked in at that path. Without this the app
    silently drops to physics-only predictions on every fresh deploy even
    though a trained model shipped in the image. Existing files are never
    overwritten, so a volume that has already learned something is left alone.
    """
    bundled = Path(__file__).parent / "models"
    target  = DATA_DIR / "models"
    if bundled.resolve() == target.resolve():
        return  # running straight from the source tree — nothing to copy
    target.mkdir(parents=True, exist_ok=True)
    for name in ("thermal_xgb.json", "training_buffer.npz"):
        src, dst = bundled / name, target / name
        if src.exists() and not dst.exists():
            shutil.copy2(src, dst)
            log.info(f"[init] seeded {name} -> {dst}")


def _free_disk_gb() -> float:
    return shutil.disk_usage(DATA_DIR).free / 2**30


class _Mallinfo2(ctypes.Structure):
    _fields_ = [(k, ctypes.c_size_t) for k in (
        "arena", "ordblks", "smblks", "hblks", "hblkhd",
        "usmblks", "fsmblks", "uordblks", "fordblks", "keepcost")]


def _heap_stats(libc=None) -> dict | None:
    """
    glibc's own account of the C heap, in MB; None where there is no glibc.

    Tells the two ways anonymous memory grows apart, which rssanon cannot:
    `in_use` rising means something is holding on to memory, `held_free` rising
    means it was freed and the allocator kept it.  `mapped` is the blocks big
    enough to have a mapping of their own (see MALLOC_MMAP_THRESHOLD_ in the
    Dockerfile), which go straight back when freed.  Python's small objects are
    in none of the three: they come from its own allocator.
    """
    try:
        mallinfo2 = (libc or ctypes.CDLL(None)).mallinfo2     # all arenas; glibc >= 2.33
    except (AttributeError, TypeError, OSError):
        return None
    mallinfo2.restype = _Mallinfo2
    m = mallinfo2()
    return {"in_use": round(m.uordblks / 2**20), "held_free": round(m.fordblks / 2**20),
            "mapped": round(m.hblkhd / 2**20)}


def _memory_stats(proc: str = "/proc/self/status", cg: Path = Path("/sys/fs/cgroup")) -> dict:
    """
    This process and its container against the cap, in MB, for /training/status.

    The limits in config.py were sized from `free -m` and the kernel log over
    ssh; this is the same reading without the ssh.  `anon` is what a leak
    grows and cannot be reclaimed (the container has no swap); `file` is the
    page cache the cgroup is charged for, mostly the beacon DB, which the
    kernel drops first.  `refault_file` counts pages read back after being
    dropped — what a tight cap costs.  Linux only; elsewhere an error.
    """
    mb = lambda b: round(int(b) / 2**20)
    out: dict = {}
    with open(proc) as f:
        for line in f:
            k, _, v = line.partition(":")
            if k in ("VmRSS", "VmHWM", "RssAnon"):
                out[k.lower()] = round(int(v.split()[0]) / 1024)
    out["heap"] = _heap_stats()
    if (cg / "memory.current").exists():
        cur = (cg / "memory.current").read_text().strip()
        cap = (cg / "memory.max").read_text().strip()
        stat = dict(l.split() for l in (cg / "memory.stat").read_text().splitlines())
        events = dict(l.split() for l in (cg / "memory.events").read_text().splitlines())
        out["cgroup"] = {
            "current": mb(cur), "max": None if cap == "max" else mb(cap),
            "anon": mb(stat.get("anon", 0)), "file": mb(stat.get("file", 0)),
            "refault_file": int(stat.get("workingset_refault_file", 0)),
            "at_max": int(events.get("max", 0)), "oom_kill": int(events.get("oom_kill", 0)),
        }
    return out


# Two rounds, then stop and escalate.  Each round is a multi-million-row delete
# on a box that is already in trouble, and on a database created before
# auto_vacuum=INCREMENTAL the freed pages never return to the filesystem — so a
# loop that waits for free space to recover would grind indefinitely against a
# number that cannot move.  Two rounds is enough to cap growth; anything still
# wrong after that is not beacon history's fault.
_MAX_EMERGENCY_PURGES = 2


async def _disk_guard() -> None:
    """Shorten retention while free space is under the floor.

    The feed writes ~1.4 GB/day, which can close a gap faster than the weekly
    window reclaims it — a purge job that failed for a few cycles, a disk shared
    with Docker image layers, a /seed rebuild landing at the wrong moment.
    Beacon history is the cheapest thing on this box to give up, so it goes
    first, and loudly.  /seed no longer silently starves when the window moves:
    its default follows BEACON_RETENTION_DAYS and an explicit days_back past the
    window is clamped with a warning.  An emergency purge still shortens history
    under /seed's feet mid-run, which the warning will not catch.
    """
    free = await asyncio.to_thread(_free_disk_gb)
    if free >= MIN_FREE_DISK_GB:
        return

    days = BEACON_RETENTION_DAYS
    for _ in range(_MAX_EMERGENCY_PURGES):
        if free >= MIN_FREE_DISK_GB or days <= MIN_RETENTION_DAYS:
            break
        days = max(MIN_RETENTION_DAYS, days / 2)
        log.warning(
            f"[purge] {free:.1f} GB free, below the {MIN_FREE_DISK_GB:.1f} GB floor — "
            f"emergency purge to {days:.1f} days; /seed loses history beyond that"
        )
        try:
            # emergency=True: the archive interlock must not be able to hold
            # this back.  A full disk is exactly the condition under which the
            # export fails, and a failed export blocking the purge would let the
            # DB grow into space that is already gone.
            deleted = await asyncio.to_thread(
                lambda: purge_old_beacons(days, emergency=True))
        except Exception as exc:
            log.error(f"[purge] emergency purge failed: {exc}")
            return
        free = await asyncio.to_thread(_free_disk_gb)
        log.warning(f"[purge] emergency purge removed {deleted:,} beacons — "
                    f"{free:.1f} GB free")

    if free < MIN_FREE_DISK_GB:
        log.error(
            f"[purge] still {free:.1f} GB free after shortening retention — this is "
            f"no longer something beacon retention can fix. Check Docker usage "
            f"(`docker system df`; build cache is usually the culprit), and whether "
            f"this DB predates auto_vacuum=INCREMENTAL, in which case deletes cap "
            f"growth but reclaim nothing — see DEPLOY.md for the one-time VACUUM."
        )


async def _archive_job() -> None:
    """
    Move every completed day of beacons into the cold Parquet archive.

    Runs before the purge and on the same hour, because `purge_old_beacons`
    refuses to delete a day this has not written.  Ordering the two jobs is not
    enough on its own — a failure here must block the delete, not merely precede
    it — but running it first means the normal case needs no second attempt.
    """
    from data import archive
    if not archive.available():
        return
    try:
        results = await asyncio.to_thread(
            archive.export_completed_days, DB_PATH, ARCHIVE_DIR
        )
        for r in results:
            if r.get("rows"):
                log.info(f"[archive] {r['day']}: {r['rows']:,} beacons, "
                         f"{r['bytes']/1e6:.1f} MB ({r['bytes_per_row']} B/row)")
    except Exception as exc:
        log.warning(f"[archive] export failed: {exc}")


async def _site_history_job() -> None:
    """
    Count newly archived days into the climbs-and-sinks record behind the map.

    Also runs once at start, where it loads the seed the image ships into a new
    volume and works through whatever the archive already holds.
    """
    try:
        r = await asyncio.to_thread(
            site_history.update, config.SITE_HISTORY_DB, config.ARCHIVE_DIR, SOARING_AC_TYPES,
            _POSITIVE_MIN_VARIO, _NEGATIVE_MAX_VARIO, config.SITE_HISTORY_SEED,
            config.SITE_HISTORY_BUDGET_S)
        if r["days_seeded"] or r["days_added"]:
            log.info(f"[history] +{r['days_added']} days ({r['days_seeded']} from the seed), "
                     f"{r['days_left']} still to count")
    except Exception as exc:
        log.warning(f"[history] update failed: {exc}")


async def _prior_index_job() -> None:
    """
    Fold newly complete hours into the climatology aggregate.

    Runs before the purge for the same reason the archive export does: once a
    beacon is deleted its contribution can never be counted again.  The
    aggregate is per (hour, 0.01deg cell) — some three orders of magnitude
    smaller than the rows behind it — so it accumulates indefinitely at
    negligible cost, and the prior stops being bounded by beacon retention.
    """
    try:
        from data.circling_prior import update_index
        r = await asyncio.to_thread(update_index, DB_PATH)
        if r.get("added"):
            log.info(f"[prior] +{r['added']:,} buckets, now {r['buckets']:,} over "
                     f"{r['hours']} hours ({r['first_hour']} .. {r['last_hour']})")
    except Exception as exc:
        log.warning(f"[prior] index update failed: {exc}")


async def _purge_job() -> None:
    """Drop beacons past the retention window so the DB stops growing forever."""
    await _archive_job()
    await _site_history_job()
    await _prior_index_job()
    try:
        # to_thread, not inline: the delete is a multi-million-row write and
        # running it on the event loop would stall every request behind it.
        deleted = await asyncio.to_thread(purge_old_beacons)
        if deleted:
            log.info(f"[purge] removed {deleted:,} beacons older than "
                     f"{BEACON_RETENTION_DAYS} days")
    except Exception as exc:
        log.warning(f"[purge] failed: {exc}")
    try:
        await _disk_guard()
    except Exception as exc:
        log.warning(f"[purge] disk guard failed: {exc}")


_ledger_lock = asyncio.Lock()


async def _forecast_and_version(lat: float, lon: float, forecast_h: float) -> tuple[dict, str]:
    """
    A forecast, and the version of the model that drew it.

    A refit can be promoted while a run is drawing its maps, or halfway through
    one.  So the version is read before and after each map, and a map the model
    changed under is drawn again.  Until 22 Dec 2026 it was read once per run,
    and the rest of such a run was filed under the model before.
    """
    for _ in range(3):
        # A new model is serialised whole to be hashed, and XGBoost keeps that
        # copy for as long as the calling thread lives — on the event loop, for good.
        version = await in_own_thread(ledger.model_version, model)
        p = await compute_prediction(lat, lon, None, forecast_h)
        if await in_own_thread(ledger.model_version, model) == version:
            return p, version
    raise RuntimeError("the model was replaced during every attempt")


async def _ledger_issue_job() -> None:
    """Issue and record one forecast per site and horizon (see forecast_ledger).

    Night hours are skipped before the model runs: the meteo lookup is the same
    cached call compute_prediction makes, so asking it first costs nothing, and
    a map zeroed by the night guard has nothing to score.
    """
    if _ledger_lock.locked():
        log.info("[ledger] previous issue still running, skipping")
        return
    async with _ledger_lock:
        used = meteo_client.live_usage().get("total", 0)
        if used >= LEDGER_METEO_CEILING:
            log.info(f"[ledger] meteo calls at {used} >= {LEDGER_METEO_CEILING}, skipping issue")
            return
        gliders = await fetch_ogn_gliders()
        sites = ledger.choose_sites(gliders, LEDGER_FIXED_SITES, LEDGER_DYNAMIC_SITES,
                                    LEDGER_MIN_AIRCRAFT, is_thermal_evidence)
        clusters = _cluster_circling(gliders)
        written = night = failed = 0
        for name, lat, lon in sites:
            for h_min in LEDGER_HORIZONS_MIN:
                fh = round(h_min / 15) / 4
                try:
                    m = await fetch_meteo_features(lat, lon, fh)
                    if m["solar_ghi"] < _MIN_SOLAR_GHI:
                        night += 1
                        continue
                    p, version = await _forecast_and_version(lat, lon, fh)
                    r = p["radius"]
                    thermals = [
                        {"lat": t["lat"], "lon": t["lon"], "count": t["count"]}
                        for t in clusters
                        if abs(t["lat"] - p["grid_lat"]) <= r and abs(t["lon"] - p["grid_lon"]) <= r
                    ]
                    # The same place on an average day: no model, no weather.
                    place, _ = odds_line(0.5, hill_term(p["features"]) + p["site"])

                    def _write(p=p, place=place, thermals=thermals, name=name,
                               lat=lat, lon=lon, h_min=h_min):
                        con = ledger.connect(LEDGER_DB_PATH)
                        try:
                            return ledger.record_forecast(con, name, lat, lon, h_min, p, place,
                                                          version, thermals, GRID_RES,
                                                          transform=ThermalModel.SERVED_TRANSFORM)
                        finally:
                            con.close()
                    await asyncio.to_thread(_write)
                    written += 1
                except Exception as exc:
                    failed += 1
                    log.warning(f"[ledger] {name} +{h_min} min failed: {exc}")
        log.info(f"[ledger] issued {written} forecasts over {len(sites)} sites "
                 f"({night} skipped at night, {failed} failed)")


async def _ledger_score_job() -> None:
    try:
        res = await asyncio.to_thread(
            ledger.score_due, LEDGER_DB_PATH, DB_PATH, SOARING_AC_TYPES, _label_for,
            _POSITIVE_MIN_VARIO, _NEGATIVE_MAX_VARIO, archive_root=ARCHIVE_DIR)
        if res.get("scored"):
            log.info(f"[ledger] scored {res}")
    except Exception as exc:
        log.warning(f"[ledger] scoring failed: {exc}")


async def _ledger_prune_job() -> None:
    def _prune():
        con = ledger.connect(LEDGER_DB_PATH)
        try:
            return ledger.prune_grids(con, LEDGER_GRID_KEEP_DAYS)
        finally:
            con.close()
    try:
        n = await asyncio.to_thread(_prune)
        if n:
            log.info(f"[ledger] pruned {n} grids older than {LEDGER_GRID_KEEP_DAYS} days")
    except Exception as exc:
        log.warning(f"[ledger] prune failed: {exc}")


async def _calibration_job() -> None:
    """Refit the percentages to what the ledger's forecasts turned out to be."""
    global _last_calibration
    try:
        r = await asyncio.to_thread(
            calibration.refit, LEDGER_DB_PATH, config.CALIBRATION_PATH,
            model.SERVED_TRANSFORM, model.correction)
        model.correction = (r["a"], r["b"])
        _last_calibration = r
        log.info(f"[percentages] {r}")
    except Exception as exc:
        log.warning(f"[percentages] refit failed: {exc}")


_last_calibration: dict | None = None      # for /training/status


async def _score_snapshot_job() -> None:
    """Copy the serving model as the one that will be scored on the coming day."""
    now = datetime.now(timezone.utc)
    # Fires at 23:55 with a grace that ends before midnight.  Past it, a fit
    # could already have seen the new day's first rows, so the copy is skipped.
    if now.hour != 23:
        log.warning(f"[score] snapshot fired at {now:%H:%M} UTC, not 23:xx — skipped")
        return
    clf = model.model
    if clf is None:
        log.info("[score] no model in service — no snapshot tonight")
        return
    day = (now + timedelta(hours=1)).date()
    rows, labels = list(model._buffer_X), list(model._buffer_y)
    try:
        # Its own thread: saving and reading the stored score are booster calls.
        meta = await in_own_thread(
            score_history.take_snapshot, clf, rows, labels, day, SCORE_SNAPSHOT_DIR,
            SCORE_SNAPSHOT_KEEP_DAYS, now)
        log.info(f"[score] snapshot for {day}: {meta['width']}-column model beside "
                 f"{meta['rows']} rows over {meta['days']} days")
    except Exception as exc:
        log.warning(f"[score] snapshot failed: {exc}")


def _ledger_day(day):
    end = score_history.ledger_window_end(day)
    return score_history.compact_ledger(
        ledger.horizon_summary(LEDGER_DB_PATH, days=1, now=end, until=end))


async def _score_history_job() -> None:
    """Score each finished day with the copy taken before it (see score_history)."""
    # Wait out a nightly seed still adding yesterday's rows; the lock is held
    # only for the copy, so a retrain cycle is not held up by the scoring.
    async with _training_lock:
        rows, labels = list(model._buffer_X), list(model._buffer_y)
    today = datetime.now(timezone.utc).date()
    try:
        recs = await in_own_thread(
            score_history.run_daily, rows, labels, today, SCORE_SNAPSHOT_DIR,
            SCORE_HISTORY_PATH, model._score_served, hill_term,
            SCORE_COMPARE_DAYS, _ledger_day if ENABLE_FORECAST_LEDGER else None,
            XGB_FIT_THREADS)
    except Exception as exc:
        log.warning(f"[score] daily scoring failed: {exc}")
        return
    for r in recs:
        m = r.get("model") or {}
        deltas = ", ".join(f"vs {c['days_older']} d older {c['delta']['point']:+.3f} "
                           f"[{c['delta']['lo']:+.3f}, {c['delta']['hi']:+.3f}]"
                           for c in r.get("compare", []) if c["delta"]["point"] is not None)
        log.info(f"[score] {r['day']}: {r['rows']} rows, {r['groups']} groups, "
                 f"model {m.get('score')}" + (f", {deltas}" if deltas else "")
                 + (f" — {r['reason']}" if r.get("reason") else ""))


@asynccontextmanager
async def lifespan(app: FastAPI):
    start_ogn_stream()
    _seed_data_dir()
    terrain_client.load_caches()
    await model.load()
    model.correction = calibration.load(config.CALIBRATION_PATH, model.SERVED_TRANSFORM)
    # Once, now.  None because the default skips a job that starts over a second
    # late: a busy start would leave the first hour's maps without past flights.
    scheduler.add_job(_site_history_job, id="site-history-start", misfire_grace_time=None)
    scheduler.add_job(
        _retrain_job, "interval", seconds=UPDATE_INTERVAL, id="retrain",
        misfire_grace_time=UPDATE_INTERVAL // 2,  # tolerate up to 150s lateness
        coalesce=True,                             # merge stacked missed runs into one
    )
    # Hourly, not daily: an hourly pass deletes at most an hour of feed, whereas
    # a daily one wakes up to several million rows at once.  Nothing is due until
    # the DB is older than the retention window, so early runs are no-ops.
    scheduler.add_job(
        _purge_job, "interval", hours=1, id="purge",
        misfire_grace_time=1800,
        coalesce=True,
    )
    # misfire_grace_time is generous because a missed nightly run is worth doing
    # late: the samples it builds are the day's whole yield, not a slice of it.
    scheduler.add_job(
        _nightly_seed_job, CronTrigger(hour=2, minute=0, timezone="UTC"),
        id="nightly-seed", misfire_grace_time=3600, coalesce=True,
    ) if ENABLE_NIGHTLY_SEED else log.warning(
        "[seed] nightly seed disabled (ENABLE_NIGHTLY_SEED=0) — collecting live only"
    )
    if ENABLE_FORECAST_LEDGER:
        # Issue on the quarter hour; score a few minutes off it so the two never
        # contend, and so a window that closed at :15 is scored by :22.
        scheduler.add_job(
            _ledger_issue_job, CronTrigger(minute=f"*/{LEDGER_ISSUE_EVERY_MIN}", timezone="UTC"),
            id="ledger-issue", misfire_grace_time=300, coalesce=True,
        )
        scheduler.add_job(
            _ledger_score_job, CronTrigger(minute="7,22,37,52", timezone="UTC"),
            id="ledger-score", misfire_grace_time=600, coalesce=True,
        )
        scheduler.add_job(
            _ledger_prune_job, CronTrigger(hour=3, minute=30, timezone="UTC"),
            id="ledger-prune", misfire_grace_time=3600, coalesce=True,
        )
        scheduler.add_job(
            _calibration_job, CronTrigger(hour=3, minute=40, timezone="UTC"),
            id="percentages", misfire_grace_time=3600, coalesce=True,
        )
    if ENABLE_SCORE_HISTORY:
        # 23:55 so the copy has seen nothing of the next day; the grace ends
        # before midnight for the same reason.  Scoring at 03:00 lets the
        # 02:00 nightly seed add yesterday's rows first, and once shortly after
        # start so a restart over 03:00 does not cost a day.
        scheduler.add_job(
            _score_snapshot_job, CronTrigger(hour=23, minute=55, timezone="UTC"),
            id="score-snapshot", misfire_grace_time=240, coalesce=True,
        )
        scheduler.add_job(
            _score_history_job, CronTrigger(hour=3, minute=0, timezone="UTC"),
            id="score-history", misfire_grace_time=3600, coalesce=True,
        )
        scheduler.add_job(
            _score_history_job, "date",
            run_date=datetime.now(timezone.utc) + timedelta(minutes=10),
            id="score-history-catch-up",
        )
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)
    terrain_client.flush_point_cache(force=True)   # don't lose the last partial batch
    flush_beacons()                                # same, for queued OGN beacons
    meteo_client.flush_historical_cache(force=True)  # same, for archived-hour meteo
    await meteo_client.aclose()
    await terrain_client.aclose()
    await landcover_client.aclose()

app = FastAPI(lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """Guard the endpoints that kick off expensive background work.

    No-op when ADMIN_TOKEN is unset (local dev). Uses a constant-time compare so
    the token can't be recovered by timing the responses.
    """
    if not ADMIN_TOKEN:
        return
    if not x_admin_token or not secrets.compare_digest(x_admin_token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="invalid or missing X-Admin-Token")


@app.get("/healthz")
async def healthz():
    """Liveness probe for the host's health checks."""
    return {"status": "ok", "model_loaded": model.is_loaded}


def _beacon_stats() -> dict:
    """Beacons in the last hour and the hot DB's span. Worker thread only."""
    import sqlite3
    from datetime import datetime, timedelta, timezone
    if not DB_PATH.exists():
        return {"last_hour": 0, "oldest": None, "newest": None}
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=5) as con:
        # idx_ts serves all three; no full scan on a multi-million-row table.
        last_hour = con.execute("SELECT COUNT(*) FROM beacons WHERE ts >= ?", (since,)).fetchone()[0]
        oldest = con.execute("SELECT MIN(ts) FROM beacons").fetchone()[0]
        newest = con.execute("SELECT MAX(ts) FROM beacons").fetchone()[0]
    return {"last_hour": last_hour, "oldest": oldest, "newest": newest}


def _prior_stats() -> dict:
    import sqlite3
    if not DB_PATH.exists():
        return {"buckets": 0, "first_hour": None, "last_hour": None}
    try:
        with sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=5) as con:
            n, lo, hi = con.execute(
                "SELECT COUNT(*), MIN(hour), MAX(hour) FROM prior_cells").fetchone()
        return {"buckets": n, "first_hour": lo, "last_hour": hi}
    except sqlite3.Error:
        return {"buckets": 0, "first_hour": None, "last_hour": None}


@app.get("/training/status")
async def training_status():
    """
    Is the node collecting, and is the model allowed to learn yet?

    Read-only and cheap by design: it is polled by the training panel. Every
    section is independent — one failing (say, the archive volume missing) is
    reported inside that section instead of failing the whole response, because
    a status page that goes blank when something breaks is useless exactly
    when it is needed.
    """
    from data import archive, ogn_client

    async def section(fn):
        try:
            return await asyncio.to_thread(fn)
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}

    try:
        gliders_in_view = len(await fetch_ogn_gliders())
    except Exception:
        gliders_in_view = None

    return {
        "feed": {
            "connected": ogn_client._active_socket is not None,
            "filter": ogn_client._active_filter or "worldwide",
            "gliders_in_view": gliders_in_view,
            "beacons": await section(_beacon_stats),
            "retention_days": BEACON_RETENTION_DAYS,
            # What the plausibility gate has refused since start.  A filter
            # nobody can see the work of is indistinguishable from one that
            # is dropping the whole feed.
            "implausible": ogn_client.gate_stats(),
            "in_memory": ogn_client.in_memory(),
        },
        "model": {
            "loaded": model.is_loaded,
            "benchmark_score": await in_own_thread(model._saved_bench_score),
            "last_fit": model.last_fit,
            "retrain_interval_s": UPDATE_INTERVAL,
            "full_resolution_terrain": model.hires_status(),
        },
        "buffer": await section(model.training_summary),
        "last_seed": model.last_seed,
        # The one-time Türkiye catch-up (PRIORITY_CATCHUP_DAYS): pending, or
        # what it found and added.  last_seed is overwritten by the next run.
        "priority_catchup": await section(_priority_catchup_status),
        "archive": await section(
            lambda: archive.stats(ARCHIVE_DIR) if archive.available()
            else {"error": "pyarrow not installed"}),
        "climatology": await section(_prior_stats),
        # Past climbs and sinks per square, which the map adds to the model.
        "site_history": await section(lambda: site_history.stats(config.SITE_HISTORY_DB)),
        # The numbers behind the percentages, and the last nightly refit of
        # them: "said" and "seen" are the mean forecast and the share climbing.
        "percentages": {"a": model.correction[0], "b": model.correction[1],
                        "last_refit": _last_calibration},
        "terrain_api": terrain_client.api_usage(),
        # Open-Meteo's 10,000 forecast calls a day are what now bounds how many
        # grids a cycle may sample, so the counter belongs next to the terrain one.
        "meteo_api": {**meteo_client.live_usage(), "cached": meteo_client.cache_status()},
        # Which source is carrying terrain and today's work on each.  With
        # Copernicus primary, the API figure above is only the fallback traffic.
        "terrain": terrain_client.source_usage(),
        # Off by default (ENABLE_LANDCOVER); empty then, but the bound shows.
        "landcover": landcover_client.cache_status(),
        "disk_free_gb": round(await asyncio.to_thread(_free_disk_gb), 1),
        "memory_mb": await section(_memory_stats),
    }

@app.get("/training/history")
async def training_history(days: Annotated[int, Query(ge=1, le=400)] = 60):
    """
    One record per finished day: the model as it stood before that day, scored
    on it, beside the copies from SCORE_COMPARE_DAYS earlier and terrain alone.
    The paired deltas are the claim; a day's own score is not comparable with
    another day's, because days differ in difficulty.
    """
    records = await asyncio.to_thread(score_history.read_history, SCORE_HISTORY_PATH, days)
    snapshots = await asyncio.to_thread(score_history.snapshot_days, SCORE_SNAPSHOT_DIR)
    return {"enabled": ENABLE_SCORE_HISTORY, "compare_days": SCORE_COMPARE_DAYS,
            "snapshots": snapshots, "days": records}

def _apply_ogn_fusion(
    heatmap: list[float],
    gliders: list[dict],
    grid_lat: float, grid_lon: float, radius: float,
    rows: int, cols: int,
    weight: float = 1.0,
) -> list[float]:
    """Blend live confirmed thermals (circling + vario > 1 m/s) into the ML heatmap.

    grid_lat/grid_lon are the grid's own centre (see snap_grid_centre), not the
    point the caller asked about — a glider is placed relative to the cells that
    exist, not to where the request happened to land.

    weight scales every blob: 1 for "now", less for a forecast — see
    live_fusion_weight.  At 0 the heatmap comes back untouched.
    """
    if weight <= 0:
        return heatmap
    # Soaring aircraft only, and not on aerotow: anything under power can circle
    # and climb without a thermal underneath it — including a glider on the end
    # of a rope — which would paint lift onto the map that isn't there.
    circling = [
        g for g in gliders
        if is_thermal_evidence(g) and g.get("circling") and g.get("vario", 0) > 1.0
    ]
    if not circling:
        return heatmap
    arr    = np.array(heatmap, dtype=float).reshape(rows, cols)
    sigma  = 6.0                                    # grid cells ≈ 300 m radius
    window = int(3 * sigma)
    for g in circling:
        # GRID_RES is the exact spacing of the fine lattice, so this is a direct
        # index rather than an approximation.
        ri = (g["lat"] - (grid_lat - radius)) / GRID_RES
        ci = (g["lon"] - (grid_lon - radius)) / GRID_RES
        if not (0 <= ri < rows and 0 <= ci < cols):
            continue
        strength = min(g["vario"] / 5.0, 1.0) * 0.50 * weight
        r0, r1 = max(0, int(ri) - window), min(rows, int(ri) + window + 1)
        c0, c1 = max(0, int(ci) - window), min(cols, int(ci) + window + 1)
        ys = np.arange(r0, r1) - ri
        xs = np.arange(c0, c1) - ci
        yy, xx = np.meshgrid(ys, xs, indexing="ij")
        arr[r0:r1, c0:c1] += np.exp(-(yy**2 + xx**2) / (2 * sigma**2)) * strength
    return np.clip(arr, 0, 1).ravel().tolist()


def live_fusion_weight(forecast_h: float) -> float:
    """How much of today's live thermals belongs in a map forecast_h hours out.

    A thermal lasts 10-30 minutes, so what gliders are circling in now is the
    best evidence for the next quarter hour and none at all for the afternoon.
    It used to be blended in at full strength at every horizon.  See
    LIVE_FUSION_TAU_MIN in config for where the two constants come from.
    """
    minutes = forecast_h * 60.0
    if minutes >= LIVE_FUSION_MAX_MIN:
        return 0.0
    return float(np.exp(-minutes / LIVE_FUSION_TAU_MIN))


# Height above ground assumed when the caller doesn't supply an altitude — a
# plain map click, as opposed to clicking a specific glider. A fixed AMSL default
# cannot work: 500 m AMSL is underground across the Anatolian plateau, which
# clips alt_agl to 0 and asks the model about lift at ground level. Training rows
# carry real glider altitudes (typically 500-2000 m AGL), so this keeps served
# features inside the distribution the model was fitted on.
DEFAULT_WORKING_AGL = 1000.0


# Probabilities are drawn as a colour ramp, so nothing past the third decimal can
# reach a pixel.  Serialising raw float64 spent ~19 characters per cell on digits
# no one can see: 1.62 MB per response over the 201x201 grid, by far the largest
# payload the app produces.  Rounding is applied here rather than inside predict()
# because _apply_ogn_fusion still needs the full-precision values to add to.
_PROB_DP = 3


def _round_probs(values: list[float]) -> list[float]:
    return np.round(np.asarray(values, dtype=float), _PROB_DP).tolist()


# Admission control for the one genuinely expensive request.  Each prediction
# holds ~30 MB (a 50 x 40401 result array plus a per-iteration copy of the
# feature matrix) and saturates the cores it is given, so concurrent ones split
# the same CPU into slower pieces while multiplying peak memory on a 896 MB box.
# A queue is the honest response: everyone waits their turn and nobody is
# rejected, versus every request degrading together and the box swapping.
_predict_sem = asyncio.Semaphore(PREDICT_CONCURRENCY)


def _site_term(lat0: float, lon0: float, rows: int, cols: int) -> np.ndarray:
    """Log-odds per cell from past flights; zeros if they cannot be read."""
    try:
        return site_history.grid_term(config.SITE_HISTORY_DB, lat0, lon0, GRID_RES, rows, cols)
    except Exception as exc:
        log.warning(f"[history] unreadable, map drawn without it: {exc}")
        return np.zeros(rows * cols)


async def compute_prediction(lat: float, lon: float, alt: int | float | None,
                             forecast_h: float) -> dict:
    """Everything /predict computes, before it is shaped for the wire.

    Split out so the forecast ledger records exactly the map a user would have
    been shown — same inputs, same fusion, same night guard — rather than a
    second copy of this logic that could drift from it.  forecast_h must
    already be on the quarter hour.

    Returns the served heatmap and, beside it, model_heatmap: the same map
    before live thermals are blended in.  The ledger scores both, which is how
    LIVE_FUSION_TAU_MIN gets measured instead of assumed.
    """
    issued_at = datetime.now(timezone.utc)
    grid_lat, grid_lon = snap_grid_centre(lat, lon)
    meteo, terrain, hires = await asyncio.gather(
        fetch_meteo_features(lat, lon, forecast_h),
        fetch_elevation_grid(lat, lon),
        terrain_client.fetch_hires_grid(lat, lon),
    )
    # Fetched alongside the elevation grid, so it assumes that grid's usual
    # shape.  They always agree in production; if they ever did not, unknown
    # terrain is a degraded map where a shape error would be an empty one.
    if hires.shape[0] != terrain.size:
        log.warning(f"[predict] full-resolution grid {hires.shape[0]} cells vs elevation "
                    f"{terrain.shape} — columns left unknown")
        hires = None
    # The fallback is invented weather (a summer afternoon in southern England)
    # that used to reach the map without a word.  Say so on the wire.
    meteo_fallback = meteo_client.is_synthetic(meteo)
    radius   = GRID_RADIUS  # matches fetch_elevation_grid default
    # Kept as a name rather than inlined: it is both the basis for the
    # default altitude and the reference the response reports height
    # against, and the two must be the same number.
    terrain_mean = float(terrain.mean())
    alt_amsl = (
        float(alt) if alt is not None
        else terrain_mean + DEFAULT_WORKING_AGL
    )
    land_props = None
    if ENABLE_LANDCOVER:
        land_props = await fetch_landcover_fine(lat, lon, terrain.shape, radius)
    features = build_feature_matrix(
        meteo, terrain,
        dt=issued_at + timedelta(hours=forecast_h),
        lat_bounds=(grid_lat - radius, grid_lat + radius),
        lon_bounds=(grid_lon - radius, grid_lon + radius),
        alt_amsl=alt_amsl,
        land_use_props=land_props,
        hires=hires,
    )
    grid_rows, grid_cols = terrain.shape
    site = await asyncio.to_thread(_site_term, grid_lat - radius, grid_lon - radius,
                                   grid_rows, grid_cols)
    # In a thread, not inline: predict() runs _MC_SAMPLES synchronous passes
    # over the whole grid (~2M rows), which pins the event loop for ~0.5 s on
    # the deployed VM.  The app is pinned to --workers 1, so that stalls the
    # /ws/live frames, /healthz and every other request behind it.  XGBoost
    # releases the GIL inside its OpenMP section, so a worker thread really
    # does run alongside the loop rather than just deferring the block.  Not a
    # pool thread, where XGBoost would keep a copy of this map (in_own_thread).
    async with _predict_sem:
        model_heatmap, heatmap_std = await in_own_thread(model.predict, features, site)
    live_gliders = await fetch_ogn_gliders()
    fusion_weight = live_fusion_weight(forecast_h)
    heatmap = _apply_ogn_fusion(model_heatmap, live_gliders, grid_lat, grid_lon,
                                radius, grid_rows, grid_cols, weight=fusion_weight)
    # Last, so it is a monotone map of the finished values and changes no
    # ranking: the score turned into a percentage (ThermalModel.calibrate).  The
    # fusion blobs are sized against the score, and are added before it.
    correction = model.correction if model.is_loaded else None
    heatmap, _ = model.calibrate(heatmap)
    model_heatmap, heatmap_std = model.calibrate(model_heatmap, heatmap_std)
    # Below the training floor the model is answering a question it was
    # never shown.  _MIN_SOLAR_GHI drops these rows at collection precisely
    # because no thermal can form without surface heating, so every night
    # sample is an extrapolation off the end of the training distribution —
    # and it does not look like one: measured on the live site at 0 W/m2 the
    # grid still came back with a 54% peak, which reads as a forecast rather
    # than as the absence of one.  Zero it and say so on the wire.
    no_insolation = meteo["solar_ghi"] < _MIN_SOLAR_GHI
    if no_insolation:
        heatmap = np.zeros_like(heatmap)
        model_heatmap = np.zeros_like(model_heatmap)
        heatmap_std = np.zeros_like(heatmap_std)
    return {
        "issued_at": issued_at,
        "target_at": issued_at + timedelta(hours=forecast_h),
        "forecast_h": forecast_h,
        "grid_lat": grid_lat, "grid_lon": grid_lon, "radius": radius,
        "rows": grid_rows, "cols": grid_cols,
        "terrain": terrain, "terrain_mean": terrain_mean,
        "alt_amsl": alt_amsl, "alt_source": "observer" if alt is not None else "default",
        "features": features, "site": site, "correction": correction,
        "meteo": meteo, "meteo_fallback": meteo_fallback,
        "heatmap": heatmap, "model_heatmap": model_heatmap, "heatmap_std": heatmap_std,
        "fusion_weight": fusion_weight, "live_gliders": live_gliders,
        "no_insolation": bool(no_insolation),
    }


@app.get("/predict")
async def predict(lat: float, lon: float, alt: int | None = None,
                  forecast_h: Annotated[float, Query(ge=0, le=24)] = 0):
    """
    Predicted thermal strength over a grid centred on (lat, lon).

    alt is the pilot's altitude in metres above sea level; the heatmap answers
    "is there lift here at that height", since a thermal that tops out at 900 m
    is no use to someone at 1500 m.  It is converted to height above ground per
    cell, matching how training samples record the glider's altitude.

    forecast_h is hours ahead, in quarter hours: the slider steps every 15
    minutes over the first three hours.  It is rounded to the nearest quarter
    here, once, so the weather lookup and the time-of-day columns describe the
    same moment, and so the live meteo cache sees a handful of keys per cell
    rather than one per float a client can type.  24 is the most the 2-day
    Open-Meteo window covers from any current hour; past it the lookup would
    clamp to the last slot and answer for a time nobody asked about.

    The grid is centred on the terrain lattice point nearest (lat, lon), up to
    ~550 m away, and grid_lat/grid_lon in the response say where that is.  Every
    bound here is derived from it rather than from the request point, so the
    coordinates a cell is labelled with are the coordinates its elevation, slope
    and aspect were sampled at.
    """
    forecast_h = round(forecast_h * 4) / 4
    try:
        p = await compute_prediction(lat, lon, alt, forecast_h)
    except Exception as exc:
        log.error(f"[predict] failed for ({lat},{lon}): {exc}")
        raise HTTPException(status_code=500, detail=str(exc))
    meteo, features = p["meteo"], p["features"]
    grid_rows, grid_cols = p["rows"], p["cols"]
    grid_lat, grid_lon = p["grid_lat"], p["grid_lon"]
    alt_amsl, terrain_mean = p["alt_amsl"], p["terrain_mean"]
    heatmap, heatmap_std = p["heatmap"], p["heatmap_std"]
    no_insolation = p["no_insolation"]
    raw_elev = coarse_lattice(p["terrain"])
    return {
        "heatmap":      _round_probs(heatmap),
        "heatmap_std":  _round_probs(heatmap_std),
        "rows":         grid_rows,
        "cols":         grid_cols,
        "grid_lat":     grid_lat,
        "grid_lon":     grid_lon,
        # The altitude this heatmap actually answers for, and where it came
        # from.  A caller that omits alt gets a height derived from terrain it
        # never sees, so without this the same coordinates can return two
        # different maps with nothing on the wire to explain the difference.
        # alt_agl is measured against the grid's mean terrain, not the ground
        # under any single cell -- it is the reference DEFAULT_WORKING_AGL is
        # defined in, so the default case always reports exactly that value.
        "alt_amsl":     round(alt_amsl),
        "alt_agl":      round(alt_amsl - terrain_mean),
        "alt_source":   "observer" if alt is not None else "default",
        # True when surface heating is below the level any thermal needs, so the
        # zeroed heatmap above is a stated "no thermals now" rather than a
        # prediction of none.  An older bundle that ignores the flag still gets
        # a dark map, which is the right answer, just unexplained.
        "no_insolation": bool(no_insolation),
        # True when Open-Meteo failed and the weather above is the module's
        # synthetic fallback rather than a forecast for this place and hour.
        # The heatmap is still drawn — terrain still ranks cells — but nobody
        # should read its absolute numbers, and the map says so.
        "meteo_fallback": bool(p["meteo_fallback"]),
        # How much of the live thermals made it into this map: 1 now, decaying
        # with forecast_h, 0 from LIVE_FUSION_MAX_MIN on.
        "live_fusion_weight": round(p["fusion_weight"], 3),
        # The moment the map answers for, so a client never has to redo the
        # quarter-hour rounding to label it.
        "target_at": p["target_at"].isoformat(timespec="seconds"),
        # What this heatmap was built from, for the map's raw-data / product
        # comparison: the elevation samples that were actually fetched (the
        # rest of the terrain grid is interpolated between them) and the width
        # of the feature row made for every cell.  Row-major, south to north
        # and west to east, the same order as heatmap.  feature_count is read
        # off the matrix rather than sent as a constant so the client never
        # carries its own copy of a number that changes with the pipeline.
        # Additive: a bundle that ignores it draws exactly what it drew before.
        "inputs": {
            "elevation":      np.rint(raw_elev).astype(int).ravel().tolist(),
            "elevation_rows": int(raw_elev.shape[0]),
            "elevation_cols": int(raw_elev.shape[1]),
            "feature_count":  int(features.shape[1]),
        },
        # How high thermals reach, metres AGL: min(boundary layer, cloud base)
        # -- see meteo_client.thermal_top_agl.  The key keeps its old name so an
        # older bundle still reads it; until 19 Nov 2026 this was `cape_base`.
        "thermal_base": _thermal_top_display(meteo),
        "cape":         meteo["cape"],
        "weather": {
            "temp_2m":     round(meteo["temp_2m"], 1),
            "humidity":    round(meteo["humidity"] * 100),
            "wind_speed":  round(meteo["wind_speed"], 1),
            "wind_dir":    round(meteo["wind_dir"]),
            "cape":        round(meteo["cape"]),
            "cin":         round(meteo["cin"]),
            "solar_ghi":   round(meteo["solar_ghi"]),
            "lapse_rate":  round(meteo["lapse_rate"], 1),
            "thermal_base": _thermal_top_display(meteo),
            "pbl_height":  round(meteo["pbl_height"]),
            "soil_temp":   round(meteo["soil_temp"], 1),
            # Cumulus or blue thermals, and the cloud base — derived from the
            # values above, display only (see meteo_client.cumulus_outlook).
            # None under the synthetic fallback; an older bundle ignores it.
            "cumulus":     meteo_client.cumulus_outlook(meteo, _MIN_SOLAR_GHI),
            **_sky_and_clock(meteo),
        },
    }


def _thermal_top_display(meteo: dict) -> int | None:
    """The thermal top in 50 m steps, or None when there is no estimate.

    125 m per degree of dew-point spread is good to a few hundred metres, and
    "1,637 m" would claim more than that.  Under cumulus this is the same
    number, rounded the same way, as the cloud base.
    """
    top = meteo_client.thermal_top_agl(meteo)
    return None if top is None else int(round(top / 50) * 50)


def _sky_and_clock(meteo: dict) -> dict:
    """What the map shows beside the numbers: the sky and the local clock.

    Display only, never a feature (see meteo_client.DISPLAY_VARS).  The fallback
    has none of these keys, so it reports no condition and no offset rather than
    a sunny sky and UTC for a place nobody fetched — the client hides both.
    `condition` is a translation key, not text.  `utc_offset_s` is for the
    moment the map answers for (target_at), so the clock the client draws is
    the forecast moment's local time, DST included.
    """
    is_day = meteo.get("is_day")
    return {
        "condition":    meteo_client.weather_condition(meteo.get("weather_code")),
        "weather_code": meteo.get("weather_code"),
        "is_day":       None if is_day is None else bool(is_day),
        "timezone":     meteo.get("timezone"),
        "utc_offset_s": meteo.get("utc_offset_s"),
    }


@app.get("/weather")
async def weather(lat: Annotated[float, Query(ge=-90, le=90)],
                  lon: Annotated[float, Query(ge=-180, le=180)],
                  forecast_h: Annotated[float, Query(ge=0, le=24)] = 0):
    """The sky and the local time at one point, for the pinned glider card.

    The card follows an aircraft, so it cannot borrow /predict's weather — that
    answers for wherever the map was last scanned.  Running the model for a
    weather icon would be absurd, so this is the meteo lookup alone.  It is the
    same cached call /predict and the sampler make, keyed per 0.1 degree cell and
    hour, so a card riding along with a glider costs one upstream request per
    ~11 km of flight, and none while the cell is already warm.
    """
    forecast_h = round(forecast_h * 4) / 4
    meteo = await fetch_meteo_features(lat, lon, forecast_h)
    target_at = datetime.now(timezone.utc) + timedelta(hours=forecast_h)
    fallback = meteo_client.is_synthetic(meteo)
    return {
        "target_at": target_at.isoformat(timespec="seconds"),
        "meteo_fallback": bool(fallback),
        "temp_2m": None if fallback else round(meteo["temp_2m"], 1),
        **_sky_and_clock(meteo),
    }

# Ground elevation is cached on a ~1 km lattice, which is accurate enough at
# altitude and useless near the deck.  Measured on the live feed: NAV405393 sat
# parked at 517 m on a knoll south of Rieti, over ground the lattice sampled
# 700 m away in the valley at 468 m.  Its AGL therefore went out as +49 m, and
# the client's 10 m airborne test kept a stationary aircraft on the map as
# "flying" while the pinned card, which reads the exact point, said -1 m.
#
# So anything the coarse pass puts within _PRECISE_BAND_M of the ground is
# resampled at _PRECISE_DP.  4 dp (~11 m) rather than 3: at that same knoll 3 dp
# rounds to 42.403 and reads 504 m, still +13 m of phantom height and still past
# the 10 m threshold.  11 m is finer than SRTM's 30 m posts, so it is the exact
# ground under the aircraft — no more precision is available to buy.
#
# Both gates exist to bound what that costs.  OpenTopoData's free tier is 1000
# requests a day for the whole deployment, and an aircraft crosses a fresh 11 m
# cell several times a second, so "always precise" would spend the budget in
# minutes.  Height alone is not enough of a gate either: a ridge-soaring glider
# lives inside the band for an hour at 100 km/h.  Adding the speed gate narrows
# the fine sampling to aircraft sitting on or crawling around an airfield, which
# occupy a handful of cells that then stay cached — on disk, so across restarts.
# Fast traffic inside the band keeps the coarse reading, which costs at most a
# glider showing on the map through its twenty-second takeoff roll.
_PRECISE_DP            = 4
_PRECISE_BAND_M        = 150.0
_PRECISE_MAX_SPEED_KMH = 40.0


def _wants_precise_ground(g: dict, coarse_elev: int) -> bool:
    """Is this aircraft one whose agl the coarse lattice cannot be trusted on?"""
    return (g["alt"] - coarse_elev <= _PRECISE_BAND_M
            and (g.get("speed_kmh") or 0) <= _PRECISE_MAX_SPEED_KMH)


async def _add_agl(gliders: list[dict]) -> list[dict]:
    """Attach agl (metres above ground) to each glider dict in-place.

    Blocking twin of _attach_cached_agl, and it follows the same two-resolution
    rule so a caller cannot get one meaning of agl here and another over
    /ws/live: coarse everywhere, resampled at _PRECISE_DP for the aircraft
    _wants_precise_ground picks out.
    """
    if not gliders:
        return gliders
    pairs = [(g["lat"], g["lon"]) for g in gliders]
    try:
        # Two chunked requests + the 1 s rate-limit gap between them need ~5 s
        # on a cold cache; warm calls return immediately.  Work completed before
        # a timeout still lands in the elevation cache for the next call.
        elevs = await asyncio.wait_for(fetch_elevation_batch(pairs), timeout=8.0)
    except asyncio.TimeoutError:
        elevs = {}
    near_ground = [
        pair for g, pair in zip(gliders, pairs)
        if elevs.get(pair) is not None and _wants_precise_ground(g, elevs[pair])
    ]
    fine: dict[tuple, int | None] = {}
    if near_ground:
        try:
            fine = await asyncio.wait_for(
                fetch_elevation_batch(near_ground, dp=_PRECISE_DP), timeout=8.0)
        except asyncio.TimeoutError:
            fine = {}
    for g, pair in zip(gliders, pairs):
        # Explicit None test, not `or`: a fine reading of 0 m is sea level, and
        # falling back to the coarse value there would undo the resample.
        elev = fine.get(pair)
        if elev is None:
            elev = elevs.get(pair)
        g["agl"] = (g["alt"] - elev) if elev is not None else None
    return gliders


# Only one warm runs at a time process-wide: every viewer sees the same misses
# over the same shared elevation cache, so N sockets must not mean N fetches.
_agl_warm_task: asyncio.Task | None = None


async def _warm_elevations(coarse: list[tuple[float, float]],
                           fine:   list[tuple[float, float]]) -> None:
    """Pull missing ground elevations into the cache, off the frame path."""
    try:
        if coarse:
            await fetch_elevation_batch(coarse)
        if fine:
            await fetch_elevation_batch(fine, dp=_PRECISE_DP)
    except Exception as exc:
        log.warning(f"[ws] elevation warm failed: {exc}")


def _attach_cached_agl(gliders: list[dict]) -> list[dict]:
    """Attach agl to each glider from the warm elevation cache, synchronously.

    /ws/live cannot use _add_agl: it sends a frame every 2 s per viewer, while a
    cold fetch_elevation_batch is rate-limited to 1 req/s and _add_agl waits up
    to 8 s for it.  Awaiting that inline would stall the stream behind
    OpenTopoData for every viewer at once.

    Without this the field was simply absent from the wire — _to_wire only
    copies keys that exist — so `agl` was undefined on every glider the map ever
    drew and the client's airborne filter silently fell through to its
    speed-only fallback, which passes anything on a takeoff roll or a winch
    launch.  Misses go to a background warm and resolve on a later frame; until
    then agl is explicitly null, which the client reads as "unknown".

    Aircraft _wants_precise_ground picks out are resampled at _PRECISE_DP,
    because down there the lattice's own sampling error is several times the
    threshold anyone tests agl against.  One awaiting that finer reading keeps
    the coarse one for a frame or two rather than going null: an approximate
    height is a better answer than none for everything except the
    is-it-on-the-ground question, and that one self-corrects on the next frame.
    """
    global _agl_warm_task
    coarse_misses: list[tuple[float, float]] = []
    fine_misses:   list[tuple[float, float]] = []
    for g in gliders:
        elev = cached_elevation(g["lat"], g["lon"])
        if elev is None:
            coarse_misses.append((g["lat"], g["lon"]))
        elif _wants_precise_ground(g, elev):
            fine = cached_elevation(g["lat"], g["lon"], _PRECISE_DP)
            if fine is None:
                fine_misses.append((g["lat"], g["lon"]))
            else:
                elev = fine
        g["agl"] = (g["alt"] - elev) if elev is not None else None
    if (coarse_misses or fine_misses) and (_agl_warm_task is None or _agl_warm_task.done()):
        # Test for the loop before building the coroutine: constructing it and
        # then failing to schedule it leaves an un-awaited coroutine behind.
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            # No running loop. The agl values computed above are still good;
            # only the background warm is skipped, so misses stay null this pass
            # and resolve on the next call that has one. Degrading here keeps
            # this callable from sync code rather than letting a cache miss
            # raise out of an otherwise fine request.
            pass
        else:
            _agl_warm_task = asyncio.create_task(
                _warm_elevations(coarse_misses, fine_misses))
    return gliders


def _cluster_circling(gliders: list[dict], radius: float = 0.012) -> list[dict]:
    """Greedy proximity clustering of circling gliders (~1.3 km radius at UK latitudes)."""
    # Only unaided soaring aircraft confirm a thermal — see _apply_ogn_fusion.
    candidates = [
        g for g in gliders
        if is_thermal_evidence(g) and g.get("circling") and g.get("vario", 0) > 0.5
    ]
    unclustered = list(candidates)
    clusters = []
    while unclustered:
        seed = unclustered.pop(0)
        members = [seed]
        remaining = []
        for g in unclustered:
            if abs(g["lat"] - seed["lat"]) < radius and abs(g["lon"] - seed["lon"]) < radius:
                members.append(g)
            else:
                remaining.append(g)
        unclustered = remaining
        n = len(members)
        clusters.append({
            "lat":       round(sum(m["lat"]   for m in members) / n, 5),
            "lon":       round(sum(m["lon"]   for m in members) / n, 5),
            "avg_vario": round(sum(m["vario"] for m in members) / n, 2),
            "count":     n,
            "est_alt_m": round(sum(m["alt"]   for m in members) / n),
        })
    return clusters


# The scorecard bootstraps every scored forecast in the window, and the ledger
# only changes when the scoring job runs (every 15 min).  A public endpoint
# that recomputes a month of forecasts per request would hand anyone a way to
# keep both cores busy, so answers are kept for VERIFICATION_CACHE_S and one
# computation runs at a time; a second request for the same window waits for
# the first instead of starting its own.
VERIFICATION_CACHE_S = 600
_verification_cache: dict[float, tuple[float, dict]] = {}
_verification_lock = asyncio.Lock()


@app.get("/verification/summary")
async def verification_summary(days: Annotated[float, Query(gt=0, le=365)] = 30):
    """Per-horizon scorecard of recorded forecasts against what gliders did."""
    key = round(days, 3)
    hit = _verification_cache.get(key)
    if hit and time.monotonic() - hit[0] < VERIFICATION_CACHE_S:
        return hit[1]
    async with _verification_lock:
        hit = _verification_cache.get(key)
        if hit and time.monotonic() - hit[0] < VERIFICATION_CACHE_S:
            return hit[1]
        out = await asyncio.to_thread(ledger.horizon_summary, LEDGER_DB_PATH, days)
        if len(_verification_cache) > 16:
            _verification_cache.clear()
        _verification_cache[key] = (time.monotonic(), out)
        return out


@app.get("/verification/examples")
async def verification_examples(status: str = "supported", horizon_min: int | None = None,
                                limit: Annotated[int, Query(ge=1, le=100)] = 20):
    """Recent forecasts with one status — always with the counts they came from."""
    if status not in ("supported", "contradicted", "unverifiable", "excluded"):
        raise HTTPException(status_code=400, detail="unknown status")
    return await asyncio.to_thread(ledger.examples, LEDGER_DB_PATH, status, horizon_min, limit)


@app.get("/verification/forecast/{forecast_id}")
async def verification_forecast(forecast_id: int):
    """One recorded forecast, its outcome and its stored grid, for replay."""
    d = await asyncio.to_thread(ledger.forecast_detail, LEDGER_DB_PATH, forecast_id)
    if d is None:
        raise HTTPException(status_code=404, detail="no such forecast")
    return d


@app.get("/thermals/active")
async def active_thermals():
    """Return clusters of actively circling gliders as confirmed thermal locations."""
    gliders = await fetch_ogn_gliders()
    return {"thermals": _cluster_circling(gliders)}


@app.get("/elevation")
async def point_elevation(lat: float, lon: float):
    """Ground elevation at a single point (SRTM 30 m).  Returns null if API unavailable."""
    elev = await fetch_elevation_point(lat, lon)
    return {"elevation": elev}


@app.get("/terrain/relief")
async def terrain_relief(lat: Annotated[float, Query(ge=-90, le=90)],
                         lon: Annotated[float, Query(ge=-180, le=180)]):
    """
    The real relief of the patch /predict scans at (lat, lon), for the map's 3D view.

    Same snapped centre and radius as the heatmap, sampled every RELIEF_STEP
    (~100 m) rather than at the 121 points the model's original columns read,
    because a surface built from those is a set of kilometre-wide planes.
    Row-major from the south-west corner, both edges included, like heatmap.
    source is "copernicus" (each point at its own GLO-30 pixel) or "lattice"
    (the interpolated grid the model reads, when Copernicus is unavailable);
    filled counts points with no Copernicus tile taken from the lattice.
    Display only — nothing trains on it.  503 when neither source answers, and
    the client then draws the samples /predict already sent.
    """
    out = await terrain_client.fetch_relief_grid(lat, lon)
    if out is None:
        raise HTTPException(status_code=503, detail="terrain unavailable")
    elev, source, filled = out
    grid_lat, grid_lon = snap_grid_centre(lat, lon)
    return {
        "grid_lat": grid_lat, "grid_lon": grid_lon, "radius": GRID_RADIUS,
        "rows": int(elev.shape[0]), "cols": int(elev.shape[1]),
        "elevation": np.rint(elev).astype(int).ravel().tolist(),
        "source": source, "filled": filled,
    }


@app.get("/ogn/track/{glider_id}")
async def glider_track(glider_id: str):
    """Return the last 8 hours of positions for a single glider."""
    # to_thread, not inline: this is a synchronous sqlite3 query against a table
    # holding a week of the worldwide feed (4+ GB, tens of millions of rows), and
    # sqlite3 holds the GIL across it.  Run on the event loop it stalls /ws/live
    # for every viewer, which is what turned a handful of track requests into
    # minute-long gaps between live frames.
    return {"track": await asyncio.to_thread(fetch_glider_track, glider_id)}


@app.get("/ogn/live")
async def ogn_live(wait_agl: bool = False):
    """Snapshot of the live feed.

    agl comes from the warm elevation cache by default, which makes this return
    immediately.  It used to call _add_agl unconditionally and so paid for a
    rate-limited OpenTopoData batch on every hit — measured at 2.6 s against the
    deployed VM, against an 8 s timeout, for an endpoint the frontend does not
    even call.  Cache misses are warmed in the background and resolve on a later
    request; pass wait_agl=true to block for them instead, which is what a
    one-shot caller that needs agl on the first response wants.
    """
    gliders = await fetch_ogn_gliders()
    gliders = await _add_agl(gliders) if wait_agl else _attach_cached_agl(gliders)
    return {"gliders": _to_wire(gliders)}


@app.get("/ogn/search")
async def ogn_search(q: str, limit: int = 5):
    """Substring match on glider id across the whole live feed.

    The search box used to filter the client's own copy of the glider list,
    which only worked while that copy was the entire planet.  Now that /ws/live
    is scoped to the viewport, the lookup has to run where the full picture
    still exists — otherwise searching for a glider would only ever find one
    already visible on screen, which is the case where you don't need to search.
    """
    lq = q.strip().lower()
    if not lq:
        return {"gliders": []}
    gliders = await fetch_ogn_gliders()
    hits = [g for g in gliders if lq in g["id"].lower()]
    # Prefix matches first: typing a full registration should put it at the top
    # rather than behind whatever else happens to contain the string.
    hits.sort(key=lambda g: (not g["id"].lower().startswith(lq), g["id"]))
    return {"gliders": _to_wire(hits[:max(0, min(limit, 25))])}

@app.get("/ogn/glider/{glider_id}")
async def ogn_glider(glider_id: str):
    """Current state of one aircraft, looked up across the whole live feed.

    /ws/live is scoped to the client's viewport, so an aircraft being followed
    drops out of the stream the moment it leaves the padded bounds — and the
    pinned card then goes on showing its last frame with nothing to say it has
    stopped updating.  This is the viewport-independent lookup that keeps a
    followed aircraft current wherever the map happens to be pointing.

    Exact id match, not /ogn/search's substring one: following "FLR112AC0" must
    never quietly switch to a different aircraft whose id merely contains it.

    A missing id returns null rather than 404.  Landing, or ageing out of
    _GLIDER_TTL_S, is ordinary rather than exceptional, and the client's job
    there is to keep showing the last known state — not to render an error.
    """
    gliders = await fetch_ogn_gliders()
    hit = next((g for g in gliders if g["id"] == glider_id), None)
    if hit is None:
        return {"glider": None}
    return {"glider": _to_wire(_attach_cached_agl([hit]))[0]}


@app.post("/train", dependencies=[Depends(_require_admin)])
async def trigger_train(background_tasks: BackgroundTasks):
    """Manually trigger model retraining in the background."""
    if _training_lock.locked():
        return {"status": "already_running"}
    background_tasks.add_task(_retrain_job)
    return {"status": "started"}


async def _seed_job(days_back: float | None, limit: int, reset: bool = False,
                    priority_only: bool = False, include_priority: bool = True) -> dict | None:
    """Run one seed and fit on it.  Returns its result, or None if it timed out
    or raised -- the one-time Türkiye catch-up records which."""
    async with _training_lock:
        log.info(f"[seed] starting — days_back={days_back}, limit={limit}, reset={reset}, "
                 f"priority_only={priority_only}, include_priority={include_priority}")
        try:
            # Terrain is the bottleneck: ~1 unique 0.1-degree cell per beacon at the
            # SRTM API's 1 req/s cap, so a few thousand beacons runs well past an
            # hour.  On timeout the whole run is discarded unsaved, so keep this
            # generous — it is a background job with a lock, not a request.
            result = await asyncio.wait_for(
                model.seed_from_history(days_back=days_back, limit=limit, reset=reset,
                                        priority_only=priority_only,
                                        include_priority=include_priority),
                timeout=SEED_TIMEOUT,
            )
        except asyncio.TimeoutError:
            log.warning(f"[seed] timed out after {SEED_TIMEOUT}s — nothing saved")
            return None
        except Exception as exc:
            log.error(f"[seed] failed: {exc}")
            return None

        # seed_from_history swallows per-beacon errors, so a run can "succeed"
        # having added nothing at all.  Surface that instead of fitting on nothing.
        if not result or result.get("added", 0) == 0:
            log.error(f"[seed] added no samples — not fitting. result={result}")
            return result
        log.info(f"[seed] {result}")
        # Kept for /training/status: a nightly job nobody can see the result of
        # is indistinguishable from one that is not running.
        model.last_seed = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           **result}

        # Seeding only fills the buffer; fit it so /seed leaves a usable model.
        # Call retrain() directly — _retrain_job would deadlock on the lock held here.
        try:
            log.info("[seed] buffer filled — fitting model")
            await model.retrain()
        except Exception as exc:
            log.error(f"[seed] post-seed retrain failed: {exc}")
        return result


def _priority_catchup_status() -> dict:
    """The one-time Türkiye catch-up: not yet run, or what it did."""
    import config as _cfg
    marker = Path(_cfg.PRIORITY_CATCHUP_MARKER)
    if not marker.exists():
        return {"done": False, "runs": "with the next nightly seed, 02:00 UTC"}
    return {"done": True, **json.loads(marker.read_text(encoding="utf-8"))}


async def _priority_catchup_once() -> bool:
    """
    Take every Türkiye row still on disk, once (see PRIORITY_CATCHUP_DAYS).

    Returns True when it ran tonight, so the ordinary seed that follows skips
    the box.  The marker is written whatever the outcome -- a run that failed
    halfway may already have added rows, and running it again would add them
    twice -- and /training/status shows it.
    """
    import config as _cfg
    marker = Path(_cfg.PRIORITY_CATCHUP_MARKER)
    if marker.exists():
        return False
    log.info(f"[seed] one-time Türkiye catch-up over {_cfg.PRIORITY_CATCHUP_DAYS:g} days")
    result = await _seed_job(days_back=_cfg.PRIORITY_CATCHUP_DAYS, limit=0,
                             reset=False, priority_only=True)
    record = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "days_back": _cfg.PRIORITY_CATCHUP_DAYS,
              "outcome": "completed" if result is not None else "failed or timed out",
              **(result or {})}
    marker.parent.mkdir(parents=True, exist_ok=True)
    tmp = marker.with_name(marker.name + ".tmp")
    tmp.write_text(json.dumps(record, indent=1, default=str), encoding="utf-8")
    tmp.replace(marker)
    log.info(f"[seed] Türkiye catch-up recorded: {record}")
    return True


async def _nightly_seed_job() -> None:
    """
    Build training rows from yesterday, the whole day of it.

    The live sampler only ever sees the aircraft that happen to be airborne in
    the 150 s it gets every five minutes, which is why collection ran at ~200
    samples a day.  Yesterday's beacons are all still on disk — in the hot DB
    while retention covers them, in the Parquet archive once it does not — and
    seed_from_history reads whichever holds them.  This is the job that makes the
    archive part of training rather than a backup nobody opens.

    02:00 UTC: after the archive export has written yesterday, and in the hours
    when no European daylight sampling is competing for the meteo allowance.
    """
    log.info("[seed] nightly run starting")
    caught_up = await _priority_catchup_once()
    await _seed_job(days_back=1, limit=NIGHTLY_SEED_LIMIT, reset=False,
                    include_priority=not caught_up)


@app.post("/seed", dependencies=[Depends(_require_admin)])
async def seed_from_history(
    background_tasks: BackgroundTasks,
    days_back: float | None = None,
    limit: int = 5000,
    reset: bool = False,
    priority_only: bool = False,
):
    """
    Backfill the training buffer from historical beacon DB records.

    Fetches archived NWP meteo once per (0.5° × 0.5° × hour) bucket and
    builds feature vectors for every sampled beacon. Runs in the background;
    check server logs for progress. Triggers a retrain automatically when done
    if the buffer crosses the minimum sample threshold.

    - days_back: how many days of history to scan (default: the whole beacon
      retention window, BEACON_RETENTION_DAYS). Values past that window are
      clamped with a warning — the older beacons have already been purged.
    - limit: max beacon rows to process (default 5000; sampled uniformly across the window)
    - reset: discard the existing buffer first so the rebuild replaces it rather
      than appending (use after a feature-pipeline correction)
    - priority_only: take only the rows inside config.PRIORITY_BBOX (Türkiye),
      every labelable one up to PRIORITY_SEED_LIMIT per source. The one-off
      backfill of what earlier worldwide seeds sampled past; every seed already
      takes these rows first.
    """
    if _training_lock.locked():
        return {"status": "already_running"}
    background_tasks.add_task(_seed_job, days_back, limit, reset, priority_only)
    return {"status": "started", "days_back": days_back, "limit": limit, "reset": reset,
            "priority_only": priority_only}

# Fields the frontend actually reads. `seen_at` is deliberately excluded: it is
# internal TTL bookkeeping, was being sent 43,200x/day per viewer, and leaked
# server state. Coordinates are rounded to 5 dp (~1 m) — far beyond what a
# 50 m grid or a map pixel can resolve, and it compresses much better.
# ac_type/ac_type_name let the client distinguish a sailplane from a paraglider
# instead of labelling everything "glider".  Unclassifiable traffic is no longer
# among the possibilities: DISPLAY_AC_TYPES rejects it at the parse boundary, so
# every value on the wire is one of glider / hang glider / paraglider.
_WIRE_FIELDS = ("id", "lat", "lon", "alt", "vario", "heading",
                "speed_kmh", "circling", "is_tow", "under_tow", "agl",
                "ac_type", "ac_type_name")
_COORD_DP = 5


def _to_wire(gliders: list[dict]) -> list[dict]:
    """Trim gliders to the fields the client uses, at sane precision."""
    out = []
    for g in gliders:
        w = {k: g[k] for k in _WIRE_FIELDS if k in g}
        if "lat" in w:
            w["lat"] = round(w["lat"], _COORD_DP)
        if "lon" in w:
            w["lon"] = round(w["lon"], _COORD_DP)
        out.append(w)
    return out


def _positions_to_wire(new_pos: dict[str, list[dict]]) -> dict[str, list[dict]]:
    return {
        gid: [
            {"lat": round(p["lat"], _COORD_DP),
             "lon": round(p["lon"], _COORD_DP),
             "alt": p["alt"]}
            for p in positions
        ]
        for gid, positions in new_pos.items()
    }


Bounds = tuple[float, float, float, float]   # lat_min, lat_max, lon_min, lon_max


def _parse_bounds(raw: object) -> Bounds | None:
    """Validate a client viewport message.

    Returns None for anything malformed, and the caller reads None as "no
    filter" — a client that sends nonsense keeps the old worldwide behaviour
    instead of silently receiving an empty map.  A span of a full 360 degrees is
    also None: it selects everything, so filtering would only burn CPU.
    """
    if not isinstance(raw, dict):
        return None
    try:
        lat_min, lat_max = float(raw["lat_min"]), float(raw["lat_max"])
        lon_min, lon_max = float(raw["lon_min"]), float(raw["lon_max"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (lat_min <= lat_max and lon_min <= lon_max):
        return None
    if lon_max - lon_min >= 360.0:
        return None
    return lat_min, lat_max, lon_min, lon_max


def _in_bounds(g: dict, b: Bounds) -> bool:
    lat_min, lat_max, lon_min, lon_max = b
    if not (lat_min <= g["lat"] <= lat_max):
        return False
    # Leaflet reports longitudes outside +/-180 once the view crosses the
    # antimeridian, while a beacon's lon is always inside it.  Test the wrapped
    # copies too, else the Pacific edge of the map goes blank.
    lon = g["lon"]
    return any(lon_min <= lon + off <= lon_max for off in (0.0, 360.0, -360.0))


# How long the first frame waits for the client to say where it is looking.
#
# Without this wait the stream opens unfiltered, so frame 1 carries every glider
# on the planet and frame 2 — once the viewport has been read — carries only the
# handful on screen.  The client draws both, so the map fills with hundreds of
# aircraft and then empties itself seconds later, which reads as "all the
# gliders disappeared" rather than as the filter engaging.
#
# The client sends its bounds from onopen, so this is a round trip, not a poll.
# Expiring is not an error: a frontend that never sends bounds is an older one,
# and it still gets the full feed exactly as before — one frame later.
_BOUNDS_GRACE_S = 2.0


@app.websocket("/ws/live")
async def websocket_live(ws: WebSocket):
    """Live glider stream, scoped to the client's map viewport.

    The client sends {"bounds": {lat_min, lat_max, lon_min, lon_max}} on connect
    and on every map move; anything outside is dropped before serialisation.
    Without it each viewer downloaded every glider on the planet every 2 s in
    order to draw the handful actually on screen.  Bounds stay optional: a
    client that never sends any still gets the full feed, so an older frontend
    against a newer backend degrades to the previous behaviour rather than to a
    blank map.
    """
    await ws.accept()
    bounds: Bounds | None = None
    declared = asyncio.Event()          # client has told us where it is looking

    async def _read_client() -> None:
        """Apply viewport updates until the socket closes."""
        nonlocal bounds
        try:
            while True:
                try:
                    msg = json.loads(await ws.receive_text())
                except ValueError:
                    continue            # malformed frame — keep the current viewport
                if isinstance(msg, dict) and "bounds" in msg:
                    bounds = _parse_bounds(msg["bounds"])
                    declared.set()
        except (WebSocketDisconnect, RuntimeError):
            pass                        # the send loop notices and tears down

    reader = asyncio.create_task(_read_client())
    # Per-connection cursor: every viewer reads the same beacons at its own pace.
    cursor = beacon_cursor()
    try:
        try:
            await asyncio.wait_for(declared.wait(), timeout=_BOUNDS_GRACE_S)
        except asyncio.TimeoutError:
            pass                        # no viewport declared — send the full feed
        while True:
            try:
                gliders         = await fetch_ogn_gliders()
                new_pos, cursor = drain_beacon_buffers(cursor)
            except Exception as e:
                log.warning(f"[ws] glider fetch failed: {e}")
                gliders = []
                new_pos = {}
            if bounds is not None:
                gliders = [g for g in gliders if _in_bounds(g, bounds)]
                # Track updates follow the markers: a glider that is not being
                # drawn has no path to extend.
                visible = {g["id"] for g in gliders}
                new_pos = {k: v for k, v in new_pos.items() if k in visible}
            await ws.send_text(json.dumps({
                "gliders":       _to_wire(_attach_cached_agl(gliders)),
                "new_positions": _positions_to_wire(new_pos),
            }))
            await asyncio.sleep(WS_FRAME_INTERVAL)
    except (WebSocketDisconnect, RuntimeError):
        pass  # client navigated away — normal teardown
    finally:
        reader.cancel()


# --- Shared to-do list --------------------------------------------------------
# Read by /to-do-list (frontend/public/to-do-list.html). Registered before the
# SPA catch-all below, which would otherwise answer /todo with the map app.
from data import todo_store
app.include_router(todo_store.make_router(_require_admin))


# --- Static frontend ----------------------------------------------------------
def _static_file(static_dir: Path, full_path: str) -> Path | None:
    """The built file ``full_path`` names under ``static_dir``, or None.

    The path is tried as given and then with ``.html`` appended. The frontend
    builds two pages — the map app (``index.html``) and the landing page
    (``about.html``) — and the second form is what lets the landing page answer
    at ``/about`` rather than only at ``/about.html``, the same URL Vite's dev
    server gives it.
    """
    root = static_dir.resolve()
    rel = full_path.strip("/")
    if not rel:
        return None
    for name in (rel, f"{rel}.html"):
        candidate = (root / name).resolve()
        # Guard against ../ traversal escaping the static root
        if candidate.is_file() and candidate.is_relative_to(root):
            return candidate
    return None


# Registered last on purpose: a mount at "/" swallows every path, so all API
# routes above must already be registered to keep matching first.
if STATIC_DIR.is_dir() and (STATIC_DIR / "index.html").exists():
    _index = STATIC_DIR / "index.html"

    # Hashed Vite bundles are immutable — let the browser cache them hard.
    # Guarded: StaticFiles raises at import time if the directory is missing, which
    # would take down the API too rather than degrading to the SPA fallback.
    if (STATIC_DIR / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")
    else:
        log.warning(f"[static] no assets/ under {STATIC_DIR} — serving via SPA fallback only")

    @app.get("/", include_in_schema=False)
    async def _spa_root():
        return FileResponse(_index)

    @app.get("/{full_path:path}", include_in_schema=False)
    async def _spa_fallback(full_path: str):
        """Serve real files when they exist, else fall back to index.html."""
        return FileResponse(_static_file(STATIC_DIR, full_path) or _index)

    log.info(f"[static] serving frontend from {STATIC_DIR}")
else:
    log.info(f"[static] no frontend build at {STATIC_DIR} — API only")
