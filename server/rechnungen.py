"""Rechnungen: Bestellmails aus Home Assistant abholen, Preise ins Lager."""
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
from waagen import waage_drucker  # noqa: F401
from kern import _db_lock, _hoerer, _hoerer_lock, _desc, _zahl  # noqa: F401


# ---------- Rechnungen: Bestellmails aus Home Assistant abholen ----------
# Die Mail-Automationen in Home Assistant legen neue Bestellungen und Erstattungen in die To-do-Listen
# todo.<shop>_rechnungen (Eingang). Der Server holt sie regelmäßig ab, trägt sie in seine Rechnungslisten ein
# (jede Bestellnummer nur einmal), rechnet Erstattungen an und leert den Eingang.
RECHNUNG_QUELLEN = {"bambu": "todo.bambu_rechnungen", "amazon": "todo.amazon_rechnungen", "aliexpress": "todo.aliexpress_rechnungen"}
RECHNUNG_STAND_KEY = "_rechnungen_abholen"
_rechnungen_lock = threading.Lock()


def _erstattung_anwenden(j, e):
    refs = list(j.get("refs") or [])
    b0 = e.get("betrag")
    if isinstance(b0, float) and b0.is_integer():
        b0 = int(b0)  # wie in der Karte (JavaScript schreibt 10 statt 10.0)
    key = f"{e.get('datum')}|{b0}"
    if key in refs:
        return None
    alt, b = _zahl(j.get("erst")), _zahl(e.get("betrag"))
    ne = alt if (not refs and abs(alt - b) < 0.01) else alt + b
    asin, titel = str(e.get("asin") or ""), str(e.get("titel") or "")[:35].lower()
    treffer = False
    items = []
    for a in j.get("items") or []:
        a = list(a) + [""] * max(0, 5 - len(a))
        hit = bool((asin and a[4] == asin) or (titel and str(a[0])[:35].lower() == titel))
        treffer = treffer or hit
        items.append(a[:5] + [1 if hit else (a[5] if len(a) > 5 else 0)])
    if not treffer and ne >= _zahl(j.get("net")) - 0.01:
        items = [a[:5] + [1] for a in items]
    return dict(j, erst=round(ne * 100) / 100, refs=refs + [key], items=items)


def rechnungen_abholen():
    """Eingang aus Home Assistant abholen. Gibt je Shop zurück, was neu kam."""
    if not _rechnungen_lock.acquire(blocking=False):
        return {"laeuft": True}
    erg = {}
    try:
        for src, ent in RECHNUNG_QUELLEN.items():
            antwort = ha_anfrage("/api/services/todo/get_items?return_response", {"entity_id": ent}, timeout=20) or {}
            ha = (((antwort.get("service_response") or {}).get(ent) or {}).get("items")) or []
            if not ha:
                continue
            liste = "rechnungen_" + src
            nach_o = {}
            for it in liste_lesen(liste):
                try:
                    j = json.loads(it["description"] or "")
                except ValueError:
                    continue
                if isinstance(j, dict) and j.get("o"):
                    nach_o[str(j["o"])] = (it["uid"], j)
            neu, erst, weg = 0, 0, []
            for it in ha:
                try:
                    j = json.loads(it.get("description") or "")
                except ValueError:
                    continue
                if not isinstance(j, dict):
                    continue
                if j.get("typ") == "erstattung":
                    z = nach_o.get(str(j.get("o") or ""))
                    if not z:
                        continue  # Bestellung (noch) nicht da – Erstattung bleibt im Eingang
                    nj = _erstattung_anwenden(z[1], j)
                    if nj:
                        liste_aendern(liste, "update_item", {"item": z[0], "description": json.dumps(nj, ensure_ascii=False)})
                        nach_o[str(j["o"])] = (z[0], nj)
                        erst += 1
                    weg.append(it.get("uid"))
                    continue
                if not j.get("o"):
                    continue
                if str(j["o"]) not in nach_o:
                    r = liste_aendern(liste, "add_item", {"uid": it.get("uid"), "item": it.get("summary") or "",
                                                          "status": it.get("status") or "needs_action",
                                                          "description": it.get("description") or ""})
                    nach_o[str(j["o"])] = (r["uid"], j)
                    neu += 1
                weg.append(it.get("uid"))
            weg = [w for w in weg if w]
            for i in range(0, len(weg), 100):
                ha_anfrage("/api/services/todo/remove_item", {"entity_id": ent, "item": weg[i:i + 100]})
            if neu or erst:
                erg[src] = {"neu": neu, "erstattungen": erst}
                print(f"Rechnungen {src}: {neu} neu, {erst} Erstattungen aus Home Assistant geholt", flush=True)
        daten_schreiben(RECHNUNG_STAND_KEY, {"zeit": time.strftime("%Y-%m-%d %H:%M"), "ergebnis": erg, "fehler": ""})
        return erg
    except Exception as e:
        daten_schreiben(RECHNUNG_STAND_KEY, {"zeit": time.strftime("%Y-%m-%d %H:%M"), "ergebnis": erg, "fehler": str(e)})
        raise
    finally:
        _rechnungen_lock.release()


def rechnungen_auto():
    from zugang import zugang_auto_lauf
    time.sleep(60)
    while True:
        try:
            url, token = ha_cfg()
            if url and token:
                rechnungen_abholen()
        except Exception as e:
            fehler_log("Rechnungen abholen:", e)
        try:
            zugang_auto_lauf()  # neue Rechnungen (auch hochgeladene PDFs) ins Lager übernehmen
        except Exception as e:
            fehler_log("Zugang aus Rechnungen:", e)
        time.sleep(300)


def waage_weiter(was, methode, rumpf):
    """Etikettendruck über die Filamentwaage (bambu-scale): SchichtLohn reicht das fertige Raster an die Waage weiter."""
    import urllib.request
    basis = einstellungen().get("waage_url") or ""
    if not basis:
        raise Fehler(400, "Keine Waage eingetragen (Einstellungen → Funktionen → Spulen-Etiketten)")
    if (was, methode) == ("drucker", "GET"):
        return waage_drucker(basis)
    pfade = {("drucken", "POST"): "/api/etikett/drucken", ("etikett", "GET"): "/api/etikett/einstellungen",
             ("zustand", "GET"): "/api/zustand"}
    pfad = pfade.get((was, methode))
    if not pfad:
        raise Fehler(404, "Unbekannt")
    if rumpf is not None:
        rumpf = {k: rumpf[k] for k in ("breite", "hoehe", "daten", "kopien", "drucker", "titel", "dpi") if k in rumpf}
    req = urllib.request.Request(basis + pfad, method=methode, headers={"Content-Type": "application/json"},
                                 data=json.dumps(rumpf).encode() if rumpf is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except Exception as e:
        grund = getattr(e, "reason", None) or e
        raise Fehler(502, f"Waage unter {basis} nicht erreichbar ({getattr(grund, 'strerror', None) or grund}). "
                          "Läuft sie, und steht in ihrer config.toml unter [server] adresse = \"0.0.0.0\"?")
