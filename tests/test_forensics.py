import pandas as pd

from vxnqr.forensics import detect_market_moves, replay_event, audit_market_moves


def _candles(count=80):
    times = pd.date_range("2026-01-01", periods=count, freq="h", tz="UTC")
    close = [100.0] * count
    # One clean 4-hour +5% move, followed by consolidation (no reversal).
    for index, value in zip(range(41, 45), [101.25, 102.5, 103.75, 105.0]):
        close[index] = value
    close[45:] = [105.0] * (count - 45)
    return pd.DataFrame({"close_time": times, "close": close})


def test_detects_and_clusters_realized_move():
    events = detect_market_moves(_candles(), horizon_bars=4, threshold_pct=3.0)
    assert len(events) == 1
    assert events.iloc[0]["direction"] == "UP"
    assert events.iloc[0]["move_pct"] >= 3.0


def test_replay_excludes_evidence_at_or_after_event_start():
    event = {"event_id": "MOVE-1", "start_time": pd.Timestamp("2026-01-03T00:00:00Z")}
    memory = pd.DataFrame([
        {"source_close_time": "2026-01-02T12:00:00Z", "events": ["RSI_OVERBOUGHT_ZONE"]},
        {"source_close_time": "2026-01-03T00:00:00Z", "events": ["HIGH_ATR_PERCENTAGE"]},
        {"source_close_time": "2026-01-03T01:00:00Z", "events": ["CLOSED_ABOVE_PRIOR_20_BAR_HIGH"]},
    ])
    result = replay_event(event, memory=memory, lookback_hours=24)
    assert result["warning_status"] == "EARLY_WARNING"
    assert result["warning_count"] == 1
    assert result["lead_hours"] == 12.0


def test_no_persisted_evidence_is_not_reported_as_proof_of_no_warning():
    event = {"event_id": "MOVE-2", "start_time": pd.Timestamp("2026-01-03T00:00:00Z")}
    result = replay_event(event, memory=pd.DataFrame(), lookback_hours=24)
    assert result["warning_status"] == "NO_RECORDED_WARNING"
    assert "not proof" in result["note"]


def test_audit_returns_explicit_empty_state():
    frame = _candles()
    result = audit_market_moves(frame.iloc[:30], pd.DataFrame(), pd.DataFrame(),
                                horizon_bars=4, threshold_pct=10.0)
    assert result["status"] == "NO_QUALIFYING_MOVES"
    assert result["summary"]["events"] == 0
