import pandas as pd
import pytest

from vxnqr.indicators import add_indicators


def sample_candles(count=260):
    close = [100 + i * 0.25 for i in range(count)]
    return pd.DataFrame({
        "open_time": pd.date_range("2025-01-01", periods=count, freq="h", tz="UTC"),
        "open": close,
        "high": [value + 1 for value in close],
        "low": [value - 1 for value in close],
        "close": close,
        "volume": [10.0] * count,
    })


def test_adds_all_expected_indicator_columns():
    result = add_indicators(sample_candles())
    expected = {
        "ema_20", "ema_50", "ema_200", "rsi_14", "macd",
        "macd_signal", "macd_hist", "bb_mid", "bb_upper",
        "bb_lower", "atr_14",
    }
    assert expected.issubset(result.columns)
    assert result["ema_200"].notna().any()
    assert result["rsi_14"].notna().any()
    assert result["atr_14"].notna().any()


def test_rsi_is_100_for_strictly_rising_series():
    result = add_indicators(sample_candles())
    assert result["rsi_14"].dropna().iloc[-1] == pytest.approx(100.0)


def test_rsi_is_50_for_flat_series():
    candles = sample_candles()
    candles["close"] = 100.0
    result = add_indicators(candles)
    assert result["rsi_14"].dropna().iloc[-1] == pytest.approx(50.0)


def test_bollinger_bands_enclose_middle_band():
    result = add_indicators(sample_candles())
    valid = result.dropna(subset=["bb_lower", "bb_mid", "bb_upper"])
    assert (valid["bb_lower"] <= valid["bb_mid"]).all()
    assert (valid["bb_mid"] <= valid["bb_upper"]).all()


def test_input_is_not_mutated_and_rows_are_sorted():
    candles = sample_candles()
    reversed_candles = candles.iloc[::-1].reset_index(drop=True)
    original = reversed_candles.copy(deep=True)
    result = add_indicators(reversed_candles)
    pd.testing.assert_frame_equal(reversed_candles, original)
    assert result["open_time"].is_monotonic_increasing


def test_missing_ohlc_column_is_rejected():
    with pytest.raises(ValueError, match="Missing required OHLC"):
        add_indicators(sample_candles().drop(columns=["high"]))


def test_invalid_macd_periods_are_rejected():
    with pytest.raises(ValueError, match="macd_fast"):
        add_indicators(sample_candles(), macd_fast=30, macd_slow=20)
