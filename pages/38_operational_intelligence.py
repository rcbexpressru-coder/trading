import pandas as pd
import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.operational import build_operational_report
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Operational Intelligence",page_icon="🩺",layout="wide")
st.title("VXNQR :: Operational Intelligence")
st.caption("Stage 38 • collector heartbeat, source freshness, failures and stream diagnostics • local/read-only")
store=MarketStore(SETTINGS.db_path)
records=store.collector_health()
report=build_operational_report(records)
a,b,c,d,e=st.columns(5)
a.metric("Operational state",report["status"])
b.metric("Healthy sources",report["healthy_sources"])
c.metric("Degraded sources",report["degraded_sources"])
d.metric("Stale sources",report["stale_sources"])
e.metric("Recorded failures",report["total_failures"])
if not records:
    st.info("No collector telemetry is stored yet. Start the collector to begin monitoring.")
else:
    frame=pd.DataFrame(report["sources"])
    cols=[x for x in ["source","symbol","timeframe","state","status","age_seconds","stale_after_seconds","latency_ms","success_count","failure_count","consecutive_failures","last_observed_at","last_success_at","detail"] if x in frame]
    st.subheader("Latest source health")
    st.dataframe(frame[cols],width="stretch",hide_index=True)
    st.subheader("Recorded failures")
    failed=frame.loc[frame["failure_count"].fillna(0).astype(int)>0]
    if failed.empty: st.success("No request failures recorded for tracked source keys.")
    else: st.dataframe(failed[["source","symbol","timeframe","failure_count","consecutive_failures","detail"]],width="stretch",hide_index=True)
with st.expander("Interpretation and limitations"):
    st.markdown("\n".join("- "+x for x in report["limitations"]))
st.caption("Reads local SQLite telemetry only; no private endpoints, account access or order execution.")
