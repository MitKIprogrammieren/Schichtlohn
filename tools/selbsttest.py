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


def nachtrag_pruefen():
    """Käufe von Hand: vorhandene Sorte bekommt Spulen dazu, fehlende wird angelegt – und alles nur einmal."""
    print("Käufe nachtragen")
    code = (
        "import sys, json; sys.path.insert(0, %r)\n"
        "import zugang as z\n"
        "d = {'v': 2, 'hersteller': 'Filaxix', 'material': 'PETG', 'besonderheiten': ['GF'], 'farbe': 'Black', 'gewicht': 1000, 'spulen': 11, 'reste': [44]}\n"
        "z.liste_aendern(z.ENT, 'add_item', {'item': 'Filaxix PETG GF · Black', 'description': json.dumps(d)})\n"
        "a = z.hand_nachtrag(); b = z.hand_nachtrag()\n"
        "L = {i['summary']: z._desc(i) for i in z.liste_lesen(z.ENT)}\n"
        "fx = L['Filaxix PETG GF · Black']\n"
        "print(len(a) == len(z.HAND_KAEUFE) and b == [] and fx['spulen'] == 26 and fx['reste'] == [44] and 'pruefen' in fx "
        "and any(k.startswith('eSUN PLA Matt · Hell Khaki') for k in L))\n" % os.path.join(REPO, "server"))
    tmp = tempfile.mkdtemp()
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       env=dict(os.environ, DB=os.path.join(tmp, "s.db")), cwd=tmp)
    pruefe("Käufe werden genau einmal ins Lager gebucht", r.stdout.strip().endswith("True"), r.stdout[-800:] + r.stderr[-800:])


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


def kraftwerk_pruefen():
    """Kraftwerk: Rechenkern liefert die Lehrbuchwerte (Träger je Lagerung, Streckenlast, Schrauben)."""
    print("Kraftwerk")
    code = r"""
const fs = require("fs");
const h = fs.readFileSync(process.argv[1], "utf8");
const k = h.split("// RECHNUNG-START")[1].split("// RECHNUNG-ENDE")[0];
const T = new Function(k + ";return {querschnitt, traeger, schraube};")();
const q = T.querschnitt({art:"vkr", a:50, t:3}), EI = 210000*q.I, F = 1962, L = 2500;
const nah = (a, b) => Math.abs(a-b) <= Math.abs(b)*0.005;
const ss = T.traeger({L, EI, lager:"ss", lasten:[{x:L/2, F}]});
const ka = T.traeger({L, EI, lager:"ka", lasten:[{x:L, F}]});
const ee = T.traeger({L, EI, lager:"ee", lasten:[{x:L/2, F}]});
const eg = T.traeger({L, EI, lager:"eg", lasten:[{x:L/2, F}]});
const st = T.traeger({L, EI, lager:"ss", q:1});
const s = T.schraube({m:"M10", klasse:"8.8", n:1, fugen:1, gewinde:true, Fz:0, Fv:1000, t:0});
const ok = nah(q.I, 208492) && nah(ss.wmax, F*L**3/(48*EI)) && nah(ss.Mmax, F*L/4) && nah(ss.RA, F/2)
  && nah(ka.wmax, F*L**3/(3*EI)) && nah(ka.MA, F*L) && nah(ee.Mmax, F*L/8) && nah(eg.RA, 11*F/16)
  && nah(st.wmax, 5*L**4/(384*EI)) && nah(st.Mmax, L*L/8) && nah(s.FtRk, 0.9*800*58) && nah(s.FvRk, 0.6*800*58)
  && s.MA > 40 && s.MA < 55;
console.log(ok);
"""
    r = subprocess.run(["node", "-e", code, os.path.join(REPO, "kraftwerk", "index.html")], capture_output=True, text=True)
    pruefe("Kraftwerk rechnet Träger und Schrauben richtig", r.stdout.strip().endswith("true"), r.stdout[-600:] + r.stderr[-800:])


def lichtwerk_pruefen():
    """Lichtwerk: index.html passt zu src/, Lampen werden gebaut, Lichtstrahlen gehen frei durch die Projektionsschrift."""
    print("Lichtwerk")
    ordner = os.path.join(REPO, "lichtwerk")
    vorher = open(os.path.join(ordner, "index.html"), encoding="utf-8").read()
    subprocess.run([sys.executable, os.path.join(ordner, "build.py")], capture_output=True)
    nachher = open(os.path.join(ordner, "index.html"), encoding="utf-8").read()
    pruefe("Lichtwerk: index.html ist aus src/ gebaut", vorher == nachher, "python3 lichtwerk/build.py ausführen und index.html mitcommitten")
    schrift = None
    for wurzel in (os.path.join(REPO, "tools", "node_modules"), os.environ.get("NODE_PATH", "")):
        k = os.path.join(wurzel, "@fontsource", "nunito", "files", "nunito-latin-800-normal.woff") if wurzel else ""
        if k and os.path.exists(k) and os.path.exists(os.path.join(wurzel, "manifold-3d")):
            schrift, nm = k, wurzel
            break
    if not schrift:
        print("  (Geometrie-Test übersprungen – für ihn: cd tools && npm i manifold-3d@3.5.5 opentype.js@1.3.4 @fontsource/nunito@5.3.0)")
        return
    r = subprocess.run(["node", os.path.join(REPO, "tools", "lichtwerk_test.mjs"), os.path.join(ordner, "src", "lampe.js"), schrift, nm],
                       capture_output=True, text=True, cwd=os.path.join(REPO, "tools"))
    pruefe("Lichtwerk baut Lampen mit freien Lichtwegen", r.stdout.strip().endswith("true"), r.stdout[-600:] + r.stderr[-1200:])


def backwerk_pruefen():
    """Backwerk: index.html passt zu src/, Lebkuchen werden in vielen Varianten sauber gebaut."""
    print("Backwerk")
    ordner = os.path.join(REPO, "backwerk")
    vorher = open(os.path.join(ordner, "index.html"), encoding="utf-8").read()
    subprocess.run([sys.executable, os.path.join(ordner, "build.py")], capture_output=True)
    nachher = open(os.path.join(ordner, "index.html"), encoding="utf-8").read()
    pruefe("Backwerk: index.html ist aus src/ gebaut", vorher == nachher, "python3 backwerk/build.py ausführen und index.html mitcommitten")
    import re as _re
    skript = _re.findall(r'<script type="module">(.*?)</script>', nachher, _re.S)
    tmp = os.path.join(tempfile.gettempdir(), "backwerk_check.mjs")
    open(tmp, "w", encoding="utf-8").write(skript[0] if skript else "")
    r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
    pruefe("Backwerk: Seite ist gültiges JavaScript", bool(skript) and r.returncode == 0, r.stderr[-600:])
    schrift = None
    for wurzel in (os.path.join(REPO, "tools", "node_modules"), os.environ.get("NODE_PATH", "")):
        k = os.path.join(wurzel, "@fontsource", "nunito", "files", "nunito-latin-900-normal.woff") if wurzel else ""
        if k and os.path.exists(k) and os.path.exists(os.path.join(wurzel, "manifold-3d")):
            schrift, nm = k, wurzel
            break
    if not schrift:
        print("  (Geometrie-Test übersprungen – für ihn: cd tools && npm i manifold-3d@3.5.5 opentype.js@1.3.4 @fontsource/nunito@5.3.0 fflate@0.8.3)")
        return
    r = subprocess.run(["node", os.path.join(REPO, "tools", "backwerk_test.mjs"), os.path.join(ordner, "src", "keks.js"), schrift, nm],
                       capture_output=True, text=True, cwd=os.path.join(REPO, "tools"))
    pruefe("Backwerk baut Lebkuchen ohne Fehler, Vorlage tauscht Name und Jahr", r.stdout.strip().endswith("true"), r.stdout[-600:] + r.stderr[-1200:])


def piwerk_befehle_pruefen():
    """Piwerk: System-Befehle stehen oben, Repetier-Befehle nur bei erkanntem Repetier, Skripte sind gültiges bash."""
    print("Piwerk Befehle")
    src = open(os.path.join(REPO, "werke", "piwerk.py"), encoding="utf-8").read().split("\ndef lade_konfig")[0]
    g = {}
    exec(compile(src, "piwerk.py", "exec"), g)
    B = g["BEFEHLE"]
    pruefe("Piwerk hat Update, Suchen, Neustart und Repetier-Update",
           all(k in B for k in ("sys-update", "sys-pruefen", "sys-neustart", "rep-update")))
    pruefe("Repetier-Befehle hängen an der erkannten App „repetier“",
           all(B[k][3] == "repetier" for k in B if k.startswith("rep-")) and "repetier," in g["STATUS_SKRIPT"])
    fehler = [k for k, v in B.items() if subprocess.run(["bash", "-n"], input=v[2], text=True, capture_output=True).returncode]
    pruefe("Alle Piwerk-Befehle sind gültiges bash", not fehler, ", ".join(fehler))
    html = open(os.path.join(REPO, "pulswerk", "index.html"), encoding="utf-8").read()
    pruefe("Pulswerk: Backup-Knopf und Pi-System im Befehle-Fenster", 'id="b_sich"' in html and "Pi-System" in html)
    pruefe("Repetier Touch installieren und GUI neu starten aus Piwerk", "repetier-touch/install.sh" in B["rep-touch"][2] and "rep-gui" in B)


def pulswerk_strom_pruefen():
    """Strom-Wächter (Messdienst): Ausfall nur bei Zinto auf Batterie oder Fühler weg + Router da, Herunterfahren
    nur scharf; Pulswerk-Server: Steckdosen-Belegung wird geprüft, Token nie ausgeliefert."""
    print("Pulswerk Strom")
    code = r"""
import sys, os, threading, time, importlib.util, json
tmp = sys.argv[1]
os.environ.update(STROM_DATEI=os.path.join(tmp, "strom.json"), STROM_INTERVALL="1", DATEN=tmp)
def laden(n):
    spec = importlib.util.spec_from_file_location(n, os.path.join(%r, n + ".py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
s = laden("sensor")
aus = []
s.subprocess.Popen = lambda a: aus.append(a)
lage = {"nut": "OL", "fu": True, "ro": True}
s.nut_lesen = lambda h, p, u: ("zinto", {"ups.status": lage["nut"], "ups.load": "17"})
s.ping = lambda ip: ((lage["fu"] if ip == "fu" else lage["ro"]), 1.0)
s.strom_konfig_setzen({"fuehler_ip": "fu", "router_ip": "ro", "wartezeit_min": 1, "snmp_host": "", "nut_host": "nut"})
def tick():
    s.STROM_WECKER.set(); time.sleep(0.4)
threading.Thread(target=s.waechter_schleife, daemon=True).start(); time.sleep(0.4)
erg = []
erg.append(s.STROM["zustand"] == "ok")
lage.update(fu=False); tick(); erg.append(s.STROM["zustand"] == "ok")            # Zinto am Netz zählt mehr als der Fühler
lage.update(nut="OB"); tick(); erg.append(s.STROM["zustand"] == "ausfall")
lage.update(nut="OB LB"); tick(); erg.append(s.STROM["zustand"] == "nicht_scharf" and not aus)
lage.update(nut="OL", fu=True); tick(); erg.append(s.STROM["zaehler"] == 0)
s.nut_lesen = lambda h, p, u: (_ for _ in ()).throw(OSError("weg"))
lage.update(fu=False, ro=False); tick(); erg.append(s.STROM["zustand"] == "unklar")
try:
    s.strom_konfig_setzen({"fuehler_ip": "1;rm -rf /"}); erg.append(False)
except ValueError:
    erg.append(True)
p = laden("server")
k = p.strom_speichern({"ha_token": "geheim", "geraete": [{"name": "NUC", "ort": "es400:1"}, {"name": "H2C", "sensor": "sensor.h2c_power", "gruppe": "drucker"}]})
erg.append(k["geraete"][0]["ort"] == "es400:1" and k["geraete"][1]["ort"] == "wand")
erg.append("geheim" not in json.dumps(p.strom_daten()))
try:
    p.strom_speichern({"geraete": [{"name": "A", "ort": "zinto:2"}, {"name": "B", "ort": "zinto:2"}]}); erg.append(False)
except ValueError:
    erg.append(True)
# SNMP: OID hin und zurück, USV-Werte aus der UPS-MIB
erg.append(s._oid_text(s._ber_oid("1.3.6.1.2.1.33.1.4.4.1.5.1")[2:]) == "1.3.6.1.2.1.33.1.4.4.1.5.1")
s.snmp_get = lambda h, c, o: {o[i]: v for i, v in enumerate(["ZINTO", 2, 0, 42, 100, 229, 5, 230, 0, 17, 900])}
u = s.snmp_usv("x", "public")
erg.append(u["batterie"] and u["watt"] == 153 and u["laufzeit_s"] == 2520 and u["akku"] == 100)
# MQTT: Paketlänge und Zuordnung der Stecker (eingetragener Name oder gleicher Gerätename)
erg.append(p._mqtt_paket(0x30, b"x" * 200)[:3] == bytes([0x30, 0xC8, 0x01]))
p.MQTT.update(verbunden=True, geraete={"H2C": {"w": 31.0, "t": time.time()}, "Drucker-A1": {"w": 4.5, "t": time.time()}})
w = p.mqtt_watt({"geraete": [{"id": "a", "name": "h2c"}, {"id": "b", "name": "A1 mini", "z2m": "Drucker-A1"}, {"id": "c", "name": "NUC"}]})
erg.append(w == {"a": 31.0, "b": 4.5})
p.strom_speichern({"mqtt_pass": "pw123"})
erg.append("pw123" not in json.dumps(p.strom_daten()))
print(erg, all(erg))
""" % os.path.join(REPO, "pulswerk")
    tmp = tempfile.mkdtemp()
    r = subprocess.run([sys.executable, "-c", code, tmp], capture_output=True, text=True, timeout=60)
    shutil.rmtree(tmp, ignore_errors=True)
    pruefe("Strom-Wächter entscheidet richtig und fährt nur scharf herunter", r.stdout.strip().endswith("True"),
           r.stdout[-600:] + r.stderr[-800:])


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
            if name == "Desktop":
                umbuchen_pruefen(pg, basis)
                notizen_pruefen(pg, basis)
            stil = pg.evaluate("()=>{designSetzen({stil:'waage',modus:'dunkel'});const r=getComputedStyle(document.documentElement);const w=[r.getPropertyValue('--bg').trim(),r.getPropertyValue('--f-body').includes('Montserrat')];designSetzen({stil:'',modus:'auto'});return w}")
            pruefe(f"Stil „Waage“ ({name}) wird angewendet", stil == ["#0e1014", True], stil)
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


def werke_fern_pruefen():
    """Werke-Erweiterung „Fern-LXCs“: lädt, meldet ihre Werkzeuge an und steht in dateien.txt."""
    print("Werke Fern-LXCs")
    code = r"""
import importlib.util, sys, types
sp = importlib.util.spec_from_file_location("fern", sys.argv[1]); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m)
sw = types.SimpleNamespace(WERKZEUGE=[], W_NACH_NAME={"lxc_anlegen": ("lxc_anlegen", "", {}, [], False, lambda a: {})})
n = m.erweitern(sw)
namen = [w[0] for w in sw.WERKZEUGE]
gut = n == len(namen) and {"fern_lxc_anlegen", "fern_stack_speichern", "fern_kopieren", "fern_liste"} <= set(namen)
gut = gut and all(len(w) == 6 and callable(w[5]) for w in sw.WERKZEUGE)
try: m._sauber("Böse Name"); gut = False
except RuntimeError: pass
print(gut)
"""
    pfad = os.path.join(REPO, "werke", "server", "erweiterungen", "fern.py")
    r = subprocess.run([sys.executable, "-c", code, pfad], capture_output=True, text=True)
    liste = open(os.path.join(REPO, "werke", "server", "dateien.txt")).read().split()
    pruefe("Fern-LXCs: Erweiterung lädt und meldet ihre Werkzeuge an", r.stdout.strip().endswith("True"), r.stdout[-600:] + r.stderr[-800:])
    pruefe("Fern-LXCs: in dateien.txt eingetragen", "erweiterungen/fern.py" in liste, liste)


def mcpserver_pruefen():
    """mcpserver: startet, schützt /mcp mit dem Schlüssel und meldet seine Proxmox-Werkzeuge an."""
    print("mcpserver")
    port = frei()
    env = dict(os.environ, PORT=str(port), MCP_SCHLUESSEL="testschluessel", PVE_TOKEN="", SELBST_VMID="108")
    proc = subprocess.Popen([sys.executable, os.path.join(REPO, "mcpserver", "server.py")], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        basis = "http://127.0.0.1:%d" % port
        for _ in range(50):
            try:
                urllib.request.urlopen(basis + "/gesund", timeout=1).read()
                break
            except Exception:
                time.sleep(0.1)
        def post(pfad, rumpf):
            req = urllib.request.Request(basis + pfad, data=json.dumps(rumpf).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status, json.loads(r.read() or b"null")
            except urllib.error.HTTPError as e:
                return e.code, None
        code, _ = post("/mcp/falsch", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        pruefe("mcpserver: falscher Schlüssel wird abgewiesen", code == 404, code)
        code, d = post("/mcp/testschluessel", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        namen = {t["name"] for t in (d or {}).get("result", {}).get("tools", [])}
        pruefe("mcpserver: Werkzeuge angemeldet", {"gaeste_liste", "gast_aktion", "werke_neustart", "host_status"} <= namen, namen)
        code, d = post("/mcp/testschluessel", {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                               "params": {"name": "gast_aktion", "arguments": {"vmid": 108, "aktion": "stop"}}})
        erg = (d or {}).get("result", {})
        pruefe("mcpserver: ohne Token sauberer Fehler statt Absturz", erg.get("isError") is True, erg)
    finally:
        proc.terminate()
        proc.wait(5)


def duesenwerk_pruefen():
    """Düsenwerk: Python übersetzbar, Oberfläche ohne Syntaxfehler, Profile mit Vererbung und Vorlagen auflösbar."""
    print("Düsenwerk")
    ordner = os.path.join(REPO, "duesenwerk")
    for n in ("server.py", "slicer.py", "drucker.py", "profile.py"):
        r = subprocess.run([sys.executable, "-m", "py_compile", os.path.join(ordner, n)], capture_output=True, text=True)
        pruefe(f"Düsenwerk: {n} übersetzbar", r.returncode == 0, r.stderr[-600:])
    html = open(os.path.join(ordner, "static", "index.html"), encoding="utf-8").read()
    js = html.split("<script>")[1].split("</script>")[0]
    tmp = tempfile.mkdtemp(prefix="dw-")
    with open(os.path.join(tmp, "a.js"), "w", encoding="utf-8") as f:
        f.write(js)
    r = subprocess.run(["node", "--check", os.path.join(tmp, "a.js")], capture_output=True, text=True)
    pruefe("Düsenwerk: Oberfläche ohne Syntaxfehler", r.returncode == 0, r.stderr[-600:])
    # Mini-Profilbaum: Kind erbt vom Eltern und holt eine Vorlage per include
    for t in ("machine", "process", "filament"):
        os.makedirs(os.path.join(tmp, "BBL", t))
    def schreib(t, name, d):
        with open(os.path.join(tmp, "BBL", t, name + ".json"), "w", encoding="utf-8") as f:
            json.dump({"name": name, **d}, f)
    schreib("machine", "basis", {"instantiation": "false", "nozzle_diameter": ["0.4"], "machine_start_gcode": "alt"})
    schreib("machine", "Bambu Lab H2S vorlage", {"instantiation": "false", "machine_start_gcode": "START"})
    schreib("machine", "Bambu Lab H2S 0.4 nozzle", {"inherits": "basis", "include": ["Bambu Lab H2S vorlage"], "printer_model": "Bambu Lab H2S"})
    schreib("process", "0.20mm Standard @BBL H2S", {"compatible_printers": ["Bambu Lab H2S 0.4 nozzle"], "layer_height": "0.2"})
    code = ("import sys;sys.path.insert(0,sys.argv[1]);from profile import Bibliothek;b=Bibliothek(sys.argv[2]);"
            "m=b.fuer_cli('Bambu Lab H2S 0.4 nozzle');"
            "print(m['machine_start_gcode']=='START' and m['nozzle_diameter']==['0.4'] and m['from']=='system' and 'inherits' not in m"
            " and b.maschinen('H2S')==['Bambu Lab H2S 0.4 nozzle'] and b.passend('process','Bambu Lab H2S 0.4 nozzle')==['0.20mm Standard @BBL H2S'])")
    r = subprocess.run([sys.executable, "-c", code, ordner, os.path.join(tmp, "BBL")], capture_output=True, text=True)
    pruefe("Düsenwerk: Profile mit Vererbung und Vorlagen aufgelöst", r.stdout.strip().endswith("True"), r.stdout[-400:] + r.stderr[-800:])
    farbwerk_pruefen(ordner, tmp)
    shutil.rmtree(tmp, ignore_errors=True)


def werkstatt_pruefen():
    """Werkstatt: Server und Teilwerk-Kern übersetzbar, Oberfläche ohne Syntaxfehler, Bambu-Bemalung richtig gelesen."""
    print("Werkstatt")
    ordner = os.path.join(REPO, "werkstatt")
    for n in ("server.py", os.path.join("teilwerk", "__init__.py"), os.path.join("teilwerk", "kurven.py")):
        r = subprocess.run([sys.executable, "-m", "py_compile", os.path.join(ordner, n)], capture_output=True, text=True)
        pruefe(f"Werkstatt: {n} übersetzbar", r.returncode == 0, r.stderr[-600:])
    tmp = tempfile.mkdtemp(prefix="ws-")
    ziel = os.path.join(tmp, "app.mjs")
    shutil.copy(os.path.join(ordner, "static", "app.js"), ziel)
    r = subprocess.run(["node", "--check", ziel], capture_output=True, text=True)
    pruefe("Werkstatt: Oberfläche ohne Syntaxfehler", r.returncode == 0, r.stderr[-600:])
    html = open(os.path.join(ordner, "static", "index.html"), encoding="utf-8").read()
    pruefe("Werkstatt: Seite bindet app.js und three.js ein", "./app.js" in html and "three.module.min.js" in html)
    # Bemalung: Bambu-Codes -> Filamentnummer (gleiche Regel wie Teilwerk-Export, nur rückwärts)
    import ast as _ast
    quelle = open(os.path.join(ordner, "server.py"), encoding="utf-8").read()
    pruefe("Werkstatt: 3MF-Bemalung wird gelesen", "paint_color" in quelle and "def code_zu_fil" in quelle)
    shutil.rmtree(tmp, ignore_errors=True)


def fundwerk_pruefen():
    """Fundwerk: Server übersetzbar, Stack lädt ihn aus dem Repo, Oberfläche ohne Syntaxfehler, Einträge aus Beispiel-JSON."""
    print("Fundwerk")
    ordner = os.path.join(REPO, "fundwerk")
    r = subprocess.run([sys.executable, "-m", "py_compile", os.path.join(ordner, "server.py")], capture_output=True, text=True)
    pruefe("Fundwerk: server.py übersetzbar", r.returncode == 0, r.stderr[-600:])
    quelle = open(os.path.join(ordner, "server.py"), encoding="utf-8").read()
    stack = open(os.path.join(REPO, "nuc", "stacks", "fundwerk", "compose.yaml"), encoding="utf-8").read()
    pruefe("Fundwerk: Stack holt server.py aus dem Repo", "fundwerk/server.py" in stack and "8107:8107" in stack)
    html = open(os.path.join(ordner, "index.html"), encoding="utf-8").read()
    tmp = tempfile.mkdtemp(prefix="fw-")
    with open(os.path.join(tmp, "fw.js"), "w", encoding="utf-8") as f:
        f.write(html.split("<script>")[1].split("</script>")[0])
    r = subprocess.run(["node", "--check", os.path.join(tmp, "fw.js")], capture_output=True, text=True)
    pruefe("Fundwerk: Oberfläche ohne Syntaxfehler", r.returncode == 0, r.stderr[-600:])
    pruefe("Fundwerk: Seite trägt den Namen (Server prüft das beim Laden)", "Fundwerk" in html)
    os.environ.setdefault("DATEN", tmp)
    sys.path.insert(0, ordner)
    try:
        import importlib
        fw = importlib.import_module("server")
        pr = {"data": {"morePrints": {"items": [{"id": 5, "name": "Clip", "slug": "clip", "likesCount": 9, "image": {"filePath": "m/a.jpg"},
                                                  "user": {"publicUsername": "T"}}]}}}
        e = fw.eintraege("printables", pr, fw.pr_url, fw.PR_MEDIEN)
        pruefe("Fundwerk: Printables-Eintrag gelesen", e and e[0]["url"] == "https://www.printables.com/model/5-clip"
               and e[0]["bild"] == "https://media.printables.com/m/a.jpg" and e[0]["likes"] == 9, str(e))
        mw = {"hits": [{"id": 7, "title": "Snowman", "cover": "https://x/c.jpg", "likeCount": 3, "designCreator": {"name": "c"}}]}
        e = fw.eintraege("makerworld", mw, fw.mw_url)
        pruefe("Fundwerk: MakerWorld-Eintrag gelesen", e and e[0]["url"].endswith("/models/7") and e[0]["autor"] == "c", str(e))
        pruefe("Fundwerk: keine Bilder aus dem Heimnetz durchreichen", not fw.adresse_erlaubt("http://192.168.1.1/x.png"))
        pruefe("Fundwerk: Anmeldung per Kurzbefehl für alle Plattformen", set(q for _, q in fw.HOST_QUELLE) == set(fw.PLATTFORMEN)
               and "api/sitzung_empfangen" in html, "HOST_QUELLE und Kurzbefehl-Anleitung prüfen")
        pruefe("Fundwerk: ohne Anmeldung keine Sitzung", fw.sitzung_info("makerworld") == {"angemeldet": False})
    finally:
        sys.path.remove(ordner)
        sys.modules.pop("server", None)
    shutil.rmtree(tmp, ignore_errors=True)


def farbwerk_pruefen(ordner, tmp):
    """Farbwerk (im Düsenwerk): Oberfläche ohne Syntaxfehler, Bambu-Bemalung richtig kodiert, 3MF lesbar, Farben gefunden."""
    html = open(os.path.join(ordner, "static", "farbwerk.html"), encoding="utf-8").read()
    with open(os.path.join(tmp, "fw.mjs"), "w", encoding="utf-8") as f:
        f.write(html.split('<script type="module">')[1].split("</script>")[0])
    r = subprocess.run(["node", "--check", os.path.join(tmp, "fw.mjs")], capture_output=True, text=True)
    pruefe("Farbwerk: Oberfläche ohne Syntaxfehler", r.returncode == 0, r.stderr[-600:])
    kern = os.path.join(ordner, "static", "farbwerk-kern.js").replace("\\", "/")
    test = os.path.join(tmp, "fwtest.mjs")
    with open(test, "w", encoding="utf-8") as f:
        f.write(f"""import * as K from {json.dumps("file://" + kern)};
import {{ writeFileSync }} from "fs";
const b = [0, [1, 2, 3, [4, 5, 6, 7]], 2, 1];
const codes = [0, 1, 2, 7].map(K.bambuCode).join(",");
const rund = JSON.stringify(K.bambuLesen(K.bambuCode(b))) === JSON.stringify(b);
const z = K.kMeans(new Float32Array([0.3,0,0, 0.31,0,0, 0.9,0.1,0, 0.91,0.1,0]), new Float32Array([1,1,1,1]), 2).map(x => Math.round(x[0] * 10)).sort().join(",");
const pos = new Float32Array([0,0,0, 10,0,0, 0,10,0, 0,0,10]), idx = new Uint32Array([0,2,1, 0,1,3, 1,2,3, 0,3,2]);
writeFileSync({json.dumps(os.path.join(tmp, "fw.3mf"))}, K.modell3mf({{ pos, idx, baeume: [0, 1, [0, 1, 2, 1], 2], filamente: [{{ hex: "#FF0000" }}] }}));
console.log(JSON.stringify([codes, rund, z, K.oklabZuHex(K.hexZuOklab("#C0392B"))]));
""")
    r = subprocess.run(["node", test], capture_output=True, text=True)
    erwartet = '["4,8,0C,5C",true,"3,9","#C0392B"]'
    pruefe("Farbwerk: Bemalung kodiert wie Bambu Studio, Farben gefunden", r.stdout.strip() == erwartet, r.stdout[-300:] + r.stderr[-600:])
    try:
        import zipfile
        with zipfile.ZipFile(os.path.join(tmp, "fw.3mf")) as z3:
            m = z3.read("3D/3dmodel.model").decode()
            ok = z3.testzip() is None and m.count('paint_color="') == 4 and 'paint_color="480C83"' in m and "[Content_Types].xml" in z3.namelist()
    except Exception as e:  # noqa: BLE001
        ok, m = False, str(e)
    pruefe("Farbwerk: 3MF lesbar und bemalt", ok, m[-400:])


def modelbrowser_nas_suche_pruefen():
    """ModelBrowser: „Auf NAS suchen“ findet Dateien, überspringt Doppelte und kopiert nur Dateien aus dem Verzeichnis."""
    tmp = tempfile.mkdtemp()
    try:
        for rel in ("suche/DS1819-Cloud/Tauschen/Flexi Factory Mini Skeleton.zip", "suche/DS1819-Cloud/#recycle/Flexi Factory Mini Skeleton.zip",
                    "suche/DS1819-Cloud/Huhn.stl", "daten/Flexi Factory/Skeleton/info.json"):
            os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
            with open(os.path.join(tmp, rel), "w") as f:
                f.write("{}")
        code = ("import json, server as s; s.such_index_bauen(); t = s.nas_suche('Skeleton', 'Flexi Factory')['treffer']; "
                "s.AUFTRAEGE['x'] = {}; s.nas_uebernehmen('x', 'Flexi Factory', 'Skeleton', [t[0]['pfad']]); "
                "assert s.netz_datei({'n': '/etc/passwd'}) is None and s.netz_datei({'n': 'DS1819-Cloud/Huhn.stl'}).endswith('Huhn.stl'); "
                "s.konten_lesen = lambda: {'dropbox': {'links': [{'name': 'A', 'url': 'https://www.dropbox.com/sh/x'}]}}; "
                "assert s.dbx_teile('dbx:A:/b/c.stl') == ('https://www.dropbox.com/sh/x', '/b/c.stl') and not s.dbx_teile('dbx:B:/c.stl') and not s.dbx_teile('dbx:A:/x.exe'); "
                "w = s.such_datei_ok and s.auf_nas('flexi factory mini skeleton.ZIP', 2); assert len(w) == 2 and '#recycle' in w[1]; "
                "assert s.nas_gleich('Huhn.stl', 2, s.dbx_pruefsumme(w[0])) and not s.nas_gleich('Huhn.stl', 2, 'x'); "
                "s.meldungen_setzen({'telegram': False}); m = s.meldungen_lesen(); assert m['version'] and not m['telegram']; import time as t2; um = lambda h: t2.mktime((2026, 12, 8, h, 0, 0, 0, 0, -1)); "
                "assert s.meld_ruhe(m, um(23)) and s.meld_ruhe(m, um(5)) and not s.meld_ruhe(m, um(12)); m['wann'] = 'tag'; x = {'zeit': um(12)}; "
                "assert not s.meld_faellig(x, m, um(17)) and s.meld_faellig(x, m, um(19)) and not s.meld_faellig({'zeit': um(19)}, m, um(20)); "
                "import os; k = os.path.join(s.DATEN, 'Koza Design', 'Iguana'); os.makedirs(k); s.info_setzen(k, titel='Iguana'); "
                "assert s.designer_patreon() == 1 and s.designer_patreon() == 0 and 'patreon.com/KozaDesign' in s.info_lesen(k)['beschreibung']; os.makedirs(os.path.join(s.DATEN, 'PA1 Maker', 'a')); os.makedirs(os.path.join(s.DATEN, 'PA1 Maker', 'b')); r = [x[0] for x in s.designer_reihenfolge()]; assert r.index('Koza Design') < r.index('PA1 Maker'); "
                "print(json.dumps([[x['ort'] for x in t], s.AUFTRAEGE['x'].get('status'), s.nas_ordner('DS1819-Cloud')['ordner'], "
                "s.such_datei_ok('/etc/passwd.stl'), s.such_datei_ok('../daten/Flexi Factory/Skeleton/Daten/Flexi Factory Mini Skeleton.zip')]))")
        e = subprocess.run([sys.executable, "-B", "-c", code], cwd=os.path.join(REPO, "modelbrowser"), capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, DATEN=os.path.join(tmp, "daten"), SUCHE_LOKAL=os.path.join(tmp, "suche")))
        letzte = (e.stdout.strip().splitlines() or [""])[-1]
        da = os.path.isfile(os.path.join(tmp, "daten/Flexi Factory/Skeleton/Daten/Flexi Factory Mini Skeleton.zip"))
        pruefe("ModelBrowser: NAS durchsuchen und blättern", letzte == '[["DS1819 \\u00b7 Tauschen"], "fertig", ["Tauschen", "#recycle"], false, false]' and da, letzte + e.stderr[-500:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


GDRIVE_TEST = r"""
import io, json, os, urllib.request, server as s
ORDNER = {
 'WURZEL00001': ('Bonus Files', [('folders', 'UNTER0000001', 'MMM_Bonus_Files')]),
 'UNTER0000001': ('MMM_Bonus_Files', [('folders', 'KEYS00000001', 'Keychains'), ('file', 'DATEI0000001', 'MMMini_Jackalopes.zip'), ('file', 'DATEI0000002', 'Lies mich.txt')]),
 'KEYS00000001': ('Keychains', [('file', 'DATEI0000003', 'Kuh &amp; Co.stl')]),
}
def seite(fid):
    t, e = ORDNER[fid]
    z = ''.join('<div class="flip-entry" id="entry-%s" tabindex="0"><a href="https://drive.google.com/%s" target="_blank"><div class="flip-entry-info"><div class="flip-entry-title">%s</div></div></a><div class="flip-entry-last-modified"><div>Jul 13</div></div></div>'
                % (i, ('drive/folders/' + i) if a == 'folders' else ('file/d/%s/view?usp=drive_web' % i), n) for a, i, n in e)
    return '<html><head><title>%s</title></head><body>%s</body></html>' % (t, z)
class Antwort(io.BytesIO):
    def __init__(self, daten, art, url): super().__init__(daten); self.headers = {'Content-Type': art, 'Content-Length': str(len(daten))}; self.url = url
    def geturl(self): return self.url
    def __enter__(self): return self
    def __exit__(self, *a): self.close()
ABRUFE = []
def oeffnen(req, timeout=0):
    u = req.full_url; ABRUFE.append(u)
    if 'embeddedfolderview' in u:
        return Antwort(seite(u.split('id=')[1]).encode(), 'text/html', u)
    if 'uuid=abc' in u:
        return Antwort(b'ZIPINHALT', 'application/octet-stream', u)
    if 'DATEI0000001' in u:
        return Antwort(b'<html><form id="download-form" action="https://drive.usercontent.google.com/download" method="get"><input type="hidden" name="id" value="DATEI0000001"><input type="hidden" name="confirm" value="t"><input type="hidden" name="uuid" value="abc"></form></html>', 'text/html; charset=utf-8', u)
    return Antwort(b'STL', 'application/octet-stream', u)
urllib.request.urlopen = oeffnen
K = {}
s.konten_lesen = lambda: json.loads(json.dumps(K)); s.konten_schreiben = lambda k: (K.clear(), K.update(k))
try:
    s.gdr_aktion({'aktion': 'link', 'url': 'https://example.com/drive/folders/WURZEL00001'}); raise SystemExit('fremder Link angenommen')
except ValueError:
    pass
st = s.gdr_aktion({'aktion': 'link', 'url': 'https://drive.google.com/drive/folders/WURZEL00001?usp=sharing'})
assert st['gdrive']['links'] == ['Bonus Files'], st
assert s.gdr_liste('')['ordner'] == [{'t': 'Bonus Files', 'rel': 'gdr/Bonus Files'}]
l = s.gdr_liste('Bonus Files/MMM_Bonus_Files')            # kalter Zwischenspeicher: von oben her gesucht
assert [o['t'] for o in l['ordner']] == ['Keychains'] and [f['name'] for f in l['dateien']] == ['MMMini_Jackalopes.zip'], l
pf = l['dateien'][0]['pfad']; assert s.gdr_teile(pf) == ('DATEI0000001', 'MMMini_Jackalopes.zip')
assert not s.gdr_teile('gdr:Fremd:DATEI0000001:a.zip') and not s.gdr_teile('gdr:Bonus Files:DATEI0000001:a.exe') and not s.gdr_teile('gdr:Bonus Files:../x:a.zip')
alle = s.ordner_dateien('gdr/Bonus Files/MMM_Bonus_Files')
assert sorted(x[1] for x in alle) == ['Kuh & Co.stl', 'MMMini_Jackalopes.zip'], alle
z = os.path.join(s.DATEN, 'ziel'); a = {}
assert s.datei_holen(pf, 'MMMini_Jackalopes.zip', 0, z, a) and not s.datei_holen(pf, 'MMMini_Jackalopes.zip', 0, z, a)
assert open(os.path.join(z, 'MMMini_Jackalopes.zip'), 'rb').read() == b'ZIPINHALT' and os.listdir(z) == ['MMMini_Jackalopes.zip']
j = os.path.join(s.DATEN, 'Matmire Makes', 'Jackalopes'); os.makedirs(j); s.info_setzen(j, titel='Mini Jackalopes')
s.ordner_starten('Matmire Makes', ['gdr/Bonus Files/MMM_Bonus_Files', 'gdr/Fremd/x'])
import time
for _ in range(100):
    if not s.ORDNER_LAUF['laeuft']: break
    time.sleep(0.1)
d = os.path.join(s.DATEN, 'Matmire Makes', 'MMM_Bonus_Files')
assert os.listdir(os.path.join(d, 'Daten')) == ['Kuh & Co.stl'] and s.info_lesen(d)['quelle'] == 'Google Drive', s.ORDNER_LAUF
assert os.listdir(os.path.join(j, 'Daten')) == ['MMMini_Jackalopes.zip'], 'Archiv nicht dem vorhandenen Modell zugeordnet'
st = s.gdr_aktion({'aktion': 'weg', 'name': 'Bonus Files'}); assert st['gdrive']['links'] == [] and not s.gdr_teile(pf)
print('GDRIVE OK')
"""


def modelbrowser_gdrive_pruefen():
    """ModelBrowser: geteilte Google-Drive-Ordner einbinden, durchblättern und Dateien (auch große) laden."""
    tmp = tempfile.mkdtemp()
    try:
        e = subprocess.run([sys.executable, "-B", "-c", GDRIVE_TEST], cwd=os.path.join(REPO, "modelbrowser"), capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, DATEN=os.path.join(tmp, "daten"), SUCHE_LOKAL=os.path.join(tmp, "suche")))
        pruefe("ModelBrowser: Google-Drive-Ordner einbinden und laden", e.stdout.strip().endswith("GDRIVE OK"), e.stdout[-300:] + e.stderr[-800:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


ENTPACK_TEST = r"""
import io, json, os, shutil, subprocess, zipfile, server as s
D = s.DATEN
def modell(p, m, titel=None):
    o = os.path.join(D, p, m); os.makedirs(os.path.join(o, 'Daten'), exist_ok=True); s.info_setzen(o, titel=titel or m); return o
stl = b'solid x\n' + b'facet normal 0 0 0\n' * 2000
bild = b'\x89PNG' + b'0' * 20000
innen = io.BytesIO()
with zipfile.ZipFile(innen, 'w') as z:
    z.writestr('Innen.stl', stl + b'innen')
o = modell('Matmire Makes', 'Capybara')
with zipfile.ZipFile(os.path.join(o, 'Daten', 'MMM_Capybara.zip'), 'w') as z:
    z.writestr('Capybara/Body.stl', stl); z.writestr('Teile/Body.stl', stl + b'anders'); z.writestr('__MACOSX/._Body.stl', b'x')
    z.writestr('Bilder/foto.png', bild); z.writestr('liesmich.txt', 'Danke fuers Drucken!'); z.writestr('../../boese.stl', stl)
    z.writestr('Mehr.zip', innen.getvalue()); z.writestr('virus.exe', b'MZ')
p3 = modell('3D Sets', 'Land Cruiser')
with zipfile.ZipFile(os.path.join(p3, 'Daten', 'LC.zip'), 'w') as z:
    z.writestr('LC.stl', stl)
o7 = modell('Matmire Makes', 'Gecko')
if s.entpacker_programm():
    os.makedirs('/tmp/7zquelle', exist_ok=True); open('/tmp/7zquelle/Gecko.3mf', 'wb').write(b'PK3mf' * 100)
    subprocess.run([s.entpacker_programm(), 'a', '-bd', os.path.join(o7, 'Daten', 'Gecko.7z'), '/tmp/7zquelle/Gecko.3mf'], capture_output=True, check=True)
s.entpacken_runde()
d = sorted(os.listdir(os.path.join(o, 'Daten')))
assert d == ['Body.stl', 'Innen.stl', 'MMM_Capybara.zip', 'Mehr.zip', 'Teile - Body.stl', 'boese.stl'], d
assert not os.path.exists(os.path.join(D, 'boese.stl')) and not os.path.exists(os.path.join(D, 'Matmire Makes', 'boese.stl'))
assert os.listdir(os.path.join(o, 'Bilder')) == ['bild_MMM_Capybara_01.png'] and 'Danke' in s.info_lesen(o)['beschreibung']
assert len(s.info_lesen(o)['entpackt']) == 2 and not [x for x in os.listdir(o) if x.startswith('.')]
assert os.listdir(os.path.join(p3, 'Daten')) == ['LC.zip'], '3D Sets darf nicht ausgepackt werden'
if s.entpacker_programm():
    assert sorted(os.listdir(os.path.join(o7, 'Daten'))) == ['Gecko.3mf', 'Gecko.7z'], os.listdir(os.path.join(o7, 'Daten'))
vorher = os.path.getmtime(os.path.join(o, 'Daten', 'Body.stl')); s.entpacken_runde()
assert sorted(os.listdir(os.path.join(o, 'Daten'))) == d  # zweiter Lauf ändert nichts
m = s.sammlung_modelle('Matmire Makes')
assert s.passendes_modell('MMM_Capybara_Magnet.zip', m) == 'Capybara' and s.passendes_modell('MMM_Capybara_Magnet.zip', m, 'Capybara') is None
assert s.passendes_modell('MMM_Axolotl_BigSmile_magnet.zip', m) is None and s.passendes_modell('Capybara.stl', m) is None
g = modell('Matmire Makes', 'Frosch'); gd = os.path.join(g, 'Daten')
open(os.path.join(gd, 'Frosch.stl'), 'wb').write(stl); open(os.path.join(gd, 'Bein.stl'), 'wb').write(stl + b'b'); open(os.path.join(gd, 'Anleitung.pdf'), 'wb').write(b'%PDF')
t = s.modell_einpacken(g, {}); arch = s.info_lesen(g)['gepackt']
assert sorted(os.listdir(gd)) == sorted(['Anleitung.pdf', arch]) and 'eingepackt' in t, os.listdir(gd)
s.entpacken_runde(); assert sorted(os.listdir(gd)) == sorted(['Anleitung.pdf', arch]), 'selbst gepacktes Archiv darf der Hintergrund nicht auspacken'
s.AUFTRAEGE['p'] = {}; s.pack_auftrag('p', 'Matmire Makes', 'Frosch', 'aus'); assert s.AUFTRAEGE['p']['status'] == 'fertig', s.AUFTRAEGE['p']
assert sorted(os.listdir(gd)) == ['Anleitung.pdf', 'Bein.stl', 'Frosch.stl'] and open(os.path.join(gd, 'Bein.stl'), 'rb').read() == stl + b'b' and not s.info_lesen(g).get('gepackt')
s.AUFTRAEGE['q'] = {}; s.pack_auftrag('q', '3D Sets', 'Land Cruiser', 'aus'); assert 'LC.stl' in os.listdir(os.path.join(p3, 'Daten')), 'Knopf packt auch 3D Sets aus'
import time
r = modell('ZOU3D', 'Hase'); rd = os.path.join(r, 'Daten'); open(os.path.join(rd, 'Eigen.stl'), 'wb').write(stl); s.info_setzen(r, beschreibung='<p>Ein Hase aus dem Wald</p>')
with zipfile.ZipFile(os.path.join(rd, 'Hase.zip'), 'w') as z:
    z.writestr('a/Ohr.stl', stl); z.writestr('b/Ohr.stl', stl + b'x'); z.writestr('Eigen.stl', stl + b'neu'); z.writestr('Mehr.zip', innen.getvalue()); z.writestr('bild.png', bild); z.writestr('info.txt', 'Viel Spass')
s.RUECK_AB = time.time() + 0.5; time.sleep(1.2)
s.entpacken_modell('ZOU3D', r)
assert len(os.listdir(rd)) == 7 and os.listdir(os.path.join(r, 'Bilder')), os.listdir(rd)
assert s.auspacken_rueckgaengig_modell(r) == 6
assert sorted(os.listdir(rd)) == ['Eigen.stl', 'Hase.zip'] and os.listdir(os.path.join(r, 'Bilder')) == [], os.listdir(rd)
i = s.info_lesen(r); assert 'entpackt' not in i and i['beschreibung'] == '<p>Ein Hase aus dem Wald</p>', i
mm = os.path.join(D, 'Matmire Makes'); s.DESIGNER_CULTS['Matmire Makes'] = 'MatMire_Makes'
ax = modell('Matmire Makes', 'Axolotl Magnet', 'Axolotl Magnet'); s.info_setzen(ax, url='https://cults3d.com/ax', platzhalter=True)
ja = modell('Matmire Makes', 'Jackalopes', 'Mini Jackalopes'); ax2 = modell('Matmire Makes', 'Axolotl', 'Axolotl')
s.cults_designer_liste = lambda nick: [{'name': 'Axolotl Big Smile Magnet', 'url': 'https://cults3d.com/ax'}, {'name': 'Axolotl articulated', 'url': 'https://cults3d.com/ax0'}]
bu = modell('MatMire Makes', 'MMM_Bonus_Files'); bd = os.path.join(bu, 'Daten')
for n in ('MMM_Axolotl_BigSmile_magnet.zip', 'MMMini_Jackalopes.zip', 'MMM_HighlandCow_p.zip'):
    with zipfile.ZipFile(os.path.join(bd, n), 'w') as z:
        z.writestr('teil.stl', stl + n.encode()); z.writestr('foto.png', bild)
assert s.sammlung_echt('MatMire Makes') == 'Matmire Makes' and s.sammlung_echt('Neu Hier') == 'Neu Hier'
t, g = s.archive_zuordnen('MatMire Makes', 'MMM_Bonus_Files', {})
assert g == 'Matmire Makes' and t.startswith('3 Archive zugeordnet, davon 1'), t
assert os.listdir(os.path.join(ax, 'Daten')) == ['MMM_Axolotl_BigSmile_magnet.zip'] and not s.info_lesen(ax).get('platzhalter')
assert os.listdir(os.path.join(ja, 'Daten')) == ['MMMini_Jackalopes.zip'] and os.listdir(os.path.join(ax2, 'Daten')) == []
hc = os.path.join(mm, 'Highland Cow'); assert os.listdir(os.path.join(hc, 'Daten')) == ['MMM_HighlandCow_p.zip'] and os.listdir(os.path.join(hc, 'Bilder')), 'neues Modell mit Bild'
assert not os.path.exists(os.path.join(D, 'MatMire Makes')), 'leeres Sammel-Modell und falsche Sammlung weg'
modell('Matmire Neu', 'Jackalopes'); modell('Matmire Neu', 'Hai')
assert s.sammlung_umbenennen('Matmire Neu', 'matmire makes') == 'Matmire Makes' and not os.path.exists(os.path.join(D, 'Matmire Neu'))
assert os.path.isdir(os.path.join(mm, 'Hai')) and os.path.isdir(os.path.join(mm, 'Jackalopes (2)'))
modell('Alt', 'X'); assert s.sammlung_umbenennen('Alt', 'Ganz Neu') == 'Ganz Neu' and os.path.isdir(os.path.join(D, 'Ganz Neu', 'X'))
try:
    s.sammlung_umbenennen('Matmire Makes', 'Irgendwas'); raise SystemExit('feste Sammlung umbenannt')
except ValueError:
    pass
bt = [{'titel': t, 'url': 'https://www.patreon.com/posts/' + str(k), 'id': str(k)} for k, t in enumerate(['Bonus: Raccoon Fridge Magnet!', 'Bonus: Triceratops & Platypus Fridge Magnets!', 'Bonus Model: Leopard Gecko Fridge Magnets!', 'Raccoon - Articulated Figure', 'Bonus: Tiger Magnets & Tail Keychain!!'])]
tr = lambda t: (s.patreon_treffer(t, bt) or {}).get('titel')
assert tr('Raccoon Magnet') == 'Bonus: Raccoon Fridge Magnet!' and tr('Playtpus Magnets') == 'Bonus: Triceratops & Platypus Fridge Magnets!'
assert tr('Leo Gecko magnet 10x2') == 'Bonus Model: Leopard Gecko Fridge Magnets!' and tr('Tiger Magnets Keychain') == 'Bonus: Tiger Magnets & Tail Keychain!!'
assert tr('Raccoon Keychain') is None and tr('Capybara Magnet') is None
bt.append({'titel': 'Bonus Model: Zombeardie Fridge Magnet!', 'url': 'z', 'id': '99'}); assert tr('Beardie magnet 10x2') is None and tr('BonusFiles') is None
assert s.anzeige_titel('MMM Sloth R (1)') == 'Sloth' and s.anzeige_titel('MMMini Jackalopes v01 @Print3DWorld') == 'Mini Jackalopes' and s.anzeige_titel('SeaTurtle p') == 'Sea Turtle'
bt += [{'titel': 'Raccoon - Early Release!', 'url': 'r', 'id': '98'}]; assert tr('Raccoon') == 'Raccoon - Early Release!' and tr('MMM Raccoon R') == 'Raccoon - Early Release!'
sp1 = modell('Matmire Makes', 'MMMini Spider'); sp2 = modell('Matmire Makes', 'MMMini Spider (1)')
open(os.path.join(sp1, 'Daten', 'Spider.stl'), 'wb').write(stl); open(os.path.join(sp2, 'Daten', 'Spider.stl'), 'wb').write(stl)
open(os.path.join(sp2, 'Daten', 'Spider_v2.stl'), 'wb').write(stl + b'2'); os.makedirs(os.path.join(sp2, 'Bilder')); open(os.path.join(sp2, 'Bilder', '0web_01.jpg'), 'wb').write(bild)
s.info_setzen(sp1, status='gedruckt')
assert s.doppelte_zusammenfuehren('Matmire Makes') >= 1
assert not os.path.exists(sp1) and sorted(os.listdir(os.path.join(sp2, 'Daten'))) == ['Spider.stl', 'Spider_v2.stl'], 'mit Fotos bleibt, Dateien nicht doppelt'
sn1 = modell('Matmire Makes', 'Snail & Slug with Holiday Extras'); s.info_setzen(sn1, url='https://cults3d.com/snail')
sn2 = modell('Matmire Makes', 'MMM Snail Slug v01m'); open(os.path.join(sn2, 'Daten', 'MMM_SnailSlug_v01m.zip'), 'wb').write(b'PKsn')
s.doppelte_zusammenfuehren('Matmire Makes')
assert not os.path.exists(sn2) and os.listdir(os.path.join(sn1, 'Daten')) == ['MMM_SnailSlug_v01m.zip'], 'Cults-Name mit „&“ und „with …“'
assert s.info_lesen(sp2)['status'] == 'gedruckt' and any('doppelt' in x for x in os.listdir(os.path.join(D, '.papierkorb')))
assert s.anzeige_titel('MatMire Maker - Bunny Rabbit', 'Matmire Makes') == 'Bunny Rabbit' and s.anzeige_titel('MMM - Thirst Jun24') == 'Thirst Jun24'
assert s.anzeige_titel('Rex - der Hund', 'Matmire Makes') == 'Rex - der Hund'
assert s.anzeige_titel('MMM_Hippo_4Color_v01_BambuEtc') == 'Hippo' and s.anzeige_titel('MMM Snail NoAMS') == 'Snail'
assert s.anzeige_titel('MMM Fox v01m') == 'Fox' and s.anzeige_titel('MMM Gargoyle v01c') == 'Gargoyle' and s.anzeige_titel('MMM SeaTurtle v03m') == 'Sea Turtle'
br = modell('Matmire Makes', 'Bunny Rabbit'); os.makedirs(os.path.join(br, 'Bilder')); open(os.path.join(br, 'Bilder', '0web_01.jpg'), 'wb').write(bild); s.info_setzen(br, url='https://cults3d.com/bunny', platzhalter=True)
bk = modell('Matmire Makes', 'MatMire Maker - Bunny Rabbit'); open(os.path.join(bk, 'Daten', 'Bunny.stl'), 'wb').write(stl)
s.doppelte_zusammenfuehren('Matmire Makes')
assert not os.path.exists(bk) and os.listdir(os.path.join(br, 'Daten')) == ['Bunny.stl'] and not s.info_lesen(br).get('platzhalter')
import json as _j
hp = modell('Matmire Makes', 'Hippo'); hf = os.path.join(hp, 'Daten', 'Hippo.3mf')
with zipfile.ZipFile(hf, 'w') as z:
    z.writestr('Metadata/project_settings.config', _j.dumps({'filament_colour': ['#AAAAAA', '#FFFFFF'], 'filament_type': ['PLA', 'PLA']}))
wuerfel = ''.join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x in (0, 20) for y in (0, 20) for z in (0, 20))
seiten = [(0,1,3),(0,3,2),(4,6,7),(4,7,5),(0,4,5),(0,5,1),(2,3,7),(2,7,6),(0,2,6),(0,6,4),(1,5,7),(1,7,3)]
with zipfile.ZipFile(hf, 'w') as z:
    z.writestr('Metadata/project_settings.config', _j.dumps({'filament_colour': ['#AAAAAA', '#FFFFFF'], 'filament_type': ['PLA', 'PLA'], 'sparse_infill_density': '100%'}))
    z.writestr('3D/3dmodel.model', '<model><resources><object id="1" type="model"><mesh><vertices>' + wuerfel + '</vertices><triangles>' + ''.join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in seiten) + '</triangles></mesh></object></resources><build><item objectid="1"/></build></model>')
fil = s.filamente_aus_3mf(hf); f1, x1 = s.slice_ergaenzen(hp, hf, fil); assert x1 == {'slicen': True}
for _ in range(50):
    if (hp, hf) not in s.SLICE_LAUF: break
    time.sleep(0.1)
f2, x2 = s.slice_ergaenzen(hp, hf, fil)
assert x2['gramm_gesamt'] == 10 and x2['geschaetzt'] and x2['sekunden'] > 0, x2  # 8 cm³ voll × 1,24 g
f2 = [dict(x, gramm=40) for x in f2]
ab = s.lager_abgleich(f2, [{'name': 'Grau', 'material': 'PLA', 'hex': '#aaaaaa', 'id': '', 'bestand': 900, 'preis_kg': 20.0}])
assert ab[0]['lager']['preis_kg'] == 20.0
bv = modell('Matmire Makes', 'Beaver'); s.info_setzen(bv, url='https://cults3d.com/beaver', platzhalter=True)
dl = os.path.join(os.environ['SUCHE_LOKAL'], 'DsCLoud-Downloads', 'jd'); os.makedirs(dl, exist_ok=True)
open(os.path.join(dl, 'MMM_Beaver_v01.zip'), 'wb').write(b'PKzip'); open(os.path.join(dl, 'Beaver.zip'), 'wb').write(b'x')
s.such_index_bauen(); time.sleep(0.5); s.downloads_zuordnen()
assert os.listdir(os.path.join(bv, 'Daten')) == ['MMM_Beaver_v01.zip'] and os.path.exists(os.path.join(dl, 'MMM_Beaver_v01.zip'))
rd = modell('Matmire Makes', 'Reindeer'); s.info_setzen(rd, url='https://cults3d.com/reindeer', platzhalter=True)
ord_ = os.path.join(os.environ['SUCHE_LOKAL'], 'DsCLoud-Downloads', 'JDownloader', 'MMM_Reindeer_p', 'STL'); os.makedirs(ord_, exist_ok=True)
open(os.path.join(ord_, 'Body.stl'), 'wb').write(b'solid'); open(os.path.join(ord_, 'Antler.stl'), 'wb').write(b'solid a')
os.makedirs(os.path.join(os.environ['SUCHE_LOKAL'], 'DsCLoud-Downloads', 'Filme', 'Reindeer'), exist_ok=True)
open(os.path.join(os.environ['SUCHE_LOKAL'], 'DsCLoud-Downloads', 'Filme', 'Reindeer', 'Head.stl'), 'wb').write(b'x')
s.such_index_bauen(); time.sleep(0.5); s.downloads_zuordnen()
assert sorted(os.listdir(os.path.join(rd, 'Daten'))) == ['Antler.stl', 'Body.stl'], os.listdir(os.path.join(rd, 'Daten'))  # ausgepackter Ordner MMM_…_p
s.designer_patreon_fotos = lambda g=None: None
jd = os.path.join(os.environ['SUCHE_LOKAL'], 'DsCLoud-JDownloader'); os.makedirs(jd, exist_ok=True)
open(os.path.join(jd, 'MMM_Sloth_R.zip'), 'wb').write(b'PKs'); open(os.path.join(jd, 'MMM_Beaver_v02.zip'), 'wb').write(b'PKb2')
open(os.path.join(dl, 'MMM_Koala.zip'), 'wb').write(b'PKk')
s.such_index_bauen(); time.sleep(0.5); s.downloads_zuordnen()
sl = os.path.join(s.DATEN, 'Matmire Makes', 'Sloth')
assert os.listdir(os.path.join(sl, 'Daten')) == ['MMM_Sloth_R.zip'] and s.info_lesen(sl)['titel'] == 'Sloth'  # neu angelegt
assert not os.path.exists(os.path.join(s.DATEN, 'Matmire Makes', 'Koala'))  # nur aus dem JDownloader-Ordner
assert os.listdir(os.path.join(bv, 'Daten')) == ['MMM_Beaver_v01.zip']  # vorhandenes Modell bleibt wie es ist
fx = os.path.join(jd, 'MMMini_Fox_p'); os.makedirs(fx, exist_ok=True)
open(os.path.join(fx, 'MMMini_Fox_v01.stl'), 'wb').write(b'f1'); open(os.path.join(fx, 'MMMini_Fox_keychain_v01.stl'), 'wb').write(b'f2')
s.such_index_bauen(); time.sleep(0.5); s.downloads_zuordnen()
assert sorted(os.listdir(os.path.join(s.DATEN, 'Matmire Makes', 'Mini Fox', 'Daten'))) == ['MMMini_Fox_keychain_v01.stl', 'MMMini_Fox_v01.stl']
assert not os.path.exists(os.path.join(s.DATEN, 'Matmire Makes', 'Mini Fox keychain'))  # der Ordner ist das Modell
os.remove(os.path.join(s.DATEN, 'Matmire Makes', '.jd-aufgeteilt-1'))
bb = modell('Matmire Makes', 'Beaver Body'); s.info_setzen(bb, titel='Beaver Body', quelle='JDownloader')
open(os.path.join(bb, 'Daten', 'MMM_Beaver_Body_v01.stl'), 'wb').write(b'bb')
s.jd_aufgeteilt_zusammenlegen()
assert not os.path.exists(bb) and 'MMM_Beaver_Body_v01.stl' in os.listdir(os.path.join(bv, 'Daten'))
print('ENTPACK OK', bool(s.entpacker_programm()))
"""


def modelbrowser_entpacken_pruefen():
    """ModelBrowser: Archive (ZIP, 7z) in Modellen auspacken, 3D Sets auslassen, lose Archive dem passenden Modell zuordnen."""
    tmp = tempfile.mkdtemp()
    try:
        e = subprocess.run([sys.executable, "-B", "-c", ENTPACK_TEST], cwd=os.path.join(REPO, "modelbrowser"), capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, DATEN=os.path.join(tmp, "daten"), SUCHE_LOKAL=os.path.join(tmp, "suche")))
        pruefe("ModelBrowser: Archive auspacken und zuordnen", "ENTPACK OK" in e.stdout, e.stdout[-300:] + e.stderr[-800:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

CLAUDE_TEST = r"""
import json, os, threading, time, urllib.request, urllib.error
import server as s
os.makedirs(os.path.join(s.DATEN, "Matmire Makes", "Beaver", "Daten"), exist_ok=True)
s.info_setzen(os.path.join(s.DATEN, "Matmire Makes", "Beaver"), platzhalter=True, titel="Beaver")
os.makedirs(os.path.join(s.SUCHE_LOKAL, "DsCLoud-Downloads", "jd"), exist_ok=True)
open(os.path.join(s.SUCHE_LOKAL, "DsCLoud-Downloads", "jd", "Beaver_files.zip"), "wb").write(b"PK" + b"x" * 50)
s.such_index_bauen()
srv = s.StillerServer(("127.0.0.1", 0), s.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
def mb(**a):
    r = urllib.request.Request(f"http://127.0.0.1:{srv.server_port}/api/claude", data=json.dumps(a).encode(), method="POST")
    return json.loads(urllib.request.urlopen(r, timeout=10).read())
assert mb(w="uebersicht")["plattformen"][0]["plattform"] == "Matmire Makes"
assert mb(w="modelle", text="beaver")["modelle"][0]["platzhalter"] is True
t = mb(w="nas_suchen", text="beaver")["treffer"]
assert t and t[0]["name"] == "Beaver_files.zip", t
assert [e["name"] for e in mb(w="nas_ordner", pfad="DsCLoud-Downloads/jd")["eintraege"]] == ["Beaver_files.zip"]
q = os.path.relpath(t[0]["pfad"], s.SUCHE_LOKAL)
assert mb(w="nas_kopieren", quelle=q, plattform="Matmire Makes", modell="Beaver")["ok"]
m = mb(w="modell", plattform="Matmire Makes", modell="Beaver")
assert [d["name"] for d in m["dateien"]] == ["Beaver_files.zip"] and not m["info"].get("platzhalter"), m
assert any("Beaver_files.zip" in z for z in mb(w="protokoll", suche="beaver")["zeilen"])
try:
    mb(w="nas_ordner", pfad="../..")
    raise SystemExit("Pfad außerhalb nicht abgelehnt")
except urllib.error.HTTPError as e:
    assert e.code == 400
assert s.claude_ip_ok("172.18.0.1") and not s.claude_ip_ok("192.168.1.99")
s.CLAUDE_IPS.clear(); s.CLAUDE_IPS.add("10.0.0.1")
try:
    mb(w="uebersicht")
    raise SystemExit("fremde Adresse nicht abgelehnt")
except urllib.error.HTTPError as e:
    assert e.code == 403
html_ = ('<h2>Bilder</h2><ul><li><img alt="MMM_Fox-2-copy.jpg"> MMM_Fox-2-copy.jpg Fox</li></ul><dl><dt>3D design format</dt><dd><ul>'
         '<li>MMM_GuineaPig_v01c.zip<ul><li>Multicolor_Files/MMM_GuineaPig_6Color_v01_prusa.3mf</li>'
         '<li>MMM_GuineaPig_Body_v01.stl</li><li>_MMM_License_.pdf</li></ul></li></ul></dd></dl>')
li = s.cults_dateiliste_lesen(html_)
assert li == [{"name": "MMM_GuineaPig_v01c.zip", "inhalt": ["MMM_GuineaPig_6Color_v01_prusa.3mf", "MMM_GuineaPig_Body_v01.stl", "_MMM_License_.pdf"]}], li
gp = os.path.join(s.DATEN, "Matmire Makes", "Guinea Pig"); os.makedirs(os.path.join(gp, "Daten"))
assert s.cults_vergleich(gp, li)["status"] == "leer"
import zipfile as zf
with zf.ZipFile(os.path.join(gp, "Daten", "MMM_GuineaPig_v00b.zip"), "w") as z:
    z.writestr("MMM_GuineaPig_Body_v00.stl", "x")
v = s.cults_vergleich(gp, li)
assert v["status"] == "andere Dateien" and v["anders"] == ["MMM_GuineaPig_Body_v01.stl"] and v["fehlt"] == ["MMM_GuineaPig_6Color_v01_prusa.3mf"], v
os.makedirs(os.path.join(s.SUCHE_LOKAL, "DsCLoud-Downloads", "gp"), exist_ok=True)
open(os.path.join(s.SUCHE_LOKAL, "DsCLoud-Downloads", "gp", "MMM_GuineaPig_v01c.zip"), "wb").write(b"PKneu")
s.such_index_bauen(); time.sleep(0.3)
assert s.cults_nas_holen(gp, li, v) == 1 and s.cults_vergleich(gp, li)["status"] == "vollständig"
with zf.ZipFile(os.path.join(gp, "Daten", "MMM_GuineaPig_v00b.zip"), "a") as z:
    z.writestr("MMM_GuineaPig_6Color_v01_prusa.3mf", "y")
s.cults_abfrage = lambda q, z=None: {"creation": {"blueprints": [{"fileName": "MMM_X_v02.zip", "position": 2}, {"fileName": "MMM_X_v01.zip", "position": 1}]}} if 'slug:"x-flexi"' in q else {}
s.time.sleep = lambda t: None
assert [x["name"] for x in s.cults_dateien_api("https://cults3d.com/de/modell-3d/spiel/x-flexi")] == ["MMM_X_v01.zip", "MMM_X_v02.zip"]
kuh = os.path.join(s.DATEN, "Matmire Makes", "Dairy Cow"); os.makedirs(os.path.join(kuh, "Daten"))
with zf.ZipFile(os.path.join(kuh, "Daten", "MMM_DairyCow_p.zip"), "w") as z:
    z.writestr("_Multicolor3MF_Prusa/MMM_DairyCow_Multicolor_v02_prusa.3mf", "x"); z.writestr("MMM_DairyCow_Body_v02.stl", "x")
assert s.cults_vergleich(kuh, [{"name": "MMM_DairyCow_v02c.zip", "inhalt": []}])["status"] == "vollständig"
assert s.cults_vergleich(kuh, [{"name": "MMM_DairyCow_v03c.zip", "inhalt": []}])["status"] == "andere Version"
pgm = os.path.join(s.DATEN, "Matmire Makes")
ta = os.path.join(pgm, "Tarantula"); os.makedirs(os.path.join(ta, "Bilder")); os.makedirs(os.path.join(ta, "Daten"))
s.info_setzen(ta, titel="Tarantula", url="https://www.myminifactory.com/object/tarantula")
open(os.path.join(ta, "Bilder", "0web_01.jpg"), "wb").write(b"alt")
tm = os.path.join(pgm, "Tarantula Magnet"); os.makedirs(tm); s.info_setzen(tm, titel="Tarantula Magnet", url="https://patreon.com/x")
def _anr(o, c):
    open(os.path.join(o, "Bilder", "0web_01.jpg"), "wb").write(b"cults"); s.info_setzen(o, url=c["url"], titel="Tarantula", beschreibung="<p>Text</p>"); return 1
s.cults_anreichern = _anr
c_ = [{"nameEn": "Tarantula, articulated figure, snap fit", "name": "Vogelspinne", "url": "https://cults3d.com/de/modell-3d/kunst/tarantula"}]
assert s.cults_verknuepfen("Matmire Makes", pgm, c_) == 1
i_ = s.info_lesen(ta)
assert i_["url"].startswith("https://cults3d") and i_["url_vorher"].endswith("tarantula") and i_["beschreibung"]
assert open(os.path.join(ta, "Bilder", "0web_01.jpg"), "rb").read() == b"cults" and not os.path.exists(os.path.join(ta, "Bilder", ".vor_cults"))
assert "cults_url" not in s.info_lesen(tm)  # Magnet bleibt
assert s.cults_verknuepfen("Matmire Makes", pgm, c_) == 0  # nur einmal
v_ = s.cults_vergleich(kuh, [{"name": "MMM_DairyCow_v02c.zip", "inhalt": ["MMM_DairyCow_Body_v02.stl", "MMM_DairyCow_Tail_v02.stl", "Guide.pdf"]}])
assert v_["fehlt"] == ["MMM_DairyCow_Tail_v02.stl"], v_
assert s.allgemeine_datei("MMM__Tool_ConnectorHelper_v01.stl") and s.allgemeine_datei("_MMM_License_.pdf") and not s.allgemeine_datei("MMM_Deer_Body_v01.stl")
de = os.path.join(pgm, "Deer"); os.makedirs(os.path.join(de, "Daten")); open(os.path.join(de, "Daten", "MMM__Tool_ConnectorHelper_v01.stl"), "wb").write(b"x")
s.hilfsdatei_aufraeumen()
assert not os.listdir(os.path.join(de, "Daten")) and s.info_lesen(de)["platzhalter"]
eb = os.path.join(pgm, "PolarBear"); os.makedirs(os.path.join(eb, "Daten"))
nz = os.path.join(s.SAMMLUNG_LOKAL, "Matmire Makes"); os.makedirs(nz, exist_ok=True)
with zf.ZipFile(os.path.join(nz, "MMM_PolarBear_v02.zip"), "w") as z:
    z.writestr("MMM_PolarBear_Body_v02.stl", "x")
s.info_setzen(eb, nas=[{"name": "MMM_PolarBear_v02.zip", "pfad": "/3DModelle/Matmire Makes/MMM_PolarBear_v02.zip"}])
assert s.cults_vergleich(eb, [{"name": "MMM_PolarBear_v02c.zip", "inhalt": ["MMM_PolarBear_Body_v02.stl"]}])["status"] == "vollständig"
pv = s.cults_vergleich(eb, [{"name": "MMM_PolarBear_v03c.zip", "inhalt": ["MMM_PolarBear_Body_v03.stl", "MMM_PolarBear_Multi_v03_prusa.3mf"]}])
assert pv["anzeige"] == "alt" and pv["ist_je"] == {"MMM_PolarBear_Body_v03.stl": "v02"} and pv["soll"] == "v03" and pv["ist"] == "v02", pv
assert s.cults_vergleich(kuh, [{"name": "MMM_DairyCow_v02c.zip", "inhalt": []}])["anzeige"] == "ok"
assert s.titel_kern("MMMini Sloth + Santa Hat (v02)", "Matmire Makes") == s.titel_kern("MMMini Sloth mini sloth santa", "Matmire Makes") == frozenset({"mini", "sloth"})
assert s.titel_kern("Mini Sloth Magnet", "Matmire Makes") != s.titel_kern("MMMini Sloth (v02)", "Matmire Makes")
ms = os.path.join(pgm, "MMMini Sloth mini sloth santa"); os.makedirs(ms); s.info_setzen(ms, titel="MMMini Sloth mini sloth santa", url="https://www.patreon.com/x")
s.PATREON_KAMPAGNE["Matmire Makes"] = "1"
s.patreon_beitraege = lambda k: [{"text": '<p>-<a href="https://cults3d.com/en/3d-model/art/mmmini-sloth?ref=x" rel="nofollow">MMMini Sloth + Santa Hat (v02)</a> (w/3mf)</p>'}]
assert s.patreon_cults_verknuepfen() == 1 and s.info_lesen(ms)["cults_url"] == "https://cults3d.com/en/3d-model/art/mmmini-sloth"
for n_, z_ in (("Axolotl magnet 75 10x2", "alt.stl"), ("BonusFiles", "MMM_Bonus.zip")):
    os.makedirs(os.path.join(pgm, n_, "Daten"), exist_ok=True); open(os.path.join(pgm, n_, "Daten", z_), "wb").write(b"x")
os.makedirs(os.path.join(pgm, "Axolotl magnet 10x2 b", "Daten")); open(os.path.join(pgm, "Axolotl magnet 10x2 b", "Daten", "b.stl"), "wb").write(b"y")
s.bonus_liste_laden = lambda: [{"name": "Axolotl Magnet", "version": "v05", "id": "ID1", "alt": ["Axolotl magnet 75 10x2", "Axolotl magnet 10x2 b"]},
                               {"name": "MMMini Jackalopes", "version": "v01", "id": "ID2", "alt": []}]
def _gdr(fid, ordner):
    n = {"ID1": "MMM_Axolotl_Magnet_v05.zip", "ID2": "MMMini_Jackalopes_v01.zip"}[fid]; open(os.path.join(ordner, n), "wb").write(b"z"); return n
s.gdr_datei_laden = _gdr
s.designer_patreon_fotos = lambda g=None: None
open(os.path.join(nz, "MMM_BonusFiles Magnets Part 1.rar"), "wb").write(b"r")
s.bonus_aufbauen()
zu_ = s.json_lesen(os.path.join(s.DATEN, ".zuordnung.json")) or {}
assert zu_.get("/3DModelle/Matmire Makes/MMM_BonusFiles Magnets Part 1.rar") == s.NAS_WEG, zu_
assert s.bonus_sammel_ausblenden("Matmire Makes") == 0  # schon eingetragen: nichts doppelt
am = os.path.join(pgm, "Axolotl Magnet")
assert sorted(os.listdir(os.path.join(am, "Daten"))) == ["MMM_Axolotl_Magnet_v05.zip", "alt.stl", "b.stl"], os.listdir(os.path.join(am, "Daten"))
assert not os.path.exists(os.path.join(pgm, "Axolotl magnet 75 10x2")) and not os.path.exists(os.path.join(pgm, "BonusFiles"))
ia = s.info_lesen(am); assert ia["titel"] == "Axolotl Magnet" and ia["bonus"]["datei"] == "MMM_Axolotl_Magnet_v05.zip" and ia["cults_abgleich"]["anzeige"] == "ok"
assert os.listdir(os.path.join(pgm, "MMMini Jackalopes", "Daten")) == ["MMMini_Jackalopes_v01.zip"]
s.gdr_datei_laden = lambda fid, o: (_ for _ in ()).throw(SystemExit("nicht nochmal laden"))
s.bonus_aufbauen()
s.AUFTRAEGE["kb1"] = {"id": "kb1", "status": "läuft"}
s.seite_import_auftrag("kb1", ('<html><head><title>Christmas Star | Printables.com</title><meta property="og:title" content="Christmas Star">'
    '<link rel="canonical" href="https://www.printables.com/model/334569-christmas-star"></head><body>' + "x" * 600 + '</body></html>').encode())
assert s.AUFTRAEGE["kb1"]["status"] == "fertig" and s.AUFTRAEGE["kb1"]["plattform"] == "Printables", s.AUFTRAEGE["kb1"]
assert ("POST", "/api/import_seite") in s.OFFEN and ("PUT", "/api/import_seite") in s.OFFEN
assert ("PUT", "/api/import_datei") in s.OFFEN
za = s.pfad("3D Sets", "Lambo Off Road"); zb = s.pfad("Cults 3D", "RC Car Lambo")
for o_, d_ in ((za, "Daten"), (za, "Bilder"), (zb, "Bilder")):
    os.makedirs(os.path.join(o_, d_), exist_ok=True)
open(os.path.join(za, "Daten", "guide.pdf"), "wb").write(b"%PDF")
open(os.path.join(za, "Bilder", "nas_01.jpg"), "wb").write(b"j")
open(os.path.join(zb, "Bilder", "0web_01.jpg"), "wb").write(b"w")
open(os.path.join(zb, "seite.html"), "w").write("<html/>")
s.info_setzen(za, titel="Lambo", nas=[{"pfad": "/RC-Modelle/3DSets/lambo.zip", "name": "lambo.zip"}])
s.info_setzen(zb, titel="RC Car Lambo", url="https://cults3d.com/de/modell-3d/lambo", platzhalter=True)
zr = s.claude_api("zusammenlegen", {"von_plattform": "3D Sets", "von_modell": "Lambo Off Road", "ziel_plattform": "Cults 3D",
                                    "ziel_modell": "RC Car Lambo", "neu_plattform": "MRPAULM"})
zo = s.pfad("MRPAULM", "RC Car Lambo"); zi_ = s.info_lesen(zo)
assert zr["plattform"] == "MRPAULM" and not os.path.exists(za) and not os.path.exists(zb), zr
assert os.path.exists(os.path.join(zo, "Daten", "guide.pdf")) and os.path.exists(os.path.join(zo, "seite.html"))
assert not os.path.exists(os.path.join(zo, "Bilder", "nas_01.jpg")) and zi_["url"].startswith("https://cults3d") and not zi_.get("platzhalter")
assert s.json_lesen(os.path.join(s.DATEN, ".zuordnung.json"))["/RC-Modelle/3DSets/lambo.zip"] == ["MRPAULM", "RC Car Lambo"]
with zf.ZipFile(os.path.join(zo, "Daten", "lambo tg.zip"), "w") as z:
    z.writestr("Chassis/Box.stl", "solid b")
zi2 = s.claude_api("zip_inhalt", {"plattform": "MRPAULM", "modell": "RC Car Lambo", "datei": "lambo tg.zip"})
assert zi2["anzahl"] == 1 and zi2["inhalt"][0]["name"] == "Box.stl", zi2
assert s.claude_api("datei_weg", {"plattform": "MRPAULM", "modell": "RC Car Lambo", "datei": "lambo tg.zip"})["ok"]
assert not os.path.exists(os.path.join(zo, "Daten", "lambo tg.zip"))
os.makedirs(os.path.join(s.DATEN, ".tmp"), exist_ok=True)
tz = os.path.join(s.DATEN, ".tmp", "kb-zip")
with zf.ZipFile(tz, "w") as z:
    z.writestr("Star Ray.stl", "solid x")
p_, m_, n_ = s.datei_import(tz)
assert (p_, n_) == ("Printables", "Christmas Star.zip") and os.path.exists(os.path.join(s.pfad(p_, m_), "Daten", n_)), (p_, m_, n_)
t3 = os.path.join(s.DATEN, ".tmp", "kb-3mf")
with zf.ZipFile(t3, "w") as z:
    z.writestr("3D/3dmodel.model", "<model/>")
assert s.datei_import(t3, "Frame.3mf")[2] == "Frame.3mf"
s.json_schreiben(s.LETZTER_IMPORT, {"p": "Printables", "m": m_, "zeit": 1})
open(tz, "wb").write(b"solid y")
try: s.datei_import(tz); assert False, "abgelaufenes Ziel angenommen"
except ValueError: pass
assert 0 < s.speicher_mb() < s.SPEICHER_GRENZE_MB and not s.speicher_zu_voll()
s.SPEICHER_GRENZE_MB = 1
assert s.speicher_zu_voll()
s.cults_dateien_abgleich = lambda: (_ for _ in ()).throw(SystemExit("Abgleich trotz vollem Speicher"))
s.time.sleep = lambda t: (_ for _ in ()).throw(KeyboardInterrupt()) if t == 86400 else None
s.bonus_aufbauen = s.patreon_cults_verknuepfen = lambda: None
try: s.cults_abgleich_schleife()
except KeyboardInterrupt: pass
print("CLAUDE OK")
"""


def modelbrowser_claude_pruefen():
    """ModelBrowser: Schnittstelle für Claude (Modelle, NAS-Suche, Kopieren, Protokoll, nur freigegebene Adressen)."""
    tmp = tempfile.mkdtemp()
    try:
        e = subprocess.run([sys.executable, "-B", "-c", CLAUDE_TEST], cwd=os.path.join(REPO, "modelbrowser"), capture_output=True, text=True, timeout=120,
                           env=dict(os.environ, DATEN=os.path.join(tmp, "daten"), SUCHE_LOKAL=os.path.join(tmp, "suche"), SAMMLUNG_LOKAL=os.path.join(tmp, "samml")))
        pruefe("ModelBrowser: Schnittstelle für Claude", "CLAUDE OK" in e.stdout, e.stdout[-300:] + e.stderr[-800:])
        code = ("import importlib.util,sys;sp=importlib.util.spec_from_file_location('m',%r);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)\n"
                "class S: WERKZEUGE=[]; W_NACH_NAME={}\n"
                "print(m.erweitern(S), sorted(S.W_NACH_NAME))" % os.path.join(REPO, "werke", "server", "erweiterungen", "modelbrowser.py"))
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        pruefe("Werke: ModelBrowser-Werkzeuge", r.stdout.startswith("11 ") and "mb_befehl" in r.stdout, r.stdout + r.stderr[-500:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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
    nachtrag_pruefen()
    gewicht_pruefen()
    meldewerk_alexa_pruefen()
    pulswerk_strom_pruefen()
    piwerk_befehle_pruefen()
    kraftwerk_pruefen()
    lichtwerk_pruefen()
    backwerk_pruefen()
    fundwerk_pruefen()
    duesenwerk_pruefen()
    werkstatt_pruefen()
    modelbrowser_nas_suche_pruefen()
    modelbrowser_gdrive_pruefen()
    modelbrowser_entpacken_pruefen()
    modelbrowser_claude_pruefen()
    werke_fern_pruefen()
    mcpserver_pruefen()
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
