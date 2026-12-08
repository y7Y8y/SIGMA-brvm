"""Fiction-free, non-persistent interactive design prototype; not a financial app."""
from __future__ import annotations

import argparse
import re
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .dashboard import DashboardHandler

_ASSETS = Path(__file__).parent / "mobile_assets"
_PAGES = {"accueil": "Accueil", "decisions": "Décisions", "portefeuille": "Portefeuille", "marche": "Marché"}
_ICONS = {
    "accueil": '<path d="m3 10 9-7 9 7v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M9 21v-7h6v7"/>',
    "decisions": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="m12 12 6-6m-2 0h2v2"/>',
    "portefeuille": '<rect x="3" y="6" width="18" height="14" rx="2"/><path d="M3 9V6a2 2 0 0 1 2-2h12M16 12h5v4h-5a2 2 0 1 1 0-4z"/>',
    "marche": '<path d="M3 20h18M6 16v-4m5 4V8m5 8v-5m4 5V5"/>',
    "document": '<path d="M6 3h8l4 4v13H6zM14 3v5h4M9 12h6M9 16h6"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "shield": '<path d="M12 3 20 6v5c0 5-3 8-8 10-5-2-8-5-8-10V6z"/><path d="M12 8v4m0 4h.01"/>',
}


def icon(name: str, cls: str = "icon") -> str:
    return f'<svg class="{cls}" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{_ICONS[name]}</svg>'


def logo() -> str:
    return '''<svg class="logo-mark" aria-hidden="true" viewBox="0 0 40 40" fill="none"><path fill="#D4AF37" d="M3 26h5v10H3zM12 21h5v15h-5zM21 15h5v21h-5zM30 9h5v27h-5z"/><path d="M4 19 13 13l6 3L34 4m-6 0h6v6" stroke="#D4AF37" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/></svg>'''


def nav(active: str) -> str:
    links = []
    for key, label in _PAGES.items():
        current = ' aria-current="page"' if key == active else ''
        css = ' is-current' if key == active else ''
        links.append(f'<a href="/?page={key}" class="nav-link{css}"{current}>{icon(key)}<span>{label}</span></a>')
    return '<nav class="bottom-nav" aria-label="Navigation principale"><div class="nav-inner">' + "".join(links) + '</div></nav>'


def status_card(title: str, text: str, symbol: str, tag: str = "À venir") -> str:
    return f'''<article class="status-card"><div class="status-icon">{icon(symbol)}</div><div class="status-copy">
      <div class="status-line"><h3>{title}</h3><span class="status-tag">{tag}</span></div><p>{text}</p></div></article>'''


def overview() -> str:
    return '''<div class="heading"><div class="eyebrow"><span class="gold-dot"></span> ESPACE PERSONNEL</div>
      <h1>Bonjour, bienvenue.</h1><p>Votre espace pour investir avec méthode.</p></div>
      <section class="hero-card" aria-labelledby="portfolio-heading"><div class="hero-top"><span>VOTRE PORTEFEUILLE</span><span class="hero-icon">''' + icon("portefeuille") + '''</span></div>
      <h2 id="portfolio-heading">Une vue claire de votre patrimoine.</h2><div class="hero-placeholder">—</div><p>Données de portefeuille non disponibles</p>
      <div class="hero-accent" aria-hidden="true"></div></section>
      <div class="section-title"><div><div class="eyebrow">VOTRE ESPACE DE TRAVAIL</div><h2>À examiner</h2></div><span class="section-hint">État actuel</span></div>
      <div class="status-list">''' + status_card("Décisions", "Les analyses et décisions ne sont pas encore disponibles.", "document") + status_card("Marché BRVM", "Les données de marché ne sont pas encore connectées.", "marche") + '''</div>
      <aside class="principle"><div class="principle-icon">''' + icon("shield") + '''</div><div><strong>Décider en connaissance de cause</strong><p>Sources, contexte et limites restent au cœur de chaque analyse.</p></div></aside>'''


_PAGE_TEXT = {
    "decisions": ("DÉCISIONS", "Décider, avec recul.", "Retrouvez ici les analyses à examiner et les décisions à suivre.",
                  "Aucune analyse disponible", "Le moteur de décision n’est pas encore développé. Aucune recommandation n’est produite.", "document"),
    "portefeuille": ("PATRIMOINE", "Votre portefeuille.", "Une vue d’ensemble de vos investissements et de leur évolution.",
                     "Portefeuille non disponible", "Le suivi des positions, transactions et performances n’est pas encore développé.", "portefeuille"),
    "marche": ("MARCHÉ BRVM", "Comprendre le marché.", "Explorez les entreprises et les informations du marché régional.",
               "Données non disponibles", "Les cours, indices et publications ne sont pas encore connectés.", "marche"),
}


def placeholder(page: str) -> str:
    eyebrow, title, intro, empty_title, empty_text, glyph = _PAGE_TEXT[page]
    return f'''<div class="heading page-heading"><div class="eyebrow"><span class="gold-dot"></span> {eyebrow}</div>
      <h1>{title}</h1><p>{intro}</p></div><section class="empty-card" aria-labelledby="empty-heading">
      <div class="empty-icon">{icon(glyph)}</div><span class="status-tag">Fonction à venir</span>
      <h2 id="empty-heading">{empty_title}</h2><p>{empty_text}</p></section>
      <aside class="principle"><div class="principle-icon">{icon("shield")}</div><div><strong>Rien n’est simulé</strong>
      <p>Cette maquette ne contient ni cours, ni performance, ni recommandation financière.</p></div></aside>'''


def render(page: str) -> str:
    content = overview() if page == "accueil" else placeholder(page)
    return f'''<!doctype html><html lang="fr"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
      <meta name="color-scheme" content="light dark"><title>{_PAGES[page]} · SIGMA BRVM</title>
      <link rel="stylesheet" href="/assets/mobile.css"></head><body><a class="skip" href="#contenu">Aller au contenu</a>
      <div class="app-shell"><header class="topbar"><a href="/?page=accueil" class="brand" aria-label="SIGMA BRVM, accueil">{logo()}<span>SIGMA <b>BRVM</b></span></a>
      <span class="prototype-label">MAQUETTE</span></header>
      <div class="prototype-notice">Prototype interactif · données non connectées</div>
      <main id="contenu" class="content">{content}<footer class="site-footer">SIGMA BRVM <span>·</span> Une étape à la fois</footer></main>{nav(page)}</div>
      </body></html>'''


class PrototypeServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], allowed_hosts: set[str]):
        self.allowed_hosts = {"localhost", "127.0.0.1", *allowed_hosts}
        super().__init__(address, PrototypeHandler)


class PrototypeHandler(DashboardHandler):
    server: PrototypeServer

    def _send_asset(self, path: Path, content_type: str, *, head: bool) -> None:
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _page(self, *, head: bool = False) -> None:
        if not self._host_allowed():
            self._error(403, "Hôte non autorisé.", head=head)
            return
        if len(self.path) > 2048:
            self._error(414, "Adresse trop longue.", head=head)
            return
        try:
            uri = urlsplit(self.path)
            if uri.scheme or uri.netloc or uri.fragment:
                self._error(404, "Page introuvable.", head=head)
                return
            assets = {"/assets/mobile.css": ("mobile.css", "text/css; charset=utf-8"),
                      "/assets/urbanist.woff2": ("urbanist-latin-wght-normal.woff2", "font/woff2")}
            if uri.path in assets and not uri.query:
                name, content_type = assets[uri.path]
                self._send_asset(_ASSETS / name, content_type, head=head)
                return
            if uri.path != "/":
                self._error(404, "Page introuvable.", head=head)
                return
            query = parse_qs(uri.query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
            if set(query) - {"page"} or len(query.get("page", ["accueil"])) != 1:
                self._error(400, "Paramètres invalides.", head=head)
                return
            page = query.get("page", ["accueil"])[0]
            if page not in _PAGES:
                self._error(404, "Page introuvable.", head=head)
                return
            self._send(200, render(page), head=head)
        except ValueError:
            self._error(400, "Paramètres invalides.", head=head)
        except OSError:
            self._error(500, "Ressource de la maquette indisponible.", head=head)

    def _send(self, status: int, content: str, *, head: bool = False) -> None:
        body = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        if not head:
            self.wfile.write(body)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Maquette mobile SIGMA BRVM, sans données réelles")
    parser.add_argument("--host", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--allow-host", action="append", default=[])
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Port invalide.")
    for host in args.allow_host:
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host) or ".." in host:
            parser.error("Chaque hôte doit être un nom exact sans port ni joker.")
    try:
        server = PrototypeServer((args.host, args.port), {h.lower() for h in args.allow_host})
        print(f"Maquette SIGMA BRVM (aucune donnée réelle) : http://{args.host}:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0
    except OSError as exc:
        parser.exit(1, f"Erreur : {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
