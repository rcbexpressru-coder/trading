"""Stage 35: lower-timeframe audit of ambiguous OHLC outcome paths."""
from __future__ import annotations

import pandas as pd


def audit_event_paths(events: pd.DataFrame, detail_candles: pd.DataFrame, horizon_hours: int = 24) -> dict:
    """Re-evaluate event target/invalidation ordering using finer closed candles.

    Gaps in the detail series are treated as unknown path, not interpolated.
    This reduces OHLC ordering ambiguity but does not simulate order execution.
    """
    if events is None or events.empty:
        return {"status": "INSUFFICIENT_DATA", "reason": "No historical events supplied.", "details": pd.DataFrame()}
    required = {"open", "high", "low", "close"}
    if detail_candles is None or detail_candles.empty or not required.issubset(detail_candles.columns):
        return {"status": "INSUFFICIENT_DATA", "reason": "Lower-timeframe OHLC data is missing.", "details": pd.DataFrame()}
    if "open_time" not in detail_candles or "close_time" not in detail_candles:
        return {"status": "INSUFFICIENT_DATA", "reason": "Detail candles need open_time and close_time.", "details": pd.DataFrame()}
    detail = detail_candles.copy()
    detail["open_time"] = pd.to_datetime(detail["open_time"], utc=True, errors="coerce")
    detail["close_time"] = pd.to_datetime(detail["close_time"], utc=True, errors="coerce")
    for col in ("high", "low"):
        detail[col] = pd.to_numeric(detail[col], errors="coerce")
    detail = detail.dropna(subset=["open_time", "close_time", "high", "low"]).sort_values("open_time")
    detail = detail.drop_duplicates("open_time", keep="last").reset_index(drop=True)
    intervals = detail["open_time"].diff().dt.total_seconds().dropna()
    intervals = intervals[intervals > 0]
    if intervals.empty:
        return {"status": "INSUFFICIENT_DATA", "reason": "Cannot infer detail candle interval.", "details": pd.DataFrame()}
    interval_seconds = float(intervals.median())
    rows = []
    for event in events.to_dict(orient="records"):
        try:
            event_time = pd.to_datetime(event["event_time"], utc=True)
            direction = str(event["direction"]).upper()
            trigger, invalidation, target = (float(event[key]) for key in ("trigger", "invalidation", "target"))
        except (KeyError, TypeError, ValueError):
            rows.append({"event_time": str(event.get("event_time")), "detail_outcome": "INVALID_EVENT",
                         "coarse_outcome": event.get("outcome"), "coverage": "INVALID_EVENT"})
            continue
        end_time = event_time + pd.Timedelta(hours=int(horizon_hours))
        future = detail.loc[(detail["open_time"] >= event_time) & (detail["open_time"] < end_time)].copy()
        if future.empty:
            rows.append({"event_time": event_time.isoformat(), "detail_outcome": "INSUFFICIENT_DETAIL_COVERAGE",
                         "coarse_outcome": event.get("outcome"), "coverage": "NO_DETAIL_BARS"})
            continue
        outcome, resolution_time, coverage = None, None, "COMPLETE"
        previous_open = None
        first_open = future.iloc[0]["open_time"]
        if (first_open - event_time).total_seconds() > interval_seconds * 1.5:
            coverage = "GAP_AT_START"
        for bar in future.itertuples(index=False):
            if previous_open is not None and (bar.open_time - previous_open).total_seconds() > interval_seconds * 1.5:
                coverage = "INTERNAL_GAP"
                break
            previous_open = bar.open_time
            high, low = float(bar.high), float(bar.low)
            if direction == "UPSIDE":
                target_hit, invalid_hit = high >= target, low <= invalidation
            elif direction == "DOWNSIDE":
                target_hit, invalid_hit = low <= target, high >= invalidation
            else:
                coverage = "INVALID_DIRECTION"
                break
            if target_hit and invalid_hit:
                outcome, resolution_time = "AMBIGUOUS_SAME_DETAIL_BAR", bar.close_time
                break
            if target_hit:
                outcome, resolution_time = "TARGET_FIRST", bar.close_time
                break
            if invalid_hit:
                outcome, resolution_time = "INVALIDATION_FIRST", bar.close_time
                break
        if outcome is None and coverage == "COMPLETE":
            last_close = future.iloc[-1]["close_time"]
            if last_close < end_time - pd.Timedelta(seconds=interval_seconds * 1.5):
                coverage = "HORIZON_NOT_COVERED"
        if outcome is None:
            outcome = "EXPIRED" if coverage == "COMPLETE" else "INSUFFICIENT_DETAIL_COVERAGE"
        coarse = str(event.get("outcome", "UNKNOWN"))
        rows.append({
            "event_time": event_time.isoformat(), "direction": direction,
            "coarse_outcome": coarse, "detail_outcome": outcome,
            "resolution_time": resolution_time.isoformat() if resolution_time is not None else None,
            "coverage": coverage,
            "coarse_detail_disagreement": bool(
                outcome in {"TARGET_FIRST", "INVALIDATION_FIRST", "AMBIGUOUS_SAME_DETAIL_BAR", "EXPIRED"}
                and coarse != outcome
            ),
            "detail_bars_observed": len(future),
        })
    result = pd.DataFrame(rows)
    valid = result[result.get("coverage", pd.Series(dtype=str)) == "COMPLETE"] if not result.empty else result
    return {
        "status": "COMPLETED" if not result.empty else "INSUFFICIENT_DATA",
        "details": result,
        "events_audited": len(result),
        "complete_paths": len(valid),
        "incomplete_paths": len(result) - len(valid),
        "note": "Lower-timeframe OHLC reduces but does not eliminate intrabar ambiguity. Gaps remain unresolved; no fills, queue position, fees, funding or execution latency are simulated.",
    }
