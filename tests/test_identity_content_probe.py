import json

import pytest

from sigma_documents.identity_content_probe import inspect_content, inspect_registered_page, main
from sigma_documents.store import DocumentStore, Metadata, RegistryError


def test_conflict_is_warning_even_in_comparative_text():
    words = [{'text': x} for x in ['Comparatif', 'BIIC', 'et', 'EBID']]
    result = inspect_content('BICB.bj', words)
    assert result['status'] == 'conflit_potentiel_a_revoir'
    assert result['conflicting_tokens'] == ['ebid']
    assert not inspect_content('OTHER.ci', words)['conflicting_tokens']


def test_no_evidence_never_validates_and_empty_requires_review():
    assert inspect_content('BICB.bj', [{'text': 'BIDCO'}, {'text': 'BIIC'}])['status'] == 'identite_non_evaluee'
    assert inspect_content('BICB.bj', [])['status'] == 'texte_absent_a_examiner'
    assert inspect_content('BICB.bj', [{'text': '  '}])['status'] == 'texte_absent_a_examiner'


def test_bad_and_oversized_words_fail():
    for words in (['EBID'], [{'text': None}], [{'text': 'a' * 2_000_001}]):
        with pytest.raises(RegistryError): inspect_content('BICB.bj', words)
    with pytest.raises(RegistryError): inspect_content('', [])


def test_registered_page_and_cli(tmp_path, capsys):
    pymupdf = pytest.importorskip('pymupdf')
    pdf_path = tmp_path / 'copy.pdf'
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((40, 40), 'ECOWAS BANK FOR INVESTMENT AND DEVELOPMENT (EBID)')
        pdf.save(pdf_path)
    store = DocumentStore(tmp_path / 'registry')
    saved = store.save(pdf_path, Metadata('test', 'document', 'Titre BIIC sans indice', '2026-12-07'))
    result = inspect_registered_page(store, 'BICB.bj', 'test', 'document', 1)
    assert result['status'] == 'conflit_potentiel_a_revoir'
    assert result['original_sha256'] == saved['sha256']
    assert result['qualification'] == 'non_evaluee' and result['persisted'] is False
    assert main(['--storage', str(tmp_path / 'registry'), '--ticker', 'BICB.bj', '--source', 'test',
                 '--document-id', 'document', '--page', '1']) == 0
    assert json.loads(capsys.readouterr().out)['conflicting_tokens'] == ['ebid']
    assert main(['--storage', str(tmp_path / 'registry'), '--ticker', 'BICB.bj', '--source', 'test',
                 '--document-id', 'document', '--page', '3']) == 1
    assert 'Erreur' in capsys.readouterr().err


def test_page_without_text_and_altered_copy_are_not_approved(tmp_path):
    pymupdf = pytest.importorskip('pymupdf')
    pdf_path = tmp_path / 'blank.pdf'
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf.save(pdf_path)
    store = DocumentStore(tmp_path / 'registry')
    saved = store.save(pdf_path, Metadata('test', 'blank', 'Copie à revoir', '2026-12-07'))
    assert inspect_registered_page(store, 'BICB.bj', 'test', 'blank', 1)['status'] == 'texte_absent_a_examiner'
    (store.objects / saved['sha256']).write_bytes(b'alteration')
    with pytest.raises(RegistryError, match='empreinte'):
        inspect_registered_page(store, 'BICB.bj', 'test', 'blank', 1)
