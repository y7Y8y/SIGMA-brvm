"""Historical candidate values from one specific SICABLE third-party text layout."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from .sicable_balance_probe import _section
from .sicable_text_probe import _PATH, _SOURCE, _cells, _integer
from .store import RegistryError
from .third_party_text import read_archived_text

_METRICS = {
    "chiffre_affaires": ("resultat", "Chiffre d'Affaires total", "flux"),
    "resultat_net": ("resultat", "Résultat net de l'exercice : perte entre ( )", "flux"),
    "resultat_exploitation": ("resultat", "Résultat d'Exploitation", "flux"),
    "actif_total": ("actif", "TOTAL ACTIF", "solde"),
    "passif_total": ("passif", "TOTAL PASSIF", "solde"),
    "stocks_nets": ("actif", "Stocks nets", "solde"),
    "creances_et_emplois": ("actif", "Créances et emplois assimilés nets", "solde"),
    "tresorerie_actif": ("actif", "Trésorerie-Actif", "solde"),
    "tresorerie_ouverture": ("flux", "Trésorerie au 1er Janvier", "solde"),
    "flux_operationnel": ("flux", "Flux de trésorerie des activités opérationnelles", "flux"),
    "flux_investissement": ("flux", "Flux de trésorerie des activités d'investissements", "flux"),
    "flux_financement": ("flux", "Flux de trésorerie provenant des activités de financement", "flux"),
    "variation_tresorerie": ("flux", "Variation de la trésorerie nette de la période", "flux"),
    "tresorerie_cloture": ("flux", "Trésorerie Nette au 31 décembre", "solde"),
}
_YEARS = tuple(range(2019, 2026))


def _headers(section: list[str], header: str, kind: str) -> list[int]:
    rows = [_cells(line) for line in section if line.strip().startswith(header + "  ")]
    if len(rows) != 1 or rows[0][0] != header:
        raise RegistryError("En-tête absent ou dupliqué.")
    years = []
    for cell in rows[0][1:]:
        match = re.fullmatch(r"31/12/(20[0-9]{2})" if kind in ("actif", "passif") else r"Exercice (20[0-9]{2})", cell)
        if not match:
            raise RegistryError("Date de colonne inconnue.")
        years.append(int(match.group(1)))
    # Refuse duplicate or unexpected years instead of silently losing/mislabeling data.
    if len(years) != len(_YEARS) or set(years) != set(_YEARS):
        raise RegistryError("Les sept colonnes 2019–2025 ne sont pas identifiables sans ambiguïté.")
    return years


def _prepare(text: str) -> tuple[dict[str, tuple[list[str], list[int]]], dict[str, str]]:
    lines = text.splitlines()
    specs = {
        "actif": ("1 BILAN", "2 COMPTE DE RÉSULTATS", "Bilan Actif (en Milliers FCFA)"),
        "passif": ("1 BILAN", "2 COMPTE DE RÉSULTATS", "Bilan Passif (en Milliers FCFA)"),
        "resultat": ("2 COMPTE DE RÉSULTATS", "3 TABLEAU DES FLUX DE TRESORERIE", "Compte de Résultat (en Milliers FCFA)"),
        "flux": ("3 TABLEAU DES FLUX DE TRESORERIE", None, "Flux de trésorerie (en Milliers FCFA)"),
    }
    tables, errors = {}, {}
    for name, (start, end, header) in specs.items():
        try:
            section = _section(lines, start, end)
            tables[name] = (section, _headers(section, header, name))
        except RegistryError as exc:
            errors[name] = str(exc)
    return tables, errors


def _row(section: list[str], years: list[int], label: str) -> dict[int, str]:
    rows = [_cells(line) for line in section if line.strip().startswith(label + "  ")]
    if len(rows) != 1 or rows[0][0] != label or len(rows[0]) != len(years) + 1:
        raise RegistryError("Ligne absente, dupliquée ou nombre de cellules incorrect.")
    values = [_integer(cell) for cell in rows[0][1:]]
    if any(len(value) > 50 for value in values):
        raise RegistryError("Valeur numérique trop longue ; ligne à examiner.")
    return dict(zip(years, values))


def _check(values: dict[str, int], left: str, right: tuple[str, ...]) -> dict[str, Any]:
    if any(key not in values for key in (left, *right)):
        return {"status": "indisponible", "difference": None}
    difference = values[left] - sum(values[key] for key in right)
    # The values are in thousands and may be rounded independently; never fix them.
    status = "coherent_arithmetiquement" if difference == 0 else "ecart_un_millier" if abs(difference) == 1 else "ecart"
    return {"status": status, "difference": str(difference)}


def extract_history(manifest: dict[str, Any], text: str) -> dict[str, Any]:
    if manifest.get("path") != _PATH or manifest.get("kind") != "texte_extrait_par_un_tiers_pas_pdf_original":
        raise RegistryError("Seul le texte tiers SICABLE IFRS 2025 identifié est pris en charge.")
    tables, table_errors = _prepare(text)
    rows: dict[str, dict[int, str]] = {}
    errors: dict[str, str] = {}
    for metric, (table, label, _) in _METRICS.items():
        if table in table_errors:
            errors[metric] = table_errors[table]
            continue
        try:
            section, years = tables[table]
            rows[metric] = _row(section, years, label)
        except RegistryError as exc:
            errors[metric] = str(exc)
    history = []
    for year in _YEARS:
        values = {metric: rows[metric][year] for metric in rows}
        numeric = {metric: int(value) for metric, value in values.items()}
        history.append({"year": year, "values": values,
                        "checks": {
                            "actif_egal_passif": _check(numeric, "actif_total", ("passif_total",)),
                            "variation_egale_flux": _check(numeric, "variation_tresorerie", ("flux_operationnel", "flux_investissement", "flux_financement")),
                            "cloture_egale_ouverture_plus_variation": _check(numeric, "tresorerie_cloture", ("tresorerie_ouverture", "variation_tresorerie")),
                        }})
    return {"schema_version": 1, "method": "sicable_ifrs_2025_historique_texte_tiers_v1",
            "issuer_declared": "SICABLE Côte d'Ivoire", "issuer_identity": "non_verifiee",
            "source_pdf_url_declaree": _SOURCE,
            "source_text": {"repository": manifest["repository"], "commit": manifest["commit"],
                            "path": manifest["path"], "text_sha256": manifest["text_sha256"]},
            "unit": "milliers FCFA", "basis": "IFRS selon le document", "document_status": "provisoire, non approuvé AGO, vérifié CAC selon le document",
            "scope": "à confirmer", "metric_types": {metric: spec[2] for metric, spec in _METRICS.items()},
            "history": history, "row_errors": errors, "qualification": "non_evaluee",
            "limitations": ["Comparatifs présentés dans un document 2025 : ne pas supposer ces valeurs connues chaque année.",
                            "Texte extrait par un tiers, pas PDF original ; dates, colonnes et unités non contrôlées visuellement.",
                            "Concordance arithmétique ne garantit ni exactitude comptable ni identité de l'émetteur.",
                            "Règles valables uniquement pour ce format de texte ; ne pas utiliser pour investir."]}


def render_history(result: dict[str, Any]) -> str:
    """Produce a readable research note from this module's candidate output."""
    def display(value: str | None) -> str:
        if value is None:
            return "—"
        number = int(value)
        return ("−" if number < 0 else "") + f"{abs(number):,}".replace(",", " ")
    lines = ["# SICABLE : historique IFRS exploratoire 2019–2025", "",
             "**Ne pas utiliser pour investir.** Ces chiffres sont issus automatiquement d'un texte extrait "
             "par un tiers, et non du PDF original dans SIGMA. Leur colonne, unité, périmètre et "
             "identité doivent encore être vérifiés visuellement et comptablement.", "",
             f"Source déclarée : [états IFRS 2025]({_SOURCE}) ; publication présentée comme provisoire, "
             "non approuvée en AGO et vérifiée par les commissaires aux comptes. Ce statut est celui "
             "de la publication, pas nécessairement le statut actuel. Le texte tiers utilisé et son "
             "empreinte figurent dans le rapport JSON de l'extraction.", "",
             "Les années 2019–2024 sont des comparatifs présentés dans la publication 2025 : ce "
             "tableau ne démontre pas que ces valeurs étaient disponibles à l'époque. Les résultats "
             "et le flux opérationnel couvrent l'exercice ; stocks, créances et trésorerie sont des "
             "soldes à la clôture. **Montants en milliers de FCFA.**", "",
             "| Année | Chiffre d'affaires | Résultat net | Flux opérationnel | Stocks nets | Créances et emplois | Trésorerie-actif |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for row in result["history"]:
        v = row["values"]
        lines.append("| " + str(row["year"]) + " | " + " | ".join(display(v.get(key)) for key in
            ("chiffre_affaires", "resultat_net", "flux_operationnel", "stocks_nets", "creances_et_emplois", "tresorerie_actif")) + " |")
    compared = [row for row in result["history"] if "resultat_net" in row["values"] and "flux_operationnel" in row["values"]]
    divergence = [str(row["year"]) for row in compared if int(row["values"]["resultat_net"]) > 0 and int(row["values"]["flux_operationnel"]) < 0]
    lines += ["", "## Première lecture", ""]
    if divergence:
        lines.append("Sur les années où les deux chiffres ont été extraits, le résultat net est positif "
                     "mais le flux opérationnel est négatif en **" + ", ".join(divergence) + "**. "
                     "Ce contraste invite à examiner notamment le besoin en fonds de roulement ; "
                     "il ne prouve pas, à lui seul, une difficulté financière.")
    elif compared:
        lines.append("Aucun exercice extrait ne présente simultanément un résultat net positif et un flux "
                     "opérationnel négatif ; cela ne suffit pas à évaluer la qualité des résultats.")
    else:
        lines.append("La comparaison entre résultat et flux est indisponible dans les données extraites.")
    if len(compared) != len(result["history"]):
        lines.append(f"Comparaison disponible pour {len(compared)} exercice(s) sur {len(result['history'])} seulement.")
    lines += ["", "## Contrôles arithmétiques limités", "",
              "Pour chaque année : total actif comparé au total passif ; variation de trésorerie "
              "comparée à la somme des trois flux ; trésorerie de clôture comparée à l'ouverture "
              "plus variation. Différences en milliers de FCFA :", ""]
    labels = {"actif_egal_passif": "actif − passif", "variation_egale_flux": "variation − somme des flux",
              "cloture_egale_ouverture_plus_variation": "clôture − ouverture − variation"}
    for row in result["history"]:
        details = "; ".join(f"{labels[key]} : {display(check['difference'])}" for key, check in row["checks"].items())
        lines.append(f"- {row['year']} : {details}.")
    lines += ["", "Les écarts d'un millier peuvent être liés aux arrondis, sans que cela soit démontré. "
              "L'équilibre arithmétique ne confirme ni les signes ni les montants : une incohérence de "
              "signe dans le sous-total de financement reste à examiner. Les créances et emplois "
              "assimilés ne sont pas nécessairement les seules créances clients.", "",
              "## Données absentes ou ambiguës", ""]
    if result["row_errors"]:
        for metric in sorted(result["row_errors"]):
            lines.append(f"- {metric} : non extrait (ligne ou tableau absent/ambigu).")
    else:
        lines.append("- Aucune des 14 lignes recherchées n'est absente dans ce texte ; les valeurs restent non validées.")
    lines += ["", "Ces données proviennent d'un seul document repris dans un texte tiers ; il n'y a "
              "pas de confirmation indépendante, de validation visuelle ou de vérification financière. "
              "Le calcul n'est pas une recommandation.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extraire sept colonnes SICABLE depuis un texte tiers archivé ; pas une validation.")
    parser.add_argument("--storage", type=Path, default=Path(".sigma-data/third-party-text"))
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args(argv)
    try:
        manifest, text = read_archived_text(args.storage, args.manifest)
        result = extract_history(manifest, text)
        if args.format == "markdown":
            print(render_history(result), end="")
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result["row_errors"] else 0
    except (RegistryError, OSError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
