"""Prüfung für die Repetier-Anbindung: nachgebauter Repetier-Server (Antworten wie am Prusa BEAR), Druck von Start bis Abbuchung."""
import sys, os, json, threading, time, http.server, tempfile
sys.path.insert(0, sys.argv[1])
ZUST = {"job": "none", "done": 0, "online": 1}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _j(self, d):
        b = json.dumps(d).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path.startswith("/printer/list"):
            e = {"name": "Prusa BEAR", "slug": "Prusa_BEAR", "online": ZUST["online"], "job": ZUST["job"], "jobid": 1 if ZUST["job"] != "none" else 0,
                 "done": ZUST["done"], "printTime": 1805.3, "printedTimeComp": 1805.3 * ZUST["done"] / 100, "paused": False, "pauseState": 0, "active": True}
            return self._j({"data": [{"name": "Prusa BEAR BMG MosQuito", "slug": "Prusa_BEAR_BMG_MosQuito", "online": 0, "job": "none", "active": True}, e]})
        if "a=stateList" in self.path:
            return self._j({"Prusa_BEAR": {"activeExtruder": 0, "extruder": [{"tempRead": 215.2, "tempSet": 215}], "heatedBeds": [{"tempRead": 60.1, "tempSet": 60}], "layer": 12}})
        if "a=jobInfo" in self.path:  # wie in der Repetier-Doku: manchmal nur Länge, kein Volumen
            return self._j({"id": 1, "name": "Halter", "printTime": 1805.3, "volumeTotal": 0, "volumeUsage": [0, 0], "extruderUsage": [920.790254, 0], "filamentTotal": 920.790254})
        if "a=listJobs" in self.path:  # laufender Druck fehlt ohne includeRunning
            return self._j({"data": []})
        if self.path.startswith("/dyn/render_image"):
            b = b"\x89PNG\r\n\x1a\nxx"; self.send_response(200); self.end_headers(); self.wfile.write(b); return
        self.send_response(404); self.end_headers()
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
import drucker as dm, repetier as rp
ok, text, prof = rp.pruefen("127.0.0.1:%d" % srv.server_port)
assert ok and len(prof) == 2, (ok, text, prof)
ENDE = []
class W:
    def log(self, t): pass
    def zustaende(self, dr, z): self.z = z
    def druckende(self, dr, erg): ENDE.append(erg)
    def cloud(self): return {}
w = W()
dm.AUFTRAG_ORDNER = tempfile.mkdtemp()
dr = rp.RepetierDrucker({"ip": "127.0.0.1:%d" % srv.server_port, "serial": "RPTEST", "name": "BEAR", "typ": "repetier", "modell": "repetier"}, w)
dr.fach_setzen({"fach": 0, "ort": "Kopf 1"}, "GFG99", "#FF0000", "PETG", 220, 260)
dr.starten(); time.sleep(2.5)
assert dr.online and dr.slug == "Prusa_BEAR", (dr.online, dr.slug, dr.fehler)
f = dm.faecher(dr.p); assert f[0]["ort"] == "Kopf 1" and f[0]["typ"] == "PETG" and f[0]["farbe"] == "#ff0000", f
ZUST.update(job="Halter.gcode", done=40); time.sleep(4.5)
assert dr.p["gcode_state"] == "RUNNING" and dr.p["mc_percent"] == 40 and dr.auftrag and dr.auftrag.get("datei"), (dr.p.get("gcode_state"), dr.auftrag)
t = dm.temperaturen(dr.p, "repetier"); assert t["duesen"][0]["temp"] == 215 and t["bett"] == 60.1, t
ZUST.update(done=100); time.sleep(2.5); ZUST.update(job="none", done=0); time.sleep(4.5)
assert ENDE, "kein Druckende"
po = ENDE[0]["posten"][0]
erwartet = round(920.790254 * 3.14159265 * 0.875 ** 2 / 1000 * 1.27, 2)
print(ENDE[0]["anlass"], po["gramm"], erwartet, po["ort"], po["fid"], ENDE[0]["_vorschau"] is not None)
print("ende", ENDE[0]["anlass"] == "Druck fertig" and abs(po["gramm"] - erwartet) < 0.01 and po["ort"] == "Kopf 1" and po["fid"] == "GFG99")
dr.beenden()
# Abbuchung: Sorte ohne Bambu-ID, die im Lager für „Kopf 1“ eingetragen ist, wird gefunden
import kern, drucke
kern.liste_aendern("todo.filament", "add_item", {"item": "Extrudr PETG Rot", "description": json.dumps(
    {"hersteller": "Extrudr", "material": "PETG", "hex": "#ff0000", "spulen": 1, "gewicht": 1000, "faecher": {"BEAR|Kopf 1": {"g": None}}})})
t, grund = drucke.sorte_fuer("GFG99", "#ff0000", "BEAR|Kopf 1")
t2, _ = drucke.sorte_fuer("GFG99", "#ff0000", "Anderer|Kopf 1")
print(bool(t) and t[0]["summary"] == "Extrudr PETG Rot" and t2 is None)
# Webcam über den Repetier-Server: echtes Bild wird geholt, das „keine Kamera“-Bild gilt als Fehler
import kamera
LEER = b"\xff\xd8" + b"L" * 900 + b"\xff\xd9"
ECHT = b"\xff\xd8" + b"E" * 900 + b"\xff\xd9"
class K(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = ECHT if self.path.endswith("cam=0") and "MosQuito" in self.path else LEER
        self.send_response(200); self.send_header("Content-Type", "image/jpeg"); self.end_headers(); self.wfile.write(b)
ks = http.server.ThreadingHTTPServer(("127.0.0.1", 0), K); threading.Thread(target=ks.serve_forever, daemon=True).start()
kb = "http://127.0.0.1:%d" % ks.server_port
k1 = kamera.Kamera(kb, "Prusa_BEAR_BMG_MosQuito|0", "repetier", lambda t: None)
k2 = kamera.Kamera(kb, "Prusa_BEAR|0", "repetier", lambda t: None)
print("kamera", k1.holen(warten=5) == ECHT and k2.holen(warten=4) is None and "keine Webcam" in k2.fehler)
k1.beenden(); k2.beenden()
