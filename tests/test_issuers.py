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
from sigma_documents.issuers import issuer_history, list_issuers, save_issuer
from sigma_documents.normalization import save_normalization
from sigma_documents.observations import save_observation
from sigma_documents.quality_history import get_quality_report, save_quality_report
from sigma_documents.store import ConflictError, DocumentStore, Metadata, RegistryError


QUOTE = "Entreprise ALPHA SA publie un resultat : 100"


@pytest.fixture
def registry(tmp_path):
    file = tmp_path / "synthetique.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), QUOTE)
        pdf.new_page()
        pdf.new_page().insert_text((72, 72), "ALPHA ALPHA")
        pdf.save(file)
    store = DocumentStore(tmp_path / "registry")
    metadata = Metadata("source-test", "doc-test", "Document synthétique", "2026-01-02", "2026-01-01")
    store.save(file, metadata)
    extraction = save_extraction(store, "source-test", "doc-test")
    return store, file, metadata, extraction


def create_issuer(store, extraction):
    return save_issuer(store, "alpha-local", "ALPHA SA", extraction["id"], 1, QUOTE)


def test_create_candidate_with_stable_id_and_document_lineage(registry):
    store, _, _, extraction = registry
    saved = create_issuer(store, extraction)
    assert saved["created"] is True
    record = saved["record"]
    issuer = record["issuer"]
    assert record["id"] == issuer["issuer_id"]
    assert record["local_key"] == issuer["local_key"] == "alpha-local"
    assert record["version"] == issuer["version"] == 1
    assert record["recorded_at"].endswith("+00:00")
    assert record["recorded_at"] == issuer["recorded_at"]
    assert issuer["name"] == "ALPHA SA"
    assert issuer["status"] == "a_verifier"
    assert issuer["listing_status"] == "non_evalue"
    assert issuer["valid_from"] is None and issuer["valid_to"] is None
    assert issuer["source"] == "source-test"
    assert issuer["document_id"] == "doc-test" and issuer["document_version"] == 1
    assert issuer["original_sha256"] == extraction["original_sha256"]
    assert issuer["extraction_sha256"] == extraction["extraction_sha256"]
    assert issuer["extraction_id"] == extraction["id"] and issuer["page"] == 1
    assert issuer_history(store, "alpha-local") == [record]
    assert list_issuers(store) == [record]
    assert "ticker" not in issuer and "isin" not in issuer


def test_repeated_create_or_revision_is_idempotent(registry):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)
    repeated = create_issuer(store, extraction)
    again = save_issuer(store, "alpha-local", "ALPHA SA", extraction["id"], 1, QUOTE, revise=True)
    assert repeated == again == {"created": False, "record": first["record"]}
    assert len(issuer_history(store, "alpha-local")) == 1
    with pytest.raises(RegistryError, match="page"):
        save_issuer(store, "alpha-local", "ALPHA SA", extraction["id"], True, QUOTE)
    assert len(issuer_history(store, "alpha-local")) == 1


def test_new_version_requires_explicit_revision_and_preserves_history(registry, tmp_path):
    store, _, metadata, extraction = registry
    first = create_issuer(store, extraction)["record"]
    revised_quote = "Entreprise BETA SA publie une mise a jour"
    revised = tmp_path / "revised.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), revised_quote)
        pdf.save(revised)
    store.save(revised, metadata, revise=True)
    new_extraction = save_extraction(store, "source-test", "doc-test")
    with pytest.raises(ConflictError, match="issuer-revise"):
        save_issuer(store, "alpha-local", "BETA SA", new_extraction["id"], 1, revised_quote)
    second = save_issuer(store, "alpha-local", "BETA SA", new_extraction["id"], 1, revised_quote, revise=True)["record"]
    assert second["id"] == first["id"]
    assert second["version"] == 2 and second["issuer"]["name"] == "BETA SA"
    assert second["issuer"]["document_version"] == 2
    assert issuer_history(store, "alpha-local") == [first, second]
    assert list_issuers(store) == [second]
    assert first["issuer"]["name"] == "ALPHA SA"
    assert first["issuer"]["document_version"] == 1


@pytest.mark.parametrize("changes", [
    {"local_key": " "}, {"name": " "}, {"name": "BETA SA"}, {"page": 0},
    {"page": True}, {"page": 2}, {"page": 99}, {"quote": ""},
    {"quote": "texte introuvable"}, {"quote": QUOTE.lower()}, {"extraction_id": "missing"},
])
def test_bad_input_does_not_create_issuer(registry, changes):
    store, _, _, extraction = registry
    args = {"local_key": "alpha-local", "name": "ALPHA SA", "extraction_id": extraction["id"],
            "page": 1, "quote": QUOTE}
    args.update(changes)
    with pytest.raises(RegistryError):
        save_issuer(store, **args)
    assert list_issuers(store) == []


def test_ambiguous_citation_and_unknown_revision_are_refused(registry):
    store, _, _, extraction = registry
    with pytest.raises(RegistryError, match="plusieurs fois"):
        save_issuer(store, "local", "ALPHA", extraction["id"], 3, "ALPHA")
    with pytest.raises(RegistryError, match="introuvable"):
        save_issuer(store, "local", "ALPHA SA", extraction["id"], 1, QUOTE, revise=True)
    with pytest.raises(RegistryError, match="introuvable"):
        issuer_history(store, "local")
    assert list_issuers(store) == []


def test_empty_registry_and_keys_do_not_assert_unique_real_identity(registry):
    store, _, _, extraction = registry
    assert list_issuers(store) == []
    first = create_issuer(store, extraction)["record"]
    second = save_issuer(store, "another-local-key", "ALPHA SA", extraction["id"], 1, QUOTE)["record"]
    assert first["id"] != second["id"]
    assert len(list_issuers(store)) == 2  # possible real-world duplicate; no automatic resolution


def test_failed_insert_rolls_back_entity_and_history(registry):
    store, _, _, extraction = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("CREATE TRIGGER fail_issuer BEFORE INSERT ON issuer_versions BEGIN SELECT RAISE(ABORT, 'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        create_issuer(store, extraction)
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("SELECT count(*) FROM issuers").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM issuer_versions").fetchone()[0] == 0
    assert list_issuers(store) == []


def test_failed_revision_keeps_original_version(registry):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    with sqlite3.connect(store.db_path) as db:
        db.execute("CREATE TRIGGER fail_revision BEFORE INSERT ON issuer_versions BEGIN SELECT RAISE(ABORT, 'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        save_issuer(store, "alpha-local", "ALPHA", extraction["id"], 1, QUOTE, revise=True)
    assert issuer_history(store, "alpha-local") == [first]


def test_original_must_match_on_creation_but_history_remains_historical(registry, tmp_path):
    store, file, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    archived = store.objects / extraction["original_sha256"]
    archived.write_bytes(b"corruption")
    with pytest.raises(RegistryError, match="Empreinte de l'original"):
        create_issuer(store, extraction)
    assert issuer_history(store, "alpha-local") == [first]
    with pytest.raises(RegistryError):
        create_backup(store.root, tmp_path / "backup")
    archived.unlink()
    with pytest.raises(RegistryError, match="absent"):
        create_issuer(store, extraction)
    try:
        archived.symlink_to(file)
    except OSError:
        pytest.skip("liens symboliques indisponibles")
    with pytest.raises(RegistryError, match="non régulier"):
        create_issuer(store, extraction)


def test_backup_restore_preserves_entity_and_historical_versions(registry, tmp_path):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    second = save_issuer(store, "alpha-local", "ALPHA", extraction["id"], 1, QUOTE, revise=True)["record"]
    create_backup(store.root, tmp_path / "backup")
    assert verify_backup(tmp_path / "backup")["valid"]
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    restored = DocumentStore(tmp_path / "restored", read_only=True)
    assert issuer_history(restored, "alpha-local") == [first, second]
    assert list_issuers(restored) == [second]


def test_corrupt_issuer_record_is_not_silently_accepted(registry, tmp_path):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE issuer_versions SET payload='{}' WHERE issuer_id = ?", (first["id"],))
    with pytest.raises(RegistryError, match="Empreinte de la version"):
        issuer_history(store, "alpha-local")
    with pytest.raises(RegistryError, match="Empreinte de la version"):
        create_backup(store.root, tmp_path / "backup")
    assert not (tmp_path / "backup").exists()


def test_forged_identity_with_new_checksum_fails_provenance(registry, tmp_path):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    with sqlite3.connect(store.db_path) as db:
        raw = db.execute("SELECT payload FROM issuer_versions WHERE issuer_id = ?", (first["id"],)).fetchone()[0]
        data = json.loads(raw)
        data["name"] = "BETA SA"
        text = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        db.execute("UPDATE issuer_versions SET payload=?, sha256=? WHERE issuer_id=?", (text, digest, first["id"]))
    with pytest.raises(RegistryError, match="provenance incohérente"):
        issuer_history(store, "alpha-local")
    with pytest.raises(RegistryError, match="provenance incohérente"):
        create_backup(store.root, tmp_path / "backup")


def test_rehashed_tampering_cannot_promote_listing_or_validity(registry):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    with sqlite3.connect(store.db_path) as db:
        raw = db.execute("SELECT payload FROM issuer_versions WHERE issuer_id = ?", (first["id"],)).fetchone()[0]
        data = json.loads(raw)
        data["listing_status"] = "cote"
        data["valid_from"] = "2026-01-01"
        text = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        db.execute("UPDATE issuer_versions SET payload=?, sha256=? WHERE issuer_id=?",
                   (text, hashlib.sha256(text.encode("utf-8")).hexdigest(), first["id"]))
    with pytest.raises(RegistryError, match="provenance incohérente"):
        issuer_history(store, "alpha-local")


def test_backup_rejects_corruption_even_with_new_database_digest(registry, tmp_path):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    with sqlite3.connect(backup / "registry.sqlite3") as db:
        db.execute("UPDATE issuer_versions SET payload='{}' WHERE issuer_id = ?", (first["id"],))
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["database_sha256"] = DocumentStore._hash_file(backup / "registry.sqlite3")
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(RegistryError, match="Empreinte de la version"):
        verify_backup(backup)
    with pytest.raises(RegistryError):
        restore_backup(backup, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()
    assert issuer_history(store, "alpha-local") == [first]


def test_missing_version_and_empty_entity_are_detected(registry, tmp_path):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    save_issuer(store, "alpha-local", "ALPHA", extraction["id"], 1, QUOTE, revise=True)
    with sqlite3.connect(store.db_path) as db:
        db.execute("DELETE FROM issuer_versions WHERE issuer_id=? AND version=1", (first["id"],))
    with pytest.raises(RegistryError, match="historique|Historique"):
        issuer_history(store, "alpha-local")
    with pytest.raises(RegistryError, match="historique|Historique"):
        create_backup(store.root, tmp_path / "backup")
    with sqlite3.connect(store.db_path) as db:
        db.execute("DELETE FROM issuer_versions WHERE issuer_id=?", (first["id"],))
    with pytest.raises(RegistryError, match="sans version"):
        list_issuers(store)


def test_concurrent_identical_registration_is_idempotent(registry):
    store, _, _, extraction = registry
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: create_issuer(store, extraction), range(4)))
    assert sum(item["created"] for item in results) == 1
    assert len({item["record"]["id"] for item in results}) == 1
    assert len(issuer_history(store, "alpha-local")) == 1


def test_read_only_can_consult_but_cannot_register(registry):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    readonly = DocumentStore(store.root, read_only=True)
    assert issuer_history(readonly, "alpha-local") == [first]
    assert list_issuers(readonly) == [first]
    with pytest.raises(RegistryError, match="lecture seule"):
        create_issuer(readonly, extraction)
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before


def test_v5_backup_restores_and_migrates_with_existing_quality_report(registry, tmp_path):
    store, _, _, extraction = registry
    observation = save_observation(store, extraction["id"], 1, QUOTE, "resultat", "100")["record"]
    normalized = save_normalization(store, observation["id"], "aucun", "aucun")["record"]
    report = save_quality_report(store, normalized["id"])
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("DROP TABLE issuer_versions")
        db.execute("DROP TABLE issuers")
        db.execute("PRAGMA user_version=5")
    create_backup(store.root, tmp_path / "backup-v5")
    assert verify_backup(tmp_path / "backup-v5")["valid"]
    restore_backup(tmp_path / "backup-v5", tmp_path / "restored")
    with pytest.raises(RegistryError, match="lecture seule"):
        DocumentStore(tmp_path / "restored", read_only=True)
    upgraded = DocumentStore(tmp_path / "restored")
    with sqlite3.connect(upgraded.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 9
    assert get_quality_report(upgraded, report["id"]) == report
    assert list_issuers(upgraded) == []
    assert create_issuer(upgraded, extraction)["created"]
    assert verify_backup(tmp_path / "backup-v5")["valid"]


def test_failed_v5_migration_rolls_back_all_issuer_tables(registry, monkeypatch):
    store, _, _, extraction = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("DROP TABLE issuer_versions")
        db.execute("DROP TABLE issuers")
        db.execute("PRAGMA user_version=5")
    monkeypatch.setattr(store_module, "_ISSUER_VERSIONS_SCHEMA", "CREATE TABLE invalid (")
    with pytest.raises(sqlite3.Error):
        DocumentStore(store.root)
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert db.execute("SELECT count(*) FROM extractions WHERE id=?", (extraction["id"],)).fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE name IN ('issuers','issuer_versions')").fetchone()[0] == 0


def test_cli_add_list_history_and_missing_registry(registry, tmp_path):
    store, _, _, extraction = registry
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    def run(*args):
        return subprocess.run(base + list(args), text=True, capture_output=True, check=False)
    args = ["--key", "alpha-local", "--name", "ALPHA SA", "--extraction-id", extraction["id"],
            "--page", "1", "--quote", QUOTE]
    added = run("issuer-add", *args)
    assert added.returncode == 0, added.stderr
    record = json.loads(added.stdout)["record"]
    listed = run("list-issuers")
    assert listed.returncode == 0, listed.stderr
    assert json.loads(listed.stdout) == [record]
    history = run("issuer-history", "--key", "alpha-local")
    assert history.returncode == 0, history.stderr
    assert json.loads(history.stdout) == [record]
    repeated = run("issuer-add", *args)
    assert repeated.returncode == 0
    assert json.loads(repeated.stdout)["created"] is False
    missing = tmp_path / "missing"
    result = subprocess.run([sys.executable, "-m", "sigma_documents", "--storage", str(missing), "list-issuers"],
                            text=True, capture_output=True, check=False)
    assert result.returncode == 1
    assert not missing.exists()


def test_untrusted_digest_never_becomes_a_filesystem_path(registry, monkeypatch):
    store, _, _, extraction = registry
    with sqlite3.connect(store.db_path) as db:
        payload = json.loads(db.execute("SELECT payload FROM extractions WHERE id=?", (extraction["id"],)).fetchone()[0])
        payload["document"]["sha256"] = "../../outside"
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        db.execute("UPDATE versions SET sha256='../../outside'")
        db.execute("UPDATE extractions SET payload=?, sha256=? WHERE id=?", (text, digest, extraction["id"]))
    def must_not_read(*args):
        raise AssertionError("aucun chemin issu d'une empreinte invalide ne doit être lu")
    monkeypatch.setattr(store, "_hash_file", must_not_read)
    with pytest.raises(RegistryError, match="Empreinte de l'original invalide"):
        create_issuer(store, extraction)
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("SELECT count(*) FROM issuers").fetchone()[0] == 0


def test_revision_mode_must_be_explicit_boolean(registry):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    with pytest.raises(RegistryError, match="mode de révision"):
        save_issuer(store, "alpha-local", "ALPHA", extraction["id"], 1, QUOTE, revise="false")
    assert issuer_history(store, "alpha-local") == [first]


def test_recorded_time_tampering_breaks_history_integrity(registry):
    store, _, _, extraction = registry
    first = create_issuer(store, extraction)["record"]
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE issuer_versions SET recorded_at='2000-01-01T00:00:00+00:00' WHERE issuer_id=?", (first["id"],))
    with pytest.raises(RegistryError, match="provenance incohérente"):
        issuer_history(store, "alpha-local")


def test_source_read_failure_does_not_write_issuer(registry, monkeypatch):
    store, _, _, extraction = registry
    def unavailable(*args):
        raise PermissionError("lecture impossible")
    monkeypatch.setattr(store, "_hash_file", unavailable)
    with pytest.raises(PermissionError):
        create_issuer(store, extraction)
    assert list_issuers(store) == []


def test_cli_revision_preserves_prior_version(registry):
    store, _, _, extraction = registry
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    def run(*args):
        return subprocess.run(base + list(args), text=True, capture_output=True, check=False)
    args = ["--key", "alpha-local", "--extraction-id", extraction["id"], "--page", "1", "--quote", QUOTE]
    first = run("issuer-add", *args, "--name", "ALPHA SA")
    assert first.returncode == 0, first.stderr
    rev = run("issuer-revise", *args, "--name", "ALPHA")
    assert rev.returncode == 0, rev.stderr
    assert json.loads(rev.stdout)["record"]["version"] == 2
    history = run("issuer-history", "--key", "alpha-local")
    assert history.returncode == 0
    assert [item["issuer"]["name"] for item in json.loads(history.stdout)] == ["ALPHA SA", "ALPHA"]
