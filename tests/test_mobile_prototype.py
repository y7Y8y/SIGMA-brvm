import http.client
import subprocess
import sys
import threading
from contextlib import contextmanager
from html.parser import HTMLParser

from sigma_documents.mobile_prototype import PrototypeServer, _PAGES


@contextmanager
def server():
    instance = PrototypeServer(("127.0.0.1", 0), {"preview.example"})
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    try:
        yield instance.server_address[1]
    finally:
        instance.shutdown()
        thread.join()
        instance.server_close()


def request(port, path="/", method="GET", host="localhost"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, headers={"Host": host})
    res = conn.getresponse()
    data = res.read()
    result = res.status, dict(res.getheaders()), data
    conn.close()
    return result


class Structure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.navs = []
        self.current_nav = None
        self.heading_levels = []
        self.links = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "nav":
            self.current_nav = []
            self.navs.append(self.current_nav)
        if tag == "a":
            self.links.append(attrs)
            if self.current_nav is not None:
                self.current_nav.append(attrs)
        if tag in ("h1", "h2", "h3"):
            self.heading_levels.append(tag)
    def handle_endtag(self, tag):
        if tag == "nav":
            self.current_nav = None


def test_each_screen_has_one_navigation_and_no_misleading_data():
    with server() as port:
        for page in _PAGES:
            status, headers, body = request(port, f"/?page={page}")
            text = body.decode("utf-8")
            assert status == 200
            assert 'lang="fr"' in text and "MAQUETTE" in text and "données non connectées" in text
            assert 'id="contenu"' in text
            assert "<script" not in text
            assert "Achat recommandé" not in text and "FCFA" not in text and "298,57" not in text
            structure = Structure()
            structure.feed(text)
            assert len(structure.navs) == 1
            nav = structure.navs[0]
            assert len(nav) == 4 and [x["href"] for x in nav] == [f"/?page={p}" for p in _PAGES]
            assert [x["href"] for x in nav if x.get("aria-current") == "page"] == [f"/?page={page}"]
            assert structure.heading_levels.count("h1") == 1
            assert all("onclick" not in item for item in structure.links)
            assert headers["Cache-Control"] == "no-store"
            assert "default-src 'none'" in headers["Content-Security-Policy"]
            assert "font-src 'self'" in headers["Content-Security-Policy"]
            assert "frame-ancestors" not in headers["Content-Security-Policy"]


def test_home_and_other_screens_are_honest_about_missing_features():
    with server() as port:
        home = request(port)[2].decode()
        assert "Données de portefeuille non disponibles" in home
        assert "Les données de marché ne sont pas encore connectées" in home
        assert "Les analyses et décisions ne sont pas encore disponibles" in home
        assert "—" in home
        for page in ("decisions", "portefeuille", "marche"):
            body = request(port, f"/?page={page}")[2].decode()
            assert "Fonction à venir" in body and "Rien n’est simulé" in body


def test_local_assets_security_and_requests():
    with server() as port:
        status, headers, css = request(port, "/assets/mobile.css")
        assert status == 200 and headers["Content-Type"].startswith("text/css")
        assert b"prefers-color-scheme:dark" in css and b"env(safe-area-inset-bottom)" in css
        assert b"focus-visible" in css and b"font-display:swap" in css
        status, headers, font = request(port, "/assets/urbanist.woff2")
        assert status == 200 and headers["Content-Type"] == "font/woff2" and font[:4] == b"wOF2"
        assert request(port, host="preview.example")[0] == 200
        assert request(port, host="evil.example")[0] == 403
        assert request(port, host="localhost.evil.example")[0] == 403
        assert request(port, "/?page=accueil&page=marche")[0] == 400
        assert request(port, "/?unexpected=x")[0] == 400
        assert request(port, "/?page=unknown")[0] == 404
        assert request(port, "/assets/../../dashboard.py")[0] == 404
        assert request(port, "/", method="POST")[0] == 405
        status, headers, data = request(port, "/", method="HEAD")
        assert status == 200 and not data and int(headers["Content-Length"]) > 0
        status, headers, data = request(port, "/assets/urbanist.woff2", method="HEAD")
        assert status == 200 and not data and int(headers["Content-Length"]) > 0


def test_cli_invalid_arguments_do_not_start():
    base = [sys.executable, "-m", "sigma_documents.mobile_prototype"]
    assert subprocess.run(base + ["--allow-host", "*.example.com"], capture_output=True).returncode != 0
    assert subprocess.run(base + ["--port", "0"], capture_output=True).returncode != 0
    assert subprocess.run(base + ["--storage", "any"], capture_output=True).returncode != 0


def test_selected_text_color_contrasts():
    # Explicit sample pairs only, not an accessibility certification.
    def luminance(value):
        channels = [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return sum(a * b for a, b in zip(linear, (0.2126, 0.7152, 0.0722)))
    pairs = [("62718a", "f3f5f9"), ("53657d", "ffffff"), ("5b6780", "f0f3f8"),
             ("1d55c0", "ffffff"), ("85610c", "ffffff"), ("b2bfd1", "0c1728"),
             ("a4c0ff", "14233b"), ("dccba0", "29271f")]
    for foreground, background in pairs:
        a, b = luminance(foreground), luminance(background)
        assert (max(a, b) + 0.05) / (min(a, b) + 0.05) >= 4.5
