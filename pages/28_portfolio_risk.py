import pandas as pd
import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.portfolio_risk import portfolio_risk

st.set_page_config(page_title="VXNQR — Portfolio Risk",page_icon="🧮",layout="wide")
st.title("VXNQR :: Portfolio Risk Intelligence")
st.caption("Stage 28 • correlation, concentration, historical drawdown and tail-risk diagnostics • no execution")
store=MarketStore(SETTINGS.db_path)
symbols=sorted(set(SETTINGS.symbols))
selected=st.multiselect("Assets",symbols,default=symbols)
if not selected: st.stop()
weights={}
cols=st.columns(min(4,len(selected)))
for i,symbol in enumerate(selected):
    with cols[i%len(cols)]:
        weights[symbol]=st.number_input(f"{symbol} research weight",min_value=-1.0,max_value=1.0,value=1.0/len(selected),step=.05)
frames={}
for symbol in selected:
    candles=store.candles(symbol,"1h",5000)
    if not candles.empty:
        close=pd.to_numeric(candles.close,errors="coerce")
        frames[symbol]=close.pct_change()*100
returns=pd.DataFrame(frames).dropna()
result=portfolio_risk(returns,weights)
if result["status"]!="COMPLETED":
    st.warning(result["reason"]); st.stop()
a,b,c,d=st.columns(4)
a.metric("Historical max drawdown",f"{result['max_drawdown_pct']:.2f}%")
b.metric("Historical VaR",f"{result['historical_var_pct']:.2f}%")
c.metric("Historical expected shortfall",f"{result['historical_expected_shortfall_pct']:.2f}%")
d.metric("Complete observations",result["observations"])
st.subheader("Return correlation")
st.dataframe(result["correlation"],width="stretch")
st.subheader("Research exposure weights")
st.json(result["weights_normalized"])
st.write(result["note"])
st.caption("Weights are normalized research exposures only. This does not model leverage, margin, liquidation, fees, funding, execution or future risk.")
