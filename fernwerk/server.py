"""Fernwerk – schlichte Fernbedienung für LG-TV (webOS) und Apple TV, direkt im Heimnetz.

Läuft auf dem Proxmox-NUC (LXC „werke“) mit network_mode: host, damit Wake-on-LAN,
SSDP und mDNS funktionieren. Kein Home Assistant nötig.

Daten (Schlüssel, IPs) in /daten/fernwerk.json.
Kurzbefehle (für das iPhone-Kontrollzentrum): GET /k/<lg|atv>/<aktion>
"""
import asyncio
import json
import re
import logging
import os
import socket

from aiohttp import ClientSession, ClientTimeout, web
from aiowebostv import WebOsClient
from aiowebostv.buttons import BUTTONS
import pyatv
from pyatv.const import FeatureName, FeatureState, InputAction, TouchAction, OperatingSystem, PowerState, Protocol

logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
LOG = logging.getLogger("fernwerk")
LOG.setLevel(logging.INFO)

ORDNER = os.path.dirname(os.path.abspath(__file__))
DATEN = os.environ.get("DATEN", "/daten")
PORT = int(os.environ.get("PORT", "8113"))
CONF = os.path.join(DATEN, "fernwerk.json")
LG_MACS = [m.strip().lower() for m in os.environ.get("LG_MACS", "20:17:42:ed:5d:56,60:ab:14:0e:fb:c6").split(",") if m.strip()]
ATV_MACS = [m.strip().lower() for m in os.environ.get("ATV_MACS", "90:dd:5d:d7:7c:12").split(",") if m.strip()]

BILDMODI = {"vivid": "Lebhaft", "normal": "Standard", "eco": "Eco", "cinema": "Kino", "sports": "Sport",
            "game": "Spiel", "filmMaker": "Filmmaker", "expert1": "Experte hell", "expert2": "Experte dunkel"}
TONAUSGABE = {"tv_speaker": "TV-Lautsprecher", "external_arc": "HDMI ARC", "external_optical": "Optisch",
              "bt_soundbar": "Bluetooth", "tv_external_speaker": "TV + ARC", "headphone": "Kopfhörer"}


def laden():
    try:
        with open(CONF, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


CFG = laden()


def speichern():
    os.makedirs(DATEN, exist_ok=True)
    tmp = CONF + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(CFG, f, indent=1)
    os.replace(tmp, CONF)


def quellen_ordnen(g, liste):
    """Reihenfolge und Ausblenden aus den Einstellungen anwenden (pro Gerät)."""
    e = CFG.get("leiste", {}).get(g, {})
    rf = e.get("reihenfolge", [])
    aus = set(e.get("versteckt", []))
    namen = e.get("namen", {})
    pos = {k: i for i, k in enumerate(rf)}
    for i, q in enumerate(liste):
        q["versteckt"] = q["id"] in aus
        q["bild"] = eigenes_bild(g, q["id"]) is not None
        if namen.get(q["id"]):
            q["original"] = q["name"]
            q["name"] = namen[q["id"]]
        q["_i"] = (pos.get(q["id"], len(rf) + i))
    liste.sort(key=lambda q: q.pop("_i"))
    return liste


def bild_name(g, app_id):
    return "eigen_" + g + "_" + "".join(c if c.isalnum() or c in ".-_" else "_" for c in app_id)[:120]


def eigenes_bild(g, app_id):
    pfad = os.path.join(DATEN, "icons", bild_name(g, app_id))
    for endung in (".png", ".jpg"):
        if os.path.exists(pfad + endung):
            return pfad + endung
    return None


def ip_aus_arp(macs):
    """IP über die ARP-Tabelle finden (Gerät muss kürzlich im Netz aktiv gewesen sein)."""
    try:
        with open("/proc/net/arp") as f:
            for zeile in f.read().splitlines()[1:]:
                t = zeile.split()
                if len(t) > 3 and t[3].lower() in macs and t[2] != "0x0":
                    return t[0]
    except OSError:
        pass
    return None


def ip_aus_ssdp(st="urn:lge-com:service:webos-second-screen:1", warten=3.0):
    msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\n"
           f"MX: 2\r\nST: {st}\r\n\r\n").encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.settimeout(warten)
    try:
        s.sendto(msg, ("239.255.255.250", 1900))
        while True:
            daten, adr = s.recvfrom(2048)
            if b"webos" in daten.lower() or b"lge" in daten.lower():
                return adr[0]
    except OSError:
        return None
    finally:
        s.close()


# ------------------------------------------------------------------ LG webOS
class LG:
    def __init__(self):
        self.client = None
        self.host = CFG.get("lg", {}).get("host") or os.environ.get("LG_HOST") or None
        self.status = "suche"
        self.fehler = ""
        self.koppeln = False
        self.icons = {}
        self.namen = {}
        self.bildmodus = None
        self.fehlversuche = 0

    def merken(self, **werte):
        CFG.setdefault("lg", {}).update(werte)
        speichern()

    async def finden(self):
        ip = ip_aus_arp(LG_MACS)
        if not ip:
            ip = await asyncio.get_running_loop().run_in_executor(None, ip_aus_ssdp)
        return ip

    def verbunden(self):
        return bool(self.client and self.client.is_connected())

    async def schleife(self):
        while True:
            try:
                if not self.host:
                    self.host = await self.finden()
                    if self.host:
                        self.merken(host=self.host)
                if not self.host:
                    self.status = "nicht gefunden"
                    await asyncio.sleep(15)
                    continue
                if not self.verbunden():
                    if self.client:
                        try:
                            await self.client.disconnect()
                        except Exception:
                            pass
                    key = CFG.get("lg", {}).get("key")
                    self.client = WebOsClient(self.host, key)
                    self.koppeln = not key
                    self.status = "koppeln" if self.koppeln else "verbinde"
                    try:
                        await asyncio.wait_for(self.client.connect(), 180 if self.koppeln else 12)
                    finally:
                        self.koppeln = False
                    if self.client.client_key and self.client.client_key != key:
                        self.merken(key=self.client.client_key)
                        LOG.info("LG gekoppelt, Schlüssel gespeichert")
                    self.status = "ok"
                    self.fehler = ""
                    self.fehlversuche = 0
                    asyncio.create_task(self.bildmodus_lesen())
            except Exception as e:  # TV aus, nicht erreichbar, Kopplung abgelehnt …
                name = type(e).__name__
                self.fehler = f"{name}: {e}"[:200]
                self.status = "aus"
                if "PairError" in name:
                    CFG.setdefault("lg", {}).pop("key", None)
                    speichern()
                    self.status = "abgelehnt"
                self.fehlversuche += 1
                if self.fehlversuche % 6 == 0:  # IP könnte sich geändert haben
                    neu = ip_aus_arp(LG_MACS)
                    if neu and neu != self.host:
                        self.host = neu
                        self.merken(host=neu)
                await asyncio.sleep(5)
                continue
            await asyncio.sleep(2)

    def zustand(self):
        z = {"status": self.status, "host": self.host, "verbunden": self.verbunden(), "koppeln": self.koppeln,
             "an": False, "apps": [], "eingaenge": [], "app": None, "lautstaerke": None, "stumm": None,
             "ton": None, "bildmodus": self.bildmodus, "bildmodi": BILDMODI, "tonausgaben": TONAUSGABE}
        if not self.verbunden():
            return z
        st = self.client.tv_state
        z["an"] = bool(st.is_on)
        z["app"] = st.current_app_id
        z["lautstaerke"] = st.volume
        z["stumm"] = st.muted
        z["ton"] = st.sound_output
        z["eingaenge"] = [{"id": e.get("id"), "name": e.get("label") or e.get("id"), "app": e.get("appId"),
                           "verbunden": e.get("connected", True)} for e in (st.inputs or {}).values()]
        z["eingaenge"].sort(key=lambda e: e["id"] or "")
        eingang_apps = {e["app"] for e in z["eingaenge"]}
        apps = []
        for aid, a in (st.apps or {}).items():
            if aid in eingang_apps or aid.startswith("com.webos.app.hdmi"):
                continue
            apps.append({"id": aid, "name": a.get("title") or aid})
            self.namen[aid] = a.get("title") or aid
            if a.get("icon") or a.get("largeIcon"):
                self.icons[aid] = a.get("largeIcon") or a.get("icon")
        z["apps"] = apps
        z["quellen"] = quellen_ordnen("lg", [{"id": e["id"], "name": e["name"], "typ": "eingang", "app": e["app"]} for e in z["eingaenge"]]
                                      + [{"id": a["id"], "name": a["name"], "typ": "app"} for a in apps])
        return z

    async def bildmodus_lesen(self):
        try:
            r = await self.client.request("ssap://settings/getSystemSettings",
                                          {"category": "picture", "keys": ["pictureMode"]})
            self.bildmodus = (r.get("settings") or {}).get("pictureMode")
        except Exception:
            pass

    async def luna(self, uri, params):
        """Einstellungen, die webOS nur intern erlaubt: über eine unsichtbare Meldung auslösen."""
        payload = {"message": " ", "buttons": [{"label": "", "onClick": uri, "params": params}],
                   "onclose": {"uri": uri, "params": params}, "onfail": {"uri": uri, "params": params}}
        r = await self.client.request("ssap://system.notifications/createAlert", payload)
        await self.client.request("ssap://system.notifications/closeAlert", {"alertId": r.get("alertId")})

    async def aktion(self, a, w=None):
        if a in ("an", "power") and not (self.verbunden() and self.client.tv_state.is_on):
            if self.client:
                await self.client.turn_on(LG_MACS)
            else:
                from aiowebostv.webos_client import WebOsClient as _W
                await _W("0.0.0.0").turn_on(LG_MACS)
            return "TV wird eingeschaltet"
        if not self.verbunden():
            raise RuntimeError("TV nicht verbunden")
        c = self.client
        if a in ("aus", "power"):
            await c.power_off()
            return "TV aus"
        if a == "an":
            return "TV ist an"
        if a == "taste":
            w = str(w).upper()
            if w not in BUTTONS:
                raise ValueError("unbekannte Taste")
            await c.button(w)
        elif a == "lauter":
            await c.volume_up()
        elif a == "leiser":
            await c.volume_down()
        elif a == "stumm":
            await c.set_mute(not c.tv_state.muted)
        elif a == "lautstaerke":
            await c.set_volume(int(w))
        elif a == "kanal_auf":
            await c.channel_up()
        elif a == "kanal_ab":
            await c.channel_down()
        elif a == "app":
            await c.launch_app(str(w))
        elif a == "eingang":
            await c.set_input(str(w))
        elif a == "hdmi":
            await c.set_input(f"HDMI_{int(w)}")
        elif a == "text":
            await c.request("ssap://com.webos.service.ime/insertText", {"text": str(w), "replace": 0})
        elif a == "enter":
            await c.request("ssap://com.webos.service.ime/sendEnterKey")
        elif a == "loeschen":
            await c.request("ssap://com.webos.service.ime/deleteCharacters", {"count": int(w or 1)})
        elif a == "ton":
            await c.change_sound_output(str(w))
        elif a == "bildmodus":
            if w not in BILDMODI:
                raise ValueError("unbekannter Bildmodus")
            await self.luna("luna://com.webos.settingsservice/setSystemSettings",
                            {"category": "picture", "settings": {"pictureMode": w}})
            self.bildmodus = w
        elif a == "abspielen":
            await c.play()
        elif a == "pause":
            await c.pause()
        else:
            raise ValueError("unbekannte Aktion")
        return "ok"

    async def icon(self, app_id, sitzung):
        url = self.icons.get(app_id) or CFG.get("lg_icons", {}).get(app_id)
        if not url:
            return None
        if url.startswith("/"):
            url = f"http://{self.host}:3000{url}"
        async with sitzung.get(url, ssl=False) as r:
            if r.status != 200:
                return None
            return await r.read(), r.headers.get("Content-Type", "image/png")


# ------------------------------------------------------------------ Apple TV
class ATV:
    def __init__(self):
        self.atv = None
        self.konf = None
        self.status = "suche"
        self.fehler = ""
        self.paarung = None
        self.apps = []
        self.name = CFG.get("atv", {}).get("name") or "Apple TV"
        if "mac" in self.name.lower():  # früher versehentlich einen Mac gemerkt
            for k in ("host", "id"):
                CFG.setdefault("atv", {}).pop(k, None)
            CFG["atv"]["name"] = self.name = "Apple TV"
        self.an = None

    def merken(self, **werte):
        CFG.setdefault("atv", {}).update(werte)
        speichern()

    # pyatv-Listener
    def connection_lost(self, exc):
        self.atv = None
        self.status = "getrennt"

    def connection_closed(self):
        self.atv = None

    def powerstate_update(self, alt, neu):
        self.an = neu == PowerState.On

    @staticmethod
    def ist_apple_tv(k):
        """Nur echte Apple TVs – Macs, HomePods und AirPlay-Lautsprecher melden sich ähnlich."""
        di = k.device_info
        roh = str(getattr(di, "raw_model", "") or "")
        return di.operating_system == OperatingSystem.TvOS or roh.startswith("AppleTV")

    async def suchen(self):
        loop = asyncio.get_running_loop()
        a = CFG.get("atv", {})
        hosts = []
        for h in (ip_aus_arp(ATV_MACS), os.environ.get("ATV_HOST"), a.get("host")):
            if h and h not in hosts:
                hosts.append(h)
        ergebnisse = []
        if hosts:
            ergebnisse = await pyatv.scan(loop, hosts=hosts, timeout=5)
        if not any(self.ist_apple_tv(k) for k in ergebnisse):
            ergebnisse = await pyatv.scan(loop, timeout=6)
        passend = [k for k in ergebnisse if k.get_service(Protocol.Companion) and self.ist_apple_tv(k)]
        if a.get("id"):
            genau = [k for k in passend if k.identifier == a["id"] or a["id"] in (k.all_identifiers or [])]
            passend = genau or passend
        konf = (passend or [None])[0]
        if konf:
            self.name = konf.name
            self.merken(host=str(konf.address), id=konf.identifier, name=konf.name)
        return konf

    async def schleife(self):
        while True:
            try:
                creds = CFG.get("atv", {}).get("creds")
                if self.paarung:
                    await asyncio.sleep(2)
                    continue
                if not creds:
                    self.status = "nicht gekoppelt"
                    await asyncio.sleep(5)
                    continue
                if self.atv is None:
                    self.status = "verbinde"
                    konf = await self.suchen()
                    if not konf:
                        self.status = "nicht gefunden"
                        await asyncio.sleep(20)
                        continue
                    konf.set_credentials(Protocol.Companion, creds)
                    self.konf = konf
                    self.atv = await pyatv.connect(konf, asyncio.get_running_loop())
                    self.atv.listener = self
                    try:
                        self.atv.power.listener = self
                        self.an = self.atv.power.power_state == PowerState.On
                    except Exception:
                        pass
                    self.status = "ok"
                    self.fehler = ""
                    asyncio.create_task(self.apps_laden())
            except Exception as e:
                self.fehler = f"{type(e).__name__}: {e}"[:200]
                self.status = "fehler"
                self.atv = None
                await asyncio.sleep(10)
                continue
            await asyncio.sleep(3)

    async def apps_laden(self):
        try:
            liste = await self.atv.apps.app_list()
            self.apps = sorted(({"id": a.identifier, "name": a.name} for a in liste), key=lambda a: a["name"].lower())
        except Exception as e:
            LOG.info("Apple-TV-Apps nicht lesbar: %s", e)

    def zustand(self):
        return {"status": self.status, "name": self.name, "verbunden": self.atv is not None,
                "gekoppelt": bool(CFG.get("atv", {}).get("creds")), "paarung": bool(self.paarung),
                "an": self.an, "apps": self.apps,
                "quellen": quellen_ordnen("atv", [{"id": a["id"], "name": a["name"], "typ": "app"} for a in self.apps]), "fehler": self.fehler if self.status != "ok" else ""}

    async def paarung_start(self):
        if self.paarung:
            try:
                await self.paarung.close()
            except Exception:
                pass
        if self.atv:
            self.atv.close()
            self.atv = None
        konf = await self.suchen()
        if not konf:
            raise RuntimeError("Apple TV nicht gefunden")
        self.paarung = await pyatv.pair(konf, Protocol.Companion, asyncio.get_running_loop(), name="Fernwerk")
        await self.paarung.begin()
        return "Code am Apple TV ablesen"

    async def paarung_pin(self, pin):
        if not self.paarung:
            raise RuntimeError("Keine Kopplung offen")
        p = self.paarung
        try:
            p.pin(int(pin))
            await p.finish()
            if not p.has_paired:
                raise RuntimeError("Code falsch")
            self.merken(creds=p.service.credentials)
            return "Gekoppelt"
        finally:
            self.paarung = None
            try:
                await p.close()
            except Exception:
                pass

    async def aktion(self, a, w=None):
        if a in ("lauter", "leiser") and LGTV.verbunden() and LGTV.client.tv_state.is_on:
            await LGTV.aktion(a)
            return "ok"
        if self.atv is None:
            raise RuntimeError("Apple TV nicht verbunden")
        rc = self.atv.remote_control
        tasten = {"oben": rc.up, "unten": rc.down, "links": rc.left, "rechts": rc.right, "ok": rc.select,
                  "zurueck": rc.menu, "home": rc.home, "playpause": rc.play_pause}
        if a in tasten:
            await tasten[a]()
        elif a == "home_lang":
            await rc.home(InputAction.Hold)
        elif a == "ok_lang":
            await rc.select(InputAction.Hold)
        elif a in ("vor10", "zurueck10"):
            # Wie die Siri-Remote: beim Abspielen rechts/links drücken = 10 s spulen.
            # Klappt in allen Apps (YouTube ignoriert den eigentlichen Spul-Befehl).
            await (rc.right() if a == "vor10" else rc.left())
        elif a in ("lauter", "leiser"):
            # Ton läuft meist über den LG: dort direkt regeln (zuverlässig, ohne auf Rückmeldung zu warten)
            if LGTV.verbunden() and LGTV.client.tv_state.is_on:
                await LGTV.aktion(a)
                return "ok"
            await (rc.volume_up() if a == "lauter" else rc.volume_down())
        elif a in ("an", "aus", "power"):
            an = self.atv.power.power_state == PowerState.On
            if a == "aus" or (a == "power" and an):
                await self.atv.power.turn_off()
                self.an = False
                return "Apple TV aus"
            await self.atv.power.turn_on()
            self.an = True
            return "Apple TV an"
        elif a == "app":
            await self.atv.apps.launch_app(str(w))
        elif a == "text":
            await self.atv.keyboard.text_set(str(w))
        elif a == "wisch":
            w = w or {}
            try:
                await self.atv.touch.swipe(int(w["x0"]), int(w["y0"]), int(w["x1"]), int(w["y1"]), int(w.get("ms", 200)))
            except Exception:
                dx, dy = int(w["x1"]) - int(w["x0"]), int(w["y1"]) - int(w["y0"])
                await (rc.right if dx > 0 else rc.left)() if abs(dx) > abs(dy) else await (rc.down if dy > 0 else rc.up)()
        else:
            raise ValueError("unbekannte Aktion")
        return "ok"


# ------------------------------------------------------------------ WLED
class WLED:
    """Alle WLED-ESPs im Heimnetz: automatisch per mDNS gefunden oder per IP eingetragen."""

    def __init__(self):
        self.geraete = {}  # id -> Daten
        for gid, d in CFG.get("wled", {}).get("geraete", {}).items():
            self.geraete[gid] = {"id": gid, "name": d.get("name") or d.get("ip"), "ip": d.get("ip"), "verbunden": False}
        self.sitzung = None

    def merken(self):
        CFG.setdefault("wled", {})["geraete"] = {g: {"name": d["name"], "ip": d["ip"]} for g, d in self.geraete.items()}
        speichern()

    async def suchen(self):
        from zeroconf import ServiceStateChange
        from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo, AsyncZeroconf
        gefunden = set()
        from zeroconf import InterfaceChoice
        az = AsyncZeroconf(interfaces=InterfaceChoice.Default)
        try:
            def h(zeroconf, service_type, name, state_change):
                if state_change is ServiceStateChange.Added:
                    gefunden.add(name)
            br = AsyncServiceBrowser(az.zeroconf, "_wled._tcp.local.", handlers=[h])
            await asyncio.sleep(4)
            ips = []
            for n in gefunden:
                info = AsyncServiceInfo("_wled._tcp.local.", n)
                if await info.async_request(az.zeroconf, 3000):
                    adr = info.parsed_addresses()
                    if adr:
                        ips.append(adr[0])
            await br.async_cancel()
        finally:
            await az.async_close()
        for ip in ips:
            await self.hinzufuegen(ip, still=True)

    async def hinzufuegen(self, ip, still=False):
        async with self.sitzung.get(f"http://{ip}/json/info", timeout=ClientTimeout(total=4)) as r:
            info = await r.json(content_type=None)
        gid = (info.get("mac") or ip).lower()
        neu = gid not in self.geraete or self.geraete[gid].get("ip") != ip
        alt = self.geraete.get(gid, {})
        self.geraete[gid] = {**alt, "id": gid, "name": info.get("name") or ip, "ip": ip}
        if neu:
            self.merken()
            LOG.info("WLED gefunden: %s (%s)", info.get("name"), ip)
        return self.geraete[gid]

    async def lesen(self, d):
        try:
            async with self.sitzung.get(f"http://{d['ip']}/json/state", timeout=ClientTimeout(total=3)) as r:
                st = await r.json(content_type=None)
            seg = (st.get("seg") or [{}])[0]
            col = (seg.get("col") or [[255, 255, 255]])[0]
            d.update(verbunden=True, an=bool(st.get("on")), hell=st.get("bri", 0), ps=st.get("ps", -1),
                     fx=seg.get("fx", 0), farbe=col[:3] if col else [255, 255, 255])
            if "effekte" not in d:
                async with self.sitzung.get(f"http://{d['ip']}/json/effects", timeout=ClientTimeout(total=4)) as r:
                    d["effekte"] = await r.json(content_type=None)
            if "presets" not in d or d.get("_pz", 0) < time_now() - 60:
                try:
                    async with self.sitzung.get(f"http://{d['ip']}/presets.json", timeout=ClientTimeout(total=4)) as r:
                        pr = await r.json(content_type=None)
                    d["presets"] = sorted(({"id": int(k), "name": v.get("n") or f"Preset {k}"} for k, v in pr.items()
                                           if k != "0" and isinstance(v, dict) and v), key=lambda x: x["id"])
                except Exception:
                    d.setdefault("presets", [])
                d["_pz"] = time_now()
        except Exception:
            d["verbunden"] = False

    async def schleife(self):
        self.sitzung = ClientSession()
        for ip in CFG.get("wled", {}).get("manuell", []):
            try:
                await self.hinzufuegen(ip, still=True)
            except Exception:
                pass
        runde = 0
        while True:
            if runde % 100 == 0:
                try:
                    await self.suchen()
                except Exception as e:
                    LOG.info("WLED-Suche: %s", e)
            await asyncio.gather(*(self.lesen(d) for d in list(self.geraete.values())))
            runde += 1
            await asyncio.sleep(3)

    def zustand(self):
        return [{k: v for k, v in d.items() if not k.startswith("_")} for d in self.geraete.values()]

    async def senden(self, d, daten):
        async with self.sitzung.post(f"http://{d['ip']}/json/state", json={**daten, "v": True}, timeout=ClientTimeout(total=4)) as r:
            st = await r.json(content_type=None)
        seg = (st.get("seg") or [{}])[0]
        d.update(an=bool(st.get("on")), hell=st.get("bri", 0), ps=st.get("ps", -1), fx=seg.get("fx", 0),
                 farbe=((seg.get("col") or [[255, 255, 255]])[0] or [255, 255, 255])[:3])

    async def aktion(self, a, w=None, gid=None):
        if a == "hinzufuegen":
            d = await self.hinzufuegen(str(w).strip())
            manuell = CFG.setdefault("wled", {}).setdefault("manuell", [])
            if d["ip"] not in manuell:
                manuell.append(d["ip"])
            speichern()
            return f"{d['name']} hinzugefügt"
        d = self.geraete.get(gid) or next((x for x in self.geraete.values() if x["name"].lower() == str(gid).lower()), None)
        if not d:
            raise RuntimeError("WLED nicht gefunden")
        if a == "entfernen":
            self.geraete.pop(d["id"], None)
            m = CFG.setdefault("wled", {}).setdefault("manuell", [])
            if d["ip"] in m:
                m.remove(d["ip"])
            self.merken()
            return "Entfernt"
        if a in ("an", "aus", "power"):
            await self.senden(d, {"on": {"an": True, "aus": False, "power": "t"}[a]})
        elif a == "hell":
            await self.senden(d, {"on": True, "bri": max(1, min(255, int(w)))})
        elif a == "farbe":
            rgb = [max(0, min(255, int(x))) for x in w][:3]
            await self.senden(d, {"on": True, "seg": [{"id": 0, "col": [rgb], "fx": 0}]})
        elif a == "preset":
            await self.senden(d, {"ps": int(w)})
        elif a == "effekt":
            await self.senden(d, {"on": True, "seg": [{"id": 0, "fx": int(w)}]})
        elif a in ("heller", "dunkler"):
            await self.senden(d, {"on": True, "bri": max(1, min(255, (d.get("hell") or 128) + (25 if a == "heller" else -25)))})
        else:
            raise ValueError("unbekannte Aktion")
        return "ok"


# ------------------------------------------------------------------ Zigbee (Zigbee2MQTT direkt über MQTT)
class ZIGBEE:
    """Lichter und Steckdosen aus Zigbee2MQTT – direkt über den Mosquitto-Broker, ohne Home Assistant."""

    def __init__(self):
        self.host = os.environ.get("MQTT_HOST", "192.168.1.66")
        self.user = os.environ.get("MQTT_USER", "")
        self.pw = os.environ.get("MQTT_PASS", "")
        self.basis = os.environ.get("Z2M_BASIS", "zigbee2mqtt")
        self.client = None
        self.verbunden = False
        self.fehler = ""
        self.geraete = {}  # name -> {"art": "licht"|"stecker", "farbe": bool, "gruppe": bool}
        self.zustaende = {}  # name -> letzter Zustand

    @staticmethod
    def _merkmale(exposes):
        art, farbe, hell, leistung = None, False, False, False
        for e in exposes or []:
            t = e.get("type")
            if t == "light":
                art = "licht"
                for f in e.get("features", []):
                    if f.get("name") == "brightness":
                        hell = True
                    if f.get("name") in ("color_xy", "color_hs") or f.get("property") == "color":
                        farbe = True
            elif t == "switch" and art is None:
                art = "stecker"
            elif e.get("name") == "power":
                leistung = True
        return art, farbe, hell, leistung

    def _geraete_lesen(self, liste):
        neu = {}
        self.ieee = {d.get("ieee_address"): d.get("friendly_name") for d in liste}
        for d in liste:
            if d.get("type") == "Coordinator" or not d.get("definition"):
                continue
            art, farbe, hell, leistung = self._merkmale(d["definition"].get("exposes"))
            if art:
                neu[d["friendly_name"]] = {"art": art, "farbe": farbe, "hell": hell, "leistung": leistung, "gruppe": False,
                                           "modell": d["definition"].get("description", "")}
        self.geraete = neu
        if getattr(self, "roh_gruppen", None):
            self._gruppen_lesen(self.roh_gruppen)

    def _gruppen_lesen(self, liste):
        self.roh_gruppen = liste
        ieee = getattr(self, "ieee", {})
        for g in liste:
            mitglieder = [m.get("friendly_name") or ieee.get(m.get("ieee_address"), "") for m in g.get("members", [])]
            namen = {m for m in mitglieder}
            lichter = [n for n, d in self.geraete.items() if n in namen and d["art"] == "licht"]
            if lichter:
                self.geraete[g["friendly_name"]] = {"art": "licht", "gruppe": True, "hell": True,
                                                   "farbe": any(self.geraete[n]["farbe"] for n in lichter),
                                                   "leistung": False, "mitglieder": lichter}

    async def schleife(self):
        import aiomqtt
        while True:
            if not self.user:
                self.fehler = "Kein MQTT-Login eingetragen"
                await asyncio.sleep(30)
                continue
            try:
                async with aiomqtt.Client(self.host, 1883, username=self.user, password=self.pw,
                                          identifier="fernwerk", keepalive=30) as c:
                    self.client = c
                    self.verbunden = True
                    self.fehler = ""
                    await c.subscribe(f"{self.basis}/#")
                    abgefragt = False
                    async for m in c.messages:
                        thema = str(m.topic)[len(self.basis) + 1:]
                        try:
                            daten = json.loads(m.payload or b"null")
                        except ValueError:
                            continue
                        if thema == "bridge/devices" and isinstance(daten, list):
                            self._geraete_lesen(daten)
                        elif thema == "bridge/groups" and isinstance(daten, list):
                            self._gruppen_lesen(daten)
                            if not abgefragt:  # einmal alle Zustände anfragen
                                abgefragt = True
                                for n, d in list(self.geraete.items()):
                                    await c.publish(f"{self.basis}/{n}/get", json.dumps({"state": ""}))
                        elif "/" not in thema and isinstance(daten, dict):
                            self.zustaende[thema] = {**self.zustaende.get(thema, {}), **daten}
            except Exception as e:
                self.fehler = f"{type(e).__name__}: {e}"[:200]
            self.client = None
            self.verbunden = False
            await asyncio.sleep(10)

    def zustand(self):
        lichter, stecker = [], []
        for n, d in sorted(self.geraete.items(), key=lambda x: (not x[1].get("gruppe"), x[0].lower())):
            z = self.zustaende.get(n, {})
            if d.get("gruppe") and "state" not in z:
                mz = [self.zustaende.get(m, {}) for m in d.get("mitglieder", [])]
                z = {"state": "ON" if any(x.get("state") == "ON" for x in mz) else "OFF",
                     "brightness": max([x.get("brightness") or 0 for x in mz] or [0])}
            e = {"name": n, "an": z.get("state") == "ON", "gruppe": d.get("gruppe", False), "erreichbar": bool(z)}
            if d["art"] == "licht":
                e.update(hell=z.get("brightness"), farbe=d.get("farbe"), dimmbar=d.get("hell"))
                lichter.append(e)
            else:
                e.update(watt=z.get("power"), kwh=z.get("energy"), grad=z.get("device_temperature"), druck=SL.druck_an(n))
                stecker.append(e)
        return {"verbunden": self.verbunden, "fehler": self.fehler, "lichter": lichter, "stecker": stecker}

    async def aktion(self, a, w=None, name=None):
        if not self.client:
            raise RuntimeError("MQTT nicht verbunden")
        if name not in self.geraete:
            raise RuntimeError("Gerät nicht gefunden")
        if a in ("aus", "umschalten") and self.geraete[name]["art"] == "stecker":
            dr = SL.druck_an(name)
            if dr and (a == "aus" or self.zustaende.get(name, {}).get("state") == "ON"):
                raise RuntimeError(f"{dr['drucker'] or name} druckt gerade ({dr['fortschritt']} %) – Ausschalten gesperrt")
        if a in ("an", "aus", "umschalten"):
            daten = {"state": {"an": "ON", "aus": "OFF", "umschalten": "TOGGLE"}[a]}
        elif a == "hell":
            daten = {"state": "ON", "brightness": max(1, min(254, int(w)))}
        elif a == "farbe":
            daten = {"state": "ON", "color": {"hex": "#%02x%02x%02x" % tuple(int(x) for x in w[:3])}}
        elif a == "weiss":
            daten = {"state": "ON", "color_temp": max(153, min(500, int(w)))}
        else:
            raise ValueError("unbekannte Aktion")
        await self.client.publish(f"{self.basis}/{name}/set", json.dumps(daten))
        z = self.zustaende.setdefault(name, {})
        if "state" in daten and daten["state"] != "TOGGLE":
            z["state"] = daten["state"]
        if "brightness" in daten:
            z["brightness"] = daten["brightness"]
        return "ok"


# ------------------------------------------------------------------ Plex „Läuft gerade“
class PLEX:
    def __init__(self):
        self.url = os.environ.get("PLEX_URL", "http://192.168.1.21:32400").rstrip("/")
        self.token = os.environ.get("PLEX_TOKEN", "")
        self.sitzungen = []
        self.fehler = ""
        self.sitzung = None

    def _kopf(self, client=None):
        k = {"Accept": "application/json", "X-Plex-Client-Identifier": "fernwerk", "X-Plex-Product": "Fernwerk"}
        if self.token:
            k["X-Plex-Token"] = self.token
        if client:
            k["X-Plex-Target-Client-Identifier"] = client
        return k

    async def schleife(self):
        self.sitzung = ClientSession(timeout=ClientTimeout(total=6))
        while True:
            try:
                async with self.sitzung.get(self.url + "/status/sessions", headers=self._kopf()) as r:
                    if r.status == 401:
                        self.fehler = "Plex verlangt Anmeldung – Heimnetz in Plex freigeben"
                        self.sitzungen = []
                    else:
                        d = await r.json(content_type=None)
                        mc = d.get("MediaContainer", {})
                        liste = []
                        for v in mc.get("Metadata", []):
                            p = v.get("Player", {})
                            titel = v.get("title", "")
                            ober = v.get("grandparentTitle") or ""
                            if v.get("type") == "episode":
                                unter = f"S{v.get('parentIndex', 0)} · F{v.get('index', 0)}"
                            else:
                                unter = str(v.get("year") or "")
                            liste.append({"titel": ober or titel, "untertitel": (titel + " · " + unter) if ober else unter,
                                          "bild": v.get("grandparentThumb") or v.get("thumb") or v.get("parentThumb") or "",
                                          "position": v.get("viewOffset", 0), "dauer": v.get("duration", 0),
                                          "zustand": p.get("state", ""), "geraet": p.get("title") or p.get("product", ""),
                                          "client": p.get("machineIdentifier", ""), "adresse": p.get("address", ""),
                                          "produkt": p.get("product", ""), "zeit": time_now()})
                        self.sitzungen = liste
                        self.fehler = ""
                        for x in liste:  # Plex-Gerät des Apple TV merken (für „Weiterschauen“)
                            if "apple" in (x.get("produkt", "") + x.get("geraet", "")).lower() or "tvos" in x.get("produkt", "").lower():
                                if CFG.get("plex_client", {}).get("id") != x["client"]:
                                    CFG["plex_client"] = {"id": x["client"], "adresse": x.get("adresse", "")}
                                    speichern()
                if time_now() - getattr(self, "weiter_stand", 0) > 120:
                    self.weiter_stand = time_now()
                    try:
                        await self.weiter_laden()
                    except Exception as e:
                        LOG.info("Plex Weiterschauen: %s", e)
            except Exception as e:
                self.fehler = f"{type(e).__name__}: {e}"[:200]
                self.sitzungen = []
            await asyncio.sleep(3 if self.sitzungen else 8)

    def zustand(self):
        return {"sitzungen": self.sitzungen, "fehler": self.fehler, "weiter": getattr(self, "weiter", [])}

    async def weiter_laden(self):
        """„Weiterschauen“ (On Deck) aus Plex."""
        async with self.sitzung.get(self.url + "/library/onDeck", headers=self._kopf()) as r:
            if r.status != 200:
                return
            d = await r.json(content_type=None)
        liste = []
        for v in d.get("MediaContainer", {}).get("Metadata", [])[:20]:
            ober = v.get("grandparentTitle") or ""
            liste.append({"key": v.get("ratingKey"), "titel": ober or v.get("title", ""),
                          "untertitel": (f"S{v.get('parentIndex', 0)} · F{v.get('index', 0)} · " + v.get("title", "")) if ober else str(v.get("year") or ""),
                          "bild": v.get("grandparentThumb") or v.get("thumb") or "", "position": v.get("viewOffset", 0),
                          "dauer": v.get("duration", 0)})
        self.weiter = liste

    async def starten(self, key):
        """Titel auf dem Apple TV abspielen: Plex-Befehl playMedia, sonst nur die Plex-App öffnen."""
        if not getattr(self, "server_id", None):
            async with self.sitzung.get(self.url + "/identity", headers=self._kopf()) as r:
                self.server_id = (await r.json(content_type=None)).get("MediaContainer", {}).get("machineIdentifier", "")
        w = next((x for x in getattr(self, "weiter", []) if str(x["key"]) == str(key)), {})
        client = CFG.get("plex_client", {})
        from urllib.parse import urlparse
        u = urlparse(self.url)
        params = {"key": f"/library/metadata/{key}", "offset": str(w.get("position", 0)), "machineIdentifier": self.server_id,
                  "address": u.hostname, "port": str(u.port or 32400), "protocol": u.scheme, "type": "video",
                  "commandID": str(int(time_now()))}
        if client.get("id"):
            for basis in [self.url] + ([f"http://{client['adresse']}:32500"] if client.get("adresse") else []):
                try:
                    async with self.sitzung.get(basis + "/player/playback/playMedia", params=params, headers=self._kopf(client["id"])) as r:
                        if r.status < 400:
                            return "Wird auf dem Apple TV gestartet"
                except Exception:
                    pass
        if APPLE.atv is not None:
            await APPLE.atv.apps.launch_app("com.plexapp.plex")
            return "Plex auf dem Apple TV geöffnet – dort weiterschauen"
        raise RuntimeError("Apple TV nicht verbunden")

    async def aktion(self, a, w=None, client=None):
        befehle = {"playpause": "playPause", "pause": "pause", "abspielen": "play", "zurueck": "stepBack",
                   "vor": "stepForward", "stopp": "stop"}
        if a == "springen":
            pfad, params = "/player/playback/seekTo", {"offset": str(int(w)), "type": "video"}
        elif a in befehle:
            pfad, params = "/player/playback/" + befehle[a], {"type": "video"}
        else:
            raise ValueError("unbekannte Aktion")
        params["commandID"] = str(int(time_now()))
        s = next((x for x in self.sitzungen if x["client"] == client), None)
        # 1. über den Plex-Server weiterreichen
        try:
            async with self.sitzung.get(self.url + pfad, params=params, headers=self._kopf(client)) as r:
                if r.status < 400:
                    return "ok"
                LOG.info("Plex-Server %s: %s", pfad, r.status)
        except Exception as e:
            LOG.info("Plex-Server %s: %s", pfad, e)
        # 2. direkt an die Plex-App auf dem Gerät (Port 32500)
        if s and s.get("adresse"):
            try:
                async with self.sitzung.get(f"http://{s['adresse']}:32500{pfad}", params=params, headers=self._kopf(client)) as r:
                    if r.status < 400:
                        return "ok"
                    LOG.info("Plex-App %s: %s", pfad, r.status)
            except Exception as e:
                LOG.info("Plex-App %s: %s", pfad, e)
        # 3. Apple TV selbst (Play/Pause und ±10 s gehen immer)
        if APPLE.atv is not None and a in ("playpause", "pause", "abspielen", "zurueck", "vor"):
            await APPLE.aktion({"playpause": "playpause", "pause": "playpause", "abspielen": "playpause",
                                "zurueck": "zurueck10", "vor": "vor10"}[a])
            return "ok"
        # 3b. Springen über das Apple TV: Abstand zur jetzigen Stelle ausrechnen und so weit spulen
        if APPLE.atv is not None and a == "springen" and s:
            jetzt = s.get("position", 0) + ((time_now() - s.get("zeit", time_now())) * 1000 if s.get("zustand") == "playing" else 0)
            sek = (int(w) - jetzt) / 1000
            if abs(sek) < 3:
                return "ok"
            rc = APPLE.atv.remote_control
            fn = FeatureName.SkipForward if sek > 0 else FeatureName.SkipBackward
            try:
                kann = APPLE.atv.features.in_state(FeatureState.Available, fn)
            except Exception:
                kann = False
            if kann:
                try:
                    await (rc.skip_forward(sek) if sek > 0 else rc.skip_backward(-sek))
                    LOG.info("Plex springen per Apple TV SkipBy: %+.0f s", sek)
                    return "ok"
                except Exception as e:
                    LOG.info("SkipBy fehlgeschlagen: %s", e)
            # Ersatz: 10-s-Schritte mit der Pfeiltaste
            n = min(90, round(abs(sek) / 10))
            LOG.info("Plex springen per Pfeiltaste: %d × %s", n, "vor" if sek > 0 else "zurück")
            for _ in range(n):
                await (rc.right() if sek > 0 else rc.left())
                await asyncio.sleep(0.25)
            return "ok"
        if a == "springen":
            raise RuntimeError("Springen nimmt die Plex-App gerade nicht an – in Plex auf dem Apple TV „Als Player anzeigen“ einschalten")
        raise RuntimeError("Plex-Gerät nimmt keine Befehle an")

    async def bild(self, pfad):
        q = {"width": "240", "height": "360", "minSize": "1", "upscale": "1", "url": pfad}
        if self.token:
            q["X-Plex-Token"] = self.token
        async with self.sitzung.get(self.url + "/photo/:/transcode", params=q, headers=self._kopf()) as r:
            if r.status != 200:
                return None
            return await r.read(), r.headers.get("Content-Type", "image/jpeg")


# ------------------------------------------------------------------ SchichtLohn: Druckerstatus für den Steckdosen-Schutz
LAUFEND = ("RUNNING", "PAUSE", "PREPARE", "SLICING")


def schluessel(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")


class SCHICHTLOHN:
    def __init__(self):
        self.url = os.environ.get("SL_URL", "http://192.168.1.30:8093").rstrip("/")
        self.token = os.environ.get("SL_TOKEN", "")
        self.drucker = []      # Liste aus /api/drucker
        self.zuordnung = {}    # Steckdosen-Schlüssel -> Seriennummer
        self.fehler = ""
        self.stand = 0

    async def _holen(self, sitzung, pfad, timeout=10):
        k = {"X-Token": self.token} if self.token else {}
        async with sitzung.get(self.url + pfad, headers=k, timeout=ClientTimeout(total=timeout)) as r:
            if r.status == 401:
                raise RuntimeError("SchichtLohn verlangt einen Schlüssel (SL_TOKEN)")
            return await r.json(content_type=None)

    async def schleife(self):
        sitzung = ClientSession()
        runde = 0
        while True:
            try:
                d = await self._holen(sitzung, "/api/drucker")
                self.drucker = d.get("drucker", [])
                if runde % 30 == 0:  # Zuordnung nur alle ~5 Minuten (fragt Home Assistant)
                    try:
                        z = await self._holen(sitzung, "/api/drucker/steckdosen", 25)
                        neu = {}
                        for dr in z.get("drucker", []):
                            e = str(dr.get("steckdose") or "")
                            if e.startswith("switch."):
                                neu[e[7:]] = dr.get("serial")
                        if neu:
                            self.zuordnung = neu
                    except Exception as e:
                        LOG.info("SL-Steckdosen: %s", e)
                self.fehler = ""
                self.stand = time_now()
            except Exception as e:
                if self.fehler != str(e):
                    LOG.info("SchichtLohn nicht erreichbar: %s", e)
                self.fehler = f"{type(e).__name__}: {e}"[:200]
            runde += 1
            await asyncio.sleep(10)

    def druck_an(self, steckdose):
        """Laufender Druck des Druckers an dieser Steckdose (oder None)."""
        k = schluessel(steckdose)
        serial = self.zuordnung.get(k)
        for dr in self.drucker:
            if (serial and dr.get("serial") == serial) or (not serial and schluessel(dr.get("name")) == k):
                if str(dr.get("status") or "").upper() in LAUFEND:
                    return {"drucker": dr.get("name"), "status": dr.get("status"), "fortschritt": dr.get("fortschritt", 0),
                            "restzeit": dr.get("restzeit", 0), "aufgabe": dr.get("aufgabe", "")}
        return None


# ------------------------------------------------------------------ Stromverlauf der Steckdosen
class STROM:
    """Leistung je Minute (letzte 24 h) und kWh je Tag (letzte 30 Tage) pro Steckdose, in /daten/strom.json."""

    def __init__(self):
        self.pfad = os.path.join(DATEN, "strom.json")
        try:
            with open(self.pfad, encoding="utf-8") as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            self.d = {}
        self.sammel = {}  # name -> [summe, anzahl] der laufenden Minute

    def speichern(self):
        tmp = self.pfad + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.d, f)
        os.replace(tmp, self.pfad)

    async def schleife(self):
        import datetime
        minute_alt = None
        while True:
            await asyncio.sleep(5)
            for st in ZIG.zustand()["stecker"]:
                w = st.get("watt")
                if w is not None:
                    a = self.sammel.setdefault(st["name"], [0.0, 0])
                    a[0] += float(w)
                    a[1] += 1
            jetzt = datetime.datetime.now()
            minute = jetzt.strftime("%Y-%m-%d %H:%M")
            if minute_alt is None:
                minute_alt = minute
            if minute != minute_alt:
                tag = minute_alt[:10]
                for name, (summe, n) in self.sammel.items():
                    e = self.d.setdefault(name, {"minuten": [], "tage": {}})
                    e["minuten"].append([minute_alt, round(summe / n, 1)])
                    e["minuten"] = e["minuten"][-1440:]
                    kwh = ZIG.zustaende.get(name, {}).get("energy")
                    t = e["tage"].setdefault(tag, {"start": kwh, "ende": kwh, "wh": 0.0})
                    t["wh"] = round(t.get("wh", 0.0) + summe / n / 60.0, 2)  # aus der Leistung mitgerechnet
                    if kwh is not None:
                        t["ende"] = kwh
                        if t.get("start") is None:
                            t["start"] = kwh
                    for alt in sorted(e["tage"])[:-30]:
                        e["tage"].pop(alt, None)
                self.sammel = {}
                minute_alt = minute
                if jetzt.minute % 5 == 0:
                    try:
                        self.speichern()
                    except OSError:
                        pass

    def verlauf(self, name):
        e = self.d.get(name, {"minuten": [], "tage": {}})
        tage = []
        for tag in sorted(e["tage"])[-7:]:
            t = e["tage"][tag]
            if t.get("start") is not None and t.get("ende") is not None and t["ende"] >= t["start"]:
                kwh = t["ende"] - t["start"]
            else:
                kwh = t.get("wh", 0) / 1000
            tage.append({"tag": tag, "kwh": round(kwh, 3)})
        return {"minuten": e["minuten"], "tage": tage, "preis": CFG.get("strompreis", 0.35)}


# ------------------------------------------------------------------ Schlaf-Timer
class TIMER:
    def __init__(self):
        self.ende = 0
        self.ziele = []
        self.aufgabe = None

    def zustand(self):
        return {"ende": self.ende, "ziele": self.ziele} if self.ende else None

    def stellen(self, minuten, ziele):
        if self.aufgabe:
            self.aufgabe.cancel()
            self.aufgabe = None
        if not minuten:
            self.ende, self.ziele = 0, []
            return "Schlaf-Timer aus"
        self.ende = time_now() + int(minuten) * 60
        self.ziele = list(ziele or ["lg"])
        self.aufgabe = asyncio.create_task(self._warten())
        return f"Schlaf-Timer: {int(minuten)} min"

    async def _warten(self):
        await asyncio.sleep(max(0, self.ende - time_now()))
        LOG.info("Schlaf-Timer abgelaufen: %s", self.ziele)
        for z in self.ziele:
            try:
                if z == "lg" and LGTV.verbunden():
                    await LGTV.aktion("aus")
                elif z == "atv" and APPLE.atv is not None:
                    await APPLE.aktion("aus")
                elif z == "wled":
                    for d in list(LICHT.geraete.values()):
                        await LICHT.aktion("aus", None, d["id"])
                elif z == "licht":
                    for l in ZIG.zustand()["lichter"]:
                        if l["an"]:
                            await ZIG.aktion("aus", None, l["name"])
            except Exception as e:
                LOG.info("Schlaf-Timer %s: %s", z, e)
        self.ende, self.ziele, self.aufgabe = 0, [], None


# ------------------------------------------------------------------ Kino-Licht: WLED passend zu Plex
class KINO:
    def __init__(self):
        self.alt = {}       # WLED-ID -> Helligkeit vorher
        self.modus = None   # None | "film" | "pause"

    def einstellungen(self):
        k = CFG.get("kino", {})
        return {"an": k.get("an", False), "dunkel": k.get("dunkel", 15), "pause": k.get("pause", 45)}

    async def schleife(self):
        while True:
            await asyncio.sleep(2)
            k = self.einstellungen()
            ss = PLX.sitzungen
            s = next((x for x in ss if x["zustand"] == "playing"), None) or next((x for x in ss if x["zustand"] == "paused"), None)
            neu = None if not s or not k["an"] else ("film" if s["zustand"] == "playing" else "pause")
            if neu == self.modus:
                continue
            try:
                if neu is None:
                    for gid, bri in self.alt.items():
                        d = LICHT.geraete.get(gid)
                        if d:
                            await LICHT.senden(d, {"bri": bri})
                    self.alt = {}
                else:
                    ziel = round(255 * (k["dunkel"] if neu == "film" else k["pause"]) / 100)
                    for d in list(LICHT.geraete.values()):
                        if not d.get("an"):
                            continue  # ausgeschaltete Lichter nicht anmachen
                        if d["id"] not in self.alt:
                            self.alt[d["id"]] = d.get("hell") or 128
                        await LICHT.senden(d, {"bri": max(1, ziel), "transition": 20})
                self.modus = neu
            except Exception as e:
                LOG.info("Kino-Licht: %s", e)


def time_now():
    import time
    return time.time()


LGTV = LG()
APPLE = ATV()
LICHT = WLED()
ZIG = ZIGBEE()
PLX = PLEX()
SL = SCHICHTLOHN()
STR = STROM()
SCHLAF = TIMER()
KIN = KINO()
GERAETE = {"lg": LGTV, "atv": APPLE}


# ------------------------------------------------------------------ Web
def datei(name, typ):
    async def h(_):
        with open(os.path.join(ORDNER, name), "rb") as f:
            return web.Response(body=f.read(), content_type=typ, headers={"Cache-Control": "no-cache"})
    return h


async def zustand(_):
    return web.json_response({"lg": LGTV.zustand(), "atv": APPLE.zustand(), "wled": LICHT.zustand(),
                              "zigbee": ZIG.zustand(), "plex": PLX.zustand(), "timer": SCHLAF.zustand(),
                              "kino": KIN.einstellungen(), "strompreis": CFG.get("strompreis", 0.35),
                              "sl": {"ok": not SL.fehler, "fehler": SL.fehler}})


async def aktion(req):
    if req.match_info["g"] in ("zigbee", "plex"):
        d = await req.json()
        try:
            if req.match_info["g"] == "zigbee":
                text = await asyncio.wait_for(ZIG.aktion(d.get("aktion"), d.get("wert"), d.get("id")), 10)
            elif d.get("aktion") == "starten":
                text = await asyncio.wait_for(PLX.starten(d.get("wert")), 15)
            else:
                text = await asyncio.wait_for(PLX.aktion(d.get("aktion"), d.get("wert"), d.get("id")), 10)
            return web.json_response({"ok": True, "text": text})
        except Exception as e:
            return web.json_response({"ok": False, "text": str(e) or type(e).__name__}, status=400)
    if req.match_info["g"] == "wled":
        d = await req.json()
        try:
            text = await asyncio.wait_for(LICHT.aktion(d.get("aktion"), d.get("wert"), d.get("id")), 15)
            return web.json_response({"ok": True, "text": text})
        except Exception as e:
            return web.json_response({"ok": False, "text": str(e) or type(e).__name__}, status=400)
    g = GERAETE.get(req.match_info["g"])
    if not g:
        raise web.HTTPNotFound()
    try:
        d = await req.json()
    except ValueError:
        d = {}
    try:
        text = await asyncio.wait_for(g.aktion(d.get("aktion"), d.get("wert")), 15)
        return web.json_response({"ok": True, "text": text})
    except Exception as e:
        return web.json_response({"ok": False, "text": str(e) or type(e).__name__}, status=400)


KURZ = {  # Kurzbefehle: /k/<gerät>/<name>
    "an": ("an", None), "aus": ("aus", None), "umschalten": ("power", None), "lauter": ("lauter", None),
    "leiser": ("leiser", None), "stumm": ("stumm", None), "hdmi1": ("hdmi", 1), "hdmi2": ("hdmi", 2),
    "hdmi3": ("hdmi", 3), "hdmi4": ("hdmi", 4), "playpause": ("playpause", None), "home": ("home", None),
}


async def kurzbefehl(req):
    g = GERAETE.get(req.match_info["g"])
    k = KURZ.get(req.match_info["a"])
    if not g or not k:
        return web.Response(text="Unbekannt", status=404)
    a, w = k
    if req.match_info["g"] == "lg" and a == "home":
        a, w = "taste", "HOME"
    if req.match_info["g"] == "lg" and a == "playpause":
        g.spielt = not getattr(g, "spielt", False)
        a = "abspielen" if g.spielt else "pause"
    try:
        text = await asyncio.wait_for(g.aktion(a, w), 15)
        return web.Response(text=text if text != "ok" else "Erledigt")
    except Exception as e:
        return web.Response(text=f"Fehler: {e}", status=400)


async def kurz_wled(req):
    a = {"umschalten": "power"}.get(req.match_info["a"], req.match_info["a"])
    try:
        text = await asyncio.wait_for(LICHT.aktion(a, None, req.match_info["name"]), 10)
        return web.Response(text=text if text != "ok" else "Erledigt")
    except Exception as e:
        return web.Response(text=f"Fehler: {e}", status=400)


async def koppeln(req):
    d = await req.json()
    try:
        if req.match_info["g"] == "atv":
            text = await (APPLE.paarung_pin(d["pin"]) if d.get("pin") else APPLE.paarung_start())
        else:
            CFG.setdefault("lg", {}).pop("key", None)
            speichern()
            if LGTV.client:
                await LGTV.client.disconnect()
            text = "Bitte am TV „Zulassen“ drücken"
        return web.json_response({"ok": True, "text": text})
    except Exception as e:
        return web.json_response({"ok": False, "text": str(e) or type(e).__name__}, status=400)


ICONS = os.path.join(DATEN, "icons")


async def atv_icon(app_id, sitzung):
    """Logo einer Apple-TV-App aus dem App Store (über die Bundle-ID)."""
    async with sitzung.get("https://itunes.apple.com/lookup", params={"bundleId": app_id, "country": "de"}) as r:
        d = await r.json(content_type=None)
    if not d.get("results"):
        async with sitzung.get("https://itunes.apple.com/lookup", params={"bundleId": app_id, "country": "de", "entity": "tvSoftware"}) as r:
            d = await r.json(content_type=None)
    erg = (d.get("results") or [{}])[0]
    url = erg.get("artworkUrl512") or erg.get("artworkUrl100")
    if not url:
        return None
    url = url.replace("512x512bb", "128x128bb").replace("100x100bb", "128x128bb")
    async with sitzung.get(url) as r:
        if r.status != 200:
            return None
        return await r.read(), r.headers.get("Content-Type", "image/jpeg")


BEKANNT = {"youtube": "com.google.ios.youtube", "netflix": "com.netflix.Netflix", "disney+": "com.disney.disneyplus",
           "prime video": "com.amazon.aiv.AIVApp", "plex": "com.plexapp.plex", "joyn": "de.prosiebensat1digital.seventv",
           "wow": "de.sky.online", "rakuten tv": "com.rakuten.tv", "spotify": "com.spotify.client", "apple tv": "com.apple.tv",
           "dazn": "com.dazn.theApp", "lg thinq": "com.lgeha.nuts", "ard mediathek": "de.swr.avp.ard.phone", "zdfmediathek": "de.zdf.mediathek.universal"}


async def icon_nach_name(name, sitzung):
    """Logo im App Store über den App-Namen suchen (wenn der TV keins liefert)."""
    n = (name or "").strip()
    if not n:
        return None
    bid = BEKANNT.get(n.lower())
    if bid:
        r = await atv_icon(bid, sitzung)
        if r:
            return r
    async with sitzung.get("https://itunes.apple.com/search", params={"term": n, "country": "de", "entity": "software", "limit": 5}) as r:
        d = await r.json(content_type=None)
    for erg in d.get("results", []):
        if n.lower() in (erg.get("trackName") or "").lower():
            url = (erg.get("artworkUrl512") or erg.get("artworkUrl100") or "").replace("512x512bb", "128x128bb").replace("100x100bb", "128x128bb")
            if url:
                async with sitzung.get(url) as r2:
                    if r2.status == 200:
                        return await r2.read(), r2.headers.get("Content-Type", "image/jpeg")
    return None


async def icon(req):
    g, app_id = req.match_info["g"], req.match_info["id"]
    eigen = eigenes_bild(g, app_id)
    if eigen:
        with open(eigen, "rb") as f:
            return web.Response(body=f.read(), content_type="image/jpeg" if eigen.endswith(".jpg") else "image/png",
                                headers={"Cache-Control": "no-cache"})
    name = g + "_" + "".join(c if c.isalnum() or c in ".-_" else "_" for c in app_id)[:120]
    pfad = os.path.join(ICONS, name)
    if os.path.exists(pfad + ".leer"):
        raise web.HTTPNotFound()
    for endung, typ in ((".png", "image/png"), (".jpg", "image/jpeg")):
        if os.path.exists(pfad + endung):
            with open(pfad + endung, "rb") as f:
                return web.Response(body=f.read(), content_type=typ, headers={"Cache-Control": "max-age=604800"})
    try:
        r = await (LGTV.icon(app_id, req.app["sitzung"]) if g == "lg" else atv_icon(app_id, req.app["sitzung"]))
    except Exception:
        r = None
    if g == "lg" and (not r or len(r[0]) < 300):  # TV liefert nichts Brauchbares → App Store
        try:
            r = await icon_nach_name(LGTV.namen.get(app_id), req.app["sitzung"])
        except Exception:
            r = None
    os.makedirs(ICONS, exist_ok=True)
    if not r:
        if g == "atv" or LGTV.namen.get(app_id):
            open(pfad + ".leer", "w").close()
        raise web.HTTPNotFound()
    endung = ".jpg" if "jpeg" in r[1] else ".png"
    with open(pfad + endung, "wb") as f:
        f.write(r[0])
    return web.Response(body=r[0], content_type=r[1].split(";")[0], headers={"Cache-Control": "max-age=604800"})


MARKEN = {"lg": "LG ThinQ", "atv": "Apple TV", "wled": "WLED"}


async def marke(req):
    t = req.match_info["t"]
    if t not in MARKEN:
        raise web.HTTPNotFound()
    pfad = os.path.join(ICONS, "marke_" + t)
    for endung, typ in ((".png", "image/png"), (".jpg", "image/jpeg")):
        if os.path.exists(pfad + endung):
            with open(pfad + endung, "rb") as f:
                return web.Response(body=f.read(), content_type=typ, headers={"Cache-Control": "max-age=604800"})
    try:
        r = await icon_nach_name(MARKEN[t], req.app["sitzung"])
    except Exception:
        r = None
    if not r:
        raise web.HTTPNotFound()
    os.makedirs(ICONS, exist_ok=True)
    with open(pfad + (".jpg" if "jpeg" in r[1] else ".png"), "wb") as f:
        f.write(r[0])
    return web.Response(body=r[0], content_type=r[1].split(";")[0], headers={"Cache-Control": "max-age=604800"})


async def bildsuche(req):
    """App-Store-Symbole zur Auswahl (iPhone/iPad- und Mac-Apps)."""
    q = req.query.get("q", "").strip()
    if not q:
        return web.json_response([])
    erg, gesehen = [], set()
    for entity, n in (("software", 12), ("macSoftware", 6)):
        try:
            async with req.app["sitzung"].get("https://itunes.apple.com/search",
                                              params={"term": q, "country": "de", "entity": entity, "limit": n}) as r:
                d = await r.json(content_type=None)
            for e in d.get("results", []):
                url = (e.get("artworkUrl512") or e.get("artworkUrl100") or "").replace("512x512bb", "128x128bb").replace("100x100bb", "128x128bb")
                if url and url not in gesehen:
                    gesehen.add(url)
                    erg.append({"name": e.get("trackName", ""), "bild": url})
        except Exception:
            pass
    return web.json_response(erg)


async def bild(req):
    """Eigenes Bild für einen Eintrag: App-Store-Suche per Name, hochgeladenes Foto oder entfernen."""
    g = req.match_info["g"]
    os.makedirs(ICONS, exist_ok=True)
    if req.content_type.startswith("multipart/"):
        form = await req.post()
        app_id, datei = str(form.get("id")), form.get("datei")
        daten = datei.file.read() if datei is not None else b""
        if not daten or len(daten) > 8 * 1024 * 1024:
            return web.json_response({"ok": False, "text": "Bild fehlt oder zu groß"}, status=400)
        typ = ".png" if daten[:4] == b"\x89PNG" else ".jpg"
    else:
        d = await req.json()
        app_id = str(d.get("id"))
        if d.get("url"):
            url = str(d["url"])
            from urllib.parse import urlparse
            if not urlparse(url).hostname or not urlparse(url).hostname.endswith("mzstatic.com"):
                return web.json_response({"ok": False, "text": "Ungültige Bildadresse"}, status=400)
            async with req.app["sitzung"].get(url) as r:
                daten = await r.read()
            typ = ".png" if daten[:4] == b"\x89PNG" else ".jpg"
            for e in (".png", ".jpg"):
                try:
                    os.remove(os.path.join(ICONS, bild_name(g, app_id) + e))
                except OSError:
                    pass
            with open(os.path.join(ICONS, bild_name(g, app_id) + typ), "wb") as f:
                f.write(daten)
            return web.json_response({"ok": True, "text": "Bild gespeichert"})
        if d.get("weg"):
            for e in (".png", ".jpg"):
                try:
                    os.remove(os.path.join(ICONS, bild_name(g, app_id) + e))
                except OSError:
                    pass
            return web.json_response({"ok": True, "text": "Bild entfernt"})
        r = await icon_nach_name(str(d.get("suche", "")), req.app["sitzung"])
        if not r:
            return web.json_response({"ok": False, "text": "Nichts gefunden"}, status=404)
        daten, typ = r[0], (".jpg" if "jpeg" in r[1] else ".png")
    for e in (".png", ".jpg"):
        try:
            os.remove(os.path.join(ICONS, bild_name(g, app_id) + e))
        except OSError:
            pass
    with open(os.path.join(ICONS, bild_name(g, app_id) + typ), "wb") as f:
        f.write(daten)
    return web.json_response({"ok": True, "text": "Bild gespeichert"})


async def leiste(req):
    g = req.match_info["g"]
    d = await req.json()
    CFG.setdefault("leiste", {})[g] = {"reihenfolge": [str(x) for x in d.get("reihenfolge", [])][:200],
                                       "versteckt": [str(x) for x in d.get("versteckt", [])][:200],
                                       "namen": {str(k): str(v)[:40] for k, v in (d.get("namen") or {}).items() if str(v).strip()}}
    speichern()
    return web.json_response({"ok": True})


async def plex_bild(req):
    try:
        r = await PLX.bild(req.query.get("p", ""))
    except Exception:
        r = None
    if not r:
        raise web.HTTPNotFound()
    return web.Response(body=r[0], content_type=r[1].split(";")[0], headers={"Cache-Control": "max-age=3600"})


async def kurz_zigbee(req):
    a = req.match_info["a"]
    try:
        text = await asyncio.wait_for(ZIG.aktion(a, None, req.match_info["name"]), 10)
        return web.Response(text=text if text != "ok" else "Erledigt")
    except Exception as e:
        return web.Response(text=f"Fehler: {e}", status=400)


async def strom_verlauf(req):
    return web.json_response(STR.verlauf(req.match_info["name"]))


async def einstellung(req):
    """Timer, Kino-Licht, Strompreis."""
    d = await req.json()
    try:
        if "timer" in d:
            return web.json_response({"ok": True, "text": SCHLAF.stellen(d["timer"].get("minuten"), d["timer"].get("ziele"))})
        if "kino" in d:
            k = CFG.setdefault("kino", {})
            for f in ("an", "dunkel", "pause"):
                if f in d["kino"]:
                    k[f] = d["kino"][f] if f == "an" else max(1, min(100, int(d["kino"][f])))
            speichern()
            return web.json_response({"ok": True, "text": "Kino-Licht " + ("an" if k.get("an") else "aus")})
        if "strompreis" in d:
            CFG["strompreis"] = max(0.0, min(2.0, float(d["strompreis"])))
            speichern()
            return web.json_response({"ok": True, "text": "Strompreis gespeichert"})
    except Exception as e:
        return web.json_response({"ok": False, "text": str(e)}, status=400)
    return web.json_response({"ok": False, "text": "nichts zu tun"}, status=400)


async def gesund(_):
    return web.json_response({"ok": True, "lg": LGTV.status, "atv": APPLE.status})


async def start(app):
    app["sitzung"] = ClientSession(timeout=ClientTimeout(total=8))
    asyncio.create_task(LGTV.schleife())
    asyncio.create_task(APPLE.schleife())
    asyncio.create_task(LICHT.schleife())
    asyncio.create_task(ZIG.schleife())
    asyncio.create_task(PLX.schleife())
    asyncio.create_task(SL.schleife())
    asyncio.create_task(STR.schleife())
    asyncio.create_task(KIN.schleife())


async def atv_touch(req):
    """Touchfeld live: Fingerbewegung wie auf dem Touchpad der Siri-Remote (Wischen, Spulen in der Zeitleiste).
    Nachrichten: [phase, x, y] mit phase 1=Druck, 3=Halten/Bewegen, 4=Loslassen, x/y 0..1000."""
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(req)
    phasen = {1: TouchAction.Press, 3: TouchAction.Hold, 4: TouchAction.Release}
    async for m in ws:
        if m.type != web.WSMsgType.TEXT:
            continue
        try:
            ph, x, y = json.loads(m.data)
            if APPLE.atv is not None and int(ph) in phasen:
                await APPLE.atv.touch.action(int(x), int(y), phasen[int(ph)])
        except Exception as e:
            LOG.info("Touch: %s", e)
    return ws


def main():
    app = web.Application(client_max_size=10 * 1024 * 1024)
    app.on_startup.append(start)
    app.router.add_get("/", datei("index.html", "text/html"))
    app.router.add_get("/icon.png", datei("icon.png", "image/png"))
    app.router.add_get("/manifest.webmanifest", datei("manifest.webmanifest", "application/manifest+json"))
    app.router.add_get("/gesund", gesund)
    app.router.add_get("/api/zustand", zustand)
    app.router.add_post("/api/einstellung", einstellung)  # vor /api/{g}, sonst fängt das die Anfrage ab
    app.router.add_get("/api/atv/touch", atv_touch)
    app.router.add_post("/api/{g}/koppeln", koppeln)
    app.router.add_post("/api/{g}/leiste", leiste)
    app.router.add_post("/api/{g}/bild", bild)
    app.router.add_get("/api/bildsuche", bildsuche)
    app.router.add_post("/api/{g}", aktion)
    app.router.add_get("/api/{g}/icon/{id}", icon)
    app.router.add_get("/api/marke/{t}", marke)
    app.router.add_get("/k/wled/{name}/{a}", kurz_wled)
    app.router.add_get("/k/zigbee/{name}/{a}", kurz_zigbee)
    app.router.add_get("/api/plex/bild", plex_bild)
    app.router.add_get("/api/strom/{name}", strom_verlauf)
    app.router.add_get("/k/{g}/{a}", kurzbefehl)
    LOG.info("Fernwerk läuft auf Port %s", PORT)
    web.run_app(app, port=PORT, print=None, access_log=None)


if __name__ == "__main__":
    main()
