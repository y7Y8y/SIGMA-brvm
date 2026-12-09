import json
from pathlib import Path

import pytest

from sigma_documents.sicable_balance_probe import compare_balance
from sigma_documents.sicable_text_probe import _PATH
from sigma_documents.store import RegistryError

DATA = Path(__file__).resolve().parents[1] / "docs/recherche/donnees/echantillon-biic-sicable.json"
TEXT = """=== page 1 ===
1 BILAN
  Bilan Actif (en Milliers FCFA)  31/12/2025  31/12/2024
  Stocks nets  7 399 907  5 406 384
  Créances et emplois assimilés nets  8 429 035  6 885 216
  Trésorerie-Actif  5 138 760  6 864 567
2 COMPTE DE RÉSULTATS
other result lines
3 TABLEAU DES FLUX DE TRESORERIE
  Flux de trésorerie (en Milliers FCFA)  Exercice 2025  Exercice 2024
  Flux de trésorerie des activités opérationnelles  (819 664)  1 076 338
"""


@pytest.fixture
def inputs():
    return ({"path": _PATH, "kind": "texte_extrait_par_un_tiers_pas_pdf_original", "repository": "test",
             "commit": "a" * 40, "text_sha256": "b" * 64}, json.loads(DATA.read_text(encoding="utf-8")))


def test_all_four_metrics_per_year_match(inputs):
    result = compare_balance(inputs[0], TEXT, inputs[1])
    assert len(result["checks"]) == 8
    assert all(check["status"] == "concordant" for check in result["checks"])
    assert next(c for c in result["checks"] if c["metric"] == "flux_operationnel" and c["year"] == 2025)["third_party_text_value"] == "-819664"
    assert result["qualification"] == "non_evaluee"


def test_discrepancy_targeted_to_one_cell(inputs):
    text = TEXT.replace("7 399 907", "7 399 908")
    checks = compare_balance(inputs[0], text, inputs[1])["checks"]
    assert sum(c["status"] == "divergent" for c in checks) == 1
    assert sum(c["status"] == "concordant" for c in checks) == 7


def test_missing_flow_does_not_block_balance(inputs):
    text = TEXT.replace("Flux de trésorerie des activités opérationnelles", "Autre poste")
    checks = compare_balance(inputs[0], text, inputs[1])["checks"]
    assert sum(c["status"] == "texte_non_exploitable" for c in checks) == 2
    assert sum(c["status"] == "concordant" for c in checks) == 6


def test_missing_value_does_not_invalidate_other_observations(inputs):
    del inputs[1]["issuers"][1]["series"][0]["periods"][0]["values"]["stocks_nets"]
    checks = compare_balance(inputs[0], TEXT, inputs[1])["checks"]
    assert sum(c["status"] == "absent_du_jeu" for c in checks) == 1
    assert sum(c["status"] == "concordant" for c in checks) == 7


def test_column_order_is_followed_and_duplicate_year_refused(inputs):
    swapped = TEXT.replace("31/12/2025  31/12/2024", "31/12/2024  31/12/2025")
    swapped = swapped.replace("7 399 907  5 406 384", "5 406 384  7 399 907")
    swapped = swapped.replace("8 429 035  6 885 216", "6 885 216  8 429 035")
    swapped = swapped.replace("5 138 760  6 864 567", "6 864 567  5 138 760")
    assert all(c["status"] == "concordant" for c in compare_balance(inputs[0], swapped, inputs[1])["checks"])
    ambiguous = TEXT.replace("31/12/2025  31/12/2024", "31/12/2025  31/12/2025")
    checks = compare_balance(inputs[0], ambiguous, inputs[1])["checks"]
    assert sum(c["status"] == "texte_non_exploitable" for c in checks) == 6
    assert sum(c["status"] == "concordant" for c in checks) == 2


def test_wrong_source_rejected(inputs):
    inputs[0]["path"] = "mauvaise-societe.txt"
    with pytest.raises(RegistryError):
        compare_balance(inputs[0], TEXT, inputs[1])
