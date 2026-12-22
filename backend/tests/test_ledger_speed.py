"""The scorecard's statistics, vectorised on 6 Dec 2026, give what the slow ones gave."""

import numpy as np

import main
from data import forecast_ledger as fl


def _concordance_loop(pos, neg):
    """The pre-6-Dec implementation: average ranks over ties in a Python loop."""
    allv = np.concatenate([pos, neg])
    order = allv.argsort(kind="mergesort")
    ranks = np.empty_like(order, dtype=float)
    sv = allv[order]
    i = 0
    while i < len(sv):
        j = i
        while j + 1 < len(sv) and sv[j + 1] == sv[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1
        i = j + 1
    u = ranks[:pos.size].sum() - pos.size * (pos.size + 1) / 2.0
    return float(u), int(pos.size * neg.size)


def test_concordance_matches_the_loop_with_and_without_ties():
    rng = np.random.default_rng(3)
    for decimals in (None, 2, 1):
        s = rng.random(500)
        if decimals is not None:
            s = np.round(s, decimals)
        lab = rng.random(500) < 0.3
        a = fl._concordance(s[lab], s[~lab])
        b = _concordance_loop(s[lab], s[~lab])
        assert a[1] == b[1] and abs(a[0] - b[0]) < 1e-9


def test_pooled_interval_is_the_one_restacking_gave():
    rng = np.random.default_rng(5)
    per_fc = []
    for _ in range(40):
        n = int(rng.integers(3, 30))
        lab = (rng.random(n) < 0.3).astype(float)
        sc = np.round(rng.random(n) * 0.6 + lab * 0.1, 2)
        per_fc.append(np.column_stack([lab, sc]))

    def restack(idx):
        sel = np.vstack([per_fc[k] for k in idx])
        return fl._auc(sel[:, 0].astype(int), sel[:, 1])

    old = fl._ci(restack, len(per_fc), 200, np.random.default_rng(0))
    new = fl._pooled_auc_ci(per_fc, 200, np.random.default_rng(0))
    assert np.allclose(old, new, atol=1e-12)


def test_pooled_interval_needs_two_forecasts():
    assert fl._pooled_auc_ci([np.array([[1.0, 0.5], [0.0, 0.2]])], 100,
                             np.random.default_rng(0)) == (None, None)


async def test_the_summary_endpoint_reuses_an_answer(monkeypatch):
    calls = []
    monkeypatch.setattr(main.ledger, "horizon_summary",
                        lambda path, days: calls.append(days) or {"days": days})
    main._verification_cache.clear()
    a = await main.verification_summary(30)
    b = await main.verification_summary(30)
    c = await main.verification_summary(7)
    assert a == b == {"days": 30} and c == {"days": 7}
    assert calls == [30, 7]
    main._verification_cache.clear()
