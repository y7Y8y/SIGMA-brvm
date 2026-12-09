"""Narrow, non-persistent technical diagnostics for a numeric candidate.

This is not the D1 engine, a score, a validation, or an investment decision.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from .extraction_store import get_extraction
from .normalization import get_normalization, list_normalizations
from .store import DocumentStore


def _check(code: str, status: str, description: str, **evidence: Any) -> dict[str, Any]:
    return {"code": code, "status": status, "description": description, "evidence": evidence}


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _date_check(code: str, label: str, value: Any, *, required: bool = False) -> dict[str, Any]:
    if value is None:
        return _check(code, "non_renseigne", f"{label} non renseignée.", value=None,
                      required_in_registry=required)
    if _parse_date(value) is None:
        return _check(code, "echec", f"{label} non conforme au format AAAA-MM-JJ.", value=value)
    return _check(code, "renseigne", f"{label} déclarée ; exactitude non vérifiée.", value=value)


def _context_check(code: str, label: str, value: Any) -> dict[str, Any]:
    if value is None:
        return _check(code, "non_renseigne", f"{label} non renseigné dans l'observation.", value=None)
    return _check(code, "renseigne", f"{label} repris du texte ; interprétation non vérifiée.", value=value)


def _original_check(store: DocumentStore, expected_sha: str) -> dict[str, Any]:
    original = store.objects / expected_sha
    try:
        if original.is_symlink():
            return _check("ORIGINAL-INTEGRITE", "echec", "L'original est un lien symbolique ; contrôle refusé.",
                          reason="lien_symbolique", expected_sha256=expected_sha)
        if not original.is_file():
            return _check("ORIGINAL-INTEGRITE", "echec", "Original archivé absent ou non régulier.",
                          reason="absent_ou_non_regulier", expected_sha256=expected_sha)
        actual = store._hash_file(original)
    except OSError:
        return _check("ORIGINAL-INTEGRITE", "echec", "Impossible de lire l'original archivé.",
                      reason="lecture_impossible", expected_sha256=expected_sha)
    if actual != expected_sha:
        return _check("ORIGINAL-INTEGRITE", "echec", "Empreinte de l'original différente de celle enregistrée.",
                      reason="empreinte_differente", expected_sha256=expected_sha, actual_sha256=actual)
    return _check("ORIGINAL-INTEGRITE", "conforme", "Empreinte de l'original conforme ; authenticité non établie.",
                  expected_sha256=expected_sha, actual_sha256=actual)


def quality_report(store: DocumentStore, normalization_id: str) -> dict[str, Any]:
    """Inspect one candidate without changing its status or recording the report.

    An invalid chain raises RegistryError rather than producing a positive report.
    The report is a present-time diagnostic, not a historical snapshot.
    """
    candidate = get_normalization(store, normalization_id)
    observation = candidate["observation"]
    detail = observation["observation"]
    extraction = get_extraction(store, detail["extraction_id"])
    document = extraction["result"]["document"]
    extraction_info = extraction["result"]["extraction"]
    history = store.history(observation["source"], observation["document_id"])
    current = next((item for item in history if item["version"] == observation["document_version"]), None)
    alternatives = list_normalizations(store, observation["id"])

    checks: list[dict[str, Any]] = [
        _check("CHAINE-REPRODUCIBLE", "conforme",
               "Empreintes des enregistrements, ancrage textuel et conversion vérifiés par le prototype ; aucune validation financière.",
               observation_sha256=observation["observation_sha256"],
               extraction_sha256=observation["extraction_sha256"],
               normalization_sha256=candidate["normalization_sha256"], page=detail["page"],
               method=candidate["normalization"]["method"]),
        _original_check(store, observation["original_sha256"]),
    ]
    if current == document:
        checks.append(_check("DOCUMENT-METADONNEES", "conforme",
                             "Métadonnées de la version identiques à celles conservées lors de l'extraction ; exactitude non vérifiée."))
    else:
        checks.append(_check("DOCUMENT-METADONNEES", "echec",
                             "Métadonnées actuelles différentes de celles conservées lors de l'extraction."))

    latest_version = max(item["version"] for item in history)
    if latest_version > observation["document_version"]:
        checks.append(_check("DOCUMENT-VERSION", "a_examiner",
                             "Une version plus récente de ce document est enregistrée ; vérifier son impact.",
                             document_version=observation["document_version"], latest_version=latest_version))
    else:
        checks.append(_check("DOCUMENT-VERSION", "renseigne",
                             "Aucune version plus récente de ce document dans le registre local ; les sources externes ne sont pas vérifiées.",
                             document_version=observation["document_version"], latest_version=latest_version))
    alternatives_details = [{"id": item["id"], "decimal_text": item["normalization"]["decimal_text"],
                             "decimal_separator": item["normalization"]["decimal_separator"],
                             "group_separator": item["normalization"]["group_separator"]} for item in alternatives]
    if len(alternatives) > 1:
        checks.append(_check("NORMALISATION-ALTERNATIVES", "a_examiner",
                             "Plusieurs conventions sont enregistrées pour la même observation ; aucune n'est validée automatiquement.",
                             alternatives=alternatives_details))
    else:
        checks.append(_check("NORMALISATION-ALTERNATIVES", "renseigne",
                             "Une seule interprétation est enregistrée localement ; son format n'est pas validé.",
                             alternatives=alternatives_details))

    acquired = document.get("acquired")
    published = document.get("published")
    checks.append(_date_check("DOCUMENT-ACQUISITION", "Date d'acquisition", acquired, required=True))
    checks.append(_date_check("DOCUMENT-PUBLICATION", "Date de publication", published))
    acquired_date, published_date = _parse_date(acquired), _parse_date(published)
    if acquired_date is None or published_date is None:
        checks.append(_check("DOCUMENT-CHRONOLOGIE", "non_evalue",
                             "Chronologie non évaluée : une date est absente ou invalide."))
    elif published_date > acquired_date:
        checks.append(_check("DOCUMENT-CHRONOLOGIE", "a_examiner",
                             "Publication déclarée postérieure à l'acquisition déclarée ; vérifier les métadonnées.",
                             acquired=acquired, published=published))
    else:
        checks.append(_check("DOCUMENT-CHRONOLOGIE", "conforme",
                             "Ordre des dates déclarées cohérent ; ces dates ne sont pas authentifiées.",
                             acquired=acquired, published=published))

    period_start, period_end = document.get("period_start"), document.get("period_end")
    if period_start is None and period_end is None:
        checks.append(_check("DOCUMENT-PERIODE", "non_renseigne", "Période du document non renseignée.",
                             period_start=None, period_end=None))
    elif _parse_date(period_start) is None or _parse_date(period_end) is None:
        checks.append(_check("DOCUMENT-PERIODE", "echec", "Période du document incomplète ou invalide.",
                             period_start=period_start, period_end=period_end))
    elif _parse_date(period_start) > _parse_date(period_end):
        checks.append(_check("DOCUMENT-PERIODE", "echec", "Début de période déclaré après sa fin.",
                             period_start=period_start, period_end=period_end))
    else:
        checks.append(_check("DOCUMENT-PERIODE", "renseigne", "Période déclarée ; application à cette valeur non vérifiée.",
                             period_start=period_start, period_end=period_end))

    checks.extend([
        _context_check("OBSERVATION-UNITE", "Unité textuelle", detail["unit_text"]),
        _context_check("OBSERVATION-PERIODE", "Contexte de période", detail["period_text"]),
        _context_check("OBSERVATION-PERIMETRE", "Contexte de périmètre", detail["scope_text"]),
    ])
    repaired = extraction_info.get("pdf_repaired_by_engine")
    if repaired is True:
        checks.append(_check("EXTRACTION-REPARATION", "a_examiner", "Le moteur indique avoir réparé le PDF."))
    elif repaired is False:
        checks.append(_check("EXTRACTION-REPARATION", "renseigne", "Le moteur n'a pas signalé de réparation ; qualité non validée."))
    else:
        checks.append(_check("EXTRACTION-REPARATION", "non_evalue", "État de réparation non renseigné ou invalide."))
    without_text = extraction_info.get("pages_without_text")
    if isinstance(without_text, int) and not isinstance(without_text, bool) and without_text >= 0:
        status = "a_examiner" if without_text else "non_evalue"
        checks.append(_check("EXTRACTION-COUVERTURE", status,
                             "Pages sans texte signalées ; même avec zéro page sans texte, l'exhaustivité n'est pas vérifiée.",
                             pages_without_text=without_text))
    else:
        checks.append(_check("EXTRACTION-COUVERTURE", "non_evalue", "Nombre de pages sans texte indisponible ou invalide."))

    checks.extend([
        _check("SOURCE-AUTORITE", "non_evalue", "L'autorité et l'authenticité de la source ne sont pas vérifiées."),
        _check("REVUE-HUMAINE", "non_evalue", "Correspondance visuelle, valeur complète et association au libellé non vérifiées."),
        _check("FRAICHEUR", "non_evalue", "Aucune règle de fraîcheur calibrée pour l'usage n'est appliquée."),
        _check("CONTEXTE-FINANCIER", "non_evalue", "Définition, devise, échelle, comparabilité et cohérence comptable non validées."),
    ])
    return {
        "schema_version": 1,
        "method": "diagnostic-technique-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
        "qualification": "non_evaluee",
        "persisted": False,
        "reference": {
            "normalization_id": candidate["id"],
            "observation_id": observation["id"],
            "extraction_id": detail["extraction_id"],
            "source": observation["source"],
            "document_id": observation["document_id"],
            "document_version": observation["document_version"],
            "page": detail["page"],
        },
        "checks": checks,
    }
