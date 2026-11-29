import numpy as np
import pandas as pd

from vxnqr.advanced_intelligence import (
    analyze_cross_asset_relationships,
    analyze_volatility_clustering,
    summarize_market_stress,
)


def candles_from_returns(returns, start="2026-01-01"):
    index = pd.date_range(start, periods=len(returns), freq="h", tz="UTC")
    close = 100 * (1 + pd.Series(returns, index=index)).cumprod()
    return pd.DataFrame({
        "open_time": index,
        "close_time": index + pd.Timedelta(minutes=59),
        "close": close,
    })


def test_volatility_clustering_detects_expansion_without_lookahead():
    rng = np.random.default_rng(7)
    returns = np.concatenate([rng.normal(0, 0.001, 220), rng.normal(0, 0.012, 30)])
    result = analyze_volatility_clustering(candles_from_returns(returns))
    assert result["state"] in {"EXPANDING", "EXTREME_CLUSTER"}
    assert result["volatility_ratio"] > 1.0
    assert result["observations"] >= 20


def test_volatility_clustering_requires_history():
    result = analyze_volatility_clustering(candles_from_returns(np.zeros(80)))
    assert result["state"] == "INSUFFICIENT_DATA"


def test_cross_asset_relationships_detect_relative_divergence():
    rng = np.random.default_rng(42)
    benchmark = rng.normal(0, 0.002, 240)
    alt = benchmark * 0.8 + rng.normal(0, 0.0005, 240)
    alt[-24:] += 0.008
    data = {
        "BTCUSDT": candles_from_returns(benchmark),
        "ALTUSDT": candles_from_returns(alt),
    }
    result = analyze_cross_asset_relationships(data, lookback=24, baseline_window=120)
    assert len(result) == 1
    assert result.iloc[0]["Relationship state"] == "DIVERGING"
    assert result.iloc[0]["Relative robust z"] > 2.5


def test_cross_asset_returns_empty_without_benchmark_or_common_history():
    assert analyze_cross_asset_relationships({"ALT": candles_from_returns(np.ones(220) * 0.001)}).empty


def test_market_stress_identifies_broad_and_localized_conditions():
    broad = summarize_market_stress(
        {f"S{i}": {"level": "HIGH" if i < 5 else "NORMAL"} for i in range(10)},
        {f"S{i}": {"state": "EXPANDING"} for i in range(5)},
    )
    assert broad["state"] == "BROAD_MARKET_STRESS"
    assert broad["stress_pct"] == 50.0
    local = summarize_market_stress(
        {"BTC": {"level": "WATCH"}, "ETH": {"level": "NORMAL"}},
        {"BTC": {"state": "STABLE"}, "ETH": {"state": "STABLE"}},
    )
    assert local["state"] == "LOCALIZED_STRESS"


def test_adaptive_volume_detects_symbol_specific_spike_and_excludes_current():
    from vxnqr.adaptive_intelligence import analyze_adaptive_volume

    index = pd.date_range("2026-01-01", periods=180, freq="h", tz="UTC")
    volumes = np.full(180, 100.0)
    volumes[-1] = 1000.0
    frame = pd.DataFrame({
        "open_time": index,
        "close_time": index + pd.Timedelta(minutes=59),
        "volume": volumes,
    })
    result = analyze_adaptive_volume(frame, history_window=120, min_observations=30)
    assert result["state"] == "SPIKE"
    assert result["current_multiple"] == 10.0
    assert result["observations"] >= 30
    assert result["spike_threshold"] < result["current_multiple"]


def test_adaptive_volume_does_not_use_unclosed_current_candle():
    from vxnqr.adaptive_intelligence import analyze_adaptive_volume

    index = pd.date_range("2026-01-01", periods=180, freq="h", tz="UTC")
    frame = pd.DataFrame({
        "open_time": index,
        "close_time": index + pd.Timedelta(minutes=59),
        "volume": np.full(180, 100.0),
    })
    frame.loc[179, "volume"] = 5000.0
    frame.loc[179, "close_time"] = pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=1)
    result = analyze_adaptive_volume(frame, history_window=120, min_observations=30)
    assert result["state"] == "NORMAL"
    assert result["current_multiple"] == 1.0


def test_adaptive_volume_reports_insufficient_history_and_validates_parameters():
    import pytest
    from vxnqr.adaptive_intelligence import analyze_adaptive_volume

    short = pd.DataFrame({"volume": [100.0] * 25})
    assert analyze_adaptive_volume(short)["state"] == "INSUFFICIENT_DATA"
    with pytest.raises(ValueError):
        analyze_adaptive_volume(short, elevated_quantile=0.95, spike_quantile=0.80)
