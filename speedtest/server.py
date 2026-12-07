"""Speedtest für die NAS: Ookla-Messung (speedtest.net) und Leitungs-Auslastung aus der FritzBox."""
import http.server, json, os, re, subprocess, tarfile, threading, time, urllib.request
from collections import deque
D = os.environ.get("DATEN", "/daten"); PORT = int(os.environ.get("PORT", "8097"))
FB = os.environ.get("FB", "http://192.168.1.1:49000")
HIER = os.path.dirname(os.path.abspath(__file__))
CLI = os.path.join(D, "speedtest"); DATEI = os.path.join(D, "messungen.json")
OOKLA = "https://install.speedtest.net/app/cli/ookla-speedtest-1.2.0-linux-x86_64.tgz"
ALLE_H = float(os.environ.get("ALLE_STUNDEN", "0"))
LOCK = threading.Lock()
T = {"laeuft": False, "phase": "", "wert": 0, "fehler": ""}
F = {"ok": False, "max_down": 0, "max_up": 0, "fehler": "startet"}
SEGMENT = {}  # Netzauslastung des Kabelsegments, noch ohne Quelle
LIVE = deque(maxlen=1200)  # 3 s x 1200 = 1 Stunde

def messungen():
    try:
        with open(DATEI) as f: return json.load(f)
    except (OSError, ValueError): return []

def fb(aktion):
    s = "urn:schemas-upnp-org:service:WANCommonInterfaceConfig:1"
    b = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
         's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:%s xmlns:u="%s"/></s:Body></s:Envelope>' % (aktion, s))
    r = urllib.request.Request(FB + "/igdupnp/control/WANCommonIFC1", b.encode(),
        {"Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": s + "#" + aktion})
    with urllib.request.urlopen(r, timeout=5) as a: x = a.read().decode("utf-8", "replace")
    return lambda n: int((re.search("<New%s>(\\d+)<" % n, x) or [0, 0])[1])

def fritz():
    n = 0
    while True:
        try:
            if n % 100 == 0 or not F["max_down"]:
                g = fb("GetCommonLinkProperties")
                F.update(max_down=g("Layer1DownstreamMaxBitRate"), max_up=g("Layer1UpstreamMaxBitRate"))
            g = fb("GetAddonInfos")
            LIVE.append([int(time.time()), g("ByteReceiveRate") * 8, g("ByteSendRate") * 8])
            F.update(ok=True, fehler="")
        except Exception as e:
            F.update(ok=False, fehler="FritzBox: %s" % e)
        n += 1
        time.sleep(3)

def cli():
    if os.path.exists(CLI): return
    t = os.path.join(D, "ookla.tgz")
    urllib.request.urlretrieve(OOKLA, t)
    with tarfile.open(t) as z, open(CLI + ".neu", "wb") as f: f.write(z.extractfile("speedtest").read())
    os.chmod(CLI + ".neu", 0o755); os.replace(CLI + ".neu", CLI); os.remove(t)

def lauf():
    try:
        cli()
        p = subprocess.Popen([CLI, "--accept-license", "--accept-gdpr", "-f", "jsonl", "-p", "yes"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env={**os.environ, "HOME": D})
        wache = threading.Timer(150, p.kill); wache.start()
        erg, letzte = None, ""
        for z in p.stdout:
            letzte = z.strip() or letzte
            try: j = json.loads(z)
            except ValueError: continue
            a = j.get("type")
            if a == "ping": T.update(phase="ping", wert=j["ping"].get("latency", 0))
            elif a in ("download", "upload"): T.update(phase=a, wert=j[a].get("bandwidth", 0) * 8)
            elif a == "result": erg = j
            elif a == "log" and j.get("level") == "error": letzte = j.get("message", letzte)
        p.wait(); wache.cancel()
        if not erg: raise RuntimeError(letzte[:200] or "kein Ergebnis")
        m = {"zeit": int(time.time()), "down": erg["download"]["bandwidth"] * 8, "up": erg["upload"]["bandwidth"] * 8,
             "ping": erg["ping"]["latency"], "server": erg["server"]["name"] + ", " + erg["server"]["location"],
             "isp": erg.get("isp", ""), "link": erg.get("result", {}).get("url", "")}
        v = messungen()[-999:] + [m]
        with open(DATEI + ".neu", "w") as f: json.dump(v, f)
        os.replace(DATEI + ".neu", DATEI)
        T.update(phase="fertig", fehler="")
    except Exception as e: T.update(phase="", fehler=str(e))
    finally: T["laeuft"] = False

def start():
    with LOCK:
        if T["laeuft"]: return
        T.update(laeuft=True, phase="start", wert=0, fehler="")
    threading.Thread(target=lauf, daemon=True).start()

def uhr():
    while True:
        time.sleep(60)
        v = messungen()
        if not v or time.time() - v[-1]["zeit"] > ALLE_H * 3600: start()

class H(http.server.BaseHTTPRequestHandler):
    def aus(self, b, typ="application/json", code=200):
        self.send_response(code); self.send_header("Content-Type", typ); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == "/api":
            self.aus(json.dumps({"test": T, "fritz": F, "segment": SEGMENT or None, "live": list(LIVE)[-200:], "messungen": messungen()[-30:]}).encode())
        elif self.path == "/":
            with open(os.path.join(HIER, "index.html"), "rb") as f: self.aus(f.read(), "text/html; charset=utf-8")
        else: self.aus(b"{}", code=404)
    def do_POST(self):
        # eigener Header: fremde Webseiten können so keinen Test auslösen
        if self.path == "/start" and self.headers.get("X-Speedtest"): start(); self.aus(b"{}")
        else: self.aus(b"{}", code=403)
    def log_message(self, *a): pass

if __name__ == "__main__":
    os.makedirs(D, exist_ok=True)
    threading.Thread(target=fritz, daemon=True).start()
    if ALLE_H > 0: threading.Thread(target=uhr, daemon=True).start()
    http.server.ThreadingHTTPServer(("", PORT), H).serve_forever()
