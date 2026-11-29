from datetime import datetime, timezone, timedelta
from vxnqr.operational import build_operational_report


def test_empty_report():
    assert build_operational_report([], datetime(2026,1,1,tzinfo=timezone.utc))["status"] == "NO_TELEMETRY"


def test_fresh_success_is_healthy():
    now=datetime(2026,1,1,0,10,tzinfo=timezone.utc)
    r=build_operational_report([{"source":"klines","last_observed_at":now.isoformat(),"last_success_at":now.isoformat(),"status":"OK","consecutive_failures":0,"failure_count":0}],now)
    assert r["status"]=="HEALTHY" and r["healthy_sources"]==1


def test_stale_source_is_critical():
    now=datetime(2026,1,1,1,tzinfo=timezone.utc); old=(now-timedelta(hours=1)).isoformat()
    r=build_operational_report([{"source":"klines","last_observed_at":old,"last_success_at":old,"status":"OK","consecutive_failures":0,"failure_count":0}],now)
    assert r["status"]=="CRITICAL" and r["stale_sources"]==1


def test_failure_is_degraded_and_counted():
    now=datetime(2026,1,1,tzinfo=timezone.utc)
    r=build_operational_report([{"source":"market_snapshot","last_observed_at":now.isoformat(),"last_success_at":now.isoformat(),"status":"ERROR","consecutive_failures":2,"failure_count":5}],now)
    assert r["status"]=="DEGRADED" and r["total_failures"]==5


def test_never_successful_is_critical():
    now=datetime(2026,1,1,tzinfo=timezone.utc)
    r=build_operational_report([{"source":"force_order_stream","last_observed_at":now.isoformat(),"last_success_at":None,"status":"ERROR","consecutive_failures":1,"failure_count":1}],now)
    assert r["status"]=="CRITICAL" and r["never_successful_sources"]==1


def test_empty_dataframe_telemetry_is_handled():
    import pandas as pd
    report=build_operational_report(pd.DataFrame())
    assert report["status"]=="NO_TELEMETRY"


def test_future_dated_telemetry_is_clock_skew_and_never_healthy():
    now=datetime(2026,1,1,tzinfo=timezone.utc)
    future=(now+timedelta(minutes=5)).isoformat()
    report=build_operational_report([{
        "source":"klines","last_observed_at":future,"last_success_at":future,
        "status":"OK","consecutive_failures":0,"failure_count":0,
    }],now)
    assert report["status"]=="CRITICAL"
    assert report["clock_skew_sources"]==1
    assert report["sources"][0]["state"]=="CLOCK_SKEW"
    assert report["sources"][0]["age_seconds"]<0
