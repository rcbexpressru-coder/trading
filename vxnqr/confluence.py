"""Explainable multi-timeframe confluence; observations are not forecasts."""
from __future__ import annotations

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
    if "open_time" in data:
        data = data.sort_values("open_time").drop_duplicates("open_time", keep="last")
    return data.reset_index(drop=True)


def _last_number(row: pd.Series, key: str):
    value = pd.to_numeric(pd.Series([row.get(key)]), errors="coerce").iloc[0]
    return float(value) if pd.notna(value) else None


def _timeframe_evidence(candles: pd.DataFrame, timeframe: str) -> list[dict]:
    data = _closed(candles)
    if len(data) < 205 or not {"open", "high", "low", "close"}.issubset(data.columns):
        return []
    enriched = add_market_structure(add_indicators(data))
    row = enriched.iloc[-1]
    evidence = []
    close = _last_number(row, "close")
    ema20, ema50, ema200 = (_last_number(row, f"ema_{p}") for p in (20, 50, 200))
    if close and all(value is not None for value in (ema20, ema50, ema200)):
        if close > ema20 > ema50 > ema200:
            direction, strength = 1, "ordered bullish EMA stack"
        elif close < ema20 < ema50 < ema200:
            direction, strength = -1, "ordered bearish EMA stack"
        elif close > ema50 and ema20 > ema50:
            direction, strength = 1, "price and EMA20 above EMA50"
        elif close < ema50 and ema20 < ema50:
            direction, strength = -1, "price and EMA20 below EMA50"
        else:
            direction, strength = 0, "EMA structure mixed"
        evidence.append({"name": f"{timeframe} trend", "direction": direction,
                         "weight": 2.0, "evidence": strength})
    rsi = _last_number(row, "rsi_14")
    macd_hist = _last_number(row, "macd_hist")
    if rsi is not None and macd_hist is not None:
        if rsi >= 55 and macd_hist > 0:
            direction, detail = 1, f"RSI {rsi:.1f}; MACD histogram positive"
        elif rsi <= 45 and macd_hist < 0:
            direction, detail = -1, f"RSI {rsi:.1f}; MACD histogram negative"
        else:
            direction, detail = 0, f"RSI {rsi:.1f}; momentum mixed or neutral"
        evidence.append({"name": f"{timeframe} momentum", "direction": direction,
                         "weight": 1.0, "evidence": detail})
    if timeframe == "1h":
        event = row.get("structure_event")
        if isinstance(event, str) and event:
            direction = 1 if event.startswith("Bullish") else -1 if event.startswith("Bearish") else 0
            evidence.append({"name": "1h structure break", "direction": direction,
                             "weight": 1.5, "evidence": str(event)})
        else:
            highs = enriched["swing_high_type"].dropna()
            lows = enriched["swing_low_type"].dropna()
            if not highs.empty and not lows.empty:
                high_type, low_type = str(highs.iloc[-1]), str(lows.iloc[-1])
                direction = 1 if high_type == "HH" and low_type == "HL" else (
                    -1 if high_type == "LH" and low_type == "LL" else 0
                )
                evidence.append({"name": "1h swing structure", "direction": direction,
                                 "weight": 1.5, "evidence": f"Latest swing labels {high_type}/{low_type}"})
    return evidence


def analyze_confluence(candle_map: dict[str, pd.DataFrame]) -> dict:
    """Combine independent trend, momentum and structure observations.

    Directional balance is a weighted signed evidence ratio, not a probability.
    Neutral votes remain visible but do not add directional support.
    """
    components = []
    for timeframe in ("4h", "1h"):
        components.extend(_timeframe_evidence(candle_map.get(timeframe, pd.DataFrame()), timeframe))
    if not components:
        return {
            "state": "INSUFFICIENT_DATA", "directional_balance": None,
            "agreement_pct": None, "coverage": 0, "coverage_total": 5,
            "bullish_weight": 0.0, "bearish_weight": 0.0,
            "conflicts": [], "components": [],
        }
    total_weight = sum(item["weight"] for item in components)
    signed = sum(item["direction"] * item["weight"] for item in components)
    directional = [item for item in components if item["direction"] != 0]
    directional_weight = sum(item["weight"] for item in directional)
    bullish = sum(item["weight"] for item in directional if item["direction"] > 0)
    bearish = sum(item["weight"] for item in directional if item["direction"] < 0)
    balance = signed / total_weight * 100 if total_weight else 0.0
    agreement = max(bullish, bearish) / directional_weight * 100 if directional_weight else 0.0
    conflicts = [item["name"] + ": " + item["evidence"] for item in directional
                 if (bullish > 0 and bearish > 0)]
    if directional_weight == 0 or abs(balance) < 25:
        state = "MIXED" if bullish and bearish else "NEUTRAL"
    elif agreement < 65:
        state = "MIXED"
    elif balance >= 25:
        state = "BULLISH_CONFLUENCE"
    else:
        state = "BEARISH_CONFLUENCE"
    return {
        "state": state, "directional_balance": round(balance, 1),
        "agreement_pct": round(agreement, 1), "coverage": len(components),
        "coverage_total": 5, "bullish_weight": round(bullish, 2),
        "bearish_weight": round(bearish, 2), "conflicts": conflicts,
        "components": components,
    }
