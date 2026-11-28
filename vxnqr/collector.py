import argparse
import asyncio
import logging
from .config import SETTINGS
from .exchange import PublicFuturesClient
from .storage import MarketStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("vxnqr")

async def collect_once(symbols=None, timeframes=None):
    symbols, timeframes = symbols or SETTINGS.symbols, timeframes or SETTINGS.timeframes
    store = MarketStore(SETTINGS.db_path)
    async with PublicFuturesClient(SETTINGS.base_url, SETTINGS.http_timeout) as api:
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
            await asyncio.sleep(.3)

async def loop():
    while True:
        await collect_once()
        await asyncio.sleep(SETTINGS.poll_seconds)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--symbols", nargs="+")
    p.add_argument("--timeframes", nargs="+")
    p.add_argument("--loop", action="store_true")
    a = p.parse_args()
    if a.loop and (a.symbols or a.timeframes):
        p.error("--loop uses .env defaults; do not pass overrides")
    asyncio.run(loop() if a.loop else collect_once(a.symbols, a.timeframes))

if __name__ == "__main__":
    main()
