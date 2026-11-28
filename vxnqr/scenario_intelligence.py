"""Stage 12: conditional market scenarios with explicit triggers and invalidations.

This module does not forecast prices or assign probabilities. It maps observable
conditions into transparent scenario paths and states what would invalidate them.
"""
from __future__ import annotations

import math
import pandas as pd

from vxnqr.indicators import add_indicators
from vxnqr.market_structure import add_market_structure


def _closed(candles: pd.DataFrame) -> pd.DataFrame:
    if candles is None or candles.empty:
        return pd.DataFrame()
    data = candles.copy()
    if "close_time" in data:
        times = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
        data = data.loc[times.notna() & (times <= pd.Timestamp.now(tz="UTC"))].copy()
    for col in ("open", "high", "low", "close"):
        if col not in data:
            return pd.DataFrame()
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=["open", "high", "low", "close"])
    if "open_time" in data:
        data = data.sort_values("open_time").drop_duplicates("open_time", keep="last")
    return data.reset_index(drop=True)


def _num(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def build_conditional_scenarios(
    candles: pd.DataFrame,
    *,
    symbol: str = "UNKNOWN",
    regime: dict | None = None,
    confluence: dict | None = None,
    anomaly: dict | None = None,
    flow: dict | None = None,
    order_book: dict | None = None,
    lookback: int = 24,
) -> dict:
    """Build bullish, bearish, range and volatility scenarios from closed bars."""
    empty = {
        "state": "INSUFFICIENT_DATA", "symbol": symbol, "current_price": None,
        "atr": None, "scenarios": [], "evidence": ["At least 220 valid closed candles are required."],
        "context_alignment": "UNRESOLVED", "risk_context": "UNKNOWN",
    }
    data = _closed(candles)
    if len(data) < 220 or lookback < 10:
        return empty
    enriched = add_market_structure(add_indicators(data))
    row = enriched.iloc[-1]
    close = _num(row.get("close"))
    atr = _num(row.get("atr_14"))
    ema20, ema50, ema200 = (_num(row.get(f"ema_{p}")) for p in (20, 50, 200))
    rsi = _num(row.get("rsi_14"))
    if not close or not atr or atr <= 0:
        return empty

    prior = enriched.iloc[-(lookback + 1):-1]
    if len(prior) < lookback:
        return empty
    resistance = _num(prior["high"].max())
    support = _num(prior["low"].min())
    midpoint = (resistance + support) / 2 if resistance and support else None
    upper_trigger = resistance + 0.15 * atr
    lower_trigger = support - 0.15 * atr
    atr_series = pd.to_numeric(enriched["atr_14"], errors="coerce").dropna().tail(100)
    atr_percentile = float((atr_series <= atr).mean() * 100) if len(atr_series) >= 30 else None

    regime = regime or {}
    confluence = confluence or {}
    anomaly = anomaly or {}
    flow = flow or {}
    order_book = order_book or {}
    balance = _num(confluence.get("directional_balance"))
    regime_state = str(regime.get("state", "UNKNOWN"))
    regime_trend = str(regime.get("trend_state", "UNKNOWN"))
    if balance is not None and balance >= 25 and regime_trend == "TRENDING_UP":
        alignment = "BULLISH_CONTEXT_ALIGNED"
    elif balance is not None and balance <= -25 and regime_trend == "TRENDING_DOWN":
        alignment = "BEARISH_CONTEXT_ALIGNED"
    elif balance is not None and abs(balance) >= 25:
        alignment = "DIRECTIONAL_CONTEXT_CONFLICT"
    else:
        alignment = "MIXED_OR_UNRESOLVED"
    anomaly_level = str(anomaly.get("level", "UNKNOWN"))
    risk = "ELEVATED" if anomaly_level in {"ELEVATED", "HIGH"} or regime_state in {"STRESSED", "HIGH_VOLATILITY"} else (
        "WATCH" if anomaly_level == "WATCH" else "NOT_FLAGGED"
    )

    scenarios = []
    bullish_status = "TRIGGERED" if close > upper_trigger else "WAITING_FOR_TRIGGER"
    if close < resistance - 0.5 * atr:
        bullish_status = "INVALIDATED_FOR_NOW"
    scenarios.append({
        "scenario": "UPSIDE_RANGE_EXPANSION", "direction": "UPSIDE",
        "status": bullish_status, "trigger": upper_trigger,
        "invalidation": resistance - 0.5 * atr,
        "objective_1": upper_trigger + 1.5 * atr,
        "objective_2": upper_trigger + 2.5 * atr,
        "condition": f"1h close above prior {lookback}-bar high plus 0.15 ATR",
        "evidence": f"Prior resistance {resistance:.8g}; EMA stack {'bullish' if ema20 and ema50 and ema200 and close > ema20 > ema50 > ema200 else 'not fully bullish'}; RSI {rsi:.1f}" if rsi is not None else f"Prior resistance {resistance:.8g}; EMA stack evaluated",
    })
    bearish_status = "TRIGGERED" if close < lower_trigger else "WAITING_FOR_TRIGGER"
    if close > support + 0.5 * atr:
        bearish_status = "INVALIDATED_FOR_NOW"
    scenarios.append({
        "scenario": "DOWNSIDE_RANGE_EXPANSION", "direction": "DOWNSIDE",
        "status": bearish_status, "trigger": lower_trigger,
        "invalidation": support + 0.5 * atr,
        "objective_1": lower_trigger - 1.5 * atr,
        "objective_2": lower_trigger - 2.5 * atr,
        "condition": f"1h close below prior {lookback}-bar low minus 0.15 ATR",
        "evidence": f"Prior support {support:.8g}; EMA stack {'bearish' if ema20 and ema50 and ema200 and close < ema20 < ema50 < ema200 else 'not fully bearish'}; RSI {rsi:.1f}" if rsi is not None else f"Prior support {support:.8g}; EMA stack evaluated",
    })
    inside_range = support <= close <= resistance
    range_status = "ACTIVE" if inside_range and (atr_percentile is None or atr_percentile < 80) else "BROKEN_OR_EXPANDING"
    scenarios.append({
        "scenario": "RANGE_AUCTION_CONTINUATION", "direction": "NON_DIRECTIONAL",
        "status": range_status, "trigger": midpoint,
        "invalidation": None,
        "objective_1": support, "objective_2": resistance,
        "condition": "Price remains inside the recent range; boundary acceptance would end this scenario",
        "evidence": f"Range {support:.8g}–{resistance:.8g}; midpoint {midpoint:.8g}; close is {'inside' if inside_range else 'outside'}",
    })
    expansion_status = "ACTIVE" if atr_percentile is not None and atr_percentile >= 80 else (
        "QUIET_OR_NORMAL" if atr_percentile is not None else "INSUFFICIENT_BASELINE"
    )
    scenarios.append({
        "scenario": "VOLATILITY_EXPANSION_RISK", "direction": "NON_DIRECTIONAL",
        "status": expansion_status, "trigger": None, "invalidation": None,
        "objective_1": None, "objective_2": None,
        "condition": "ATR(14) reaches or exceeds its trailing 80th percentile",
        "evidence": f"ATR(14) {atr:.8g}; trailing percentile {atr_percentile:.1f}" if atr_percentile is not None else "ATR percentile baseline not yet available",
    })

    evidence = [
        f"Last closed 1h price {close:.8g}; ATR(14) {atr:.8g}.",
        f"Prior {lookback}-bar range: support {support:.8g}, resistance {resistance:.8g}.",
        f"Regime {regime_state}; trend context {regime_trend}; confluence balance {balance if balance is not None else 'unavailable'}.",
        f"Context alignment {alignment}; anomaly risk {risk}.",
    ]
    if flow.get("state"):
        evidence.append(f"Taker-flow context: {flow.get('state')}; not used as a standalone directional vote.")
    if order_book.get("state"):
        evidence.append(f"Order-book context: {order_book.get('state')}; snapshot only, not used as a standalone directional vote.")
    return {
        "state": "READY", "symbol": symbol, "current_price": close, "atr": atr,
        "support": support, "resistance": resistance, "midpoint": midpoint,
        "atr_percentile": atr_percentile, "rsi": rsi,
        "ema20": ema20, "ema50": ema50, "ema200": ema200,
        "context_alignment": alignment, "risk_context": risk,
        "scenarios": scenarios, "evidence": evidence,
        "disclaimer": "Conditional pathways, not forecasts, probabilities, entries, or trade instructions. Levels are derived from recent closed candles and ATR; they can fail in fast markets.",
    }
