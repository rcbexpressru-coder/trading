import pandas as pd

from vxnqr.intelligence import analyze_multi_timeframe, analyze_timeframe
from vxnqr.universe import select_usdt_perpetuals


def candles(count=260, trend=1):
    close = [100 + trend * i * 0.5 for i in range(count)]
    return pd.DataFrame({
        "open_time": pd.date_range("2025-01-01", periods=count, freq="h", tz="UTC"),
        "close_time": pd.date_range("2025-01-01 00:59", periods=count, freq="h", tz="UTC"),
        "open": close, "high": [x + 1 for x in close],
        "low": [x - 1 for x in close], "close": close, "volume": [1000] * count,
    })


def test_insufficient_history_is_explicit():
    result = analyze_timeframe(candles(100))
    assert result["trend"] == "INSUFFICIENT_DATA"
    assert result["score"] is None


def test_multi_timeframe_requires_all_timeframes():
    frames = {"5m": candles(), "15m": candles(), "1h": candles()}
    result = analyze_multi_timeframe(frames)
    assert result["alignment"] == "INSUFFICIENT_DATA"
    assert result["composite_score"] is None


def test_multi_timeframe_reports_consistent_uptrend():
    frames = {tf: candles() for tf in ("5m", "15m", "1h", "4h")}
    result = analyze_multi_timeframe(frames)
    assert result["alignment"] in {"BULLISH", "NEUTRAL"}
    assert set(result["timeframes"]) == {"5m", "15m", "1h", "4h"}


def test_universe_filters_non_perpetual_and_low_liquidity():
    info = {"symbols": [
        {"symbol": "BTCUSDT", "status": "TRADING", "contractType": "PERPETUAL", "quoteAsset": "USDT", "baseAsset": "BTC"},
        {"symbol": "XYZUSDT", "status": "TRADING", "contractType": "PERPETUAL", "quoteAsset": "USDT", "baseAsset": "XYZ"},
        {"symbol": "ABCUSDT", "status": "TRADING", "contractType": "CURRENT_QUARTER", "quoteAsset": "USDT", "baseAsset": "ABC"},
        {"symbol": "FOOUPUSDT", "status": "TRADING", "contractType": "PERPETUAL", "quoteAsset": "USDT", "baseAsset": "FOOUP"},
    ]}
    tickers = [
        {"symbol": "BTCUSDT", "quoteVolume": "100000000"},
        {"symbol": "XYZUSDT", "quoteVolume": "50000000"},
        {"symbol": "ABCUSDT", "quoteVolume": "90000000"},
        {"symbol": "FOOUPUSDT", "quoteVolume": "80000000"},
    ]
    assert select_usdt_perpetuals(info, tickers, limit=3) == ["BTCUSDT", "XYZUSDT"]


def test_universe_orders_by_quote_volume_and_keeps_pinned():
    info = {"symbols": [
        {"symbol": s, "status": "TRADING", "contractType": "PERPETUAL", "quoteAsset": "USDT", "baseAsset": s[:-4]}
        for s in ("BTCUSDT", "ETHUSDT", "AAAUSDT", "BBBUsDT".upper())
    ]}
    tickers = [{"symbol": "AAAUSDT", "quoteVolume": "30000000"},
               {"symbol": "BBBUSDT", "quoteVolume": "50000000"}]
    result = select_usdt_perpetuals(info, tickers, limit=3)
    assert result[:2] == ["BTCUSDT", "ETHUSDT"]
    assert result[2] == "BBBUSDT"
