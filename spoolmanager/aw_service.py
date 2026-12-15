"""AnyWatch – Wächter für den Hintergrundbetrieb unter Windows (ab 2.9 mit mehreren Druckern und Update über ⚙️).

Start (Autostart-Eintrag in HKCU\\…\\Run, ohne Fenster):
    pythonw.exe aw_service.py                         Hauptdrucker (Port 8080)
    pythonw.exe aw_service.py --profile "Kobra S1" --port 8081
Startet anywatch.py, startet es nach Absturz oder Update neu. Beenden: Datei stop[-<profil>].flag anlegen und den
Prozess aus child[-<profil>].pid beenden (macht der Installer).
Dateien in %LOCALAPPDATA%\\AnyWatch: service*.pid (Wächter), child*.pid (AnyWatch), stop*.flag, Logs\\AnyWatch*.log
"""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "AnyWatch")
NO_WINDOW = 0x08000000


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
               .replace("ß", "ss")).strip("-")
    return s[:30]


def port_busy(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(1)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def main():
    args = sys.argv[1:]
    profile, port = "", 8080
    if "--profile" in args:
        profile = args[args.index("--profile") + 1]
    if "--port" in args:
        port = int(args[args.index("--port") + 1])
    sl = slug(profile)
    sfx = "-" + sl if sl else ""
    os.makedirs(os.path.join(ROOT, "Logs"), exist_ok=True)
    log = os.path.join(ROOT, "Logs", f"AnyWatch{sfx}.log")
    pidfile = os.path.join(ROOT, f"service{sfx}.pid")
    childpid = os.path.join(ROOT, f"child{sfx}.pid")
    stopflag = os.path.join(ROOT, f"stop{sfx}.flag")
    if port_busy(port):
        return                      # läuft schon (zweite Anmeldung, doppelter Start …)
    try:
        os.remove(stopflag)         # alter Stopp-Wunsch gilt nicht für einen neuen Start
    except OSError:
        pass
    with open(pidfile, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"                           # Dateien und Ausgaben immer UTF-8 (Umlaute, JSON)
    env["PYTHONIOENCODING"] = "utf-8"
    env["AW_SERVICE"] = "win" + (":" + sl if sl else "")   # aw_update erkennt den Hintergrundbetrieb
    cmd = [sys.executable, "-X", "utf8", os.path.join(HERE, "anywatch.py"), "--log", log]
    if profile:
        cmd += ["--profile", profile, "--port", str(port), "--allow-sleep"]
    quick = 0
    while True:
        if os.path.exists(stopflag):
            break
        started = time.time()
        p = subprocess.Popen(cmd, cwd=HERE, env=env, creationflags=NO_WINDOW if sys.platform == "win32" else 0)
        with open(childpid, "w", encoding="utf-8") as f:
            f.write(str(p.pid))
        p.wait()
        if os.path.exists(stopflag):
            break
        ran = time.time() - started
        quick = quick + 1 if ran < 60 else 0
        time.sleep(3 if p.returncode == 0 and ran > 5 else (10 if quick < 3 else 30))   # Update: schnell neu; Dauerfehler: langsamer
    for f_ in (pidfile, childpid):
        try:
            os.remove(f_)
        except OSError:
            pass


if __name__ == "__main__":
    main()
