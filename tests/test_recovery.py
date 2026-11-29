import sqlite3
from contextlib import closing

import pytest

from vxnqr.recovery import create_verified_backup, restore_verified_backup


def _database(path, value="original", user_version=7):
    with closing(sqlite3.connect(path)) as connection:
        with connection:
            connection.execute("CREATE TABLE IF NOT EXISTS observations (id INTEGER PRIMARY KEY, value TEXT)")
            connection.execute("DELETE FROM observations")
            connection.execute("INSERT INTO observations(value) VALUES(?)", (value,))
            connection.execute(f"PRAGMA user_version={int(user_version)}")


def _value(path):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute("SELECT value FROM observations").fetchone()[0]


def test_backup_is_integrity_checked_and_preserves_sqlite_metadata(tmp_path):
    source = tmp_path / "market.db"
    backup = tmp_path / "backups" / "market.sqlite3"
    _database(source)

    result = create_verified_backup(source, backup)

    assert result["status"] == "VERIFIED"
    assert result["operation"] == "BACKUP"
    assert result["integrity_check"] == "ok"
    assert len(result["sha256"]) == 64
    assert result["sqlite_user_version"] == 7
    assert _value(source) == _value(backup) == "original"


def test_backup_replaces_existing_file_only_after_success(tmp_path):
    source = tmp_path / "market.db"
    backup = tmp_path / "backup.db"
    _database(source, "new")
    backup.write_text("old backup")

    result = create_verified_backup(source, backup)

    assert result["status"] == "VERIFIED"
    assert _value(backup) == "new"
    assert not list(tmp_path.glob(".backup.db.*.sqlite3.tmp"))


def test_backup_rejects_same_path_and_missing_source(tmp_path):
    source = tmp_path / "market.db"
    _database(source)

    with pytest.raises(ValueError, match="differ"):
        create_verified_backup(source, source)
    with pytest.raises(FileNotFoundError):
        create_verified_backup(tmp_path / "missing.db", tmp_path / "backup.db")


def test_restore_requires_explicit_overwrite_and_is_atomic(tmp_path):
    backup = tmp_path / "backup.db"
    target = tmp_path / "restored.db"
    _database(backup, "backup-value", user_version=11)
    _database(target, "keep-this")

    with pytest.raises(FileExistsError):
        restore_verified_backup(backup, target)
    assert _value(target) == "keep-this"

    result = restore_verified_backup(backup, target, overwrite=True)

    assert result["status"] == "VERIFIED"
    assert result["operation"] == "RESTORE"
    assert result["sqlite_user_version"] == 11
    assert _value(target) == "backup-value"


def test_restore_refuses_wal_sidecars_without_touching_target(tmp_path):
    backup = tmp_path / "backup.db"
    target = tmp_path / "target.db"
    _database(backup, "backup-value")
    _database(target, "keep-this")
    (tmp_path / "target.db-wal").write_bytes(b"active wal marker")

    original_bytes = target.read_bytes()
    with pytest.raises(RuntimeError, match="sidecars"):
        restore_verified_backup(backup, target, overwrite=True)
    assert target.read_bytes() == original_bytes


def test_restore_rejects_corrupt_backup_without_creating_target(tmp_path):
    backup = tmp_path / "corrupt.db"
    target = tmp_path / "restored.db"
    backup.write_bytes(b"not a sqlite database")

    with pytest.raises(sqlite3.DatabaseError):
        restore_verified_backup(backup, target)
    assert not target.exists()


def test_restore_source_and_target_must_differ(tmp_path):
    backup = tmp_path / "backup.db"
    _database(backup)

    with pytest.raises(ValueError, match="different"):
        restore_verified_backup(backup, backup)
