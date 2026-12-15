#!/usr/bin/env python3
"""Spoolmanager – Spulen- und Druckübersicht für Bambu-Lab-Drucker im Heimnetz (ab 3.0, vorher AnyWatch).

Liest die Drucker lokal mit (MQTT, nur lesen), führt das Spulenlager und bucht nach jedem Druck den Verbrauch je Slot
aus dem Bambu-Konto. Steuern bleibt Bambu Studio / Bambu Handy überlassen.

Der Dateiname bleibt „anywatch.py“: Autostart, Update und Einstellungen der bisherigen Installation laufen so weiter.
"""
from __future__ import annotations

import argparse
import glob
import gzip
import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
import zipfile
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aw_bambu  # noqa: E402
import aw_update as awu  # noqa: E402
import aw_tags  # noqa: E402
import aw_localfile  # noqa: E402
from aw_history import PrintHistory  # noqa: E402
from aw_push import Pusher  # noqa: E402
from aw_spools import SpoolStore  # noqa: E402

VERSION = "3.7.2"
APP = "Spoolmanager"
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.expanduser("~/.kobra_dashboard.json")     # gemeinsame Einstellungen (Port, Preis, Push) – Name bleibt
PRINTS_PATH = os.path.expanduser("~/.filahub_prints.json")
MIGRATION_PATH = os.path.expanduser("~/.filahub_migration.json")
COVER_DIR = os.path.expanduser("~/.filahub_covers")
RFID_PATH = os.path.expanduser("~/.filahub_rfid.json")

# 3.1: Farbnamen für Bambu-Spulen mit Chip (der Chip liefert nur den Farbcode). Nur exakte Treffer, sonst bleibt der Name leer.
BAMBU_COLORS = {
    "basic": {"FFFFFF": "Jade White", "000000": "Black", "8E9089": "Gray", "A6A9AA": "Silver", "C12E1F": "Red",
              "FF6A13": "Orange", "F4EE2A": "Yellow", "00AE42": "Bambu Green", "0A2989": "Blue", "0086D6": "Cyan",
              "EC008C": "Magenta", "5E43B7": "Purple", "9D432C": "Brown", "F7E6DE": "Beige", "F55A74": "Pink",
              "E4BD68": "Gold", "847D48": "Bronze", "3F8E43": "Mistletoe Green", "6F5034": "Cocoa Brown",
              "482960": "Indigo Purple", "00B1B7": "Turquoise", "F5547C": "Hot Pink", "FEC600": "Sunflower Yellow",
              "FF9016": "Pumpkin Orange", "9D2235": "Maroon Red", "545454": "Dark Gray", "D1D3D5": "Light Gray",
              "5B6579": "Blue Gray", "0056B8": "Cobalt Blue"},
    "matte": {"FFFFFF": "Ivory White", "000000": "Charcoal", "9B9EA0": "Ash Gray", "757575": "Nardo Gray",
              "D3B7A7": "Latte Brown", "7D6556": "Dark Brown", "F7D959": "Lemon Yellow", "F99963": "Mandarin Orange",
              "DE4343": "Scarlet Red", "E8AFCF": "Sakura Pink", "AE96D4": "Lilac Purple", "0078BF": "Marine Blue",
              "56B7E6": "Sky Blue", "61C680": "Grass Green", "68724D": "Dark Green", "E8DBB7": "Desert Tan",
              "CBC6B8": "Bone White", "BB3D43": "Dark Red", "042F56": "Dark Blue", "B15533": "Terracotta",
              "AE835B": "Caramel", "950051": "Plum", "A3D8E1": "Ice Blue", "C2E189": "Apple Green", "4D3324": "Dark Chocolate"},
}


def bambu_color_name(sub: str, hexcol: str) -> str:
    h = str(hexcol or "").lstrip("#").upper()[:6]
    fam = "matte" if "MATTE" in str(sub or "").upper() else "basic"
    return BAMBU_COLORS.get(fam, {}).get(h, "")
DEFAULT_PRICE = None
NEUTRAL = "__filahub__"            # Lager-Sicht: jede eingelegte Spule erscheint als „steckt in Drucker X“
STATIC = {"/icon-180.png": "icon-180.png", "/icon-512.png": "icon-512.png", "/favicon.png": "icon-64.png"}
GZIP_TYPES = ("application/json", "text/html", "text/plain", "application/manifest+json")


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG_PATH)
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except OSError:
        pass


def clean_name(n: str) -> str:
    n = re.sub(r"\.(gcode|3mf|gco)$", "", str(n or ""), flags=re.I)
    return " ".join(n.replace("_", " ").split())


# --------------------------------------------------------------------------- Umstieg von AnyWatch (einmalig)
def migrate(hub) -> None:
    """3.0: Anycubic-Teil abgeschaltet. Einmalig: Spulen aus Anycubic-Slots zurück ins Lager, Bambu-Drucke aus dem alten
    Verlauf übernehmen, angebrochene Spulen auf „bitte wiegen“. Alte Dateien bleiben unangetastet liegen."""
    try:
        with open(MIGRATION_PATH, encoding="utf-8") as f:
            done = json.load(f)
    except (OSError, ValueError):
        done = {}
    if done.get("v3"):
        return
    aw_bambu.migrate_cfg()
    keys = {p["key"] for p in aw_bambu.printers()} | {aw_bambu.PRINTER}
    st = hub.lager
    freed = 0
    with st._tx():
        for s in st.spools:
            if s.get("slot") is not None and (s.get("printer") or "") not in keys:
                s["slot"] = None
                s.pop("printer", None)
                freed += 1
        st.pending = []
        st.resync = []
        st._save()
    imported = 0
    seen = {e.get("id") for e in hub.prints.entries}
    for path in sorted(glob.glob(os.path.expanduser("~/.anywatch_prints*.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        rows = d.get("entries") if isinstance(d, dict) else d
        for e in rows or []:
            if isinstance(e, dict) and (e.get("printer") in keys or e.get("badge") in keys) and e.get("id") not in seen:
                hub.prints.add_external(dict(e))
                seen.add(e.get("id"))
                imported += 1
    weigh = st.mark_weigh()
    hub.note((f"👋 Spoolmanager {VERSION}: nur noch Bambu Lab. " if (freed or imported or weigh) else f"👋 Willkommen bei Spoolmanager {VERSION}. ")
             + (f"{freed} Spule{'n' if freed != 1 else ''} aus den Anycubic-Slots zurück ins Lager. " if freed else "")
             + (f"{imported} Bambu-Druck{'e' if imported != 1 else ''} in den Verlauf übernommen. " if imported else "")
             + (f"{weigh} angebrochene Spule{'n' if weigh != 1 else ''} bitte einmal wiegen." if weigh else ""))
    try:
        with open(MIGRATION_PATH, "w", encoding="utf-8") as f:
            json.dump({"v3": int(time.time()), "freed": freed, "imported": imported, "weigh": weigh}, f)
    except OSError:
        pass


# --------------------------------------------------------------------------- Demo (Bildschirmfotos, Tests)
class DemoProbe(threading.Thread):
    """Gespielter Drucker für --demo: AMS mit 4 Slots, externer Halter, laufender Druck."""

    def __init__(self, key, note=None, log=print, ext=(254, 255), ams=1, nozzles=2):
        super().__init__(daemon=True)
        self.key, self.on_event, self.stopped = key, None, False
        self.ext, self.ams, self.nz = ext, ams, nozzles
        self.t0 = time.time()

    def run(self):
        while not self.stopped:
            time.sleep(5)

    def reconnect(self):
        pass

    def snapshot(self, full=False):
        pct = int((time.time() - self.t0) / 6) % 100
        cols = ["#000000", "#d9b98a", "#8e8e8e", "#f5f5f0"]
        types = ["PLA", "PLA", "PETG", "PLA"]
        units = [{"id": u, "name": f"AMS {u + 1}", "humidity": 18, "temp": "24.5", "dry_min": 0,
                  "trays": [{"gid": u * 4 + i, "label": f"{chr(65 + u)}{i + 1}", "type": types[i], "color": cols[i], "brand": "",
                             "loaded": True, "active": u == 0 and i == 1, "remain": 80 if i == 3 and self.nz == 1 else -1,
                             "bbl": i == 3 and self.nz == 1, "state": 11,
                             "uuid": "A1B2C3D4E5F60718293A4B5C6D7E8F90" if i == 3 and self.nz == 1 else "", "weight": 1000,
                             "brand": "PLA Matte" if i == 3 and self.nz == 1 else ""}
                            for i in range(4)]} for u in range(self.ams)]
        ext = [{"gid": g, "label": "Extern", "type": "PLA", "color": "#e02020", "brand": "", "loaded": True, "active": False}
               for g in self.ext]
        nz = [{"id": 1, "name": "links", "temp": 220, "target": 220}, {"id": 0, "name": "rechts", "temp": 38, "target": None}][: self.nz]
        if self.nz == 1:
            nz[0]["name"] = ""
        v = {"state": "RUNNING", "state_de": "druckt", "active": True, "percent": pct, "remaining_min": 100 - pct,
             "layer": pct * 3, "layers": 300, "name": "Beispiel Halterung", "source": "cloud", "error": 0, "task_id": "1",
             "stage": "Bett wird gelevelt" if pct % 10 < 3 else "", "hms": ["0300_0100_0001_0007"] if self.nz == 1 and pct > 2 else [],
             "bed": 60, "bed_target": 60, "chamber": 31, "nozzles": nz, "ams": units, "ext": ext, "wifi": "-58dBm",
             "speed": 2, "firmware": "01.02.00.00"}
        cfg = aw_bambu.printer_cfg(self.key) or {"key": self.key}
        return {"status": "verbunden", "error": "", "since": self.t0, "last_msg": time.time(), "count": 42,
                "cfg": aw_bambu.public_cfg(cfg), "summary": {"gcode_state": "RUNNING", "mc_percent": pct, "ams_units": self.ams},
                "view": v}


# --------------------------------------------------------------------------- Zentrale
class Hub:
    def __init__(self, cfg: dict, demo=False):
        self.cfg = cfg
        self.demo = demo
        self.lock = threading.Lock()
        self.events = deque(maxlen=200)
        self.prints = PrintHistory(path=PRINTS_PATH, persist=True)
        self.lager = SpoolStore(persist=True, printer=NEUTRAL)
        self.stores: dict[str, SpoolStore] = {}
        self.probes: dict = {}
        self.port = 8080
        self.rfid_pending: dict = {}       # uuid → Angaben vom Chip (neue Bambu-Spule im AMS)
        self.hms_seen: dict = {}           # Drucker → bekannte HMS-Codes (nur neue melden)
        try:
            with open(RFID_PATH, encoding="utf-8") as f:
                self.rfid_dismissed = set(json.load(f).get("dismissed") or [])
        except (OSError, ValueError):
            self.rfid_dismissed = set()
        self.rfid_gone = {}     # 3.6.1: Chip-Spule meldet sich nicht mehr in ihrem Slot → nach 90 s zurück ins Lager
        self.rfid_hold = {}     # 3.5.5: Chip-Spule von Hand ins Lager/gelöscht → nicht sofort wieder dem Slot zuordnen
        self.pusher = Pusher(cfg, save_config, log=log, label_fn=lambda: APP,
                             click_fn=lambda: f"http://{tailscale_ip() or lan_ip()}:{self.port}")

    def note(self, text: str, level: str = "info"):
        with self.lock:
            self.events.appendleft({"t": time.time(), "text": text, "level": level})
        log("Meldung:", text)

    def push(self, text, kind):
        threading.Thread(target=self.pusher.notify, args=(text, kind), daemon=True).start()

    def store(self, key: str) -> SpoolStore:
        if key not in self.stores:
            self.stores[key] = SpoolStore(persist=True, printer=key)
        return self.stores[key]

    def name_of(self, key: str) -> str:
        p = aw_bambu.printer_cfg(key) or {}
        return p.get("name") or key

    # ---- Drucker-Verbindungen (je Drucker ein Thread)
    def sync_printers(self):
        want = {p["key"] for p in aw_bambu.printers()}
        for k in list(self.probes):
            if k not in want:
                self.probes.pop(k).stopped = True
        for i, k in enumerate(sorted(want - set(self.probes))):
            if self.demo:
                one = "P2S" in k.upper()
                pr = DemoProbe(k, ext=(254,) if one else (254, 255), nozzles=1 if one else 2)
            else:
                pr = aw_bambu.BambuProbe(k, note=self.note, log=log)
            pr.on_event = lambda kind, info, k=k: self.event(k, kind, info)
            self.probes[k] = pr
            pr.start()
        for pr in self.probes.values():
            if hasattr(pr, "reconnect"):
                pr.reconnect()

    def printer_list(self) -> list:
        out = []
        for p in aw_bambu.printers():
            pr = self.probes.get(p["key"])
            out.append({"key": p["key"], "name": p.get("name") or p["key"], "status": pr.status if pr and hasattr(pr, "status")
                        else ("verbunden" if pr else "aus")})
        return out

    def slots_of(self, key: str) -> dict:
        st = self.store(key)
        with st.lock:
            st._refresh()
            return {str(x["slot"]): {k: x.get(k) for k in ("id", "manufacturer", "material", "subtype", "color", "color_name",
                                                          "remaining", "net", "weigh_due")}
                    for x in st.spools if x.get("slot") is not None and st._mine(x) and not x.get("archived")}

    # ---- Druckereignisse
    def event(self, key, kind, info):
        name = info.get("name") or "Druck"
        v = info.get("view") or {}
        lbl = self.name_of(key)
        if kind == "start":
            self.note(f"🖨 {lbl}: Druck gestartet – {name}")
            return
        if kind == "pause":
            code = v.get("error")
            why = (aw_bambu.err_text(code) or f"Fehler {aw_bambu.err_label(code)}") if code else (v.get("stage") or "")
            self.note(f"⏸ {lbl}: pausiert – {name}" + (f" · {why}" if why else ""), "warn")
            if code and aw_bambu.spool_related(code):   # 3.7.2: Push nur bei Spulen-Problemen, Rest meldet Bambu Handy
                self.push(f"⏸ {lbl} pausiert: {name}" + (f" – {why}" if why else ""), "pause")
            return
        res = {"finish": "fertig", "failed": "fehlgeschlagen"}.get(kind, "abgebrochen")
        started, ended = info.get("started"), info.get("ended") or time.time()
        seen = started and info.get("seen_start")
        entry = {"id": uuid.uuid4().hex[:10], "filename": name, "result": res,
                 "state": {"fertig": "finished", "fehlgeschlagen": "failed"}.get(res, "stoped"),
                 "started": round(started) if seen else None, "ended": round(ended),
                 "duration_min": round((ended - started) / 60) if seen else None,
                 "grams": None, "printer": key, "badge": lbl, "source": info.get("source") or "",
                 "layers": v.get("layers"), "progress": v.get("percent"), "task_id": info.get("task_id") or "",
                 "gcode_file": info.get("gcode_file") or v.get("gcode_file") or "", "trays": list(info.get("trays") or []),
                 "mapping": info.get("mapping")}
        self.prints.add_external(entry)
        pct = info.get("percent") if info.get("percent") is not None else v.get("percent")
        factor = 1.0 if res == "fertig" else max(0.0, min(1.0, (pct or 0) / 100))
        cloud = aw_bambu.cloud_status()["logged_in"]
        if cloud and str(info.get("source") or "").lower() == "cloud":
            threading.Thread(target=self.cloud_book, args=(key, entry, name, factor), daemon=True).start()
        else:   # 3.4: Stick/LAN – zuerst die Druckdatei auf dem Drucker, sonst Bambu-Konto
            threading.Thread(target=self.local_or_cloud, args=(key, entry, name, factor, cloud), daemon=True).start()
        icon = {"fertig": "✅", "fehlgeschlagen": "❌"}.get(res, "⏹")
        self.note(f"{icon} {lbl}: {name} – {res}", "info" if res == "fertig" else "warn")
        self.push(f"{icon} {lbl} {res}: {name}", "done" if res == "fertig" else "fail")

    def cloud_book(self, key, entry, name, factor, wait=None, tries=12):
        """Nach Druckende: Auftrag im Bambu-Konto suchen (erscheint mit etwas Verzögerung), Gramm je Slot buchen."""
        lbl = self.name_of(key)
        sn = (aw_bambu.printer_cfg(key) or {}).get("sn") or ""
        time.sleep(int(os.environ.get("AW_BAMBU_WAIT") or 30) if wait is None else wait)
        last_err, t_ = "", None
        for _ in range(tries):
            try:
                t_ = aw_bambu.find_task(aw_bambu.cloud_tasks(15, sn), entry.get("task_id"), name, entry.get("ended") or time.time())
            except aw_bambu.CloudError as e:
                last_err = str(e)
                if "abgelaufen" in last_err or "Nicht beim" in last_err:
                    break
            if t_:
                break
            time.sleep(60)
        if not t_:
            if self.local_book(key, entry, name, factor, quiet=True):      # 3.4: vielleicht vom Stick gestartet
                return
            self.note(f"{lbl}: Verbrauch für „{name}“ nicht im Bambu-Konto gefunden{' – ' + last_err if last_err else ''}. "
                      "Im Verlauf von Hand nachtragen.", "warn")
            if "abgelaufen" in last_err:
                self.push("🔑 Bambu-Anmeldung in Spoolmanager abgelaufen – bitte neu anmelden", "fail")
            return
        cur = self.prints.get(entry["id"]) or entry
        self.save_cover(cur, t_)
        if cur.get("spools"):
            return                                   # inzwischen von Hand gebucht
        use = aw_bambu.task_usage(t_, factor)
        st = self.store(key)
        slots = {}
        for k, g in use["slots"].items():            # extern: Bambu meldet 254 oder 255 – dorthin, wo die Spule steckt
            if k in (254, 255) and not st.by_slot(k) and st.by_slot(509 - k):
                k = 509 - k
            slots[k] = slots.get(k, 0) + g
        res_ = st.consume(slots, label=f"{clean_name(name)} ({lbl})", entry_id=cur["id"])
        fields = {"grams": round(use["total"], 1), "from_cloud": True, "spools": res_["spools"]}
        if res_["spools"] and res_["known"]:
            fields["spool_cost"] = res_["cost"]
        if not cur.get("duration_min") and use["minutes"]:
            fields["duration_min"] = use["minutes"]
        self.prints.update_entry(cur, **fields)
        booked = ", ".join(f"{round(x['grams'])} g {x['label']} ({aw_bambu.slot_label(x['slot']) if x.get('slot') is not None else '?'})"
                           for x in res_["spools"])
        missing = [f"{aw_bambu.slot_label(k)} {round(g)} g" for k, g in slots.items() if not st.by_slot(k)]
        msg = f"🧵 {lbl}: {round(use['total'])} g für „{name}“" + (f" – abgezogen: {booked}" if booked else "")
        if missing:
            msg += f" · ohne zugeordnete Spule: {', '.join(missing)}"
        if factor < 1:
            msg += f" (anteilig {round(factor * 100)} %)"
        self.note(msg, "warn" if missing else "info")
        low = [x for x in res_["spools"] if x.get("low")]
        if low:
            self.push("🧵 Fast leer: " + ", ".join(f"{x['label']} ({round(x['remaining'])} g)" for x in low), "spool")

    # ---- 3.4: Verbrauch aus der Druckdatei auf dem Drucker (USB-Stick / LAN-Drucke)
    def local_or_cloud(self, key, entry, name, factor, cloud):
        time.sleep(int(os.environ.get("AW_LOCAL_WAIT") or 8))
        if self.local_book(key, entry, name, factor, quiet=cloud):
            return
        if cloud:
            self.cloud_book(key, entry, name, factor, wait=0, tries=3)

    def local_book(self, key, entry, name, factor, quiet=False, raise_err=False) -> bool:
        lbl = self.name_of(key)
        cfg_ = aw_bambu.printer_cfg(key) or {}
        cur = self.prints.get(entry["id"]) or entry
        if cur.get("spools"):
            return True
        if not (cfg_.get("ip") and cfg_.get("code")):
            if raise_err:
                raise ValueError("Für diesen Drucker fehlt IP oder Zugangscode")
            return False
        st = self.store(key)
        loaded = {}
        try:
            v = (self.probes[key].snapshot() or {}).get("view") or {}
            for t in [x for u in (v.get("ams") or []) for x in u.get("trays") or []] + list(v.get("ext") or []):
                if t.get("loaded"):
                    loaded[t["gid"]] = {"type": t.get("type"), "color": t.get("color")}
        except Exception:  # noqa: BLE001
            pass
        try:
            u = aw_localfile.usage(cfg_["ip"], cfg_["code"], cur.get("gcode_file") or "", name, cur.get("mapping"),
                                   cur.get("trays") or [], loaded)
        except Exception as e:  # noqa: BLE001
            log("Druckdatei:", lbl, name, repr(e))
            if raise_err:
                raise ValueError(f"Druckdatei nicht lesbar: {e}") from e
            if not quiet:
                self.note(f"{lbl}: Verbrauch für „{name}“ weder im Bambu-Konto noch aus der Druckdatei – im Verlauf nachtragen ({e}).", "warn")
            return False
        slots = {}
        for k, g in u["slots"].items():
            if k in (254, 255) and not st.by_slot(k) and st.by_slot(509 - k):
                k = 509 - k
            slots[k] = slots.get(k, 0) + g * factor
        res_ = st.consume(slots, label=f"{clean_name(name)} ({lbl})", entry_id=cur["id"])
        fields = {"grams": round(u["total"] * factor, 1), "from_file": True, "spools": res_["spools"], "file_map": u["how"]}
        if res_["spools"] and res_["known"]:
            fields["spool_cost"] = res_["cost"]
        self.prints.update_entry(cur, **fields)
        booked = ", ".join(f"{round(x['grams'])} g {x['label']} ({aw_bambu.slot_label(x['slot']) if x.get('slot') is not None else '?'})"
                           for x in res_["spools"])
        missing = [f"{aw_bambu.slot_label(k)} {round(g)} g" for k, g in slots.items() if not st.by_slot(k)]
        msg = f"🧵 {lbl}: {round(u['total'] * factor)} g für „{name}“ (aus der Druckdatei)" + (f" – abgezogen: {booked}" if booked else "")
        if missing:
            msg += f" · ohne zugeordnete Spule: {', '.join(missing)}"
        if u["unmapped"]:
            msg += f" · {round(u['unmapped'])} g keinem Slot zuzuordnen"
        if u["how"] == "Farbe" and len(u["filaments"]) > 1:
            msg += " · Slots nach Farbe zugeordnet – bitte prüfen"
        if factor < 1:
            msg += f" (anteilig {round(factor * 100)} %)"
        self.note(msg, "warn" if (missing or u["unmapped"]) else "info")
        return True

    # ---- 3.1: Vorschaubilder aus dem Bambu-Konto
    def save_cover(self, entry, task) -> bool:
        if not entry or entry.get("cover") or not task:
            return False
        got = aw_bambu.fetch_cover(task.get("cover") or "")
        if not got:
            return False
        raw, ct = got
        try:
            os.makedirs(COVER_DIR, exist_ok=True)
            ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[ct]
            with open(os.path.join(COVER_DIR, f"{entry['id']}.{ext}"), "wb") as f:
                f.write(raw)
        except OSError:
            return False
        cur = self.prints.get(entry["id"])
        if cur:
            self.prints.update_entry(cur, cover=ext)
        return True

    def backfill_covers(self):
        """Für die letzten Drucke ohne Bild einmal im Bambu-Konto nachsehen (alle 6 h)."""
        while True:
            try:
                if aw_bambu.cloud_status()["logged_in"]:
                    for p in aw_bambu.printers():
                        rows = [e for e in self.prints.entries[-150:] if e.get("printer") == p["key"] and not e.get("cover")
                                and (e.get("cover_try") or 0) < 3]
                        if not rows or not p.get("sn"):
                            continue
                        tasks = aw_bambu.cloud_tasks(50, p["sn"])
                        for e in rows:
                            t_ = aw_bambu.find_task(tasks, e.get("task_id"), e.get("filename"), e.get("ended") or 0)
                            if not (t_ and self.save_cover(e, t_)):
                                cur = self.prints.get(e["id"])
                                if cur:
                                    self.prints.update_entry(cur, cover_try=(cur.get("cover_try") or 0) + 1)
            except Exception as e:  # noqa: BLE001
                log("Vorschaubilder:", repr(e))
            time.sleep(6 * 3600)

    # ---- 3.1: Fehler (HMS) und Bambu-Spulen mit Chip beobachten
    def watch(self):
        try:
            aw_bambu.hms_refresh()
        except Exception as e:  # noqa: BLE001
            log("Fehlertexte:", repr(e))
        while True:
            time.sleep(5)
            for key, pr in list(self.probes.items()):
                try:
                    snap = pr.snapshot() or {}
                    v = snap.get("view") or {}
                except Exception:  # noqa: BLE001
                    continue
                if not v:
                    continue
                self._check_hms(key, v)
                self._check_rfid(key, v, snap.get("status") == "verbunden")

    def _check_hms(self, key, v):
        codes = {c for c in (v.get("hms") or []) if aw_bambu.spool_related(c)}   # 3.7.2: nur Spulensystem
        old = self.hms_seen.get(key)
        self.hms_seen[key] = codes
        if old is None:
            return                                 # erster Stand nach Start: nichts melden
        for c in sorted(codes - old):
            txt = aw_bambu.err_text(c)
            self.note(f"⚠️ {self.name_of(key)}: {txt or 'Meldung ' + c}" + (f" ({c})" if txt else ""), "warn")
            self.push(f"⚠️ {self.name_of(key)}: {txt or 'Meldung ' + c}", "fail")

    def _check_rfid(self, key, v, live=True):
        st = self.store(key)
        seen_now = set()
        for t in [x for u in (v.get("ams") or []) for x in u.get("trays") or []]:
            uid = t.get("uuid")
            if not uid:
                continue
            seen_now.add(uid)
            hold = self.rfid_hold.get(uid.upper())
            if hold:
                if hold == (key, t["gid"]):     # Drucker meldet die herausgenommene Spule noch im alten Slot
                    continue
                self.rfid_hold.pop(uid.upper(), None)   # anderswo eingelegt → normal erkennen
            known = next((x for x in st.spools if str(x.get("rfid") or "").upper() == uid.upper() and not x.get("archived")), None)
            if known:
                if not (known.get("slot") == t["gid"] and (known.get("printer") or "") == key):
                    st.assign(known["id"], t["gid"])
                    self.note(f"🔁 {self.name_of(key)} {t['label']}: {self._sp_label(known)} wiedererkannt und zugeordnet")
                self.rfid_pending.pop(uid, None)
                continue
            if uid in self.rfid_dismissed:
                continue
            cur = st.by_slot(t["gid"])
            prev = None
            if cur and not cur.get("rfid"):        # dort steckt laut Spoolmanager schon eine Spule (von Hand zugeordnet)
                if "BAMBU" in str(cur.get("manufacturer") or "").upper():
                    with st._tx():                 # Bambu-Spule von Hand angelegt → ab jetzt am Chip erkennen
                        x = st._get(cur["id"])
                        if x is not None and not x.get("rfid"):
                            x["rfid"] = uid
                            st._save()
                    continue
                # 3.4.3: Fremdspule eingetragen, jetzt meldet der Slot einen Chip → Spule wurde getauscht (oder Klon-Chip)
                prev = {"id": cur["id"], "label": self._sp_label(cur)}
            elif cur and cur.get("rfid"):
                prev = {"id": cur["id"], "label": self._sp_label(cur)}   # andere Chip-Spule war eingetragen
            if uid not in self.rfid_pending:
                sub = (t.get("brand") or "").strip()
                mat = (t.get("type") or "").strip()
                subtype = sub[len(mat):].strip() if sub.upper().startswith(mat.upper()) else sub
                net = float(t.get("weight") or 1000) or 1000
                rem = t.get("remain")
                self.rfid_pending[uid] = {
                    "uuid": uid, "printer": key, "pname": self.name_of(key), "slot": t["gid"], "label": t["label"],
                    "material": mat, "subtype": subtype, "color": t.get("color") or "#cccccc",
                    "color_name": bambu_color_name(sub, t.get("color")) or aw_tags.bambu_name(self.cfg, mat, subtype, t.get("color")),
                    "net": net, "matches": self._stock_matches(st, mat, subtype, t.get("color"), rem),
                    "remaining": round(net * rem / 100) if isinstance(rem, int) and 0 <= rem <= 100 else net,
                    "t": time.time(), "prev": prev,
                    "archived": next((self._sp_label(x) for x in st.spools if x.get("archived")
                                      and str(x.get("rfid") or "").upper() == uid.upper()), None)}
                self.note(f"🆕 {self.name_of(key)} {t['label']}: neue Bambu-Spule erkannt ({sub or mat}) – unter Spulen bestätigen")
            else:
                self.rfid_pending[uid].update(printer=key, slot=t["gid"], label=t["label"], pname=self.name_of(key), prev=prev)
        up_now = {u.upper() for u in seen_now}
        for uid, h in list(self.rfid_hold.items()):          # Slot meldet den Chip nicht mehr → Sperre aufheben
            if h[0] == key and uid not in up_now:
                self.rfid_hold.pop(uid, None)
        for uid, pe in list(self.rfid_pending.items()):   # wieder herausgenommen
            if pe["printer"] == key and uid not in seen_now:
                self.rfid_pending.pop(uid, None)
        # 3.6.1: Chip-Spule herausgenommen (Slot leer oder andere Spule drin) → nach 90 s automatisch zurück ins Lager
        # 3.6.2: nur bei bestehender Verbindung; leerer Slot / andere Chip-Spule → 90 s,
        # Spule drin, aber (noch) kein Chip gelesen (AMS liest nach Aufwachen/Neustart neu ein, oder Spule ohne Chip) → 10 min
        trays = {x["gid"]: x for u in (v.get("ams") or []) for x in u.get("trays") or []}
        if not live:
            for sp in st.spools:
                if (sp.get("printer") or "") == key:
                    self.rfid_gone.pop(sp.get("id"), None)
            trays = {}
        if trays:
            now = time.time()
            for sp in list(st.spools):
                if not sp.get("rfid") or sp.get("archived") or (sp.get("printer") or "") != key or sp.get("slot") not in trays:
                    self.rfid_gone.pop(sp.get("id"), None)
                    continue
                if str(trays[sp["slot"]].get("uuid") or "").upper() == str(sp["rfid"]).upper():
                    self.rfid_gone.pop(sp["id"], None)
                    continue
                tr = trays[sp["slot"]]
                wait = 90 if (tr.get("uuid") or not tr.get("loaded")) else 600
                t0 = self.rfid_gone.setdefault(sp["id"], now)
                if now - t0 >= wait:
                    self.rfid_gone.pop(sp["id"], None)
                    lbl = trays[sp["slot"]].get("label") or ""
                    st.assign(sp["id"], None)
                    self.note(f"📦 {self.name_of(key)} {lbl}: {self._sp_label(sp)} herausgenommen – zurück im Lager")

    @staticmethod
    def _stock_matches(st, mat, subtype, color, rem):
        """3.5: unerfasste Bambu-Lagerspulen ohne Chip, gleiche Sorte und (fast) gleiche Farbe – beste zuerst."""
        def rgb(h):
            h = str(h or "").lstrip("#")
            try:
                return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
            except (ValueError, IndexError):
                return None
        c0 = rgb(color)
        base = lambda m: str(m or "").upper().replace("+", "").split()[0] if str(m or "").strip() else ""   # noqa: E731
        sub0 = str(subtype or "").upper()
        out = []
        for x in st.spools:
            if x.get("archived") or x.get("rfid") or x.get("slot") is not None or "BAMBU" not in str(x.get("manufacturer") or "").upper():
                continue
            if base(x.get("material")) != base(mat):
                continue
            c1 = rgb(x.get("color"))
            if not (c0 and c1) or sum((a - b) ** 2 for a, b in zip(c0, c1)) ** .5 > 40:
                continue
            xs = f"{x.get('material') or ''} {x.get('subtype') or ''}".upper()
            sub_ok = not sub0 or any(w in xs for w in sub0.split()) or ("BASIC" in sub0 and not any(w in xs for w in ("MATT", "SILK", "GALAXY", "MARBLE")))
            if not sub_ok:
                continue
            out.append(x)
        if not out:
            return []
        net_rem = None
        try:
            net_rem = float(rem) if rem is not None else None
        except (TypeError, ValueError):
            pass
        full = lambda x: float(x.get("remaining") or 0) / max(1.0, float(x.get("net") or 1000)) * 100   # noqa: E731
        out.sort(key=lambda x: (abs(full(x) - net_rem) if net_rem is not None and 0 <= net_rem <= 100 else 0, x.get("created") or 0))
        b = out[0]
        return [{"id": b["id"], "label": Hub._sp_label(b), "remaining": b.get("remaining"), "count": len(out)}]

    @staticmethod
    def _sp_label(sp):
        return " ".join(x for x in (sp.get("manufacturer"), sp.get("material"), sp.get("subtype"), sp.get("color_name")) if x)

    def rfid_confirm(self, uid, price=None, color_name=None):
        pe = self.rfid_pending.get(uid)
        if not pe:
            raise ValueError("Spule nicht mehr im AMS – bitte neu einlegen")
        st = self.store(pe["printer"])
        sp = st.add({"manufacturer": "Bambu Lab", "material": pe["material"], "subtype": pe["subtype"],
                     "color": pe["color"], "color_name": (color_name or pe["color_name"] or "").strip(),
                     "net": pe["net"], "remaining": pe["remaining"], "price": price, "spool_type": "Bambu Lab"})
        with st._tx():
            x = st._get(sp["id"])
            for o in st.spools:                    # 3.5.6: Chip einer archivierten (leeren) Spule wiederverwendet
                if o is not x and str(o.get("rfid") or "").upper() == uid.upper():
                    o.pop("rfid", None)
            x["rfid"] = uid
            st._assign_locked(x, pe["slot"])
            st._save()
        self.rfid_pending.pop(uid, None)
        self.note(f"🧵 {pe['pname']} {pe['label']}: {self._sp_label(sp)} angelegt und zugeordnet")
        return sp

    def rfid_to_stock(self, uid, sid):
        """3.2: Chip im AMS gehört zu einer vorhandenen Spule (z. B. Klon auf Jayo) → Spule bekommt die Chip-ID und den Slot."""
        pe = self.rfid_pending.get(uid)
        if not pe:
            raise ValueError("Spule nicht mehr im AMS – bitte neu einlegen")
        st = self.store(pe["printer"])
        with st._tx():
            x = st._get(sid)
            if x is None:
                raise ValueError("Spule nicht gefunden")
            for o in st.spools:                    # 3.4.3: dieselbe Chip-ID nur an einer Spule
                if o is not x and str(o.get("rfid") or "").upper() == uid.upper():
                    o.pop("rfid", None)
            x["rfid"] = uid.upper()
            if "BAMBU" not in str(x.get("manufacturer") or "").upper():
                x.setdefault("tag", {"type": " ".join(v for v in (pe.get("material"), pe.get("subtype")) if v),
                                 "color_name": pe.get("color_name") or "", "color": pe.get("color") or "", "t": int(time.time())})
            st._assign_locked(x, pe["slot"])
            st._save()
        self.rfid_pending.pop(uid, None)
        self.note(f"🏷 {pe['pname']} {pe['label']}: Chip mit {self._sp_label(x)} verknüpft")
        return x

    def tag_bind(self, sid, pk: dict, clip=None):
        """3.2: Spule bekommt die Spulen-ID einer Originalspule aus der Bibliothek (Chip geschrieben oder wird geschrieben)."""
        st = self.lager
        u = str(pk.get("tray_uuid") or "").upper()
        if len(u) != 32:
            raise ValueError("Spulen-ID fehlt")
        with st._tx():
            x = st._get(sid)
            if x is None:
                raise ValueError("Spule nicht gefunden")
            for o in st.spools:                       # dieselbe ID darf nur an einer Spule hängen
                if o is not x and str(o.get("rfid") or "").upper() == u:
                    o.pop("rfid", None)
                    o.pop("tag", None)
            x["rfid"] = u
            x["tag"] = {"type": pk.get("type") or "", "color_name": pk.get("color_name") or "", "color": pk.get("color") or "",
                        "uids": [c.get("uid") for c in pk.get("chips") or []], "t": int(time.time())}
            self._set_clip(st, x, clip)
            st._save()
        aw_tags.add_log({"action": "bind", "spool": sid, "label": self._sp_label(x), "tray_uuid": u,
                         "type": pk.get("type"), "color_name": pk.get("color_name"), "uids": x["tag"]["uids"]})
        self.note(f"🏷 {self._sp_label(x)} trägt jetzt den Chip „Bambu {pk.get('type')} {pk.get('color_name')}“")
        return x

    @staticmethod
    def _clip_val(clip):
        if clip is None or str(clip).strip() == "":
            return None
        n = int(str(clip).strip())
        if not 0 <= n <= 999:
            raise ValueError("Clip-Nummer 0–999")
        return n

    def _set_clip(self, st, x, clip):
        """3.7: Clip-Nummer (eingeprägt auf dem Halter) – jede Nummer nur an einer Spule."""
        n = self._clip_val(clip)
        if n is None:
            return
        for o in st.spools:
            if o is not x and (o.get("tag") or {}).get("clip") == n:
                o["tag"].pop("clip", None)
        x.setdefault("tag", {})["clip"] = n

    def tag_clip(self, sid, clip):
        st = self.lager
        with st._tx():
            x = st._get(sid)
            if x is None or not x.get("rfid"):
                raise ValueError("Spule hat keinen Chip")
            if self._clip_val(clip) is None:
                (x.get("tag") or {}).pop("clip", None)
            else:
                self._set_clip(st, x, clip)
            st._save()
        return x

    def tag_move(self, src, dst, drop_src=False):
        """3.2: Rolle leer → Chip(halter) auf die nächste Rolle umziehen."""
        st = self.lager
        with st._tx():
            a, b = st._get(src), st._get(dst)
            if a is None or b is None:
                raise ValueError("Spule nicht gefunden")
            if not a.get("rfid"):
                raise ValueError("Die alte Spule hat keinen Chip")
            b["rfid"], b["tag"] = a["rfid"], dict(a.get("tag") or {}, t=int(time.time()))
            a.pop("rfid", None)
            a.pop("tag", None)
            if a.get("slot") is not None and b.get("slot") is None:
                slot, prn = a["slot"], a.get("printer")
                a["slot"] = None
                a.pop("printer", None)
                b["slot"] = slot
                if prn is not None:
                    b["printer"] = prn
            if drop_src:
                st.spools = [s for s in st.spools if s is not a]
            st._save()
        aw_tags.add_log({"action": "move", "from": src, "spool": dst, "label": self._sp_label(b), "tray_uuid": b["rfid"]})
        self.note(f"🔁 Chip umgezogen auf {self._sp_label(b)}" + (" – leere Spule entfernt" if drop_src else ""))
        return b

    def tag_unbind(self, sid):
        st = self.lager
        with st._tx():
            x = st._get(sid)
            if x is None:
                raise ValueError("Spule nicht gefunden")
            u = x.pop("rfid", None)
            x.pop("tag", None)
            st._save()
        aw_tags.add_log({"action": "unbind", "spool": sid, "tray_uuid_old": u})

    def rfid_dismiss(self, uid):
        self.rfid_pending.pop(uid, None)
        self.rfid_dismissed.add(uid)
        try:
            with open(RFID_PATH, "w", encoding="utf-8") as f:
                json.dump({"dismissed": sorted(self.rfid_dismissed)[-500:]}, f)
        except OSError:
            pass

    def snapshot(self) -> dict:
        with self.lock:
            events = list(self.events)
        sp = self.lager.snapshot()["spools"]
        return {"version": VERSION, "now": time.time(), "events": events, "printers": self.printer_list(),
                "cloud": aw_bambu.cloud_status(), "push": self.pusher.settings(),
                "updatable": bool(awu.service_label()), "restore_version": awu.backup_version(HERE),
                "os": "windows" if sys.platform == "win32" else ("mac" if sys.platform == "darwin" else "linux"),
                "spool_low": sum(1 for x in sp if x["low"] and not x["low_ack"]),
                "spool_weigh": sum(1 for x in sp if x.get("weigh_due")),
                "rfid_pending": sorted(self.rfid_pending.values(), key=lambda x: x["t"])}


# --------------------------------------------------------------------------- Netz
def tailscale_ip() -> str | None:
    try:
        sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sk.connect(("100.100.100.100", 53))
        ip = sk.getsockname()[0]
        sk.close()
        a, b = (int(x) for x in ip.split(".")[:2])
        return ip if a == 100 and 64 <= b <= 127 else None
    except (OSError, ValueError):
        return None


def lan_ip() -> str:
    try:
        sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sk.connect(("192.0.2.1", 9))
        ip = sk.getsockname()[0]
        sk.close()
        return ip
    except OSError:
        return "localhost"


_SECRET_KEYS = re.compile(r"pass|token|secret|key|cred|sign|nonce|serial|code|deviceid|device_id|^sn$|mac|topic|"
                          r"host|^ip$|url|ssid|user|email|mail|uuid|account", re.I)


def _mask(o):
    if isinstance(o, dict):
        return {k: ("***" if _SECRET_KEYS.search(str(k)) and o[k] not in (None, "", [], {}) else _mask(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [_mask(v) for v in o]
    if isinstance(o, str):
        t = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "‹IP›", o)
        t = re.sub(r"\b[0-9A-Z]{12,20}\b", "‹SN›", t)
        t = re.sub(r"\b[0-9a-fA-F]{12,}\b", "‹ID›", t)
        t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "‹Mail›", t)
        t = re.sub(r"/Users/[^/\"'\n]+", "/Users/‹Name›", t)
        return t
    return o


def build_diagnose(hub: Hub) -> bytes:
    import platform as _pf
    buf = io.BytesIO()
    with hub.lock:
        events = list(hub.events)
    info = [f"{APP} {VERSION}", f"Python {sys.version.split()[0]} · {_pf.platform()}",
            f"Drucker: {', '.join(p['name'] + ' (' + p['status'] + ')' for p in hub.printer_list()) or 'keine'}",
            f"Bambu-Konto: {'angemeldet' if aw_bambu.cloud_status()['logged_in'] else 'nicht angemeldet'}",
            f"Erstellt: {time.strftime('%d.%m.%Y %H:%M:%S')}"]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("info.txt", "\n".join(info) + "\n")
        for k, pr in hub.probes.items():
            try:
                z.writestr(f"drucker-{re.sub(r'[^A-Za-z0-9]+', '_', k)}.json",
                           json.dumps(_mask(pr.snapshot(full=True)), indent=1, ensure_ascii=False, default=str))
            except Exception:  # noqa: BLE001
                pass
        z.writestr("meldungen.txt", "\n".join(time.strftime("%d.%m. %H:%M:%S", time.localtime(e.get("t") or 0)) + "  "
                                               + _mask(str(e.get("text") or "")) for e in events))
        for lp in sorted(glob.glob(os.path.expanduser("~/Library/Logs/AnyWatch*.log")))[:4]:
            try:
                with open(lp, "rb") as f:
                    f.seek(max(0, os.path.getsize(lp) - 300_000))
                    tail = f.read().decode("utf-8", "replace").splitlines()[-1200:]
                z.writestr("protokoll/" + os.path.basename(lp), _mask("\n".join(tail)))
            except OSError:
                pass
    return buf.getvalue()


# --------------------------------------------------------------------------- HTTP
def make_handler(hub: Hub, html: bytes):
    html_gz = gzip.compress(html, 9)
    cfg = hub.cfg

    class H(BaseHTTPRequestHandler):
        server_version = f"{APP}/{VERSION}"

        def log_message(self, *a):
            pass

        def _send(self, code, body: bytes, ctype="application/json; charset=utf-8", extra=None):
            self.send_response(code)
            if len(body) > 1400 and ctype.split(";")[0] in GZIP_TYPES and "gzip" in (self.headers.get("Accept-Encoding") or ""):
                body = html_gz if body is html else gzip.compress(body, 4)
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200, **kw):
            self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode(), **kw)

        def do_GET(self):
            try:
                self._get()
            except (BrokenPipeError, ConnectionError):
                pass
            except Exception as e:  # noqa: BLE001
                try:
                    self._json({"ok": False, "error": str(e) or e.__class__.__name__}, 400)
                except OSError:
                    pass

        def _get(self):
            path, _, query = self.path.partition("?")
            qs = urllib.parse.parse_qs(query)
            q = lambda k, d="": (qs.get(k) or [d])[0]  # noqa: E731
            if path in STATIC:
                try:
                    with open(os.path.join(HERE, STATIC[path]), "rb") as f:
                        self._send(200, f.read(), "image/png")
                except OSError:
                    self._send(404, b"")
                return
            if path in ("/", "/index.html"):
                self._send(200, html, "text/html; charset=utf-8")
            elif path == "/api/state":
                self._json(hub.snapshot())
            elif path in ("/api/bambu", "/api/bambu/raw"):
                key = q("p") or (aw_bambu.printers() or [{}])[0].get("key") or ""
                pr = hub.probes.get(key)
                d = pr.snapshot(full=path.endswith("/raw")) if pr else {"status": "aus", "error": "", "cfg": {"key": key}}
                d["cloud"] = aw_bambu.cloud_status()
                d["spools"] = hub.slots_of(key) if key else {}
                d["key"] = key
                vv = d.get("view") or {}
                if vv:                                   # 3.7.2: nur Meldungen zum Spulensystem anzeigen
                    vv["hms"] = [c for c in vv.get("hms") or [] if aw_bambu.spool_related(c)]
                    if vv.get("error") and not aw_bambu.spool_related(vv["error"]):
                        vv["error"] = 0
                d["hms_text"] = {c: aw_bambu.err_text(c) for c in vv.get("hms") or []}
                if vv.get("error"):
                    d["error_text"] = aw_bambu.err_text(vv["error"])
                    d["error_label"] = aw_bambu.err_label(vv["error"])
                if path.endswith("/raw") and q("download") == "1":
                    self._send(200, json.dumps(d, indent=1, ensure_ascii=False, default=str).encode(),
                               extra={"Content-Disposition": f'attachment; filename="Spoolmanager-{key}-Rohdaten.json"'})
                else:
                    self._json(d)
            elif path == "/api/spools":
                out = hub.lager.snapshot()
                out["names"] = {p["key"]: p.get("name") or p["key"] for p in aw_bambu.printers()}
                self._json(out)
            elif path == "/api/tags/meta":
                self._json(aw_tags.meta(cfg))
            elif path == "/api/tags/colors":
                with hub.lager.lock:
                    sps = [dict(x) for x in hub.lager.spools]
                self._json(aw_tags.colors(cfg, q("cat"), q("type"), sps, q("q")))
            elif path == "/api/tags/check":
                self._json(aw_tags.check_chip(cfg))
            elif path == "/api/tags/bambuhex":
                hit = aw_tags.bambu_hex(cfg, q("mat"), q("sub"), q("name"))
                self._json({"color": hit[0], "name": hit[1]} if hit else {})
            elif path == "/api/tags/log":
                self._json(aw_tags.load_log()[-200:])
            elif path == "/api/spools/db":
                self._json(hub.lager.manufacturers())
            elif path == "/api/spools/empty":
                net = int(float(q("net") or 1000))
                w, src = hub.lager.empty_weight_for(q("m"), q("mat"), q("type"), net)
                self._json({"empty": w, "source": src, "alternatives": hub.lager.empty_alternatives(q("m"), q("mat"), q("type"), net)})
            elif path == "/api/history":
                summ = hub.prints.summary(cfg.get("price_per_kg") or DEFAULT_PRICE, limit=1500)
                names = {p["key"]: p.get("name") or p["key"] for p in aw_bambu.printers()}
                for r in summ["recent"]:
                    r["name"] = clean_name(r.get("filename") or "")
                    r["badge"] = names.get(r.get("printer"), r.get("badge") or r.get("printer") or "")
                self._json(summ)
            elif path.startswith("/api/cover/"):
                eid = re.sub(r"[^0-9a-f]", "", path.rsplit("/", 1)[-1])[:20]
                for ext, ct in (("png", "image/png"), ("jpg", "image/jpeg"), ("webp", "image/webp")):
                    fp = os.path.join(COVER_DIR, f"{eid}.{ext}")
                    if eid and os.path.exists(fp):
                        with open(fp, "rb") as f:
                            self._send(200, f.read(), ct, extra={"Cache-Control": "max-age=604800"})
                        return
                self._send(404, b"")
            elif path == "/api/diagnose.zip":
                self._send(200, build_diagnose(hub), "application/zip",
                           extra={"Content-Disposition": 'attachment; filename="Spoolmanager-Diagnose-%s.zip"' % time.strftime("%Y%m%d-%H%M")})
            elif path == "/manifest.json":
                self._send(200, json.dumps({"name": APP, "short_name": APP, "display": "standalone",
                                            "background_color": "#1a1c1e", "theme_color": "#1a1c1e", "start_url": "/",
                                            "icons": [{"src": "/icon-180.png", "sizes": "180x180", "type": "image/png"},
                                                      {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"}]}).encode(),
                           "application/manifest+json")
            else:
                self._send(404, b'{"error":"not found"}')

        def _foreign(self) -> str | None:
            """Schutz vor fremden Webseiten: schreibende Aufrufe nur vom eigenen Dashboard."""
            host = (self.headers.get("Host") or "").strip().lower()
            try:
                hn = urllib.parse.urlsplit("//" + host).hostname or ""
            except ValueError:
                hn = "?"
            okhost = (not hn or "." not in hn or re.fullmatch(r"[\d.]+", hn) or ":" in hn
                      or hn.endswith((".local", ".ts.net", ".fritz.box", ".lan", ".home", ".internal", ".localdomain")))
            if not okhost:
                return f"Unbekannte Adresse {hn}"
            origin = (self.headers.get("Origin") or "").strip().lower()
            if origin and urllib.parse.urlsplit(origin).netloc != host:
                return "Aufruf von fremder Seite abgelehnt"
            if self.headers.get("X-AnyWatch") != "1":
                return "Aufruf ohne Spoolmanager-Kennung abgelehnt"
            return None

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                path = self.path.partition("?")[0]
                bad = self._foreign()
                if bad:
                    if n > 0:
                        self.rfile.read(n)
                    self._json({"ok": False, "error": bad}, 403)
                    return
                if path == "/api/system/update":
                    if n <= 0 or n > awu.MAX_ZIP:
                        raise ValueError("Datei leer oder zu groß")
                    data_ = self.rfile.read(n)
                    allow_same = "same=1" in self.path
                    r_ = awu.install(data_, HERE, VERSION, hub.port, allow_same)
                    hub.note(f"Update auf {r_['to']} wird installiert – Spoolmanager startet neu …")
                    self._json({"ok": True, **r_})
                    threading.Timer(1.5, lambda: os._exit(0)).start()
                    return
                if path == "/api/system/restore":
                    if n > 0:
                        self.rfile.read(n)
                    if not awu.service_label():
                        raise ValueError("Geht nur, wenn Spoolmanager per Autostart läuft")
                    r_ = awu.restore(HERE, VERSION, hub.port)
                    hub.note(f"Vorherige Version {r_['to']} wird wiederhergestellt – Spoolmanager startet neu …")
                    self._json({"ok": True, **r_})
                    threading.Timer(1.5, lambda: os._exit(0)).start()
                    return
                if path == "/api/spools/scan":
                    import aw_scan
                    if n <= 0 or n > 25 * 1024 * 1024:
                        raise ValueError("Foto leer oder zu groß")
                    img = self.rfile.read(n)
                    lines, eng, hint = aw_scan.recognize(img)
                    with hub.lager.lock:
                        sps = [dict(x) for x in hub.lager.spools]
                    makers = list(dict.fromkeys(list(hub.lager.manufacturers()) + [x.get("manufacturer") for x in sps if x.get("manufacturer")]))
                    guess = aw_scan.parse(lines, makers, sps) if lines else {}
                    hit = None
                    if guess and guess.get("bambu_type") and guess.get("color_src") != "Filament-Code":
                        hit = aw_tags.bambu_color_in_text(cfg, guess["bambu_type"], " ".join(lines))   # 3.5.1
                    if guess and not hit and guess.get("color_src") != "Filament-Code" and \
                            "BAMBU" in str(guess.get("manufacturer") or "").upper() and guess.get("color_name"):
                        hit = aw_tags.bambu_hex(cfg, guess.get("material"), guess.get("subtype"), guess.get("color_name"),
                                                guess.get("bambu_type") or "")
                    if hit:                             # 3.5: exakter Bambu-Farbcode aus der Chip-Bibliothek
                        guess["color"], guess["color_name"] = hit[0], hit[1]
                        guess["color_src"] = "Chip-Bibliothek"
                    elif guess and guess.get("bambu_code") and guess.get("color_src") != "Filament-Code":
                        sc = aw_tags.studio_code(guess["bambu_code"])      # 3.5.3: Farbtabelle von Bambu Studio
                        if sc:
                            guess["color"], guess["color_name"], guess["color_src"] = sc[0], sc[1], "Bambu Studio"
                    if guess and guess.get("how") == "Bambu-Etikett":   # 3.5.3: Farben der Sorte zum Antippen
                        guess["bambu_names"] = aw_tags.bambu_names(cfg, guess.get("bambu_type") or "",
                                                                   guess.get("material") or "", guess.get("subtype") or "")
                    self._json({"ok": True, "lines": lines, "engine": eng, "hint": hint, "guess": guess})
                    return
                body = json.loads(self.rfile.read(n) or b"{}") if n > 0 else {}
                if path == "/api/bambu/cloud":
                    self._json(self._cloud(body))
                    return
                if path == "/api/bambu/config":
                    self._json(self._printer_cfg(body))
                    return
                if path != "/api/cmd":
                    self._json({"ok": False, "error": "unbekannte Adresse"}, 404)
                    return
                extra = self._cmd(body.get("cmd"), body.get("arg"))
                self._json({"ok": True, **(extra or {})})
            except Exception as e:  # noqa: BLE001
                try:
                    self._json({"ok": False, "error": str(e)}, 400)
                except OSError:
                    pass

        def _cloud(self, a):
            act = a.get("action")
            try:
                if act == "logout":
                    aw_bambu.cloud_logout()
                    r = {"ok": True}
                elif act == "token":
                    r = aw_bambu.set_token(a.get("token"), a.get("account") or "")
                    hub.note("🔑 Bambu-Anmeldeschlüssel übernommen – Verbrauch wird ab jetzt automatisch gebucht")
                elif act == "send_code":
                    r = aw_bambu.send_code(a.get("account"))
                else:
                    r = aw_bambu.cloud_login(a.get("account"), a.get("password") or "", a.get("code") or "")
                    if r.get("ok"):
                        hub.note("🔑 Beim Bambu-Konto angemeldet – Verbrauch wird ab jetzt automatisch gebucht")
            except aw_bambu.CloudError as e:
                r = {"ok": False, "error": str(e)}
                log("Bambu-Anmeldung:", e, "·", aw_bambu.LAST_ERR.get("body", ""))
            r["cloud"] = aw_bambu.cloud_status()
            return r

        def _printer_cfg(self, a):
            key = a.get("key") or None
            if a.get("remove"):
                if not key:
                    raise ValueError("Welcher Drucker?")
                n_ = hub.lager.release_printer(key)
                aw_bambu.remove_printer(key)
                hub.sync_printers()
                hub.note(f"🗑 Drucker {key} entfernt" + (f" – {n_} Spule{'n' if n_ != 1 else ''} zurück ins Lager" if n_ else ""))
                return {"ok": True}
            ip = str(a.get("ip") or "").strip().replace(",", ".").replace(" ", "")
            sn = str(a.get("sn") or "").strip().upper()
            code = str(a.get("code") or "").strip()
            if ip and not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
                raise ValueError("IP-Adresse im Format 192.168.x.y eingeben")
            if sn and not re.fullmatch(r"[0-9A-Z]{8,20}", sn):
                raise ValueError("Seriennummer prüfen (nur Buchstaben und Ziffern)")
            p = aw_bambu.save_printer(key, a.get("name") or "", ip, sn, code, a.get("enabled", True),
                                      a.get("show_ext") if "show_ext" in a else None)
            hub.sync_printers()
            if not key:
                hub.note(f"🖨 Drucker {p['name']} angelegt – verbinde …")
            return {"ok": True, "key": p["key"]}

        def _cmd(self, c, arg):
            a = arg if isinstance(arg, dict) else {}
            st = hub.lager
            if c == "spool_add":
                a = dict(a)
                a.pop("slot", None)
                n_ = max(1, min(20, int(a.pop("count", 1) or 1)))
                for _ in range(n_):
                    st.add(a)
                for t_ in st.last_group_change:
                    hub.note("🎨 " + t_)
            elif c == "spool_update":
                a = dict(a)
                a.pop("slot", None)                       # Zuordnung nur über die Drucker-Ansicht
                st.update(a.get("id"), a)
                for t_ in st.last_group_change:
                    hub.note("🎨 " + t_)
            elif c == "spool_weigh":
                st.weigh(a.get("id"), a.get("gross"), a.get("empty_weight"))
            elif c == "spool_to_stock":
                sp = st._get(a.get("id"))
                if sp:
                    if sp.get("rfid") and sp.get("slot") is not None:
                        hub.rfid_hold[str(sp["rfid"]).upper()] = (sp.get("printer") or "", sp["slot"])
                    hub.store(sp.get("printer") or "").assign(sp["id"], None)
            elif c == "spool_archive":                  # 3.5.6
                sp = st._get(a.get("id"))
                if sp and sp.get("rfid") and sp.get("slot") is not None:
                    hub.rfid_hold[str(sp["rfid"]).upper()] = (sp.get("printer") or "", sp["slot"])
                st.archive(a.get("id"), a.get("on", True) is not False)
            elif c == "spool_delete":
                sp = st._get(a.get("id"))
                if sp and sp.get("rfid") and sp.get("slot") is not None:
                    hub.rfid_hold[str(sp["rfid"]).upper()] = (sp.get("printer") or "", sp["slot"])
                st.delete(a.get("id"))
            elif c == "spool_undo":
                g_ = st.undo_booking(str(a.get("id")), str(a.get("booking")))
                hub.note(f"Buchung zurückgenommen: +{round(g_)} g")
            elif c == "spool_low_ack":
                st.ack_low(str(a.get("id")))
            elif c == "spool_own_empty":
                st.set_own_empty(a.get("manufacturer"), a.get("spool_type"), a.get("grams"))
            elif c == "rfid_confirm":
                price = a.get("price")
                price = float(str(price).replace(",", ".")) if price not in (None, "") else None
                hub.rfid_confirm(str(a.get("uuid")), price, a.get("color_name"))
            elif c == "rfid_to_stock":
                hub.rfid_to_stock(str(a.get("uuid")), str(a.get("id")))
            elif c == "tag_pick":
                with st.lock:
                    sps = [dict(x) for x in st.spools]
                return {"pick": aw_tags.pick(cfg, str(a.get("key")), sps, bool(a.get("pair", True)))}
            elif c == "tag_bind":
                hub.tag_bind(str(a.get("id")), a.get("pick") or {}, a.get("clip"))
            elif c == "tag_write":
                pk = a.get("pick") or {}
                chips = pk.get("chips") or []
                i = int(a.get("chip") or 0)
                if i >= len(chips):
                    raise ValueError("Chip-Daten fehlen")
                r_ = aw_tags.write_chip(cfg, chips[i], f"Bambu {pk.get('type', '')} {pk.get('color_name', '')} – Chip {i + 1}")
                if r_.get("ok") and a.get("id"):
                    hub.tag_bind(str(a.get("id")), pk, a.get("clip"))
                return {"write": r_}
            elif c == "tag_clip":
                hub.tag_clip(str(a.get("id")), a.get("clip"))
            elif c == "tag_move":
                hub.tag_move(str(a.get("from")), str(a.get("to")), bool(a.get("drop")))
            elif c == "tag_unbind":
                hub.tag_unbind(str(a.get("id")))
            elif c == "tag_settings":
                if "lib" in a:
                    p_ = str(a.get("lib") or "").strip()
                    if p_ and not aw_tags.find_library(p_):
                        raise ValueError("Ordner nicht gefunden (er muss den Unterordner PLA enthalten)")
                    cfg["tag_lib"] = p_ or None
                if "bridge" in a:
                    b_ = str(a.get("bridge") or "").strip().replace("http://", "").rstrip("/")
                    if b_ and not re.fullmatch(r"[A-Za-z0-9.\-]+(:\d{2,5})?", b_):
                        raise ValueError("Adresse im Format 192.168.178.23:8766 eintragen")
                    cfg["tag_bridge"] = b_ or None
                if "write" in a:
                    cfg["tag_write"] = bool(a.get("write"))
                save_config(cfg)
                aw_tags.index(cfg, force="lib" in a)
            elif c == "rfid_dismiss":
                hub.rfid_dismiss(str(a.get("uuid")))
            elif c == "spool_weigh_due":
                st.mark_weigh(a.get("id"), opened_only=False)
            elif c in ("bb_assign", "bb_release"):
                key = a.get("p") or ""
                if not aw_bambu.printer_cfg(key):
                    raise ValueError("Drucker unbekannt")
                bs = hub.store(key)
                slot = int(a.get("slot"))
                if c == "bb_assign":
                    bs.assign(a.get("id"), slot)
                    sp = bs._get(a.get("id")) or {}
                    net = float(sp.get("net") or 1000)
                    opened = float(sp.get("remaining") if sp.get("remaining") is not None else net) < net - 5
                    # 3.4.1: nur fragen, wenn die Spule noch nie oder vor über 60 Tagen gewogen wurde
                    recent = sp.get("weighed") and time.time() - sp["weighed"] < 60 * 86400
                    if opened and not recent:
                        bs.mark_weigh(sp.get("id"), opened_only=False)
                        return {"weigh": True}
                else:
                    cur = bs.by_slot(slot)
                    if cur:
                        bs.assign(cur["id"], None)
            elif c == "hist_edit":
                if a.get("delete") and a.get("refund"):
                    back = st.undo_entry(str(a.get("id")))
                    if back:
                        hub.note("Verbrauch zurückgebucht: " + ", ".join(back))
                hub.prints.edit(str(a.get("id")), result=a.get("result"), delete=bool(a.get("delete")))
            elif c == "hist_values":
                e_ = hub.prints.get(str(a.get("id")))
                if not e_:
                    raise ValueError("Eintrag nicht gefunden")
                f_ = {}
                for k_, key_, hi_ in (("grams", "grams", 5000), ("minutes", "duration_min", 100000)):
                    v_ = a.get(k_)
                    if v_ not in (None, ""):
                        v_ = float(str(v_).replace(",", "."))
                        if not 0 <= v_ < hi_:
                            raise ValueError("Wert unplausibel")
                        f_[key_] = round(v_, 1)
                if f_:
                    f_["manual_values"] = True
                    hub.prints.update_entry(e_, **f_)
            elif c == "hist_filebook":
                e_ = hub.prints.get(str(a.get("id")))
                if not e_:
                    raise ValueError("Eintrag nicht gefunden")
                if e_.get("spools"):
                    raise ValueError("Für diesen Druck wurde schon abgezogen")
                pk_ = e_.get("printer") or ""
                if pk_ not in hub.probes:
                    raise ValueError("Drucker dieses Eintrags nicht verbunden")
                fac_ = 1.0 if e_.get("result") == "fertig" else max(0.0, min(1.0, (e_.get("progress") or 0) / 100))
                hub.local_book(pk_, e_, e_.get("filename") or "", fac_, raise_err=True)
            elif c == "hist_book":
                e_ = hub.prints.get(str(a.get("id")))
                if not e_:
                    raise ValueError("Eintrag nicht gefunden")
                if e_.get("spools"):
                    raise ValueError("Für diesen Druck wurde schon abgezogen")
                g = e_.get("grams") or 0
                if g <= 0:
                    raise ValueError("Keine Grammzahl bekannt")
                r_ = st.consume({str(a.get("spool")): g}, by_id=True, label=clean_name(e_.get("filename")) + " (nachgetragen)",
                                entry_id=e_.get("id") or "")
                if not r_["spools"]:
                    raise ValueError("Spule nicht gefunden")
                f_ = {"spools": r_["spools"], "booked_manual": int(time.time())}
                if r_["known"]:
                    f_["spool_cost"] = r_["cost"]
                hub.prints.update_entry(e_, **f_)
            elif c == "set_price":
                price = round(float(arg), 2) if arg not in (None, "", 0) else None
                if price is not None and not 0 < price < 1000:
                    raise ValueError("Preis unplausibel")
                cfg["price_per_kg"] = price
                save_config(cfg)
            elif c == "scan_learn":
                import aw_scan
                aw_scan.learn(list(a.get("lines") or [])[:80], str(a.get("manufacturer") or ""), str(a.get("color_name") or ""),
                              str(a.get("color") or ""), str(a.get("detected") or ""))
            elif c == "push_set":
                hub.pusher.configure(a.get("topic"), a.get("server"), a.get("events"), a.get("click"))
            elif c == "push_test":
                if not hub.pusher.settings()["topic"]:
                    raise ValueError("Bitte zuerst ein Thema eintragen und speichern")
                hub.pusher.notify("🔔 Test von Spoolmanager – Push funktioniert", "done", force=True)
            else:
                raise ValueError(f"Unbekannter Befehl {c}")
            return None

    return H


LOCK_PATH = os.path.expanduser("~/.filahub.lock")
PORT_PATH = os.path.expanduser("~/.filahub_port")
_LOCK_FH = None


def take_lock() -> bool:
    """3.0: genau EIN Dienst ist Spoolmanager (Drucker-Verbindungen, Buchungen). Früher liefen je Drucker eigene
    AnyWatch-Dienste – wer die Sperre bekommt, arbeitet; die anderen leiten nur auf dessen Adresse um."""
    global _LOCK_FH
    try:
        import fcntl
    except ImportError:
        return True
    try:
        fh = open(LOCK_PATH, "w")
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _LOCK_FH = fh
        return True
    except OSError:
        return False


def redirect_mode(port: int):
    """Weiterleitung auf den Port des arbeitenden Spoolmanager. Wird die Sperre frei (Dienst beendet), selbst übernehmen."""
    def target():
        try:
            with open(PORT_PATH, encoding="utf-8") as f:
                return int(f.read().strip())
        except (OSError, ValueError):
            return None

    class R(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            t = target()
            if not t or t == port:
                self.send_response(503)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Retry-After", "5")
                self.end_headers()
                self.wfile.write("Spoolmanager startet gerade – gleich neu laden.".encode())
                return
            import http.client                   # durchreichen (gleiche Adresse bleibt – wichtig für die Home-Bildschirm-App)
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n > 0 else None
            hop = {"connection", "keep-alive", "proxy-connection", "transfer-encoding", "upgrade", "te", "trailer"}
            hdrs = {k: v for k, v in self.headers.items() if k.lower() not in hop}
            try:
                c = http.client.HTTPConnection("127.0.0.1", t, timeout=120)
                c.request(self.command, self.path, body=body, headers=hdrs)
                r = c.getresponse()
                data = r.read()
            except OSError:
                self.send_response(503)
                self.end_headers()
                return
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in hop and k.lower() != "content-length":
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)
            self.close_connection = True
        do_POST = do_HEAD = do_GET

    def watch():
        while True:
            time.sleep(20)
            if take_lock():                      # arbeitender Dienst ist weg → neu starten und übernehmen
                log(f"{APP}: übernehme (Port {port})")
                _LOCK_FH.close()
                os.execv(sys.executable, [sys.executable] + sys.argv)
    threading.Thread(target=watch, daemon=True).start()
    print(f"  {APP} läuft schon in einem anderen Dienst – Port {port} reicht dorthin durch (Port {target()}).", flush=True)
    while True:
        try:
            ThreadingHTTPServer(("0.0.0.0", port), R).serve_forever()
        except OSError:
            time.sleep(10)


def _setup_output(logfile: str | None):
    if logfile:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(logfile)), exist_ok=True)
            if os.path.exists(logfile) and os.path.getsize(logfile) > 5 * 1024 * 1024:
                os.replace(logfile, logfile + ".alt")
            fh = open(logfile, "a", encoding="utf-8", buffering=1)
            sys.stdout = sys.stderr = fh
        except OSError:
            pass
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main():
    ap = argparse.ArgumentParser(description="Spoolmanager – Spulen und Drucke für Bambu-Lab-Drucker")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--profile", default=os.environ.get("AW_PROFILE", ""), help=argparse.SUPPRESS)
    ap.add_argument("--demo", action="store_true", help="gespielte Drucker statt echter")
    ap.add_argument("--log", metavar="DATEI")
    ap.add_argument("--allow-sleep", action="store_true")
    ap.add_argument("--show-ip", action="store_true", help=argparse.SUPPRESS)
    a, _ = ap.parse_known_args()
    if a.show_ip:
        p0 = (aw_bambu.printers() or [{}])[0]
        print(p0.get("ip") or "")
        return
    _setup_output(a.log)
    global CONFIG_PATH
    main_port = load_config().get("port") or 8080
    if a.profile:                           # früherer Zusatz-Drucker-Dienst (AnyWatch-Profil): dessen Einstellungen (Port, Preis, Push)
        slug = re.sub(r"[^a-z0-9]+", "-", a.profile.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
                      .replace("ß", "ss")).strip("-")[:30]
        pp = os.path.expanduser(f"~/.kobra_dashboard-{slug}.json")
        if os.path.exists(pp):
            CONFIG_PATH = pp
    cfg = load_config()
    port = a.port or cfg.get("port") or 8080
    if not a.demo and not take_lock():
        redirect_mode(port)
        return
    hub = Hub(cfg, demo=a.demo)
    if not cfg.get("weigh_fix_341"):        # 3.4.1: „bitte wiegen“ von frisch gewogenen Spulen wieder entfernen (einmalig)
        try:
            with hub.lager._tx():
                n_ = 0
                for s_ in hub.lager.spools:
                    if s_.get("weigh_due") and s_.get("weighed") and time.time() - s_["weighed"] < 60 * 86400:
                        s_.pop("weigh_due", None)
                        n_ += 1
                hub.lager._save()
            cfg["weigh_fix_341"] = True
            save_config(cfg)
            if n_:
                log(f"3.4.1: Wiege-Hinweis bei {n_} frisch gewogenen Spulen entfernt")
        except Exception as e_:  # noqa: BLE001
            log("weigh_fix_341:", repr(e_))
    hub.port = port
    try:
        migrate(hub)
    except Exception as e:  # noqa: BLE001
        log("Umstieg:", repr(e))
        hub.note(f"Umstieg auf Spoolmanager teilweise fehlgeschlagen: {e}", "warn")
    try:
        hub.sync_printers()
    except Exception as e:  # noqa: BLE001
        log("Drucker:", repr(e))
        hub.note(f"Drucker-Verbindung: {e}", "warn")
    threading.Thread(target=hub.watch, daemon=True).start()
    if not a.demo:
        threading.Thread(target=hub.backfill_covers, daemon=True).start()
    if not aw_bambu.printers():
        hub.note("Noch kein Drucker eingetragen – ⚙️ → Drucker → ＋ Drucker hinzufügen")
    if not a.allow_sleep and sys.platform == "darwin" and not a.demo:
        try:
            subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
        except OSError:
            pass
    with open(os.path.join(HERE, "dashboard.html"), "rb") as f:
        html = f.read().replace(b"__AW_VERSION__", VERSION.encode())
    try:
        srv = ThreadingHTTPServer(("0.0.0.0", port), make_handler(hub, html))
    except OSError:
        raise SystemExit(f"Port {port} ist belegt – {APP} läuft vermutlich schon. Einfach http://localhost:{port} öffnen.")
    # 3.0.2: bisherige Adressen weiter bedienen (z. B. Port 8080, den der S1-Dienst nach dem Entfernen des Kobra X mit übernahm)
    extra = set()
    for ep in list(cfg.get("extra_ports") or []) + [main_port]:
        try:
            if int(ep) != port:
                extra.add(int(ep))
        except (TypeError, ValueError):
            pass

    def serve_extra(ep):
        while True:
            try:
                ThreadingHTTPServer(("0.0.0.0", ep), make_handler(hub, html)).serve_forever()
            except OSError:
                time.sleep(30)               # belegt (z. B. von einem durchreichenden Dienst) – später erneut
    if not a.demo:
        for ep in sorted(extra):
            threading.Thread(target=serve_extra, args=(ep,), daemon=True).start()
            print(f"  Auch erreichbar unter Port {ep}")
    if not a.demo:
        try:
            with open(PORT_PATH, "w", encoding="utf-8") as f:
                f.write(str(port))
        except OSError:
            pass
    un_ = awu.startup_note(VERSION) if not a.demo else None
    if un_:
        hub.note(*un_)
    print(f"\n  {APP} {VERSION} läuft\n  Mac:   http://localhost:{port}\n  Handy: http://{lan_ip()}:{port}")
    if tailscale_ip():
        print(f"  Unterwegs (Tailscale): http://{tailscale_ip()}:{port}")
    print("  Beenden mit Ctrl+C\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet.")


if __name__ == "__main__":
    main()
