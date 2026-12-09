import pytest
from sigma_documents.sonatel_manual_cells import _PATH, _number, inspect_cells
from sigma_documents.store import RegistryError

MANIFEST = {'path': _PATH, 'kind': 'texte_extrait_par_un_tiers_pas_pdf_original', 'repository': 'tiers', 'commit': 'a' * 40, 'text_sha256': 'b' * 64}
TEXT = '''=== page 20 ===
(en millions FCFA)  2025  2024
  Chiffre d'affaires  1 234  567  1 111  222
  Résultat net de l'ensemble consolidé  200  010  100  009
'''


def test_manual_fragments_remain_candidates_and_parse_all_digit_groups():
    out = inspect_cells(MANIFEST, TEXT, {'chiffre_affaires': {'2025': '1 234  567', '2024': '1 111  222'}})
    assert out['values']['chiffre_affaires']['values'] == {'2025': '1234567', '2024': '1111222'}
    assert out['values']['chiffre_affaires']['statut'] == 'candidat_non_verifie'
    assert 'resultat_net_consolide' in out['row_errors']  # failures do not hide other cells
    assert out['qualification'] == 'non_evaluee'


def test_swapped_columns_and_partial_number_rejected():
    out = inspect_cells(MANIFEST, TEXT, {'chiffre_affaires': {'2025': '1 111  222', '2024': '1 234  567'}})
    assert 'chiffre_affaires' in out['row_errors']
    out = inspect_cells(MANIFEST, TEXT, {'chiffre_affaires': {'2025': '1 234', '2024': '1 111  222'}})
    assert 'chiffre_affaires' in out['row_errors']


def test_wrong_header_duplicate_rows_and_missing_pages_fail_closed():
    selection = {'chiffre_affaires': {'2025': '1 234  567', '2024': '1 111  222'}}
    assert 'chiffre_affaires' in inspect_cells(MANIFEST, TEXT.replace('2025  2024', '2024  2025'), selection)['row_errors']
    assert 'chiffre_affaires' in inspect_cells(MANIFEST, TEXT + "  Chiffre d'affaires  1 234  567  1 111  222\n", selection)['row_errors']
    assert 'chiffre_affaires' in inspect_cells(MANIFEST, '', selection)['row_errors']


@pytest.mark.parametrize('raw', ['', 'NaN', '12 34', '(123', '12.3', '12)', '-5', '1' * 16])
def test_invalid_fragment_refused(raw):
    with pytest.raises(RegistryError):
        _number(raw)


def test_negative_numbers_and_source_specificity():
    assert _number('(289218)') == -289218 and _number('(1  234)') == -1234
    with pytest.raises(RegistryError):
        inspect_cells({**MANIFEST, 'path': 'other'}, TEXT, {})
    with pytest.raises(RegistryError):
        inspect_cells(MANIFEST, TEXT, {'unknown': {}})
