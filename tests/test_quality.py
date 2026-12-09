import copy
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

from sigma_documents import quality as quality_module
from sigma_documents.extraction_store import save_extraction
from sigma_documents.normalization import save_normalization
from sigma_documents.observations import save_observation
from sigma_documents.quality import quality_report
from sigma_documents.store import DocumentStore, Metadata, RegistryError


TEXT = "Revenue 2025 : 1 234,50 millions XOF consolide"


def make_candidate(tmp_path, *, text=TEXT, raw="1 234,50", decimal="virgule", group="espace",
                   published="2026-01-01", acquired="2026-01-02", period=True, context=True, blank=False):
    file = tmp_path / "synthetic.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), text)
        if blank:
            pdf.new_page()
        pdf.save(file)
    store = DocumentStore(tmp_path / "registry")
    metadata = Metadata("source-test", "doc-test", "Document synthétique", acquired, published,
                        "2025-01-01" if period else None, "2025-12-31" if period else None)
    store.save(file, metadata)
    extraction = save_extraction(store, "source-test", "doc-test")
    observation = save_observation(
        store, extraction["id"], 1, text, "Revenue", raw,
        unit_text="millions XOF" if context else None,
        period_text="2025" if context else None,
        scope_text="consolide" if context else None,
    )["record"]
    normal = save_normalization(store, observation["id"], decimal, group)["record"]
    return store, file, metadata, extraction, observation, normal


@pytest.fixture
def candidate(tmp_path):
    return make_candidate(tmp_path)


def checks(report):
    return {check["code"]: check for check in report["checks"]}


def test_technical_checks_never_claim_financial_validation(candidate):
    store, _, _, extraction, observation, normal = candidate
    report = quality_report(store, normal["id"])
    result = checks(report)
    assert report["method"] == "diagnostic-technique-v1"
    assert report["schema_version"] == 1
    assert report["qualification"] == "non_evaluee"
    assert report["persisted"] is False
    assert report["generated_at"].endswith("+00:00")
    assert report["reference"] == {
        "normalization_id": normal["id"], "observation_id": observation["id"],
        "extraction_id": extraction["id"], "source": "source-test", "document_id": "doc-test",
        "document_version": 1, "page": 1,
    }
    assert len(result) == len(report["checks"])
    assert result["CHAINE-REPRODUCIBLE"]["status"] == "conforme"
    assert result["ORIGINAL-INTEGRITE"]["status"] == "conforme"
    assert result["DOCUMENT-METADONNEES"]["status"] == "conforme"
    assert result["DOCUMENT-CHRONOLOGIE"]["status"] == "conforme"
    assert result["OBSERVATION-UNITE"]["status"] == "renseigne"
    assert result["OBSERVATION-UNITE"]["evidence"]["value"] == "millions XOF"
    assert result["OBSERVATION-PERIODE"]["status"] == "renseigne"
    assert result["OBSERVATION-PERIMETRE"]["status"] == "renseigne"
    assert result["EXTRACTION-COUVERTURE"]["status"] == "non_evalue"
    for code in ("SOURCE-AUTORITE", "REVUE-HUMAINE", "FRAICHEUR", "CONTEXTE-FINANCIER"):
        assert result[code]["status"] == "non_evalue"
    assert "score" not in report


def test_missing_optional_data_is_not_converted_to_zero_or_called_invalid(tmp_path):
    store, _, _, _, _, normal = make_candidate(tmp_path, published=None, period=False, context=False)
    result = checks(quality_report(store, normal["id"]))
    for code in ("DOCUMENT-PUBLICATION", "DOCUMENT-PERIODE", "OBSERVATION-UNITE",
                 "OBSERVATION-PERIODE", "OBSERVATION-PERIMETRE"):
        assert result[code]["status"] == "non_renseigne"
    assert result["DOCUMENT-CHRONOLOGIE"]["status"] == "non_evalue"
    assert result["OBSERVATION-UNITE"]["evidence"]["value"] is None
    assert result["DOCUMENT-PERIODE"]["evidence"]["period_start"] is None


def test_chronology_is_flagged_not_silently_corrected(tmp_path):
    store, _, _, _, _, normal = make_candidate(tmp_path, published="2026-02-01", acquired="2026-01-02")
    report = quality_report(store, normal["id"])
    check = checks(report)["DOCUMENT-CHRONOLOGIE"]
    assert check["status"] == "a_examiner"
    assert check["evidence"]["published"] == "2026-02-01"
    assert check["evidence"]["acquired"] == "2026-01-02"
    assert report["qualification"] == "non_evaluee"


def test_blank_page_does_not_establish_document_is_scanned(tmp_path):
    store, _, _, _, _, normal = make_candidate(tmp_path, blank=True)
    check = checks(quality_report(store, normal["id"]))["EXTRACTION-COUVERTURE"]
    assert check["status"] == "a_examiner"
    assert check["evidence"]["pages_without_text"] == 1
    assert "scann" not in check["description"].lower()


def test_corrupt_missing_and_symlink_original_are_not_confused(candidate, tmp_path):
    store, file, _, _, observation, normal = candidate
    archived = store.objects / observation["original_sha256"]
    archived.write_bytes(b"corrompu")
    result = checks(quality_report(store, normal["id"]))["ORIGINAL-INTEGRITE"]
    assert result["status"] == "echec"
    assert result["evidence"]["reason"] == "empreinte_differente"
    archived.unlink()
    result = checks(quality_report(store, normal["id"]))["ORIGINAL-INTEGRITE"]
    assert result["evidence"]["reason"] == "absent_ou_non_regulier"
    try:
        archived.symlink_to(file)
    except OSError:
        pytest.skip("liens symboliques indisponibles")
    result = checks(quality_report(store, normal["id"]))["ORIGINAL-INTEGRITE"]
    assert result["evidence"]["reason"] == "lien_symbolique"


def test_inaccessible_original_reports_error_not_success(candidate, monkeypatch):
    store, _, _, _, _, normal = candidate
    def fail(path):
        raise PermissionError("lecture refusée")
    monkeypatch.setattr(store, "_hash_file", fail)
    check = checks(quality_report(store, normal["id"]))["ORIGINAL-INTEGRITE"]
    assert check["status"] == "echec"
    assert check["evidence"]["reason"] == "lecture_impossible"


def test_newer_document_version_is_flagged_but_old_record_preserved(candidate, tmp_path):
    store, _, metadata, _, observation, normal = candidate
    revised = tmp_path / "revised.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Revised synthetic document")
        pdf.save(revised)
    store.save(revised, metadata, revise=True)
    result = checks(quality_report(store, normal["id"]))
    assert result["DOCUMENT-VERSION"]["status"] == "a_examiner"
    assert result["DOCUMENT-VERSION"]["evidence"] == {"document_version": 1, "latest_version": 2}
    assert result["DOCUMENT-METADONNEES"]["status"] == "conforme"
    assert result["ORIGINAL-INTEGRITE"]["status"] == "conforme"
    assert observation["document_version"] == 1


def test_conflicting_interpretations_are_exposed_without_selecting_one(tmp_path):
    store, _, _, _, observation, first = make_candidate(
        tmp_path, text="Revenue : 1,234", raw="1,234", decimal="virgule", group="aucun", context=False,
    )
    second = save_normalization(store, observation["id"], "point", "virgule")["record"]
    report = quality_report(store, first["id"])
    result = checks(report)["NORMALISATION-ALTERNATIVES"]
    assert result["status"] == "a_examiner"
    assert {item["decimal_text"] for item in result["evidence"]["alternatives"]} == {"1.234", "1234"}
    assert {item["id"] for item in result["evidence"]["alternatives"]} == {first["id"], second["id"]}
    assert report["qualification"] == "non_evaluee"


def test_direct_metadata_change_is_detected(candidate):
    store, _, _, _, _, normal = candidate
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE versions SET title = 'different'")
    result = checks(quality_report(store, normal["id"]))
    assert result["DOCUMENT-METADONNEES"]["status"] == "echec"
    assert result["ORIGINAL-INTEGRITE"]["status"] == "conforme"


def test_corrupt_chain_fails_closed_without_positive_report(candidate):
    store, _, _, _, _, normal = candidate
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE normalizations SET payload = '{}' WHERE id = ?", (normal["id"],))
    with pytest.raises(RegistryError, match="Empreinte de la normalisation"):
        quality_report(store, normal["id"])
    with pytest.raises(RegistryError, match="introuvable"):
        quality_report(store, "inconnu")


def test_report_is_not_persisted_and_read_only_store_cannot_write(candidate):
    store, _, _, _, _, normal = candidate
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    read_only = DocumentStore(store.root, read_only=True)
    assert quality_report(read_only, normal["id"])["persisted"] is False
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before
    with pytest.raises(sqlite3.OperationalError):
        with read_only._connect() as db:
            db.execute("DELETE FROM normalizations")
    assert len(store.list_documents()) == 1


def test_read_only_store_refuses_old_schema_without_migration_or_creation(candidate, tmp_path):
    store, _, _, _, _, _ = candidate
    with sqlite3.connect(store.db_path) as db:
        db.execute("PRAGMA user_version = 3")
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    with pytest.raises(RegistryError, match="lecture seule"):
        DocumentStore(store.root, read_only=True)
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before
    missing = tmp_path / "missing"
    with pytest.raises(RegistryError, match="introuvable"):
        DocumentStore(missing, read_only=True)
    assert not missing.exists()


def test_malformed_metadata_is_signaled_and_not_invented(candidate, monkeypatch):
    store, _, _, _, _, normal = candidate
    original_get = quality_module.get_extraction
    def altered(*args):
        extraction = copy.deepcopy(original_get(*args))
        document = extraction["result"]["document"]
        document["published"] = "2025-13-99"
        document["period_start"] = "2025-12-31"
        document["period_end"] = "2025-01-01"
        return extraction
    monkeypatch.setattr(quality_module, "get_extraction", altered)
    result = checks(quality_report(store, normal["id"]))
    assert result["DOCUMENT-METADONNEES"]["status"] == "echec"
    assert result["DOCUMENT-PUBLICATION"]["status"] == "echec"
    assert result["DOCUMENT-CHRONOLOGIE"]["status"] == "non_evalue"
    assert result["DOCUMENT-PERIODE"]["status"] == "echec"


def test_cli_report_is_read_only_and_missing_registry_is_not_created(candidate, tmp_path):
    store, _, _, _, _, normal = candidate
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    result = subprocess.run(base + ["quality-check", "--normalization-id", normal["id"]],
                            text=True, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["qualification"] == "non_evaluee"
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before
    failure = subprocess.run(base + ["quality-check", "--normalization-id", "missing"],
                             text=True, capture_output=True, check=False)
    assert failure.returncode == 1
    assert failure.stdout == ""
    missing = tmp_path / "missing"
    result = subprocess.run([sys.executable, "-m", "sigma_documents", "--storage", str(missing),
                             "quality-check", "--normalization-id", "missing"],
                            text=True, capture_output=True, check=False)
    assert result.returncode == 1
    assert not missing.exists()


def test_read_only_registry_refuses_all_mutation_apis_without_staging(candidate):
    store, file, metadata, extraction, observation, normal = candidate
    readonly = DocumentStore(store.root, read_only=True)
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    with pytest.raises(RegistryError, match="lecture seule"):
        readonly.save(file, metadata)
    with pytest.raises(RegistryError, match="lecture seule"):
        save_extraction(readonly, "source-test", "doc-test")
    with pytest.raises(RegistryError, match="lecture seule"):
        save_observation(readonly, extraction["id"], 1, TEXT, "Revenue", "1 234,50")
    with pytest.raises(RegistryError, match="lecture seule"):
        save_normalization(readonly, observation["id"], "virgule", "espace")
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before
    assert list(store.staging.iterdir()) == []
    assert quality_report(readonly, normal["id"])["qualification"] == "non_evaluee"


def test_quality_after_backup_restore_rechecks_same_evidence(candidate, tmp_path):
    from sigma_documents.backup import create_backup, restore_backup
    store, _, _, _, _, normal = candidate
    before = quality_report(DocumentStore(store.root, read_only=True), normal["id"])
    create_backup(store.root, tmp_path / "backup")
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    after = quality_report(DocumentStore(tmp_path / "restored", read_only=True), normal["id"])
    assert after["checks"] == before["checks"]
    assert after["reference"] == before["reference"]
    assert after["qualification"] == "non_evaluee"
    assert after["persisted"] is False


def test_cli_json_contains_failure_even_when_report_generation_succeeds(candidate):
    store, _, _, _, observation, normal = candidate
    (store.objects / observation["original_sha256"]).unlink()
    result = subprocess.run([sys.executable, "-m", "sigma_documents", "--storage", str(store.root),
                             "quality-check", "--normalization-id", normal["id"]],
                            text=True, capture_output=True, check=False)
    assert result.returncode == 0  # Generation success is not data validity.
    report = json.loads(result.stdout)
    assert checks(report)["ORIGINAL-INTEGRITE"]["status"] == "echec"
    assert report["qualification"] == "non_evaluee"


def test_pdf_repair_and_unknown_coverage_are_not_hidden(candidate, monkeypatch):
    store, _, _, _, _, normal = candidate
    original_get = quality_module.get_extraction
    def altered(*args):
        extraction = copy.deepcopy(original_get(*args))
        extraction["result"]["extraction"]["pdf_repaired_by_engine"] = True
        extraction["result"]["extraction"]["pages_without_text"] = None
        return extraction
    monkeypatch.setattr(quality_module, "get_extraction", altered)
    result = checks(quality_report(store, normal["id"]))
    assert result["EXTRACTION-REPARATION"]["status"] == "a_examiner"
    assert result["EXTRACTION-COUVERTURE"]["status"] == "non_evalue"


def test_diagnostic_does_not_require_pdf_engine(candidate, monkeypatch):
    import builtins
    store, _, _, _, _, normal = candidate
    original_import = builtins.__import__
    def no_pdf(name, *args, **kwargs):
        if name == "pymupdf":
            raise ImportError("PDF engine indisponible")
        return original_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", no_pdf)
    assert quality_report(DocumentStore(store.root, read_only=True), normal["id"])["qualification"] == "non_evaluee"
