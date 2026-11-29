import pandas as pd
import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.scenario_calibration import evaluate_scenario_history
from vxnqr.intrabar_audit import audit_event_paths

st.set_page_config(page_title="VXNQR — Intrabar Resolution", page_icon="🧭", layout="wide")
st.title("VXNQR :: Multi-Resolution Outcome Auditor")
st.caption("Stage 35 • compare 1h scenario paths with finer 5m OHLC evidence")
store = MarketStore(SETTINGS.db_path)
symbols = sorted(set(SETTINGS.symbols))
symbol = st.selectbox("Asset", symbols)
coarse = store.candles(symbol, "1h", 5000)
detail = store.candles(symbol, "5m", 20000)
if coarse.empty or detail.empty:
    st.info("Both 1h and 5m candle history are required.")
    st.stop()
calibration = evaluate_scenario_history(coarse, max_events=500)
if calibration["events"].empty:
    st.info("No historical breakout events available for the current stored sample.")
    st.stop()
result = audit_event_paths(calibration["events"], detail, horizon_hours=24)
if result["status"] != "COMPLETED":
    st.warning(result["reason"])
    st.stop()
a, b, c = st.columns(3)
a.metric("Events audited", result["events_audited"])
b.metric("Complete detail paths", result["complete_paths"])
c.metric("Incomplete paths", result["incomplete_paths"])
st.dataframe(result["details"], width="stretch", hide_index=True)
st.write(result["note"])
st.caption("This is a historical path-resolution diagnostic, not a trade simulator or a forecast. Five-minute OHLC cannot reveal tick order within each five-minute candle.")
