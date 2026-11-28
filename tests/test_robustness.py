import pandas as pd

from vxnqr.robustness import build_strategy_return_matrix, combinatorial_purged_validation


def synthetic_details(count=240):
    times = pd.date_range("2025-01-01", periods=count, freq="4h", tz="UTC")
    rows = []
    for i, stamp in enumerate(times):
        for name, multiplier in (("A", 1.0), ("B", -0.3), ("C", 0.2)):
            # Each strategy emits an observation on the common event clock.
            rows.append({
                "strategy": name, "event_time": stamp, "direction": 1,
                "net_4h_pct": multiplier * ((i % 11) - 5) / 100,
            })
    return pd.DataFrame(rows)


def test_return_matrix_preserves_missing_active_outcome_and_flat_strategy():
    details = synthetic_details(12)
    details = details.loc[~((details["strategy"] == "A") & (details["event_time"] == details["event_time"].iloc[0]))]
    details = pd.concat([details, pd.DataFrame([{
        "strategy": "A", "event_time": pd.Timestamp("2025-01-03T00:00:00Z"),
        "direction": 1, "net_4h_pct": None,
    }])], ignore_index=True)
    matrix, active = build_strategy_return_matrix(details, 4)
    assert matrix.iloc[0]["A"] == 0.0
    assert not active.iloc[0]["A"]
    assert pd.isna(matrix.loc[pd.Timestamp("2025-01-03T00:00:00Z"), "A"])


def test_combinatorial_validation_runs_and_reports_folds():
    result = combinatorial_purged_validation(
        synthetic_details(), horizon_hours=4, n_groups=6,
        embargo_bars=1, min_train_events=20, min_test_events=5,
    )
    assert result["status"] == "COMPLETED"
    assert result["combinations_evaluated"] > 0
    assert 0 <= result["pbo_pct"] <= 100
    assert result["folds"]["overfit_fold"].dtype == bool


def test_combinatorial_validation_refuses_insufficient_data():
    result = combinatorial_purged_validation(
        synthetic_details(20), horizon_hours=4, n_groups=6,
    )
    assert result["status"] == "INSUFFICIENT_DATA"
    assert result["pbo_pct"] is None
