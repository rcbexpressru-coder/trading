import pandas as pd
import streamlit as st

from vxnqr.config import SETTINGS
from vxnqr.forensics import audit_market_moves
from vxnqr.storage import MarketStore

st.set_page_config(page_title="VXNQR — Event Forensics", page_icon="🔬", layout="wide")
st.title("VXNQR :: Market Event Replay & Forensics")
st.caption("Stage 19 • historical move reconstruction • pre-event evidence only • public data • read-only")

store = MarketStore(SETTINGS.db_path)
memory_all = store.intelligence_memory(timeframe="1h", limit=5000)
symbols = sorted(set(SETTINGS.symbols) | (set(memory_all["symbol"].dropna().astype(str)) if not memory_all.empty else set()))
if not symbols:
    st.info("No symbols available. Start the public market-data collector first.")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
with c1:
    symbol = st.selectbox("Asset", symbols)
with c2:
    horizon = st.selectbox("Move window", [2, 4, 6, 12], index=1, format_func=lambda x: f"{x} hours")
with c3:
    threshold = st.slider("Move threshold (%)", 1.0, 10.0, 2.0, 0.5)
with c4:
    lookback = st.selectbox("Pre-event evidence window", [6, 12, 24, 48, 72], index=2, format_func=lambda x: f"{x} hours")

candles = store.candles(symbol, "1h", 5000)
memory = memory_all[memory_all["symbol"] == symbol].copy() if not memory_all.empty else pd.DataFrame()
anomalies = store.anomaly_events(limit=5000)
if not anomalies.empty:
    anomalies = anomalies[anomalies["symbol"] == symbol].copy()

if len(candles) <= horizon:
    st.warning("Not enough stored hourly candles to reconstruct this move window.")
    st.stop()

result = audit_market_moves(candles, memory, anomalies, horizon, threshold, lookback)
events = result["events"]
if events.empty:
    st.info("No qualifying closed-candle moves found for the selected threshold and history window.")
    st.caption("The first memory observations only exist from the Stage 18 deployment onward. Earlier periods may have no stored pre-event evidence.")
    st.stop()

stats = result["summary"]
m1, m2, m3, m4 = st.columns(4)
m1.metric("Detected move episodes", stats["events"])
m2.metric("Early warnings", f"{stats['early_warning_share_pct'] or 0:.1f}%" if stats["early_warning_share_pct"] is not None else "—")
m3.metric("Last-minute warnings", f"{stats['last_minute_share_pct'] or 0:.1f}%" if stats["last_minute_share_pct"] is not None else "—")
m4.metric("No recorded warning", stats["no_recorded_warning"])

st.subheader("Historical move audit")
st.dataframe(events.sort_values("end_time", ascending=False), width="stretch", hide_index=True)
st.download_button("Export forensic audit CSV", events.to_csv(index=False), file_name=f"vxnqr_{symbol.lower()}_event_forensics.csv", mime="text/csv")

st.subheader("Replay a detected event")
event_ids = events["event_id"].tolist()
selected_id = st.selectbox("Move episode", event_ids, index=len(event_ids)-1, format_func=lambda value: (
    f"{value} · {events.loc[events['event_id'] == value, 'direction'].iloc[0]} "
    f"{events.loc[events['event_id'] == value, 'move_pct'].iloc[0]:+.2f}%"
))
replay = result["replays"][selected_id]
r1, r2, r3 = st.columns(3)
r1.metric("Forensic classification", replay["warning_status"].replace("_", " "))
r2.metric("Recorded warning observations", replay["warning_count"])
r3.metric("Earliest warning lead", f"{replay['lead_hours']:.1f} h" if replay["lead_hours"] is not None else "—")
if replay["timeline"].empty:
    st.info("No eligible warning observations were persisted before this move. This is not proof that no warning existed.")
else:
    st.dataframe(replay["timeline"], width="stretch", hide_index=True)

st.caption("A move is a realized historical price change, not a trade signal. Warning classifications describe only what was actually persisted before the move began. Memory collection starts at Stage 18 deployment; anomaly history is also bounded by when the collector was running. No causal inference, forecast probability, or trading instruction is produced.")
