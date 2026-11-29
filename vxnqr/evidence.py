"""Stage 30: reproducible public-market evidence bundles."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math

SCHEMA_VERSION = "stage30-evidence-v1"


def _clean(value):
    """Convert pandas/numpy values into strict JSON primitives without NaN."""
    if hasattr(value, "to_pydatetime"):
        value = value.to_pydatetime()
    if hasattr(value, "isoformat") and not isinstance(value, str):
        return value.isoformat()
    if hasattr(value, "item"):
        try:
            value = value.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _digest(value):
    encoded = json.dumps(_clean(value), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def build_evidence_bundle(memory: dict, sections: dict) -> dict | None:
    """Freeze bounded source evidence with per-section digests and explicit gaps."""
    if not memory:
        return None
    cleaned = _clean(sections or {})
    section_hashes = {name: _digest(value) for name, value in sorted(cleaned.items())}
    present = sorted(name for name, value in cleaned.items() if value not in (None, [], {}))
    expected = sorted(cleaned)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "as_of": str(memory["source_close_time"]),
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "symbol": str(memory["symbol"]),
        "timeframe": str(memory["timeframe"]),
        "closed_candle_state": _clean(memory),
        "sections": cleaned,
        "section_sha256": section_hashes,
        "coverage": {
            "present_sections": present,
            "empty_sections": sorted(set(expected) - set(present)),
            "section_count": len(expected),
            "present_count": len(present),
        },
        "provenance": {
            "venue": "Binance USDⓈ-M public futures endpoints/streams",
            "storage": "local SQLite",
            "temporal_rule": "closed-candle state is keyed to source_close_time; auxiliary feeds retain their own timestamps",
            "collection_model": "sequential bounded reads; not an exchange-atomic snapshot",
        },
        "limitations": [
            "This bundle freezes collector-available source evidence, not every derived output from Stages 2–29.",
            "Order-book depth and force-order events are sampled observations, not complete market intent or liquidation tape.",
            "Missing sources remain explicit; no missing values are imputed.",
            "This is research evidence, not a forecast, recommendation, or trade instruction.",
        ],
    }
    json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {
        "symbol": str(memory["symbol"]),
        "timeframe": str(memory["timeframe"]),
        "source_close_time": str(memory["source_close_time"]),
        "captured_at": payload["captured_at"],
        "schema_version": SCHEMA_VERSION,
        "payload": payload,
    }
