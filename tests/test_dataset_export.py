import hashlib
import io
import json
import zipfile
import pandas as pd
import pytest

from vxnqr.dataset_export import build_dataset_archive


def test_archive_contains_portable_ohlcv_and_verified_manifest():
    frame = pd.DataFrame({
        "open_time": pd.date_range("2026-01-01", periods=3, freq="h", tz="UTC"),
        "open": [1, 2, 3], "high": [2, 3, 4], "low": [.5, 1.5, 2.5],
        "close": [1.5, 2.5, 3.5], "volume": [10, 20, 30],
    })
    payload = build_dataset_archive({"BTCUSDT_1h": frame})
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        csv = archive.read("BTCUSDT_1h.csv")
        assert manifest["total_rows"] == 3
        assert manifest["datasets"]["BTCUSDT_1h.csv"]["sha256"] == hashlib.sha256(csv).hexdigest()
        assert csv.decode().splitlines()[0] == "date,open,high,low,close,volume"


def test_archive_rejects_missing_ohlcv_fields():
    with pytest.raises(ValueError):
        build_dataset_archive({"bad": pd.DataFrame({"close": [1]})})
