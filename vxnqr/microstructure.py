"""Descriptive futures microstructure research from persisted public observations."""
from __future__ import annotations

import numpy as np
import pandas as pd


def _numeric(frame, column):
    return pd.to_numeric(frame[column], errors="coerce")


def analyze_microstructure(candles, funding=None, open_interest=None, liquidations=None, snapshots=None):
    """Summarize observed flow/funding/OI/liquidation/liquidity context.

    Correlations are descriptive associations, not causal effects or forecasts.
    Binance force-order observations are sampled and must not be treated as a
    complete liquidation tape.
    """
    now = pd.Timestamp.now(tz="UTC")
    bars = candles.copy() if candles is not None else pd.DataFrame()
    if not bars.empty and {"close_time", "close", "volume", "taker_buy_base"}.issubset(bars.columns):
        bars["close_time"] = pd.to_datetime(bars["close_time"], utc=True, errors="coerce")
        for col in ("close", "volume", "taker_buy_base"):
            bars[col] = _numeric(bars, col)
        bars = bars.dropna(subset=["close_time", "close", "volume", "taker_buy_base"])
        bars = bars.loc[(bars["close_time"] <= now) & (bars["close"] > 0) & (bars["volume"] > 0)]
        bars = bars.sort_values("close_time").drop_duplicates("close_time", keep="last").reset_index(drop=True)
        bars["taker_buy_ratio"] = (bars["taker_buy_base"] / bars["volume"]).clip(0, 1)
        bars["flow_imbalance"] = 2 * bars["taker_buy_ratio"] - 1
        bars["return_pct"] = bars["close"].pct_change() * 100
        flow = bars["flow_imbalance"].dropna()
        flow_autocorr_1 = float(flow.autocorr(lag=1)) if len(flow) >= 3 else None
        flow_autocorr_4 = float(flow.autocorr(lag=4)) if len(flow) >= 6 else None
        flow_mean = float(flow.mean()) if len(flow) else None
        flow_extreme = int((flow.abs() >= 0.5).sum())
        flow_frame = bars[["close_time", "taker_buy_ratio", "flow_imbalance", "return_pct"]].tail(500)
    else:
        flow_autocorr_1 = flow_autocorr_4 = flow_mean = None
        flow_extreme = 0
        flow_frame = pd.DataFrame()

    funding_frame = funding.copy() if funding is not None else pd.DataFrame()
    funding_stats = {"observations": 0, "mean_rate": None, "median_rate": None,
                     "positive_share_pct": None, "negative_share_pct": None}
    if not funding_frame.empty and {"funding_time", "funding_rate"}.issubset(funding_frame.columns):
        funding_frame["funding_time"] = pd.to_datetime(funding_frame["funding_time"], utc=True, errors="coerce")
        funding_frame["funding_rate"] = _numeric(funding_frame, "funding_rate")
        funding_frame = funding_frame.dropna(subset=["funding_time", "funding_rate"])
        funding_frame = funding_frame.loc[funding_frame["funding_time"] <= now].sort_values("funding_time")
        rates = funding_frame["funding_rate"]
        if len(rates):
            funding_stats = {
                "observations": int(len(rates)), "mean_rate": float(rates.mean()),
                "median_rate": float(rates.median()),
                "positive_share_pct": float((rates > 0).mean() * 100),
                "negative_share_pct": float((rates < 0).mean() * 100),
            }

    oi_frame = open_interest.copy() if open_interest is not None else pd.DataFrame()
    oi_change = None
    oi_return_corr = None
    if not oi_frame.empty and {"timestamp", "sum_open_interest"}.issubset(oi_frame.columns):
        oi_frame["timestamp"] = pd.to_datetime(oi_frame["timestamp"], utc=True, errors="coerce")
        oi_frame["sum_open_interest"] = _numeric(oi_frame, "sum_open_interest")
        oi_frame = oi_frame.dropna(subset=["timestamp", "sum_open_interest"]).sort_values("timestamp")
        oi_frame = oi_frame.loc[(oi_frame["timestamp"] <= now) & (oi_frame["sum_open_interest"] > 0)]
        if len(oi_frame) >= 2:
            oi_change = float((oi_frame["sum_open_interest"].iloc[-1] /
                               oi_frame["sum_open_interest"].iloc[-2] - 1) * 100)
        if not bars.empty and len(oi_frame) >= 5:
            aligned = pd.merge_asof(
                oi_frame[["timestamp", "sum_open_interest"]].copy(),
                bars[["close_time", "return_pct"]].dropna().sort_values("close_time"),
                left_on="timestamp", right_on="close_time", direction="backward",
            )
            oi_delta = aligned["sum_open_interest"].pct_change()
            pair = pd.concat([oi_delta, aligned["return_pct"]], axis=1).dropna()
            if len(pair) >= 5:
                oi_return_corr = float(pair.iloc[:, 0].corr(pair.iloc[:, 1]))

    liq = liquidations.copy() if liquidations is not None else pd.DataFrame()
    liquidation_summary = {"observed_events": 0, "observed_notional_usd": 0.0,
                           "forced_sell_notional_usd": 0.0, "forced_buy_notional_usd": 0.0}
    liquidation_clusters = pd.DataFrame()
    if not liq.empty and {"event_time", "side", "notional_usd"}.issubset(liq.columns):
        liq["event_time"] = pd.to_datetime(liq["event_time"], utc=True, errors="coerce")
        liq["notional_usd"] = _numeric(liq, "notional_usd")
        liq = liq.dropna(subset=["event_time", "notional_usd"])
        liq = liq.loc[liq["event_time"] <= now].sort_values("event_time")
        sells = liq.loc[liq["side"].str.upper() == "SELL", "notional_usd"].sum()
        buys = liq.loc[liq["side"].str.upper() == "BUY", "notional_usd"].sum()
        liquidation_summary = {
            "observed_events": int(len(liq)),
            "observed_notional_usd": float(liq["notional_usd"].sum()),
            "forced_sell_notional_usd": float(sells),
            "forced_buy_notional_usd": float(buys),
        }
        if not liq.empty:
            clusters = liq.set_index("event_time").resample("15min")["notional_usd"].agg(["count", "sum"])
            liquidation_clusters = clusters.loc[clusters["count"] > 0].reset_index().rename(
                columns={"event_time": "window_start", "count": "observed_events",
                         "sum": "observed_notional_usd"}
            )

    quote = snapshots.copy() if snapshots is not None else pd.DataFrame()
    liquidity = {"spread_bps": None, "top_bid_notional_usd": None, "top_ask_notional_usd": None}
    if not quote.empty:
        latest = quote.iloc[-1]
        try:
            bid, ask = float(latest["best_bid"]), float(latest["best_ask"])
            mid = (bid + ask) / 2
            if mid > 0 and ask >= bid:
                liquidity = {
                    "spread_bps": (ask - bid) / mid * 10000,
                    "top_bid_notional_usd": bid * float(latest["bid_qty"]),
                    "top_ask_notional_usd": ask * float(latest["ask_qty"]),
                }
        except (KeyError, TypeError, ValueError):
            pass

    return {
        "flow": {"mean_imbalance": flow_mean, "autocorrelation_lag1": flow_autocorr_1,
                 "autocorrelation_lag4": flow_autocorr_4, "strong_imbalance_bars": flow_extreme},
        "funding": funding_stats, "open_interest": {"latest_change_pct": oi_change,
                                                      "oi_change_return_correlation": oi_return_corr},
        "liquidations": liquidation_summary, "liquidity": liquidity,
        "flow_history": flow_frame, "liquidation_clusters": liquidation_clusters,
    }
