"""Build a local, warning-first annual document review queue from third-party CSVs.

This is planning only: it downloads nothing, never validates or modifies a link,
and does not select a winner among potentially different documents or standards.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from urllib.parse import unquote, urlsplit
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .coverage_audit import _TICKER, _load, _url
from .identity_probe import inspect_row
from .store import RegistryError


def build_queue(catalogue: list[dict[str, str]], documents: list[dict[str, str]], year: int) -> dict[str, Any]:
    if type(year) is not int or not 1900 <= year <= 2100:
        raise RegistryError("L'année doit être un entier entre 1900 et 2100.")
    required_catalogue = {"ticker", "exercice", "periode", "url", "type", "titre"}
    required_documents = {"ticker", "exercice", "periode", "url", "nature"}
    for rows, required in ((catalogue, required_catalogue), (documents, required_documents)):
        if not isinstance(rows, list) or any(not isinstance(r, dict) or not required.issubset(r) or
                                             any(not isinstance(r[k], str) for k in required) for r in rows):
            raise RegistryError("Métadonnées de la file invalides ou incomplètes.")
    roster = sorted({r["ticker"] for r in catalogue if _TICKER.fullmatch(r["ticker"])})
    if not roster:
        raise RegistryError("Aucun ticker exploitable dans le catalogue tiers.")
    def annual(r: dict[str, str]) -> bool:
        return r["exercice"] == str(year) and r["periode"] == "A"
    cat_groups: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    doc_groups: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    url_tickers: dict[str, set[str]] = defaultdict(set)
    for row in catalogue:
        if annual(row) and row["ticker"] in roster:
            cat_groups[(row["ticker"], row["url"])].append(row)
            if row["url"]:
                url_tickers[row["url"]].add(row["ticker"])
    for row in documents:
        if annual(row) and row["ticker"] in roster:
            doc_groups[(row["ticker"], row["url"])].append(row)
    # The filename is a clue only. Review mismatches across all annual years,
    # including those excluded from the requested year, to avoid losing them.
    period_alerts = []
    for row in catalogue:
        if row["periode"] != "A" or row["ticker"] not in roster or not re.fullmatch(r"(?:19|20)\d{2}", row["exercice"]):
            continue
        try:
            filename = unquote(urlsplit(row["url"]).path.rsplit("/", 1)[-1])
        except ValueError:
            continue
        years = sorted(set(re.findall(r"exercice[\s_-]+((?:19|20)\d{2})(?!\d)", filename, re.IGNORECASE)))
        if years and any(y != row["exercice"] for y in years):
            period_alerts.append({"ticker": row["ticker"], "exercice_declare": row["exercice"],
                                  "annees_nom_fichier": years, "url": row["url"],
                                  "action_proposee": "verifier_periode_sur_original"})
    period_alerts.sort(key=lambda r: (r["ticker"], r["exercice_declare"], r["url"]))
    period_alert_keys = {(r["ticker"], r["url"]) for r in period_alerts}
    items: list[dict[str, Any]] = []
    for (ticker, url), rows in sorted(cat_groups.items()):
        matched = doc_groups.get((ticker, url), []) if url else []
        titles = sorted({r["titre"] for r in rows})
        types = sorted({r["type"] or "non_renseigne" for r in rows})
        natures = sorted({r["nature"] or "non_renseignee" for r in matched})
        alerts = []
        if not _url(url):
            alerts.append("url_absente_ou_invalide")
        if len(url_tickers[url]) > 1:
            alerts.append("meme_url_plusieurs_tickers")
        if any(inspect_row(ticker, title, url)["evidence"] for title in titles):
            alerts.append("conflit_biic_bidc_potentiel")
        if (ticker, url) in period_alert_keys:
            alerts.append("periode_nom_fichier_contradictoire")
        # An explicit mention is only a warning: one publication can contain
        # different statements and scopes, even when all rows share its URL.
        evidence = ' '.join([url, *titles]).casefold()
        if (re.search(r'(?<![a-z])ifrs(?![a-z])', evidence) and
                re.search(r'(?<![a-z])syscohada(?![a-z])', evidence)):
            alerts.append("referentiels_multiples_potentiels")
        if len(rows) > 1:
            alerts.append("entrees_catalogue_dupliquees")
        if len(titles) > 1 or len(types) > 1:
            alerts.append("metadonnees_catalogue_divergentes")
        if len(matched) > 1:
            alerts.append("entrees_documents_dupliquees")
        if len(natures) > 1:
            alerts.append("natures_declarees_divergentes")
        # A replacement notice is a review warning, not permission to silently
        # discard any PDF, nor proof which version is approved/current.
        if any("annule" in t.lower() or "remplace" in t.lower() for t in titles) or "annule_et_remplace" in url.lower():
            alerts.append("mention_remplacement_a_verifier")
        if alerts:
            action = "revue_conflit"
        elif not matched:
            action = "verifier_acces_et_traitement"
        elif natures == ["scan"]:
            action = "preparer_ocr_et_revue_visuelle"
        elif natures == ["texte"]:
            action = "preparer_extraction_et_revue_visuelle"
        else:
            action = "examiner_nature_document"
        items.append({"ticker": ticker, "url": url, "titres_declares": titles, "types_declares": types,
                      "natures_declarees": natures, "lignes_catalogue": len(rows),
                      "lignes_documents_correspondantes": len(matched), "alertes": alerts,
                      "action_proposee": action, "identite": "non_verifiee", "droits": "non_etablis"})
    tickers_with_entries = {ticker for ticker, _ in cat_groups}
    missing = [{"ticker": ticker, "action_proposee": "rechercher_source_annuelle", "identite": "non_verifiee"}
               for ticker in roster if ticker not in tickers_with_entries]
    priority = {"revue_conflit": 0, "verifier_acces_et_traitement": 1,
                "examiner_nature_document": 2, "preparer_extraction_et_revue_visuelle": 3,
                "preparer_ocr_et_revue_visuelle": 4}
    items.sort(key=lambda r: (priority[r["action_proposee"]], r["ticker"], r["url"]))
    return {"schema_version": 1, "method": "file_documents_annuels_tiers_v1", "year": year,
            "roster_basis": "tickers syntaxiquement reconnus dans le catalogue tiers, pas une liste officielle",
            "counts": {"tickers_catalogue": len(roster), "tickers_avec_entree_annuelle": len(tickers_with_entries),
                       "tickers_sans_entree_annuelle": len(missing), "groupes_documentaires": len(items),
                       "alertes_periode_toutes_annees": len(period_alerts),
                       "actions_documentaires": dict(sorted(Counter(i["action_proposee"] for i in items).items()))},
            "document_items": items, "research_items": missing, "period_alerts": period_alerts,
            "limitations": ["Aucune sélection automatique d'un document préféré ou d'une norme ; toutes les entrées sont conservées.",
                            "La nature, la période et l'identité sont déclarées par le tiers et ne sont pas vérifiées.",
                            "Les alertes sont incomplètes : leur absence ne valide ni les droits, ni l'identité, ni le contenu.",
                            "Une mention IFRS et SYSCOHADA suggère seulement une revue : un même PDF peut contenir plusieurs périmètres même sans cette mention.",
                            "Les écarts d'année dans les noms de fichier sont des indices, pas une correction automatique de période.",
                            "Les entrées manquantes concernent uniquement ce catalogue : chercher ailleurs.",
                            "Les documents sans entrée dans le catalogue ne sont pas ajoutés automatiquement.",
                            "Aucun téléchargement, import ou modification du registre."]}


def queue_files(directory: Path, year: int) -> dict[str, Any]:
    catalogue, cat_hash = _load(directory / "catalogue.csv", "catalogue")
    documents, docs_hash = _load(directory / "documents.csv", "documents")
    result = build_queue(catalogue, documents, year)
    result["input_sha256"] = {"catalogue": cat_hash, "documents": docs_hash}
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Construire une file locale de revue des rapports annuels candidats.")
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--year", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(queue_files(args.directory, args.year), ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
