import numpy as np
import pandas as pd

from vxnqr.confluence import analyze_confluence


def make_trend(count=300, direction=1):
    index = pd.date_range("2026-01-01", periods=count, freq="h", tz="UTC")
    close = 100 + np.arange(count) * direction * 0.15
    return pd.DataFrame({
        "open_time": index,
        "close_time": index + pd.Timedelta(minutes=59),
        "open": close - direction * 0.03,
        "high": close + 0.2,
        "low": close - 0.2,
        "close": close,
        "volume": 1000.0,
    })


def test_confluence_identifies_persistent_bullish_trend():
    result = analyze_confluence({"1h": make_trend(), "4h": make_trend()})
    assert result["state"] == "BULLISH_CONFLUENCE"
    assert result["directional_balance"] > 25
    assert result["agreement_pct"] >= 65
    assert result["coverage"] >= 4


def test_confluence_identifies_persistent_bearish_trend():
    result = analyze_confluence({"1h": make_trend(direction=-1), "4h": make_trend(direction=-1)})
    assert result["state"] == "BEARISH_CONFLUENCE"
    assert result["directional_balance"] < -25


def test_confluence_keeps_missing_timeframes_visible():
    result = analyze_confluence({"1h": make_trend()})
    assert result["coverage"] > 0
    assert result["coverage"] < result["coverage_total"]
    assert result["state"] in {"BULLISH_CONFLUENCE", "BEARISH_CONFLUENCE", "MIXED", "NEUTRAL"}


def test_confluence_excludes_unclosed_latest_candle():
    frame = make_trend()
    frame.loc[299, "close_time"] = pd.Timestamp.now(tz="UTC") + pd.Timedelta(hours=1)
    result = analyze_confluence({"1h": frame})
    assert result["coverage"] > 0
    assert result["components"]


def test_confluence_requires_sufficient_closed_history():
    result = analyze_confluence({"1h": make_trend(100)})
    assert result["state"] == "INSUFFICIENT_DATA"
    assert result["directional_balance"] is None
