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
