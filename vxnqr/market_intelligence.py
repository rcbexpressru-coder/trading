"""Read-only volume, relative-strength and futures-positioning context."""
from __future__ import annotations

import pandas as pd


def _closed_sorted(candles: pd.DataFrame) -> pd.DataFrame:
    if candles is None or candles.empty:
        return pd.DataFrame()
    data = candles.copy()
    if "close_time" in data.columns:
        close_time = pd.to_datetime(data["close_time"], utc=True, errors="coerce")
        data = data.loc[close_time.notna() & (close_time <= pd.Timestamp.now(tz="UTC"))].copy()
    if "open_time" in data.columns:
        data = data.sort_values("open_time")
    return data.reset_index(drop=True)


def analyze_volume_activity(candles: pd.DataFrame, lookback: int = 20) -> dict:
    """Compare the latest closed candle's volume with prior closed candles."""
    data = _closed_sorted(candles)
    if lookback < 5:
        raise ValueError("lookback must be at least 5")
    if len(data) < lookback + 1 or "volume" not in data:
        return {"state": "INSUFFICIENT_DATA", "multiple": None, "z_score": None, "volume": None}
    values = pd.to_numeric(data["volume"], errors="coerce")
    baseline = values.iloc[-lookback-1:-1].dropna()
    current = values.iloc[-1]
    if len(baseline) < lookback or pd.isna(current) or current < 0:
        return {"state": "INSUFFICIENT_DATA", "multiple": None, "z_score": None, "volume": None}
    median = float(baseline.median())
    mean = float(baseline.mean())
    std = float(baseline.std(ddof=0))
    if median <= 0:
        return {"state": "INSUFFICIENT_DATA", "multiple": None, "z_score": None, "volume": float(current)}
    multiple = float(current / median)
    z_score = float((current - mean) / std) if std > 0 else (0.0 if current == mean else None)
    if multiple >= 2.5 or (z_score is not None and z_score >= 3):
        state = "SPIKE"
    elif multiple >= 1.5:
        state = "ELEVATED"
    elif multiple <= 0.5:
        state = "QUIET"
    else:
        state = "NORMAL"
    return {"state": state, "multiple": round(multiple, 2),
            "z_score": round(z_score, 2) if z_score is not None else None,
            "volume": float(current)}


def relative_strength(candle_map: dict[str, pd.DataFrame], lookback: int = 24) -> dict:
    """Rank symbols by closed-candle percentage change over a common bar count."""
    if lookback < 1:
        raise ValueError("lookback must be positive")
    changes = {}
    for symbol, candles in candle_map.items():
        data = _closed_sorted(candles)
        if len(data) <= lookback or "close" not in data:
            changes[symbol] = None
            continue
        closes = pd.to_numeric(data["close"], errors="coerce")
        start, end = closes.iloc[-lookback-1], closes.iloc[-1]
        changes[symbol] = (float(end / start - 1) * 100
                           if pd.notna(start) and pd.notna(end) and start > 0 else None)
    valid = sorted(((s, v) for s, v in changes.items() if v is not None),
                   key=lambda item: item[1], reverse=True)
    count = len(valid)
    ranks = {symbol: index + 1 for index, (symbol, _) in enumerate(valid)}
    output = {}
    for symbol, change in changes.items():
        output[symbol] = {
            "change_pct": round(change, 3) if change is not None else None,
            "rank": ranks.get(symbol),
            "universe_percentile": round((count - ranks[symbol]) / (count - 1) * 100, 1)
            if count > 1 and symbol in ranks else (100.0 if count == 1 and symbol in ranks else None),
        }
    return output


def analyze_futures_positioning(
    candles: pd.DataFrame,
    open_interest: pd.DataFrame,
    funding_rate: float | None,
    lookback: int = 24,
) -> dict:
    """Describe price/OI participation and funding bias without inferring trader intent."""
    price = _closed_sorted(candles)
    oi = open_interest.copy() if open_interest is not None else pd.DataFrame()
    if not price.empty and len(price) > lookback and "close" in price:
        closes = pd.to_numeric(price["close"], errors="coerce")
        start, end = closes.iloc[-lookback-1], closes.iloc[-1]
        price_change = float((end / start - 1) * 100) if pd.notna(start) and pd.notna(end) and start > 0 else None
    else:
        price_change = None

    oi_change = None
    oi_values = None
    for oi_column in ("sum_open_interest_value", "sum_open_interest"):
        if oi_column in oi:
            candidate = pd.to_numeric(oi[oi_column], errors="coerce").dropna()
            if len(candidate) > lookback:
                oi_values = candidate
                break
    if oi_values is not None and oi_values.iloc[-lookback-1] > 0:
        oi_change = float((oi_values.iloc[-1] / oi_values.iloc[-lookback-1] - 1) * 100)

    if price_change is None or oi_change is None:
        participation = "INSUFFICIENT_DATA"
    elif price_change >= 0.25 and oi_change >= 1:
        participation = "PRICE_UP_OI_UP"
    elif price_change <= -0.25 and oi_change >= 1:
        participation = "PRICE_DOWN_OI_UP"
    elif price_change >= 0.25 and oi_change <= -1:
        participation = "PRICE_UP_OI_DOWN"
    elif price_change <= -0.25 and oi_change <= -1:
        participation = "PRICE_DOWN_OI_DOWN"
    else:
        participation = "MIXED_OR_FLAT"

    if funding_rate is None or pd.isna(funding_rate):
        funding_bias = "UNAVAILABLE"
    elif funding_rate > 0:
        funding_bias = "POSITIVE"
    elif funding_rate < 0:
        funding_bias = "NEGATIVE"
    else:
        funding_bias = "NEAR_ZERO"

    return {
        "price_change_pct": round(price_change, 3) if price_change is not None else None,
        "open_interest_change_pct": round(oi_change, 3) if oi_change is not None else None,
        "participation": participation,
        "funding_bias": funding_bias,
        "funding_rate": float(funding_rate) if funding_rate is not None else None,
    }
