"""
The day-ahead test: forecast day D from what was known the day before, then
check it against the aircraft that flew on D.

Every other score here is given the weather that *happened*.  evaluate.py and
the gate score rows built from the archived analysis of the row's own hour, and
learning_curve.py, although its model never saw day D, still hands that model
D's real weather.  A user planning tomorrow has neither: they have last night's
forecast.  This test gives the model only that.

For every buffer day D:

  model    the production fit on every buffer day before D (learning_curve's
           Replay: same hyperparameters, same rows, same early-stopping slice).
           It has seen nothing of D.
  rows     D's rows, labelled by the aircraft that flew (the buffer as is).
  weather  swapped in the ten meteo columns, four ways:

    actual     the buffer's own weather (Open-Meteo archive, best match)
    gfs_same   GFS issued 00 UTC on D, 0-23 h ahead: the same day's forecast
    forecast   GFS issued 00 UTC on D-1, 24-47 h ahead: the day-before
               forecast, the honest one
    yesterday  GFS on D-1 at the same hour (0-23 h ahead of its run): "28 May
               as it was, used for 29 May", persistence

The forecasts come from Open-Meteo's single-runs API, one request per 0.5 deg
cell per run, cached on disk.  GFS because it is the one archived run there
with every variable the model reads (ECMWF has no boundary layer or CIN, ICON
no boundary layer), with soil temperature at 0-10 cm for the 0-7 cm the
archive has.  "actual" and the GFS rows are therefore different models;
gfs_same is there to show how much of any loss is that difference rather than
the day of lead time.

As production does (/predict's night guard), a cell whose weather has the sun
below _MIN_SOLAR_GHI scores zero: a forecast that says "no sun" forecasts "no
lift".

Scores, all paired against "actual" on the same rows:

  by hour   within (day, cell, hour): where in one map the lift is.  Weather is
            constant inside one, so it moves only through the night guard.
  by day    within (day, 0.5 deg cell): which hours of that day, at that place.
  pooled    every row of every day as one ranking: where and when anywhere,
            the forecast ledger's "is there lift at all".  Interval from
            resampling whole days.

    python -m evaluation.day_ahead fetch --buffer B --http-cache DIR --out dayahead.npz
    python -m evaluation.day_ahead score --buffer B --weather dayahead.npz \
        [--hires hires_under.npz] --seed 0 --seed 1 --seed 2
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

SINGLE_RUNS = "https://single-runs-api.open-meteo.com/v1/forecast"
MODEL = "gfs_seamless"
# GFS names, in the order of meteo_client.HOURLY_VARS (soil: 0-10 cm for 0-7).
HOURLY = ["temperature_2m", "relativehumidity_2m", "windspeed_10m",
          "winddirection_10m", "cape", "shortwave_radiation",
          "convective_inhibition", "temperature_850hPa", "temperature_500hPa",
          "boundary_layer_height", "soil_temperature_0_to_10cm"]
# Feature columns built from the weather (feature_engineering.build_feature_matrix).
METEO_COLS = [5, 6, 7, 8, 9, 10, 11, 12, 19, 20]
COL_GHI = 11
VARIANTS = ("gfs_same", "forecast", "yesterday")
_SNAP = 0.5


def _snap(v: float) -> float:
    return round(round(v / _SNAP) * _SNAP, 4)


def meteo_columns(v: np.ndarray) -> np.ndarray:
    """
    The ten METEO_COLS from one slot's HOURLY values, built the way
    meteo_client._hist_record and build_feature_matrix build them.
    NaN where any input is missing.
    """
    from pipeline.feature_engineering import _wind_components
    t2, rh, ws, wd, cape, ghi, cin, t850, t500, pbl, soil = v
    u, w = _wind_components(ws, wd)
    return np.array([t2, rh / 100, u, w, cape, cin, ghi, (t850 - t500) / 3.5, pbl, soil],
                    dtype=float)


def run_url(lat: float, lon: float, run_day) -> str:
    return (f"{SINGLE_RUNS}?latitude={lat}&longitude={lon}&models={MODEL}"
            f"&run={run_day.isoformat()}T00:00&forecast_hours=48"
            f"&hourly={','.join(HOURLY)}&timeformat=unixtime")


def _slots(js: dict | None) -> dict:
    """{unix hour: values[len(HOURLY)]} for one run's response."""
    if not js or "hourly" not in js:
        return {}
    h = js["hourly"]
    keys = [k if k in h else f"{k}_{MODEL}" for k in HOURLY]
    if any(k not in h for k in keys):
        return {}
    return {int(t): np.array([np.nan if h[k][i] is None else float(h[k][i]) for k in keys])
            for i, t in enumerate(h["time"])}


def _hour(t: datetime) -> datetime:
    return t.replace(minute=0, second=0, microsecond=0)


def weather_for_rows(cells, ts, runs: dict) -> dict:
    """
    Per variant, the METEO_COLS for every row (NaN where the run is missing).

    runs: {(lat, lon, run date): {unix hour: values}}.
    """
    n = len(cells)
    out = {v: np.full((n, len(METEO_COLS)), np.nan) for v in VARIANTS}
    for i, (c, t) in enumerate(zip(cells, ts)):
        h = _hour(t)
        D = h.date()
        for name, run_day, at in (("gfs_same", D, h),
                                  ("forecast", D - timedelta(days=1), h),
                                  ("yesterday", D - timedelta(days=1), h - timedelta(days=1))):
            vals = runs.get((c[0], c[1], run_day), {}).get(int(at.timestamp()))
            if vals is not None:
                out[name][i] = meteo_columns(vals)
    return out


# --- population ---------------------------------------------------------------

def load(buffer: str, hires: str | None = None):
    """The rows a production fit sees (learning_curve.load_population), and their mask.

    Less the confirmation slice (holdout.CONFIRM_DOY), which development never scores.
    """
    from data.meteo_client import is_fallback_row
    from evaluation.energy_budget import _fingerprint
    from models.thermal_model import _fit_rows, _plausible_coords

    with np.load(buffer, allow_pickle=False) as d:
        X, y = d["X"], d["y"].astype(int)
    fp = _fingerprint(X)
    if hires:
        with np.load(hires, allow_pickle=False) as c:
            if str(c["fingerprint"]) != fp:
                raise SystemExit(f"{hires} was computed for a different buffer")
            h = c["f_under"]
        if np.isnan(h[:, 0]).mean() > 0.02:
            raise SystemExit(f"{hires}: more than 2% of rows have no terrain")
        X = np.column_stack([X, h])
    from evaluation.holdout import confirmation_mask
    keep = _plausible_coords(X) & ~is_fallback_row(X) & ~confirmation_mask(X)
    keep[keep] = _fit_rows(X[keep])
    return X[keep], y[keep], keep, fp


# --- fetch --------------------------------------------------------------------

def cmd_fetch(args) -> int:
    from evaluation.energy_budget import _fetch_all, _times

    X, y, keep, fp = load(args.buffer)
    ts = _times(X)
    cells = [(_snap(a), _snap(b)) for a, b in X[:, :2].astype(float)]
    jobs = {}
    for c, t in zip(cells, ts):
        D = _hour(t).date()
        for rd in (D - timedelta(days=1),) + ((D,) if args.same_day else ()):
            jobs[(c[0], c[1], rd.isoformat())] = run_url(c[0], c[1], rd)
    print(f"{len(y)} rows, {len(set(cells))} cells, {len(jobs)} runs to read", flush=True)
    got = asyncio.run(_fetch_all(jobs, Path(args.http_cache),
                                 concurrency=args.concurrency, pace_s=args.pace))
    runs = {(k[0], k[1], datetime.fromisoformat(k[2]).date()): _slots(js)
            for k, js in got.items()}
    print(f"runs read {sum(bool(v) for v in runs.values())} of {len(runs)}")
    w = weather_for_rows(cells, ts, runs)
    np.savez(args.out, fingerprint=np.array(fp), keep=keep, **w)
    for v in VARIANTS:
        print(f"  {v:<10} rows with weather {np.isfinite(w[v][:, 0]).mean():.1%}")
    print(f"wrote {args.out}")
    return 0


# --- score --------------------------------------------------------------------

def _pooled_ci(scores: dict, y, days, n_boot: int, seed: int) -> dict:
    """Pooled AUC per variant and its delta vs 'actual', resampling whole days."""
    from sklearn.metrics import roc_auc_score
    rng = np.random.default_rng(seed)
    uniq = np.unique(days)
    idx_of = {d: np.flatnonzero(days == d) for d in uniq}
    point = {k: roc_auc_score(y, s) for k, s in scores.items()}
    boots = defaultdict(list)
    for _ in range(n_boot):
        pick = np.concatenate([idx_of[d] for d in rng.choice(uniq, len(uniq))])
        yy = y[pick]
        if yy.min() == yy.max():
            continue
        base = roc_auc_score(yy, scores["actual"][pick])
        for k, s in scores.items():
            a = roc_auc_score(yy, s[pick])
            boots[k].append(a)
            boots[k + "-d"].append(a - base)
    q = lambda v: (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5)))
    return {k: {"point": point[k], "ci": q(boots[k]),
                "delta": point[k] - point["actual"], "dci": q(boots[k + "-d"])}
            for k in scores}


def cmd_score(args) -> int:
    from evaluation.holdout import decision_ids, group_ids
    from evaluation.learning_curve import Replay, day_label, row_days
    from evaluation.metrics import grouped_auc, paired_delta_ci
    from models.thermal_model import _MIN_SOLAR_GHI

    X, y, keep, fp = load(args.buffer, args.hires)
    with np.load(args.weather, allow_pickle=False) as w:
        if str(w["fingerprint"]) != fp:
            raise SystemExit(f"{args.weather} was computed for a different buffer")
        if not np.array_equal(w["keep"], keep):
            raise SystemExit(f"{args.weather} was computed on a different row set")
        wx = {v: w[v] for v in VARIANTS}
    days = row_days(X)
    have = np.isfinite(wx["forecast"]).all(1) & np.isfinite(wx["yesterday"]).all(1)
    have_same = have & np.isfinite(wx["gfs_same"]).all(1)
    print(f"rows {len(y)} ({int(y.sum())} positives), {len(np.unique(days))} days, "
          f"{X.shape[1]} columns; day-before forecast and yesterday on {have.mean():.1%} "
          f"of rows, same-day GFS too on {have_same.mean():.1%}")

    def variant_X(Xd, name, rows):
        if name == "actual":
            return Xd
        Z = Xd.copy()
        Z[:, METEO_COLS] = wx[name][rows]
        return Z

    for seed in args.seed:
        rp = Replay(X, y, seed=seed, n_jobs=args.threads)
        pooled = defaultdict(list)
        n_days = 0
        for D in rp.uniq:
            rows = np.flatnonzero((days == D) & have)
            if len(rows) == 0 or y[rows].min() == y[rows].max():
                continue
            model = rp.model_before(D)
            if model is None:
                continue
            n_days += 1
            Xd = X[rows]
            for name in ("actual",) + VARIANTS:
                Z = variant_X(Xd, name, rows)
                if name == "gfs_same":
                    # Only where that run was read; elsewhere copy "actual" so
                    # the arrays stay aligned.  Those rows are masked out when
                    # gfs_same is scored.
                    miss = ~have_same[rows]
                    Z[miss] = Xd[miss]
                s = rp.served(model, Z)
                s[Z[:, COL_GHI] < _MIN_SOLAR_GHI] = 0.0
                pooled[name].append(s)
            pooled["terrain"].append(rp.terrain(Xd))
            for k, v in (("y", y[rows]), ("day", np.full(len(rows), D)),
                         ("same", have_same[rows]), ("idx", rows)):
                pooled[k].append(v)
        p = {k: np.concatenate(v) for k, v in pooled.items()}
        yy, dd, idx = p["y"], p["day"], p["idx"]
        ge, gd = decision_ids(X[idx]), group_ids(X[idx])
        print(f"\n=== seed {seed}: {n_days} days, each scored by a model fit on the days "
              f"before it only; {len(yy)} rows ===")
        print(f"{'weather':<11} {'by hour':>7} {'by day':>7} {'pooled':>7}   "
              f"paired vs actual: by hour / by day / pooled [95% CI]")

        def dci(name, g, m):
            d = paired_delta_ci(p["actual"][m], p[name][m], yy[m], g[m],
                                n_boot=args.boot, seed=seed)
            return f"{d['point']:+.3f} [{d['lo']:+.3f}, {d['hi']:+.3f}]"

        allm = np.ones(len(yy), bool)
        pc = _pooled_ci({k: p[k] for k in ("actual", "forecast", "yesterday", "terrain")},
                        yy, dd, args.boot, seed)
        for name in ("actual", "forecast", "yesterday", "terrain"):
            line = (f"{name:<11} {grouped_auc(p[name], yy, ge)['micro']:7.3f} "
                    f"{grouped_auc(p[name], yy, gd)['micro']:7.3f} {pc[name]['point']:7.3f}")
            if name != "actual":
                c = pc[name]
                line += (f"   {dci(name, ge, allm)} / {dci(name, gd, allm)} / "
                         f"{c['delta']:+.3f} [{c['dci'][0]:+.3f}, {c['dci'][1]:+.3f}]")
            print(line, flush=True)

        m = p["same"]
        if m.sum() and len(np.unique(yy[m])) == 2:
            sub = {k: p[k][m] for k in ("actual", "gfs_same", "forecast")}
            pcs = _pooled_ci(sub, yy[m], dd[m], args.boot, seed)
            print(f"\n  rows where the same-day GFS run was read too ({m.sum()} rows): "
                  f"is a loss the lead time, or GFS against the archive's model?")
            for name in ("actual", "gfs_same", "forecast"):
                line = (f"  {name:<11} {grouped_auc(sub[name], yy[m], gd[m])['micro']:7.3f} "
                        f"(by day) {pcs[name]['point']:7.3f} (pooled)")
                if name != "actual":
                    c = pcs[name]
                    line += f"   pooled vs actual {c['delta']:+.3f} [{c['dci'][0]:+.3f}, {c['dci'][1]:+.3f}]"
                print(line)
            c1 = paired_delta_ci(sub["gfs_same"], sub["forecast"], yy[m], gd[m],
                                 n_boot=args.boot, seed=seed)
            print(f"  one day of lead (forecast - gfs_same), by day: "
                  f"{c1['point']:+.3f} [{c1['lo']:+.3f}, {c1['hi']:+.3f}]")

        zero = {k: float((p[k][yy == 1] == 0).mean()) for k in ("actual", "forecast", "yesterday")}
        print(f"\n  climbs the night guard zeroed (forecast said no sun): "
              + ", ".join(f"{k} {v:.1%}" for k, v in zero.items()))
        months = np.array([day_label(int(d))[:7] for d in dd])
        print(f"  {'month':8} {'rows':>6} {'pooled actual':>14} {'pooled forecast':>16} {'yesterday':>10}")
        from sklearn.metrics import roc_auc_score
        for mo in sorted(set(months)):
            mm = months == mo
            if len(np.unique(yy[mm])) < 2:
                continue
            print(f"  {mo:8} {mm.sum():6d} {roc_auc_score(yy[mm], p['actual'][mm]):14.3f} "
                  f"{roc_auc_score(yy[mm], p['forecast'][mm]):16.3f} "
                  f"{roc_auc_score(yy[mm], p['yesterday'][mm]):10.3f}")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--buffer", required=True)
    f.add_argument("--http-cache", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--same-day", action="store_true",
                   help="also read the run issued on D itself for every row (more requests); "
                        "without it gfs_same exists only where D+1 needed that run anyway")
    f.add_argument("--concurrency", type=int, default=3)
    f.add_argument("--pace", type=float, default=0.3)
    s = sub.add_parser("score")
    s.add_argument("--buffer", required=True)
    s.add_argument("--weather", required=True)
    s.add_argument("--hires")
    s.add_argument("--seed", type=int, action="append", default=None)
    s.add_argument("--boot", type=int, default=1000)
    s.add_argument("--threads", type=int, default=-1)
    args = ap.parse_args()
    if args.cmd == "score" and not args.seed:
        args.seed = [0]
    return cmd_fetch(args) if args.cmd == "fetch" else cmd_score(args)


if __name__ == "__main__":
    raise SystemExit(main())
