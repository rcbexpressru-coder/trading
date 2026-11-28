"""Stage 11: cross-asset market transmission and rotation diagnostics.

Rolling correlations and beta describe historical co-movement, not causality,
capital flows, or reliable lead/lag relationships.
"""
import pandas as pd


def analyze_market_transmission(candles_by_symbol, benchmark="BTCUSDT", lookback=72, return_bars=24, min_observations=30):
    series = {}
    for symbol, candles in (candles_by_symbol or {}).items():
        if candles is None or candles.empty or not {"close_time", "close"}.issubset(candles.columns):
            continue
        frame = candles[["close_time", "close"]].copy()
        frame["close_time"] = pd.to_datetime(frame["close_time"], utc=True, errors="coerce")
        frame["close"] = pd.to_numeric(frame["close"], errors="coerce")
        frame = frame.dropna().drop_duplicates("close_time").sort_values("close_time")
        frame = frame.loc[frame["close_time"] <= pd.Timestamp.now(tz="UTC")]
        if len(frame) >= min_observations + 1:
            series[symbol] = frame.set_index("close_time")["close"]
    if benchmark not in series:
        return pd.DataFrame(), {"state": "BENCHMARK_UNAVAILABLE", "eligible": 0, "high_correlation": 0, "divergent": 0}
    prices = pd.concat(series, axis=1).sort_index()
    returns = prices.pct_change(fill_method=None)
    benchmark_returns = returns[benchmark]
    rows = []
    for symbol in prices.columns:
        pair = pd.concat([returns[symbol], benchmark_returns], axis=1).dropna().tail(max(int(lookback), int(min_observations)))
        pair.columns = ["asset", "benchmark"]
        observations = len(pair)
        if observations < min_observations:
            continue
        variance = float(pair["benchmark"].var())
        correlation = float(pair["asset"].corr(pair["benchmark"])) if pair["asset"].std() > 0 and pair["benchmark"].std() > 0 else None
        beta = float(pair["asset"].cov(pair["benchmark"]) / variance) if variance > 0 else None
        aligned_prices = prices[[symbol, benchmark]].dropna()
        if len(aligned_prices) > return_bars:
            asset_return = float((aligned_prices[symbol].iloc[-1] / aligned_prices[symbol].iloc[-return_bars-1] - 1) * 100)
            benchmark_return = float((aligned_prices[benchmark].iloc[-1] / aligned_prices[benchmark].iloc[-return_bars-1] - 1) * 100)
        else:
            asset_return = benchmark_return = None
        relative = asset_return - benchmark_return if asset_return is not None and benchmark_return is not None else None
        if symbol == benchmark:
            relationship = "BENCHMARK"
        elif correlation is None:
            relationship = "INSUFFICIENT_VARIANCE"
        elif correlation <= -0.30:
            relationship = "NEGATIVE_CORRELATION"
        elif correlation >= 0.75:
            relationship = "HIGH_CORRELATION"
        elif relative is not None and abs(relative) >= 5:
            relationship = "RELATIVE_DIVERGENCE"
        else:
            relationship = "LOW_OR_MODERATE_CORRELATION"
        rows.append({
            "Symbol": symbol, "Relationship to benchmark": relationship,
            "Rolling correlation": correlation, "Rolling beta": beta,
            "Asset return %": asset_return, "BTC return %": benchmark_return if symbol != benchmark else None,
            "Relative return vs BTC %": relative, "Aligned observations": observations,
        })
    frame = pd.DataFrame(rows)
    if not frame.empty:
        frame = frame.sort_values("Relative return vs BTC %", ascending=False, na_position="last")
    summary = {
        "state": "READY", "eligible": len(frame),
        "high_correlation": int((frame.get("Relationship to benchmark", pd.Series(dtype=str)) == "HIGH_CORRELATION").sum()),
        "divergent": int((frame.get("Relationship to benchmark", pd.Series(dtype=str)) == "RELATIVE_DIVERGENCE").sum()),
        "negative_correlation": int((frame.get("Relationship to benchmark", pd.Series(dtype=str)) == "NEGATIVE_CORRELATION").sum()),
    }
    return frame, summary
