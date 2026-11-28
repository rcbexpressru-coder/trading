"""Auction and price-location analytics from closed OHLCV candles.

Volume profile allocates each candle's volume to its typical-price bin; it is
an OHLCV approximation, not exchange trade-by-trade volume-at-price data.
"""
from __future__ import annotations

import pandas as pd


def _closed_ohlcv(candles: pd.DataFrame) -> pd.DataFrame:
    required = {"open", "high", "low", "close", "volume"}
    if candles is None or candles.empty or not required.issubset(candles.columns):
        return pd.DataFrame(columns=sorted(required))
    data = candles.copy()
    if "close_time" in data:
        close_time = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
        data = data.loc[close_time.notna() & (close_time <= pd.Timestamp.now(tz="UTC"))].copy()
    for col in required:
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=list(required))
    data = data.loc[
        (data["low"] > 0) & (data["high"] >= data[["open", "close", "low"]].max(axis=1))
        & (data["low"] <= data[["open", "close", "high"]].min(axis=1))
        & (data["volume"] >= 0)
    ]
    if "open_time" in data:
        data["_time"] = pd.to_datetime(data["open_time"], utc=True, errors="coerce")
        data = data.dropna(subset=["_time"]).sort_values("_time").drop_duplicates("_time", keep="last")
    return data.reset_index(drop=True)


def calculate_rolling_vwap(candles: pd.DataFrame, window: int = 100) -> dict:
    """Return rolling VWAP and latest close/VWAP distance using closed candles."""
    if window < 1:
        raise ValueError("window must be positive")
    data = _closed_ohlcv(candles).tail(window).copy()
    if data.empty:
        return {"state": "INSUFFICIENT_DATA", "vwap": None, "close": None,
                "distance_pct": None, "observations": 0}
    total_volume = float(data["volume"].sum())
    if total_volume <= 0:
        return {"state": "ZERO_VOLUME", "vwap": None, "close": float(data["close"].iloc[-1]),
                "distance_pct": None, "observations": len(data)}
    typical = (data["high"] + data["low"] + data["close"]) / 3
    vwap = float((typical * data["volume"]).sum() / total_volume)
    close = float(data["close"].iloc[-1])
    return {"state": "READY", "vwap": vwap, "close": close,
            "distance_pct": (close / vwap - 1) * 100, "observations": len(data)}


def calculate_volume_profile(
    candles: pd.DataFrame, bins: int = 30
) -> dict:
    """Approximate volume-at-price from candle typical price; return POC and 70% value area."""
    if not isinstance(bins, int) or bins < 5 or bins > 200:
        raise ValueError("bins must be an integer between 5 and 200")
    data = _closed_ohlcv(candles)
    empty = {"state": "INSUFFICIENT_DATA", "poc": None, "value_area_low": None,
             "value_area_high": None, "total_volume": 0.0, "bins": []}
    if len(data) < 5 or float(data["volume"].sum()) <= 0:
        return empty
    typical = (data["high"] + data["low"] + data["close"]) / 3
    low = float(data["low"].min())
    high = float(data["high"].max())
    if high <= low:
        return empty
    width = (high - low) / bins
    profile = [0.0] * bins
    for price, volume in zip(typical, data["volume"]):
        idx = min(bins - 1, max(0, int((float(price) - low) / width)))
        profile[idx] += float(volume)
    total = sum(profile)
    poc_idx = max(range(bins), key=lambda i: profile[i])
    selected = {poc_idx}
    accumulated = profile[poc_idx]
    left, right = poc_idx - 1, poc_idx + 1
    target = total * 0.70
    while accumulated < target and (left >= 0 or right < bins):
        left_vol = profile[left] if left >= 0 else -1.0
        right_vol = profile[right] if right < bins else -1.0
        if right_vol > left_vol:
            selected.add(right); accumulated += profile[right]; right += 1
        else:
            selected.add(left); accumulated += profile[left]; left -= 1
    rows = []
    for i, volume in enumerate(profile):
        rows.append({"price_low": low + i * width, "price_high": low + (i + 1) * width,
                     "volume": volume, "volume_pct": volume / total * 100})
    return {
        "state": "READY", "poc": low + (poc_idx + 0.5) * width,
        "value_area_low": low + min(selected) * width,
        "value_area_high": low + (max(selected) + 1) * width,
        "total_volume": total, "bins": rows,
        "value_area_volume_pct": accumulated / total * 100,
        "observations": len(data),
    }


def identify_price_zones(
    candles: pd.DataFrame, tolerance_pct: float = 0.25, min_touches: int = 2,
    max_pivots: int = 120,
) -> dict:
    """Cluster confirmed swing highs/lows into reaction zones and repeated-level pools."""
    if not 0 < tolerance_pct <= 5:
        raise ValueError("tolerance_pct must be in (0, 5]")
    if min_touches < 1 or max_pivots < 2:
        raise ValueError("min_touches and max_pivots must be positive")
    data = _closed_ohlcv(candles)
    required = {"swing_high", "swing_low"}
    empty = {"state": "INSUFFICIENT_SWINGS", "zones": [], "current_price": None}
    if not required.issubset(data.columns) or data.empty:
        return empty
    current = float(data["close"].iloc[-1])
    pivots = []
    for _, row in data.tail(max_pivots).iterrows():
        for col, kind in (("swing_low", "SUPPORT"), ("swing_high", "RESISTANCE")):
            value = pd.to_numeric(pd.Series([row.get(col)]), errors="coerce").iloc[0]
            if pd.notna(value) and float(value) > 0:
                pivots.append({"price": float(value), "kind": kind})
    zones = []
    for kind in ("SUPPORT", "RESISTANCE"):
        values = sorted(x["price"] for x in pivots if x["kind"] == kind)
        clusters = []
        for value in values:
            if not clusters or abs(value - sum(clusters[-1]) / len(clusters[-1])) / (sum(clusters[-1]) / len(clusters[-1])) * 100 > tolerance_pct:
                clusters.append([value])
            else:
                clusters[-1].append(value)
        for cluster in clusters:
            if len(cluster) < min_touches:
                continue
            center = float(sum(cluster) / len(cluster))
            zones.append({
                "type": kind, "low": min(cluster), "high": max(cluster),
                "mid": center, "touches": len(cluster),
                "distance_pct": (center / current - 1) * 100,
                "liquidity_pool": len(cluster) >= 2,
            })
    zones.sort(key=lambda z: abs(z["distance_pct"]))
    return {"state": "READY" if zones else "NO_CLUSTERS",
            "zones": zones[:20], "current_price": current,
            "pivots_used": len(pivots)}
