"""Stage 36: deterministic portable OHLCV research dataset packages."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import io
import json
import zipfile

import pandas as pd

EXPORT_COLUMNS = ("date", "open", "high", "low", "close", "volume")


def build_dataset_archive(frames: dict, source: str = "Binance USDⓈ-M public futures / local SQLite") -> bytes:
    """Package selected OHLCV frames as CSV plus checksummed reproducibility metadata."""
    manifest = {
        "schema_version": "stage36-research-export-v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "format": "portable CSV OHLCV; not a native Freqtrade data-directory archive",
        "datasets": {},
    }
    files = {}
    for key, frame in sorted((frames or {}).items()):
        if frame is None or frame.empty:
            continue
        if not {"open_time", "open", "high", "low", "close", "volume"}.issubset(frame.columns):
            raise ValueError(f"{key} is missing required OHLCV columns.")
        data = frame.copy()
        data["date"] = pd.to_datetime(data["open_time"], utc=True, errors="coerce").dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        for column in ("open", "high", "low", "close", "volume"):
            data[column] = pd.to_numeric(data[column], errors="coerce")
        data = data.dropna(subset=list(EXPORT_COLUMNS)).sort_values("date").drop_duplicates("date", keep="last")
        csv_bytes = data.loc[:, list(EXPORT_COLUMNS)].to_csv(index=False, float_format="%.12g").encode("utf-8")
        filename = f"{key.replace('/', '_')}.csv"
        files[filename] = csv_bytes
        manifest["datasets"][filename] = {
            "rows": len(data),
            "first_date": str(data["date"].iloc[0]) if len(data) else None,
            "last_date": str(data["date"].iloc[-1]) if len(data) else None,
            "sha256": hashlib.sha256(csv_bytes).hexdigest(),
        }
    if not files:
        raise ValueError("No non-empty OHLCV datasets were supplied.")
    manifest["dataset_count"] = len(files)
    manifest["total_rows"] = sum(item["rows"] for item in manifest["datasets"].values())
    manifest_bytes = json.dumps(manifest, sort_keys=True, indent=2, allow_nan=False).encode("utf-8")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for filename, payload in files.items():
            archive.writestr(filename, payload)
        archive.writestr("manifest.json", manifest_bytes)
        archive.writestr(
            "README.txt",
            "VXNQR portable OHLCV research export.\n"
            "Columns: date (UTC ISO-8601), open, high, low, close, volume.\n"
            "This is a neutral CSV package, not a native Freqtrade data-directory archive.\n"
            "Use a fixed date range and verify source data before external backtesting.\n"
            "No signals, orders, account data or credentials are included.\n",
        )
    return output.getvalue()
