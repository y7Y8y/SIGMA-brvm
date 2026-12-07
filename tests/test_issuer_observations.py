import hashlib
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pymupdf
import pytest

from sigma_documents import store as store_module
from sigma_documents.backup import create_backup, restore_backup, verify_backup
from sigma_documents.extraction_store import save_extraction
from sigma_documents.issuer_observations import get_link, list_links, save_link
from sigma_documents.issuers import save_issuer
from sigma_documents.observations import save_observation
from sigma_documents.store import DocumentStore, Metadata, RegistryError

QUOTE = "Entreprise ALPHA SA resultat 100"


@pytest.fixture
def registry(tmp_path):
    path = tmp_path / "source.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), QUOTE)
        pdf.save(path)
    store = DocumentStore(tmp_path / "registry")
    meta = Metadata("source", "doc", "Titre", "2026-01-01")
    store.save(path, meta)
    extraction = save_extraction(store, "source", "doc")
    issuer = save_issuer(store, "alpha", "ALPHA SA", extraction["id"], 1, QUOTE)["record"]
    observation = save_observation(store, extraction["id"], 1, QUOTE, "resultat", "100")["record"]
    return store, path, meta, extraction, issuer, observation


def test_manual_link_provenance_idempotency_and_read_only(registry):
    store, _, _, extraction, issuer, observation = registry
    saved = save_link(store, "alpha", 1, observation["id"])
    assert saved["created"]
    record = saved["record"]
    link = record["link"]
    assert link["status"] == "a_verifier"
    assert link["issuer_id"] == issuer["id"] and link["issuer_version"] == 1
    assert link["issuer_sha256"] == issuer["issuer_sha256"]
    assert link["observation_id"] == observation["id"] and link["observation_sha256"] == observation["observation_sha256"]
    assert (link["source"], link["document_id"], link["document_version"]) == ("source", "doc", 1)
    assert link["original_sha256"] == extraction["original_sha256"]
    assert save_link(store, "alpha", 1, observation["id"]) == {"created": False, "record": record}
    ro = DocumentStore(store.root, read_only=True)
    assert get_link(ro, record["id"]) == record
    assert list_links(ro, "alpha") == list_links(ro, "alpha", 1) == [record]
    with pytest.raises(RegistryError, match="lecture seule"):
        save_link(ro, "alpha", 1, observation["id"])


@pytest.mark.parametrize("key,version,obs", [("missing", 1, "valid"), ("alpha", 0, "valid"),
    ("alpha", True, "valid"), ("alpha", 2, "valid"), ("alpha", 1, "missing"), (" ", 1, "valid")])
def test_invalid_arguments_do_not_write(registry, key, version, obs):
    store, _, _, _, _, observation = registry
    with pytest.raises(RegistryError):
        save_link(store, key, version, observation["id"] if obs == "valid" else obs)
    assert list_links(store, "alpha") == []


def test_version_is_explicit_and_different_document_versions_are_refused(registry, tmp_path):
    store, _, meta, extraction, issuer, observation = registry
    first = save_link(store, "alpha", 1, observation["id"])["record"]
    path = tmp_path / "new.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), QUOTE + " mise a jour")
        pdf.save(path)
    store.save(path, meta, revise=True)
    ex2 = save_extraction(store, "source", "doc")
    issuer2 = save_issuer(store, "alpha", "ALPHA SA", ex2["id"], 1, QUOTE + " mise a jour", revise=True)["record"]
    obs2 = save_observation(store, ex2["id"], 1, QUOTE, "resultat", "100")["record"]
    for version, obs in [(1, obs2), (2, observation)]:
        with pytest.raises(RegistryError, match="même version du document"):
            save_link(store, "alpha", version, obs["id"])
    second = save_link(store, "alpha", 2, obs2["id"])["record"]
    assert second["link"]["issuer_sha256"] == issuer2["issuer_sha256"]
    assert second["link"]["document_version"] == 2
    assert list_links(store, "alpha", 1) == [first]
    assert list_links(store, "alpha", 2) == [second]
    assert list_links(store, "alpha") == [first, second]
    assert get_link(store, first["id"]) == first


def test_different_document_id_refused_even_if_original_identical(registry):
    store, path, _, _, _, observation = registry
    store.save(path, Metadata("source", "other", "Titre", "2026-01-01"))
    extraction = save_extraction(store, "source", "other")
    other = save_observation(store, extraction["id"], 1, QUOTE, "resultat", "100")["record"]
    with pytest.raises(RegistryError, match="même version du document"):
        save_link(store, "alpha", 1, other["id"])
    assert list_links(store, "alpha") == []


def test_no_automatic_attribution_or_uniqueness_across_candidates(registry):
    store, _, _, extraction, _, obs = registry
    save_issuer(store, "autre", "ALPHA SA", extraction["id"], 1, QUOTE)
    assert list_links(store, "alpha") == list_links(store, "autre") == []
    a = save_link(store, "alpha", 1, obs["id"])["record"]
    b = save_link(store, "autre", 1, obs["id"])["record"]
    assert a["id"] != b["id"]
    assert b["link"]["status"] == "a_verifier"


def test_original_missing_or_corrupt_refuses_new_and_repeat_links(registry):
    store, _, _, extraction, _, obs = registry
    saved = save_link(store, "alpha", 1, obs["id"])["record"]
    archived = store.objects / extraction["original_sha256"]
    archived.write_bytes(b"damage")
    with pytest.raises(RegistryError, match="Empreinte de l'original"):
        save_link(store, "alpha", 1, obs["id"])
    assert get_link(store, saved["id"]) == saved
    archived.unlink()
    with pytest.raises(RegistryError, match="absent"):
        save_link(store, "alpha", 1, obs["id"])


def test_failed_insert_rolls_back(registry):
    store, _, _, _, _, obs = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("CREATE TRIGGER fail_link BEFORE INSERT ON issuer_observation_links BEGIN SELECT RAISE(ABORT, 'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        save_link(store, "alpha", 1, obs["id"])
    assert list_links(store, "alpha") == []


def test_concurrent_repeats_only_one_insert(registry):
    store, _, _, _, _, obs = registry
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: save_link(store, "alpha", 1, obs["id"]), range(6)))
    assert sum(r["created"] for r in results) == 1
    assert len({r["record"]["id"] for r in results}) == 1
    assert len(list_links(store, "alpha")) == 1


@pytest.mark.parametrize("tamper", ["hash", "rehashed_payload", "reference", "observation"])
def test_tampering_detected_on_read_and_backup(registry, tmp_path, tamper):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    with sqlite3.connect(store.db_path) as db:
        if tamper == "hash":
            db.execute("UPDATE issuer_observation_links SET sha256 = ?", ("0" * 64,))
        elif tamper == "rehashed_payload":
            data = link["link"] | {"status": "valide"}
            payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            db.execute("UPDATE issuer_observation_links SET payload=?, sha256=?", (payload, hashlib.sha256(payload.encode()).hexdigest()))
        elif tamper == "reference":
            db.execute("UPDATE issuer_observation_links SET observation_id='absent'")
        else:
            db.execute("UPDATE observations SET sha256=? WHERE id=?", ("0" * 64, obs["id"]))
    with pytest.raises(RegistryError):
        get_link(store, link["id"])
    with pytest.raises(RegistryError):
        create_backup(store.root, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_backup_restore(registry, tmp_path):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    create_backup(store.root, tmp_path / "backup")
    assert verify_backup(tmp_path / "backup")["valid"]
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    restored = DocumentStore(tmp_path / "restored", read_only=True)
    assert get_link(restored, link["id"]) == link
    assert list_links(restored, "alpha") == [link]


def test_v6_backup_migration_and_failed_migration(registry, tmp_path, monkeypatch):
    store, _, _, _, issuer, obs = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("PRAGMA user_version=6")
    create_backup(store.root, tmp_path / "backup-v6")
    assert verify_backup(tmp_path / "backup-v6")["valid"]
    restore_backup(tmp_path / "backup-v6", tmp_path / "restored")
    with pytest.raises(RegistryError, match="lecture seule"):
        DocumentStore(tmp_path / "restored", read_only=True)
    with monkeypatch.context() as m:
        m.setattr(store_module, "_ISSUER_OBSERVATION_LINKS_SCHEMA", "CREATE TABLE invalid (")
        with pytest.raises(sqlite3.Error):
            DocumentStore(tmp_path / "restored")
    with sqlite3.connect(tmp_path / "restored" / "registry.sqlite3") as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 6
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE name='issuer_observation_links'").fetchone()[0] == 0
    upgraded = DocumentStore(tmp_path / "restored")
    assert list_links(upgraded, "alpha") == []
    assert save_link(upgraded, "alpha", 1, obs["id"])["record"]["link"]["issuer_id"] == issuer["id"]
    assert verify_backup(tmp_path / "backup-v6")["valid"]


def test_cli(registry, tmp_path):
    store, _, _, _, _, obs = registry
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    def run(*args):
        return subprocess.run(base + list(args), text=True, capture_output=True, check=False)
    add = run("issuer-link-add", "--key", "alpha", "--issuer-version", "1", "--observation-id", obs["id"])
    assert add.returncode == 0, add.stderr
    link = json.loads(add.stdout)["record"]
    listed = run("list-issuer-links", "--key", "alpha", "--issuer-version", "1")
    assert listed.returncode == 0 and json.loads(listed.stdout) == [link]
    shown = run("show-issuer-link", "--id", link["id"])
    assert shown.returncode == 0 and json.loads(shown.stdout) == link
    assert run("issuer-link-add", "--key", "alpha", "--observation-id", obs["id"]).returncode != 0
    assert run("show-issuer-link", "--id", "unknown").returncode == 1


def test_different_extractions_of_same_document_version_are_allowed(registry):
    store, _, _, extraction, _, _ = registry
    another = save_extraction(store, "source", "doc")
    assert extraction["id"] != another["id"]
    obs = save_observation(store, another["id"], 1, QUOTE, "resultat", "100")["record"]
    assert save_link(store, "alpha", 1, obs["id"])["record"]["link"]["status"] == "a_verifier"


def test_backup_rejects_link_corruption_even_with_new_database_digest(registry, tmp_path):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    with sqlite3.connect(backup / "registry.sqlite3") as db:
        db.execute("UPDATE issuer_observation_links SET payload='{}' WHERE id=?", (link["id"],))
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["database_sha256"] = DocumentStore._hash_file(backup / "registry.sqlite3")
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(RegistryError, match="Empreinte du lien"):
        verify_backup(backup)
    with pytest.raises(RegistryError):
        restore_backup(backup, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()
    assert get_link(store, link["id"]) == link
