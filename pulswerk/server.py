"""Pulswerk – Echtzeit-Auslastung des Proxmox-NUC.

Liefert index.html aus und unter /api/werte die Werte des Host-Messdiensts (sensor.py auf dem
Proxmox-Host), ergänzt um CPU und RAM jedes Docker-Containers in CT 100. Nur lesend."""
import glob
import http.client
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8088"))
SENSOR = os.environ.get("SENSOR", "http://192.168.1.5:9105/werte")
HTML = os.environ.get("HTML", os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"))
CG = os.environ.get("CG", "/cg")
SOCK = "/var/run/docker.sock"
NETZ = os.environ.get("NETZ", "http://127.0.0.1:8098").rstrip("/")
PIWERK = os.environ.get("PIWERK", "http://127.0.0.1:8085").rstrip("/")
NAMEN = {"zeit": 0, "namen": {}}
ALT = {}
SPERRE = threading.Lock()


class UnixVerbindung(http.client.HTTPConnection):
    def __init__(self):
        super().__init__("localhost", timeout=3)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(3)
        self.sock.connect(SOCK)


def docker_namen():
    if time.time() - NAMEN["zeit"] < 30:
        return NAMEN["namen"]
    try:
        c = UnixVerbindung()
        c.request("GET", "/containers/json")
        liste = json.loads(c.getresponse().read())
        NAMEN["namen"] = {x["Id"]: x["Names"][0].lstrip("/") for x in liste}
    except Exception:
        pass
    NAMEN["zeit"] = time.time()
    return NAMEN["namen"]


def lesen(pfad):
    try:
        with open(pfad) as f:
            return f.read()
    except OSError:
        return ""


def container():
    """CPU (in % des ganzen NUC) und RAM je Docker-Container aus den cgroups."""
    namen = docker_namen()
    jetzt = time.time()
    kerne = os.cpu_count() or 1
    erg = []
    with SPERRE:
        for cid, name in namen.items():
            pfade = glob.glob(f"{CG}/**/docker-{cid}.scope", recursive=True) or glob.glob(f"{CG}/**/{cid}", recursive=True)
            if not pfade:
                continue
            p = pfade[0]
            u = re.search(r"usage_usec (\d+)", lesen(p + "/cpu.stat"))
            usec = int(u.group(1)) if u else 0
            alt = ALT.get(cid)
            cpu = None
            if alt and jetzt > alt[0]:
                cpu = round(max(0, usec - alt[1]) / ((jetzt - alt[0]) * 1e6 * kerne) * 100, 1)
            ALT[cid] = (jetzt, usec)
            ram = lesen(p + "/memory.current").strip()
            erg.append({"name": name, "cpu": cpu, "ram": int(ram) if ram.isdigit() else 0})
    return sorted(erg, key=lambda x: -(x["cpu"] or 0))


# ---------- Verlauf: läuft immer mit, auch wenn keine Seite offen ist ----------
DATEN = os.environ.get("DATEN", "/daten")
VERLAUF_DATEI = os.path.join(DATEN, "verlauf.json")
KURZ = []          # alle 5 s, letzte Stunde: [zeit, cpu, temp, rx, tx]
LANG = []          # je Minute, 30 Tage:     [zeit, cpu, temp, rx, tx, temp_max]
MINUTE = []


def prozessor_temp(t):
    t = [x for x in (t or []) if -20 < x.get("grad", -999) < 130]
    for x in t:
        if "package" in x.get("name", "").lower():
            return x["grad"]
    kerne = [x["grad"] for x in t if x.get("quelle") == "coretemp"]
    return max(kerne) if kerne else None


def verlauf_laden():
    try:
        with open(VERLAUF_DATEI) as f:
            LANG.extend(json.load(f)[-43200:])
    except (OSError, ValueError):
        pass


def verlauf_sichern():
    try:
        os.makedirs(DATEN, exist_ok=True)
        with open(VERLAUF_DATEI + ".tmp", "w") as f:
            json.dump(LANG, f, separators=(",", ":"))
        os.replace(VERLAUF_DATEI + ".tmp", VERLAUF_DATEI)
    except OSError:
        pass


def verlauf_schleife():
    gesichert = time.time()
    while True:
        try:
            with urllib.request.urlopen(SENSOR, timeout=3) as r:
                d = json.loads(r.read())
            p = [round(time.time()), d.get("cpu"), prozessor_temp(d.get("temperaturen")), d.get("netz_rx"), d.get("netz_tx")]
            # kurze Logzeile alle 10 s (zum Nachsehen per Container-Log)
            if p[0] % 10 < 5:
                top = ", ".join(f'{x["name"]}@{x["gast"]} {x["cpu"]}%' for x in (d.get("prozesse") or [])[:4])
                print(f'{time.strftime("%H:%M:%S")} cpu {p[1]}% temp {p[2]} kerne {d.get("kerne_last")} | {top or "keine Programmliste (alter Messdienst)"}', flush=True)
            with SPERRE:
                KURZ.append(p)
                del KURZ[:-720]
                MINUTE.append(p)
                if p[0] // 60 != MINUTE[0][0] // 60:
                    alt = MINUTE[:-1]
                    del MINUTE[:-1]
                    if alt:
                        mittel = lambda i: round(sum(x[i] or 0 for x in alt) / len(alt), 1)
                        temps = [x[2] for x in alt if x[2] is not None]
                        LANG.append([alt[0][0] // 60 * 60, mittel(1), round(sum(temps) / len(temps), 1) if temps else None,
                                     round(mittel(3)), round(mittel(4)), max(temps) if temps else None])
                        del LANG[:-43200]
        except Exception:
            pass
        if time.time() - gesichert > 300:
            verlauf_sichern()
            gesichert = time.time()
        time.sleep(5)


def verlauf(bereich):
    jetzt = time.time()
    with SPERRE:
        if bereich == "1h":
            return {"punkte": list(KURZ), "schritt": 5}
        sek = {"6h": 6 * 3600, "24h": 86400, "7t": 7 * 86400, "30t": 30 * 86400}.get(bereich, 86400)
        daten = [x for x in LANG if x[0] >= jetzt - sek]
    # auf höchstens ~400 Punkte zusammenfassen (Mittel, Temperatur-Spitze bleibt erhalten)
    n = max(1, len(daten) // 400)
    erg = []
    for i in range(0, len(daten), n):
        g = daten[i:i + n]
        temps = [x[2] for x in g if x[2] is not None]
        spitzen = [x[5] for x in g if x[5] is not None]
        erg.append([g[0][0], round(sum(x[1] or 0 for x in g) / len(g), 1), round(sum(temps) / len(temps), 1) if temps else None,
                    round(sum(x[3] or 0 for x in g) / len(g)), round(sum(x[4] or 0 for x in g) / len(g)), max(spitzen) if spitzen else None])
    return {"punkte": erg, "schritt": 60 * n}


# ---------- Plan: Heimnetz-Übersicht mit Live-Erreichbarkeit ----------
# Feste Beschreibung des Heimnetzes. Überschreibbar mit /daten/plan.json (gleiches Format).
# Feste Beschreibung des Heimnetzes (nur lokale Adressen). Private Adressen für unterwegs
# (Tailscale, Nabu Casa) kommen aus /plan.json bzw. /daten/plan.json und stehen nicht im Repo.
PLAN = {
    "geraete": [
        {
            "id": "fritz",
            "name": "FritzBox",
            "rolle": "Router · verteilt Adressen",
            "ip": "192.168.1.1",
            "ports": [
                80,
                443
            ],
            "art": "router",
            "url": "http://192.168.1.1"
        },
        {
            "id": "dscloud",
            "name": "DsCLoud",
            "rolle": "Synology DS718+ · Dateien & Backups",
            "ip": "192.168.1.4",
            "ports": [
                4001,
                5000,
                5001,
                443
            ],
            "art": "nas",
            "url": "https://192.168.1.4:4001"
        },
        {
            "id": "ds2",
            "name": "DS1819+",
            "rolle": "Synology · Filme & Serien",
            "ip": "192.168.1.2",
            "ports": [
                5000,
                5001,
                4001,
                443
            ],
            "art": "nas",
            "url": "http://192.168.1.2:5000"
        },
        {
            "id": "pve",
            "name": "NUC · Proxmox",
            "rolle": "Server für alle Werke",
            "ip": "192.168.1.5",
            "ports": [
                8006
            ],
            "art": "server",
            "url": "https://192.168.1.5:8006"
        },
        {
            "id": "ha",
            "name": "Home Assistant",
            "rolle": "Smart Home",
            "ip": "192.168.1.66",
            "ports": [
                8123
            ],
            "art": "ha",
            "url": "http://192.168.1.66:8123"
        },
        {
            "id": "usv",
            "name": "USV Zinto 1000",
            "rolle": "Notstrom",
            "ip": "192.168.1.3",
            "ports": [
                80,
                443,
                3493
            ],
            "art": "usv",
            "url": "http://192.168.1.3"
        },
        {
            "id": "pihole",
            "name": "Pi-hole",
            "rolle": "Raspberry Pi · abgeschaltet",
            "ip": "192.168.1.250",
            "ports": [
                80,
                53
            ],
            "art": "pi",
            "aus": True,
            "url": "http://192.168.1.250/admin"
        },
        {
            "id": "kind",
            "name": "Kinder-Gerät",
            "rolle": "sperrbar über Home Assistant",
            "ip": "192.168.1.31",
            "ports": [],
            "art": "handy"
        }
    ],
    "gaeste": {
        "100": {
            "rolle": "Docker · alle Werke",
            "ip": "192.168.1.30",
            "url": "http://192.168.1.30:8090"
        },
        "101": {
            "rolle": "AdGuard · Werbeblocker & DNS",
            "ip": "192.168.1.34",
            "url": "http://192.168.1.34"
        },
        "102": {
            "rolle": "JDownloader · Downloads",
            "ip": "192.168.1.37"
        },
        "103": {
            "rolle": "Plex · Filme & Serien",
            "ip": "192.168.1.21",
            "url": "http://192.168.1.21:32400/web"
        }
    },
    "werke_host": {
        "lokal": "192.168.1.30"
    },
    "unterwegs": []
}
PLAN_CACHE = {"zeit": 0, "daten": None}


def plan_laden():
    for pfad in ("/plan.json", os.path.join(DATEN, "plan.json")):
        try:
            with open(pfad) as f:
                return json.load(f)
        except (OSError, ValueError):
            continue
    return PLAN


def erreichbar(ip, ports):
    for p in ports:
        try:
            with socket.create_connection((ip, p), timeout=0.8):
                return True, p
        except OSError:
            continue
    return False, None


def docker_alle():
    try:
        c = UnixVerbindung()
        c.request("GET", "/containers/json?all=1")
        liste = json.loads(c.getresponse().read())
    except Exception:
        return []
    erg = []
    for x in liste:
        ports = sorted({p.get("PublicPort") or p.get("PrivatePort") for p in x.get("Ports") or [] if p.get("PublicPort") or p.get("PrivatePort")})
        erg.append({"name": x["Names"][0].lstrip("/"), "zustand": x.get("State"), "status": x.get("Status"),
                    "projekt": (x.get("Labels") or {}).get("com.docker.compose.project", ""), "ports": ports})
    return erg


# ---------- FritzBox-Geräteliste (TR-064): LAN/WLAN, Port, Tempo ----------
FBT = os.environ.get("FB_TR064", "http://192.168.1.1:49000").rstrip("/")
FB_ENV = os.environ.get("FB_ENV", "/fritz.env")
FRITZ = {"zeit": 0, "daten": None}


def fb_zugang():
    u, p = os.environ.get("FB_USER", ""), os.environ.get("FB_PASS", "")
    if u:
        return u, p
    for z in lesen(FB_ENV).splitlines():
        k, _, v = z.partition("=")
        if k.strip() == "FB_USER":
            u = v.strip()
        elif k.strip() == "FB_PASS":
            p = v.strip()
    return u, p


def soap(pfad, service, aktion, zugang):
    body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:' + aktion +
            ' xmlns:u="' + service + '"/></s:Body></s:Envelope>')
    mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
    mgr.add_password(None, FBT, zugang[0], zugang[1])
    op = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(mgr))
    req = urllib.request.Request(FBT + pfad, data=body.encode(), headers={
        "Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": service + "#" + aktion})
    return op.open(req, timeout=10).read().decode("utf-8", "replace")


def fritz():
    import xml.etree.ElementTree as ET
    if FRITZ["daten"] and time.time() - FRITZ["zeit"] < 30:
        return FRITZ["daten"]
    zugang = fb_zugang()
    if not zugang[0]:
        return {"ok": False, "fehler": "Keine FritzBox-Zugangsdaten"}
    try:
        x = soap("/upnp/control/hosts", "urn:dslforum-org:service:Hosts:1", "X_AVM-DE_GetHostListPath", zugang)
        pfad = re.search(r"<NewX_AVM-DE_HostListPath>(.*?)</", x).group(1)
        with urllib.request.urlopen(FBT + pfad, timeout=10) as r:
            root = ET.fromstring(r.read())
    except Exception as e:
        d = {"ok": False, "fehler": "FritzBox-Geräteliste: " + str(e)}
        FRITZ.update(zeit=time.time() - 20, daten=d)
        return d
    namen = {}
    try:
        with urllib.request.urlopen(NETZ + "/api/stand", timeout=8) as r:
            namen = {g["ip"]: g["name"] for g in json.loads(r.read()).get("geraete", []) if g.get("name")}
    except Exception:
        pass
    geraete = []
    for item in root.iter("Item"):
        d = {k.tag: (k.text or "") for k in item}
        ip, typ = d.get("IPAddress", ""), d.get("InterfaceType", "")
        try:
            tempo = int(d.get("X_AVM-DE_Speed") or 0)
        except ValueError:
            tempo = 0
        geraete.append({"ip": ip, "mac": d.get("MACAddress", ""), "name": namen.get(ip) or d.get("HostName") or ip,
                        "fritzname": d.get("HostName", ""), "aktiv": d.get("Active") == "1",
                        "art": "wlan" if "802.11" in typ else "lan" if typ == "Ethernet" else "sonst",
                        "port": d.get("X_AVM-DE_Port", ""), "tempo": tempo, "gast": d.get("X_AVM-DE_Guest") == "1",
                        "modell": d.get("X_AVM-DE_Model", "")})
    wlan = []
    for i in range(1, 5):
        try:
            x = soap(f"/upnp/control/wlanconfig{i}", f"urn:dslforum-org:service:WLANConfiguration:{i}", "GetInfo", zugang)
            g = lambda k: (re.search(f"<New{k}>(.*?)</", x) or [None, ""])[1]
            wlan.append({"nr": i, "ssid": g("SSID"), "an": g("Enable") == "1", "kanal": g("Channel"),
                         "standard": g("Standard"), "band": g("X_AVM-DE_FrequencyBand")})
        except Exception:
            pass
    daten = {"ok": True, "zeit": int(time.time()), "geraete": geraete, "wlan": wlan}
    FRITZ.update(zeit=time.time(), daten=daten)
    return daten


def plan():
    if PLAN_CACHE["daten"] and time.time() - PLAN_CACHE["zeit"] < 15:
        return PLAN_CACHE["daten"]
    p = plan_laden()
    geraete = [dict(g) for g in p.get("geraete", [])]
    ergebnisse = {}

    def pruefen(g):
        if g.get("ports"):
            ergebnisse[g["id"]] = erreichbar(g["ip"], g["ports"])

    faeden = [threading.Thread(target=pruefen, args=(g,)) for g in geraete]
    for t in faeden:
        t.start()
    for t in faeden:
        t.join(4)
    for g in geraete:
        ok, port = ergebnisse.get(g["id"], (None, None))
        g["online"] = ok
        g["port"] = port
    try:
        with urllib.request.urlopen(SENSOR, timeout=2) as r:
            s = json.loads(r.read())
    except Exception:
        s = {}
    gaeste = []
    for x in s.get("gaeste") or []:
        info = p.get("gaeste", {}).get(str(x["id"]), {})
        gaeste.append({"id": x["id"], "name": x["name"], "ram": x.get("ram"), "cpu": x.get("cpu"), **info})
    daten = {"zeit": round(time.time()), "geraete": geraete, "gaeste": sorted(gaeste, key=lambda x: x["id"]),
             "container": docker_alle(), "unterwegs": p.get("unterwegs", []), "werke_host": p.get("werke_host", {}), "sensor": bool(s), "fritz": fritz()}
    PLAN_CACHE.update(zeit=time.time(), daten=daten)
    return daten


def werte():
    try:
        with urllib.request.urlopen(SENSOR, timeout=2) as r:
            d = json.loads(r.read())
        d["sensor"] = True
    except Exception as e:
        d = {"sensor": False, "fehler": str(e)}
    d["container"] = container()
    return d


# ---------- Strom: USVs, Steckdosen, Verbrauch aus Home Assistant, Verlauf ----------
STROM_DATEI = os.path.join(DATEN, "strom.json")
STROM_VERLAUF_DATEI = os.path.join(DATEN, "strom-verlauf.json")
STROM_STANDARD = {
    "mqtt_host": "192.168.1.66", "mqtt_port": 1883, "mqtt_user": "", "mqtt_pass": "", "mqtt_basis": "zigbee2mqtt",
    "ha_url": "http://192.168.1.66:8123", "ha_token": "", "preis_ct": 30,
    "usv": [{"id": "zinto", "name": "Zinto 1000", "dosen": 8, "akku": 8, "daten": "nut"},
            {"id": "es400", "name": "APC Back-UPS ES 400", "dosen": 8, "akku": 4, "daten": "keine"}],
    "geraete": [
        {"id": "btproxy", "name": "BT-Proxy", "ort": "wand", "sensor": "", "fuehler": True},
        {"id": "h2c", "name": "H2C", "ort": "wand", "sensor": "sensor.h2c_power", "gruppe": "drucker"},
        {"id": "h2s", "name": "H2S", "ort": "wand", "sensor": "sensor.h2s_power", "gruppe": "drucker"},
        {"id": "x1c", "name": "X1C", "ort": "wand", "sensor": "sensor.x1c_power", "gruppe": "drucker"},
        {"id": "a1", "name": "A1 mini", "ort": "wand", "sensor": "sensor.a1_power", "z2m": "A1", "gruppe": "drucker"}]}
STROM_VERLAUF = []   # alle 5 Minuten: [zeit, zinto_watt, {geraet_id: watt}]
STROM_EIMER = []     # Messungen der laufenden 5 Minuten
STROM_LIVE = {"zeit": 0, "zinto": None, "waechter": None, "watt": {}, "fehler": {}}
SENSOR_STROM = SENSOR.rsplit("/", 1)[0] + "/strom"


# Steckdosen, die nicht über Zigbee laufen – direkt abgefragt, ohne Home Assistant.
# Kommen von selbst dazu, solange sie nicht im Pulswerk entfernt wurden.
STROM_FEST = [
    {"id": "h2c-ams", "name": "H2C AMS", "ort": "wand", "sensor": "", "z2m": "", "shelly": "192.168.1.20", "gruppe": "drucker"},
    {"id": "x1c-fritz", "name": "X1C 2", "ort": "wand", "sensor": "", "z2m": "", "fritz": "116300133385", "gruppe": "drucker"}]

DRUCKER_NAME = re.compile(r"^(h2[cds]|x1c?e?|x2d|p1[ps]|p2s|a1( ?mini)?|k2( ?plus)?)(\b.*)?$", re.I)


def _strom_auto(k):
    """Jede Messsteckdose, die Zigbee2MQTT meldet, kommt von selbst dazu (iMacWin, Fenster, neue Dosen …).
    Druckernamen (H2C, X1C, A1 …) landen in der Gruppe „drucker“. Im Pulswerk entfernte Dosen bleiben weg.
    Dazu die festen WLAN-/DECT-Dosen aus STROM_FEST (Shelly, FRITZ!)."""
    weg = {str(n).lower() for n in k.get("ausgeblendet", [])}
    da = {(g.get("shelly") or g.get("fritz") or "").lower() for g in k["geraete"]} - {""}
    namen_da = {str(g.get("name", "")).lower() for g in k["geraete"]}
    for f in STROM_FEST:
        schl = (f.get("shelly") or f.get("fritz")).lower()
        if schl in da or f["name"].lower() in weg or f["name"].lower() in namen_da:
            continue
        g = dict(f, fuehler=False, auto=True)
        while g["id"] in {x["id"] for x in k["geraete"]}:
            g["id"] += "x"
        k["geraete"].append(g)
    try:
        with SPERRE:
            namen = sorted(MQTT["geraete"])
    except NameError:
        return k
    bekannt = {str(g.get("z2m") or g.get("name") or "").lower() for g in k["geraete"]}
    weg = {str(n).lower() for n in k.get("ausgeblendet", [])}
    ids = {g["id"] for g in k["geraete"]}
    for n in namen:
        if n.lower() in bekannt or n.lower() in weg:
            continue
        gid = re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-")[:30] or "geraet"
        while gid in ids:
            gid += "x"
        ids.add(gid)
        k["geraete"].append({"id": gid, "name": n[:40], "ort": "wand", "sensor": "", "z2m": n, "fuehler": False,
                             "gruppe": "drucker" if DRUCKER_NAME.match(n.strip()) else "", "auto": True})
    return k


def strom_konfig():
    try:
        with open(STROM_DATEI) as f:
            k = json.load(f)
        k = {**STROM_STANDARD, **k}
    except (OSError, ValueError):
        k = json.loads(json.dumps(STROM_STANDARD))
    k["geraete"] = list(k["geraete"])
    # ohne eigenen Eintrag: MQTT-Zugang aus dem Stack (derselbe wie beim Fernwerk)
    if not k.get("mqtt_user") and os.environ.get("MQTT_USER"):
        k["mqtt_user"], k["mqtt_pass"] = os.environ["MQTT_USER"], os.environ.get("MQTT_PASS", "")
    return _strom_auto(k)


def strom_speichern(neu):
    k = strom_konfig()
    if "ha_url" in neu:
        u = str(neu["ha_url"]).strip().rstrip("/")
        if u and not re.match(r"^https?://[\w.\-:]+$", u):
            raise ValueError("Home-Assistant-Adresse sieht falsch aus")
        k["ha_url"] = u
    if neu.get("ha_token"):
        k["ha_token"] = str(neu["ha_token"]).strip()
    if "mqtt_host" in neu:
        h = str(neu["mqtt_host"]).strip()
        if h and not re.fullmatch(r"[\w.\-]{1,64}", h):
            raise ValueError("MQTT-Adresse sieht falsch aus")
        k["mqtt_host"] = h
    if "mqtt_port" in neu:
        k["mqtt_port"] = max(1, min(65535, int(neu["mqtt_port"] or 1883)))
    if "mqtt_user" in neu:
        k["mqtt_user"] = str(neu["mqtt_user"]).strip()[:80]
    if neu.get("mqtt_pass"):
        k["mqtt_pass"] = str(neu["mqtt_pass"])[:200]
    if "mqtt_basis" in neu:
        b = str(neu["mqtt_basis"]).strip().strip("/") or "zigbee2mqtt"
        if not re.fullmatch(r"[\w\-/]{1,60}", b):
            raise ValueError("MQTT-Basisthema sieht falsch aus")
        k["mqtt_basis"] = b
    if any(x in neu for x in ("mqtt_host", "mqtt_port", "mqtt_user", "mqtt_pass", "mqtt_basis")):
        MQTT_NEU.set()
    if neu.get("ha_token_loeschen"):
        k["ha_token"] = ""
    if "preis_ct" in neu:
        k["preis_ct"] = max(0.0, min(200.0, float(neu["preis_ct"])))
    if "geraete" in neu:
        orte = {"wand"} | {f'{u["id"]}:{n}' for u in k["usv"] for n in range(1, u["dosen"] + 1)}
        liste, ids, belegt = [], set(), set()
        for g in neu["geraete"][:80]:
            name = str(g.get("name", "")).strip()[:40]
            if not name:
                continue
            gid = re.sub(r"[^a-z0-9]+", "-", str(g.get("id") or name).lower()).strip("-")[:30] or "geraet"
            while gid in ids:
                gid += "x"
            ort = g.get("ort") if g.get("ort") in orte else "wand"
            if ort != "wand" and ort in belegt:
                raise ValueError(f"Dose {ort} ist doppelt belegt")
            belegt.add(ort)
            sensor = str(g.get("sensor") or "").strip()
            if sensor and not re.fullmatch(r"sensor\.[a-z0-9_]+", sensor):
                raise ValueError("Messsteckdose muss eine sensor.…-Entität sein: " + sensor)
            ids.add(gid)
            z2m = str(g.get("z2m") or "").strip()[:60]
            if z2m and ("#" in z2m or "+" in z2m):
                raise ValueError("Zigbee2MQTT-Name darf kein # oder + enthalten")
            shelly = str(g.get("shelly") or "").strip()
            if shelly and not re.fullmatch(r"[A-Za-z0-9.\-]{3,64}(:\d{1,5})?", shelly):
                raise ValueError("Shelly-Adresse sieht falsch aus: " + shelly)
            ain = re.sub(r"\s+", "", str(g.get("fritz") or ""))
            if ain and not re.fullmatch(r"[0-9A-Fa-f:\-]{5,20}", ain):
                raise ValueError("FRITZ!-AIN sieht falsch aus (steht auf der Steckdose, z. B. 11630 0133385)")
            liste.append({"id": gid, "name": name, "ort": ort, "sensor": sensor, "z2m": z2m, "shelly": shelly, "fritz": ain,
                          "fuehler": bool(g.get("fuehler")), "gruppe": "drucker" if g.get("gruppe") == "drucker" else ""})
        # Dosen aus Zigbee2MQTT, die beim Speichern fehlen, wurden bewusst entfernt – nicht wieder automatisch aufnehmen
        drin = {str(g["z2m"] or g["name"]).lower() for g in liste}
        with SPERRE:
            gemeldet = list(MQTT["geraete"])
        fest = [f["name"] for f in STROM_FEST if not any((g.get("shelly") or g.get("fritz") or "").lower() == (f.get("shelly") or f.get("fritz")).lower() for g in liste)]
        weg = {str(n) for n in k.get("ausgeblendet", [])} | {n for n in gemeldet + fest if n.lower() not in drin}
        k["ausgeblendet"] = sorted(n for n in weg if n.lower() not in drin)
        k["geraete"] = liste
    os.makedirs(DATEN, exist_ok=True)
    with open(STROM_DATEI + ".tmp", "w") as f:
        json.dump(k, f, indent=1)
    os.replace(STROM_DATEI + ".tmp", STROM_DATEI)
    return k


# ---------- MQTT direkt (Zigbee2MQTT), ohne Home Assistant – kleines MQTT-3.1.1 nur mit der Standardbibliothek ----------
MQTT = {"verbunden": False, "fehler": "", "geraete": {}}   # geraete: Name → {"w": Watt (None = noch nichts gemeldet), "t": Zeit, "an": bool}


def _z2m_messdosen(liste):
    """Alle Geräte aus zigbee2mqtt/bridge/devices, die eine Leistung (power) melden können."""
    def hat_power(feat):
        for f in feat or []:
            if f.get("property") == "power" or hat_power(f.get("features")):
                return True
        return False
    namen = []
    for d in liste if isinstance(liste, list) else []:
        if d.get("type") == "Coordinator" or d.get("disabled"):
            continue
        if hat_power((d.get("definition") or {}).get("exposes")) and d.get("friendly_name"):
            namen.append(d["friendly_name"])
    return namen
MQTT_NEU = threading.Event()


def _mqtt_text(t):
    b = t.encode()
    return len(b).to_bytes(2, "big") + b


def _mqtt_paket(typ, inhalt):
    n, laenge = len(inhalt), b""
    while True:
        byte = n % 128
        n //= 128
        laenge += bytes([byte | (0x80 if n else 0)])
        if not n:
            return bytes([typ]) + laenge + inhalt


def _mqtt_lesen(sock):
    kopf = sock.recv(1)
    if not kopf:
        raise OSError("Broker hat die Verbindung beendet")
    n, faktor = 0, 1
    while True:
        b = sock.recv(1)
        if not b:
            raise OSError("Broker hat die Verbindung beendet")
        n += (b[0] & 0x7F) * faktor
        faktor *= 128
        if not b[0] & 0x80:
            break
    daten = b""
    while len(daten) < n:
        teil = sock.recv(n - len(daten))
        if not teil:
            raise OSError("Broker hat die Verbindung beendet")
        daten += teil
    return kopf[0], daten


def mqtt_schleife():
    import socket
    while True:
        k = strom_konfig()
        MQTT_NEU.clear()
        if not k.get("mqtt_host"):
            MQTT.update(verbunden=False, fehler="")
            MQTT_NEU.wait(30)
            continue
        basis = k.get("mqtt_basis") or "zigbee2mqtt"
        try:
            with socket.create_connection((k["mqtt_host"], int(k.get("mqtt_port") or 1883)), timeout=8) as s:
                flags, nutz = 0x02, _mqtt_text("pulswerk-" + str(os.getpid()))
                if k.get("mqtt_user"):
                    flags |= 0x80
                    nutz += _mqtt_text(k["mqtt_user"])
                    if k.get("mqtt_pass"):
                        flags |= 0x40
                        nutz += _mqtt_text(k["mqtt_pass"])
                s.sendall(_mqtt_paket(0x10, _mqtt_text("MQTT") + bytes([4, flags]) + (60).to_bytes(2, "big") + nutz))
                typ, d = _mqtt_lesen(s)
                if typ >> 4 != 2 or len(d) < 2 or d[1] != 0:
                    code = d[1] if len(d) > 1 else -1
                    raise OSError({4: "Benutzer oder Passwort falsch", 5: "Zugang verweigert – MQTT-Benutzer eintragen"}.get(code, f"Anmeldung abgelehnt ({code})"))
                s.sendall(_mqtt_paket(0x82, (1).to_bytes(2, "big") + _mqtt_text(basis + "/+") + b"\x00"
                                      + _mqtt_text(basis + "/bridge/devices") + b"\x00"))
                # aktuelle Werte der eingetragenen Stecker gleich anfragen (sonst erst beim nächsten Bericht)
                for g in k.get("geraete", []):
                    name = g.get("z2m") or g.get("name")
                    if name and g.get("z2m"):
                        s.sendall(_mqtt_paket(0x30, _mqtt_text(f"{basis}/{name}/get") + b'{"power":""}'))
                MQTT.update(verbunden=True, fehler="")
                s.settimeout(5)
                letzter_ping = time.time()
                while not MQTT_NEU.is_set():
                    if time.time() - letzter_ping > 30:
                        s.sendall(b"\xc0\x00")
                        letzter_ping = time.time()
                    try:
                        typ, d = _mqtt_lesen(s)
                    except socket.timeout:
                        continue
                    if typ >> 4 != 3:
                        continue
                    tl = int.from_bytes(d[:2], "big")
                    thema = d[2:2 + tl].decode("utf-8", "replace")
                    rest = d[2 + tl + (2 if (typ >> 1) & 3 else 0):]
                    name = thema[len(basis) + 1:]
                    if name == "bridge/devices":
                        # alle Messsteckdosen kennen – auch die, die gerade nichts melden (aus, offline)
                        try:
                            dosen = _z2m_messdosen(json.loads(rest))
                        except ValueError:
                            continue
                        with SPERRE:
                            neu = [n for n in dosen if n not in MQTT["geraete"]]
                            for n in neu:
                                MQTT["geraete"][n] = {"w": None, "t": 0}
                        for n in neu:
                            s.sendall(_mqtt_paket(0x30, _mqtt_text(f"{basis}/{n}/get") + b'{"power":"","state":""}'))
                        continue
                    if not name or name.startswith("bridge"):
                        continue
                    try:
                        j = json.loads(rest)
                    except ValueError:
                        continue
                    if not isinstance(j, dict):
                        continue
                    with SPERRE:
                        alt = MQTT["geraete"].get(name)
                        if isinstance(j.get("power"), (int, float)):
                            MQTT["geraete"][name] = alt = {**(alt or {}), "w": round(float(j["power"]), 1), "t": time.time()}
                        if alt is not None and j.get("state") in ("ON", "OFF"):
                            alt["an"] = j["state"] == "ON"
        except Exception as e:
            MQTT.update(verbunden=False, fehler=str(e) or e.__class__.__name__)
        MQTT_NEU.wait(20)


def mqtt_watt(k):
    """Watt je Gerät aus Zigbee2MQTT. Ohne eingetragenen Namen wird der Gerätename versucht (H2C → H2C)."""
    with SPERRE:
        seen = dict(MQTT["geraete"])
    klein = {n.lower(): n for n in seen}
    erg = {}
    for g in k["geraete"]:
        name = g.get("z2m") or klein.get(g["name"].lower())
        v = seen.get(name) if name else None
        if v and v.get("w") is not None and (MQTT["verbunden"] or time.time() - v["t"] < 900):
            erg[g["id"]] = v["w"]
    return erg


def mqtt_schaltzustand(k):
    with SPERRE:
        seen = dict(MQTT["geraete"])
    klein = {n.lower(): n for n in seen}
    erg = {}
    for g in k["geraete"]:
        name = g.get("z2m") or klein.get(g["name"].lower())
        v = seen.get(name) if name else None
        if v and "an" in v:
            erg[g["id"]] = v["an"]
    return erg


# ---------- WLAN- und DECT-Steckdosen direkt: Shelly (Gen1 und Gen2+) und FRITZ!DECT über die FritzBox ----------
class DoseFehler(Exception):
    """Fehler mit Klartext für die Anzeige."""


SHELLY_GEN = {}   # Adresse → 1 oder 2
FB_URL = os.environ.get("FB_URL", "http://192.168.1.1").rstrip("/")
FB_SID = {"sid": "", "zeit": 0}


def _json_holen(url, timeout=4):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "pulswerk"}), timeout=timeout) as r:
        return json.loads(r.read())


def shelly_lesen(adr):
    """→ (Watt, an). Probiert die alte Schnittstelle (/status) und die neue (/rpc)."""
    basis = "http://" + adr
    if SHELLY_GEN.get(adr) != 2:
        try:
            d = _json_holen(basis + "/status")
            if "meters" in d or "relays" in d:
                SHELLY_GEN[adr] = 1
                m, r = (d.get("meters") or [{}])[0], (d.get("relays") or [{}])[0]
                return (round(float(m["power"]), 1) if "power" in m else None), r.get("ison")
        except urllib.error.HTTPError:
            pass
    d = _json_holen(basis + "/rpc/Switch.GetStatus?id=0")
    SHELLY_GEN[adr] = 2
    return (round(float(d["apower"]), 1) if "apower" in d else None), d.get("output")


def _fb_anmelden():
    # nach einer abgelehnten Anmeldung 10 Minuten Ruhe – sonst sperrt die FritzBox die Anmeldung immer länger
    if time.time() < FB_SID.get("ruhe_bis", 0):
        raise DoseFehler(FB_SID.get("fehler") or "FritzBox-Anmeldung pausiert")
    try:
        return _fb_anmelden_jetzt()
    except Exception as e:
        FB_SID.update(ruhe_bis=time.time() + 600, fehler=str(e) if isinstance(e, DoseFehler) else "FritzBox nicht erreichbar")
        raise


def _fb_anmelden_jetzt():
    import hashlib
    import xml.etree.ElementTree as ET
    u, p = fb_zugang()
    if not u and not p:
        raise DoseFehler("FritzBox-Zugang fehlt (fritz.env)")
    x = ET.fromstring(urllib.request.urlopen(FB_URL + "/login_sid.lua?version=2", timeout=6).read())
    ch = x.findtext("Challenge") or ""
    if ch.startswith("2$"):
        _, i1, s1, i2, s2 = ch.split("$")
        h1 = hashlib.pbkdf2_hmac("sha256", p.encode(), bytes.fromhex(s1), int(i1))
        antwort = s2 + "$" + hashlib.pbkdf2_hmac("sha256", h1, bytes.fromhex(s2), int(i2)).hex()
    else:
        antwort = ch + "-" + hashlib.md5((ch + "-" + p).encode("utf-16-le")).hexdigest()
    body = urllib.parse.urlencode({"username": u, "response": antwort}).encode()
    x = ET.fromstring(urllib.request.urlopen(FB_URL + "/login_sid.lua?version=2", data=body, timeout=6).read())
    sid = x.findtext("SID") or ""
    if not sid.strip("0"):
        raise DoseFehler("FritzBox-Anmeldung abgelehnt (Benutzer/Passwort in fritz.env)")
    rechte = [n.text for n in x.iter("Name")]
    if "HomeAuto" not in rechte:
        raise DoseFehler(f"FritzBox-Benutzer „{u}“ braucht das Recht „Smart Home“")
    FB_SID.update(sid=sid, zeit=time.time())
    return sid


def _fb_befehl(ain, befehl):
    for versuch in (0, 1):
        sid = FB_SID["sid"] if FB_SID["sid"] and time.time() - FB_SID["zeit"] < 900 else _fb_anmelden()
        url = FB_URL + "/webservices/homeautoswitch.lua?" + urllib.parse.urlencode({"ain": ain, "switchcmd": befehl, "sid": sid})
        try:
            with urllib.request.urlopen(url, timeout=6) as r:
                FB_SID["zeit"] = time.time()
                return r.read().decode().strip()
        except urllib.error.HTTPError as e:
            FB_SID["sid"] = ""
            if e.code != 403 or versuch:
                raise


def fritz_dose_lesen(ain):
    """→ (Watt, an). None, wenn die Dose gerade nicht mit der FritzBox verbunden ist."""
    if _fb_befehl(ain, "getswitchpresent") != "1":
        return None, None
    mw, st = _fb_befehl(ain, "getswitchpower"), _fb_befehl(ain, "getswitchstate")
    return (round(int(mw) / 1000, 1) if mw.isdigit() else None), ({"1": True, "0": False}.get(st))


def direkt_watt(k):
    """Shelly- und FRITZ!-Dosen: Watt, Schaltzustand und Fehler je Gerät."""
    watt, an, fehler = {}, {}, {}
    for g in k["geraete"]:
        try:
            if g.get("shelly"):
                w, a = shelly_lesen(g["shelly"])
            elif g.get("fritz"):
                w, a = fritz_dose_lesen(g["fritz"])
                if w is None and a is None:
                    fehler[g["id"]] = "DECT getrennt"
                    continue
            else:
                continue
        except Exception as e:
            fehler[g["id"]] = str(e) if isinstance(e, DoseFehler) else "nicht erreichbar"
            continue
        if w is not None:
            watt[g["id"]] = w
        if a is not None:
            an[g["id"]] = bool(a)
    return watt, an, fehler


def ha_watt(k):
    """Holt die Leistung aller verknüpften Messsteckdosen aus Home Assistant (in Watt)."""
    sensoren = {g["sensor"] for g in k["geraete"] if g.get("sensor")}
    if not sensoren or not k.get("ha_token") or not k.get("ha_url"):
        return {}, None   # Ersatzweg nicht eingerichtet – kein Fehler, die Dose zeigt dann „keine Daten“
    req = urllib.request.Request(k["ha_url"] + "/api/states", headers={"Authorization": "Bearer " + k["ha_token"]})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            zustaende = json.loads(r.read())
    except urllib.error.HTTPError as e:
        return {}, "Home Assistant lehnt ab (Token prüfen)" if e.code == 401 else f"Home Assistant: Fehler {e.code}"
    except Exception:
        return {}, "Home Assistant nicht erreichbar"
    erg = {}
    for z in zustaende:
        if z.get("entity_id") in sensoren:
            try:
                w = float(z.get("state"))
            except (TypeError, ValueError):
                continue
            einheit = (z.get("attributes") or {}).get("unit_of_measurement", "W")
            erg[z["entity_id"]] = round(w * 1000 if einheit == "kW" else w, 1)
    return erg, None


def strom_verlauf_laden():
    try:
        with open(STROM_VERLAUF_DATEI) as f:
            STROM_VERLAUF.extend(json.load(f)[-8640:])
    except (OSError, ValueError):
        pass


def strom_verlauf_sichern():
    try:
        with open(STROM_VERLAUF_DATEI + ".tmp", "w") as f:
            json.dump(STROM_VERLAUF, f, separators=(",", ":"))
        os.replace(STROM_VERLAUF_DATEI + ".tmp", STROM_VERLAUF_DATEI)
    except OSError:
        pass


def strom_schleife():
    gesichert = time.time()
    while True:
        k = strom_konfig()
        try:
            with urllib.request.urlopen(SENSOR_STROM, timeout=4) as r:
                waechter = json.loads(r.read())
        except Exception:
            waechter = None
        zinto = (waechter or {}).get("zinto")
        per_mqtt = mqtt_watt(k)
        per_direkt, schalter, direkt_fehler = direkt_watt(k)
        schalter = mqtt_schaltzustand(k) | schalter
        fehlen = dict(k, geraete=[g for g in k["geraete"] if g["id"] not in per_mqtt and g["id"] not in per_direkt])
        werte, fehler = ha_watt(fehlen)
        je = {g["id"]: werte[g["sensor"]] for g in fehlen["geraete"] if g.get("sensor") in werte}
        quelle = {gid: "mqtt" for gid in per_mqtt} | {gid: "ha" for gid in je} | {
            g["id"]: ("shelly" if g.get("shelly") else "fritz") for g in k["geraete"] if g["id"] in per_direkt}
        je.update(per_mqtt)
        je.update(per_direkt)
        jetzt = time.time()
        with SPERRE:
            STROM_LIVE.update(zeit=round(jetzt), zinto=zinto, waechter=waechter, watt=je, quelle=quelle, an=schalter,
                              fehler={"ha": fehler, "dosen": direkt_fehler},
                              mqtt={"verbunden": MQTT["verbunden"], "fehler": MQTT["fehler"],
                                    "namen": sorted(MQTT["geraete"])})
            STROM_EIMER.append((jetzt, zinto.get("watt") if zinto and zinto.get("ok") else None, je))
            if int(jetzt) // 300 != int(STROM_EIMER[0][0]) // 300:
                alt = STROM_EIMER[:-1]
                del STROM_EIMER[:-1]
                if alt:
                    zw = [x[1] for x in alt if x[1] is not None]
                    summe = {}
                    for _, _, d in alt:
                        for gid, w in d.items():
                            summe.setdefault(gid, []).append(w)
                    STROM_VERLAUF.append([int(alt[0][0]) // 300 * 300, round(sum(zw) / len(zw)) if zw else None,
                                          {gid: round(sum(v) / len(v), 1) for gid, v in summe.items()}])
                    del STROM_VERLAUF[:-8640]
        if jetzt - gesichert > 600:
            strom_verlauf_sichern()
            gesichert = jetzt
        time.sleep(15)


def strom_heute():
    """kWh seit Mitternacht (aus den 5-Minuten-Mitteln) – gesamt Zinto und je Gerät."""
    mitternacht = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    zinto, je = 0.0, {}
    with SPERRE:
        for t, zw, d in STROM_VERLAUF:
            if t < mitternacht:
                continue
            if zw is not None:
                zinto += zw * 5 / 60 / 1000
            for gid, w in d.items():
                je[gid] = je.get(gid, 0.0) + w * 5 / 60 / 1000
    return round(zinto, 3), {g: round(v, 3) for g, v in je.items()}


def strom_daten():
    k = strom_konfig()
    with SPERRE:
        live = json.loads(json.dumps(STROM_LIVE))
    zinto_kwh, je_kwh = strom_heute()
    oeffentlich = {x: v for x, v in k.items() if x not in ("ha_token", "mqtt_pass")}
    oeffentlich["ha_token_da"] = bool(k.get("ha_token"))
    oeffentlich["mqtt_pass_da"] = bool(k.get("mqtt_pass"))
    return {"konfig": oeffentlich, "live": live, "heute": {"zinto_kwh": zinto_kwh, "je_kwh": je_kwh}}


def strom_verlauf(bereich):
    sek = {"24h": 86400, "7t": 7 * 86400, "30t": 30 * 86400}.get(bereich, 86400)
    grenze = time.time() - sek
    with SPERRE:
        daten = [x for x in STROM_VERLAUF if x[0] >= grenze]
    n = max(1, len(daten) // 300)
    erg = []
    for i in range(0, len(daten), n):
        stueck = daten[i:i + n]
        zw = [x[1] for x in stueck if x[1] is not None]
        summe = {}
        for _, _, d in stueck:
            for gid, w in d.items():
                summe.setdefault(gid, []).append(w)
        erg.append([stueck[0][0], round(sum(zw) / len(zw)) if zw else None,
                    {g: round(sum(v) / len(v), 1) for g, v in summe.items()}])
    return {"punkte": erg}


def waechter_weiter(pfad, daten):
    req = urllib.request.Request(SENSOR.rsplit("/", 1)[0] + pfad, data=daten, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=6) as r:
            return 200, r.read()
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            return e.code, json.dumps({"ok": False, "text": "Messdienst auf dem Host ist zu alt – bitte aktualisieren"}).encode()
        return e.code, e.read()
    except Exception:
        return 502, json.dumps({"ok": False, "text": "Messdienst nicht erreichbar"}).encode()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def senden(self, code, body, typ):
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Cache-Control", "no-store")
        if self.path.startswith("/api/pi/"):  # Knopf auf dem Repetier-Display (andere Adresse) darf lesen
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path.startswith("/api/app/"):
            n = int(self.headers.get("Content-Length") or 0)
            try:
                d = json.loads(self.rfile.read(min(n, 20000)) or b"{}")
                erg = app_post(self.path.split("?")[0], d)
            except Exception as e:
                return self.senden(400, json.dumps({"ok": False, "fehler": str(e)}).encode(), "application/json")
            if erg is None:
                return self.senden(404, b'{"ok":false}', "application/json")
            return self.senden(200, json.dumps(erg).encode(), "application/json")
        if self.path.startswith("/api/pi/"):
            n = int(self.headers.get("Content-Length") or 0)
            return self.senden(*pi_weiter("POST", self.path, self.rfile.read(n) if n else b"{}"))
        if self.path.startswith("/api/netz/"):
            n = int(self.headers.get("Content-Length") or 0)
            return self.senden(*netz_weiter("POST", self.path, self.rfile.read(min(n, 10000))))
        pfad = self.path.split("?")[0]
        if pfad in ("/api/strom/einstellungen", "/api/strom/waechter", "/api/strom/probe"):
            n = int(self.headers.get("Content-Length") or 0)
            roh = self.rfile.read(min(n, 50000))
            if pfad == "/api/strom/waechter":
                return self.senden(*waechter_weiter("/strom", roh), "application/json")
            if pfad == "/api/strom/probe":
                return self.senden(*waechter_weiter("/strom/probe", roh), "application/json")
            try:
                strom_speichern(json.loads(roh or b"{}"))
                return self.senden(200, json.dumps({"ok": True, **strom_daten()}).encode(), "application/json")
            except (ValueError, TypeError, KeyError, OSError) as e:
                return self.senden(400, json.dumps({"ok": False, "text": str(e)}).encode(), "application/json")
        if pfad == "/api/stress":
            n = int(self.headers.get("Content-Length") or 0)
            return self.senden(*stress_weiter("POST", self.rfile.read(min(n, 1000))), "application/json")
        if self.path.split("?")[0] == "/api/turbo":
            n = int(self.headers.get("Content-Length") or 0)
            try:
                an = bool(json.loads(self.rfile.read(min(n, 100)) or b"{}").get("an"))
            except ValueError:
                return self.senden(400, b'{"ok":false}', "application/json")
            code, body = turbo(an)
            return self.senden(code, body, "application/json")
        self.senden(404, b"nicht gefunden", "text/plain")

    def do_DELETE(self):
        if self.path.startswith("/api/pi/"):
            return self.senden(*pi_weiter("DELETE", self.path))
        self.senden(404, b"nicht gefunden", "text/plain")

    def do_GET(self):
        pfad = self.path.split("?")[0]
        if pfad.startswith("/api/pi/terminal/") and "websocket" in (self.headers.get("Upgrade") or "").lower():
            return pi_terminal_tunnel(self, pfad[len("/api/pi/terminal/"):])
        if pfad.startswith("/api/app/"):
            import urllib.parse
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                q["_ich"] = [self.client_address[0]]
                erg = app_get(pfad, q)
            except Exception as e:
                return self.senden(500, json.dumps({"ok": False, "fehler": str(e)}).encode(), "application/json")
            if erg is None:
                return self.senden(404, b'{"ok":false}', "application/json")
            return self.senden(200, json.dumps(erg).encode(), "application/json")
        if pfad.startswith("/api/netz/"):
            return self.senden(*netz_weiter("GET", self.path))
        if pfad.startswith("/api/pi/"):
            return self.senden(*pi_weiter("GET", self.path))
        if pfad == "/api/verlauf":
            b = (self.path.split("bereich=")[1].split("&")[0] if "bereich=" in self.path else "1h")
            self.senden(200, json.dumps(verlauf(b)).encode(), "application/json")
        elif pfad == "/api/strom":
            self.senden(200, json.dumps(strom_daten()).encode(), "application/json")
        elif pfad == "/api/strom/verlauf":
            b = (self.path.split("bereich=")[1].split("&")[0] if "bereich=" in self.path else "24h")
            self.senden(200, json.dumps(strom_verlauf(b)).encode(), "application/json")
        elif pfad == "/api/stress":
            self.senden(*stress_weiter("GET"), "application/json")
        elif pfad == "/api/plan":
            self.senden(200, json.dumps(plan()).encode(), "application/json")
        elif pfad == "/api/werte":
            self.senden(200, json.dumps(werte()).encode(), "application/json")
        elif pfad in ("/netzwerk", "/netzwerk/", "/netzwerk.html", "/apple-touch-icon.png") or pfad.lstrip("/") in NW_DATEIEN:
            name = "netzwerk.html" if pfad.startswith("/netzwerk") and not pfad.endswith(".png") else \
                "netzwerk-icon.png" if pfad.endswith(".png") else pfad.lstrip("/")
            inhalt = nw_datei(name)
            if inhalt is None:
                self.senden(503, "Netzwerk-App wird noch geladen – gleich nochmal versuchen.".encode(), "text/plain; charset=utf-8")
            else:
                self.senden(200, inhalt, NW_DATEIEN[name])  # Schriften ändern sich selten, Seite kurz gecacht
        elif pfad == "/netzwerk.webmanifest":
            self.senden(200, NW_MANIFEST, "application/manifest+json")
        elif pfad in ("/", "/index.html"):
            self.senden(200, lesen(HTML).encode(), "text/html; charset=utf-8")
        else:
            self.senden(404, b"nicht gefunden", "text/plain")


def turbo(an):
    req = urllib.request.Request(SENSOR.rsplit("/", 1)[0] + "/turbo", data=json.dumps({"an": an}).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return 200, r.read()
    except urllib.error.HTTPError as e:
        return e.code, json.dumps({"ok": False, "text": "Messdienst lehnt ab – bitte Messdienst aktualisieren"}).encode()
    except Exception as e:
        return 502, json.dumps({"ok": False, "text": "Messdienst nicht erreichbar"}).encode()


def stress_weiter(methode, daten=None):
    """Reicht den Stresstest an den Messdienst auf dem Proxmox-Host weiter."""
    req = urllib.request.Request(SENSOR.rsplit("/", 1)[0] + "/stress", data=daten if methode == "POST" else None,
                                 method=methode, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return 200, json.dumps({"fehlt": True}).encode()
        return e.code, e.read() or json.dumps({"ok": False, "text": "Messdienst lehnt ab"}).encode()
    except Exception:
        return 502, json.dumps({"ok": False, "text": "Messdienst nicht erreichbar"}).encode()


def pi_weiter(methode, pfad, daten=None):
    """Reicht /api/pi/* an Piwerk (Raspberry Pis: Status, Updates) weiter."""
    req = urllib.request.Request(PIWERK + "/api/" + pfad[len("/api/pi/"):], data=daten, method=methode,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), "application/json"
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b'{"fehler":"Piwerk lehnt ab"}', "application/json"
    except Exception:
        return 502, json.dumps({"fehler": "Piwerk ist gerade nicht erreichbar"}).encode(), "application/json"


def pi_terminal_tunnel(handler, pid):
    """Reicht das Browser-Terminal (WebSocket) roh an Piwerk durch: /api/pi/terminal/<id> → /api/terminal/<id>."""
    ziel = urllib.parse.urlparse(PIWERK)
    try:
        pi = socket.create_connection((ziel.hostname, ziel.port or 80), timeout=10)
    except OSError:
        return handler.senden(502, b'{"fehler":"Piwerk ist gerade nicht erreichbar"}', "application/json")
    pi.settimeout(None)
    kopf = f"GET /api/terminal/{urllib.parse.quote(pid, safe='')} HTTP/1.1\r\n"
    for k, v in handler.headers.items():
        if k.lower() != "host":
            kopf += f"{k}: {v}\r\n"
    kopf += f"Host: {ziel.hostname}:{ziel.port or 80}\r\n\r\n"
    pi.sendall(kopf.encode("latin-1"))
    handler.close_connection = True
    browser = handler.connection
    browser.settimeout(None)
    handler.wfile.flush()

    def pumpe(von, nach):
        try:
            while True:
                d = von.recv(65536)
                if not d:
                    break
                nach.sendall(d)
        except OSError:
            pass
        finally:
            for x in (von, nach):
                try:
                    x.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    t = threading.Thread(target=pumpe, args=(pi, browser), daemon=True)
    t.start()
    pumpe(browser, pi)
    t.join(5)
    pi.close()


def netz_weiter(methode, pfad, daten=None):
    """Reicht /api/netz/* an die Netzwerk-App (ntopng + AdGuard) weiter."""
    req = urllib.request.Request(NETZ + "/api/" + pfad[len("/api/netz/"):], data=daten, method=methode,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read(), r.headers.get("Content-Type") or "application/json"
    except urllib.error.HTTPError as e:
        return e.code, e.read(), "application/json"
    except Exception:
        return 502, b'{"ok":false,"fehler":"Netzwerk-App nicht erreichbar"}', "application/json"


# ---------- Netzwerk-App (iPhone): AdGuard, FritzBox-Leitung, Live-Protokoll, Speedtest ----------
AG = os.environ.get("AG_URL", "http://192.168.1.34").rstrip("/")
APP = {"wan": {"zeit": 0, "daten": None}, "stand": {"zeit": 0, "daten": None}}
SPEED = {"laeuft": False, "phase": "", "wert": 0.0, "fehler": "", "ergebnis": None}
SPEED_DATEI = os.path.join(DATEN, "speedtest.json")
CF = "https://speed.cloudflare.com"
UA = {"User-Agent": "Mozilla/5.0 (Pulswerk Netzwerk-App)", "Referer": "https://speed.cloudflare.com/"}


def cf(pfad, timeout=10):
    return urllib.request.urlopen(urllib.request.Request(CF + pfad, headers=UA), timeout=timeout)


def env_wert(name):
    if os.environ.get(name):
        return os.environ[name]
    for z in lesen(FB_ENV).splitlines():
        k, _, v = z.partition("=")
        if k.strip() == name:
            return v.strip()
    return ""


def ag(pfad, daten=None, timeout=8, methode=None):
    import base64
    u, p = env_wert("AG_USER"), env_wert("AG_PASS")
    req = urllib.request.Request(AG + pfad, data=None if daten is None else json.dumps(daten).encode(),
                                 method=methode or ("GET" if daten is None else "POST"))
    req.add_header("Content-Type", "application/json")
    if u:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{u}:{p}".encode()).decode())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        roh = r.read()
    try:
        return json.loads(roh) if roh.strip() else {}
    except ValueError:
        return {}


def ag_uebersicht():
    try:
        st = ag("/control/status")
        stats = ag("/control/stats")
    except Exception as e:
        return {"ok": False, "fehler": "AdGuard: " + str(e)}
    anfragen = int(stats.get("num_dns_queries") or 0)
    blockiert = sum(int(stats.get(k) or 0) for k in ("num_blocked_filtering", "num_replaced_safebrowsing",
                                                      "num_replaced_parental", "num_replaced_safesearch"))
    paar = lambda liste: [{"name": k, "anzahl": v} for x in (liste or [])[:8] for k, v in x.items()]
    rest = st.get("protection_disabled_duration") or 0
    return {"ok": True, "schutz": bool(st.get("protection_enabled")), "pause_sek": int(rest / 1000) if rest else 0,
            "anfragen": anfragen, "blockiert": blockiert, "prozent": round(blockiert / anfragen * 100, 1) if anfragen else 0,
            "antwort_ms": round(float(stats.get("avg_processing_time") or 0) * 1000, 1),
            "top_blockiert": paar(stats.get("top_blocked_domains")), "top_domains": paar(stats.get("top_queried_domains")),
            "top_clients": paar(stats.get("top_clients")), "version": st.get("version", "")}


def feld(x, name):
    m = re.search(f"<New{name}>(.*?)</New{name}>", x, re.S)
    return m.group(1) if m else ""


def wan():
    if APP["wan"]["daten"] and time.time() - APP["wan"]["zeit"] < 4:
        return APP["wan"]["daten"]
    z = fb_zugang()
    d = {"ok": False}
    if not z[0]:
        d["fehler"] = "Keine FritzBox-Zugangsdaten"
        return d
    svc = "urn:dslforum-org:service:WANCommonInterfaceConfig:1"
    try:
        x = soap("/upnp/control/wancommonifconfig1", svc, "GetCommonLinkProperties", z)
        d.update(ok=True, art=feld(x, "WANAccessType"), leitung=feld(x, "PhysicalLinkStatus"),
                 max_down=int(feld(x, "Layer1DownstreamMaxBitRate") or 0), max_up=int(feld(x, "Layer1UpstreamMaxBitRate") or 0))
    except Exception as e:
        d["fehler"] = "FritzBox: " + str(e)
    try:
        body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                '<u:GetAddonInfos xmlns:u="urn:schemas-upnp-org:service:WANCommonInterfaceConfig:1"/></s:Body></s:Envelope>')
        req = urllib.request.Request(FBT + "/igdupnp/control/WANCommonIFC1", data=body.encode(), headers={
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPAction": "urn:schemas-upnp-org:service:WANCommonInterfaceConfig:1#GetAddonInfos"})
        x = urllib.request.urlopen(req, timeout=5).read().decode("utf-8", "replace")
        d.update(down=int(feld(x, "ByteReceiveRate") or 0) * 8, up=int(feld(x, "ByteSendRate") or 0) * 8)
    except Exception:
        pass
    for pfad, s in (("/upnp/control/wanipconnection1", "urn:dslforum-org:service:WANIPConnection:1"),
                    ("/upnp/control/wanpppconn1", "urn:dslforum-org:service:WANPPPConnection:1")):
        try:
            x = soap(pfad, s, "GetStatusInfo", z)
            d.update(verbunden=feld(x, "ConnectionStatus") == "Connected", online_sek=int(feld(x, "Uptime") or 0))
            d["ip"] = feld(soap(pfad, s, "GetExternalIPAddress", z), "ExternalIPAddress")
            if d.get("verbunden"):
                break
        except Exception:
            continue
    APP["wan"].update(zeit=time.time(), daten=d)
    return d


def netz_stand():
    if APP["stand"]["daten"] and time.time() - APP["stand"]["zeit"] < 5:
        return APP["stand"]["daten"]
    try:
        with urllib.request.urlopen(NETZ + "/api/stand", timeout=8) as r:
            d = json.loads(r.read())
    except Exception:
        d = {}
    APP["stand"].update(zeit=time.time(), daten=d)
    return d


def app_uebersicht():
    erg = {}
    faeden = [threading.Thread(target=lambda k=k, f=f: erg.__setitem__(k, f()))
              for k, f in (("adguard", ag_uebersicht), ("wan", wan), ("netz", netz_stand), ("plan", plan))]
    for t in faeden:
        t.start()
    for t in faeden:
        t.join(12)
    n, p = erg.get("netz") or {}, erg.get("plan") or {}
    fr = p.get("fritz") or {}
    geraete = [{"name": g["name"], "rolle": g.get("rolle", ""), "ip": g["ip"], "online": g.get("online"),
                "aus": bool(g.get("aus")), "art": g.get("art", "")} for g in p.get("geraete", [])]
    geraete += [{"name": x["name"], "rolle": x.get("rolle", ""), "ip": x.get("ip", ""), "online": True, "aus": False, "art": "lxc"}
                for x in p.get("gaeste", []) if x.get("ip")]
    return {"zeit": int(time.time()), "adguard": erg.get("adguard") or {"ok": False}, "wan": erg.get("wan") or {"ok": False},
            "netz": {"online": n.get("online", 0), "heute": n.get("heute", 0), "monat": n.get("monat_gesamt", 0),
                     "live": n.get("live", {}), "warnungen": (n.get("warnungen") or [])[:5]},
            "fritz": {"aktiv": sum(1 for g in fr.get("geraete", []) if g.get("aktiv")), "wlan": fr.get("wlan", [])},
            "dienste": geraete, "reihenfolge": reihenfolge(), "speedtest": speed_letzte()}


def app_geraete():
    p = plan()
    fr = p.get("fritz") or {}
    n = netz_stand()
    heute = {r["ip"]: r["rx"] + r["tx"] for r in n.get("tag", [])}
    def name(g):
        n = g.get("name") or ""
        if (not n or n == g.get("ip") or re.fullmatch(r"[0-9a-f]{8}-[0-9a-f-]{27}", n)) and g.get("fritzname"):
            return g["fritzname"]
        return n or g.get("ip", "")
    fest = fb_fest()
    liste = [dict(g, name=name(g), heute=heute.get(g.get("ip"), 0), uid=(fest.get(g.get("mac", "").upper()) or {}).get("uid", ""),
                  fest=(fest.get(g.get("mac", "").upper()) or {}).get("fest")) for g in fr.get("geraete", [])]
    liste.sort(key=lambda g: (not g.get("aktiv"), g.get("name", "").lower()))
    return {"ok": fr.get("ok", False), "fehler": fr.get("fehler", ""), "geraete": liste, "wlan": fr.get("wlan", [])}


def app_live(seit=""):
    try:
        d = ag("/control/querylog?limit=150")
        fehler = ""
    except Exception as e:
        d, fehler = {}, "AdGuard: " + str(e)
    namen = {g["ip"]: g["name"] for g in netz_stand().get("geraete", []) if g.get("name")}
    eintraege = []
    for e in d.get("data", []):
        ts = e.get("time", "")
        if seit and ts <= seit:
            break
        grund = e.get("reason", "")
        ip = e.get("client", "")
        info = e.get("client_info") or {}
        eintraege.append({"ts": ts, "domain": (e.get("question") or {}).get("name", ""), "typ": (e.get("question") or {}).get("type", ""),
                          "ip": ip, "geraet": namen.get(ip) or info.get("name") or ip,
                          "blockiert": grund.startswith("Filtered") and grund != "NotFilteredAllowList",
                          "grund": grund, "regel": ((e.get("rules") or [{}])[0] or {}).get("text", ""),
                          "ms": round(float(e.get("elapsedMs") or 0), 1), "cache": bool(e.get("cached"))})
    w = wan()
    live = {"down": w.get("down"), "up": w.get("up")} if w.get("ok") and w.get("down") is not None else netz_stand().get("live", {})
    return {"zeit": time.time(), "eintraege": eintraege, "live": live, "fehler": fehler}


def app_schutz(d):
    an = bool(d.get("an"))
    minuten = int(d.get("minuten") or 0)
    daten = {"enabled": an}
    if not an and minuten > 0:
        daten["duration"] = minuten * 60000
    ag("/control/protection", daten)
    return {"ok": True, **ag_uebersicht()}


REGEL_RE = re.compile(r"(@@)?\|\|([^\^$|/]+)\^(\$[a-z,]+)?")


def app_regel(d):
    domain = re.sub(r"[^a-z0-9.\-_]", "", str(d.get("domain", "")).lower()).strip(".")
    aktion = d.get("aktion")
    if not domain or aktion not in ("blockieren", "freigeben", "entfernen"):
        raise ValueError("Domain oder Aktion fehlt")
    regeln = []
    for r in ag("/control/filtering/status").get("user_rules") or []:
        m = REGEL_RE.fullmatch(r.strip())
        if m and m.group(2).lower() == domain:
            continue
        regeln.append(r)
    while regeln and regeln[-1] == "":
        regeln.pop()
    if aktion == "blockieren":
        regeln.append(f"||{domain}^$important")
    elif aktion == "freigeben":
        regeln.append(f"@@||{domain}^$important")
    ag("/control/filtering/set_rules", {"rules": regeln})
    return {"ok": True, "domain": domain, "aktion": aktion}


def app_regeln():
    liste = []
    for r in ag("/control/filtering/status").get("user_rules") or []:
        m = REGEL_RE.fullmatch(r.strip())
        if m:
            liste.append({"domain": m.group(2), "art": "frei" if m.group(1) else "block"})
    return {"ok": True, "regeln": liste}


# ----- Skripte: NoScript-Ersatz pro Gerät über AdGuard-Client-Regeln -----
# Regeln stehen in den eigenen AdGuard-Regeln und gelten nur für eine IP:
#   ||domain^$client=IP        gesperrt      @@||domain^$client=IP   freigegeben
#   /.*/$client=IP             strenger Modus (alles gesperrt außer Freigaben)
#   @@/.*/$client=IP,important Sperren ausgesetzt (Rückgängig-Knopf, läuft von selbst ab)
SK_DATEI = os.path.join(DATEN, "skripte.json")
SK_LOCK = threading.Lock()
SK_IP_RE = re.compile(r"192\.168\.\d{1,3}\.\d{1,3}|100\.\d{1,3}\.\d{1,3}\.\d{1,3}")
SK_REGEL_RE = re.compile(r"(@@)?\|\|([a-z0-9.\-_]+)\^\$client=([0-9.]+)")
SK_STRENG = "/.*/$client={ip}"
SK_PAUSE = "@@/.*/$client={ip},important"
# Damit das Gerät im strengen Modus weiter funktioniert (Apple-Dienste, Heimnetz, Tailscale)
SK_BASIS = ("apple.com", "icloud.com", "icloud-content.com", "mzstatic.com", "apple-dns.net", "aaplimg.com",
            "cdn-apple.com", "apple.news", "push.apple.com", "home", "arpa", "ts.net", "tailscale.com", "tailscale.io")


def sk_lesen():
    try:
        with open(SK_DATEI) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"pausen": {}}


def sk_schreiben(d):
    with open(SK_DATEI + ".tmp", "w") as f:
        json.dump(d, f)
    os.replace(SK_DATEI + ".tmp", SK_DATEI)


def sk_ip(x):
    x = str(x or "").strip()
    if not SK_IP_RE.fullmatch(x):
        raise ValueError("Ungültige Geräte-IP")
    return x


def sk_domain(x):
    d = re.sub(r"[^a-z0-9.\-_]", "", str(x or "").lower()).strip(".")
    if not d or "." not in d and d not in SK_BASIS:
        raise ValueError("Ungültige Domain")
    return d


def sk_regeln_aendern(fn):
    """Liest die eigenen AdGuard-Regeln, lässt fn die Liste ändern und speichert sie."""
    with SK_LOCK:
        regeln = list(ag("/control/filtering/status").get("user_rules") or [])
        while regeln and regeln[-1] == "":
            regeln.pop()
        neu = fn(regeln)
        if neu != regeln:
            ag("/control/filtering/set_rules", {"rules": neu})
        return neu


def sk_auswerten(regeln, ip):
    eigene, streng, pause = {}, False, False
    for r in regeln:
        r = r.strip()
        m = SK_REGEL_RE.fullmatch(r)
        if m and m.group(3) == ip:
            eigene[m.group(2)] = "frei" if m.group(1) else "block"
        elif r == SK_STRENG.format(ip=ip):
            streng = True
        elif r == SK_PAUSE.format(ip=ip):
            pause = True
    return eigene, streng, pause


def sk_status_fuer(domain, eigene):
    """Eigene Regel für domain oder eine übergeordnete Domain (||a.b^ gilt auch für x.a.b)."""
    teile = domain.split(".")
    for i in range(len(teile)):
        s = ".".join(teile[i:])
        if s in eigene:
            return eigene[s], s
    return None, ""


def sk_geraete():
    namen = {}
    try:
        for g in (plan().get("fritz") or {}).get("geraete", []):
            if g.get("ip"):
                namen[g["ip"]] = g.get("fritzname") or g.get("name") or g["ip"]
    except Exception:
        pass
    for g in netz_stand().get("geraete", []):
        if g.get("ip") and g.get("name") and g["ip"] not in namen:
            namen[g["ip"]] = g["name"]
    aktiv = []
    try:
        for x in ag("/control/stats").get("top_clients") or []:
            aktiv += list(x.keys())
    except Exception:
        pass
    ips = [i for i in dict.fromkeys(aktiv + list(namen)) if SK_IP_RE.fullmatch(i)]
    return [{"ip": i, "name": namen.get(i) or i} for i in ips][:80]


def app_skripte(query):
    ich = (query.get("_ich") or [""])[0]
    ip = (query.get("ip") or [""])[0] or (ich if SK_IP_RE.fullmatch(ich or "") else "")
    geraete = sk_geraete()
    if not ip:
        return {"ok": True, "ich": ich, "ip": "", "geraete": geraete, "domains": [], "regeln": []}
    ip = sk_ip(ip)
    regeln = ag("/control/filtering/status").get("user_rules") or []
    eigene, streng, pause = sk_auswerten(regeln, ip)
    try:
        log = ag("/control/querylog?limit=600&search=" + urllib.parse.quote(ip), timeout=10).get("data") or []
    except Exception as e:
        return {"ok": False, "fehler": "AdGuard: " + str(e)}
    domains = {}
    for e in log:
        if e.get("client") != ip:
            continue
        dom = ((e.get("question") or {}).get("name") or "").lower().rstrip(".")
        if not dom:
            continue
        grund = e.get("reason", "")
        d = domains.setdefault(dom, {"domain": dom, "anzahl": 0, "letzte": e.get("time", ""), "blockiert": 0, "regel": ""})
        d["anzahl"] += 1
        if grund.startswith("Filtered") and grund != "NotFilteredAllowList":
            d["blockiert"] += 1
            if not d["regel"]:
                d["regel"] = ((e.get("rules") or [{}])[0] or {}).get("text", "")
    liste = []
    gesperrt = 0
    for d in domains.values():
        art, ueber = sk_status_fuer(d["domain"], eigene)
        if pause:
            status = "pause"
        elif art == "frei":
            status = "frei"
        elif art == "block":
            status = "block"
        elif streng:
            status = "block"
        elif d["blockiert"]:
            status = "liste"
        else:
            status = "offen"
        if status in ("block", "liste"):
            gesperrt += d["anzahl"]
        liste.append({**d, "status": status, "ueber": ueber, "basis": ueber in SK_BASIS})
    liste.sort(key=lambda x: x["letzte"], reverse=True)
    p = sk_lesen().get("pausen", {}).get(ip)
    return {"ok": True, "ich": ich, "ip": ip, "geraete": geraete, "streng": streng, "pause": pause,
            "pause_bis": p if pause else 0, "gesperrt": gesperrt, "anfragen": sum(d["anzahl"] for d in liste),
            "domains": liste[:250],
            "regeln": sorted([{"domain": k, "art": v, "basis": k in SK_BASIS} for k, v in eigene.items()],
                             key=lambda x: (x["basis"], x["art"], x["domain"]))}


def app_skripte_aktion(d):
    ip = sk_ip(d.get("ip"))
    a = d.get("aktion")
    if a in ("sperren", "freigeben", "entfernen"):
        dom = sk_domain(d.get("domain"))

        def fn(regeln):
            neu = [r for r in regeln if not ((m := SK_REGEL_RE.fullmatch(r.strip())) and m.group(2) == dom and m.group(3) == ip)]
            if a == "sperren":
                neu.append(f"||{dom}^$client={ip}")
            elif a == "freigeben":
                neu.append(f"@@||{dom}^$client={ip}")
            return neu
        sk_regeln_aendern(fn)
    elif a == "streng":
        an = bool(d.get("an"))
        zeile = SK_STRENG.format(ip=ip)
        basis = {f"@@||{b}^$client={ip}" for b in SK_BASIS}

        def fn(regeln):
            neu = [r for r in regeln if r.strip() != zeile and (an or r.strip() not in basis)]
            if an:
                vorhanden = {r.strip() for r in neu}
                neu += [b for b in sorted(basis) if b not in vorhanden] + [zeile]
            return neu
        sk_regeln_aendern(fn)
    elif a in ("pause", "pause_ende"):
        minuten = max(1, min(120, int(d.get("minuten") or 10)))
        zeile = SK_PAUSE.format(ip=ip)
        sk_regeln_aendern(lambda r: [x for x in r if x.strip() != zeile] + ([zeile] if a == "pause" else []))
        with SK_LOCK:
            st = sk_lesen()
            st.setdefault("pausen", {})
            if a == "pause":
                st["pausen"][ip] = int(time.time() + minuten * 60)
            else:
                st["pausen"].pop(ip, None)
            sk_schreiben(st)
    else:
        raise ValueError("Unbekannte Aktion")
    return {"ok": True}


def sk_pausen_schleife():
    """Hebt abgelaufene „Sperren aussetzen“-Regeln wieder auf, auch nach einem Neustart."""
    while True:
        try:
            st = sk_lesen()
            alt = [ip for ip, bis in (st.get("pausen") or {}).items() if bis <= time.time()]
            if alt:
                weg = {SK_PAUSE.format(ip=ip) for ip in alt}
                sk_regeln_aendern(lambda r: [x for x in r if x.strip() not in weg])
                with SK_LOCK:
                    st = sk_lesen()
                    for ip in alt:
                        st.get("pausen", {}).pop(ip, None)
                    sk_schreiben(st)
        except Exception as e:
            print("Skripte: Pause aufheben fehlgeschlagen:", e, flush=True)
        time.sleep(30)


# ----- AdGuard-Einstellungen -----
AG_DIENSTE = {"zeit": 0, "liste": []}


def ag_dienste_alle():
    if AG_DIENSTE["liste"] and time.time() - AG_DIENSTE["zeit"] < 3600:
        return AG_DIENSTE["liste"]
    d = ag("/control/blocked_services/all", timeout=15)
    liste = [{"id": x["id"], "name": x.get("name", x["id"]), "gruppe": x.get("group_id", ""), "icon": x.get("icon_svg", "")}
             for x in d.get("blocked_services", [])]
    AG_DIENSTE.update(zeit=time.time(), liste=liste)
    return liste


def app_ag_einstellungen():
    f = ag("/control/filtering/status")
    dns = ag("/control/dns_info")
    try:
        gesperrt = ag("/control/blocked_services/get")
    except Exception:
        gesperrt = {"ids": []}
    try:
        dienste = ag_dienste_alle()
    except Exception:
        dienste = []
    st = ag("/control/status")
    return {
        "ok": True, "version": st.get("version", ""), "schutz": bool(st.get("protection_enabled")),
        "filterung": {"an": bool(f.get("enabled")), "intervall": f.get("interval", 24)},
        "filter": [{"id": x.get("id"), "name": x.get("name", ""), "url": x.get("url", ""), "an": bool(x.get("enabled")),
                    "regeln": x.get("rules_count", 0), "stand": x.get("last_updated", "")} for x in f.get("filters") or []],
        "sicher_surfen": bool(ag("/control/safebrowsing/status").get("enabled")),
        "jugendschutz": bool(ag("/control/parental/status").get("enabled")),
        "sichere_suche": ag("/control/safesearch/status"),
        "dienste": {"alle": dienste, "gesperrt": gesperrt.get("ids") or []},
        "umschreibungen": ag("/control/rewrite/list") or [],
        "dns": {k: dns.get(k) for k in ("upstream_dns", "bootstrap_dns", "fallback_dns", "upstream_mode", "dnssec_enabled",
                                         "cache_enabled", "cache_optimistic", "cache_size", "blocking_mode", "ratelimit")},
    }


def app_ag_aktion(d):
    a = d.get("aktion")
    if a == "filter_schalten":
        x = next((x for x in ag("/control/filtering/status").get("filters") or [] if x.get("url") == d.get("url")), None)
        if not x:
            raise ValueError("Filterliste nicht gefunden")
        ag("/control/filtering/set_url", {"url": x["url"], "whitelist": False,
                                          "data": {"name": x.get("name", ""), "url": x["url"], "enabled": bool(d.get("an"))}})
    elif a == "filter_neu":
        name, url = str(d.get("name", "")).strip(), str(d.get("url", "")).strip()
        if not url.startswith("http"):
            raise ValueError("Bitte eine Adresse mit https:// angeben")
        ag("/control/filtering/add_url", {"name": name or url.rsplit("/", 1)[-1], "url": url, "whitelist": False}, timeout=60)
    elif a == "filter_loeschen":
        ag("/control/filtering/remove_url", {"url": d.get("url"), "whitelist": False})
    elif a == "filter_aktualisieren":
        ag("/control/filtering/refresh", {"whitelist": False}, timeout=120)
    elif a == "filterung":
        f = ag("/control/filtering/status")
        ag("/control/filtering/config", {"enabled": bool(d.get("an")), "interval": int(d.get("intervall") or f.get("interval") or 24)})
    elif a in ("sicher_surfen", "jugendschutz"):
        art = "safebrowsing" if a == "sicher_surfen" else "parental"
        ag(f"/control/{art}/{'enable' if d.get('an') else 'disable'}", {})
    elif a == "sichere_suche":
        st = ag("/control/safesearch/status")
        st.update({k: bool(v) for k, v in (d.get("werte") or {}).items() if k in st})
        ag("/control/safesearch/settings", st, methode="PUT")
    elif a == "dienste":
        alt = ag("/control/blocked_services/get")
        ids = sorted({str(i) for i in d.get("ids") or []})
        ag("/control/blocked_services/update", {"ids": ids, "schedule": alt.get("schedule") or {"time_zone": "Local"}}, methode="PUT")
    elif a == "umschreibung_neu":
        dom, ziel = str(d.get("domain", "")).strip().lower(), str(d.get("ziel", "")).strip()
        if not dom or not ziel:
            raise ValueError("Name und Ziel angeben")
        ag("/control/rewrite/add", {"domain": dom, "answer": ziel, "enabled": True})
    elif a == "umschreibung_loeschen":
        ag("/control/rewrite/delete", {"domain": d.get("domain"), "answer": d.get("ziel")})
    elif a == "umschreibung_schalten":
        alt = {"domain": d.get("domain"), "answer": d.get("ziel"), "enabled": not d.get("an")}
        ag("/control/rewrite/update", {"target": alt, "update": dict(alt, enabled=bool(d.get("an")))}, methode="PUT")
    elif a == "upstream":
        liste = [z.strip() for z in d.get("liste") or [] if z.strip()]
        if not liste:
            raise ValueError("Mindestens einen Server angeben")
        info = ag("/control/dns_info")
        test = ag("/control/test_upstream_dns", {"upstream_dns": liste, "bootstrap_dns": info.get("bootstrap_dns") or [],
                                                 "fallback_dns": info.get("fallback_dns") or [], "private_upstream": []}, timeout=40)
        schlecht = {k: v for k, v in (test or {}).items() if v != "OK"}
        if schlecht:
            return {"ok": False, "fehler": "Server antworten nicht: " + ", ".join(schlecht), "test": test}
        ag("/control/dns_config", {"upstream_dns": liste})
    elif a == "dns_schalter":
        feld_name = d.get("feld")
        if feld_name not in ("dnssec_enabled", "cache_enabled", "cache_optimistic"):
            raise ValueError("Unbekannte Einstellung")
        ag("/control/dns_config", {feld_name: bool(d.get("an"))})
    elif a == "upstream_modus":
        if d.get("modus") not in ("load_balance", "parallel", "fastest_addr"):
            raise ValueError("Unbekannter Modus")
        ag("/control/dns_config", {"upstream_mode": d["modus"]})
    elif a == "cache_leeren":
        ag("/control/cache_clear", {})
    else:
        raise ValueError("Unbekannte Aktion")
    return app_ag_einstellungen()


# ----- Speedtest (vom NUC aus, misst die Leitung) -----
def speed_verlauf():
    try:
        with open(SPEED_DATEI) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def speed_letzte():
    v = speed_verlauf()
    return v[-1] if v else None


def _cf_ping():
    import http.client
    import ssl
    c = http.client.HTTPSConnection("speed.cloudflare.com", timeout=5, context=ssl.create_default_context())
    werte = []
    letzter = ""
    for i in range(11):
        t = time.time()
        try:
            c.request("GET", "/__down?bytes=0", headers=UA)
            c.getresponse().read()
            if i:   # erste Anfrage enthält den Verbindungsaufbau
                werte.append((time.time() - t) * 1000)
        except Exception as e:
            letzter = str(e)
            c.close()
    c.close()
    if not werte:
        raise RuntimeError("speed.cloudflare.com nicht erreichbar: " + letzter)
    jitter = sum(abs(x - y) for x, y in zip(werte, werte[1:])) / max(1, len(werte) - 1)
    return sorted(werte)[len(werte) // 2], jitter


def _messen(art, dauer=10.0, faeden=8):
    import http.client
    import ssl
    zaehler = [0]
    sperre = threading.Lock()
    start = time.time()
    warm = start + 1.5
    ende = start + dauer

    def zaehlen(n):
        with sperre:
            if time.time() >= warm:
                zaehler[0] += n

    def runter():
        while time.time() < ende:
            try:
                with cf("/__down?bytes=25000000") as r:
                    while time.time() < ende:
                        b = r.read(1048576)
                        if not b:
                            break
                        zaehlen(len(b))
            except Exception:
                time.sleep(0.3)

    def hoch():
        stueck = os.urandom(65536)
        while time.time() < ende:
            try:
                c = http.client.HTTPSConnection("speed.cloudflare.com", timeout=10, context=ssl.create_default_context())
                c.putrequest("POST", "/__up")
                c.putheader("Content-Type", "application/octet-stream")
                c.putheader("User-Agent", UA["User-Agent"])
                c.putheader("Referer", UA["Referer"])
                c.putheader("Content-Length", str(50000000))
                c.endheaders()
                gesendet = 0
                while time.time() < ende and gesendet < 50000000:
                    c.send(stueck)
                    gesendet += len(stueck)
                    zaehlen(len(stueck))
                c.close()
            except Exception:
                time.sleep(0.3)

    ts = [threading.Thread(target=runter if art == "down" else hoch, daemon=True) for _ in range(faeden)]
    for t in ts:
        t.start()
    while time.time() < ende:
        time.sleep(0.5)
        jetzt = time.time()
        if jetzt > warm:
            SPEED["wert"] = zaehler[0] * 8 / (jetzt - warm)
    for t in ts:
        t.join(3)
    return zaehler[0] * 8 / max(0.1, time.time() - warm)


def speed_lauf():
    try:
        SPEED.update(phase="ping", wert=0.0, fehler="")
        ping, jitter = _cf_ping()
        SPEED.update(phase="down", wert=0.0)
        down = _messen("down")
        SPEED.update(phase="up", wert=0.0)
        up = _messen("up", dauer=8.0, faeden=4)
        erg = {"zeit": int(time.time()), "down": round(down), "up": round(up), "ping": round(ping, 1),
               "jitter": round(jitter, 1), "quelle": "Leitung"}
        v = speed_verlauf()[-99:] + [erg]
        with open(SPEED_DATEI + ".tmp", "w") as f:
            json.dump(v, f)
        os.replace(SPEED_DATEI + ".tmp", SPEED_DATEI)
        SPEED.update(ergebnis=erg, phase="fertig")
    except Exception as e:
        SPEED.update(fehler=str(e), phase="fehler")
    finally:
        SPEED["laeuft"] = False


def speed_starten():
    with SPERRE:
        if SPEED["laeuft"]:
            return False
        SPEED["laeuft"] = True
    threading.Thread(target=speed_lauf, daemon=True).start()
    return True


def speed_zustand():
    return {"laeuft": SPEED["laeuft"], "phase": SPEED["phase"], "wert": round(SPEED["wert"]), "fehler": SPEED["fehler"],
            "ergebnis": SPEED["ergebnis"], "verlauf": speed_verlauf()[-30:][::-1]}


def speed_iphone_speichern(d):
    erg = {"zeit": int(time.time()), "down": round(float(d.get("down") or 0)), "up": round(float(d.get("up") or 0)),
           "ping": round(float(d.get("ping") or 0), 1), "jitter": round(float(d.get("jitter") or 0), 1), "quelle": "iPhone"}
    v = speed_verlauf()[-99:] + [erg]
    with open(SPEED_DATEI + ".tmp", "w") as f:
        json.dump(v, f)
    os.replace(SPEED_DATEI + ".tmp", SPEED_DATEI)
    return {"ok": True}


# ----- FritzBox-Werkzeuge: Name, IP-Adresse, immer gleiche IP (über die Bedienoberfläche data.lua) -----
FB_WEB = os.environ.get("FB_WEB", "http://192.168.1.1").rstrip("/")
FB_SID = {"sid": "", "zeit": 0}
FB_FEST = {"zeit": 0, "laeuft": False, "daten": {}}


def fb_sid(neu=False):
    import hashlib
    if not neu and FB_SID["sid"] and time.time() - FB_SID["zeit"] < 600:
        return FB_SID["sid"]
    u, p = fb_zugang()
    if not u:
        raise RuntimeError("Keine FritzBox-Zugangsdaten")
    x = urllib.request.urlopen(FB_WEB + "/login_sid.lua?version=2", timeout=10).read().decode()
    ch = re.search(r"<Challenge>(.*?)</Challenge>", x).group(1)
    if ch.startswith("2$"):
        _, i1, s1, i2, s2 = ch.split("$")
        h1 = hashlib.pbkdf2_hmac("sha256", p.encode(), bytes.fromhex(s1), int(i1))
        h2 = hashlib.pbkdf2_hmac("sha256", h1, bytes.fromhex(s2), int(i2))
        antwort = f"{s2}${h2.hex()}"
    else:
        antwort = ch + "-" + hashlib.md5(f"{ch}-{p}".encode("utf-16le")).hexdigest()
    x = urllib.request.urlopen(FB_WEB + "/login_sid.lua?version=2",
                               data=urllib.parse.urlencode({"username": u, "response": antwort}).encode(), timeout=10).read().decode()
    sid = re.search(r"<SID>(.*?)</SID>", x).group(1)
    if set(sid) == {"0"}:
        raise RuntimeError("FritzBox lehnt die Anmeldung ab")
    FB_SID.update(sid=sid, zeit=time.time())
    return sid


def fb_data(**k):
    for versuch in (0, 1):
        k.update(xhr=1, sid=fb_sid(neu=bool(versuch)), lang="de")
        roh = urllib.request.urlopen(FB_WEB + "/data.lua", data=urllib.parse.urlencode(k).encode(), timeout=20).read().decode()
        try:
            d = json.loads(roh)
        except ValueError:
            continue   # abgelaufene Sitzung liefert die Anmeldeseite
        FB_SID["zeit"] = time.time()
        return d
    raise RuntimeError("FritzBox antwortet nicht wie erwartet")


def fb_geraet(uid):
    if not re.fullmatch(r"landevice\d+", str(uid)):
        raise ValueError("Unbekanntes Gerät")
    v = fb_data(page="edit_device", dev=uid)["data"]["vars"]["dev"]
    ip4 = v.get("ipv4") or {}
    wl = ((v.get("wlan") or {}).get("devs") or [{}])[0] if v.get("devType") == "wlan" else {}
    return {"ok": True, "uid": uid, "name": (v.get("name") or {}).get("displayName", ""), "mac": v.get("mac", ""),
            "ip": (ip4.get("current") or {}).get("ip", ""), "fest": bool((ip4.get("dhcp") or {}).get("alwaysSameIp")),
            "aenderbar": bool(ip4.get("editable")) and bool((v.get("page") or {}).get("editable", True)),
            "art": v.get("devType", ""), "zustand": v.get("state", ""),
            "wlan": {k: wl.get(k) for k in ("band", "signalstrength", "wlanStandard", "curRate")} if wl else None,
            "lan": (v.get("lan") or {}).get("speed", "") if v.get("devType") == "lan" else ""}


def fb_fest_laden():
    if FB_FEST["laeuft"]:
        return
    FB_FEST["laeuft"] = True
    try:
        daten = {}
        nd = fb_data(page="netDev", xhrId="all")["data"]
        for g in (nd.get("active") or []) + (nd.get("passive") or []):
            if not g.get("UID") or g.get("type") == "fbox":
                continue
            mac = (g.get("mac") or "").upper()
            try:
                d = fb_geraet(g["UID"])
                daten[mac or g["UID"]] = {"uid": g["UID"], "fest": d["fest"]}
            except Exception:
                daten[mac or g["UID"]] = {"uid": g["UID"], "fest": None}
        FB_FEST.update(zeit=time.time(), daten=daten)
    except Exception as e:
        print("FritzBox-Geräte:", e, flush=True)
    finally:
        FB_FEST["laeuft"] = False


def fb_fest():
    if time.time() - FB_FEST["zeit"] > 600:
        threading.Thread(target=fb_fest_laden, daemon=True).start()
    return FB_FEST["daten"]


def fb_geraet_speichern(d):
    uid = str(d.get("uid", ""))
    if not re.fullmatch(r"landevice\d+", uid):
        raise ValueError("Unbekanntes Gerät")
    alt = fb_geraet(uid)
    if not alt["aenderbar"]:
        raise ValueError("Dieses Gerät lässt sich in der FritzBox nicht bearbeiten")
    name = str(d.get("name", alt["name"])).strip() or alt["name"]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9\-]{0,62}", name):
        raise ValueError("Name: nur Buchstaben, Ziffern und Bindestrich, ohne Leerzeichen")
    ip = str(d.get("ip", alt["ip"])).strip() or alt["ip"]
    if not re.fullmatch(r"192\.168\.1\.(\d{1,3})", ip) or not 2 <= int(ip.rsplit(".", 1)[1]) <= 254:
        raise ValueError("IP-Adresse muss zwischen 192.168.1.2 und 192.168.1.254 liegen")
    if ip != alt["ip"]:
        belegt = {g.get("ip") for g in (fritz().get("geraete") or []) if g.get("mac", "").upper() != alt["mac"].upper()}
        if ip in belegt:
            raise ValueError(f"{ip} ist schon an ein anderes Gerät vergeben")
    fest = bool(d.get("fest", alt["fest"]))
    k = dict(page="edit_device", dev=uid, apply="true", back_to_page="netDev", dev_name=name, dev_ip=ip)
    if fest:
        k["static_dhcp"] = "on"
    r = fb_data(**k).get("data") or {}
    if r.get("apply") != "ok":
        raise ValueError("FritzBox hat nicht gespeichert: " + json.dumps(r, ensure_ascii=False)[:200])
    neu = fb_geraet(uid)
    if neu["fest"] != fest:
        raise ValueError("FritzBox hat „Immer gleiche IP“ nicht übernommen")
    mac = alt["mac"].upper()
    if mac in FB_FEST["daten"]:
        FB_FEST["daten"][mac]["fest"] = fest
    FRITZ["zeit"] = 0
    neu["hinweis"] = "Die neue Adresse gilt, sobald sich das Gerät neu verbindet." if ip != alt["ip"] else ""
    return neu


REIHENFOLGE = os.path.join(DATEN, "reihenfolge.json")


def reihenfolge():
    try:
        with open(REIHENFOLGE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def reihenfolge_speichern(d):
    liste = [str(x)[:120] for x in (d.get("liste") or [])][:300]
    with open(REIHENFOLGE + ".tmp", "w") as f:
        json.dump(liste, f)
    os.replace(REIHENFOLGE + ".tmp", REIHENFOLGE)
    return {"ok": True, "reihenfolge": liste}


def app_get(pfad, query):
    if pfad == "/api/app/uebersicht":
        return app_uebersicht()
    if pfad == "/api/app/live":
        return app_live(query.get("seit", [""])[0])
    if pfad == "/api/app/geraete":
        return app_geraete()
    if pfad == "/api/app/speedtest":
        return speed_zustand()
    if pfad == "/api/app/regeln":
        return app_regeln()
    if pfad == "/api/app/skripte":
        return app_skripte(query)
    if pfad == "/api/app/fritz/geraet":
        return fb_geraet(query.get("uid", [""])[0])
    if pfad == "/api/app/adguard":
        return app_ag_einstellungen()
    if pfad == "/api/app/verlauf":
        n = netz_stand()
        return {"verlauf": n.get("verlauf", []), "tag": n.get("tag", []), "monat": n.get("monat", [])[:15]}
    return None


def app_post(pfad, d):
    if pfad == "/api/app/schutz":
        return app_schutz(d)
    if pfad == "/api/app/regel":
        return app_regel(d)
    if pfad == "/api/app/skripte":
        return app_skripte_aktion(d)
    if pfad == "/api/app/adguard":
        return app_ag_aktion(d)
    if pfad == "/api/app/speedtest":
        return {"ok": True, "gestartet": speed_starten(), **speed_zustand()}
    if pfad == "/api/app/speedtest/iphone":
        return speed_iphone_speichern(d)
    if pfad == "/api/app/reihenfolge":
        return reihenfolge_speichern(d)
    if pfad == "/api/app/fritz/geraet":
        return fb_geraet_speichern(d)
    return None


# ----- Netzwerk als Web-App für den Home-Bildschirm (/netzwerk) -----
NW_DATEIEN = {"netzwerk.html": "text/html; charset=utf-8", "netzwerk-icon.png": "image/png",
              "nw-barlow-400.woff2": "font/woff2", "nw-barlow-500.woff2": "font/woff2",
              "nw-barlow-cond-600.woff2": "font/woff2", "nw-doto-800.woff2": "font/woff2"}
NW_MANIFEST = json.dumps({"name": "Netzwerk", "short_name": "Netzwerk", "start_url": "/netzwerk", "display": "standalone",
                          "background_color": "#050706", "theme_color": "#050706",
                          "icons": [{"src": "/netzwerk-icon.png", "sizes": "512x512", "type": "image/png"}]}).encode()


def nw_laden():
    """Holt netzwerk.html und das Icon zum selben Commit wie server.py (start.py lädt nur server.py/index.html)."""
    ordner = os.path.dirname(HTML)
    sha = lesen(os.path.join(ordner, "STAND")).strip()
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        return
    for name in NW_DATEIEN:
        try:
            req = urllib.request.Request(f"https://cdn.jsdelivr.net/gh/MitKIprogrammieren/Schichtlohn@{sha}/pulswerk/{name}",
                                         headers={"User-Agent": "pulswerk-nuc"})
            with urllib.request.urlopen(req, timeout=30) as r:
                inhalt = r.read()
            with open(os.path.join(ordner, name + ".tmp"), "wb") as f:
                f.write(inhalt)
            os.replace(os.path.join(ordner, name + ".tmp"), os.path.join(ordner, name))
        except Exception as e:
            print(f"{name} nicht geladen:", e, flush=True)


def nw_datei(name):
    for pfad in (os.path.join(os.path.dirname(HTML), name), os.path.join(os.path.dirname(os.path.abspath(__file__)), name)):
        try:
            with open(pfad, "rb") as f:
                return f.read()
        except OSError:
            continue
    return None


class StillerServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


if __name__ == "__main__":
    verlauf_laden()
    threading.Thread(target=nw_laden, daemon=True).start()
    threading.Thread(target=verlauf_schleife, daemon=True).start()
    strom_verlauf_laden()
    threading.Thread(target=mqtt_schleife, daemon=True).start()
    threading.Thread(target=strom_schleife, daemon=True).start()
    threading.Thread(target=sk_pausen_schleife, daemon=True).start()
    print(f"Pulswerk auf Port {PORT}, Messdienst {SENSOR}, Verlauf: {len(LANG)} Minuten", flush=True)
    StillerServer(("0.0.0.0", PORT), H).serve_forever()
