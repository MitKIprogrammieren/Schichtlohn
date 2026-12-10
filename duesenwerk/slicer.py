"""Slicen mit der Kommandozeile von Bambu Studio oder OrcaSlicer und das Ergebnis auslesen."""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile

from profile import Bibliothek

SLICER = {
    "bambu": {"name": "Bambu Studio", "bin": os.environ.get("BAMBU_BIN", "/usr/local/bin/bambu-cli"),
              "profile": os.environ.get("BAMBU_PROFILE", "/opt/profile/bambu/BBL")},
    "orca": {"name": "OrcaSlicer", "bin": os.environ.get("ORCA_BIN", "/usr/local/bin/orca-cli"),
             "profile": os.environ.get("ORCA_PROFILE", "/opt/profile/orca/BBL")},
}
BIBLIOTHEKEN = {}
FEHLER = {
    -1: "Ungültige Angaben", -2: "Datei nicht gefunden", -3: "Datei ist kein gültiges Modell",
    -4: "Profil passt nicht", -5: "Druckerprofil passt nicht zum Projekt", -50: "Modell ragt aus der Platte",
    -51: "Nichts zum Slicen auf der Platte", -52: "Teile überlappen", -100: "Slicen fehlgeschlagen",
}


def bibliothek(slicer: str) -> Bibliothek:
    if slicer not in BIBLIOTHEKEN:
        BIBLIOTHEKEN[slicer] = Bibliothek(SLICER[slicer]["profile"])
    return BIBLIOTHEKEN[slicer]


def verfuegbar() -> dict:
    return {k: {"name": v["name"], "da": os.path.exists(v["bin"]) and os.path.isdir(v["profile"])} for k, v in SLICER.items()}


# ---------- Modell-Dateien ----------

def modell_info(pfad: str) -> dict:
    """Platten, Vorschaubilder und Projektprofile eines 3MF (bei STL: eine Platte, keine Profile)."""
    info = {"platten": [1], "projekt": None, "bilder": {}}
    if not pfad.lower().endswith(".3mf"):
        return info
    try:
        with zipfile.ZipFile(pfad) as z:
            namen = set(z.namelist())
            platten = []
            if "Metadata/model_settings.config" in namen:
                wurzel = ET.fromstring(z.read("Metadata/model_settings.config"))
                for pl in wurzel.iter("plate"):
                    for md in pl.iter("metadata"):
                        if md.get("key") == "plater_id":
                            try:
                                platten.append(int(md.get("value")))
                            except (TypeError, ValueError):
                                pass
            info["platten"] = sorted(set(platten)) or [1]
            for n in namen:
                m = re.fullmatch(r"Metadata/plate_(\d+)\.png", n)
                if m:
                    info["bilder"][int(m.group(1))] = n
            if "Metadata/project_settings.config" in namen:
                try:
                    ps = json.loads(z.read("Metadata/project_settings.config"))
                    info["projekt"] = {
                        "drucker": ps.get("printer_settings_id"),
                        "prozess": ps.get("print_settings_id"),
                        "filamente": ps.get("filament_settings_id") or [],
                        "farben": ps.get("filament_colour") or [],
                        "typen": ps.get("filament_type") or [],
                        "programm": ps.get("version"),
                    }
                except ValueError:
                    pass
    except zipfile.BadZipFile:
        raise ValueError("Die 3MF-Datei ist beschädigt.")
    return info


def bild_aus_3mf(pfad: str, eintrag: str) -> bytes | None:
    try:
        with zipfile.ZipFile(pfad) as z:
            return z.read(eintrag)
    except (KeyError, OSError, zipfile.BadZipFile):
        return None


def ergebnis_lesen(pfad: str) -> dict:
    """Zeit, Gewicht und Filamente pro Platte aus Metadata/slice_info.config."""
    aus = {"platten": []}
    with zipfile.ZipFile(pfad) as z:
        namen = set(z.namelist())
        wurzel = ET.fromstring(z.read("Metadata/slice_info.config"))
        for pl in wurzel.iter("plate"):
            md = {m.get("key"): m.get("value") for m in pl.findall("metadata")}
            idx = int(md.get("index") or 1)
            if f"Metadata/plate_{idx}.gcode" not in namen:
                continue
            fil = [{"id": int(f.get("id")), "typ": f.get("type"), "farbe": f.get("color"),
                    "gramm": float(f.get("used_g") or 0), "meter": float(f.get("used_m") or 0),
                    "fach_id": f.get("tray_info_idx")} for f in pl.findall("filament")]
            aus["platten"].append({
                "platte": idx,
                "sekunden": int(float(md.get("prediction") or 0)),
                "gramm": float(md.get("weight") or 0),
                "ausserhalb": md.get("outside") == "true",
                "stuetzen": md.get("support_used") == "true",
                "filamente": fil,
                "bild": f"Metadata/plate_{idx}.png" if f"Metadata/plate_{idx}.png" in namen else None,
            })
    return aus


def nachbearbeiten(ergebnis: str, quelle: str, b: Bibliothek):
    """Was Bambu Studio sonst selbst einträgt: Modell-ID des Druckers und Vorschaubilder der Platten.

    Die Kommandozeile lässt printer_model_id leer und Bambu Studio rendert ohne Bildschirm keine Bilder –
    die Bilder holen wir dann aus der Quell-3MF (MakerWorld-Projekte haben sie).
    """
    with zipfile.ZipFile(ergebnis) as z:
        inhalt = {n: z.read(n) for n in z.namelist()}
    geaendert = False
    try:
        ps = json.loads(inhalt.get("Metadata/project_settings.config", b"{}"))
        modell = ps.get("printer_model") or ""
        mid = b.roh(modell).get("model_id", "") if modell in b.index else ""
    except (ValueError, KeyError, OSError):
        mid = ""
    si = inhalt.get("Metadata/slice_info.config", b"").decode("utf-8")
    if mid and '<metadata key="printer_model_id" value=""/>' in si:
        inhalt["Metadata/slice_info.config"] = si.replace('<metadata key="printer_model_id" value=""/>',
                                                          f'<metadata key="printer_model_id" value="{mid}"/>').encode("utf-8")
        geaendert = True
    if quelle.lower().endswith(".3mf"):
        try:
            with zipfile.ZipFile(quelle) as q:
                qn = set(q.namelist())
                for n in list(inhalt):
                    m = re.fullmatch(r"Metadata/plate_(\d+)\.gcode", n)
                    if not m:
                        continue
                    for bild in (f"Metadata/plate_{m.group(1)}.png", f"Metadata/plate_{m.group(1)}_small.png"):
                        if bild not in inhalt and bild in qn:
                            inhalt[bild] = q.read(bild)
                            geaendert = True
        except (OSError, zipfile.BadZipFile):
            pass
    if geaendert:
        tmp = ergebnis + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for n, d in inhalt.items():
                z.writestr(n, d)
        os.replace(tmp, ergebnis)


# ---------- Aufträge ----------

class Auftrag:
    def __init__(self, ordner: str, anfrage: dict):
        self.id = uuid.uuid4().hex[:12]
        self.ordner = os.path.join(ordner, self.id)
        os.makedirs(self.ordner, exist_ok=True)
        self.anfrage = anfrage
        self.status = "wartet"   # wartet | laeuft | fertig | fehler
        self.text = ""
        self.ergebnis = None
        self.datei = None
        self.log = ""
        self.start = time.time()

    def als_dict(self):
        return {"id": self.id, "status": self.status, "text": self.text, "ergebnis": self.ergebnis,
                "sekunden": round(time.time() - self.start, 1)}


class Slicer:
    def __init__(self, ordner: str):
        self.ordner = ordner
        os.makedirs(ordner, exist_ok=True)
        self.auftraege: dict[str, Auftrag] = {}
        self.sperre = threading.Semaphore(1)  # immer nur ein Slicevorgang – der NUC teilt sich die Kerne

    def starten(self, anfrage: dict, modell_pfad: str) -> Auftrag:
        a = Auftrag(self.ordner, anfrage)
        self.auftraege[a.id] = a
        threading.Thread(target=self._lauf, args=(a, modell_pfad), daemon=True).start()
        # alte Aufträge (älter als 2 Tage) wegräumen
        for aid, alt in list(self.auftraege.items()):
            if time.time() - alt.start > 2 * 86400:
                shutil.rmtree(alt.ordner, ignore_errors=True)
                self.auftraege.pop(aid, None)
        return a

    def _lauf(self, a: Auftrag, modell_pfad: str):
        with self.sperre:
            a.status, a.text = "laeuft", "Slicer startet"
            try:
                self._slicen(a, modell_pfad)
                a.status, a.text = "fertig", "Fertig"
            except Exception as e:  # noqa: BLE001 – Fehler landen beim Nutzer
                a.status, a.text = "fehler", str(e)

    def _slicen(self, a: Auftrag, modell_pfad: str):
        r = a.anfrage
        sl = r.get("slicer", "bambu")
        if sl not in SLICER:
            raise ValueError("Unbekannter Slicer")
        f = a.ordner
        ziel_modell = os.path.join(f, os.path.basename(modell_pfad))
        shutil.copy(modell_pfad, ziel_modell)
        cmd = [SLICER[sl]["bin"]]
        if not r.get("projekt"):
            b = bibliothek(sl)
            maschine = b.fuer_cli(r["maschine"])
            aend = {}
            if r.get("platte_typ"):
                aend["curr_bed_type"] = r["platte_typ"]
            prozess = b.fuer_cli(r["prozess"], r.get("prozess_aenderungen") or None)
            if aend:
                prozess.update(aend)
            for n, d in (("maschine.json", maschine), ("prozess.json", prozess)):
                with open(os.path.join(f, n), "w", encoding="utf-8") as fh:
                    json.dump(d, fh, ensure_ascii=False)
            fils = []
            for i, fn in enumerate(r.get("filamente") or []):
                name = fn["name"] if isinstance(fn, dict) else fn
                fd = b.fuer_cli(name, {"filament_colour": [fn["farbe"]]} if isinstance(fn, dict) and fn.get("farbe") else None)
                p = os.path.join(f, f"filament_{i + 1}.json")
                with open(p, "w", encoding="utf-8") as fh:
                    json.dump(fd, fh, ensure_ascii=False)
                fils.append(p)
            cmd += ["--load-settings", f"{os.path.join(f, 'maschine.json')};{os.path.join(f, 'prozess.json')}"]
            if fils:
                cmd += ["--load-filaments", ";".join(fils)]
        if ziel_modell.lower().endswith(".stl") or r.get("anordnen"):
            cmd += ["--arrange", "1"]
        if r.get("ausrichten"):
            cmd += ["--orient", "1"]
        platte = int(r.get("platte") or 0)
        out = os.path.join(f, "aus")
        name = re.sub(r"[^\w.-]+", "_", os.path.splitext(os.path.basename(modell_pfad))[0])[:60] or "druck"
        nur_projekt = bool(r.get("nur_projekt"))  # Farbwerk: nur Projekt mit Drucker-, Prozess- und Filamentprofilen, ohne Slicen
        ergebnis = os.path.join(out, f"{name}.3mf" if nur_projekt else f"{name}.gcode.3mf")
        cmd += ["--allow-newer-file"] + ([] if nur_projekt else ["--slice", str(platte)])
        cmd += ["--export-3mf", os.path.basename(ergebnis), "--outputdir", out, ziel_modell]
        if shutil.which("nice"):
            cmd = ["nice", "-n", "10"] + cmd
        a.text = f"{SLICER[sl]['name']} " + ("baut das Projekt" if nur_projekt else "slict")
        p = subprocess.run(cmd, cwd=f, capture_output=True, text=True, timeout=1800)
        a.log = (p.stdout or "") + (p.stderr or "")
        res = {}
        try:
            with open(os.path.join(out, "result.json"), encoding="utf-8") as fh:
                res = json.load(fh)
        except (OSError, ValueError):
            pass
        if not os.path.exists(ergebnis):
            # manche Versionen legen die Datei neben das Arbeitsverzeichnis
            alt = os.path.join(f, os.path.basename(ergebnis))
            if os.path.exists(alt):
                os.makedirs(out, exist_ok=True)
                shutil.move(alt, ergebnis)
        if p.returncode != 0 or not os.path.exists(ergebnis):
            code = res.get("return_code", p.returncode)
            text = FEHLER.get(code, f"Slicer-Fehler {code}")
            detail = res.get("error_string") or ""
            if detail and detail != "Success.":
                text += f": {detail}"
            raise RuntimeError(text)
        if nur_projekt:
            a.datei = ergebnis
            a.ergebnis = {"projekt": True, "datei": os.path.basename(ergebnis), "slicer": SLICER[sl]["name"], "platten": []}
            return
        try:
            nachbearbeiten(ergebnis, ziel_modell, bibliothek(sl))
        except Exception as e:  # noqa: BLE001 – Nachbearbeitung ist nur Komfort
            a.log += f"\nNachbearbeitung übersprungen: {e}"
        a.datei = ergebnis
        erg = ergebnis_lesen(ergebnis)
        erg["warnungen"] = [w.get("msg") or w.get("text") or str(w) for w in res.get("warnings", []) if w] + \
                          [x.get("warning_message") for x in res.get("sliced_plates", []) if x.get("warning_message")]
        erg["slicer"] = SLICER[sl]["name"]
        erg["datei"] = os.path.basename(ergebnis)
        a.ergebnis = erg
