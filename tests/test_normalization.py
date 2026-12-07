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
from sigma_documents.normalization import (
    get_normalization, list_normalizations, parse_explicit_decimal, save_normalization,
)
from sigma_documents.observations import get_observation, save_observation
from sigma_documents.store import DocumentStore, Metadata, RegistryError


@pytest.mark.parametrize("raw,decimal,group,expected,scale", [
    ("1 234,50", "virgule", "espace", "1234.50", 2),
    ("1,234.50", "point", "virgule", "1234.50", 2),
    ("1.234,50", "virgule", "point", "1234.50", 2),
    ("1\u00a0234,50", "virgule", "insecable", "1234.50", 2),
    ("1\u202f234,50", "virgule", "fine-insecable", "1234.50", 2),
    ("-0,00", "virgule", "aucun", "-0.00", 2),
    ("+00042", "aucun", "aucun", "42", 0),
    ("0", "aucun", "aucun", "0", 0),
    ("1234", "point", "virgule", "1234", 0),
    ("1,234", "virgule", "aucun", "1.234", 3),
    ("1,234", "point", "virgule", "1234", 0),
    ("9" * 256, "aucun", "aucun", "9" * 256, 0),
])
def test_exact_explicit_decimal_conversion(raw, decimal, group, expected, scale):
    assert parse_explicit_decimal(raw, decimal, group) == {"decimal_text": expected, "decimal_places": scale}


@pytest.mark.parametrize("raw,decimal,group", [
    ("", "aucun", "aucun"), ("-", "aucun", "aucun"),
    ("1,2", "aucun", "aucun"), ("1,2", "virgule", "virgule"),
    ("1.2.3", "point", "aucun"), ("1,23,456", "point", "virgule"),
    ("12 34", "virgule", "espace"), ("1234 567", "virgule", "espace"),
    ("1 234,", "virgule", "espace"), (",5", "virgule", "aucun"),
    (" 123", "aucun", "aucun"), ("123 ", "aucun", "aucun"),
    ("1_000", "aucun", "aucun"), ("1e6", "aucun", "aucun"),
    ("(123)", "aucun", "aucun"), ("−123", "aucun", "aucun"),
    ("123%", "aucun", "aucun"), ("١٢٣", "aucun", "aucun"),
    ("9" * 257, "aucun", "aucun"), ("123", "inconnu", "aucun"),
    ("123", "aucun", "inconnu"), ("123", None, "aucun"),
    ("123", "aucun", []), (None, "aucun", "aucun"),
])
def test_invalid_or_unsupported_numeric_formats_are_rejected(raw, decimal, group):
    with pytest.raises(RegistryError):
        parse_explicit_decimal(raw, decimal, group)


def make_observation(tmp_path, text="Revenue : 1 234,50 millions XOF", raw="1 234,50", unit_text=None):
    file = tmp_path / "synthetic.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), text)
        pdf.save(file)
    store = DocumentStore(tmp_path / "registry")
    store.save(file, Metadata("source-test", "doc-test", "Document synthétique", "2026-01-01"))
    extraction = save_extraction(store, "source-test", "doc-test")
    observation = save_observation(store, extraction["id"], 1, text, "Revenue", raw, unit_text=unit_text)
    return store, observation["record"]


@pytest.fixture
def registry(tmp_path):
    return make_observation(tmp_path)


def test_save_exact_candidate_with_full_lineage_and_idempotence(registry):
    store, observation = registry
    result = save_normalization(store, observation["id"], "virgule", "espace")
    assert result["created"]
    candidate = result["record"]
    data = candidate["normalization"]
    assert data["raw_value"] == "1 234,50"
    assert data["decimal_text"] == "1234.50"
    assert data["decimal_places"] == 2
    assert data["method"] == "decimal-explicite-v1"
    assert data["status"] == "a_verifier"
    assert candidate["observation"] == observation
    assert data["observation_sha256"] == observation["observation_sha256"]
    assert get_normalization(store, candidate["id"]) == candidate
    assert list_normalizations(store, observation["id"]) == [candidate]
    second = save_normalization(store, observation["id"], "virgule", "espace")
    assert second == {"created": False, "record": candidate}
    assert get_observation(store, observation["id"]) == observation


def test_ambiguous_separator_conventions_are_explicit_and_both_unvalidated(tmp_path):
    store, observation = make_observation(tmp_path, "Revenue : 1,234", "1,234")
    first = save_normalization(store, observation["id"], "virgule", "aucun")["record"]
    second = save_normalization(store, observation["id"], "point", "virgule")["record"]
    assert first["normalization"]["decimal_text"] == "1.234"
    assert second["normalization"]["decimal_text"] == "1234"
    assert first["id"] != second["id"]
    assert first["normalization"]["status"] == second["normalization"]["status"] == "a_verifier"
    assert len(list_normalizations(store, observation["id"])) == 2


def test_percent_and_unit_are_not_converted(tmp_path):
    store, observation = make_observation(tmp_path, "Revenue : 12,50 %", "12,50", unit_text="%")
    result = save_normalization(store, observation["id"], "virgule", "aucun")
    assert result["record"]["normalization"]["decimal_text"] == "12.50"
    assert result["record"]["observation"]["observation"]["unit_text"] == "%"
    assert result["record"]["normalization"]["status"] == "a_verifier"


@pytest.mark.parametrize("text,raw", [
    ("Revenue : -123", "123"), ("Revenue : - 123", "123"),
    ("Revenue : (123)", "123"), ("Revenue : -+123", "+123"), ("Revenue : 1 234", "1"),
    ("Revenue : 1 234", "234"), ("Revenue : 1,234", "234"),
    ("Revenue : 1.234", "1"), ("Revenue : 1e6", "1"),
    ("Revenue : 123-", "123"),
])
def test_missing_sign_or_obvious_numeric_fragment_rejected(tmp_path, text, raw):
    store, observation = make_observation(tmp_path, text, raw)
    with pytest.raises(RegistryError):
        save_normalization(store, observation["id"], "aucun", "aucun")
    assert list_normalizations(store, observation["id"]) == []


def test_explicit_negative_and_zero_preserved(tmp_path):
    store, observation = make_observation(tmp_path, "Revenue : -0,00", "-0,00")
    result = save_normalization(store, observation["id"], "virgule", "aucun")["record"]
    assert result["normalization"]["decimal_text"] == "-0.00"
    assert result["normalization"]["decimal_places"] == 2


def test_bad_format_and_unknown_identifier_never_write(registry):
    store, observation = registry
    with pytest.raises(RegistryError):
        save_normalization(store, observation["id"], "aucun", "aucun")
    with pytest.raises(RegistryError, match="introuvable"):
        save_normalization(store, "missing", "virgule", "espace")
    with pytest.raises(RegistryError, match="introuvable"):
        get_normalization(store, "missing")
    with pytest.raises(RegistryError, match="introuvable"):
        list_normalizations(store, "missing")
    assert list_normalizations(store, observation["id"]) == []


def test_failed_insert_rolls_back(registry):
    store, observation = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("CREATE TRIGGER fail_normalization BEFORE INSERT ON normalizations BEGIN SELECT RAISE(ABORT, 'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        save_normalization(store, observation["id"], "virgule", "espace")
    assert list_normalizations(store, observation["id"]) == []
    assert get_observation(store, observation["id"]) == observation


def test_concurrent_duplicate_normalizations_do_not_duplicate(registry):
    store, observation = registry
    with ThreadPoolExecutor(max_workers=4) as pool:
        items = list(pool.map(lambda _: save_normalization(store, observation["id"], "virgule", "espace"), range(4)))
    assert sum(item["created"] for item in items) == 1
    assert len({item["record"]["id"] for item in items}) == 1


def test_backup_and_restore_include_normalization_with_all_provenance(registry, tmp_path):
    store, observation = registry
    record = save_normalization(store, observation["id"], "virgule", "espace")["record"]
    create_backup(store.root, tmp_path / "backup")
    assert verify_backup(tmp_path / "backup")["valid"]
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    assert get_normalization(DocumentStore(tmp_path / "restored"), record["id"]) == record


def test_changed_normalization_even_with_recomputed_hash_is_rejected(registry, tmp_path):
    store, observation = registry
    record = save_normalization(store, observation["id"], "virgule", "espace")["record"]
    with sqlite3.connect(store.db_path) as db:
        raw = db.execute("SELECT payload FROM normalizations WHERE id = ?", (record["id"],)).fetchone()[0]
        data = json.loads(raw)
        data["decimal_text"] = "9999.00"
        text = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        db.execute("UPDATE normalizations SET payload = ?, sha256 = ? WHERE id = ?", (text, digest, record["id"]))
    with pytest.raises(RegistryError, match="incohérente"):
        get_normalization(store, record["id"])
    with pytest.raises(RegistryError, match="incohérente"):
        create_backup(store.root, tmp_path / "backup")
    assert not (tmp_path / "backup").exists()


def test_backup_rejects_corrupted_normalization_even_with_new_database_digest(registry, tmp_path):
    store, observation = registry
    record = save_normalization(store, observation["id"], "virgule", "espace")["record"]
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    with sqlite3.connect(backup / "registry.sqlite3") as db:
        db.execute("UPDATE normalizations SET payload = '{}' WHERE id = ?", (record["id"],))
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["database_sha256"] = DocumentStore._hash_file(backup / "registry.sqlite3")
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(RegistryError, match="Empreinte de la normalisation"):
        verify_backup(backup)
    with pytest.raises(RegistryError):
        restore_backup(backup, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_v3_backup_restores_and_migrates_without_losing_observation(registry, tmp_path):
    store, observation = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("DROP TABLE issuer_versions")
        db.execute("DROP TABLE issuers")
        db.execute("DROP TABLE quality_reports")
        db.execute("DROP TABLE normalizations")
        db.execute("PRAGMA user_version=3")
    create_backup(store.root, tmp_path / "backup-v3")
    assert verify_backup(tmp_path / "backup-v3")["valid"]
    restore_backup(tmp_path / "backup-v3", tmp_path / "restored")
    with sqlite3.connect(tmp_path / "restored" / "registry.sqlite3") as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
    upgraded = DocumentStore(tmp_path / "restored")
    with sqlite3.connect(upgraded.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8
    assert get_observation(upgraded, observation["id"]) == observation
    assert list_normalizations(upgraded, observation["id"]) == []
    assert save_normalization(upgraded, observation["id"], "virgule", "espace")["created"]
    assert verify_backup(tmp_path / "backup-v3")["valid"]


def test_failed_v3_migration_rolls_back(registry, monkeypatch):
    store, observation = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("DROP TABLE issuer_versions")
        db.execute("DROP TABLE issuers")
        db.execute("DROP TABLE quality_reports")
        db.execute("DROP TABLE normalizations")
        db.execute("PRAGMA user_version=3")
    monkeypatch.setattr(store_module, "_NORMALIZATION_SCHEMA", "CREATE TABLE invalide (")
    with pytest.raises(sqlite3.Error):
        DocumentStore(store.root)
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
        assert db.execute("SELECT count(*) FROM observations WHERE id = ?", (observation["id"],)).fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE name='normalizations'").fetchone()[0] == 0


def test_cli_add_list_show_and_required_conventions(registry):
    store, observation = registry
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    def run(*args):
        return subprocess.run(base + list(args), text=True, capture_output=True, check=False)
    incomplete = run("normalize-add", "--observation-id", observation["id"])
    assert incomplete.returncode != 0
    assert list_normalizations(store, observation["id"]) == []
    result = run("normalize-add", "--observation-id", observation["id"],
                 "--decimal-separator", "virgule", "--group-separator", "espace")
    assert result.returncode == 0, result.stderr
    record = json.loads(result.stdout)["record"]
    listing = run("list-normalizations", "--observation-id", observation["id"])
    assert listing.returncode == 0, listing.stderr
    assert json.loads(listing.stdout) == [record]
    show = run("show-normalization", "--id", record["id"])
    assert show.returncode == 0, show.stderr
    assert json.loads(show.stdout) == record
