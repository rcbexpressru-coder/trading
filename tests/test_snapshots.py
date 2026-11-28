import json

import pytest

from vxnqr.snapshots import build_intelligence_snapshot
from vxnqr.storage import MarketStore


def _memory():
    return {
        "symbol": "BTCUSDT", "timeframe": "1h",
        "source_close_time": "2026-01-01T00:59:59Z",
        "close": 100.0, "ema20": 99.0, "ema50": 98.0, "ema200": 95.0,
        "rsi14": 55.0, "atr14_pct": 1.2, "return_1h_pct": .5,
        "return_24h_pct": 2.0, "volume_ratio": 1.1, "regime": "TREND_UP",
        "events": [],
    }


def test_snapshot_is_versioned_and_immutable(tmp_path):
    memory = _memory()
    record = build_intelligence_snapshot(memory, {"funding_rate": .0001, "open_interest": 123})
    store = MarketStore(tmp_path / "snap.db")
    digest = store.save_intelligence_snapshot(record)
    changed = dict(record)
    changed["payload"] = {"changed": True}
    duplicate_digest = store.save_intelligence_snapshot(changed)
    rows = store.intelligence_snapshots("BTCUSDT")
    assert len(rows) == 1
    assert rows.iloc[0]["payload_sha256"] == digest
    assert duplicate_digest == digest
    assert rows.iloc[0]["payload"]["market_context"]["funding_rate"] == .0001


def test_duplicate_source_candle_returns_the_persisted_digest(tmp_path):
    store = MarketStore(tmp_path / "snap.db")
    first = build_intelligence_snapshot(_memory(), {"quote": {"bid": 99.9}})
    first_digest = store.save_intelligence_snapshot(first)

    # Same source-candle identity, but later auxiliary observations differ.
    second = build_intelligence_snapshot(_memory(), {"quote": {"bid": 100.1}})
    second_digest = store.save_intelligence_snapshot(second)

    stored = store.intelligence_snapshots("BTCUSDT").iloc[0]
    assert first_digest == second_digest == stored["payload_sha256"]
    assert stored["payload"]["market_context"]["quote"]["bid"] == 99.9


def test_snapshot_storage_rejects_non_json_payload(tmp_path):
    store = MarketStore(tmp_path / "snap.db")
    record = build_intelligence_snapshot(_memory(), {"funding_rate": .0001})
    record["payload"]["market_context"]["bad"] = float("nan")
    with pytest.raises(ValueError):
        store.save_intelligence_snapshot(record)
