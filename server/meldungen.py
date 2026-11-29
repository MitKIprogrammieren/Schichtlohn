"""Meldungen: Telegram und WhatsApp (über das Meldewerk)"""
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
from kern import _db_lock, _hoerer, _hoerer_lock  # noqa: F401


# ---------------------------------------------------------------- Telegram (Handy-Meldungen auch ohne Home Assistant)
# Bot bei @BotFather anlegen, Token eintragen, dem Bot einmal „/start“ schreiben – SchichtLohn findet die Chat-ID selbst.
def telegram_anfrage(methode, daten, token=None, roh=None, typ=None):
    import urllib.request
    import urllib.error
    # Beim Kopieren aus Telegram rutschen leicht Leerzeichen oder Umbrüche in den Token
    token = re.sub(r"\s+", "", token or einstellungen()["telegram"].get("token") or "")
    if not token:
        raise Fehler(400, "Kein Telegram-Bot eingetragen")
    req = urllib.request.Request("https://api.telegram.org/bot%s/%s" % (token, methode), method="POST",
                                 data=roh if roh is not None else json.dumps(daten).encode(),
                                 headers={"Content-Type": typ or "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            d = json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as ex:
        try:
            d = json.loads(ex.read().decode("utf-8") or "{}")
        except ValueError:
            d = {}
        grund = str(d.get("description") or ex).replace(token, "…")
        if "Unauthorized" in grund or "Not Found" in grund:
            grund = "Der Token stimmt nicht – bitte noch einmal aus der BotFather-Nachricht kopieren"
        raise Fehler(502, "Telegram: " + grund)
    except Exception as ex:
        raise Fehler(502, "Telegram nicht erreichbar (Internet?): " + str(ex).replace(token, "…"))
    if not d.get("ok"):
        raise Fehler(502, "Telegram: " + str(d.get("description") or "unbekannter Fehler"))
    return d.get("result")


def telegram_chat_finden():
    """Chat-ID aus der letzten Nachricht an den Bot (der Nutzer schreibt ihm einmal /start)."""
    for u in reversed(telegram_anfrage("getUpdates", {"limit": 20}) or []):
        m = u.get("message") or u.get("my_chat_member") or {}
        chat = m.get("chat") or {}
        if chat.get("id"):
            name = chat.get("title") or " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("username") or ""
            return {"chat": str(chat["id"]), "name": name}
    raise Fehler(404, "Noch keine Nachricht an den Bot – schreib ihm in Telegram einmal /start und versuch es dann nochmal")


def telegram_foto(chat, foto, beschriftung):
    """Foto als Datei hochladen – für Bilder, die nur im Heimnetz liegen (Druckerkamera, Vorschaubild aus HA)."""
    grenze = uuid.uuid4().hex
    name, art = ("bild.png", "image/png") if foto[:4] == b"\x89PNG" else ("bild.jpg", "image/jpeg")
    teile = [("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (grenze, k, v)).encode("utf-8")
             for k, v in (("chat_id", chat), ("caption", beschriftung[:1000]), ("parse_mode", "HTML"))]
    teile.append(("--%s\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
                  % (grenze, name, art)).encode() + foto + b"\r\n")
    teile.append(("--%s--\r\n" % grenze).encode())
    telegram_anfrage("sendPhoto", None, roh=b"".join(teile), typ="multipart/form-data; boundary=" + grenze)


def telegram_senden(titel, text, bild="", foto=None):
    t = einstellungen()["telegram"]
    if not (t.get("token") and t.get("chat")) or t.get("aus"):
        return False
    nachricht = "<b>%s</b>\n%s" % (html_esc(titel), html_esc(text))
    if foto:
        try:
            telegram_foto(t["chat"], foto, nachricht)
            return True
        except Exception as ex:
            fehler_log("Telegram-Foto:", ex)
    if bild and re.match(r"^https?://", bild):
        try:
            telegram_anfrage("sendPhoto", {"chat_id": t["chat"], "photo": bild, "caption": nachricht[:1000], "parse_mode": "HTML"})
            return True
        except Exception:
            pass  # Bild nicht erreichbar (z. B. nur im Heimnetz) – dann nur Text
    telegram_anfrage("sendMessage", {"chat_id": t["chat"], "text": nachricht, "parse_mode": "HTML"})
    return True


# ---------------------------------------------------------------- WhatsApp über das Meldewerk (eigenes Gateway auf dem NUC)
# Im Meldewerk unter Einstellungen → Schnittstelle stehen Adresse und Schlüssel. Es nutzt dieselbe Auswahl wie Telegram.
def whatsapp_bereit():
    w = einstellungen()["whatsapp"]
    return bool(w.get("url") and w.get("schluessel") and not w.get("aus"))


def whatsapp_senden(titel, text, bild="", foto=None, alexa=None):
    import base64
    import urllib.request
    import urllib.error
    w = einstellungen()["whatsapp"]
    if not (w.get("url") and w.get("schluessel")) or w.get("aus"):
        return False
    daten = {"quelle": "sl", "titel": titel, "text": text}
    if alexa is None:
        # Sind die Alexa-Ansagen in SchichtLohn eingerichtet, sagt nur SchichtLohn an (mit eigener Ruhezeit und Anwesenheit).
        # Sonst las das Meldewerk jede WhatsApp-Meldung („Filament wird knapp“, „Fach nicht zugeordnet“ …) selbst vor – auch nachts.
        a = einstellungen().get("alexa") or {}
        if isinstance(a, dict) and a and not a.get("aus"):
            alexa = False
    if alexa is False:
        daten["alexa"] = False  # Ansagen kommen getrennt (Karte „Alexa-Ansagen“)
    if foto:
        art = "image/png" if foto[:4] == b"\x89PNG" else "image/jpeg"
        daten["bild"] = "data:%s;base64,%s" % (art, base64.b64encode(foto).decode())
    elif bild and re.match(r"^https?://", bild):
        daten["bild"] = bild
    url = str(w["url"]).rstrip("/")
    if not re.match(r"^https?://", url):
        url = "http://" + url
    req = urllib.request.Request(url + "/api/senden", method="POST", data=json.dumps(daten).encode(),
                                 headers={"Content-Type": "application/json", "X-Schluessel": str(w["schluessel"])})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            d = json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as ex:
        try:
            d = json.loads(ex.read().decode("utf-8") or "{}")
        except ValueError:
            d = {}
        if ex.code == 401:
            raise Fehler(502, "Meldewerk: Der Schlüssel stimmt nicht – bitte aus dem Meldewerk neu kopieren")
        raise Fehler(502, "Meldewerk: " + str(d.get("fehler") or d.get("text") or ex))
    except Exception as ex:
        raise Fehler(502, "Meldewerk nicht erreichbar (Adresse richtig?): " + str(ex))
    if d.get("status") == "fehler":
        raise Fehler(502, "Meldewerk: " + str(d.get("fehler") or "unbekannter Fehler"))
    return True


def melde_senden(titel, text, bild="", foto=None):
    """Telegram und WhatsApp (Meldewerk) – jeder Weg für sich, ein Fehler im einen bremst den anderen nicht."""
    ok = False
    for weg, f in (("Telegram", telegram_senden), ("WhatsApp", whatsapp_senden)):
        try:
            ok = bool(f(titel, text, bild, foto)) or ok
        except Exception as ex:
            fehler_log(weg + ":", ex)
    return ok


def html_esc(t):
    return str(t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def ha_notify_ziele(roh):
    """Handys für die Push-Meldung aus den Einstellungen. Alexa-Geräte (alexa_media…) und Sammeldienste (notify.notify)
    fliegen raus: Darüber las ein Echo jede Handymeldung laut vor – an Ruhezeit und Anwesenheit vorbei.
    Ansagen laufen nur über die Alexa-Einstellungen in SchichtLohn."""
    aus = []
    for z in (roh if isinstance(roh, list) else str(roh or "").split(",")):
        z = str(z).strip()
        if not z.startswith("notify.") or z in aus:
            continue
        if "alexa" in z.lower() or z in ("notify.notify", "notify.send_message"):
            continue
        aus.append(z)
    return aus


def handy_meldung(titel, text, bild="", foto=None, aktionen=None, tag="", hinweis_id="filament_abbuchung", telegram=True):
    """aktionen: Knöpfe der Handy-App, z. B. [{"action": "URI", "title": "…", "uri": "/schichtlohn-app?…"}].
    tag: gleiche Kennung ersetzt eine ältere Meldung auf dem Handy statt eine weitere anzuhängen."""
    melden({"typ": "meldung", "titel": titel, "text": text})
    if telegram:
        im_hintergrund(melde_senden, titel, text, bild, foto)
    h = einstellungen()["ha"]
    roh = h.get("notify") or ""
    ziele = ha_notify_ziele(roh)
    url, token = ha_cfg()
    if not (url and token):
        return
    if ziele:
        for ziel in ziele:  # mehrere Handys: an jedes einzeln
            nachricht = {"title": titel, "message": text}
            daten = {}
            if bild:  # iOS und Android zeigen das Bild in der Meldung
                daten.update({"image": bild, "attachment": {"url": bild, "content-type": "png"}})
            if aktionen:
                daten["actions"] = aktionen
            if tag:
                daten.update({"tag": tag, "group": "filament"})
            if daten:
                nachricht["data"] = daten
            im_hintergrund(ha_anfrage, "/api/services/notify/" + ziel[7:], nachricht)
    else:
        im_hintergrund(ha_anfrage, "/api/services/persistent_notification/create",
                       {"title": titel, "message": text, "notification_id": tag or hinweis_id})
