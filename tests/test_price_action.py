import numpy as np
import pandas as pd

from vxnqr.price_action import calculate_fibonacci_levels, detect_candlestick_patterns


def test_fibonacci_uses_latest_confirmed_alternating_swings():
    index = pd.date_range("2026-01-01", periods=5, freq="h", tz="UTC")
    frame = pd.DataFrame({
        "open_time": index,
        "close_time": index + pd.Timedelta(minutes=59),
        "open": [100, 105, 110, 115, 120],
        "high": [102, 108, 112, 118, 121],
        "low": [99, 104, 109, 114, 119],
        "close": [101, 107, 111, 117, 120],
        "swing_low": [99, np.nan, np.nan, np.nan, np.nan],
        "swing_high": [np.nan, np.nan, 112, np.nan, np.nan],
    })
    result = calculate_fibonacci_levels(frame)
    assert result["state"] == "READY"
    assert result["direction"] == "UP"
    level = next(x for x in result["levels"] if x["type"] == "RETRACEMENT" and x["ratio"] == 0.618)
    assert abs(level["price"] - (112 - 13 * 0.618)) < 1e-8


def test_fibonacci_requires_two_swings_and_excludes_unclosed_rows():
    index = pd.date_range("2026-01-01", periods=3, freq="h", tz="UTC")
    frame = pd.DataFrame({
        "open_time": index,
        "close_time": [index[0] + pd.Timedelta(minutes=59), index[1] + pd.Timedelta(minutes=59),
                       pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=1)],
        "open": [100, 105, 110], "high": [102, 108, 120],
        "low": [99, 104, 109], "close": [101, 107, 119],
        "swing_low": [99, np.nan, np.nan], "swing_high": [np.nan, np.nan, 120],
    })
    assert calculate_fibonacci_levels(frame)["state"] == "INSUFFICIENT_SWINGS"


def test_candlestick_detector_finds_bullish_engulfing_and_inside_bar():
    index = pd.date_range("2026-01-01", periods=4, freq="h", tz="UTC")
    frame = pd.DataFrame({
        "open_time": index,
        "close_time": index + pd.Timedelta(minutes=59),
        "open": [10, 12, 9, 10], "high": [13, 12.5, 13, 11],
        "low": [9, 10, 8.5, 9.5], "close": [12, 10.5, 12.5, 10.2],
    })
    result = detect_candlestick_patterns(frame)
    assert "BULLISH_ENGULFING" in set(result["pattern"])
    assert "INSIDE_BAR" in set(result["pattern"])


def test_candlestick_detector_excludes_unclosed_candle_and_handles_sparse_data():
    index = pd.date_range("2026-01-01", periods=3, freq="h", tz="UTC")
    frame = pd.DataFrame({
        "open_time": index,
        "close_time": [index[0] + pd.Timedelta(minutes=59), index[1] + pd.Timedelta(minutes=59),
                       pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=1)],
        "open": [10, 12, 9], "high": [11, 13, 14],
        "low": [9, 10, 8], "close": [10.5, 10.5, 13],
    })
    assert detect_candlestick_patterns(frame).empty
    assert detect_candlestick_patterns(frame.iloc[:2]).empty
