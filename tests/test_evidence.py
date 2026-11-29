from vxnqr.evidence import build_evidence_bundle
from vxnqr.replay import audit_snapshot, canonical_digest


def _memory():
    return {"symbol": "BTCUSDT", "timeframe": "1h", "source_close_time": "2026-01-01T00:59:59+00:00",
            "close": 100.0, "regime": "RANGE_BOUND", "events": []}


def test_bundle_hashes_sections_and_preserves_missing_sources():
    bundle = build_evidence_bundle(_memory(), {"candles_1h": [{"close": 100.0}], "funding": []})
    payload = bundle["payload"]
    assert payload["coverage"]["present_sections"] == ["candles_1h"]
    assert payload["coverage"]["empty_sections"] == ["funding"]
    assert payload["section_sha256"]["candles_1h"]


def test_replay_audit_verifies_bundle_and_detects_tampering():
    bundle = build_evidence_bundle(_memory(), {"candles_1h": [{"close": 100.0}]})
    payload = bundle["payload"]
    row = {"payload": payload, "payload_sha256": canonical_digest(payload),
           "schema_version": bundle["schema_version"], "source_close_time": bundle["source_close_time"],
           "captured_at": bundle["captured_at"]}
    assert audit_snapshot(row)["status"] == "VERIFIED"
    payload["sections"]["candles_1h"][0]["close"] = 101.0
    assert audit_snapshot(row)["status"] == "INTEGRITY_OR_SCHEMA_ERROR"


def test_replay_rejects_schema_mismatch():
    bundle = build_evidence_bundle(_memory(), {})
    row = {"payload": bundle["payload"], "payload_sha256": canonical_digest(bundle["payload"]),
           "schema_version": "wrong", "source_close_time": bundle["source_close_time"],
           "captured_at": bundle["captured_at"]}
    assert "Row schema version differs from payload schema version." in audit_snapshot(row)["errors"]
