import streamlit as st
from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.replay import audit_snapshot

st.set_page_config(page_title="VXNQR — Snapshot Replay", page_icon="🔬", layout="wide")
st.title("VXNQR :: Snapshot Integrity & Replay Lab")
st.caption("Stage 31 • deterministic digest verification and schema/time consistency audit")
store = MarketStore(SETTINGS.db_path)
symbols = sorted(set(SETTINGS.symbols))
selected = st.selectbox("Asset", symbols)
records = store.intelligence_snapshots(selected, timeframe="1h", limit=5000)
if records.empty:
    st.info("No snapshots available for audit.")
    st.stop()
results = []
for _, row in records.iterrows():
    results.append(audit_snapshot({
        "payload": row["payload"], "payload_sha256": row["payload_sha256"],
        "schema_version": row["schema_version"], "source_close_time": row["source_close_time"],
        "captured_at": row["captured_at"],
    }))
verified = sum(item["status"] == "VERIFIED" for item in results)
a, b, c = st.columns(3)
a.metric("Snapshots audited", len(results))
b.metric("Digest verified", verified)
c.metric("Integrity issues", len(results) - verified)
st.dataframe([{"source_close_time": str(row["source_close_time"]), "status": result["status"], "section_count": result["section_count"], "errors": "; ".join(result["errors"])} for (_, row), result in zip(records.iterrows(), results)], width="stretch", hide_index=True)
index = st.selectbox("Inspect audit", list(range(len(results))))
st.json(results[index])
st.caption("A verified digest proves that stored bytes match their digest; it does not prove the original market data was accurate, complete, or exchange-atomic. Replay is integrity/schema audit, not a full historical rerun of all intelligence models.")
