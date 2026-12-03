#!/usr/bin/env python3
"""Pulswerk-Messdienst für den Proxmox-Host (nur lesen).

Liefert unter http://<host>:9105/werte: CPU, RAM, Last, Netz, Temperaturen, Lüfter,
Grafikauslastung (Intel Quick Sync über intel_gpu_top) und die Auslastung jedes Gasts.
Unter /strom: Strom-Wächter (Zinto per NUT + Fühler). Nur wenn er „scharf“ geschaltet ist,
fährt er den Host bei bestätigtem Stromausfall herunter; sonst ändert der Dienst nichts am System."""
import glob
import json
import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "9105"))
# Turbo schalten dürfen nur Pulswerk (CT 100) und der Host selbst
ERLAUBT = set(os.environ.get("ERLAUBT", "192.168.1.30,127.0.0.1").split(","))
TURBO_DATEI = "/etc/pulswerk-turbo"
NO_TURBO = "/sys/devices/system/cpu/intel_pstate/no_turbo"
BOOST = "/sys/devices/system/cpu/cpufreq/boost"


def turbo_lesen():
    if os.path.exists(NO_TURBO):
        return lesen(NO_TURBO) == "0"
    if os.path.exists(BOOST):
        return lesen(BOOST) == "1"
    return None


def turbo_setzen(an):
    if os.path.exists(NO_TURBO):
        pfad, wert = NO_TURBO, "0" if an else "1"
    elif os.path.exists(BOOST):
        pfad, wert = BOOST, "1" if an else "0"
    else:
        return False
    with open(pfad, "w") as f:
        f.write(wert)
    try:
        with open(TURBO_DATEI, "w") as f:
            f.write("an" if an else "aus")
    except OSError:
        pass
    return True
WERTE = {}
GPU = {"video": None, "render": None, "takt": None, "fehlt": None}
SPERRE = threading.Lock()


def lesen(pfad, standard=None):
    try:
        with open(pfad) as f:
            return f.read().strip()
    except OSError:
        return standard


def gpu_schleife():
    """intel_gpu_top -J liefert fortlaufend JSON-Objekte; Klammern zählen und jedes Objekt auswerten."""
    while True:
        try:
            p = subprocess.Popen(["intel_gpu_top", "-J", "-s", "1000"], stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, bufsize=1)
        except FileNotFoundError:
            GPU["fehlt"] = "intel-gpu-tools nicht installiert"
            return
        buf, tiefe = "", 0
        while True:
            ch = p.stdout.read(1)
            if not ch:
                break
            if ch == "{":
                tiefe += 1
            if tiefe:
                buf += ch
            if ch == "}":
                tiefe -= 1
                if tiefe == 0:
                    try:
                        d = json.loads(buf)
                        eng = d.get("engines") or {}
                        if isinstance(eng, list):
                            eng = {e.get("name", str(i)): e for i, e in enumerate(eng)}
                        busy = lambda muster: max([float(v.get("busy", 0)) for k, v in eng.items()
                                                    if re.search(muster, k, re.I)] or [0.0])
                        GPU.update(video=round(max(busy(r"^video/"), busy(r"videoenhance")), 1),
                                   render=round(busy(r"render"), 1),
                                   takt=round(float((d.get("frequency") or {}).get("actual", 0))), fehlt=None)
                    except (ValueError, AttributeError):
                        pass
                    buf = ""
        GPU["fehlt"] = "intel_gpu_top beendet"
        time.sleep(5)


def cpu_zeiten():
    """Gesamt und je Kern: (summe, leerlauf)."""
    erg = []
    for z in lesen("/proc/stat").splitlines():
        if not z.startswith("cpu"):
            break
        t = [int(x) for x in z.split()[1:]]
        erg.append((sum(t), t[3] + t[4]))
    return erg


def netz():
    rx = tx = 0
    for z in lesen("/proc/net/dev", "").splitlines()[2:]:
        name, werte = z.split(":", 1)
        if name.strip() in ("vmbr0",):
            w = werte.split()
            rx, tx = int(w[0]), int(w[8])
    return rx, tx


def temperaturen():
    erg, luefter = [], []
    for h in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        name = lesen(h + "/name", "?")
        for t in sorted(glob.glob(h + "/temp*_input")):
            wert = lesen(t)
            if wert and wert.lstrip("-").isdigit():
                label = lesen(t.replace("_input", "_label"), "") or name
                erg.append({"quelle": name, "name": label, "grad": round(int(wert) / 1000, 1)})
        for f in sorted(glob.glob(h + "/fan*_input")):
            wert = lesen(f)
            if wert and wert.isdigit():
                luefter.append({"name": lesen(f.replace("_input", "_label"), "") or name, "upm": int(wert)})
    return erg, luefter


def prozesse():
    """CPU-Zeit aller Prozesse (Host und Gäste teilen sich den Kernel): {pid: (name, ticks, ctid)}."""
    erg = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        st = lesen(f"/proc/{d}/stat", "")
        if not st:
            continue
        try:
            name = st[st.index("(") + 1:st.rindex(")")]
            felder = st[st.rindex(")") + 2:].split()
            ticks = int(felder[11]) + int(felder[12])
        except (ValueError, IndexError):
            continue
        cg = lesen(f"/proc/{d}/cgroup", "")
        m = re.search(r"/lxc/(\d+)/", cg) or re.search(r"/qemu\.slice/(\d+)\.scope", cg)
        erg[d] = (name, ticks, int(m.group(1)) if m else 0)
    return erg


def kern_gruppen():
    """Welche Rechen-Threads gehören zu welchem echten Kern (Hyper-Threading)."""
    gruppen = {}
    for p in sorted(glob.glob("/sys/devices/system/cpu/cpu[0-9]*/topology/core_id")):
        n = int(re.search(r"cpu(\d+)/", p).group(1))
        gruppen.setdefault(int(lesen(p, "0")), []).append(n)
    return [gruppen[k] for k in sorted(gruppen)]


def gaeste():
    """Gäste (LXC und VMs) mit ihren cgroups."""
    erg = []
    for pfad in glob.glob("/sys/fs/cgroup/lxc/*") + glob.glob("/sys/fs/cgroup/qemu.slice/*.scope"):
        m = re.search(r"/(\d+)(?:\.scope)?$", pfad)
        if not m:
            continue
        vmid = m.group(1)
        konf = lesen(f"/etc/pve/lxc/{vmid}.conf") or lesen(f"/etc/pve/qemu-server/{vmid}.conf") or ""
        n = re.search(r"^(?:hostname|name):\s*(\S+)", konf, re.M)
        stat = lesen(pfad + "/cpu.stat", "")
        u = re.search(r"usage_usec (\d+)", stat)
        erg.append({"id": int(vmid), "name": n.group(1) if n else vmid, "usec": int(u.group(1)) if u else 0,
                    "ram": int(lesen(pfad + "/memory.current", "0") or 0)})
    return erg


def mess_schleife():
    kerne = os.cpu_count() or 1
    hz = os.sysconf("SC_CLK_TCK")
    gruppen = kern_gruppen()
    alt = None
    while True:
        jetzt = time.time()
        zeiten = cpu_zeiten()
        ges, leer = zeiten[0]
        rx, tx = netz()
        g = gaeste()
        pr = prozesse()
        if alt:
            dt = jetzt - alt["zeit"]
            d_ges = ges - alt["ges"]
            cpu = 100 * (1 - (leer - alt["leer"]) / d_ges) if d_ges else 0
            je_thread = []
            for (g1, l1), (g0, l0) in zip(zeiten[1:], alt["zeiten"][1:]):
                je_thread.append(100 * (1 - (l1 - l0) / (g1 - g0)) if g1 > g0 else 0)
            # je echtem Kern: Mittel seiner Threads
            je_kern = [round(sum(je_thread[t] for t in grp if t < len(je_thread)) / len(grp), 1) for grp in gruppen] or \
                [round(x, 1) for x in je_thread]
            je_strang = [[round(je_thread[t], 1) for t in grp if t < len(je_thread)] for grp in gruppen]
            namen = {x["id"]: x["name"] for x in g}
            top = []
            for pid, (name, ticks, ct) in pr.items():
                vorher = alt["pr"].get(pid)
                if vorher and vorher[0] == name and ticks > vorher[1]:
                    top.append({"name": name, "gast": namen.get(ct, "Proxmox" if not ct else str(ct)),
                                "cpu": round((ticks - vorher[1]) / hz / dt / kerne * 100, 1)})
            sammel = {}
            for t in top:
                k = (t["name"], t["gast"])
                sammel[k] = sammel.get(k, 0) + t["cpu"]
            top = sorted(({"name": k[0], "gast": k[1], "cpu": round(v, 1)} for k, v in sammel.items()),
                         key=lambda x: -x["cpu"])[:8]
            vorher = {x["id"]: x["usec"] for x in alt["gaeste"]}
            gl = [{"id": x["id"], "name": x["name"], "ram": x["ram"],
                   "cpu": round(max(0, x["usec"] - vorher.get(x["id"], x["usec"])) / (dt * 1e6 * kerne) * 100, 1)}
                  for x in g]
            mem = {k: int(v.split()[0]) * 1024 for k, v in
                   (z.split(":", 1) for z in lesen("/proc/meminfo").splitlines())}
            temps, luefter = temperaturen()
            with SPERRE:
                WERTE.update(zeit=round(jetzt, 1), kerne=kerne, cpu=round(cpu, 1), kerne_last=je_kern, kerne_straenge=je_strang, prozesse=top, turbo=turbo_lesen(),
                             last=[float(x) for x in lesen("/proc/loadavg").split()[:3]],
                             ram=mem["MemTotal"] - mem["MemAvailable"], ram_max=mem["MemTotal"],
                             netz_rx=round((rx - alt["rx"]) * 8 / dt), netz_tx=round((tx - alt["tx"]) * 8 / dt),
                             temperaturen=temps, luefter=luefter, gpu=dict(GPU),
                             gaeste=sorted(gl, key=lambda x: -x["cpu"]))
        alt = {"zeit": jetzt, "ges": ges, "leer": leer, "zeiten": zeiten, "pr": {k: (v[0], v[1]) for k, v in pr.items()}, "rx": rx, "tx": tx, "gaeste": g}
        time.sleep(1)


# ---------- Strom-Wächter: fährt den Host bei Stromausfall sauber herunter ----------
# Quellen: 1) Zinto per NUT (Status OB = auf Batterie, LB = Akku fast leer)
#          2) Fühler ohne USV (z. B. BT-Proxy) – ist er weg, der Router aber da, fehlt Netzstrom.
# "scharf" ist ab Werk AUS: dann wird nur beobachtet und protokolliert.
STROM_DATEI = os.environ.get("STROM_DATEI", "/etc/pulswerk-strom.json")
STROM_STANDARD = {"scharf": False, "fuehler_ip": "", "router_ip": "192.168.1.1", "nut_host": "192.168.1.3",
                  "nut_port": 3493, "nut_ups": "", "wartezeit_min": 3}
INTERVALL = int(os.environ.get("STROM_INTERVALL", "30"))
STROM = {"zustand": "start", "text": "Wächter startet …", "zaehler": 0, "grenze": 6, "probe": False,
         "zinto": None, "fuehler": None, "router": None, "zeit": None, "log": []}
STROM_SPERRE = threading.Lock()
STROM_WECKER = threading.Event()


def strom_konfig():
    k = dict(STROM_STANDARD)
    try:
        with open(STROM_DATEI) as f:
            k.update({x: v for x, v in json.load(f).items() if x in STROM_STANDARD})
    except (OSError, ValueError):
        pass
    return k


def strom_konfig_setzen(neu):
    k = strom_konfig()
    for x, v in neu.items():
        if x not in STROM_STANDARD:
            continue
        if x == "scharf":
            v = bool(v)
        elif x in ("nut_port", "wartezeit_min"):
            v = int(v)
            if x == "wartezeit_min" and not 1 <= v <= 30:
                raise ValueError("Wartezeit 1–30 Minuten")
        else:
            v = str(v).strip()
            if x.endswith("_ip") or x == "nut_host":
                if v and not re.fullmatch(r"[0-9A-Za-z.\-]{1,64}", v):
                    raise ValueError("Ungültige Adresse: " + v)
        k[x] = v
    tmp = STROM_DATEI + ".tmp"
    with open(tmp, "w") as f:
        json.dump(k, f, indent=1)
    os.replace(tmp, STROM_DATEI)
    return k


def strom_log(text):
    eintrag = time.strftime("%d.%m. %H:%M:%S") + "  " + text
    STROM["log"].insert(0, eintrag)
    del STROM["log"][40:]
    print("Strom-Wächter: " + text, flush=True)


def ping(ip):
    """(erreichbar, Millisekunden) – zwei Versuche, damit ein verlorenes WLAN-Paket nicht zählt."""
    if not ip:
        return None, None
    for _ in range(2):
        try:
            r = subprocess.run(["ping", "-n", "-c", "1", "-W", "2", ip], capture_output=True, text=True, timeout=5)
        except FileNotFoundError:
            return None, None   # kein ping-Programm: lieber „unbekannt“ als ein falscher Stromausfall
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            m = re.search(r"time[=<]([\d.]+)", r.stdout)
            return True, round(float(m.group(1)), 1) if m else None
    return False, None


def nut_lesen(host, port, ups=""):
    """Liest alle Variablen einer USV vom NUT-Server (Klartext-Protokoll, nur lesen)."""
    import socket
    with socket.create_connection((host, int(port)), timeout=4) as s:
        f = s.makefile("rw", encoding="utf-8", newline="\n")

        def liste(befehl, ende):
            f.write(befehl + "\n")
            f.flush()
            zeilen = []
            while True:
                z = f.readline()
                if not z:
                    raise OSError("NUT hat die Verbindung beendet")
                z = z.strip()
                if z.startswith("ERR"):
                    raise OSError("NUT: " + z)
                if z.startswith(ende):
                    return zeilen
                zeilen.append(z)

        if not ups:
            for z in liste("LIST UPS", "END LIST UPS"):
                m = re.match(r'UPS (\S+)', z)
                if m:
                    ups = m.group(1)
                    break
            if not ups:
                raise OSError("NUT meldet keine USV")
        werte = {}
        for z in liste("LIST VAR " + ups, "END LIST VAR"):
            m = re.match(r'VAR \S+ (\S+) "(.*)"$', z)
            if m:
                werte[m.group(1)] = m.group(2)
        try:
            f.write("LOGOUT\n")
            f.flush()
        except OSError:
            pass
        return ups, werte


def zinto_auswerten(werte):
    st = werte.get("ups.status", "").split()
    try:
        last = float(werte.get("ups.load", ""))
    except ValueError:
        last = None
    try:
        watt = float(werte["ups.realpower"])
    except (KeyError, ValueError):
        try:
            nenn = float(werte.get("ups.realpower.nominal") or 900)
        except ValueError:
            nenn = 900.0
        watt = round(last / 100 * nenn) if last is not None else None
    zahl = lambda k: float(werte[k]) if k in werte and re.fullmatch(r"-?[\d.]+", werte[k]) else None
    return {"status": st, "am_netz": "OL" in st, "batterie": "OB" in st, "leer": "LB" in st,
            "akku": zahl("battery.charge"), "laufzeit_s": zahl("battery.runtime"), "last": last, "watt": watt,
            "ein_v": zahl("input.voltage"), "aus_v": zahl("output.voltage"), "modell": werte.get("ups.model") or werte.get("device.model")}


def waechter_schleife():
    letzt = None
    while True:
        k = strom_konfig()
        grenze = max(1, round(k["wartezeit_min"] * 60 / INTERVALL))
        zinto = None
        if k["nut_host"]:
            try:
                name, werte = nut_lesen(k["nut_host"], k["nut_port"], k["nut_ups"])
                zinto = dict(zinto_auswerten(werte), name=name, ok=True)
            except Exception as e:
                zinto = {"ok": False, "fehler": str(e)}
        fu, fu_ms = ping(k["fuehler_ip"])
        ro, _ = ping(k["router_ip"])
        with STROM_SPERRE:
            probe = STROM["probe"]
        # Entscheidung
        sofort = False
        if probe:
            ausfall, grund = True, "Probelauf – Stromausfall wird nur gespielt"
        elif zinto and zinto.get("ok") and zinto["batterie"]:
            ausfall, grund = True, "Zinto läuft auf Batterie"
            sofort = zinto["leer"]
        elif zinto and zinto.get("ok") and zinto["am_netz"]:
            ausfall, grund = False, "Zinto am Netz" + ("" if fu is not False else " (Fühler antwortet nicht)")
        elif fu is False and ro:
            ausfall, grund = True, "Fühler weg, Router da"
        elif fu is False and ro is False:
            ausfall, grund = None, "Fühler und Router weg – eher ein Netzproblem"
        elif fu is None and not (zinto and zinto.get("ok")):
            ausfall, grund = None, "Kein Fühler eingetragen und Zinto nicht erreichbar"
        else:
            ausfall, grund = False, "Netzstrom da"
        aus_jetzt = False
        with STROM_SPERRE:
            if ausfall:
                STROM["zaehler"] = grenze if sofort else STROM["zaehler"] + 1
                zustand = "ausfall"
            elif ausfall is False:
                if STROM["zaehler"]:
                    strom_log("Strom wieder da – Zähler zurückgesetzt")
                STROM["zaehler"] = 0
                zustand = "ok"
            else:
                zustand = "unklar"
            if zustand != letzt or ausfall:
                strom_log(f"{grund} ({STROM['zaehler']}/{grenze})" if ausfall else grund)
            letzt = zustand
            if ausfall and STROM["zaehler"] >= grenze:
                if probe:
                    strom_log("Probelauf: Jetzt würde der NUC herunterfahren – es passiert nichts.")
                    STROM.update(probe=False, zaehler=0)
                    zustand = "probe_fertig"
                elif k["scharf"]:
                    strom_log("Stromausfall bestätigt – NUC fährt herunter.")
                    zustand = "herunterfahren"
                    aus_jetzt = True
                else:
                    zustand = "nicht_scharf"
            STROM.update(zustand=zustand, text=grund, grenze=grenze, zinto=zinto, zeit=round(time.time()),
                         fuehler={"ip": k["fuehler_ip"], "ok": fu, "ms": fu_ms},
                         router={"ip": k["router_ip"], "ok": ro})
        if aus_jetzt:
            subprocess.Popen(["/sbin/shutdown", "-h", "now", "Pulswerk: Stromausfall"])
            time.sleep(600)
        STROM_WECKER.wait(2 if probe else INTERVALL)
        STROM_WECKER.clear()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def antwort(self, code, daten):
        body = json.dumps(daten).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def strom_post(self, pfad):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            daten = json.loads(self.rfile.read(min(n, 4000)) or b"{}")
            if pfad == "/strom/probe":
                with STROM_SPERRE:
                    STROM["probe"] = bool(daten.get("an"))
                    STROM["zaehler"] = 0
                    strom_log("Probelauf gestartet" if STROM["probe"] else "Probelauf abgebrochen")
            else:
                k = strom_konfig_setzen(daten)
                with STROM_SPERRE:
                    strom_log("Einstellungen gespeichert" + (" – Wächter ist SCHARF" if k["scharf"] else " – nur beobachten"))
            STROM_WECKER.set()
            return self.antwort(200, {"ok": True})
        except (ValueError, OSError, TypeError) as e:
            return self.antwort(400, {"ok": False, "text": str(e)})

    def do_POST(self):
        pfad = self.path.split("?")[0]
        if pfad in ("/strom", "/strom/probe") and self.client_address[0] in ERLAUBT:
            return self.strom_post(pfad)
        if pfad != "/turbo" or self.client_address[0] not in ERLAUBT:
            self.send_response(403)
            self.end_headers()
            return
        n = int(self.headers.get("Content-Length") or 0)
        try:
            an = bool(json.loads(self.rfile.read(min(n, 100)) or b"{}").get("an"))
            ok = turbo_setzen(an)
        except (ValueError, OSError):
            ok = False
        body = json.dumps({"ok": ok, "turbo": turbo_lesen()}).encode()
        self.send_response(200 if ok else 500)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/strom":
            with STROM_SPERRE:
                d = dict(STROM, konfig=strom_konfig())
            return self.antwort(200, d)
        if self.path.split("?")[0] != "/werte":
            self.send_response(404)
            self.end_headers()
            return
        with SPERRE:
            body = json.dumps(WERTE).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    # gespeicherte Turbo-Wahl nach Neustart wieder anwenden
    if lesen(TURBO_DATEI) in ("an", "aus"):
        try:
            turbo_setzen(lesen(TURBO_DATEI) == "an")
        except OSError:
            pass
    threading.Thread(target=gpu_schleife, daemon=True).start()
    threading.Thread(target=mess_schleife, daemon=True).start()
    threading.Thread(target=waechter_schleife, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
