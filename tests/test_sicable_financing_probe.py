import pytest
from sigma_documents.sicable_financing_probe import inspect_financing
from sigma_documents.sicable_text_probe import _PATH
from sigma_documents.store import RegistryError

MANIFEST = {"path": _PATH, "kind": "texte_extrait_par_un_tiers_pas_pdf_original", "repository": "tiers", "commit": "a" * 40, "text_sha256": "b" * 64}


def sample():
    return "\n".join(["3 TABLEAU DES FLUX DE TRESORERIE",
        "Flux de trésorerie (en Milliers FCFA)  " + "  ".join(f"Exercice {y}" for y in range(2025, 2018, -1)),
        "+ Autres dettes financières  " + "  ".join(["0"] * 7),
        "- Remboursement des emprunts & autres dettes Financières  " + "  ".join(["(15)"] * 7),
        "Flux de trésorerie du financement par les capitaux étrangers  " + "  ".join(["15"] * 7),
        "Flux de trésorerie du financement par les capitaux propres  " + "  ".join(["(40)"] * 7),
        "Flux de trésorerie provenant des activités de financement  " + "  ".join(["(25)"] * 7)])


def test_detects_sign_discrepancy_even_when_total_balances():
    result = inspect_financing(MANIFEST, sample())
    assert not result['row_errors']
    assert len(result['history']) == 7
    assert result['history'][0]['values']['remboursements'] == '-15'
    assert result['history'][0]['foreign_subtotal_minus_components'] == '30'
    assert result['history'][0]['financing_total_minus_subtotals'] == '0'
    assert result['qualification'] == 'non_evaluee'


def test_missing_row_preserves_other_checks():
    result = inspect_financing(MANIFEST, sample().replace('- Remboursement des emprunts', 'absent'))
    assert 'remboursements' in result['row_errors']
    assert result['history'][0]['foreign_subtotal_minus_components'] is None
    assert result['history'][0]['financing_total_minus_subtotals'] == '0'


def test_duplicate_header_refused_only_as_incomplete_not_misidentified():
    result = inspect_financing(MANIFEST, sample().replace('Exercice 2025', 'Exercice 2024', 1))
    assert len(result['row_errors']) == 5
    assert result['history'][0]['values'] == {}


def test_wrong_source_refused():
    with pytest.raises(RegistryError):
        inspect_financing({**MANIFEST, 'path': 'wrong'}, sample())
