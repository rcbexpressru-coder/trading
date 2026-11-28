"""Read-only technical indicators calculated from OHLCV candles."""
from __future__ import annotations

import pandas as pd


def _wilder_average(values: pd.Series, period: int) -> pd.Series:
    """Wilder smoothing seeded with the simple mean of the first full window."""
    result = pd.Series(float("nan"), index=values.index, dtype="float64")
    valid = values.dropna()
    if len(valid) < period:
        return result
    seed_position = period - 1
    previous = float(valid.iloc[:period].mean())
    result.loc[valid.index[seed_position]] = previous
    for index, value in valid.iloc[period:].items():
        previous = ((previous * (period - 1)) + float(value)) / period
        result.loc[index] = previous
    return result


def add_indicators(
    candles: pd.DataFrame,
    *,
    ema_periods: tuple[int, ...] = (20, 50, 200),
    rsi_period: int = 14,
    macd_fast: int = 12,
    macd_slow: int = 26,
    macd_signal: int = 9,
    bb_period: int = 20,
    bb_std: float = 2.0,
    atr_period: int = 14,
) -> pd.DataFrame:
    """Return a copy of candles with EMA, RSI, MACD, Bollinger and ATR columns.

    Input must contain open, high, low and close numeric columns. Rows are
    ordered by open_time when that column is available. Calculations do not
    modify the caller's DataFrame and never generate trading instructions.
    """
    required = {"open", "high", "low", "close"}
    missing = required.difference(candles.columns)
    if missing:
        raise ValueError(f"Missing required OHLC columns: {', '.join(sorted(missing))}")
    if any(p <= 0 for p in (*ema_periods, rsi_period, macd_fast, macd_slow,
                             macd_signal, bb_period, atr_period)):
        raise ValueError("Indicator periods must all be positive integers.")
    if macd_fast >= macd_slow:
        raise ValueError("macd_fast must be smaller than macd_slow.")
    if bb_std <= 0:
        raise ValueError("bb_std must be positive.")

    out = candles.copy()
    if "open_time" in out.columns:
        out = out.sort_values("open_time").reset_index(drop=True)

    for col in ("open", "high", "low", "close"):
        out[col] = pd.to_numeric(out[col], errors="coerce")

    close = out["close"]
    high = out["high"]
    low = out["low"]

    for period in ema_periods:
        out[f"ema_{period}"] = close.ewm(
            span=period, adjust=False, min_periods=period
        ).mean()

    delta = close.diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    avg_gain = _wilder_average(gains, rsi_period)
    avg_loss = _wilder_average(losses, rsi_period)
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    rsi = rsi.mask((avg_loss == 0) & (avg_gain > 0), 100.0)
    rsi = rsi.mask((avg_loss == 0) & (avg_gain == 0), 50.0)
    out[f"rsi_{rsi_period}"] = rsi

    fast_ema = close.ewm(span=macd_fast, adjust=False,
                         min_periods=macd_fast).mean()
    slow_ema = close.ewm(span=macd_slow, adjust=False,
                         min_periods=macd_slow).mean()
    out["macd"] = fast_ema - slow_ema
    out["macd_signal"] = out["macd"].ewm(
        span=macd_signal, adjust=False, min_periods=macd_signal
    ).mean()
    out["macd_hist"] = out["macd"] - out["macd_signal"]

    bb_mid = close.rolling(bb_period, min_periods=bb_period).mean()
    bb_width = close.rolling(bb_period, min_periods=bb_period).std(ddof=0) * bb_std
    out["bb_mid"] = bb_mid
    out["bb_upper"] = bb_mid + bb_width
    out["bb_lower"] = bb_mid - bb_width

    previous_close = close.shift(1)
    true_range = pd.concat(
        [(high - low), (high - previous_close).abs(),
         (low - previous_close).abs()], axis=1
    ).max(axis=1)
    out[f"atr_{atr_period}"] = _wilder_average(true_range, atr_period)

    return out
