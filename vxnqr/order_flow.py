"""Stage 10: public order-flow and observed liquidation context.

All outputs are descriptive. Candle taker volume is an aggressor-side proxy;
book depth is a point-in-time snapshot; Binance force-order stream events are
sampled observations and are not a complete liquidation tape.
"""
from datetime import datetime, timedelta, timezone

import pandas as pd


def analyze_taker_flow(candles, lookback=20):
    result = {
        "state": "INSUFFICIENT_DATA", "delta_pct": None, "buy_ratio_pct": None,
        "latest_delta_pct": None, "observations": 0, "coverage": "0/0",
        "evidence": "Insufficient closed candles or taker-volume fields.",
    }
    if candles is None or candles.empty:
        return result
    required = {"volume", "taker_buy_base"}
    if not required.issubset(candles.columns):
        return result
    frame = candles.copy()
    if "close_time" in frame:
        close_time = pd.to_datetime(frame["close_time"], utc=True, errors="coerce")
        frame = frame.loc[close_time <= pd.Timestamp.now(tz="UTC")].copy()
    for col in ("volume", "taker_buy_base"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame.dropna(subset=["volume", "taker_buy_base"])
    frame = frame.loc[(frame["volume"] > 0) & (frame["taker_buy_base"] >= 0)]
    frame = frame.tail(max(1, int(lookback)))
    if frame.empty:
        return result
    total = float(frame["volume"].sum())
    buy = float(frame["taker_buy_base"].sum())
    if total <= 0 or buy > total * 1.000001:
        return result
    delta = (2.0 * buy - total) / total * 100.0
    latest = frame.iloc[-1]
    latest_delta = (2.0 * float(latest["taker_buy_base"]) - float(latest["volume"])) / float(latest["volume"]) * 100.0
    state = "BUY_AGGRESSOR_DOMINANT" if delta >= 10 else "SELL_AGGRESSOR_DOMINANT" if delta <= -10 else "BALANCED"
    return {
        "state": state, "delta_pct": delta, "buy_ratio_pct": buy / total * 100.0,
        "latest_delta_pct": latest_delta, "observations": len(frame),
        "coverage": f"{len(frame)}/{max(1, int(lookback))}",
        "evidence": f"{len(frame)} closed candles; estimated taker delta {delta:+.1f}% of base volume.",
    }


def analyze_order_book(depth, levels=10):
    result = {
        "state": "INSUFFICIENT_DATA", "imbalance_pct": None, "bid_notional": None,
        "ask_notional": None, "spread_bps": None, "levels": 0,
        "evidence": "Order-book snapshot unavailable.",
    }
    if not isinstance(depth, dict):
        return result
    try:
        bids = [(float(p), float(q)) for p, q in depth.get("bids", [])[:levels]]
        asks = [(float(p), float(q)) for p, q in depth.get("asks", [])[:levels]]
        bids = [(p, q) for p, q in bids if p > 0 and q > 0]
        asks = [(p, q) for p, q in asks if p > 0 and q > 0]
        if not bids or not asks:
            return result
        bid_value, ask_value = sum(p*q for p, q in bids), sum(p*q for p, q in asks)
        total = bid_value + ask_value
        if total <= 0:
            return result
        best_bid, best_ask = max(p for p, _ in bids), min(p for p, _ in asks)
        if best_ask <= best_bid:
            return result
        imbalance = (bid_value - ask_value) / total * 100.0
        state = "BID_DEPTH_HEAVIER" if imbalance >= 10 else "ASK_DEPTH_HEAVIER" if imbalance <= -10 else "BALANCED"
        return {
            "state": state, "imbalance_pct": imbalance, "bid_notional": bid_value,
            "ask_notional": ask_value, "spread_bps": (best_ask-best_bid) / ((best_ask+best_bid)/2) * 10000,
            "levels": min(len(bids), len(asks)),
            "evidence": f"Top {min(len(bids), len(asks))} levels: bid/ask notional imbalance {imbalance:+.1f}%.",
        }
    except (TypeError, ValueError, ZeroDivisionError):
        return result


def summarize_liquidations(events, minutes=15, now=None):
    now = now or datetime.now(timezone.utc)
    empty = {
        "state": "NO_OBSERVED_EVENTS", "count": 0, "long_usd": 0.0,
        "short_usd": 0.0, "net_usd": 0.0, "window_minutes": int(minutes),
        "evidence": "No liquidation events observed in the selected window.",
    }
    if events is None or events.empty:
        return empty
    frame = events.copy()
    frame["event_time"] = pd.to_datetime(frame["event_time"], utc=True, errors="coerce")
    cutoff = pd.Timestamp(now) - pd.Timedelta(minutes=int(minutes))
    frame = frame.loc[(frame["event_time"] >= cutoff) & (frame["event_time"] <= pd.Timestamp(now))]
    if frame.empty:
        return empty
    frame["notional_usd"] = pd.to_numeric(frame["notional_usd"], errors="coerce").fillna(0)
    # A forced SELL closes a long; a forced BUY closes a short.
    long_usd = float(frame.loc[frame["side"] == "SELL", "notional_usd"].sum())
    short_usd = float(frame.loc[frame["side"] == "BUY", "notional_usd"].sum())
    net = long_usd - short_usd
    state = "LONG_LIQUIDATIONS_DOMINANT" if net > max(short_usd, 1) * .25 else "SHORT_LIQUIDATIONS_DOMINANT" if net < -max(long_usd, 1) * .25 else "NO_CLEAR_SIDE"
    return {
        "state": state, "count": int(len(frame)), "long_usd": long_usd,
        "short_usd": short_usd, "net_usd": net, "window_minutes": int(minutes),
        "evidence": f"{len(frame)} observed force-order events; long closures ${long_usd:,.0f}, short closures ${short_usd:,.0f}.",
    }
