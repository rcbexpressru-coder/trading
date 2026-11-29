"""Stage 37: end-to-end, integrity-first replay of immutable Stage 30 evidence."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from vxnqr.replay import audit_snapshot, canonical_digest

SCHEMA_VERSION = "stage37-research-replay-v1"


def _utc(value):
    if value is None or str(value).strip() == "":
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def run_research_replay(records: list[dict]) -> dict:
    """Audit and summarize stored evidence without mutating it.

    This validates immutable source bundles, temporal keys, per-section hashes
    and declared coverage. It does not regenerate every derived model or
    reconstruct an exchange-atomic market state.
    """
    normalized = []
    seen = set()
    duplicates = []
    for record in records or []:
        symbol = str(record.get("symbol", ""))
        timeframe = str(record.get("timeframe", ""))
        source_time = str(record.get("source_close_time", ""))
        identity = (symbol, timeframe, source_time)
        if identity in seen:
            duplicates.append({"symbol": symbol, "timeframe": timeframe, "source_close_time": source_time})
            continue
        seen.add(identity)
        normalized.append(record)

    normalized.sort(key=lambda r: (
        str(r.get("symbol", "")), str(r.get("timeframe", "")),
        str(r.get("source_close_time", "")), str(r.get("payload_sha256", "")),
    ))
    results = []
    manifest_rows = []
    for row in normalized:
        payload = row.get("payload") or {}
        audit = audit_snapshot(row)
        temporal_errors = []
        source_dt = _utc(row.get("source_close_time"))
        captured_dt = _utc(row.get("captured_at"))
        as_of_dt = _utc(payload.get("as_of"))
        if source_dt is None:
            temporal_errors.append("Source close timestamp is missing or invalid.")
        if captured_dt is None:
            temporal_errors.append("Captured-at timestamp is missing or invalid.")
        if source_dt is not None and captured_dt is not None and captured_dt < source_dt:
            temporal_errors.append("Snapshot was captured before its source candle close.")
        if source_dt is not None and as_of_dt is not None and as_of_dt != source_dt:
            temporal_errors.append("Bundle as-of timestamp does not equal its source candle close.")
        if (row.get("schema_version") != "stage30-evidence-v1"
                or payload.get("schema_version") != "stage30-evidence-v1"):
            temporal_errors.append("Record is not a Stage 30 evidence bundle.")
        errors = list(audit["errors"]) + temporal_errors
        section_coverage = payload.get("coverage", {})
        results.append({
            "symbol": str(row.get("symbol", "")),
            "timeframe": str(row.get("timeframe", "")),
            "source_close_time": str(row.get("source_close_time", "")),
            "schema_version": str(row.get("schema_version", "")),
            "status": "VERIFIED" if not errors else "FAILED",
            "digest_match": bool(audit.get("digest_match")),
            "section_count": int(audit.get("section_count", 0)),
            "present_sections": list(section_coverage.get("present_sections", [])),
            "empty_sections": list(section_coverage.get("empty_sections", [])),
            "errors": errors,
        })
        manifest_rows.append({
            "symbol": str(row.get("symbol", "")),
            "timeframe": str(row.get("timeframe", "")),
            "source_close_time": str(row.get("source_close_time", "")),
            "schema_version": str(row.get("schema_version", "")),
            "payload_sha256": str(row.get("payload_sha256", "")),
        })

    verified = sum(item["status"] == "VERIFIED" for item in results)
    failed = len(results) - verified
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "record_count": len(results),
        "records": manifest_rows,
    }
    manifest["sha256"] = canonical_digest(manifest)
    replay_identity = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()
    symbols = sorted({item["symbol"] for item in results if item["symbol"]})
    timeframes = sorted({item["timeframe"] for item in results if item["timeframe"]})
    return {
        "schema_version": SCHEMA_VERSION,
        "replay_id": replay_identity,
        "status": "NO_DATA" if not results else ("VERIFIED" if failed == 0 and not duplicates else "PARTIAL"),
        "records_audited": len(results),
        "verified_records": verified,
        "failed_records": failed,
        "duplicate_records_ignored": len(duplicates),
        "duplicates": duplicates,
        "symbols": symbols,
        "timeframes": timeframes,
        "start_as_of": min((r["source_close_time"] for r in results), default=None),
        "end_as_of": max((r["source_close_time"] for r in results), default=None),
        "manifest": manifest,
        "results": results,
        "limitations": [
            "This verifies stored evidence integrity, schema, source-time keys and declared coverage; it does not prove exchange-source accuracy.",
            "It does not reconstruct exchange-atomic state or rerun every derived model from Stages 2–36.",
            "A verified record may still contain empty or incomplete source sections; inspect coverage before using it.",
            "No forecasts, recommendations, orders or account actions are produced.",
        ],
    }
