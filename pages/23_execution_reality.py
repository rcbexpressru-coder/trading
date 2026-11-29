import pandas as pd
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.execution import simulate_snapshot_execution
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Execution Reality", page_icon="⚙️", layout="wide")
st.title("VXNQR :: Execution Reality Simulator")
st.caption("Stage 23 • historical public quote snapshots • no order placement")

store = MarketStore(SETTINGS.db_path)
available = sorted(set(SETTINGS.symbols) | set(store.snapshots().get("symbol", pd.Series(dtype=str)).dropna().astype(str)))
if not available:
    st.info("No symbols available. Run the public-data collector to gather quote snapshots.")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
with c1:
    symbol = st.selectbox("Asset", available)
with c2:
    notional = st.number_input("Requested notional (USD)", min_value=10.0, max_value=1_000_000.0, value=1000.0, step=100.0)
with c3:
    latency = st.selectbox("Latency assumption (ms)", [0, 50, 100, 250, 500, 1000, 2000], index=3)
with c4:
    fee = st.number_input("Fee assumption (bps / side)", min_value=0.0, max_value=50.0, value=5.0, step=0.5)

snapshots = store.snapshot_history(symbol, limit=5000)
st.write(f"Stored quote snapshots: {len(snapshots):,}")
if len(snapshots) < 2:
    st.warning("At least two stored quote snapshots are needed. This simulator becomes more informative as the collector accumulates observations.")
    st.stop()

snapshots["captured_at"] = pd.to_datetime(snapshots["captured_at"], utc=True, errors="coerce")
events = pd.DataFrame({"event_time": snapshots["captured_at"].iloc[:-1].reset_index(drop=True),
                       "direction": [1 if i % 2 == 0 else -1 for i in range(len(snapshots) - 1)]})
result = simulate_snapshot_execution(snapshots, events, notional, latency, fee)

if result["status"] != "COMPLETED":
    st.warning("There are not enough aligned quote pairs for this latency setting.")
    st.stop()

st.subheader("Observed quote execution diagnostics")
st.dataframe(result["summary"], width="stretch", hide_index=True)
st.dataframe(result["details"].tail(200), width="stretch", hide_index=True)
st.download_button("Export execution diagnostics", result["details"].to_csv(index=False),
                   file_name=f"vxnqr_{symbol.lower()}_execution_diagnostics.csv", mime="text/csv")

st.subheader("Important limitations")
st.markdown("""
- This page replays stored public top-of-book snapshots. The alternating long/short directions are a diagnostic sampling device, **not strategy signals**.
- Only the displayed best bid/ask and its displayed quantity are considered. Deeper book levels, queue priority, cancellations, hidden liquidity, market impact beyond top level and partial-fill timing are not reconstructed.
- The first observed quote after the requested latency is used; observed delay can be much longer than the requested latency because snapshots are sampled periodically.
- Slippage is measured from the prior decision midpoint to the observed execution-side quote. The adverse-selection value is a midpoint-movement proxy, not a causal estimate.
- Fees are user assumptions. Funding, liquidation, exchange rejects, rate limits and actual matching-engine latency are not modeled.
- These are simulated diagnostics, not executable fills or proof of achievable performance.
""")
st.caption("VXNQR remains strictly read-only. No API trading credentials or order endpoints are used.")
