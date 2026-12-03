"""
IGC flight logs as training rows.

Türkiye is where the model is used and where OGN hears almost nothing: 188
climbing-circling fixes in 52 days, one fix a minute through phone apps,
against 1.7 s in the Alps (see "Türkiye first" in CLAUDE.md).  A pilot's own
IGC log records a fix every 1-5 s, so a handful of local flights carries more
labelled lift than weeks of the feed.  This module turns one log into the same
(iso_ts, lat, lon, alt_amsl, vario, circling) rows the beacon DB holds, and
ThermalModel._rows_to_buffer does the rest exactly as it does for the seed:
historical weather fetched strictly, the solar floor, the AGL floor, the
thermal-top ceiling and _label_for.

What a log does not carry, and how it is derived here:

- **circling.** OGN's flag is the turn rate the tracker itself reports
  (`rot`, |rate| > 8 deg/s).  A log has only positions, so the rate is the net
  change of ground-track heading across a WINDOW_S window centred on the fix.
  A thermalling circle is 15-30 s (12-24 deg/s) and keeps one direction, so it
  stays above the threshold; S-turns and course corrections cancel out.
- **vario.** The altitude change across the same window, from pressure
  altitude when the logger records it (an offset QNH does not matter for a
  rate), else GNSS altitude.  The window spans roughly one circle, so the
  climb is averaged over the circle rather than read off one noisy second.
- **altitude.** GNSS altitude is AMSL, like the feed; pressure altitude is
  standard-atmosphere and can be off by 100 m or more, so it is used only
  when the GNSS column is empty.

Rows are thinned to one per SAMPLE_EVERY_S per flight.  Every fix of a
3 h log is 10,000 rows of one aircraft whose neighbours say the same thing;
the feed gives one aircraft one row per cycle for the same reason.

Tows and engines need no special case for the labels: an aerotow or winch
launch and a motor climb are straight and climbing, which is the ambiguous
band _label_for discards.  A logger that records engine noise (ENL) or a
means-of-propulsion sensor (MOP) still has those fixes dropped, so a motor
glider circling under power is never a positive.

The pilot's name and glider in the header are never read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

import numpy as np

WINDOW_S = 20.0           # seconds; about one thermalling circle
MIN_SPAN_S = 10.0         # a window shorter than this (gaps) gives no estimate
CIRCLING_DEG_S = 8.0      # the same threshold ogn_client applies to `rot`
SAMPLE_EVERY_S = 60.0     # at most one row per flight per minute
ENGINE_THRESHOLD = 500    # ENL / MOP read 000-999; a running engine is far above
MAX_SPEED_KMH = 400.0     # ogn_client._MAX_SPEED_KMH: faster than any soaring aircraft
MIN_MOVE_M = 2.0          # below this between fixes the track has no heading

_DATE_RE = re.compile(r"^HFDTE(?:DATE:)?(\d{2})(\d{2})(\d{2})")
_B_RE = re.compile(r"^B(\d{2})(\d{2})(\d{2})(\d{2})(\d{5})([NS])(\d{3})(\d{5})([EW])([AV])"
                   r"([-\d]\d{4})([-\d]\d{4})")
_EARTH_R = 6_371_000.0


@dataclass
class Fix:
    t: datetime          # UTC
    lat: float
    lon: float
    alt_gnss: float      # m AMSL, 0 when the logger did not record it
    alt_press: float     # m, ISA standard pressure altitude, 0 when absent
    engine: bool


def _extensions(line: str) -> dict[str, tuple[int, int]]:
    """I record: which byte range of each B record holds which extension."""
    out = {}
    try:
        n = int(line[1:3])
        for k in range(n):
            grp = line[3 + 7 * k: 10 + 7 * k]
            out[grp[4:7]] = (int(grp[0:2]), int(grp[2:4]))   # 1-based, inclusive
    except (ValueError, IndexError):
        pass
    return out


def parse(text: str) -> list[Fix]:
    """
    Every valid fix in an IGC file, in time order.

    Fixes flagged V (no 3D GPS fix) are dropped.  A time that runs backwards
    by more than 12 h is a flight across UTC midnight and moves to the next
    day.  A file with no HFDTE date gives nothing: weather is fetched by date,
    and a guessed date would attach the wrong day's weather to a real label.
    """
    day: date | None = None
    ext: dict[str, tuple[int, int]] = {}
    fixes: list[Fix] = []
    offset = timedelta(0)
    last_t: datetime | None = None
    for raw in text.splitlines():
        line = raw.rstrip("\r\n")
        if day is None and line.startswith("HFDTE"):
            m = _DATE_RE.match(line)
            if m:
                d, mo, y = (int(g) for g in m.groups())
                try:
                    day = date(2000 + y, mo, d)
                except ValueError:
                    return []
            continue
        if line.startswith("I"):
            ext = _extensions(line)
            continue
        if not line.startswith("B") or day is None:
            continue
        m = _B_RE.match(line)
        if not m:
            continue
        hh, mi, ss = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if hh > 23 or mi > 59 or ss > 59:
            continue
        lat = int(m.group(4)) + int(m.group(5)) / 60000.0
        lon = int(m.group(7)) + int(m.group(8)) / 60000.0
        if m.group(6) == "S":
            lat = -lat
        if m.group(9) == "W":
            lon = -lon
        if m.group(10) != "A" or abs(lat) > 90 or abs(lon) > 180:
            continue
        t = datetime(day.year, day.month, day.day, hh, mi, ss, tzinfo=timezone.utc) + offset
        if last_t is not None and t < last_t - timedelta(hours=12):
            offset += timedelta(days=1)
            t += timedelta(days=1)
        engine = False
        for code in ("ENL", "MOP"):
            if code in ext:
                a, b = ext[code]
                try:
                    engine = engine or int(line[a - 1:b]) >= ENGINE_THRESHOLD
                except ValueError:
                    pass
        try:
            press, gnss = float(int(m.group(11))), float(int(m.group(12)))
        except ValueError:
            continue
        fixes.append(Fix(t, lat, lon, gnss, press, engine))
        last_t = t
    return _plausible(fixes)


def _dist_m(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp = p2 - p1
    dl = np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * _EARTH_R * np.arcsin(np.sqrt(np.minimum(a, 1.0)))


def _bearing(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dl = np.radians(lon2 - lon1)
    y = np.sin(dl) * np.cos(p2)
    x = np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dl)
    return np.degrees(np.arctan2(y, x))


def _plausible(fixes: list[Fix]) -> list[Fix]:
    """Drop repeated timestamps and fixes the previous kept one cannot reach."""
    out: list[Fix] = []
    for f in fixes:
        if out:
            prev = out[-1]
            dt = (f.t - prev.t).total_seconds()
            if dt <= 0:
                continue
            if _dist_m(prev.lat, prev.lon, f.lat, f.lon) / dt * 3.6 > MAX_SPEED_KMH:
                continue
        out.append(f)
    return out


def derive(fixes: list[Fix]) -> list[tuple[str, float, float, float, float, bool, bool]]:
    """
    (iso_ts, lat, lon, alt_amsl, vario, circling, engine) for every fix whose
    window holds at least MIN_SPAN_S of track.  The window never reaches past
    WINDOW_S / 2 either side, so a gap is never bridged: beside one, and at
    the ends of the log, the estimate uses the half that exists.  A log
    sparser than one fix per MIN_SPAN_S gives nothing.
    """
    n = len(fixes)
    if n < 3:
        return []
    t = np.array([(f.t - fixes[0].t).total_seconds() for f in fixes])
    lat = np.array([f.lat for f in fixes])
    lon = np.array([f.lon for f in fixes])
    gnss = np.array([f.alt_gnss for f in fixes])
    press = np.array([f.alt_press for f in fixes])
    # A column the logger left at zero throughout is not recorded.
    has_press = np.count_nonzero(press) > n // 2
    has_gnss = np.count_nonzero(gnss) > n // 2
    if not (has_press or has_gnss):
        return []
    climb_alt = press if has_press else gnss
    amsl = gnss if has_gnss else press

    # Heading of the segment arriving at each fix, unwrapped so a circle
    # accumulates 360 deg.  A segment too short to have a direction keeps the
    # previous heading, so a pause contributes no turn.
    seg = _bearing(lat[:-1], lon[:-1], lat[1:], lon[1:])
    moved = _dist_m(lat[:-1], lon[:-1], lat[1:], lon[1:]) >= MIN_MOVE_M
    heading = np.empty(n)
    heading[0] = seg[0] if moved[0] else 0.0
    cur = heading[0]
    for i in range(1, n):
        if moved[i - 1]:
            cur = seg[i - 1]
        heading[i] = cur
    heading = np.degrees(np.unwrap(np.radians(heading)))

    lo = np.searchsorted(t, t - WINDOW_S / 2, side="left")
    hi = np.searchsorted(t, t + WINDOW_S / 2, side="right") - 1
    span = t[hi] - t[lo]
    ok = span >= MIN_SPAN_S
    with np.errstate(invalid="ignore", divide="ignore"):
        vario = (climb_alt[hi] - climb_alt[lo]) / span
        turn = (heading[hi] - heading[lo]) / span
    # A fix whose window holds a powered fix is powered too: its turn and
    # climb were measured partly under the engine.  Without this the seconds
    # after a motor glider shuts down mid-circle read as a thermal.
    eng = np.concatenate([[0], np.cumsum([f.engine for f in fixes])])
    engine = (eng[hi + 1] - eng[lo]) > 0

    out = []
    for i in np.flatnonzero(ok):
        out.append((fixes[i].t.isoformat(), float(lat[i]), float(lon[i]), float(amsl[i]),
                    round(float(vario[i]), 2), bool(abs(turn[i]) > CIRCLING_DEG_S),
                    bool(engine[i])))
    return out


def training_rows(text: str, every_s: float = SAMPLE_EVERY_S) -> list[tuple]:
    """
    The labelable rows of one log, at most one per `every_s`, in the
    (iso_ts, lat, lon, alt_amsl, vario, circling) shape _rows_to_buffer takes.

    Only rows _label_for can label are kept, so the weather and terrain
    budget is spent on nothing that is discarded afterwards — the same reason
    the seed filters in SQL.  Engine fixes are dropped.
    """
    return rows_from_fixes(parse(text), every_s)


def rows_from_fixes(fixes: list[Fix], every_s: float = SAMPLE_EVERY_S) -> list[tuple]:
    """training_rows for a track that did not come from an IGC file (data/movebank.py)."""
    from models.thermal_model import _label_for
    out: list[tuple] = []
    next_ok: datetime | None = None
    for ts, lat, lon, alt, vario, circling, engine in derive(fixes):
        if engine or _label_for(circling, vario) is None:
            continue
        t = datetime.fromisoformat(ts)
        if next_ok is not None and t < next_ok:
            continue
        out.append((ts, lat, lon, alt, vario, int(circling)))
        next_ok = t + timedelta(seconds=every_s)
    return out


# ---------------------------------------------------------------------------
# Which files have been imported
# ---------------------------------------------------------------------------
# Logs are copied into config.IGC_DIR by hand (scp to the data volume); the
# import takes the ones it has not seen.  A file is known by its content hash,
# not its name, so a log uploaded twice under two names is imported once.
# A file is marked as soon as a run has taken its rows, whatever the run's
# outcome: rows already added would be added again by a retry (the same rule
# as the Türkiye catch-up marker).  Delete its entry to import it again.

LEDGER_NAME = "imported.json"


def _sha256(path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_ledger(igc_dir) -> dict:
    import json
    from pathlib import Path
    p = Path(igc_dir) / LEDGER_NAME
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def _write_ledger(igc_dir, ledger: dict) -> None:
    import json, os, tempfile
    from pathlib import Path
    d = Path(igc_dir)
    fd, tmp = tempfile.mkstemp(dir=d, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(ledger, fh, indent=1, sort_keys=True)
    os.replace(tmp, d / LEDGER_NAME)


def pending(igc_dir) -> list:
    """IGC logs and Movebank CSV exports in igc_dir not yet imported, oldest first."""
    from pathlib import Path
    d = Path(igc_dir)
    if not d.is_dir():
        return []
    done = _read_ledger(d)
    files = sorted((p for p in d.iterdir()
                    if p.is_file() and p.suffix.lower() in (".igc", ".csv")),
                   key=lambda p: (p.stat().st_mtime, p.name))
    return [p for p in files if _sha256(p) not in done]


def file_rows(path, every_s: float = SAMPLE_EVERY_S) -> list[tuple]:
    """Training rows from one dropped file: an IGC log, or a Movebank CSV export."""
    from pathlib import Path
    p = Path(path)
    if p.suffix.lower() == ".csv":
        from data import movebank
        return movebank.training_rows(p.read_text(encoding="utf-8", errors="replace"), every_s)
    return training_rows(p.read_text(encoding="ascii", errors="replace"), every_s)


def status(igc_dir) -> dict:
    """Counts only: file names can carry a pilot's name, and /training/status is public."""
    ledger = _read_ledger(igc_dir)
    return {"imported_files": len(ledger),
            "imported_rows": sum(int(e.get("rows", 0)) for e in ledger.values()),
            "pending_files": len(pending(igc_dir))}


async def import_pending(model, igc_dir, max_files: int, every_s: float = SAMPLE_EVERY_S,
                         time_budget_s: float | None = None) -> dict:
    """
    Read up to `max_files` new logs, put their labelable rows through
    model._rows_to_buffer and mark them imported.  Returns what it did.
    """
    from datetime import datetime, timezone
    from pathlib import Path
    files = pending(igc_dir)[:max(0, max_files)]
    rows: list[tuple] = []
    per_file: dict[str, dict] = {}
    unreadable = 0
    for p in files:
        try:
            got = file_rows(p, every_s)
        except Exception:
            got = None
            unreadable += 1
        per_file[_sha256(p)] = {"file": Path(p).name, "rows": len(got or []),
                                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                **({"unreadable": True} if got is None else {})}
        rows.extend(got or [])
    counts = (await model._rows_to_buffer(rows, time_budget_s=time_budget_s)
              if rows else {"added": 0})
    if per_file:
        ledger = _read_ledger(igc_dir)
        ledger.update(per_file)
        _write_ledger(igc_dir, ledger)
    return {"files": len(files), "unreadable_files": unreadable, "rows": len(rows),
            **counts, "pending_files": len(pending(igc_dir))}


# ---------------------------------------------------------------------------
# Dry run: look at what a file would give, touching nothing
# ---------------------------------------------------------------------------

def _dry_run(paths: list[str], every_s: float, csv_out: str | None) -> int:
    """
    For each file: fixes read, rows kept, positives and negatives.  Writes
    no buffer, no ledger and fetches nothing.  --csv writes every kept row
    (time, position, altitude, vario, circling, label) for a map viewer, so
    the rows can be laid over the track and checked by eye.
    """
    import csv as _csv
    from pathlib import Path
    from models.thermal_model import _label_for
    out_rows = []
    for p in paths:
        p = Path(p)
        try:
            rows = file_rows(p, every_s)
        except Exception as exc:
            print(f"{p.name}: unreadable ({type(exc).__name__}: {exc})")
            continue
        if p.suffix.lower() == ".igc":
            fixes = parse(p.read_text(encoding="ascii", errors="replace"))
            span = (f"{fixes[0].t:%Y-%m-%d %H:%M}-{fixes[-1].t:%H:%M} UTC, "
                    f"{len(fixes)} fixes, median spacing "
                    f"{np.median(np.diff([f.t.timestamp() for f in fixes])):.0f} s"
                    if len(fixes) > 1 else f"{len(fixes)} fixes")
        else:
            from data import movebank
            segs = movebank.tracks(p.read_text(encoding="utf-8", errors="replace"))
            span = f"{len(segs)} track segment(s), {sum(len(s) for s in segs)} fixes"
        labels = [_label_for(bool(c), v) for *_, v, c in rows]
        print(f"{p.name}: {span}; rows kept {len(rows)} "
              f"(positive {labels.count(1)}, negative {labels.count(0)})")
        for r, lab in zip(rows, labels):
            out_rows.append((p.name, *r, lab))
    if csv_out:
        with open(csv_out, "w", newline="", encoding="utf-8") as fh:
            w = _csv.writer(fh)
            w.writerow(["file", "time_utc", "lat", "lon", "alt_m", "vario_ms", "circling", "label"])
            w.writerows(out_rows)
        print(f"wrote {len(out_rows)} rows to {csv_out}")
    print("Nothing was written to the buffer.  Weather, the AGL floor and the "
          "thermal-top ceiling are applied only on import, so the import keeps "
          "fewer rows than this.")
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(
        description="Dry run: what an IGC log or Movebank CSV would give, touching nothing.")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--every", type=float, default=SAMPLE_EVERY_S, help="seconds between rows")
    ap.add_argument("--csv", help="write the kept rows here")
    a = ap.parse_args()
    raise SystemExit(_dry_run(a.files, a.every, a.csv))
