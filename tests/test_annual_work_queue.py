import csv
import json
import subprocess
import sys

import pytest

from sigma_documents.annual_work_queue import build_queue, queue_files
from sigma_documents.store import RegistryError


def cat(t, url, year='2025', period='A', typ='etats_financiers', title='Etats'):
    return {'ticker': t, 'url': url, 'exercice': year, 'periode': period, 'type': typ, 'titre': title}


def doc(t, url, nature, year='2025', period='A'):
    return {'ticker': t, 'url': url, 'exercice': year, 'periode': period, 'nature': nature}


def test_each_issuer_and_each_alternative_is_preserved():
    c = [cat('CABC.ci', 'https://x/a.pdf', title='IFRS'), cat('CABC.ci', 'https://x/b.pdf', title='SYSCOHADA'),
         cat('BOAB.bj', 'https://x/c.pdf'), cat('MISS.ci', 'https://x/d.pdf', year='2024')]
    d = [doc('CABC.ci', 'https://x/a.pdf', 'texte'), doc('BOAB.bj', 'https://x/c.pdf', 'scan')]
    q = build_queue(c, d, 2025)
    assert q['counts']['tickers_catalogue'] == 3
    assert q['counts']['tickers_sans_entree_annuelle'] == 1
    assert q['research_items'][0]['ticker'] == 'MISS.ci'
    assert len(q['document_items']) == 3
    assert {i['action_proposee'] for i in q['document_items']} == {'verifier_acces_et_traitement', 'preparer_ocr_et_revue_visuelle', 'preparer_extraction_et_revue_visuelle'}
    assert all(i['identite'] == 'non_verifiee' and i['droits'] == 'non_etablis' for i in q['document_items'])


def test_mismatches_and_bad_or_conflicting_metadata_get_review():
    c = [cat('BICB.bj', 'https://x/bidc.pdf'), cat('ABCD.ci', 'https://x/bidc.pdf'),
         cat('EFGH.ci', 'http://x/b.pdf'), cat('IJKL.ci', 'https://x/c.pdf'), cat('IJKL.ci', 'https://x/c.pdf', title='other')]
    d = [doc('IJKL.ci', 'https://x/c.pdf', 'texte'), doc('IJKL.ci', 'https://x/c.pdf', 'scan')]
    q = build_queue(c, d, 2025)
    items = {i['ticker']: i for i in q['document_items']}
    assert 'conflit_biic_bidc_potentiel' in items['BICB.bj']['alertes']
    assert 'meme_url_plusieurs_tickers' in items['BICB.bj']['alertes']
    assert 'url_absente_ou_invalide' in items['EFGH.ci']['alertes']
    assert {'entrees_catalogue_dupliquees', 'metadonnees_catalogue_divergentes', 'natures_declarees_divergentes'} <= set(items['IJKL.ci']['alertes'])
    assert all(i['action_proposee'] == 'revue_conflit' for i in items.values())


def test_no_cross_join_by_url_or_period():
    c = [cat('ABCD.ci', 'https://x/a.pdf')]
    d = [doc('OTHER.ci', 'https://x/a.pdf', 'texte'), doc('ABCD.ci', 'https://x/a.pdf', 'texte', year='2024')]
    item = build_queue(c, d, 2025)['document_items'][0]
    assert item['action_proposee'] == 'verifier_acces_et_traitement'
    assert item['lignes_documents_correspondantes'] == 0


def test_replacement_and_mixed_nature_are_not_discarded():
    c = [cat('ABCD.ci', 'https://x/a.pdf'), cat('ABCD.ci', 'https://x/b.pdf', title='Annule et remplace')]
    d = [doc('ABCD.ci', 'https://x/a.pdf', 'mixte'), doc('ABCD.ci', 'https://x/b.pdf', 'texte')]
    q = build_queue(c, d, 2025)
    assert len(q['document_items']) == 2
    assert q['document_items'][0]['action_proposee'] == 'revue_conflit'
    assert q['document_items'][1]['action_proposee'] == 'examiner_nature_document'


def test_invalid_and_cli(tmp_path):
    with pytest.raises(RegistryError):
        build_queue([], [], True)
    for name, rows in [('catalogue', [cat('ABCD.ci', 'https://x/a.pdf')]), ('documents', [doc('ABCD.ci', 'https://x/a.pdf', 'scan')])]:
        with (tmp_path / (name + '.csv')).open('w', encoding='utf8', newline='') as f:
            w = csv.DictWriter(f, rows[0].keys()); w.writeheader(); w.writerows(rows)
    out = queue_files(tmp_path, 2025)
    p = subprocess.run([sys.executable, '-m', 'sigma_documents.annual_work_queue', '--directory', str(tmp_path), '--year', '2025'], text=True, capture_output=True)
    assert p.returncode == 0 and json.loads(p.stdout) == out
    assert len(out['input_sha256']['catalogue']) == 64


def test_prior_year_entry_with_filename_conflict_not_silently_reassigned():
    c = [cat('SICC.ci', 'https://x/20260612_exercice_2025_sicor.pdf', year='2024')]
    q = build_queue(c, [], 2025)
    assert q['research_items'][0]['ticker'] == 'SICC.ci'
    assert not q['document_items']
    assert q['period_alerts'][0]['exercice_declare'] == '2024'
    assert q['period_alerts'][0]['annees_nom_fichier'] == ['2025']
    assert q['period_alerts'][0]['action_proposee'] == 'verifier_periode_sur_original'


def test_publication_date_alone_never_inferred_as_exercise():
    c = [cat('SICC.ci', 'https://x/20260612-rapport.pdf', year='2024')]
    assert build_queue(c, [], 2025)['period_alerts'] == []


def test_requested_year_with_filename_mismatch_is_prioritized_for_review():
    c = [cat('SICC.ci', 'https://x/exercice_2024_sicor.pdf', year='2025')]
    d = [doc('SICC.ci', c[0]['url'], 'texte')]
    item = build_queue(c, d, 2025)['document_items'][0]
    assert 'periode_nom_fichier_contradictoire' in item['alertes']
    assert item['action_proposee'] == 'revue_conflit'


def test_mixed_accounting_label_is_warning_not_selection():
    url = 'https://x/etats_financiers_syscohada_et_ifrs_2025.pdf'
    item = build_queue([cat('CIEC.ci', url)], [doc('CIEC.ci', url, 'texte')], 2025)['document_items'][0]
    assert 'referentiels_multiples_potentiels' in item['alertes']
    assert item['action_proposee'] == 'revue_conflit'
    assert item['url'] == url and item['identite'] == 'non_verifiee'
    one = build_queue([cat('CIEC.ci', 'https://x/ifrs.pdf')], [], 2025)['document_items'][0]
    assert 'referentiels_multiples_potentiels' not in one['alertes']


def test_combined_title_case_insensitive_and_boundaries():
    q = build_queue([cat('CIEC.ci', 'https://x/a.pdf', title='Comptes IFReS et SYSCOHADA')], [], 2025)
    assert 'referentiels_multiples_potentiels' not in q['document_items'][0]['alertes']
    q = build_queue([cat('CIEC.ci', 'https://x/a.pdf', title='Comptes IfRs et Syscohada')], [], 2025)
    assert 'referentiels_multiples_potentiels' in q['document_items'][0]['alertes']
