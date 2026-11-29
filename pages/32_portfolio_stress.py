import pandas as pd
import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.portfolio_stress import portfolio_stress

st.set_page_config(page_title="VXNQR — Portfolio Stress", page_icon="🧯", layout="wide")
st.title("VXNQR :: Portfolio Stress & Concentration Lab")
st.caption("Stage 32 • historical component risk and user-defined hypothetical shocks • no execution")
store = MarketStore(SETTINGS.db_path)
symbols = sorted(set(SETTINGS.symbols))
selected = st.multiselect("Assets", symbols, default=symbols)
if not selected:
    st.stop()
weights = {}
shocks = {}
cols = st.columns(min(4, len(selected)))
for i, symbol in enumerate(selected):
    with cols[i % len(cols)]:
        weights[symbol] = st.number_input(f"{symbol} research weight", min_value=-1.0, max_value=1.0, value=1.0 / len(selected), step=0.05)
        shocks[symbol] = st.number_input(f"{symbol} stress shock (%)", min_value=-100.0, max_value=100.0, value=-10.0, step=1.0)
frames = {}
for symbol in selected:
    candles = store.candles(symbol, "1h", 5000)
    if not candles.empty:
        frames[symbol] = pd.to_numeric(candles.close, errors="coerce").pct_change() * 100
returns = pd.DataFrame(frames)
result = portfolio_stress(returns, weights, {"USER_DEFINED_STRESS": shocks})
if result["status"] != "COMPLETED":
    st.warning(result["reason"])
    st.stop()
a, b, c = st.columns(3)
a.metric("Concentration HHI", f"{result['concentration_hhi']:.3f}")
b.metric("Effective positions", f"{result['effective_number_of_positions']:.2f}")
c.metric("Largest absolute weight", f"{result['largest_absolute_weight_pct']:.1f}%")
st.subheader("Component risk contribution")
st.dataframe(pd.DataFrame({"weight": result["normalized_weights"], "risk_contribution_pct": result["risk_contribution_pct"], "component_risk_pct_points": result["component_risk_pct_points"]}), width="stretch")
st.subheader("Hypothetical stress outcomes")
st.dataframe(result["stress_scenarios"], width="stretch", hide_index=True)
st.write(result["note"])
st.caption("Stress shocks are assumptions entered by the researcher, not forecasts. Historical covariance can be unstable and may understate tail dependence.")
