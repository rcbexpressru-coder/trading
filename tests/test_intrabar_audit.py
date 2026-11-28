import pandas as pd
from vxnqr.intrabar_audit import audit_event_paths


def _detail():
    opens = pd.date_range("2026-01-01T01:00:00Z", periods=12, freq="5min")
    return pd.DataFrame({
        "open_time": opens, "close_time": opens + pd.Timedelta(minutes=5) - pd.Timedelta(milliseconds=1),
        "open": [100.0] * 12, "high": [101.0] * 12,
        "low": [99.0] * 12, "close": [100.0] * 12,
    })


def test_finer_bars_resolve_coarse_ambiguous_bar_as_target_first():
    detail = _detail()
    detail.loc[0, "high"] = 103.0
    event = pd.DataFrame([{
        "event_time": "2026-01-01T01:00:00Z", "direction": "UPSIDE",
        "trigger": 101.0, "invalidation": 98.0, "target": 102.0,
        "outcome": "AMBIGUOUS_SAME_BAR",
    }])
    result = audit_event_paths(event, detail, horizon_hours=1)
    row = result["details"].iloc[0]
    assert row["detail_outcome"] == "TARGET_FIRST"
    assert row["coarse_detail_disagreement"]


def test_missing_detail_gap_is_not_interpolated():
    detail = _detail().drop(index=[2]).reset_index(drop=True)
    event = pd.DataFrame([{
        "event_time": "2026-01-01T01:00:00Z", "direction": "UPSIDE",
        "trigger": 101.0, "invalidation": 98.0, "target": 105.0,
        "outcome": "EXPIRED",
    }])
    result = audit_event_paths(event, detail, horizon_hours=1)
    assert result["details"].iloc[0]["detail_outcome"] == "INSUFFICIENT_DETAIL_COVERAGE"
