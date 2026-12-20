"""Drucker hinter einem Repetier-Server anbinden (z. B. Prusa BEAR / MK3 am Raspberry Pi) – ohne Cloud, ohne Home Assistant.

SchichtLohn fragt den Repetier-Server alle 2 Sekunden im Heimnetz ab (http://<IP>/printer/list/ und
/printer/api/<Profil>?a=stateList, im Heimnetz ab Werk ohne Schlüssel) und übersetzt die Werte in dieselbe Form
wie eine Bambu-Meldung. Dadurch laufen Druckerübersicht, Abbuchung und Druckprotokoll unverändert mit:

  Extruder 1…n → wie „Kopf 1…n“ (Entitäten sensor.repetier_<serie>_ams_1_slot_N)
  Filament     → die Sorte, die im Lager für den Kopf eingetragen ist (Repetier kennt kein Material)
  Gramm        → Filament-Volumen je Extruder aus der Druckdatei (Repetier-Analyse) × Dichte des Materials
  Vorschau     → Vorschaubild, das Repetier aus der Druckdatei rendert

Ein Repetier-Server kann mehrere Druckerprofile für dieselbe Maschine haben (z. B. „Prusa BEAR“ und
„Prusa BEAR BMG MosQuito“). Ohne festes Profil folgt SchichtLohn dem Profil, das gerade verbunden ist oder druckt.
"""
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import drucker as drucker_mod
import kern

TAKT = 2.0
STD_PORT = 3344  # Standard-Port des Repetier-Servers
FAECHER_KEY = "_repetier_faecher"  # {serie: {kopf (0-basiert): {fid, farbe, typ, name}}}
# g/cm³ – reicht für die Abbuchung; eigene Werte je Sorte („dichte“) haben Vorrang
DICHTE = {"PLA": 1.24, "PETG": 1.27, "PCTG": 1.23, "PET": 1.38, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21, "PC": 1.20,
          "PA": 1.14, "PVA": 1.23, "HIPS": 1.04, "PP": 0.90, "PPS": 1.35}
STD_DICHTE = 1.24
QUERSCHNITT = 3.14159265 * (1.75 / 2) ** 2  # mm² bei 1,75-mm-Filament


def ist_repetier(d):
    return str(d.get("typ") or "").lower() == "repetier"


def dichte(material, eigen=None):
    try:
        if eigen and float(eigen) > 0.3:
            return float(eigen)
    except (TypeError, ValueError):
        pass
    return DICHTE.get(drucker_mod.grundmaterial(material), STD_DICHTE)


def _zahl(x, std=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return std


def _packen(ist, ziel):
    ist = max(0, int(round(_zahl(ist))))
    ziel = max(0, int(round(_zahl(ziel))))
    return (ziel << 16) | (ist & 0xFFFF)


def profil_waehlen(liste, fest=""):
    """Aus /printer/list/ das passende Profil: das eingestellte, sonst das druckende, sonst das verbundene, sonst das erste."""
    liste = [x for x in (liste or []) if isinstance(x, dict) and x.get("slug")]
    if fest:
        return next((x for x in liste if x["slug"] == fest), None)
    for test in (lambda x: str(x.get("job") or "none") != "none", lambda x: _zahl(x.get("online")) > 0, lambda x: x.get("active")):
        t = next((x for x in liste if test(x)), None)
        if t:
            return t
    return liste[0] if liste else None


def meldung(eintrag, zustand_roh, faecher_lager, aktiv_extruder=0):
    """Eintrag aus /printer/list/ + stateList des Profils → Bambu-ähnliche Meldung „print“."""
    e = eintrag or {}
    s = zustand_roh or {}
    job = str(e.get("job") or "none")
    druckt = job != "none"
    if druckt:
        zustand = "PAUSE" if e.get("paused") or _zahl(e.get("pauseState")) > 0 else "RUNNING"
    else:
        zustand = "IDLE"
    prozent = int(round(_zahl(e.get("done")))) if druckt else 0
    gesamt, vorbei = _zahl(e.get("printTime")), _zahl(e.get("printedTimeComp"))
    rest = max(0.0, gesamt - vorbei) if druckt and gesamt > 0 else 0
    titel = re.sub(r"\.(gcode|g|gco)$", "", job.rsplit("/", 1)[-1], flags=re.I) if druckt else ""
    extruder = [x for x in (s.get("extruder") or []) if isinstance(x, dict)] or [{}]
    akt = min(max(int(_zahl(s.get("activeExtruder"), aktiv_extruder)), 0), len(extruder) - 1)
    bett = next((x for x in (s.get("heatedBeds") or []) if isinstance(x, dict)), {})
    kammer = next((x for x in (s.get("heatedChambers") or []) if isinstance(x, dict)), None)
    koepfe = [{"id": i, "temp": _packen(x.get("tempRead"), x.get("tempSet"))} for i, x in enumerate(extruder)]
    trays = []
    for i in range(len(extruder)):
        f = (faecher_lager or {}).get(str(i)) or {}
        belegt = bool(f.get("typ"))
        farbe = str(f.get("farbe") or "").lstrip("#").upper()
        farbe = (farbe + "FF")[:8] if re.fullmatch(r"[0-9A-F]{6}([0-9A-F]{2})?", farbe) else ""
        trays.append({"id": i, "tray_type": f.get("typ") if belegt else "", "tray_color": farbe if belegt else "",
                      "tray_sub_brands": (f.get("name") or f.get("typ") or "") if belegt else "",
                      "tray_info_idx": (f.get("fid") or "") if belegt else "", "remain": -1, "tray_weight": 0, "tag_uid": ""})
    p = {"gcode_state": zustand, "mc_percent": prozent, "mc_remaining_time": int(round(rest / 60)),
         "subtask_name": titel, "gcode_file": job if druckt else "", "task_id": str(e.get("jobid") or "") if druckt else "",
         "layer_num": int(_zahl(s.get("layer"))) if druckt else 0, "total_layer_num": int(_zahl(e.get("ofLayer"))) if druckt else 0,
         "nozzle_temper": round(_zahl(extruder[akt].get("tempRead")), 1), "nozzle_target_temper": round(_zahl(extruder[akt].get("tempSet")), 1),
         "bed_temper": round(_zahl(bett.get("tempRead")), 1), "bed_target_temper": round(_zahl(bett.get("tempSet")), 1),
         "device": {"extruder": {"info": koepfe}},
         "ams": {"ams": [{"id": 0, "tray": trays}], "tray_now": str(akt)},
         "print_error": 0, "_kopf": True}
    if kammer:
        p["chamber_temper"] = round(_zahl(kammer.get("tempRead")), 1)
    return p


def job_filamente(job, faecher_lager, dichten=None):
    """Job aus listJobs/listModels → [{id, fid, typ, farbe, gramm}] wie slice_info() bei Bambu.
    Repetier liefert das Volumen je Extruder (mm³); Gramm = cm³ × Dichte des eingetragenen Materials."""
    vol = job.get("volumeUsage") if isinstance(job.get("volumeUsage"), list) else []
    if not any(_zahl(v) > 0 for v in vol) and _zahl(job.get("volumeTotal")) > 0:
        vol = [job.get("volumeTotal")]
    if not any(_zahl(v) > 0 for v in vol):
        # Ohne Volumen (Repetier kennt den Durchmesser nicht): Länge je Extruder (mm) × Querschnitt 1,75-mm-Filament
        laenge = job.get("extruderUsage") if isinstance(job.get("extruderUsage"), list) else [job.get("filamentTotal")]
        vol = [_zahl(x) * QUERSCHNITT for x in laenge]
    out = []
    for i, v in enumerate(vol):
        v = _zahl(v)
        if v <= 0:
            continue
        f = (faecher_lager or {}).get(str(i)) or {}
        typ = f.get("typ") or ""
        g = v / 1000.0 * dichte(typ, (dichten or {}).get(str(i)))
        out.append({"id": i + 1, "fid": f.get("fid") or "", "typ": typ, "farbe": drucker_mod._farbe(f.get("farbe") or ""), "gramm": round(g, 2)})
    return out


class RepetierDrucker(drucker_mod.Drucker):
    """Drucker hinter einem Repetier-Server. Gleiche Schnittstelle wie drucker.Drucker (info, p, online, verlauf, letzter …).
    snapmaker = True heißt hier nur „kein Bambu“: Kamera, Live-3D, Druckerspeicher und Senden bleiben aus."""
    snapmaker = True
    repetier = True

    def __init__(self, d, wirt):
        super().__init__(d, wirt)
        self.slug = ""
        self.profile = []
        self._job = None
        self._jobinfo = {}
        self._aus_gemeldet = False
        if wirt is not None:  # Kopf 1 … auch ohne laufenden Drucker kennen (Rolle eintragen, solange der Drucker aus ist)
            self.p = meldung({}, {}, self.faecher_lager())

    def info(self):
        i = super().info()
        i["typ"] = "repetier"
        i["profil"] = self.slug
        i["profile"] = [x.get("name") or x.get("slug") for x in self.profile]
        return i

    # ---- Fächer (im Lager eingetragene Sorte je Extruder)
    def faecher_lager(self):
        alle, _ = kern.daten_lesen(FAECHER_KEY)
        return (alle or {}).get(self.serial) or {} if isinstance(alle, dict) else {}

    def fach_setzen(self, fach, fid, farbe, typ, tmin, tmax):
        """Kein Befehl an den Drucker – Repetier kennt kein Material. SchichtLohn merkt sich die Sorte je Extruder."""
        alle, _ = kern.daten_lesen(FAECHER_KEY)
        alle = alle if isinstance(alle, dict) else {}
        eigen = dict(alle.get(self.serial) or {})
        f = str(farbe or "#888888").lstrip("#").upper()[:6]
        eigen[str(fach["fach"])] = {"fid": fid, "farbe": "#" + f, "typ": typ, "name": typ}
        alle[self.serial] = eigen
        kern.daten_schreiben(FAECHER_KEY, alle)
        self._neu_melden()
        return {"tray_type": typ, "tray_color": f + "FF", "tray_info_idx": fid}

    def fach_name(self, kopf, name):
        """Anzeigename der Rolle (Sortenname aus dem Lager) nachtragen."""
        alle, _ = kern.daten_lesen(FAECHER_KEY)
        if isinstance(alle, dict) and isinstance((alle.get(self.serial) or {}).get(str(kopf)), dict):
            alle[self.serial][str(kopf)]["name"] = name
            kern.daten_schreiben(FAECHER_KEY, alle)
            self._neu_melden()

    def _neu_melden(self):
        if not self.online:
            self.p["ams"] = meldung({}, {}, self.faecher_lager())["ams"]
            self._aus_gemeldet = False
            return
        if self.p:
            p = json.loads(json.dumps(self.p))
            tr = p.get("ams", {}).get("ams", [{}])[0].get("tray") or []
            lager = self.faecher_lager()
            for t in tr:
                f = lager.get(str(t.get("id"))) or {}
                if f.get("typ"):
                    t.update({"tray_type": f["typ"], "tray_color": (str(f.get("farbe") or "").lstrip("#").upper() + "FF")[:8],
                              "tray_sub_brands": f.get("name") or f["typ"], "tray_info_idx": f.get("fid") or ""})
            self.verarbeiten({"print": {"ams": p.get("ams")}})

    # ---- Verbindung
    def _basis(self):
        ip = str(self.d.get("ip") or "").strip().rstrip("/")
        if not ip:
            raise RuntimeError("IP-Adresse fehlt")
        basis = ip if ip.startswith("http") else "http://" + ip
        if not re.search(r":\d+$", basis.split("//", 1)[-1]):
            basis += ":" + str(STD_PORT)  # nur IP eingetragen (iPhone-Zahlentastatur hat keinen Doppelpunkt): Repetier-Port
        return basis

    def _anfrage(self, pfad, timeout=10, roh=False):
        url = self._basis() + pfad
        if self.d.get("code"):  # API-Schlüssel nur nötig, wenn im Repetier-Server Benutzerkonten eingerichtet sind
            url += ("&" if "?" in url else "?") + "apikey=" + urllib.parse.quote(str(self.d["code"]))
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            inhalt = r.read()
        return inhalt if roh else json.loads(inhalt.decode("utf-8", "replace") or "null")

    def _api(self, aktion, slug=None, daten=None, timeout=10):
        q = "a=" + urllib.parse.quote(aktion)
        if daten is not None:
            q += "&data=" + urllib.parse.quote(json.dumps(daten))
        return self._anfrage(f"/printer/api/{urllib.parse.quote(slug or self.slug)}?{q}", timeout=timeout)

    def _lauf(self):
        warten = 5
        while not self.stop.is_set():
            try:
                liste = (self._anfrage("/printer/list/") or {}).get("data") or []
                self.profile = [x for x in liste if isinstance(x, dict)]
                e = profil_waehlen(self.profile, str(self.d.get("profil") or ""))
                if not e:
                    raise RuntimeError("Druckerprofil „%s“ nicht im Repetier-Server" % self.d.get("profil") if self.d.get("profil")
                                       else "Im Repetier-Server ist kein Drucker eingerichtet")
                self.slug = e["slug"]
                warten = 5
                if _zahl(e.get("online")) > 0:
                    self._aus_gemeldet = False
                if _zahl(e.get("online")) <= 0 and str(e.get("job") or "none") == "none":
                    # Server läuft, Drucker aus (Netzschalter) – wie „offline“ bei Bambu, aber ohne Fehler
                    self.fehler = "Drucker ist am Repetier-Server nicht verbunden (ausgeschaltet?)"
                    self._offline()
                    if not self._aus_gemeldet:  # Köpfe trotzdem zeigen, damit die Rolle eingetragen werden kann
                        self._aus_gemeldet = True
                        self.wirt.zustaende(self, drucker_mod.zustaende(self.d, self.p, False))
                    self.stop.wait(TAKT * 2.5)
                    continue
                st = (self._api("stateList") or {}).get(self.slug) or {}
                jid = str(e.get("jobid") or "")
                if str(e.get("job") or "none") != "none" and jid and jid != self._job:
                    self._job = jid
                    self._jobinfo = self._job_lesen(jid, e.get("job")) or {}
                m = meldung(e, st, self.faecher_lager())
                if m["gcode_state"] in drucker_mod.LAUFEND:
                    self._letzt_done = max(getattr(self, "_letzt_done", 0), m["mc_percent"])
                elif self.vorher in drucker_mod.LAUFEND:
                    # Repetier meldet kein „fertig“: der Auftrag verschwindet einfach. Lief er bis zum Ende, war er fertig.
                    fertig = getattr(self, "_letzt_done", 0) >= 99
                    m.update(gcode_state="FINISH" if fertig else "FAILED", mc_percent=100 if fertig else getattr(self, "_letzt_done", 0))
                    self._letzt_done = 0
                self.verarbeiten({"print": m})
                self.stop.wait(TAKT)
                continue
            except urllib.error.HTTPError as e:
                self.fehler = ("Repetier-Server verlangt einen API-Schlüssel (in den Druckereinstellungen eintragen)"
                               if e.code in (401, 403) else f"Repetier-Server meldet Fehler {e.code}")
            except Exception as e:
                self.fehler = drucker_mod.fehlertext(e)
            self.wirt.log(f"Repetier {self.serial}: {self.fehler}")
            self._offline()
            self.stop.wait(warten)
            warten = min(warten * 2, 60)

    def beenden(self):
        self.stop.set()

    # ---- Druckdatei
    def _job_lesen(self, jid, name=""):
        """Angaben zur laufenden Druckdatei (Volumen je Extruder, geplante Zeit): erst jobInfo, sonst Warteschlange bzw. Modelle."""
        if jid:
            try:
                j = self._api("jobInfo", daten={"id": int(jid)})
                if isinstance(j, dict) and isinstance(j.get("data"), dict):
                    j = j["data"]
                if isinstance(j, dict) and (j.get("volumeUsage") or j.get("extruderUsage") or j.get("volumeTotal")):
                    return dict(j, _quelle="jobs")
            except Exception as ex:
                self.wirt.log(f"Repetier {self.serial}: jobInfo nicht lesbar: {ex}")
        for aktion, daten_ in (("listJobs", {"includeRunning": True}), ("listModels", None)):
            try:
                daten = (self._api(aktion, daten=daten_) or {}).get("data") or []
            except Exception as ex:
                self.wirt.log(f"Repetier {self.serial}: {aktion} nicht lesbar: {ex}")
                continue
            for j in daten:
                if isinstance(j, dict) and (str(j.get("id")) == jid or (name and j.get("name") == re.sub(r"\.(gcode|g|gco)$", "", str(name), flags=re.I))):
                    return dict(j, _quelle="jobs" if aktion == "listJobs" else "models")
        return {}

    def _vorschau(self, job):
        if not job.get("id"):
            return None
        q = urllib.parse.urlencode({"q": job.get("_quelle") or "jobs", "id": job["id"], "slug": self.slug, "t": "l"})
        try:
            b = self._anfrage("/dyn/render_image?" + q, roh=True, timeout=20)
            return b if b[:4] == b"\x89PNG" or b[:3] == b"\xff\xd8\xff" else None
        except Exception:
            return None

    def _datei_vorab(self):
        """Beim Druckstart: Gramm je Extruder und Vorschaubild holen."""
        a = self.auftrag
        if a is None:
            return
        job = self._jobinfo or self._job_lesen(self._job or "", self.p.get("gcode_file") or "")
        if not job:
            return
        a["datei"] = job_filamente(job, self.faecher_lager())
        a["vorschau"] = self._vorschau(job)
        a["minuten_plan"] = round(_zahl(job.get("printTime")) / 60)
        self.wirt.log(f"Repetier {self.serial}: Druckdatei {job.get('name')} gelesen ({len(a['datei'])} Filamente)")

    def verarbeiten(self, daten):
        p = daten.get("print") or {}
        neu = str(p.get("gcode_state") or "") in drucker_mod.LAUFEND and "subtask_name" in p and \
            (not self.auftrag or self.auftrag.get("name") != p.get("subtask_name"))
        super().verarbeiten(daten)
        if neu and self.auftrag is not None:
            threading.Thread(target=self._datei_vorab, daemon=True).start()

    def posten(self, a, anteil, p, st="FINISH"):
        fl = drucker_mod.faecher(p)
        datei = a.get("datei")
        if not datei:
            job = self._jobinfo or self._job_lesen(self._job or "", a.get("name") or "")
            datei = a["datei"] = job_filamente(job, self.faecher_lager()) if job else []
        a["skip_genau"] = True
        if not datei:
            return [], "keine Druckdatei"
        nach_kopf = {f["fach"]: f for f in fl}
        out = []
        for fi in datei:
            f = nach_kopf.get(fi["id"] - 1)
            belegt = f if f and not f["leer"] else None
            g = round(fi["gramm"] * anteil, 2)
            out.append({"gramm": g, "gramm_voll": g, "gramm_datei": round(fi["gramm"], 2),
                        "ort": f["ort"] if f else f"Kopf {fi['id']}", "fid": belegt["fid"] if belegt else "",
                        "col": belegt["farbe"] if belegt else fi["farbe"], "name": belegt["name"] if belegt else "",
                        "material": belegt["typ"] if belegt else fi["typ"]})
        return out, "Druckdatei (Repetier)"

    def _abschluss(self, a, st, anteil, p):
        try:
            posten, quelle = self.posten(a, anteil, p, st)
        except Exception as e:
            posten, quelle = [], "Fehler: " + str(e)
        self._job, self._jobinfo = None, {}
        self.wirt.druckende(self, {"anlass": "Druck fertig" if st == "FINISH" else "Druck abgebrochen", "anteil": anteil,
                                   "posten": posten, "quelle": quelle, "aufgabe": a.get("name") or "", "task": a.get("task") or "",
                                   "dauer": int(time.time() - a["start"]) if a.get("start") else 0, "bild": "",
                                   "uebersprungen": 0, "skip_genau": True, "start": a.get("start") or 0,
                                   "_vorschau": a.get("vorschau")})

    # ---- Befehle
    def stoppen(self):
        if not self.online:
            raise RuntimeError("Drucker ist nicht verbunden")
        self._api("stopJob")
        self.wirt.log(f"Repetier {self.serial}: NOTAUS – Druck abgebrochen")

    def licht(self, an):
        raise RuntimeError("Licht lässt sich über den Repetier-Server nicht schalten")

    def druck_starten(self, *a, **k):
        raise RuntimeError("Drucke für diesen Drucker bitte über den Repetier-Server starten")

    def _pushall(self):
        pass

    def _get_version(self):
        pass


def pruefen(ip, schluessel="", timeout=6):
    """Antwortet unter der IP ein Repetier-Server? → (ok, text, profile [{slug, name, online}])"""
    d = RepetierDrucker({"ip": ip, "code": schluessel, "serial": "test"}, None)
    try:
        liste = (d._anfrage("/printer/list/", timeout=timeout) or {}).get("data") or []
        profile = [{"slug": x.get("slug"), "name": x.get("name") or x.get("slug"), "online": _zahl(x.get("online")) > 0}
                   for x in liste if isinstance(x, dict) and x.get("slug")]
        if not profile:
            return True, f"Repetier-Server unter {ip} erreichbar, aber ohne Drucker", []
        an = [p["name"] for p in profile if p["online"]]
        return True, (f"Repetier-Server unter {ip}: {len(profile)} Profil{'e' if len(profile) != 1 else ''}"
                      + (f", verbunden: {', '.join(an)}" if an else ", Drucker gerade aus")), profile
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, "Repetier-Server verlangt einen API-Schlüssel", []
        return False, f"{ip} antwortet mit Fehler {e.code}", []
    except Exception as e:
        return False, f"{ip} nicht erreichbar ({drucker_mod.fehlertext(e)})", []
