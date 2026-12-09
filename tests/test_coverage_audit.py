import csv
import hashlib
import json
import subprocess
import sys

import pytest

from sigma_documents.coverage_audit import _finite, analyze_files, assess
from sigma_documents.store import RegistryError


def row(ticker, year="2025", period="A", url="https://example.org/a.pdf", **other):
    return {"ticker": ticker, "exercice": year, "periode": period, "url": url, **other}


def inputs():
    cat = [row("BANK.bj"), row("INDU.ci"), row("MISS.ci"), row("INDU.ci", year="2024")]
    docs = [row("BANK.bj", nature="texte"), row("INDU.ci", nature="scan")]
    vals = [row("BANK.bj", indicateur="produit_net_bancaire", valeur="100", controle="non_controle"),
            row("BANK.bj", indicateur="resultat_net", valeur="20", controle="concordant"),
            # Same issuer, different document: must not count as same-source pair.
            row("INDU.ci", indicateur="chiffre_affaires", valeur="10", controle="non_controle"),
            row("INDU.ci", url="https://example.org/b.pdf", indicateur="resultat_net", valeur="3", controle="ecart"),
            row("MISS.ci", indicateur="resultat_net", valeur="", controle="unite_inconnue")]
    return cat, docs, vals


def test_counts_measure_candidates_not_certified_data():
    cat, docs, vals = inputs()
    result = assess(cat, docs, vals, 2025)
    counts = result["counts"]
    assert counts["catalogue_distinct_tickers"] == 3
    assert counts["annual_tickers_catalogue"] == 3 and counts["annual_tickers_documents"] == 2
    assert counts["annual_candidate_rows"] == 5 and counts["annual_candidate_finite_with_url"] == 4
    assert counts["annual_tickers_finite_with_url"] == 2 and counts["annual_tickers_same_document_pair"] == 1
    assert counts["annual_source_controls"]["concordant"] == 1
    assert result["financial_validation"] == "non_evaluee"
    assert next(i for i in result["issuers"] if i["ticker"] == "BANK.bj")["same_document_candidate_pair"]
    assert not next(i for i in result["issuers"] if i["ticker"] == "INDU.ci")["same_document_candidate_pair"]


def test_different_year_bad_tickers_and_blank_urls_do_not_count():
    cat, docs, vals = inputs()
    vals[1]["exercice"] = "2024"
    vals.append(row("OUT.ci", indicateur="resultat_net", valeur="1", controle=""))
    vals.append(row("MISS.ci", url="", indicateur="resultat_net", valeur="5", controle=""))
    vals.append(row("MISS.ci", url="http://example.org", indicateur="resultat_net", valeur="5", controle=""))
    result = assess(cat, docs, vals, 2025)
    assert result["counts"]["annual_tickers_same_document_pair"] == 0
    assert result["counts"]["annual_tickers_finite_with_url"] == 2
    assert len(result["issuers"]) == 3


def test_conflicting_and_identical_duplicates_are_not_silently_resolved():
    cat, docs, vals = inputs()
    vals.append(dict(vals[0]))
    duplicate = assess(cat, docs, vals, 2025)["counts"]
    assert duplicate["annual_documents_with_conflicting_values"] == 0
    assert duplicate["annual_repeated_document_indicator_groups"] == 1
    vals.append({**vals[0], "valeur": "200"})
    out = assess(cat, docs, vals, 2025)
    assert out["counts"]["annual_documents_with_conflicting_values"] == 1
    assert next(i for i in out["issuers"] if i["ticker"] == "BANK.bj")["conflicting_values_in_document"]
    assert out["counts"]["annual_tickers_same_document_pair"] == 1  # remains a candidate, not a validated pair


@pytest.mark.parametrize("value", ["", "NaN", "sNaN", "Infinity", "-Infinity", "absent", "9" * 51])
def test_invalid_numeric_values_not_counted(value):
    assert not _finite(value)


def test_issuer_list_never_claims_current_exchange_roster():
    result = assess(*inputs(), 2025)
    assert "pas une liste officielle" in result["roster_basis"]
    assert any("pas nécessairement la liste actuelle" in x for x in result["limitations"])


def test_csv_files_hashes_and_cli(tmp_path):
    cat, docs, vals = inputs()
    for name, rows in [("catalogue", cat), ("documents", docs), ("chiffres", vals)]:
        with (tmp_path / (name + ".csv")).open("w", encoding="utf8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
    result = analyze_files(tmp_path, 2025)
    assert result["input_sha256"]["chiffres"] == hashlib.sha256((tmp_path / "chiffres.csv").read_bytes()).hexdigest()
    proc = subprocess.run([sys.executable, "-m", "sigma_documents.coverage_audit", "--directory", str(tmp_path), "--year", "2025"], capture_output=True, text=True)
    assert proc.returncode == 0 and json.loads(proc.stdout)["counts"]["annual_tickers_same_document_pair"] == 1


def test_invalid_headers_and_invalid_year_fail(tmp_path):
    with pytest.raises(RegistryError):
        assess(*inputs(), True)
    for name in ("catalogue", "documents", "chiffres"):
        (tmp_path / (name + ".csv")).write_text("ticker,ticker\nA,B\n")
    with pytest.raises(RegistryError, match="Colonnes"):
        analyze_files(tmp_path, 2025)
