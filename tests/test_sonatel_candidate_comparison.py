from sigma_documents.sonatel_candidate_comparison import compare
from sigma_documents.sonatel_manual_cells import _SOURCE


def candidate():
    return {'method': 'sonatel_selection_manuelle_texte_tiers_v1', 'qualification': 'non_evaluee', 'source_pdf_url_declaree': _SOURCE,
            'values': {'chiffre_affaires': {'statut': 'candidat_non_verifie', 'values': {'2025': '1234567'}}}}


def row():
    return {'ticker': 'SNTS.sn', 'exercice': '2025', 'periode': 'A', 'url': _SOURCE,
            'indicateur': 'chiffre_affaires', 'libelle': "Chiffre d'affaires", 'valeur': '1234000.0',
            'controle': 'concordant', 'unite_source': 'milliards (deduite)'}


def test_concordant_source_still_reports_exact_difference():
    out = compare(candidate(), [row()])
    first = out['rows'][0]
    assert first['status'] == 'different' and first['source_minus_selected_millions'] == '-567.0'
    assert first['source_control_declared'] == 'concordant'
    assert out['qualification'] == 'non_evaluee'


def test_no_silent_choice_between_duplicate_rows():
    assert compare(candidate(), [row(), row()])['rows'][0]['status'] == 'indisponible'


def test_different_entity_period_or_pdf_not_matched():
    for field, val in [('ticker', 'FAKE.sn'), ('exercice', '2024'), ('periode', 'T3'), ('url', 'https://x'), ('libelle', 'Other')]:
        r = row(); r[field] = val
        assert compare(candidate(), [r])['rows'][0]['status'] == 'indisponible'


def test_invalid_or_missing_values_leave_other_rows_unavailable():
    for val in ['', 'NaN', 'Infinity']:
        r = row(); r['valeur'] = val
        assert compare(candidate(), [r])['rows'][0]['status'] == 'indisponible'
