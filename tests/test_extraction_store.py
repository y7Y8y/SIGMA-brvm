import hashlib
import json
import sqlite3
import subprocess
import sys
from dataclasses import replace

import pymupdf
import pytest

from sigma_documents import store as store_module
from sigma_documents.backup import create_backup, restore_backup, verify_backup
from sigma_documents.extraction_store import get_extraction, list_extractions, save_extraction
from sigma_documents.store import DocumentStore, Metadata, RegistryError


def make_pdf(path, text):
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), text)
        pdf.save(path)


@pytest.fixture
def setup_registry(tmp_path):
    store = DocumentStore(tmp_path / "registry")
    path = tmp_path / "document.pdf"
    make_pdf(path, "Rapport synthetique numero un")
    metadata = Metadata("source", "rapport", "Rapport", "2026-01-01")
    store.save(path, metadata)
    return store, path, metadata


def test_save_and_read_extraction_with_provenance(setup_registry):
    store, _, _ = setup_registry
    before = store.history("source", "rapport")
    saved = save_extraction(store, "source", "rapport")
    assert saved["document_version"] == 1
    assert saved["original_sha256"] == before[0]["sha256"]
    assert saved["saved_at"].endswith("+00:00")
    assert list_extractions(store, "source", "rapport") == [saved]
    record = get_extraction(store, saved["id"])
    assert record["result"]["document"] == before[0]
    assert record["result"]["extraction"]["status"] == "extrait_non_valide"
    assert "Rapport synthetique numero un" in record["result"]["pages"][0]["text"]
    assert store.history("source", "rapport") == before
    with sqlite3.connect(store.db_path) as db:
        payload, digest = db.execute("SELECT payload, sha256 FROM extractions").fetchone()
        assert hashlib.sha256(payload.encode("utf-8")).hexdigest() == digest


def test_multiple_executions_and_document_versions_are_distinct(setup_registry, tmp_path):
    store, _, metadata = setup_registry
    first = save_extraction(store, "source", "rapport")
    second = save_extraction(store, "source", "rapport")
    assert first["id"] != second["id"]
    revised = tmp_path / "revision.pdf"
    make_pdf(revised, "Nouvelle version")
    store.save(revised, replace(metadata, title="Révision"), revise=True)
    third = save_extraction(store, "source", "rapport")
    old = save_extraction(store, "source", "rapport", version=1)
    assert third["document_version"] == 2
    assert old["document_version"] == 1
    assert third["original_sha256"] != first["original_sha256"]
    assert "Nouvelle version" in get_extraction(store, third["id"])["result"]["pages"][0]["text"]
    assert len(list_extractions(store, "source", "rapport")) == 4


def test_unknown_document_version_and_extraction_do_not_write(setup_registry):
    store, _, _ = setup_registry
    assert list_extractions(store, "source", "rapport") == []
    with pytest.raises(RegistryError, match="introuvable"):
        list_extractions(store, "source", "absent")
    with pytest.raises(RegistryError, match="introuvable"):
        save_extraction(store, "source", "rapport", version=77)
    with pytest.raises(RegistryError, match="introuvable"):
        get_extraction(store, "absente")
    assert list_extractions(store, "source", "rapport") == []


def test_failed_insert_rolls_back_no_partial_extraction(setup_registry):
    store, _, _ = setup_registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("CREATE TRIGGER fail_extraction BEFORE INSERT ON extractions BEGIN SELECT RAISE(ABORT, 'erreur de test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        save_extraction(store, "source", "rapport")
    assert list_extractions(store, "source", "rapport") == []
    assert len(store.history("source", "rapport")) == 1


def test_corruption_detection_in_read_and_backup(setup_registry, tmp_path):
    store, _, _ = setup_registry
    saved = save_extraction(store, "source", "rapport")
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE extractions SET payload = ? WHERE id = ?", ("corrompu", saved["id"]))
    with pytest.raises(RegistryError, match="Empreinte"):
        get_extraction(store, saved["id"])
    with pytest.raises(RegistryError, match="Empreinte"):
        create_backup(store.root, tmp_path / "backup")
    assert not (tmp_path / "backup").exists()


def test_provenance_mismatch_rejected_even_with_recalculated_hash(setup_registry, tmp_path):
    store, _, _ = setup_registry
    saved = save_extraction(store, "source", "rapport")
    with sqlite3.connect(store.db_path) as db:
        payload = json.loads(db.execute("SELECT payload FROM extractions WHERE id = ?", (saved["id"],)).fetchone()[0])
        payload["document"]["version"] = 999
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        db.execute("UPDATE extractions SET payload = ?, sha256 = ? WHERE id = ?",
                   (text, hashlib.sha256(text.encode("utf-8")).hexdigest(), saved["id"]))
    with pytest.raises(RegistryError, match="Provenance"):
        get_extraction(store, saved["id"])
    with pytest.raises(RegistryError, match="Provenance"):
        create_backup(store.root, tmp_path / "backup")


def test_backup_restore_preserves_extraction_and_source(setup_registry, tmp_path):
    store, _, _ = setup_registry
    first = save_extraction(store, "source", "rapport")
    second = save_extraction(store, "source", "rapport")
    expected = [get_extraction(store, x["id"]) for x in (first, second)]
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    assert verify_backup(backup)["valid"]
    restored = tmp_path / "restored"
    restore_backup(backup, restored)
    restored_store = DocumentStore(restored)
    assert [get_extraction(restored_store, x["id"]) for x in (first, second)] == expected
    assert restored_store.history("source", "rapport") == store.history("source", "rapport")


def test_backward_compatible_v1_backup_restore_and_migration(setup_registry, tmp_path):
    store, _, _ = setup_registry
    history = store.history("source", "rapport")
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("DROP TABLE issuer_versions")
        db.execute("DROP TABLE issuers")
        db.execute("DROP TABLE quality_reports")
        db.execute("DROP TABLE normalizations")
        db.execute("DROP TABLE observations")
        db.execute("DROP TABLE extractions")
        db.execute("PRAGMA user_version=1")
    backup = tmp_path / "backup-v1"
    create_backup(store.root, backup)
    assert verify_backup(backup)["valid"]
    restore_backup(backup, tmp_path / "restored")
    with sqlite3.connect(tmp_path / "restored" / "registry.sqlite3") as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
    upgraded = DocumentStore(tmp_path / "restored")
    with sqlite3.connect(upgraded.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8
    assert upgraded.history("source", "rapport") == history
    assert list_extractions(upgraded, "source", "rapport") == []
    assert save_extraction(upgraded, "source", "rapport")["document_version"] == 1
    assert verify_backup(backup)["valid"]


def test_failed_migration_rolls_back_version_and_existing_data(setup_registry, monkeypatch):
    store, _, _ = setup_registry
    before = store.history("source", "rapport")
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("DROP TABLE issuer_versions")
        db.execute("DROP TABLE issuers")
        db.execute("DROP TABLE quality_reports")
        db.execute("DROP TABLE normalizations")
        db.execute("DROP TABLE observations")
        db.execute("DROP TABLE extractions")
        db.execute("PRAGMA user_version=1")
    monkeypatch.setattr(store_module, "_EXTRACTION_SCHEMA", "CREATE TABLE invalide (")
    with pytest.raises(sqlite3.Error):
        DocumentStore(store.root)
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM documents").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM versions").fetchone()[0] == len(before)
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE name='extractions'").fetchone()[0] == 0


def test_cli_save_list_show(setup_registry):
    store, _, _ = setup_registry
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    def run(*args):
        return subprocess.run(base + list(args), text=True, capture_output=True, check=False)
    save = run("extract-save", "--source", "source", "--document-id", "rapport")
    assert save.returncode == 0, save.stderr
    record = json.loads(save.stdout)
    listed = run("list-extractions", "--source", "source", "--document-id", "rapport")
    assert listed.returncode == 0, listed.stderr
    assert json.loads(listed.stdout) == [record]
    show = run("show-extraction", "--id", record["id"])
    assert show.returncode == 0, show.stderr
    assert json.loads(show.stdout)["result"]["pages"][0]["page"] == 1
    missing = run("show-extraction", "--id", "absente")
    assert missing.returncode == 1
    assert missing.stdout == ""


def test_verify_backup_rejects_corrupt_saved_extraction_even_when_db_hash_recomputed(setup_registry, tmp_path):
    store, _, _ = setup_registry
    saved = save_extraction(store, "source", "rapport")
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    with sqlite3.connect(backup / "registry.sqlite3") as db:
        db.execute("UPDATE extractions SET payload = ? WHERE id = ?", ('{}', saved["id"]))
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["database_sha256"] = DocumentStore._hash_file(backup / "registry.sqlite3")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(RegistryError, match="Empreinte"):
        verify_backup(backup)
    with pytest.raises(RegistryError, match="Empreinte"):
        restore_backup(backup, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()
    assert get_extraction(store, saved["id"])["id"] == saved["id"]


def test_archive_corruption_prevents_persisting_extraction(setup_registry):
    store, _, _ = setup_registry
    digest = store.history("source", "rapport")[0]["sha256"]
    (store.objects / digest).write_text("corrompu")
    with pytest.raises(RegistryError, match="empreinte"):
        save_extraction(store, "source", "rapport")
    assert list_extractions(store, "source", "rapport") == []
