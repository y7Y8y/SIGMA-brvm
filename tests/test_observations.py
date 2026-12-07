import hashlib
import json
import sqlite3
import subprocess
import sys

import pymupdf
import pytest

from sigma_documents import store as store_module
from sigma_documents.backup import create_backup, restore_backup, verify_backup
from sigma_documents.extraction_store import get_extraction, save_extraction
from sigma_documents.observations import get_observation, list_observations, save_observation
from sigma_documents.store import DocumentStore, Metadata, RegistryError

QUOTE = "Revenue 2025 : 1 234 millions XOF consolide"


@pytest.fixture
def registry(tmp_path):
    file = tmp_path / "synthetique.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), QUOTE)
        pdf.new_page()  # A blank page must not become a zero value.
        pdf.new_page().insert_text((72, 72), "Motif repete Motif repete")
        pdf.save(file)
    store = DocumentStore(tmp_path / "registry")
    store.save(file, Metadata("source-test", "rapport-test", "Rapport synthétique", "2026-01-01"))
    extraction = save_extraction(store, "source-test", "rapport-test")
    return store, extraction


def save_example(store, extraction_id):
    return save_observation(store, extraction_id, 1, QUOTE, "Revenue", "1 234",
                            unit_text="millions XOF", period_text="2025", scope_text="consolide")


def test_observation_has_exact_provenance_and_unvalidated_status(registry):
    store, extraction = registry
    saved = save_example(store, extraction["id"])
    assert saved["created"] is True
    record = saved["record"]
    observation = record["observation"]
    original = get_extraction(store, extraction["id"])
    page = original["result"]["pages"][0]["text"]
    assert observation["status"] == "a_verifier"
    assert observation["raw_value"] == "1 234"  # stays a string, not 1234 or a float
    assert observation["unit_text"] == "millions XOF"
    assert observation["period_text"] == "2025"
    assert observation["scope_text"] == "consolide"
    assert page[observation["quote_start"]:observation["quote_end"]] == QUOTE
    assert page[observation["value_start"]:observation["value_end"]] == "1 234"
    assert observation["page"] == 1
    assert record["source"] == "source-test"
    assert record["document_id"] == "rapport-test"
    assert record["document_version"] == 1
    assert record["original_sha256"] == extraction["original_sha256"]
    assert record["extraction_sha256"] == extraction["extraction_sha256"]
    assert record["saved_at"].endswith("+00:00")
    assert list_observations(store, extraction["id"]) == [record]
    assert get_observation(store, record["id"]) == record
    assert store.history("source-test", "rapport-test")[0]["status"] == "enregistre"


def test_repeated_identical_observation_is_idempotent(registry):
    store, extraction = registry
    first = save_example(store, extraction["id"])
    second = save_example(store, extraction["id"])
    assert first["created"] is True
    assert second["created"] is False
    assert first["record"] == second["record"]
    assert len(list_observations(store, extraction["id"])) == 1


def test_missing_optional_context_is_null_not_inferred(registry):
    store, extraction = registry
    data = save_observation(store, extraction["id"], 1, QUOTE, "Revenue", "1 234")["record"]["observation"]
    assert data["unit_text"] is None
    assert data["period_text"] is None
    assert data["scope_text"] is None
    assert data["raw_value"] == "1 234"


@pytest.mark.parametrize("changes", [
    {"page": 0}, {"page": True}, {"page": -1}, {"page": 4}, {"page": 2},
    {"quote": ""}, {"quote": "introuvable"}, {"quote": QUOTE.lower()},
    {"label": "Autre"}, {"label": " "}, {"raw_value": "0"}, {"raw_value": ""},
    {"unit_text": "EUR"}, {"unit_text": " "}, {"period_text": "2026"},
    {"scope_text": "individuel"},
])
def test_invalid_evidence_never_creates_observation(registry, changes):
    store, extraction = registry
    args = {"page": 1, "quote": QUOTE, "label": "Revenue", "raw_value": "1 234"}
    args.update(changes)
    with pytest.raises(RegistryError):
        save_observation(store, extraction["id"], **args)
    assert list_observations(store, extraction["id"]) == []


def test_ambiguous_quote_and_value_are_rejected(registry):
    store, extraction = registry
    with pytest.raises(RegistryError, match="plusieurs fois"):
        save_observation(store, extraction["id"], 3, "Motif repete", "Motif", "repete")
    with pytest.raises(RegistryError, match="plusieurs fois"):
        save_observation(store, extraction["id"], 3, "Motif repete Motif repete", "Motif", "repete")
    assert list_observations(store, extraction["id"]) == []


def test_invalid_identifier_and_missing_extraction(registry):
    store, extraction = registry
    with pytest.raises(RegistryError, match="introuvable"):
        save_observation(store, "missing", 1, QUOTE, "Revenue", "1 234")
    with pytest.raises(RegistryError, match="introuvable"):
        list_observations(store, "missing")
    with pytest.raises(RegistryError, match="introuvable"):
        get_observation(store, "missing")
    assert list_observations(store, extraction["id"]) == []


def test_failed_insert_rolls_back(registry):
    store, extraction = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("CREATE TRIGGER fail_observation BEFORE INSERT ON observations BEGIN SELECT RAISE(ABORT, 'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        save_example(store, extraction["id"])
    assert list_observations(store, extraction["id"]) == []
    assert get_extraction(store, extraction["id"])["id"] == extraction["id"]


def test_restore_preserves_observation_and_links(registry, tmp_path):
    store, extraction = registry
    saved = save_example(store, extraction["id"])["record"]
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    assert verify_backup(backup)["valid"]
    restore_backup(backup, tmp_path / "restored")
    restored = DocumentStore(tmp_path / "restored")
    assert get_observation(restored, saved["id"]) == saved
    assert get_extraction(restored, extraction["id"]) == get_extraction(store, extraction["id"])


def test_hash_corruption_detected_on_read_and_backup(registry, tmp_path):
    store, extraction = registry
    saved = save_example(store, extraction["id"])["record"]
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE observations SET payload = '{}' WHERE id = ?", (saved["id"],))
    with pytest.raises(RegistryError, match="Empreinte de l'observation"):
        get_observation(store, saved["id"])
    with pytest.raises(RegistryError, match="Empreinte de l'observation"):
        create_backup(store.root, tmp_path / "backup")
    assert not (tmp_path / "backup").exists()


def test_forged_quote_with_recomputed_hash_is_rejected(registry, tmp_path):
    store, extraction = registry
    saved = save_example(store, extraction["id"])["record"]
    with sqlite3.connect(store.db_path) as db:
        raw = db.execute("SELECT payload FROM observations WHERE id = ?", (saved["id"],)).fetchone()[0]
        payload = json.loads(raw)
        payload["raw_value"] = "9 999"
        forged = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(forged.encode("utf-8")).hexdigest()
        db.execute("UPDATE observations SET payload = ?, sha256 = ? WHERE id = ?", (forged, digest, saved["id"]))
    with pytest.raises(RegistryError, match="provenance incohérente"):
        get_observation(store, saved["id"])
    with pytest.raises(RegistryError, match="provenance incohérente"):
        create_backup(store.root, tmp_path / "backup")


def test_tampered_backup_observation_rejected_even_with_new_database_checksum(registry, tmp_path):
    store, extraction = registry
    saved = save_example(store, extraction["id"])["record"]
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    with sqlite3.connect(backup / "registry.sqlite3") as db:
        db.execute("UPDATE observations SET payload = '{}' WHERE id = ?", (saved["id"],))
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["database_sha256"] = DocumentStore._hash_file(backup / "registry.sqlite3")
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(RegistryError, match="Empreinte de l'observation"):
        verify_backup(backup)
    with pytest.raises(RegistryError):
        restore_backup(backup, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()
    assert get_observation(store, saved["id"]) == saved


def test_v2_backup_restores_and_migrates_without_losing_extractions(registry, tmp_path):
    store, extraction = registry
    original = get_extraction(store, extraction["id"])
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("DROP TABLE issuer_versions")
        db.execute("DROP TABLE issuers")
        db.execute("DROP TABLE quality_reports")
        db.execute("DROP TABLE normalizations")
        db.execute("DROP TABLE observations")
        db.execute("PRAGMA user_version=2")
    backup = tmp_path / "backup-v2"
    create_backup(store.root, backup)
    assert verify_backup(backup)["valid"]
    restore_backup(backup, tmp_path / "restored")
    with sqlite3.connect(tmp_path / "restored" / "registry.sqlite3") as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
    upgraded = DocumentStore(tmp_path / "restored")
    with sqlite3.connect(upgraded.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 9
    assert get_extraction(upgraded, extraction["id"]) == original
    assert list_observations(upgraded, extraction["id"]) == []
    assert save_example(upgraded, extraction["id"])["created"]
    assert verify_backup(backup)["valid"]


def test_failed_v2_migration_is_atomic(registry, monkeypatch):
    store, extraction = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("DROP TABLE issuer_versions")
        db.execute("DROP TABLE issuers")
        db.execute("DROP TABLE quality_reports")
        db.execute("DROP TABLE normalizations")
        db.execute("DROP TABLE observations")
        db.execute("PRAGMA user_version=2")
    monkeypatch.setattr(store_module, "_OBSERVATION_SCHEMA", "CREATE TABLE invalide (")
    with pytest.raises(sqlite3.Error):
        DocumentStore(store.root)
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM extractions WHERE id = ?", (extraction["id"],)).fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE name='observations'").fetchone()[0] == 0


def test_cli_observation_add_list_show(registry):
    store, extraction = registry
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    def run(*args):
        return subprocess.run(base + list(args), text=True, capture_output=True, check=False)
    add = run("observe-add", "--extraction-id", extraction["id"], "--page", "1",
              "--quote", QUOTE, "--label", "Revenue", "--value", "1 234", "--unit-text", "millions XOF")
    assert add.returncode == 0, add.stderr
    result = json.loads(add.stdout)
    assert result["created"]
    obs_id = result["record"]["id"]
    listed = run("list-observations", "--extraction-id", extraction["id"])
    assert listed.returncode == 0, listed.stderr
    assert json.loads(listed.stdout) == [result["record"]]
    shown = run("show-observation", "--id", obs_id)
    assert shown.returncode == 0, shown.stderr
    assert json.loads(shown.stdout) == result["record"]
    bad = run("observe-add", "--extraction-id", extraction["id"], "--page", "2", "--quote", QUOTE,
              "--label", "Revenue", "--value", "1 234")
    assert bad.returncode == 1
    assert bad.stdout == ""


def test_published_literal_zero_is_not_missing(tmp_path):
    file = tmp_path / "zero.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Resultat : 0")
        pdf.save(file)
    store = DocumentStore(tmp_path / "registry")
    store.save(file, Metadata("source", "zero", "Exemple synthétique", "2026-01-01"))
    extraction = save_extraction(store, "source", "zero")
    data = save_observation(store, extraction["id"], 1, "Resultat : 0", "Resultat", "0")
    assert data["record"]["observation"]["raw_value"] == "0"
    assert data["record"]["observation"]["status"] == "a_verifier"


def test_changed_extraction_with_new_hash_breaks_observation_provenance(registry, tmp_path):
    store, extraction = registry
    saved = save_example(store, extraction["id"])["record"]
    with sqlite3.connect(store.db_path) as db:
        raw = db.execute("SELECT payload FROM extractions WHERE id = ?", (extraction["id"],)).fetchone()[0]
        payload = json.loads(raw)
        payload["pages"][0]["text"] += "\ntexte ajoute apres l'observation"
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        db.execute("UPDATE extractions SET payload = ?, sha256 = ? WHERE id = ?", (text, digest, extraction["id"]))
    with pytest.raises(RegistryError, match="provenance incohérente"):
        get_observation(store, saved["id"])
    with pytest.raises(RegistryError, match="provenance incohérente"):
        create_backup(store.root, tmp_path / "backup")


def test_concurrent_identical_observations_are_deduplicated(registry):
    from concurrent.futures import ThreadPoolExecutor
    store, extraction = registry
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: save_example(store, extraction["id"]), range(4)))
    assert sum(item["created"] for item in results) == 1
    assert len({item["record"]["id"] for item in results}) == 1
    assert len(list_observations(store, extraction["id"])) == 1


def test_unicode_offsets_reference_exact_extracted_text(tmp_path):
    file = tmp_path / "unicode.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Café : 42")
        pdf.save(file)
    store = DocumentStore(tmp_path / "registry")
    store.save(file, Metadata("source", "unicode", "Texte synthétique", "2026-01-01"))
    extraction = save_extraction(store, "source", "unicode")
    page = get_extraction(store, extraction["id"])["result"]["pages"][0]["text"]
    quote = "Café : 42"
    observation = save_observation(store, extraction["id"], 1, quote, "Café", "42")["record"]["observation"]
    assert page[observation["quote_start"]:observation["quote_end"]] == quote
    assert page[observation["value_start"]:observation["value_end"]] == "42"
