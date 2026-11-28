"""Comparable, chronological research of simple market hypotheses.

Signals are computed from closed 1h bars. This is not a portfolio backtest,
execution simulator, forecast, or trading instruction.
"""
from __future__ import annotations

import pandas as pd

from vxnqr.indicators import add_indicators


def _prepare_candles(frame):
    required = {"close_time", "open", "high", "low", "close"}
    if frame is None or frame.empty or not required.issubset(frame.columns):
        return pd.DataFrame()
    data = frame.copy()
    data["close_time"] = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
    for column in ("open", "high", "low", "close", "volume"):
        if column in data:
            data[column] = pd.to_numeric(data[column], errors="coerce")
    data = data.dropna(subset=["close_time", "open", "high", "low", "close"])
    data = data.loc[(data["close_time"] <= pd.Timestamp.now(tz="UTC")) & (data["close"] > 0)]
    return data.sort_values("close_time").drop_duplicates("close_time", keep="last").reset_index(drop=True)


def _funding_context(funding, event_times):
    if funding is None or funding.empty or not {"funding_time", "funding_rate"}.issubset(funding.columns):
        return pd.Series(float("nan"), index=event_times.index)
    data = funding[["funding_time", "funding_rate"]].copy()
    data["funding_time"] = pd.to_datetime(data["funding_time"], utc=True, errors="coerce")
    data["funding_rate"] = pd.to_numeric(data["funding_rate"], errors="coerce")
    data = data.dropna().sort_values("funding_time").drop_duplicates("funding_time", keep="last")
    if data.empty:
        return pd.Series(float("nan"), index=event_times.index)
    left = pd.DataFrame({"event_time": pd.to_datetime(event_times, utc=True), "_index": event_times.index})
    aligned = pd.merge_asof(left.sort_values("event_time"), data, left_on="event_time",
                            right_on="funding_time", direction="backward")
    return aligned.set_index("_index")["funding_rate"].reindex(event_times.index)


def evaluate_strategy_lab(
    candles_1h,
    funding=None,
    horizons=(1, 4, 24),
    step=4,
    max_events=500,
    min_history=220,
    round_trip_cost_bps=10.0,
):
    """Compare five transparent rules on the same closed-candle event clock.

    Each event is evaluated at the candle close; future returns use the first
    close at/after each horizon. Costs are a flat user-supplied round-trip
    sensitivity deduction, not a fill/slippage model.
    """
    if step < 1 or max_events < 1 or min_history < 205 or round_trip_cost_bps < 0:
        raise ValueError("step/max_events must be positive, min_history >= 205 and costs non-negative")
    hs = tuple(int(h) for h in horizons)
    if not hs or any(h <= 0 for h in hs):
        raise ValueError("horizons must contain positive whole hours")
    data = _prepare_candles(candles_1h)
    columns = ["strategy", "event_time", "direction", "signal_reason", "funding_rate"]
    for horizon in hs:
        columns.extend([f"forward_{horizon}h_pct", f"directional_{horizon}h_pct", f"net_{horizon}h_pct"])
    empty = pd.DataFrame(columns=columns)
    if len(data) < min_history:
        return {"details": empty, "summary": pd.DataFrame(), "insufficient_history": True,
                "bars": len(data), "signals": 0, "round_trip_cost_bps": float(round_trip_cost_bps)}

    enriched = add_indicators(data)
    close = enriched["close"]
    prior_high = enriched["high"].rolling(20, min_periods=20).max().shift(1)
    prior_low = enriched["low"].rolling(20, min_periods=20).min().shift(1)
    funding_rate = _funding_context(funding, enriched["close_time"])
    funding_high = funding_rate.shift(1).rolling(90, min_periods=30).quantile(0.90)
    funding_low = funding_rate.shift(1).rolling(90, min_periods=30).quantile(0.10)

    rules = {
        "EMA_TREND": (
            (close > enriched["ema_20"]) & (enriched["ema_20"] > enriched["ema_50"]) &
            (enriched["ema_50"] > enriched["ema_200"]),
            (close < enriched["ema_20"]) & (enriched["ema_20"] < enriched["ema_50"]) &
            (enriched["ema_50"] < enriched["ema_200"]),
            "Close and EMA20/50/200 ordered in one direction",
        ),
        "RSI_MEAN_REVERSION": (
            enriched["rsi_14"] <= 30, enriched["rsi_14"] >= 70,
            "RSI14 at or beyond 30/70 extreme",
        ),
        "DONCHIAN_BREAKOUT": (
            close > prior_high, close < prior_low,
            "Close breaks prior 20-bar high/low; current bar excluded",
        ),
        "MACD_MOMENTUM": (
            (enriched["macd"] > enriched["macd_signal"]) & (enriched["macd_hist"] > 0),
            (enriched["macd"] < enriched["macd_signal"]) & (enriched["macd_hist"] < 0),
            "MACD line and histogram agree",
        ),
        "FUNDING_EXTREME_CONTRARIAN": (
            funding_rate <= funding_low, funding_rate >= funding_high,
            "Funding in trailing prior-only 10th/90th percentile tail",
        ),
    }

    candidates = list(range(min_history - 1, len(enriched), step))[-max_events:]
    rows = []
    close_times = enriched["close_time"]
    for position in candidates:
        event = enriched.iloc[position]
        event_time = event["close_time"]
        anchor = float(event["close"])
        if anchor <= 0:
            continue
        for name, (long_condition, short_condition, reason) in rules.items():
            long_signal = bool(long_condition.iloc[position]) if pd.notna(long_condition.iloc[position]) else False
            short_signal = bool(short_condition.iloc[position]) if pd.notna(short_condition.iloc[position]) else False
            if long_signal == short_signal:
                continue
            direction = 1 if long_signal else -1
            row = {
                "strategy": name, "event_time": event_time, "direction": direction,
                "signal_reason": reason,
                "funding_rate": float(funding_rate.iloc[position]) if pd.notna(funding_rate.iloc[position]) else None,
            }
            for horizon in hs:
                target = event_time + pd.Timedelta(hours=horizon)
                future_pos = int(close_times.searchsorted(target, side="left"))
                forward = None
                if future_pos < len(enriched):
                    future_price = float(enriched.iloc[future_pos]["close"])
                    if future_price > 0:
                        forward = (future_price / anchor - 1.0) * 100.0
                directional = direction * forward if forward is not None else None
                row[f"forward_{horizon}h_pct"] = forward
                row[f"directional_{horizon}h_pct"] = directional
                row[f"net_{horizon}h_pct"] = (
                    directional - round_trip_cost_bps / 100.0 if directional is not None else None
                )
            rows.append(row)

    details = pd.DataFrame(rows, columns=columns)
    summaries = []
    if not details.empty:
        for (strategy, horizon), group in (
            (key, group) for key, group in
            details.melt(
                id_vars=["strategy"],
                value_vars=[f"directional_{h}h_pct" for h in hs],
                var_name="horizon", value_name="directional_return_pct",
            ).groupby(["strategy", "horizon"], sort=True)
        ):
            values = pd.to_numeric(group["directional_return_pct"], errors="coerce").dropna()
            net_column = "net_" + horizon.replace("directional_", "")
            net_values = pd.to_numeric(
                details.loc[details["strategy"] == strategy, net_column], errors="coerce"
            ).dropna()
            summaries.append({
                "Strategy": strategy, "Horizon": horizon.replace("directional_", "").replace("_pct", ""),
                "Signals": int(len(group)), "Available outcomes": int(len(values)),
                "Missing outcomes": int(len(group) - len(values)),
                "Positive outcomes %": round(float((values > 0).mean() * 100), 1) if len(values) else None,
                "Mean directional return %": round(float(values.mean()), 4) if len(values) else None,
                "Median directional return %": round(float(values.median()), 4) if len(values) else None,
                "Mean net return %": round(float(net_values.mean()), 4) if len(net_values) else None,
            })
    return {"details": details, "summary": pd.DataFrame(summaries), "insufficient_history": False,
            "bars": len(data), "signals": len(details), "round_trip_cost_bps": float(round_trip_cost_bps)}
