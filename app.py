import asyncio
from datetime import datetime, timezone
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from streamlit_autorefresh import st_autorefresh
from vxnqr.config import SETTINGS
from vxnqr.exchange import PublicFuturesClient
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR Crypto Intelligence", page_icon="📡", layout="wide")
st.title("VXNQR :: Crypto Intelligence Engine")
st.caption("Stage 1 — read-only public futures market data")

with st.sidebar:
    choices = list(dict.fromkeys(SETTINGS.symbols + ("BTCUSDT","ETHUSDT","SOLUSDT","BNBUSDT","XRPUSDT")))
    symbols = st.multiselect("Symbols", choices, default=list(SETTINGS.symbols))
    tf = st.selectbox("Timeframe", ["1m","5m","15m","1h","4h"], index=2)
    refresh = st.selectbox("Refresh seconds", [15,30,60], index=0)
    st.caption("No exchange keys or trading functionality.")
st_autorefresh(interval=refresh*1000, key="vxnqr_refresh")
store = MarketStore(SETTINGS.db_path)

async def fetch(symbols):
    out = {}
    async with PublicFuturesClient(SETTINGS.base_url, SETTINGS.http_timeout) as api:
        for s in symbols:
            try:
                out[s] = await asyncio.gather(api.premium(s), api.depth(s))
            except Exception as e:
                out[s] = e
    return out

if not symbols:
    st.info("Select one or more symbols.")
    st.stop()

with st.spinner("Fetching public market data"):
    live = asyncio.run(fetch(symbols))
    for s, result in live.items():
        if isinstance(result, Exception):
            st.warning(f"{s}: {result}")
        else:
            store.save_snapshot(s, result[0], result[1])

snaps = store.snapshots()
if not snaps.empty:
    shown = snaps[snaps.symbol.isin(symbols)]
    cards = st.columns(min(4, max(1,len(shown))))
    for i, (_, r) in enumerate(shown.iterrows()):
        with cards[i % len(cards)]:
            st.metric(r.symbol, f"{r.mark_price:,.4f}", f"Funding {r.funding_rate:.5%}")

st.subheader("Latest market snapshots")
if not snaps.empty:
    view = snaps[snaps.symbol.isin(symbols)].copy()
    view["spread_bps"] = (view.best_ask-view.best_bid)/view.mark_price*10000
    st.dataframe(view, use_container_width=True, hide_index=True)
else:
    st.info("No snapshots available yet.")

st.subheader("Candles")
for s in symbols:
    df = store.candles(s, tf, 300)
    with st.expander(f"{s} / {tf}", expanded=(s == symbols[0])):
        if df.empty:
            st.warning("No candles in local database. Run the collector once from terminal.")
            continue
        fig = go.Figure(go.Candlestick(x=df.open_time, open=df.open, high=df.high,
                                       low=df.low, close=df.close, name=s))
        fig.update_layout(height=450, xaxis_rangeslider_visible=False, template="plotly_dark")
        st.plotly_chart(fig, use_container_width=True)
        st.download_button(f"Export {s} candles CSV", df.to_csv(index=False),
                           file_name=f"{s}_{tf}.csv", mime="text/csv")
st.caption(f"Local DB: {SETTINGS.db_path} • UTC: {datetime.now(timezone.utc).isoformat()}")
