"""Rule-based candlestick and swing-anchored Fibonacci diagnostics.

Inputs must be closed OHLC candles. Pattern names describe candle geometry;
they are not forecasts and have no inherent directional reliability.
"""
from __future__ import annotations

import pandas as pd


FIBONACCI_RETRACEMENTS = (0.236, 0.382, 0.5, 0.618, 0.786)
FIBONACCI_EXTENSIONS = (1.272, 1.618, 2.0, 2.618)


def _closed_ohlc(candles: pd.DataFrame) -> pd.DataFrame:
    required = {"open", "high", "low", "close"}
    if candles is None or candles.empty or not required.issubset(candles.columns):
        return pd.DataFrame(columns=sorted(required))
    data = candles.copy()
    if "close_time" in data:
        close_time = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
        data = data.loc[close_time.notna() & (close_time <= pd.Timestamp.now(tz="UTC"))].copy()
    for column in required:
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data = data.dropna(subset=list(required))
    data = data.loc[
        (data["high"] >= data[["open", "close", "low"]].max(axis=1))
        & (data["low"] <= data[["open", "close", "high"]].min(axis=1))
        & (data["low"] > 0)
    ]
    if "open_time" in data:
        data["_time"] = pd.to_datetime(data["open_time"], utc=True, errors="coerce")
        data = data.dropna(subset=["_time"]).sort_values("_time").drop_duplicates("_time", keep="last")
    return data.reset_index(drop=True)


def calculate_fibonacci_levels(
    candles: pd.DataFrame,
    retracements: tuple[float, ...] = FIBONACCI_RETRACEMENTS,
    extensions: tuple[float, ...] = FIBONACCI_EXTENSIONS,
    min_swing_pct: float = 0.5,
) -> dict:
    """Calculate levels from the latest two confirmed alternating market pivots."""
    empty = {"state": "INSUFFICIENT_SWINGS", "direction": None, "swing_low": None,
             "swing_high": None, "levels": [], "swing_size_pct": None}
    data = _closed_ohlc(candles)
    if not {"swing_high", "swing_low"}.issubset(data.columns):
        return empty
    pivots = []
    for idx, row in data.iterrows():
        high = pd.to_numeric(pd.Series([row.get("swing_high")]), errors="coerce").iloc[0]
        low = pd.to_numeric(pd.Series([row.get("swing_low")]), errors="coerce").iloc[0]
        if pd.notna(high):
            pivots.append((idx, "high", float(high)))
        if pd.notna(low):
            pivots.append((idx, "low", float(low)))
    pivots.sort(key=lambda item: item[0])
    alternating = []
    for pivot in pivots:
        if alternating and alternating[-1][1] == pivot[1]:
            if (pivot[1] == "high" and pivot[2] > alternating[-1][2]) or (
                pivot[1] == "low" and pivot[2] < alternating[-1][2]
            ):
                alternating[-1] = pivot
        else:
            alternating.append(pivot)
    if len(alternating) < 2:
        return empty
    first, second = alternating[-2:]
    if first[1] == second[1] or first[2] <= 0 or second[2] <= 0:
        return empty
    low = first[2] if first[1] == "low" else second[2]
    high = first[2] if first[1] == "high" else second[2]
    if high <= low:
        return empty
    size_pct = (high / low - 1) * 100
    if size_pct < min_swing_pct:
        return {**empty, "swing_size_pct": round(size_pct, 3)}
    direction = "UP" if first[1] == "low" and second[1] == "high" else "DOWN"
    levels = []
    for ratio in retracements:
        price = high - (high - low) * ratio if direction == "UP" else low + (high - low) * ratio
        levels.append({"type": "RETRACEMENT", "ratio": ratio, "price": price})
    for ratio in extensions:
        price = low + (high - low) * ratio if direction == "UP" else high - (high - low) * ratio
        levels.append({"type": "EXTENSION", "ratio": ratio, "price": price})
    return {
        "state": "READY", "direction": direction, "swing_low": low, "swing_high": high,
        "swing_size_pct": round(size_pct, 3),
        "levels": [{**item, "price": round(float(item["price"]), 8)} for item in levels],
    }


def detect_candlestick_patterns(candles: pd.DataFrame, lookback: int = 5) -> pd.DataFrame:
    """Detect transparent single- and multi-candle geometry patterns in closed bars."""
    if lookback < 1:
        raise ValueError("lookback must be positive")
    data = _closed_ohlc(candles)
    if len(data) < 3:
        return pd.DataFrame(columns=["open_time", "pattern", "description", "bias"])
    rows = []
    for i in range(1, len(data)):
        current = data.iloc[i]
        previous = data.iloc[i - 1]
        body = abs(current.close - current.open)
        span = current.high - current.low
        if span <= 0:
            continue
        upper = current.high - max(current.open, current.close)
        lower = min(current.open, current.close) - current.low
        body_ratio = body / span
        bullish = current.close > current.open
        bearish = current.close < current.open
        patterns = []
        if body_ratio <= 0.1:
            patterns.append(("DOJI", "Open and close are within 10% of candle range", "NEUTRAL"))
        if body_ratio <= 0.35 and lower >= 2 * max(body, span * 0.01) and upper <= span * 0.2:
            patterns.append(("HAMMER_SHAPE", "Small body with a long lower shadow; context determines interpretation", "CONTEXT_DEPENDENT"))
        if body_ratio <= 0.35 and upper >= 2 * max(body, span * 0.01) and lower <= span * 0.2:
            patterns.append(("SHOOTING_STAR_SHAPE", "Small body with a long upper shadow; context determines interpretation", "CONTEXT_DEPENDENT"))
        prev_body_low, prev_body_high = sorted((previous.open, previous.close))
        curr_body_low, curr_body_high = sorted((current.open, current.close))
        if bearish and previous.close > previous.open and curr_body_low <= prev_body_low and curr_body_high >= prev_body_high:
            patterns.append(("BEARISH_ENGULFING", "Bearish real body engulfs prior bullish real body", "BEARISH"))
        if bullish and previous.close < previous.open and curr_body_low <= prev_body_low and curr_body_high >= prev_body_high:
            patterns.append(("BULLISH_ENGULFING", "Bullish real body engulfs prior bearish real body", "BULLISH"))
        if current.high < previous.high and current.low > previous.low:
            patterns.append(("INSIDE_BAR", "Current range is contained within prior candle range", "NEUTRAL"))
        if i >= 2:
            first = data.iloc[i - 2]
            first_body = abs(first.close - first.open)
            middle_body = abs(previous.close - previous.open)
            first_bear = first.close < first.open
            first_bull = first.close > first.open
            midpoint = (first.open + first.close) / 2
            if first_bear and first_body > 0 and middle_body <= first_body * 0.5 and bullish and current.close > midpoint:
                patterns.append(("MORNING_STAR_SHAPE", "Three-candle bearish-to-bullish recovery geometry", "BULLISH"))
            if first_bull and first_body > 0 and middle_body <= first_body * 0.5 and bearish and current.close < midpoint:
                patterns.append(("EVENING_STAR_SHAPE", "Three-candle bullish-to-bearish reversal geometry", "BEARISH"))
        timestamp = current.get("open_time", i)
        for name, description, bias in patterns:
            rows.append({"open_time": timestamp, "pattern": name, "description": description, "bias": bias})
    if not rows:
        return pd.DataFrame(columns=["open_time", "pattern", "description", "bias"])
    return pd.DataFrame(rows).tail(lookback * 4).reset_index(drop=True)
