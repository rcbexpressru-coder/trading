import pandas as pd

from vxnqr.quality import build_quality_report
from vxnqr.storage import MarketStore


def _insert_candle(connection, symbol, open_time, close_time):
    connection.execute(
        """INSERT INTO candles
        (symbol,timeframe,open_time,close_time,open,high,low,close,volume,quote_volume,trade_count,taker_buy_base,taker_buy_quote)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (symbol, "1h", open_time, close_time, 100, 101, 99, 100, 10, 1000, 5, 5, 500),
    )


def test_quality_report_detects_coverage_staleness_and_gaps(tmp_path):
    store = MarketStore(tmp_path / "quality.db")
    with store.connect() as connection:
        _insert_candle(connection, "BTCUSDT", "2026-01-01T00:00:00+00:00", "2026-01-01T00:59:59+00:00")
        _insert_candle(connection, "BTCUSDT", "2026-01-01T02:00:00+00:00", "2026-01-01T02:59:59+00:00")
    report = build_quality_report(
        store, ["BTCUSDT", "ETHUSDT"], ["1h"],
        now=pd.Timestamp("2026-01-01T03:00:00Z"),
    )
    summary = report["summary"]
    assert summary["expected_candle_pairs"] == 2
    assert summary["present_candle_pairs"] == 1
    assert summary["candle_pair_coverage_pct"] == 50.0
    assert summary["observed_gap_count"] == 1
    candle = report["sources"].query("source == 'candles:BTCUSDT:1h'").iloc[0]
    assert candle["status"] == "FRESH"
    assert candle["records"] == 2
    assert candle["stored_candles"] == 2


def test_quality_report_marks_empty_sources_without_fabricating_freshness(tmp_path):
    store = MarketStore(tmp_path / "empty.db")
    report = build_quality_report(store, ["BTCUSDT"], ["1h"], now="2026-01-01T00:00:00Z")
    assert report["sources"]["status"].eq("NO_DATA").all()
    assert report["summary"]["empty_sources"] == 6


def test_quality_report_excludes_open_candles_and_flags_future_source_timestamps(tmp_path):
    store = MarketStore(tmp_path / "future.db")
    with store.connect() as connection:
        _insert_candle(connection, "BTCUSDT", "2026-01-01T02:00:00+00:00", "2026-01-01T02:59:59+00:00")
        _insert_candle(connection, "BTCUSDT", "2026-01-01T03:00:00+00:00", "2026-01-01T03:59:59+00:00")
    report = build_quality_report(
        store, ["BTCUSDT"], ["1h"], now=pd.Timestamp("2026-01-01T03:00:00Z"),
    )
    candle = report["sources"].query("source == 'candles:BTCUSDT:1h'").iloc[0]
    assert candle["records"] == 1
    assert candle["stored_candles"] == 2
    assert candle["open_or_future_candles"] == 1
    assert report["summary"]["open_or_future_candles"] == 1
    assert candle["status"] == "FRESH"
