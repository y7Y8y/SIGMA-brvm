import hashlib
import json
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError

import pymupdf
import pytest

from sigma_documents import quality_history as quality_history_module, store as store_module
from sigma_documents.backup import create_backup, restore_backup, verify_backup
from sigma_documents.extraction_store import save_extraction
from sigma_documents.normalization import save_normalization
from sigma_documents.observations import save_observation
from sigma_documents.quality import quality_report
from sigma_documents.quality_history import get_quality_report, list_quality_reports, save_quality_report
from sigma_documents.store import DocumentStore, Metadata, RegistryError


def make_candidate(tmp_path, text="Revenue 2025 : 1 234,50 millions XOF", raw="1 234,50",
                   decimal="virgule", group="espace"):
    file = tmp_path / "synthetic.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), text)
        pdf.save(file)
    store = DocumentStore(tmp_path / "registry")
    metadata = Metadata("source-test", "doc-test", "Document synthétique", "2026-01-02", "2026-01-01")
    store.save(file, metadata)
    extraction = save_extraction(store, "source-test", "doc-test")
    observation = save_observation(store, extraction["id"], 1, text, "Revenue", raw)["record"]
    normalization = save_normalization(store, observation["id"], decimal, group)["record"]
    return store, file, metadata, extraction, observation, normalization


@pytest.fixture
def candidate(tmp_path):
    return make_candidate(tmp_path)


def checks(report):
    return {item["code"]: item for item in report["checks"]}


def test_capture_list_show_preserves_full_provenance(candidate):
    store, _, _, extraction, observation, normalization = candidate
    result = save_quality_report(store, normalization["id"])
    report = result["report"]
    assert report["id"] == result["id"]
    assert report["recorded_at"] == result["saved_at"]
    assert report["persisted"] is True
    assert report["qualification"] == result["qualification"] == "non_evaluee"
    assert report["normalization_sha256"] == normalization["normalization_sha256"]
    assert report["reference"]["normalization_id"] == normalization["id"]
    assert report["reference"]["observation_id"] == observation["id"]
    assert report["reference"]["extraction_id"] == extraction["id"]
    assert len(report["checks"]) == 18
    assert checks(report)["SOURCE-AUTORITE"]["status"] == "non_evalue"
    assert checks(report)["REVUE-HUMAINE"]["status"] == "non_evalue"
    assert get_quality_report(store, result["id"]) == result
    listed = list_quality_reports(store, normalization["id"])
    assert listed == [{key: value for key, value in result.items() if key != "report"}]
    assert quality_report(store, normalization["id"])["persisted"] is False
    with sqlite3.connect(store.db_path) as db:
        payload, digest = db.execute("SELECT payload, sha256 FROM quality_reports").fetchone()
        assert hashlib.sha256(payload.encode("utf-8")).hexdigest() == digest


def test_reports_are_distinct_and_not_recomputed_when_new_data_arrives(tmp_path):
    store, _, metadata, _, observation, normalization = make_candidate(
        tmp_path, "Revenue : 1,234", "1,234", "virgule", "aucun")
    before = save_quality_report(store, normalization["id"])
    assert checks(before["report"])["NORMALISATION-ALTERNATIVES"]["status"] == "renseigne"
    assert checks(before["report"])["DOCUMENT-VERSION"]["status"] == "renseigne"
    save_normalization(store, observation["id"], "point", "virgule")
    revised = tmp_path / "revised.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "Revised synthetic")
        pdf.save(revised)
    store.save(revised, metadata, revise=True)
    after = save_quality_report(store, normalization["id"])
    assert before["id"] != after["id"]
    assert checks(after["report"])["NORMALISATION-ALTERNATIVES"]["status"] == "a_examiner"
    assert checks(after["report"])["DOCUMENT-VERSION"]["status"] == "a_examiner"
    assert get_quality_report(store, before["id"]) == before
    assert {item["id"] for item in list_quality_reports(store, normalization["id"])} == {before["id"], after["id"]}
    assert before["qualification"] == after["qualification"] == "non_evaluee"


def test_original_unavailable_then_repaired_does_not_rewrite_history(candidate, tmp_path):
    store, file, _, _, observation, normalization = candidate
    archived = store.objects / observation["original_sha256"]
    archived.unlink()
    failed = save_quality_report(store, normalization["id"])
    assert checks(failed["report"])["ORIGINAL-INTEGRITE"]["status"] == "echec"
    assert failed["qualification"] == "non_evaluee"
    with pytest.raises(RegistryError):
        create_backup(store.root, tmp_path / "missing-backup")
    # Simulate independent restoration of the original, not a silent correction by SIGMA.
    archived.write_bytes(file.read_bytes())
    assert checks(quality_report(store, normalization["id"]))["ORIGINAL-INTEGRITE"]["status"] == "conforme"
    assert get_quality_report(store, failed["id"]) == failed
    create_backup(store.root, tmp_path / "backup")
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    restored = DocumentStore(tmp_path / "restored", read_only=True)
    assert get_quality_report(restored, failed["id"]) == failed
    assert checks(failed["report"])["ORIGINAL-INTEGRITE"]["status"] == "echec"


def test_capture_failure_and_missing_identifiers_leave_no_partial_report(candidate):
    store, _, _, _, _, normalization = candidate
    with pytest.raises(RegistryError, match="introuvable"):
        save_quality_report(store, "missing")
    with pytest.raises(RegistryError, match="introuvable"):
        list_quality_reports(store, "missing")
    with pytest.raises(RegistryError, match="introuvable"):
        get_quality_report(store, "missing")
    with sqlite3.connect(store.db_path) as db:
        db.execute("CREATE TRIGGER fail_report BEFORE INSERT ON quality_reports BEGIN SELECT RAISE(ABORT, 'test'); END")
    with pytest.raises(sqlite3.IntegrityError):
        save_quality_report(store, normalization["id"])
    assert list_quality_reports(store, normalization["id"]) == []


def test_read_only_can_consult_but_never_capture(candidate):
    store, _, _, _, _, normalization = candidate
    saved = save_quality_report(store, normalization["id"])
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    readonly = DocumentStore(store.root, read_only=True)
    assert get_quality_report(readonly, saved["id"]) == saved
    assert len(list_quality_reports(readonly, normalization["id"])) == 1
    with pytest.raises(RegistryError, match="lecture seule"):
        save_quality_report(readonly, normalization["id"])
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before


def test_report_corruption_is_rejected_on_read_and_backup(candidate, tmp_path):
    store, _, _, _, _, normalization = candidate
    saved = save_quality_report(store, normalization["id"])
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE quality_reports SET payload = '{}' WHERE id = ?", (saved["id"],))
    with pytest.raises(RegistryError, match="Empreinte du rapport"):
        get_quality_report(store, saved["id"])
    with pytest.raises(RegistryError, match="Empreinte du rapport"):
        create_backup(store.root, tmp_path / "backup")
    assert not (tmp_path / "backup").exists()


def test_modified_status_with_recomputed_hash_is_not_promoted(candidate, tmp_path):
    store, _, _, _, _, normalization = candidate
    saved = save_quality_report(store, normalization["id"])
    with sqlite3.connect(store.db_path) as db:
        raw = db.execute("SELECT payload FROM quality_reports WHERE id = ?", (saved["id"],)).fetchone()[0]
        report = json.loads(raw)
        checks(report)["SOURCE-AUTORITE"]["status"] = "conforme"
        text = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        db.execute("UPDATE quality_reports SET payload = ?, sha256 = ? WHERE id = ?", (text, digest, saved["id"]))
    with pytest.raises(RegistryError, match="incohérent"):
        get_quality_report(store, saved["id"])
    with pytest.raises(RegistryError, match="incohérent"):
        create_backup(store.root, tmp_path / "backup")


def test_backup_rejects_corrupted_report_even_with_new_database_digest(candidate, tmp_path):
    store, _, _, _, _, normalization = candidate
    saved = save_quality_report(store, normalization["id"])
    backup = tmp_path / "backup"
    create_backup(store.root, backup)
    with sqlite3.connect(backup / "registry.sqlite3") as db:
        db.execute("UPDATE quality_reports SET payload = '{}' WHERE id = ?", (saved["id"],))
    manifest_path = backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["database_sha256"] = DocumentStore._hash_file(backup / "registry.sqlite3")
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(RegistryError, match="Empreinte du rapport"):
        verify_backup(backup)
    with pytest.raises(RegistryError):
        restore_backup(backup, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()
    assert get_quality_report(store, saved["id"]) == saved


def test_backup_v4_restore_and_migration_preserve_normalization(candidate, tmp_path):
    store, _, _, _, _, normalization = candidate
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("DROP TABLE issuer_versions")
        db.execute("DROP TABLE issuers")
        db.execute("DROP TABLE quality_reports")
        db.execute("PRAGMA user_version=4")
    create_backup(store.root, tmp_path / "backup-v4")
    assert verify_backup(tmp_path / "backup-v4")["valid"]
    restore_backup(tmp_path / "backup-v4", tmp_path / "restored")
    with pytest.raises(RegistryError, match="lecture seule"):
        DocumentStore(tmp_path / "restored", read_only=True)
    upgraded = DocumentStore(tmp_path / "restored")
    with sqlite3.connect(upgraded.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8
    assert list_quality_reports(upgraded, normalization["id"]) == []
    assert save_quality_report(upgraded, normalization["id"])["qualification"] == "non_evaluee"
    assert verify_backup(tmp_path / "backup-v4")["valid"]


def test_failed_v4_migration_rolls_back(candidate, monkeypatch):
    store, _, _, _, _, normalization = candidate
    with sqlite3.connect(store.db_path) as db:
        db.execute("DROP TABLE issuer_link_invalidations")
        db.execute("DROP TABLE issuer_observation_links")
        db.execute("DROP TABLE issuer_versions")
        db.execute("DROP TABLE issuers")
        db.execute("DROP TABLE quality_reports")
        db.execute("PRAGMA user_version=4")
    monkeypatch.setattr(store_module, "_QUALITY_REPORT_SCHEMA", "CREATE TABLE invalid (")
    with pytest.raises(sqlite3.Error):
        DocumentStore(store.root)
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        assert db.execute("SELECT count(*) FROM normalizations WHERE id = ?", (normalization["id"],)).fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM sqlite_master WHERE name='quality_reports'").fetchone()[0] == 0


def test_capture_blocks_concurrent_registry_writer(tmp_path, monkeypatch):
    store, _, _, _, observation, normalization = make_candidate(tmp_path, "Revenue : 1,234", "1,234", "virgule", "aucun")
    entered = threading.Event()
    proceed = threading.Event()
    writer_started = threading.Event()
    original_quality = quality_history_module.quality_report
    def slow_report(*args):
        entered.set()
        if not proceed.wait(5):
            raise RuntimeError("délai de test dépassé")
        return original_quality(*args)
    def writer():
        writer_started.set()
        return save_normalization(store, observation["id"], "point", "virgule")
    monkeypatch.setattr(quality_history_module, "quality_report", slow_report)
    with ThreadPoolExecutor(max_workers=2) as pool:
        snapshot = pool.submit(save_quality_report, store, normalization["id"])
        try:
            assert entered.wait(5)
            writing = pool.submit(writer)
            assert writer_started.wait(5)
            with pytest.raises(TimeoutError):
                writing.result(timeout=0.2)
        finally:
            proceed.set()
        before = snapshot.result(timeout=5)
        assert writing.result(timeout=5)["created"]
    assert checks(before["report"])["NORMALISATION-ALTERNATIVES"]["status"] == "renseigne"
    assert checks(quality_report(store, normalization["id"]))["NORMALISATION-ALTERNATIVES"]["status"] == "a_examiner"
    assert get_quality_report(store, before["id"]) == before


def test_cli_capture_list_and_show(candidate):
    store, _, _, _, _, normalization = candidate
    base = [sys.executable, "-m", "sigma_documents", "--storage", str(store.root)]
    def run(*args):
        return subprocess.run(base + list(args), text=True, capture_output=True, check=False)
    saved = run("quality-save", "--normalization-id", normalization["id"])
    assert saved.returncode == 0, saved.stderr
    record = json.loads(saved.stdout)
    listed = run("list-quality", "--normalization-id", normalization["id"])
    assert listed.returncode == 0, listed.stderr
    assert json.loads(listed.stdout)[0]["id"] == record["id"]
    shown = run("show-quality", "--id", record["id"])
    assert shown.returncode == 0, shown.stderr
    assert json.loads(shown.stdout) == record
    missing = run("show-quality", "--id", "missing")
    assert missing.returncode == 1
    assert missing.stdout == ""


def test_concurrent_captures_are_distinct_historical_events(candidate):
    store, _, _, _, _, normalization = candidate
    with ThreadPoolExecutor(max_workers=2) as pool:
        records = list(pool.map(lambda _: save_quality_report(store, normalization["id"]), range(2)))
    assert records[0]["id"] != records[1]["id"]
    assert len(list_quality_reports(store, normalization["id"])) == 2
    assert all(record["qualification"] == "non_evaluee" for record in records)


def test_report_id_and_recorded_time_are_bound_to_digest(candidate):
    store, _, _, _, _, normalization = candidate
    saved = save_quality_report(store, normalization["id"])
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE quality_reports SET saved_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (saved["id"],))
    with pytest.raises(RegistryError, match="incohérent"):
        get_quality_report(store, saved["id"])


def test_saving_report_does_not_require_pdf_engine(candidate, monkeypatch):
    import builtins
    store, _, _, _, _, normalization = candidate
    original_import = builtins.__import__
    def no_pdf(name, *args, **kwargs):
        if name == "pymupdf":
            raise ImportError("PDF engine unavailable")
        return original_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", no_pdf)
    saved = save_quality_report(store, normalization["id"])
    assert get_quality_report(DocumentStore(store.root, read_only=True), saved["id"]) == saved


@pytest.mark.parametrize("tamper", ["original_hash", "version_status", "chain_page", "timestamp"])
def test_rehashed_but_inconsistent_report_is_rejected(candidate, tamper):
    store, _, _, _, _, normalization = candidate
    saved = save_quality_report(store, normalization["id"])
    with sqlite3.connect(store.db_path) as db:
        raw = db.execute("SELECT payload FROM quality_reports WHERE id = ?", (saved["id"],)).fetchone()[0]
        report = json.loads(raw)
        if tamper == "original_hash":
            checks(report)["ORIGINAL-INTEGRITE"]["evidence"]["actual_sha256"] = "0" * 64
        elif tamper == "version_status":
            checks(report)["DOCUMENT-VERSION"]["status"] = "a_examiner"
        elif tamper == "chain_page":
            checks(report)["CHAINE-REPRODUCIBLE"]["evidence"]["page"] = True
        else:
            report["generated_at"] = "2026-01-01T12:00:00"  # no timezone
        text = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        db.execute("UPDATE quality_reports SET payload = ?, sha256 = ? WHERE id = ?", (text, digest, saved["id"]))
    with pytest.raises(RegistryError, match="incohérent"):
        get_quality_report(store, saved["id"])


def test_capture_and_backup_with_wal_mode(candidate, tmp_path):
    store, _, _, _, _, normalization = candidate
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    saved = save_quality_report(store, normalization["id"])
    create_backup(store.root, tmp_path / "backup-wal")
    restore_backup(tmp_path / "backup-wal", tmp_path / "restored")
    assert get_quality_report(DocumentStore(tmp_path / "restored", read_only=True), saved["id"]) == saved
