"""AnyWatch – Push-Nachrichten aufs Handy über ntfy (https://ntfy.sh, kostenlose App für iOS/Android).

Die App abonniert ein „Thema“ (geheimer Name); AnyWatch schickt Nachrichten per HTTPS an dieses Thema.
Gesendet wird als JSON an den Server – so funktionieren Umlaute und Emojis im Titel zuverlässig.
"""
from __future__ import annotations

import json
import os
import sys
import shutil
import ssl
import subprocess
import threading
import time
import urllib.request

DEFAULT_SERVER = "https://ntfy.sh"
EVENTS = {   # Ereignis → (Bezeichnung, Priorität 1–5, Tag)
    "done": ("Druck fertig", 4, "white_check_mark"),
    "fail": ("Druck abgebrochen / fehlgeschlagen", 4, "x"),
    "pause": ("Drucker pausiert (mit Grund)", 5, "warning"),
    "spool": ("Spule fast leer", 3, "thread"),
    "dry": ("ACE-Trocknung fertig", 3, "sunny"),
    "offline": ("Drucker während des Drucks nicht erreichbar", 4, "electric_plug"),
    "timelapse": ("Zeitraffer fertig", 2, "movie_camera"),
}
DEFAULT_EVENTS = {"done": True, "fail": True, "pause": True, "spool": True, "dry": True, "offline": True, "timelapse": False}


class Pusher:
    def __init__(self, cfg: dict, save, log=print, label_fn=None, click_fn=None):
        self.cfg = cfg
        self.save = save
        self.log = log
        self.label_fn = label_fn or (lambda: "")
        self.click_fn = click_fn or (lambda: None)
        self.last = {}          # Text → Zeit (keine doppelten Nachrichten kurz hintereinander)
        self.last_error = ""
        self.last_ok = 0.0

    # ---- Einstellungen
    def settings(self) -> dict:
        p = dict(self.cfg.get("push") or {})
        ev = dict(DEFAULT_EVENTS)
        ev.update(p.get("events") or {})
        return {"topic": p.get("topic") or "", "server": p.get("server") or DEFAULT_SERVER, "events": ev,
                "click": p.get("click") or "",
                "names": {k: v[0] for k, v in EVENTS.items()}, "last_error": self.last_error, "last_ok": self.last_ok}

    def configure(self, topic=None, server=None, events=None, click=None):
        p = dict(self.cfg.get("push") or {})
        if click is not None:
            c = str(click).strip().rstrip("/")
            if c and not c.startswith(("http://", "https://")):
                c = "http://" + c
            p["click"] = c
        if topic is not None:
            t = str(topic).strip().strip("/")
            if t and (len(t) < 6 or len(t) > 64 or not all(c.isalnum() or c in "-_" for c in t)):
                raise ValueError("Thema: 6–64 Zeichen, nur Buchstaben, Ziffern, - und _")
            p["topic"] = t
        if server is not None:
            s = str(server).strip().rstrip("/") or DEFAULT_SERVER
            if not s.startswith(("https://", "http://")):
                raise ValueError("Server muss mit https:// beginnen")
            p["server"] = s
        if isinstance(events, dict):
            ev = dict(p.get("events") or {})
            ev.update({k: bool(v) for k, v in events.items() if k in EVENTS})
            p["events"] = ev
        self.cfg["push"] = p
        self.save(self.cfg)

    # ---- Senden
    def notify(self, text: str, kind: str = "done", force: bool = False):
        s = self.settings()
        if not s["topic"] or (not force and not s["events"].get(kind)):
            return False
        now = time.time()
        if not force and now - self.last.get(text, 0) < 120:
            return False
        self.last[text] = now
        threading.Thread(target=self._send, args=(s, text, kind), daemon=True).start()
        return True

    def _post(self, req, url, body):
        """Senden; Python von python.org bringt ohne „Install Certificates“ keine Zertifikate mit →
        dann mit den Zertifikaten von macOS (/etc/ssl/cert.pem) bzw. über curl senden."""
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                r.read()
            return
        except Exception as e:  # noqa: BLE001
            if ("CERTIFICATE_VERIFY_FAILED" not in str(e) and not isinstance(getattr(e, "reason", None), ssl.SSLError)
                    and sys.platform != "win32"):    # Windows (ab 2.9.1): bei jedem Netzfehler noch über curl.exe versuchen
                raise
            first = e
        for ca in ("/etc/ssl/cert.pem", "/private/etc/ssl/cert.pem"):
            if os.path.isfile(ca):
                try:
                    with urllib.request.urlopen(req, timeout=15, context=ssl.create_default_context(cafile=ca)) as r:
                        r.read()
                    return
                except Exception:  # noqa: BLE001
                    pass
        curl = "/usr/bin/curl" if os.path.isfile("/usr/bin/curl") else shutil.which("curl")   # Windows 10/11: curl.exe
        if curl:
            r = subprocess.run([curl, "-sS", "-m", "15", "-f", "-H", "Content-Type: application/json", "-A", "Spoolmanager"]
                               + (["--ssl-no-revoke"] if sys.platform == "win32" else []) + ["--data-binary", "@-", url], input=json.dumps(body).encode("utf-8"),
                               capture_output=True, timeout=30, creationflags=0x08000000 if sys.platform == "win32" else 0)
            if r.returncode == 0:
                return
            raise RuntimeError(f"curl: {r.stderr.decode('utf-8', 'replace').strip()[:120]}")
        raise first

    def _send(self, s, text, kind):
        name, prio, tag = EVENTS.get(kind, ("AnyWatch", 3, "printer"))
        label = self.label_fn() or "Drucker"
        body = {"topic": s["topic"], "title": label, "message": text, "priority": prio, "tags": [tag]}
        click = s.get("click") or self.click_fn()   # eigene Adresse (z. B. Tailscale) oder Mac-IP im WLAN
        if click:
            body["click"] = click
        req = urllib.request.Request(s["server"] + "/", data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "Spoolmanager"})
        for attempt in range(3):
            try:
                self._post(req, s["server"] + "/", body)
                self.last_error, self.last_ok = "", time.time()
                self.log("Push gesendet:", text)
                return
            except Exception as e:  # noqa: BLE001
                self.last_error = str(e)[:150]
                time.sleep(5 * (attempt + 1))
        self.log("Push fehlgeschlagen:", self.last_error)
