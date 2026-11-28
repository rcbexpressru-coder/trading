import pandas as pd
from datetime import datetime, timezone

from vxnqr.storage import MarketStore
from vxnqr.readiness import build_readiness_report


def test_empty_database_is_not_ready_but_integrity_is_reported(tmp_path):
    store = MarketStore(tmp_path / "ready.db")
    report = build_readiness_report(
        store, ["BTCUSDT"], ["1h"],
        now=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    assert report["status"] == "NOT_READY"
    assert report["sqlite_integrity"] == "ok"
    assert report["missing_pairs"] == 1


def test_missing_required_tables_blocks_readiness(tmp_path):
    store = MarketStore(tmp_path / "ready.db")
    with store.connect() as connection:
        connection.execute("DROP TABLE collector_health")
    report = build_readiness_report(
        store, [], [],
        now=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    assert report["status"] == "BLOCKED"
    assert "collector_health" in report["missing_tables"]


def test_open_exchange_candle_does_not_count_as_closed_history(tmp_path):
    store = MarketStore(tmp_path / "ready.db")
    now = pd.Timestamp("2026-01-01T12:00:00Z")
    candles = pd.DataFrame([
        {
            "symbol": "BTCUSDT", "timeframe": "1h",
            "open_time": now - pd.Timedelta(hours=2),
            "close_time": now - pd.Timedelta(hours=1),
            "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5,
            "volume": 10.0, "quote_volume": 1000.0, "trade_count": 10,
            "taker_buy_base": 5.0, "taker_buy_quote": 500.0,
        },
        {
            "symbol": "BTCUSDT", "timeframe": "1h",
            "open_time": now,
            "close_time": now + pd.Timedelta(hours=1),
            "open": 100.5, "high": 102.0, "low": 100.0, "close": 101.0,
            "volume": 4.0, "quote_volume": 404.0, "trade_count": 4,
            "taker_buy_base": 2.0, "taker_buy_quote": 202.0,
        },
    ])
    store.save_candles(candles)

    report = build_readiness_report(
        store, ["BTCUSDT"], ["1h"], now=now, minimum_candles=2,
    )

    assert report["status"] == "NOT_READY"
    assert report["coverage"][0]["candles"] == 1
    assert report["coverage"][0]["stored_candles_including_open"] == 2
    assert report["coverage"][0]["state"] == "INSUFFICIENT_HISTORY"
    assert report["coverage"][0]["latest_close_time"] == "2026-01-01T11:00:00+00:00"
