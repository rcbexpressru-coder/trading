import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.temporal_audit import audit_candle_integrity, audit_prefix_invariance

st.set_page_config(page_title="VXNQR — Temporal Integrity", page_icon="⏱️", layout="wide")
st.title("VXNQR :: Temporal Integrity & Look-Ahead Auditor")
st.caption("Stage 33 • prefix-invariance checks inspired by mature backtesting safeguards")
store = MarketStore(SETTINGS.db_path)
symbols = sorted(set(SETTINGS.symbols))
symbol = st.selectbox("Asset", symbols)
timeframe = st.selectbox("Timeframe", ["1h", "4h", "15m", "5m", "1m"], index=0)
candles = store.candles(symbol, timeframe, 5000)
if candles.empty:
    st.info("No stored candles for this selection.")
    st.stop()
integrity = audit_candle_integrity(candles)
temporal = audit_prefix_invariance(candles)
a, b, c = st.columns(3)
a.metric("Candle integrity", integrity["status"])
b.metric("Feature prefix audit", temporal["status"])
c.metric("Feature comparisons", temporal.get("comparisons", 0))
st.subheader("Candle integrity")
st.json(integrity)
st.subheader("Prefix-invariance audit")
st.write(temporal.get("note", temporal.get("reason", "")))
st.write("Features checked:", ", ".join(temporal.get("features_checked", [])))
if temporal.get("mismatches"):
    st.dataframe(temporal["mismatches"], width="stretch", hide_index=True)
else:
    st.success("No prefix-dependent feature values were detected in the tested checkpoints.")
st.caption("A pass is not proof that every downstream model, label, strategy, data join, or universe filter is free of leakage. Re-run after changing indicator or structure logic.")
