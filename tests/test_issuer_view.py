import hashlib
import json
import sqlite3
import subprocess
import sys

import pymupdf
import pytest

from sigma_documents import issuer_view as view_module
from sigma_documents.backup import create_backup, restore_backup
from sigma_documents.extraction_store import save_extraction
from sigma_documents.issuer_observations import invalidate_link, save_link
from sigma_documents.issuer_view import issuer_view
from sigma_documents.issuers import save_issuer
from sigma_documents.normalization import save_normalization
from sigma_documents.observations import save_observation
from sigma_documents.store import DocumentStore, Metadata, RegistryError

QUOTE = "ALPHA SA resultat 1,234"
ZERO = "ALPHA SA dette 0"
UNLINKED = "ALPHA SA ventes 42"


@pytest.fixture
def registry(tmp_path):
    path = tmp_path / "document.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), QUOTE)
        page.insert_text((72, 100), ZERO)
        page.insert_text((72, 130), UNLINKED)
        pdf.save(path)
    store = DocumentStore(tmp_path / "store")
    store.save(path, Metadata("source", "document", "Fictif", "2026-01-01"))
    extraction = save_extraction(store, "source", "document")
    issuer = save_issuer(store, "alpha", "ALPHA SA", extraction["id"], 1, QUOTE)["record"]
    observation = save_observation(store, extraction["id"], 1, QUOTE, "resultat", "1,234")["record"]
    zero = save_observation(store, extraction["id"], 1, ZERO, "dette", "0")["record"]
    unlinked = save_observation(store, extraction["id"], 1, UNLINKED, "ventes", "42")["record"]
    return store, extraction, issuer, observation, zero, unlinked


def test_empty_view_does_not_invent_data(registry):
    store, _, issuer, _, _, _ = registry
    view = issuer_view(store, "alpha")
    assert view["issuer_id"] == issuer["id"] and view["issuer_key"] == "alpha"
    assert view["issuer_versions"] == [issuer]
    assert view["issuer_version_filter"] is None
    assert view["links"] == []
    assert view["financial_validation"] == "non_evaluee"
    assert view["generated_at"].endswith("+00:00")


def test_descriptive_view_preserves_all_interpretations_and_zero(registry):
    store, extraction, issuer, obs, zero, unlinked = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    zero_link = save_link(store, "alpha", 1, zero["id"])["record"]
    n1 = save_normalization(store, obs["id"], "virgule", "aucun")["record"]
    n2 = save_normalization(store, obs["id"], "aucun", "virgule")["record"]
    other_issuer = save_issuer(store, "autre", "ALPHA SA", extraction["id"], 1, QUOTE)["record"]
    save_link(store, "autre", 1, unlinked["id"])
    view = issuer_view(store, "alpha")
    assert view["issuer_versions"] == [issuer] and view["issuer_id"] != other_issuer["id"]
    assert len(view["links"]) == 2
    by_id = {entry["link"]["id"]: entry for entry in view["links"]}
    item = by_id[link["id"]]
    assert item["link"] == link and item["observation"] == obs
    assert item["observation"]["observation"]["quote"] == QUOTE
    assert item["observation"]["document_version"] == 1
    assert item["observation"]["original_sha256"] == extraction["original_sha256"]
    assert {n["id"] for n in item["normalizations"]} == {n1["id"], n2["id"]}
    assert {n["normalization"]["decimal_text"] for n in item["normalizations"]} == {"1.234", "1234"}
    assert all(n["normalization"]["status"] == "a_verifier" for n in item["normalizations"])
    assert by_id[zero_link["id"]]["observation"]["observation"]["raw_value"] == "0"
    assert by_id[zero_link["id"]]["normalizations"] == []
    assert unlinked["id"] not in {item["observation"]["id"] for item in view["links"]}


def test_invalidation_and_version_filter_do_not_hide_history(registry):
    store, extraction, first, obs, _, _ = registry
    old_link = save_link(store, "alpha", 1, obs["id"])["record"]
    invalidated = invalidate_link(store, old_link["id"], "Attribution incertaine")["record"]
    second = save_issuer(store, "alpha", "ALPHA", extraction["id"], 1, QUOTE, revise=True)["record"]
    new_link = save_link(store, "alpha", 2, obs["id"])["record"]
    view = issuer_view(store, "alpha")
    assert view["issuer_versions"] == [first, second]
    assert [item["link"] for item in view["links"]] == [invalidated, new_link]
    assert view["links"][0]["link"]["current_status"] == "invalide"
    assert view["links"][1]["link"]["current_status"] == "a_verifier"
    view["links"][0]["observation"]["observation"]["raw_value"] = "local change"
    assert view["links"][1]["observation"]["observation"]["raw_value"] == "1,234"
    filtered = issuer_view(store, "alpha", 2)
    assert filtered["issuer_versions"] == [second] and filtered["issuer_version_filter"] == 2
    assert [item["link"] for item in filtered["links"]] == [new_link]
    assert issuer_view(store, "alpha", 1)["links"][0]["link"] == invalidated


@pytest.mark.parametrize("key,version", [("missing", None), ("", None), ("alpha", 0), ("alpha", True),
                                          ("alpha", "1"), ("alpha", 2)])
def test_invalid_input_fails(registry, key, version):
    store, _, _, _, _, _ = registry
    with pytest.raises(RegistryError):
        issuer_view(store, key, version)


@pytest.mark.parametrize("kind", ["link", "invalidation", "observation", "normalization", "issuer"])
def test_inconsistent_components_refuse_view(registry, kind):
    store, _, issuer, obs, _, _ = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    invalidate_link(store, link["id"], "motif")
    normalization = save_normalization(store, obs["id"], "virgule", "aucun")["record"]
    with sqlite3.connect(store.db_path) as db:
        if kind == "link":
            db.execute("UPDATE issuer_observation_links SET payload='{}' WHERE id=?", (link["id"],))
        elif kind == "invalidation":
            db.execute("UPDATE issuer_link_invalidations SET payload='{}' WHERE link_id=?", (link["id"],))
        elif kind == "observation":
            db.execute("UPDATE observations SET payload='{}' WHERE id=?", (obs["id"],))
        elif kind == "normalization":
            db.execute("UPDATE normalizations SET payload='{}' WHERE id=?", (normalization["id"],))
        else:
            db.execute("UPDATE issuer_versions SET payload='{}' WHERE issuer_id=?", (issuer["id"],))
    with pytest.raises(RegistryError):
        issuer_view(store, "alpha")


def test_no_live_original_check_and_no_database_writes(registry):
    store, extraction, _, obs, _, _ = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    (store.objects / extraction["original_sha256"]).unlink()
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    ro = DocumentStore(store.root, read_only=True)
    assert issuer_view(ro, "alpha")["links"][0]["link"] == link
    assert issuer_view(store, "alpha")["links"][0]["link"] == link
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before


def test_view_is_a_consistent_sqlite_snapshot_even_if_link_invalidated_during_read(registry, monkeypatch):
    store, _, _, obs, _, _ = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() == "wal"
    original = view_module._with_status
    def invalidate_during_read(db, item):
        invalidate_link(store, link["id"], "Après début de la lecture")
        return original(db, item)
    with monkeypatch.context() as m:
        m.setattr(view_module, "_with_status", invalidate_during_read)
        before = issuer_view(store, "alpha")
    after = issuer_view(store, "alpha")
    assert before["links"][0]["link"]["current_status"] == "a_verifier"
    assert after["links"][0]["link"]["current_status"] == "invalide"


def test_restored_view_and_older_schema_read_only_behavior(registry, tmp_path):
    store, _, _, obs, _, _ = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    invalidate_link(store, link["id"], "motif")
    before = issuer_view(store, "alpha")
    create_backup(store.root, tmp_path / "backup")
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    restored = issuer_view(DocumentStore(tmp_path / "restored", read_only=True), "alpha")
    assert {k: v for k, v in restored.items() if k != "generated_at"} == {k: v for k, v in before.items() if k != "generated_at"}
    with sqlite3.connect(tmp_path / "restored" / "registry.sqlite3") as db:
        db.execute("PRAGMA user_version=7")
    result = subprocess.run([sys.executable, "-m", "sigma_documents", "--storage", str(tmp_path / "restored"),
                             "issuer-view", "--key", "alpha"], text=True, capture_output=True)
    assert result.returncode == 1 and "lecture seule" in result.stderr
    with sqlite3.connect(tmp_path / "restored" / "registry.sqlite3") as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7


def test_cli_json_missing_registry_and_read_only(registry, tmp_path):
    store, _, _, obs, _, _ = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    command = ["issuer-view", "--key", "alpha", "--issuer-version", "1"]
    result = subprocess.run(base + command, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["links"][0]["link"] == link
    assert data["financial_validation"] == "non_evaluee"
    assert subprocess.run(base + ["issuer-view", "--key", "absent"], capture_output=True).returncode == 1
    absent = tmp_path / "absent"
    missing = subprocess.run([sys.executable, "-m", "sigma_documents", "--storage", str(absent)] + command,
                             text=True, capture_output=True)
    assert missing.returncode == 1 and not absent.exists()
