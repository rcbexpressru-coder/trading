"""Stage 13: walk-forward historical calibration of conditional breakout scenarios.

Each event uses only information available at its trigger candle. Future bars
are used solely to classify the realized path. Same-bar target/stop collisions
are marked ambiguous; no synthetic intrabar ordering is assumed.
"""
from __future__ import annotations

import math
import pandas as pd

from vxnqr.indicators import add_indicators


def _wilson(successes: int, trials: int, z: float = 1.96):
    if trials <= 0:
        return None, None
    p = successes / trials
    denom = 1 + z * z / trials
    center = (p + z * z / (2 * trials)) / denom
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * trials)) / trials) / denom
    return max(0.0, center - margin) * 100, min(1.0, center + margin) * 100


def evaluate_scenario_history(
    candles: pd.DataFrame,
    *,
    lookback: int = 24,
    horizon: int = 24,
    max_events: int = 100,
    min_resolved: int = 30,
) -> dict:
    """Evaluate target-before-invalidation outcomes from historical 1h breakouts."""
    empty = {
        "state": "INSUFFICIENT_DATA", "summary": pd.DataFrame(),
        "events": pd.DataFrame(), "event_count": 0,
    }
    if candles is None or candles.empty or not {"open", "high", "low", "close"}.issubset(candles.columns):
        return empty
    data = candles.copy()
    if "close_time" in data:
        times = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
        data = data.loc[times.notna() & (times <= pd.Timestamp.now(tz="UTC"))].copy()
    for col in ("open", "high", "low", "close"):
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=["open", "high", "low", "close"])
    if "open_time" in data:
        data = data.sort_values("open_time").drop_duplicates("open_time", keep="last")
    data = data.reset_index(drop=True)
    if len(data) < 220 + lookback + horizon:
        return empty
    data = add_indicators(data)
    events = []
    last_event = {"UPSIDE": -horizon, "DOWNSIDE": -horizon}
    start = 205 + lookback
    end = len(data) - horizon
    for i in range(start, end):
        atr = data.at[i, "atr_14"]
        close = data.at[i, "close"]
        if pd.isna(atr) or atr <= 0 or pd.isna(close):
            continue
        prior = data.iloc[i-lookback:i]
        resistance = float(prior["high"].max())
        support = float(prior["low"].min())
        candidates = []
        if close > resistance + 0.15 * atr and i - last_event["UPSIDE"] >= horizon:
            candidates.append(("UPSIDE", resistance + 0.15 * atr, resistance - 0.5 * atr,
                               resistance + 0.15 * atr + 1.5 * atr))
        if close < support - 0.15 * atr and i - last_event["DOWNSIDE"] >= horizon:
            candidates.append(("DOWNSIDE", support - 0.15 * atr, support + 0.5 * atr,
                               support - 0.15 * atr - 1.5 * atr))
        for direction, trigger, invalidation, target in candidates:
            last_event[direction] = i
            future = data.iloc[i+1:i+horizon+1]
            outcome = "EXPIRED"
            resolved_at = None
            for offset, bar in enumerate(future.itertuples(index=False), start=1):
                high, low = float(bar.high), float(bar.low)
                if direction == "UPSIDE":
                    target_hit, invalid_hit = high >= target, low <= invalidation
                else:
                    target_hit, invalid_hit = low <= target, high >= invalidation
                if target_hit and invalid_hit:
                    outcome, resolved_at = "AMBIGUOUS_SAME_BAR", offset
                    break
                if target_hit:
                    outcome, resolved_at = "TARGET_FIRST", offset
                    break
                if invalid_hit:
                    outcome, resolved_at = "INVALIDATION_FIRST", offset
                    break
            event_time = data.at[i, "close_time"] if "close_time" in data else i
            events.append({
                "event_time": event_time, "direction": direction, "trigger": trigger,
                "invalidation": invalidation, "target": target,
                "outcome": outcome, "bars_to_resolution": resolved_at,
            })
    if not events:
        return {"state": "NO_HISTORICAL_EVENTS", "summary": pd.DataFrame(),
                "events": pd.DataFrame(), "event_count": 0}
    event_frame = pd.DataFrame(events).tail(max_events).reset_index(drop=True)
    rows = []
    for direction in ("UPSIDE", "DOWNSIDE"):
        group = event_frame[event_frame["direction"] == direction]
        resolved = group[group["outcome"].isin(["TARGET_FIRST", "INVALIDATION_FIRST"])]
        wins = int((resolved["outcome"] == "TARGET_FIRST").sum())
        trials = len(resolved)
        low, high = _wilson(wins, trials)
        rows.append({
            "Scenario": direction, "Events": len(group), "Resolved": trials,
            "Target first": wins, "Invalidation first": trials - wins,
            "Ambiguous same bar": int((group["outcome"] == "AMBIGUOUS_SAME_BAR").sum()),
            "Expired": int((group["outcome"] == "EXPIRED").sum()),
            "Historical target-first %": round(wins / trials * 100, 1) if trials else None,
            "Wilson 95% lower %": round(low, 1) if low is not None else None,
            "Wilson 95% upper %": round(high, 1) if high is not None else None,
            "Sample quality": "MINIMUM_SAMPLE_MET" if trials >= min_resolved else "LOW_SAMPLE",
        })
    summary = pd.DataFrame(rows)
    return {
        "state": "READY" if len(event_frame) else "NO_HISTORICAL_EVENTS",
        "summary": summary, "events": event_frame,
        "event_count": len(event_frame),
        "method": f"Prior {lookback}-bar breakout; target 1.5 ATR beyond trigger; invalidation 0.5 ATR back inside; {horizon}-bar outcome window.",
    }
