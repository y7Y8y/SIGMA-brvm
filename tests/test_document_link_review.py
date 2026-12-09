import hashlib
import json
import sqlite3
import subprocess
import sys

import pymupdf
import pytest

from sigma_documents.backup import create_backup, restore_backup, verify_backup
from sigma_documents.document_link_review import review_document_links
from sigma_documents.extraction_store import save_extraction
from sigma_documents.issuer_observations import get_link, save_link
from sigma_documents.issuers import save_issuer
from sigma_documents.normalization import save_normalization
from sigma_documents.observations import save_observation
from sigma_documents.sector_pilot import calculate_experiment
from sigma_documents.store import DocumentStore, Metadata, RegistryError


@pytest.fixture
def scenario(tmp_path):
    store = DocumentStore(tmp_path / "registry")
    extractions = []
    for doc, name in [("identite", "ALPHA"), ("suspect", "BETA"), ("bon", "ALPHA")]:
        path = tmp_path / (doc + ".pdf")
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((40, 50), f"{name} banque")
            page.insert_text((40, 100), f"{name} charges 100 FCFA 2025 individuel")
            page.insert_text((40, 130), f"{name} produit 800 FCFA 2025 individuel")
            pdf.save(path)
        store.save(path, Metadata("web", doc, doc, "2026-01-01"))
        extractions.append(save_extraction(store, "web", doc))
    alpha, suspect, good = extractions
    save_issuer(store, "alpha", "ALPHA", alpha["id"], 1, "ALPHA banque")
    save_issuer(store, "beta", "BETA", suspect["id"], 1, "BETA banque")
    pairs = []
    for ext, name in [(suspect, "BETA"), (good, "ALPHA")]:
        for role, raw in [("charges", "100"), ("produit", "800")]:
            obs = save_observation(store, ext["id"], 1, f"{name} {role} {raw} FCFA 2025 individuel",
                                   role, raw, unit_text="FCFA", period_text="2025", scope_text="individuel")["record"]
            link = save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)["record"]
            norm = save_normalization(store, obs["id"], "aucun", "aucun")["record"]
            pairs.append((link, norm, obs))
    beta_link = save_link(store, "beta", 1, pairs[0][2]["id"])["record"]
    return store, pairs, beta_link


def calc(store, a, b):
    return calculate_experiment(store, "coefficient_exploitation_experimental_v1", "banque",
                                a[0]["id"], a[1]["id"], b[0]["id"], b[1]["id"])



def apply_review(store, reason="Autre banque"):
    preview = review_document_links(store, "alpha", "web", "suspect", 1)
    return review_document_links(store, "alpha", "web", "suspect", 1, apply=True,
                                 reason=reason, expected_selection=preview["selection_sha256"])

def test_preview_apply_is_targeted_and_existing_pilot_is_blocked(scenario):
    store, pairs, beta = scenario
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    preview = review_document_links(DocumentStore(store.root, read_only=True), "alpha", "web", "suspect", 1)
    assert len(preview["links"]) == 2 and not preview["applied"]
    assert all(link["current_status"] == "a_verifier" for link in preview["links"])
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before
    result = apply_review(store)
    assert result["newly_invalidated"] == 2
    assert all(link["current_status"] == "invalide" for link in result["links"])
    with pytest.raises(RegistryError, match="invalidé"):
        calc(store, pairs[0], pairs[1])
    assert calc(store, pairs[2], pairs[3])["percentage_text"] == "12.50"
    assert get_link(store, beta["id"])["current_status"] == "a_verifier"
    again = apply_review(store)
    assert again["newly_invalidated"] == 0


def test_no_automatic_quarantine_and_invalidations_survive_backup(scenario, tmp_path):
    store, pairs, _ = scenario
    apply_review(store)
    # A new observation on the same document is not blocked: explicit limitation.
    ext = pairs[0][2]["observation"]["extraction_id"]
    obs = save_observation(store, ext, 1, "BETA banque", "banque", "BETA")["record"]
    new = save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)["record"]
    assert new["current_status"] == "a_verifier"
    create_backup(store.root, tmp_path / "backup")
    assert verify_backup(tmp_path / "backup")["valid"]
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    restored = DocumentStore(tmp_path / "restored", read_only=True)
    assert get_link(restored, pairs[0][0]["id"])["current_status"] == "invalide"
    assert get_link(restored, new["id"])["current_status"] == "a_verifier"


def test_invalid_input_and_missing_identifiers_fail_without_writes(scenario):
    store, pairs, _ = scenario
    for kwargs in [{"issuer_key": "absent", "source": "web", "document_id": "suspect", "document_version": 1},
                   {"issuer_key": "alpha", "source": "web", "document_id": "suspect", "document_version": True},
                   {"issuer_key": "alpha", "source": "web", "document_id": "suspect", "document_version": 2}]:
        with pytest.raises(RegistryError):
            review_document_links(store, **kwargs, apply=True, reason="erreur")
    with pytest.raises(RegistryError):
        review_document_links(store, "alpha", "web", "suspect", 1, apply=True)
    assert get_link(store, pairs[0][0]["id"])["current_status"] == "a_verifier"


def test_corrupt_one_link_rolls_back_entire_batch(scenario):
    store, pairs, _ = scenario
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE issuer_observation_links SET payload='{}' WHERE id=?", (pairs[1][0]["id"],))
    with pytest.raises(RegistryError):
        apply_review(store)
    assert get_link(store, pairs[0][0]["id"])["current_status"] == "a_verifier"


def test_cli_preview_and_explicit_apply(scenario):
    store, _, _ = scenario
    cmd = [sys.executable, "-m", "sigma_documents.document_link_review", "--storage", str(store.root),
           "--issuer", "alpha", "--source", "web", "--document-id", "suspect", "--version", "1"]
    out = subprocess.run(cmd, capture_output=True, text=True)
    assert out.returncode == 0 and len(json.loads(out.stdout)["links"]) == 2
    out = subprocess.run(cmd + ["--apply"], capture_output=True, text=True)
    assert out.returncode == 1 and not out.stdout
    preview = json.loads(subprocess.run(cmd, capture_output=True, text=True).stdout)
    out = subprocess.run(cmd + ["--apply", "--reason", "Mauvaise identité", "--selection-sha256", preview["selection_sha256"]], capture_output=True, text=True)
    assert out.returncode == 0 and json.loads(out.stdout)["newly_invalidated"] == 2


def test_unrelated_corruption_does_not_block_targeted_review(scenario):
    store, pairs, _ = scenario
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE issuer_observation_links SET payload='{}' WHERE id=?", (pairs[2][0]["id"],))
    result = apply_review(store)
    assert result["newly_invalidated"] == 2
    assert get_link(store, pairs[0][0]["id"])["current_status"] == "invalide"


def test_concurrent_applications_are_serialized_and_idempotent(scenario):
    from concurrent.futures import ThreadPoolExecutor
    store, _, _ = scenario
    preview = review_document_links(store, "alpha", "web", "suspect", 1)
    def apply_once(_):
        try:
            return review_document_links(store, "alpha", "web", "suspect", 1, apply=True,
                reason="Autre banque", expected_selection=preview["selection_sha256"])
        except RegistryError as exc:
            assert "sélection a changé" in str(exc)
            return None
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(apply_once, range(4)))
    assert sum(r is not None for r in results) == 1
    assert next(r for r in results if r is not None)["newly_invalidated"] == 2


def test_stale_preview_rejected_if_new_link_appears(scenario):
    store, pairs, _ = scenario
    preview = review_document_links(store, "alpha", "web", "suspect", 1)
    ext = pairs[0][2]["observation"]["extraction_id"]
    obs = save_observation(store, ext, 1, "BETA banque", "banque", "BETA")["record"]
    save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)
    with pytest.raises(RegistryError, match="sélection a changé"):
        review_document_links(store, "alpha", "web", "suspect", 1, apply=True,
                              reason="Autre banque", expected_selection=preview["selection_sha256"])
    assert get_link(store, pairs[0][0]["id"])["current_status"] == "a_verifier"
