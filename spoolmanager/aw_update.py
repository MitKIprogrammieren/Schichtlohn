"""AnyWatch – Update direkt aus dem Dashboard einspielen (ZIP im Browser hochladen).

Ablauf: ZIP prüfen (echte AnyWatch-ZIP, Python-Dateien fehlerfrei) → laufende Version nach „AnyWatch.vorher“ sichern →
Programmdateien ersetzen → AnyWatch beendet sich, der Hintergrunddienst (launchd) startet die neue Version.
Ein kleiner Wächter prüft danach bis zu 2 Minuten, ob die neue Version antwortet – sonst spielt er die Sicherung
zurück und startet die alte Version wieder.
Einstellungen, Verlauf, Spulen, Bibliothek und Zeitraffer liegen außerhalb des Programmordners und bleiben unberührt.
"""
from __future__ import annotations

import fnmatch
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

PROGRAM_PATTERNS = ("anywatch.py", "aw_*.py", "aw_*.json", "aw_*.ps1", "anywatch.ico", "dashboard.html", "icon-*.png", "spooldb.json",
                    "mpegts.min.js")
REQUIRED = ("anywatch.py", "dashboard.html", "aw_bambu.py")   # 3.0: Spoolmanager (ohne Slicer/Bibliothek)
MAX_ZIP = 90 * 1024 * 1024        # ab 2.9: Windows-ZIP mit Setup.exe (inkl. Python) ist größer
LABEL = "de.anywatch.dashboard"
MARKER = os.path.expanduser("~/.anywatch_update.json")


def vtuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:4]) or (0,)


def service_label() -> str | None:
    """Läuft AnyWatch als Hintergrunddienst (Autostart)? Dann Label des Dienstes.
    macOS: launchd-Label; Windows (ab 2.9): vom Wächter aw_service.py gesetzt („win“ bzw. „win:<profil>“)."""
    lb = os.environ.get("XPC_SERVICE_NAME") or ""
    if lb.startswith(LABEL):
        return lb
    w = os.environ.get("AW_SERVICE") or ""
    return w if sys.platform == "win32" and w.startswith("win") else None


def win_root() -> str:
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "AnyWatch")


def inspect_zip(data: bytes) -> dict:
    """ZIP prüfen → {"version", "files": {name: bytes}}. Wirft ValueError mit verständlicher Meldung."""
    if not data or len(data) > MAX_ZIP:
        raise ValueError("Datei leer oder zu groß")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("Das ist keine ZIP-Datei – bitte die „AnyWatch <Version>.zip“ auswählen") from None
    # Programmordner in der ZIP: Ordner mit anywatch.py (oberste oder erste Ebene)
    # ab 2.8 auch die Community-ZIP: „AnyWatch <V>/AnyWatch Installer.app/Contents/Resources/AnyWatch/anywatch.py“
    cands = sorted((n for n in z.namelist() if (n == "anywatch.py" or n.endswith("/anywatch.py")) and not n.startswith("__MACOSX")
                    and (n.count("/") <= 1 or "/Contents/Resources/AnyWatch/" in "/" + n or n == "setup/AnyWatch/anywatch.py")),
                   key=lambda n: n.count("/"))
    if not cands:
        # ab 2.9: Windows-ZIP – das Programm steckt im „AnyWatch Setup.exe“ (EXE mit angehängter ZIP)
        exe = [n for n in z.namelist() if n.lower().endswith("setup.exe") and z.getinfo(n).file_size <= MAX_ZIP]
        if exe and not getattr(inspect_zip, "_nested", False):
            inspect_zip._nested = True
            try:
                return inspect_zip(z.read(exe[0]))
            finally:
                inspect_zip._nested = False
        raise ValueError("Keine AnyWatch-ZIP (anywatch.py fehlt)")
    root = cands[0][: -len("anywatch.py")]
    files = {}
    for n in z.namelist():
        if not n.startswith(root) or n.endswith("/"):
            continue
        rel = n[len(root):]
        if "/" in rel:
            continue
        if any(fnmatch.fnmatch(rel, p) for p in PROGRAM_PATTERNS):
            files[rel] = z.read(n)
    missing = [r for r in REQUIRED if r not in files]
    if missing:
        raise ValueError("ZIP unvollständig – es fehlt: " + ", ".join(missing))
    m = re.search(rb'^VERSION = "([^"]+)"', files["anywatch.py"], re.M)
    if not m:
        raise ValueError("Version in der ZIP nicht erkennbar")
    for rel, b in files.items():
        if rel.endswith(".py"):
            try:
                compile(b, rel, "exec")
            except SyntaxError as e:
                raise ValueError(f"Fehler in {rel} (Zeile {e.lineno}) – Update abgebrochen, nichts verändert") from None
        elif rel.endswith(".json"):
            try:
                json.loads(b)
            except ValueError:
                raise ValueError(f"{rel} ist beschädigt – Update abgebrochen, nichts verändert") from None
    return {"version": m.group(1).decode(), "files": files}


WATCHDOG = r'''
import json, os, shutil, subprocess, sys, time, urllib.request
port, new, old, here, backup, label, uid = sys.argv[1:8]
uid = int(uid)
def ok():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=3) as r:
            return json.load(r).get("version") == new
    except Exception:
        return False
time.sleep(8)
t0 = time.time()
while time.time() - t0 < 120:
    if ok():
        # weitere Drucker (eigene Dienste, gleicher Programmordner) mit der neuen Version neu starten
        la = os.path.expanduser("~/Library/LaunchAgents")
        for fn in sorted(os.listdir(la)) if os.path.isdir(la) else []:
            lb = fn[:-6] if fn.endswith(".plist") else ""
            if lb.startswith("de.anywatch.dashboard") and lb != label:
                subprocess.run(["launchctl", "kickstart", "-k", f"gui/{uid}/{lb}"], capture_output=True)
        sys.exit(0)
    time.sleep(3)
# neue Version antwortet nicht → Sicherung zurückspielen
for fn in os.listdir(backup):
    src = os.path.join(backup, fn)
    if os.path.isfile(src) and not fn.startswith("_waechter"):
        shutil.copy2(src, os.path.join(here, fn))
with open(os.path.expanduser("~/.anywatch_update.json"), "w") as f:
    json.dump({"state": "rollback", "from": old, "to": new, "t": time.time()}, f)
subprocess.run(["launchctl", "kickstart", "-k", f"gui/{uid}/{label}"], capture_output=True)
'''


WATCHDOG_WIN = r'''# AnyWatch-Update-Wächter (Windows): neue Version prüfen, sonst Sicherung zurück
import glob, json, os, shutil, subprocess, sys, time, urllib.request
port, new, old, here, backup, label, root = sys.argv[1:8]
NO_WINDOW = 0x08000000
def ok():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=3) as r:
            return json.load(r).get("version") == new
    except Exception:
        return False
def kill(pidfile):
    try:
        pid = int(open(pidfile, encoding="utf-8").read().strip())
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=NO_WINDOW)
    except Exception:
        pass
own = os.path.join(root, "child.pid" if label == "win" else "child-" + label.split(":", 1)[1] + ".pid")
time.sleep(12)
t0 = time.time()
while time.time() - t0 < 120:
    if ok():
        for pf in glob.glob(os.path.join(root, "child*.pid")):      # weitere Drucker: Wächter startet sie mit neuer Version
            if os.path.abspath(pf) != os.path.abspath(own):
                kill(pf)
        sys.exit(0)
    time.sleep(3)
for fn in os.listdir(backup):
    src = os.path.join(backup, fn)
    if os.path.isfile(src) and not fn.startswith("_waechter"):
        shutil.copy2(src, os.path.join(here, fn))
with open(os.path.expanduser("~/.anywatch_update.json"), "w", encoding="utf-8") as f:
    json.dump({"state": "rollback", "from": old, "to": new, "t": time.time()}, f)
kill(own)
'''


def install(data: bytes, here: str, current: str, port: int, allow_same: bool = False, allow_older: bool = False) -> dict:
    """Update vorbereiten und einspielen. Danach muss sich AnyWatch beenden (exit) – launchd startet neu."""
    label = service_label()
    if not label or sys.platform not in ("darwin", "win32"):
        raise ValueError("Update über AnyWatch geht nur, wenn AnyWatch per Autostart läuft – "
                         "sonst den „AnyWatch Installer“ aus der ZIP öffnen (oder „Update installieren.command“)")
    info = inspect_zip(data)
    new = info["version"]
    if vtuple(new) < vtuple(current) and not allow_older:
        raise ValueError(f"Die ZIP enthält Version {new} – älter als die laufende {current}")
    if vtuple(new) == vtuple(current) and not allow_same:
        raise ValueError(f"Version {new} läuft bereits")
    backup = os.path.join(os.path.dirname(here.rstrip("/")), "AnyWatch.vorher")
    shutil.rmtree(backup, ignore_errors=True)
    os.makedirs(backup)
    for fn in os.listdir(here):
        src = os.path.join(here, fn)
        if os.path.isfile(src) and any(fnmatch.fnmatch(fn, p) for p in PROGRAM_PATTERNS):
            shutil.copy2(src, os.path.join(backup, fn))
    # neue Dateien erst vollständig daneben schreiben, dann austauschen
    staging = tempfile.mkdtemp(prefix="aw_update_", dir=os.path.dirname(here.rstrip("/")))
    try:
        for rel, b in info["files"].items():
            with open(os.path.join(staging, rel), "wb") as f:
                f.write(b)
        for rel in info["files"]:
            os.replace(os.path.join(staging, rel), os.path.join(here, rel))
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(os.path.join(here, "__pycache__"), ignore_errors=True)
    with open(MARKER, "w", encoding="utf-8") as f:
        json.dump({"state": "pending", "from": current, "to": new, "t": time.time()}, f)
    wd = os.path.join(backup, "_waechter.py")
    if sys.platform == "win32":
        with open(wd, "w", encoding="utf-8") as f:
            f.write(WATCHDOG_WIN)
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        subprocess.Popen([pyw if os.path.isfile(pyw) else sys.executable, wd, str(port), new, current, here, backup, label, win_root()],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                         creationflags=0x00000008 | 0x00000200 | 0x08000000)   # DETACHED | NEW_GROUP | NO_WINDOW
    else:
        with open(wd, "w") as f:
            f.write(WATCHDOG)
        subprocess.Popen([sys.executable, wd, str(port), new, current, here, backup, label, str(os.getuid())],
                         start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True)
    return {"from": current, "to": new}


def backup_dir(here: str) -> str:
    return os.path.join(os.path.dirname(here.rstrip("/")), "AnyWatch.vorher")


def backup_version(here: str) -> str | None:
    """Version der Sicherung „AnyWatch.vorher“ (vom letzten Update) oder None."""
    try:
        with open(os.path.join(backup_dir(here), "anywatch.py"), "rb") as f:
            m = re.search(rb'^VERSION = "([^"]+)"', f.read(), re.M)
        return m.group(1).decode() if m else None
    except OSError:
        return None


def restore(here: str, current: str, port: int) -> dict:
    """Vorherige Version aus „AnyWatch.vorher“ zurückspielen (ab 2.3) – gleicher Ablauf wie ein Update,
    danach liegt die bisherige Version als Sicherung bereit (ein zweiter Klick holt sie wieder)."""
    bdir = backup_dir(here)
    if not backup_version(here):
        raise ValueError("Keine Sicherung vorhanden – zurück geht es nur nach einem Update über AnyWatch")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for fn in os.listdir(bdir):
            src = os.path.join(bdir, fn)
            if os.path.isfile(src) and any(fnmatch.fnmatch(fn, p) for p in PROGRAM_PATTERNS):
                z.write(src, "AnyWatch/" + fn)
    return install(buf.getvalue(), here, current, port, allow_same=True, allow_older=True)


def startup_note(version: str):
    """Beim Start: Ergebnis eines Updates melden (Text, Art) oder None."""
    try:
        with open(MARKER) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    try:
        os.remove(MARKER)
    except OSError:
        pass
    if d.get("state") == "pending" and d.get("to") == version:
        return f"Update installiert: {d.get('from')} → Spoolmanager {version}", "info"
    if d.get("state") == "rollback":
        logp = r"%LOCALAPPDATA%\AnyWatch\Logs\AnyWatch.log" if sys.platform == "win32" else "~/Library/Logs/AnyWatch.log"
        return (f"Update auf {d.get('to')} fehlgeschlagen – Version {version} wurde automatisch wiederhergestellt. "
                f"Protokoll: {logp}", "warn")
    return None
