"""Exploratory reports from explicitly curated data; not the document registry."""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?\Z")
_METRICS = {
    "banque": {"pnb": "Produit net bancaire", "frais_generaux": "Frais généraux (signe comptable)",
               "resultat_net": "Résultat net", "credits_clientele": "Prêts et créances sur la clientèle",
               "depots_clientele": "Dettes envers la clientèle", "cout_risque": "Coût du risque (signe comptable)",
               "provisions_passif": "Provisions au passif", "capitaux_propres": "Total des capitaux propres",
               "total_actif": "Total actif", "tresorerie_equivalents": "Trésorerie et équivalents de trésorerie"},
    "non_financiere": {"chiffre_affaires": "Chiffre d'affaires", "resultat_net": "Résultat net",
                       "flux_operationnel": "Flux de trésorerie des activités opérationnelles",
                       "stocks_nets": "Stocks nets", "creances_et_emplois": "Créances et emplois assimilés nets",
                       "tresorerie_actif": "Trésorerie-actif", "dette_financiere_assimilee": "Dettes financières et ressources assimilées",
                       "acquisitions_corporelles": "Décaissements liés aux acquisitions corporelles",
                       "flux_investissement": "Flux de trésorerie des activités d'investissement",
                       "acquisitions_immobilisations": "Acquisitions d'immobilisations corporelles et incorporelles",
                       "creances_clients": "Créances clients", "tresorerie_equivalents": "Trésorerie et équivalents de trésorerie",
                       "total_actif": "Total actif", "dette_financiere": "Dettes financières",
                       "stocks": "Stocks", "creances_assimilees": "Créances et emplois assimilés"},
}
# Stock measures are at a particular closing date, not totals over the period.
_BALANCE_METRICS = {"credits_clientele", "depots_clientele", "stocks_nets", "creances_et_emplois", "tresorerie_actif",
                    "provisions_passif", "capitaux_propres", "total_actif", "tresorerie_equivalents", "dette_financiere_assimilee", "creances_clients", "dette_financiere", "stocks", "creances_assimilees"}


class SampleError(ValueError):
    """A curated dataset is missing or inconsistent."""


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
        raise SampleError(f"{field} doit être un texte non vide sur une ligne.")
    return value.strip()


def _identifier(value: Any, field: str) -> str:
    value = _text(value, field)
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,99}", value):
        raise SampleError(f"{field} doit être un identifiant simple.")
    return value


def _safe(value: str) -> str:
    # Text from the curated file is data, never raw HTML or Markdown commands.
    return re.sub(r"([\\`*\[\]_|])", lambda match: "\\" + match.group(1), html.escape(value, quote=False))


def _date(value: Any, field: str) -> date:
    try:
        if not isinstance(value, str):
            raise ValueError
        result = date.fromisoformat(value)
        if result.isoformat() != value:
            raise ValueError
        return result
    except ValueError:
        raise SampleError(f"{field} doit être une date ISO valide.") from None


def _number(value: Any) -> Decimal:
    if not isinstance(value, str) or len(value) > 50 or not _NUMBER.fullmatch(value):
        raise SampleError("Chaque montant doit être une chaîne décimale finie, sans séparateur de milliers.")
    return Decimal(value)


def _url(value: Any) -> str:
    value = _text(value, "URL")
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise SampleError("URL invalide.") from None
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password or port not in (None, 443)
            or any(c.isspace() or c in "<>[]()\\\"'" for c in value)):
        raise SampleError("URL HTTPS invalide.")
    return value


def validate_dataset(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise SampleError("Schéma de l'échantillon inconnu.")
    _identifier(data.get("dataset_id"), "Identifiant du jeu")
    _text(data.get("description"), "Description")
    _date(data.get("data_as_of"), "Date de relevé")
    issuers = data.get("issuers")
    if not isinstance(issuers, list) or not issuers:
        raise SampleError("Au moins un émetteur est requis.")
    ids: set[str] = set()
    series_ids: set[str] = set()
    for issuer in issuers:
        if not isinstance(issuer, dict):
            raise SampleError("Émetteur invalide.")
        issuer_id = _identifier(issuer.get("id"), "Identifiant d'émetteur")
        if issuer_id in ids:
            raise SampleError("Identifiant d'émetteur dupliqué.")
        ids.add(issuer_id)
        _text(issuer.get("name"), "Nom d'émetteur")
        sector = issuer.get("sector")
        if not isinstance(sector, str) or sector not in _METRICS:
            raise SampleError("Secteur non pris en charge.")
        series = issuer.get("series")
        if not isinstance(series, list) or not series:
            raise SampleError("Séries manquantes.")
        for item in series:
            if not isinstance(item, dict):
                raise SampleError("Série invalide.")
            series_id = _identifier(item.get("id"), "Identifiant de série")
            if series_id in series_ids:
                raise SampleError("Identifiant de série dupliqué.")
            series_ids.add(series_id)
            for field in ("title", "source_section", "source_status", "basis", "scope", "unit"):
                _text(item.get(field), field)
            _url(item.get("source_url"))
            notes = item.get("notes")
            if not isinstance(notes, list):
                raise SampleError("Les notes doivent être une liste.")
            for note in notes:
                _text(note, "Note")
            periods = item.get("periods")
            if not isinstance(periods, list) or len(periods) != 2:
                raise SampleError("Chaque série exige exactement deux périodes comparables.")
            dates = []
            for period in periods:
                if not isinstance(period, dict):
                    raise SampleError("Période invalide.")
                start, end = _date(period.get("start"), "Début"), _date(period.get("end"), "Fin")
                if end < start:
                    raise SampleError("Fin de période antérieure au début.")
                dates.append((start, end))
                values = period.get("values")
                if not isinstance(values, dict) or not values:
                    raise SampleError("Valeurs manquantes.")
                for key, value in values.items():
                    if key not in _METRICS[sector]:
                        raise SampleError("Indicateur incompatible avec le secteur déclaré.")
                    _number(value)
            (a_start, a_end), (b_start, b_end) = dates
            if not (b_start.year == a_start.year + 1 and b_end.year == a_end.year + 1
                    and (a_start.month, a_start.day, a_end.month, a_end.day)
                    == (b_start.month, b_start.day, b_end.month, b_end.day)):
                raise SampleError("Périodes non comparables : mêmes dates attendues à un an d'intervalle.")
    return data


def _pct(numerator: Decimal, denominator: Decimal) -> str | None:
    if denominator <= 0:
        return None
    with localcontext() as ctx:
        ctx.prec = 150
        return str((numerator / denominator * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))


def _growth(new: Decimal, old: Decimal) -> str | None:
    if old <= 0:
        return None
    with localcontext() as ctx:
        ctx.prec = 150
        return _pct(new - old, old)


def _display(value: str) -> str:
    # Preserve all source decimal places; only adapt separator and grouping.
    negative = value.startswith("-")
    raw = value[1:] if negative else value
    integer, dot, decimals = raw.partition(".")
    grouped = f"{int(integer):,}".replace(",", " ")
    return ("−" if negative else "") + grouped + ("," + decimals if dot else "")


def _percent(value: str | None) -> str:
    return "non calculable" if value is None else value.replace("-", "−").replace(".", ",") + " %"


def build_report(data: Any, issuer_id: str) -> str:
    data = validate_dataset(data)
    issuer_id = _identifier(issuer_id, "Identifiant d'émetteur")
    issuer = next((x for x in data["issuers"] if x["id"] == issuer_id), None)
    if issuer is None:
        raise SampleError("Émetteur absent du jeu de données.")
    lines = [f"# Fiche exploratoire — {_safe(issuer['name'])}", "",
             "**Ne pas utiliser pour investir.** Relevé manuel depuis le texte rendu par un lecteur web ; "
             "original PDF non archivé, pas de vérification visuelle ni de validation comptable. "
             "Toutes les valeurs restent candidates, non vérifiées : elles peuvent contenir des erreurs de transcription ou de colonne.", "",
             f"Jeu : `{data['dataset_id']}` · relevé : {data['data_as_of']} · "
             "aucun cours ni analyse de valorisation.", ""]
    for series in issuer["series"]:
        old, new = series["periods"]
        lines += [f"## {_safe(series['title'])}", "",
                  f"**Source :** [document]({series['source_url']}) — {_safe(series['source_section'])}.", "",
                  f"**Statut :** {_safe(series['source_status'])}", "",
                  f"**Référentiel :** {_safe(series['basis'])} · **périmètre :** {_safe(series['scope'])} · "
                  f"**unité :** {_safe(series['unit'])}.", "",
                  ]
        for balance, title in ((False, "Flux et résultats sur la période"), (True, "Soldes du bilan à la clôture")):
            selected = [(key, label) for key, label in _METRICS[issuer["sector"]].items()
                        if (key in _BALANCE_METRICS) == balance and
                        (key in old["values"] or key in new["values"])]
            if not selected:
                continue
            first = old["end"] if balance else f"{old['start']} au {old['end']}"
            second = new["end"] if balance else f"{new['start']} au {new['end']}"
            lines += [f"### {title}", "", f"| Indicateur | {first} | {second} | Variation calculée |",
                      "|---|---:|---:|---:|"]
            for key, label in selected:
                ov, nv = old["values"].get(key), new["values"].get(key)
                change = None if ov is None or nv is None or key == "frais_generaux" else _growth(_number(nv), _number(ov))
                variation = _percent(change)
                if ov is not None and nv is not None and _number(ov) > 0 and _number(nv) < 0:
                    variation = "passage en négatif"
                lines.append(f"| {label} | {_display(ov) if ov is not None else 'non disponible'} | "
                             f"{_display(nv) if nv is not None else 'non disponible'} | {variation} |")
            lines.append("")
        # Describe only the two primary measures within this series. The text is
        # generated from the same inputs; it does not claim an economic cause.
        activity = "pnb" if issuer["sector"] == "banque" else "chiffre_affaires"
        summary = []
        for key in (activity, "resultat_net"):
            ov, nv = old["values"].get(key), new["values"].get(key)
            if ov is None or nv is None:
                continue
            a, b = _number(ov), _number(nv)
            growth = _growth(b, a)
            if growth is None:
                continue
            trend = "progresse" if b > a else "recule" if b < a else "reste stable"
            magnitude = _percent(growth)
            summary.append(f"{_METRICS[issuer['sector']][key]} {trend} ({magnitude})")
        if len(summary) == 2:
            lines += ["**Lecture descriptive :** " + " ; ".join(summary) + ". Ces variations ne suffisent "
                      "pas à expliquer les causes ou à juger la valeur de l'action.", ""]
        if issuer["sector"] == "banque":
            lines.append("**Coefficient calculé** = − frais généraux / PNB. Composition et définition à confirmer :")
            top, bottom = "frais_generaux", "pnb"
        else:
            lines.append("**Marge nette calculée** = résultat net / chiffre d'affaires :")
            top, bottom = "resultat_net", "chiffre_affaires"
        for period in (old, new):
            v, d = period["values"].get(top), period["values"].get(bottom)
            n = _number(v) if v is not None else None
            denom = _number(d) if d is not None else None
            result = None if n is None or denom is None or (top == "frais_generaux" and n > 0) else _pct(n.copy_negate() if top == "frais_generaux" else n, denom)
            lines.append(f"- {period['start']} au {period['end']} : **{_percent(result)}**.")
        if issuer["sector"] == "banque" and any(
                key in period["values"] for period in (old, new) for key in ("credits_clientele", "depots_clientele")):
            lines += ["", "**Crédits nets / dépôts clientèle à la clôture** (ce n'est pas un ratio prudentiel de liquidité) :"]
            for period in (old, new):
                v, d = period["values"].get("credits_clientele"), period["values"].get("depots_clientele")
                n, denom = _number(v) if v is not None else None, _number(d) if d is not None else None
                result = None if n is None or denom is None or n < 0 else _pct(n, denom)
                lines.append(f"- Au {period['end']} : **{_percent(result)}**.")
        lines += ["", *[f"- {_safe(note)}" for note in series["notes"]], ""]
    lines += ["## Méthode et limites", "",
              "Les soldes de bilan sont datés de la clôture ; les résultats et flux couvrent une période. "
              "Les variations comparent uniquement les deux périodes déclarées dans chaque document : "
              "(valeur récente − valeur ancienne) / valeur ancienne ; base nulle ou négative : non calculable. "
              "Les ratios utilisent les valeurs du même document et de la même période, arrondis au centième "
              "en demi-pair. L'égalité des dates et l'origine commune ne prouvent pas la comparabilité comptable.", "",
              "Données et contexte sont saisis manuellement : aucun PDF n'a été importé, aucun document n'est "
              "authentifié par ce module et aucune cellule n'est validée. Les séries de sources ou normes "
              "différentes ne sont ni fusionnées ni comparées automatiquement. Absence de données de marché, "
              "de dividendes, de valorisation et d'analyse complète des risques.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fiche expérimentale issue de relevés manuels ; pas une recommandation.")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--issuer", required=True)
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.data.read_text(encoding="utf-8"))
        print(build_report(data, args.issuer), end="")
        return 0
    except (SampleError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
