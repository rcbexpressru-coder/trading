import pandas as pd

from vxnqr.shadow import build_shadow_record, evaluate_shadow_outcomes
from vxnqr.storage import MarketStore


def test_shadow_record_freezes_context_without_signal_probability():
    memory = {
        "symbol": "BTCUSDT", "timeframe": "1h",
        "source_close_time": "2026-01-01T00:59:59Z",
        "observed_at": "2026-01-01T01:00:05Z", "close": 100.0,
        "ema20": 101.0, "ema50": 100.0, "ema200": 99.0,
        "rsi14": 55.0, "atr14_pct": 1.2, "return_1h_pct": 0.5,
        "return_24h_pct": 2.0, "volume_ratio": 1.1,
        "regime": "TREND_UP", "events": [],
    }
    record = build_shadow_record(memory)
    assert record["context"] == "BULLISH_CONTEXT"
    assert record["payload"]["schema_version"] == "stage25-v1"
    assert "probability" not in record["payload"]


def test_shadow_outcomes_use_only_later_closed_candles():
    now = pd.Timestamp.now(tz="UTC").floor("h")
    observations = pd.DataFrame([{
        "source_close_time": now - pd.Timedelta(hours=3),
        "close": 100.0, "context": "BULLISH_CONTEXT",
    }])
    candles = pd.DataFrame({
        "close_time": [now - pd.Timedelta(hours=3), now - pd.Timedelta(hours=2),
                       now - pd.Timedelta(hours=1), now],
        "close": [100.0, 101.0, 102.0, 103.0],
    })
    result = evaluate_shadow_outcomes(observations, candles, horizons=(1, 2))
    assert result.iloc[0]["forward_1h_pct"] == 1.0
    assert result.iloc[0]["forward_2h_pct"] == 2.0


def test_shadow_storage_is_immutable_and_idempotent(tmp_path):
    store = MarketStore(tmp_path / "shadow.db")
    memory = {
        "symbol": "BTCUSDT", "timeframe": "1h",
        "source_close_time": "2026-01-01T00:59:59Z",
        "observed_at": "2026-01-01T01:00:05Z", "close": 100.0,
        "regime": "TREND_UP", "events": [],
    }
    record = build_shadow_record(memory)
    store.save_shadow_observation(record)
    changed = dict(record)
    changed["close"] = 999.0
    store.save_shadow_observation(changed)
    result = store.shadow_observations("BTCUSDT")
    assert len(result) == 1
    assert result.iloc[0]["close"] == 100.0
    assert result.iloc[0]["context"] == "BULLISH_CONTEXT"
