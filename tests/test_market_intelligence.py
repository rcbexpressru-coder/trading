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


from vxnqr.market_intelligence import analyze_liquidity, analyze_volatility, detect_market_regime


def make_regime_candles(count=260, trend=True, amplitude=1.0):
    import numpy as np

    x = np.arange(count, dtype=float)
    base = 100 + (x * 0.12 if trend else np.sin(x / 3) * 0.8)
    close = base + np.sin(x / 5) * amplitude
    high = close + amplitude * 0.6
    low = close - amplitude * 0.6
    return pd.DataFrame({
        "open_time": pd.date_range("2026-01-01", periods=count, freq="h", tz="UTC"),
        "close_time": pd.date_range("2026-01-01 00:59", periods=count, freq="h", tz="UTC"),
        "open": close, "high": high, "low": low, "close": close, "volume": 100.0,
    })


def test_volatility_is_ranked_against_own_history():
    candles = make_regime_candles()
    candles.loc[candles.index[-1], "high"] += 8
    candles.loc[candles.index[-1], "low"] -= 8
    result = analyze_volatility(candles)
    assert result["state"] == "HIGH"
    assert result["percentile"] >= 80


def test_volatility_requires_sufficient_history():
    result = analyze_volatility(make_regime_candles(count=40))
    assert result["state"] == "INSUFFICIENT_DATA"


def test_regime_detector_returns_a_known_category():
    result = detect_market_regime(make_regime_candles())
    assert result["regime"] != "INSUFFICIENT_DATA"
    assert result["direction"] in {"UP", "DOWN", "FLAT"}


def test_liquidity_reports_spread_and_top_book_notional():
    result = analyze_liquidity({
        "best_bid": 99.99, "best_ask": 100.01, "mark_price": 100,
        "bid_qty": 10, "ask_qty": 12,
    })
    assert result["state"] == "TIGHT"
    assert result["spread_bps"] == 2.0
    assert result["top_book_notional"] > 2000


def test_liquidity_handles_missing_or_invalid_book():
    assert analyze_liquidity({})["state"] == "INSUFFICIENT_DATA"
    assert analyze_liquidity({
        "best_bid": 101, "best_ask": 100, "mark_price": 100,
        "bid_qty": 1, "ask_qty": 1,
    })["state"] == "INVALID_BOOK"


from vxnqr.market_intelligence import analyze_funding_activity, calculate_correlation_matrix, summarize_market_breadth


def test_correlation_matrix_uses_aligned_closed_returns():
    times = pd.date_range("2026-01-01", periods=80, freq="h", tz="UTC")
    returns = pd.Series([0.001 * (1 if i % 2 else -1) for i in range(80)])
    a = 100 * (1 + returns).cumprod()
    b = 200 * (1 + returns).cumprod()
    c = 300 * (1 - returns).cumprod()
    def frame(values):
        aligned_times = times[-len(values):]
        return pd.DataFrame({
            "open_time": aligned_times,
            "close_time": aligned_times + pd.Timedelta(minutes=59),
            "close": values.to_numpy(),
        })
    matrix = calculate_correlation_matrix(
        {"A": frame(a), "B": frame(b), "C": frame(c), "NEW": frame(a.iloc[-20:])}, lookback=70, min_observations=30
    )
    assert matrix.loc["A", "B"] > 0.99
    assert matrix.loc["A", "C"] < -0.99


def test_correlation_matrix_requires_minimum_observations():
    short = make_candles(count=20)
    matrix = calculate_correlation_matrix(
        {"SHORT": short}, lookback=100, min_observations=30
    )
    assert pd.isna(matrix.loc["SHORT", "SHORT"])


def test_market_breadth_accounts_for_insufficient_symbols():
    enough = make_regime_candles(count=260)
    short = make_regime_candles(count=20)
    result = summarize_market_breadth({"READY": enough, "NEW": short})
    assert result["symbols_total"] == 2
    assert result["symbols_eligible"] == 1
    assert result["counts"]["INSUFFICIENT_DATA"] == 1
    assert sum(result["counts"].values()) == 2



def test_funding_activity_detects_settlement_shock():
    history = pd.DataFrame({"funding_time": pd.date_range("2026-01-01", periods=12, freq="8h", tz="UTC"), "funding_rate": [0.0001] * 11 + [0.00035]})
    result = analyze_funding_activity(history)
    assert result["state"] == "SPIKE"
    assert result["change_bps"] == 2.5
    assert result["observations"] == 11


def test_funding_activity_requires_minimum_baseline():
    history = pd.DataFrame({"funding_time": pd.date_range("2026-01-01", periods=6, freq="8h", tz="UTC"), "funding_rate": [0.0001] * 6})
    assert analyze_funding_activity(history)["state"] == "INSUFFICIENT_DATA"


def test_funding_activity_handles_zero_mad():
    history = pd.DataFrame({"funding_time": pd.date_range("2026-01-01", periods=10, freq="8h", tz="UTC"), "funding_rate": [0.0] * 9 + [0.0002]})
    result = analyze_funding_activity(history)
    assert result["state"] == "SPIKE"
    assert result["robust_z"] is None



def test_liquidity_detects_spread_deterioration_vs_own_history():
    history = pd.DataFrame({
        "best_bid": [99.99] * 12, "best_ask": [100.01] * 12,
        "mark_price": [100.0] * 12, "bid_qty": [10.0] * 12, "ask_qty": [10.0] * 12,
    })
    current = {"best_bid": 99.94, "best_ask": 100.06, "mark_price": 100.0, "bid_qty": 10, "ask_qty": 10}
    result = analyze_liquidity(current, history)
    assert result["state"] == "DETERIORATING"
    assert result["deterioration"] is True
    assert result["spread_multiple"] >= 2


def test_liquidity_detects_top_book_depth_thinning():
    history = pd.DataFrame({
        "best_bid": [99.99] * 12, "best_ask": [100.01] * 12,
        "mark_price": [100.0] * 12, "bid_qty": [10.0] * 12, "ask_qty": [10.0] * 12,
    })
    current = {"best_bid": 99.99, "best_ask": 100.01, "mark_price": 100.0, "bid_qty": 2, "ask_qty": 2}
    result = analyze_liquidity(current, history)
    assert result["state"] == "DETERIORATING"
    assert result["depth_multiple"] <= 0.5
