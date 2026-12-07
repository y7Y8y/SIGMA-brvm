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
from sigma_documents.issuer_observations import get_link, invalidate_link, list_links, save_link
from sigma_documents.issuers import save_issuer
from sigma_documents.observations import save_observation
from sigma_documents.store import ConflictError, DocumentStore, Metadata, RegistryError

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
        db.execute("DROP TABLE issuer_link_invalidations")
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


def test_invalidation_preserves_original_and_exposes_current_state(registry):
    store, _, _, extraction, issuer, obs = registry
    other = save_issuer(store, "autre", "ALPHA SA", extraction["id"], 1, QUOTE)["record"]
    before = save_link(store, "alpha", 1, obs["id"])["record"]
    untouched = save_link(store, "autre", 1, obs["id"])["record"]
    assert before["current_status"] == "a_verifier" and before["invalidation"] is None
    result = invalidate_link(store, before["id"], "  Mauvais périmètre  ")
    assert result["created"] is True
    after = result["record"]
    assert after["current_status"] == "invalide"
    assert after["link"] == before["link"] and after["link_sha256"] == before["link_sha256"]
    event = after["invalidation"]
    assert event["invalidation"]["reason"] == "Mauvais périmètre"
    assert event["invalidation"]["status"] == "invalide"
    assert event["invalidation"]["link_id"] == before["id"]
    assert event["invalidation"]["link_sha256"] == before["link_sha256"]
    assert event["recorded_at"] == event["invalidation"]["recorded_at"]
    assert event["recorded_at"].endswith("+00:00")
    assert get_link(store, before["id"]) == after
    assert list_links(store, "alpha") == [after]
    assert list_links(store, "autre") == [untouched]
    assert issuer["issuer"]["status"] == other["issuer"]["status"] == obs["observation"]["status"] == "a_verifier"
    assert invalidate_link(store, before["id"], "Mauvais périmètre") == {"created": False, "record": after}
    with pytest.raises(ConflictError, match="autre motif"):
        invalidate_link(store, before["id"], "Autre motif")
    with pytest.raises(ConflictError, match="réactivation"):
        save_link(store, "alpha", 1, obs["id"])
    assert get_link(store, before["id"]) == after


@pytest.mark.parametrize("reason", [None, "", " \n", 123])
def test_invalidation_requires_nonempty_reason(registry, reason):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    with pytest.raises(RegistryError, match="motif"):
        invalidate_link(store, link["id"], reason)
    assert get_link(store, link["id"]) == link


def test_invalidation_unknown_link_read_only_and_missing_original(registry):
    store, _, _, extraction, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    ro = DocumentStore(store.root, read_only=True)
    with pytest.raises(RegistryError, match="lecture seule"):
        invalidate_link(ro, link["id"], "motif")
    with pytest.raises(RegistryError, match="introuvable"):
        invalidate_link(store, "absent", "motif")
    (store.objects / extraction["original_sha256"]).unlink()
    result = invalidate_link(store, link["id"], "Original indisponible")
    assert result["created"] and result["record"]["current_status"] == "invalide"
    assert get_link(ro, link["id"]) == result["record"]


def test_invalidation_insert_failure_is_atomic(registry):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    with sqlite3.connect(store.db_path) as db:
        db.execute("CREATE TRIGGER fail_invalidation BEFORE INSERT ON issuer_link_invalidations BEGIN SELECT RAISE(ABORT, 'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        invalidate_link(store, link["id"], "motif")
    assert get_link(store, link["id"]) == link


def test_concurrent_invalidation_is_idempotent(registry):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: invalidate_link(store, link["id"], "motif"), range(6)))
    assert sum(result["created"] for result in results) == 1
    assert len({r["record"]["invalidation"]["id"] for r in results}) == 1


def test_competing_reasons_do_not_overwrite(registry):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    def attempt(reason):
        try:
            return invalidate_link(store, link["id"], reason)
        except ConflictError:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ["motif A", "motif B"]))
    assert sum(r is not None for r in results) == 1
    assert get_link(store, link["id"])["invalidation"]["invalidation"]["reason"] in {"motif A", "motif B"}


@pytest.mark.parametrize("kind", ["bad_hash", "rehash_status", "rehash_link_digest", "rehash_reason", "wrong_link"])
def test_invalidation_corruption_detected_on_read_and_backup(registry, tmp_path, kind):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    invalidate_link(store, link["id"], "motif")
    with sqlite3.connect(store.db_path) as db:
        payload = db.execute("SELECT payload FROM issuer_link_invalidations").fetchone()[0]
        data = json.loads(payload)
        if kind == "bad_hash":
            db.execute("UPDATE issuer_link_invalidations SET sha256=?", ("0" * 64,))
        elif kind == "wrong_link":
            db.execute("UPDATE issuer_link_invalidations SET link_id='absent'")
        else:
            if kind == "rehash_status":
                data["status"] = "valide"
            elif kind == "rehash_link_digest":
                data["link_sha256"] = "0" * 64
            else:
                data["reason"] = " "
            encoded = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            db.execute("UPDATE issuer_link_invalidations SET payload=?, sha256=?", (encoded, hashlib.sha256(encoded.encode()).hexdigest()))
    if kind != "wrong_link":
        with pytest.raises(RegistryError):
            get_link(store, link["id"])
        with pytest.raises(RegistryError):
            list_links(store, "alpha")
    with pytest.raises(RegistryError):
        create_backup(store.root, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_invalidation_backup_verify_and_restore(registry, tmp_path):
    store, _, _, _, _, obs = registry
    initial = save_link(store, "alpha", 1, obs["id"])["record"]
    invalidated = invalidate_link(store, initial["id"], "Erreur de lecture")["record"]
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    assert verify_backup(backup)["valid"]
    restore_backup(backup, tmp_path / "restored")
    restored = DocumentStore(tmp_path / "restored", read_only=True)
    assert get_link(restored, initial["id"]) == invalidated
    assert list_links(restored, "alpha") == [invalidated]
    with sqlite3.connect(backup / "registry.sqlite3") as db:
        db.execute("UPDATE issuer_link_invalidations SET payload='{}'")
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["database_sha256"] = DocumentStore._hash_file(backup / "registry.sqlite3")
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(RegistryError, match="Empreinte de l'invalidation"):
        verify_backup(backup)
    with pytest.raises(RegistryError):
        restore_backup(backup, tmp_path / "bad-restore")
    assert not (tmp_path / "bad-restore").exists()


def test_v7_backup_migration_and_failed_migration(registry, tmp_path, monkeypatch):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("PRAGMA user_version=7")
    create_backup(store.root, tmp_path / "backup-v7")
    assert verify_backup(tmp_path / "backup-v7")["valid"]
    restore_backup(tmp_path / "backup-v7", tmp_path / "restored")
    with pytest.raises(RegistryError, match="lecture seule"):
        DocumentStore(tmp_path / "restored", read_only=True)
    with monkeypatch.context() as m:
        m.setattr(store_module, "_LINK_INVALIDATIONS_SCHEMA", "CREATE TABLE invalid (")
        with pytest.raises(sqlite3.Error):
            DocumentStore(tmp_path / "restored")
    with sqlite3.connect(tmp_path / "restored" / "registry.sqlite3") as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 7
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE name='issuer_link_invalidations'").fetchone()[0] == 0
    migrated = DocumentStore(tmp_path / "restored")
    assert get_link(migrated, link["id"]) == link
    assert invalidate_link(migrated, link["id"], "motif")["record"]["current_status"] == "invalide"
    assert verify_backup(tmp_path / "backup-v7")["valid"]


def test_invalidation_cli(registry):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    def run(*args):
        return subprocess.run(base + list(args), text=True, capture_output=True, check=False)
    assert run("issuer-link-invalidate", "--id", link["id"]).returncode != 0
    outcome = run("issuer-link-invalidate", "--id", link["id"], "--reason", "mauvaise attribution")
    assert outcome.returncode == 0, outcome.stderr
    record = json.loads(outcome.stdout)["record"]
    assert record["current_status"] == "invalide"
    shown = run("show-issuer-link", "--id", link["id"])
    assert shown.returncode == 0 and json.loads(shown.stdout) == record
    listed = run("list-issuer-links", "--key", "alpha")
    assert listed.returncode == 0 and json.loads(listed.stdout) == [record]
    assert run("issuer-link-invalidate", "--id", link["id"], "--reason", "autre").returncode == 1


def test_invalidation_rejects_corrupt_link_without_creating_event(registry):
    store, _, _, _, _, obs = registry
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE issuer_observation_links SET payload='{}' WHERE id=?", (link["id"],))
    with pytest.raises(RegistryError, match="Empreinte du lien"):
        invalidate_link(store, link["id"], "motif")
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM issuer_link_invalidations").fetchone()[0] == 0


def test_invalidation_does_not_transfer_to_new_link(registry):
    store, _, _, extraction, _, obs = registry
    previous = save_link(store, "alpha", 1, obs["id"])["record"]
    invalidated = invalidate_link(store, previous["id"], "Mauvais lien")["record"]
    revised = save_issuer(store, "alpha", "ALPHA", extraction["id"], 1, QUOTE, revise=True)["record"]
    another = save_link(store, "alpha", revised["version"], obs["id"])["record"]
    assert list_links(store, "alpha", 1) == [invalidated]
    assert list_links(store, "alpha", 2) == [another]
    assert another["current_status"] == "a_verifier" and another["invalidation"] is None
