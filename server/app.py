#!/usr/bin/env python3
"""SchichtLohn-Server für die Synology.

Eine Datenbank (SQLite) für das Lager und die SchichtLohn-Daten, damit alle Geräte
(Mac, iPhone, Home Assistant, Waage) denselben Stand haben. Dazu der Etikett-Leser
(Text und Barcodes von Spulenfotos, läuft lokal).

Listen haben dasselbe Format wie die To-do-Listen in Home Assistant
(uid, summary, status, description), damit das Lager unverändert weiterarbeitet.

  GET  /                              Status
  GET  /api/listen/<name>             Einträge einer Liste (z. B. todo.filament)
  POST /api/listen/<name>             {"service": "add_item"|"update_item"|"remove_item", "data": {...}}
  PUT  /api/listen/<name>             {"items": [...]}  ganze Liste ersetzen (Übernahme)
  GET  /api/daten/<schlüssel>         gespeicherter Wert (cfg, portfolio, orders …)
  PUT  /api/daten/<schlüssel>         {"wert": ...}
  GET  /api/ereignisse                Live-Meldungen bei Änderungen (Server-Sent Events), auch Live-Gewicht der Waagen (typ waage_live)
  GET  /api/sorten                    Lager vereinfacht (für die Waage)
  GET/POST /api/leerspulen            Leerspulen zur Auswahl beim Wiegen · {"neu": {name, g}} speichert eine,
                                      {"tag": {uid, name}} merkt die Spule zu einem NFC-Chip (name "" = automatisch)
  POST /api/bambu_chip                {"tag", "bambu": {material_id, variante, farbe, gewicht, …}} – Rolle mit Bambu-Chip
                                      von der Waage: vorhandener Sorte zuordnen oder neu anlegen
  GET  /api/sicherung                 alles als JSON (Backup)
  GET  /api/lagerzugang              Zugang aus Rechnungen (Stand) · POST …/abgleich {quelle, nur_fehlende, probe, ohne, ab}
  GET  /api/fehler                   Fehlerprotokoll (was im Hintergrund schiefging) · POST …/leeren
  GET  /api/sicherungen               automatische Sicherungen (Liste, Stand) · POST …/jetzt · POST …/zurueck {name}
  POST /lesen                         Rumpf = Bild; Etikett-Text und Barcodes
  GET  /app/                          die SchichtLohn-App (läuft so auch ohne Internet), /npm/ … Bibliotheken
  GET  /api/einstellungen, PUT        Drucker, Bambu-Cloud, Home Assistant (Schlüssel maskiert)
  POST /api/telegram/chat, …/test     Telegram-Bot: Chat-ID finden, Testmeldung
  POST /api/whatsapp/test             WhatsApp über das Meldewerk: Testmeldung
  GET  /api/alexa/personen            Personen aus Home Assistant (für „nur ansagen, wenn jemand daheim ist“)
  POST /api/rolle/vergessen {uid,id}  gemerkte (herausgenommene) Rolle vergessen
  GET  /api/druck/vorschau?pre=…     Vorschaubild des laufenden Drucks (Bambu-Cloud) → Adresse fürs Bild
  GET  /api/live3d/<präfix>           Live-3D: Stelle der Düse im laufenden Druck · …/bahnen die Bahnen (gepackt, siehe live3d.py) · POST …/farbe eigene Farbe {i, farbe} · POST …/einmessen Kamera von selbst einmessen · POST …/kamera eingemessene Kamera {p}
  GET  /api/druck/vorschaubild?pre=… das Bild selbst (vom Server vorgehalten)
  GET  /api/modelbrowser/datei?pfad=/f/… 3MF aus dem ModelBrowser (Freigabelink) für den Rechner
  POST /api/alexa/probe               Probe-Ansage {art} mit dem laufenden Druck (sonst Beispielwerten)
  GET  /api/abgleich                  Rechnungen ↔ Lager: fehlende Sorten, Posten ohne Farbe, weniger Rollen als gekauft
  POST /api/abgleich                  {"key", "aktion": "ist_da"|"verbraucht"|"ignorieren"}
  POST /api/einkauf_merken            Sorte von der Waage auf die Einkaufsliste setzen ({"uid", "an"})
  POST /api/waage/drucken             Etikett (1-Bit-Raster) an die Filamentwaage weiterreichen
  POST /api/werte_ergaenzen           leere Druckwerte (Düse, Bett, Flow, K, Vol.) aus Slicerprofilen ergänzen
  GET  /api/waage/drucker             Etikettendrucker, die die Waage in Home Assistant hat (M20 Pro, M110 …)
  GET  /api/preise, POST …/abrufen    Preisvergleich eBay/AliExpress je Sorte (Schlüssel unter Einstellungen)
  GET  /api/preise/protokoll          die letzten Preisabrufe: Zeit, Anlass, Dauer, Ergebnis je Sorte
  GET  /api/update                    Selbst-Update: Version, ob möglich, Stand (?v=x.y.z: „bereit“ = Paket fertig gebaut) · POST startet es (braucht Docker-Socket)
  GET  /api/preise/suche?q=…[&art=zubehoer]  freie Suche bei eBay und AliExpress (Preisvergleichsseite; ohne art nur Filament)
  GET  /api/rechnungen/abholen        Stand · POST holt neue Bestellmails aus Home Assistant (sonst alle 5 Minuten)
  GET  /api/drucker                   verbundene Bambu-Drucker (MQTT) mit AMS-Fächern
  GET  /api/faecher                   alle AMS-Fächer mit Prüfung gegen das Lager (zugeordnet / offen)
  GET/POST /api/bambu_fm             Filament Manager in Bambu Studio: Modus aus|ams|lager, Stand, „Jetzt abgleichen“
  GET  /api/studio_profile[?neu=1]   eigene Filamentprofile aus Bambu Studio (für die Bambu-ID einer Sorte)

Wie Home Assistant (damit Waage und Lager-Ansicht unverändert arbeiten):
  POST /api/services/todo/get_items|update_item|add_item|remove_item
  GET/POST /api/states[/<entity>]     Drucker, AMS, Feuchte, Waage
  POST /api/template                  AMS-Vorlage der Waage (sonst an HA weitergereicht)
  POST /api/events/<name>             an HA weitergereicht, falls eingetragen

Mit der Umgebungsvariable TOKEN verlangt der Server bei /api/* den Schlüssel
(Kopfzeile X-Token oder ?token=…). Ohne TOKEN ist alles im Heimnetz offen.
"""
import datetime
import io
import urllib.parse
import hashlib
import json
import os
import re
import queue
import sqlite3
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

import drucker as drucker_mod
import preise as preise_mod
import mcp as mcp_mod
import bambu_fm
import produktbilder
import aktualisieren as aktualisieren_mod
import web
import kamera as kamera_mod
import snapmaker as snapmaker_mod
import repetier as repetier_mod
import platte as platte_mod
import schichtfotos as schichtfotos_mod
import einmessen
import live3d
import bambushop
import sicherungen as sicherungen_mod
import spoolbruecke

VERSION = "0.9.0"
WERKE_IPS = [x for x in os.environ.get("WERKE_IPS", "192.168.1.43").split(",") if x.strip()]  # dürfen Druckerzugänge abrufen
from kern import *  # noqa: F401,F403 – Grundlage (Einstellungen, Datenbank, Listen, Fehlerprotokoll)
from kern import _db_lock, _zugang_cache, _hoerer, _hoerer_lock, _FL, _fl_laden, _desc, _zahl  # noqa: F401

def sicherung():
    con = db()
    with _db_lock:
        namen = [n for (n,) in con.execute("SELECT DISTINCT liste FROM eintraege").fetchall()]
        roh = con.execute("SELECT schluessel, wert FROM daten").fetchall()
    listen = {n: liste_lesen(n) for n in namen}
    daten = {k: json.loads(w) for k, w in roh}
    return {"dienst": "schichtlohn-server", "version": VERSION, "zeit": time.strftime("%Y-%m-%dT%H:%M:%S"), "listen": listen, "daten": daten}

from etikett import *  # noqa: F401,F403 – Etikett-Leser

from einstellungen import *  # noqa: F401,F403 – Server-Einstellungen, Zustände, Home Assistant
from einstellungen import _zst, _zst_lock  # noqa: F401


def einstellungen_setzen(neu):
    alt = einstellungen()
    e = dict(alt)
    if isinstance(neu.get("drucker"), list):
        if not neu["drucker"] and alt["drucker"] and not neu.get("drucker_leeren"):
            raise Fehler(409, "Die Druckerliste würde ganz geleert – abgebrochen. Bitte die Seite neu laden und noch einmal versuchen.")
        alte = {d.get("id"): d for d in alt["drucker"]}
        nach_serie = {str(d.get("serial") or "").upper(): d for d in alt["drucker"] if d.get("serial")}
        liste = []
        for d in neu["drucker"]:
            d = {k: (v.strip() if isinstance(v, str) else v) for k, v in d.items()}
            vorher = alte.get(d.get("id")) or nach_serie.get(str(d.get("serial") or "").upper()) or {}
            d["id"] = d.get("id") or vorher.get("id") or uuid.uuid4().hex[:8]
            # Fehlt eine Angabe ganz (z. B. beim Übernehmen aus der Bambu-Cloud), die bisherige behalten – IP und Zugangscode gehen so nicht verloren
            if "ip" not in d and vorher.get("ip"):
                d["ip"] = vorher["ip"]
            if not d.get("code") and vorher.get("code"):  # ein leerer Zugangscode ist nie gewollt
                d["code"] = vorher["code"]
            if d.get("code") == MASKE:
                d["code"] = vorher.get("code", "")
            if snapmaker_mod.ist_snapmaker(d):
                # Snapmaker U1: keine Seriennummer nötig – eine feste Kennung reicht (sie steckt in den Fach-Namen im Lager)
                d["typ"], d["modell"], d["modus"] = "snapmaker", "u1", "lokal"
                d["serial"] = d.get("serial") or vorher.get("serial") or ("U1" + uuid.uuid4().hex[:8].upper())
            if repetier_mod.ist_repetier(d):
                # Repetier-Server (z. B. Prusa am Raspberry Pi): eigene Kennung statt Seriennummer, Profil optional
                d["typ"], d["modell"], d["modus"] = "repetier", "repetier", "lokal"
                d["serial"] = d.get("serial") or vorher.get("serial") or ("RP" + uuid.uuid4().hex[:8].upper())
            if d.get("serial"):
                d["serial"] = d["serial"].upper()
                if not d.get("modell"):
                    d["modell"] = drucker_mod.modell_aus_serie(d["serial"])
            liste.append(d)
        e["drucker"] = liste
    for k in ("cloud", "ha", "telegram", "whatsapp", "alexa"):
        if isinstance(neu.get(k), dict):
            x = dict(alt[k])
            for kk, v in neu[k].items():
                if v == MASKE:
                    continue
                x[kk] = v.strip() if isinstance(v, str) else v
            if k == "cloud" and neu[k].get("token") not in (None, MASKE):
                x.pop("uid", None)
            e[k] = x
    if "abbuchung" in neu:
        e["abbuchung"] = bool(neu["abbuchung"])
    if isinstance(neu.get("preise"), dict):
        pr = {k: dict(v) for k, v in alt["preise"].items()}
        for k in ("ebay", "ali"):
            for kk, v in (neu["preise"].get(k) or {}).items():
                if kk in ("id", "secret", "key", "tracking") and v != MASKE:
                    pr.setdefault(k, {})[kk] = str(v or "").strip()
                if kk == "versand":  # Versandpauschale, wenn der Händler keinen Versand nennt
                    try:
                        pr.setdefault(k, {})["versand"] = max(0.0, min(50.0, round(float(str(v).replace(",", ".")), 2))) if str(v).strip() else None
                    except ValueError:
                        pass
        e["preise"] = pr
    if "fertig_meldung" in neu:
        e["fertig_meldung"] = bool(neu["fertig_meldung"])
    if "fach_meldung" in neu:
        e["fach_meldung"] = bool(neu["fach_meldung"])
    if "zugang_auto" in neu:
        e["zugang_auto"] = bool(neu["zugang_auto"])
    if "schichtfotos" in neu:
        e["schichtfotos"] = bool(neu["schichtfotos"])
    if "fach_link" in neu:
        e["fach_link"] = str(neu["fach_link"] or "").strip()[:200] or "/schichtlohn-app"
    nur_extras = set(neu) <= {"fertig_meldung", "fach_meldung", "schichtfotos", "fach_link", "waage_url", "preise", "telegram", "whatsapp", "alexa"}
    if "waage_url" in neu:
        u = str(neu["waage_url"] or "").strip().rstrip("/")[:120]
        if u and not re.match(r"^https?://", u):
            u = "http://" + u
        e["waage_url"] = u
    daten_schreiben(EINST_KEY, e)
    if isinstance(neu.get("preise"), dict):
        im_hintergrund(preise_abrufen, "Schlüssel gespeichert")
    if not nur_extras:
        BAMBU.neu_starten()
    return einstellungen_maskiert()


from preisvergleich import *  # noqa: F401,F403 – Preisvergleich
from preisvergleich import _bambushop_lock  # noqa: F401

from rechnungen import *  # noqa: F401,F403 – Rechnungen

from waagen import *  # noqa: F401,F403 – Waagen
from waagen import _nfc_auftrag_lock, _nfc_status, _waage_live, _waage_live_lauf, _waage_live_lock, _waagen_mit_ip  # noqa: F401

from druckwerte import *  # noqa: F401,F403 – Druckwerte ergänzen
from meldungen import *  # noqa: F401,F403 – Meldungen (Telegram, WhatsApp)
from zugang import *  # noqa: F401,F403 – Zugang aus Rechnungen ins Lager
from drucke import *  # noqa: F401,F403 – Drucker
from bambuchip import *  # noqa: F401,F403 – Bambu-Chip von der Waage ins Lager
from drucke import _SF_ORDNER, _gram  # noqa: F401

# ---------------------------------------------------------------- Waage: Antworten wie Home Assistant

AMS_RE = re.compile(r"_(ams_\d+_slot_\d+|externalspool\d*_externe_spule)$")
FEUCHTE_RE = re.compile(r"_ams_\d+_(luftfeuchtigkeit|index_der_luftfeuchtigkeit)(_\d+)?$")
STATUS_RE = re.compile(r"^sensor\.[^_]+_[^_]+_druckstatus$")


def ams_vorlage():
    """Ergebnis der AMS-Vorlage der Waage (pi_system.AMS_VORLAGE), berechnet aus den eigenen Zuständen."""
    slots, drucker = [], []
    for z in zustaende_liste():
        e, a = z["entity_id"], z["attributes"]
        if e.startswith("sensor.") and (AMS_RE.search(e) or FEUCHTE_RE.search(e)):
            slots.append({"e": e, "s": z["state"], "name": a.get("name"), "color": a.get("color"), "fid": a.get("filament_id"),
                          "empty": a.get("empty"), "active": a.get("active"), "remain": a.get("remain"), "tag": a.get("tag_uid"),
                          "type": a.get("type")})
        if STATUS_RE.match(e):
            drucker.append({"p": e[7:-12], "name": a.get("drucker_name") or "", "online": z["state"] not in ("unavailable", "unknown", "offline")})
    return {"slots": slots, "drucker": drucker, "abbuchung": "on" if einstellungen().get("abbuchung", True) and BAMBU.drucker else "off"}


def ha_dienst(domain, service, b):
    """POST /api/services/<domain>/<service> – Todo-Listen beantwortet der Server selbst, alles andere geht an HA."""
    if domain == "todo":
        ents = b.get("entity_id") or (b.get("target") or {}).get("entity_id")
        ents = ents if isinstance(ents, list) else [ents]
        if service == "get_items":
            st = b.get("status")
            st = st if isinstance(st, list) else ([st] if st else None)
            antwort = {}
            for e in ents:
                items = [{k: v for k, v in it.items()} for it in liste_lesen(e) if not st or it["status"] in st]
                antwort[e] = {"items": items}
            return {"changed_states": [], "service_response": antwort}
        for e in ents:
            daten = {k: v for k, v in b.items() if k not in ("entity_id", "target")}
            liste_aendern(e, service, daten)
        return []
    return ha_anfrage(f"/api/services/{domain}/{service}", b)


class Handler(BaseHTTPRequestHandler):
    server_version = "SchichtLohn-Server/" + VERSION
    protocol_version = "HTTP/1.1"

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Token, Authorization")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Access-Control-Max-Age", "86400")

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _datei(self, pfad, typ):
        if not pfad:
            raise Fehler(404, "Filament-Datenbank fehlt – in SchichtLohn unter Einstellungen → SchichtLohn-Server aktualisieren")
        st = os.stat(pfad)
        etag = '"%x-%x"' % (int(st.st_mtime), st.st_size)
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self._cors()
            self.send_header("ETag", etag)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        with open(pfad, "rb") as f:
            body = f.read()
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", typ)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("ETag", etag)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _rumpf(self, grenze):
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            teile, summe = [], 0
            while True:
                zeile = self.rfile.readline(1024).strip()
                groesse = int(zeile.split(b";")[0] or b"0", 16)
                if groesse == 0:
                    self.rfile.readline(1024)
                    break
                summe += groesse
                if summe > grenze:
                    raise Fehler(413, "Anfrage zu groß")
                teile.append(self.rfile.read(groesse))
                self.rfile.readline(1024)
            if not summe:
                raise Fehler(400, "Leere Anfrage")
            return b"".join(teile)
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            raise Fehler(400, "Leere Anfrage")
        if n > grenze:
            raise Fehler(413, "Anfrage zu groß")
        return self.rfile.read(n)

    def _waagen_update(self, teile):
        """Firmware für die Waagen von GitHub holen und durchreichen – die Waagen laden ohne HTTPS
        (zu wenig Speicher für TLS) direkt hier: /api/waagen_update/<zweig>/<datei>."""
        import re
        import urllib.error
        import urllib.request
        if len(teile) < 2 or teile[0] not in ("webflasher-display", "webflasher-bin"):
            raise Fehler(404, "Unbekannter Zweig")
        datei = "/".join(teile[1:])
        if not re.fullmatch(r"([a-z0-9_]+/)?[a-z0-9_.-]+\.(bin|json)", datei) or ".." in datei:
            raise Fehler(400, "Ungültige Datei")
        url = "https://raw.githubusercontent.com/MitKIprogrammieren/Basc/%s/%s" % (teile[0], datei)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "SchichtLohn"}), timeout=60) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            raise Fehler(e.code if e.code in (404,) else 502, "GitHub: " + str(e.code))
        except OSError as e:
            raise Fehler(502, "GitHub nicht erreichbar: " + str(getattr(e, "reason", e)))
        return self._senden(200, body, "application/json" if datei.endswith(".json") else "application/octet-stream")

    def _druckbruecke(self, methode, pfad):
        """Etikettendrucker für Waagen, die an SchichtLohn melden: Aufrufe an die Integration m20_druckbruecke
        in Home Assistant weiterreichen (als Home-Assistant-App direkt über den Supervisor)."""
        import urllib.error
        import urllib.request
        url, token = ha_cfg()
        if not url or not token:
            raise Fehler(503, "Home Assistant ist im Server nicht eingetragen – Etikettendruck geht nur darüber")
        if url == "http://supervisor/core":
            # nicht über den Supervisor-Proxy: dort sieht die Integration keinen Heimnetz-Absender und lehnt ab.
            # Direkt an Home Assistant im internen Netz der Apps (Absender ist dann eine private Adresse).
            url = "http://homeassistant:8123"
        daten = self._rumpf(MAX_JSON) if methode == "POST" else None
        req = urllib.request.Request(url + pfad, data=daten, method=methode,
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        ctx = None
        if url.startswith("https://"):
            import ssl
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        try:
            with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
                code, body, typ = r.status, r.read(), r.headers.get("Content-Type") or "application/json"
        except urllib.error.HTTPError as e:
            code, body, typ = e.code, e.read(), e.headers.get("Content-Type") or "application/json"
        except OSError as e:
            raise Fehler(502, "Home Assistant nicht erreichbar: " + str(getattr(e, "reason", e)))
        return self._senden(code, body, typ)

    def _waage_ui(self, methode, q):
        """Weboberfläche einer Waage durchreichen (/waage-ui/<name>/…), damit sie in der App über https
        eingebettet werden kann. Nur an Waagen, die sich mit IP gemeldet haben – keine beliebigen Adressen."""
        import gzip
        import http.client
        roh = urlparse(self.path)
        m = re.fullmatch(r"/waage-ui/([a-z0-9_]{2,30})(/.*)?", roh.path)
        if not m:
            raise Fehler(404, "Unbekannte Waage")
        pre, rest = m.group(1), m.group(2) or "/"
        # Schlüssel: einmal per ?token=… mitgeben, dann merkt ihn ein Cookie für die Unterseiten der Oberfläche
        keks = ""
        tok = token_aktuell()
        if tok:
            import hmac
            from http.cookies import SimpleCookie
            c = SimpleCookie()
            try:
                c.load(self.headers.get("Cookie") or "")
            except Exception:
                pass
            k = c.get("sl_waage")
            if not self._darf(q) and not (k and hmac.compare_digest(k.value, tok)):
                raise Fehler(401, "Falscher oder fehlender Schlüssel")
            if (q.get("token") or [""])[0]:
                keks = f"sl_waage={tok}; Path=/waage-ui/; HttpOnly; SameSite=Strict"
        if methode not in ("GET", "POST"):
            raise Fehler(405, "Nur GET und POST")
        ip = waage_ip(pre)
        abfrage = "&".join(x for x in roh.query.split("&") if x and not x.startswith("token="))
        ziel = rest + ("?" + abfrage if abfrage else "")
        kopf = {"Accept-Encoding": "identity"}
        for h in ("Content-Type", "Accept"):
            if self.headers.get(h):
                kopf[h] = self.headers.get(h)
        daten = self._rumpf(MAX_BILD) if methode == "POST" else None
        sse = rest == "/api/ereignisse"
        verb = http.client.HTTPConnection(ip, 80, timeout=None if sse else 20)
        try:
            verb.request(methode, ziel, body=daten, headers=kopf)
            antw = verb.getresponse()
        except OSError as e:
            verb.close()
            raise Fehler(502, "Waage nicht erreichbar: " + str(e))
        typ = antw.getheader("Content-Type") or "application/octet-stream"
        if sse:
            # Live-Gewicht: Stück für Stück weiterreichen, bis einer auflegt
            self.send_response(antw.status)
            self.send_header("Content-Type", typ)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            self.close_connection = True
            try:
                while True:
                    stueck = antw.read1(4096)
                    if not stueck:
                        break
                    self.wfile.write(stueck)
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                verb.close()
            return
        try:
            body = antw.read()
        finally:
            verb.close()
        if (antw.getheader("Content-Encoding") or "").lower() == "gzip":
            try:
                body = gzip.decompress(body)
            except OSError:
                pass
        if any(t in typ for t in ("text/html", "javascript", "text/css")):
            basis = self.headers.get("X-Ingress-Path") or ""  # Home Assistant (Ingress)
            body = waage_ui_umschreiben(body, pre, basis if re.fullmatch(r"/[A-Za-z0-9_/.-]*", basis) else "")
        self.send_response(antw.status)
        self.send_header("Content-Type", typ)
        self.send_header("Cache-Control", antw.getheader("Cache-Control") or "no-cache")
        if keks:
            self.send_header("Set-Cookie", keks)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json_rumpf(self):
        try:
            return json.loads(self._rumpf(MAX_JSON).decode("utf-8"))
        except ValueError:
            raise Fehler(400, "Ungültiges JSON")

    def _pfad(self):
        u = urlparse(self.path)
        return u.path.rstrip("/") or "/", parse_qs(u.query)

    def _werke_drucker(self, q):
        """Druckerzugänge (IP, Seriennummer, Zugangscode) für die eigenen Werke, z. B. das Düsenwerk.

        Die Codes gehen sonst nur maskiert raus. Hier bekommt sie nur, wer von einer freigegebenen Werke-Adresse
        anfragt (Einstellung „werke_ips“, Standard 192.168.1.43) oder den Server-Schlüssel mitschickt.
        """
        ip = self.client_address[0] if self.client_address else ""
        if ip.startswith("::ffff:"):
            ip = ip[7:]
        erlaubt_ips = [x.strip() for x in (einstellungen().get("werke_ips") or WERKE_IPS) if str(x).strip()]
        mit_schluessel = bool(token_aktuell()) and self._darf(q)
        if ip not in erlaubt_ips and not mit_schluessel:
            raise Fehler(403, f"Nur für die Werke ({', '.join(erlaubt_ips)}) – Anfrage kam von {ip}")
        aus = []
        for d in einstellungen()["drucker"]:
            if d.get("typ") in ("snapmaker", "repetier"):
                continue
            m = d.get("modell") or drucker_mod.modell_aus_serie(d.get("serial"))
            aus.append({"name": d.get("name") or drucker_mod.MODELL_NAMEN.get(m, "Drucker"), "modell": drucker_mod.MODELL_NAMEN.get(m, m),
                        "seriennummer": str(d.get("serial") or "").upper(), "ip": d.get("ip") or "", "zugangscode": d.get("code") or ""})
        return self._json(200, {"drucker": aus})

    def _darf(self, q):
        tok = token_aktuell()
        if not tok:
            return True
        t = self.headers.get("X-Token") or (q.get("token") or [""])[0]
        a = self.headers.get("Authorization") or ""
        if a.lower().startswith("bearer "):
            t = t or a[7:].strip()
        import hmac
        return hmac.compare_digest(str(t or ""), tok)

    def _datei_bereich(self, pfad, typ):
        """Datei senden, mit Range-Anfragen (das iPhone spielt Videos nur so ab)."""
        groesse = os.path.getsize(pfad)
        a, e = 0, groesse - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                a, e = int(m.group(1)), min(int(m.group(2) or e), e)
            else:
                a = max(0, groesse - int(m.group(2)))
            if a > e:
                self.send_response(416)
                self._cors()
                self.send_header("Content-Range", f"bytes */{groesse}")
                self.end_headers()
                return
        self.send_response(206 if m and (m.group(1) or m.group(2)) else 200)
        self._cors()
        self.send_header("Content-Type", typ)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, max-age=86400")
        if m and (m.group(1) or m.group(2)):
            self.send_header("Content-Range", f"bytes {a}-{e}/{groesse}")
        self.send_header("Content-Length", str(e - a + 1))
        self.end_headers()
        with open(pfad, "rb") as f:
            f.seek(a)
            rest = e - a + 1
            while rest > 0:
                b = f.read(min(rest, 262144))
                if not b:
                    break
                self.wfile.write(b)
                rest -= len(b)

    def _senden(self, code, body, typ, cache="no-cache"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", typ)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _web(self, methode):
        """App und Bibliotheken; → True, wenn beantwortet"""
        roh = urlparse(self.path)
        if methode != "GET":
            return False
        if roh.path == "/app":
            self.send_response(301)
            self.send_header("Location", "/app/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True
        basis = (self.headers.get("X-Ingress-Path") or "").rstrip("/")
        if roh.path == "/app/" or roh.path == "/app/index.html":
            html = web.app_html(WEB, basis)
            if html is None:
                raise Fehler(404, "App fehlt – in SchichtLohn unter Einstellungen → SchichtLohn-Server „App aktualisieren“")
            self._senden(200, html, "text/html; charset=utf-8")
            return True
        if roh.path.startswith("/hersteller/"):
            # Herstellerlogos aus Home Assistant (/config/www/hersteller, nur lesend eingebunden) – damit die App
            # sie auch ohne Home Assistant zeigt (z. B. über Tailscale)
            from urllib.parse import unquote
            name = os.path.basename(unquote(roh.path[len("/hersteller/"):]))
            if re.fullmatch(r"[a-z0-9][a-z0-9-]*\.(png|webp|jpg|svg)", name):
                for d in HERSTELLER_ORDNER:
                    p = os.path.join(d, name)
                    if os.path.isfile(p):
                        with open(p, "rb") as f:
                            self._senden(200, f.read(), web.typ_fuer(p), "max-age=3600")
                        return True
            raise Fehler(404, "Kein Logo")
        if roh.path.startswith("/app/"):
            p = web.app_datei(WEB, roh.path[5:])
            if not p:
                raise Fehler(404, "Unbekannte Datei")
            with open(p, "rb") as f:
                self._senden(200, f.read(), web.typ_fuer(p))
            return True
        art, _, rest = roh.path.lstrip("/").partition("/")
        if art in web.QUELLEN and rest:
            if roh.query:
                rest += "?" + roh.query
            try:
                r = web.vendor(WEB, art, rest)
            except Exception as e:
                raise Fehler(502, "Nicht im Zwischenspeicher und ohne Internet nicht ladbar: " + str(e))
            if not r:
                raise Fehler(404, "Unbekannt")
            body = r[0]
            if basis and any(t in r[1] for t in ("javascript", "css")):
                body = re.sub(rb'(["\'(])/(npm|cdnjs|gfonts|gstatic)/', lambda m: m.group(1) + basis.encode() + b"/" + m.group(2) + b"/", body)
            self._senden(200, body, r[1], "public, max-age=604800")
            return True
        return False

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _route(self, methode):
        pfad, q = self._pfad()
        if pfad in ("/", "/status") and methode == "GET":
            return self._json(200, {"ok": True, "dienst": "schichtlohn-server", "version": VERSION, "datenbank": True,
                                    "etikett": OCR_AN, "lernen": os.path.exists(MERKMAL_MODELL), "filamentdb": fdb_info().get("stand"), "lesemodell": ("standard" if os.environ.get("LESEMODELL") == "standard" or not os.path.exists(os.path.join(MODELLE, "ocr_rec.onnx")) else "genau" if os.environ.get("LESEMODELL") == "genau" else "auto (Foto schnell, Ausschnitt genau)"), "token": bool(token_aktuell()), "token_quelle": "umgebung" if TOKEN_UMGEBUNG else ("app" if token_aktuell() else ""), "zugang": self._darf(q), "app": web.app_info(WEB).get("vorhanden", False), "drucker": len(BAMBU.drucker), "ha_app": HA_APP})
        if pfad == "/lesen" and methode == "POST":
            t0 = time.time()
            print(f"Foto empfangen ({self.headers.get('Content-Length') or self.headers.get('Transfer-Encoding') or '?'} Byte) …", flush=True)
            daten = self._rumpf(MAX_BILD)
            try:
                r = bild_lesen(daten, ausschnitt=(q.get("ausschnitt") or ["0"])[0] == "1")
            except Exception as e:
                raise Fehler(400, "Das Bild ließ sich nicht auswerten: " + str(e))
            r["ms"] = int((time.time() - t0) * 1000)
            return self._json(200, r)
        if pfad == "/mcp" or pfad.startswith("/mcp/"):
            return self._mcp(methode, pfad, q)
        if pfad.startswith("/spoolman/api/v1"):
            return self._spoolman(methode, pfad, q)
        if pfad == "/filamentdb.json" and methode == "GET":
            return self._datei(fdb_pfad(), "application/json; charset=utf-8")
        if pfad == "/waage-ui" or pfad.startswith("/waage-ui/"):
            return self._waage_ui(methode, q)
        if self._web(methode):
            return
        if pfad == "/api" and methode == "GET":
            return self._json(200, {"message": "API running."})
        if not pfad.startswith("/api/"):
            raise Fehler(404, "Unbekannter Pfad")
        if not self._darf(q):
            raise Fehler(401, "Falscher oder fehlender Schlüssel")
        teile = [unquote(x) for x in pfad.split("/")[2:]]
        if teile == ["werke", "drucker"] and methode == "GET":
            return self._werke_drucker(q)
        if teile and teile[0] == "m20_druckbruecke":
            return self._druckbruecke(methode, pfad)
        if teile and teile[0] == "waagen_update" and methode == "GET":
            return self._waagen_update(teile[1:])
        if teile and teile[0] == "radar":
            return self._radar(methode, teile[1:], q)
        if teile == ["leerspulen"] and methode in ("GET", "POST"):
            # POST ohne Inhalt liefert nur die Liste (die Waage schickt alles als POST), mit {"neu": {name, g}} wird gespeichert
            b = {}
            if methode == "POST":
                try:
                    b = self._json_rumpf() or {}
                except Fehler:
                    b = {}
            if isinstance(b, dict) and isinstance(b.get("neu"), dict):
                leerspule_merken(b["neu"].get("name"), b["neu"].get("g"))
            if isinstance(b, dict) and isinstance(b.get("tag"), dict):
                leerspule_tag_merken(b["tag"].get("uid"), b["tag"].get("name"))
            # Spulenart für helle Bambu-Spulen aus den App-Einstellungen, damit die Waage dieselbe Spule zeichnet
            try:
                cfg = daten_lesen("cfg")[0] or {}
            except Exception:
                cfg = {}
            sb = cfg.get("spuleBambu") if isinstance(cfg, dict) else ""
            return self._json(200, {"leerspulen": leerspulen_liste(), "je_tag": leerspulen_je_tag(),
                                    "spule_bambu": sb if isinstance(sb, str) and re.fullmatch(r"[a-z_]{3,20}", sb) else ""})
        if teile == ["einkauf_merken"] and methode == "POST":
            # Von der Waage: Sorte auf die Einkaufsliste setzen ({"uid", "an": true}) oder wieder davon nehmen ("an": false)
            b = self._json_rumpf() or {}
            uid = str(b.get("uid") or "") if isinstance(b, dict) else ""
            if not uid or not any(i["uid"] == uid for i in liste_lesen(ENT)):
                raise Fehler(404, "Sorte nicht gefunden")
            ek = daten_lesen("einkauf")[0]
            ek = ek if isinstance(ek, dict) else {}
            mark, aus = (ek.get("mark") if isinstance(ek.get("mark"), dict) else {}), (ek.get("aus") if isinstance(ek.get("aus"), dict) else {})
            an = b.get("an", True) is not False
            if an:
                mark[uid] = 1
                aus.pop(uid, None)
            else:
                mark.pop(uid, None)
            ek.update({"mark": mark, "aus": aus})
            daten_schreiben("einkauf", ek, "waage")
            return self._json(200, {"ok": True, "text": "Auf die Einkaufsliste gesetzt" if an else "Von der Einkaufsliste genommen"})
        if teile == ["bambu_chip"] and methode == "POST":
            b = self._json_rumpf() or {}
            if not isinstance(b, dict):
                raise Fehler(400, "JSON-Objekt erwartet")
            return self._json(200, bambu_chip_anlegen(b))
        if teile == ["repetier", "kachel"] and methode == "GET":
            ip = self.client_address[0] if self.client_address else ""
            ip = ip[7:] if ip.startswith("::ffff:") else ip
            return self._json(200, repetier_kachel(ip, (q.get("drucker") or [""])[0], (q.get("profil") or [""])[0]))
        if teile == ["repetier", "sorten"] and methode == "GET":
            return self._json(200, {"sorten": repetier_sorten()})
        if teile == ["rollen"] and methode == "GET":
            return self._json(200, {"rollen": rollen_liste()})
        if teile == ["nachbuchen"] and methode == "POST":
            # Fehlbuchung rückgängig machen: g Gramm wieder zum Bestand einer Sorte addieren (auf die angebrochenen Reste)
            b = self._json_rumpf()
            return self._json(200, zurueckbuchen(str(b.get("uid") or ""), b.get("g"), b.get("grund"), b.get("ref")))
        if teile == ["rolle", "vergessen"] and methode == "POST":
            b = self._json_rumpf()
            x = geparkt_nehmen(str(b.get("uid") or ""), str(b.get("id") or ""))
            return self._json(200, {"ok": bool(x)})
        if teile == ["rolle"] and methode == "POST":
            b = self._json_rumpf()
            dr, ort, aktion = str(b.get("drucker") or ""), str(b.get("ort") or ""), str(b.get("aktion") or "")
            if aktion not in ("voll", "gramm", "entfernen", "geparkt") or not dr or not ort:
                raise Fehler(400, "drucker, ort und aktion (voll, gramm, entfernen, geparkt) fehlen")
            ziel = next((r for r in rollen_liste() if r["drucker"] == dr and r["ort"] == ort), None)
            if not ziel or not ziel.get("uid"):
                raise Fehler(404, "Diesem Fach ist keine Sorte mit Bestand zugeordnet – erst in SchichtLohn zuordnen")
            wahl = str(b.get("uid") or "")
            if wahl and wahl != ziel["uid"]:  # andere passende Sorte gewählt (z. B. die 2-kg-Rolle statt der 1-kg-Rolle)
                if not any(a["uid"] == wahl for a in ziel.get("alternativen") or []):
                    raise Fehler(400, "Diese Sorte passt nicht zum Fach (Bambu-ID oder Farbe)")
                ziel = dict(ziel, uid=wahl)
            it = next(i for i in liste_lesen(ENT) if i["uid"] == ziel["uid"])
            d = _desc(it)
            if aktion == "geparkt":  # eine gemerkte (herausgenommene) Rolle steckt jetzt hier
                x = geparkt_nehmen(it["uid"], str(b.get("id") or ""))
                if not x:
                    raise Fehler(404, "Diese Rolle ist nicht mehr gemerkt")
                aktion, g, b = "gramm", float(x["g"]), dict(b, quelle="umgesteckt von " + str(x.get("von") or ""))
            elif aktion == "gramm":
                try:
                    g = float(str(b.get("g")).replace(",", "."))
                except (TypeError, ValueError):
                    raise Fehler(400, "g muss eine Zahl sein")
                if not 0 <= g <= 20000:
                    raise Fehler(400, "g zwischen 0 und 20000")
            else:
                g = None
            neu = rolle_setzen(d, dr, ort, aktion, g, str(b.get("quelle") or ""))
            # Fach ist jetzt dieser Sorte zugeordnet: bei anderen Sorten den Eintrag für dieses Fach entfernen
            key = fach_key(dr, ort)
            for i2 in liste_lesen(ENT):
                if i2["uid"] == it["uid"]:
                    continue
                d2 = _desc(i2)
                if isinstance(d2.get("faecher"), dict) and key in d2["faecher"]:
                    d2 = dict(d2, faecher={k: v for k, v in d2["faecher"].items() if k != key})
                    liste_aendern(ENT, "update_item", {"item": i2["uid"], "description": json.dumps(d2, ensure_ascii=False)})
            liste_aendern(ENT, "update_item", {"item": it["uid"], "description": json.dumps(neu, ensure_ascii=False)})
            return self._json(200, {"ok": True, "sorte": it["summary"], "rolle": (neu.get("faecher") or {}).get(key), "bestand_g": abbuchen_rechnen(neu, 0)[1]})
        if teile == ["zugang"] and methode == "GET":
            w, _ = daten_lesen(ZUGANG_KEY)
            tok = token_aktuell()
            return self._json(200, {"quelle": "umgebung" if TOKEN_UMGEBUNG else ("app" if tok else ""), "aktiv": bool(tok),
                                    "seit": (w or {}).get("seit") if isinstance(w, dict) and not TOKEN_UMGEBUNG and tok else None,
                                    "maske": (tok[:4] + "-••••-••••-••••") if tok and not TOKEN_UMGEBUNG else "",
                                    "token": tok if tok and not TOKEN_UMGEBUNG and (q.get("voll") or [""])[0] == "1" else None})
        if teile == ["zugang"] and methode == "POST":
            if TOKEN_UMGEBUNG:
                raise Fehler(409, "Der Schlüssel ist in der Konfiguration eingetragen (Home Assistant: Feld token, sonst TOKEN in docker-compose) und wird dort geändert")
            b = self._json_rumpf()
            aktion = b.get("aktion")
            if aktion == "erzeugen":
                neu = zugang_erzeugen()
            elif aktion == "setzen":
                neu = str(b.get("token") or "").strip()
                if len(neu) < 8 or len(neu) > 200 or not re.fullmatch(r"[\w.\-~+=]+", neu):
                    raise Fehler(400, "Der Schlüssel braucht mindestens 8 Zeichen (Buchstaben, Ziffern, - . _ ~ + =)")
            elif aktion == "aus":
                neu = ""
            else:
                raise Fehler(400, "aktion: erzeugen, setzen oder aus")
            zugang_setzen(neu)
            print("Zugang: Schlüssel " + ("geändert" if neu else "ausgeschaltet"), flush=True)
            return self._json(200, {"ok": True, "aktiv": bool(neu), "token": neu or None})
        if teile == ["mcp"] and methode in ("GET", "POST"):
            neu = methode == "POST" and bool(self._json_rumpf().get("neu"))
            return self._json(200, {"pfad": "/mcp/" + mcp_schluessel(neu), "neu": neu,
                                    "werkzeuge": [w[0] for w in mcp_mod.WERKZEUGE]})
        if teile[0] == "listen" and len(teile) == 2:
            name = teile[1]
            if methode == "GET":
                return self._json(200, {"items": liste_lesen(name), "rev": rev(name)})
            if methode == "POST":
                b = self._json_rumpf()
                try:
                    return self._json(200, liste_aendern(name, b.get("service"), b.get("data") or {}))
                except KeyError as e:
                    raise Fehler(404, str(e).strip("'"))
                except ValueError as e:
                    raise Fehler(400, str(e))
            if methode == "PUT":
                b = self._json_rumpf()
                if not isinstance(b.get("items"), list):
                    raise Fehler(400, "items fehlt")
                erzwingen = bool(b.get("erzwingen"))
                if erzwingen and ersetzen_gefaehrlich(ersetzen_schutz(name, len(b["items"])), len(b["items"])):
                    schutz_sicherung()  # vor einem bestätigten großen Ersetzen immer erst sichern
                return self._json(200, liste_ersetzen(name, b["items"], erzwingen))
        if teile[0] == "produktbild" and len(teile) == 1:
            # Vorschaubild für eine Rechnungsposition (Amazon/AliExpress über die Artikel-ID, Bambu über den Namen)
            g = lambda x: (q.get(x) or [""])[0][:300]
            if methode == "GET":
                bild = BILDER.holen(g("quelle"), g("id"), g("n"), g("v"))
                if not bild:
                    return self._senden(404, b"", "image/jpeg", "private, max-age=3600")
                return self._senden(200, bild, "image/jpeg", "private, max-age=2592000")
            if methode == "PUT":
                b = self._json_rumpf()
                try:
                    bild = BILDER.eigenes(str(b.get("quelle") or ""), str(b.get("id") or ""), str(b.get("n") or ""),
                                          str(b.get("v") or ""), b.get("url"))
                except ValueError as e:
                    raise Fehler(400, str(e))
                return self._json(200, {"ok": True, "bild": bool(bild)})
        if teile[0] == "daten" and len(teile) == 2:
            k = teile[1]
            if k.startswith("_"):
                raise Fehler(403, "Geschützter Schlüssel")
            if methode == "GET":
                w, t = daten_lesen(k)
                if t is None:
                    return self._json(404, {"fehler": "Nicht vorhanden"})
                return self._json(200, {"wert": w, "geaendert": t, "rev": rev("daten:" + k)})
            if methode == "PUT":
                b = self._json_rumpf()
                return self._json(200, {"rev": daten_schreiben(k, b.get("wert"), str(b.get("quelle") or ""))})
        if teile == ["abdruck"] and methode == "POST":
            b = self._json_rumpf()
            if not b.get("uid") or not b.get("vid"):
                raise Fehler(400, "uid und vid fehlen")
            return self._json(200, abdruck_speichern(str(b["uid"]), str(b["vid"])))
        if teile == ["bambushop"] and methode == "GET":
            w, _ = daten_lesen(BAMBUSHOP_KEY)
            return self._json(200, dict(w if isinstance(w, dict) else {"produkte": []}, laeuft=_bambushop_lock.locked()))
        if teile == ["bambushop", "aktualisieren"] and methode == "POST":
            threading.Thread(target=bambushop_holen, daemon=True).start()
            return self._json(200, {"laeuft": True})
        if teile == ["rechnungen", "abholen"]:
            if methode == "POST":
                return self._json(200, rechnungen_abholen())
            w, _ = daten_lesen(RECHNUNG_STAND_KEY)
            return self._json(200, w or {})
        if teile == ["filamentdb"] and methode == "GET":
            return self._json(200, dict(fdb_info(), auto=AUTO))
        if teile == ["filamentdb", "aktualisieren"] and methode == "POST":
            return self._json(200, fdb_aktualisieren())
        if teile == ["werte_ergaenzen"] and methode == "POST":
            b = self._json_rumpf() if int(self.headers.get("Content-Length") or 0) else {}
            return self._json(200, werte_ergaenzen(bool(b.get("vorschau")), bool(b.get("neu_laden"))))
        if teile == ["sorten"] and methode == "GET":
            return self._json(200, {"sorten": sorten()})
        if teile == ["sicherung"] and methode == "GET":
            return self._json(200, sicherung())
        if teile == ["lagerzugang"] and methode == "GET":
            st = zugang_stand()
            return self._json(200, {"seit": st.get("seit"), "laeufe": st.get("laeufe") or [], "auto": einstellungen().get("zugang_auto", True)})
        if teile == ["abgleich"] and methode == "GET":
            # Rechnungen ↔ Lager: was gekauft wurde, aber nicht (mehr) im Lager steht
            return self._json(200, abgleich_offen())
        if teile == ["abgleich"] and methode == "POST":
            b = self._json_rumpf() or {}
            try:
                return self._json(200, {"ok": True, "text": abgleich_aktion(str(b.get("key") or ""), str(b.get("aktion") or ""))})
            except ValueError as e:
                raise Fehler(400, str(e))
            except KeyError as e:
                raise Fehler(404, str(e).strip("'"))
        if teile == ["lagerzugang", "abgleich"] and methode == "POST":
            b = self._json_rumpf()
            q = b.get("quelle")
            if q and q not in RECHNUNG_QUELLEN_ALLE:
                raise Fehler(400, "Unbekannte Quelle")
            if not b.get("probe", True):
                SICHERUNGEN.jetzt("vor_rechnungsimport")  # vorher sichern – zurückspielbar unter Einstellungen
            erg = zugang(quelle=q, nur_fehlende=bool(b.get("nur_fehlende")), probe=bool(b.get("probe", True)),
                         ab=b.get("ab") or None, ohne=b.get("ohne") or None)
            erg.pop("_bestellungen", None)
            return self._json(200, erg)
        if teile == ["fehler"] and methode == "GET":
            return self._json(200, {"fehler": fehler_liste()})
        if teile == ["fehler", "leeren"] and methode == "POST":
            fehler_leeren()
            return self._json(200, {"ok": True})
        if teile == ["sicherungen"] and methode == "GET":
            return self._json(200, dict(SICHERUNGEN.stand, ordner_nas=bool(SICHERUNGEN.ordner), liste=SICHERUNGEN.liste()))
        if teile == ["sicherungen", "jetzt"] and methode == "POST":
            try:
                return self._json(200, SICHERUNGEN.jetzt("hand"))
            except Exception as e:
                raise Fehler(500, "Sicherung fehlgeschlagen: " + str(e))
        if teile == ["sicherungen", "zurueck"] and methode == "POST":
            b = self._json_rumpf()
            try:
                return self._json(200, sicherung_zurueckspielen(str(b.get("name") or "")))
            except ValueError as e:
                raise Fehler(400, str(e))
        if teile == ["ereignisse"] and methode == "GET":
            return self._sse()
        # --- wie Home Assistant (für die Waage und die Lager-Ansicht)
        if teile[0] == "services" and len(teile) == 3 and methode == "POST":
            b = self._json_rumpf() if int(self.headers.get("Content-Length") or 0) else {}
            try:
                return self._json(200, ha_dienst(teile[1], teile[2], b))
            except KeyError as e:
                raise Fehler(404, str(e).strip("'"))
            except ValueError as e:
                raise Fehler(400, str(e))
        if teile[0] == "states":
            if len(teile) == 1 and methode == "GET":
                return self._json(200, zustaende_liste())
            if len(teile) == 2 and methode == "GET":
                z = next((z for z in zustaende_liste() if z["entity_id"] == teile[1]), None)
                if not z:
                    raise Fehler(404, "Entity not found.")
                return self._json(200, z)
            if len(teile) == 2 and methode == "POST":
                b = self._json_rumpf()
                z = zustand_setzen(teile[1], str(b.get("state", "")), b.get("attributes") or {}, "api")
                if all(ha_cfg()):
                    im_hintergrund(ha_anfrage, "/api/states/" + teile[1], b)
                return self._json(201, z)
        if teile[0] == "events" and len(teile) == 2 and methode == "POST":
            b = self._json_rumpf() if int(self.headers.get("Content-Length") or 0) else {}
            melden({"typ": "ereignis", "name": teile[1], "daten": b})
            if all(ha_cfg()):
                im_hintergrund(ha_anfrage, "/api/events/" + teile[1], b)
            return self._json(200, {"message": f"Event {teile[1]} fired."})
        if teile == ["template"] and methode == "POST":
            t = str(self._json_rumpf().get("template") or "")
            if "_ams_" in t and "states.sensor" in t and (BAMBU.drucker or not all(ha_cfg())):
                return self._senden(200, json.dumps(ams_vorlage(), ensure_ascii=False), "text/plain; charset=utf-8", "no-store")
            if all(ha_cfg()):
                return self._senden(200, ha_anfrage("/api/template", {"template": t}, roh=True), "text/plain; charset=utf-8", "no-store")
            raise Fehler(400, "Vorlagen gehen nur mit eingetragenem Home Assistant")
        # --- Einstellungen, Drucker, App
        if teile == ["studio_profile"] and methode == "GET":
            c = einstellungen()["cloud"]
            if not c.get("token"):
                raise Fehler(409, "Erst unter Bambu-Cloud anmelden")
            neu = "neu=1" in (urllib.parse.urlsplit(self.path).query or "")
            try:
                return self._json(200, {"profile": bambu_fm.studio_profile(c, neu)})
            except bambu_fm.CloudFehler as e:
                raise Fehler(502, str(e))
        if teile == ["bambu_fm"]:
            if methode == "POST":
                b = self._json_rumpf() if int(self.headers.get("Content-Length") or 0) else {}
                m = b.get("modus")
                if m in ("aus", "ams", "lager"):
                    e = einstellungen()
                    alt = e.get("bambu_fm", "aus")
                    e["bambu_fm"] = m
                    daten_schreiben(EINST_KEY, e)
                    if m == "aus" and alt != "aus":
                        im_hintergrund(bambu_fm_lauf, "aus")  # eigene Einträge wieder entfernen
                    elif m != "aus":
                        im_hintergrund(bambu_fm_lauf)
                elif b.get("jetzt") and einstellungen().get("bambu_fm", "aus") != "aus":
                    if b.get("force"):  # alle Fach-Bindungen neu schreiben
                        st, _ = daten_lesen(BFM_KEY)
                        if isinstance(st, dict):
                            for v in st.values():
                                if isinstance(v, dict):
                                    v.pop("bind", None)
                            daten_schreiben(BFM_KEY, st)
                    im_hintergrund(bambu_fm_lauf)
            return self._json(200, dict(BFM, modus=einstellungen().get("bambu_fm", "aus"), angemeldet=bool(einstellungen()["cloud"].get("token"))))
        if teile == ["einstellungen"]:
            if methode == "GET":
                return self._json(200, einstellungen_maskiert())
            if methode == "PUT":
                return self._json(200, einstellungen_setzen(self._json_rumpf()))
        if teile == ["preise"] and methode == "GET":
            w, _ = daten_lesen(PREISE_KEY)
            return self._json(200, dict(w if isinstance(w, dict) else {}, laeuft=PREISE_STAND["laeuft"]))
        if teile == ["update"]:
            if methode == "GET":
                antw = dict(aktualisieren_mod.pruefen(), version=VERSION, jetzt=time.time(), **UPDATE_STAND)
                if q.get("v"):  # ist die neue Version schon fertig gebaut? (sonst zeigt die App das Update noch nicht an)
                    antw["bereit"] = aktualisieren_mod.bereit(q["v"][0])
                return self._json(200, antw)
            if methode == "POST":
                if UPDATE_STAND["laeuft"]:
                    return self._json(200, dict(UPDATE_STAND, ok=True))
                if not aktualisieren_mod.pruefen().get("moeglich"):
                    return self._json(409, {"ok": False, "fehler": "Selbst-Update geht nur, wenn der Docker-Socket eingebunden ist"})
                im_hintergrund(update_starten)
                return self._json(200, {"ok": True, "laeuft": True})
        if teile == ["preise", "suche"] and methode == "GET":
            cfg = einstellungen().get("preise") or {}
            an = [k for k, f in (("ebay", ("id", "secret")), ("ali", ("key", "secret"))) if all((cfg.get(k) or {}).get(x) for x in f)]
            erg = preise_mod.suchen(cfg, (q.get("q") or [""])[0], zubehoer=(q.get("art") or [""])[0] == "zubehoer") if an else {"ebay": [], "ali": [], "fehler": []}
            return self._json(200, dict(erg, dienste=an))
        if teile == ["preise", "protokoll"] and methode == "GET":
            w, _ = daten_lesen(PROTOKOLL_KEY)
            return self._json(200, {"laeufe": w if isinstance(w, list) else []})
        if teile == ["preise", "abrufen"] and methode == "POST":
            im_hintergrund(preise_abrufen, "von Hand")
            return self._json(200, {"ok": True, "laeuft": True})
        if teile == ["nfc_auftrag"]:
            if methode == "GET":
                with _nfc_auftrag_lock:
                    return self._json(200, _nfc_status())
            if methode == "POST":
                b = self._json_rumpf()
                if b.get("abbrechen"):
                    return self._json(200, nfc_auftrag_abbrechen())
                return self._json(200, nfc_auftrag_neu(str(b.get("sorte") or ""), b.get("url"), b.get("waage") or ""))
        if teile[0] == "nfc_auftrag" and len(teile) == 2 and methode == "POST":
            b = self._json_rumpf() if int(self.headers.get("Content-Length") or 0) else {}
            return self._json(200, nfc_auftrag_abholen(teile[1], str(b.get("l") or ""), str(b.get("r") or "")))
        if teile[0] == "nfc_auftrag" and len(teile) == 3 and teile[2] == "ergebnis" and methode == "POST":
            b = self._json_rumpf()
            return self._json(200, nfc_auftrag_ergebnis(teile[1], b.get("uid"), bool(b.get("ok")), b.get("fehler")))
        if teile[0] == "waagen" and len(teile) == 3:
            return self._json(200, waage_einstellen(teile[1], teile[2], methode, self._json_rumpf() if methode == "POST" else None))
        if teile[0] == "waage" and len(teile) == 2:
            return self._json(200, waage_weiter(teile[1], methode, self._json_rumpf() if methode == "POST" else None))
        if teile == ["telegram", "chat"] and methode == "POST":
            b = self._json_rumpf() if int(self.headers.get("Content-Length") or 0) else {}
            if b.get("token") and b["token"] != MASKE:
                einstellungen_setzen({"telegram": {"token": re.sub(r"\s+", "", str(b["token"]))}})
            gefunden = telegram_chat_finden()
            einstellungen_setzen({"telegram": {"chat": gefunden["chat"], "chat_name": gefunden["name"]}})
            return self._json(200, gefunden)
        if teile == ["absturz"]:
            # Absturz-Wächter der App: Browser hat die Seite wegen Speicher neu geladen – Bericht ins Protokoll, die letzten 10 aufheben
            alt, _ = daten_lesen("absturz")
            alt = alt if isinstance(alt, list) else []
            if methode == "GET":
                return self._json(200, alt)
            b = self._json_rumpf() if int(self.headers.get("Content-Length") or 0) else {}
            b = b if isinstance(b, dict) else {}
            b["zeit"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            kurz = {k: b.get(k) for k in ("tab", "sek", "serie", "img", "knoten", "takte", "abrufe", "abrufeGesamt", "bilder", "live", "zst", "hass", "lager", "verbrauch", "ls", "mb")}
            print("App neu geladen (Absturz-Wächter): " + json.dumps(kurz, ensure_ascii=False), flush=True)
            for p in (b.get("verlauf") or [])[-18:]:
                if isinstance(p, dict):
                    print("  Verlauf: " + json.dumps(p, ensure_ascii=False), flush=True)
            daten_schreiben("absturz", (alt + [b])[-10:])
            return self._json(200, {"ok": True})
        if teile == ["telegram", "test"] and methode == "POST":
            # Mit Kamerabild des ersten Druckers, den Home Assistant kennt – so sieht man gleich, ob Bilder ankommen
            foto = next((f for f in (kamera_foto(pre) for pre in list(HA_DRUCKER)[:3]) if f), None)
            if not telegram_senden("SchichtLohn – Test", "Telegram-Meldungen funktionieren. Jede Schicht zählt."
                                   + (" Das Bild kommt aus der Druckerkamera." if foto else ""), "", foto):
                raise Fehler(400, "Telegram ist noch nicht vollständig eingerichtet (Token und Chat fehlen)")
            return self._json(200, {"ok": True})
        if teile == ["druck", "vorschau"] and methode == "GET":
            return self._json(200, druck_vorschau((q.get("pre") or [""])[0]))
        if teile == ["modelbrowser", "datei"] and methode == "GET":
            # 3MF aus dem ModelBrowser für den Rechner holen – nur dessen Kurzzeit-Freigabelinks (/f/…)
            pf = (q.get("pfad") or [""])[0]
            if not re.match(r"^/f/\d+/[0-9a-f]{32}/[^?#]+$", pf):
                raise Fehler(400, "Ungültiger ModelBrowser-Link")
            mb = os.environ.get("MODELBROWSER_URL", "http://192.168.1.43:8091").rstrip("/")
            import urllib.request
            import urllib.error
            try:
                with urllib.request.urlopen(mb + pf, timeout=120) as r:
                    roh = r.read(400 * 1024 * 1024)
            except urllib.error.HTTPError as ex:
                raise Fehler(502, "ModelBrowser: " + ("Link abgelaufen" if ex.code == 403 else str(ex)))
            except Exception as ex:
                raise Fehler(502, "ModelBrowser nicht erreichbar: " + str(ex))
            return self._senden(200, roh, "application/octet-stream", "no-store")
        if len(teile) == 3 and teile[0] == "live3d" and teile[2] == "farbe" and methode == "POST":
            # Farbe eines Filaments in der 3D-Ansicht: {"i": 0, "farbe": "#rrggbb"} – ohne farbe wieder die echte
            b = self._json_rumpf()
            i, farbe = (b.get("i"), str(b.get("farbe") or "").lower()) if isinstance(b, dict) else (None, "")
            if not isinstance(i, int) or not 0 <= i < 64 or (farbe and not re.fullmatch(r"#[0-9a-f]{6}", farbe)):
                raise Fehler(400, "i und farbe (#rrggbb) erwartet")
            dr = eigener_drucker(teile[1])
            if not dr or not dr.live_farbe(i, farbe):
                raise Fehler(409, "Es läuft gerade kein Druck")
            return self._json(200, {"ok": True, "filamente": live3d.filamente(dr, live3d_lager(dr))})
        if len(teile) == 3 and teile[0] == "live3d" and teile[2] == "kamera" and methode == "POST":
            # Kamera + Umriss: eingemessene Kamera je Drucker merken
            b = self._json_rumpf()
            p, dr = live3d.kamera_pruefen(b.get("p") if isinstance(b, dict) else None), eigener_drucker(teile[1])
            if not dr:
                raise Fehler(404, "Drucker unbekannt")
            if not p:
                raise Fehler(400, "Kamerawerte unvollständig")
            live3d_kamera_merken(dr.serial, p)
            return self._json(200, {"ok": True})
        if len(teile) == 3 and teile[0] == "live3d" and teile[2] == "einmessen" and methode == "POST":
            # Kamera + Umriss: von selbst einmessen, läuft rund eine Minute im Hintergrund
            return self._json(200, live3d_einmessen(eigener_drucker(teile[1])))
        if len(teile) in (2, 3) and teile[0] == "live3d" and methode == "GET":
            dr = eigener_drucker(teile[1])
            if not dr or getattr(dr, "snapmaker", False):
                return self._json(200, {"da": False, "grund": "Die 3D-Ansicht gibt es nur für Bambu-Drucker, die SchichtLohn selbst verbindet"})
            if len(teile) == 2:
                live3d_nachmessen(dr)
                return self._json(200, live3d.stand(dr, drucker_mod.LAUFEND, drucker_mod.modell_von(dr.d), lager=live3d_lager(dr),
                                                     kamera=(daten_lesen("_live3d_kamera")[0] or {}).get(dr.serial)))
            if teile[2] != "bahnen":
                raise Fehler(404, "Pfad unbekannt")
            roh = live3d.paket(dr)
            if roh is None:
                raise Fehler(404, "Noch keine Bahnen gelesen")
            return self._senden(200, roh, "application/octet-stream", "no-store")
        if teile == ["druck", "vorschaubild"] and methode == "GET":
            r = druck_vorschau((q.get("pre") or [""])[0], nur_bild=True)
            if not r:
                return self._senden(404, b"", "image/png", "no-store")
            return self._senden(200, r[0], r[1], "private, max-age=86400")
        if teile == ["alexa", "personen"]:
            try:
                st = ha_anfrage("/api/states", timeout=10) or []
            except Exception as ex:
                return self._json(200, {"personen": [], "fehler": str(ex)})
            pers = [{"id": x["entity_id"], "name": (x.get("attributes") or {}).get("friendly_name") or x["entity_id"], "state": x.get("state")}
                    for x in st if str(x.get("entity_id", "")).startswith("person.")]
            return self._json(200, {"personen": sorted(pers, key=lambda x: x["name"].lower()), "daheim": jemand_daheim()})
        if teile == ["alexa", "probe"] and methode == "POST":
            b = self._json_rumpf() if int(self.headers.get("Content-Length") or 0) else {}
            art = str((b or {}).get("art") or "fertig")
            if art not in ALEXA_TEXTE:
                raise Fehler(400, "unbekannte Ansage")
            dr = next((d for d in eigene_drucker() if str(d.p.get("gcode_state") or "").upper() in drucker_mod.LAUFEND), None)
            if dr is not None:
                name = dr.d.get("name") or drucker_mod.MODELL_NAMEN.get(dr.d.get("modell") or "", dr.serial)
                werte = alexa_werte(name, dr.p.get("subtask_name"), drucker_mod._int(dr.p.get("mc_percent"), 0), dr.p)
            else:
                werte = alexa_werte("H2S", "Probedruck", 50, {"mc_remaining_time": 83})
            text = alexa_text(art, werte)
            ok, grund = alexa_sagen(text, probe=True)
            return self._json(200, {"ok": ok, "text": text, "grund": grund})
        if teile == ["whatsapp", "test"] and methode == "POST":
            b = self._json_rumpf() if int(self.headers.get("Content-Length") or 0) else {}
            if isinstance(b, dict) and (b.get("url") or b.get("schluessel")):
                einstellungen_setzen({"whatsapp": {k: str(b[k]).strip() for k in ("url", "schluessel") if b.get(k)}})
            foto = next((f for f in (kamera_foto(pre) for pre in list(HA_DRUCKER)[:3]) if f), None)
            if not whatsapp_senden("SchichtLohn – Test", "WhatsApp-Meldungen über das Meldewerk funktionieren. Jede Schicht zählt."
                                   + (" Das Bild kommt aus der Druckerkamera." if foto else ""), "", foto):
                raise Fehler(400, "WhatsApp ist noch nicht eingerichtet (Adresse und Schlüssel vom Meldewerk fehlen)")
            return self._json(200, {"ok": True})
        if teile == ["ha", "notify", "test"] and methode == "POST":
            if not all(ha_cfg()):
                raise Fehler(503, "Home Assistant ist im Server nicht verbunden")
            roh = einstellungen()["ha"].get("notify") or ""
            ziele = ha_notify_ziele(roh)
            titel, text = "SchichtLohn – Test", "Benachrichtigungen funktionieren. Jede Schicht zählt."
            ok, fehler = [], []
            if not ziele:
                ha_anfrage("/api/services/persistent_notification/create",
                           {"title": titel, "message": text, "notification_id": "schichtlohn_test"})
                return self._json(200, {"ok": ["Home Assistant (Mitteilungen)"], "fehler": []})
            for ziel in ziele:
                try:
                    ha_anfrage("/api/services/notify/" + ziel[7:], {"title": titel, "message": text})
                    ok.append(ziel)
                except Exception as ex:
                    fehler.append({"ziel": ziel, "fehler": str(ex)})
            return self._json(200, {"ok": ok, "fehler": fehler})
        if teile == ["ha", "notify"] and methode == "GET":
            if not all(ha_cfg()):
                return self._json(200, {"dienste": [], "verbunden": False})
            try:
                dienste = []
                for d in ha_anfrage("/api/services") or []:
                    if d.get("domain") == "notify":
                        for name in (d.get("services") or {}):
                            if name.startswith("mobile_app_"):
                                n = name[11:].replace("_", " ").title()
                                for alt, neu in (("Iphone", "iPhone"), ("Ipad", "iPad"), ("Macbook", "MacBook"), (" Von ", " von ")):
                                    n = n.replace(alt, neu)
                                dienste.append({"id": "notify." + name, "name": n})
                return self._json(200, {"dienste": sorted(dienste, key=lambda x: x["name"]), "verbunden": True})
            except Exception as ex:
                return self._json(200, {"dienste": [], "verbunden": False, "fehler": str(ex)})
        if teile == ["faecher", "ha_ids"] and methode == "POST":
            return self._json(200, ha_ids_uebernehmen(erzwingen=True) or {"fehler": "Home Assistant nicht erreichbar"})
        if teile == ["faecher"] and methode == "GET":
            # alle AMS-Fächer mit Prüfergebnis gegen das Lager (ohne Meldung)
            out = []
            for eid, f in sorted(faecher_sammeln().items()):
                erg = fach_pruefen(eid, f, melden_=False)
                out.append({"entity_id": eid, "drucker": f["drucker"], "ort": fach_ort(eid), "name": f["name"],
                            "filament_id": f["fid"], "farbe": f["col"], **erg})
            return self._json(200, {"faecher": out, "meldung_an": einstellungen().get("fach_meldung", True)})
        if teile == ["drucke"] and methode == "GET":
            w, _ = daten_lesen(DRUCKE_KEY)
            sp, _ = daten_lesen(SPEICHER_KEY)
            return self._json(200, {"drucke": w if isinstance(w, list) else [], "speicher": sp if isinstance(sp, dict) else {},
                                    "laeuft": SPEICHER_STAND["laeuft"], "archiv": archiv_info()})
        if teile == ["drucke", "verpasst"] and methode == "GET":
            seit = float((q.get("seit") or [0])[0] or 0) or time.time() - 7 * 86400
            return self._json(200, {"drucke": verpasste_drucke(seit)})
        if teile == ["drucke", "nachbuchen"] and methode == "POST":
            b = self._json_rumpf()
            return self._json(200, drucke_nachbuchen(b.get("ids") or [], float(b.get("seit") or 0) or time.time() - 14 * 86400))
        if teile == ["drucke", "import"] and methode == "POST":
            # Drucke aus einer anderen App übernehmen (z. B. Spooly): gleiche id ersetzt, sonst dazu
            b = self._json_rumpf()
            neu = [x for x in (b.get("drucke") or []) if isinstance(x, dict) and x.get("id")]
            return self._json(200, drucke_importieren(neu))
        if teile == ["platte"] and methode == "GET":
            return self._json(200, platte_stand())
        if len(teile) == 2 and teile[0] == "platte" and teile[1] in ("merken", "pruefen", "loeschen") and methode == "POST":
            b = self._json_rumpf()
            pre = re.sub(r"[^a-z0-9_]", "", str(b.get("pre") or "").lower())
            if not pre:
                raise Fehler(400, "Drucker fehlt")
            try:
                if teile[1] == "loeschen":
                    return self._json(200, {"refs": PLATTE.loeschen(pre, str(b.get("name") or ""))})
                foto = kamera_foto(pre)
                if not foto:
                    raise Fehler(409, "Kein Kamerabild – ist die Kamera erreichbar?")
                if teile[1] == "merken":
                    PLATTE.merken(pre, foto)
                erg = PLATTE.pruefen(pre, foto)
            except ValueError as ex:
                raise Fehler(400, str(ex))
            return self._json(200, {"refs": len(PLATTE.refs(pre)), **(erg or {})})
        if teile and teile[0] == "schichtfotos":
            # Schichtfotos: Liste (…/schichtfotos), Bilder eines Drucks (…/<präfix>/<druck>), Datei (…/<präfix>/<druck>/<datei>)
            if len(teile) == 1 and methode == "GET":
                q = parse_qs(urlparse(self.path).query)
                return self._json(200, {"an": einstellungen().get("schichtfotos", True) is not False, "nas": bool(_SF_ORDNER),
                                        "drucke": SCHICHTFOTOS.liste((q.get("pre") or [None])[0])})
            if len(teile) == 3 and methode == "GET":
                if not SCHICHTFOTOS.ordner(teile[1], teile[2]):
                    raise Fehler(404, "Druck nicht gefunden")
                return self._json(200, {"bilder": SCHICHTFOTOS.bilder(teile[1], teile[2])})
            if len(teile) == 4 and teile[3] == "loeschen" and methode == "POST":
                return self._json(200, {"geloescht": SCHICHTFOTOS.loeschen(teile[1], teile[2])})
            if len(teile) == 4 and teile[3] == "zeitraffer" and methode == "POST":
                d = SCHICHTFOTOS.ordner(teile[1], teile[2])
                if not d or not SCHICHTFOTOS.zeitraffer(d):
                    raise Fehler(409, "Zeitraffer ließ sich nicht bauen – zu wenige Bilder?")
                return self._json(200, {"zeitraffer": True})
            if len(teile) == 4 and teile[3] == "ohnekopf" and methode == "POST":
                d = SCHICHTFOTOS.ordner(teile[1], teile[2])
                if not d:
                    raise Fehler(404, "Druck nicht gefunden")
                # dauert einige Minuten → im Hintergrund, die App fragt per Liste nach („ohnekopf_laeuft“)
                return self._json(200, {"laeuft": SCHICHTFOTOS.ohne_kopf_starten(d)})
            if len(teile) == 4 and methode == "GET":
                pfad = SCHICHTFOTOS.datei(teile[1], teile[2], teile[3])
                if not pfad:
                    raise Fehler(404, "Datei nicht gefunden")
                return self._datei_bereich(pfad, "video/mp4" if pfad.endswith(".mp4") else "image/jpeg")
            raise Fehler(404, "unbekannt")
        if len(teile) >= 2 and teile[0] == "kamera" and methode == "GET":
            # Druckerkamera über Home Assistant: Einzelbild (…/<präfix>.jpg) oder Live-Bild (…/<präfix>/live, MJPEG)
            pre = re.sub(r"[^a-z0-9_]", "", teile[1].lower().removesuffix(".jpg"))
            if not pre:
                raise Fehler(400, "Drucker fehlt")
            if len(teile) == 3 and teile[2] == "live":
                return self._kamera_live(pre)
            bild = kamera_foto(pre)
            if not bild:
                raise Fehler(404, kamera_grund(pre))
            return self._senden(200, bild, "image/jpeg" if bild[:1] == b"\xff" else "image/png", "no-store")
        if teile == ["drucke", "entfernen"] and methode == "POST":
            b = self._json_rumpf()
            ids, herkunft = set(b.get("ids") or []), str(b.get("herkunft") or "")
            if not ids and not herkunft:
                raise Fehler(400, "ids oder herkunft fehlt")
            with _db_lock:
                alt, _ = daten_lesen(DRUCKE_KEY)
                alt = [x for x in (alt if isinstance(alt, list) else []) if isinstance(x, dict)]
                neu = [x for x in alt if x.get("id") not in ids and not (herkunft and x.get("herkunft") == herkunft)]
                daten_schreiben(DRUCKE_KEY, neu)
            melden({"typ": "drucke"})
            return self._json(200, {"ok": True, "entfernt": len(alt) - len(neu), "gesamt": len(neu)})
        if teile == ["drucke", "speicher"] and methode == "POST":
            im_hintergrund(speicher_abrufen, "von Hand")
            return self._json(200, {"ok": True, "laeuft": True})
        if teile == ["drucker", "steckdosen"] and methode == "GET":
            return self._json(200, steckdosen())
        if teile == ["drucker", "notaus"] and methode == "POST":
            return self._json(200, notaus(self._json_rumpf()))
        if teile == ["drucker", "fach"] and methode == "POST":
            return self._json(200, fach_belegen(self._json_rumpf()))
        if teile == ["drucke", "senden", "pruefen"] and methode == "POST":
            k = self._json_rumpf()
            return self._json(200, senden_pruefen(k.get("serial"), k.get("name")))
        if teile == ["drucke", "senden"] and methode == "POST":
            return self._json(200, senden(self._json_rumpf()))
        if teile == ["drucke", "archiv"] and methode == "GET":
            return self._json(200, {"dateien": archiv_liste(), "archiv": archiv_info()})
        if teile == ["drucke", "datei", "loeschen"] and methode == "POST":
            k = self._json_rumpf()
            serial = re.sub(r"[^A-Z0-9]", "", str(k.get("serial") or "").upper())
            name = os.path.basename(str(k.get("name") or ""))
            pf = os.path.join(DRUCKDATEIEN, serial, name)
            if not serial or not name.lower().endswith(".3mf") or not os.path.exists(pf):
                raise Fehler(404, "Druckdatei nicht gesichert")
            os.remove(pf)
            return self._json(200, {"ok": True, "archiv": archiv_info()})
        if len(teile) == 4 and teile[:2] == ["drucke", "datei"] and methode == "GET":
            serial = re.sub(r"[^A-Z0-9]", "", teile[2].upper())
            name = os.path.basename(unquote(teile[3]))
            pf = os.path.join(DRUCKDATEIEN, serial, name)
            if not serial or not name.lower().endswith(".3mf") or not os.path.exists(pf):
                raise Fehler(404, "Druckdatei nicht gesichert")
            with open(pf, "rb") as f:
                daten = f.read()
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/vnd.ms-package.3dmanufacturing-3dmodel+xml")
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(name))
            self.send_header("Content-Length", str(len(daten)))
            self.end_headers()
            self.wfile.write(daten)
            return
        if len(teile) == 3 and teile[:2] == ["drucke", "bild"] and methode == "GET":
            bid = re.sub(r"[^0-9a-f]", "", teile[2])[:16]
            pf = os.path.join(DRUCKBILDER, bid + ".png")
            if not bid or not os.path.exists(pf):
                return self._senden(404, b"", "image/png", "private, max-age=600")
            with open(pf, "rb") as f:
                return self._senden(200, f.read(), "image/png", "private, max-age=2592000")
        if teile == ["drucker"] and methode == "GET":
            return self._json(200, {"drucker": BAMBU.liste(), "mqtt": drucker_mod.mqtt is not None})
        if teile == ["bambu_fm", "cloud"] and methode == "GET":
            try:
                cl = bambu_fm.cloud_stand(einstellungen()["cloud"])
                mit_fach = sum(1 for x in cl if x.get("trayIdName"))
                return self._json(200, {"anzahl": len(cl), "mit_fach": mit_fach, "liste": cl})
            except Exception as e:
                return self._json(200, {"fehler": str(e)})
        if teile == ["drucker", "module"] and methode == "GET":
            # Prüf-Ausgabe: Modul-Liste je Drucker (AMS-Seriennummern für den Filament-Manager-Bind)
            out = {}
            for dr in BAMBU.drucker.values():
                out[dr.serial] = {"name": (dr.info().get("name") or ""), "ams": [f["ort"] + " = ams " + str(f["ams"]) for f in drucker_mod.faecher(dr.p) if not f["leer"] and f["ams"] is not None],
                                  "module": [{"name": m.get("name"), "product_name": m.get("product_name"), "sn": m.get("sn")} for m in (getattr(dr, "module", []) or []) if isinstance(m, dict)]}
            try:
                soll = bambu_fm_soll("ams")
                out["_soll"] = {"anzahl": len(soll), "mit_amssn": sum(1 for r in soll if r.get("amssn")),
                                "beispiel": [{"key": r["key"], "ams": r.get("ams"), "slot": r.get("slot"), "amssn": r.get("amssn"), "amstyp": r.get("amstyp")} for r in soll[:4]]}
            except Exception as e:
                out["_soll"] = {"fehler": str(e)}
            return self._json(200, out)
        if teile == ["drucker", "code"] and methode == "GET":
            # Zugangscode eines Druckers im Klartext (Augen-Knopf in den Drucker-Einstellungen)
            serial = (q.get("serial") or [""])[0].strip().upper()
            d = next((d for d in einstellungen()["drucker"] if serial and str(d.get("serial") or "").upper() == serial), None)
            if d is None:
                raise Fehler(404, "Drucker nicht gefunden")
            return self._json(200, {"code": d.get("code") or ""})
        if teile == ["drucker", "lan"] and methode == "POST":
            # Heimnetz zusätzlich zur Cloud: Druckerspeicher prüfen oder die IP suchen (für die genaue Abbuchung aus der Druckdatei)
            b = self._json_rumpf()
            if str(b.get("typ") or "") == "repetier":
                ip = str(b.get("ip") or "").strip()
                if not ip:
                    raise Fehler(400, "IP-Adresse fehlt – die Adresse, unter der die Repetier-Oberfläche im Browser läuft")
                schl = str(b.get("code") or "").strip()
                if schl == MASKE:
                    schl = next((d.get("code") or "" for d in einstellungen()["drucker"] if str(d.get("serial") or "").upper() == str(b.get("serial") or "").upper()), "")
                ok, text, profile = repetier_mod.pruefen(ip, schl)
                return self._json(200, {"ok": ok, "ip": ip if ok else "", "text": text, "profile": profile})
            if str(b.get("typ") or "") == "snapmaker":
                ip = str(b.get("ip") or "").strip()
                if not ip:
                    raise Fehler(400, "IP-Adresse fehlt – am Drucker unter Einstellungen → WLAN ablesen")
                schl = str(b.get("code") or "").strip()
                if schl == MASKE:
                    schl = next((d.get("code") or "" for d in einstellungen()["drucker"] if str(d.get("serial") or "").upper() == str(b.get("serial") or "").upper()), "")
                ok, text, _ = snapmaker_mod.pruefen(ip, schl)
                return self._json(200, {"ok": ok, "ip": ip if ok else "", "text": text})
            serial = str(b.get("serial") or "").strip().upper()
            alt = next((d for d in einstellungen()["drucker"] if str(d.get("serial") or "").upper() == serial), {}) if serial else {}
            code = str(b.get("code") or "").strip()
            if not code or code == MASKE:
                code = alt.get("code") or ""
            if not code:
                raise Fehler(400, "Zugangscode fehlt – am Drucker unter Netzwerk ablesen")
            ip = str(b.get("ip") or "").strip()
            if ip and not b.get("suchen"):
                ok, text = drucker_mod.lan_pruefen(ip, code)
                return self._json(200, {"ok": ok, "ip": ip if ok else "", "text": text})
            ip, text = drucker_mod.lan_suchen(code, lan_netze(ip, self.headers.get("X-Forwarded-For") or self.client_address[0]))
            return self._json(200, {"ok": bool(ip), "ip": ip, "text": text})
        if teile == ["drucker", "neu_starten"] and methode == "POST":
            BAMBU.neu_starten()
            return self._json(200, {"ok": True})
        if teile == ["cloud", "zugang"] and methode == "GET":
            # Bambu-Anmeldung für die App auf diesem Server (einmal anmelden, alle Geräte verbunden)
            c = einstellungen()["cloud"]
            if not c.get("token"):
                return self._json(200, {})
            return self._json(200, {"token": c["token"], "region": c.get("region") or "global", "konto": c.get("konto") or ""})
        if teile == ["cloud", "geraete"] and methode == "POST":
            b = self._json_rumpf() if int(self.headers.get("Content-Length") or 0) else {}
            c = einstellungen()["cloud"]
            token = b.get("token") or c.get("token")
            region = b.get("region") or c.get("region") or "global"
            if not token:
                raise Fehler(400, "Nicht bei der Bambu-Cloud angemeldet")
            if b.get("token"):
                e = einstellungen()
                alt = e.get("cloud") or {}
                e["cloud"] = {"token": token, "region": region, "konto": b.get("konto") or ""}
                # Benutzer-ID bleibt beim selben Konto gleich – nicht wegwerfen, nur weil die Anmeldung erneuert wurde
                if alt.get("uid") and (alt.get("konto") or "") == (b.get("konto") or "") and (alt.get("region") or "global") == region:
                    e["cloud"]["uid"] = alt["uid"]
                daten_schreiben(EINST_KEY, e)
                if any(d.get("modus") == "cloud" for d in e["drucker"]):
                    BAMBU.neu_starten()
            try:
                return self._json(200, {"geraete": drucker_mod.cloud_geraete(token, region)})
            except Exception as ex:
                raise Fehler(502, "Bambu-Cloud: " + str(ex))
        if teile == ["abdruecke"] and methode == "GET":
            return self._json(200, abdruecke_export())
        if teile == ["umzug"] and methode == "POST":
            b = self._json_rumpf()
            if not b.get("quelle"):
                raise Fehler(400, "Adresse des alten Servers fehlt")
            return self._json(200, umzug(str(b["quelle"]), str(b.get("token") or ""), bool(b.get("nur_daten")), bool(b.get("erzwingen"))))
        if teile == ["einrichten"] and methode == "POST":
            # Für den Installer: Preisquellen, Zugänge für eBay/AliExpress und Schlüssel in einem Schritt
            b = self._json_rumpf()
            out = {"ok": True}
            pq = b.get("preise") if isinstance(b.get("preise"), dict) else {}
            if "shop" in pq:
                cfg, _ = daten_lesen("cfg")
                cfg = cfg if isinstance(cfg, dict) else {}
                aus = set(cfg.get("fnAus") or [])
                (aus.discard if pq.get("shop") else aus.add)("preisliste")
                cfg["fnAus"] = sorted(aus)
                daten_schreiben("cfg", cfg, "einrichten")
            zug = {k: {kk: str(v) for kk, v in (pq.get(k) or {}).items() if kk in ("id", "secret", "key", "tracking") and v} for k in ("ebay", "ali")}
            if any(zug.values()):
                einstellungen_setzen({"preise": zug})
            if b.get("schluessel") == "erzeugen" and not TOKEN_UMGEBUNG and not token_aktuell():
                out["token"] = zugang_erzeugen()
                zugang_setzen(out["token"])
            out["mcp"] = "/mcp/" + mcp_schluessel()
            e = einstellungen()
            cfg, _ = daten_lesen("cfg")
            out["preise"] = {"shop": "preisliste" not in ((cfg or {}).get("fnAus") or []) if isinstance(cfg, dict) else True,
                             "ebay": bool(e["preise"]["ebay"].get("id") and e["preise"]["ebay"].get("secret")),
                             "ali": bool(e["preise"]["ali"].get("key") and e["preise"]["ali"].get("secret"))}
            return self._json(200, out)
        if teile == ["app"] and methode == "GET":
            return self._json(200, dict(web.app_info(WEB), auto=AUTO))
        if teile == ["app", "aktualisieren"] and methode == "POST":
            try:
                return self._json(200, web.aktualisieren(WEB))
            except RuntimeError as ex:
                raise Fehler(502, str(ex))
        raise Fehler(404, "Unbekannter Pfad")

    def _radar(self, methode, teile, q):
        """Nur noch der Licht-Knopf der Druckerübersicht (Pfad /api/radar/licht bleibt für ältere App-Stände)."""
        if teile == ["licht"] and methode == "POST":
            b = self._json_rumpf()
            pre = re.sub(r"[^a-z0-9_]", "", str(b.get("pre") or "").lower())
            if not pre:
                raise Fehler(400, "Drucker fehlt")
            dr = eigener_drucker(pre)
            if dr:
                try:
                    dr.licht(bool(b.get("an")))
                except RuntimeError as ex:
                    raise Fehler(409, str(ex))
            else:
                ha_anfrage("/api/services/light/" + ("turn_on" if b.get("an") else "turn_off"),
                           {"entity_id": f"light.{pre}_druckraumbeleuchtung"}, timeout=15)
            return self._json(200, {"ok": True})
        raise Fehler(404, "Unbekannter Pfad")

    def _kamera_live(self, pre, dauer=600, takt=0.25):
        """Live-Bild als MJPEG. Eigene Drucker: direkt von der Druckerkamera. Sonst Einzelbilder aus Home Assistant.
        Höchstens 10 Minuten am Stück."""
        dr = eigener_drucker(pre)
        k = drucker_kamera(dr) if dr else None
        if k:
            return self._kamera_live_eigen(k, dauer, pre)
        url, token = ha_cfg()
        if not (url and token):
            raise Fehler(503, "Kamera braucht Home Assistant")
        erstes = kamera_foto(pre)
        if not erstes:
            raise Fehler(404, kamera_grund(pre))
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "multipart/x-mixed-replace;boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True
        ende, bild = time.time() + dauer, erstes
        try:
            while time.time() < ende:
                t0 = time.time()
                if bild:
                    art = b"image/jpeg" if bild[:1] == b"\xff" else b"image/png"
                    self.wfile.write(b"--frame\r\nContent-Type: " + art + b"\r\nContent-Length: " + str(len(bild)).encode() + b"\r\n\r\n" + bild + b"\r\n")
                    self.wfile.flush()
                warte = takt - (time.time() - t0)
                if warte > 0:
                    time.sleep(warte)
                bild = kamera_foto(pre)
                if not bild:
                    time.sleep(1)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _kamera_live_eigen(self, k, dauer, pre=""):
        erstes = k.holen()
        if not erstes:
            raise Fehler(404, kamera_grund(pre))
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "multipart/x-mixed-replace;boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True
        ende, bild, t, gesendet = time.time() + dauer, erstes, k.t, time.time()
        try:
            while time.time() < ende:
                if bild:
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(bild)).encode() + b"\r\n\r\n" + bild + b"\r\n")
                    self.wfile.flush()
                neu, t_neu = k.naechstes(t)
                if t_neu > t:
                    bild, t, gesendet = neu, t_neu, time.time()
                elif time.time() - gesendet > 4 and neu:
                    # nichts Neues: alle paar Sekunden das letzte Bild nochmal – so merkt der Server, wenn niemand mehr zuschaut
                    bild, gesendet = neu, time.time()
                else:
                    bild = None
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def _sse(self):
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        self.close_connection = True
        q = queue.Queue(maxsize=200)
        with _hoerer_lock:
            _hoerer.add(q)
        try:
            self.wfile.write(b"retry: 3000\n: hallo\n\n")
            self.wfile.flush()
            while True:
                try:
                    ev = q.get(timeout=10)  # öfter ein Lebenszeichen, damit Tailscale & Co. die Verbindung nicht trennen
                    self.wfile.write(("data: " + json.dumps(ev, ensure_ascii=False) + "\n\n").encode("utf-8"))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with _hoerer_lock:
                _hoerer.discard(q)

    def _mcp(self, methode, pfad, q):
        import hmac
        teil = pfad[5:]
        ok = (bool(teil) and hmac.compare_digest(teil, mcp_schluessel())) or (bool(token_aktuell()) and self._darf(q))
        if not ok:
            raise Fehler(401, "MCP: Adresse mit Schlüssel verwenden (in SchichtLohn unter Einstellungen → SchichtLohn-Server)")
        if methode != "POST":  # kein Ereignisstrom: Antworten kommen direkt auf den POST
            self.send_response(405)
            self._cors()
            self.send_header("Allow", "POST")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        b = self._json_rumpf()
        if isinstance(b, list):
            antwort = [x for x in (mcp_mod.bearbeiten(m, VERSION) for m in b) if x is not None]
        else:
            antwort = mcp_mod.bearbeiten(b, VERSION)
        if not antwort:
            self.send_response(202)
            self._cors()
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        return self._json(200, antwort)

    def _spoolman(self, methode, pfad, q):
        """Spoolman-Schnittstelle für Bambuddy (siehe spoolbruecke.py)."""
        if not self._darf(q):
            raise Fehler(401, "Falscher oder fehlender Schlüssel")
        teile = [unquote(x) for x in pfad[len("/spoolman/api/v1"):].split("/") if x]
        rumpf = None
        if methode in ("POST", "PUT", "PATCH") and int(self.headers.get("Content-Length") or 0) > 0:
            rumpf = self._json_rumpf()
        try:
            code, antwort = spoolbruecke.anfrage(methode, teile, q, rumpf)
        except spoolbruecke.BrueckenFehler as e:
            return self._json(e.code, {"message": str(e)})
        return self._json(code, antwort)

    def _los(self, methode):
        try:
            self._route(methode)
        except Fehler as e:
            self._json(e.code, {"fehler": str(e)})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return  # Gegenseite hat abgebrochen (z. B. Video vorgespult, Seite geschlossen) – kein Fehler des Servers
        except Exception as e:
            fehler_log("Anfrage " + methode + " " + urlparse(self.path).path, e, stapel=True)
            self._json(500, {"fehler": "Serverfehler: " + str(e)})

    def do_GET(self):
        self._los("GET")

    def do_POST(self):
        self._los("POST")

    def do_PUT(self):
        self._los("PUT")

    def do_PATCH(self):
        self._los("PATCH")

    def do_DELETE(self):
        self._los("DELETE")

    def log_message(self, fmt, *args):
        if "/api/ereignisse" not in (self.path or ""):
            print("%s %s" % (self.address_string(), fmt % args), flush=True)




class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # Browser geschlossen oder Netz weg, während die Verbindung noch offen war – kein Fehler des Servers
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


if __name__ == "__main__":
    db()
    print(f"SchichtLohn-Server {VERSION} · Port {PORT} · Datenbank {DB_PFAD} · Schlüssel {'an' if token_aktuell() else 'aus'}", flush=True)
    if OCR_AN:
        threading.Thread(target=ocr, daemon=True).start()  # Modell im Hintergrund laden
    # Als Hauptprozess im Container reagiert Python nicht von selbst auf „Stopp“ (SIGTERM) – sauber beenden
    import signal
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
    BAMBU.neu_starten()
    if os.environ.get("AUTO_AKTUALISIEREN", "1") != "0":
        threading.Thread(target=auto_aktualisieren, daemon=True).start()
    threading.Thread(target=preise_auto, daemon=True).start()
    threading.Thread(target=bambushop_auto, daemon=True).start()
    threading.Thread(target=rechnungen_auto, daemon=True).start()
    threading.Thread(target=speicher_auto, daemon=True).start()
    threading.Thread(target=ha_drucker_schleife, daemon=True).start()
    threading.Thread(target=faecher_schleife, daemon=True).start()
    threading.Thread(target=leer_schleife, daemon=True).start()
    threading.Thread(target=gewicht_korrigieren_start, daemon=True).start()
    threading.Thread(target=waagen_live_schleife, daemon=True).start()
    threading.Thread(target=bambu_fm_schleife, daemon=True).start()
    _fl_laden()
    threading.Thread(target=SICHERUNGEN.schleife, daemon=True, name="sicherung").start()
    Server(("0.0.0.0", PORT), Handler).serve_forever()
