"""
thermal.kk7.ch hotspots as a candidate column: where pilots have climbed before.

kk7 (M. von Känel) maps the probability of a usable climb from IGC flight
logs alone, with no weather model, so it is evidence independent of
everything this model is built from.  It covers Türkiye from paragliding logs,
where OGN hears almost nothing.  Its method is the one evaluation/
thermal_blocks.py reproduced on our own archive (+0.009 to +0.017 over hires
terrain), so this asks the same question with kk7's far denser coverage.

LICENCE, read before using any of this (checked on the site, 3 Dec 2026):
  - CC BY-NC-SA 4.0.  The site's own words: "NonCommercial means: the maps
    must not be used in commercial applications (paid apps, apps with paid
    features or ads, commercial services) without a" licence from its author.
  - ShareAlike: anything adapted from it is under the same licence.
  - So this is evaluation-only.  Nothing here feeds the live model, the
    buffer or a served map, and it must not until the author has licensed
    it for ThermalSense.  A trained model that used these columns would be
    an adaptation.
  - Its robots.txt disallows ClaudeBot / anthropic-ai / Claude-Web from the
    whole site and every crawler from /api/, where the data lives.  This
    module therefore fetches nothing: it reads a file a person downloaded
    from the site's own "Download Hotspots" button.

What a hotspot is not: it has no time and no weather, so it cannot become a
training row (those need the hour's weather, fetched strictly).  It can only
be a per-place column, like the climatology prior and the 3D blocks.

Columns per row:

  kk7_near_m   distance to the nearest hotspot (m)
  kk7_w500     sum of strength x exp(-d / 500 m) over hotspots within 3 km
  kk7_max1k    strongest hotspot within 1 km (0 when none)
  kk7_n3k      hotspots within 3 km

    python -m evaluation.kk7 compute --buffer B --kml hotspots1.kml [--kml ...] --out kk7.npz
    python -m evaluation.kk7 score --buffer B --hires hires_under.npz --kk7 kk7.npz
"""

from __future__ import annotations

import argparse
import re
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

import numpy as np

COLUMNS = ("kk7_near_m", "kk7_w500", "kk7_max1k", "kk7_n3k")
_EARTH_R = 6_371_000.0
_BIN_DEG = 0.05
_REACH_M = 3000.0
_NUM = re.compile(r"(-?\d+(?:\.\d+)?)\s*%?")
_COL_AGL = 21


def _strength(*texts: str | None) -> float:
    """The first number in the placemark's name, description or data; a
    percentage becomes a fraction.  1.0 when none is given."""
    for t in texts:
        if not t:
            continue
        m = _NUM.search(t)
        if m:
            v = float(m.group(1))
            return v / 100.0 if (m.group(0).strip().endswith("%") or v > 1.0) else v
    return 1.0


def read_kml(text: str) -> np.ndarray:
    """(lat, lon, strength) for every Point placemark in a KML document."""
    root = ET.fromstring(text)
    out = []
    for pm in root.iter():
        if not pm.tag.endswith("Placemark"):
            continue
        coords = name = desc = None
        data = []
        for el in pm.iter():
            tag = el.tag.rsplit("}", 1)[-1]
            if tag == "Point":
                for c in el.iter():
                    if c.tag.endswith("coordinates") and c.text:
                        coords = c.text.strip()
            elif tag == "name":
                name = el.text
            elif tag == "description":
                desc = el.text
            elif tag in ("value", "SimpleData"):
                data.append(el.text)
        if not coords:
            continue
        lon, lat = (float(v) for v in coords.split()[0].split(",")[:2])
        out.append((lat, lon, _strength(*data, name, desc)))
    return np.array(out, dtype=float).reshape(-1, 3)


def _dist_m(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = (np.sin((p2 - p1) / 2) ** 2
         + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2)
    return 2 * _EARTH_R * np.arcsin(np.sqrt(np.minimum(a, 1.0)))


def columns_for(lat: np.ndarray, lon: np.ndarray, spots: np.ndarray) -> np.ndarray:
    """The COLUMNS at each point.  NaN for kk7_near_m when no hotspot is within
    reach: a place kk7 has no flights over is unknown, not cold."""
    grid = defaultdict(list)
    for k, (la, lo, _) in enumerate(spots):
        grid[(int(np.floor(la / _BIN_DEG)), int(np.floor(lo / _BIN_DEG)))].append(k)
    out = np.full((len(lat), len(COLUMNS)), np.nan)
    for i, (la, lo) in enumerate(zip(lat, lon)):
        bi, bj = int(np.floor(la / _BIN_DEG)), int(np.floor(lo / _BIN_DEG))
        idx = [k for di in (-1, 0, 1) for dj in (-1, 0, 1) for k in grid.get((bi + di, bj + dj), ())]
        if not idx:
            out[i] = [np.nan, 0.0, 0.0, 0.0]
            continue
        s = spots[idx]
        d = _dist_m(la, lo, s[:, 0], s[:, 1])
        near = d <= _REACH_M
        out[i] = [d.min() if near.any() else np.nan,
                  float((s[near, 2] * np.exp(-d[near] / 500.0)).sum()),
                  float(s[d <= 1000.0, 2].max()) if (d <= 1000.0).any() else 0.0,
                  float(near.sum())]
    return out


def _load_buffer(path: str):
    with np.load(path, allow_pickle=False) as d:
        return d["X"], d["y"].astype(int)


def cmd_compute(args) -> int:
    from evaluation.surface_flux import _fingerprint
    X, _ = _load_buffer(args.buffer)
    spots = np.concatenate([read_kml(Path(p).read_text(encoding="utf-8", errors="replace"))
                            for p in args.kml])
    spots = np.unique(np.round(spots, 6), axis=0)
    print(f"{len(spots)} hotspots from {len(args.kml)} file(s); strength "
          f"{spots[:, 2].min():.2f}-{spots[:, 2].max():.2f}", flush=True)
    t0 = time.time()
    feats = columns_for(X[:, 0], X[:, 1], spots)
    np.savez(args.out, fingerprint=np.array(_fingerprint(X)), columns=np.array(COLUMNS),
             feats=feats, licence=np.array("CC BY-NC-SA 4.0, thermal.kk7.ch: evaluation only"))
    print(f"{time.time() - t0:.0f}s; rows within 3 km of a hotspot "
          f"{np.isfinite(feats[:, 0]).mean():.1%}; wrote {args.out}")
    return 0


def cmd_score(args) -> int:
    """The same comparison as surface_flux.score, with kk7's columns."""
    import evaluation.surface_flux as sf
    args.flux = args.kk7
    return sf.cmd_score(args)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compute")
    c.add_argument("--buffer", required=True)
    c.add_argument("--kml", required=True, action="append")
    c.add_argument("--out", required=True)
    s = sub.add_parser("score")
    s.add_argument("--buffer", required=True)
    s.add_argument("--hires", required=True)
    s.add_argument("--kk7", required=True)
    s.add_argument("--seed", type=int, action="append")
    s.add_argument("--boot", type=int, default=1500)
    args = ap.parse_args()
    if args.cmd == "score" and not args.seed:
        args.seed = [0, 1, 2]
    return {"compute": cmd_compute, "score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
