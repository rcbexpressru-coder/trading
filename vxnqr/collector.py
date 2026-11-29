import argparse
import asyncio
import logging
import time
import json
import aiohttp
import pandas as pd

from .config import SETTINGS
from .exchange import PublicFuturesClient
from .storage import MarketStore
from .memory import build_memory_record
from .shadow import build_shadow_record
from .snapshots import build_intelligence_snapshot
from .evidence import build_evidence_bundle
from .universe import select_usdt_perpetuals

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("vxnqr")


async def _track(store, source, awaitable, symbol=None, timeframe=None):
    started = time.monotonic()
    try:
        result = await awaitable
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        store.record_collector_health("collector", source, "ERROR", (time.monotonic()-started)*1000, symbol, timeframe, f"{type(exc).__name__}: {exc}")
        raise
    store.record_collector_health("collector", source, "OK", (time.monotonic()-started)*1000, symbol, timeframe, "")
    return result



async def collect_once(symbols=None, timeframes=None, include_historical=True):
    timeframes = timeframes or SETTINGS.timeframes
    store = MarketStore(SETTINGS.db_path)
    async with PublicFuturesClient(SETTINGS.base_url, SETTINGS.http_timeout) as api:
        if symbols is None:
            try:
                exchange_info, tickers = await asyncio.gather(
                    _track(store, "universe_discovery", api.exchange_info()),
                    _track(store, "universe_discovery", api.ticker_24h()),
                )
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
                    df = await _track(store, "klines", api.klines(symbol, tf, SETTINGS.kline_limit), symbol, tf)
                    store.save_candles(df)
                    log.info("%s %s stored %d candles", symbol, tf, len(df))
                except Exception:
                    log.exception("Kline fetch failed: %s %s", symbol, tf)
                await asyncio.sleep(.2)
            try:
                premium, depth, open_interest = await asyncio.gather(
                    _track(store, "market_snapshot", api.premium(symbol), symbol),
                    _track(store, "market_snapshot", api.depth(symbol), symbol),
                    _track(store, "market_snapshot", api.open_interest(symbol), symbol),
                )
                store.save_snapshot(symbol, premium, depth, open_interest)
                log.info("%s mark/funding/depth/open-interest snapshot stored", symbol)
            except Exception:
                log.exception("Snapshot fetch failed: %s", symbol)
            if include_historical:
                try:
                    funding, oi_history = await asyncio.gather(
                        _track(store, "funding_history", api.funding_rate_history(symbol, limit=500), symbol),
                        _track(store, "open_interest_history", api.open_interest_history(symbol, period="1h", limit=500), symbol),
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
                    store.record_collector_health("collector", "intelligence_persistence", "OK", 0, symbol, "1h")
                    shadow_record = build_shadow_record(memory_record)
                    if shadow_record:
                        store.save_shadow_observation(shadow_record)
                    market_context = {}
                    latest = store.snapshots()
                    if not latest.empty:
                        quote = latest.loc[latest["symbol"] == symbol]
                        if not quote.empty:
                            row = quote.iloc[-1]
                            market_context["quote_snapshot"] = {
                                key: (None if pd.isna(row.get(key)) else float(row.get(key)))
                                for key in ("mark_price","index_price","funding_rate","best_bid","best_ask","bid_qty","ask_qty","open_interest","basis_bps")
                            }
                    funding_frame = store.funding_history(symbol, 1)
                    if not funding_frame.empty:
                        market_context["latest_funding_observation"] = {
                            "funding_time": str(funding_frame.iloc[-1]["funding_time"]),
                            "funding_rate": float(funding_frame.iloc[-1]["funding_rate"])
                        }
                    oi_frame = store.open_interest_history(symbol, "1h", 1)
                    if not oi_frame.empty:
                        market_context["latest_open_interest_observation"] = {
                            "timestamp": str(oi_frame.iloc[-1]["timestamp"]),
                            "sum_open_interest": float(oi_frame.iloc[-1]["sum_open_interest"])
                        }
                    # Stage 30: preserve bounded raw evidence alongside the closed-candle state.
                    # Every feed retains its own timestamp; reads are sequential, not atomic.
                    candles_1h = store.candles(symbol, "1h", 240)
                    candles_4h = store.candles(symbol, "4h", 120)
                    quote_history = store.snapshot_history(symbol, 24)
                    funding_history = store.funding_history(symbol, 20)
                    oi_history = store.open_interest_history(symbol, "1h", 72)
                    liquidation_history = store.liquidation_events(symbol, 100)
                    anomaly_history = store.anomaly_events(limit=500)
                    if not anomaly_history.empty:
                        anomaly_history = anomaly_history.loc[anomaly_history["symbol"] == symbol].tail(100)
                    evidence_sections = {
                        "candles_1h": candles_1h.to_dict(orient="records"),
                        "candles_4h": candles_4h.to_dict(orient="records"),
                        "quote_snapshots": quote_history.to_dict(orient="records"),
                        "funding_history": funding_history.to_dict(orient="records"),
                        "open_interest_history_1h": oi_history.to_dict(orient="records"),
                        "observed_liquidations": liquidation_history.to_dict(orient="records"),
                        "anomaly_history": anomaly_history.to_dict(orient="records"),
                        "latest_market_context": market_context,
                    }
                    bundle = build_evidence_bundle(memory_record, evidence_sections)
                    if bundle:
                        digest = store.save_intelligence_snapshot(bundle)
                        log.info("%s immutable Stage 30 evidence bundle %s", symbol, digest[:12])
                    else:
                        snapshot = build_intelligence_snapshot(memory_record, market_context)
                        if snapshot:
                            digest = store.save_intelligence_snapshot(snapshot)
                            log.info("%s immutable Stage 29 evidence snapshot %s", symbol, digest[:12])
                    log.info("%s closed-candle memory, shadow ledger and evidence vault updated", symbol)
            except Exception as exc:
                store.record_collector_health("collector", "intelligence_persistence", "ERROR", 0, symbol, "1h", f"{type(exc).__name__}: {exc}")
                log.exception("Intelligence memory update failed: %s", symbol)
            await asyncio.sleep(.3)
    store.record_collector_health("collector", "collector_cycle", "OK", 0, detail="Collection cycle completed")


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
                    store.record_collector_health("collector", "force_order_stream", "OK", 0, detail="WebSocket connected")
                    last_heartbeat = time.monotonic()
                    async for message in ws:
                        if message.type == aiohttp.WSMsgType.TEXT:
                            payload = json.loads(message.data)
                            if time.monotonic() - last_heartbeat >= 60:
                                store.record_collector_health("collector", "force_order_stream", "OK", 0, detail="WebSocket messages received")
                                last_heartbeat = time.monotonic()
                            records = payload if isinstance(payload, list) else [payload.get("data", payload)]
                            for record in records:
                                if record.get("e") == "forceOrder":
                                    store.save_liquidation_event(record)
                        elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            store.record_collector_health("collector", "force_order_stream", "ERROR", 0, detail=f"{type(exc).__name__}: {exc}")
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
