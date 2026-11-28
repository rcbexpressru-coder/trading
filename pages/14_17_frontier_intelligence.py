import pandas as pd
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.regime import classify_market_regime
from vxnqr.order_flow import analyze_order_book, summarize_liquidations
from vxnqr.market_intelligence import (analyze_liquidity, analyze_futures_positioning,\n    analyze_volume_activity, analyze_volatility, analyze_funding_activity)\nfrom vxnqr.advanced_intelligence import analyze_volatility_clustering\nfrom vxnqr.anomaly import assess_market_anomaly
from vxnqr.next_intelligence import (
    regime_transition_history, assess_market_fragility,
    relationship_graph, adaptive_evidence_audit,
)

st.set_page_config(page_title="VXNQR — Frontier Intelligence", page_icon="🧭", layout="wide")
st.title("VXNQR :: Frontier Intelligence")
st.caption("Stages 14–17 • public market data • read-only • descriptive research, not forecasts")

store = MarketStore(SETTINGS.db_path)
snapshots = store.snapshots()
universe = sorted(set(SETTINGS.symbols) | (set(snapshots["symbol"].astype(str)) if not snapshots.empty else set()))
if not universe:
    st.info("No symbols are configured or stored yet.")
    st.stop()
selected = st.multiselect("Research universe", universe, default=list(SETTINGS.symbols))
if not selected:
    st.info("Select at least one symbol.")
    st.stop()

candles = {symbol: store.candles(symbol, "1h", 1000) for symbol in selected}

st.subheader("Stage 14 — Regime Transition Observatory")
st.caption("Reconstructs market states from historical, closed-candle prefixes. Transition counts describe this sample only; they are not transition probabilities or predictions.")
transition_rows = []
for symbol, frame in candles.items():
    result = regime_transition_history(frame, step=6, max_states=80)
    transition_rows.append({"Symbol": symbol, "Current sampled state": result.get("current_state", result["state"]),
                            "Sampled states": result["observations"], "State persistence %": result.get("persistence")})
    if result["state"] == "READY":
        with st.expander(f"{symbol} — transition history", expanded=False):
            st.dataframe(result["transitions"], width="stretch", hide_index=True)
            st.dataframe(result["timeline"], width="stretch", hide_index=True)
if transition_rows:
    st.dataframe(pd.DataFrame(transition_rows), width="stretch", hide_index=True)

st.subheader("Stage 15 — Liquidity & Market Fragility")
st.caption("Combines available spread/depth baselines, volatility, anomaly, futures positioning and observed liquidation context. Missing domains reduce coverage; score is a heuristic attention index, not a forecast.")
fragility_rows = []
snapshot_map = snapshots.set_index("symbol").to_dict("index") if not snapshots.empty else {}
for symbol, frame in candles.items():
    snapshot = snapshot_map.get(symbol, {})
    liquidity = analyze_liquidity(snapshot, store.snapshot_history(symbol, limit=100))
    volatility = analyze_volatility_clustering(frame)
    positioning = analyze_futures_positioning(frame, store.open_interest_history(symbol, period="1h", limit=500),
                                               snapshot.get("funding_rate"), lookback=24)
    volume = analyze_volume_activity(frame, lookback=20)\n    volatility_context = analyze_volatility(frame, period=14, lookback=100)\n    funding = analyze_funding_activity(store.funding_history(symbol, limit=100), lookback=20, min_observations=8)\n    anomaly = assess_market_anomaly(volume, volatility_context, liquidity, positioning, funding)\n    liquidation = summarize_liquidations(store.liquidation_events(symbol, limit=2000), minutes=15)\n    fragility = assess_market_fragility(symbol, liquidity, volatility, anomaly, positioning, liquidation=liquidation)
    fragility_rows.append({"Symbol": symbol, "Fragility state": fragility["state"],
                           "Attention score": fragility["score"], "Coverage": f'{fragility["coverage"]}/{fragility["coverage_total"]}',
                           "Missing domains": ", ".join(fragility["missing"])})
    with st.expander(f"{symbol} — fragility evidence", expanded=False):
        for component in fragility["components"]:
            st.write(f'{component["domain"]}: +{component["points"]} · {component["evidence"]}')
        st.caption(fragility["note"])
if fragility_rows:
    st.dataframe(pd.DataFrame(fragility_rows), width="stretch", hide_index=True)

st.subheader("Stage 16 — Multi-Asset Intelligence Graph")
st.caption("Pairwise correlation edges from aligned closed 1h returns. Strong links identify historical co-movement, not causality or capital transmission.")
edges, nodes = relationship_graph(candles, lookback=72, min_observations=30)
if edges.empty:
    st.info("At least two symbols with 30 aligned hourly returns are required.")
else:
    st.dataframe(edges, width="stretch", hide_index=True)
    st.markdown("**Relationship concentration**")
    st.dataframe(nodes, width="stretch", hide_index=True)

st.subheader("Stage 17 — Adaptive Evidence Research")
st.caption("Audits a fixed EMA20/EMA50 trend observation by historical regime. Signals and regimes use only data available at each event; subsequent bars label outcomes. No fitted weights or future probabilities.")
audit_symbol = st.selectbox("Evidence-audit symbol", selected, key="frontier_audit_symbol")
audit = adaptive_evidence_audit(candles[audit_symbol], step=4, horizon=4, max_events=250, min_events=30)
if audit["state"] == "INSUFFICIENT_DATA":
    st.info("At least 240 closed hourly candles are required for this research baseline.")
elif audit["summary"].empty:
    st.info("No directional EMA observations are available in this sample.")
else:
    st.metric("Historical observations", audit["observations"])
    st.dataframe(audit["summary"], width="stretch", hide_index=True)
    with st.expander("Event-level audit ledger", expanded=False):
        st.dataframe(audit["events"], width="stretch", hide_index=True)
        st.download_button("Export evidence audit CSV", audit["events"].to_csv(index=False),
                           file_name=f"{audit_symbol}_adaptive_evidence_audit.csv", mime="text/csv")
st.warning("All stages are research diagnostics. Small samples, overlapping events, regime changes, fees, slippage, funding and execution effects can materially alter real outcomes.")
