"""Stage 41: verified, atomic SQLite backup and restore primitives.

These helpers operate on a local SQLite database only. They never connect to an
exchange, read credentials, or perform trading actions.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path


SCHEMA_VERSION = "stage41-recovery-v1"


def _integrity_check(connection: sqlite3.Connection) -> list[str]:
    return [str(row[0]) for row in connection.execute("PRAGMA integrity_check")]


def _assert_integrity(path: Path) -> int:
    if not path.is_file():
        raise FileNotFoundError(f"SQLite database does not exist: {path}")
    with closing(sqlite3.connect(str(path), timeout=10)) as connection:
        result = _integrity_check(connection)
        if result != ["ok"]:
            raise ValueError(f"SQLite integrity check failed for {path}: {result[:10]}")
        return int(connection.execute("PRAGMA user_version").fetchone()[0])


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _temporary_database(parent: Path, prefix: str) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=prefix, suffix=".sqlite3.tmp", dir=parent)
    os.close(descriptor)
    return Path(name)


def create_verified_backup(source_path: str | Path, backup_path: str | Path) -> dict:
    """Create an online SQLite backup, verify it, then atomically publish it.

    Existing backup files are replaced only after the temporary backup passes
    SQLite integrity validation. The source database is never modified by this
    function. Callers should still schedule backups and retain off-host copies.
    """
    source = Path(source_path).expanduser().resolve()
    destination = Path(backup_path).expanduser().resolve()
    if source == destination:
        raise ValueError("Backup destination must differ from the source database.")
    if not source.is_file():
        raise FileNotFoundError(f"SQLite source database does not exist: {source}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = _temporary_database(destination.parent, f".{destination.name}.")
    try:
        with closing(sqlite3.connect(str(source), timeout=30)) as origin:
            with closing(sqlite3.connect(str(temporary), timeout=30)) as target:
                origin.backup(target, pages=256, sleep=0.05)
                target.commit()
        user_version = _assert_integrity(temporary)
        with temporary.open("rb+") as handle:
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "VERIFIED",
            "operation": "BACKUP",
            "source": str(source),
            "destination": str(destination),
            "size_bytes": destination.stat().st_size,
            "sha256": _file_sha256(destination),
            "sqlite_user_version": user_version,
            "integrity_check": "ok",
        }
    finally:
        temporary.unlink(missing_ok=True)


def restore_verified_backup(
    backup_path: str | Path,
    target_path: str | Path,
    *,
    overwrite: bool = False,
) -> dict:
    """Restore a verified backup using a same-directory atomic replacement.

    The target is untouched unless the backup passes integrity validation and
    the replacement can be atomically published. Stop all target DB writers
    before restore; existing -wal/-shm sidecars cause a hard refusal.
    """
    backup = Path(backup_path).expanduser().resolve()
    target = Path(target_path).expanduser().resolve()
    if backup == target:
        raise ValueError("Restore source and target must be different files.")
    backup_version = _assert_integrity(backup)

    if target.exists() and not overwrite:
        raise FileExistsError(f"Restore target already exists: {target}")
    if Path(f"{target}-wal").exists() or Path(f"{target}-shm").exists():
        raise RuntimeError("Restore refused: target SQLite WAL/SHM sidecars exist; stop database users first.")

    temporary = _temporary_database(target.parent, f".{target.name}.restore.")
    try:
        with closing(sqlite3.connect(str(backup), timeout=30)) as origin:
            with closing(sqlite3.connect(str(temporary), timeout=30)) as restored:
                origin.backup(restored, pages=256, sleep=0.05)
                restored.commit()
        restored_version = _assert_integrity(temporary)
        if restored_version != backup_version:
            raise ValueError("Restored SQLite user_version differs from the verified backup.")
        with temporary.open("rb+") as handle:
            os.fsync(handle.fileno())
        os.replace(temporary, target)
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "VERIFIED",
            "operation": "RESTORE",
            "source": str(backup),
            "destination": str(target),
            "size_bytes": target.stat().st_size,
            "sha256": _file_sha256(target),
            "sqlite_user_version": restored_version,
            "integrity_check": "ok",
        }
    finally:
        temporary.unlink(missing_ok=True)
