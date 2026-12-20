"""Waagen: Einstellungen der Filamentwaagen, Live-Gewicht, NFC-Aufkleber, Leerspulen"""
import base64
import datetime
import hashlib
import io
import json
import os
import queue
import re
import threading
import time
import urllib.parse
import urllib.request
import uuid
from urllib.parse import parse_qs, quote, unquote, urlparse

from kern import *  # noqa: F401,F403
from einstellungen import *  # noqa: F401,F403
from kern import _db_lock, _hoerer, _hoerer_lock, _desc, _zahl  # noqa: F401
from einstellungen import _zst, _zst_lock  # noqa: F401


# ---------------------------------------------------------------- Waagen einstellen (bambu-scale-Firmware)
# Jede Waage meldet sich mit sensor.<name>_laufzeit samt IP. SchichtLohn reicht nur diese wenigen Aufrufe an sie weiter.
WAAGE_PFADE = {("einstellungen", "GET"): "/api/einstellungen", ("einstellungen", "POST"): "/api/einstellungen",
               ("etikett", "GET"): "/api/etikett/einstellungen", ("etikett", "POST"): "/api/etikett/einstellungen",
               ("info", "GET"): "/api/system/info", ("zustand", "GET"): "/api/zustand",
               ("tara", "POST"): "/api/tara", ("kalibrieren", "POST"): "/api/kalibrieren", ("system", "POST"): "/api/system"}
WAAGE_FELDER = {"einstellungen": ("leerspule_g", "leer_bambu_g", "leer_bambu_ht_g", "nfc_stufe", "ams_suche", "nullpunkt_auto", "drucker"),
                "etikett": ("bruecke", "qr", "bild_quelle"), "kalibrieren": ("g",), "system": ("aktion", "name"), "tara": ()}


def waage_ip(pre):
    if not re.fullmatch(r"[a-z0-9_]{2,30}", pre or ""):
        raise Fehler(400, "Ungültiger Waagen-Name")
    with _zst_lock:
        z = _zst.get(f"sensor.{pre}_laufzeit") or {}
    ip = str((z.get("attributes") or {}).get("ip") or "")
    if not re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
        raise Fehler(404, "Diese Waage hat sich noch nicht gemeldet (braucht Waagen-Firmware ab 2.24)")
    return ip


# ---------------------------------------------------------------- Weboberfläche der Waage über SchichtLohn
# Die Waage kann nur http. In der App (https über Tailscale) darf sie deshalb nicht eingebettet werden. SchichtLohn
# reicht ihre Oberfläche unter /waage-ui/<name>/… durch – dann kommt alles von derselben https-Adresse.
# Die Oberfläche nutzt feste Pfade (/api/…, /static/…); die werden in HTML, JS und CSS auf den Vorsatz umgeschrieben.
# Aufrufe an SchichtLohn selbst (slBasis() + "/api/…") bleiben, wie sie sind.
_WUI_PFAD = re.compile(rb"(?<!\+ )(?<!\+)([\"'`])/(api|static)/")


def waage_ui_umschreiben(daten, pre, basis=""):
    vorsatz = (basis.rstrip("/") + "/waage-ui/" + pre).encode()
    return _WUI_PFAD.sub(lambda m: m.group(1) + vorsatz + b"/" + m.group(2) + b"/", daten)


# ---------------------------------------------------------------- Live-Gewicht der Waagen
# Solange jemand die App offen hat, hält der Server zu jeder Waage genau eine Live-Verbindung (/api/ereignisse der
# Waage, Server-Sent Events) und reicht das Gewicht als {"typ": "waage_live"} an die App weiter – so oft, wie die
# Waage es schickt (Sensorplatine bis ~7×/s, SC01 Plus 10×/s). In die Datenbank kommt davon nichts; dort bleibt
# die normale Meldung der Waage (höchstens 1×/s). Waagen ohne Live-Strom (ältere Firmware) werden nur selten neu versucht.
_waage_live = {}
_waage_live_lock = threading.Lock()


def _waagen_mit_ip():
    out = {}
    with _zst_lock:
        for eid, z in _zst.items():
            m = re.fullmatch(r"sensor\.([a-z0-9_]{2,30})_laufzeit", eid)
            if not m:
                continue
            a = z.get("attributes") or {}
            ip = str(a.get("ip") or "")
            if (m.group(1) == "filamentwaage" or a.get("waage")) and re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
                out[m.group(1)] = ip
    return out


def _zuschauer():
    with _hoerer_lock:
        return bool(_hoerer)


def _waage_live_lauf(pre):
    import http.client
    pause = 2
    try:
        while True:
            ip = _waagen_mit_ip().get(pre)
            if not ip:
                return
            if not _zuschauer():
                time.sleep(1)
                continue
            c = None
            try:
                c = http.client.HTTPConnection(ip, 80, timeout=6)
                c.request("GET", "/api/ereignisse", headers={"Accept": "text/event-stream"})
                r = c.getresponse()
                if r.status != 200:
                    raise OSError(f"HTTP {r.status}")
                pause = 2
                ereignis, daten, letzt = "", [], None
                while _zuschauer() and _waagen_mit_ip().get(pre) == ip:
                    zeile = r.fp.readline()
                    if not zeile:
                        raise OSError("Waage hat die Verbindung beendet")
                    zeile = zeile.decode("utf-8", "replace").rstrip("\r\n")
                    if zeile.startswith("event:"):
                        ereignis = zeile[6:].strip()
                    elif zeile.startswith("data:"):
                        daten.append(zeile[5:].lstrip())
                    elif not zeile:
                        if ereignis in ("", "zustand") and daten:
                            try:
                                d = json.loads("\n".join(daten))
                            except ValueError:
                                d = None
                            if isinstance(d, dict) and isinstance(d.get("brutto_g"), (int, float)):
                                w = (round(max(0.0, float(d["brutto_g"])), 1), bool(d.get("stabil")), d.get("kalibriert", True) is not False)
                                if w != letzt:
                                    letzt = w
                                    melden({"typ": "waage_live", "pre": pre, "g": w[0], "stabil": w[1], "kalibriert": w[2]})
                        ereignis, daten = "", []
            except (OSError, http.client.HTTPException) as e:
                if pause >= 30:
                    print(f"Waage {pre} live: {e}", flush=True)
                time.sleep(pause)
                pause = min(120, pause * 2)  # ohne Live-Strom (alte Firmware) nur noch alle 2 min versuchen
            finally:
                if c:
                    c.close()
    finally:
        with _waage_live_lock:
            _waage_live.pop(pre, None)


# ---------------------------------------------------------------- NFC-Aufkleber über die Waage beschreiben
# Die App legt einen Auftrag an (Sorte + Link). Liegt danach ein leerer NTAG-Aufkleber auf einer Waage, fragt diese
# alle 2 s nach (POST /api/nfc_auftrag/<waage>), schreibt den Link und meldet das Ergebnis. Bei Erfolg kommt die
# Chip-Nummer in die Sorte („nfc“) – dann erkennt die Waage die Rolle, und das iPhone öffnet sie am Aufkleber.
NFC_AUFTRAG = {}
_nfc_auftrag_lock = threading.Lock()
NFC_AUFTRAG_S = 180


def _nfc_status():
    a = dict(NFC_AUFTRAG)
    if not a:
        return {"zustand": "keiner"}
    if a["zustand"] in ("wartet", "schreibt") and time.time() > a["bis"]:
        a["zustand"] = "abgelaufen"
    a["rest_s"] = max(0, int(a["bis"] - time.time()))
    return a


def nfc_auftrag_neu(sorte, url, waage=""):
    url = str(url or "").strip()
    if not re.match(r"^https?://", url) or len(url) > 200:
        raise Fehler(400, "Link fehlt oder ist zu lang")
    it = next((x for x in liste_lesen(ENT) if x["uid"] == sorte), None)
    if not it:
        raise Fehler(404, "Sorte nicht gefunden")
    with _nfc_auftrag_lock:
        NFC_AUFTRAG.clear()
        NFC_AUFTRAG.update({"id": uuid.uuid4().hex[:8], "sorte": sorte, "name": it["summary"], "url": url,
                            "waage": re.sub(r"[^a-z0-9_]", "", str(waage or "").lower()), "bis": time.time() + NFC_AUFTRAG_S,
                            "zustand": "wartet", "uid": "", "fehler": "", "seit": 0})
        st = _nfc_status()
    melden({"typ": "nfc_auftrag", "a": st})
    return st


# ---------------------------------------------------------------- Leere Spule je Hersteller
# In den Lager-Einstellungen (einstellungen_plus → leer_hersteller, z. B. {"Polymaker": 140}) steht, was die leere
# Spule eines Herstellers wiegt. Der Server schreibt das als leer_g in jede Sorte dieses Herstellers und merkt sich
# den Wert in leer_auto. Ein eigener Wert (leer_g ≠ leer_auto, z. B. an der Waage gewogen) bleibt unangetastet.
# So rechnen Waage, Lager und „Spule erkannt“ ohne eigene Logik mit dem richtigen Gewicht.
LEER_STANDARD = {"Polymaker": 140, "Filaxix": 146}  # Polymaker: Herstellerangabe 140 ± 7 g · Filaxix: Pappspule selbst gewogen


def leer_tabelle():
    for it in liste_lesen(META):
        d = _desc(it)
        if d.get("typ") == "einstellungen_plus":
            w = (d.get("werte") or {}).get("leer_hersteller")
            if isinstance(w, dict):
                return {str(k).strip().lower(): int(_zahl(v)) for k, v in w.items() if str(k).strip() and 0 < _zahl(v) < 1500}
    return {k.lower(): v for k, v in LEER_STANDARD.items()}


def leer_anwenden():
    tab = leer_tabelle()
    n = 0
    for it in liste_lesen(ENT):
        d = _desc(it)
        if not d:
            continue
        auto = d.get("leer_auto")
        eigen = d.get("leer_g") not in (None, "") and (auto is None or _zahl(d.get("leer_g")) != _zahl(auto))
        if eigen:
            continue
        ziel = tab.get(str(d.get("hersteller") or "").strip().lower())
        neu = dict(d)
        if ziel:
            neu["leer_g"] = ziel
            neu["leer_auto"] = ziel
        else:
            neu.pop("leer_g", None)
            neu.pop("leer_auto", None)
        if neu != d:
            liste_aendern(ENT, "update_item", {"item": it["uid"], "description": json.dumps(neu, ensure_ascii=False)})
            n += 1
    if n:
        print(f"Leerspulen: {n} Sorten angepasst", flush=True)
    return n


def jayo_zuruecknehmen():
    """3.63.3 hatte Jayo (125 g) für alle Jayo-Sorten eingetragen – einmalig wieder herausnehmen.
    Selbst eingetragene Werte (nicht 125 g bzw. leer_g ≠ leer_auto) bleiben."""
    _, d = _einst_plus()
    werte = d.get("werte") or {}
    if werte.get("leer_jayo_zurueck"):
        return False
    neu = {"leer_jayo_zurueck": True}
    lt = werte.get("leer_hersteller")
    if isinstance(lt, dict):
        rein = {k: v for k, v in lt.items() if not (str(k).strip().lower() == "jayo" and _zahl(v) == 125)}
        if rein != lt:
            neu["leer_hersteller"] = rein
    _werte_setzen(**neu)
    LEER_NEU.set()
    return "leer_hersteller" in neu


def leer_schleife():
    time.sleep(20)
    try:
        jayo_zuruecknehmen()
    except Exception as e:
        fehler_log("Jayo-Leerspule zurücknehmen:", e)
    try:
        leerspulen_nachtragen()
    except Exception as e:
        fehler_log("Leerspulen nachtragen:", e)
    LEER_NEU.set()
    while True:
        LEER_NEU.wait(600)
        LEER_NEU.clear()
        time.sleep(2)  # mehrere Änderungen hintereinander zusammenfassen
        try:
            leer_anwenden()
        except Exception as e:
            fehler_log("Leerspulen:", e)
        LEER_NEU.clear()  # eigene Änderungen lösen keinen weiteren Lauf aus


# ---------------------------------------------------------------- Leerspulen zur Auswahl
# Beim Wiegen (Waage und App) wählt man die leere Spule aus einer Liste, statt sie fest an eine Sorte zu binden –
# z. B. eSun-Refill mal auf der Marswork-, mal auf der Bambu-Spule. Liste in einstellungen_plus → leerspulen.
LEERSPULEN_STANDARD = [{"name": "Bambu Lab Mehrwegspule", "g": 250}, {"name": "Bambu Lab HT-Spule (grau)", "g": 216},
                       {"name": "Marswork Mehrwegspule", "g": 200}, {"name": "Polymaker Pappspule", "g": 140},
                       {"name": "Filaxix Pappspule", "g": 146, "hersteller": "Filaxix"},
                       {"name": "Jayo Pappspule", "g": 125}, {"name": "Jayo Plastikspule", "g": 127}]
# Jayo nur zur Auswahl, nicht für alle Jayo-Sorten: ältere Rollen auf Pappe, neuere auf Plastik
# Später dazugekommene Standard-Spulen: werden einmalig in eine schon gespeicherte Liste eingetragen
# (gemerkt in leerspulen_nachgetragen – wer sie danach löscht, bekommt sie nicht wieder).
LEERSPULEN_NACHTRAG = ["Filaxix Pappspule", "Jayo Pappspule", "Jayo Plastikspule"]


def _einst_plus():
    for it in liste_lesen(META):
        d = _desc(it)
        if d.get("typ") == "einstellungen_plus":
            return it, d
    return None, {}


def leerspulen_liste():
    _, d = _einst_plus()
    w = (d.get("werte") or {}).get("leerspulen")
    if not isinstance(w, list):
        return [dict(x) for x in LEERSPULEN_STANDARD]
    out = []
    for x in w:
        if isinstance(x, dict) and str(x.get("name") or "").strip() and 0 < _zahl(x.get("g")) < 1500:
            e = {"name": str(x["name"]).strip()[:40], "g": int(round(_zahl(x["g"])))}
            if isinstance(x.get("art"), str) and re.fullmatch(r"[a-z_]{3,20}", x["art"]):
                e["art"] = x["art"]  # wie die Spule im Lager gezeichnet wird
            if isinstance(x.get("hersteller"), str) and x["hersteller"].strip():
                e["hersteller"] = x["hersteller"].strip()[:40]  # Standard-Leerspule dieses Herstellers (→ leer_hersteller)
            out.append(e)
    return out


def leerspulen_nachtragen():
    """Neue Standard-Spulen einmalig in gespeicherte Listen (Leerspulen und Leergewicht je Hersteller) übernehmen."""
    _, d = _einst_plus()
    werte = d.get("werte") or {}
    erledigt = [str(x) for x in (werte.get("leerspulen_nachgetragen") or []) if x]
    offen = [n for n in LEERSPULEN_NACHTRAG if n not in erledigt]
    if not offen:
        return []
    neu = {"leerspulen_nachgetragen": erledigt + offen}
    liste = werte.get("leerspulen")
    lt = werte.get("leer_hersteller")
    for name in offen:
        std = next((x for x in LEERSPULEN_STANDARD if x["name"] == name), None)
        if not std:
            continue
        if isinstance(liste, list) and not any(isinstance(x, dict) and str(x.get("name") or "").lower() == name.lower() for x in liste):
            liste = liste + [dict(std)]
            neu["leerspulen"] = liste
        if std.get("hersteller") and isinstance(lt, dict) and not any(k.lower() == std["hersteller"].lower() for k in lt):
            lt = dict(lt, **{std["hersteller"]: std["g"]})
            neu["leer_hersteller"] = lt
    _werte_setzen(**neu)
    LEER_NEU.set()
    print("Leerspulen nachgetragen:", ", ".join(offen), flush=True)
    return offen


def leerspulen_je_tag():
    """Welche Leerspule zu welchem NFC-Chip gehört ({UID: Name}) – an der Waage gewählt, beim nächsten Auflegen automatisch."""
    _, d = _einst_plus()
    w = (d.get("werte") or {}).get("leerspule_je_tag")
    return {str(k).upper(): str(v) for k, v in w.items() if k and v} if isinstance(w, dict) else {}


def _werte_setzen(**neu_werte):
    it, d = _einst_plus()
    werte = dict(d.get("werte") or {}, **neu_werte)
    neu = json.dumps({"typ": "einstellungen_plus", "v": 1, "werte": werte}, ensure_ascii=False)
    if it:
        liste_aendern(META, "update_item", {"item": it["uid"], "description": neu})
    else:
        liste_aendern(META, "add_item", {"item": "⚙ Einstellungen (Ernsthaft gelagert Plus)", "description": neu})
    melden({"typ": "liste"})


def leerspule_tag_merken(uid, name):
    """Leerspule für einen Chip merken; leerer Name = wieder automatisch."""
    uid = re.sub(r"[^0-9A-F]", "", str(uid or "").upper())[:32]
    if not uid:
        raise Fehler(400, "Chip-Nummer fehlt")
    name = str(name or "").strip()[:40]
    je = leerspulen_je_tag()
    if name:
        je[uid] = name
    else:
        je.pop(uid, None)
    _werte_setzen(leerspule_je_tag=je)
    return je


def leerspule_merken(name, g):
    """Spule in die Liste aufnehmen bzw. ihr Gewicht ändern (z. B. an der Waage gewogen)."""
    name = str(name or "").strip()[:40]
    g = _zahl(g)
    if not name or not 0 < g < 1500:
        raise Fehler(400, "Name und Gewicht (1–1499 g) angeben")
    alt = leerspulen_liste()
    vorher = next((x for x in alt if x["name"].lower() == name.lower()), {})
    liste = [x for x in alt if x["name"].lower() != name.lower()]
    neu = {"name": name, "g": int(round(g))}
    for k in ("art", "hersteller"):
        if vorher.get(k):
            neu[k] = vorher[k]
    liste.append(neu)
    werte = {"leerspulen": liste}
    if neu.get("hersteller"):  # Standard eines Herstellers: Gewicht auch für dessen Sorten übernehmen
        _, d = _einst_plus()
        lt = dict((d.get("werte") or {}).get("leer_hersteller") or {})
        lt = {k: v for k, v in lt.items() if k.lower() != neu["hersteller"].lower()}
        lt[neu["hersteller"]] = neu["g"]
        werte["leer_hersteller"] = lt
        LEER_NEU.set()
    _werte_setzen(**werte)
    return liste


def nfc_auftrag_abbrechen():
    with _nfc_auftrag_lock:
        if NFC_AUFTRAG.get("zustand") in ("wartet", "schreibt"):
            NFC_AUFTRAG["zustand"] = "abgebrochen"
        st = _nfc_status()
    melden({"typ": "nfc_auftrag", "a": st})
    return st


def nfc_auftrag_abholen(pre, l, r):
    """Frage einer Waage: Auf ihr liegen NTAG-Aufkleber l/r. Antwort {seite, uid, url} oder {}."""
    pre = re.sub(r"[^a-z0-9_]", "", pre.lower())
    with _nfc_auftrag_lock:
        a = NFC_AUFTRAG
        if not a or time.time() > a.get("bis", 0):
            return {}
        if a["zustand"] == "schreibt" and time.time() - a["seit"] > 20:  # Waage hat sich nicht mehr gemeldet
            a["zustand"] = "wartet"
        if a["zustand"] != "wartet" or (a["waage"] and a["waage"] != pre):
            return {}
        seite, uid = ("r", r) if r else ("l", l)
        uid = re.sub(r"[^0-9A-Fa-f]", "", str(uid or "")).upper()
        if not uid:
            return {}
        a.update({"zustand": "schreibt", "uid": uid, "waage": pre, "seit": time.time(), "fehler": ""})
        antwort = {"seite": seite, "uid": uid, "url": a["url"]}
        st = _nfc_status()
    melden({"typ": "nfc_auftrag", "a": st})
    return antwort


def nfc_tag_zuordnen(sorte, uid):
    """Chip-Nummer in die Sorte schreiben und bei allen anderen Sorten entfernen (ein Aufkleber = eine Sorte)."""
    for it in liste_lesen(ENT):
        d = _desc(it)
        alt = [str(t).upper() for t in (d.get("nfc") or []) if str(t).strip()]
        neu = [t for t in alt if t != uid]
        if it["uid"] == sorte:
            neu.append(uid)
        if neu != alt:
            d["nfc"] = neu
            liste_aendern(ENT, "update_item", {"item": it["uid"], "description": json.dumps(d, ensure_ascii=False)})


def nfc_auftrag_ergebnis(pre, uid, ok, fehler):
    pre = re.sub(r"[^a-z0-9_]", "", pre.lower())
    uid = re.sub(r"[^0-9A-Fa-f]", "", str(uid or "")).upper()
    with _nfc_auftrag_lock:
        a = NFC_AUFTRAG
        if not a or a.get("uid") != uid or a.get("waage") != pre or a.get("zustand") != "schreibt":
            return {"ok": False}
        sorte = a["sorte"]
        if ok:
            a["zustand"] = "fertig"
        else:  # noch einmal versuchen lassen, solange der Auftrag gilt
            a.update({"zustand": "wartet", "fehler": str(fehler or "Schreiben gescheitert")[:160]})
    if ok:
        try:
            nfc_tag_zuordnen(sorte, uid)
        except Exception as e:
            with _nfc_auftrag_lock:
                NFC_AUFTRAG.update({"zustand": "fehler", "fehler": f"Aufkleber beschrieben, aber Lager nicht gespeichert ({e})"})
    with _nfc_auftrag_lock:
        st = _nfc_status()
    melden({"typ": "nfc_auftrag", "a": st})
    return {"ok": True}


def waage_einstellen(pre, was, methode, rumpf):
    import urllib.request
    pfad = WAAGE_PFADE.get((was, methode))
    if not pfad:
        raise Fehler(404, "Unbekannt")
    ip = waage_ip(pre)
    if rumpf is not None:
        rumpf = {k: rumpf[k] for k in WAAGE_FELDER.get(was, ()) if k in rumpf}
        if was == "system" and rumpf.get("aktion") not in ("name", "neustart"):
            raise Fehler(400, "Nur Name und Neustart")
    req = urllib.request.Request(f"http://{ip}{pfad}", method=methode, headers={"Content-Type": "application/json"},
                                 data=json.dumps(rumpf).encode() if rumpf is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            roh = r.read().decode("utf-8") or "{}"
    except Exception as e:
        grund = getattr(e, "reason", None) or e
        raise Fehler(502, f"Waage unter {ip} nicht erreichbar ({getattr(grund, 'strerror', None) or grund})")
    try:
        return json.loads(roh)
    except ValueError:
        return {"ok": True, "text": roh[:200]}


def waage_drucker(basis):
    """Liste der Etikettendrucker: die Waage nennt ihre Adresse in Home Assistant, dort stehen die Drucker."""
    import urllib.request
    try:
        with urllib.request.urlopen(basis + "/api/etikett/einstellungen", timeout=8) as r:
            ha = (json.loads(r.read().decode("utf-8") or "{}").get("bruecke") or "").rstrip("/")
        if not ha:
            return {"ok": True, "drucker": []}
        with urllib.request.urlopen(ha + "/drucker", timeout=8) as r:
            d = json.loads(r.read().decode("utf-8") or "{}")
        return {"ok": True, "drucker": d.get("drucker") or []}
    except Exception:  # noqa: BLE001 – ältere Waage oder Integration: dann gibt es eben keine Auswahl
        return {"ok": True, "drucker": []}
