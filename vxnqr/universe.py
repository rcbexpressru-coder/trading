"""Helpers for selecting liquid, eligible USDT perpetual contracts."""
STABLE_BASES = {"USDT", "USDC", "BUSD", "TUSD", "FDUSD", "USDE", "DAI"}
LEVERAGED_SUFFIXES = ("UP", "DOWN", "BULL", "BEAR")


def select_usdt_perpetuals(exchange_info, tickers, *, limit=20, min_quote_volume=10_000_000,
                           pinned=("BTCUSDT", "ETHUSDT")):
    """Return pinned symbols plus the most liquid eligible USDT perpetuals."""
    eligible = {
        item.get("symbol"): item
        for item in exchange_info.get("symbols", [])
        if item.get("status") == "TRADING"
        and item.get("contractType") == "PERPETUAL"
        and item.get("quoteAsset") == "USDT"
        and item.get("symbol")
    }
    volumes = {}
    for ticker in tickers:
        symbol = ticker.get("symbol")
        if symbol not in eligible:
            continue
        info = eligible[symbol]
        base = info.get("baseAsset", "")
        if base in STABLE_BASES or base.endswith(LEVERAGED_SUFFIXES):
            continue
        try:
            quote_volume = float(ticker.get("quoteVolume", 0))
        except (TypeError, ValueError):
            continue
        if quote_volume >= min_quote_volume:
            volumes[symbol] = quote_volume
    ordered = sorted(volumes, key=lambda symbol: volumes[symbol], reverse=True)
    selected = []
    for symbol in pinned:
        if symbol in eligible and symbol not in selected:
            selected.append(symbol)
    for symbol in ordered:
        if symbol not in selected and len(selected) < max(limit, len(selected)):
            selected.append(symbol)
    return selected
