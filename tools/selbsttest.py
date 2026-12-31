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
import struct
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
    gebraucht = {n for n in eigene if re.search(r"^\s*(import|from) " + re.escape(n[:-3]) + r"\b", app, re.M)} | {"app.py"}
    fehlt = sorted(gebraucht - kopiert)
    pruefe("Alle Server-Dateien im Dockerfile", not fehlt, "fehlt: " + ", ".join(fehlt))


def _namen_im_ziel(ziel):
    """Namen links vom = (a = …, a, b = …), aber nicht modul.attr = … oder liste[0] = …"""
    import ast
    if isinstance(ziel, ast.Name):
        return [ziel.id]
    if isinstance(ziel, (ast.Tuple, ast.List)):
        return [n for e in ziel.elts for n in _namen_im_ziel(e)]
    return []


def _oben_definiert(pfad, ohne_imports=False):
    import ast
    t = ast.parse(open(pfad).read())
    s = set()
    for n in t.body:
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            s.add(n.name)
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            for ziel in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                s.update(_namen_im_ziel(ziel))
        elif isinstance(n, (ast.Import, ast.ImportFrom)) and not ohne_imports:
            s.update((a.asname or a.name).split(".")[0] for a in n.names if a.name != "*")
    return s


def aufteilung_pruefen():
    """Der Server ist in mehrere Dateien aufgeteilt (from kern import * …). Prüft, dass kein Name fehlt
    und keine Datei einen Namen eines anderen Teils neu anlegt (sonst zeigen beide auf verschiedene Dinge)."""
    import re
    print("Aufteilung des Servers")
    srv = os.path.join(REPO, "server")
    try:
        import pyflakes  # noqa: F401
    except ImportError:
        print("  übersprungen (pyflakes fehlt – pip install pyflakes)")
        return
    for datei in sorted(os.listdir(srv)):
        if not datei.endswith(".py"):
            continue
        src = open(os.path.join(srv, datei)).read()
        sterne = re.findall(r"^from (\w+) import \*", src, re.M)
        if not sterne and datei != "kern.py":
            continue
        eigen = _oben_definiert(os.path.join(srv, datei))
        doppelt = set()
        for mod in sterne:
            fremd = {x for x in _oben_definiert(os.path.join(srv, mod + ".py")) if not x.startswith("_")}
            # Module (json, os …) dürfen doppelt importiert sein
            # nur, was der andere Teil selbst anlegt (Funktionen, Klassen, Werte) – gemeinsame Imports wie json sind egal
            doppelt |= eigen & {x for x in _oben_definiert(os.path.join(srv, mod + ".py"), ohne_imports=True) if not x.startswith("_")}
            src = re.sub(r"^from " + mod + r" import \*.*$", "from " + mod + " import (" + ", ".join(sorted(fremd)) + ")  # noqa",
                         src, flags=re.M)
        pruefe(f"{datei}: kein Name doppelt angelegt", not doppelt, ", ".join(sorted(doppelt)))
        if datei != "app.py":
            import ast as _ast
            baum = _ast.parse(open(os.path.join(srv, datei)).read())
            erste_def = next((n.lineno for n in baum.body if isinstance(n, (_ast.FunctionDef, _ast.ClassDef))), 10 ** 9)
            spaet = [n.lineno for n in baum.body if isinstance(n, _ast.ImportFrom) and n.module and
                     os.path.exists(os.path.join(srv, n.module + ".py")) and n.lineno > erste_def]
            pruefe(f"{datei}: eigene Teile nur oben eingebunden", not spaet, f"Zeile {spaet}")
        tmp = os.path.join(tempfile.mkdtemp(), datei)
        open(tmp, "w").write(src)
        r = subprocess.run([sys.executable, "-m", "pyflakes", tmp], capture_output=True, text=True)
        fehlt = [z.split(": ", 1)[-1] for z in r.stdout.splitlines() if "undefined name" in z]
        pruefe(f"{datei}: alle Namen vorhanden", not fehlt, "; ".join(fehlt[:8]))


def signale_pruefen():
    """Lager ändern muss die Hintergrund-Signale auslösen (Filament Manager, Leerspulen)."""
    print("Signale")
    code = (
        "import sys; sys.path.insert(0, %r)\n"
        "import kern\n"
        "kern.liste_aendern('todo.filament', 'add_item', {'item': 'Signal'})\n"
        "print(kern.BFM_NEU.is_set(), kern.LEER_NEU.is_set())\n" % os.path.join(REPO, "server"))
    tmp = tempfile.mkdtemp()
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       env=dict(os.environ, DB=os.path.join(tmp, "s.db")), cwd=tmp)
    pruefe("Lager-Änderung löst Filament-Manager- und Leerspulen-Signal aus", r.stdout.strip() == "True True", r.stdout + r.stderr[-800:])


def repetier_pruefen():
    """Repetier-Server (Prusa): Profil finden, Druck verfolgen, Gramm aus dem Volumen, Abbuchung ohne Bambu-ID."""
    print("Repetier")
    tmp = tempfile.mkdtemp()
    r = subprocess.run([sys.executable, os.path.join(REPO, "tools", "repetier_test.py"), os.path.join(REPO, "server")], capture_output=True,
                       text=True, env=dict(os.environ, DB=os.path.join(tmp, "s.db")), cwd=tmp, timeout=90)
    z = r.stdout.strip().splitlines()
    pruefe("Repetier: Druck fertig, Gramm aus der Druckdatei, Abbuchung an die eingetragene Sorte, Webcam",
           len(z) >= 3 and z[-3].endswith("True") and z[-2] == "True" and z[-1] == "kamera True", r.stdout[-600:] + r.stderr[-800:])


def repetier_touch_pruefen():
    """SL-Look für Repetier Touch: Kachel-Skript gültig, Umfärben und Einbinden klappen, Installationsskript ohne Syntaxfehler."""
    print("Repetier Touch")
    d = os.path.join(REPO, "repetier-touch")
    tmp = tempfile.mkdtemp()
    www = os.path.join(tmp, "www")
    os.makedirs(os.path.join(www, "modules/front2/www/css"))
    os.makedirs(os.path.join(www, "modules/front2/app"))
    with open(os.path.join(www, "modules/front2/www/css/ui.css"), "w") as f:
        f.write("a{color:#c89b4d;background:rgba(200, 155, 77,.16);border-color:#26262b}" * 60)
    with open(os.path.join(www, "modules/front2/app/app.html"), "w") as f:
        f.write('<html><head><link rel="stylesheet" href="/modules/front2/www/css/ui.css?v=n1"></head><body></body></html>')
    r = subprocess.run([sys.executable, os.path.join(d, "sl_look.py"), www, os.path.join(tmp, "sl"), "http://192.168.1.30:8093", d], capture_output=True, text=True)
    app = open(os.path.join(tmp, "sl/modules/front2/app/app.html")).read() if r.returncode == 0 else ""
    css = open(os.path.join(tmp, "sl/modules/front2/www/css/ui.css")).read() if r.returncode == 0 else ""
    pruefe("Repetier Touch: SL-Farben und Kachel eingebunden", "sl-kachel.js" in app and "ui.css?v=n1sl" in app and "#c89b4d" not in css and "rs-queue::before" in css
           and os.path.exists(os.path.join(tmp, "sl/modules/front2/app/sl-kachel.js")), r.stdout + r.stderr[-600:])
    r = subprocess.run(["node", "-e", "new Function(require('fs').readFileSync(process.argv[1],'utf8'))", os.path.join(d, "sl-kachel.js")], capture_output=True, text=True)
    pruefe("Repetier Touch: Kachel-Skript ohne Syntaxfehler", r.returncode == 0, r.stderr[-600:])
    r = subprocess.run(["bash", "-n", os.path.join(d, "install.sh")], capture_output=True, text=True)
    pruefe("Repetier Touch: Installationsskript ohne Syntaxfehler", r.returncode == 0, r.stderr[-600:])


def leerspulen_pruefen():
    """Neue Standard-Leerspulen (z. B. Filaxix) kommen einmalig auch in eine schon gespeicherte Liste."""
    print("Leerspulen")
    code = (
        "import sys; sys.path.insert(0, %r)\n"
        "import waagen as w\n"
        "w.leerspule_merken('Eigene Spule', 180)\n"
        "w._werte_setzen(leer_hersteller={'Polymaker': 140})\n"
        "a = w.leerspulen_nachtragen(); b = w.leerspulen_nachtragen()\n"
        "f = [x for x in w.leerspulen_liste() if x['name'] == 'Filaxix Pappspule']\n"
        "j = [x for x in w.leerspulen_liste() if x['name'] == 'Jayo Pappspule']\n"
        "print(a == ['Filaxix Pappspule', 'Jayo Pappspule', 'Jayo Plastikspule'] and b == [] and len(f) == 1 and f[0]['g'] == 146 and w.leer_tabelle().get('filaxix') == 146\n"
        "      and len(j) == 1 and j[0]['g'] == 125 and [x['g'] for x in w.leerspulen_liste() if x['name'] == 'Jayo Plastikspule'] == [127] and 'jayo' not in w.leer_tabelle())\n"
        "w._werte_setzen(leer_hersteller={'Polymaker': 140, 'Jayo': 125}, leer_jayo_zurueck=False)\n"
        "c = w.jayo_zuruecknehmen(); e = w.jayo_zuruecknehmen()\n"
        "print(c is True and e is False and 'jayo' not in w.leer_tabelle() and w.leer_tabelle().get('polymaker') == 140)\n"
        % os.path.join(REPO, "server"))
    tmp = tempfile.mkdtemp()
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       env=dict(os.environ, DB=os.path.join(tmp, "s.db")), cwd=tmp)
    zeilen = r.stdout.strip().splitlines()
    pruefe("Filaxix- (146 g) und Jayo-Pappspule (125 g) werden einmalig nachgetragen, Jayo nicht für alle Sorten", len(zeilen) >= 2 and zeilen[-2] == "True" and zeilen[-1] == "True", r.stdout + r.stderr[-800:])


def gewicht_pruefen():
    """1,1-kg-Spulen nur bei Jayo: Titel mit „(1.1kg)“ anderer Marken und schon angelegte Sorten werden 1 kg."""
    print("Spulengewicht")
    code = (
        "import sys, json; sys.path.insert(0, %r)\n"
        "import zugang as z\n"
        "t1 = z.titel_erkennen('extrudr® PLA NX2 (1.1kg) SCHWARZ (RGB 0,0,0)', 'extrudr')['gewicht']\n"
        "t2 = z.titel_erkennen('JAYO PETG Filament 1.75mm Transparent 1.1KG', 'JAYO')['gewicht']\n"
        "ex = {'v': 2, 'hersteller': 'Extrudr', 'material': 'PLA', 'farbe': 'Schwarz', 'gewicht': 1100, 'spulen': 2, 'preis': 20.0, 'preis_quelle': 'Amazon-Rechnung'}\n"
        "jy = {'v': 2, 'hersteller': 'Jayo', 'material': 'PETG', 'farbe': 'White', 'gewicht': 1100, 'spulen': 1}\n"
        "z.liste_aendern(z.ENT, 'add_item', {'item': z._summary(ex), 'description': json.dumps(ex)})\n"
        "z.liste_aendern(z.ENT, 'add_item', {'item': z._summary(jy), 'description': json.dumps(jy)})\n"
        "a = z.gewicht_korrigieren(); b = z.gewicht_korrigieren()\n"
        "L = {i['summary']: z._desc(i) for i in z.liste_lesen(z.ENT)}\n"
        "e = L.get('Extrudr PLA · Schwarz') or {}\n"
        "print(t1 == 1000 and t2 == 1100 and len(a) == 1 and b == [] and e.get('gewicht') == 1000 and e.get('preis') == 22.0 "
        "and L['Jayo PETG · White · 1,1 kg']['gewicht'] == 1100)\n" % os.path.join(REPO, "server"))
    tmp = tempfile.mkdtemp()
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       env=dict(os.environ, DB=os.path.join(tmp, "s.db")), cwd=tmp)
    pruefe("1,1 kg nur bei Jayo (Erkennung und einmalige Korrektur)", r.stdout.strip().endswith("True"), r.stdout[-800:] + r.stderr[-800:])


def meldewerk_alexa_pruefen():
    """Mit eingerichteten Alexa-Ansagen in SchichtLohn schickt jede WhatsApp-Meldung „alexa: false“ ans Meldewerk."""
    print("Meldewerk")
    code = (
        "import sys, json; sys.path.insert(0, %r)\n"
        "import meldungen as m, urllib.request\n"
        "gesendet = []\n"
        "class A:\n"
        "    def __enter__(s): return s\n"
        "    def __exit__(s, *a): return False\n"
        "    def read(s): return b'{}'\n"
        "urllib.request.urlopen = lambda req, timeout=0: (gesendet.append(json.loads(req.data)), A())[1]\n"
        "e = {'whatsapp': {'url': 'http://x', 'schluessel': 'k'}, 'alexa': {'ereignisse': {'fertig': True}}}\n"
        "m.einstellungen = lambda: e\n"
        "m.whatsapp_senden('Filament wird knapp', 'nur noch 799 g')\n"
        "e['alexa'] = {}\n"
        "m.whatsapp_senden('Test', 'ohne SL-Alexa')\n"
        "z = m.ha_notify_ziele('notify.mobile_app_ipad, notify.alexa_media_heimkino_echo_plus, notify.notify,notify.mobile_app_ipad')\n"
        "print(gesendet[0].get('alexa') is False and 'alexa' not in gesendet[1] and z == ['notify.mobile_app_ipad'])\n" % os.path.join(REPO, "server"))
    tmp = tempfile.mkdtemp()
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       env=dict(os.environ, DB=os.path.join(tmp, "s.db")), cwd=tmp)
    pruefe("Handy- und WhatsApp-Meldungen lösen keine Alexa-Ansage aus", r.stdout.strip().endswith("True"), r.stdout[-600:] + r.stderr[-800:])


def server_pruefen(basis, nas):
    print("Server")
    c, d = anfrage(basis, "GET", "/")
    pruefe("Server antwortet", c == 200 and isinstance(d, dict) and d.get("dienst") == "schichtlohn-server", (c, d))
    for pfad in ("/api/sorten", "/api/drucker", "/api/faecher", "/api/einstellungen", "/api/leerspulen", "/api/sicherung",
                 "/api/sicherungen", "/api/fehler", "/api/preise", "/api/filamentdb"):
        c, d = anfrage(basis, "GET", pfad)
        pruefe("GET " + pfad, c == 200, (c, d))
    # Waage: Spulenart für helle Bambu-Spulen kommt aus den App-Einstellungen
    _, alt = anfrage(basis, "GET", "/api/daten/cfg")
    alt = alt.get("wert") if isinstance(alt, dict) and "wert" in alt else alt
    neu = dict(alt) if isinstance(alt, dict) else {}
    neu["spuleBambu"] = "bambu_klar"
    anfrage(basis, "PUT", "/api/daten/cfg", {"wert": neu})
    c, d = anfrage(basis, "POST", "/api/leerspulen", {})
    pruefe("Waage bekommt die Bambu-Spulenart", c == 200 and isinstance(d, dict) and d.get("spule_bambu") == "bambu_klar", (c, d))
    anfrage(basis, "PUT", "/api/daten/cfg", {"wert": alt if isinstance(alt, dict) else {}})
    c, d = anfrage(basis, "GET", "/api/drucker/code?serial=GIBTSNICHT")
    pruefe("Zugangscode anzeigen: unbekannter Drucker → 404", c == 404, (c, d))
    c, d = anfrage(basis, "GET", "/api/repetier/kachel")
    pruefe("Repetier-Kachel ohne Repetier-Drucker: klare Meldung", c == 200 and d.get("ok") is False and "Repetier" in str(d.get("grund")), (c, d))
    c, d = anfrage(basis, "GET", "/api/repetier/sorten")
    pruefe("Repetier-Kachel: Sortenliste abrufbar", c == 200 and isinstance(d.get("sorten"), list), (c, d))
    c, d = anfrage(basis, "GET", "/waage-ui/gibtsnicht/")
    pruefe("Unbekannte Waage im Durchreichen → 404", c == 404, (c, d))
    # Rundgang: jede Adresse einmal aufrufen – ohne Drucker und Home Assistant darf etwas fehlen (4xx), aber nie abstürzen (5xx)
    rundgang = ["/api/rollen", "/api/zugang", "/api/bambushop", "/api/preise/protokoll", "/api/preise/suche?q=pla",
                "/api/ha/notify", "/api/drucke", "/api/drucke/verpasst", "/api/drucke/archiv", "/api/platte",
                "/api/drucker/steckdosen", "/api/drucker/module", "/api/bambu_fm", "/api/bambu_fm/cloud", "/api/cloud/zugang",
                "/api/abdruecke", "/api/app", "/api/states", "/api/nfc_auftrag", "/api/waage/drucker", "/api/waagen",
                "/api/schichtfotos", "/api/update", "/api/rechnungen/abholen", "/api/alexa/personen", "/api/druck/vorschau?pre=x", "/api/studio_profile"]
    abgestuerzt = []
    for pfad in rundgang:
        c, d = anfrage(basis, "GET", pfad)
        if c >= 500 and b"nicht eingetragen" not in (d if isinstance(d, bytes) else json.dumps(d).encode()):
            abgestuerzt.append(f"{pfad} → {c} {d!r:.120}")
    pruefe(f"Rundgang über {len(rundgang)} Adressen ohne Absturz", not abgestuerzt, "; ".join(abgestuerzt))
    # Update erst anbieten, wenn das Paket gebaut ist: unbekannte Version ist nie „bereit“
    c, d = anfrage(basis, "GET", "/api/update?v=0.0.1")
    pruefe("Update-Prüfung: nicht gebaute Version wird nicht angeboten", c == 200 and isinstance(d, dict) and "bereit" in d and d["bereit"] is not True, (c, d))
    # Daten schreiben und lesen
    c, _ = anfrage(basis, "PUT", "/api/daten/selbsttest", {"wert": {"a": 1}})
    c2, d = anfrage(basis, "GET", "/api/daten/selbsttest")
    pruefe("Daten speichern/lesen", c == 200 and c2 == 200 and d.get("wert") == {"a": 1}, (c, c2, d))
    # Lager-Liste wie Home Assistant
    c, _ = anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": "Test PLA", "description": json.dumps({"rest": 500})}})
    c2, d = anfrage(basis, "GET", "/api/listen/todo.filament")
    for i in range(6):
        anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": f"Schutz {i}", "description": "{}"}})
    _, vor = anfrage(basis, "GET", "/api/listen/todo.filament")
    c_s, d_s = anfrage(basis, "PUT", "/api/listen/todo.filament", {"items": []})
    _, nach = anfrage(basis, "GET", "/api/listen/todo.filament")
    pruefe("Schutz: volles Lager wird nicht durch eine leere Liste ersetzt", c_s == 409 and len(nach["items"]) == len(vor["items"]) >= 6, (c_s, d_s, len(nach["items"])))
    c_u, d_u = anfrage(basis, "PUT", "/api/listen/todo.filament", {"items": vor["items"]})
    pruefe("Schutz: gleich große Liste wird normal ersetzt", c_u == 200, (c_u, d_u))
    pruefe("Lager: Eintrag anlegen/lesen", c == 200 and c2 == 200 and "Test PLA" in json.dumps(d, ensure_ascii=False), (c, c2, d))
    # Spoolman-Brücke für Bambuddy: Sorte mit 2 Spulen (eine angebrochen) → 2 Spulen, Abbuchen schreibt in die Sorte zurück
    anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": "Bruecke PETG", "description": json.dumps(
        {"v": 2, "material": "PETG", "hersteller": "Test", "hex": "#123456", "gewicht": 1000, "spulen": 2, "reste": [300], "preis": 20})}})
    c0, h = anfrage(basis, "GET", "/spoolman/api/v1/health")
    c, sp = anfrage(basis, "GET", "/spoolman/api/v1/spool")
    br = [s for s in sp if s["filament"]["name"] == "Bruecke PETG"] if c == 200 else []
    klein = min(br, key=lambda s: s["remaining_weight"]) if br else {}
    c2, nach = anfrage(basis, "PUT", f"/spoolman/api/v1/spool/{klein.get('id', 0)}/use", {"use_weight": 50})
    c3, d3 = anfrage(basis, "GET", "/api/listen/todo.filament")
    sorte = next((json.loads(i["description"]) for i in (d3.get("items") or []) if i["summary"] == "Bruecke PETG"), {}) if isinstance(d3, dict) else {}
    pruefe("Spoolman-Brücke: Spulen lesen und abbuchen", c0 == 200 and len(br) == 2 and klein.get("remaining_weight") == 300
           and c2 == 200 and nach.get("remaining_weight") == 250 and sorte.get("reste") == [250] and sorte.get("spulen") == 2,
           (c0, len(br), klein, c2, nach, sorte))
    # Waage setzt eine Sorte auf die Einkaufsliste
    uid_t = next((i.get("uid") for i in (d.get("items") or d.get("eintraege") or []) if i.get("summary") == "Test PLA"), "") if isinstance(d, dict) else ""
    if not uid_t:
        _, dl = anfrage(basis, "POST", "/api/services/todo/get_items?return_response", {"entity_id": "todo.filament"})
        uid_t = next((i["uid"] for i in json.loads(json.dumps(dl)).get("service_response", {}).get("todo.filament", {}).get("items", []) if i.get("summary") == "Test PLA"), "")
    c, _ = anfrage(basis, "POST", "/api/einkauf_merken", {"uid": uid_t})
    c2, d2 = anfrage(basis, "GET", "/api/daten/einkauf")
    c3, _ = anfrage(basis, "POST", "/api/einkauf_merken", {"uid": "gibtsnicht"})
    pruefe("Waage: Sorte auf die Einkaufsliste", bool(uid_t) and c == 200 and ((d2.get("wert") or {}).get("mark") or {}).get(uid_t) == 1 and c3 == 404, (uid_t, c, d2, c3))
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
    # Etikett-Leser: ein rotes Bild muss als rot erkannt werden (Bildauswertung läuft)
    try:
        from PIL import Image
        import io as _io
        puffer = _io.BytesIO()
        Image.new("RGB", (400, 300), (200, 30, 30)).save(puffer, "JPEG")
        r = urllib.request.Request(basis + "/lesen", data=puffer.getvalue(), method="POST", headers={"Content-Type": "image/jpeg"})
        with urllib.request.urlopen(r, timeout=60) as a:
            d = json.loads(a.read())
        pruefe("Etikett-Leser erkennt die Farbe", any(f.lower().startswith("#c") for f in d.get("farben", [])), d)
    except ImportError:
        print("  übersprungen: Etikett-Leser (Pillow fehlt)")
    except urllib.error.HTTPError as e:
        pruefe("Etikett-Leser erkennt die Farbe", False, e.read()[:300])
    # Meldungen: Telegram ohne Einrichtung sauber abgelehnt, WhatsApp über ein nachgebautes Meldewerk
    c, d = anfrage(basis, "POST", "/api/telegram/test")
    pruefe("Telegram-Test ohne Einrichtung: klare Meldung", c == 400, (c, d))
    import http.server
    import threading as _th
    empfangen = []

    class Meldewerk(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            roh = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            empfangen.append((self.path, self.headers.get("X-Schluessel"), json.loads(roh or b"{}")))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, *a):
            pass
    mw = http.server.HTTPServer(("127.0.0.1", 0), Meldewerk)
    _th.Thread(target=mw.serve_forever, daemon=True).start()
    c, d = anfrage(basis, "POST", "/api/whatsapp/test", {"url": f"http://127.0.0.1:{mw.server_port}", "schluessel": "test-schluessel"})
    ok = c == 200 and len(empfangen) == 1 and empfangen[0][0] == "/api/senden" and empfangen[0][1] == "test-schluessel" \
        and "funktionieren" in empfangen[0][2].get("text", "")
    pruefe("WhatsApp-Test kommt beim Meldewerk an", ok, (c, d, empfangen))
    c, d = anfrage(basis, "GET", "/api/einstellungen")
    pruefe("Einstellungen gespeichert, Schlüssel verdeckt", c == 200 and "test-schluessel" not in json.dumps(d), d)
    c, d = anfrage(basis, "GET", "/api/werke/drucker")
    pruefe("Druckerzugänge für Werke nur von freigegebener Adresse", c == 403, (c, d))
    mw.shutdown()
    # Zugang aus Rechnungen: Amazon-Rechnung → Probelauf → eintragen (neue Sorte mit Prüf-Vermerk, vorhandene Sorte +1)
    anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": "eSUN PLA · Bone White", "description": json.dumps(
        {"v": 2, "hersteller": "eSUN", "material": "PLA", "farbe": "Bone White", "spulen": 1, "gewicht": 1000})}})
    rech = {"o": "302-TEST", "d": "2024-03-20", "items": [
        ["eSUN PETG Filament 1.75mm, PETG 3D Drucker Filament, 1KG (2.2 LBS) Spule, Solide Schwarz", "eSUN Official Store", 2, 20.99, "B07FXVNWX6", 0],
        ["eSUN PLA+ Filament 1.75mm, PLA Plus, 1kg Spule (2.2 LBS), Knochen Weiß", "eSUN Official Store", 1, 19.98, "B086GTG1D8", 0],
        ["Sekundenkleber flüssig für PLA, ABS, PETG Filament", "X", 1, 6.99, "B0", 0],
        ["Polymaker HT-PLA-GF Hochtemperatur-PLA-Filament, 1 kg Spule", "Amazon.de", 1, 25.92, "B0D", 0]]}
    anfrage(basis, "POST", "/api/listen/rechnungen_amazon", {"service": "add_item", "data": {"item": "2024-03-20 · 302-TEST", "description": json.dumps(rech)}})
    c, d = anfrage(basis, "POST", "/api/lagerzugang/abgleich", {"quelle": "amazon", "probe": True})
    neu = [x["sorte"] for x in (d.get("neu") or [])] if c == 200 else []
    pruefe("Rechnung: neue Sorte erkannt (eSUN PETG Solide Schwarz ×2)", c == 200 and neu == ["eSUN PETG · Solide Schwarz"] and d["neu"][0]["spulen"] == 2, (c, d))
    pruefe("Rechnung: vorhandene Sorte zugeordnet (PLA+ Knochen Weiß → PLA Bone White)", c == 200 and [x["lager"] for x in d["dazu"]] == ["eSUN PLA · Bone White"], d.get("dazu") if c == 200 else d)
    pruefe("Rechnung: ohne Farbe nicht geraten, Kleber kein Filament", c == 200 and len(d["unklar"]) == 1 and "HT-PLA-GF" in d["unklar"][0]["posten"], d.get("unklar") if c == 200 else d)
    c, d = anfrage(basis, "POST", "/api/lagerzugang/abgleich", {"quelle": "amazon", "probe": False})
    c2, l = anfrage(basis, "GET", "/api/listen/todo.filament")
    eintr = {x["summary"]: json.loads(x["description"]) for x in (l.get("items") or [])} if c2 == 200 else {}
    neu = eintr.get("eSUN PETG · Solide Schwarz") or {}
    pruefe("Rechnung eingetragen: neue Sorte mit Prüf-Vermerk", c == 200 and neu.get("spulen") == 2 and "prüfen" in str(neu.get("pruefen")), neu or d)
    pruefe("Rechnung eingetragen: Preis je kg (20,99 € je 1-kg-Spule)", neu.get("preis") == 20.99, neu.get("preis"))
    pruefe("Rechnung eingetragen: vorhandene Sorte +1 Spule", (eintr.get("eSUN PLA · Bone White") or {}).get("spulen") == 2, eintr.get("eSUN PLA · Bone White"))
    # Alte Bambu-Rechnungen (2023/24): Farbe steht hinten („Refill / 1kg / Matte Lemon Yellow (11400)“)
    anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": "Bambu Lab PLA Matt · Lemon Yellow", "description": json.dumps(
        {"v": 2, "hersteller": "Bambu Lab", "material": "PLA", "besonderheiten": ["Matt"], "farbe": "Lemon Yellow", "spulen": 1, "gewicht": 1000})}})
    rb = {"o": "BAMBU-ALT", "d": "2024-01-07", "items": [["PLA Matte", "Refill / 1kg / Matte Lemon Yellow (11400)", 2, 55.98],
                                                         ["ASA", "Filament with spool / 1kg / Gray (45102)", 1, 31.99]]}
    anfrage(basis, "POST", "/api/listen/rechnungen_bambu", {"service": "add_item", "data": {"item": "2024-01-07 · BAMBU-ALT", "description": json.dumps(rb)}})
    c, d = anfrage(basis, "POST", "/api/lagerzugang/abgleich", {"quelle": "bambu", "probe": True})
    pruefe("Alte Bambu-Rechnung: Farbe hinten erkannt", c == 200 and [x["lager"] for x in d.get("dazu") or []] == ["Bambu Lab PLA Matt · Lemon Yellow"]
           and [x["sorte"] for x in d.get("neu") or []] == ["Bambu Lab ASA · Gray"] and not d.get("unklar"), d)
    # Abgleich Rechnungen ↔ Lager: fehlende Sorte → „Ist da“ legt sie an, „Verbraucht“ blendet aus
    anfrage(basis, "POST", "/api/listen/rechnungen_amazon", {"service": "add_item", "data": {"item": "2025-01-01 · AB-1", "description": json.dumps(
        {"o": "AB-1", "d": "2025-01-01", "items": [["SUNLU PETG Filament 1.75mm Grün 1kg", "Amazon.de", 2, 39.98, "B0AB1", 0],
                                                    ["JAYO PLA Filament 1,75 mm 5 Rollen Set 1,1 kg", "Amazon.de", 1, 59.99, "B0AB2", 0]]})}})
    c, d = anfrage(basis, "GET", "/api/abgleich")
    f = next((x for x in d.get("fehlt") or [] if "Sunlu PETG" in x.get("sorte", "") and "Grün" in x.get("sorte", "")), None) if c == 200 else None
    u = next((x for x in d.get("unklar") or [] if "JAYO PLA" in x.get("titel", "")), None) if c == 200 else None
    c1, r1 = anfrage(basis, "POST", "/api/abgleich", {"key": (f or {}).get("key", ""), "aktion": "ist_da"})
    c2, _ = anfrage(basis, "POST", "/api/abgleich", {"key": (u or {}).get("key", ""), "aktion": "verbraucht"})
    c3, d3 = anfrage(basis, "GET", "/api/abgleich")
    _, dl = anfrage(basis, "POST", "/api/services/todo/get_items?return_response", {"entity_id": "todo.filament"})
    neu = [i for i in dl.get("service_response", {}).get("todo.filament", {}).get("items", []) if i.get("summary") == (f or {}).get("sorte")]
    pruefe("Abgleich: fehlende Sorte erkannt und übernommen, Posten ohne Farbe ausblendbar",
           bool(f and u) and c1 == 200 and c2 == 200 and len(neu) == 1 and json.loads(neu[0]["description"]).get("spulen") == 2
           and not any(x["key"] in ((f or {}).get("key"), (u or {}).get("key")) for x in (d3.get("fehlt") or []) + (d3.get("unklar") or []))
           and anfrage(basis, "POST", "/api/abgleich", {"key": "x", "aktion": "quatsch"})[0] == 400, (f, u, r1, d3))
    # Posten ohne Farbe, zu dem schon eine Sorte mit dieser Bestellung im Lager steht, ist erledigt
    anfrage(basis, "POST", "/api/listen/rechnungen_aliexpress", {"service": "add_item", "data": {"item": "2025-12-18 · AB-2", "description": json.dumps(
        {"o": "AB-2", "d": "2025-12-18", "items": [["JAYO PA-Nylonfilament 1,75 mm 1 kg/Rolle", "3DJAYO Online Store", 4, 220.0, "1005", 0]]})}})
    anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": "Jayo PA · Sorte unklar", "description": json.dumps(
        {"v": 2, "hersteller": "Jayo", "material": "PA", "farbe": "Sorte unklar", "spulen": 4, "gekauft": {"bestellung": "AB-2"}})}})
    c, d = anfrage(basis, "GET", "/api/abgleich")
    pruefe("Abgleich: von Hand angelegte Sorte deckt den Posten ab", c == 200 and not any("AB-2" in x["key"] for x in d.get("unklar") or []), d.get("unklar"))
    c, d = anfrage(basis, "GET", "/api/lagerzugang")
    pruefe("Zugang-Stand abrufbar", c == 200 and "auto" in d, (c, d))
    # Bambu-Chip von der Waage: unbekannte Rolle anlegen, gleicher Chip nicht doppelt, andere Rolle derselben Farbe zuordnen
    chip = {"material_id": "GFA01", "variante": "A01-R1", "typ": "PLA", "detail": "PLA Matte", "farbe": "DE4343FF",
            "gewicht": 1000, "durchmesser": 1.75, "trocknen_c": 55, "trocknen_h": 8}
    c, d = anfrage(basis, "POST", "/api/bambu_chip", {"tag": "AABBCC01", "bambu": chip})
    c2, l = anfrage(basis, "GET", "/api/listen/todo.filament")
    eintr = {x["summary"]: json.loads(x["description"]) for x in (l.get("items") or []) if x.get("description")} if c2 == 200 else {}
    s = eintr.get("Bambu Lab PLA Matt · Scarlet Red") or {}
    pruefe("Bambu-Chip: neue Sorte mit Farbname, Artikelnummer und Chip", c == 200 and d.get("neu") and s.get("fcode") == "11200"
           and s.get("nfc") == ["AABBCC01"] and s.get("hex") == "#DE4343" and s.get("spulen") == 1 and s.get("bambu_id") == "GFA01", (c, d, s))
    c, d = anfrage(basis, "POST", "/api/bambu_chip", {"tag": "AABBCC01", "bambu": chip})
    pruefe("Bambu-Chip: gleicher Chip legt nichts doppelt an", c == 200 and not d.get("neu") and "schon" in d.get("text", ""), (c, d))
    c, d = anfrage(basis, "POST", "/api/bambu_chip", {"tag": "AABBCC02", "bambu": chip})
    c2, l = anfrage(basis, "GET", "/api/listen/todo.filament")
    gleich = [x for x in (l.get("items") or []) if x["summary"] == "Bambu Lab PLA Matt · Scarlet Red"]
    pruefe("Bambu-Chip: zweite Rolle derselben Farbe zur vorhandenen Sorte", c == 200 and not d.get("neu") and len(gleich) == 1
           and json.loads(gleich[0]["description"]).get("nfc") == ["AABBCC01", "AABBCC02"], (c, d, gleich))
    c, d = anfrage(basis, "POST", "/api/bambu_chip", {"tag": "AABBCC03", "bambu": {"farbe": "FF0000FF"}})
    pruefe("Bambu-Chip: ohne Material abgelehnt", c == 400, (c, d))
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


def abbruch_pruefen():
    """Abgebrochene Drucke: hängt der Druck in der Vorbereitung, wird nichts abgebucht; sonst anteilig."""
    print("Abgebrochene Drucke")
    r = subprocess.run([sys.executable, os.path.join(HIER, "abbruch_test.py"), os.path.join(REPO, "server")],
                       capture_output=True, text=True, timeout=60)
    pruefe("Abbruch ohne Fortschritt bucht 0 g, halber Druck anteilig", r.stdout.strip().endswith("True"), r.stdout + r.stderr[-800:])


def zurueckbuchen_pruefen(basis):
    """Zurückbuchen über die App-Schnittstelle und über Claude (MCP) legt die Gramm wieder auf den Bestand."""
    d = {"v": 2, "hersteller": "eSUN", "material": "PLA", "farbe": "Testrot", "hex": "#8d091e", "gewicht": 1000, "spulen": 1, "reste": [700]}
    anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": "eSUN PLA · Testrot", "description": json.dumps(d)}})
    st, l = anfrage(basis, "GET", "/api/listen/todo.filament")
    eintraege = l.get("items", l) if isinstance(l, dict) else l
    uid = next((i["uid"] for i in (eintraege or []) if "Testrot" in str(i.get("summary"))), "")
    st1, r1 = anfrage(basis, "POST", "/api/nachbuchen", {"uid": uid, "g": 100, "grund": "Test"})
    st, m = anfrage(basis, "GET", "/api/mcp")
    pfad = m.get("pfad") if isinstance(m, dict) else ""
    st2, r2 = anfrage(basis, "POST", pfad, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                            "params": {"name": "verbrauch_zurueckbuchen", "arguments": {"uid": uid, "gramm": 50}}})
    text = json.dumps(r2, ensure_ascii=False) if isinstance(r2, dict) else str(r2)
    pruefe("Zurückbuchen (App und Claude)", st1 == 200 and isinstance(r1, dict) and r1.get("bestand_g") == 800 and ((r2.get("result") or {}).get("structuredContent") or {}).get("bestand_g") == 850,
           f"{st1} {r1} {st2} {text[:300]}")


def umbuchen_pruefen(pg, basis):
    """Verbrauch anpassen → andere Sorte: alte Sorte bekommt die Gramm zurück, neue wird belastet, der Druck zeigt die neue Sorte."""
    a = {"v": 2, "hersteller": "Extrudr", "material": "PETG", "farbe": "Glow", "hex": "#d9e8a8", "gewicht": 1000, "spulen": 1, "reste": [500]}
    z = dict(a, farbe="Gold", hex="#c9a227", reste=[600])
    for d in (a, z):
        anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": "Extrudr PETG · " + d["farbe"], "description": json.dumps(d)}})
    pg.reload(wait_until="domcontentloaded")
    pg.wait_for_timeout(3500)
    erg = pg.evaluate("""async()=>{const B=LGN._book;B.start();for(let i=0;i<40&&!B.ready();i++)await new Promise(r=>setTimeout(r,150));
      const l=B.sorten();const alt=l.find(x=>x.sorte.includes("Glow")),neu=l.find(x=>x.sorte.includes("Gold"));if(!alt||!neu)return "Sorten fehlen";
      await B.korrigieren({uid:alt.uid,sorte:alt.sorte,zeit:new Date().toISOString(),drucker:"Test",ort:"AMS HT 1",_uid:"x1"},-0.9);
      await B.korrigieren({uid:alt.uid,sorte:alt.sorte,zeit:new Date().toISOString(),drucker:"Test",ort:"AMS HT 1",_uid:"x1"},0.9,neu.uid);
      await new Promise(r=>setTimeout(r,800));
      const ka=B.bestand(alt.uid).g,kn=B.bestand(neu.uid).g,um=B.verbrauch().filter(d=>d.umbuchung&&d.uid===neu.uid).length;
      return [Math.round(ka*10)/10,Math.round(kn*10)/10,um]}""")
    pruefe("Verbrauch auf andere Sorte umbuchen", erg == [501, 599, 1], erg)  # Reste: ganze Gramm


def knoepfe_pruefen():
    """Kein Knopf ohne Wirkung: Jedes data-act der Oberfläche wird irgendwo abgefragt, und was der Lager-Klick abfragt, kommt auch durch dessen Eingangsprüfung.
    (Bis 3.64 reagierten Warenkorb, Nachkaufen, NFC-Beschreiben und „Shop-Artikel zuordnen“ nicht, weil sie dort hängen blieben.)"""
    print("Knöpfe")
    import re
    with open(os.path.join(REPO, "app", "index.html"), encoding="utf-8") as f:
        s = f.read()
    m = next((x for x in re.finditer(r'const a=b\.dataset\.act;if\(!/(\^[^/]+)/\.test\(a\)\)return;', s) if "lg" in x.group(1)), None)
    if not m:
        return pruefe("Lager-Knöpfe: Eingangsprüfung gefunden", False, "Muster geändert – Prüfung anpassen")
    block = s[m.end():s.index("\n});", m.end())]
    k = s.index("function ekKlick(")
    block += s[k:s.index("return false}", k)]
    tot = sorted(a for a in set(re.findall(r'\ba==="(\w+)"', block)) if not re.match(m.group(1), a))
    pruefe("Lager-Knöpfe: keiner bleibt an der Eingangsprüfung hängen", not tot, ", ".join(tot))
    namen = set(re.findall(r'<(?:button|a)\b[^>`]*?data-act="(\w+)"', s)) | set(re.findall(r'\["(?:\w|-)+","[^"]+","(lg\w+)"\]', s))
    ohne = sorted(n for n in namen if not re.search(r'(?<!data-act=)["\'|]%s["\'|]|data-act=[\'"]?%s[\'"]?\]' % (n, n), s))
    pruefe(f"Jeder der {len(namen)} Knöpfe wird behandelt", not ohne, ", ".join(ohne))


def lager_bedienung_pruefen(pg, basis):
    """Eine Einkaufsliste, „Zu klären“, Sortenkarte und Statistik: jeder Handgriff kommt auf dem Server an."""
    def liste():
        return {i["summary"]: json.loads(i["description"]) for i in anfrage(basis, "GET", "/api/listen/todo.filament")[1]["items"] if i.get("description")}

    def einkauf():
        c, d = anfrage(basis, "GET", "/api/daten/einkauf")
        return (d or {}).get("wert") or {} if c == 200 else {}

    def klick(sel):
        pg.evaluate("s=>{const b=document.querySelector(s);if(b)b.click()}", sel)
        pg.wait_for_timeout(900)
    add = lambda name, d: anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": name, "description": json.dumps(d)}})
    add("Selbsttest · Karte", {"v": 2, "hersteller": "Kartenmarke", "material": "PLA", "farbe": "Karte", "hex": "#336699", "spulen": 2, "gewicht": 1000, "reste": [300]})
    add("12 g nicht zugeordnet", {"typ": "offen", "gramm": 12, "drucker": "Testdrucker", "ort": "AMS 1 Fach 1", "material": "PLA", "farbe": "#ff0000", "zeit": time.strftime("%Y-%m-%dT%H:%M:%S+01:00")})
    pg.evaluate("()=>{closeModal();S.tab='lager';render()}")
    pg.wait_for_timeout(2500)
    uid = pg.evaluate("()=>(LGN.sorten().find(e=>e.farbe==='Leer')||{}).uid")
    klick("[data-act=lgEinkauf]")
    klick(f"#lgEk [data-act=lgEkKaufen][data-uid='{uid}'][aria-expanded=false]")
    klick(f"#lgEk [data-act=ekQ][data-uid='{uid}'][data-d='1']")
    menge = pg.evaluate("()=>[...document.querySelectorAll('#lgEk .ekn-z.auf .ekn-r')].map(x=>x.textContent).join()")
    pruefe("Einkaufsliste: Menge ändern kommt auf dem Server an", menge == "2×" and (einkauf().get("mark") or {}).get(uid) == 2, (menge, einkauf()))
    klick(f"#lgEk [data-act=ekWeg][data-uid='{uid}']")
    weg = pg.evaluate("u=>!document.querySelector(`#lgEk [data-act=ekWeg][data-uid='${u}']`)&&!LGN.einkauf().some(x=>x.e.uid===u)", uid)
    pruefe("Einkaufsliste: von der Liste nehmen gilt auf allen Geräten", weg and uid in (einkauf().get("aus") or {}), einkauf())
    pg.evaluate("()=>closeModal()")
    klick("[data-act=lgKlaer]")
    offen = pg.evaluate("()=>document.querySelectorAll('#lgKl [data-act=lgOzu]').length")
    pruefe("Zu klären: offener Verbrauch steht mit „Zuordnen“ da und wird gezählt", offen >= 1 and pg.evaluate("()=>LGN.klaerAnzahl()") >= offen, offen)
    pg.evaluate("()=>closeModal()")
    zu = pg.evaluate("()=>document.querySelectorAll('#lgList .lgp.zu .lgr').length")
    pg.evaluate("()=>{const g=[...document.querySelectorAll('#lgList .lgp')].find(x=>x.dataset.gk==='Kartenmarke');g.querySelector('.row.pad').click()}")
    pg.wait_for_timeout(700)
    auf = pg.evaluate("()=>[...document.querySelectorAll('#lgList .lgr')].filter(x=>/Karte/.test(x.textContent)).length")
    pruefe("Lager: eingeklappte Gruppen ohne Zeilen, aufgeklappt mit", zu == 0 and auf == 1, (zu, auf))
    pg.evaluate("()=>[...document.querySelectorAll('#lgList .lgr')].find(x=>/Karte/.test(x.textContent)).click()")
    pg.wait_for_timeout(700)
    klick("#lgSq [data-act=lgSqPlus]")
    pg.wait_for_timeout(600)
    drei = (liste().get("Kartenmarke PLA · Karte") or liste().get("Selbsttest · Karte") or {}).get("spulen")
    klick("#lgSq [data-act=lgSqMinus]")
    frage = pg.evaluate("()=>document.querySelectorAll('#lgSq [data-act=lgSqRaus]').length")
    klick("#lgSq [data-act=lgSqRaus][data-i='0']")
    pg.wait_for_timeout(600)
    d = liste().get("Kartenmarke PLA · Karte") or {}
    pruefe("Sortenkarte: + 1 Rolle, − 1 Rolle fragt nach der angebrochenen", drei == 3 and frage == 2 and d.get("spulen") == 2 and d.get("reste") == [], (drei, frage, d.get("spulen"), d.get("reste")))
    pg.evaluate("()=>{closeModal();LGN._G.auf=[];STATS.oeffnen()}")
    pg.wait_for_timeout(1500)
    fehlt = []
    for n in ("material", "farbe", "sorte", "drucker", "zeit"):
        klick(f"[data-stnach={n}]")
        if not pg.evaluate("n=>(document.querySelector(`[data-stnach=${n}]`)||{classList:{contains(){}}}).classList.contains('on')&&!!document.querySelector(n==='zeit'?'.st-zeit':'.st-vl,.st .hint')", n):
            fehlt.append(n)
    pruefe("Statistik: Verbrauch nach Material, Farbe, Sorte, Drucker und Zeit", not fehlt, fehlt)
    pg.evaluate("()=>{const J=JOBS._J;J.srvAt=0;J.srvLoading=false;JOBS.laden()}")  # neue Drucke vom Server
    pg.wait_for_timeout(2000)
    pruefe("Statistik bleibt stehen, wenn neue Drucke geladen werden", pg.evaluate("()=>S.tab==='statistik'&&!!document.querySelector('#main .st-zr')"), "zeigt eine andere Seite")


def notizen_pruefen(pg, basis):
    """Notizen im Lager: anlegen (Enter), abhaken, löschen – alles landet auf dem Server unter daten/notizen."""
    def notizen():
        try:
            with urllib.request.urlopen(basis + "/api/daten/notizen", timeout=5) as r:
                return (json.loads(r.read()).get("wert") or {}).get("liste") or []
        except Exception:
            return []
    pg.evaluate("()=>{const e=document.querySelector(`[data-tab='lager']`);if(e)e.click()}")
    pg.wait_for_timeout(1500)
    knopf = pg.query_selector("[data-act=lgNotizen]")
    if not knopf:
        pruefe("Notizen: Knopf im Lager", False, "kein Knopf")
        return
    knopf.click()
    pg.wait_for_selector("#nzText", timeout=5000)
    pg.fill("#nzText", "Selbsttest-Notiz")
    pg.press("#nzText", "Enter")
    pg.wait_for_timeout(800)
    l = notizen()
    pruefe("Notizen: neue Notiz gespeichert", any(n.get("text") == "Selbsttest-Notiz" and not n.get("erledigt") for n in l), l)
    pg.click("[data-act=lgNzErl]")
    pg.wait_for_timeout(800)
    l = notizen()
    pruefe("Notizen: abhaken", any(n.get("text") == "Selbsttest-Notiz" and n.get("erledigt") for n in l), l)
    pg.click("details.nz-erl summary")
    pg.click("[data-act=lgNzWeg]")
    pg.wait_for_timeout(800)
    l = notizen()
    pruefe("Notizen: löschen", not any(n.get("text") == "Selbsttest-Notiz" for n in l), l)
    pg.evaluate("()=>{if(typeof closeModal==='function')closeModal()}")
    # Einkaufsliste: Gruppen „Leer“/„Fast leer“, „Kaufen“ klappt die Shops auf
    anfrage(basis, "POST", "/api/listen/todo.filament", {"service": "add_item", "data": {"item": "Selbsttest · leer", "description": json.dumps(
        {"v": 2, "hersteller": "Testmarke", "material": "PLA", "farbe": "Leer", "hex": "#888888", "spulen": 0, "gewicht": 1000})}})
    pg.evaluate("()=>{const e=document.querySelector(`[data-tab='lager']`);if(e)e.click()}")
    pg.wait_for_timeout(2500)
    pg.evaluate("()=>{const b=document.querySelector('[data-act=lgEinkauf]');if(b)b.click()}")
    pg.wait_for_timeout(1000)
    gr = pg.evaluate("()=>[...document.querySelectorAll('#lgEk .ekn-g')].map(x=>x.textContent.trim())")
    pg.evaluate("()=>{const b=document.querySelector('[data-act=lgEkKaufen]');if(b)b.click()}")
    pg.wait_for_timeout(500)
    links = pg.evaluate("()=>document.querySelectorAll('#lgEk .ekn-ang a').length")
    pruefe("Einkaufsliste: Gruppe „Leer“ und Shops unter „Kaufen“", any(g.startswith("Leer") for g in gr) and links >= 2, (gr, links))
    pg.evaluate("()=>{if(typeof closeModal==='function')closeModal()}")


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
            if name == "Handy":
                kl = pg.evaluate("()=>[['0.9.0','3.64.0'],['0.9.1','0.9.0'],['0.10.0','0.9.9'],['1.0.0','0.99.0'],['3.64.0','3.63.10']].map(([a,b])=>slVerKl(a,b)>0&&slVerKl(b,a)<0)")
                pruefe("Neue Zählung: 0.9 ist neuer als 3.64, 1.0 neuer als 0.99", kl == [True] * 5, kl)
            if name == "Desktop":
                umbuchen_pruefen(pg, basis)
                notizen_pruefen(pg, basis)
                lager_bedienung_pruefen(pg, basis)
            stil = pg.evaluate("()=>{designSetzen({stil:'waage',modus:'dunkel'});const r=getComputedStyle(document.documentElement);const w=[r.getPropertyValue('--bg').trim(),r.getPropertyValue('--f-body').includes('Montserrat')];designSetzen({stil:'',modus:'auto'});return w}")
            pruefe(f"Stil „Waage“ ({name}) wird angewendet", stil == ["#0e1014", True], stil)
            pg.evaluate("()=>{designSetzen({stil:'hafen',modus:'dunkel'});S.tab='lager';render()}")
            pg.wait_for_timeout(1500)
            hafen = pg.evaluate("()=>{const k=document.querySelector('.lgkopfz'),r=document.getElementById('wuRail');return [getComputedStyle(document.documentElement).getPropertyValue('--bg').trim(),k?getComputedStyle(k).display:'fehlt',!!r&&getComputedStyle(r).display!=='none',document.documentElement.scrollWidth<=innerWidth]}")
            pruefe(f"Stil „Hafen“ ({name}): Leiste und Lager-Tabelle nur am Computer", hafen == (["#101418", "grid", True, True] if name == "Desktop" else ["#101418", "none", False, True]), hafen)
            pg.evaluate("()=>{designSetzen({stil:'klar',modus:'auto'});render()}")
            pg.wait_for_timeout(800)
            zurueck = pg.evaluate("()=>[document.documentElement.classList.contains('hf'),!!document.getElementById('wuRail'),!!document.getElementById('clSuchBox')]")
            pruefe(f"Zurück zu „Klar“ ({name}) räumt „Hafen“ auf", zurueck == [False, False, False], zurueck)
            for tab in pg.evaluate("()=>[...document.querySelectorAll('[data-tab]')].map(e=>e.dataset.tab)"):
                pg.evaluate("t=>{const e=document.querySelector(`[data-tab='${t}']`);if(e)e.click()}", tab)
                pg.wait_for_timeout(500)
            pg.close()
        b.close()
    pruefe("Keine JavaScript-Fehler in der App", not fehler, "; ".join(fehler[:5]))


def fehlercodes_pruefen():
    """Druckerfehler: Bambus deutscher Text und Link zur Anleitung; abgebrochene Drucke sind kein Fehler."""
    print("Fehlercodes")
    sys.path.insert(0, os.path.join(REPO, "server"))
    import fehlercodes as fc
    x = fc.hms(0x07002000, 0x00020001, "h2s")
    pruefe("Fehlercode: Text auf Deutsch, Stufe und Anleitung", "aufgebraucht" in x["text"] and x["stufe"] == "warnung"
           and x["link"].endswith("/h2/troubleshooting/hmscode/0700_2000_0002_0001"), x)
    pruefe("Fehlercode: von Hand abgebrochen zählt nicht als Fehler",
           fc.aktuelle({"print_error": 0x0300400C, "gcode_state": "FAILED"}) == [] and
           len(fc.aktuelle({"print_error": 0x07008011, "gcode_state": "PAUSE"})) == 1 and
           fc.aktuelle({"print_error": 0x07008011, "gcode_state": "FINISH"}) == [], "")


def ohne_kopf_pruefen():
    """Zeitraffer ohne Druckkopf: ein dunkler Block, der von Bild zu Bild springt, verschwindet."""
    print("Zeitraffer ohne Druckkopf")
    sys.path.insert(0, os.path.join(REPO, "server"))
    try:
        import cv2
        import numpy as np
        from schichtfotos import ohne_kopf_bilder
    except Exception as e:
        return pruefe("OpenCV lädt", False, e)
    d = tempfile.mkdtemp(prefix="sl-ok-")
    pfade = []
    for i in range(15):
        im = np.full((120, 200, 3), (200, 170, 120), np.uint8)
        x = (i * 53) % 160
        im[20:60, x:x + 30] = (30, 30, 30)
        pfade.append(os.path.join(d, "schicht_%04d.jpg" % i))
        cv2.imwrite(pfade[-1], im)
    aus = list(ohne_kopf_bilder(pfade))
    x = (7 * 53) % 160
    rest = int(aus[7][20:60, x:x + 30].mean())
    shutil.rmtree(d, ignore_errors=True)
    pruefe("Zeitraffer ohne Druckkopf: Kopf verschwindet", len(aus) == 15 and rest > 140, rest)


def einmessen_pruefen(np, live3d):
    """Kamera misst sich selbst ein: gemalte Teile auf körniger Platte, Druckkopf fährt durchs Bild."""
    import types
    import cv2
    import einmessen as em
    z = []
    for s in range(1, 11):
        for x, y in ((50, 50), (280, 50), (280, 270), (50, 270), (170, 160)):
            e = [(x - 12, y - 10), (x + 12, y - 10), (x + 12, y + 10), (x - 12, y + 10)]
            z += [(*a, *b, s * .2, 0, s) for a, b in zip(e, e[1:] + e[:1])] + [(x - 11, v, x + 11, v, s * .2, 1, s) for v in range(y - 9, y + 10, 3)]
    z, b = np.array(z), np.zeros(len(z), live3d.BAHN)
    for i, n in enumerate(("x0", "y0", "x1", "y1")):
        b[n] = np.rint((z[:, i] + 20) * 100)
    b["z"], b["b"], b["h"], b["art"], b["schicht"] = np.rint(z[:, 4] * 100), 42, 20, z[:, 5], z[:, 6]
    rng, gr = np.random.default_rng(3), np.array([960., 540.])
    start = em.vorgabe("h2c")
    wahr = [v + d for v, d in zip(start, (5, -4, 3, .02, -.025, .015, .008, 0))]
    tt, h = em.teile(b, 10, (330, 320), 20)
    platte = np.full((540, 960, 3), (70, 100, 120), np.float32) + cv2.GaussianBlur(rng.normal(0, 60, (540, 960, 3)).astype(np.float32), (0, 0), 1)
    for t in tt:
        m, x, y = em.umriss(wahr, t, h, gr)
        v = np.zeros((540, 960), np.uint8)
        em._kleben(v, (m, x, y), 1)
        platte[v > 0] = (45, 60, 160)
    bilder = []
    for i in range(12):
        f = np.clip(platte + rng.normal(0, 5, platte.shape), 0, 255).astype(np.uint8)
        cv2.rectangle(f, (i * 80, 60), (i * 80 + 200, 420), (35, 35, 35), -1)
        bilder.append(cv2.imencode(".jpg", f)[1].tobytes())

    class Kam:
        n = 0

        def naechstes(self, nach, warten=5):
            self.n += 1
            return bilder[(self.n - 1) % len(bilder)], float(self.n)

    def messen(laeuft):
        dr, p = types.SimpleNamespace(auftrag={}), []
        em.starten(dr, Kam(), "h2c", lambda: b, (330, 320), 20, [start], laeuft, p.append, log=lambda *_: None, dauer=.3, anzahl=12)
        ende = time.time() + 40
        while (em.stand(dr) or {}).get("prozent") is not None and time.time() < ende:
            time.sleep(.05)
        return p, em.stand(dr)
    p, st = messen(lambda: 10)
    w = np.array([[x, y, 0.2 - h] for x in (50, 170, 280) for y in (50, 160, 270)])
    ab = 100 * np.abs(em.bildpunkte(p[0], w, 16 / 9)[0] - em.bildpunkte(wahr, w, 16 / 9)[0]).max() if p else 99
    pruefe("Live-3D: Kamera misst sich selbst ein, Druckkopf stört nicht", st.get("ok") is True and len(tt) == 5 and ab < 0.6, (st, ab))
    dr = types.SimpleNamespace(auftrag={})
    dr.einmess_bei = (dr.auftrag, 0.6)
    hoch = b.copy()
    hoch["z"] = hoch["z"] * 10
    alt = types.SimpleNamespace(auftrag={}, einmess_bei=({}, 0.6))
    pruefe("Live-3D: Nachmessen nur im selben Druck und wenn er deutlich höher ist", em.nachmessen_faellig(dr, hoch, 10) and not em.nachmessen_faellig(dr, b, 10)
           and not em.nachmessen_faellig(alt, hoch, 10) and not em.nachmessen_faellig(types.SimpleNamespace(auftrag={}), hoch, 10), "")
    def eck(x, w):
        return np.array([(x - w, 90), (x + w, 90), (x + w, 110), (x - w, 110)], float)
    lagen = [([eck(100, 60)], 0.2), ([eck(60, 8), eck(140, 8)], 10), ([eck(60, 8), eck(140, 8)], 30), ([eck(60, 8)], 80)]
    ab = [(round(u, 1), len(s), sum(len(k) for k, _ in s), n) for s, u, n in em.abschnitte([lagen])]
    pruefe("Live-3D: hohe Teile in Abschnitte geteilt, unten verbundene Stiele oben einzeln", ab == [(0.0, 2, 3, 0), (10, 1, 1, 0), (10, 1, 1, 0), (30, 1, 1, 0)], ab)
    p, st = messen(lambda: 0)
    pruefe("Live-3D: in der Pause wird nichts eingemessen", not p and st.get("ok") is False, st)


def live3d_pruefen():
    """Live-3D: Bahnen aus dem G-Code, Ausdünnen großer Drucke, geschätzte Stelle der Düse und Antworten für die App."""
    print("Live-3D")
    sys.path.insert(0, os.path.join(REPO, "server"))
    import io
    import zipfile
    import types
    import numpy as np
    import live3d
    g = ["; HEADER", "; printable_area = 0x0,330x0,330x320,0x320", "M83", "G90", "; FEATURE: Custom", "G1 X5 Y5 F6000", "G1 X50 E5"]
    for s in range(1, 4):
        g += ["; CHANGE_LAYER", "; LAYER_HEIGHT: 0.2", f"; layer num/total_layer_count: {s}/3", f"G1 Z{s * 0.2:.1f} F600", "G1 X100 Y100 F6000",
              "; start printing object, unique label id: 15", "; FEATURE: Outer wall", "; LINE_WIDTH: 0.42", "G1 F600", "G1 X110 E1", "G3 X110 Y120 I0 J10 E2",
              "; FEATURE: Sparse infill", "T1", "G1 X100 E1", "G1 X101 E-.4", "T0", "; stop printing object, unique label id: 15"]
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("Metadata/plate_2.gcode", "\n".join(g))
    d = live3d.bahnen_lesen(b.getvalue(), 2)
    a = d["b"]
    e1 = a[a["schicht"] == 1]
    pruefe("Live-3D: Bahnen je Schicht, ohne Spülen und Rückzug", len(a) == 3 * len(e1) and len(e1) > 10 and int(a["x0"].min()) == 12000, (len(a), len(e1)))
    pruefe("Live-3D: Bogen läuft rechts herum durch den äußersten Punkt", abs(int(e1["x1"].max()) - 14000) <= 3, int(e1["x1"].max()))
    pruefe("Live-3D: Farbe, Höhe und Platte", set(a["farbe"]) == {0, 1} and list(np.unique(a["z"])) == [20, 40, 60] and d["bett"] == (330.0, 320.0), d["bett"])
    pruefe("Live-3D: übersprungenes Teil fehlt ab der nächsten Schicht", set(live3d.ohne_uebersprungene(d, {15: 1})["schicht"]) == {1}, "")
    pruefe("Live-3D: innen liegende Bahnen und Teilenummer getrennt", set(a["art"] & 1) == {0, 1} and len(set(a["art"] >> 1)) == 1, set(a["art"]))
    viele = np.zeros(60000, dtype=live3d.BAHN)
    viele["schicht"], viele["art"], viele["x0"] = np.arange(60000) // 100 + 1, np.arange(60000) % 2, np.arange(60000)
    viele["x1"], viele["t"] = viele["x0"] + 1, np.arange(60000)
    k, bis = live3d.auswahl(viele, 300, 5000)
    pruefe("Live-3D: große Drucke ausgedünnt, rund um die Düse vollständig", len(k) <= 5000 and bis == 308 and (k["schicht"] == 300).sum() == 100
           and bool((np.diff(k["t"]) > 0).all()), (len(k), bis))
    t = live3d.Takt()
    for s, zeit in ((0, 0), (1, 10), (2, 30)):
        t.melden(s, True, zeit)
    plan = d["start"][2] - d["start"][1]
    x, f, ende = t.stand(d, 35)
    pruefe("Live-3D: Tempo aus der letzten Schicht", abs(f - min(3, max(.1, plan / 20))) < 1e-6 and abs(x - min(ende, d["start"][2] + 5 * f)) < 1e-6, (x, f))
    t.melden(2, False, 35)
    pruefe("Live-3D: Pause hält die Düse an, nie über die Schicht hinaus", t.stand(d, 500)[0] == x and t.stand(d, 500)[1] == 0, t.stand(d, 500))
    with tempfile.TemporaryDirectory() as o:
        pf = live3d.datei_pfad(o, "31B1")
        live3d.datei_merken(pf, b.getvalue())
        dr = types.SimpleNamespace(p={"gcode_state": "RUNNING"}, d={}, takt=t, filament_faecher=lambda: [(f, None) for f in dr.auftrag["datei"]], wirt=types.SimpleNamespace(log=print), auftrag={
            "start": 1, "skip": {}, "live_datei": pf, "live_platte": 2, "datei": [{"id": 2, "farbe": "#FF0000"}]})
        erst = live3d.stand(dr, ("RUNNING",), "h2c")
        for _ in range(50):
            if dr.auftrag.get("live"):
                break
            time.sleep(0.05)
        r, roh = live3d.stand(dr, ("RUNNING",), "h2c"), live3d.paket(dr)
        n = int.from_bytes(roh[:4], "little")
        kopf = json.loads(roh[4:4 + n])
        pruefe("Live-3D: Antwort und Paket für die App", erst.get("laedt") is True and r["da"] and r["farben"] == ["", "#FF0000"] and r["schicht"] == 2
               and kopf["n"] == len(a) and len(roh) == 4 + n + 20 * len(a) and n % 4 == 0, r)
    du = [live3d.aktive_duese({"device": {"extruder": {"state": s}}}, m) for s, m in ((0x102, "h2c"), (0x012, "h2c"), (0x002, "h2d"), (0x012, "h2s"), (None, "h2c"))]
    pruefe("Live-3D: arbeitende Düse links oder rechts", du == ["R", "L", "R", "", ""] and live3d.aktive_duese({}, "h2c") == "", du)
    ok = [1, 2, 3, .9, .2, 0, .66, -.1]
    seite = open(os.path.join(REPO, "app", "index.html"), encoding="utf-8").read()
    pruefe("Live-3D: Einmessen in der Pause gesperrt", 'a==="sichern"){if(st.pause)' in seite and seite.count('data-l3k="mess"${st.pause?" disabled":""}') == 2 and seite.count('data-l3k="auto"${st.pause?" disabled":""}') == 2, "")
    pruefe("Live-3D: Kamera-Einmessung geprüft, Umriss nicht beim A1", live3d.kamera_pruefen(ok) == ok and not any(live3d.kamera_pruefen(x) for x in (None, ok[:7], ok[:7] + ["x"], ok[:6] + [0, 0], ok[:7] + [float("nan")]))
           and live3d.umriss_geht("h2c") and live3d.umriss_geht("x1c") and not live3d.umriss_geht("a1mini"), "")
    einmessen_pruefen(np, live3d)
    import drucker as dm
    d2 = dm.Drucker({"serial": "31B1"}, types.SimpleNamespace(log=print))
    d2._auftrag_speichern = lambda sofort=False: None
    d2.p = {"ams": {"tray_now": "1", "ams": [{"id": "0", "tray": [{"id": "0", "tray_type": "PLA", "tray_color": "00FF00FF"},
            {"id": "1", "tray_type": "PLA", "tray_color": "0000FFFF"}, {"id": "2", "tray_type": "PETG", "tray_color": "111111FF"}]}]}}
    fil = [{"id": 1, "typ": "PLA", "farbe": "#ff0000"}, {"id": 2, "typ": "PLA", "farbe": "#ffffff"}]
    d2.auftrag = {"datei": fil, "mapping": [0, 2]}
    x = live3d.filamente(d2)
    pruefe("Live-3D: Farbe der Rolle im Fach, bei unpassendem Material die aus der Druckdatei", [f["farbe"] for f in x] == ["#00ff00", "#ffffff"], x)
    d2.auftrag = {"datei": fil[:1]}
    x = live3d.filamente(d2, {"AMS 1 Fach 2": {"sorte": "Jayo PLA", "hex": "#0353BA", "eingetragen": True}})
    pruefe("Live-3D: ein Filament ohne Zuordnung – aktives Fach, Farbe aus dem Lager", x[0]["farbe"] == "#0353ba" and x[0]["name"] == "Jayo PLA", x)
    d2.live_farbe(0, "#123456")
    x = live3d.filamente(d2)[0]
    d2.live_farbe(0, "")
    y = live3d.filamente(d2)[0]
    pruefe("Live-3D: eigene Farbe geht vor und lässt sich zurückstellen", x["farbe"] == "#123456" and x["eigen"] and x["echt"] == "#0000ff"
           and y["farbe"] == "#0000ff" and not y["eigen"], (x, y))


def druckdatei_name_pruefen():
    """Druckdatei auch finden, wenn ihr Name länger ist als der Name des Drucks."""
    print("Druckdatei-Namen")
    sys.path.insert(0, os.path.join(REPO, "server"))
    import drucker as dm
    pruefe("Druckdatei passt trotz abweichendem Namen",
           dm.datei_passt("Woven Planter", "/cache/Woven_Planter_-_Drain_Hole_and_Tray_Plate.gcode.3mf")
           and not dm.datei_passt("Woven Planter", "/cache/Poinsettia_Pot.gcode.3mf")
           and not dm.datei_passt("Woven Planter", "/cache/Woven_Planter.gcode"), "")


def studio_profile_pruefen():
    """Eigene Studio-Profile: je filament_id genau ein Eintrag, Name ohne „@Drucker“, Listenfelder entpackt."""
    print("Studio-Profile")
    sys.path.insert(0, os.path.join(REPO, "server"))
    try:
        import bambu_fm
    except Exception as e:
        return pruefe("bambu_fm lädt", False, e)
    alt = bambu_fm._anfrage
    bambu_fm._anfrage = lambda c, m, p, r=None, timeout=25: {"filament": {"private": [
        {"filament_id": "P1a", "name": "Flashforge PLA Pro @BBL H2S", "filament_type": ["PLA"], "filament_vendor": ["Flashforge"]},
        {"filament_id": "P1a", "name": "Flashforge PLA Pro @BBL A1M", "filament_type": ["PLA"]},
        {"filament_id": "", "name": "ohne id"}, {"filament_id": "P2b", "name": "Jayo PETG", "filament_type": "PETG"}]}}
    try:
        l = bambu_fm.studio_profile({"token": "x"}, neu=True)
    finally:
        bambu_fm._anfrage = alt
    pruefe("Studio-Profile: eins je ID, Name ohne @Drucker", [(x["id"], x["name"], x["typ"]) for x in l] ==
           [("P1a", "Flashforge PLA Pro", "PLA"), ("P2b", "Jayo PETG", "PETG")], l)


def waage_ui_pruefen():
    """Weboberfläche der Waage über SchichtLohn: feste Pfade bekommen den Vorsatz, Aufrufe an SchichtLohn selbst nicht."""
    print("Waage-Oberfläche durchreichen")
    code = (
        "import sys; sys.path.insert(0, %r)\n"
        "import waagen as w\n"
        "t = b'<link href=\"/static/s.css\">fetch(\"/api/ams\");post(\\'/api/tara\\');i.src=`/api/hersteller_bild?a`;fetch(slBasis() + \"/api/daten/notizen\");url(\"/static/f.ttf\")'\n"
        "r = w.waage_ui_umschreiben(t, 'filamentwaage')\n"
        "print(r.count(b'/waage-ui/filamentwaage/') == 5 and b'slBasis() + \"/api/daten' in r and w.waage_ui_umschreiben(b'\"/api/x', 'w', '/i/k') == b'\"/i/k/waage-ui/w/api/x')\n"
        % os.path.join(REPO, "server"))
    tmp = tempfile.mkdtemp()
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       env=dict(os.environ, DB=os.path.join(tmp, "s.db")), cwd=tmp)
    pruefe("Pfade der Waagen-Oberfläche werden umgeschrieben", r.stdout.strip().endswith("True"), r.stdout + r.stderr[-800:])


def schichtfotos_pruefen():
    """Schichtfotos: ein ausgefallenes Kamerabild wird nachgeholt, eine hängende Schichtnummer liefert Bilder nach Zeit."""
    print("Schichtfotos")
    r = subprocess.run([sys.executable, os.path.join(HIER, "schichtfotos_test.py"), os.path.join(REPO, "server")],
                       capture_output=True, text=True, timeout=60)
    pruefe("Schichtfotos: Fehlversuch nachgeholt, Bilder auch ohne Schichtmeldung", r.stdout.strip().endswith("True"), r.stdout + r.stderr[-800:])


def etikettwerk_motive_pruefen():
    """Etikettwerk: Skript ohne Syntaxfehler, Weihnachts- und Erzgebirgsmotive da, Vorlagen nutzen nur vorhandene Motive."""
    import re
    js = open(os.path.join(REPO, "homeassistant", "etikettwerk-card.js"), encoding="utf-8").read()
    a = js.index("<script>\nconst PRINTERS") + len("<script>")
    with tempfile.TemporaryDirectory() as tmp:
        d = os.path.join(tmp, "ew.js")
        with open(d, "w", encoding="utf-8") as f:
            f.write(js[a:js.index("</script>", a)])
        r = subprocess.run(["node", "--check", d], capture_output=True, text=True)
    pruefe("Etikettwerk: Oberfläche ohne Syntaxfehler", r.returncode == 0, r.stderr[-600:])
    block = js[js.index("const MOTIVE=["):js.index("].map(([id,name,z,gruppe")]
    ids = re.findall(r'^  \["([a-z]+)","', block, re.M)
    erz = re.findall(r'^  \["([a-z]+)",.*"e"\],?$', block, re.M)
    pruefe("Etikettwerk: Motive vollständig und ohne Doppelte", len(ids) >= 25 and len(set(ids)) == len(ids) and len(erz) >= 9, f"{len(ids)} Motive, {len(erz)} Erzgebirge")
    genutzt = set(re.findall(r'motivEl\("([a-z]+)"', js))
    pruefe("Etikettwerk: Vorlagen nutzen nur vorhandene Motive", genutzt and genutzt <= set(ids), str(genutzt - set(ids)))
    werte = set(re.findall(r'<option value="([a-z]+)"', js[js.index('<select id="tpl">'):js.index("</select>", js.index('<select id="tpl">'))]))
    fehlen = [w for w in werte if w != "leer" and f'name==="{w}"' not in js]
    pruefe("Etikettwerk: jede Vorlage der Liste ist hinterlegt", not fehlen, str(fehlen))


def main():
    ohne_browser = "--ohne-browser" in sys.argv
    dockerfile_pruefen()
    aufteilung_pruefen()
    signale_pruefen()
    leerspulen_pruefen()
    repetier_pruefen()
    repetier_touch_pruefen()
    waage_ui_pruefen()
    schichtfotos_pruefen()
    etikettwerk_motive_pruefen()
    abbruch_pruefen()
    knoepfe_pruefen()
    gewicht_pruefen()
    meldewerk_alexa_pruefen()
    studio_profile_pruefen()
    druckdatei_name_pruefen()
    live3d_pruefen()
    ohne_kopf_pruefen()
    fehlercodes_pruefen()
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
            zurueckbuchen_pruefen(basis)
            for _ in range(10):  # abgerissene Verbindungen dürfen keinen Absturz ins Protokoll schreiben (Prüfung unten)
                s = socket.create_connection(("127.0.0.1", port), timeout=5)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                s.send(b"GET /ap")
                time.sleep(0.02)
                s.close()
            if not ohne_browser:
                browser_pruefen(basis)
    finally:
        proz.terminate()
        try:
            proz.wait(5)
        except Exception:
            proz.kill()
        log.close()
        protokoll = open(log.name).read()
        stelle = protokoll.find("Traceback")
        pruefe("Keine Abstürze im Server-Protokoll", stelle < 0, protokoll[max(0, stelle - 300):stelle + 2500])
        shutil.rmtree(tmp, ignore_errors=True)
    print()
    if FEHLER:
        print(f"{len(FEHLER)} Prüfung(en) fehlgeschlagen: " + ", ".join(FEHLER))
        sys.exit(1)
    print("Alles in Ordnung.")


if __name__ == "__main__":
    main()
