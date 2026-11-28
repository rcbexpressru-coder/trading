import pandas as pd
import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.readiness import build_readiness_report

st.set_page_config(page_title="VXNQR — System Readiness",page_icon="🚦",layout="wide")
st.title("VXNQR :: System Readiness Console")
st.caption("Stage 40 • local database integrity, market-data coverage and collector health • read-only")
store=MarketStore(SETTINGS.db_path)
with store.connect() as connection:
    stored=pd.read_sql_query("SELECT DISTINCT symbol FROM candles ORDER BY symbol",connection)
symbols=sorted(set(SETTINGS.symbols)|set(stored.get("symbol",pd.Series(dtype=str)).dropna().astype(str)))
selected=st.multiselect("Readiness universe",symbols,default=symbols)
timeframes=st.multiselect("Required timeframes",["1m","5m","15m","1h","4h"],default=["1h","4h"])
if not selected or not timeframes:
    st.info("Choose at least one symbol and timeframe to run the local readiness check."); st.stop()
report=build_readiness_report(store,selected,timeframes)
a,b,c,d,e=st.columns(5)
a.metric("System state",report["status"])
b.metric("Ready pairs",f"{report['ready_pairs']}/{report['symbol_timeframe_count']}")
c.metric("Stale pairs",report["stale_pairs"])
d.metric("Stage 30 bundles",report["stage30_evidence_bundles"])
e.metric("SQLite integrity",report["sqlite_integrity"].upper())
st.subheader("Market-data coverage")
st.dataframe(pd.DataFrame(report["coverage"]),width="stretch",hide_index=True)
st.subheader("Collector operations")
h=report["collector_health"]
x,y,z=st.columns(3)
x.metric("Collector state",h["status"])
y.metric("Healthy sources",h["healthy_sources"])
z.metric("Recorded failures",h["total_failures"])
if report["missing_tables"]: st.error("Missing required tables: "+", ".join(report["missing_tables"]))
with st.expander("Readiness rules and limitations"):
    st.markdown("\n".join("- "+item for item in report["limitations"]))
    st.json({"required_tables_checked":sorted(["candles","snapshots","funding_rates","open_interest_history","liquidation_events","intelligence_memory","shadow_observations","intelligence_snapshots","collector_health"]),
             "minimum_closed_candles_per_pair":205})
st.caption("This is a local research-readiness check, not a live-trading authorization. It does not contact private exchange endpoints or place orders.")
