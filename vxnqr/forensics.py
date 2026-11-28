"""Stage 19: event replay and market-move forensics.

Historical moves are detected from closed candles. Evidence is strictly limited
to observations timestamped before the move began; later data never explains
an earlier warning. Outputs are descriptive audits, not causal claims.
"""
from __future__ import annotations

import json
import math
import pandas as pd


def _closed(candles: pd.DataFrame) -> pd.DataFrame:
    required = {"close_time", "close"}
    if candles is None or candles.empty or not required.issubset(candles.columns):
        return pd.DataFrame()
    data = candles.copy()
    data["close_time"] = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
    data["close"] = pd.to_numeric(data["close"], errors="coerce")
    data = data.dropna(subset=["close_time", "close"])
    data = data.loc[(data["close_time"] <= pd.Timestamp.now(tz="UTC")) & (data["close"] > 0)]
    return data.sort_values("close_time").drop_duplicates("close_time", keep="last").reset_index(drop=True)


def detect_market_moves(candles: pd.DataFrame, horizon_bars: int = 4,
                        threshold_pct: float = 2.0, min_gap_bars: int | None = None,
                        max_events: int = 100) -> pd.DataFrame:
    """Find distinct threshold moves using only realized closed-candle returns."""
    data = _closed(candles)
    columns = ["event_id", "direction", "start_time", "end_time", "start_close",
               "end_close", "move_pct", "bars"]
    horizon = max(1, int(horizon_bars))
    if len(data) <= horizon:
        return pd.DataFrame(columns=columns)
    candidates = []
    for end in range(horizon, len(data)):
        start = end - horizon
        first, last = float(data.iloc[start]["close"]), float(data.iloc[end]["close"])
        move = (last / first - 1.0) * 100.0
        if abs(move) >= float(threshold_pct):
            candidates.append({"start_idx": start, "end_idx": end, "move_pct": move})
    if not candidates:
        return pd.DataFrame(columns=columns)

    # Collapse overlapping detections into one episode, retaining its strongest window.
    gap = max(1, int(min_gap_bars if min_gap_bars is not None else horizon))
    clusters, current = [], []
    for candidate in candidates:
        if current and candidate["end_idx"] - current[-1]["end_idx"] > gap:
            clusters.append(current)
            current = []
        current.append(candidate)
    if current:
        clusters.append(current)

    events = []
    for number, cluster in enumerate(clusters, start=1):
        chosen = max(cluster, key=lambda item: abs(item["move_pct"]))
        start_row, end_row = data.iloc[chosen["start_idx"]], data.iloc[chosen["end_idx"]]
        move = float(chosen["move_pct"])
        events.append({
            "event_id": f"MOVE-{number:04d}",
            "direction": "UP" if move > 0 else "DOWN",
            "start_time": start_row["close_time"],
            "end_time": end_row["close_time"],
            "start_close": float(start_row["close"]),
            "end_close": float(end_row["close"]),
            "move_pct": round(move, 4),
            "bars": int(chosen["end_idx"] - chosen["start_idx"]),
        })
    return pd.DataFrame(events, columns=columns).tail(max(1, int(max_events))).reset_index(drop=True)


def _event_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return [str(item) for item in parsed] if isinstance(parsed, list) else []
        except (TypeError, ValueError):
            return []
    return []


def replay_event(event: dict, memory: pd.DataFrame | None = None,
                 anomaly_events: pd.DataFrame | None = None,
                 lookback_hours: int = 24) -> dict:
    """Replay only evidence observed before start_time and classify warning lead."""
    start = pd.to_datetime(event.get("start_time"), utc=True, errors="coerce")
    if pd.isna(start):
        return {"status": "INVALID_EVENT", "timeline": pd.DataFrame(), "warning_status": "INSUFFICIENT_DATA"}
    lower = start - pd.Timedelta(hours=max(1, int(lookback_hours)))
    timeline = []

    if memory is not None and not memory.empty:
        frame = memory.copy()
        frame["source_close_time"] = pd.to_datetime(frame["source_close_time"], utc=True, errors="coerce")
        frame = frame.dropna(subset=["source_close_time"])
        frame = frame.loc[(frame["source_close_time"] >= lower) & (frame["source_close_time"] < start)]
        for _, row in frame.iterrows():
            flags = _event_list(row.get("events", row.get("events_json", [])))
            volume_ratio = pd.to_numeric(row.get("volume_ratio"), errors="coerce")
            atr_pct = pd.to_numeric(row.get("atr14_pct"), errors="coerce")
            if pd.notna(volume_ratio) and float(volume_ratio) >= 2.0:
                flags.append("RELATIVE_VOLUME_SPIKE")
            if pd.notna(atr_pct) and float(atr_pct) >= 3.0:
                flags.append("HIGH_ATR_PERCENTAGE")
            if flags:
                timeline.append({
                    "time": row["source_close_time"], "source": "MARKET_MEMORY",
                    "level": "OBSERVED_CONDITION", "evidence": ", ".join(dict.fromkeys(flags)),
                    "score": None,
                })

    if anomaly_events is not None and not anomaly_events.empty:
        frame = anomaly_events.copy()
        time_col = "source_time" if "source_time" in frame.columns else None
        if time_col:
            frame[time_col] = pd.to_datetime(frame[time_col], utc=True, errors="coerce")
            frame = frame.dropna(subset=[time_col])
            frame = frame.loc[(frame[time_col] >= lower) & (frame[time_col] < start)]
            for _, row in frame.iterrows():
                level = str(row.get("level", "UNKNOWN")).upper()
                if level in {"HIGH", "ELEVATED", "WATCH"}:
                    timeline.append({
                        "time": row[time_col], "source": "ANOMALY_MONITOR",
                        "level": level, "evidence": str(row.get("explanation") or level),
                        "score": row.get("score"),
                    })

    timeline_frame = pd.DataFrame(timeline, columns=["time", "source", "level", "evidence", "score"])
    if not timeline_frame.empty:
        timeline_frame = timeline_frame.sort_values(["time", "source"]).reset_index(drop=True)
        first_warning = timeline_frame["time"].min()
        lead_hours = (start - first_warning).total_seconds() / 3600.0
        warning_status = "EARLY_WARNING" if lead_hours >= 4 else "LAST_MINUTE_WARNING"
        lead_hours = round(lead_hours, 2)
    else:
        first_warning, lead_hours, warning_status = None, None, "NO_RECORDED_WARNING"
    return {
        "status": "READY", "event_id": event.get("event_id"),
        "start_time": start, "lookback_start": lower,
        "warning_status": warning_status, "warning_count": len(timeline_frame),
        "first_warning_time": first_warning, "lead_hours": lead_hours,
        "timeline": timeline_frame,
        "note": "Only persisted observations strictly earlier than the move start are eligible. Missing history is not proof that no warning existed.",
    }


def audit_market_moves(candles: pd.DataFrame, memory: pd.DataFrame | None = None,
                       anomaly_events: pd.DataFrame | None = None,
                       horizon_bars: int = 4, threshold_pct: float = 2.0,
                       lookback_hours: int = 24) -> dict:
    """Detect realized moves and audit their pre-move evidence windows."""
    events = detect_market_moves(candles, horizon_bars, threshold_pct)
    rows = []
    replays = {}
    for _, row in events.iterrows():
        event = row.to_dict()
        replay = replay_event(event, memory, anomaly_events, lookback_hours)
        replays[event["event_id"]] = replay
        rows.append({
            **event,
            "warning_status": replay["warning_status"],
            "warning_count": replay["warning_count"],
            "first_warning_time": replay["first_warning_time"],
            "lead_hours": replay["lead_hours"],
        })
    summary = pd.DataFrame(rows)
    if summary.empty:
        rates = {"events": 0, "early_warning_share_pct": None,
                 "last_minute_share_pct": None, "no_recorded_warning": 0}
    else:
        total = len(summary)
        rates = {
            "events": total,
            "early_warning_share_pct": round((summary["warning_status"] == "EARLY_WARNING").mean() * 100, 1),
            "last_minute_share_pct": round((summary["warning_status"] == "LAST_MINUTE_WARNING").mean() * 100, 1),
            "no_recorded_warning": int((summary["warning_status"] == "NO_RECORDED_WARNING").sum()),
        }
    return {"status": "READY" if len(events) else "NO_QUALIFYING_MOVES",
            "events": summary, "replays": replays, "summary": rates,
            "method": "Closed-candle realized move detection; strictly pre-event memory and anomaly observations; overlapping moves clustered."}
