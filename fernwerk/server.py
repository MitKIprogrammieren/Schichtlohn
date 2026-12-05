"""Fernwerk – schlichte Fernbedienung für LG-TV (webOS) und Apple TV, direkt im Heimnetz.

Läuft auf dem Proxmox-NUC (LXC „werke“) mit network_mode: host, damit Wake-on-LAN,
SSDP und mDNS funktionieren. Kein Home Assistant nötig.

Daten (Schlüssel, IPs) in /daten/fernwerk.json.
Kurzbefehle (für das iPhone-Kontrollzentrum): GET /k/<lg|atv>/<aktion>
"""
import asyncio
import json
import logging
import os
import socket

from aiohttp import ClientSession, ClientTimeout, web
from aiowebostv import WebOsClient
from aiowebostv.buttons import BUTTONS
import pyatv
from pyatv.const import InputAction, PowerState, Protocol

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

    async def suchen(self):
        loop = asyncio.get_running_loop()
        a = CFG.get("atv", {})
        host = a.get("host") or os.environ.get("ATV_HOST") or ip_aus_arp(ATV_MACS)
        ergebnisse = []
        if host:
            ergebnisse = await pyatv.scan(loop, hosts=[host], timeout=5)
        if not ergebnisse:
            ergebnisse = await pyatv.scan(loop, timeout=6)
        passend = [k for k in ergebnisse if k.get_service(Protocol.Companion)]
        if a.get("id"):
            genau = [k for k in passend if k.identifier == a["id"] or a["id"] in (k.all_identifiers or [])]
            passend = genau or passend
        apple = [k for k in passend if "TV" in str(k.device_info.model) or "tvOS" in str(k.device_info.operating_system)]
        konf = (apple or passend or [None])[0]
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
        elif a == "vor10":
            await rc.skip_forward(10)
        elif a == "zurueck10":
            await rc.skip_backward(10)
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


def time_now():
    import time
    return time.time()


LGTV = LG()
APPLE = ATV()
LICHT = WLED()
GERAETE = {"lg": LGTV, "atv": APPLE}


# ------------------------------------------------------------------ Web
def datei(name, typ):
    async def h(_):
        with open(os.path.join(ORDNER, name), "rb") as f:
            return web.Response(body=f.read(), content_type=typ, headers={"Cache-Control": "no-cache"})
    return h


async def zustand(_):
    return web.json_response({"lg": LGTV.zustand(), "atv": APPLE.zustand(), "wled": LICHT.zustand()})


async def aktion(req):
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


async def gesund(_):
    return web.json_response({"ok": True, "lg": LGTV.status, "atv": APPLE.status})


async def start(app):
    app["sitzung"] = ClientSession(timeout=ClientTimeout(total=8))
    asyncio.create_task(LGTV.schleife())
    asyncio.create_task(APPLE.schleife())
    asyncio.create_task(LICHT.schleife())


def main():
    app = web.Application(client_max_size=10 * 1024 * 1024)
    app.on_startup.append(start)
    app.router.add_get("/", datei("index.html", "text/html"))
    app.router.add_get("/icon.png", datei("icon.png", "image/png"))
    app.router.add_get("/manifest.webmanifest", datei("manifest.webmanifest", "application/manifest+json"))
    app.router.add_get("/gesund", gesund)
    app.router.add_get("/api/zustand", zustand)
    app.router.add_post("/api/{g}/koppeln", koppeln)
    app.router.add_post("/api/{g}/leiste", leiste)
    app.router.add_post("/api/{g}/bild", bild)
    app.router.add_get("/api/bildsuche", bildsuche)
    app.router.add_post("/api/{g}", aktion)
    app.router.add_get("/api/{g}/icon/{id}", icon)
    app.router.add_get("/api/marke/{t}", marke)
    app.router.add_get("/k/wled/{name}/{a}", kurz_wled)
    app.router.add_get("/k/{g}/{a}", kurzbefehl)
    LOG.info("Fernwerk läuft auf Port %s", PORT)
    web.run_app(app, port=PORT, print=None, access_log=None)


if __name__ == "__main__":
    main()
