"""Combinatorial purged validation and PBO diagnostics for strategy hypotheses.

This is a CSCV/PBO-style research diagnostic over a common event clock.
It is not a full portfolio backtest and does not prove future performance.
"""
from __future__ import annotations

from itertools import combinations
import math

import numpy as np
import pandas as pd


def build_strategy_return_matrix(details: pd.DataFrame, horizon: int):
    """Align strategy outcomes to common event timestamps.

    A missing strategy row at an event means that strategy was flat (0 return).
    A present signal with a missing future outcome remains missing and is never
    silently converted to zero.
    """
    if details is None or details.empty:
        return pd.DataFrame(), pd.DataFrame()
    required = {"strategy", "event_time", "direction", f"net_{int(horizon)}h_pct"}
    if not required.issubset(details.columns):
        raise ValueError(f"details must include {sorted(required)}")
    data = details.copy()
    data["event_time"] = pd.to_datetime(data["event_time"], utc=True, errors="coerce")
    data[f"net_{int(horizon)}h_pct"] = pd.to_numeric(data[f"net_{int(horizon)}h_pct"], errors="coerce")
    data = data.dropna(subset=["event_time", "strategy"]).sort_values("event_time")
    if data.empty:
        return pd.DataFrame(), pd.DataFrame()
    event_index = pd.DatetimeIndex(sorted(data["event_time"].unique()), name="event_time")
    strategies = sorted(data["strategy"].astype(str).unique())
    values = data.pivot_table(index="event_time", columns="strategy",
                              values=f"net_{int(horizon)}h_pct", aggfunc="last")
    active = data.assign(active=True).pivot_table(
        index="event_time", columns="strategy", values="active",
        aggfunc="max", fill_value=False,
    )
    values = values.reindex(index=event_index, columns=strategies)
    active = active.reindex(index=event_index, columns=strategies).fillna(False).astype(bool)
    values = values.mask(~active, 0.0)
    # Keep only timestamps where every active signal has a realized outcome.
    valid = ~((active) & values.isna()).any(axis=1)
    return values.loc[valid].astype(float), active.loc[valid]


def combinatorial_purged_validation(
    details: pd.DataFrame,
    horizon_hours: int,
    n_groups: int = 8,
    n_test_groups: int | None = None,
    embargo_bars: int = 1,
    min_train_events: int = 20,
    min_test_events: int = 5,
):
    """Run combinatorial symmetric CV with overlap purging and post-test embargo.

    The best in-sample strategy is selected by mean net event return. Its
    out-of-sample rank is converted to a logit; PBO is the share below zero.
    Events are equally weighted and are not independent trades.
    """
    if horizon_hours < 1 or n_groups < 4 or embargo_bars < 0:
        raise ValueError("horizon_hours >= 1, n_groups >= 4 and embargo_bars >= 0 required")
    n_test_groups = n_test_groups if n_test_groups is not None else n_groups // 2
    if not 1 <= n_test_groups < n_groups:
        raise ValueError("n_test_groups must be between 1 and n_groups-1")
    returns, active = build_strategy_return_matrix(details, horizon_hours)
    empty = pd.DataFrame()
    if len(returns) < max(min_train_events + min_test_events, n_groups * 2) or returns.shape[1] < 2:
        return {
            "status": "INSUFFICIENT_DATA", "reason": "Not enough common event observations or strategies.",
            "pbo_pct": None, "median_oos_rank_pct": None, "folds": empty,
            "observations": len(returns), "strategies": list(returns.columns),
            "return_matrix": returns, "active_matrix": active,
        }

    # Equal-count chronological groups; event intervals are [event, event+horizon].
    bins = [np.asarray(x, dtype=int) for x in np.array_split(np.arange(len(returns)), n_groups)]
    event_ns = returns.index.view("int64")
    horizon_ns = int(horizon_hours * 3600 * 1_000_000_000)
    rows = []
    for test_group_ids in combinations(range(n_groups), n_test_groups):
        test_idx = np.concatenate([bins[g] for g in test_group_ids])
        test_start = event_ns[test_idx].min()
        test_end = event_ns[test_idx].max() + horizon_ns
        test_mask = np.zeros(len(returns), dtype=bool)
        test_mask[test_idx] = True
        train_mask = ~test_mask

        # Purge training labels that overlap any test interval.
        for group_id in test_group_ids:
            start = event_ns[bins[group_id]].min()
            end = event_ns[bins[group_id]].max() + horizon_ns
            train_mask &= ~((event_ns <= end) & (event_ns + horizon_ns >= start))

        # Embargo observations immediately after each held-out block.
        for group_id in test_group_ids:
            end_pos = int(bins[group_id][-1])
            embargo_end = min(len(returns), end_pos + 1 + embargo_bars)
            train_mask[end_pos + 1:embargo_end] = False

        train = returns.iloc[np.flatnonzero(train_mask)]
        test = returns.iloc[test_idx]
        if len(train) < min_train_events or len(test) < min_test_events:
            continue
        train_scores = train.mean(axis=0)
        selected = str(train_scores.idxmax())
        oos_scores = test.mean(axis=0)
        ordered = oos_scores.sort_values(kind="mergesort")
        rank = int(ordered.index.get_loc(selected)) + 1
        count = len(ordered)
        percentile = (rank - 0.5) / count
        clipped = min(max(percentile, 1e-9), 1 - 1e-9)
        logit = math.log(clipped / (1.0 - clipped))
        rows.append({
            "test_groups": ",".join(str(x + 1) for x in test_group_ids),
            "train_events": len(train), "test_events": len(test),
            "selected_in_sample": selected,
            "in_sample_mean_net_pct": float(train_scores[selected]),
            "out_of_sample_mean_net_pct": float(oos_scores[selected]),
            "oos_rank_worst_to_best": rank, "strategy_count": count,
            "oos_rank_percentile": percentile, "logit_rank": logit,
            "overfit_fold": bool(logit < 0),
        })

    folds = pd.DataFrame(rows)
    if folds.empty:
        status, pbo, median_rank, reason = (
            "INSUFFICIENT_DATA", None, None,
            "Purging and embargo left too few observations for valid folds.",
        )
    else:
        status = "COMPLETED"
        pbo = float(folds["overfit_fold"].mean() * 100)
        median_rank = float(folds["oos_rank_percentile"].median() * 100)
        reason = None
    return {
        "status": status, "reason": reason, "pbo_pct": round(pbo, 2) if pbo is not None else None,
        "median_oos_rank_pct": round(median_rank, 2) if median_rank is not None else None,
        "folds": folds, "observations": len(returns),
        "strategies": list(returns.columns), "return_matrix": returns,
        "active_matrix": active, "combinations_evaluated": len(folds),
        "n_groups": n_groups, "n_test_groups": n_test_groups,
        "embargo_bars": embargo_bars, "horizon_hours": horizon_hours,
    }
