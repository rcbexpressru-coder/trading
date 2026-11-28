from datetime import datetime, timezone

from vxnqr.evidence import build_evidence_bundle
from vxnqr.replay import audit_snapshot, canonical_digest
from vxnqr.research_replay import run_research_replay


def _record(symbol="BTCUSDT", close_time="2026-01-01T01:00:00+00:00"):
    memory = {
        "symbol": symbol, "timeframe": "1h", "source_close_time": close_time,
        "close": 100.0, "regime": "RANGE_BOUND", "events": [],
    }
    bundle = build_evidence_bundle(memory, {"candles_1h": [{"close": 100.0}], "funding": []})
    captured = "2026-01-01T01:01:00+00:00"
    bundle["captured_at"] = captured
    bundle["payload"]["captured_at"] = captured
    payload = bundle["payload"]
    return {
        "symbol": symbol, "timeframe": "1h", "source_close_time": close_time,
        "captured_at": captured, "schema_version": bundle["schema_version"],
        "payload": payload, "payload_sha256": canonical_digest(payload),
    }


def test_replay_verifies_record_and_has_stable_identity():
    record = _record()
    first = run_research_replay([record])
    second = run_research_replay([record])
    assert first["status"] == "VERIFIED"
    assert first["verified_records"] == 1
    assert first["replay_id"] == second["replay_id"]


def test_replay_detects_payload_tampering():
    record = _record()
    record["payload"]["sections"]["candles_1h"][0]["close"] = 101.0
    report = run_research_replay([record])
    assert report["status"] == "PARTIAL"
    assert report["failed_records"] == 1


def test_replay_detects_capture_before_close():
    record = _record()
    record["captured_at"] = "2026-01-01T00:59:00+00:00"
    report = run_research_replay([record])
    assert report["results"][0]["status"] == "FAILED"
    assert any("captured before" in error for error in report["results"][0]["errors"])


def test_replay_ignores_duplicate_identity_and_reports_partial():
    record = _record()
    report = run_research_replay([record, dict(record)])
    assert report["records_audited"] == 1
    assert report["duplicate_records_ignored"] == 1
    assert report["status"] == "PARTIAL"


def test_replay_rejects_legacy_non_stage30_records():
    record = _record()
    record["schema_version"] = "stage29-v1"
    report = run_research_replay([record])
    assert report["results"][0]["status"] == "FAILED"
    assert any("not a Stage 30" in error for error in report["results"][0]["errors"])


def test_empty_replay_is_explicit():
    report = run_research_replay([])
    assert report["status"] == "NO_DATA"
    assert report["records_audited"] == 0


def test_section_with_non_json_value_returns_integrity_error_not_exception():
    record = _record()
    record["payload"]["sections"]["funding"] = {"invalid": float("nan")}
    report = audit_snapshot(record)
    assert report["status"] == "INTEGRITY_OR_SCHEMA_ERROR"
    assert any("Section cannot be verified: funding" in error for error in report["errors"])


def test_non_object_payload_returns_integrity_error_not_exception():
    report = audit_snapshot({
        "payload": ["not", "an", "object"], "payload_sha256": "not-a-digest",
        "schema_version": "stage30-evidence-v1", "captured_at": "2026-01-01T00:00:00Z",
    })
    assert report["status"] == "INTEGRITY_OR_SCHEMA_ERROR"
    assert any("Payload must be a JSON object" in error for error in report["errors"])


def test_naive_capture_timestamp_is_rejected():
    record = _record()
    record["captured_at"] = "2026-01-01T01:01:00"
    report = audit_snapshot(record)
    assert report["status"] == "INTEGRITY_OR_SCHEMA_ERROR"
    assert any("timezone offset" in error for error in report["errors"])
