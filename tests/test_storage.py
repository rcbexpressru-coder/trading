import sqlite3

from vxnqr.storage import MarketStore


def test_snapshot_saves_open_interest_and_basis(tmp_path):
    store = MarketStore(tmp_path / "market.db")
    premium = {
        "markPrice": "101.0",
        "indexPrice": "100.0",
        "lastFundingRate": "0.0001",
    }
    depth = {
        "bids": [["100.9", "2.0"], ["100.8", "3.0"]],
        "asks": [["101.1", "4.0"], ["101.2", "5.0"]],
    }
    store.save_snapshot("BTCUSDT", premium, depth, {"openInterest": "12345.6"})
    row = store.snapshots().iloc[0]
    assert row["open_interest"] == 12345.6
    assert row["basis_bps"] == 100.0
    assert row["best_bid"] == 100.9
    assert row["best_ask"] == 101.1


def test_existing_snapshot_table_is_migrated(tmp_path):
    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            """CREATE TABLE snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT, captured_at TEXT,
                mark_price REAL, index_price REAL, funding_rate REAL,
                best_bid REAL, best_ask REAL, bid_qty REAL, ask_qty REAL
            )"""
        )
    MarketStore(db_path)
    with sqlite3.connect(db_path) as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(snapshots)")}
    assert {"open_interest", "basis_bps"}.issubset(columns)



def test_anomaly_events_persist_and_resolve(tmp_path):
    store = MarketStore(tmp_path / "anomalies.db")
    event = {
        "symbol": "BTCUSDT",
        "source_time": "2026-11-28T12:59:59+00:00",
        "result": {
            "level": "ELEVATED", "score": 45, "coverage": 3,
            "explanation": "Volume spike; High volatility",
            "components": [{"name": "volume", "points": 30, "evidence": "Volume spike"}],
        },
    }
    store.sync_anomaly_events([event], ["BTCUSDT", "ETHUSDT"])
    active = store.anomaly_events(active_only=True)
    assert len(active) == 1
    assert active.iloc[0]["symbol"] == "BTCUSDT"
    assert active.iloc[0]["components"][0]["name"] == "volume"

    store.sync_anomaly_events([], ["BTCUSDT", "ETHUSDT"])
    assert store.anomaly_events(active_only=True).empty
    history = store.anomaly_events(active_only=False)
    assert len(history) == 1
    assert not bool(history.iloc[0]["active"])


def test_collector_health_upserts_counters_and_consecutive_failures(tmp_path):
    store = MarketStore(tmp_path / "health.db")
    store.record_collector_health("collector", "klines", "OK", 12.5, "BTCUSDT", "1h")
    store.record_collector_health("collector", "klines", "ERROR", 30.0, "BTCUSDT", "1h", "timeout")
    failed = store.collector_health()
    assert len(failed) == 1
    assert int(failed.iloc[0]["success_count"]) == 1
    assert int(failed.iloc[0]["failure_count"]) == 1
    assert int(failed.iloc[0]["consecutive_failures"]) == 1
    assert failed.iloc[0]["detail"] == "timeout"

    store.record_collector_health("collector", "klines", "OK", 8.0, "BTCUSDT", "1h")
    recovered = store.collector_health().iloc[0]
    assert int(recovered["success_count"]) == 2
    assert int(recovered["failure_count"]) == 1
    assert int(recovered["consecutive_failures"]) == 0
    assert recovered["status"] == "OK"
