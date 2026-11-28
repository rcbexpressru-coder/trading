import argparse
import asyncio
import logging
import time
import json
import aiohttp

from .config import SETTINGS
from .exchange import PublicFuturesClient
from .storage import MarketStore
from .memory import build_memory_record
from .shadow import build_shadow_record
from .universe import select_usdt_perpetuals

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("vxnqr")


async def collect_once(symbols=None, timeframes=None, include_historical=True):
    timeframes = timeframes or SETTINGS.timeframes
    store = MarketStore(SETTINGS.db_path)
    async with PublicFuturesClient(SETTINGS.base_url, SETTINGS.http_timeout) as api:
        if symbols is None:
            try:
                exchange_info, tickers = await asyncio.gather(api.exchange_info(), api.ticker_24h())
                symbols = select_usdt_perpetuals(
                    exchange_info, tickers, limit=SETTINGS.max_symbols,
                    min_quote_volume=SETTINGS.min_quote_volume, pinned=SETTINGS.symbols,
                )
                log.info("Discovered %d eligible liquid USDT perpetuals", len(symbols))
            except Exception:
                log.exception("Universe discovery failed; falling back to configured symbols")
                symbols = SETTINGS.symbols
        for symbol in symbols:
            for tf in timeframes:
                try:
                    df = await api.klines(symbol, tf, SETTINGS.kline_limit)
                    store.save_candles(df)
                    log.info("%s %s stored %d candles", symbol, tf, len(df))
                except Exception:
                    log.exception("Kline fetch failed: %s %s", symbol, tf)
                await asyncio.sleep(.2)
            try:
                premium, depth, open_interest = await asyncio.gather(
                    api.premium(symbol), api.depth(symbol), api.open_interest(symbol)
                )
                store.save_snapshot(symbol, premium, depth, open_interest)
                log.info("%s mark/funding/depth/open-interest snapshot stored", symbol)
            except Exception:
                log.exception("Snapshot fetch failed: %s", symbol)
            if include_historical:
                try:
                    funding, oi_history = await asyncio.gather(
                        api.funding_rate_history(symbol, limit=500),
                        api.open_interest_history(symbol, period="1h", limit=500),
                        return_exceptions=True,
                    )
                    if isinstance(funding, Exception):
                        log.warning("%s funding history unavailable: %s", symbol, funding)
                    else:
                        store.save_funding_rates(funding)
                        log.info("%s stored %d funding observations", symbol, len(funding))
                    if isinstance(oi_history, Exception):
                        log.warning("%s open-interest history unavailable: %s", symbol, oi_history)
                    else:
                        store.save_open_interest_history(oi_history, period="1h")
                        log.info("%s stored %d hourly open-interest observations", symbol, len(oi_history))
                except Exception:
                    log.exception("Historical futures data failed: %s", symbol)
            try:
                hourly = store.candles(symbol, "1h", 1000)
                memory_record = build_memory_record(hourly, symbol, "1h")
                if memory_record:
                    store.save_intelligence_memory(memory_record)
                    shadow_record = build_shadow_record(memory_record)
                    if shadow_record:
                        store.save_shadow_observation(shadow_record)
                    log.info("%s closed-candle memory and shadow ledger updated", symbol)
            except Exception:
                log.exception("Intelligence memory update failed: %s", symbol)
            await asyncio.sleep(.3)


async def liquidation_stream():
    """Capture Binance's sampled all-market force-order stream (not a full tape)."""
    store = MarketStore(SETTINGS.db_path)
    url = "wss://fstream.binance.com/ws/!forceOrder@arr"
    while True:
        try:
            timeout = aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=None)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.ws_connect(url, heartbeat=30, receive_timeout=None) as ws:
                    log.info("Connected to public all-market liquidation stream")
                    async for message in ws:
                        if message.type == aiohttp.WSMsgType.TEXT:
                            payload = json.loads(message.data)
                            records = payload if isinstance(payload, list) else [payload.get("data", payload)]
                            for record in records:
                                if record.get("e") == "forceOrder":
                                    store.save_liquidation_event(record)
                        elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Liquidation stream disconnected; reconnecting")
        await asyncio.sleep(5)


async def loop():
    last_history_fetch = 0.0
    while True:
        history_due = time.monotonic() - last_history_fetch >= SETTINGS.history_refresh_seconds
        await collect_once(include_historical=history_due)
        if history_due:
            last_history_fetch = time.monotonic()
        await asyncio.sleep(SETTINGS.poll_seconds)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--symbols", nargs="+")
    p.add_argument("--timeframes", nargs="+")
    p.add_argument("--loop", action="store_true")
    a = p.parse_args()
    if a.loop and (a.symbols or a.timeframes):
        p.error("--loop uses automatic universe and .env defaults; do not pass overrides")
    if a.loop:
        async def run_services():
            await asyncio.gather(loop(), liquidation_stream())
        asyncio.run(run_services())
    else:
        asyncio.run(collect_once(a.symbols, a.timeframes))


if __name__ == "__main__":
    main()
