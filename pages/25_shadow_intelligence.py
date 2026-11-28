import pandas as pd
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.shadow import evaluate_shadow_outcomes
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Shadow Intelligence", page_icon="🧭", layout="wide")
st.title("VXNQR :: Prospective Shadow Intelligence")
st.caption("Stage 25 • frozen real-time observations • delayed outcome review • no execution")

store = MarketStore(SETTINGS.db_path)
with store.connect() as connection:
    symbols = pd.read_sql_query("SELECT DISTINCT symbol FROM shadow_observations ORDER BY symbol", connection)["symbol"].tolist()
if not symbols:
    st.info("The shadow ledger is empty. Start the collector with the updated Stage 25 code. New observations are recorded prospectively; historical backfill is intentionally disabled.")
    st.stop()

selected = st.multiselect("Assets", symbols, default=symbols)
if not selected:
    st.warning("Select at least one asset.")
    st.stop()

frames = [store.shadow_observations(symbol, limit=5000) for symbol in selected]
observations = pd.concat([f for f in frames if not f.empty], ignore_index=True) if any(not f.empty for f in frames) else pd.DataFrame()
if observations.empty:
    st.info("No shadow observations for the selected assets.")
    st.stop()

observations = observations.sort_values("source_close_time", ascending=False)
a, b, c = st.columns(3)
a.metric("Frozen observations", f"{len(observations):,}")
b.metric("Assets observed", observations["symbol"].nunique())
c.metric("Context states", observations["context"].nunique())

st.subheader("Immutable observation ledger")
display = observations[["symbol", "timeframe", "source_close_time", "recorded_at", "close", "context", "schema_version"]]
st.dataframe(display, width="stretch", hide_index=True)
st.download_button("Export shadow ledger", observations.to_csv(index=False),
                   file_name="vxnqr_shadow_ledger.csv", mime="text/csv")

st.subheader("Delayed outcome review")
outcomes = []
for symbol in selected:
    candles = store.candles(symbol, "1h", 5000)
    subset = observations.loc[observations["symbol"] == symbol]
    reviewed = evaluate_shadow_outcomes(subset, candles, horizons=(1, 4, 24))
    if not reviewed.empty:
        reviewed.insert(0, "symbol", symbol)
        outcomes.append(reviewed)
if outcomes:
    outcome_frame = pd.concat(outcomes, ignore_index=True)
    st.dataframe(outcome_frame, width="stretch", hide_index=True)
    st.download_button("Export shadow outcome review", outcome_frame.to_csv(index=False),
                       file_name="vxnqr_shadow_outcomes.csv", mime="text/csv")
else:
    st.info("Forward outcomes will appear as new closed candles become available.")

st.markdown("""
**Research protocol**
- Each record is frozen once per symbol/timeframe/closed-candle timestamp. Later changes to code do not rewrite prior conclusions.
- The collector records only prospective observations after Stage 25 is deployed. There is no historical backfill.
- Forward returns are attached later from closed candles; missing future observations remain missing.
- Context labels are descriptive trend states, not probabilities, trade recommendations or claims of predictive skill.
- A schema version identifies the observation logic used at capture time. New logic should receive a new version rather than rewriting old records.
""")
st.caption("Public market data only. No private account endpoints, order placement, position sizing or execution.")
