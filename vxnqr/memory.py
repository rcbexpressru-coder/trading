"""Persistent, closed-candle market intelligence memory.

Observations are immutable and keyed by symbol/timeframe/candle close time.
This is an audit ledger, not a predictive model.
"""
from __future__ import annotations

from datetime import datetime, timezone
import math
import pandas as pd


def build_memory_record(candles: pd.DataFrame, symbol: str, timeframe: str = "1h") -> dict | None:
    required = {"close_time", "high", "low", "close", "volume"}
    if candles is None or candles.empty or not required.issubset(candles.columns):
        return None
    data = candles.copy()
    data["close_time"] = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
    for column in ("high", "low", "close", "volume"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
    now = pd.Timestamp.now(tz="UTC")
    data = data.dropna(subset=list(required)).loc[
        (data["close_time"] <= now) & (data["close"] > 0)
    ].sort_values("close_time").drop_duplicates("close_time", keep="last").reset_index(drop=True)
    if len(data) < 200:
        return None

    close, high, low, volume = data["close"], data["high"], data["low"], data["volume"]
    ema20 = close.ewm(span=20, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    ema200 = close.ewm(span=200, adjust=False).mean()
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    rs = gain / loss.replace(0, float("nan"))
    rsi = 100 - (100 / (1 + rs))
    previous_close = close.shift(1)
    true_range = pd.concat([(high-low), (high-previous_close).abs(), (low-previous_close).abs()], axis=1).max(axis=1)
    atr = true_range.ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    last = len(data)-1
    price = float(close.iloc[last])
    trend = "TREND_UP" if ema20.iloc[last] > ema50.iloc[last] > ema200.iloc[last] else (
        "TREND_DOWN" if ema20.iloc[last] < ema50.iloc[last] < ema200.iloc[last] else "RANGE_OR_MIXED")
    atr_pct = float(atr.iloc[last] / price * 100) if pd.notna(atr.iloc[last]) else None
    prior_high = high.shift(1).rolling(20, min_periods=20).max().iloc[last]
    prior_low = low.shift(1).rolling(20, min_periods=20).min().iloc[last]
    events = []
    if pd.notna(prior_high) and price > float(prior_high):
        events.append("CLOSED_ABOVE_PRIOR_20_BAR_HIGH")
    if pd.notna(prior_low) and price < float(prior_low):
        events.append("CLOSED_BELOW_PRIOR_20_BAR_LOW")
    if rsi.iloc[last] >= 70:
        events.append("RSI_OVERBOUGHT_ZONE")
    elif rsi.iloc[last] <= 30:
        events.append("RSI_OVERSOLD_ZONE")
    if atr_pct is not None and atr_pct >= 3:
        events.append("HIGH_ATR_PERCENTAGE")
    vol_base = volume.iloc[max(0,last-20):last]
    volume_ratio = float(volume.iloc[last] / vol_base.median()) if len(vol_base) and vol_base.median() > 0 else None
    def finite(value):
        return float(value) if pd.notna(value) and math.isfinite(float(value)) else None
    return {
        "symbol": symbol, "timeframe": timeframe,
        "source_close_time": data["close_time"].iloc[last].isoformat(),
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "close": price, "ema20": finite(ema20.iloc[last]),
        "ema50": finite(ema50.iloc[last]), "ema200": finite(ema200.iloc[last]),
        "rsi14": finite(rsi.iloc[last]), "atr14_pct": finite(atr_pct),
        "return_1h_pct": finite((close.iloc[last]/close.iloc[last-1]-1)*100) if last >= 1 else None,
        "return_24h_pct": finite((close.iloc[last]/close.iloc[last-24]-1)*100) if last >= 24 else None,
        "volume_ratio": finite(volume_ratio), "regime": trend, "events": events,
    }
