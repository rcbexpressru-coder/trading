import pandas as pd

from vxnqr.execution import simulate_snapshot_execution


def test_execution_simulator_models_top_level_partial_fill_and_costs():
    snapshots = pd.DataFrame([
        {"captured_at": "2026-01-01T00:00:00Z", "best_bid": 99.9, "best_ask": 100.1, "bid_qty": 1, "ask_qty": 1},
        {"captured_at": "2026-01-01T00:00:01Z", "best_bid": 100.0, "best_ask": 100.2, "bid_qty": 0.5, "ask_qty": 0.5},
    ])
    events = pd.DataFrame([{"event_time": "2026-01-01T00:00:00Z", "direction": 1}])
    result = simulate_snapshot_execution(snapshots, events, notional_usd=1000, latency_ms=250, fee_bps_per_side=5)
    row = result["details"].iloc[0]
    assert row["status"] == "PARTIAL_TOP_LEVEL"
    assert row["filled_qty"] == 0.5
    assert row["unfilled_qty"] > 0
    assert row["spread_bps"] > 0
    assert row["fee_bps"] == 5


def test_execution_simulator_rejects_invalid_quotes_and_missing_pairs():
    snapshots = pd.DataFrame([
        {"captured_at": "2026-01-01T00:00:00Z", "best_bid": 101, "best_ask": 100, "bid_qty": 1, "ask_qty": 1},
    ])
    events = pd.DataFrame([{"event_time": "2026-01-01T00:00:00Z", "direction": -1}])
    result = simulate_snapshot_execution(snapshots, events)
    assert result["status"] == "INSUFFICIENT_DATA"
