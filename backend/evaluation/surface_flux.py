"""
Is the ground handing heat to the air?  The model's surface energy columns.

A thermal is buoyancy, and buoyancy comes from the sensible heat flux: the
part of the sun's energy the ground passes to the air as heat rather than
spending on evaporation.  The live model never sees it.  Its meteo columns
are radiation, temperatures, CAPE/CIN, the boundary layer and soil
temperature (meteo_client.HOURLY_VARS); a wet field and a dry steppe under
the same sun look alike to it.  Measured once by hand on Open-Meteo:
İnönü, 1 Aug 2026 midday: sensible 417 W/m2, latent 125 (Bowen ~3.3);
the Alps, 1 Oct: sensible 97, latent 236 (Bowen ~0.4).

evaluation/energy_budget.py estimated this from land-cover constants and
found nothing beyond the sun angle.  This reads what the NWP model itself
computed, with its own soil moisture, from the same historical-forecast API
the buffer's weather came from: no key, every continent.

Columns per row (fluxes positive upward, W/m2):

  shf        sensible heat flux at the row's time
  shf_3h     its mean over the three hours before: heat already delivered
  lhf        latent heat flux (evaporation)
  ef         evaporative fraction lhf / (shf + lhf), where the sum is > 20 W/m2
  sm_0_1     soil moisture 0-1 cm (m3/m3)
  sm_1_3     soil moisture 1-3 cm
  vpd        vapour pressure deficit (kPa): how hard the air pulls water

One 0.25-degree weather cell holds the whole 11 km map, so these are
constant inside a (day, cell, hour) and cannot move the headline score,
which ranks inside one.  What they can move is the score by day, where
whether 13:00 is more thermic than 16:00, or this day than that one,
counts; that is the "is there lift at all" half of a world forecast, the
half the ledger scores as pooled AUC.  Both are printed.

    python -m evaluation.surface_flux fetch --buffer B --http-cache DIR --out flux.npz
    python -m evaluation.surface_flux score --buffer B --hires hires_under.npz \
        --flux flux.npz --seed 0 --seed 1 --seed 2
"""

from __future__ import annotations

import argparse
import sys
import asyncio
import time
from collections import defaultdict
from datetime import timedelta
from pathlib import Path

import numpy as np

from evaluation.energy_budget import _fetch_all, _fingerprint, _load_buffer, _snap, _times, _windows

HOURLY = ["sensible_heat_flux", "latent_heat_flux", "soil_moisture_0_to_1cm",
          "soil_moisture_1_to_3cm", "vapour_pressure_deficit"]
COLUMNS = ("shf", "shf_3h", "lhf", "ef", "sm_0_1", "sm_1_3", "vpd")
STEPS_H = np.arange(7) * 0.5          # now, then every half hour back to 3 h
_MIN_FLUX_SUM = 20.0
_COL_AGL = 21


def _series(got: dict) -> dict:
    """Per weather cell: (times, values[n, len(HOURLY)]), windows merged."""
    by_cell = defaultdict(dict)
    for (la, lo, _, _), js in got.items():
        if not js:
            continue
        h = js["hourly"]
        for i, t in enumerate(h["time"]):
            by_cell[(la, lo)][t] = [np.nan if h[k][i] is None else float(h[k][i]) for k in HOURLY]
    out = {}
    for c, s in by_cell.items():
        t = np.array(sorted(s), dtype=float)
        out[c] = (t, np.array([s[k] for k in sorted(s)], dtype=float))
    return out


def columns_from(series: dict, cells: list, ts) -> np.ndarray:
    """
    The COLUMNS for each row.  Fluxes are means over the hour ending at their
    stamp (as radiation is), so the value for an instant sits half an hour
    later; soil moisture and VPD are instantaneous.  Open-Meteo reports
    fluxes positive downward (into the ground): flipped here.
    """
    n = len(cells)
    out = np.full((n, len(COLUMNS)), np.nan)
    for i, (c, t_i) in enumerate(zip(cells, ts)):
        if c not in series:
            continue
        t, v = series[c]
        now = t_i.timestamp()
        at = now - STEPS_H * 3600 + 1800
        shf = -np.interp(at, t, v[:, 0], left=np.nan, right=np.nan)
        lhf = -np.interp(now + 1800, t, v[:, 1], left=np.nan, right=np.nan)
        sm0 = np.interp(now, t, v[:, 2], left=np.nan, right=np.nan)
        sm1 = np.interp(now, t, v[:, 3], left=np.nan, right=np.nan)
        vpd = np.interp(now, t, v[:, 4], left=np.nan, right=np.nan)
        tot = shf[0] + lhf
        ef = lhf / tot if np.isfinite(tot) and tot > _MIN_FLUX_SUM else np.nan
        out[i] = [shf[0], np.nanmean(shf) if np.isfinite(shf).any() else np.nan,
                  lhf, ef, sm0, sm1, vpd]
    return out


def cmd_fetch(args) -> int:
    from config import OPEN_METEO_HIST_BASE
    X, _ = _load_buffer(args.buffer)
    ts = _times(X)
    cells = [(_snap(a), _snap(b)) for a, b in X[:, :2].astype(float)]
    need = defaultdict(set)
    for c, t in zip(cells, ts):
        need[c].update({(t - timedelta(hours=3.5)).date(), (t + timedelta(hours=1)).date()})
    jobs = {}
    for (la, lo), dates in need.items():
        for s, e in _windows(dates):
            jobs[(la, lo, s.isoformat(), e.isoformat())] = (
                f"{OPEN_METEO_HIST_BASE}?latitude={la}&longitude={lo}"
                f"&start_date={s.isoformat()}&end_date={e.isoformat()}"
                f"&hourly={','.join(HOURLY)}&timeformat=unixtime")
    print(f"{len(X)} rows, {len(need)} weather cells, {len(jobs)} requests", flush=True)
    got = asyncio.run(_fetch_all(jobs, Path(args.http_cache)))
    feats = columns_from(_series(got), cells, ts)
    np.savez(args.out, fingerprint=np.array(_fingerprint(X)), columns=np.array(COLUMNS),
             feats=feats)
    for j, c in enumerate(COLUMNS):
        v = feats[:, j]
        print(f"  {c:<7} valid {np.isfinite(v).mean():.1%}   median {np.nanmedian(v):.3g}"
              f"   p10 {np.nanpercentile(v, 10):.3g}   p90 {np.nanpercentile(v, 90):.3g}")
    print(f"wrote {args.out}")
    return 0


def _kept(X: np.ndarray) -> np.ndarray:
    from data.meteo_client import is_fallback_row
    from models.thermal_model import _MIN_SAMPLE_AGL
    return ~is_fallback_row(X) & (X[:, _COL_AGL] >= _MIN_SAMPLE_AGL)


def cmd_score(args) -> int:
    from evaluation.evaluate import _terrain_multiplier, oof_scores
    from evaluation.holdout import decision_ids, group_ids
    from evaluation.metrics import grouped_auc, paired_delta_ci

    X, y = _load_buffer(args.buffer)

    def load(path, key):
        with np.load(path, allow_pickle=False) as c:
            if str(c["fingerprint"]) != _fingerprint(X):
                raise SystemExit(f"{path} was computed for a different buffer")
            return c[key], ([str(s) for s in c["columns"]] if "columns" in c else None)

    hires, _ = load(args.hires, "f_under")
    if np.isnan(hires[:, 0]).mean() > 0.02:
        raise SystemExit(f"{args.hires}: more than 2% of rows have no terrain")
    flux, cols = load(args.flux, "feats")
    keep = _kept(X)
    X, y, hires, flux = X[keep], y[keep], hires[keep], flux[keep]
    ge, gd = decision_ids(X), group_ids(X)
    tm = _terrain_multiplier(X)
    print(f"rows {len(y)}, positives {int(y.sum())}, mixed-label units by hour "
          f"{grouped_auc(np.zeros(len(y)), y, ge)['groups']}, by day "
          f"{grouped_auc(np.zeros(len(y)), y, gd)['groups']}; flux present on "
          f"{np.isfinite(flux[:, 0]).mean():.1%} of rows")

    print("\nsingle columns, no model, on rows with a value: by hour / by day.  A "
          "grid-wide column is constant inside an hour, so only its by-day figure means anything")
    for j, name in enumerate(cols):
        v, m = flux[:, j], np.isfinite(flux[:, j])
        a, b = grouped_auc(v[m], y[m], ge[m]), grouped_auc(v[m], y[m], gd[m])
        print(f"  {name:<11} {a['micro']:.3f} ({a['groups']} units)   "
              f"{b['micro']:.3f} ({b['groups']} units)")

    blocks = {"hires": hires, "flux": flux}
    variants = {"base": (), "hires": ("hires",), "base+flux": ("flux",),
                "hires+flux": ("hires", "flux")}
    refs = {"hires": "base", "base+flux": "base", "hires+flux": "hires"}
    Xi = np.column_stack([X, np.arange(len(X), dtype=float)])

    def tf(parts):
        return lambda Z: np.column_stack([Z[:, :-1]] + [blocks[p][Z[:, -1].astype(int)] for p in parts])

    for seed in args.seed:
        t0 = time.time()
        served = {name: oof_scores(Xi, y, gd, tf(parts), k=5, seed=seed) * tm
                  for name, parts in variants.items()}
        print(f"\nseed {seed}  ({time.time() - t0:.0f}s)   served score by hour [by day]; "
              f"delta vs reference, paired 95% CI ({args.boot} resamples)")

        def ci(a, b, g):
            d = paired_delta_ci(a, b, y, g, n_boot=args.boot, seed=seed)
            return f"{d['point']:+.3f} [{d['lo']:+.3f}, {d['hi']:+.3f}]"

        for name, s in served.items():
            line = (f"  {name:<11} {grouped_auc(s, y, ge)['micro']:.3f} "
                    f"[{grouped_auc(s, y, gd)['micro']:.3f}]")
            if name in refs:
                r = served[refs[name]]
                line += f"   vs {refs[name]}: by hour {ci(r, s, ge)}  by day {ci(r, s, gd)}"
            print(line, flush=True)
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):  # the docstring names İnönü; a cp1252 console cannot print it
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--buffer", required=True)
    f.add_argument("--http-cache", required=True)
    f.add_argument("--out", required=True)
    s = sub.add_parser("score")
    s.add_argument("--buffer", required=True)
    s.add_argument("--hires", required=True)
    s.add_argument("--flux", required=True)
    s.add_argument("--seed", type=int, action="append")
    s.add_argument("--boot", type=int, default=1500)
    args = ap.parse_args()
    if args.cmd == "score" and not args.seed:
        args.seed = [0, 1, 2]
    return {"fetch": cmd_fetch, "score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
