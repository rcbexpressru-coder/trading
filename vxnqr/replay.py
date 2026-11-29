"""Stage 31: deterministic snapshot integrity and replay audit."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime


def canonical_digest(payload: dict) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def audit_snapshot(record: dict) -> dict:
    """Verify payload and section digests; malformed evidence returns findings, not crashes."""
    raw_payload = record.get("payload")
    errors = []
    try:
        actual = canonical_digest(raw_payload)
    except (TypeError, ValueError) as exc:
        actual = None
        errors.append(f"Payload is not strict JSON: {exc}")

    if not isinstance(raw_payload, dict):
        errors.append("Payload must be a JSON object.")
        payload = {}
    else:
        payload = raw_payload

    expected = record.get("payload_sha256")
    if not expected or actual != expected:
        errors.append("Payload SHA-256 does not match the stored digest.")

    section_hashes = payload.get("section_sha256", {})
    sections = payload.get("sections", {})
    if not isinstance(section_hashes, dict):
        errors.append("Section digest manifest is not a JSON object.")
        section_hashes = {}
    if not isinstance(sections, dict):
        errors.append("Evidence sections are not a JSON object.")
        sections = {}
    for name, digest in section_hashes.items():
        if name not in sections:
            errors.append(f"Section missing from payload: {name}")
            continue
        try:
            section_actual = canonical_digest(sections[name])
        except (TypeError, ValueError) as exc:
            errors.append(f"Section cannot be verified: {name}: {exc}")
            continue
        if section_actual != digest:
            errors.append(f"Section digest mismatch: {name}")

    schema = payload.get("schema_version", record.get("schema_version", "unknown"))
    if schema != record.get("schema_version"):
        errors.append("Row schema version differs from payload schema version.")

    source_time = str(record.get("source_close_time", ""))
    closed = payload.get("closed_candle", {})
    if not isinstance(closed, dict):
        closed = {}
    payload_time = str(payload.get("as_of", closed.get("source_close_time", "")))
    if payload_time and source_time and not payload_time.startswith(source_time[:19]):
        errors.append("Payload as-of timestamp differs from snapshot row key.")

    try:
        captured = datetime.fromisoformat(str(record.get("captured_at", "")).replace("Z", "+00:00"))
        if captured.tzinfo is None or captured.utcoffset() is None:
            errors.append("Captured-at timestamp must include a timezone offset.")
    except (TypeError, ValueError):
        errors.append("Captured-at timestamp is missing or invalid.")

    return {
        "status": "VERIFIED" if not errors else "INTEGRITY_OR_SCHEMA_ERROR",
        "digest_match": bool(expected and actual == expected),
        "schema_version": schema,
        "section_count": len(sections),
        "errors": errors,
        "note": "Replay verifies immutable evidence integrity and schema consistency; it does not recreate exchange state or claim to rerun every derived model.",
    }
