import pandas as pd

from vxnqr.microstructure import analyze_microstructure


def test_microstructure_reports_flow_funding_oi_liquidation_and_spread():
    now = pd.Timestamp.now(tz="UTC").floor("h")
    candles = pd.DataFrame({
        "close_time": pd.date_range(end=now, periods=40, freq="h"),
        "close": [100 + i for i in range(40)],
        "volume": [100.0] * 40,
        "taker_buy_base": [60.0 if i % 2 else 40.0 for i in range(40)],
    })
    funding = pd.DataFrame({
        "funding_time": pd.date_range(end=now, periods=6, freq="8h"),
        "funding_rate": [0.001, -0.001, 0.002, 0.0, -0.002, 0.001],
    })
    oi = pd.DataFrame({
        "timestamp": pd.date_range(end=now, periods=6, freq="h"),
        "sum_open_interest": [100, 101, 102, 103, 104, 105],
    })
    liq = pd.DataFrame({
        "event_time": [now - pd.Timedelta(minutes=5), now - pd.Timedelta(minutes=2)],
        "side": ["SELL", "BUY"], "notional_usd": [1000.0, 500.0],
    })
    snapshots = pd.DataFrame([{
        "best_bid": 99.9, "best_ask": 100.1, "bid_qty": 2.0, "ask_qty": 3.0,
    }])
    result = analyze_microstructure(candles, funding, oi, liq, snapshots)
    assert result["funding"]["observations"] == 6
    assert result["liquidations"]["observed_events"] == 2
    assert result["liquidations"]["forced_sell_notional_usd"] == 1000.0
    assert result["liquidity"]["spread_bps"] > 0
    assert result["flow"]["autocorrelation_lag1"] is not None


def test_microstructure_handles_empty_sources():
    result = analyze_microstructure(pd.DataFrame())
    assert result["funding"]["observations"] == 0
    assert result["liquidations"]["observed_events"] == 0
    assert result["flow"]["mean_imbalance"] is None
