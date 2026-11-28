import json
import pandas as pd
import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.strategy_matrix import build_strategy_matrix

st.set_page_config(page_title="VXNQR — Strategy Evidence Matrix",page_icon="🧭",layout="wide")
st.title("VXNQR :: Multi-Strategy Evidence Matrix")
st.caption("Stage 39 • five transparent research hypotheses • closed candles only • no execution")
store=MarketStore(SETTINGS.db_path)
with store.connect() as connection:
    stored=pd.read_sql_query("SELECT DISTINCT symbol FROM candles ORDER BY symbol",connection)
symbols=sorted(set(SETTINGS.symbols)|set(stored.get("symbol",pd.Series(dtype=str)).dropna().astype(str)))
if not symbols:
    st.info("No symbols are configured or stored yet."); st.stop()
left,right=st.columns(2)
symbol=left.selectbox("Asset",symbols)
timeframe=right.selectbox("Timeframe",["1h","4h","15m","5m"])
frame=store.candles(symbol,timeframe,1000)
if frame.empty:
    st.warning(f"No stored {timeframe} candles for {symbol}. Run the collector."); st.stop()
report=build_strategy_matrix(frame)
a,b,c,d,e=st.columns(5)
a.metric("Research state",report["status"])
b.metric("Directional balance",f"{report['directional_balance']:+.1f}" if report["directional_balance"] is not None else "—")
c.metric("Vote agreement",f"{report['vote_agreement_pct']:.1f}%" if report["vote_agreement_pct"] is not None else "—")
d.metric("Active votes",f"{report['active_votes']}/5")
e.metric("Closed candles",report["candle_count"])
st.caption(f"Last closed candle: {report['source_close_time']} UTC • last close: {report['last_close']}")
if report["status"]=="DISAGREEMENT": st.warning("Research hypotheses disagree. Preserve the conflict; do not force consensus.")
elif report["status"]=="LOW_COVERAGE": st.info("Only one hypothesis is active. Coverage is too low for consensus.")
elif report["status"]=="INSUFFICIENT_DATA": st.info("At least 205 fully closed candles are required.")
st.subheader("Independent strategy observations")
st.dataframe(pd.DataFrame([{"hypothesis":x["strategy"],"state":x["state"],"weight":x["weight"],
    "evidence":x["rationale"],"inputs":json.dumps(x["inputs"],sort_keys=True)} for x in report["strategies"]]),width="stretch",hide_index=True)
with st.expander("Consensus calculation and limitations"):
    st.json({"bullish_votes":report.get("bullish_votes"),"bearish_votes":report.get("bearish_votes"),
             "neutral_votes":report.get("neutral_votes"),"conflicts":report.get("conflicts"),"limitations":report["limitations"]})
st.download_button("Download research matrix (JSON)",data=json.dumps(report,indent=2,sort_keys=True,default=str),
    file_name=f"vxnqr_strategy_matrix_{symbol}_{timeframe}.json",mime="application/json")
st.caption("Directional balance and vote agreement are descriptive evidence summaries, not probabilities, forecasts, recommendations, or trade instructions.")
