import pandas as pd
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.research_lab import evaluate_strategy_lab
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Strategy Laboratory", page_icon="🧪", layout="wide")
st.title("VXNQR :: Strategy Laboratory")
st.caption("Stage 21 • comparable historical hypotheses • closed candles only • public data • read-only")

store = MarketStore(SETTINGS.db_path)
available = sorted(set(SETTINGS.symbols) | set(store.snapshots().get("symbol", pd.Series(dtype=str)).dropna().astype(str)))
if not available:
    st.info("No symbols available. Start the collector first.")
    st.stop()

c1, c2, c3 = st.columns(3)
with c1:
    symbol = st.selectbox("Asset", available)
with c2:
    step = st.selectbox("Evaluation spacing", [1, 4, 8, 12], index=1, format_func=lambda x: f"Every {x} closed 1h bars")
with c3:
    cost = st.number_input("Flat round-trip cost sensitivity (bps)", min_value=0.0, max_value=200.0, value=10.0, step=1.0)

candles = store.candles(symbol, "1h", 5000)
funding = store.funding_history(symbol, 5000)
result = evaluate_strategy_lab(candles, funding, step=step, round_trip_cost_bps=cost)

if result["insufficient_history"]:
    st.warning(f"Need at least 220 closed hourly candles; currently available: {result['bars']}.")
    st.stop()

m1, m2, m3 = st.columns(3)
m1.metric("Closed hourly bars", f"{result['bars']:,}")
m2.metric("Historical signal observations", f"{result['signals']:,}")
m3.metric("Flat cost assumption", f"{cost:.1f} bps round trip")

st.subheader("Hypothesis comparison")
if result["summary"].empty:
    st.info("No qualifying signals were found at the selected evaluation spacing.")
else:
    st.dataframe(result["summary"], width="stretch", hide_index=True)
    st.download_button("Export strategy research CSV", result["details"].to_csv(index=False),
                       file_name=f"vxnqr_{symbol.lower()}_strategy_lab.csv", mime="text/csv")

st.subheader("Research definitions")
st.dataframe(pd.DataFrame([
    {"Hypothesis": "EMA_TREND", "Rule": "Close > EMA20 > EMA50 > EMA200; inverse for short"},
    {"Hypothesis": "RSI_MEAN_REVERSION", "Rule": "RSI14 <= 30 long; >= 70 short"},
    {"Hypothesis": "DONCHIAN_BREAKOUT", "Rule": "Close breaks the prior 20-bar high/low; current bar excluded"},
    {"Hypothesis": "MACD_MOMENTUM", "Rule": "MACD line and histogram agree in direction"},
    {"Hypothesis": "FUNDING_EXTREME_CONTRARIAN", "Rule": "Funding in trailing prior-only 10th/90th percentile tail"},
]), width="stretch", hide_index=True)

st.caption("Signals are evaluated on a shared, spaced event clock; multiple signals may overlap and are not portfolio trades. Outcomes use the first closed 1h candle at/after each horizon. Flat cost is a sensitivity deduction, not measured spread, slippage, funding paid, market impact or a fill model. No parameter optimization, position sizing, compounding, risk limits or live execution is included. Results are historical descriptive evidence, not forecasts or proof of future profitability.")
