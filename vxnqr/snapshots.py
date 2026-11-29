"""Stage 29: deterministic, versioned full available-evidence snapshots."""
from __future__ import annotations
from datetime import datetime, timezone
import json


SCHEMA_VERSION = "stage29-v1"


def build_intelligence_snapshot(memory: dict, market_context: dict | None = None) -> dict | None:
    """Freeze all persisted evidence supplied at a closed-candle observation."""
    if not memory:
        return None
    payload = {
        "schema_version": SCHEMA_VERSION,
        "source": "Binance public futures market data; local SQLite",
        "symbol": str(memory["symbol"]),
        "timeframe": str(memory["timeframe"]),
        "closed_candle": {
            key: memory.get(key) for key in (
                "source_close_time","close","ema20","ema50","ema200","rsi14",
                "atr14_pct","return_1h_pct","return_24h_pct","volume_ratio","regime","events"
            )
        },
        "market_context": market_context or {},
        "limitations": [
            "Only fields available from the collector's persisted public-data sources are included.",
            "This is not a replay of every dashboard calculation or an exchange-side atomic snapshot.",
            "Missing fields remain absent; this record is not a forecast or trade signal."
        ],
    }
    # Reject non-JSON values instead of silently changing the evidence record.
    json.dumps(payload, sort_keys=True, allow_nan=False)
    return {
        "symbol":str(memory["symbol"]), "timeframe":str(memory["timeframe"]),
        "source_close_time":str(memory["source_close_time"]),
        "captured_at":datetime.now(timezone.utc).isoformat(),
        "schema_version":SCHEMA_VERSION, "payload":payload,
    }
