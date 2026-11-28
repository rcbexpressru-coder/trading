import pandas as pd
import pytest

from vxnqr.experiments import build_dataset_manifest, build_experiment_record
from vxnqr.storage import MarketStore


def test_dataset_manifest_is_deterministic_and_uses_stage30_only():
    frame = pd.DataFrame([
        {"symbol": "BTCUSDT", "timeframe": "1h", "source_close_time": "2026-01-01T00:00:00Z",
         "schema_version": "stage30-evidence-v1", "payload_sha256": "abc"},
        {"symbol": "BTCUSDT", "timeframe": "1h", "source_close_time": "2025-12-31T23:00:00Z",
         "schema_version": "stage29-v1", "payload_sha256": "old"},
    ])
    one = build_dataset_manifest([frame], ["BTCUSDT"], "1h")
    two = build_dataset_manifest([frame.iloc[::-1]], ["BTCUSDT"], "1h")
    assert one["sha256"] == two["sha256"]
    assert one["snapshot_count"] == 1


def test_experiment_record_requires_pinned_git_revision():
    dataset = {"sha256": "digest"}
    with pytest.raises(ValueError):
        build_experiment_record(
            experiment_id="e1", hypothesis_id="h1", hypothesis_version=1,
            strategy_name="trend", strategy_version="1", code_revision="working",
            timeframe="1h", horizon="24h", cost_assumptions="10bps",
            parameters={}, dataset_manifest=dataset,
        )


def test_experiment_registry_is_immutable(tmp_path):
    store = MarketStore(tmp_path / "experiments.db")
    record = {
        "experiment_id": "e1", "hypothesis_id": "h1", "hypothesis_version": 1,
        "created_at": "2026-01-01T00:00:00Z", "strategy_name": "trend",
        "strategy_version": "1", "code_revision": "abcdef1", "timeframe": "1h",
        "horizon": "24h", "cost_assumptions": "10bps", "parameters": {"ema": 20},
        "dataset_manifest": {"sha256": "abc"}, "dataset_manifest_sha256": "abc",
        "metrics": {"mean": 0.2}, "status": "REGISTERED",
    }
    store.register_research_experiment(record)
    changed = dict(record, metrics={"mean": 999})
    store.register_research_experiment(changed)
    rows = store.research_experiments()
    assert len(rows) == 1
    assert rows.iloc[0]["metrics"]["mean"] == .2
