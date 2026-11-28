import pandas as pd
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.research_lab import evaluate_strategy_lab
from vxnqr.robustness import combinatorial_purged_validation
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Statistical Robustness", page_icon="📐", layout="wide")
st.title("VXNQR :: Statistical Robustness Engine")
st.caption("Stage 22 • combinatorial purged validation • PBO diagnostic • historical research only")

store = MarketStore(SETTINGS.db_path)
available = sorted(set(SETTINGS.symbols) | set(store.snapshots().get("symbol", pd.Series(dtype=str)).dropna().astype(str)))
if not available:
    st.info("No symbols available. Start the public-data collector first.")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
with c1:
    symbol = st.selectbox("Asset", available)
with c2:
    horizon = st.selectbox("Outcome horizon", [1, 4, 24], index=1)
with c3:
    groups = st.selectbox("Chronological groups", [6, 8, 10], index=1)
with c4:
    embargo = st.selectbox("Embargo bars", [0, 1, 2, 4], index=1)

cost = st.number_input("Flat round-trip cost sensitivity (bps)", min_value=0.0, max_value=200.0, value=10.0, step=1.0)
candles = store.candles(symbol, "1h", 5000)
funding = store.funding_history(symbol, 5000)
lab = evaluate_strategy_lab(candles, funding, horizons=(horizon,), step=1,
                            max_events=1200, round_trip_cost_bps=cost)
if lab["insufficient_history"]:
    st.warning(f"Need at least 220 closed hourly candles; found {lab['bars']}.")
    st.stop()

result = combinatorial_purged_validation(
    lab["details"], horizon_hours=horizon, n_groups=groups,
    embargo_bars=embargo,
)
if result["status"] != "COMPLETED":
    st.warning(result["reason"])
    st.write(f"Common event observations: {result['observations']} • strategies: {len(result['strategies'])}")
    st.stop()

a, b, c, d = st.columns(4)
a.metric("PBO diagnostic", f"{result['pbo_pct']:.1f}%")
b.metric("Median OOS rank", f"{result['median_oos_rank_pct']:.1f}%")
c.metric("Valid combinations", result["combinations_evaluated"])
d.metric("Common event observations", result["observations"])

st.subheader("Fold-by-fold selection audit")
st.dataframe(result["folds"], width="stretch", hide_index=True)
st.download_button("Export validation folds", result["folds"].to_csv(index=False),
                   file_name=f"vxnqr_{symbol.lower()}_pbo_folds.csv", mime="text/csv")

st.subheader("Method and limitations")
st.markdown("""
- Chronological event observations are split into combinatorial groups; the in-sample winner is ranked on held-out groups.
- Training labels whose forward-return intervals overlap test intervals are purged. A configurable embargo removes observations immediately after each held-out block.
- A missing strategy signal means flat exposure (zero event return). A present signal without a realized future outcome remains missing and is excluded from the common event matrix.
- PBO is a diagnostic of selection instability across these candidate rules and this sample. It is not a probability that a future trade or strategy will lose.
- Event returns are equally weighted, overlapping horizons can remain dependent, and the result is not a portfolio backtest. The flat cost assumption is not measured execution cost.
- Only five simple hypotheses are currently compared. PBO is not meaningful if the candidate set or research process is incomplete; repeated experimentation still creates selection bias.
""")
st.caption("No live orders, private account data, parameter optimization or profitability claims. Treat insufficient data as a valid outcome, not a reason to weaken safeguards.")
