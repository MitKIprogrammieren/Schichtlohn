"""Düsenwerk – vom Handy slicen und auf Bambu-Drucker schicken (Werk auf dem Proxmox-NUC).

Slicen mit der Kommandozeile von Bambu Studio oder OrcaSlicer, Senden per FTPS + MQTT im LAN-Modus.
"""
import json
import os
import re
import shutil
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import slicer as sl
from drucker import Druckerpark

PORT = int(os.environ.get("PORT", "8102"))
DATEN = os.environ.get("DATEN", "/daten")
HIER = os.path.dirname(os.path.abspath(__file__))
MODELLE = os.path.join(DATEN, "modelle")
MAX_GROESSE = 300 * 1024 * 1024
DUESE_STANDARD = "0.4"

os.makedirs(MODELLE, exist_ok=True)
PARK = Druckerpark(os.path.join(DATEN, "drucker.json"), os.environ.get("SL_URL", "http://192.168.1.30:8093"))
SLICER = sl.Slicer(os.path.join(DATEN, "auftraege"))
TYPEN = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css",
         ".png": "image/png", ".svg": "image/svg+xml", ".json": "application/json", ".webmanifest": "application/manifest+json"}


def modell_pfad(mid: str) -> str | None:
    if not re.fullmatch(r"[0-9a-f]{12}", mid or ""):
        return None
    d = os.path.join(MODELLE, mid)
    if not os.path.isdir(d):
        return None
    for f in os.listdir(d):
        if f.lower().endswith((".3mf", ".stl")):
            return os.path.join(d, f)
    return None


def aufraeumen():
    eintraege = sorted((os.path.getmtime(os.path.join(MODELLE, d)), d) for d in os.listdir(MODELLE))
    for _, d in eintraege[:-30]:
        shutil.rmtree(os.path.join(MODELLE, d), ignore_errors=True)


def profil_name(liste, vorgabe):
    return vorgabe if vorgabe in liste else (liste[0] if liste else None)


def profile(slicer: str, modell: str, duese: str, maschine: str | None):
    b = sl.bibliothek(slicer)
    maschinen = b.maschinen(modell) if modell else b.maschinen()
    if not maschine or maschine not in maschinen:
        maschine = profil_name(maschinen, f"Bambu Lab {modell} {duese} nozzle")
    if not maschine:
        return {"maschinen": maschinen, "maschine": None, "prozesse": [], "filamente": []}
    prozesse = b.passend("process", maschine)
    filamente = b.passend("filament", maschine)
    std_prozess = next((p for p in prozesse if p.startswith("0.20mm Standard")), prozesse[0] if prozesse else None)
    std_fil = next((f for f in filamente if f.startswith("Bambu PLA Basic")), filamente[0] if filamente else None)
    return {"maschinen": maschinen, "maschine": maschine, "prozesse": prozesse, "prozess": std_prozess,
            "filamente": filamente, "filament": std_fil}


# ---------- Farbwerk: Textur → Filamentfarben (Oberfläche unter /farbwerk) ----------

def _zahl(v, std=0.0):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return std


def farbwerk_lager() -> dict:
    """Sorten mit Bestand aus dem SchichtLohn-Lager – Farbe, Material, Bambu-ID und Restgewicht."""
    import urllib.request
    if not PARK.sl_url:
        return {"ok": False, "text": "Keine SchichtLohn-Adresse (SL_URL)", "sorten": []}
    try:
        with urllib.request.urlopen(PARK.sl_url + "/api/listen/todo.filament", timeout=10) as r:
            items = json.loads(r.read()).get("items") or []
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "text": f"SchichtLohn nicht erreichbar: {e}", "sorten": []}
    aus = []
    for it in items:
        if it.get("status") == "completed":
            continue
        try:
            d = json.loads(it.get("description") or "{}")
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get("typ") or not re.fullmatch(r"#?[0-9a-fA-F]{6}", str(d.get("hex") or "")):
            continue
        gw = _zahl(d.get("gewicht"), 1000) or 1000
        sp = int(_zahl(d.get("spulen"), 1))
        reste = [_zahl(x) for x in (d.get("reste") or []) if _zahl(x) > 0][:max(sp, 0)]
        bestand = int(round((sp - len(reste)) * gw + sum(reste))) if sp > 0 else 0
        if bestand <= 0:
            continue
        hexwert = str(d["hex"]).lower()
        aus.append({"uid": it.get("uid"), "name": it.get("summary") or "", "hersteller": d.get("hersteller") or "",
                    "material": d.get("material") or "", "farbe": d.get("farbe") or "", "hex": hexwert if hexwert.startswith("#") else "#" + hexwert,
                    "besonderheiten": d.get("besonderheiten") or [], "bambu_id": d.get("bambu_id") or "", "bestand_g": bestand})
    aus.sort(key=lambda x: (x["material"].lower(), x["hersteller"].lower(), x["farbe"].lower()))
    return {"ok": True, "text": f"{len(aus)} Sorten aus SchichtLohn", "sorten": aus}


def farbwerk_filamente(slicer: str, maschine: str) -> list[dict]:
    """Filamentprofile zum Druckerprofil mit Filament-ID, Typ und Hersteller (zum Zuordnen der Lager-Sorten)."""
    b = sl.bibliothek(slicer)
    aus = []
    for n in b.passend("filament", maschine):
        try:
            d = b.aufloesen(n)
        except (KeyError, ValueError, OSError):
            continue
        erst = lambda v: (v[0] if isinstance(v, list) and v else v) or ""  # noqa: E731
        aus.append({"name": n, "id": d.get("filament_id") or "", "typ": erst(d.get("filament_type")), "hersteller": erst(d.get("filament_vendor"))})
    return aus


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def senden(self, code, body, typ="application/json; charset=utf-8", kopf=None, cache="no-store"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for k, v in (kopf or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def fehler(self, code, text):
        self.senden(code, {"ok": False, "text": text})

    def koerper(self, limit=4 * 1024 * 1024) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("zu groß")
        return self.rfile.read(n)

    def json_koerper(self):
        return json.loads(self.koerper() or b"{}")

    def statisch(self, name):
        p = os.path.normpath(os.path.join(HIER, "static", name))
        if not p.startswith(os.path.join(HIER, "static")) or not os.path.isfile(p):
            return self.fehler(404, "nicht gefunden")
        with open(p, "rb") as f:
            self.senden(200, f.read(), TYPEN.get(os.path.splitext(p)[1], "application/octet-stream"))

    # ---------- GET ----------
    def do_GET(self):
        u = urlparse(self.path)
        p = u.path
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if p in ("/", "/index.html"):
                return self.statisch("index.html")
            if p in ("/farbwerk", "/farbwerk/"):
                return self.statisch("farbwerk.html")
            if p == "/api/farbwerk/lager":
                return self.senden(200, farbwerk_lager())
            if p == "/api/farbwerk/filamente":
                return self.senden(200, {"filamente": farbwerk_filamente(q.get("slicer", "bambu"), q.get("maschine", ""))})
            if p.startswith("/static/"):
                return self.statisch(p[8:])
            if p == "/gesund":
                return self.senden(200, {"ok": True})
            if p == "/api/status":
                return self.senden(200, {"slicer": sl.verfuegbar(), "drucker": PARK.fuer_oberflaeche(), "schichtlohn": {**PARK.sl, "url": PARK.sl_url}})
            if p == "/api/profile":
                return self.senden(200, profile(q.get("slicer", "bambu"), q.get("modell", ""), q.get("duese", DUESE_STANDARD), q.get("maschine")))
            m = re.fullmatch(r"/api/modell/([0-9a-f]{12})/bild/(\d+)", p)
            if m:
                pfad = modell_pfad(m.group(1))
                daten = pfad and sl.bild_aus_3mf(pfad, f"Metadata/plate_{int(m.group(2))}.png")
                return self.senden(200, daten, "image/png", cache="max-age=86400") if daten else self.fehler(404, "kein Bild")
            m = re.fullmatch(r"/api/auftrag/([0-9a-f]{12})(/bild/(\d+)|/datei|/log)?", p)
            if m:
                a = SLICER.auftraege.get(m.group(1))
                if not a:
                    return self.fehler(404, "Auftrag nicht gefunden")
                if not m.group(2):
                    return self.senden(200, a.als_dict())
                if m.group(2) == "/log":
                    return self.senden(200, a.log[-20000:], "text/plain; charset=utf-8")
                if not a.datei:
                    return self.fehler(409, "noch nicht fertig")
                if m.group(2) == "/datei":
                    with open(a.datei, "rb") as f:
                        return self.senden(200, f.read(), "application/octet-stream",
                                           {"Content-Disposition": f'attachment; filename="{os.path.basename(a.datei)}"'})
                daten = sl.bild_aus_3mf(a.datei, f"Metadata/plate_{int(m.group(3))}.png")
                return self.senden(200, daten, "image/png", cache="max-age=86400") if daten else self.fehler(404, "kein Bild")
            self.fehler(404, "nicht gefunden")
        except Exception as e:  # noqa: BLE001
            self.fehler(500, str(e))

    # ---------- POST/PUT ----------
    def do_PUT(self):
        try:
            if urlparse(self.path).path == "/api/drucker":
                liste = self.json_koerper()
                if not isinstance(liste, list):
                    return self.fehler(400, "Liste erwartet")
                PARK.speichern([{k: str(d.get(k, "")).strip() for k in ("name", "modell", "ip", "seriennummer", "zugangscode")} for d in liste])
                return self.senden(200, {"ok": True})
            self.fehler(404, "nicht gefunden")
        except Exception as e:  # noqa: BLE001
            self.fehler(500, str(e))

    def do_POST(self):
        u = urlparse(self.path)
        p = u.path
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if p == "/api/modell":
                name = os.path.basename(unquote(q.get("name", "modell.3mf")))
                name = re.sub(r"[^\w .()+-]+", "_", name)[:120]
                if not name.lower().endswith((".3mf", ".stl")):
                    return self.fehler(400, "Nur 3MF oder STL")
                daten = self.koerper(MAX_GROESSE)
                mid = uuid.uuid4().hex[:12]
                d = os.path.join(MODELLE, mid)
                os.makedirs(d)
                pfad = os.path.join(d, name)
                with open(pfad, "wb") as f:
                    f.write(daten)
                try:
                    info = sl.modell_info(pfad)
                except ValueError as e:
                    shutil.rmtree(d, ignore_errors=True)
                    return self.fehler(400, str(e))
                aufraeumen()
                return self.senden(200, {"ok": True, "id": mid, "name": name, "platten": info["platten"],
                                         "bilder": sorted(info["bilder"]), "projekt": info["projekt"]})
            if p == "/api/slicen":
                r = self.json_koerper()
                pfad = modell_pfad(r.get("modell_id", ""))
                if not pfad:
                    return self.fehler(404, "Modell nicht mehr da – bitte neu laden")
                if r.get("projekt") and not pfad.lower().endswith(".3mf"):
                    r["projekt"] = False
                if not r.get("projekt") and not (r.get("maschine") and r.get("prozess")):
                    return self.fehler(400, "Drucker- und Prozessprofil fehlen")
                a = SLICER.starten(r, pfad)
                return self.senden(200, a.als_dict())
            if p == "/api/schichtlohn":
                PARK.sl_holen()
                PARK.laden()
                return self.senden(200, {"ok": PARK.sl["ok"], "text": PARK.sl["fehler"] or f"{PARK.sl['anzahl']} Drucker aus SchichtLohn"})
            if p == "/api/drucken":
                r = self.json_koerper()
                a = SLICER.auftraege.get(r.get("auftrag", ""))
                if not a or not a.datei:
                    return self.fehler(404, "Erst slicen")
                d = PARK.drucker.get(r.get("drucker", ""))
                if not d:
                    return self.fehler(404, "Drucker nicht gefunden")
                platte = int(r.get("platte") or (a.ergebnis["platten"][0]["platte"] if a.ergebnis and a.ergebnis["platten"] else 1))
                name = d.drucken(a.datei, platte, r.get("zuordnung") or [], r.get("optionen") or {})
                return self.senden(200, {"ok": True, "text": f"„{name}“ läuft auf {d.name} an"})
            self.fehler(404, "nicht gefunden")
        except ValueError as e:
            self.fehler(400, str(e))
        except Exception as e:  # noqa: BLE001
            self.fehler(500, str(e))


if __name__ == "__main__":
    print(f"Düsenwerk läuft auf Port {PORT} – Slicer: {sl.verfuegbar()}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
