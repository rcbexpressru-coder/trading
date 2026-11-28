import pandas as pd

from vxnqr.research_lab import evaluate_strategy_lab


def sample_candles(count=320):
    times = pd.date_range("2025-01-01", periods=count, freq="h", tz="UTC")
    close = [100 + i * 0.15 for i in range(count)]
    return pd.DataFrame({
        "open_time": times - pd.Timedelta(hours=1),
        "close_time": times - pd.Timedelta(seconds=1),
        "open": close, "high": [v + 0.4 for v in close],
        "low": [v - 0.4 for v in close], "close": close,
        "volume": [1000 + (i % 9) * 10 for i in range(count)],
    })


def test_strategy_lab_uses_closed_bars_and_reports_horizon_outcomes():
    result = evaluate_strategy_lab(sample_candles(), step=8, horizons=(1, 4), min_history=220)
    assert not result["insufficient_history"]
    assert result["bars"] == 320
    assert set(result["details"]["strategy"]).issubset({
        "EMA_TREND", "RSI_MEAN_REVERSION", "DONCHIAN_BREAKOUT",
        "MACD_MOMENTUM", "FUNDING_EXTREME_CONTRARIAN",
    })
    assert "Mean net return %" in result["summary"].columns
    assert result["details"]["event_time"].max() <= sample_candles()["close_time"].max()


def test_funding_extreme_rule_needs_prior_history():
    result = evaluate_strategy_lab(
        sample_candles(), funding=pd.DataFrame({
            "funding_time": pd.date_range("2025-01-01", periods=10, freq="8h", tz="UTC"),
            "funding_rate": [0.01] * 10,
        }), step=1, horizons=(1,), min_history=220,
    )
    assert "FUNDING_EXTREME_CONTRARIAN" not in set(result["details"]["strategy"])
