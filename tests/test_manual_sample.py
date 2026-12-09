import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from sigma_documents.manual_sample import SampleError, _growth, _pct, build_report, validate_dataset

DATA = Path(__file__).resolve().parents[1] / "docs/recherche/donnees/echantillon-biic-sicable.json"


@pytest.fixture
def data():
    return json.loads(DATA.read_text(encoding="utf-8"))


def test_real_sample_sicable_report_reproducible(data):
    output = build_report(data, "sicable-ci")
    assert "SICABLE Côte d'Ivoire" in output
    assert "11,18 %" in output and "6,77 %" in output and "7,19 %" in output
    assert "5,63 %" in output and "−89,33 %" in output
    assert "milliers FCFA" in output and "millions FCFA" in output
    assert "non approuvé" in output and "référentiel exact à confirmer" in output
    assert "aucun PDF n'a été importé" in output
    assert "**non calculable**" not in output
    assert "Chiffre d'affaires progresse (5,63 %) ; Résultat net recule (−89,33 %)" in output


def test_real_sample_bank_report_reproducible(data):
    output = build_report(data, "biic-benin")
    assert "16,49 %" in output and "24,71 %" in output
    assert "31,92 %" in output and "31,12 %" in output
    assert "31,8 %" in output and "ne sont pas certifiées" in output
    assert "2024-01-01 au 2024-12-31" in output


def test_missing_indicator_suspends_only_its_calculation(data):
    del data["issuers"][1]["series"][0]["periods"][1]["values"]["resultat_net"]
    output = build_report(data, "sicable-ci")
    assert "non disponible" in output and "non calculable" in output
    assert "11,18 %" in output and "−89,33 %" in output


def test_negative_and_zero_base_no_misleading_growth(data):
    p = data["issuers"][1]["series"][0]["periods"]
    p[0]["values"]["resultat_net"] = "-100"
    p[0]["values"]["chiffre_affaires"] = "0"
    result = build_report(data, "sicable-ci")
    assert result.count("non calculable") >= 3
    assert "−89,33 %" in result


def test_exact_precision_and_half_even():
    assert _pct(Decimal("1"), Decimal("20000")) == "0.00"
    assert _pct(Decimal("3"), Decimal("20000")) == "0.02"
    assert _growth(Decimal("10000000000000000000000000000000000000000000000001"),
                   Decimal("10000000000000000000000000000000000000000000000000")) == "0.00"
    assert _growth(Decimal(1), Decimal(0)) is None


@pytest.mark.parametrize("mutate", [
    lambda d: d["issuers"][0]["series"][0]["periods"][1].update(end="2025-09-30"),
    lambda d: d["issuers"][0]["series"][0]["periods"][1].update(start="2025-12-31", end="2025-01-01"),
    lambda d: d["issuers"][0]["series"][0]["periods"][1]["values"].update(pnb="NaN"),
    lambda d: d["issuers"][0]["series"][0]["periods"][1]["values"].update(pnb=52805),
    lambda d: d["issuers"][0]["series"][0]["periods"][1]["values"].update(chiffre_affaires="5"),
    lambda d: d["issuers"][0]["series"][0].update(source_url="http://example.com/file"),
    lambda d: d["issuers"][0].update(sector=[]),
    lambda d: d["issuers"][0].update(id=d["issuers"][1]["id"]),
    lambda d: d.update(schema_version=True),
])
def test_inconsistent_inputs_rejected(data, mutate):
    mutate(data)
    with pytest.raises(SampleError):
        validate_dataset(data)


def test_report_sector_sign_guard(data):
    data["issuers"][0]["series"][0]["periods"][1]["values"]["frais_generaux"] = "16434"
    report = build_report(data, "biic-benin")
    assert "2025-01-01 au 2025-12-31 : **non calculable**" in report
    assert "16,49 %" in report


def test_cli_errors_do_not_emit_a_partial_report(tmp_path):
    source = tmp_path / "invalid.json"
    source.write_text('{"schema_version":1}', encoding="utf-8")
    output = subprocess.run([sys.executable, "-m", "sigma_documents.manual_sample", "--data", str(source),
                             "--issuer", "biic-benin"], capture_output=True, text=True)
    assert output.returncode == 1 and not output.stdout and "Erreur" in output.stderr


def test_untrusted_notes_are_text_not_executable_markup(data):
    data["issuers"][1]["series"][0]["notes"] = ['<script>alert(1)</script> [clique](https://evil.example)']
    output = build_report(data, "sicable-ci")
    assert "<script>" not in output
    assert "&lt;script&gt;" in output
    assert r"\[clique\]" in output


def test_committed_reports_match_data_and_code(data):
    base = DATA.parent.parent
    for issuer, filename in [("biic-benin", "fiche-exploratoire-biic.md"),
                             ("sicable-ci", "fiche-exploratoire-sicable.md")]:
        assert (base / filename).read_text(encoding="utf-8") == build_report(data, issuer)


def test_balance_and_flows_are_labelled_differently(data):
    result = build_report(data, "sicable-ci")
    assert "Flux et résultats sur la période" in result and "Soldes du bilan à la clôture" in result
    assert "5\u00a0406\u00a0384" in result and "7\u00a0399\u00a0907" in result
    assert "passage en négatif" in result and "−819\u00a0664" in result
    assert "36,87 %" in result and "22,42 %" in result


def test_bank_loans_deposits_ratio_and_missing_input(data):
    result = build_report(data, "biic-benin")
    assert "91,92 %" in result and "97,50 %" in result
    assert "n'est pas un ratio prudentiel de liquidité" in result
    del data["issuers"][0]["series"][0]["periods"][1]["values"]["depots_clientele"]
    result = build_report(data, "biic-benin")
    assert "Au 2025-12-31 : **non calculable**" in result
    assert "16,49 %" in result


def test_bank_loans_deposits_bad_values_do_not_generate_ratio(data):
    series = data["issuers"][0]["series"][0]
    series["periods"][0]["values"]["credits_clientele"] = "-1"
    series["periods"][1]["values"]["depots_clientele"] = "0"
    result = build_report(data, "biic-benin")
    assert "Au 2024-12-31 : **non calculable**" in result
    assert "Au 2025-12-31 : **non calculable**" in result


def test_expanded_bank_cells_are_candidates_and_separate_flow_from_balances(data):
    report = build_report(data, 'biic-benin')
    flow, rest = report.split('### Flux et résultats sur la période', 1)[1].split('### Soldes du bilan à la clôture', 1)
    balance = rest.split('**Lecture descriptive', 1)[0]
    assert 'Coût du risque (signe comptable)' in flow
    assert '−198' in flow and '5\u00a0075' in flow
    assert 'Provisions au passif' in balance and '2\u00a0360' in balance
    assert 'Total des capitaux propres' in balance and '135\u00a0118' in balance
    assert 'Trésorerie et équivalents' in balance
    assert 'Toutes les valeurs restent candidates, non vérifiées' in report
    assert 'ne sont pas nécessairement les pertes de crédit attendues' in report
    assert 'Écart apparent pour 2025' in report
    assert '11,03 %' in report and 'statut prudentiel restent à vérifier' in report


def test_expanded_sicable_financing_exception_does_not_block_other_cells(data):
    report = build_report(data, 'sicable-ci')
    flow, rest = report.split('### Flux et résultats sur la période', 1)[1].split('### Soldes du bilan à la clôture', 1)
    balance = rest.split('**Lecture descriptive', 1)[0]
    assert 'Décaissements liés aux acquisitions corporelles' in flow and '−156\u00a0847' in flow
    assert 'Flux de trésorerie des activités d\'investissement' in flow and '−163\u00a0044' in flow
    assert 'Dettes financières et ressources assimilées' in balance and '417\u00a0601' in balance
    assert 'Le flux de financement est volontairement omis' in report
    del data['issuers'][1]['series'][0]['periods'][1]['values']['dette_financiere_assimilee']
    report = build_report(data, 'sicable-ci')
    assert 'non disponible' in report and '−156\u00a0847' in report


def test_transversal_reports_are_reproducible_and_keep_cie_scopes_apart():
    path = DATA.parent / 'pilote-transversal-servair-cie-total.json'
    data = json.loads(path.read_text(encoding='utf8'))
    for issuer in ('servair-abidjan', 'cie-ci', 'totalenergies-ci'):
        report = build_report(data, issuer)
        assert (DATA.parent.parent / f'fiche-exploratoire-{issuer}.md').read_text(encoding='utf8') == report
        assert 'candidates, non vérifiées' in report
    cie = build_report(data, 'cie-ci')
    first, second = cie.split('## États consolidés IFRS 2025')
    assert '302\u00a0320' in first and '2\u00a0018\u00a0446' in first
    assert '306\u00a0786' in second and '579\u00a0552' in second
    assert 'Résultat net | 10\u00a0555 | non disponible | non calculable' in second
    assert '13 121' in second and '13 109' in second
    assert '157\u00a0261' not in cie and '1\u00a0469\u00a0825' not in cie


def test_partial_row_does_not_block_other_data_in_transversal_dataset():
    data = json.loads((DATA.parent / 'pilote-transversal-servair-cie-total.json').read_text(encoding='utf8'))
    del data['issuers'][0]['series'][0]['periods'][1]['values']['creances_clients']
    text = build_report(data, 'servair-abidjan')
    assert 'Créances clients | 3\u00a0034 | non disponible' in text
    assert '13\u00a0298' in text and '1\u00a0431' in text
