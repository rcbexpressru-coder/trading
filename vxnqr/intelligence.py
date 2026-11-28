"""Descriptive, read-only multi-timeframe market intelligence."""
from __future__ import annotations

import pandas as pd

from .indicators import add_indicators

REQUIRED_TREND_BARS = 205


def analyze_timeframe(candles: pd.DataFrame) -> dict:
    """Summarize trend, momentum and volatility from fully closed OHLCV candles."""
    if candles is None or candles.empty:
        return {"trend": "INSUFFICIENT_DATA", "momentum": "INSUFFICIENT_DATA",
                "volatility": "INSUFFICIENT_DATA", "score": None,
                "rsi": None, "natr_pct": None, "bars": 0}
    data = candles.copy()
    if "close_time" in data.columns:
        close_time = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
        data = data.loc[close_time <= pd.Timestamp.now(tz="UTC")].copy()
    if "open_time" in data.columns:
        data = data.sort_values("open_time")
    if len(data) < REQUIRED_TREND_BARS:
        return {"trend": "INSUFFICIENT_DATA", "momentum": "INSUFFICIENT_DATA",
                "volatility": "INSUFFICIENT_DATA", "score": None,
                "rsi": None, "natr_pct": None, "bars": len(data)}
    data = add_indicators(data).dropna(subset=["ema_20", "ema_50", "ema_200", "rsi_14", "macd_hist", "atr_14"])
    if data.empty:
        return {"trend": "INSUFFICIENT_DATA", "momentum": "INSUFFICIENT_DATA",
                "volatility": "INSUFFICIENT_DATA", "score": None,
                "rsi": None, "natr_pct": None, "bars": len(candles)}
    last = data.iloc[-1]
    prior = data.iloc[-6] if len(data) >= 6 else data.iloc[0]
    slope_up = last["ema_20"] > prior["ema_20"]
    slope_down = last["ema_20"] < prior["ema_20"]
    if last["ema_20"] > last["ema_50"] > last["ema_200"] and slope_up and last["close"] > last["ema_20"]:
        trend, trend_score = "BULLISH", 1
    elif last["ema_20"] < last["ema_50"] < last["ema_200"] and slope_down and last["close"] < last["ema_20"]:
        trend, trend_score = "BEARISH", -1
    else:
        trend, trend_score = "NEUTRAL", 0

    rsi = float(last["rsi_14"])
    macd_positive = float(last["macd_hist"]) > 0
    if rsi >= 55 and macd_positive:
        momentum, momentum_score = "BULLISH", 1
    elif rsi <= 45 and not macd_positive:
        momentum, momentum_score = "BEARISH", -1
    else:
        momentum, momentum_score = "NEUTRAL", 0

    natr = float(last["atr_14"] / last["close"] * 100) if last["close"] else None
    natr_series = (data["atr_14"] / data["close"] * 100).dropna().tail(100)
    if natr is None or natr_series.empty:
        volatility = "INSUFFICIENT_DATA"
    else:
        low_q, high_q = natr_series.quantile(0.30), natr_series.quantile(0.70)
        volatility = "LOW" if natr <= low_q else "HIGH" if natr >= high_q else "NORMAL"
    score = int(round((trend_score * 60) + (momentum_score * 40)))
    return {"trend": trend, "momentum": momentum, "volatility": volatility,
            "score": score, "rsi": round(rsi, 2),
            "natr_pct": round(natr, 4) if natr is not None else None,
            "bars": len(data)}


def analyze_multi_timeframe(frames: dict[str, pd.DataFrame],
                            timeframes=("5m", "15m", "1h", "4h")) -> dict:
    """Analyze each timeframe and report alignment only when all have valid data."""
    details = {tf: analyze_timeframe(frames.get(tf)) for tf in timeframes}
    trends = [details[tf]["trend"] for tf in timeframes]
    if any(value == "INSUFFICIENT_DATA" for value in trends):
        alignment = "INSUFFICIENT_DATA"
    elif all(value == "BULLISH" for value in trends):
        alignment = "BULLISH"
    elif all(value == "BEARISH" for value in trends):
        alignment = "BEARISH"
    elif all(value == "NEUTRAL" for value in trends):
        alignment = "NEUTRAL"
    else:
        alignment = "MIXED"
    scores = [details[tf]["score"] for tf in timeframes if details[tf]["score"] is not None]
    composite = round(sum(scores) / len(scores), 1) if len(scores) == len(timeframes) else None
    return {"timeframes": details, "alignment": alignment, "composite_score": composite}
