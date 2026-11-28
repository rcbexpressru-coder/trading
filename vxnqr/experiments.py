"""Stage 34: immutable, evidence-linked research experiment manifests."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re


def build_dataset_manifest(snapshot_frames: list, symbols: list[str], timeframe: str) -> dict | None:
    """Create a deterministic dataset identity from immutable Stage 30 snapshot digests."""
    selected = set(symbols)
    rows = []
    for frame in snapshot_frames:
        if frame is None or frame.empty:
            continue
        for row in frame.to_dict(orient="records"):
            if row.get("symbol") in selected and row.get("schema_version") == "stage30-evidence-v1":
                rows.append({
                    "symbol": str(row["symbol"]),
                    "timeframe": str(row["timeframe"]),
                    "source_close_time": str(row["source_close_time"]),
                    "schema_version": str(row["schema_version"]),
                    "payload_sha256": str(row["payload_sha256"]),
                })
    rows.sort(key=lambda item: (item["symbol"], item["source_close_time"], item["payload_sha256"]))
    if not rows:
        return None
    body = {
        "manifest_schema": "stage34-dataset-v1",
        "symbols": sorted(selected),
        "timeframe": str(timeframe),
        "snapshot_count": len(rows),
        "start_as_of": min(row["source_close_time"] for row in rows),
        "end_as_of": max(row["source_close_time"] for row in rows),
        "snapshots": rows,
    }
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
    body["sha256"] = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return body


def build_experiment_record(
    *, experiment_id: str, hypothesis_id: str, hypothesis_version: int,
    strategy_name: str, strategy_version: str, code_revision: str,
    timeframe: str, horizon: str, cost_assumptions: str,
    parameters: dict, dataset_manifest: dict, metrics: dict | None = None,
) -> dict:
    required = {
        "experiment_id": experiment_id, "hypothesis_id": hypothesis_id,
        "strategy_name": strategy_name, "strategy_version": strategy_version,
        "code_revision": code_revision, "timeframe": timeframe,
        "horizon": horizon, "cost_assumptions": cost_assumptions,
    }
    missing = [key for key, value in required.items() if not str(value).strip()]
    if missing:
        raise ValueError(f"Missing required experiment fields: {', '.join(missing)}")
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", str(code_revision)):
        raise ValueError("code_revision must be a Git commit SHA (7–40 hexadecimal characters).")
    if int(hypothesis_version) < 1:
        raise ValueError("hypothesis_version must be positive.")
    if not isinstance(parameters, dict) or not isinstance(dataset_manifest, dict):
        raise ValueError("parameters and dataset_manifest must be JSON objects.")
    json.dumps(parameters, sort_keys=True, allow_nan=False)
    json.dumps(metrics or {}, sort_keys=True, allow_nan=False)
    manifest_sha = str(dataset_manifest.get("sha256", ""))
    if not manifest_sha:
        raise ValueError("Dataset manifest must include its SHA-256 identity.")
    return {
        **required,
        "hypothesis_version": int(hypothesis_version),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "parameters": parameters,
        "dataset_manifest": dataset_manifest,
        "dataset_manifest_sha256": manifest_sha,
        "metrics": metrics or {},
        "status": "REGISTERED",
    }
