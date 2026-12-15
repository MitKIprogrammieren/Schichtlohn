"""Netzplatte – Weboberfläche für die Netzwerkplatte (Samba-Freigabe im LXC „netzplatte“).

Nur fürs Heimnetz, ohne Anmeldung. Schreiben geht nur mit eigenem Kopf (X-Netzplatte), damit fremde
Webseiten im Browser nichts auslösen können. Löschen verschiebt in den Papierkorb (.papierkorb).
"""
import ipaddress
import json
import os
import shutil
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HIER = os.path.dirname(os.path.abspath(__file__))
DATEN = os.path.realpath(os.environ.get("DATEN", "/daten"))
KORB = os.path.join(DATEN, ".papierkorb")
PORT = int(os.environ.get("PORT", "8080"))
WERKE = os.environ.get("WERKE", "http://192.168.1.43:8090")
PLATTE = os.environ.get("PLATTE", "860")
ZUGANG = os.environ.get("SMB_PASSWORT", "")
NETZE = [ipaddress.ip_network(n) for n in ("192.168.1.0/24", "127.0.0.0/8", "172.16.0.0/12")]
TEIL = ".hochladen-"
RESERVE = 1 << 30
IDX = {"dateien": 0, "woche": 0, "neueste": [], "papierkorb": 0}
SSD = {}
NEU = threading.Event()


class Fehler(Exception):
    pass


def versteckt(n):
    return n.startswith(".") or n == "lost+found"


def pfad(rel):
    teile = [t for t in str(rel or "").split("/") if t]
    if any(t == ".." or "\0" in t or versteckt(t) for t in teile):
        raise Fehler("Ungültiger Pfad")
    p = os.path.join(DATEN, *teile)
    if os.path.realpath(p) != p:
        raise Fehler("Ungültiger Pfad")
    return p


def name_ok(n):
    n = str(n or "").strip()
    if not n or versteckt(n) or len(n.encode()) > 200 or any(c in '/\\:*?"<>|' or ord(c) < 32 for c in n):
        raise Fehler("Dieser Name geht nicht")
    return n


def frei_name(ordner, n):
    stamm, endung = os.path.splitext(n)
    i, k = 1, n
    while os.path.lexists(os.path.join(ordner, k)):
        i += 1
        k = f"{stamm} ({i}){endung}"
    return os.path.join(ordner, k)


def eintrag(p, st):
    return {"p": os.path.relpath(p, DATEN), "n": os.path.basename(p), "g": st.st_size, "z": int(st.st_ctime)}


def index():
    n = woche = korb = 0
    alle = []
    grenze = time.time() - 7 * 86400
    for wurzel, ordner, dateien in os.walk(DATEN):
        im_korb = wurzel == KORB or wurzel.startswith(KORB + "/")
        if not im_korb:
            ordner[:] = [o for o in ordner if not versteckt(o) or (wurzel == DATEN and o == ".papierkorb")]
        for d in dateien:
            p = os.path.join(wurzel, d)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if im_korb:
                korb += st.st_size
                continue
            if versteckt(d) or os.path.islink(p):
                continue
            n += 1
            if st.st_ctime > grenze:
                woche += st.st_size
            alle.append((st.st_ctime, p, st))
            if len(alle) > 500:
                alle.sort(key=lambda x: -x[0])
                del alle[12:]
    alle.sort(key=lambda x: -x[0])
    IDX.update(dateien=n, woche=woche, papierkorb=korb, neueste=[eintrag(p, st) for _, p, st in alle[:12]])


def ssd_lesen():
    with urllib.request.urlopen(WERKE + "/api/platten", timeout=20) as r:
        for d in json.loads(r.read())["platten"]:
            if PLATTE in (d.get("modell") or ""):
                return d
    return {}


def dauerlauf():
    ssd_zeit = 0
    while True:
        NEU.clear()
        try:
            index()
        except Exception as e:
            print("Index:", e, flush=True)
        if time.time() - ssd_zeit > 300:
            ssd_zeit = time.time()
            try:
                neu = ssd_lesen()
            except Exception as e:
                neu = {}
                print("SSD-Werte:", e, flush=True)
            SSD.clear()
            SSD.update(neu)
        NEU.wait(60)
        time.sleep(1)


def platz():
    s = os.statvfs(DATEN)
    belegt, frei = (s.f_blocks - s.f_bfree) * s.f_frsize, s.f_bavail * s.f_frsize
    return {"belegt": belegt, "frei": frei, "gesamt": belegt + frei}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 120

    def log_message(self, *a):
        pass

    def aus(self, code, body, typ="application/json; charset=utf-8", kopf=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in {"Content-Type": typ, "Content-Length": len(body), "Cache-Control": "no-store",
                     "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", **(kopf or {})}.items():
            self.send_header(k, str(v))
        if code >= 400:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def darf(self, schreiben=False):
        # Nur Heimnetz, nur echte Adresse (schützt gegen umgebogene Namen), Schreiben nur von der eigenen Seite
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].lower()
        try:
            host_ok = any(ipaddress.ip_address(host) in n for n in NETZE)
        except ValueError:
            host_ok = host in ("localhost", "netzplatte", "netzplatte.home", "netzplatte.fritz.box")
        if not host_ok or not any(ipaddress.ip_address(self.client_address[0]) in n for n in NETZE):
            self.aus(403, {"fehler": "Nur im Heimnetz"})
            return False
        if schreiben and self.headers.get("X-Netzplatte") != "1":
            self.aus(403, {"fehler": "Nicht erlaubt"})
            return False
        return True

    def lauf(self, fn):
        try:
            fn()
        except Fehler as e:
            self.aus(400, {"fehler": str(e)})
        except FileNotFoundError:
            self.aus(404, {"fehler": "Gibt es nicht (mehr)"})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except (OSError, ValueError) as e:
            print("Fehler:", repr(e), flush=True)
            self.aus(500, {"fehler": "Das hat nicht geklappt"})

    def do_GET(self):
        if self.darf():
            self.lauf(self._get)

    def _get(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.path == "/":
            with open(os.path.join(HIER, "index.html"), "rb") as f:
                return self.aus(200, f.read(), "text/html; charset=utf-8")
        if u.path == "/symbol.png":
            with open(os.path.join(HIER, "symbol.png"), "rb") as f:
                return self.aus(200, f.read(), "image/png")
        if u.path == "/gesund":
            return self.aus(200, {"ok": os.path.isdir(DATEN)})
        if u.path == "/api/kurz":
            return self.aus(200, {**platz(), "temperatur": SSD.get("temperatur")}, kopf={"Access-Control-Allow-Origin": WERKE})
        if u.path == "/api/zugang":
            # Passwort nur auf Nachfrage von der eigenen Seite, nie zwischenspeichern
            if self.headers.get("X-Netzplatte") != "1":
                return self.aus(403, {"fehler": "Nicht erlaubt"})
            return self.aus(200, {"passwort": ZUGANG}, kopf={"Cache-Control": "no-store"})
        if u.path == "/api/stand":
            return self.aus(200, {**platz(), **IDX, "ssd": dict(SSD)})
        if u.path == "/api/ordner":
            p = pfad(q.get("p"))
            liste = []
            with os.scandir(p) as s:
                for e in s:
                    if versteckt(e.name) or e.is_symlink():
                        continue
                    liste.append({**eintrag(e.path, e.stat()), "o": e.is_dir()})
            liste.sort(key=lambda x: (not x["o"], x["n"].lower()))
            return self.aus(200, {"liste": liste})
        if u.path == "/datei":
            p = pfad(q.get("p"))
            if not os.path.isfile(p):
                raise FileNotFoundError
            with open(p, "rb") as f:
                groesse = os.fstat(f.fileno()).st_size
                self.send_response(200)
                # Immer als Download – nie im Browser ausführen
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(os.path.basename(p), safe=""))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(groesse))
                self.end_headers()
                try:
                    rest = groesse
                    while rest:
                        b = f.read(min(1 << 20, rest))
                        if not b:
                            break
                        self.wfile.write(b)
                        rest -= len(b)
                    if rest:
                        self.close_connection = True
                except OSError:
                    self.close_connection = True
            return
        self.aus(404, {"fehler": "nicht gefunden"})

    def do_PUT(self):
        if self.darf(True):
            self.lauf(self._put)

    def _put(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if u.path != "/api/datei" or self.headers.get("Content-Length") is None:
            raise Fehler("Ungültige Anfrage")
        ordner, n = pfad(q.get("p")), name_ok(q.get("n"))
        if not os.path.isdir(ordner):
            raise FileNotFoundError
        rest = int(self.headers["Content-Length"])
        if rest < 0 or rest > platz()["frei"] - RESERVE:
            raise Fehler("Nicht genug Platz auf der Platte")
        teil = os.path.join(ordner, f"{TEIL}{time.time_ns()}-{threading.get_ident()}")
        try:
            with open(teil, "xb") as f:
                while rest:
                    b = self.rfile.read(min(1 << 20, rest))
                    if not b:
                        raise ConnectionResetError
                    f.write(b)
                    rest -= len(b)
            while True:                 # nie etwas überschreiben
                ziel = frei_name(ordner, n)
                try:
                    os.link(teil, ziel)
                    break
                except FileExistsError:
                    continue
        finally:
            if os.path.exists(teil):
                os.unlink(teil)
        NEU.set()
        self.aus(200, {"ok": True, "n": os.path.basename(ziel)})

    def do_POST(self):
        if self.darf(True):
            self.lauf(self._post)

    def _post(self):
        laenge = int(self.headers.get("Content-Length") or 0)
        if not 0 <= laenge <= 20000:
            raise Fehler("Ungültige Anfrage")
        d = json.loads(self.rfile.read(laenge) or b"{}")
        if not isinstance(d, dict):
            raise Fehler("Ungültige Anfrage")
        if self.path == "/api/ordner":
            try:
                os.mkdir(os.path.join(pfad(d.get("p")), name_ok(d.get("n"))))
            except FileExistsError:
                raise Fehler("Den Namen gibt es schon")
        elif self.path in ("/api/loeschen", "/api/umbenennen"):
            p = pfad(d.get("p"))
            if p == DATEN or not os.path.lexists(p):
                raise FileNotFoundError
            if self.path == "/api/loeschen":
                os.makedirs(KORB, exist_ok=True)
                os.rename(p, frei_name(KORB, time.strftime("%Y%m%d-%H%M%S ") + os.path.basename(p)))
            else:
                ziel = os.path.join(os.path.dirname(p), name_ok(d.get("n")))
                if os.path.lexists(ziel):
                    raise Fehler("Den Namen gibt es schon")
                os.rename(p, ziel)
        elif self.path == "/api/papierkorb":
            if os.path.islink(KORB):
                raise Fehler("Papierkorb ist ungültig")
            if os.path.isdir(KORB):
                shutil.rmtree(KORB)
        else:
            return self.aus(404, {"fehler": "nicht gefunden"})
        NEU.set()
        self.aus(200, {"ok": True})


class Server(ThreadingHTTPServer):
    daemon_threads = True


if __name__ == "__main__":
    if os.getuid() == 0:                # gleicher Benutzer wie die Samba-Freigabe
        os.setgroups([])
        os.setgid(1000)
        os.setuid(1000)
    os.umask(0o002)
    threading.Thread(target=dauerlauf, daemon=True).start()
    print(f"Netzplatte auf Port {PORT}", flush=True)
    Server(("0.0.0.0", PORT), H).serve_forever()
