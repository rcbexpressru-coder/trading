import pandas as pd
import pytest

from vxnqr.auction_intelligence import (
    calculate_rolling_vwap, calculate_volume_profile, identify_price_zones,
)


def candles(count=80):
    times = pd.date_range("2026-01-01", periods=count, freq="h", tz="UTC")
    close = [100 + (i % 8) * 0.1 for i in range(count)]
    return pd.DataFrame({
        "open_time": times, "close_time": times + pd.Timedelta(minutes=59),
        "open": close, "high": [x + 1 for x in close],
        "low": [x - 1 for x in close], "close": close,
        "volume": [100.0] * count,
    })


def test_rolling_vwap_is_volume_weighted_and_closed_only():
    frame = candles(10)
    frame.loc[0, "volume"] = 1000
    frame.loc[9, "close_time"] = pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=1)
    result = calculate_rolling_vwap(frame, window=20)
    assert result["state"] == "READY"
    assert result["observations"] == 9
    assert result["vwap"] > 100


def test_rolling_vwap_handles_zero_volume_and_invalid_window():
    frame = candles(10)
    frame["volume"] = 0
    assert calculate_rolling_vwap(frame)["state"] == "ZERO_VOLUME"
    with pytest.raises(ValueError):
        calculate_rolling_vwap(frame, window=0)


def test_volume_profile_returns_poc_and_value_area():
    result = calculate_volume_profile(candles(), bins=20)
    assert result["state"] == "READY"
    assert result["total_volume"] == 8000
    assert result["value_area_low"] <= result["poc"] <= result["value_area_high"]
    assert result["value_area_volume_pct"] >= 70


def test_volume_profile_requires_sufficient_valid_volume_and_bins():
    frame = candles(4)
    assert calculate_volume_profile(frame)["state"] == "INSUFFICIENT_DATA"
    with pytest.raises(ValueError):
        calculate_volume_profile(candles(), bins=2)


def test_price_zones_cluster_confirmed_swing_pivots():
    frame = candles(20)
    frame["swing_low"] = float("nan")
    frame["swing_high"] = float("nan")
    frame.loc[[2, 8, 14], "swing_low"] = [99.9, 100.0, 100.1]
    frame.loc[[4, 10], "swing_high"] = [101.0, 101.1]
    result = identify_price_zones(frame, tolerance_pct=0.3, min_touches=2)
    assert result["state"] == "READY"
    support = next(zone for zone in result["zones"] if zone["type"] == "SUPPORT")
    assert support["touches"] == 3
    assert support["liquidity_pool"] is True


def test_price_zones_exclude_incomplete_candle_pivots():
    frame = candles(10)
    frame["swing_low"] = float("nan")
    frame["swing_high"] = float("nan")
    frame.loc[1, "swing_low"] = 99
    frame.loc[9, "swing_low"] = 99
    frame.loc[9, "close_time"] = pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=1)
    result = identify_price_zones(frame)
    assert result["state"] == "NO_CLUSTERS"
