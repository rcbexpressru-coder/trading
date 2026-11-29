"""Descriptive swing-point and market-structure analysis."""
from __future__ import annotations

import pandas as pd


def add_market_structure(
    candles: pd.DataFrame, *, left_bars: int = 3, right_bars: int = 3
) -> pd.DataFrame:
    """Annotate confirmed swing pivots and close-based structure breaks.

    A pivot is only marked after right_bars candles have elapsed, avoiding
    look-ahead in the returned row. BOS/CHoCH labels describe historical price
    structure only; they are not trade signals or forecasts.
    """
    required = {"high", "low", "close"}
    missing = required.difference(candles.columns)
    if missing:
        raise ValueError(f"Missing required OHLC columns: {', '.join(sorted(missing))}")
    if left_bars < 1 or right_bars < 1:
        raise ValueError("left_bars and right_bars must be positive integers.")

    out = candles.copy()
    if "open_time" in out.columns:
        out = out.sort_values("open_time").reset_index(drop=True)
    for col in ("high", "low", "close"):
        out[col] = pd.to_numeric(out[col], errors="coerce")

    window = left_bars + right_bars + 1
    rolling_high = out["high"].rolling(window, center=True, min_periods=window).max()
    rolling_low = out["low"].rolling(window, center=True, min_periods=window).min()
    is_swing_high = out["high"].eq(rolling_high) & rolling_high.notna()
    is_swing_low = out["low"].eq(rolling_low) & rolling_low.notna()

    out["swing_high"] = out["high"].where(is_swing_high).shift(right_bars)
    out["swing_low"] = out["low"].where(is_swing_low).shift(right_bars)
    out["swing_high_type"] = None
    out["swing_low_type"] = None
    out["structure_event"] = None
    out["structure_level"] = float("nan")

    previous_high = previous_low = None
    last_high = last_low = None
    bias = 0
    broken_highs = set()
    broken_lows = set()

    for i in range(len(out)):
        confirmed_high = out.iloc[i]["swing_high"]
        confirmed_low = out.iloc[i]["swing_low"]

        if pd.notna(confirmed_high):
            label = "HH" if previous_high is not None and confirmed_high > previous_high else (
                "LH" if previous_high is not None and confirmed_high < previous_high else "SH"
            )
            out.iat[i, out.columns.get_loc("swing_high_type")] = label
            previous_high = float(confirmed_high)
            last_high = float(confirmed_high)

        if pd.notna(confirmed_low):
            label = "HL" if previous_low is not None and confirmed_low > previous_low else (
                "LL" if previous_low is not None and confirmed_low < previous_low else "SL"
            )
            out.iat[i, out.columns.get_loc("swing_low_type")] = label
            previous_low = float(confirmed_low)
            last_low = float(confirmed_low)

        close = out.iloc[i]["close"]
        if pd.isna(close):
            continue

        if last_high is not None and close > last_high and last_high not in broken_highs:
            event = "BOS" if bias >= 0 else "CHoCH"
            out.iat[i, out.columns.get_loc("structure_event")] = f"Bullish {event}"
            out.iat[i, out.columns.get_loc("structure_level")] = last_high
            bias = 1
            broken_highs.add(last_high)
        elif last_low is not None and close < last_low and last_low not in broken_lows:
            event = "BOS" if bias <= 0 else "CHoCH"
            out.iat[i, out.columns.get_loc("structure_event")] = f"Bearish {event}"
            out.iat[i, out.columns.get_loc("structure_level")] = last_low
            bias = -1
            broken_lows.add(last_low)

    return out
