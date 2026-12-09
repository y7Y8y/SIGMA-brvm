import hashlib
import json
import subprocess
import sys

import pytest

from sigma_documents.sicable_ifrs_history import _METRICS, extract_history, render_history
from sigma_documents.sicable_text_probe import _PATH
from sigma_documents.store import RegistryError
from sigma_documents.third_party_text import archive_text

MANIFEST = {"path": _PATH, "kind": "texte_extrait_par_un_tiers_pas_pdf_original", "repository": "tiers",
            "commit": "a" * 40, "text_sha256": "b" * 64}


def synthetic_text():
    # Deliberately descending years and differing revenue so tests detect year swaps.
    years = list(range(2025, 2018, -1))
    lines = ["1 BILAN", "Bilan Actif (en Milliers FCFA)  " + "  ".join(f"31/12/{y}" for y in years)]
    for label, value in [("Stocks nets", "100"), ("Créances et emplois assimilés nets", "200"),
                         ("Trésorerie-Actif", "112"), ("TOTAL ACTIF", "1000")]:
        lines.append(label + "  " + "  ".join([value] * 7))
    lines.extend(["Bilan Passif (en Milliers FCFA)  " + "  ".join(f"31/12/{y}" for y in years),
                  "TOTAL PASSIF  " + "  ".join(["1000"] * 7),
                  "2 COMPTE DE RÉSULTATS", "Compte de Résultat (en Milliers FCFA)  " + "  ".join(f"Exercice {y}" for y in years),
                  "Chiffre d'Affaires total  " + "  ".join(str(y) for y in years),
                  "Résultat net de l'exercice : perte entre ( )  " + "  ".join(["20"] * 7),
                  "Résultat d'Exploitation  " + "  ".join(["30"] * 7),
                  "3 TABLEAU DES FLUX DE TRESORERIE",
                  "Flux de trésorerie (en Milliers FCFA)  " + "  ".join(f"Exercice {y}" for y in years)])
    for label, value in [("Trésorerie au 1er Janvier", "100"),
                         ("Flux de trésorerie des activités opérationnelles", "20"),
                         ("Flux de trésorerie des activités d'investissements", "(5)"),
                         ("Flux de trésorerie provenant des activités de financement", "(3)"),
                         ("Variation de la trésorerie nette de la période", "12"),
                         ("Trésorerie Nette au 31 décembre", "112")]:
        lines.append(label + "  " + "  ".join([value] * 7))
    return "\n".join(lines)


def test_seven_years_14_metrics_and_accounting_checks():
    result = extract_history(MANIFEST, synthetic_text())
    assert not result["row_errors"]
    assert [r["year"] for r in result["history"]] == list(range(2019, 2026))
    assert all(len(r["values"]) == len(_METRICS) == 14 for r in result["history"])
    assert [r["values"]["chiffre_affaires"] for r in result["history"]] == [str(x) for x in range(2019, 2026)]
    assert all(c["status"] == "coherent_arithmetiquement" for row in result["history"] for c in row["checks"].values())
    assert result["qualification"] == "non_evaluee" and result["metric_types"]["stocks_nets"] == "solde"


def test_missing_line_does_not_hide_unaffected_values():
    text = synthetic_text().replace("Stocks nets  ", "ligne inconnue  ")
    result = extract_history(MANIFEST, text)
    assert "stocks_nets" in result["row_errors"]
    assert all("stocks_nets" not in r["values"] and "chiffre_affaires" in r["values"] for r in result["history"])
    assert "stocks_nets : non extrait" in render_history(result)


def test_duplicate_or_missing_year_marks_only_affected_table():
    text = synthetic_text().replace("Compte de Résultat (en Milliers FCFA)  Exercice 2025", "Compte de Résultat (en Milliers FCFA)  Exercice 2024")
    result = extract_history(MANIFEST, text)
    assert {"chiffre_affaires", "resultat_net", "resultat_exploitation"} <= set(result["row_errors"])
    assert "actif_total" not in result["row_errors"]
    assert result["history"][0]["checks"]["actif_egal_passif"]["status"] == "coherent_arithmetiquement"


def test_sign_preserved_checks_flag_arithmetic_issues():
    text = synthetic_text().replace("Variation de la trésorerie nette de la période  " + "  ".join(["12"] * 7),
                                     "Variation de la trésorerie nette de la période  " + "  ".join(["15"] * 7))
    result = extract_history(MANIFEST, text)
    checks = result["history"][0]["checks"]
    assert checks["variation_egale_flux"] == {"status": "ecart", "difference": "3"}
    assert checks["cloture_egale_ouverture_plus_variation"]["difference"] == "-3"
    assert result["history"][0]["values"]["flux_investissement"] == "-5"


def test_repeated_row_is_ambiguous_not_silently_chosen():
    text = synthetic_text()
    row = next(line for line in text.splitlines() if line.startswith("Stocks nets  "))
    result = extract_history(MANIFEST, text.replace(row, row + "\n" + row))
    assert "stocks_nets" in result["row_errors"]
    assert "creances_et_emplois" not in result["row_errors"]


def test_report_avoids_suggesting_complete_coverage_if_missing():
    result = extract_history(MANIFEST, synthetic_text().replace("Flux de trésorerie des activités opérationnelles  ", "absent  "))
    output = render_history(result)
    assert "non extrait" in output and "comparaison" in output.lower()
    assert "pas de confirmation indépendante" in output and "Ne pas utiliser pour investir" in output


def test_specific_source_refused():
    with pytest.raises(RegistryError):
        extract_history({**MANIFEST, "path": "autre.txt"}, synthetic_text())


def test_cli_outputs_json_and_partial_exit_code(tmp_path):
    text = synthetic_text().replace("Stocks nets  ", "absent  ").encode()
    git = hashlib.sha1(b"blob " + str(len(text)).encode() + b"\0" + text).hexdigest()
    record = archive_text(tmp_path, _PATH, "a" * 40, text, git)
    output = subprocess.run([sys.executable, "-m", "sigma_documents.sicable_ifrs_history", "--storage", str(tmp_path),
                             "--manifest", record["manifest_id"]], capture_output=True, text=True)
    assert output.returncode == 2
    assert "stocks_nets" in json.loads(output.stdout)["row_errors"]


def test_oversized_value_is_reported_without_breaking_other_rows():
    text = synthetic_text().replace("Stocks nets  100", "Stocks nets  " + "9" * 5000, 1)
    result = extract_history(MANIFEST, text)
    assert "stocks_nets" in result["row_errors"]
    assert "chiffre_affaires" not in result["row_errors"]


def test_result_and_cashflow_contrast_is_only_descriptive():
    text = synthetic_text().replace("Flux de trésorerie des activités opérationnelles  " + "  ".join(["20"] * 7),
                                     "Flux de trésorerie des activités opérationnelles  " + "  ".join(["(20)"] * 7))
    output = render_history(extract_history(MANIFEST, text))
    assert "2019, 2020, 2021, 2022, 2023, 2024, 2025" in output
    assert "ne prouve pas, à lui seul, une difficulté financière" in output
