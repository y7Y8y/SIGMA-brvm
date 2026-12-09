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
