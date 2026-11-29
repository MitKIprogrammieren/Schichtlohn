"""Server-Einstellungen (Drucker, Bambu-Cloud, Home Assistant) und Zustände wie in Home Assistant (Drucker, AMS, Waage)."""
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

import drucker as drucker_mod
import snapmaker as snapmaker_mod
from kern import *  # noqa: F401,F403
from kern import _db_lock, _hoerer, _hoerer_lock  # noqa: F401


# ---------------------------------------------------------------- Server-Einstellungen (Drucker, Bambu-Cloud, Home Assistant)
# Liegen in der Tabelle daten unter „_server“; über /api/daten nicht lesbar, Schlüssel werden nur maskiert ausgegeben.

EINST_KEY = "_server"
GEHEIM = ("code", "token")
MASKE = "••••••"


def einstellungen():
    w, _ = daten_lesen(EINST_KEY)
    w = w if isinstance(w, dict) else {}
    w.setdefault("drucker", [])
    w.setdefault("cloud", {})
    w.setdefault("ha", {})
    w.setdefault("telegram", {})
    w.setdefault("whatsapp", {})
    w.setdefault("alexa", {})
    w.setdefault("abbuchung", True)
    w.setdefault("fertig_meldung", True)
    w.setdefault("schichtfotos", True)
    w.setdefault("fach_meldung", True)
    w.setdefault("zugang_auto", True)  # neue Rechnungen automatisch ins Lager
    w.setdefault("fach_link", "/schichtlohn-app")
    w.setdefault("waage_url", "")
    w.setdefault("bambu_fm", "aus")
    w.setdefault("preise", {})
    w["preise"].setdefault("ebay", {})
    w["preise"].setdefault("ali", {})
    return w


def einstellungen_maskiert():
    import copy
    e = copy.deepcopy(einstellungen())
    for d in e["drucker"]:
        if d.get("code"):
            d["code"] = MASKE
    for k in ("cloud", "ha", "telegram"):
        if e[k].get("token"):
            e[k]["token"] = MASKE
    if e["whatsapp"].get("schluessel"):
        e["whatsapp"]["schluessel"] = MASKE
    e["cloud"].pop("uid", None)
    for k in ("ebay", "ali"):
        if e["preise"][k].get("secret"):
            e["preise"][k]["secret"] = MASKE
    return e




# ---------------------------------------------------------------- Zustände (wie Home Assistant: Drucker, AMS, Waage)

_zst = {}
_zst_lock = threading.Lock()


def zustand_setzen(eid, state, attrs, quelle=""):
    jetzt = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    with _zst_lock:
        alt = _zst.get(eid)
        if alt and alt["state"] == state and alt["attributes"] == attrs:
            return alt
        z = {"entity_id": eid, "state": state, "attributes": attrs, "last_changed": jetzt if not alt or alt["state"] != state else alt["last_changed"],
             "last_updated": jetzt}
        _zst[eid] = z
    melden({"typ": "zustand", "z": z, "quelle": quelle})
    return z


def zustaende_liste():
    with _zst_lock:
        return list(_zst.values())


def ha_cfg():
    h = einstellungen()["ha"]
    if (not h.get("url") or not h.get("token")) and HA_APP:
        # Als Home-Assistant-App: direkter Zugang über den Supervisor, ohne eigenen Token
        return "http://supervisor/core", os.environ["SUPERVISOR_TOKEN"]
    return (h.get("url") or "").rstrip("/"), h.get("token") or ""


def ha_anfrage(pfad, daten=None, timeout=10, roh=False):
    import urllib.request
    url, token = ha_cfg()
    if not url or not token:
        raise Fehler(503, "Home Assistant ist im Server nicht eingetragen")
    req = urllib.request.Request(url + pfad, data=None if daten is None else json.dumps(daten).encode(),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
                                 method="GET" if daten is None else "POST")
    ctx = None
    if url.startswith("https://"):
        import ssl
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        b = r.read()
    return b if roh else json.loads(b.decode() or "null")


def lan_netze(hinweis_ip="", besucher=""):
    """Welche Heimnetze (erste drei Zahlen der IP) nach Druckern durchsucht werden – höchstens vier."""
    import ipaddress
    import socket
    netze = []

    def dazu(ip):
        try:
            a = ipaddress.ip_address(str(ip).split(",")[0].strip())
        except ValueError:
            return
        if a.version != 4 or not a.is_private or str(a).startswith(("172.17.", "172.30.", "172.31.", "127.")):
            return  # Docker-/Supervisor-Netze ausnehmen
        n = ".".join(str(a).split(".")[:3])
        if n not in netze:
            netze.append(n)

    def host(u):
        m = re.match(r"^\w+://([^/:]+)", u or "")
        if m:
            try:
                dazu(socket.gethostbyname(m.group(1)))
            except OSError:
                pass
    if hinweis_ip:
        teile = [t for t in hinweis_ip.strip().split(".") if t][:3]
        if len(teile) == 3:
            dazu(".".join(teile) + ".1")
    for d in einstellungen()["drucker"]:
        if d.get("ip"):
            dazu(d["ip"])
    dazu(besucher)
    host(einstellungen().get("waage_url"))
    host(ha_cfg()[0])
    try:
        host((ha_anfrage("/api/config", timeout=5) or {}).get("internal_url"))
    except Exception:
        pass
    for n in ("192.168.178", "192.168.1", "192.168.0"):  # übliche FritzBox- und Router-Netze
        if n not in netze:
            netze.append(n)
    return netze[:4]


def im_hintergrund(f, *a):
    def lauf():
        try:
            f(*a)
        except Exception as e:
            fehler_log("Hintergrund:", e)
    threading.Thread(target=lauf, daemon=True).start()
