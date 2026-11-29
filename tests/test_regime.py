import numpy as np
import pandas as pd

from vxnqr.regime import classify_market_regime, evaluate_regime_conditioned_history


def make_candles(count=270, direction=1):
    end = pd.Timestamp.now(tz="UTC").floor("h")
    times = pd.date_range(end=end - pd.Timedelta(hours=count - 1), periods=count, freq="h")
    close = 100 + np.arange(count) * direction * 0.12
    return pd.DataFrame({
        "open_time": times - pd.Timedelta(hours=1),
        "close_time": times,
        "open": close - direction * 0.02,
        "high": close + 0.2, "low": close - 0.2,
        "close": close, "volume": 1000.0,
    })


def test_regime_classifier_identifies_directional_trend():
    result = classify_market_regime(make_candles())
    assert result["state"] in {"TRENDING_UP", "HIGH_VOLATILITY", "STRESSED"}
    assert result["trend_state"] in {"TRENDING_UP", "HIGH_VOLATILITY_TRENDING"}
    assert result["evidence"]


def test_regime_classifier_prioritizes_combined_stress_context():
    result = classify_market_regime(
        make_candles(), anomaly_level="HIGH", market_stress_state="BROAD_MARKET_STRESS",
    )
    assert result["state"] == "STRESSED"


def test_regime_classifier_handles_insufficient_history():
    result = classify_market_regime(make_candles(80))
    assert result["state"] == "INSUFFICIENT_DATA"


def test_regime_research_uses_only_pre_event_history():
    frame = make_candles()
    baseline = evaluate_regime_conditioned_history(frame, horizons=(1,), step=1, max_events=5)
    changed = frame.copy()
    changed.loc[changed.index[-1], ["open", "high", "low", "close"]] *= 1.8
    revised = evaluate_regime_conditioned_history(changed, horizons=(1,), step=1, max_events=5)
    assert baseline["details"]["regime"].tolist()[:-1] == revised["details"]["regime"].tolist()[:-1]
    assert baseline["details"]["event_time"].tolist() == revised["details"]["event_time"].tolist()


def test_regime_research_does_not_fabricate_missing_future_prices():
    frame = make_candles()
    frame = frame.iloc[:-3].copy()
    result = evaluate_regime_conditioned_history(
        frame, horizons=(24,), step=1, max_events=5,
    )
    assert result["details"]["forward_24h_pct"].isna().any()


def test_regime_research_requires_sufficient_history():
    result = evaluate_regime_conditioned_history(make_candles(100))
    assert result["insufficient_history"] is True
