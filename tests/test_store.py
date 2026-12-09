import hashlib
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from sigma_documents.store import ConflictError, DocumentStore, Metadata, RegistryError


@pytest.fixture
def metadata():
    return Metadata(source="emetteur", document_id="rapport-2025", title="Rapport annuel",
                    acquired="2026-01-15", published="2026-01-10",
                    period_start="2025-01-01", period_end="2025-12-31")


@pytest.fixture
def document(tmp_path):
    path = tmp_path / "rapport.pdf"
    path.write_bytes(b"%PDF-1.4\nexemple synthetique\n")
    return path


def test_register_retrieve_original_and_provenance(tmp_path, document, metadata):
    store = DocumentStore(tmp_path / "archive")
    result = store.save(document, metadata)
    digest = hashlib.sha256(document.read_bytes()).hexdigest()
    assert result == {"created": True, "version": 1, "sha256": digest}
    assert (store.objects / digest).read_bytes() == document.read_bytes()
    history = store.history(metadata.source, metadata.document_id)
    assert len(history) == 1
    assert history[0]["published"] == "2026-01-10"
    assert history[0]["period_start"] == "2025-01-01"
    assert history[0]["period_end"] == "2025-12-31"
    assert history[0]["acquired"] == "2026-01-15"
    assert history[0]["status"] == "enregistre"
    assert history[0]["recorded_at"].endswith("+00:00")
    assert len(store.list_documents()) == 1


def test_unknown_dates_are_null(tmp_path, document, metadata):
    store = DocumentStore(tmp_path / "archive")
    metadata = replace(metadata, published=None, period_start=None, period_end=None)
    store.save(document, metadata)
    item = store.history(metadata.source, metadata.document_id)[0]
    assert item["published"] is None
    assert item["period_start"] is None
    assert item["period_end"] is None


def test_repeat_is_idempotent_even_with_revise(tmp_path, document, metadata):
    store = DocumentStore(tmp_path / "archive")
    store.save(document, metadata)
    assert store.save(document, metadata)["created"] is False
    assert store.save(document, metadata, revise=True)["created"] is False
    assert len(store.history(metadata.source, metadata.document_id)) == 1
    assert len(list(store.objects.iterdir())) == 1
    assert list(store.staging.iterdir()) == []


def test_correction_requires_revise_and_preserves_history(tmp_path, document, metadata):
    store = DocumentStore(tmp_path / "archive")
    first = store.save(document, metadata)
    document.write_bytes(b"%PDF-1.4\nversion corrigee\n")
    corrected = replace(metadata, title="Rapport corrigé")
    with pytest.raises(ConflictError):
        store.save(document, corrected)
    assert len(store.history(metadata.source, metadata.document_id)) == 1
    second = store.save(document, corrected, revise=True)
    assert second["version"] == 2
    history = store.history(metadata.source, metadata.document_id)
    assert [v["title"] for v in history] == ["Rapport annuel", "Rapport corrigé"]
    assert [v["sha256"] for v in history] == [first["sha256"], second["sha256"]]
    assert (store.objects / first["sha256"]).read_bytes() == b"%PDF-1.4\nexemple synthetique\n"
    assert (store.objects / second["sha256"]).read_bytes() == document.read_bytes()
    assert store.list_documents()[0]["version"] == 2


def test_metadata_only_revision_reuses_original(tmp_path, document, metadata):
    store = DocumentStore(tmp_path / "archive")
    store.save(document, metadata)
    result = store.save(document, replace(metadata, title="Titre corrigé"), revise=True)
    assert result["version"] == 2
    assert len(list(store.objects.iterdir())) == 1


def test_two_sources_can_register_same_content(tmp_path, document, metadata):
    store = DocumentStore(tmp_path / "archive")
    store.save(document, metadata)
    store.save(document, replace(metadata, source="autre"))
    assert len(store.list_documents()) == 2
    assert len(list(store.objects.iterdir())) == 1


@pytest.mark.parametrize("changes", [
    {"source": " "}, {"document_id": ""}, {"title": " "},
    {"acquired": "2026-02-30"}, {"acquired": "20260115"},
    {"published": "2025-13-01"}, {"period_start": "2025-12-31", "period_end": "2025-01-01"},
    {"period_start": None}, {"period_end": None}, {"published": ""},
])
def test_invalid_metadata_rejected_without_version(tmp_path, document, metadata, changes):
    store = DocumentStore(tmp_path / "archive")
    with pytest.raises(RegistryError):
        store.save(document, replace(metadata, **changes))
    assert store.list_documents() == []
    assert list(store.objects.iterdir()) == []
    assert list(store.staging.iterdir()) == []


def test_missing_file_and_unknown_revision(tmp_path, document, metadata):
    store = DocumentStore(tmp_path / "archive")
    with pytest.raises(RegistryError):
        store.save(tmp_path / "absent.pdf", metadata)
    with pytest.raises(RegistryError):
        store.save(document, metadata, revise=True)
    with pytest.raises(RegistryError):
        store.history(metadata.source, metadata.document_id)
    assert store.list_documents() == []
    assert list(store.staging.iterdir()) == []


def test_failed_insert_rolls_back_and_cleans_new_object(tmp_path, document, metadata, monkeypatch):
    store = DocumentStore(tmp_path / "archive")
    def fail(*args):
        raise sqlite3.OperationalError("échec simulé")
    monkeypatch.setattr(store, "_insert_version", fail)
    with pytest.raises(sqlite3.OperationalError):
        store.save(document, metadata)
    assert store.list_documents() == []
    assert list(store.objects.iterdir()) == []
    assert list(store.staging.iterdir()) == []
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("SELECT count(*) FROM documents").fetchone()[0] == 0


def test_failed_revision_preserves_previous_data(tmp_path, document, metadata, monkeypatch):
    store = DocumentStore(tmp_path / "archive")
    first = store.save(document, metadata)
    document.write_bytes(b"autre version")
    def fail(*args):
        raise sqlite3.OperationalError("échec simulé")
    monkeypatch.setattr(store, "_insert_version", fail)
    with pytest.raises(sqlite3.OperationalError):
        store.save(document, metadata, revise=True)
    assert len(store.history(metadata.source, metadata.document_id)) == 1
    assert [p.name for p in store.objects.iterdir()] == [first["sha256"]]
    assert list(store.staging.iterdir()) == []


def test_missing_or_corrupt_original_is_not_silently_accepted(tmp_path, document, metadata):
    store = DocumentStore(tmp_path / "archive")
    result = store.save(document, metadata)
    archived = store.objects / result["sha256"]
    archived.write_bytes(b"corrompu")
    with pytest.raises(RegistryError, match="corrompu"):
        store.save(document, metadata)
    archived.unlink()
    with pytest.raises(RegistryError, match="manquant"):
        store.save(document, metadata)
    assert len(store.history(metadata.source, metadata.document_id)) == 1


def test_concurrent_same_import_creates_one_version(tmp_path, document, metadata):
    store = DocumentStore(tmp_path / "archive")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: store.save(document, metadata), range(4)))
    assert sum(result["created"] for result in results) == 1
    assert len(store.history(metadata.source, metadata.document_id)) == 1
    assert len(list(store.objects.iterdir())) == 1


def test_cli_register_show_and_errors(tmp_path, document):
    storage = tmp_path / "archive"
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(storage)]
    args = ["--source", "source", "--document-id", "rapport", "--title", "Rapport",
            "--acquired", "2026-01-15"]
    run = lambda *a: subprocess.run(base + list(a), text=True, capture_output=True, check=False)
    saved = run("register", str(document), *args)
    assert saved.returncode == 0, saved.stderr
    assert json.loads(saved.stdout)["version"] == 1
    show = run("show", "--source", "source", "--document-id", "rapport")
    assert json.loads(show.stdout)[0]["published"] is None
    listing = run("list")
    assert len(json.loads(listing.stdout)) == 1
    missing = run("show", "--source", "source", "--document-id", "absent")
    assert missing.returncode == 1
    assert "introuvable" in missing.stderr


def test_failure_after_insert_rolls_back_new_version(tmp_path, document, metadata, monkeypatch):
    store = DocumentStore(tmp_path / "archive")
    original_insert = store._insert_version
    def fail_after_insert(*args):
        original_insert(*args)
        raise sqlite3.OperationalError("échec après insertion")
    monkeypatch.setattr(store, "_insert_version", fail_after_insert)
    with pytest.raises(sqlite3.OperationalError):
        store.save(document, metadata)
    assert store.list_documents() == []
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("SELECT count(*) FROM versions").fetchone()[0] == 0
    assert list(store.objects.iterdir()) == []


def test_failed_write_does_not_remove_existing_shared_object(tmp_path, document, metadata, monkeypatch):
    store = DocumentStore(tmp_path / "archive")
    first = store.save(document, metadata)
    def fail(*args):
        raise sqlite3.OperationalError("échec simulé")
    monkeypatch.setattr(store, "_insert_version", fail)
    with pytest.raises(sqlite3.OperationalError):
        store.save(document, replace(metadata, source="autre"))
    assert (store.objects / first["sha256"]).read_bytes() == document.read_bytes()
    assert len(store.list_documents()) == 1
