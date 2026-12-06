"""Does the NWP surface energy budget say how strong / how high / whether?

Units = (day, 0.5 deg cell, hour).  The buffer holds labels, not climb rates,
so 'strength' is proxied by what it does hold:

  share     climbing-circling rows / labelled rows in the unit (n >= MIN_N)
  ceiling   p90 AGL of the unit's climbing rows (>= MIN_POS positives)
  pooled    row-level AUC of a model that sees only unit-level inputs
            (weather, time, place): "is this aircraft in lift", across units

Folds and bootstrap are by day, so a day's weather never sits on both sides.
Variants: meteo (production's weather columns + time + place) vs meteo+flux.
Measured 6 Dec 2026 on the 6 Nov buffer; the result is in CLAUDE.md.

    python -m evaluation.strength --flux flux.npz   (flux.npz from evaluation.surface_flux fetch)
"""
import numpy as np
import xgboost as xgb
from scipy.stats import spearmanr

from evaluation.energy_budget import _fingerprint
from evaluation.holdout import decision_ids, grouped_folds, row_doy, confirmation_mask
from evaluation.metrics import grouped_auc
from data.meteo_client import is_fallback_row, thermal_top_columns
from models.thermal_model import _MIN_SAMPLE_AGL

import argparse
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--buffer", default="models/training_buffer.npz")
ap.add_argument("--flux", required=True)
args = ap.parse_args()
MIN_N, MIN_POS = 20, 5
with np.load(args.buffer) as d:
    X, y = d["X"], d["y"].astype(int)
with np.load(args.flux) as c:
    assert str(c["fingerprint"]) == _fingerprint(X)
    F, fcols = c["feats"], [str(s) for s in c["columns"]]
keep = ~is_fallback_row(X) & (X[:, 21] >= _MIN_SAMPLE_AGL) & ~confirmation_mask(X) \
    & np.isfinite(F).all(axis=1)
X, y, F = X[keep], y[keep], F[keep]
top = thermal_top_columns(X)
METEO = [0, 1, 5, 6, 7, 8, 9, 10, 11, 12, 15, 16, 17, 18, 19, 20]
U = np.column_stack([X[:, METEO], F])
nm = len(METEO)
uid = decision_ids(X)
day = row_doy(X)
print(f"rows {len(y)} (flux on every one), positives {int(y.sum())}, "
      f"units {len(np.unique(uid))}, days {len(np.unique(day))}")

# --- unit table
uq, inv = np.unique(uid, return_inverse=True)
n = np.bincount(inv)
pos = np.bincount(inv, weights=y)
first = np.zeros(len(uq), int); first[inv[::-1]] = np.arange(len(y))[::-1]
Uu, dayu, topu = U[first], day[first], top[first]
ceil = np.full(len(uq), np.nan)
order = np.argsort(inv, kind="stable")
starts = np.r_[0, np.cumsum(n)[:-1]]
for k in range(len(uq)):
    rows = order[starts[k]:starts[k] + n[k]]
    a = X[rows[y[rows] == 1], 21]
    if len(a) >= MIN_POS:
        ceil[k] = np.percentile(a, 90)
share = pos / n


def oof_reg(Z, t, w, days, seed):
    out = np.full(len(t), np.nan)
    for tr, te in grouped_folds(days, k=5, seed=seed):
        m = xgb.XGBRegressor(n_estimators=300, max_depth=4, learning_rate=0.05,
                             subsample=0.8, colsample_bytree=0.8, min_child_weight=5,
                             tree_method="hist", n_jobs=-1, random_state=42)
        m.fit(Z[tr], t[tr], sample_weight=w[tr])
        out[te] = m.predict(Z[te])
    return out


def oof_clf(Z, t, days, seed):
    out = np.full(len(t), np.nan)
    for tr, te in grouped_folds(days, k=5, seed=seed):
        p = t[tr].mean()
        m = xgb.XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05,
                              subsample=0.8, colsample_bytree=0.8, min_child_weight=20,
                              scale_pos_weight=(1 - p) / p, tree_method="hist",
                              n_jobs=-1, random_state=42, eval_metric="auc")
        m.fit(Z[tr], t[tr])
        out[te] = m.predict_proba(Z[te])[:, 1]
    return out


def auc(s, t):
    from scipy.stats import rankdata
    t = np.asarray(t, bool)
    r = rankdata(s)
    npos = t.sum()
    return (r[t].sum() - npos * (npos + 1) / 2) / (npos * (len(t) - npos))


def boot_delta(metric, a, b, t, days, seed, nb=1000):
    ud, di = np.unique(days, return_inverse=True)
    idx_by = [np.flatnonzero(di == k) for k in range(len(ud))]
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(nb):
        pick = np.concatenate([idx_by[k] for k in rng.integers(0, len(ud), len(ud))])
        out.append(metric(b[pick], t[pick]) - metric(a[pick], t[pick]))
    return metric(b, t) - metric(a, t), np.percentile(out, 2.5), np.percentile(out, 97.5)


rho = lambda s, t: spearmanr(s, t)[0]

ms = n >= MIN_N
mc = np.isfinite(ceil)
print(f"share units (n >= {MIN_N}) {int(ms.sum())} over {len(np.unique(dayu[ms]))} days, "
      f"median share {np.median(share[ms]):.3f}; ceiling units (>= {MIN_POS} climbs) "
      f"{int(mc.sum())}, median {np.median(ceil[mc]):.0f} m AGL")

print("\nsingle inputs, Spearman with share / with ceiling")
names = ["temp_2m", "humidity", "cape", "cin", "solar_ghi", "lapse_rate", "pbl_height",
         "soil_temp"]
cols = [2, 3, 6, 7, 8, 9, 14, 15]
for nme, j in zip(names, cols):
    print(f"  {nme:<11} {rho(Uu[ms, j], share[ms]):+.3f}   {rho(Uu[mc, j], ceil[mc]):+.3f}")
for j, nme in enumerate(fcols):
    print(f"  {nme:<11} {rho(Uu[ms, nm + j], share[ms]):+.3f}   {rho(Uu[mc, nm + j], ceil[mc]):+.3f}")
print(f"  {'thermal_top':<11} {rho(topu[ms], share[ms]):+.3f}   {rho(topu[mc], ceil[mc]):+.3f}")

for seed in (0, 1, 2):
    print(f"\nseed {seed}: meteo -> meteo+flux, paired over days (1000 resamples)")
    a = oof_reg(Uu[ms, :nm], share[ms], n[ms], dayu[ms], seed)
    b = oof_reg(Uu[ms], share[ms], n[ms], dayu[ms], seed)
    d = boot_delta(rho, a, b, share[ms], dayu[ms], seed)
    print(f"  share    Spearman {rho(a, share[ms]):.3f} -> {rho(b, share[ms]):.3f}   "
          f"{d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]")
    w1 = np.ones(int(mc.sum()))
    a = oof_reg(Uu[mc, :nm], ceil[mc], w1, dayu[mc], seed)
    b = oof_reg(Uu[mc], ceil[mc], w1, dayu[mc], seed)
    d = boot_delta(rho, a, b, ceil[mc], dayu[mc], seed)
    print(f"  ceiling  Spearman {rho(a, ceil[mc]):.3f} -> {rho(b, ceil[mc]):.3f}   "
          f"{d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]   (thermal_top alone "
          f"{rho(topu[mc], ceil[mc]):.3f})")
    a = oof_clf(U[:, :nm], y, day, seed)
    b = oof_clf(U, y, day, seed)
    d = boot_delta(auc, a, b, y, day, seed, nb=300)
    print(f"  pooled   AUC {auc(a, y):.3f} -> {auc(b, y):.3f}   "
          f"{d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]")
