import json
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.storage import MarketStore
from vxnqr.research_replay import run_research_replay

st.set_page_config(page_title="VXNQR — End-to-End Research Replay", page_icon="🧪", layout="wide")
st.title("VXNQR :: End-to-End Research Replay")
st.caption("Stage 37 • immutable evidence verification, temporal consistency and reproducible dataset identity")

store = MarketStore(SETTINGS.db_path)
symbols = sorted(set(SETTINGS.symbols))
selected = st.selectbox("Asset", ["All assets"] + symbols)
timeframe = st.selectbox("Evidence timeframe", ["1h", "4h"])
limit = st.slider("Maximum evidence records", min_value=10, max_value=5000, value=1000, step=10)
records_frame = store.intelligence_snapshots(
    None if selected == "All assets" else selected, timeframe=timeframe, limit=limit
)
if records_frame.empty:
    st.info("No Stage 30 evidence bundles are stored yet. Keep the collector running until new closed 1h/4h candles are captured.")
    st.stop()

records = []
for _, row in records_frame.iterrows():
    records.append({
        "symbol": row["symbol"],
        "timeframe": row["timeframe"],
        "source_close_time": row["source_close_time"].isoformat() if hasattr(row["source_close_time"], "isoformat") else str(row["source_close_time"]),
        "captured_at": row["captured_at"].isoformat() if hasattr(row["captured_at"], "isoformat") else str(row["captured_at"]),
        "schema_version": row["schema_version"],
        "payload": row["payload"],
        "payload_sha256": row["payload_sha256"],
    })
report = run_research_replay(records)
a, b, c, d = st.columns(4)
a.metric("Evidence records", report["records_audited"])
b.metric("Verified", report["verified_records"])
c.metric("Failed", report["failed_records"])
d.metric("Duplicate keys ignored", report["duplicate_records_ignored"])
st.write("Replay status:", report["status"])
st.code(report["replay_id"], language="text")
st.caption(f"Coverage window: {report['start_as_of'] or '—'} → {report['end_as_of'] or '—'}")
st.dataframe([
    {
        "symbol": item["symbol"],
        "timeframe": item["timeframe"],
        "source_close_time": item["source_close_time"],
        "status": item["status"],
        "sections": item["section_count"],
        "present": ", ".join(item["present_sections"]),
        "empty": ", ".join(item["empty_sections"]),
        "errors": "; ".join(item["errors"]),
    }
    for item in report["results"]
], width="stretch", hide_index=True)
with st.expander("Replay manifest and limitations"):
    st.json({"manifest": report["manifest"], "limitations": report["limitations"]})
st.download_button(
    "Download replay report (JSON)",
    data=json.dumps(report, indent=2, sort_keys=True, default=str),
    file_name=f"vxnqr_replay_{report['replay_id'][:12]}.json",
    mime="application/json",
)
st.caption("A verified digest confirms stored integrity, not truth or completeness of the original market feed. This is a read-only research audit, not a trading or execution engine.")
