import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Evidence Bundles", page_icon="🧾", layout="wide")
st.title("VXNQR :: Evidence Bundle Observatory")
st.caption("Stage 30 • bounded, timestamped public-data evidence with per-section SHA-256 digests")
store = MarketStore(SETTINGS.db_path)
symbols = sorted(set(SETTINGS.symbols))
selected = st.selectbox("Asset", symbols)
records = store.intelligence_snapshots(selected, timeframe="1h", limit=5000)
if not records.empty:
    records = records.loc[records["schema_version"] == "stage30-evidence-v1"].reset_index(drop=True)
if records.empty:
    st.info("No Stage 30 evidence bundles yet. The collector begins this schema on the next distinct closed 1h candle; earlier Stage 29 snapshots remain immutable and are not overwritten.")
    st.stop()
latest = records.iloc[0]
payload = latest["payload"]
a, b, c = st.columns(3)
a.metric("Stage 30 bundles", len(records))
b.metric("Evidence sections", payload.get("coverage", {}).get("section_count", 0))
c.metric("Present sections", payload.get("coverage", {}).get("present_count", 0))
st.dataframe(records[["symbol", "source_close_time", "captured_at", "schema_version", "payload_sha256"]], width="stretch", hide_index=True)
st.subheader("Latest evidence coverage")
coverage = payload.get("coverage", {})
st.write("Present:", ", ".join(coverage.get("present_sections", [])) or "None")
st.write("Empty:", ", ".join(coverage.get("empty_sections", [])) or "None")
st.json(payload.get("provenance", {}))
st.subheader("Evidence sections")
for name, value in payload.get("sections", {}).items():
    with st.expander(f"{name} • {payload.get('section_sha256', {}).get(name, '')[:12]}"):
        st.json(value)
st.download_button("Export complete evidence bundle", latest["payload_json"], file_name=f"{selected}_evidence_{latest['source_close_time']}.json", mime="application/json")
st.caption("Bundles are sequential collector observations, not exchange-atomic snapshots. Their coverage describes availability, not quality or predictive power.")
