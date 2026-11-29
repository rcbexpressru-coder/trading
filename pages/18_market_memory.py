import pandas as pd
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Market Memory", page_icon="🧠", layout="wide")
st.title("VXNQR :: Market Intelligence Memory")
st.caption("Stage 18 • immutable closed-candle observations • public market data • read-only")

store = MarketStore(SETTINGS.db_path)
universe = sorted(set(SETTINGS.symbols) | set(store.snapshots().get("symbol", pd.Series(dtype=str)).dropna().astype(str)))
if not universe:
    st.info("No market symbols are configured or stored.")
    st.stop()
selected = st.multiselect("Memory universe", universe, default=list(SETTINGS.symbols))
limit = st.slider("Maximum observations per symbol", min_value=100, max_value=5000, value=1000, step=100)
frames = [store.intelligence_memory(symbol=symbol, timeframe="1h", limit=limit) for symbol in selected]
frames = [frame for frame in frames if not frame.empty]
if not frames:
    st.info("No memory observations yet. Start the collector and allow at least 200 closed hourly candles.")
    st.code("python -m vxnqr.collector --loop", language="powershell")
    st.stop()
memory = pd.concat(frames, ignore_index=True).sort_values("source_close_time")
latest = memory.sort_values("source_close_time").groupby("symbol", as_index=False).tail(1)
c1,c2,c3 = st.columns(3)
c1.metric("Stored observations", f"{len(memory):,}")
c2.metric("Assets remembered", memory["symbol"].nunique())
c3.metric("Latest source candle (UTC)", memory["source_close_time"].max().strftime("%Y-%m-%d %H:%M"))
st.subheader("Latest remembered market states")
st.dataframe(latest[["symbol","source_close_time","close","regime","rsi14","atr14_pct","return_1h_pct","return_24h_pct","volume_ratio","events"]], width="stretch", hide_index=True)
st.subheader("Historical state timeline")
symbol = st.selectbox("Asset timeline", selected, key="memory_symbol")
history = memory[memory["symbol"] == symbol].sort_values("source_close_time")
st.line_chart(history.set_index("source_close_time")[["close"]], width="stretch")
st.dataframe(history[["source_close_time","regime","rsi14","atr14_pct","return_1h_pct","return_24h_pct","volume_ratio","events"]].tail(200), width="stretch", hide_index=True)
st.download_button("Export selected memory as CSV", memory.to_csv(index=False), file_name="vxnqr_market_memory.csv", mime="text/csv")
st.caption("Memory records are append-only per symbol, timeframe and candle close. Duplicate collector cycles do not overwrite the original observation. Historical regime labels are descriptive trend states, not forecasts.")
