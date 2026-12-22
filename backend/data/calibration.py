"""
The last step from the map's score to the percentage people read.

    shown = sigmoid(a + b * logit(score))

`score` is the finished map before this step: the model's chance with hill
position, past flights and live thermals in it.  a and b are fitted to the
forecast ledger, which knows what each forecast said and whether the aircraft
found there at the target time were climbing.

One line is enough because the model's fit weights climbs and sinks to equal
halves: its score does not move with the mix in the buffer.  Over the five
weeks measured, the best a and b hardly moved either (a -1.4 to -1.1, b 0.6 to
0.75) while the mix nearly halved the weighting, so taking the weighting itself
back out, which looks like the exact correction, would have drifted.

Refitting every night is insurance, not a gain: windows of 5 to 60 days and no
refit at all scored the same (Brier 0.136).  So a refit needs enough forecasts
to go on and may not go far, and otherwise the previous numbers stay.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

DEFAULT = (-1.27, 0.67)       # (a, b) over 17 Nov - 22 Dec 2026, 4,397 forecasts

DAYS = 21                     # forecasts this recent count
MIN_DAYS, MIN_FORECASTS, MIN_CLIMBS = 7, 300, 100
MAX_FORECASTS = 8000          # thinned to this many: two numbers need no more
MAX_A_MOVE, B_RANGE = 1.0, (0.35, 1.1)
_PULL = 0.01                  # towards DEFAULT, against a loss averaged over units
_HALF_STEP = 0.5 / 255        # the ledger stores a probability in one byte


def load(path: Path | str, transform: str) -> tuple[float, float]:
    """(a, b) of the last fit, or DEFAULT if there is none for this transform."""
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if d["transform"] == transform and _in_range(d["a"], d["b"]):
            return float(d["a"]), float(d["b"])
    except FileNotFoundError:
        pass
    except Exception as exc:
        log.warning(f"[percentages] {path} unreadable ({exc}): using the defaults")
    return DEFAULT


def _in_range(a: float, b: float) -> bool:
    return abs(a - DEFAULT[0]) <= MAX_A_MOVE and B_RANGE[0] <= b <= B_RANGE[1]


def fit(x: np.ndarray, y: np.ndarray, w: np.ndarray) -> tuple[float, float]:
    """The weighted logistic line of y (climbed or not) on x (logit of the score)."""
    w = w / w.sum()
    X = np.column_stack([np.ones_like(x), x])
    start = np.array(DEFAULT)
    t = start.copy()
    for _ in range(50):
        p = 1 / (1 + np.exp(-(X @ t)))
        slope = X.T @ (w * (p - y)) + _PULL * (t - start)
        bend = (X * (w * p * (1 - p))[:, None]).T @ X + _PULL * np.eye(2)
        step = np.linalg.solve(bend, slope)
        t -= step
        if np.abs(step).max() < 1e-8:
            break
    return float(t[0]), float(t[1])


def _forecasts(ledger_path, transform: str, since: str):
    """(target day, [[label, shown], ...], a, b) of each scored forecast."""
    con = sqlite3.connect(f"file:{ledger_path}?mode=ro", uri=True, timeout=30)
    try:
        wanted = ("FROM forecasts f JOIN outcomes o ON o.forecast_id = f.id "
                  "WHERE f.target_at >= ? AND f.transform = ? AND f.cal_a IS NOT NULL "
                  "AND o.status != 'excluded'")
        n = con.execute(f"SELECT COUNT(*) {wanted}", (since, transform)).fetchone()[0]
        # Thinned by a scramble of the id, never by every k-th: ids run through
        # the horizons in order, so a stride could keep some and lose others.
        keep = int(min(1.0, MAX_FORECASTS / max(n, 1)) * 2 ** 32)
        for target, a, b, metrics in con.execute(
                f"SELECT f.target_at, f.cal_a, f.cal_b, o.metrics {wanted} "
                "AND (f.id * 2654435761) % 4294967296 < ?", (since, transform, keep)):
            units = json.loads(metrics).get("units")
            if units:
                yield target[:10], [u[:2] for u in units], a, b
    finally:
        con.close()


def refit(ledger_path, path: Path | str, transform: str, current: tuple[float, float],
          now: datetime | None = None) -> dict:
    """
    Fit (a, b) to the last DAYS days and save it.  Sync: use a thread.

    Returns the numbers to serve with and what they rest on.  They are
    `current` whenever there is too little to go on, or a fit lands so far from
    DEFAULT that a fault in the ledger is likelier than a change in the weather.
    """
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=DAYS)).isoformat(timespec="microseconds")
    xs, ys, ws, shown, days = [], [], [], [], set()
    for day, units, a, b in _forecasts(ledger_path, transform, since):
        u = np.array(units, dtype=float)
        p = np.clip(u[:, 1], _HALF_STEP, 1 - _HALF_STEP)
        xs.append((np.log(p / (1 - p)) - a) / b)      # back to the score it came from
        ys.append(u[:, 0])
        shown.append(p)
        # Aircraft on one map share its weather, so a busy map tells more than
        # a quiet one but not in proportion to its traffic.
        ws.append(np.full(len(u), len(u) ** -0.5))
        days.add(day)
    out = {"transform": transform, "a": current[0], "b": current[1],
           "at": now.isoformat(timespec="seconds"), "forecasts": len(xs), "days": len(days),
           "climbs": int(sum(y.sum() for y in ys))}
    if len(xs) < MIN_FORECASTS or len(days) < MIN_DAYS or out["climbs"] < MIN_CLIMBS:
        return {**out, "outcome": "too_little"}
    x, y, w = np.concatenate(xs), np.concatenate(ys), np.concatenate(ws)
    a, b = fit(x, y, w)
    out |= {"said": round(float(np.average(np.concatenate(shown), weights=w)), 4),
            "seen": round(float(np.average(y, weights=w)), 4)}
    if not _in_range(a, b):
        return {**out, "outcome": "out_of_range", "refused": [round(a, 4), round(b, 4)]}
    out |= {"a": round(a, 4), "b": round(b, 4), "outcome": "fitted"}
    tmp = Path(path).with_name(Path(path).name + ".tmp")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(out), encoding="utf-8")
    os.replace(tmp, path)
    return out
