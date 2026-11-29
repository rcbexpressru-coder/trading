import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Intelligence Snapshots",page_icon="🧬",layout="wide")
st.title("VXNQR :: Intelligence Snapshot Vault")
st.caption("Stage 29 • immutable, versioned evidence records with SHA-256 integrity digests")
store=MarketStore(SETTINGS.db_path)
symbols=sorted(set(SETTINGS.symbols))
selected=st.selectbox("Asset",symbols)
records=store.intelligence_snapshots(selected,limit=5000)
if records.empty:
    st.info("No Stage 29 snapshots yet. They are recorded prospectively by the updated collector.")
    st.stop()
a,b=st.columns(2)
a.metric("Snapshots",len(records))
b.metric("Schema versions",records.schema_version.nunique())
st.dataframe(records[["symbol","timeframe","source_close_time","captured_at","schema_version","payload_sha256"]],width="stretch",hide_index=True)
idx=st.selectbox("Inspect snapshot",records.index.tolist())
record=records.loc[idx]
st.json(record["payload"])
st.code(record["payload_sha256"])
st.download_button("Export snapshot payload",record["payload_json"],file_name=f"{selected}_{record['source_close_time']}.json",mime="application/json")
st.caption("Snapshots are prospective and immutable. The first schema freezes all persisted evidence supplied by the collector, not every derived dashboard calculation or an atomic exchange state.")
