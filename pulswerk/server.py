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
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8088"))
SENSOR = os.environ.get("SENSOR", "http://192.168.1.5:9105/werte")
HTML = os.environ.get("HTML", os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html"))
CG = os.environ.get("CG", "/cg")
SOCK = "/var/run/docker.sock"
NETZ = os.environ.get("NETZ", "http://127.0.0.1:8098").rstrip("/")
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


def strom_konfig():
    try:
        with open(STROM_DATEI) as f:
            k = json.load(f)
        return {**STROM_STANDARD, **k}
    except (OSError, ValueError):
        return json.loads(json.dumps(STROM_STANDARD))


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
            liste.append({"id": gid, "name": name, "ort": ort, "sensor": sensor, "z2m": z2m, "fuehler": bool(g.get("fuehler")),
                          "gruppe": "drucker" if g.get("gruppe") == "drucker" else ""})
        k["geraete"] = liste
    os.makedirs(DATEN, exist_ok=True)
    with open(STROM_DATEI + ".tmp", "w") as f:
        json.dump(k, f, indent=1)
    os.replace(STROM_DATEI + ".tmp", STROM_DATEI)
    return k


# ---------- MQTT direkt (Zigbee2MQTT), ohne Home Assistant – kleines MQTT-3.1.1 nur mit der Standardbibliothek ----------
MQTT = {"verbunden": False, "fehler": "", "geraete": {}}   # geraete: Name → {"w": Watt, "t": Zeit}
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
                s.sendall(_mqtt_paket(0x82, (1).to_bytes(2, "big") + _mqtt_text(basis + "/+") + b"\x00"))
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
                    if not name or name == "bridge":
                        continue
                    try:
                        j = json.loads(rest)
                    except ValueError:
                        continue
                    if isinstance(j, dict) and isinstance(j.get("power"), (int, float)):
                        with SPERRE:
                            MQTT["geraete"][name] = {"w": round(float(j["power"]), 1), "t": time.time()}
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
        if v and (MQTT["verbunden"] or time.time() - v["t"] < 900):
            erg[g["id"]] = v["w"]
    return erg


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
        fehlen = dict(k, geraete=[g for g in k["geraete"] if g["id"] not in per_mqtt])
        werte, fehler = ha_watt(fehlen)
        je = {g["id"]: werte[g["sensor"]] for g in fehlen["geraete"] if g.get("sensor") in werte}
        quelle = {gid: "mqtt" for gid in per_mqtt} | {gid: "ha" for gid in je}
        je.update(per_mqtt)
        jetzt = time.time()
        with SPERRE:
            STROM_LIVE.update(zeit=round(jetzt), zinto=zinto, waechter=waechter, watt=je, quelle=quelle, fehler={"ha": fehler},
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
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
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
        if self.path.split("?")[0] == "/api/turbo":
            n = int(self.headers.get("Content-Length") or 0)
            try:
                an = bool(json.loads(self.rfile.read(min(n, 100)) or b"{}").get("an"))
            except ValueError:
                return self.senden(400, b'{"ok":false}', "application/json")
            code, body = turbo(an)
            return self.senden(code, body, "application/json")
        self.senden(404, b"nicht gefunden", "text/plain")

    def do_GET(self):
        pfad = self.path.split("?")[0]
        if pfad.startswith("/api/netz/"):
            return self.senden(*netz_weiter("GET", self.path))
        if pfad == "/api/verlauf":
            b = (self.path.split("bereich=")[1].split("&")[0] if "bereich=" in self.path else "1h")
            self.senden(200, json.dumps(verlauf(b)).encode(), "application/json")
        elif pfad == "/api/strom":
            self.senden(200, json.dumps(strom_daten()).encode(), "application/json")
        elif pfad == "/api/strom/verlauf":
            b = (self.path.split("bereich=")[1].split("&")[0] if "bereich=" in self.path else "24h")
            self.senden(200, json.dumps(strom_verlauf(b)).encode(), "application/json")
        elif pfad == "/api/plan":
            self.senden(200, json.dumps(plan()).encode(), "application/json")
        elif pfad == "/api/werte":
            self.senden(200, json.dumps(werte()).encode(), "application/json")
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


class StillerServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass


if __name__ == "__main__":
    verlauf_laden()
    threading.Thread(target=verlauf_schleife, daemon=True).start()
    strom_verlauf_laden()
    threading.Thread(target=mqtt_schleife, daemon=True).start()
    threading.Thread(target=strom_schleife, daemon=True).start()
    print(f"Pulswerk auf Port {PORT}, Messdienst {SENSOR}, Verlauf: {len(LANG)} Minuten", flush=True)
    StillerServer(("0.0.0.0", PORT), H).serve_forever()
