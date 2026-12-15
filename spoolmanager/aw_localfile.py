"""Spoolmanager 3.4 – Verbrauch von Drucken ohne Bambu-Konto (USB-Stick / LAN) aus der Druckdatei auf dem Drucker.

Weg: FTPS (implizites TLS, Port 990, Benutzer „bblp“, Passwort = LAN-Zugangscode – derselbe wie für MQTT) →
die .gcode.3mf des Drucks holen → Metadata/slice_info.config lesen: je Filament used_g (Slicer-Werte inkl. Spülen).
Zuordnung zum AMS-Slot: (1) „mapping“ aus der Druckermeldung, falls vorhanden; (2) Slots, die während des Drucks aktiv
waren (tray_now), in Reihenfolge; (3) nächste Farbe gleichen Materials unter den geladenen Slots. Nur Lesen.
"""
from __future__ import annotations

import ftplib
import io
import os
import posixpath
import socket
import ssl
import time
import xml.etree.ElementTree as ET
import zipfile

PORT = 990
MAX_BYTES = 150 * 1024 * 1024
DIRS = ("/", "/usb", "/sdcard", "/udisk", "/cache", "/model")


class _ImplicitFTPS(ftplib.FTP_TLS):
    """ftplib kennt nur explizites TLS – Bambu spricht implizites TLS auf Port 990."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._sock = None

    @property
    def sock(self):
        return self._sock

    @sock.setter
    def sock(self, value):
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(value)
        self._sock = value

    def ntransfercmd(self, cmd, rest=None):          # Datenkanal mit derselben TLS-Sitzung (Bambu verlangt das)
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=self.host, session=self.sock.session)
        return conn, size


def connect(ip: str, code: str, timeout: float = 12) -> _ImplicitFTPS:
    ctx = ssl._create_unverified_context()           # Bambu nutzt ein eigenes Zertifikat
    f = _ImplicitFTPS(context=ctx, timeout=timeout)
    f.connect(ip, PORT, timeout=timeout)
    f.login("bblp", code)
    f.prot_p()
    f.set_pasv(True)
    return f


def _norm(s: str) -> str:
    return " ".join(str(s or "").lower().replace("_", " ").split())


def _list(f, d: str) -> list[str]:
    try:
        return [n if n.startswith("/") else posixpath.join(d, n) for n in f.nlst(d)]
    except (ftplib.all_errors, OSError):
        return []


def find_file(f, gcode_file: str, name: str) -> str | None:
    """Pfad der .3mf auf dem Drucker: direkt aus gcode_file, sonst nach Namen in den üblichen Ordnern suchen."""
    g = str(gcode_file or "").strip()
    cands = []
    if g and ".3mf" in g.lower() and not g.lower().startswith("/data/"):
        cands += [g, "/" + g.lstrip("/"), posixpath.join("/usb", posixpath.basename(g)), posixpath.join("/sdcard", posixpath.basename(g))]
    for c in cands:
        try:
            if f.size(c) is not None:
                return c
        except (ftplib.all_errors, OSError):
            continue
    want = _norm(name or posixpath.basename(g).split(".")[0])
    hits = []
    for d in DIRS:
        for p in _list(f, d):
            b = posixpath.basename(p)
            if not b.lower().endswith(".3mf"):
                continue
            stem = _norm(b.split(".gcode")[0].rsplit(".", 1)[0])
            if want and (stem == want or stem.startswith(want) or want.startswith(stem)):
                try:
                    mt = f.voidcmd("MDTM " + p)[4:].strip()
                except (ftplib.all_errors, OSError):
                    mt = ""
                hits.append((mt, p))
    return sorted(hits)[-1][1] if hits else None


def fetch(f, path: str) -> bytes:
    buf = io.BytesIO()

    def cb(chunk):
        buf.write(chunk)
        if buf.tell() > MAX_BYTES:
            raise IOError("Datei zu groß")
    f.retrbinary("RETR " + path, cb)
    return buf.getvalue()


def parse_3mf(data: bytes, gcode_file: str = "") -> list[dict]:
    """→ [{"id": 1, "type": "PLA", "color": "#RRGGBB", "g": 12.3}] für die gedruckte Platte."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root = ET.fromstring(z.read("Metadata/slice_info.config"))
    plate_no = None
    g = str(gcode_file or "")
    if "plate_" in g:
        try:
            plate_no = int(g.split("plate_")[1].split(".")[0])
        except ValueError:
            plate_no = None
    plates = root.findall("plate")
    chosen = None
    for p in plates:
        idx = next((m.get("value") for m in p.findall("metadata") if m.get("key") == "index"), None)
        if plate_no is not None and str(idx) == str(plate_no):
            chosen = p
    if chosen is None:
        withf = [p for p in plates if p.findall("filament")]
        chosen = withf[0] if len(withf) == 1 else None      # mehrere Platten ohne Angabe → lieber von Hand
    if chosen is None:
        raise ValueError("Platte in der Druckdatei nicht eindeutig")
    out = []
    for fi in chosen.findall("filament"):
        try:
            gr = float(fi.get("used_g") or 0)
        except ValueError:
            gr = 0
        if gr <= 0:
            continue
        col = str(fi.get("color") or "")[:7].upper()
        out.append({"id": int(fi.get("id") or 0), "type": str(fi.get("type") or ""), "color": col, "g": round(gr, 2)})
    if not out:
        raise ValueError("Keine Filamentmengen in der Druckdatei")
    return out


def _rgb(h):
    try:
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return None


def _dist(a, b):
    a, b = _rgb(a), _rgb(b)
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** .5 if a and b else 999


def map_slots(fils: list[dict], mapping, used_trays: list, loaded: dict) -> tuple[dict, float, str]:
    """→ ({slot: gramm}, gramm_ohne_slot, wie). loaded = {slot: {"type","color"}} der gerade geladenen Slots."""
    slots, rest, how = {}, 0.0, ""
    # 1) Zuordnung aus der Druckermeldung (Liste: Filament-Nr. → globaler Slot)
    if isinstance(mapping, list) and mapping:
        ok = True
        for fi in fils:
            i = fi["id"] - 1
            s = mapping[i] if 0 <= i < len(mapping) else None
            if isinstance(s, int) and (0 <= s < 16 or s in (254, 255)):
                slots[s] = slots.get(s, 0) + fi["g"]
            else:
                ok = False
                rest += fi["g"]
        if ok:
            return slots, 0.0, "mapping"
        slots, rest = {}, 0.0
    used = [s for s in used_trays if isinstance(s, int)]
    # 2) einfarbig und genau ein Slot war aktiv
    if len(fils) == 1 and len(set(used)) == 1:
        return {used[0]: fils[0]["g"]}, 0.0, "aktiver Slot"
    # 3) Farbe/Material unter den aktiven, sonst unter allen geladenen Slots
    pool = {s: loaded[s] for s in used if s in loaded} or dict(loaded)
    free = dict(pool)
    for fi in sorted(fils, key=lambda x: -x["g"]):
        cand = [(s, t) for s, t in free.items() if not fi["type"] or not t.get("type")
                or fi["type"].split()[0].upper() == str(t["type"]).split()[0].upper()] or list(free.items())
        if not cand:
            rest += fi["g"]
            continue
        s, t = min(cand, key=lambda st: _dist(fi["color"], st[1].get("color") or ""))
        slots[s] = slots.get(s, 0) + fi["g"]
        if len(free) > 1:
            free.pop(s, None)
    return slots, rest, "Farbe"


def usage(ip: str, code: str, gcode_file: str, name: str, mapping, used_trays: list, loaded: dict) -> dict:
    f = connect(ip, code)
    try:
        path = find_file(f, gcode_file, name)
        if not path:
            raise FileNotFoundError(f"Druckdatei „{name}“ nicht auf dem Drucker gefunden")
        data = fetch(f, path)
    finally:
        try:
            f.quit()
        except (ftplib.all_errors, OSError):
            pass
    fils = parse_3mf(data, gcode_file)
    slots, rest, how = map_slots(fils, mapping, used_trays, loaded)
    return {"path": path, "filaments": fils, "slots": slots, "unmapped": rest, "how": how,
            "total": round(sum(x["g"] for x in fils), 1)}
