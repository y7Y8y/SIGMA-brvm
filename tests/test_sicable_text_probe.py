import json
from pathlib import Path

import pytest

from sigma_documents.sicable_text_probe import compare_sample, _PATH, _integer
from sigma_documents.store import RegistryError

DATA = Path(__file__).resolve().parents[1] / "docs/recherche/donnees/echantillon-biic-sicable.json"
TEXT = """Autre table 21 263 067
2 COMPTE DE RÉSULTATS
  Compte de Résultat (en Milliers FCFA)  Exercice 2025  Exercice 2024
  Chiffre d'Affaires total  21 263 067  19 125 319
  Résultat net de l'exercice : perte entre ( )  1 439 474  1 375 096
3 TABLEAU DES FLUX DE TRESORERIE
"""


@pytest.fixture
def inputs():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    manifest = {"path": _PATH, "kind": "texte_extrait_par_un_tiers_pas_pdf_original",
                "repository": "tiers", "commit": "a" * 40, "text_sha256": "b" * 64}
    return manifest, data


def test_compares_each_row_and_column_in_section(inputs):
    manifest, data = inputs
    result = compare_sample(manifest, TEXT, data)
    assert len(result["checks"]) == 4 and all(c["matches"] for c in result["checks"])
    assert result["qualification"] == "non_evaluee"


def test_swapping_columns_detected(inputs):
    manifest, data = inputs
    text = TEXT.replace("21 263 067  19 125 319", "19 125 319  21 263 067")
    result = compare_sample(manifest, text, data)
    assert sum(c["matches"] for c in result["checks"]) == 2


def test_swapping_header_and_values_preserves_correct_mapping(inputs):
    manifest, data = inputs
    text = TEXT.replace("Exercice 2025  Exercice 2024", "Exercice 2024  Exercice 2025")
    text = text.replace("21 263 067  19 125 319", "19 125 319  21 263 067")
    text = text.replace("1 439 474  1 375 096", "1 375 096  1 439 474")
    assert all(c["matches"] for c in compare_sample(manifest, text, data)["checks"])


@pytest.mark.parametrize("text", [TEXT.replace("Exercice 2024", "Exercice 2025"),
    TEXT.replace("21 263 067  19 125 319", "21 263 067"),
    TEXT.replace("2 COMPTE DE RÉSULTATS", "unknown"),
    TEXT.replace("3 TABLEAU DES FLUX DE TRESORERIE", "unknown"),
    TEXT.replace("1 439 474  1 375 096", "??  1 375 096"),
    TEXT.replace("  Chiffre d'Affaires total  21 263 067  19 125 319", "  Chiffre d'Affaires total  21 263 067  19 125 319\n  Chiffre d'Affaires total  21 263 067  19 125 319")])
def test_ambiguous_layout_refuses(inputs, text):
    with pytest.raises(RegistryError):
        compare_sample(inputs[0], text, inputs[1])


def test_wrong_artifact_refused_and_parenthesized_sign():
    assert _integer("(15 254)") == "-15254"
    with pytest.raises(RegistryError):
        _integer("15 25")


def test_cli_mismatch_returns_nonzero(tmp_path):
    import hashlib
    import subprocess
    import sys
    from sigma_documents.third_party_text import archive_text
    source = TEXT.replace("21 263 067  19 125 319", "19 125 319  21 263 067").encode()
    blob = hashlib.sha1(b"blob " + str(len(source)).encode() + b"\0" + source).hexdigest()
    record = archive_text(tmp_path, _PATH, "a" * 40, source, blob)
    result = subprocess.run([sys.executable, "-m", "sigma_documents.sicable_text_probe",
                             "--storage", str(tmp_path), "--manifest", record["manifest_id"],
                             "--data", str(DATA)], capture_output=True, text=True)
    assert result.returncode == 2
    assert any(not item["matches"] for item in json.loads(result.stdout)["checks"])
