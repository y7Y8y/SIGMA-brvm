import csv
import json
import subprocess
import sys

import pytest

from sigma_documents.identity_probe import audit_catalogue, inspect_row
from sigma_documents.store import RegistryError


def test_real_failure_signature_mixed_title_and_filename():
    result = inspect_row("BICB.bj", "BANQUE INTERNATIONALE POUR L'INDUSTRIE ET LE COMMERCE DU BENIN",
                         "https://www.brvm.org/sites/default/files/20250627_-_etats_financiers_-_exercice_2024_-_bidc.pdf")
    assert result["status"] == "conflit_potentiel_a_revoir"
    assert result["evidence"] == [{"field": "nom_fichier_url", "tokens": ["bidc"]}]


def test_titles_decoding_tokens_and_scoping():
    assert inspect_row("BICB.bj", "Etats EBID 2024", "https://example.org/document.pdf")["evidence"] == [{"field": "titre", "tokens": ["ebid"]}]
    assert inspect_row("BICB.bj", "banque", "https://example.org/%42%49%44%43.pdf")["evidence"]
    assert not inspect_row("BICB.bj", "banque", "https://example.org/bidco.pdf")["evidence"]
    assert not inspect_row("BICB.bj", "banque", "https://example.org/file.pdf?name=bidc")["evidence"]
    assert not inspect_row("OTHER.ci", "BIDC", "https://example.org/bidc.pdf")["evidence"]


def test_unflagged_never_claims_verified():
    assert inspect_row("BICB.bj", "BIIC", "https://example.org/biic.pdf")["status"] == "identite_non_evaluee"


def test_catalogue_cli_tracks_hash_and_row(tmp_path):
    path = tmp_path / 'catalogue.csv'
    with path.open('w', encoding='utf8', newline='') as f:
        w = csv.DictWriter(f, ['ticker', 'titre', 'url'])
        w.writeheader()
        w.writerow({'ticker': 'BICB.bj', 'titre': 'BIIC', 'url': 'https://example.org/bidc.pdf'})
        w.writerow({'ticker': 'BICB.bj', 'titre': 'BIIC', 'url': 'https://example.org/biic.pdf'})
    result = audit_catalogue(path)
    assert result['rows_examined'] == 2 and result['flagged_count'] == 1
    assert result['flagged'][0]['csv_row'] == 2 and len(result['input_sha256']) == 64
    process = subprocess.run([sys.executable, '-m', 'sigma_documents.identity_probe', '--catalogue', str(path)], text=True, capture_output=True)
    assert process.returncode == 0 and json.loads(process.stdout) == result


def test_invalid_csv_or_input_fails(tmp_path):
    path = tmp_path / 'bad.csv'
    path.write_text('ticker,ticker\na,b\n')
    with pytest.raises(RegistryError):
        audit_catalogue(path)
    with pytest.raises(RegistryError):
        inspect_row(None, '', '')
