import json
from vxnqr.snapshots import build_intelligence_snapshot
from vxnqr.storage import MarketStore


def test_snapshot_is_versioned_and_immutable(tmp_path):
    memory={"symbol":"BTCUSDT","timeframe":"1h","source_close_time":"2026-01-01T00:59:59Z",
      "close":100.0,"ema20":99.0,"ema50":98.0,"ema200":95.0,"rsi14":55.0,
      "atr14_pct":1.2,"return_1h_pct":.5,"return_24h_pct":2.0,"volume_ratio":1.1,
      "regime":"TREND_UP","events":[]}
    record=build_intelligence_snapshot(memory,{"funding_rate":.0001,"open_interest":123})
    store=MarketStore(tmp_path/"snap.db")
    digest=store.save_intelligence_snapshot(record)
    changed=dict(record); changed["payload"]={"changed":True}
    store.save_intelligence_snapshot(changed)
    rows=store.intelligence_snapshots("BTCUSDT")
    assert len(rows)==1
    assert rows.iloc[0]["payload_sha256"]==digest
    assert rows.iloc[0]["payload"]["market_context"]["funding_rate"]==.0001
