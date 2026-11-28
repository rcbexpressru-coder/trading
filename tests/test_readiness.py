from datetime import datetime, timezone
from vxnqr.storage import MarketStore
from vxnqr.readiness import build_readiness_report


def test_empty_database_is_not_ready_but_integrity_is_reported(tmp_path):
    store=MarketStore(tmp_path/"ready.db")
    report=build_readiness_report(store,["BTCUSDT"],["1h"],now=datetime(2026,1,1,tzinfo=timezone.utc))
    assert report["status"]=="NOT_READY"
    assert report["sqlite_integrity"]=="ok"
    assert report["missing_pairs"]==1


def test_missing_required_tables_blocks_readiness(tmp_path):
    store=MarketStore(tmp_path/"ready.db")
    with store.connect() as c: c.execute("DROP TABLE collector_health")
    report=build_readiness_report(store,[],[],now=datetime(2026,1,1,tzinfo=timezone.utc))
    assert report["status"]=="BLOCKED"
    assert "collector_health" in report["missing_tables"]
