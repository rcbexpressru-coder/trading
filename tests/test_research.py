import numpy as np
import pandas as pd

from vxnqr.research import evaluate_confluence_history


def make_hourly(count=270, start_hours_ago=270, direction=1):
    end = pd.Timestamp.now(tz="UTC").floor("h")
    times = pd.date_range(end=end - pd.Timedelta(hours=start_hours_ago),
                          periods=count, freq="h")
    close = 100 + np.arange(count) * direction * 0.12
    return pd.DataFrame({
        "open_time": times - pd.Timedelta(hours=1),
        "close_time": times,
        "open": close - direction * 0.02,
        "high": close + 0.2, "low": close - 0.2,
        "close": close, "volume": 1000.0,
    })


def make_four_hour(count=300, start_hours_ago=1200, direction=1):
    end = pd.Timestamp.now(tz="UTC").floor("h")
    times = pd.date_range(end=end - pd.Timedelta(hours=start_hours_ago),
                          periods=count, freq="4h")
    close = 100 + np.arange(count) * direction * 0.48
    return pd.DataFrame({
        "open_time": times - pd.Timedelta(hours=4),
        "close_time": times,
        "open": close - direction * 0.08,
        "high": close + 0.5, "low": close - 0.5,
        "close": close, "volume": 4000.0,
    })


def run(one=None):
    return evaluate_confluence_history(
        "BTCUSDT", one if one is not None else make_hourly(),
        make_four_hour(), horizons=(1, 4), step=1, max_events=8,
        round_trip_cost_bps=10,
    )


def test_walk_forward_uses_only_history_available_at_event_time():
    baseline = run()
    changed = make_hourly()
    # Alter only the final future prices: historical signal states must not change.
    changed.loc[changed.index[-1], ["open", "high", "low", "close"]] *= 1.5
    revised = run(changed)
    assert baseline["details"]["state"].tolist() == revised["details"]["state"].tolist()
    assert baseline["details"]["event_time"].tolist() == revised["details"]["event_time"].tolist()


def test_cost_is_subtracted_from_directional_return():
    result = run()
    details = result["details"]
    valid = details.dropna(subset=["directional_1h_pct"])
    assert not valid.empty
    assert np.allclose(valid["net_1h_pct"], valid["directional_1h_pct"] - 0.10)


def test_missing_future_outcome_is_not_fabricated():
    one = make_hourly()
    one = one.iloc[:-5].copy()
    result = evaluate_confluence_history(
        "BTCUSDT", one, make_four_hour(), horizons=(24,), step=1,
        max_events=8, round_trip_cost_bps=0,
    )
    assert result["details"]["forward_24h_pct"].isna().any()


def test_insufficient_history_is_reported():
    result = evaluate_confluence_history(
        "BTCUSDT", make_hourly(100), make_four_hour(), step=1,
    )
    assert result["insufficient_history"] is True
    assert result["signals_evaluated"] == 0


def test_negative_cost_is_rejected():
    import pytest
    with pytest.raises(ValueError):
        evaluate_confluence_history(
            "BTCUSDT", make_hourly(), make_four_hour(), round_trip_cost_bps=-1,
        )
