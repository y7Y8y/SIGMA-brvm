"""Measure candidate coverage of three third-party CSVs, not financial quality."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .store import RegistryError

_TICKER = re.compile(r"[A-Z]{3,6}\.[a-z]{2}\Z")
_MAX_BYTES = 5_000_000
_MAX_ROWS = 100_000
_COLUMNS = {
    "catalogue": {"ticker", "exercice", "periode", "url"},
    "documents": {"ticker", "exercice", "periode", "url", "nature"},
    "chiffres": {"ticker", "exercice", "periode", "indicateur", "valeur", "url", "controle"},
}


def _load(path: Path, kind: str) -> tuple[list[dict[str, str]], str]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > _MAX_BYTES:
        raise RegistryError(f"Fichier {kind} absent, non régulier ou trop volumineux.")
    raw = path.read_bytes()
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        headers = reader.fieldnames
        if not headers or len(headers) != len(set(headers)) or not _COLUMNS[kind].issubset(headers):
            raise RegistryError(f"Colonnes {kind} manquantes ou dupliquées.")
        rows = []
        for row in reader:
            if len(rows) >= _MAX_ROWS or None in row or any(value is None for value in row.values()):
                raise RegistryError(f"Fichier {kind} mal formé ou trop volumineux.")
            rows.append(row)
    except (UnicodeError, csv.Error) as exc:
        raise RegistryError(f"Fichier {kind} invalide.") from exc
    return rows, hashlib.sha256(raw).hexdigest()


def _finite(value: str) -> bool:
    if not isinstance(value, str) or not value or len(value) > 50:
        return False
    try:
        return Decimal(value).is_finite()
    except InvalidOperation:
        return False


def _url(value: str) -> bool:
    try:
        parts = urlsplit(value)
        return (parts.scheme == "https" and bool(parts.hostname) and not parts.username and
                not parts.password and parts.port in (None, 443) and not any(c.isspace() for c in value))
    except (TypeError, ValueError):
        return False


def assess(catalogue: list[dict[str, str]], documents: list[dict[str, str]],
           chiffres: list[dict[str, str]], year: int) -> dict[str, Any]:
    if type(year) is not int or not 1900 <= year <= 2100:
        raise RegistryError("L'année doit être un entier entre 1900 et 2100.")
    for name, rows in (("catalogue", catalogue), ("documents", documents), ("chiffres", chiffres)):
        if not isinstance(rows, list) or any(not isinstance(r, dict) or not _COLUMNS[name].issubset(r) for r in rows):
            raise RegistryError(f"Structure {name} invalide.")
    roster = {r["ticker"] for r in catalogue if isinstance(r["ticker"], str) and _TICKER.fullmatch(r["ticker"])}
    if not roster:
        raise RegistryError("Aucun ticker exploitable dans le catalogue tiers.")
    def annual(row: dict[str, str]) -> bool:
        return row["exercice"] == str(year) and row["periode"] == "A" and row["ticker"] in roster
    annual_catalogue = [r for r in catalogue if annual(r)]
    annual_documents = [r for r in documents if annual(r)]
    annual_candidates = [r for r in chiffres if annual(r)]
    usable = [r for r in annual_candidates if _finite(r["valeur"]) and _url(r["url"])]
    # Same source URL is a necessary minimum, not proof of consistent accounting
    # scope, issuer identity, columns, original unit or correct figures.
    groups: dict[tuple[str, str], dict[str, set[Decimal]]] = defaultdict(lambda: defaultdict(set))
    for row in usable:
        groups[(row["ticker"], row["url"])][row["indicateur"]].add(Decimal(row["valeur"]))
    pairs = {ticker for (ticker, _), metrics in groups.items() if "resultat_net" in metrics and
             ("chiffre_affaires" in metrics or "produit_net_bancaire" in metrics)}
    conflicting = {(ticker, url) for (ticker, url), metrics in groups.items()
                   if any(len(values) > 1 for values in metrics.values())}
    repeated = Counter((r["ticker"], r["url"], r["indicateur"]) for r in annual_candidates if r["url"])
    cross_document: dict[tuple[str, str], set[str]] = defaultdict(set)
    for r in usable:
        cross_document[(r["ticker"], r["indicateur"])].add(r["url"])
    indicator_tickers = {metric: len({r["ticker"] for r in usable if r["indicateur"] == metric})
                         for metric in ("chiffre_affaires", "produit_net_bancaire", "resultat_net")}
    cat_tickers = {r["ticker"] for r in annual_catalogue}
    doc_tickers = {r["ticker"] for r in annual_documents}
    candidate_tickers = {r["ticker"] for r in usable}
    by_issuer = [{"ticker": ticker, "annual_catalogue_entry": ticker in cat_tickers,
                  "annual_document_entry": ticker in doc_tickers,
                  "annual_numeric_candidate": ticker in candidate_tickers,
                  "same_document_candidate_pair": ticker in pairs,
                  "conflicting_values_in_document": any(t == ticker for t, _ in conflicting)}
                 for ticker in sorted(roster)]
    return {"schema_version": 1, "method": "couverture_technique_source_tierce_v1", "year": year,
            "roster_basis": "tickers présents dans le catalogue tiers, pas une liste officielle courante",
            "counts": {"catalogue_rows": len(catalogue), "catalogue_distinct_tickers": len(roster),
                       "document_rows": len(documents), "candidate_rows": len(chiffres),
                       "annual_tickers_catalogue": len(cat_tickers), "annual_tickers_documents": len(doc_tickers),
                       "annual_candidate_rows": len(annual_candidates), "annual_candidate_finite_with_url": len(usable),
                       "annual_tickers_finite_with_url": len(candidate_tickers),
                       "annual_tickers_same_document_pair": len(pairs),
                       "annual_documents_with_conflicting_values": len(conflicting),
                       "annual_repeated_document_indicator_groups": sum(n > 1 for n in repeated.values()),
                       "annual_issuer_indicator_multiple_documents": sum(len(urls) > 1 for urls in cross_document.values()),
                       "annual_indicator_tickers": indicator_tickers,
                       "annual_source_units": dict(sorted(Counter(r.get("unite_source", "") or "non_renseignee" for r in annual_candidates).items())),
                       "annual_source_controls": dict(sorted(Counter(r["controle"] or "non_renseigne" for r in annual_candidates).items())),
                       "annual_document_nature": dict(sorted(Counter(r["nature"] or "non_renseignee" for r in annual_documents).items()))},
            "issuers": by_issuer,
            "limitations": ["Le catalogue et les données sont produits par un tiers ; les rattachements, dates, normes, valeurs et statuts ne sont pas vérifiés.",
                            "Paire candidate = résultat net et chiffre d'affaires ou PNB de même URL, pas une preuve de comparabilité ou de qualité.",
                            "Les étiquettes de contrôle sont celles de la source, pas une validation par SIGMA.",
                            "Les données numériques absentes ou non converties ne sont pas comptées comme candidates finies.",
                            "La liste des tickers n'est pas nécessairement la liste actuelle des sociétés cotées."],
            "financial_validation": "non_evaluee"}


def analyze_files(directory: Path, year: int) -> dict[str, Any]:
    rows, digests = {}, {}
    for name in _COLUMNS:
        rows[name], digests[name] = _load(directory / (name + ".csv"), name)
    result = assess(rows["catalogue"], rows["documents"], rows["chiffres"], year)
    result["input_sha256"] = digests
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mesurer les pistes candidates d'un catalogue tiers, sans valider les données.")
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--year", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(analyze_files(args.directory, args.year), ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
