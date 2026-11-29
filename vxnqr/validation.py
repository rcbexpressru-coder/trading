"""Out-of-sample descriptive review of persisted anomaly events."""
from __future__ import annotations

import pandas as pd


def evaluate_anomaly_history(events, candle_map, horizons=(1, 4, 24)):
    """Measure price changes strictly after each persisted event timestamp.

    The anchor is the last 1h candle whose close_time is <= source_time.
    Only fully closed candles are eligible. Each horizon uses the first candle
    closing at or after anchor_close_time + N hours.
    Events without both an anchor and a future candle are left unavailable.
    """
    columns = [
        "symbol", "source_time", "level", "score", "coverage",
        "components_text", "observed_duration_minutes",
    ] + [f"forward_{int(h)}h_pct" for h in horizons]
    if events is None or events.empty:
        empty = pd.DataFrame(columns=columns)
        return {"details": empty, "summary": pd.DataFrame(), "components": pd.DataFrame()}

    rows = []
    component_counts = {}
    for _, event in events.iterrows():
        symbol = str(event.get("symbol", ""))
        source_time = pd.to_datetime(event.get("source_time"), utc=True, errors="coerce")
        frame = candle_map.get(symbol)
        if pd.isna(source_time) or frame is None or frame.empty or "close_time" not in frame:
            continue
        candles = frame.copy()
        candles["close_time"] = pd.to_datetime(candles["close_time"], utc=True, errors="coerce")
        candles["close"] = pd.to_numeric(candles["close"], errors="coerce")
        candles = candles.dropna(subset=["close_time", "close"])
        candles = candles.loc[
            (candles["close_time"] <= pd.Timestamp.now(tz="UTC")) & (candles["close"] > 0)
        ].sort_values("close_time").drop_duplicates("close_time", keep="last").reset_index(drop=True)
        if candles.empty:
            continue

        # Older persisted alerts may have been timestamped with the exchange's
        # still-forming candle close_time. Re-anchor those records to the last
        # candle that had actually closed when the alert was first observed.
        first_seen = pd.to_datetime(event.get("first_seen_at"), utc=True, errors="coerce")
        if pd.notna(first_seen) and source_time > first_seen:
            eligible_at_observation = candles.loc[candles["close_time"] <= first_seen]
            if eligible_at_observation.empty:
                continue
            source_time = eligible_at_observation.iloc[-1]["close_time"]

        close_times = candles["close_time"]
        anchor_pos = int(close_times.searchsorted(source_time, side="right")) - 1
        if anchor_pos < 0:
            continue
        anchor_candle = candles.iloc[anchor_pos]
        anchor_time = anchor_candle["close_time"]
        anchor_price = float(anchor_candle["close"])
        if anchor_price <= 0:
            continue

        components = event.get("components", [])
        if not isinstance(components, list):
            components = []
        names = [str(item.get("name", "unknown")) for item in components if isinstance(item, dict)]
        for name in set(names):
            component_counts[name] = component_counts.get(name, 0) + 1

        first_seen = pd.to_datetime(event.get("first_seen_at"), utc=True, errors="coerce")
        last_seen = pd.to_datetime(event.get("last_seen_at"), utc=True, errors="coerce")
        duration = None
        if pd.notna(first_seen) and pd.notna(last_seen):
            duration = max(0.0, (last_seen - first_seen).total_seconds() / 60.0)

        row = {
            "symbol": symbol,
            "source_time": source_time,
            "level": str(event.get("level", "UNKNOWN")),
            "score": int(event.get("score", 0)),
            "coverage": int(event.get("coverage", 0)),
            "components_text": ", ".join(sorted(set(names))) if names else "No component evidence",
            "observed_duration_minutes": duration,
        }
        for horizon in horizons:
            horizon = int(horizon)
            target = anchor_time + pd.Timedelta(hours=horizon)
            future_pos = int(close_times.searchsorted(target, side="left"))
            value = None
            if future_pos < len(candles):
                future_price = float(candles.iloc[future_pos]["close"])
                if future_price > 0:
                    value = (future_price / anchor_price - 1.0) * 100.0
            row[f"forward_{horizon}h_pct"] = value
        rows.append(row)

    details = pd.DataFrame(rows, columns=columns)
    summary_rows = []
    if not details.empty:
        for (level, horizon), group in (
            (key, group) for key, group in
            details.melt(
                id_vars=["level"],
                value_vars=[f"forward_{int(h)}h_pct" for h in horizons],
                var_name="horizon", value_name="forward_return_pct",
            ).dropna(subset=["forward_return_pct"]).groupby(["level", "horizon"])
        ):
            values = pd.to_numeric(group["forward_return_pct"], errors="coerce").dropna()
            if values.empty:
                continue
            summary_rows.append({
                "Level": level,
                "Horizon": horizon.replace("forward_", "").replace("_pct", ""),
                "Events": int(len(values)),
                "Median return %": round(float(values.median()), 3),
                "Mean absolute move %": round(float(values.abs().mean()), 3),
                "Positive %": round(float((values > 0).mean() * 100), 1),
                "Negative %": round(float((values < 0).mean() * 100), 1),
            })
    summary = pd.DataFrame(summary_rows)
    components = pd.DataFrame(
        [{"Evidence component": name, "Events containing component": count}
         for name, count in sorted(component_counts.items(), key=lambda item: (-item[1], item[0]))]
    )
    return {"details": details, "summary": summary, "components": components}
