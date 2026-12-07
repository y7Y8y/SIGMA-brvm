"""Extract unvalidated PDF text with page-level provenance, without OCR or AI."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any

from .store import DocumentStore, RegistryError

_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def extract_pdf_text(store: DocumentStore, source: str, document_id: str,
                     version: int | None = None) -> dict[str, Any]:
    """Read a registered original and return raw text; never modify the archive.

    A missing page of text is not proof of a scan. Output remains unvalidated,
    and table layout or PDF reading order may not be preserved.
    """
    if version is not None and (not isinstance(version, int) or isinstance(version, bool) or version < 1):
        raise RegistryError("La version doit être un entier strictement positif.")
    history = store.history(source, document_id)
    selected = history[-1] if version is None else next(
        (item for item in history if item["version"] == version), None
    )
    if selected is None:
        raise RegistryError("Version du document introuvable.")
    digest = selected["sha256"]
    if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
        raise RegistryError("Empreinte du document invalide dans le registre.")
    original = store.objects / digest
    if original.is_symlink() or not original.is_file():
        raise RegistryError("Original archivé manquant ou non régulier.")
    # Hash and extract the exact same bytes, not a second read that may differ.
    data = original.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise RegistryError("L'empreinte de l'original archivé est incorrecte.")

    try:
        import pymupdf
    except ImportError as exc:
        raise RegistryError("Extraction PDF indisponible : installer l'option [pdf] de SIGMA.") from exc

    try:
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if not pdf.is_pdf:
                raise RegistryError("Le fichier archivé n'est pas un PDF.")
            if pdf.needs_pass:
                raise RegistryError("Le PDF est protégé par mot de passe ; extraction impossible.")
            if pdf.page_count == 0:
                raise RegistryError("Le PDF ne contient aucune page.")
            repaired = bool(pdf.is_repaired)
            pages = []
            for page in pdf:
                text = page.get_text("text", sort=False)
                pages.append({
                    "page": page.number + 1,
                    "text": text,
                    "status": "texte_extrait_non_valide" if text.strip() else "texte_absent_a_examiner",
                })
    except RegistryError:
        raise
    except (pymupdf.FileDataError, ValueError, RuntimeError) as exc:
        raise RegistryError("PDF illisible ou extraction impossible.") from exc

    missing = sum(page["status"] == "texte_absent_a_examiner" for page in pages)
    return {
        "schema_version": 1,
        "document": selected,
        "extraction": {
            "method": "pymupdf-text",
            "engine_version": pymupdf.__version__,
            "extracted_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            "status": "a_examiner" if missing or repaired else "extrait_non_valide",
            "ocr_used": False,
            "pdf_repaired_by_engine": repaired,
            "page_count": len(pages),
            "pages_without_text": missing,
        },
        "pages": pages,
    }
