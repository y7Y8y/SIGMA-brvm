import hashlib
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pymupdf
import pytest

from sigma_documents.backup import create_backup, restore_backup, verify_backup
from sigma_documents.extraction_store import save_extraction
from sigma_documents.issuer_observations import get_link, invalidate_link, list_links, save_link
from sigma_documents.issuer_view import issuer_view
from sigma_documents.issuers import save_issuer
from sigma_documents.observations import save_observation
from sigma_documents.store import ConflictError, DocumentStore, Metadata, RegistryError

IDENTITY = "ALPHA SA est une entreprise"
METRIC = "resultat 100"


@pytest.fixture
def registry(tmp_path):
    def pdf_file(name, text):
        path = tmp_path / name
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), text)
            pdf.save(path)
        return path
    id_file = pdf_file("id.pdf", IDENTITY)
    obs_file = pdf_file("result.pdf", METRIC)
    store = DocumentStore(tmp_path / "registry")
    store.save(id_file, Metadata("source-a", "identite", "Identité", "2026-01-01"))
    id_extraction = save_extraction(store, "source-a", "identite")
    issuer = save_issuer(store, "alpha", "ALPHA SA", id_extraction["id"], 1, IDENTITY)["record"]
    store.save(obs_file, Metadata("source-b", "resultat", "Résultat", "2026-01-02"))
    obs_extraction = save_extraction(store, "source-b", "resultat")
    obs = save_observation(store, obs_extraction["id"], 1, METRIC, "resultat", "100")["record"]
    return store, id_file, obs_file, id_extraction, obs_extraction, issuer, obs


def test_explicit_cross_document_link_records_both_exact_provenances(registry):
    store, _, _, id_ext, obs_ext, issuer, obs = registry
    with pytest.raises(RegistryError, match="autorisation explicite"):
        save_link(store, "alpha", 1, obs["id"])
    assert list_links(store, "alpha") == []
    added = save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)
    assert added["created"]
    rec = added["record"]
    payload = rec["link"]
    assert payload["schema_version"] == 2
    assert payload["method"] == "association-manuelle-interdocuments-v2"
    assert payload["issuer_id"] == issuer["id"] and payload["issuer_sha256"] == issuer["issuer_sha256"]
    assert payload["observation_id"] == obs["id"] and payload["observation_sha256"] == obs["observation_sha256"]
    assert payload["issuer_document"] == {
        "source": "source-a", "document_id": "identite", "document_version": 1,
        "original_sha256": id_ext["original_sha256"], "extraction_id": id_ext["id"],
        "extraction_sha256": id_ext["extraction_sha256"], "page": 1}
    assert payload["observation_document"] == {
        "source": "source-b", "document_id": "resultat", "document_version": 1,
        "original_sha256": obs_ext["original_sha256"], "extraction_id": obs_ext["id"],
        "extraction_sha256": obs_ext["extraction_sha256"], "page": 1}
    assert payload["source"] == "source-b" and payload["document_id"] == "resultat"
    assert payload["status"] == rec["current_status"] == "a_verifier"
    assert get_link(store, rec["id"]) == rec
    assert list_links(store, "alpha") == [rec]
    assert save_link(store, "alpha", 1, obs["id"], allow_cross_document=True) == {"created": False, "record": rec}
    with pytest.raises(RegistryError, match="autorisation explicite"):
        save_link(store, "alpha", 1, obs["id"])
    view = issuer_view(store, "alpha")
    assert view["links"][0]["link"] == rec and view["links"][0]["observation"] == obs
    assert view["issuer_versions"][0] == issuer and view["financial_validation"] == "non_evaluee"


def test_other_version_same_document_and_same_content_other_source_require_opt_in(registry):
    store, id_file, obs_file, id_ext, obs_ext, issuer, obs = registry
    store.save(obs_file, Metadata("source-b", "resultat", "Version 2", "2026-02-01"), revise=True)
    ex2 = save_extraction(store, "source-b", "resultat")
    # A candidate sourced to the observation's document, for this synthetic case.
    save_issuer(store, "autre", "resultat", obs_ext["id"], 1, METRIC)
    obs2 = save_observation(store, ex2["id"], 1, METRIC, "resultat", "100")["record"]
    with pytest.raises(RegistryError, match="autorisation explicite"):
        save_link(store, "autre", 1, obs2["id"])
    link = save_link(store, "autre", 1, obs2["id"], allow_cross_document=True)["record"]
    assert link["link"]["issuer_document"]["document_version"] == 1
    assert link["link"]["observation_document"]["document_version"] == 2
    store.save(id_file, Metadata("source-c", "identite", "copie", "2026-01-01"))
    copy_ext = save_extraction(store, "source-c", "identite")
    copy_obs = save_observation(store, copy_ext["id"], 1, IDENTITY, "entreprise", "ALPHA SA")["record"]
    assert copy_ext["original_sha256"] == id_ext["original_sha256"]
    with pytest.raises(RegistryError, match="autorisation explicite"):
        save_link(store, "alpha", 1, copy_obs["id"])
    copy_link = save_link(store, "alpha", 1, copy_obs["id"], allow_cross_document=True)["record"]
    assert copy_link["link"]["schema_version"] == 2
    assert copy_link["link"]["issuer_document"]["source"] == "source-a"
    assert copy_link["link"]["observation_document"]["source"] == "source-c"


def test_flag_with_same_document_keeps_old_v1_format(registry):
    store, _, _, id_ext, _, _, _ = registry
    obs = save_observation(store, id_ext["id"], 1, IDENTITY, "entreprise", "ALPHA SA")["record"]
    link = save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)["record"]
    assert link["link"]["schema_version"] == 1
    assert "issuer_document" not in link["link"]
    assert save_link(store, "alpha", 1, obs["id"])["record"] == link


@pytest.mark.parametrize("value", [None, 0, 1, "true", [], {}])
def test_cross_document_flag_requires_actual_bool(registry, value):
    store, _, _, _, _, _, obs = registry
    with pytest.raises(RegistryError, match="explicite"):
        save_link(store, "alpha", 1, obs["id"], allow_cross_document=value)
    assert list_links(store, "alpha") == []


@pytest.mark.parametrize("side,mode", [("identity", "missing"), ("identity", "corrupt"),
                                      ("observation", "missing"), ("observation", "corrupt")])
def test_both_originals_checked_before_create_and_repeat(registry, side, mode):
    store, _, _, id_ext, obs_ext, _, obs = registry
    first = save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)["record"]
    path = store.objects / (id_ext if side == "identity" else obs_ext)["original_sha256"]
    if mode == "missing":
        path.unlink()
    else:
        path.write_bytes(b"bad")
    with pytest.raises(RegistryError, match="Original archivé absent|Empreinte de l'original"):
        save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)
    assert get_link(store, first["id"]) == first
    assert invalidate_link(store, first["id"], "Original absent ou altéré")["record"]["current_status"] == "invalide"


@pytest.mark.parametrize("field", ["issuer_source", "issuer_digest", "observation_page", "status", "schema"])
def test_rehashed_cross_document_tampering_is_rejected(registry, tmp_path, field):
    store, _, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)["record"]
    data = link["link"]
    if field == "issuer_source":
        data["issuer_document"]["source"] = "faux"
    elif field == "issuer_digest":
        data["issuer_document"]["original_sha256"] = "0" * 64
    elif field == "observation_page":
        data["observation_document"]["page"] = 2
    elif field == "status":
        data["status"] = "valide"
    else:
        data["schema_version"] = 1
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE issuer_observation_links SET payload=?, sha256=? WHERE id=?",
                   (payload, hashlib.sha256(payload.encode()).hexdigest(), link["id"]))
    with pytest.raises(RegistryError, match="provenance incohérente"):
        get_link(store, link["id"])
    with pytest.raises(RegistryError):
        create_backup(store.root, tmp_path / "backup-bad")


def test_concurrent_cross_document_create_idempotent(registry):
    store, _, _, _, _, _, obs = registry
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: save_link(store, "alpha", 1, obs["id"], allow_cross_document=True), range(5)))
    assert sum(r["created"] for r in results) == 1
    assert len({r["record"]["id"] for r in results}) == 1


def test_cross_link_invalidation_backup_and_restore(registry, tmp_path):
    store, _, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)["record"]
    invalid = invalidate_link(store, link["id"], "Mauvaise entreprise")["record"]
    with pytest.raises(ConflictError, match="réactivation"):
        save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)
    create_backup(store.root, tmp_path / "backup")
    assert verify_backup(tmp_path / "backup")["valid"]
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    restored = DocumentStore(tmp_path / "restored", read_only=True)
    assert get_link(restored, link["id"]) == invalid
    assert issuer_view(restored, "alpha")["links"][0]["link"] == invalid
    backup_db = tmp_path / "backup" / "registry.sqlite3"
    with sqlite3.connect(backup_db) as db:
        db.execute("PRAGMA user_version=8")
    manifest_path = tmp_path / "backup" / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["database_sha256"] = DocumentStore._hash_file(backup_db)
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(RegistryError, match="provenance incohérente"):
        verify_backup(tmp_path / "backup")


def test_v8_backup_migrates_without_modifying_legacy_records(registry, tmp_path):
    store, _, _, id_ext, _, _, _ = registry
    obs = save_observation(store, id_ext["id"], 1, IDENTITY, "entreprise", "ALPHA SA")["record"]
    old = save_link(store, "alpha", 1, obs["id"])["record"]
    old = invalidate_link(store, old["id"], "motif")["record"]
    with sqlite3.connect(store.db_path) as db:
        db.execute("PRAGMA user_version=8")
    create_backup(store.root, tmp_path / "backup-v8")
    assert verify_backup(tmp_path / "backup-v8")["valid"]
    restore_backup(tmp_path / "backup-v8", tmp_path / "restored")
    with pytest.raises(RegistryError, match="lecture seule"):
        DocumentStore(tmp_path / "restored", read_only=True)
    migrated = DocumentStore(tmp_path / "restored")
    with sqlite3.connect(migrated.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 9
    assert get_link(migrated, old["id"]) == old
    assert verify_backup(tmp_path / "backup-v8")["valid"]


def test_cli_requires_explicit_opt_in(registry):
    store, _, _, _, _, _, obs = registry
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root), "issuer-link-add",
            "--key", "alpha", "--issuer-version", "1", "--observation-id", obs["id"]]
    refusal = subprocess.run(base, text=True, capture_output=True)
    assert refusal.returncode == 1 and "autorisation explicite" in refusal.stderr
    result = subprocess.run(base + ["--allow-cross-document"], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["record"]["link"]["schema_version"] == 2


def test_failed_v8_migration_rolls_back_and_preserves_records(registry, monkeypatch):
    store, _, _, id_ext, _, _, _ = registry
    obs = save_observation(store, id_ext["id"], 1, IDENTITY, "entreprise", "ALPHA SA")["record"]
    old = save_link(store, "alpha", 1, obs["id"])["record"]
    with sqlite3.connect(store.db_path) as db:
        db.execute("PRAGMA user_version=8")
    connect = DocumentStore._connect
    def restricted(self):
        db = connect(self)
        def authorize(action, arg1, arg2, dbname, trigger):
            if action == sqlite3.SQLITE_PRAGMA and arg1.lower() == "user_version" and arg2 == "9":
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        db.set_authorizer(authorize)
        return db
    with monkeypatch.context() as m:
        m.setattr(DocumentStore, "_connect", restricted)
        with pytest.raises(sqlite3.DatabaseError):
            DocumentStore(store.root)
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8
    upgraded = DocumentStore(store.root)
    assert get_link(upgraded, old["id"]) == old


def test_concurrent_v8_migration(registry):
    store, _, _, _, _, _, obs = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("PRAGMA user_version=8")
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: DocumentStore(store.root), range(6)))
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 9
    assert all(list_links(s, "alpha") == [] for s in results)
    assert save_link(results[0], "alpha", 1, obs["id"], allow_cross_document=True)["created"]


@pytest.mark.parametrize("side", ["identity", "observation"])
def test_missing_original_prevents_initial_link(registry, side):
    store, _, _, id_ext, obs_ext, _, obs = registry
    (store.objects / (id_ext if side == "identity" else obs_ext)["original_sha256"]).unlink()
    with pytest.raises(RegistryError, match="Original archivé absent"):
        save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)
    assert list_links(store, "alpha") == []


def test_legacy_and_cross_links_coexist_and_restore(registry, tmp_path):
    store, _, _, id_ext, _, _, obs = registry
    same_obs = save_observation(store, id_ext["id"], 1, IDENTITY, "entreprise", "ALPHA SA")["record"]
    legacy = save_link(store, "alpha", 1, same_obs["id"])["record"]
    cross = save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)["record"]
    create_backup(store.root, tmp_path / "backup")
    assert verify_backup(tmp_path / "backup")["valid"]
    restore_backup(tmp_path / "backup", tmp_path / "restore")
    restored = DocumentStore(tmp_path / "restore", read_only=True)
    assert list_links(restored, "alpha") == [legacy, cross]
    assert [i["link"]["link"]["schema_version"] for i in issuer_view(restored, "alpha")["links"]] == [1, 2]
