import asyncio
import aiohttp
import pandas as pd

COLUMNS = ["open_time","open","high","low","close","volume","close_time",
           "quote_volume","trade_count","taker_buy_base","taker_buy_quote","ignore"]


class PublicFuturesClient:
    """Read-only public data client; intentionally has no account/order methods."""
    def __init__(self, base_url, timeout=15):
        self.base_url = base_url.rstrip("/")
        self.timeout = aiohttp.ClientTimeout(total=timeout)
        self.session = None

    async def __aenter__(self):
        self.session = aiohttp.ClientSession(timeout=self.timeout)
        return self

    async def __aexit__(self, *args):
        if self.session:
            await self.session.close()

    async def get(self, path, params=None):
        for attempt in range(4):
            try:
                async with self.session.get(self.base_url + path, params=params) as r:
                    if r.status in (418, 429):
                        await asyncio.sleep(min(int(r.headers.get("Retry-After", "2")), 30))
                        continue
                    r.raise_for_status()
                    return await r.json()
            except (aiohttp.ClientError, asyncio.TimeoutError):
                if attempt == 3:
                    raise
                await asyncio.sleep(1.5 ** attempt)
        raise RuntimeError(f"Request failed: {path}")

    async def exchange_info(self):
        """Return public exchange metadata used to filter eligible contracts."""
        return await self.get("/fapi/v1/exchangeInfo")

    async def ticker_24h(self):
        """Return public 24-hour ticker statistics for all futures symbols."""
        return await self.get("/fapi/v1/ticker/24hr")

    async def klines(self, symbol, interval, limit=300):
        raw = await self.get("/fapi/v1/klines",
                             {"symbol": symbol, "interval": interval, "limit": limit})
        df = pd.DataFrame(raw, columns=COLUMNS)
        if df.empty:
            return df
        df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
        df["close_time"] = pd.to_datetime(df["close_time"], unit="ms", utc=True)
        for c in ["open","high","low","close","volume","quote_volume",
                  "taker_buy_base","taker_buy_quote"]:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df["trade_count"] = pd.to_numeric(df["trade_count"], errors="coerce")
        df["symbol"], df["timeframe"] = symbol, interval
        return df.dropna(subset=["open","high","low","close","volume"])

    async def premium(self, symbol):
        return await self.get("/fapi/v1/premiumIndex", {"symbol": symbol})

    async def depth(self, symbol):
        return await self.get("/fapi/v1/depth", {"symbol": symbol, "limit": 20})

    async def open_interest(self, symbol):
        """Return the current public futures open-interest snapshot."""
        return await self.get("/fapi/v1/openInterest", {"symbol": symbol})

    async def funding_rate_history(self, symbol, limit=500):
        """Return recent public funding-rate records (maximum 1000)."""
        return await self.get(
            "/fapi/v1/fundingRate", {"symbol": symbol, "limit": min(max(int(limit), 1), 1000)}
        )

    async def open_interest_history(self, symbol, period="1h", limit=500):
        """Return public open-interest statistics; Binance exposes only the latest month."""
        allowed = {"5m", "15m", "30m", "1h", "2h", "4h", "6h", "12h", "1d"}
        if period not in allowed:
            raise ValueError(f"Unsupported open-interest period: {period}")
        return await self.get(
            "/futures/data/openInterestHist",
            {"symbol": symbol, "period": period, "limit": min(max(int(limit), 1), 500)},
        )
