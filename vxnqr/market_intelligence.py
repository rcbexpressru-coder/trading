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



def analyze_funding_activity(funding_history: pd.DataFrame, lookback: int = 20, min_observations: int = 8) -> dict:
    """Detect latest funding-rate deviations against prior settlements using robust median/MAD."""
    empty = {"state": "INSUFFICIENT_DATA", "current_rate": None, "baseline_median": None, "change_bps": None, "robust_z": None, "observations": 0}
    if lookback < 5 or min_observations < 5 or min_observations > lookback:
        raise ValueError("lookback must be >= 5 and min_observations between 5 and lookback")
    if funding_history is None or funding_history.empty or "funding_rate" not in funding_history:
        return empty
    data = funding_history.copy()
    if "funding_time" in data:
        times = pd.to_datetime(data["funding_time"], utc=True, errors="coerce")
        data = data.loc[times.notna()].copy()
        data["_funding_time"] = times.loc[data.index]
        data = data.sort_values("_funding_time")
    rates = pd.to_numeric(data["funding_rate"], errors="coerce").dropna()
    if len(rates) < min_observations + 1:
        return {**empty, "observations": int(len(rates))}
    baseline = rates.iloc[-lookback-1:-1].tail(lookback)
    if len(baseline) < min_observations:
        return {**empty, "observations": int(len(baseline))}
    current, median = float(rates.iloc[-1]), float(baseline.median())
    mad = float((baseline - median).abs().median())
    delta, robust_sigma = current - median, 1.4826 * mad
    robust_z = abs(delta) / robust_sigma if robust_sigma > 0 else (float("inf") if delta else 0.0)
    delta_bps = abs(delta) * 10000
    state = "SPIKE" if delta_bps >= max(1.0, 3.0 * robust_sigma * 10000) else "ELEVATED" if delta_bps >= max(0.5, 2.0 * robust_sigma * 10000) else "NORMAL"
    return {"state": state, "current_rate": current, "baseline_median": median, "change_bps": round(delta * 10000, 3), "robust_z": round(robust_z, 2) if pd.notna(robust_z) and robust_z != float("inf") else None, "observations": int(len(baseline))}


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


def _true_range(data: pd.DataFrame) -> pd.Series:
    high = pd.to_numeric(data["high"], errors="coerce")
    low = pd.to_numeric(data["low"], errors="coerce")
    close = pd.to_numeric(data["close"], errors="coerce")
    previous = close.shift(1)
    return pd.concat(
        [(high - low), (high - previous).abs(), (low - previous).abs()], axis=1
    ).max(axis=1)


def analyze_volatility(candles: pd.DataFrame, period: int = 14, lookback: int = 100) -> dict:
    """Measure ATR/close and rank it against the symbol's own recent history."""
    data = _closed_sorted(candles)
    empty = {"state": "INSUFFICIENT_DATA", "natr_pct": None, "percentile": None}
    if period < 2 or lookback < 20:
        raise ValueError("period must be >= 2 and lookback must be >= 20")
    if len(data) < period + lookback + 1 or not {"high", "low", "close"}.issubset(data.columns):
        return empty
    close = pd.to_numeric(data["close"], errors="coerce")
    atr = _true_range(data).rolling(period, min_periods=period).mean()
    natr = (atr / close.replace(0, pd.NA)) * 100
    history = natr.iloc[-lookback-1:-1].dropna()
    current = natr.iloc[-1]
    if len(history) < max(20, int(lookback * 0.8)) or pd.isna(current):
        return empty
    percentile = float((history <= current).mean() * 100)
    state = "HIGH" if percentile >= 80 else "LOW" if percentile <= 20 else "NORMAL"
    return {"state": state, "natr_pct": round(float(current), 3),
            "percentile": round(percentile, 1)}


def _adx(data: pd.DataFrame, period: int = 14) -> pd.Series:
    high = pd.to_numeric(data["high"], errors="coerce")
    low = pd.to_numeric(data["low"], errors="coerce")
    close = pd.to_numeric(data["close"], errors="coerce")
    up = high.diff()
    down = -low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0.0)
    minus_dm = down.where((down > up) & (down > 0), 0.0)
    tr = _true_range(data)
    atr = tr.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    plus_di = 100 * plus_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean() / atr.replace(0, pd.NA)
    minus_di = 100 * minus_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean() / atr.replace(0, pd.NA)
    denominator = (plus_di + minus_di).replace(0, pd.NA)
    dx = 100 * (plus_di - minus_di).abs() / denominator
    return dx.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()


def detect_market_regime(candles: pd.DataFrame, period: int = 14) -> dict:
    """Classify trend/range and volatility regime using closed candles only."""
    data = _closed_sorted(candles)
    empty = {"regime": "INSUFFICIENT_DATA", "adx": None, "direction": "UNKNOWN"}
    if period < 2:
        raise ValueError("period must be >= 2")
    if len(data) < max(2 * period + 5, 40) or not {"high", "low", "close"}.issubset(data.columns):
        return empty
    adx_values = _adx(data, period)
    adx_value = adx_values.iloc[-1]
    volatility = analyze_volatility(data, period=period, lookback=min(100, max(20, len(data) - period - 1)))
    if pd.isna(adx_value) or volatility["state"] == "INSUFFICIENT_DATA":
        return empty
    close = pd.to_numeric(data["close"], errors="coerce")
    direction = "UP" if close.iloc[-1] > close.iloc[-min(21, len(close))] else (
        "DOWN" if close.iloc[-1] < close.iloc[-min(21, len(close))] else "FLAT"
    )
    trending = float(adx_value) >= 25
    if volatility["state"] == "HIGH":
        regime = "HIGH_VOLATILITY_TRENDING" if trending else "HIGH_VOLATILITY_RANGE"
    else:
        regime = ("TRENDING_" + direction) if trending and direction != "FLAT" else (
            "TRENDING" if trending else "RANGING"
        )
    return {"regime": regime, "adx": round(float(adx_value), 2),
            "direction": direction, "volatility_state": volatility["state"],
            "volatility_percentile": volatility["percentile"]}


def analyze_liquidity(snapshot: dict | pd.Series | None, history: pd.DataFrame | None = None) -> dict:
    """Measure quoted spread and top-book notional, including deterioration versus own history."""
    empty = {"state": "INSUFFICIENT_DATA", "spread_bps": None, "top_book_notional": None,
             "spread_multiple": None, "depth_multiple": None, "deterioration": False}
    if snapshot is None:
        snapshot = {}
    if hasattr(snapshot, "to_dict"):
        snapshot = snapshot.to_dict()
    try:
        bid, ask = float(snapshot.get("best_bid")), float(snapshot.get("best_ask"))
        mark = float(snapshot.get("mark_price"))
        bid_qty, ask_qty = float(snapshot.get("bid_qty")), float(snapshot.get("ask_qty"))
    except (TypeError, ValueError):
        return empty
    if not all(pd.notna(v) for v in (bid, ask, mark, bid_qty, ask_qty)):
        return empty
    if min(bid, ask, mark) <= 0 or ask < bid or min(bid_qty, ask_qty) < 0:
        return {**empty, "state": "INVALID_BOOK"}
    spread_bps = (ask - bid) / mark * 10000
    notional = bid * bid_qty + ask * ask_qty
    spread_multiple = depth_multiple = None
    deteriorating = False
    if history is not None and not history.empty:
        prior = history.copy()
        if "captured_at" in prior:
            prior = prior.sort_values("captured_at")
        # The caller's history includes the latest snapshot passed separately.
        if len(prior) > 0:
            prior = prior.iloc[:-1]
        required = {"best_bid", "best_ask", "mark_price", "bid_qty", "ask_qty"}
        if required.issubset(prior.columns):
            values = prior[list(required)].apply(pd.to_numeric, errors="coerce")
            valid = (
                (values["best_bid"] > 0) & (values["best_ask"] >= values["best_bid"])
                & (values["mark_price"] > 0) & (values["bid_qty"] >= 0) & (values["ask_qty"] >= 0)
            )
            values = values.loc[valid].tail(50)
            prior_spreads = ((values["best_ask"] - values["best_bid"]) / values["mark_price"] * 10000)
            prior_depth = values["best_bid"] * values["bid_qty"] + values["best_ask"] * values["ask_qty"]
            if len(prior_spreads) >= 10:
                spread_median = float(prior_spreads.median())
                depth_median = float(prior_depth.median())
                spread_multiple = spread_bps / spread_median if spread_median > 0 else None
                depth_multiple = notional / depth_median if depth_median > 0 else None
                spread_widening = spread_bps >= max(5.0, spread_median + 2.0) and spread_multiple is not None and spread_multiple >= 2.0
                depth_thinning = depth_multiple is not None and depth_multiple <= 0.5
                deteriorating = bool(spread_widening or depth_thinning)
    if spread_bps >= 20:
        state = "WIDE"
    elif deteriorating:
        state = "DETERIORATING"
    elif spread_bps >= 5:
        state = "MODERATE"
    else:
        state = "TIGHT"
    return {
        "state": state, "spread_bps": round(spread_bps, 2),
        "top_book_notional": round(notional, 2),
        "spread_multiple": round(spread_multiple, 2) if spread_multiple is not None else None,
        "depth_multiple": round(depth_multiple, 2) if depth_multiple is not None else None,
        "deterioration": deteriorating,
    }


def calculate_correlation_matrix(
    candle_map: dict[str, pd.DataFrame],
    lookback: int = 100,
    min_observations: int = 30,
) -> pd.DataFrame:
    """Return pairwise Pearson correlations of aligned closed-candle returns."""
    if lookback < 2 or min_observations < 2 or min_observations > lookback:
        raise ValueError("lookback and min_observations must be >= 2, with min_observations <= lookback")
    returns = {}
    for symbol, candles in candle_map.items():
        data = _closed_sorted(candles)
        if data.empty or "close" not in data:
            continue
        close = pd.to_numeric(data["close"], errors="coerce")
        if "open_time" in data:
            index = pd.to_datetime(data["open_time"], utc=True, errors="coerce")
        else:
            index = data.index
        series = pd.Series(close.to_numpy(), index=index, name=symbol)
        series = series[~series.index.isna()]
        series = series[~series.index.duplicated(keep="last")].sort_index()
        returns[symbol] = series.pct_change(fill_method=None).dropna().tail(lookback)
    if not returns:
        return pd.DataFrame()
    aligned = pd.concat(returns.values(), axis=1, join="outer").dropna(how="all")
    if aligned.empty:
        return pd.DataFrame(columns=list(returns))
    return aligned.corr(method="pearson", min_periods=min_observations)


def summarize_market_breadth(candle_map: dict[str, pd.DataFrame], period: int = 14) -> dict:
    """Count tracked symbols in directional trend, range, or insufficient-data buckets."""
    counts = {"TRENDING_UP": 0, "TRENDING_DOWN": 0, "RANGING": 0, "INSUFFICIENT_DATA": 0}
    for candles in candle_map.values():
        result = detect_market_regime(candles, period=period)
        if result["regime"] == "INSUFFICIENT_DATA":
            counts["INSUFFICIENT_DATA"] += 1
        elif result["regime"] in {"TRENDING_UP", "TRENDING_DOWN", "HIGH_VOLATILITY_TRENDING"}:
            if result["direction"] == "UP":
                counts["TRENDING_UP"] += 1
            elif result["direction"] == "DOWN":
                counts["TRENDING_DOWN"] += 1
            else:
                counts["RANGING"] += 1
        else:
            counts["RANGING"] += 1
    total = len(candle_map)
    eligible = total - counts["INSUFFICIENT_DATA"]
    percentages = {
        key: round(value / eligible * 100, 1) if eligible else None
        for key, value in counts.items() if key != "INSUFFICIENT_DATA"
    }
    return {
        "counts": counts,
        "percentages": percentages,
        "symbols_total": total,
        "symbols_eligible": eligible,
    }
