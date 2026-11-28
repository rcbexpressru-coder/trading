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


def test_unclosed_future_candle_is_never_used_as_an_outcome():
    now = pd.Timestamp.now(tz="UTC").floor("h")
    candles = _candles(
        [now - pd.Timedelta(hours=2), now - pd.Timedelta(hours=1), now + pd.Timedelta(hours=1)],
        [100.0, 101.0, 150.0],
    )
    events = pd.DataFrame([
        {"symbol": "BTCUSDT", "source_time": now.isoformat(), "level": "HIGH",
         "score": 70, "coverage": 4, "components": [],
         "first_seen_at": now.isoformat(), "last_seen_at": now.isoformat()}
    ])
    result = evaluate_anomaly_history(events, {"BTCUSDT": candles})
    assert result["details"].iloc[0]["forward_1h_pct"] is None


def test_horizons_are_measured_from_the_closed_anchor_candle():
    now = pd.Timestamp.now(tz="UTC").floor("h")
    times = [now - pd.Timedelta(hours=3), now - pd.Timedelta(hours=2),
             now - pd.Timedelta(hours=1), now]
    candles = _candles(times, [100.0, 100.0, 100.0, 110.0])
    event_time = now - pd.Timedelta(minutes=30)
    events = pd.DataFrame([
        {"symbol": "ETHUSDT", "source_time": event_time.isoformat(), "level": "WATCH",
         "score": 20, "coverage": 2, "components": [],
         "first_seen_at": event_time.isoformat(), "last_seen_at": event_time.isoformat()}
    ])
    result = evaluate_anomaly_history(events, {"ETHUSDT": candles}, horizons=(1,))
    assert result["details"].iloc[0]["forward_1h_pct"] == pytest.approx(10.0)

def test_legacy_event_with_future_candle_timestamp_is_reanchored_to_first_seen():
    now = pd.Timestamp.now(tz="UTC").floor("h")
    candles = _candles(
        [now - pd.Timedelta(hours=2), now - pd.Timedelta(hours=1), now, now + pd.Timedelta(hours=1)],
        [100.0, 100.0, 105.0, 200.0],
    )
    events = pd.DataFrame([
        {"symbol": "BTCUSDT", "source_time": (now + pd.Timedelta(hours=1)).isoformat(),
         "level": "HIGH", "score": 70, "coverage": 4, "components": [],
         "first_seen_at": now.isoformat(), "last_seen_at": now.isoformat()}
    ])
    result = evaluate_anomaly_history(events, {"BTCUSDT": candles}, horizons=(1,))
    row = result["details"].iloc[0]
    assert row["source_time"] == now
    assert row["forward_1h_pct"] is None