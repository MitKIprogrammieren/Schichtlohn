"""Preisvergleich: eBay und AliExpress je Sorte, Bambu-Shop-Katalog"""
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

import bambushop
import preise as preise_mod
from kern import *  # noqa: F401,F403
from einstellungen import *  # noqa: F401,F403
from kern import _db_lock, _hoerer, _hoerer_lock, _desc, _zahl  # noqa: F401


# ---------------------------------------------------------------- Preisvergleich
PREISE_KEY = "_preisvergleich"
PROTOKOLL_KEY = "_preisprotokoll"  # die letzten Abrufe: Zeit, Anlass, Dauer, Ergebnis je Sorte
PROTOKOLL_MAX, PROTOKOLL_DETAILS = 30, 5
_preise_lock = threading.Lock()
PREISE_STAND = {"laeuft": False}


def protokoll_schreiben(lauf):
    alt, _ = daten_lesen(PROTOKOLL_KEY)
    liste = [lauf] + [x for x in (alt if isinstance(alt, list) else []) if isinstance(x, dict)]
    for x in liste[PROTOKOLL_DETAILS:]:  # Einzelheiten nur für die letzten Abrufe aufheben
        x.pop("zeilen", None)
    daten_schreiben(PROTOKOLL_KEY, liste[:PROTOKOLL_MAX])


def preise_abrufen(anlass="automatisch"):
    """Aktuelle eBay- und AliExpress-Angebote für alle Sorten im Lager holen (täglich und nach dem Eintragen der Schlüssel)."""
    cfg = einstellungen().get("preise") or {}
    if not any(all((cfg.get(k) or {}).get(x) for x in f) for k, f in (("ebay", ("id", "secret")), ("ali", ("key", "secret")))):
        return None
    if not _preise_lock.acquire(blocking=False):
        return None
    start = time.time()
    PREISE_STAND["laeuft"] = True
    melden({"typ": "preise", "laeuft": True})
    try:
        alt, _ = daten_lesen(PREISE_KEY)
        alt = alt if isinstance(alt, dict) else {}
        sorten = []
        for it in liste_lesen(ENT):
            d = _desc(it)
            if not d.get("typ") and it.get("status") != "completed":
                sorten.append((it["uid"], d))
        try:
            werte, stat = preise_mod.abrufen(cfg, sorten, alt.get("werte"))
        except Exception as e:
            protokoll_schreiben({"zeit": time.strftime("%Y-%m-%d %H:%M:%S"), "anlass": anlass, "dauer": round(time.time() - start),
                                 "sorten": len(sorten), "ebay": 0, "ali": 0, "fehler": str(e)[:300]})
            raise
        neu = {"stand": time.strftime("%Y-%m-%d %H:%M"), "werte": werte, "ebay": stat["ebay"], "ali": stat["ali"],
               "sorten": len(sorten), "fehler": "; ".join(dict.fromkeys(stat["fehler"])) or None}
        daten_schreiben(PREISE_KEY, neu)
        protokoll_schreiben({"zeit": time.strftime("%Y-%m-%d %H:%M:%S"), "anlass": anlass, "dauer": round(time.time() - start),
                             "sorten": len(sorten), "ebay": stat["ebay"], "ali": stat["ali"], "fehler": neu["fehler"],
                             "dienste": [k for k, f in (("ebay", ("id", "secret")), ("ali", ("key", "secret"))) if all((cfg.get(k) or {}).get(x) for x in f)],
                             "zeilen": stat["zeilen"]})
        print(f"Preisvergleich: {stat['ebay']} eBay, {stat['ali']} AliExpress bei {len(sorten)} Sorten"
              + (f" – {neu['fehler']}" if neu["fehler"] else ""), flush=True)
        return neu
    finally:
        PREISE_STAND["laeuft"] = False
        _preise_lock.release()
        melden({"typ": "preise", "laeuft": False})


def preise_auto():
    time.sleep(180)
    while True:
        try:
            preise_abrufen()
        except Exception as e:
            fehler_log("Preisvergleich:", e)
        time.sleep(24 * 3600)


BAMBUSHOP_KEY = "bambushop"
_bambushop_lock = threading.Lock()


def bambushop_holen():
    """Katalog des Bambu-Shops für die Einkaufsliste neu einlesen (täglich und auf Wunsch)."""
    if not _bambushop_lock.acquire(blocking=False):
        return None
    try:
        k = bambushop.katalog()
        alt, _ = daten_lesen(BAMBUSHOP_KEY)
        if isinstance(alt, dict):  # Produkte, die diesmal nicht geladen haben, vom letzten Stand behalten
            da = {p["slug"] for p in k["produkte"]}
            k["produkte"] += [p for p in alt.get("produkte") or [] if p.get("slug") not in da]
        if k["produkte"]:
            daten_schreiben(BAMBUSHOP_KEY, k, "bambushop")
        print(f"Bambu-Shop: {sum(len(p['varianten']) for p in k['produkte'])} Varianten in {len(k['produkte'])} Produkten"
              + (f" – {len(k['fehler'])} Fehler" if k["fehler"] else ""), flush=True)
        return k
    finally:
        _bambushop_lock.release()


def bambushop_auto():
    time.sleep(240)
    while True:
        try:
            bambushop_holen()
        except Exception as e:
            fehler_log("Bambu-Shop:", e)
        time.sleep(12 * 3600)
