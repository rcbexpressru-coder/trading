"""Stage 38: local collector health diagnostics."""
from datetime import datetime, timezone
import pandas as pd

SCHEMA_VERSION = "stage38-operational-health-v1"
SOURCE_STALE_SECONDS = {"klines":900,"market_snapshot":900,"funding_history":7200,"open_interest_history":7200,"universe_discovery":1800,"force_order_stream":300,"collector_cycle":900,"intelligence_persistence":1800}


def build_operational_report(records, now=None):
    now = pd.Timestamp(now or datetime.now(timezone.utc))
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    frame = records.copy() if isinstance(records, pd.DataFrame) else pd.DataFrame(records or [])
    if frame.empty:
        return {"schema_version":SCHEMA_VERSION,"status":"NO_TELEMETRY","source_count":0,"healthy_sources":0,"degraded_sources":0,"stale_sources":0,"clock_skew_sources":0,"never_successful_sources":0,"total_failures":0,"sources":[],"limitations":["No collector telemetry exists yet; start the collector.","This is local process telemetry, not proof of exchange availability or data correctness."]}
    rows=[]
    for record in frame.to_dict(orient="records"):
        source=str(record.get("source","unknown"))
        observed=pd.to_datetime(record.get("last_observed_at"),utc=True,errors="coerce")
        success=pd.to_datetime(record.get("last_success_at"),utc=True,errors="coerce")
        age=(now-observed).total_seconds() if pd.notna(observed) else None
        success_age=(now-success).total_seconds() if pd.notna(success) else None
        stale_after=SOURCE_STALE_SECONDS.get(source,1800)
        clock_skew=(age is not None and age < 0) or (success_age is not None and success_age < 0)
        if clock_skew:
            state="CLOCK_SKEW"
        elif age is None:
            state="UNKNOWN"
        elif age>stale_after:
            state="STALE"
        elif str(record.get("status","")).upper()!="OK" or int(record.get("consecutive_failures") or 0)>0:
            state="DEGRADED"
        else:
            state="HEALTHY"
        record.update({"age_seconds":round(age,1) if age is not None else None,"stale_after_seconds":stale_after,"last_success_age_seconds":round(success_age,1) if success_age is not None else None,"state":state})
        rows.append(record)
    states=[r["state"] for r in rows]
    healthy=states.count("HEALTHY"); degraded=states.count("DEGRADED"); stale=states.count("STALE")
    clock_skew_count=states.count("CLOCK_SKEW")
    never=sum(pd.isna(pd.to_datetime(r.get("last_success_at"),utc=True,errors="coerce")) for r in rows)
    failures=sum(int(r.get("failure_count") or 0) for r in rows)
    status="CRITICAL" if stale or never or clock_skew_count else ("HEALTHY" if healthy==len(rows) else "DEGRADED")
    return {"schema_version":SCHEMA_VERSION,"status":status,"source_count":len(rows),"healthy_sources":healthy,"degraded_sources":degraded,"stale_sources":stale,"clock_skew_sources":clock_skew_count,"never_successful_sources":int(never),"total_failures":failures,"sources":sorted(rows,key=lambda r:(r["state"],r["source"],str(r.get("symbol") or ""),str(r.get("timeframe") or ""))),"limitations":["Freshness thresholds are local diagnostics, not exchange SLAs.","Future-dated telemetry is classified as clock skew and blocks a healthy status.","A successful request does not prove source completeness or correctness.","Process heartbeats cannot detect every host, clock, network or database failure.","Force-order events are sampled; silence alone does not prove stream failure.","Counters are per source key, not a complete request log."]}
