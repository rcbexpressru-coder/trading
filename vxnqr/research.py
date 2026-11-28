"""Chronological, no-lookahead evaluation of historical confluence observations.

This is a research diagnostic, not a trading strategy or execution backtest.
"""
from __future__ import annotations

import pandas as pd

from vxnqr.confluence import analyze_confluence


DIRECTION = {"BULLISH_CONFLUENCE": 1, "BEARISH_CONFLUENCE": -1}


def _prepare(candles: pd.DataFrame) -> pd.DataFrame:
    if candles is None or candles.empty or not {"close_time", "close"}.issubset(candles.columns):
        return pd.DataFrame()
    data = candles.copy()
    data["close_time"] = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
    data["close"] = pd.to_numeric(data["close"], errors="coerce")
    data = data.dropna(subset=["close_time", "close"])
    data = data.loc[(data["close_time"] <= pd.Timestamp.now(tz="UTC")) & (data["close"] > 0)]
    return data.sort_values("close_time").drop_duplicates("close_time", keep="last").reset_index(drop=True)


def evaluate_confluence_history(
    symbol: str,
    candles_1h: pd.DataFrame,
    candles_4h: pd.DataFrame,
    horizons=(1, 4, 24),
    step: int = 4,
    max_events: int = 100,
    min_history: int = 205,
    round_trip_cost_bps: float = 10.0,
) -> dict:
    """Evaluate historical signals using only bars closed by each event timestamp.

    The event anchor is a closed 1h candle. The signal receives 1h and 4h
    prefixes whose close_time is <= that anchor. Future outcomes use the first
    1h close at or after event_time + horizon. Missing outcomes stay missing.
    """
    if not symbol or step < 1 or max_events < 1 or min_history < 205:
        raise ValueError("symbol, positive step/max_events and min_history >= 205 are required")
    if round_trip_cost_bps < 0:
        raise ValueError("round_trip_cost_bps cannot be negative")
    normalized_horizons = tuple(int(value) for value in horizons)
    if not normalized_horizons or any(value <= 0 for value in normalized_horizons):
        raise ValueError("horizons must contain positive whole hours")

    one = _prepare(candles_1h)
    four = _prepare(candles_4h)
    columns = [
        "symbol", "event_time", "state", "direction", "directional_balance",
        "agreement_pct", "coverage", "bullish_weight", "bearish_weight",
    ]
    for horizon in normalized_horizons:
        columns.extend([
            f"forward_{horizon}h_pct", f"directional_{horizon}h_pct",
            f"net_{horizon}h_pct",
        ])
    empty = pd.DataFrame(columns=columns)
    if len(one) < min_history or len(four) < min_history:
        return {"details": empty, "summary": pd.DataFrame(), "signals_evaluated": 0,
                "insufficient_history": True, "round_trip_cost_bps": float(round_trip_cost_bps)}

    candidates = list(range(min_history - 1, len(one), step))[-max_events:]
    rows = []
    for position in candidates:
        event = one.iloc[position]
        event_time = event["close_time"]
        one_prefix = one.loc[one["close_time"] <= event_time]
        four_prefix = four.loc[four["close_time"] <= event_time]
        if len(one_prefix) < min_history or len(four_prefix) < min_history:
            continue
        evidence = analyze_confluence({"1h": one_prefix, "4h": four_prefix})
        state = evidence["state"]
        direction = DIRECTION.get(state, 0)
        row = {
            "symbol": symbol, "event_time": event_time, "state": state,
            "direction": direction, "directional_balance": evidence["directional_balance"],
            "agreement_pct": evidence["agreement_pct"], "coverage": evidence["coverage"],
            "bullish_weight": evidence["bullish_weight"], "bearish_weight": evidence["bearish_weight"],
        }
        anchor = float(event["close"])
        for horizon in normalized_horizons:
            target = event_time + pd.Timedelta(hours=horizon)
            future_position = int(one["close_time"].searchsorted(target, side="left"))
            forward = None
            if future_position < len(one):
                future_price = float(one.iloc[future_position]["close"])
                if future_price > 0:
                    forward = (future_price / anchor - 1.0) * 100.0
            directional = direction * forward if forward is not None and direction else None
            net = directional - round_trip_cost_bps / 100.0 if directional is not None else None
            row[f"forward_{horizon}h_pct"] = forward
            row[f"directional_{horizon}h_pct"] = directional
            row[f"net_{horizon}h_pct"] = net
        rows.append(row)

    details = pd.DataFrame(rows, columns=columns)
    summaries = []
    if not details.empty:
        for state in ("BULLISH_CONFLUENCE", "BEARISH_CONFLUENCE", "MIXED", "NEUTRAL", "INSUFFICIENT_DATA"):
            group = details.loc[details["state"] == state]
            if group.empty:
                continue
            for horizon in normalized_horizons:
                gross = pd.to_numeric(group[f"directional_{horizon}h_pct"], errors="coerce").dropna()
                net = pd.to_numeric(group[f"net_{horizon}h_pct"], errors="coerce").dropna()
                summaries.append({
                    "Confluence state": state, "Horizon": f"{horizon}h",
                    "Signals": int(len(group)), "Directional outcomes": int(len(gross)),
                    "Missing outcomes": int(len(group) - len(gross)),
                    "Win rate %": round(float((gross > 0).mean() * 100), 1) if len(gross) else None,
                    "Mean directional return %": round(float(gross.mean()), 4) if len(gross) else None,
                    "Median directional return %": round(float(gross.median()), 4) if len(gross) else None,
                    "Mean net return %": round(float(net.mean()), 4) if len(net) else None,
                })
    return {
        "details": details, "summary": pd.DataFrame(summaries),
        "signals_evaluated": len(details), "insufficient_history": False,
        "round_trip_cost_bps": float(round_trip_cost_bps),
    }
