import numpy as np
import pandas as pd
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.drift import assess_feature_drift
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Evidence Drift", page_icon="📡", layout="wide")
st.title("VXNQR :: Evidence Drift Observatory")
st.caption("Stage 26 • prospective feature-distribution monitoring • descriptive diagnostics only")

store = MarketStore(SETTINGS.db_path)
symbols = sorted(set(SETTINGS.symbols) | set(
    store.shadow_observations(timeframe="1h", limit=10000).get("symbol", pd.Series(dtype=str)).dropna()
))
if not symbols:
    st.info("No prospective shadow observations exist yet. Start the collector to build a baseline.")
    st.stop()
selected = st.multiselect("Assets", symbols, default=symbols)
frames = [store.shadow_observations(symbol, timeframe="1h", limit=5000) for symbol in selected]
observations = pd.concat([frame for frame in frames if not frame.empty], ignore_index=True) if any(not frame.empty for frame in frames) else pd.DataFrame()
if observations.empty:
    st.info("No shadow records for the selected assets.")
    st.stop()

rows = []
for _, record in observations.iterrows():
    payload = record.get("payload", {})
    if not isinstance(payload, dict):
        continue
    row = {"symbol": record["symbol"], "source_close_time": record["source_close_time"]}
    for key in ("rsi14", "atr14_pct", "return_1h_pct", "return_24h_pct", "relative_volume"):
        row[key] = payload.get(key)
    rows.append(row)
features = pd.DataFrame(rows).sort_values(["symbol", "source_close_time"])
st.subheader("Per-asset drift diagnostics")
for symbol in selected:
    frame = features.loc[features["symbol"] == symbol].drop(columns=["symbol", "source_close_time"], errors="ignore")
    if len(frame) < 60:
        st.warning(f"{symbol}: {len(frame)} observations; at least 60 are required for a 30/30 comparison.")
        continue
    split = len(frame) // 2
    report = assess_feature_drift(frame.iloc[:split], frame.iloc[split:], min_samples=30)
    st.markdown(f"**{symbol}** — prior half vs recent half ({split} / {len(frame)-split} observations)")
    st.dataframe(report, width="stretch", hide_index=True)

st.markdown("""
**Interpretation**
- The prior half is the reference distribution; the recent half is the comparison window.
- PSI uses reference quantile bins. Robust shift expresses median displacement in reference median-absolute-deviation units.
- Thresholds are screening heuristics, not calibrated significance levels. A flagged shift can reflect a genuine regime change, source/data changes, or sampling noise.
- No detected shift does not prove stationarity. This page does not retrain models, change weights, or issue trade signals.
""")
st.caption("Public-data research only • read-only • no automated strategy promotion")
