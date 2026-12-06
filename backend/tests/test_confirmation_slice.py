"""The 21-30 Nov confirmation slice: development never scores it, --confirm does, and says how often."""

import json
from datetime import datetime, timezone

import numpy as np
import pytest

from evaluation import evaluate
from evaluation.holdout import CONFIRM_DOY, confirmation_mask, row_doy
from pipeline.feature_engineering import FEATURE_COUNT, _cyclic


def _rows_on(dates, n=40, seed=0):
    rng = np.random.default_rng(seed)
    blocks, labels = [], []
    for k, d in enumerate(dates):
        X = rng.random((n, FEATURE_COUNT))
        X[:, 0], X[:, 1] = 46.5 + (k % 3), 8.0 + (k % 4)
        X[:, 15], X[:, 16] = _cyclic(12.0, 24)
        X[:, 17], X[:, 18] = _cyclic(d.timetuple().tm_yday, 365)
        X[:, 21] = 300 + 1500 * rng.random(n)
        blocks.append(X)
        labels.append((X[:, 22] + 0.3 * rng.random(n) > 0.8).astype(int))
    return np.vstack(blocks), np.concatenate(labels)


def _day(m, d, y=2026):
    return datetime(y, m, d, tzinfo=timezone.utc)


def test_the_slice_is_21_to_30_november():
    days = [_day(11, 20), _day(11, 21), _day(11, 25), _day(11, 30), _day(12, 1),
            _day(12, 31), _day(1, 1)]
    X, _ = _rows_on(days, n=1)
    assert confirmation_mask(X).tolist() == [False, True, True, True, False, False, False]
    assert row_doy(X).tolist() == [324, 325, 329, 334, 335, 365, 1]
    assert CONFIRM_DOY == (_day(11, 21).timetuple().tm_yday, _day(11, 30).timetuple().tm_yday)


def test_buffers_before_the_slice_lose_nothing():
    # Every score recorded before 6 Dec 2026 came from buffers ending 6 Nov.
    days = [_day(9, 1 + i) for i in range(30)] + [_day(10, 1 + i) for i in range(31)]
    X, _ = _rows_on(days, n=1)
    assert not confirmation_mask(X).any()


def _run(monkeypatch, tmp_path, capsys, *extra):
    days = [_day(11, d) for d in range(10, 31)] + [_day(12, d) for d in range(1, 8)]
    X, y = _rows_on(days)
    path = tmp_path / "buffer.npz"
    np.savez(path, X=X, y=y)
    monkeypatch.setattr(evaluate, "CONFIRM_LOG", tmp_path / "confirmation_runs.jsonl")
    monkeypatch.setattr("sys.argv", ["evaluate", "--buffer", str(path), "--variant", "base",
                                     "--no-agl-floor", "--no-thermal-top", "--boot", "50",
                                     *extra])
    assert evaluate.main() == 0
    return capsys.readouterr().out, X, y


def test_development_scoring_sets_the_slice_aside(monkeypatch, tmp_path, capsys):
    out, X, y = _run(monkeypatch, tmp_path, capsys)
    conf = confirmation_mask(X)
    assert f"confirm     {int(conf.sum())} rows from 21-30 Nov set aside" in out
    assert f"evaluated   {len(np.unique(evaluate.group_ids(X[~conf])))} groups" in out
    assert not (tmp_path / "confirmation_runs.jsonl").exists()


def test_confirm_scores_only_the_slice_and_logs_every_run(monkeypatch, tmp_path, capsys):
    out, X, y = _run(monkeypatch, tmp_path, capsys, "--confirm", "--by-hour")
    conf = confirmation_mask(X)
    assert "Run 1 on this slice" in out
    assert f"evaluated   {len(np.unique(evaluate.decision_ids(X[conf])))} groups" in out

    out, _, _ = _run(monkeypatch, tmp_path, capsys, "--confirm")
    assert "Run 2 on this slice -- every earlier run spent some of its independence" in out
    log = [json.loads(line) for line in
           (tmp_path / "confirmation_runs.jsonl").read_text().splitlines()]
    assert [r["by_hour"] for r in log] == [True, False]
    assert all(r["confirm_rows"] == int(conf.sum()) and r["variants"] == ["base"] for r in log)


def test_the_other_development_loaders_drop_the_slice(tmp_path):
    from evaluation.learning_curve import load_population
    days = [_day(11, d) for d in range(15, 30)]
    X, y = _rows_on(days, n=5)
    X[:, 21] = 800.0
    path = tmp_path / "buffer.npz"
    np.savez(path, X=X, y=y)
    Xp, _, info = load_population(str(path))
    assert info["confirm_dropped"] > 0
    assert not confirmation_mask(Xp).any()
