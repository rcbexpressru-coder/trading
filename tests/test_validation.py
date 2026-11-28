import pandas as pd
import pytest

from vxnqr.validation import evaluate_anomaly_history


def _candles(times, closes):
    return pd.DataFrame({
        "close_time": pd.to_datetime(times, utc=True),
        "close": closes,
    })


def test_forward_returns_use_only_candles_after_event_timestamp():
    times = pd.date_range("2026-01-01T00:00:00Z", periods=30, freq="1h")
    candles = _candles(times, [100.0] * 6 + [110.0] * 24)
    event_time = times[5]
    events = pd.DataFrame([{
        "symbol": "BTCUSDT", "source_time": event_time.isoformat(),
        "level": "HIGH", "score": 70, "coverage": 4,
        "components": [{"name": "volume"}, {"name": "funding"}],
        "first_seen_at": event_time.isoformat(),
        "last_seen_at": (event_time + pd.Timedelta(minutes=2)).isoformat(),
    }])

    result = evaluate_anomaly_history(events, {"BTCUSDT": candles})
    detail = result["details"].iloc[0]
    assert detail["forward_1h_pct"] == pytest.approx(10.0)
    assert detail["forward_4h_pct"] == pytest.approx(10.0)
    assert detail["forward_24h_pct"] == pytest.approx(10.0)
    assert detail["observed_duration_minutes"] == 2.0
    assert set(result["components"]["Evidence component"]) == {"volume", "funding"}


def test_missing_future_data_is_not_fabricated():
    times = pd.date_range("2026-01-01T00:00:00Z", periods=3, freq="1h")
    candles = _candles(times, [100.0, 101.0, 102.0])
    events = pd.DataFrame([{
        "symbol": "ETHUSDT", "source_time": times[-1].isoformat(),
        "level": "WATCH", "score": 20, "coverage": 2,
        "components": [], "first_seen_at": times[-1].isoformat(),
        "last_seen_at": times[-1].isoformat(),
    }])
    result = evaluate_anomaly_history(events, {"ETHUSDT": candles})
    assert result["details"].iloc[0]["forward_1h_pct"] is None
    assert result["summary"].empty
