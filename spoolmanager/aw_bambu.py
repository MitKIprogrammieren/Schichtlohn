"""Spoolmanager – Bambu-Lab-Drucker (ab 3.0: mehrere Drucker, z. B. X2D + P2S), nur lesen.

Verbindet sich lokal per MQTT (TLS, Port 8883, Benutzer „bblp“, Passwort = Zugangscode vom Druckerdisplay) mit einem
Bambu-Drucker, abonniert device/<SN>/report und hält die gemeldeten Daten fest. Es werden KEINE Steuerbefehle gesendet –
nur „pushall“ (Bitte um den vollständigen Stand) und „get_version“. Schritt 1: Rohdaten sammeln, damit die echte Anzeige
(Status, AMS, Verbrauch) darauf aufbauen kann.
"""
from __future__ import annotations

import copy
import json
import os
import urllib.error
import urllib.request
import secrets
import select
import socket
import ssl
import struct
import threading
import time

PRINTER = "X2D"                 # bis 2.12: einziger Drucker – Name im Spulenlager und Verlauf (Altbestand)
CFG_PATH = os.path.expanduser("~/.anywatch_bambu.json")
LOCK_PATH = os.path.expanduser("~/.anywatch_bambu.lock")
PORT = 8883
PUSHALL_EVERY = 300          # Bambu empfiehlt, pushall sparsam zu nutzen
KEEPALIVE = 60


# ------------------------------------------------------------------ Einstellungen
def load_cfg() -> dict:
    try:
        with open(CFG_PATH, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cfg(d: dict) -> None:
    tmp = CFG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    try:
        os.chmod(tmp, 0o600)              # enthält den Zugangscode
    except OSError:
        pass
    os.replace(tmp, CFG_PATH)


def import_seed(here: str):
    """2.10.14: Einmalige Vorbelegung aus dem Update-Ordner (aw_bambu_vorbelegung.json) übernehmen und die Datei löschen.
    → übernommene IP oder None"""
    p = os.path.join(here, "aw_bambu_vorbelegung.json")
    if not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            seed = json.load(f)
        c = load_cfg()
        for k in ("ip", "sn", "code"):
            if seed.get(k):
                c[k] = str(seed[k]).strip()
        c["enabled"] = True
        save_cfg(c)
        return c.get("ip")
    except (OSError, ValueError):
        return None
    finally:
        try:
            os.remove(p)             # Zugangscode nicht im Programmordner liegen lassen
        except OSError:
            pass


def public_cfg(d: dict) -> dict:
    """Ohne Zugangscode – für die Oberfläche."""
    return {"key": d.get("key") or "", "name": d.get("name") or d.get("key") or "", "ip": d.get("ip") or "",
            "sn": d.get("sn") or "", "has_code": bool(d.get("code")), "enabled": bool(d.get("enabled", True)),
            "show_ext": show_ext(d)}


def show_ext(d: dict) -> bool:
    """3.1: externe Spule anzeigen? Eigene Einstellung, sonst ja – außer beim P2S (dort nicht benutzt)."""
    if "show_ext" in d:
        return bool(d["show_ext"])
    return "P2S" not in f"{d.get('key') or ''} {d.get('name') or ''}".upper()


def printers(c: dict | None = None) -> list:
    """3.0: Liste der Drucker. Alte Einzel-Einstellung (bis 2.12: ip/sn/code oben) wird zu Drucker „X2D“."""
    c = load_cfg() if c is None else c
    lst = c.get("printers")
    if not isinstance(lst, list):
        lst = []
        if c.get("ip") or c.get("sn") or c.get("code"):
            lst = [{"key": PRINTER, "name": PRINTER, "ip": c.get("ip") or "", "sn": c.get("sn") or "",
                    "code": c.get("code") or "", "enabled": bool(c.get("enabled", True))}]
    return [p for p in lst if isinstance(p, dict) and p.get("key")]


def migrate_cfg():
    c = load_cfg()
    if isinstance(c.get("printers"), list):
        return
    c["printers"] = printers(c)
    for k in ("ip", "sn", "code", "enabled"):
        c.pop(k, None)
    save_cfg(c)


def printer_cfg(key: str):
    return next((p for p in printers() if p.get("key") == key), None)


def save_printer(key: str | None, name: str, ip: str, sn: str, code: str, enabled=True, ext=None) -> dict:
    """Drucker anlegen oder ändern. Der Schlüssel (= Name im Spulenlager) bleibt fest, auch wenn der Name sich ändert."""
    c = load_cfg()
    lst = printers(c)
    name = " ".join(str(name or "").split())[:24]
    p = next((x for x in lst if x["key"] == key), None) if key else None
    if p is None:
        if not name:
            raise ValueError("Bitte einen Namen eintragen, z. B. P2S")
        if any(x["key"].lower() == name.lower() or (x.get("name") or "").lower() == name.lower() for x in lst):
            raise ValueError(f"„{name}“ gibt es schon")
        p = {"key": name}
        lst.append(p)
    if sn and any(x is not p and (x.get("sn") or "") == sn for x in lst):
        raise ValueError("Diese Seriennummer ist schon bei einem anderen Drucker eingetragen")
    p.update(name=name or p.get("name") or p["key"], ip=ip, sn=sn, code=code or p.get("code") or "", enabled=bool(enabled))
    if ext is not None:
        p["show_ext"] = bool(ext)
    c["printers"] = lst
    for k in ("ip", "sn", "code", "enabled"):
        c.pop(k, None)
    save_cfg(c)
    return p


def remove_printer(key: str):
    c = load_cfg()
    c["printers"] = [x for x in printers(c) if x["key"] != key]
    save_cfg(c)


# ------------------------------------------------------------------ MQTT (minimal, wie beim Kobra)
def _enc_str(b: bytes) -> bytes:
    return struct.pack("!H", len(b)) + b


def _enc_len(n: int) -> bytes:
    out = bytearray()
    while True:
        d, n = n % 128, n // 128
        out.append(d | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _packet(ptype: int, body: bytes) -> bytes:
    return bytes([ptype]) + _enc_len(len(body)) + body


def _read_exact(sock, n: int) -> bytes:
    buf, tries = b"", 0
    while len(buf) < n:
        try:
            chunk = sock.recv(n - len(buf))
        except (BlockingIOError, ssl.SSLWantReadError):
            tries += 1
            if tries > 400:
                raise ConnectionError("Paket unvollständig")
            time.sleep(0.05)
            continue
        if not chunk:
            raise ConnectionError("Verbindung geschlossen")
        buf += chunk
    return buf


def _read_packet(sock):
    first = _read_exact(sock, 1)
    mult, length = 1, 0
    while True:
        b = _read_exact(sock, 1)[0]
        length += (b & 127) * mult
        if not b & 128:
            break
        mult *= 128
    return first[0], _read_exact(sock, length)


def _by_id(lst):
    return isinstance(lst, list) and lst and all(isinstance(x, dict) and "id" in x for x in lst)


def deep_merge(dst: dict, src: dict) -> dict:
    """Bambu schickt teils nur geänderte Felder – in den Gesamtstand einarbeiten. Listen von Objekten mit „id“
    (AMS, Slots, Düsen) werden je id zusammengeführt, sonst ersetzt."""
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            deep_merge(dst[k], v)
        elif _by_id(v) and _by_id(dst.get(k)):
            old = {str(x["id"]): x for x in dst[k]}
            out = []
            for x in v:
                o = old.get(str(x["id"]))
                # 3.5.5: Spule herausgenommen → Bambu schickt den Slot nur noch als {"id"} bzw. {"id", "state": 0}.
                # Nicht mit dem alten Stand mischen, sonst bleiben Chip-ID, Sorte und Farbe der leeren Spule hängen.
                empty = k == "tray" and set(x) <= {"id", "state"} and (_int(x.get("state"), 0) or 0) == 0
                out.append(copy.deepcopy(x) if empty or o is None else deep_merge(o, x))
            dst[k] = out
        else:
            dst[k] = copy.deepcopy(v)
    return dst


# ------------------------------------------------------------------ Aufbereitung für die Anzeige (2.10.15)
STATE_DE = {"IDLE": "bereit", "PREPARE": "bereitet vor", "RUNNING": "druckt", "PAUSE": "pausiert",
            "FINISH": "fertig", "FAILED": "fehlgeschlagen", "SLICING": "slict"}
NOZZLE_NAME = {0: "rechts", 1: "links"}           # X2D: links = AMS-Düse (Direktantrieb), rechts = externe Spule


def _int(v, d=None):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return d


def _temp_pair(v):
    """X2D packt Temperaturen als (Ziel << 16) | Ist – z. B. 13762770 = 210/210."""
    n = _int(v)
    if n is None:
        return None, None
    if n > 0xFFFF:
        return n & 0xFFFF, n >> 16
    return n, None


def _hex(c):
    c = str(c or "")
    if len(c) >= 6 and c[:6] != "000000" or (len(c) == 8 and c[6:8] != "00"):
        return "#" + c[:6].lower()
    return None


def _tray(t: dict, label: str, gid) -> dict:
    typ = (t.get("tray_type") or "").strip()
    return {"gid": gid, "label": label, "state": t.get("state"), "type": typ, "color": _hex(t.get("tray_color")),
            "brand": (t.get("tray_sub_brands") or "").strip(), "profile": t.get("tray_info_idx") or "",
            "remain": _int(t.get("remain")), "bbl": bool(t.get("tag_uid") and str(t.get("tag_uid")).strip("0")),
            # 3.1: Bambu-Spule mit Chip – eindeutige Spulen-ID (tray_uuid), Füllmenge
            "uuid": (str(t.get("tray_uuid") or "").strip() if str(t.get("tray_uuid") or "").strip("0 ") else ""),
            "weight": _int(t.get("tray_weight")),
            # AMS: state 0 = leer; externer Halter meldet keinen state → belegt nur, wenn eingetragen
            "loaded": bool(typ) or bool(_hex(t.get("tray_color"))) or ("state" in t and (_int(t.get("state"), 0) or 0) != 0)}


def view(merged: dict) -> dict:
    p = merged.get("print") if isinstance(merged.get("print"), dict) else {}
    dev = p.get("device") if isinstance(p.get("device"), dict) else {}
    gs = str(p.get("gcode_state") or "").upper()
    nozzles = []
    for x in ((dev.get("extruder") or {}).get("info") or []):
        cur, tar = _temp_pair(x.get("temp"))
        nid = _int(x.get("id"), 0)
        nozzles.append({"id": nid, "name": NOZZLE_NAME.get(nid, f"Düse {nid + 1}"), "temp": cur, "target": tar})
    nozzles.sort(key=lambda n: -n["id"])                 # links zuerst
    if not nozzles and p.get("nozzle_temper") is not None:   # 3.0: Ein-Düsen-Drucker (P2S, P1, X1)
        nozzles = [{"id": 0, "name": "", "temp": _int(p.get("nozzle_temper")), "target": _int(p.get("nozzle_target_temper"))}]
    elif len(nozzles) == 1:
        nozzles[0]["name"] = ""
    bed, bed_t = _temp_pair(dev.get("bed_temp"))
    if bed is None:
        bed, bed_t = _int(p.get("bed_temper")), _int(p.get("bed_target_temper"))
    ams_raw = p.get("ams") if isinstance(p.get("ams"), dict) else {}
    now = str(ams_raw.get("tray_now") or "")
    units = []
    try:                                             # 3.5.5: welche Slots haben laut AMS wirklich eine Spule?
        exist = int(str(ams_raw.get("tray_exist_bits")), 16) if ams_raw.get("tray_exist_bits") not in (None, "") else None
    except ValueError:
        exist = None
    for u in ams_raw.get("ams") or []:
        uid = _int(u.get("id"), 0)
        trays = []
        for t in u.get("tray") or []:
            tid = _int(t.get("id"), 0)
            gid = uid * 4 + tid
            if exist is not None and uid < 4 and not (exist >> gid) & 1:
                t = dict(t, tray_uuid="", tag_uid="")    # Slot leer – Chip der alten Spule nicht mehr melden
            tr = _tray(t, f"{chr(65 + uid)}{tid + 1}", gid)
            tr["active"] = gs in ("RUNNING", "PAUSE", "PREPARE") and now == str(gid)
            trays.append(tr)
        units.append({"id": uid, "name": f"AMS {uid + 1}", "humidity": _int(u.get("humidity_raw")),
                      "temp": u.get("temp"), "dry_min": _int(u.get("dry_time"), 0), "trays": trays})
    ext = []
    vs = p.get("vir_slot") if isinstance(p.get("vir_slot"), list) else ([p["vt_tray"]] if isinstance(p.get("vt_tray"), dict) else [])
    for t in vs:
        gid = _int(t.get("id"), 254)
        tr = _tray(t, "Extern", gid)
        tr["active"] = gs in ("RUNNING", "PAUSE", "PREPARE") and now == str(gid)
        ext.append(tr)
    ctc = (dev.get("ctc") or {}).get("info") or {}
    return {"state": gs, "state_de": STATE_DE.get(gs, gs.lower() or "–"), "active": gs in ("RUNNING", "PAUSE", "PREPARE"),
            "percent": _int(p.get("mc_percent")), "remaining_min": _int(p.get("mc_remaining_time")),
            "layer": _int(p.get("layer_num")), "layers": _int(p.get("total_layer_num")),
            "name": _job_name(p), "source": p.get("print_type") or "", "error": _int(p.get("print_error"), 0),
            "stage": _stage(p, gs), "hms": _hms(p),
            "task_id": str(p.get("task_id") or p.get("job_id") or ""),
            "gcode_file": str(p.get("gcode_file") or ""),                               # 3.4: für Drucke vom Stick
            "mapping": p.get("mapping") if isinstance(p.get("mapping"), list) else None,
            "tray_now": _int(ams_raw.get("tray_now")),
            "bed": bed, "bed_target": bed_t, "chamber": _int(ctc.get("temp")), "nozzles": nozzles,
            "ams": units, "ext": ext, "wifi": p.get("wifi_signal"), "speed": _int(p.get("spd_lvl")),
            "firmware": next((m.get("sw_ver") for m in ((merged.get("info") or {}).get("module") or [])
                              if m.get("name") == "ota"), None)}


# 3.1: Druckphase (stg_cur) – Nummern wie in Bambu Studio / ha-bambulab
STAGE_DE = {
    1: "Bett wird gelevelt", 2: "Bett heizt vor", 3: "Vibrationskompensation", 4: "Filament wird gewechselt",
    5: "Pause (M400)", 6: "Pause: Filament leer", 7: "Düse heizt", 8: "Extrusion wird kalibriert",
    9: "Bettoberfläche wird gescannt", 10: "Erste Schicht wird geprüft", 11: "Druckplatte wird erkannt",
    12: "Lidar wird kalibriert", 13: "Druckkopf fährt in Ausgangsposition", 14: "Düsenspitze wird gereinigt",
    15: "Extrudertemperatur wird geprüft", 16: "Pause durch Benutzer", 17: "Pause: Frontabdeckung abgefallen",
    18: "Lidar wird kalibriert", 19: "Flussrate wird kalibriert", 20: "Pause: Düsentemperatur gestört",
    21: "Pause: Betttemperatur gestört", 22: "Filament wird entladen", 23: "Pause: Schrittverlust",
    24: "Filament wird geladen", 25: "Motorgeräusch wird kalibriert", 26: "Pause: AMS getrennt",
    27: "Pause: Lüfter Hitzeschutz zu langsam", 28: "Pause: Kammertemperatur gestört", 29: "Kammer kühlt ab",
    30: "Pause durch G-Code", 31: "Motorgeräusch-Test", 32: "Pause: Filament um die Düse", 33: "Pause: Schneidwerk-Fehler",
    34: "Pause: Fehler in der ersten Schicht", 35: "Pause: Düse verstopft", 36: "Absolute Genauigkeit wird geprüft",
    37: "Absolute Genauigkeit wird kalibriert", 38: "Absolute Genauigkeit wird geprüft", 39: "Düsenversatz wird kalibriert",
    40: "Hochtemperatur-Bett wird kalibriert", 41: "Hotend wird geprüft", 42: "Lüfter wird geprüft",
    43: "Druckplatte wird kalibriert", 44: "Düsenspitze wird gereinigt", 45: "Werkzeugkopf wird kalibriert",
    46: "Werkzeugkopf wird gewechselt", 47: "Düse wird gewechselt",
}


def _stage(p: dict, gs: str) -> str:
    if gs not in ("RUNNING", "PAUSE", "PREPARE"):
        return ""
    st = _int(p.get("stg_cur"), -1)
    if st in (None, -1, 0, 255):
        return ""
    return STAGE_DE.get(st, f"Phase {st}")


def _hms(p: dict) -> list:
    """3.1: aktive HMS-Meldungen → ["0300_0100_0001_0001", …]"""
    out = []
    for h in p.get("hms") or []:
        try:
            full = f"{int(h.get('attr') or 0):08X}{int(h.get('code') or 0):08X}"
        except (TypeError, ValueError, AttributeError):
            continue
        c = "_".join(full[i:i + 4] for i in range(0, 16, 4))
        if c not in out:
            out.append(c)
    return out


# 3.1: Fehlertexte von Bambu (gleiche Liste wie Bambu Handy), einmal laden und 14 Tage zwischenspeichern
HMS_URL = "https://e.bambulab.com/query.php?lang=de"
HMS_CACHE = os.path.expanduser("~/.filahub_hms.json")
_HMS = {"t": 0, "map": None}


def _hms_load():
    try:
        with open(HMS_CACHE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d.get("map"), dict):
            _HMS.update(t=d.get("t") or 0, map=d["map"])
    except (OSError, ValueError):
        pass


def hms_refresh(force=False) -> int:
    """Liste bei Bambu holen (über den gleichen Weg wie die Cloud: urllib → curl → curl als Safari)."""
    if _HMS["map"] is None:
        _hms_load()
    if not force and _HMS["map"] and time.time() - _HMS["t"] < 14 * 86400:
        return len(_HMS["map"])
    raw = b""
    for fn, h in ((_send_urllib, {"User-Agent": SAFARI_UA}), (_send_curl, {"User-Agent": SAFARI_UA})):
        try:
            code, raw = fn("GET", HMS_URL, None, h, 30)
            if code == 200 and raw:
                break
        except (urllib.error.URLError, OSError, ValueError):
            raw = b""
    try:
        d = json.loads(raw or b"{}")
    except ValueError:
        return 0
    m = {}

    def walk(o):
        if isinstance(o, dict):
            if "ecode" in o and "intro" in o:
                e = str(o.get("ecode") or "").upper().replace("_", "")
                t = " ".join(str(o.get("intro") or "").split())
                if e and t and e not in m:
                    m[e] = t
                return
            for k, v in o.items():
                if k in ("en", "zh") and isinstance(o.get("de"), list):
                    continue                  # deutsche Texte bevorzugen
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(d.get("data") or d)
    if m:
        _HMS.update(t=time.time(), map=m)
        try:
            with open(HMS_CACHE, "w", encoding="utf-8") as f:
                json.dump({"t": _HMS["t"], "map": m}, f, ensure_ascii=False)
        except OSError:
            pass
    return len(m)


def err_text(code) -> str:
    """HMS-Code „0300_0100_0001_0001“ oder print_error (int) → Klartext, sonst ""."""
    if _HMS["map"] is None:
        _hms_load()
    m = _HMS["map"] or {}
    if isinstance(code, int):
        key = f"{code:08X}"
    else:
        key = str(code or "").upper().replace("_", "")
    return m.get(key, "")


def err_label(code) -> str:
    return f"{code:08X}"[:4] + "_" + f"{code:08X}"[4:] if isinstance(code, int) else str(code)


def fetch_cover(url: str):
    """Vorschaubild eines Cloud-Auftrags (zeitlich begrenzter Link) → (bytes, content-type) oder None."""
    if not url or not str(url).startswith("http"):
        return None
    for fn in (_send_urllib, _send_curl):
        try:
            code, raw = fn("GET", str(url), None, {"User-Agent": SAFARI_UA}, 30)
        except (urllib.error.URLError, OSError, ValueError):
            continue
        if code == 200 and raw and len(raw) < 6 * 1024 * 1024:
            ct = "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg" if raw[:2] == b"\xff\xd8" else "image/webp" if raw[8:12] == b"WEBP" else ""
            if ct:
                return raw, ct
    return None


def _job_name(p: dict) -> str:
    n = str(p.get("subtask_name") or "").strip()
    if not n:
        n = os.path.basename(str(p.get("gcode_file") or "")).rsplit(".", 1)[0]
        if n.startswith("plate_"):
            n = ""
    for suf in (".gcode", ".3mf"):
        if n.lower().endswith(suf):
            n = n[: -len(suf)]
    n = " ".join(n.replace("_", " ").split())
    h = len(n) // 2                                 # 3.7.2: „Tag-Clip Box Tag-Clip Box“ (Projekt- = Plattenname) → einmal
    if len(n) % 2 == 1 and n[:h] == n[h + 1:] and n[h] == " ":
        n = n[:h]
    return n


SPOOL_MODULES = ("07", "12", "18")                  # 3.7.2: AMS-/Filament-Module der HMS-Codes


def spool_related(code) -> bool:
    """Nur Meldungen, die das Spulensystem betreffen (AMS, Filament-Wechsel, Auslauf)."""
    s = f"{code:08X}" if isinstance(code, int) else str(code or "").replace("_", "")
    return s[:2].upper() in SPOOL_MODULES


CONNACK = {1: "Protokoll nicht unterstützt", 2: "Client abgelehnt", 3: "Dienst nicht verfügbar",
           4: "Zugangscode falsch", 5: "nicht berechtigt (Zugangscode falsch oder LAN-Zugriff gesperrt)"}


class BambuProbe(threading.Thread):
    """Hält die Verbindung, sammelt Meldungen. Thread läuft dauerhaft; Einstellungen werden bei jedem Versuch neu gelesen."""

    def __init__(self, key: str = PRINTER, note=None, log=print):
        super().__init__(daemon=True)
        self.key = key
        self.stopped = False
        self.note = note or (lambda *a, **k: None)
        self.log = log
        self.lock = threading.Lock()
        self.sock = None
        self.status = "aus"              # aus | verbinde | verbunden | fehler
        self.error = ""
        self.since = None
        self.last_msg = None
        self.count = 0
        self.merged: dict = {}
        self.recent: list = []           # letzte Meldungen im Original
        self.wake = threading.Event()
        self._noted_ok = False
        self._fail_streak = 0
        self.on_event = None             # 2.10.15: callable(kind, info) – Druck gestartet/fertig/fehlgeschlagen/pausiert
        self._job = None                 # laufender Druck {name, started, source}
        self._last_state = None

    # ---- Oberfläche
    def snapshot(self, full=False) -> dict:
        with self.lock:
            d = {"status": self.status, "error": self.error, "since": self.since, "last_msg": self.last_msg,
                 "count": self.count, "cfg": public_cfg(printer_cfg(self.key) or {"key": self.key})}
            p = self.merged.get("print") if isinstance(self.merged.get("print"), dict) else {}
            d["summary"] = {k: p.get(k) for k in ("gcode_state", "mc_percent", "mc_remaining_time", "subtask_name",
                                                    "layer_num", "total_layer_num", "nozzle_temper", "bed_temper")
                            if k in p}
            ams = p.get("ams") if isinstance(p.get("ams"), dict) else {}
            d["summary"]["ams_units"] = len(ams.get("ams") or []) if isinstance(ams.get("ams"), list) else None
            d["view"] = view(self.merged) if self.merged else None
            if full:
                d["merged"] = copy.deepcopy(self.merged)
                d["recent"] = copy.deepcopy(self.recent)
            return d

    def reconnect(self):
        self._close()
        self.wake.set()

    # ---- Verbindung
    def _close(self):
        with self.lock:
            s, self.sock = self.sock, None
        if s:
            try:
                s.close()
            except OSError:
                pass

    def _set(self, status, error=""):
        with self.lock:
            self.status, self.error = status, error
            if status == "verbunden":
                self.since = time.time()

    def _send(self, data: bytes):
        s = self.sock
        if not s:
            raise ConnectionError("nicht verbunden")
        s.sendall(data)

    def _publish(self, topic: str, payload: dict):
        body = _enc_str(topic.encode()) + json.dumps(payload, separators=(",", ":")).encode()
        self._send(_packet(0x30, body))

    def _connect(self, cfg: dict):
        ip, sn, code = cfg["ip"], cfg["sn"], cfg["code"]
        ctx = ssl._create_unverified_context()     # Bambu nutzt ein eigenes Zertifikat
        try:
            raw = socket.create_connection((ip, int(cfg.get("port") or PORT)), timeout=8)
        except OSError as e:
            raise RuntimeError(f"Drucker unter {ip}:{PORT} nicht erreichbar ({e.__class__.__name__}) – IP richtig, "
                               f"Drucker an und im selben Netz?") from None
        s = ctx.wrap_socket(raw, server_hostname=ip)
        s.settimeout(10)
        cid = f"filahub_{secrets.token_hex(3)}"
        body = (_enc_str(b"MQTT") + bytes([4, 0xC2]) + struct.pack("!H", KEEPALIVE)
                + _enc_str(cid.encode()) + _enc_str(b"bblp") + _enc_str(code.encode()))
        s.sendall(_packet(0x10, body))
        t, b = _read_packet(s)
        if t != 0x20 or len(b) < 2 or b[1] != 0:
            s.close()
            rc = b[1] if len(b) > 1 else -1
            raise RuntimeError(f"Verbindung abgelehnt: {CONNACK.get(rc, f'Code {rc}')}")
        s.sendall(_packet(0x82, struct.pack("!H", 1) + _enc_str(f"device/{sn}/report".encode()) + b"\x00"))
        t, b = _read_packet(s)
        if t != 0x90 or (len(b) >= 3 and b[2] >= 0x80):
            s.close()
            raise RuntimeError("Abo der Druckermeldungen abgelehnt – Seriennummer richtig?")
        with self.lock:
            self.sock = s

    def _request_all(self, sn: str):
        self._publish(f"device/{sn}/request", {"pushing": {"sequence_id": "0", "command": "pushall",
                                                           "version": 1, "push_target": 1}})
        self._publish(f"device/{sn}/request", {"info": {"sequence_id": "1", "command": "get_version"}})

    def _on(self, text: str):
        try:
            d = json.loads(text)
        except ValueError:
            return
        if not isinstance(d, dict):
            return
        with self.lock:
            deep_merge(self.merged, d)
            v = view(self.merged) if isinstance(d.get("print"), dict) else None
            self.count += 1
            self.last_msg = time.time()
            self.recent.append({"t": round(time.time(), 1), "msg": d if len(text) < 60000 else {"_gekuerzt": text[:60000]}})
            del self.recent[:-25]
        if v and v["state"]:
            self._track(v)

    def _track(self, v: dict):
        """Zustandswechsel → Ereignisse. Der erste Stand nach dem Verbinden löst nichts aus (kein Fehlalarm beim Neustart)."""
        st, prev = v["state"], self._last_state
        self._last_state = st
        if v["active"] and not self._job:
            self._job = {"name": v["name"], "started": time.time(), "source": v["source"], "seen_start": prev is not None,
                         "task_id": v.get("task_id") or "", "gcode_file": v.get("gcode_file") or "", "trays": [],
                         "mapping": v.get("mapping")}
            if prev is not None and prev not in ("RUNNING", "PAUSE", "PREPARE"):
                self._emit("start", dict(self._job, view=v))
        elif self._job and v["active"]:
            if v["name"]:
                self._job["name"] = v["name"]
            if v.get("task_id") and v["task_id"] != "0":
                self._job["task_id"] = v["task_id"]
            if v.get("percent") is not None:
                self._job["percent"] = v["percent"]
            if v.get("gcode_file"):
                self._job["gcode_file"] = v["gcode_file"]
            if v.get("mapping"):
                self._job["mapping"] = v["mapping"]
            tn = v.get("tray_now")                      # 3.4: welche Slots waren während des Drucks aktiv
            if isinstance(tn, int) and (0 <= tn < 16 or tn in (254, 255)) and tn not in self._job["trays"]:
                self._job["trays"].append(tn)
            if st == "PAUSE" and prev != "PAUSE":
                self._emit("pause", dict(self._job, view=v))
        elif self._job and not v["active"]:
            job, self._job = self._job, None
            kind = {"FINISH": "finish", "FAILED": "failed"}.get(st, "stopped")
            self._emit(kind, dict(job, view=v, ended=time.time()))

    def _emit(self, kind, info):
        if self.on_event:
            try:
                self.on_event(kind, info)
            except Exception as e:  # noqa: BLE001
                self.log("Bambu-Ereignis:", kind, e)

    def _loop(self, cfg: dict):
        s = self.sock
        sn = cfg["sn"]
        self._request_all(sn)
        last_push, last_ping = time.time(), time.time()
        while self.sock is s:
            if time.time() - last_ping > KEEPALIVE / 2:
                self._send(b"\xc0\x00")
                last_ping = time.time()
            if time.time() - last_push > PUSHALL_EVERY:
                self._request_all(sn)
                last_push = time.time()
            if not s.pending():
                r, _, _ = select.select([s], [], [], 1.0)
                if not r:
                    continue
            try:
                t, body = _read_packet(s)
            except (BlockingIOError, ssl.SSLWantReadError):
                continue
            if (t & 0xF0) != 0x30:
                continue
            tl = struct.unpack("!H", body[:2])[0]
            off = 2 + tl + (2 if (t & 0x06) else 0)
            self._on(body[off:].decode("utf-8", "replace"))
            if not self._noted_ok and self.count >= 1:
                self._noted_ok = True
                self.note(f"🖨 {(printer_cfg(self.key) or {}).get('name') or self.key} verbunden – Daten kommen an (nur lesen)")

    def run(self):
        while not self.stopped:
            cfg = printer_cfg(self.key)
            if cfg is None:                      # Drucker entfernt
                self._set("aus")
                return
            if not (cfg.get("ip") and cfg.get("sn") and cfg.get("code")) or not cfg.get("enabled", True):
                self._set("aus")
                self.wake.wait(30)
                self.wake.clear()
                continue
            self._set("verbinde")
            try:
                self._connect(cfg)
                self._set("verbunden")
                self._fail_streak = 0
                self.log("Bambu: verbunden mit", cfg["ip"])
                self._loop(cfg)
                if self.status == "verbunden":
                    self._set("fehler", "Verbindung beendet")
            except Exception as e:  # noqa: BLE001
                msg = str(e) or e.__class__.__name__
                self._fail_streak += 1
                self._set("fehler", msg)
                self.log("Bambu:", msg)
                self._noted_ok = False
            self._close()
            # bei Fehlern langsamer neu versuchen (5 s … 2 min), Änderungen der Einstellungen sofort
            self.wake.wait(min(120, 5 * self._fail_streak))
            self.wake.clear()


def single_instance() -> bool:
    """Nur EIN AnyWatch-Prozess hält die Bambu-Verbindung (mehrere Drucker-Profile laufen als eigene Prozesse)."""
    global _LOCK_FH
    try:
        import fcntl
    except ImportError:            # Windows: kein flock – dort läuft ohnehin meist nur ein Profil
        return True
    try:
        _LOCK_FH = open(LOCK_PATH, "w")
        fcntl.flock(_LOCK_FH, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


_LOCK_FH = None


# ------------------------------------------------------------------ Bambu-Konto: Verbrauch aus der Cloud (2.10.16)
# Inoffizielle Schnittstelle (wie ha-bambulab / OpenBambuAPI): Anmeldung → Zugangsschlüssel (~90 Tage, keine Verlängerung),
# GET my/tasks liefert je Druck „amsDetailMapping“ mit Gramm je Slot (Slicer-Werte inkl. Spülen). Nur Lesen.
API = os.environ.get("AW_BAMBU_API") or "https://api.bambulab.com"
UA = "Spoolmanager/3 (Bambu read-only)"


class CloudError(RuntimeError):
    pass


HEADERS = {   # 2.10.17: wie ha-bambulab (Home Assistant) – ohne diese Kennungen lehnt Bambu Anmeldungen teils mit 400 ab
    "User-Agent": "bambu_network_agent/01.09.05.01", "X-BBL-Client-Name": "OrcaSlicer", "X-BBL-Client-Type": "slicer",
    "X-BBL-Client-Version": "01.09.05.51", "X-BBL-Language": "de-DE", "X-BBL-OS-Type": "macos", "X-BBL-OS-Version": "14.0",
    "X-BBL-Agent-Version": "01.09.05.01", "X-BBL-Executable-info": "{}", "X-BBL-Agent-OS-Type": "macos",
}
LAST_ERR = {"body": ""}    # letzte Fehlerantwort (ohne Passwort) – für die Diagnose im Fenster


SAFARI_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 Safari/605.1.15"
_ROUTE = {"via": None}   # 2.10.19: welcher Weg zuletzt durch Cloudflare kam (urllib / curl / curl-safari)


def _cf_blocked(code, raw) -> bool:
    low = (raw or b"")[:4000].lower()
    return code in (403, 429, 503) and (b"cloudflare" in low or b"cf-ray" in low or b"just a moment" in low or b"attention required" in low)


def _send_urllib(method, url, data, hdrs, timeout):
    req = urllib.request.Request(url, data=data, method=method)
    for k, v in hdrs.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, (e.read() or b"")


def _send_curl(method, url, data, hdrs, timeout):
    """macOS-eigenes curl: anderer TLS-Fingerabdruck als Python – Cloudflare lässt es meist durch."""
    import shutil, subprocess
    exe = shutil.which("curl") or ("/usr/bin/curl" if os.path.exists("/usr/bin/curl") else None)
    if not exe:
        raise OSError("curl fehlt")
    cmd = [exe, "-sS", "--compressed", "-X", method, "--max-time", str(int(timeout)), "-w", "\n%{http_code}"]
    for k, v in hdrs.items():
        cmd += ["-H", f"{k}: {v}"]
    if data is not None:
        cmd += ["--data-binary", "@-"]
    cmd.append(url)
    p = subprocess.run(cmd, input=data, capture_output=True, timeout=timeout + 5)
    if p.returncode != 0 and not p.stdout:
        raise OSError((p.stderr or b"curl-Fehler").decode("utf-8", "replace").strip()[:200])
    raw, _, code = p.stdout.rpartition(b"\n")
    return int(code or 0), raw


def _api(method: str, path: str, body=None, token=None, timeout=20, ok400=False):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = dict(HEADERS)
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    if token:
        hdrs["Authorization"] = "Bearer " + token
    web = dict(hdrs, **{"User-Agent": SAFARI_UA, "Accept": "application/json, text/plain, */*",
                        "Origin": "https://bambulab.com", "Referer": "https://bambulab.com/"})
    for k in [k for k in web if k.startswith("X-BBL")]:
        web.pop(k)
    ways = [("urllib", _send_urllib, hdrs), ("curl", _send_curl, hdrs), ("curl-safari", _send_curl, web)]
    if _ROUTE["via"]:                                   # zuletzt erfolgreichen Weg zuerst
        ways.sort(key=lambda w: w[0] != _ROUTE["via"])
    code, raw, net_err = None, b"", None
    for name, fn, h in ways:
        try:
            code, raw = fn(method, API + path, data, h, timeout)
        except (urllib.error.URLError, OSError, ValueError) as e:
            net_err = e
            continue
        if not _cf_blocked(code, raw):
            _ROUTE["via"] = name
            break
        LAST_ERR["body"] = f"{name}: Cloudflare {code}"
    if code is None:
        raise CloudError(f"Bambu-Server nicht erreichbar ({getattr(net_err, 'reason', net_err)})") from None
    if _cf_blocked(code, raw):
        raise CloudError("Bambu blockt die Anfrage (Cloudflare-Schutz), auch über den zweiten Weg (curl). Bitte Claude Bescheid geben") from None
    if code >= 400:
        LAST_ERR["body"] = f"HTTP {code}: " + raw[:400].decode("utf-8", "replace")
        if code == 401:
            raise CloudError("Bambu-Anmeldung abgelaufen – bitte in Spoolmanager neu anmelden") from None
        if code == 400 and ok400:
            try:
                d = json.loads(raw)
                d["_http"] = 400
                return d
            except ValueError:
                pass
        try:
            j = json.loads(raw)
            msg = j.get("message") or j.get("error") or j.get("msg") or ""
        except ValueError:
            msg = ""
        raise CloudError(f"Bambu-Server antwortet mit Fehler {code}{': ' + msg if msg else ''}") from None
    try:
        return json.loads(raw or b"{}")
    except ValueError:
        raise CloudError("Unerwartete Antwort vom Bambu-Server") from None


def _save_token(account, r):
    c = load_cfg()
    c.update(cloud_token=r["accessToken"], cloud_account=account,
             cloud_exp=int(time.time() + int(r.get("expiresIn") or 7776000)))
    c.pop("cloud_error", None)
    save_cfg(c)


def set_token(token: str, account: str = "") -> dict:
    """2.10.18: Anmeldeschlüssel direkt übernehmen (z. B. aus dem Browser-Cookie „token“ nach „Mit Apple anmelden“ auf
    bambulab.com – Apple leitet Bambus Code-Mails nicht weiter). Prüft ihn sofort bei Bambu."""
    tok = "".join(str(token or "").split()).strip('"\'')
    if tok.lower().startswith("bearer"):
        tok = tok[6:]
    if len(tok) < 40:
        raise CloudError("Das sieht nicht nach dem Anmeldeschlüssel aus – bitte den ganzen Wert von „token“ kopieren")
    try:
        prof = _api("GET", "/v1/user-service/my/profile", token=tok)
    except CloudError as e:
        if "abgelaufen" in str(e):
            raise CloudError("Bambu nimmt diesen Schlüssel nicht an – bitte auf bambulab.com neu anmelden und den aktuellen kopieren") from None
        raise
    exp = None
    try:   # Ablauf aus dem Schlüssel selbst (JWT), sonst ~90 Tage
        import base64
        part = tok.split(".")[1]
        exp = int(json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("exp") or 0) or None
    except (IndexError, ValueError, TypeError):
        exp = None
    c = load_cfg()
    c.update(cloud_token=tok, cloud_exp=exp or int(time.time() + 7776000),
             cloud_account=account or prof.get("account") or prof.get("email") or prof.get("name") or "Bambu-Konto")
    c.pop("cloud_error", None)
    save_cfg(c)
    return {"ok": True}


def send_code(account: str) -> dict:
    """2.10.17: Anmeldecode per E-Mail anfordern – geht auch bei Konten ohne Passwort (Google/Apple)."""
    account = (account or "").strip()
    if "@" not in account:
        raise CloudError("Bitte die E-Mail-Adresse deines Bambu-Kontos eintragen")
    _api("POST", "/v1/user-service/user/sendemail/code", {"email": account, "type": "codeLogin"})
    return {"need_code": True}


def cloud_login(account: str, password: str = "", code: str = "") -> dict:
    """→ {"ok": True} (Schlüssel gespeichert) | {"need_code": True} (Code per E-Mail verschickt). Passwort wird nie gespeichert."""
    account = (account or "").strip()
    if not account:
        raise CloudError("Bitte die E-Mail-Adresse deines Bambu-Kontos eintragen")
    if code:
        r = _api("POST", "/v1/user-service/user/login", {"account": account, "code": code.strip()}, ok400=True)
        if r.get("accessToken"):
            _save_token(account, r)
            return {"ok": True}
        cd = r.get("code")
        if cd == 1 or str(cd) == "1":
            send_code(account)
            raise CloudError("Der Code war abgelaufen – Bambu hat dir gerade einen neuen geschickt")
        if cd == 2 or str(cd) == "2":
            raise CloudError("Der Code stimmt nicht – bitte genau so eingeben wie in der E-Mail")
        raise CloudError(r.get("error") or r.get("message") or "Code abgelehnt")
    if not password:
        raise CloudError("Passwort fehlt – oder „Nur mit E-Mail-Code anmelden“ nehmen")
    r = _api("POST", "/v1/user-service/user/login", {"account": account, "password": password, "apiError": ""}, ok400=True)
    if r.get("accessToken"):
        _save_token(account, r)
        return {"ok": True}
    lt = r.get("loginType") or ""
    if lt == "verifyCode":
        send_code(account)
        return {"need_code": True}
    if lt == "tfa":
        raise CloudError("Dein Konto nutzt eine Authenticator-App (2FA) – bitte „Nur mit E-Mail-Code anmelden“ versuchen")
    if r.get("_http") == 400:
        raise CloudError("Bambu lehnt E-Mail/Passwort ab. Hast du dein Konto mit Google oder Apple angelegt, gibt es kein "
                         "Passwort – dann „Nur mit E-Mail-Code anmelden“ nehmen."
                         + (f" (Bambu: {r.get('error') or r.get('message')})" if (r.get('error') or r.get('message')) else ""))
    raise CloudError(r.get("message") or r.get("error") or "Anmeldung abgelehnt – E-Mail oder Passwort prüfen")


def cloud_logout():
    c = load_cfg()
    for k in ("cloud_token", "cloud_exp", "cloud_error"):
        c.pop(k, None)
    save_cfg(c)


def cloud_status() -> dict:
    c = load_cfg()
    return {"account": c.get("cloud_account") or "", "logged_in": bool(c.get("cloud_token")),
            "exp": c.get("cloud_exp"), "error": c.get("cloud_error") or ""}


def cloud_tasks(limit=10, sn: str = "") -> list:
    c = load_cfg()
    tok = c.get("cloud_token")
    if not tok:
        raise CloudError("Nicht beim Bambu-Konto angemeldet")
    q = f"/v1/user-service/my/tasks?limit={int(limit)}" + (f"&deviceId={sn}" if sn else "")
    try:
        r = _api("GET", q, token=tok)
    except CloudError as e:
        if "abgelaufen" in str(e):
            c["cloud_error"] = str(e)
            save_cfg(c)
        raise
    return r.get("hits") or r.get("tasks") or []


def slot_label(g) -> str:
    g = _int(g, -1)
    return "Extern" if g in (254, 255) else f"{chr(65 + g // 4)}{g % 4 + 1}"


def task_slot(m: dict):
    """amsDetailMapping-Eintrag → globaler Slot wie in view(): AMS n Slot s → n*4+s, extern → 254/255."""
    for key in ("ams",):
        v = _int(m.get(key))
        if v is not None and (0 <= v < 16 or v in (254, 255)):
            return v
    a, sl = _int(m.get("amsId")), _int(m.get("slotId"))
    if a in (254, 255):
        return a
    if a is not None and sl is not None and 0 <= a < 4:
        return a * 4 + sl
    return None


def task_usage(task: dict, factor: float = 1.0) -> dict:
    """→ {"slots": {slot: gramm}, "total": gramm, "minutes": echte Dauer oder None, "unmapped": gramm ohne Slot}"""
    out, unmapped = {}, 0.0
    for m in task.get("amsDetailMapping") or []:
        g = float(m.get("weight") or 0) * factor
        if g <= 0:
            continue
        sl = task_slot(m)
        if sl is None:
            unmapped += g
        else:
            out[sl] = out.get(sl, 0) + g
    total = sum(out.values()) + unmapped
    if total <= 0 and task.get("weight"):
        unmapped = total = float(task["weight"]) * factor
    mins = None
    try:
        st, en = task.get("startTime"), task.get("endTime")
        if st and en:
            from datetime import datetime
            f = lambda x: datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp()  # noqa: E731
            d = (f(en) - f(st)) / 60
            mins = round(d) if d > 1 else None
    except (ValueError, TypeError):
        mins = None
    return {"slots": out, "total": total, "minutes": mins, "unmapped": unmapped}


def find_task(tasks: list, task_id: str, name: str, ended: float):
    tid = str(task_id or "")
    for t in tasks:
        if tid and tid not in ("0", "") and str(t.get("id")) == tid:
            return t
    # Rückfall: gleicher Titel, Ende in der Nähe
    nm = " ".join(str(name or "").lower().split())
    for t in tasks:
        tt = " ".join(str(t.get("title") or "").replace("_", " ").lower().split())
        if nm and (tt == nm or tt.startswith(nm) or nm.startswith(tt)):
            return t
    return None
