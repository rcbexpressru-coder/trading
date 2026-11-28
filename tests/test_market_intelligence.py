import pandas as pd

from vxnqr.market_intelligence import (
    analyze_futures_positioning,
    analyze_volume_activity,
    relative_strength,
)


def make_candles(count=40, final_volume=100, change=1.0):
    close = [100 + i * change / count for i in range(count)]
    volume = [100.0] * count
    volume[-1] = final_volume
    return pd.DataFrame({
        "open_time": pd.date_range("2026-01-01", periods=count, freq="h", tz="UTC"),
        "close_time": pd.date_range("2026-01-01 00:59", periods=count, freq="h", tz="UTC"),
        "open": close, "high": [x + 1 for x in close], "low": [x - 1 for x in close],
        "close": close, "volume": volume,
    })


def test_volume_activity_detects_spike_against_previous_bars():
    result = analyze_volume_activity(make_candles(final_volume=400))
    assert result["state"] == "SPIKE"
    assert result["multiple"] == 4.0


def test_volume_activity_requires_a_full_baseline():
    result = analyze_volume_activity(make_candles(count=10))
    assert result["state"] == "INSUFFICIENT_DATA"
    assert result["multiple"] is None


def test_relative_strength_ranks_symbols_and_handles_missing_data():
    result = relative_strength({
        "STRONG": make_candles(change=30),
        "WEAK": make_candles(change=-10),
        "NEW": make_candles(count=10),
    })
    assert result["STRONG"]["rank"] == 1
    assert result["WEAK"]["rank"] == 2
    assert result["NEW"]["rank"] is None


def test_positioning_describes_price_and_oi_expansion():
    candles = make_candles(count=50, change=20)
    oi = pd.DataFrame({
        "timestamp": pd.date_range("2026-01-01", periods=50, freq="h", tz="UTC"),
        "sum_open_interest_value": [1000 + i * 5 for i in range(50)],
    })
    result = analyze_futures_positioning(candles, oi, 0.0002)
    assert result["participation"] == "PRICE_UP_OI_UP"
    assert result["funding_bias"] == "POSITIVE"
    assert result["open_interest_change_pct"] > 0


def test_positioning_marks_insufficient_open_interest_history():
    result = analyze_futures_positioning(make_candles(), pd.DataFrame(), None)
    assert result["participation"] == "INSUFFICIENT_DATA"
    assert result["funding_bias"] == "UNAVAILABLE"
