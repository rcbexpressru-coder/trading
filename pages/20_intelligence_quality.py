import pandas as pd
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.quality import build_quality_report
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Intelligence Quality", page_icon="🛡️", layout="wide")
st.title("VXNQR :: Intelligence Quality Observatory")
st.caption("Stage 20 • freshness, coverage, continuity and evidence limitations • public data • read-only")

store = MarketStore(SETTINGS.db_path)
stored_symbols = set(store.snapshots().get("symbol", pd.Series(dtype=str)).dropna().astype(str))
with store.connect() as connection:
    stored_symbols.update(pd.read_sql_query("SELECT DISTINCT symbol FROM candles", connection)["symbol"].dropna().astype(str))
symbols = sorted(set(SETTINGS.symbols) | stored_symbols)
if not symbols:
    st.info("No configured or stored symbols are available yet.")
    st.stop()

selected = st.multiselect("Audit universe", symbols, default=symbols)
if not selected:
    st.warning("Select at least one symbol to audit.")
    st.stop()

report = build_quality_report(store, selected, SETTINGS.timeframes)
summary = report["summary"]
a, b, c, d, e = st.columns(5)
a.metric("Candle pair coverage", f"{summary['candle_pair_coverage_pct']:.1f}%")
b.metric("Fresh sources", summary["fresh_sources"])
c.metric("Stale sources", summary["stale_sources"])
d.metric("Empty sources", summary["empty_sources"])
e.metric("Observed candle gaps", summary["observed_gap_count"])

st.subheader("Source freshness ledger")
st.dataframe(report["sources"], width="stretch", hide_index=True)
st.subheader("Candle continuity audit")
if report["candle_gaps"].empty:
    st.info("No candle series were available to inspect for continuity.")
else:
    st.dataframe(report["candle_gaps"].sort_values("observed_gaps", ascending=False), width="stretch", hide_index=True)

st.subheader("How to interpret this audit")
st.markdown("""
- **Freshness** compares each source's latest stored observation with a conservative age limit. It is not an exchange uptime monitor.
- **Candle pair coverage** means a symbol/timeframe has at least one stored candle; it does not mean the requested history is complete.
- **Observed gaps** count timestamp intervals larger than 1.5 expected candle intervals. Exchange outages, listing history and intentional retention can affect this measure.
- **Funding, OI and snapshots** are global source summaries in this first observatory; they do not prove every symbol is equally complete.
- **Liquidation events** come from Binance's sampled force-order stream. A quiet market can produce no events; event recency alone cannot verify WebSocket health.
- No composite reliability score is presented: freshness, coverage and continuity are different dimensions and should not be hidden inside one arbitrary number.
""")
st.caption("The observatory reads the local SQLite database only. It does not modify market data, contact private account endpoints, place orders, or infer missing observations.")
