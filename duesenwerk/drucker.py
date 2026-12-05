"""Bambu-Drucker im LAN-/Entwicklermodus: Status per MQTT, Datei per FTPS, Druckstart per MQTT.

Der Druckstart folgt dem Format, das Bambu Studio sendet (abgeglichen mit Bambuddy, ebenfalls AGPL-3.0).
"""
import json
import os
import socket
import ssl
import threading
import time
from ftplib import FTP, FTP_TLS

import paho.mqtt.client as mqtt

DOPPELDUESE = {"H2D", "H2DPRO", "H2C", "X2D"}
AKTIV = {"RUNNING", "PREPARE", "PAUSE", "SLICING"}
STATUS_DE = {"IDLE": "Bereit", "RUNNING": "Druckt", "PREPARE": "Bereitet vor", "PAUSE": "Pausiert",
             "FINISH": "Fertig", "FAILED": "Fehlgeschlagen", "SLICING": "Bereitet vor"}


def _ssl():
    k = ssl.create_default_context()
    k.check_hostname = False
    k.verify_mode = ssl.CERT_NONE
    k.minimum_version = ssl.TLSVersion.TLSv1_2
    return k


class ImplizitFTPS(FTP_TLS):
    """FTPS mit TLS ab dem ersten Byte (Port 990). A1/A1 mini wollen den Datenkanal ohne TLS."""

    def __init__(self, *a, datenkanal_tls=True, **k):
        super().__init__(*a, **k)
        self.datenkanal_tls = datenkanal_tls
        self.ssl_context = _ssl()

    def connect(self, host="", port=990, timeout=30, source_address=None):
        self.host, self.port, self.timeout = host, port, timeout
        self.sock = socket.create_connection((host, port), timeout)
        self.sock = self.ssl_context.wrap_socket(self.sock, server_hostname=host)
        self.af = self.sock.family
        self.file = self.sock.makefile("r", encoding=self.encoding)
        self.welcome = self.getresp()
        return self.welcome

    def ntransfercmd(self, cmd, rest=None):
        conn, size = FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p and self.datenkanal_tls:
            conn = self.ssl_context.wrap_socket(conn, server_hostname=self.host, session=self.sock.session)
        return conn, size


def _mischen(ziel: dict, neu: dict):
    for k, v in neu.items():
        if isinstance(v, dict) and isinstance(ziel.get(k), dict):
            _mischen(ziel[k], v)
        else:
            ziel[k] = v


class Drucker:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.name = cfg.get("name") or cfg.get("modell") or "Drucker"
        self.modell = (cfg.get("modell") or "").strip()
        self.ip = cfg.get("ip", "").strip()
        self.sn = cfg.get("seriennummer", "").strip()
        self.code = cfg.get("zugangscode", "").strip()
        self.daten: dict = {}
        self.verbunden = False
        self.fehler = ""
        self.zuletzt = 0
        self.sperre = threading.Lock()
        self.client = None
        self.antwort = {}  # letzte Antwort des Druckers auf einen Druckbefehl

    # ---------- MQTT ----------
    def starten(self):
        if not (self.ip and self.sn and self.code):
            self.fehler = "IP, Seriennummer oder Zugangscode fehlt"
            return
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"duesenwerk-{self.sn[-6:]}-{os.getpid()}")
        c.username_pw_set("bblp", self.code)
        c.tls_set_context(_ssl())
        c.tls_insecure_set(True)
        c.on_connect = self._verbunden
        c.on_disconnect = self._getrennt
        c.on_message = self._nachricht
        c.reconnect_delay_set(2, 60)
        self.client = c
        try:
            c.connect_async(self.ip, 8883, keepalive=60)
            c.loop_start()
        except Exception as e:  # noqa: BLE001
            self.fehler = f"Verbindung fehlgeschlagen: {e}"

    def stoppen(self):
        if self.client:
            try:
                self.client.loop_stop()
                self.client.disconnect()
            except Exception:  # noqa: BLE001
                pass

    def _verbunden(self, c, _u, _f, rc, _p=None):
        if getattr(rc, "is_failure", False) or (isinstance(rc, int) and rc != 0):
            self.verbunden = False
            self.fehler = "Zugang abgelehnt – Zugangscode prüfen" if "auth" in str(rc).lower() or "5" == str(rc) else f"MQTT: {rc}"
            return
        self.verbunden, self.fehler = True, ""
        c.subscribe(f"device/{self.sn}/report")
        self.senden({"pushing": {"sequence_id": "0", "command": "pushall", "version": 1, "push_target": 1}})

    def _getrennt(self, *_a):
        self.verbunden = False

    def _nachricht(self, _c, _u, msg):
        try:
            d = json.loads(msg.payload)
        except ValueError:
            return
        p = d.get("print")
        if isinstance(p, dict) and p.get("command") == "project_file" and ("result" in p or "reason" in p or "err_code" in p):
            self.antwort = {**p, "zeit": time.time()}
        if isinstance(p, dict):
            with self.sperre:
                _mischen(self.daten, p)
            self.zuletzt = time.time()

    def senden(self, nutzlast: dict) -> bool:
        if not (self.client and self.verbunden):
            return False
        r = self.client.publish(f"device/{self.sn}/request", json.dumps(nutzlast), qos=1)
        return r.rc == 0

    # ---------- Zustand ----------
    def faecher(self) -> list[dict]:
        """AMS-Fächer und externe Spule mit globaler Fach-ID (AMS·4+Fach, AMS HT = eigene ID, extern = 254/255)."""
        aus = []
        with self.sperre:
            ams = (self.daten.get("ams") or {}).get("ams") or []
            for a in ams:
                try:
                    aid = int(a.get("id"))
                except (TypeError, ValueError):
                    continue
                for t in a.get("tray") or []:
                    try:
                        sid = int(t.get("id"))
                    except (TypeError, ValueError):
                        continue
                    if not t.get("tray_type"):
                        continue
                    gid = aid if aid >= 128 else aid * 4 + sid
                    aus.append({"id": gid, "ams": aid, "fach": sid, "typ": t.get("tray_type"),
                                "farbe": "#" + (t.get("tray_color") or "808080FF")[:6],
                                "name": t.get("tray_sub_brands") or t.get("tray_type"),
                                "titel": (f"HT {aid - 127}" if aid >= 128 else f"AMS {aid + 1} · {sid + 1}")})
            vts = self.daten.get("vir_slot") or ([self.daten["vt_tray"]] if isinstance(self.daten.get("vt_tray"), dict) else [])
            for t in vts:
                if not isinstance(t, dict) or not t.get("tray_type"):
                    continue
                try:
                    gid = int(t.get("id", 254))
                except (TypeError, ValueError):
                    gid = 254
                aus.append({"id": gid, "ams": gid, "fach": 0, "typ": t.get("tray_type"),
                            "farbe": "#" + (t.get("tray_color") or "808080FF")[:6],
                            "name": t.get("tray_sub_brands") or t.get("tray_type"),
                            "titel": "Externe Spule" + (" links" if gid == 254 and self.doppelduese else "")})
        return aus

    @property
    def doppelduese(self):
        return self.modell.upper().replace(" ", "").replace("-", "") in DOPPELDUESE

    def zustand(self) -> dict:
        with self.sperre:
            d = self.daten
            st = d.get("gcode_state") or ""
            z = {"name": self.name, "modell": self.modell, "verbunden": self.verbunden, "fehler": self.fehler,
                 "status": st, "status_text": STATUS_DE.get(st, st.title() if st else ("Verbinde …" if not self.fehler else "Offline")),
                 "prozent": d.get("mc_percent"), "rest_min": d.get("mc_remaining_time"),
                 "datei": d.get("subtask_name"), "schicht": d.get("layer_num"), "schichten": d.get("total_layer_num")}
        z["frei"] = self.verbunden and st not in AKTIV
        z["faecher"] = self.faecher()
        return z

    # ---------- Drucken ----------
    def hochladen(self, pfad: str, name: str):
        a1 = self.modell.upper().replace(" ", "") in ("A1", "A1MINI")
        ftp = ImplizitFTPS(datenkanal_tls=not a1)
        ftp.connect(self.ip, 990, timeout=60)
        try:
            ftp.login("bblp", self.code)
            ftp.prot_p()
            ftp.set_pasv(True)
            with open(pfad, "rb") as f:
                conn = ftp.transfercmd(f"STOR /{name}")
                conn.settimeout(120)
                while True:
                    block = f.read(64 * 1024)
                    if not block:
                        break
                    conn.sendall(block)
                try:
                    if isinstance(conn, ssl.SSLSocket):
                        conn.unwrap()
                except (OSError, ValueError):
                    pass
                conn.close()
            try:
                ftp.sock.settimeout(30)
                ftp.voidresp()
            except Exception:  # noqa: BLE001 – A1 antwortet manchmal nicht mehr, die Datei ist trotzdem da
                pass
        finally:
            try:
                ftp.quit()
            except Exception:  # noqa: BLE001
                ftp.close()

    def drucken(self, pfad: str, platte: int, zuordnung: list[int], optionen: dict) -> str:
        z = self.zustand()
        if not self.verbunden:
            raise RuntimeError(f"{self.name} ist nicht verbunden")
        if z["status"] in AKTIV:
            raise RuntimeError(f"{self.name} druckt gerade – erst wenn er frei ist")
        name = os.path.basename(pfad)
        self.hochladen(pfad, name)
        flach, ams2 = [], []
        for t in zuordnung:
            t = int(t) if t is not None else -1
            if t < 0:
                flach.append(-1)
                ams2.append({"ams_id": 255, "slot_id": 255})
            elif t >= 254:
                flach.append(-1)
                ams2.append({"ams_id": t if self.doppelduese else 255, "slot_id": 0})
            elif t >= 128:
                flach.append(t)
                ams2.append({"ams_id": t, "slot_id": 0})
            else:
                flach.append(t)
                ams2.append({"ams_id": t // 4, "slot_id": t % 4})
        nutzt_ams = any(0 <= t < 254 for t in flach)
        if (self.daten.get("ams") or {}).get("ams") == []:
            nutzt_ams = False
        dreifach = {"aus": 0, "an": 1, "auto": 2}
        nr = str(int(time.time() * 1000) % 2_147_483_647 or 1)
        befehl = {"print": {
            "sequence_id": "20000", "command": "project_file",
            "param": f"Metadata/plate_{int(platte)}.gcode",
            "url": f"ftp://{name}", "file": name, "md5": "", "bed_type": "auto",
            "timelapse": bool(optionen.get("zeitraffer")),
            "bed_leveling": optionen.get("nivellieren", "auto") == "an",
            "auto_bed_leveling": dreifach.get(optionen.get("nivellieren", "auto"), 2),
            "flow_cali": optionen.get("fluss", "auto") == "an",
            "extrude_cali_flag": dreifach.get(optionen.get("fluss", "auto"), 2),
            "extrude_cali_manual_mode": 0,
            "vibration_cali": bool(optionen.get("vibration", True)) and self.modell.upper() not in ("P2S",),
            "layer_inspect": bool(optionen.get("erste_schicht", False)),
            "use_ams": nutzt_ams,
            "nozzle_offset_cali": 2 if self.doppelduese else 0,
            "subtask_name": name.replace(".gcode.3mf", "").replace(".3mf", ""),
            "profile_id": "0", "project_id": nr, "subtask_id": nr, "task_id": nr,
            "ams_mapping": flach, "ams_mapping2": ams2,
        }}
        self.antwort = {}
        start = time.time()
        if not self.senden(befehl):
            raise RuntimeError("Druckbefehl konnte nicht gesendet werden")
        # Auf die Antwort des Druckers warten: Ablehnung (z. B. ohne Entwicklermodus) oder Druckstart
        while time.time() - start < 12:
            a = self.antwort
            if a:
                ergebnis = str(a.get("result") or "").lower()
                if ergebnis in ("success", "ok") and not a.get("err_code"):
                    return name
                grund = a.get("reason") or a.get("err_code") or a.get("result") or "unbekannt"
                raise RuntimeError(f"{self.name} hat den Druck abgelehnt ({grund}). Am Drucker LAN-Modus und Entwicklermodus "
                                   "einschalten – ohne ihn nimmt die Bambu-Firmware keine fremden Druckbefehle an.")
            if self.daten.get("gcode_state") in ("PREPARE", "RUNNING", "SLICING"):
                return name
            time.sleep(0.3)
        return name


class Druckerpark:
    """Drucker kommen aus SchichtLohn (/api/werke/drucker); eigene Einträge ergänzen oder überschreiben sie."""

    def __init__(self, datei: str, sl_url: str = ""):
        self.datei = datei
        self.sl_url = sl_url.rstrip("/")
        self.sl_cache = os.path.join(os.path.dirname(datei), "schichtlohn_drucker.json")
        self.sl = {"ok": False, "fehler": "", "anzahl": 0, "zeit": 0}
        self.sl_liste: list[dict] = []
        self.drucker: dict[str, Drucker] = {}
        self._stand = None
        try:
            with open(self.sl_cache, encoding="utf-8") as f:
                self.sl_liste = json.load(f)
        except (OSError, ValueError):
            pass
        self.sl_holen()
        self.laden()
        if self.sl_url:
            threading.Thread(target=self._schleife, daemon=True).start()

    def _schleife(self):
        while True:
            time.sleep(300)
            if self.sl_holen():
                self.laden()

    def sl_holen(self) -> bool:
        """Druckerliste aus SchichtLohn holen. True, wenn sie sich geändert hat."""
        if not self.sl_url:
            return False
        import urllib.request
        try:
            with urllib.request.urlopen(self.sl_url + "/api/werke/drucker", timeout=10) as r:
                liste = json.loads(r.read()).get("drucker") or []
        except Exception as e:  # noqa: BLE001
            text = str(e)
            if "403" in text:
                text = "SchichtLohn gibt die Drucker nicht heraus – Adresse des Düsenwerks dort freigeben (werke_ips)"
            self.sl.update(ok=False, fehler=text)
            return False
        self.sl.update(ok=True, fehler="", anzahl=len(liste), zeit=time.time())
        if liste == self.sl_liste:
            return False
        self.sl_liste = liste
        try:
            with open(self.sl_cache + ".tmp", "w", encoding="utf-8") as f:
                json.dump(liste, f, ensure_ascii=False)
            os.replace(self.sl_cache + ".tmp", self.sl_cache)
        except OSError:
            pass
        return True

    def liste_roh(self) -> list[dict]:
        try:
            with open(self.datei, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def gesamt(self) -> list[dict]:
        aus = {}
        for d in self.sl_liste:
            if d.get("seriennummer"):
                aus[d["seriennummer"].upper()] = {**d, "quelle": "schichtlohn"}
        for i, d in enumerate(self.liste_roh()):
            key = (d.get("seriennummer") or f"d{i}").upper()
            basis = aus.get(key, {})
            # leere Felder im eigenen Eintrag nehmen den Wert aus SchichtLohn
            aus[key] = {**basis, **{k: v for k, v in d.items() if v}, "quelle": "eigen" if not basis else "schichtlohn+eigen"}
        return list(aus.values())

    def laden(self):
        liste = self.gesamt()
        stand = json.dumps(liste, sort_keys=True)
        if stand == self._stand:
            return
        self._stand = stand
        for d in self.drucker.values():
            d.stoppen()
        self.drucker = {}
        for i, cfg in enumerate(liste):
            key = (cfg.get("seriennummer") or f"d{i}").upper()
            dr = Drucker(cfg)
            dr.quelle = cfg.get("quelle", "eigen")
            self.drucker[key] = dr
            dr.starten()

    def speichern(self, liste: list[dict]):
        alt = {d.get("seriennummer"): d for d in self.liste_roh()}
        for d in liste:  # leerer Zugangscode = alten behalten (die Oberfläche bekommt ihn nicht zurück)
            if not d.get("zugangscode") and d.get("seriennummer") in alt:
                d["zugangscode"] = alt[d["seriennummer"]].get("zugangscode", "")
        tmp = self.datei + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(liste, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.datei)
        self.laden()

    def fuer_oberflaeche(self) -> list[dict]:
        aus = []
        for key, d in self.drucker.items():
            z = d.zustand()
            z.update({"id": key, "ip": d.ip, "seriennummer": d.sn, "code_gesetzt": bool(d.code), "quelle": getattr(d, "quelle", "eigen")})
            aus.append(z)
        return aus
