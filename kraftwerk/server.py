"""Kraftwerk – Träger und Schrauben nachrechnen (Web-App auf dem Proxmox-NUC).

Holt die Oberfläche aus dem Schichtlohn-Repo (kraftwerk/index.html, über jsDelivr, fest auf den neuesten
Commit), prüft alle 10 Minuten auf einen neuen Stand und speichert die Rechnungen in /daten/projekte.json.
"""
import json, os, re, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.environ.get("REPO", "MitKIprogrammieren/Schichtlohn")
DATEI = "kraftwerk/index.html"
PORT = int(os.environ.get("PORT", "8074"))
DATEN = os.environ.get("DATEN", "/daten")
CACHE = os.path.join(DATEN, "kraftwerk.html")
PROJEKTE = os.path.join(DATEN, "projekte.json")
STAND = {"html": None, "sha": "", "zeit": 0}
SPERRE = threading.Lock()


def holen(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "kraftwerk-nuc", "Accept": "application/vnd.github.sha"})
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
        if b"Kraftwerk" not in html:
            raise ValueError("unerwarteter Inhalt")
        STAND.update(html=html, sha=sha, zeit=time.time())
        try:
            with open(CACHE, "wb") as f:
                f.write(html)
        except OSError:
            pass
        print(f"Kraftwerk-Stand {sha[:7]} geladen ({len(html)} Bytes)", flush=True)
    except Exception as e:
        print("Aktualisieren fehlgeschlagen:", e, flush=True)


def schleife():
    while True:
        aktualisieren()
        time.sleep(600)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def senden(self, code, body, typ="application/json; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0].lower()
        if p in ("/", "/index.html"):
            if not STAND["html"]:
                return self.senden(503, "Kraftwerk wird geladen – gleich neu laden.", "text/plain; charset=utf-8")
            return self.senden(200, STAND["html"], "text/html; charset=utf-8")
        if p == "/gesund":
            return self.senden(200 if STAND["html"] else 503, json.dumps({"ok": bool(STAND["html"]), "stand": STAND["sha"][:7]}))
        if p == "/api/projekte":
            try:
                with open(PROJEKTE, "rb") as f:
                    return self.senden(200, f.read())
            except OSError:
                return self.senden(200, '{"projekte":[]}')
        self.senden(404, '{"ok":false}')

    def do_PUT(self):
        if self.path.split("?")[0].lower() != "/api/projekte":
            return self.senden(404, '{"ok":false}')
        n = int(self.headers.get("Content-Length") or 0)
        if n > 8 * 1024 * 1024:
            return self.senden(413, '{"ok":false,"text":"zu groß"}')
        daten = self.rfile.read(n)
        try:
            d = json.loads(daten)
            if not isinstance(d, dict) or not isinstance(d.get("projekte"), list):
                raise ValueError
        except ValueError:
            return self.senden(400, '{"ok":false}')
        with SPERRE:
            tmp = PROJEKTE + ".tmp"
            with open(tmp, "wb") as f:
                f.write(daten)
            os.replace(tmp, PROJEKTE)
        self.senden(200, '{"ok":true}')


if __name__ == "__main__":
    os.makedirs(DATEN, exist_ok=True)
    try:
        with open(CACHE, "rb") as f:
            STAND["html"] = f.read()
            print("Zwischenstand aus", CACHE, flush=True)
    except OSError:
        pass
    threading.Thread(target=schleife, daemon=True).start()
    print(f"Kraftwerk läuft auf Port {PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
