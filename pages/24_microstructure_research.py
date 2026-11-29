import pandas as pd
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.microstructure import analyze_microstructure
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Microstructure Research", page_icon="🌊", layout="wide")
st.title("VXNQR :: Market Microstructure Research")
st.caption("Stage 24 • order-flow persistence • funding • open interest • liquidation observations • public data")

store = MarketStore(SETTINGS.db_path)
available = sorted(set(SETTINGS.symbols) | set(store.snapshots().get("symbol", pd.Series(dtype=str)).dropna().astype(str)))
if not available:
    st.info("No symbols available. Start the public-data collector first.")
    st.stop()

symbol = st.selectbox("Asset", available)
candles = store.candles(symbol, "1h", 2000)
funding = store.funding_history(symbol, 1000)
oi = store.open_interest_history(symbol, "1h", 1000)
liquidations = store.liquidation_events(symbol, 5000)
snapshots = store.snapshot_history(symbol, 5000)
result = analyze_microstructure(candles, funding, oi, liquidations, snapshots)

st.subheader("Order-flow persistence")
a, b, c, d = st.columns(4)
a.metric("Mean taker imbalance", "—" if result["flow"]["mean_imbalance"] is None else f"{result['flow']['mean_imbalance']:.3f}")
b.metric("Lag-1 autocorrelation", "—" if result["flow"]["autocorrelation_lag1"] is None else f"{result['flow']['autocorrelation_lag1']:.3f}")
c.metric("Lag-4 autocorrelation", "—" if result["flow"]["autocorrelation_lag4"] is None else f"{result['flow']['autocorrelation_lag4']:.3f}")
d.metric("Strong imbalance bars", result["flow"]["strong_imbalance_bars"])
if not result["flow_history"].empty:
    st.line_chart(result["flow_history"].set_index("close_time")[["flow_imbalance"]])

st.subheader("Funding and open interest")
f, o = st.columns(2)
with f:
    st.json(result["funding"])
with o:
    st.json(result["open_interest"])

st.subheader("Observed liquidation activity")
st.json(result["liquidations"])
if not result["liquidation_clusters"].empty:
    st.dataframe(result["liquidation_clusters"].tail(100), width="stretch", hide_index=True)

st.subheader("Current stored top-of-book context")
st.json(result["liquidity"])

st.markdown("""
**Interpretation safeguards**
- Taker imbalance is a candle-level aggressor proxy, not a complete trade-by-trade order-flow feed.
- Autocorrelation describes persistence in the stored sample; it is not a predictive edge.
- Funding and OI statistics are descriptive. Their association with price does not establish causality.
- Liquidation events are observed Binance force-order stream messages, which are sampled and incomplete; observed notional is not total market liquidations.
- Top-of-book values are the latest stored snapshot, not guaranteed current executable depth.
""")
st.caption("Research-only. No causal claims, forecasts, private account endpoints or order placement.")
