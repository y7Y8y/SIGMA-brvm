"""Experimental, non-persistent sector formulas; not financial validation or advice."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

from .issuer_observations import _load_issuer, _load_link, _with_status
from .issuers import _assert_original_available
from .normalization import _load_observation, _record as _normalization_record
from .observations import _load_extraction
from .store import DocumentStore, RegistryError, _required

_METHODS = {
    "marge_nette_experimentale_v1": {
        "profile": "non_financiere", "numerator": "resultat_net", "denominator": "chiffre_affaires",
        "label": "Résultat net / chiffre d'affaires", "expense": False,
    },
    "coefficient_exploitation_experimental_v1": {
        "profile": "banque", "numerator": "charges_exploitation", "denominator": "produit_net_bancaire",
        "label": "Charges d'exploitation / produit net bancaire", "expense": True,
    },
}


def _percent_2dp(value: Fraction) -> str:
    """Percent rounded half-even to 2 places, using only integer arithmetic."""
    # 100 to express percent and 100 for two decimals.
    scaled = value * 10000
    sign = "-" if scaled < 0 else ""
    numerator = abs(scaled.numerator)
    whole, remainder = divmod(numerator, scaled.denominator)
    if 2 * remainder > scaled.denominator or (2 * remainder == scaled.denominator and whole % 2):
        whole += 1
    if whole == 0:
        sign = ""
    return f"{sign}{whole // 100}.{whole % 100:02d}"


def _candidate(db: sqlite3.Connection, store: DocumentStore, link_id: str, normalization_id: str) -> dict[str, Any]:
    link = _with_status(db, _load_link(db, link_id))
    if link["current_status"] != "a_verifier":
        raise RegistryError("Lien invalidé : calcul refusé.")
    row = db.execute("SELECT * FROM normalizations WHERE id = ?", (normalization_id,)).fetchone()
    if row is None:
        raise RegistryError("Normalisation introuvable.")
    if row["observation_id"] != link["link"]["observation_id"]:
        raise RegistryError("La normalisation ne correspond pas au lien indiqué.")
    observation, page_text = _load_observation(db, row["observation_id"])
    candidates = db.execute("SELECT COUNT(*) FROM normalizations WHERE observation_id = ?", (observation["id"],)).fetchone()[0]
    if candidates != 1:
        raise RegistryError("Plusieurs normalisations existent ; résolution humaine non disponible, calcul refusé.")
    normalization = _normalization_record(row, observation, page_text)
    extraction = _load_extraction(db, observation["observation"]["extraction_id"])
    _assert_original_available(store, extraction)
    issuer = _load_issuer(db, link["link"]["issuer_id"], link["link"]["issuer_version"])
    _assert_original_available(store, issuer["issuer"])
    return {"link": link, "normalization": normalization}


def calculate_experiment(store: DocumentStore, method: str, profile: str,
                         numerator_link: str, numerator_normalization: str,
                         denominator_link: str, denominator_normalization: str) -> dict[str, Any]:
    """Compute a declared ratio from two candidate records, under strict technical gates.

    The caller asserts the profile and roles; they are *not* checked economically.
    All results are experimental and must never be used for real-money decisions.
    """
    method = _required(method, "La méthode")
    profile = _required(profile, "Le profil déclaré")
    if method not in _METHODS or _METHODS[method]["profile"] != profile:
        raise RegistryError("Méthode non prise en charge pour le profil déclaré.")
    ids = [_required(value, "L'identifiant") for value in
           (numerator_link, numerator_normalization, denominator_link, denominator_normalization)]
    if ids[0] == ids[2] or ids[1] == ids[3]:
        raise RegistryError("Le numérateur et le dénominateur doivent être distincts.")
    with closing(store._connect()) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        top = _candidate(db, store, ids[0], ids[1])
        bottom = _candidate(db, store, ids[2], ids[3])
        a, b = top["normalization"]["observation"], bottom["normalization"]["observation"]
        l1, l2 = top["link"]["link"], bottom["link"]["link"]
        if (l1["issuer_id"], l1["issuer_version"]) != (l2["issuer_id"], l2["issuer_version"]):
            raise RegistryError("Les liens doivent viser la même version de l'émetteur.")
        document_fields = ("source", "document_id", "document_version", "original_sha256")
        if any(a[key] != b[key] for key in document_fields):
            raise RegistryError("Les observations doivent provenir de la même version documentaire.")
        for key, name in (("unit_text", "unité"), ("period_text", "période"), ("scope_text", "périmètre")):
            left, right = a["observation"][key], b["observation"][key]
            if not left or not right or left != right:
                raise RegistryError(f"Contexte {name} absent ou différent ; calcul refusé.")
        num = Fraction(top["normalization"]["normalization"]["decimal_text"])
        den = Fraction(bottom["normalization"]["normalization"]["decimal_text"])
        if den <= 0:
            raise RegistryError("Dénominateur nul ou négatif : calcul refusé.")
        if _METHODS[method]["expense"] and num < 0:
            raise RegistryError("Les charges bancaires doivent être saisies en montant positif pour cette méthode expérimentale.")
        result = num / den
        return {
            "schema_version": 1,
            "method": method,
            "profile_declared": profile,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            "qualification": "non_evaluee",
            "usage": "experimental_ne_pas_utiliser_pour_investir",
            "persisted": False,
            "formula": _METHODS[method]["label"],
            "declared_roles": {"numerator": _METHODS[method]["numerator"],
                               "denominator": _METHODS[method]["denominator"]},
            "ratio_exact": {"numerator": str(result.numerator), "denominator": str(result.denominator)},
            "percentage_text": _percent_2dp(result),
            "rounding": "demi_pair_2_decimales_pourcentage",
            "context_text": {key: a["observation"][key] for key in ("unit_text", "period_text", "scope_text")},
            "numerator": top,
            "denominator": bottom,
            "limitations": ["Profil, concepts, devise, échelle, normes et périmètre non validés.",
                            "La concordance textuelle du contexte ne prouve pas la comparabilité : une valeur peut être attribuée à la mauvaise colonne ou année.",
                            "Aucune validation comptable, qualification D1, analyse D2 ou décision financière."],
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Calcul sectoriel expérimental ; interdit pour décision financière")
    parser.add_argument("--storage", type=Path, default=Path(".sigma-data"))
    parser.add_argument("--method", required=True, choices=tuple(_METHODS))
    parser.add_argument("--profile", required=True, choices=("banque", "non_financiere"))
    parser.add_argument("--numerator-link", required=True)
    parser.add_argument("--numerator-normalization", required=True)
    parser.add_argument("--denominator-link", required=True)
    parser.add_argument("--denominator-normalization", required=True)
    args = parser.parse_args(argv)
    try:
        store = DocumentStore(args.storage, read_only=True)
        result = calculate_experiment(store, args.method, args.profile, args.numerator_link,
                                      args.numerator_normalization, args.denominator_link,
                                      args.denominator_normalization)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError, sqlite3.Error) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
