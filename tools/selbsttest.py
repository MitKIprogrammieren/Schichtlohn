#!/usr/bin/env python3
"""Selbsttest für SchichtLohn – vor jedem Hochladen laufen lassen (und automatisch auf GitHub).

Startet den Server mit einer leeren Testdatenbank, prüft die wichtigsten Schnittstellen und lädt die App
in einem unsichtbaren Browser (falls Playwright da ist). Jeder JavaScript-Fehler beim Laden lässt den Test scheitern.

  python3 tools/selbsttest.py            alles
  python3 tools/selbsttest.py --ohne-browser
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HIER = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HIER)
FEHLER = []


def frei():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def anfrage(basis, methode, pfad, rumpf=None):
    daten = None if rumpf is None else json.dumps(rumpf).encode()
    r = urllib.request.Request(basis + pfad, data=daten, method=methode, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=20) as a:
            roh = a.read()
            return a.status, (json.loads(roh) if roh[:1] in (b"{", b"[") else roh)
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300]


def pruefe(name, bedingung, info=""):
    print(("  ok    " if bedingung else "  FEHLER ") + name + ("" if bedingung else f"  → {info}"))
    if not bedingung:
        FEHLER.append(name)


def dockerfile_pruefen():
    """Jede Python-Datei, die app.py einbindet, muss auch ins Container-Bild kopiert werden."""
    import re
    print("Container-Bild")
    df = open(os.path.join(REPO, "server", "Dockerfile")).read()
    kopiert = set(re.findall(r"([\w]+\.py)", " ".join(z for z in df.splitlines() if z.strip().startswith("COPY"))))
    eigene = {n for n in os.listdir(os.path.join(REPO, "server")) if n.endswith(".py")}
    app = open(os.path.join(REPO, "server", "app.py")).read()
    gebraucht = {n for n in eigene if re.search(r"^\s*import " + re.escape(n[:-3]) + r"\b", app, re.M)} | {"app.py"}
    fehlt = sorted(gebraucht - kopiert)
    pruefe("Alle Server-Dateien im Dockerfile", not fehlt, "fehlt: " + ", ".join(fehlt))


def server_pruefen(basis, nas):
    print("Server")
    c, d = anfrage(basis, "GET", "/")
    pruefe("Server antwortet", c == 200 and isinstance(d, dict) and d.get("dienst") == "schichtlohn-server", (c, d))
    for pfad in ("/api/sorten", "/api/drucker", "/api/faecher", "/api/einstellungen", "/api/leerspulen", "/api/sicherung",
                 "/api/sicherungen", "/api/fehler", "/api/preise", "/api/filamentdb"):
        c, d = anfrage(basis, "GET", pfad)
        pruefe("GET " + pfad, c == 200, (c, d))
    # Daten schreiben und lesen
    c, _ = anfrage(basis, "PUT", "/api/daten/selbsttest", {"wert": {"a": 1}})
    c2, d = anfrage(basis, "GET", "/api/daten/selbsttest")
    pruefe("Daten speichern/lesen", c == 200 and c2 == 200 and d.get("wert") == {"a": 1}, (c, c2, d))
    # Lager-Liste wie Home Assistant
    c, _ = anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": "Test PLA", "description": json.dumps({"rest": 500})}})
    c2, d = anfrage(basis, "GET", "/api/listen/todo.filament")
    pruefe("Lager: Eintrag anlegen/lesen", c == 200 and c2 == 200 and "Test PLA" in json.dumps(d, ensure_ascii=False), (c, c2, d))
    # Sicherung und Zurückspielen
    c, d = anfrage(basis, "POST", "/api/sicherungen/jetzt")
    pruefe("Sicherung anlegen", c == 200 and d.get("ort") == "nas", (c, d))
    anfrage(basis, "PUT", "/api/daten/selbsttest", {"wert": {"a": 2}})
    if c == 200:
        c, d2 = anfrage(basis, "POST", "/api/sicherungen/zurueck", {"name": d["name"]})
        c3, d3 = anfrage(basis, "GET", "/api/daten/selbsttest")
        pruefe("Sicherung zurückspielen", c == 200 and d3.get("wert") == {"a": 1}, (c, d2, d3))
    c, _ = anfrage(basis, "POST", "/api/sicherungen/zurueck", {"name": "../../etc/passwd"})
    pruefe("Fremde Dateinamen abgewiesen", c == 400, c)
    pruefe("Sicherung liegt im NAS-Ordner", any(n.endswith(".db.gz") for n in os.listdir(nas)), os.listdir(nas))
    # Viele Geräte gleichzeitig (Waage, iPhone, Mac, Drucker): Lesen und Schreiben parallel darf nie scheitern
    import threading
    codes = []

    def last(i):
        for k in range(30):
            if k % 3 == 0:
                c, _ = anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": f"Last {i}-{k}"}})
            else:
                c, _ = anfrage(basis, "GET", "/api/listen/todo.filament" if k % 2 else "/api/sorten")
            codes.append(c)
    th = [threading.Thread(target=last, args=(i,)) for i in range(10)]
    [t.start() for t in th]
    [t.join() for t in th]
    schlecht = [c for c in codes if c != 200]
    pruefe(f"Gleichzeitige Zugriffe ({len(codes)})", not schlecht, f"{len(schlecht)} Fehler: {sorted(set(schlecht))}")
    c, d = anfrage(basis, "GET", "/app/")
    pruefe("App wird ausgeliefert", c == 200 and b"SchichtLohn" in (d if isinstance(d, bytes) else b""), c)


def browser_pruefen(basis):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Browser: übersprungen (playwright fehlt – pip install playwright && playwright install chromium)")
        return
    print("Browser")
    fehler = []
    with sync_playwright() as p:
        pfad = shutil.which("google-chrome") or shutil.which("chromium")
        b = p.chromium.launch(executable_path=pfad, args=["--no-sandbox"]) if pfad else p.chromium.launch()
        for breite, name in ((430, "Handy"), (1400, "Desktop")):
            pg = b.new_page(viewport={"width": breite, "height": 900})
            pg.on("pageerror", lambda e, n=name: fehler.append(f"{n}: {e}"))
            pg.goto(basis + "/app/", wait_until="domcontentloaded")
            pg.wait_for_timeout(4000)
            srv = pg.evaluate("()=>typeof S!=='undefined'&&S.srv")
            pruefe(f"App ({name}) mit Server verbunden", srv is True, srv)
            for tab in pg.evaluate("()=>[...document.querySelectorAll('[data-tab]')].map(e=>e.dataset.tab)"):
                pg.evaluate("t=>{const e=document.querySelector(`[data-tab='${t}']`);if(e)e.click()}", tab)
                pg.wait_for_timeout(500)
            pg.close()
        b.close()
    pruefe("Keine JavaScript-Fehler in der App", not fehler, "; ".join(fehler[:5]))


def main():
    ohne_browser = "--ohne-browser" in sys.argv
    dockerfile_pruefen()
    tmp = tempfile.mkdtemp(prefix="sl-test-")
    daten, nas = os.path.join(tmp, "daten"), os.path.join(tmp, "nas")
    os.makedirs(os.path.join(daten, "app"))
    for n in os.listdir(os.path.join(REPO, "app")):
        shutil.copy(os.path.join(REPO, "app", n), os.path.join(daten, "app", n))
    port = frei()
    umg = dict(os.environ, DB=os.path.join(daten, "schichtlohn.db"), OCR="0", PORT=str(port),
               SICHERUNG_ORDNER=nas, TOKEN="", PYTHONUNBUFFERED="1")
    log = open(os.path.join(tmp, "server.log"), "w")
    proz = subprocess.Popen([sys.executable, os.path.join(REPO, "server", "app.py")], env=umg, stdout=log, stderr=subprocess.STDOUT)
    basis = f"http://127.0.0.1:{port}"
    try:
        for _ in range(60):
            if proz.poll() is not None:
                break
            try:
                urllib.request.urlopen(basis + "/", timeout=1)
                break
            except Exception:
                time.sleep(0.5)
        if proz.poll() is not None:
            pruefe("Server startet", False, open(log.name).read()[-2000:])
        else:
            server_pruefen(basis, nas)
            if not ohne_browser:
                browser_pruefen(basis)
    finally:
        proz.terminate()
        try:
            proz.wait(5)
        except Exception:
            proz.kill()
        log.close()
        schlimm = [z for z in open(log.name).read().splitlines() if "Traceback" in z]
        pruefe("Keine Abstürze im Server-Protokoll", not schlimm, open(log.name).read()[-2000:])
        shutil.rmtree(tmp, ignore_errors=True)
    print()
    if FEHLER:
        print(f"{len(FEHLER)} Prüfung(en) fehlgeschlagen: " + ", ".join(FEHLER))
        sys.exit(1)
    print("Alles in Ordnung.")


if __name__ == "__main__":
    main()
