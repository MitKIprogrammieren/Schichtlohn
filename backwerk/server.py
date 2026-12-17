"""Backwerk – Generator für Lebkuchen-Anhänger als Web-App (Proxmox-NUC).

Holt die Oberfläche aus dem Schichtlohn-Repo (backwerk/index.html, über jsDelivr, fest auf den
neuesten Commit) und speichert die Anhänger in /daten/liste.json.
"""
import hashlib, json, os, re, shutil, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.environ.get("REPO", "MitKIprogrammieren/Schichtlohn")
DATEI = "backwerk/index.html"
PORT = int(os.environ.get("PORT", "8106"))
DATEN = os.environ.get("DATEN", "/daten")
CACHE = os.path.join(DATEN, "backwerk.html")
LISTE = os.path.join(DATEN, "liste.json")
VORLAGE = os.path.join(DATEN, "vorlage.3mf")  # Original-3MF des Nutzers – bleibt nur auf dem NUC
STAND = {"html": None, "sha": "", "zeit": 0}
CDN = os.path.join(DATEN, "cdn")  # Bibliotheken und Schriften einmal holen, danach aus dem Heimnetz ausliefern
TYPEN = {".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8", ".wasm": "application/wasm",
         ".woff": "font/woff", ".woff2": "font/woff2", ".json": "application/json", ".css": "text/css"}
CDN_SPERRE = threading.Lock()


def holen(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "backwerk-nuc", "Accept": "application/vnd.github.sha"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def aktualisieren():
    try:
        sha = holen(f"https://api.github.com/repos/{REPO}/commits/main").decode().strip()
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            sha = "main"
    except Exception:
        sha = "main"
    if sha != "main" and sha == STAND["sha"] and STAND["html"]:
        return
    try:
        html = holen(f"https://cdn.jsdelivr.net/gh/{REPO}@{sha}/{DATEI}", 30)
        if b"Backwerk" not in html:
            raise ValueError("unerwarteter Inhalt")
        STAND.update(html=html, sha=sha, zeit=time.time())
        try:
            with open(CACHE, "wb") as f:
                f.write(html)
        except OSError:
            pass
        print(f"Backwerk-Stand {sha[:7]} geladen ({len(html)} Bytes)", flush=True)
    except Exception as e:
        print("Aktualisieren fehlgeschlagen:", e, flush=True)


def schleife():
    while True:
        aktualisieren()
        time.sleep(600)


def cdn_datei(pfad):
    """Datei aus jsDelivr (nur feste Versionen) – einmal laden, dann vom NUC."""
    if ".." in pfad or not re.fullmatch(r"npm/(@[a-z0-9-]+/)?[a-z0-9.-]+@\d[\w.-]*/[\w@./+-]+", pfad, re.I):
        return None
    ziel = os.path.join(CDN, hashlib.sha1(pfad.encode()).hexdigest())
    if not os.path.exists(ziel):
        with CDN_SPERRE:
            if not os.path.exists(ziel):
                daten = holen("https://cdn.jsdelivr.net/" + pfad, 60)
                if len(daten) > 25 * 1024 * 1024:
                    return None
                os.makedirs(CDN, exist_ok=True)
                with open(ziel + ".tmp", "wb") as f:
                    f.write(daten)
                os.replace(ziel + ".tmp", ziel)
    with open(ziel, "rb") as f:
        return f.read()



class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def senden(self, code, body, typ="application/json; charset=utf-8", kopf=None, cache="no-store"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for k, v in (kopf or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0]
        pl = p.lower()
        if pl in ("/", "/index.html"):
            if not STAND["html"]:
                return self.senden(503, "Backwerk wird geladen – gleich neu laden.", "text/plain; charset=utf-8")
            return self.senden(200, STAND["html"], "text/html; charset=utf-8")
        if pl == "/gesund":
            return self.senden(200 if STAND["html"] else 503, json.dumps({"ok": bool(STAND["html"]), "stand": STAND["sha"][:7]}))
        if pl == "/api/vorlage":
            try:
                with open(VORLAGE, "rb") as f:
                    return self.senden(200, f.read(), "application/octet-stream")
            except OSError:
                return self.senden(404, '{"ok":false}')
        if pl == "/api/liste":
            try:
                with open(LISTE, "rb") as f:
                    return self.senden(200, f.read())
            except OSError:
                return self.senden(200, "{}")
        if p.startswith("/cdn/"):
            pfad = p[5:]
            try:
                daten = cdn_datei(pfad)
            except Exception as e:
                return self.senden(502, f"Bibliothek nicht ladbar: {e}", "text/plain; charset=utf-8")
            if daten is None:
                return self.senden(404, "nicht erlaubt", "text/plain; charset=utf-8")
            typ = TYPEN.get(os.path.splitext(pfad)[1].lower(), "application/octet-stream")
            return self.senden(200, daten, typ, cache="public, max-age=31536000, immutable")
        self.senden(404, '{"ok":false}')

    def do_PUT(self):
        pfad = self.path.split("?")[0]
        n = int(self.headers.get("Content-Length") or 0)
        if pfad == "/api/vorlage":
            if n > 60 * 1024 * 1024:
                return self.senden(413, '{"ok":false,"text":"zu groß"}')
            daten = self.rfile.read(n)
            if daten[:2] != b"PK":
                return self.senden(400, '{"ok":false,"text":"keine 3MF"}')
            with open(VORLAGE + ".tmp", "wb") as f:
                f.write(daten)
            os.replace(VORLAGE + ".tmp", VORLAGE)
            return self.senden(200, '{"ok":true}')
        if pfad != "/api/liste":
            return self.senden(404, '{"ok":false}')
        if n > 16 * 1024 * 1024:
            return self.senden(413, '{"ok":false,"text":"zu groß"}')
        daten = self.rfile.read(n)
        try:
            json.loads(daten)
        except ValueError:
            return self.senden(400, '{"ok":false}')
        tmp = LISTE + ".tmp"
        with open(tmp, "wb") as f:
            f.write(daten)
        os.replace(tmp, LISTE)
        self.senden(200, '{"ok":true}')


def _loeschen(self):
    if self.path.split("?")[0] == "/api/vorlage":
        try:
            os.remove(VORLAGE)
        except OSError:
            pass
        return self.senden(200, '{"ok":true}')
    self.senden(404, '{"ok":false}')


H.do_DELETE = _loeschen


if __name__ == "__main__":
    os.makedirs(DATEN, exist_ok=True)
    try:
        with open(CACHE, "rb") as f:
            STAND["html"] = f.read()
            print("Zwischenstand aus", CACHE, flush=True)
    except OSError:
        pass
    threading.Thread(target=schleife, daemon=True).start()
    print(f"Backwerk läuft auf Port {PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
