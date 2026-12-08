import hashlib
import json
import sqlite3
import subprocess
import sys
from fractions import Fraction

import pymupdf
import pytest

from sigma_documents.backup import create_backup, restore_backup
from sigma_documents.extraction_store import save_extraction
from sigma_documents.issuer_observations import invalidate_link, save_link
from sigma_documents.issuers import save_issuer
from sigma_documents.normalization import save_normalization
from sigma_documents.observations import save_observation
from sigma_documents.sector_pilot import _percent_2dp, calculate_experiment
from sigma_documents.store import DocumentStore, Metadata, RegistryError

BANK = "coefficient_exploitation_experimental_v1"
INDUSTRY = "marge_nette_experimentale_v1"
Q1 = "ALPHA charges 100 FCFA 2025 individuel"
Q2 = "ALPHA produit 800 FCFA 2025 individuel"
Q3 = "ALPHA resultat -20 FCFA 2025 individuel"
Q4 = "ALPHA revenus +0 FCFA 2025 individuel"
Q5 = "ALPHA autre 400 FCFA 2024 individuel"


@pytest.fixture
def pilot(tmp_path):
    path = tmp_path / "fictif.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for i, quote in enumerate((Q1, Q2, Q3, Q4, Q5)):
            page.insert_text((40, 50 + i * 25), quote)
        pdf.save(path)
    store = DocumentStore(tmp_path / "registry")
    store.save(path, Metadata("synthetique", "doc", "Fictif", "2026-01-01"))
    ext = save_extraction(store, "synthetique", "doc")
    save_issuer(store, "alpha", "ALPHA", ext["id"], 1, Q1)
    candidates = []
    for quote, label, raw, period in [(Q1, "charges", "100", "2025"), (Q2, "produit", "800", "2025"),
                                       (Q3, "resultat", "-20", "2025"), (Q4, "revenus", "+0", "2025"),
                                       (Q5, "autre", "400", "2024")]:
        obs = save_observation(store, ext["id"], 1, quote, label, raw, unit_text="FCFA",
                               period_text=period, scope_text="individuel")["record"]
        link = save_link(store, "alpha", 1, obs["id"])["record"]
        norm = save_normalization(store, obs["id"], "aucun", "aucun")["record"]
        candidates.append((link, norm))
    return store, ext, candidates


def calc(store, method, profile, a, b):
    return calculate_experiment(store, method, profile, a[0]["id"], a[1]["id"], b[0]["id"], b[1]["id"])


def test_sector_specific_formulas_exact_result_and_traceability(pilot):
    store, ext, items = pilot
    original = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    bank = calc(DocumentStore(store.root, read_only=True), BANK, "banque", items[0], items[1])
    assert bank["ratio_exact"] == {"numerator": "1", "denominator": "8"}
    assert bank["percentage_text"] == "12.50"
    assert bank["qualification"] == "non_evaluee" and bank["usage"] == "experimental_ne_pas_utiliser_pour_investir"
    assert bank["declared_roles"] == {"numerator": "charges_exploitation", "denominator": "produit_net_bancaire"}
    assert bank["context_text"] == {"unit_text": "FCFA", "period_text": "2025", "scope_text": "individuel"}
    assert bank["numerator"]["normalization"] == items[0][1]
    assert bank["numerator"]["link"] == items[0][0]
    assert bank["numerator"]["normalization"]["observation"]["observation"]["quote"] == Q1
    assert bank["denominator"]["link"] == items[1][0]
    industry = calc(store, INDUSTRY, "non_financiere", items[2], items[1])
    assert industry["ratio_exact"] == {"numerator": "-1", "denominator": "40"}
    assert industry["percentage_text"] == "-2.50"
    assert industry["declared_roles"]["numerator"] == "resultat_net"
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == original


@pytest.mark.parametrize("x,expected", [(Fraction(1, 3), "33.33"), (Fraction(1, 8), "12.50"),
                                         (Fraction(1, 20000), "0.00"), (Fraction(3, 20000), "0.02"),
                                         (Fraction(-3, 20000), "-0.02"), (Fraction(0), "0.00")])
def test_exact_half_even_rounding(x, expected):
    assert _percent_2dp(x) == expected


def test_unsupported_or_cross_sector_method_rejected(pilot):
    store, _, i = pilot
    with pytest.raises(RegistryError, match="profil"):
        calc(store, BANK, "non_financiere", i[0], i[1])
    with pytest.raises(RegistryError, match="profil"):
        calc(store, INDUSTRY, "banque", i[0], i[1])
    with pytest.raises(RegistryError):
        calc(store, "unknown", "banque", i[0], i[1])


def test_incompatible_context_negative_expenses_zero_and_duplicate_refused(pilot):
    store, _, i = pilot
    with pytest.raises(RegistryError, match="période"):
        calc(store, BANK, "banque", i[0], i[4])
    with pytest.raises(RegistryError, match="nul ou négatif"):
        calc(store, BANK, "banque", i[0], i[3])
    with pytest.raises(RegistryError, match="charges bancaires"):
        calc(store, BANK, "banque", i[2], i[1])
    with pytest.raises(RegistryError, match="distincts"):
        calc(store, BANK, "banque", i[0], i[0])
    with pytest.raises(RegistryError, match="correspond pas"):
        calculate_experiment(store, BANK, "banque", i[0][0]["id"], i[1][1]["id"], i[1][0]["id"], i[0][1]["id"])


def test_alternative_normalizations_are_not_silently_selected(pilot):
    store, _, i = pilot
    obs = i[0][1]["observation"]["id"]
    save_normalization(store, obs, "point", "aucun")
    with pytest.raises(RegistryError, match="Plusieurs normalisations"):
        calc(store, BANK, "banque", i[0], i[1])


def test_invalid_link_fails_even_if_original_number_remains(pilot):
    store, _, i = pilot
    invalidate_link(store, i[0][0]["id"], "Erreur")
    with pytest.raises(RegistryError, match="invalidé"):
        calc(store, BANK, "banque", i[0], i[1])


def test_missing_or_corrupted_source_blocks_new_calculation(pilot):
    store, ext, i = pilot
    original = store.objects / ext["original_sha256"]
    original.write_bytes(b"bad")
    with pytest.raises(RegistryError, match="Empreinte de l'original"):
        calc(store, BANK, "banque", i[0], i[1])
    original.unlink()
    with pytest.raises(RegistryError, match="absent"):
        calc(store, BANK, "banque", i[0], i[1])


def test_corrupt_normalization_does_not_get_calculated(pilot):
    store, _, i = pilot
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE normalizations SET payload='{}' WHERE id=?", (i[0][1]["id"],))
    with pytest.raises(RegistryError, match="Empreinte"):
        calc(store, BANK, "banque", i[0], i[1])


def test_issuer_revision_does_not_mix_versions(pilot):
    store, ext, i = pilot
    save_issuer(store, "alpha", "ALPHA", ext["id"], 1, Q2, revise=True)
    other = save_link(store, "alpha", 2, i[1][1]["observation"]["id"])["record"]
    with pytest.raises(RegistryError, match="même version de l'émetteur"):
        calc(store, BANK, "banque", i[0], (other, i[1][1]))


def test_different_observation_documents_refused(pilot, tmp_path):
    store, ext, i = pilot
    path = tmp_path / "other.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), Q2)
        pdf.save(path)
    store.save(path, Metadata("synthetique", "autre", "Autre", "2026-01-01"))
    other_ext = save_extraction(store, "synthetique", "autre")
    obs = save_observation(store, other_ext["id"], 1, Q2, "produit", "800", unit_text="FCFA",
                           period_text="2025", scope_text="individuel")["record"]
    link = save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)["record"]
    norm = save_normalization(store, obs["id"], "aucun", "aucun")["record"]
    with pytest.raises(RegistryError, match="même version documentaire"):
        calc(store, BANK, "banque", i[0], (link, norm))


def test_snapshot_remains_consistent_during_concurrent_invalidation(pilot, monkeypatch):
    from sigma_documents import sector_pilot
    store, _, i = pilot
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0].lower() == "wal"
    original = sector_pilot._candidate
    called = False
    def invalidate_after_first_read(db, target_store, link_id, norm_id):
        nonlocal called
        result = original(db, target_store, link_id, norm_id)
        if not called:
            called = True
            invalidate_link(store, i[1][0]["id"], "Après ouverture de la lecture")
        return result
    with monkeypatch.context() as m:
        m.setattr(sector_pilot, "_candidate", invalidate_after_first_read)
        result = calc(store, BANK, "banque", i[0], i[1])
    assert result["denominator"]["link"]["current_status"] == "a_verifier"
    with pytest.raises(RegistryError, match="invalidé"):
        calc(store, BANK, "banque", i[0], i[1])


def test_backup_restore_and_cli(pilot, tmp_path):
    store, _, i = pilot
    before = calc(store, BANK, "banque", i[0], i[1])
    create_backup(store.root, tmp_path / "backup")
    restore_backup(tmp_path / "backup", tmp_path / "restored")
    cmd = [sys.executable, "-m", "sigma_documents.sector_pilot", "--storage", str(tmp_path / "restored"),
           "--method", BANK, "--profile", "banque", "--numerator-link", i[0][0]["id"],
           "--numerator-normalization", i[0][1]["id"], "--denominator-link", i[1][0]["id"],
           "--denominator-normalization", i[1][1]["id"]]
    output = subprocess.run(cmd, text=True, capture_output=True)
    assert output.returncode == 0, output.stderr
    result = json.loads(output.stdout)
    assert {k: v for k, v in result.items() if k != "generated_at"} == {k: v for k, v in before.items() if k != "generated_at"}
    assert subprocess.run(cmd[:-1] + ["absent"], text=True, capture_output=True).returncode == 1


@pytest.mark.parametrize("unit,period,scope,error", [
    (None, "2025", "individuel", "unité"), ("FCFA", None, "individuel", "période"),
    ("FCFA", "2025", None, "périmètre"), ("CFA", "2025", "individuel", "unité"),
    ("FCFA", "2025", "dividuel", "périmètre"),
])
def test_missing_or_unequal_context_is_refused(pilot, unit, period, scope, error):
    store, ext, i = pilot
    obs = save_observation(store, ext["id"], 1, Q1, "charges", "100", unit_text=unit,
                           period_text=period, scope_text=scope)["record"]
    link = save_link(store, "alpha", 1, obs["id"])["record"]
    norm = save_normalization(store, obs["id"], "aucun", "aucun")["record"]
    with pytest.raises(RegistryError, match=error):
        calc(store, BANK, "banque", (link, norm), i[1])


def test_incorrect_id_fails_and_writable_store_stays_read_only(pilot):
    store, _, i = pilot
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    with pytest.raises(RegistryError, match="introuvable"):
        calculate_experiment(store, BANK, "banque", "absent", i[0][1]["id"], i[1][0]["id"], i[1][1]["id"])
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before


def test_extreme_fraction_uses_no_float():
    value = Fraction(10**255 - 1, 10**253)
    assert _percent_2dp(value).endswith(".00")
    assert _percent_2dp(Fraction(1, 100000000000000000000000)) == "0.00"


def test_synthetic_wrong_column_remains_unverified_even_if_context_matches(tmp_path):
    # Deliberately attribute a 2024 number to 2025. The same header appears in
    # both quotes, but string equality is not proof of the value's column.
    lines = ["ALPHA banque FCFA individuel 2025 2024",
             "Charges 2025 : 100 FCFA ; 2024 : 80 FCFA",
             "PNB 2025 : 800 FCFA ; 2024 : 400 FCFA"]
    pdf_path = tmp_path / "colonnes-fictives.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        for row, line in enumerate(lines):
            page.insert_text((40, 50 + row * 25), line)
        pdf.save(pdf_path)
    store = DocumentStore(tmp_path / "registry")
    store.save(pdf_path, Metadata("synthetique", "table", "Tableau fictif", "2026-01-01"))
    ext = save_extraction(store, "synthetique", "table")
    save_issuer(store, "alpha", "ALPHA", ext["id"], 1, lines[0])
    quote = "\n".join(lines)
    pnb = save_observation(store, ext["id"], 1, quote, "PNB", "800", unit_text="FCFA",
                           period_text="2025", scope_text="individuel")["record"]
    pnb_link = save_link(store, "alpha", 1, pnb["id"])["record"]
    pnb_norm = save_normalization(store, pnb["id"], "aucun", "aucun")["record"]
    # Select 2024 PNB instead and 2025 charges: they are textually unique.
    wrong = save_observation(store, ext["id"], 1, quote, "PNB", "400", unit_text="FCFA",
                             period_text="2025", scope_text="individuel")["record"]
    wrong_link = save_link(store, "alpha", 1, wrong["id"])["record"]
    wrong_norm = save_normalization(store, wrong["id"], "aucun", "aucun")["record"]
    charges = save_observation(store, ext["id"], 1, quote, "Charges", "100", unit_text="FCFA",
                               period_text="2025", scope_text="individuel")["record"]
    charges_link = save_link(store, "alpha", 1, charges["id"])["record"]
    charges_norm = save_normalization(store, charges["id"], "aucun", "aucun")["record"]
    correct = calc(store, BANK, "banque", (charges_link, charges_norm), (pnb_link, pnb_norm))
    wrong_result = calc(store, BANK, "banque", (charges_link, charges_norm), (wrong_link, wrong_norm))
    assert correct["percentage_text"] == "12.50"
    assert wrong_result["percentage_text"] == "25.00"
    assert wrong_result["qualification"] == "non_evaluee"
    assert wrong_result["usage"] == "experimental_ne_pas_utiliser_pour_investir"
    assert any("concordance textuelle" in text for text in wrong_result["limitations"])
