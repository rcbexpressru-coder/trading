import pandas as pd

from vxnqr.memory import build_memory_record
from vxnqr.storage import MarketStore


def candles(count=240):
    times = pd.date_range("2026-01-01", periods=count, freq="h", tz="UTC")
    close = [100 + i * 0.1 for i in range(count)]
    return pd.DataFrame({
        "close_time": times,
        "high": [x + 0.5 for x in close],
        "low": [x - 0.5 for x in close],
        "close": close,
        "volume": [1000 + (i % 7) * 10 for i in range(count)],
    })


def test_memory_record_uses_closed_candles_and_is_deterministic():
    frame = candles()
    record = build_memory_record(frame, "BTCUSDT")
    assert record is not None
    assert record["symbol"] == "BTCUSDT"
    assert record["regime"] == "TREND_UP"
    assert record["ema200"] is not None
    assert record["source_close_time"] == frame.iloc[-1]["close_time"].isoformat()


def test_memory_ledger_is_idempotent_and_queryable(tmp_path):
    store = MarketStore(tmp_path / "memory.db")
    record = build_memory_record(candles(), "BTCUSDT")
    store.save_intelligence_memory(record)
    store.save_intelligence_memory(record)
    result = store.intelligence_memory("BTCUSDT")
    assert len(result) == 1
    assert result.iloc[0]["regime"] == "TREND_UP"
    assert result.iloc[0]["events"] == record["events"]
