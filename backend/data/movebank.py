"""
GPS-tracked soaring birds as training rows.

Storks, eagles and vultures climb in thermals the way a glider does, and they
cross Türkiye in their hundreds of thousands: the Bosphorus and the
Belen/İskenderun corridor are among the main bottlenecks of the eastern
flyway.  Researchers publish their tags on Movebank (movebank.org).  One
white-stork study logged soaring in 55,643 thermals from 151 birds.  Where
OGN hears a Turkish paraglider once a minute, a tag in burst mode records a
fix every second.

This turns a Movebank CSV export into data/igc.py fixes and sends them down
the same path: turn rate and vario over the 20 s window, the same circling
threshold, one row a minute per track, _label_for, then _rows_to_buffer with
strict weather, the AGL floor and the thermal-top ceiling.  A circling,
climbing stork is a positive; a stork gliding straight and sinking is a true
absence, exactly as for a glider.  (Birds also ride ridge lift; the
thermal-top ceiling and the circling test drop most of it, as they do for
gliders.)

Drop the export into config.IGC_DIR with the IGC logs; the import treats a
.csv as a Movebank file.

What it needs from a study, and what it costs:

- **Fix spacing.** The window needs 10 s of track, so only fixes logged
  seconds apart are usable: burst-mode or high-frequency studies.  A tag
  that fixes every 5-15 minutes gives no rows at all, and the import says
  so (rows 0), rather than guessing a turn rate from two points.
- **Licence.** Every Movebank study has its own terms, and many need the
  owner's permission.  Read them before downloading; record the study id
  and its licence beside the file.
- **Altitude.** Movebank columns are tried in order: height-above-msl, then
  height-above-ellipsoid (off by the geoid, about +30-40 m over Türkiye:
  harmless for vario, a few tens of metres of AGL), then height-raw.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

from data.igc import SAMPLE_EVERY_S, Fix, _plausible, rows_from_fixes

ID_COLUMNS = ("individual-local-identifier", "tag-local-identifier", "individual-id", "tag-id")
ALT_COLUMNS = ("height-above-msl", "height-above-ellipsoid", "height-raw")
SPLIT_GAP_S = 60.0     # a pause longer than this starts a new track (bursts are separate)


def _time(s: str) -> datetime | None:
    s = s.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%fZ",
                "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)   # Movebank is UTC
        except ValueError:
            continue
    return None


def tracks(text: str) -> list[list[Fix]]:
    """Fixes per animal, split at gaps longer than SPLIT_GAP_S, each in time order."""
    reader = csv.DictReader(io.StringIO(text))
    cols = reader.fieldnames or []
    if "location-lat" not in cols or "location-long" not in cols or "timestamp" not in cols:
        raise ValueError("not a Movebank export: needs timestamp, location-lat, location-long")
    id_col = next((c for c in ID_COLUMNS if c in cols), None)
    alt_col = next((c for c in ALT_COLUMNS if c in cols), None)
    if alt_col is None:
        return []
    by_id: dict[str, list[Fix]] = {}
    for r in reader:
        if r.get("visible", "true").strip().lower() == "false":   # flagged outlier in Movebank
            continue
        t = _time(r["timestamp"])
        try:
            lat, lon, alt = float(r["location-lat"]), float(r["location-long"]), float(r[alt_col])
        except (TypeError, ValueError):
            continue
        if t is None or abs(lat) > 90 or abs(lon) > 180:
            continue
        by_id.setdefault(r.get(id_col, "") if id_col else "", []).append(
            Fix(t, lat, lon, alt, 0.0, False))
    out = []
    for fixes in by_id.values():
        fixes.sort(key=lambda f: f.t)
        seg: list[Fix] = []
        for f in fixes:
            if seg and (f.t - seg[-1].t) > timedelta(seconds=SPLIT_GAP_S):
                out.append(_plausible(seg))
                seg = []
            seg.append(f)
        if seg:
            out.append(_plausible(seg))
    return [s for s in out if len(s) >= 3]


def training_rows(text: str, every_s: float = SAMPLE_EVERY_S) -> list[tuple]:
    """The labelable rows of every track in one export."""
    rows: list[tuple] = []
    for seg in tracks(text):
        rows.extend(rows_from_fixes(seg, every_s))
    return rows
