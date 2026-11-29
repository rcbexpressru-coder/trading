"""Historical quote-snapshot execution reality diagnostics.

Uses only observed public top-of-book snapshots. It does not send orders,
reconstruct full depth, or claim that a simulated fill was executable.
"""
from __future__ import annotations

import pandas as pd


def simulate_snapshot_execution(
    snapshots: pd.DataFrame,
    events: pd.DataFrame,
    notional_usd: float = 1000.0,
    latency_ms: int = 250,
    fee_bps_per_side: float = 5.0,
):
    """Estimate one-way taker execution against the first observed quote after latency.

    Each event needs event_time and direction (+1 buy/long, -1 sell/short).
    Baseline is the last quote at/before the event; execution quote is the first
    quote at/after event_time + latency. Only displayed best-level quantity is
    considered executable; residual quantity is explicitly unfilled.
    """
    if notional_usd <= 0 or latency_ms < 0 or fee_bps_per_side < 0:
        raise ValueError("notional_usd must be positive; latency and fee assumptions non-negative")
    columns = [
        "event_time", "direction", "baseline_quote_time", "execution_quote_time",
        "observed_latency_ms", "decision_mid", "execution_mid", "execution_price",
        "spread_bps", "slippage_bps", "adverse_selection_bps", "fee_bps",
        "requested_qty", "top_level_capacity_qty", "filled_qty", "unfilled_qty",
        "fill_ratio_pct", "filled_notional_usd", "status",
    ]
    if snapshots is None or snapshots.empty or events is None or events.empty:
        return {"details": pd.DataFrame(columns=columns), "summary": pd.DataFrame(),
                "status": "INSUFFICIENT_DATA"}

    quotes = snapshots.copy()
    required_quotes = {"captured_at", "best_bid", "best_ask", "bid_qty", "ask_qty"}
    required_events = {"event_time", "direction"}
    if not required_quotes.issubset(quotes.columns) or not required_events.issubset(events.columns):
        raise ValueError("snapshot/event inputs are missing required columns")
    quotes["captured_at"] = pd.to_datetime(quotes["captured_at"], utc=True, errors="coerce")
    for col in ("best_bid", "best_ask", "bid_qty", "ask_qty"):
        quotes[col] = pd.to_numeric(quotes[col], errors="coerce")
    quotes = quotes.dropna(subset=["captured_at", "best_bid", "best_ask", "bid_qty", "ask_qty"])
    quotes = quotes.loc[
        (quotes["best_bid"] > 0) & (quotes["best_ask"] >= quotes["best_bid"]) &
        (quotes["bid_qty"] >= 0) & (quotes["ask_qty"] >= 0)
    ].sort_values("captured_at").drop_duplicates("captured_at", keep="last").reset_index(drop=True)
    if quotes.empty:
        return {"details": pd.DataFrame(columns=columns), "summary": pd.DataFrame(),
                "status": "INSUFFICIENT_DATA"}

    rows = []
    for _, event in events.iterrows():
        event_time = pd.to_datetime(event["event_time"], utc=True, errors="coerce")
        direction = int(event["direction"])
        if pd.isna(event_time) or direction not in (-1, 1):
            continue
        before = quotes.loc[quotes["captured_at"] <= event_time]
        after = quotes.loc[quotes["captured_at"] >= event_time + pd.Timedelta(milliseconds=latency_ms)]
        if before.empty or after.empty:
            continue
        baseline = before.iloc[-1]
        execution = after.iloc[0]
        decision_mid = (float(baseline["best_bid"]) + float(baseline["best_ask"])) / 2
        execution_mid = (float(execution["best_bid"]) + float(execution["best_ask"])) / 2
        if decision_mid <= 0 or execution_mid <= 0:
            continue
        spread_bps = (float(execution["best_ask"]) - float(execution["best_bid"])) / execution_mid * 10000
        execution_price = float(execution["best_ask"] if direction > 0 else execution["best_bid"])
        capacity = float(execution["ask_qty"] if direction > 0 else execution["bid_qty"])
        requested_qty = notional_usd / decision_mid
        filled_qty = min(requested_qty, capacity)
        unfilled_qty = max(0.0, requested_qty - filled_qty)
        slippage = direction * (execution_price - decision_mid) / decision_mid * 10000
        adverse = direction * (execution_mid - decision_mid) / decision_mid * 10000
        fee = float(fee_bps_per_side)
        observed_latency = (execution["captured_at"] - event_time).total_seconds() * 1000
        rows.append({
            "event_time": event_time, "direction": direction,
            "baseline_quote_time": baseline["captured_at"],
            "execution_quote_time": execution["captured_at"],
            "observed_latency_ms": round(observed_latency, 1),
            "decision_mid": decision_mid, "execution_mid": execution_mid,
            "execution_price": execution_price, "spread_bps": spread_bps,
            "slippage_bps": slippage, "adverse_selection_bps": adverse,
            "fee_bps": fee, "requested_qty": requested_qty,
            "top_level_capacity_qty": capacity, "filled_qty": filled_qty,
            "unfilled_qty": unfilled_qty,
            "fill_ratio_pct": filled_qty / requested_qty * 100 if requested_qty else 0,
            "filled_notional_usd": filled_qty * execution_price,
            "status": "FULL_TOP_LEVEL" if unfilled_qty <= 1e-12 else
                      ("PARTIAL_TOP_LEVEL" if filled_qty > 0 else "NO_TOP_LEVEL_LIQUIDITY"),
        })
    details = pd.DataFrame(rows, columns=columns)
    if details.empty:
        return {"details": details, "summary": pd.DataFrame(), "status": "INSUFFICIENT_DATA"}
    summary = pd.DataFrame([{
        "Events with quote pairs": len(details),
        "Full top-level fills %": round(float((details["status"] == "FULL_TOP_LEVEL").mean() * 100), 2),
        "Mean fill ratio %": round(float(details["fill_ratio_pct"].mean()), 2),
        "Mean spread bps": round(float(details["spread_bps"].mean()), 3),
        "Median directional slippage bps": round(float(details["slippage_bps"].median()), 3),
        "Mean adverse-selection proxy bps": round(float(details["adverse_selection_bps"].mean()), 3),
        "Fee assumption bps per side": float(fee_bps_per_side),
        "Mean observed quote delay ms": round(float(details["observed_latency_ms"].mean()), 1),
    }])
    return {"details": details, "summary": summary, "status": "COMPLETED"}
