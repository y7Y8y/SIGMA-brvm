"""Small read-only local dashboard. No authentication: not an internet service."""
from __future__ import annotations

import argparse
import html
import re
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from typing import Any

from .issuer_view import issuer_view
from .issuers import list_issuers
from .store import DocumentStore, RegistryError


def _e(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _demo_data() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    # Deliberately fictional, in memory, and never represented as extracted evidence.
    def issuer(key: str, name: str, doc: str) -> dict[str, Any]:
        return {"id": key, "local_key": key, "version": 1, "issuer_sha256": "fictif",
                "issuer": {"name": name, "source": "Exemple fictif", "document_id": doc,
                           "document_version": 1, "page": 1, "quote": f"{name} — identité fictive",
                           "original_sha256": "fictif", "extraction_id": "fictif", "extraction_sha256": "fictif",
                           "status": "a_verifier", "listing_status": "non_evalue"}}
    def entry(key: str, label: str, raw: str, unit: str, year: str, status: str, value: str,
              reason: str = "") -> dict[str, Any]:
        return {"link": {"id": key, "current_status": status, "link_sha256": "fictif",
                         "link": {"issuer_version": 1, "status": "a_verifier"},
                         "invalidation": {"invalidation": {"reason": reason}} if reason else None},
                "observation": {"id": key, "source": "Exemple fictif", "document_id": "rapport-exemple",
                                "document_version": 1, "original_sha256": "fictif", "extraction_sha256": "fictif",
                                "observation": {"extraction_id": "fictif", "label": label, "raw_value": raw, "unit_text": unit,
                                                "period_text": year, "scope_text": None, "page": 2,
                                                "quote": f"{label} : {raw} {unit} — {year}"}},
                "normalizations": [{"id": f"norm-{key}", "normalization": {"decimal_text": value,
                                    "decimal_separator": "aucun", "group_separator": "espace",
                                    "status": "a_verifier"}}]}
    first = issuer("exemple-a", "PALMERA EXEMPLE", "identite-exemple")
    second = issuer("exemple-b", "AZUR EXEMPLE", "identite-azur")
    return [first, second], {
        "exemple-a": {"issuer_key": first["local_key"], "issuer_versions": [first], "links": [
            entry("lien-fictif-1", "Chiffre d'affaires", "8 450", "millions FCFA", "2025", "a_verifier", "8450"),
            entry("lien-fictif-2", "Résultat net", "620", "millions FCFA", "2025", "a_verifier", "620"),
            entry("lien-fictif-3", "Dette", "0", "millions FCFA", "2024", "invalide", "0", "Attribution fictive à revoir")],
            "financial_validation": "non_evaluee", "generated_at": "Données fictives"},
        "exemple-b": {"issuer_key": second["local_key"], "issuer_versions": [second], "links": [],
                       "financial_validation": "non_evaluee", "generated_at": "Données fictives"},
    }


def _query_url(key: str) -> str:
    return "/?" + urlencode({"issuer": key})


def _text(value: Any, missing: str = "Non renseigné") -> str:
    return _e(missing if value is None else value)


def _render_issuer(item: dict[str, Any], selected: str | None) -> str:
    key, name = item["local_key"], item["issuer"]["name"]
    active = " active" if key == selected else ""
    return (f'<a class="issuer-item{active}" href="{_e(_query_url(key))}">'
            f'<span class="issuer-avatar">{_e(name[:1].upper())}</span>'
            f'<span class="issuer-label"><strong>{_e(name)}</strong><small>{_e(key)} · v{_e(item["version"])}</small></span>'
            '<span class="chevron">›</span></a>')


def _render_link(entry: dict[str, Any], versions: dict[int, dict[str, Any]]) -> str:
    record, obs = entry["link"], entry["observation"]
    value = obs["observation"]
    link = record["link"]
    invalid = record["current_status"] == "invalide"
    status_class = "red" if invalid else "amber"
    status_label = "Invalidé" if invalid else "À vérifier"
    identity = versions[link["issuer_version"]]["issuer"]
    normalizations = entry["normalizations"]
    if normalizations:
        interpretations = "".join(
            f'<li><span class="mono">{_e(n["normalization"]["decimal_text"])}</span>'
            f'<span>Décimal : {_e(n["normalization"]["decimal_separator"])} · '
            f'groupement : {_e(n["normalization"]["group_separator"])}</span>'
            '<span class="micro-status">À vérifier</span></li>' for n in normalizations)
        norm_html = f'<ul class="normalizations">{interpretations}</ul>'
    else:
        norm_html = '<p class="muted small">Aucune normalisation enregistrée. Ce n’est pas une valeur nulle.</p>'
    event = record.get("invalidation")
    reason = (f'<div class="invalidation"><strong>Motif d’invalidation</strong><br>'
              f'{_e(event["invalidation"]["reason"])}</div>') if event else ""
    return f'''<article class="observation-card">
      <div class="card-head"><div><div class="eyebrow">OBSERVATION LIÉE · ÉMETTEUR V{_e(link["issuer_version"])}</div>
        <h3>{_e(value["label"])}</h3></div><span class="badge {status_class}"><span class="dot"></span>{status_label}</span></div>
      {reason}
      <div class="value-row"><div><span class="field-label">VALEUR TEXTUELLE</span>
        <div class="raw-value">{_e(value["raw_value"])} <span>{_text(value["unit_text"], "Unité non renseignée")}</span></div></div>
        <div class="value-meta"><span><b>Période</b> {_text(value["period_text"])}</span><span><b>Périmètre</b> {_text(value["scope_text"])}</span></div></div>
      <div class="source-box"><div class="source-title"><span class="source-icon">▤</span> SOURCE DE L’OBSERVATION</div>
        <div class="source-line">{_e(obs["source"])} <span> / </span> {_e(obs["document_id"])} <span>·</span> version {_e(obs["document_version"])} <span>·</span> page {_e(value["page"])}</div>
        <blockquote>« {_e(value["quote"])} »</blockquote></div>
      <details><summary>Provenance et interprétations <span>↗</span></summary><div class="detail-body">
        <p><b>Identité utilisée :</b> {_e(identity["name"])} · {_e(identity["source"])} / {_e(identity["document_id"])} · version {_e(identity["document_version"])} · page {_e(identity["page"])}</p>
        <p><b>Citation identité :</b> « {_e(identity["quote"])} »</p>
        <p class="break"><b>Original de l’identité (SHA-256) :</b> {_e(identity["original_sha256"])}</p>
        <p class="break"><b>Extraction de l’identité :</b> {_e(identity["extraction_id"])} · SHA-256 {_e(identity["extraction_sha256"])}</p>
        <p class="break"><b>Original de l’observation (SHA-256) :</b> {_e(obs["original_sha256"])}</p>
        <p class="break"><b>Extraction de l’observation :</b> {_e(value["extraction_id"])} · SHA-256 {_e(obs["extraction_sha256"])}</p>
        <p class="break"><b>Empreinte du lien :</b> {_e(record["link_sha256"])}</p>
        <p class="field-label">NORMALISATIONS ENREGISTRÉES</p>{norm_html}
      </div></details></article>'''


def _render_page(issuers: list[dict[str, Any]], view: dict[str, Any] | None, *, demo: bool) -> str:
    selected = view["issuer_key"] if view else None
    sidebar = "".join(_render_issuer(item, selected) for item in issuers)
    if not sidebar:
        sidebar = '<p class="sidebar-empty">Aucun émetteur candidat enregistré.</p>'
    demo_note = ('<div class="demo-banner"><strong>MODE DÉMONSTRATION</strong> · Données entièrement fictives, '
                 'non enregistrées et sans lien avec la BRVM.</div>') if demo else ""
    if view is None:
        content = '''<div class="empty-state"><div class="empty-icon">▧</div><h2>Votre espace de recherche</h2>
          <p>Sélectionnez un émetteur candidat pour explorer ses observations et leurs sources.</p>
          <p class="small">Le registre est vide ? Ajoutez d’abord un émetteur depuis la ligne de commande.</p></div>'''
    else:
        versions = {item["version"]: item for item in view["issuer_versions"]}
        latest = view["issuer_versions"][-1]
        links = view["links"]
        pending = sum(item["link"]["current_status"] == "a_verifier" for item in links)
        invalid = sum(item["link"]["current_status"] == "invalide" for item in links)
        cards = "".join(_render_link(item, versions) for item in links)
        if not cards:
            cards = '<div class="no-links"><div class="empty-icon">▧</div><h3>Aucune observation liée</h3><p>Il n’y a pas encore de lien enregistré pour cet émetteur. Cela ne signifie pas que ses données sont nulles.</p></div>'
        version_details = "".join(f'<li><b>Version {_e(v["version"])}</b> · {_e(v["issuer"]["name"])} '
                                  f'· {_e(v["issuer"]["source"])} / {_e(v["issuer"]["document_id"])} '
                                  f'· document v{_e(v["issuer"]["document_version"])} · page {_e(v["issuer"]["page"])}</li>'
                                  for v in view["issuer_versions"])
        content = f'''<div class="breadcrumbs">ESPACE DE RECHERCHE <span>/</span> ÉMETTEUR CANDIDAT</div>
          <div class="hero"><div><div class="hero-kicker"><span class="dot"></span> RÉFÉRENTIEL ÉMETTEURS</div>
          <h1>{_e(latest["issuer"]["name"])}</h1><p>Clé locale <span class="mono">{_e(view["issuer_key"])}</span> <span class="divider">·</span> Dernière version enregistrée {_e(latest["version"])}</p></div>
          <span class="badge outline">Identité à vérifier</span></div>
          <div class="disclaimer"><span class="info">i</span><div><strong>Une vue de travail, pas une validation.</strong>
          Ces données et rattachements sont des candidats à examiner. Aucune recommandation financière n’est produite.</div></div>
          <div class="metrics"><div class="metric"><span>LIENS ENREGISTRÉS</span><strong>{len(links):02d}</strong><small>Toutes versions confondues</small></div>
          <div class="metric"><span>À VÉRIFIER</span><strong>{pending:02d}</strong><small>Attributions non validées</small></div>
          <div class="metric"><span>INVALIDÉS</span><strong>{invalid:02d}</strong><small>Conservés dans l’historique</small></div></div>
          <div class="section-head"><div><div class="eyebrow">DONNÉES RATTACHÉES</div><h2>Observations &amp; sources</h2>
            <p>Toutes les versions d’identité · liens invalidés inclus</p></div><span class="count">{len(links)} lien(s)</span></div>
          <div class="cards">{cards}</div>
          <details class="history"><summary>Historique des identités <span>↗</span></summary><ul>{version_details}</ul></details>
          <div class="footnote">Vue ponctuelle · l’original n’est pas revérifié ici · les diagnostics ne sont pas inclus</div>'''
    return f'''<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>SIGMA BRVM · Espace de recherche</title><style>{_CSS}</style></head><body>
    <div class="shell"><aside class="sidebar"><a class="brand" href="/"><span class="brandmark">Σ</span><span>SIGMA <em>BRVM</em><small>ESPACE PERSONNEL</small></span></a>
    <div class="side-section"><div class="side-caption">ESPACE DE TRAVAIL</div><a href="/" class="nav-current"><span>◫</span> Espace de recherche <i>↗</i></a></div>
    <div class="side-section"><div class="side-caption row"><span>ÉMETTEURS CANDIDATS</span><span>{len(issuers):02d}</span></div>{sidebar}</div>
    <div class="sidebar-bottom"><span class="side-dot"></span><div><strong>Consultation seule</strong><small>Aucune modification possible</small></div></div></aside>
    <main><div class="topbar"><span>RECHERCHE <b>/</b> DOCUMENTATION</span><div><span class="top-dot"></span> REGISTRE LOCAL <span class="top-tag">LECTURE SEULE</span></div></div>
    {demo_note}<div class="main-inner">{content}</div></main></div></body></html>'''


_CSS = r'''
*{box-sizing:border-box}body{margin:0;color:#182923;background:#f5f7f4;font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}.shell{min-height:100vh;display:flex}.sidebar{width:252px;background:#102a25;color:#d6e2dd;display:flex;flex-direction:column;position:fixed;inset:0 auto 0 0;padding:32px 18px 22px;overflow:auto}.brand{display:flex;align-items:center;gap:11px;color:#fff;text-decoration:none;font-weight:800;letter-spacing:.9px;font-size:18px;padding:0 8px 34px}.brand em{font-style:normal;color:#a2bcb1;font-weight:400}.brand small{display:block;font-size:9px;font-weight:600;letter-spacing:1.8px;color:#84a396;margin-top:1px}.brandmark{display:grid;place-items:center;width:37px;height:37px;color:#0f3027;background:#b4e4c9;border-radius:10px;font-family:Georgia,serif;font-size:24px}.side-section{border-top:1px solid #29423c;padding-top:24px;margin-bottom:24px}.side-caption{font-size:10px;letter-spacing:1.15px;font-weight:700;color:#7f9a8d;margin:0 9px 13px}.row{display:flex;justify-content:space-between}.nav-current{color:#d8efe3;text-decoration:none;display:flex;gap:12px;align-items:center;padding:11px 12px;background:#25433a;border-radius:7px;font-weight:600;font-size:13px}.nav-current span{font-size:20px;color:#b7dac7}.nav-current i{margin-left:auto;font-style:normal;color:#91af9f}.issuer-item{color:#c6d6ce;text-decoration:none;display:flex;align-items:center;gap:10px;padding:10px 9px;border-radius:8px;margin:3px 0}.issuer-item:hover,.issuer-item.active{background:#29473d;color:#fff}.issuer-avatar{width:31px;height:31px;border-radius:8px;background:#38574c;color:#d9eee1;display:grid;place-items:center;font-weight:700}.issuer-label{min-width:0;flex:1}.issuer-label strong,.issuer-label small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.issuer-label strong{font-size:12px}.issuer-label small{font-size:10px;color:#98b0a4;margin-top:2px}.chevron{font-size:20px;color:#8ca99b}.sidebar-empty{color:#9db4a9;font-size:12px;padding:0 10px}.sidebar-bottom{margin-top:auto;display:flex;gap:10px;border-top:1px solid #29423c;padding:20px 8px 0}.sidebar-bottom strong,.sidebar-bottom small{display:block}.sidebar-bottom strong{font-size:11px}.sidebar-bottom small{font-size:10px;color:#88a598}.side-dot,.top-dot{width:7px;height:7px;border-radius:50%;background:#7fd5a8;margin-top:5px}.top-dot{display:inline-block;margin:0 6px 1px 0}main{margin-left:252px;min-width:0;width:calc(100% - 252px)}.topbar{height:64px;border-bottom:1px solid #e5ebe6;background:#fff;display:flex;justify-content:space-between;align-items:center;padding:0 54px;color:#86958c;letter-spacing:1.2px;font-size:10px;font-weight:700}.topbar b{margin:0 10px;color:#c8d2cc}.top-tag{background:#f0f4f1;border:1px solid #e1e9e3;border-radius:5px;padding:5px 8px;margin-left:12px;color:#73877a;font-size:9px}.demo-banner{background:#fff1d2;color:#76521b;padding:11px 54px;font-size:12px;border-bottom:1px solid #f2ddae}.main-inner{max-width:1310px;margin:auto;padding:38px 54px 80px}.breadcrumbs{font-size:10px;letter-spacing:1.2px;font-weight:700;color:#91a096}.breadcrumbs span{padding:0 10px;color:#c7d2ca}.hero{display:flex;justify-content:space-between;gap:20px;align-items:center;padding:31px 0 26px}.hero-kicker,.eyebrow{font-size:10px;letter-spacing:1.3px;font-weight:800;color:#678376}.hero-kicker .dot{background:#66aa83;margin-right:7px}h1{font-family:Georgia,serif;font-weight:500;letter-spacing:-1.1px;font-size:40px;line-height:1.12;margin:10px 0}h2{font-family:Georgia,serif;font-size:27px;font-weight:500;letter-spacing:-.5px;margin:4px 0}h3{margin:5px 0 0;font-size:18px;font-weight:650}p{margin:0}.hero p,.section-head p{color:#86968a;font-size:12px}.mono{font-family:ui-monospace,SFMono-Regular,Consolas,monospace}.divider{padding:0 9px}.badge{display:inline-flex;align-items:center;gap:7px;border-radius:50px;white-space:nowrap;padding:6px 10px;font-size:11px;font-weight:700}.outline{background:#eef5ef;color:#517c60;border:1px solid #d5e8d9}.amber{background:#fff5df;color:#947025}.red{background:#fcedea;color:#a25348}.dot{display:inline-block;width:7px;height:7px;background:currentColor;border-radius:50%}.disclaimer{border:1px solid #d6e8db;background:#edf6ef;color:#567161;border-radius:8px;padding:14px 17px;display:flex;gap:12px;font-size:12px}.disclaimer strong{color:#2f5941}.info{border:1px solid #88ad93;width:18px;height:18px;border-radius:50%;display:grid;place-items:center;font-family:Georgia,serif;font-weight:bold;flex-shrink:0}.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:24px 0 45px}.metric{background:#fff;border:1px solid #e2eae3;border-radius:9px;padding:19px 21px}.metric>span,.field-label{font-size:10px;font-weight:800;letter-spacing:1px;color:#8b9b90;display:block}.metric strong{font-family:Georgia,serif;display:block;color:#204a35;font-size:30px;font-weight:500;line-height:1.3;margin:8px 0 2px}.metric small{font-size:11px;color:#a0aea3}.section-head{display:flex;align-items:end;justify-content:space-between;margin-bottom:18px}.section-head h2{margin:5px 0 3px}.count{font-size:11px;color:#71867a;background:#eaf1eb;padding:5px 10px;border-radius:30px}.cards{display:grid;gap:14px}.observation-card{background:#fff;border:1px solid #e1e9e2;border-radius:10px;padding:22px 24px;box-shadow:0 2px 5px #243c2d05}.card-head{display:flex;justify-content:space-between;gap:10px;align-items:flex-start}.value-row{display:flex;justify-content:space-between;gap:20px;align-items:end;padding:20px 0}.raw-value{font-family:Georgia,serif;font-size:27px;color:#21432f;margin-top:4px;overflow-wrap:anywhere}.raw-value span{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-size:12px;color:#86968a}.value-meta{display:flex;gap:24px;color:#74877b;font-size:11px}.value-meta span{display:block}.value-meta b{display:block;color:#a0aea4;font-size:10px;margin-bottom:4px}.source-box{background:#f7f9f6;border:1px solid #edf1ec;border-radius:7px;padding:13px 15px}.source-title{font-size:9px;font-weight:800;letter-spacing:1px;color:#7c9182}.source-icon{font-size:15px;margin-right:5px;color:#6d9279}.source-line{font-size:12px;font-weight:600;color:#4d6858;margin-top:5px;overflow-wrap:anywhere}.source-line span{color:#b0beb3;padding:0 3px}blockquote{margin:8px 0 0;padding:0;color:#849187;font-size:12px;font-style:italic;overflow-wrap:anywhere}details{border-top:1px solid #edf1ed;margin-top:17px;padding-top:14px}summary{cursor:pointer;color:#62816d;font-size:11px;font-weight:700;list-style:none}summary::-webkit-details-marker{display:none}summary span{float:right}.detail-body{padding:14px 0 0;color:#718176;font-size:12px}.detail-body p{margin:0 0 9px;overflow-wrap:anywhere}.break{overflow-wrap:anywhere}.normalizations{list-style:none;padding:0;margin:10px 0 0}.normalizations li{display:flex;gap:14px;align-items:center;padding:8px 0;border-top:1px solid #f1f4f1}.normalizations li>span:nth-child(2){color:#8d9d91}.micro-status{margin-left:auto;color:#947025}.invalidation{background:#fdf3f1;border-radius:6px;padding:10px 12px;color:#9b5d52;font-size:12px;margin-top:16px;overflow-wrap:anywhere}.history{margin-top:20px;padding:16px 20px;border:1px solid #e1e9e2;background:#fff;border-radius:8px}.history ul{color:#738379;font-size:12px;line-height:2;overflow-wrap:anywhere}.footnote{color:#9ba99e;font-size:11px;margin-top:24px}.empty-state,.no-links{text-align:center;color:#809186;background:#fff;border:1px solid #e1e9e2;border-radius:10px;padding:65px 22px}.empty-state{margin-top:80px}.empty-state h2,.no-links h3{color:#284a37}.empty-state p,.no-links p{max-width:430px;margin:10px auto}.small{font-size:12px}.empty-icon{font-size:26px;color:#7aa58a}.muted{color:#91a096}.no-links{padding:35px 20px}
@media(max-width:900px){.sidebar{width:205px}.main-inner{padding:30px}.topbar{padding:0 30px}main{margin-left:205px;width:calc(100% - 205px)}.value-meta{gap:10px}.demo-banner{padding:11px 30px}}@media(max-width:650px){.shell{display:block}.sidebar{position:relative;width:100%;padding:17px}.brand{padding:0 0 17px}.side-section{padding-top:12px;margin-bottom:10px}.sidebar-bottom{display:none}.issuer-item{display:inline-flex;max-width:48%;vertical-align:top}.issuer-label strong{max-width:110px}.nav-current{padding:8px}.topbar{height:48px;padding:0 18px;font-size:9px}.topbar>div{display:none}main{margin:0;width:100%}.main-inner{padding:25px 18px}.demo-banner{padding:10px 18px}.hero{align-items:flex-start;flex-direction:column}h1{font-size:32px}.metrics{gap:8px;margin-bottom:34px}.metric{padding:12px}.metric>span{font-size:9px}.metric strong{font-size:24px}.value-row{align-items:start;flex-direction:column}.observation-card{padding:18px}.value-meta{gap:30px}.normalizations li{flex-wrap:wrap}.section-head{align-items:start}}
'''


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], *, storage: Path | None,
                 allowed_hosts: set[str]):
        self.storage = storage
        self.allowed_hosts = {"localhost", "127.0.0.1", *allowed_hosts}
        if storage is not None:
            # Fail at startup without creating or migrating a registry.
            DocumentStore(storage, read_only=True)
        super().__init__(address, DashboardHandler)


class DashboardHandler(BaseHTTPRequestHandler):
    server: DashboardServer

    def log_message(self, format: str, *args: Any) -> None:
        # Paths include local keys; don't copy them to access logs.
        pass

    def _send(self, status: int, content: str, *, head: bool = False) -> None:
        body = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        # No scripts, network resources, or navigation to remote forms. No frame
        # restriction here: a deliberately exposed demo may be previewed in Arena.
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _error(self, code: int, message: str, *, head: bool = False) -> None:
        self._send(code, f'<!doctype html><html lang="fr"><meta charset="utf-8"><title>Erreur</title>'
                         f'<h1>Consultation impossible</h1><p>{_e(message)}</p></html>', head=head)

    def _host_allowed(self) -> bool:
        raw = self.headers.get("Host", "")
        if not raw or any(c in raw for c in "/\\@?# \t\r\n"):
            return False
        try:
            parsed = urlsplit("//" + raw)
            # Access port to reject malformed ports and permit only authority syntax.
            _ = parsed.port
            return (parsed.hostname in self.server.allowed_hosts and not parsed.path and
                    not parsed.query and not parsed.fragment)
        except ValueError:
            return False

    def _page(self, *, head: bool = False) -> None:
        if not self._host_allowed():
            self._error(403, "Hôte non autorisé.", head=head)
            return
        if len(self.path) > 8192:
            self._error(414, "Adresse trop longue.", head=head)
            return
        try:
            parsed = urlsplit(self.path)
            if parsed.scheme or parsed.netloc or parsed.path != "/" or parsed.fragment:
                self._error(404, "Page introuvable.", head=head)
                return
            query = parse_qs(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=4)
            if set(query) - {"issuer"} or ("issuer" in query and (len(query["issuer"]) != 1 or not query["issuer"][0].strip())):
                self._error(400, "Paramètres invalides.", head=head)
                return
            key = query.get("issuer", [None])[0]
            if self.server.storage is None:
                issuers, views = _demo_data()
            else:
                store = DocumentStore(self.server.storage, read_only=True)
                issuers, views = list_issuers(store), None
            if key is None and issuers:
                key = issuers[0]["local_key"]
            if key is not None and not any(item["local_key"] == key for item in issuers):
                self._error(404, "Émetteur introuvable.", head=head)
                return
            view = (views[key] if views is not None else issuer_view(store, key)) if key is not None else None
            self._send(200, _render_page(issuers, view, demo=views is not None), head=head)
        except ValueError:
            self._error(400, "Paramètres invalides.", head=head)
        except (RegistryError, sqlite3.Error, OSError):
            # Avoid leaking storage paths or raw database errors to a browser.
            self._error(500, "Registre illisible ou incohérent. Vérifiez son intégrité et son schéma.", head=head)

    def do_GET(self) -> None:
        self._page()

    def do_HEAD(self) -> None:
        self._page(head=True)

    def do_POST(self) -> None:
        self._error(405, "Cette interface est en lecture seule.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tableau de bord local SIGMA BRVM en lecture seule")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Afficher uniquement des données fictives en mémoire")
    mode.add_argument("--storage", type=Path, help="Répertoire du registre local (défaut : .sigma-data)")
    parser.add_argument("--host", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--allow-host", action="append", default=[], help="Nom d'hôte exact supplémentaire autorisé")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Le port doit être compris entre 1 et 65535.")
    if args.host == "0.0.0.0" and not args.demo:
        parser.error("L'écoute réseau est réservée au mode --demo ; un registre réel est strictement local.")
    hosts = set()
    for host in args.allow_host:
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host) or ".." in host:
            parser.error("Chaque --allow-host doit être un nom d'hôte exact, sans port ni caractère générique.")
        hosts.add(host.lower())
    try:
        storage = None if args.demo else (args.storage or Path(".sigma-data"))
        server = DashboardServer((args.host, args.port), storage=storage, allowed_hosts=hosts)
        print(f"Tableau de bord {'fictif' if args.demo else 'local'} : http://{args.host}:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    except (RegistryError, OSError, sqlite3.Error) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
