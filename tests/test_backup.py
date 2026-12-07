import json
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from sigma_documents import backup as backup_module
from sigma_documents.backup import create_backup, restore_backup, verify_backup
from sigma_documents.store import DocumentStore, Metadata, RegistryError


@pytest.fixture
def registry(tmp_path):
    store = DocumentStore(tmp_path / "archive")
    original = tmp_path / "original.txt"
    original.write_text("contenu synthetique 1", encoding="utf-8")
    metadata = Metadata("source", "doc-1", "Rapport", "2026-01-15")
    store.save(original, metadata)
    original.write_text("contenu synthetique 2", encoding="utf-8")
    store.save(original, replace(metadata, title="Rapport corrigé"), revise=True)
    return store, original, metadata


def test_backup_restore_preserves_history_and_originals(tmp_path, registry):
    store, _, metadata = registry
    expected = store.history(metadata.source, metadata.document_id)
    backup = tmp_path / "backup"
    assert create_backup(store.root, backup)["objects"] == 2
    assert verify_backup(backup)["valid"] is True
    assert restore_backup(backup, tmp_path / "restored") == {"restored": True, "objects": 2}
    restored = DocumentStore(tmp_path / "restored")
    assert restored.history(metadata.source, metadata.document_id) == expected
    for item in expected:
        assert (restored.objects / item["sha256"]).read_bytes() == (store.objects / item["sha256"]).read_bytes()
    # Restoring or using the copy does not mutate the backup or original.
    assert verify_backup(backup)["valid"]
    assert store.history(metadata.source, metadata.document_id) == expected


def test_empty_registry_can_be_backed_up_and_restored(tmp_path):
    store = DocumentStore(tmp_path / "archive")
    backup = tmp_path / "backup"
    assert create_backup(store.root, backup)["objects"] == 0
    assert restore_backup(backup, tmp_path / "restored")["objects"] == 0
    assert DocumentStore(tmp_path / "restored").list_documents() == []


def test_never_overwrite_existing_destination(tmp_path, registry):
    store, _, _ = registry
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "sentinel").write_text("keep")
    with pytest.raises(RegistryError, match="existe déjà"):
        create_backup(store.root, backup)
    assert (backup / "sentinel").read_text() == "keep"
    other = tmp_path / "valid-backup"
    create_backup(store.root, other)
    with pytest.raises(RegistryError, match="existe déjà"):
        restore_backup(other, backup)
    assert (backup / "sentinel").read_text() == "keep"


@pytest.mark.parametrize("part", ["object", "database", "manifest", "missing"])
def test_tampering_is_detected_and_restore_not_published(tmp_path, registry, part):
    store, _, _ = registry
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    manifest = json.loads((backup / "manifest.json").read_text())
    if part == "object":
        (backup / "objects" / manifest["objects"][0]).write_bytes(b"corruption")
    elif part == "database":
        with (backup / "registry.sqlite3").open("ab") as file:
            file.write(b"corruption")
    elif part == "manifest":
        manifest["objects"] = []
        (backup / "manifest.json").write_text(json.dumps(manifest))
    else:
        (backup / "objects" / manifest["objects"][0]).unlink()
    with pytest.raises(RegistryError):
        verify_backup(backup)
    with pytest.raises(RegistryError):
        restore_backup(backup, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_missing_or_corrupt_source_object_fails_without_partial_backup(tmp_path, registry):
    store, _, metadata = registry
    digest = store.history(metadata.source, metadata.document_id)[0]["sha256"]
    (store.objects / digest).write_bytes(b"corruption")
    with pytest.raises(RegistryError, match="Empreinte"):
        create_backup(store.root, tmp_path / "backup")
    assert not (tmp_path / "backup").exists()
    assert not list(tmp_path.glob(".backup.tmp-*"))
    assert len(store.history(metadata.source, metadata.document_id)) == 2


def test_cleanup_after_copy_failure(tmp_path, registry, monkeypatch):
    store, _, _ = registry
    def fail(*args):
        raise OSError("erreur de copie simulée")
    monkeypatch.setattr(backup_module, "_copy_checked", fail)
    with pytest.raises(OSError):
        create_backup(store.root, tmp_path / "backup")
    assert not (tmp_path / "backup").exists()
    assert not list(tmp_path.glob(".backup.tmp-*"))
    assert len(store.list_documents()) == 1


def test_overlapping_and_missing_paths_rejected(tmp_path, registry):
    store, _, _ = registry
    with pytest.raises(RegistryError, match="chevaucher"):
        create_backup(store.root, store.root / "backup")
    with pytest.raises(RegistryError, match="chevaucher"):
        create_backup(store.root, tmp_path)
    with pytest.raises(RegistryError):
        create_backup(tmp_path / "missing", tmp_path / "backup")
    assert not (tmp_path / "missing").exists()
    with pytest.raises(RegistryError, match="parent"):
        create_backup(store.root, tmp_path / "nonexistent" / "backup")


def test_symlink_object_is_rejected(tmp_path, registry):
    store, _, metadata = registry
    digest = store.history(metadata.source, metadata.document_id)[0]["sha256"]
    obj = store.objects / digest
    replacement = tmp_path / "outside"
    replacement.write_bytes(obj.read_bytes())
    obj.unlink()
    try:
        obj.symlink_to(replacement)
    except OSError:
        pytest.skip("liens symboliques indisponibles")
    with pytest.raises(RegistryError, match="non régulier"):
        create_backup(store.root, tmp_path / "backup")
    assert not (tmp_path / "backup").exists()


def test_sqlite_integrity_and_schema_checked_even_if_hash_recalculated(tmp_path, registry):
    store, _, _ = registry
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    with sqlite3.connect(backup / "registry.sqlite3") as db:
        db.execute("PRAGMA user_version = 999")
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["database_sha256"] = DocumentStore._hash_file(backup / "registry.sqlite3")
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(RegistryError, match="Version de registre"):
        verify_backup(backup)


def test_snapshot_blocks_concurrent_registry_writes(tmp_path, registry, monkeypatch):
    store, original, metadata = registry
    entered = threading.Event()
    proceed = threading.Event()
    original_copy = backup_module._copy_checked
    def slow_copy(*args):
        entered.set()
        if not proceed.wait(5):
            raise RuntimeError("délai de test dépassé")
        original_copy(*args)
    monkeypatch.setattr(backup_module, "_copy_checked", slow_copy)
    original.write_text("contenu synthetique 3")
    with ThreadPoolExecutor(max_workers=2) as pool:
        snapshot = pool.submit(create_backup, store.root, tmp_path / "backup")
        try:
            assert entered.wait(5)
            writer = pool.submit(store.save, original, replace(metadata, title="Version 3"), revise=True)
            assert not writer.done()
        finally:
            proceed.set()
        assert snapshot.result(timeout=5)["objects"] == 2
        assert writer.result(timeout=5)["version"] == 3
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    assert len(DocumentStore(tmp_path / "restored").history("source", "doc-1")) == 2
    assert len(store.history("source", "doc-1")) == 3


def test_command_line_backup_verify_restore(tmp_path, registry):
    store, _, _ = registry
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    def run(*args):
        return subprocess.run(base + list(args), text=True, capture_output=True, check=False)
    backup = tmp_path / "backup"
    create = run("backup", str(backup))
    assert create.returncode == 0, create.stderr
    assert json.loads(create.stdout)["objects"] == 2
    verify = run("verify-backup", str(backup))
    assert verify.returncode == 0, verify.stderr
    restored = tmp_path / "restored"
    restore = run("restore", str(backup), str(restored))
    assert restore.returncode == 0, restore.stderr
    assert json.loads(restore.stdout)["restored"] is True
    retry = run("restore", str(backup), str(restored))
    assert retry.returncode == 1
    assert "existe déjà" in retry.stderr


def test_backup_with_wal_mode(tmp_path, registry):
    store, _, metadata = registry
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    create_backup(store.root, tmp_path / "backup")
    verify_backup(tmp_path / "backup")
    assert not list((tmp_path / "backup").glob("registry.sqlite3-*"))
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    assert DocumentStore(tmp_path / "restored").history(metadata.source, metadata.document_id) == store.history(metadata.source, metadata.document_id)


def test_failed_restore_copy_leaves_no_partial_destination(tmp_path, registry, monkeypatch):
    store, _, _ = registry
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    def fail(*args):
        raise OSError("erreur de copie simulée")
    monkeypatch.setattr(backup_module, "_copy_checked", fail)
    with pytest.raises(OSError):
        restore_backup(backup, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()
    assert not list(tmp_path.glob(".restored.tmp-*"))
    assert verify_backup(backup)["valid"]


def test_failed_publish_cleans_only_its_empty_reservation(tmp_path, registry, monkeypatch):
    store, _, _ = registry
    def fail(*args):
        raise OSError("erreur de publication simulée")
    monkeypatch.setattr(backup_module.os, "rename", fail)
    with pytest.raises(OSError):
        create_backup(store.root, tmp_path / "backup")
    assert not (tmp_path / "backup").exists()
    assert not list(tmp_path.glob(".backup.tmp-*"))
    assert len(store.list_documents()) == 1


def test_manifest_rejects_invalid_object_paths(tmp_path, registry):
    store, _, _ = registry
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    path = backup / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["objects"] = ["../../autre"]
    path.write_text(json.dumps(manifest))
    with pytest.raises(RegistryError, match="Liste d'objets invalide"):
        verify_backup(backup)


def test_backup_excludes_unreferenced_staging_and_objects(tmp_path, registry):
    store, _, _ = registry
    (store.staging / "leftover").write_text("temp")
    (store.objects / ("a" * 64)).write_text("orphan")
    backup = tmp_path / "backup"
    assert create_backup(store.root, backup)["objects"] == 2
    assert not (backup / "staging").exists()
    assert not (backup / "objects" / ("a" * 64)).exists()
    assert (store.staging / "leftover").exists()


def test_unverified_sqlite_sidecar_rejected(tmp_path, registry):
    store, _, _ = registry
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    (backup / "registry.sqlite3-wal").write_bytes(b"unexpected")
    with pytest.raises(RegistryError, match="auxiliaire inattendu"):
        verify_backup(backup)
    with pytest.raises(RegistryError):
        restore_backup(backup, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()
