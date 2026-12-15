#!/usr/bin/env python3
"""Chip-Brücke für Spoolmanager – läuft auf dem Mac, an dem der Proxmark3 hängt.

Spoolmanager (auf einem anderen Rechner) schickt die Chip-Daten aus der Bambu-RFID-Bibliothek hierher,
die Brücke schreibt sie mit dem Proxmark-Client (pm3). Nur aus dem Heimnetz erreichbar, nur feste Befehle.

Start: Doppelklick auf „Chip-Brücke starten.command“ (oder: python3 chip_bruecke.py)
Einstellungen: ~/.chipbruecke.json  ({"port": 8766})
"""
import base64, ipaddress, json, os, shutil, socket, subprocess, sys, tempfile, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.2.0"
CFG_PATH = os.path.expanduser("~/.chipbruecke.json")
DEFAULTS = {"port": 8766, "check_cmd": "hf mf info"}
# 1.2.0: Schreibablauf am 10.12.2026 mit Proxmark3 Easy + Gen2/CUID-Sticker getestet (X2D erkennt den Klon):
#   1. Chip-Nummer (Block 0) mit Werksschlüssel schreiben, 2. kompletten Inhalt samt Bambu-Schlüsseln mit --force,
#   3. prüfen: UID stimmt und Sektor 0 öffnet nicht mehr mit FFFFFFFFFFFF (= Bambu-Schlüssel sind drauf).
#   War der Sticker schon einmal beschrieben, setzt „hf mf wipe“ mit den alten Schlüsseln ihn vorher zurück (ohne Block 0).


def cfg():
    c = dict(DEFAULTS)
    try:
        with open(CFG_PATH, encoding="utf-8") as f:
            c.update(json.load(f))
    except (OSError, ValueError):
        pass
    return c


def pm3_path():
    return shutil.which("pm3") or next((p for p in ("/opt/homebrew/bin/pm3", "/usr/local/bin/pm3")
                                        if os.path.isfile(p) and os.access(p, os.X_OK)), None)


def run_pm3(cmd, timeout=90):
    exe = pm3_path()
    if not exe:
        return {"ok": False, "out": "pm3 nicht gefunden – Proxmark-Client per Homebrew installieren."}
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(exe) + os.pathsep + env.get("PATH", "/usr/bin:/bin")
    try:
        p = subprocess.run([exe, "-c", cmd], capture_output=True, text=True, timeout=timeout, env=env)
        out = (p.stdout or "") + (p.stderr or "")
        return {"ok": p.returncode == 0 and "[!!]" not in out, "out": out[-6000:]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "out": "Keine Antwort – Proxmark angeschlossen?"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "out": str(e)}


def chip_kind(out):
    o = out.lower()
    if "cuid" in o or "gen 2" in o or "gen2" in o:
        return "Gen2 / CUID ✓"
    if "gen 1a" in o or "gen1a" in o:
        return "Gen1a – vom AMS abgelehnt ✗"
    return ""


def _uid_of(out):
    import re
    m = re.search(r"UID:\s*((?:[0-9A-Fa-f]{2}\s?){4,7})", out)
    return m.group(1).replace(" ", "").upper() if m else ""


def write_tag(uid, dump, key, old=b""):
    """Bambu-Klon auf Gen2/CUID schreiben – Ablauf wie im Terminal getestet (10.12.2026)."""
    log = []
    with tempfile.TemporaryDirectory() as td:
        fb, fk, fo = (os.path.join(td, n) for n in (f"hf-mf-{uid}-dump.bin", f"hf-mf-{uid}-key.bin", "old-key.bin"))
        for fn, data in ((fb, dump), (fk, key), (fo, old)):
            if data:
                with open(fn, "wb") as f:
                    f.write(data)
        steps = []
        if old:                                    # schon beschriebener Sticker → erst zurücksetzen (Block 0 bleibt)
            steps.append(("Zurücksetzen", f"hf mf wipe -f {fo}", 120))
        steps += [("Chip-Nummer", f"hf mf wrbl --blk 0 -k FFFFFFFFFFFF -d {dump[:16].hex().upper()} --force", 30),
                  ("Inhalt + Schlüssel", f"hf mf restore --1k --uid {uid} -k {fk} -f {fb} --force", 120)]
        for name, cmd, to in steps:
            r = run_pm3(cmd, to)
            log.append(f"── {name} ──\n{r['out'][-2500:]}")
            print("   ", name, "ok" if r["ok"] else "?", flush=True)
    chk = run_pm3("hf mf info", 30)
    log.append(f"── Prüfen ──\n{chk['out'][-2500:]}")
    now = _uid_of(chk["out"])
    o = chk["out"].upper()
    open_s0 = "SECTOR 0 KEY A... FFFFFFFFFFFF" in " ".join(o.split())
    if now != uid:
        msg = f"✗ Chip-Nummer ist {now or 'nicht lesbar'} statt {uid}. Sticker ruhig mittig auflegen und nochmal schreiben."
        ok = False
    elif open_s0:
        msg = "✗ Bambu-Schlüssel fehlen noch (Sektor 0 öffnet mit Werksschlüssel). Nochmal schreiben."
        ok = False
    else:
        msg = f"✓ Chip {uid} geschrieben – Bambu-Schlüssel drauf. Jetzt im AMS testen."
        ok = True
    print("   ", msg, flush=True)
    return {"ok": ok, "msg": msg, "uid_now": now, "out": (msg + "\n\n" + "\n".join(log))[-9000:]}


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.168.0.1", 9))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


class H(BaseHTTPRequestHandler):
    server_version = "ChipBruecke/" + VERSION

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _allowed(self):
        try:
            ip = ipaddress.ip_address(self.client_address[0])
            return ip.is_private or ip.is_loopback or ip in ipaddress.ip_network("100.64.0.0/10")
        except ValueError:
            return False

    def do_GET(self):
        if not self._allowed():
            return self._json({"ok": False, "error": "nur Heimnetz"}, 403)
        if self.path.split("?")[0] == "/ping":
            return self._json({"ok": True, "app": "chipbruecke", "version": VERSION, "pm3": bool(pm3_path()),
                               "host": socket.gethostname()})
        self._json({"ok": False, "error": "unbekannt"}, 404)

    def do_POST(self):
        if not self._allowed():
            return self._json({"ok": False, "error": "nur Heimnetz"}, 403)
        n = int(self.headers.get("Content-Length") or 0)
        if n > 64 * 1024:
            return self._json({"ok": False, "error": "zu groß"}, 413)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._json({"ok": False, "error": "kein JSON"}, 400)
        path = self.path.split("?")[0]
        c = cfg()
        if path == "/check":
            print(time.strftime("%H:%M:%S"), "Chip prüfen …", flush=True)
            r = run_pm3(c["check_cmd"], 30)
            r["kind"] = chip_kind(r["out"])
            print("   ", r["kind"] or ("ok" if r["ok"] else "Fehler"), flush=True)
            return self._json(r)
        if path == "/write":
            try:
                uid = str(body.get("uid") or "").upper()
                if not (len(uid) == 8 and all(ch in "0123456789ABCDEF" for ch in uid)):
                    raise ValueError("UID ungültig")
                dump = base64.b64decode(body["bin"])
                key = base64.b64decode(body["key"]) if body.get("key") else b""
                if len(dump) != 1024:
                    raise ValueError("Chip-Daten müssen 1024 Byte haben")
            except (KeyError, ValueError) as e:
                return self._json({"ok": False, "out": f"Daten fehlerhaft: {e}"}, 400)
            label = str(body.get("label") or "")[:80]
            try:
                old = base64.b64decode(body["old_key"]) if body.get("old_key") else b""
            except ValueError:
                old = b""
            if not key:
                return self._json({"ok": False, "out": "Schlüsseldatei fehlt – ohne Bambu-Schlüssel erkennt das AMS den Chip nicht."}, 400)
            print(time.strftime("%H:%M:%S"), f"Schreibe {label} (Original {uid}) …", flush=True)
            return self._json(write_tag(uid, dump, key, old))
        self._json({"ok": False, "error": "unbekannt"}, 404)


def main():
    c = cfg()
    port = int(c.get("port") or 8766)
    try:
        srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    except OSError:
        print(f"Port {port} ist belegt – läuft die Brücke schon in einem anderen Fenster?")
        sys.exit(1)
    host = socket.gethostname()
    host = host if host.endswith(".local") else host.split(".")[0] + ".local"
    print(f"\n  🏷  Chip-Brücke {VERSION} läuft")
    print(f"  Proxmark-Client: {'gefunden ✓' if pm3_path() else 'FEHLT – per Homebrew installieren'}")
    print(f"\n  In Spoolmanager → Chips → 📁 als Adresse eintragen:")
    print(f"     {lan_ip()}:{port}      (oder {host}:{port})")
    print(f"\n  Fenster offen lassen, solange du Chips schreibst. Beenden: Fenster schließen oder Ctrl+C.\n", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
