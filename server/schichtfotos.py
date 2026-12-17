"""Schichtfotos: bei jedem Schichtwechsel ein Bild aus der Druckerkamera – ohne dass der Drucker anhält.

Anders als der Zeitraffer im Drucker parkt hier der Druckkopf nicht: SchichtLohn sieht im Druckerstatus,
dass eine neue Schicht anfängt (layer_num), und nimmt einfach das aktuelle Kamerabild. Der Druck läuft
dabei ganz normal weiter – der Kopf ist auf den Bildern deshalb mal hier, mal da.

Ablage: <basis>/<drucker-präfix>/<JJJJ-MM-TT_HH-MM>_<aufgabe>/schicht_0001.jpg …
Nach dem Druck macht ffmpeg daraus zeitraffer.mp4.

Ordner frei wählbar über SCHICHTFOTOS_ORDNER (z. B. ein NAS-Ordner, im Container eingehängt) – dann bleibt alles
erhalten. Ohne NAS liegen die Bilder im Datenordner des Servers und nur die letzten AUFHEBEN Drucke bleiben.
Ist der NAS-Ordner gerade nicht erreichbar, landen die Bilder im Datenordner (ersatz) und werden später umgezogen.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time

LAUFEND = ("RUNNING", "PREPARE", "SLICING", "PAUSE")
AUFHEBEN = 30          # Drucke je Drucker auf dem Server; liegt der Ordner auf der NAS: alle (0 = nie löschen)
FPS = 24               # Bilder pro Sekunde im Zeitraffer
MAX_ALTER = 3.0        # Kamerabild höchstens so alt (s), sonst auf ein neues warten
OHNE_SCHICHT = 60      # meldet der Drucker so lange (s) keine neue Schicht, trotzdem ein Bild (falls layer_num hängt)
NOCHMAL = 15           # Bild fehlgeschlagen: frühestens nach so vielen Sekunden noch einmal versuchen


def ohne_kopf_bilder(pfade, fenster=5, schwelle=12):
    """Druckkopf herausrechnen: Der Kopf steht auf jedem Bild woanders, Platte und Modell fast gleich.
    Je Bild der Median aus den Nachbarbildern (±fenster) – nur dort eingesetzt, wo das Bild deutlich davon abweicht
    (der Kopf), sonst bleibt das Originalbild scharf. Liefert die Bilder der Reihe nach (BGR, uint8)."""
    import cv2
    import numpy as np
    cache = {}

    def lesen(i):
        if i not in cache:
            cache[i] = cv2.imread(pfade[i])
        return cache[i]

    n = len(pfade)
    kern = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    for i in range(n):
        a, b = max(0, i - fenster), min(n, i + fenster + 1)
        if b - a < 2 * fenster + 1:  # am Anfang und Ende trotzdem volles Fenster
            a, b = (0, min(n, 2 * fenster + 1)) if a == 0 else (max(0, n - 2 * fenster - 1), n)
        for k in [k for k in cache if k < a]:
            cache.pop(k)
        bild = lesen(i)
        stapel = [lesen(k) for k in range(a, b)]
        stapel = [x for x in stapel if x is not None and x.shape == bild.shape]
        if bild is None or len(stapel) < 3:
            if bild is not None:
                yield bild
            continue
        st = np.stack(stapel)
        m = len(stapel) // 2
        median = np.partition(st, m, axis=0)[m]
        diff = cv2.absdiff(bild, median).max(axis=2)  # stärkste Abweichung über alle Farben, auch dunkler Kopf auf dunklem Grund
        maske = cv2.threshold(cv2.GaussianBlur(diff, (5, 5), 0), schwelle, 255, cv2.THRESH_BINARY)[1]
        maske = cv2.morphologyEx(maske, cv2.MORPH_OPEN, kern)
        r = max(9, bild.shape[1] // 80)
        maske = cv2.morphologyEx(maske, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (4 * r + 1, 4 * r + 1)))
        maske = cv2.dilate(maske, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (r, r)))
        maske = cv2.GaussianBlur(maske, (0, 0), r / 3)
        w = (maske.astype(np.float32) / 255.0)[..., None]
        yield (bild * (1 - w) + median * w).astype(np.uint8)


def _versteckt(name):
    """Ordner, die die Synology (@eaDir, #recycle) oder das System anlegen – keine Drucke."""
    return str(name)[:1] in "@.#"


def _sauber(t, n=60):
    t = re.sub(r"\.(gcode\.)?3mf$", "", str(t or ""), flags=re.I)
    t = re.sub(r"[^\w\-. ]+", "", t, flags=re.U).strip().replace(" ", "_")
    return (t or "Druck")[:n]


class Schichtfotos:
    def __init__(self, basis, kamera_von, praefix_von, log=print, ersatz=None, aufheben=AUFHEBEN, fehler=None):
        """kamera_von(dr) → Kamera-Objekt (kamera.py) oder None; praefix_von(dr) → „h2c_31b8…“.
        ersatz: Ausweichordner, falls basis (NAS) nicht beschreibbar ist; aufheben: Drucke je Drucker (0 = alle)."""
        self.basis, self.kamera_von, self.praefix_von, self.log = basis, kamera_von, praefix_von, log
        self.ersatz, self.aufheben, self.fehler = ersatz, aufheben, fehler
        self.lock = threading.Lock()
        self.lauf = {}          # serial → {"ordner", "schicht", "bilder", "beschaeftigt"}

    # ---- vom Druckerstatus aufgerufen (oft, muss schnell sein)
    def pruefen(self, dr, an=True):
        p = getattr(dr, "p", None) or {}
        st = str(p.get("gcode_state") or "")
        serial = dr.serial
        with self.lock:
            l = self.lauf.get(serial)
            if not an or st not in LAUFEND:
                if l:
                    self.lauf.pop(serial, None)
                    if st and st not in LAUFEND:  # Druck zu Ende → Zeitraffer bauen
                        threading.Thread(target=self._abschluss, args=(l, st), daemon=True).start()
                return
            try:
                schicht = int(p.get("layer_num") or 0)
            except (TypeError, ValueError):
                schicht = 0
            name = str(p.get("subtask_name") or "")
            if l and l.get("name") != name and name:
                self.lauf.pop(serial, None)
                threading.Thread(target=self._abschluss, args=(l, "FINISH"), daemon=True).start()
                l = None
            if not l:
                if schicht <= 0:
                    return  # Aufheizen, Kalibrieren – noch keine Schicht
                ordner = os.path.join(self._ziel(), self.praefix_von(dr),
                                      time.strftime("%Y-%m-%d_%H-%M") + "_" + _sauber(name))
                l = self.lauf[serial] = {"ordner": ordner, "name": name, "schicht": 0, "bilder": 0,
                                         "beschaeftigt": False, "start": time.time(),
                                         "gesamt": int(p.get("total_layer_num") or 0)}
                self.log(f"Schichtfotos: {name or 'Druck'} → {ordner}")
            try:  # Gesamtzahl kann am Anfang fehlen oder noch vom letzten Druck stammen → laufend nachziehen
                ges = int(p.get("total_layer_num") or 0)
            except (TypeError, ValueError):
                ges = 0
            if ges > 0:
                l["gesamt"] = ges
            k = self.kamera_von(dr)
            if k is not None:
                k.anfrage = time.time()  # Kamera während des Drucks wach halten → Bild sofort da
            if st != "RUNNING" or l["beschaeftigt"]:
                return
            if k is None:
                self._melden(l, "keine Kamera (IP-Adresse und Zugangscode des Druckers fehlen)")
                return
            jetzt = time.time()
            if schicht > l["schicht"]:
                nr, l["nach_zeit"] = schicht, 0
            elif l.get("fehl") and jetzt - l.get("versuch", 0) >= NOCHMAL:
                nr = l["schicht"]  # letztes Bild ging schief → für dieselbe Schicht noch einmal
            elif jetzt - l.get("versuch", 0) >= OHNE_SCHICHT:
                nr = l["schicht"] + 1  # Drucker meldet keine neuen Schichten – Bild nach Zeit
                l["nach_zeit"] = l.get("nach_zeit", 0) + 1
                if l["nach_zeit"] == 5 and schicht > 0:  # erst melden, wenn es kein einzelner langer Layer ist; Schicht 0 = Drucker bereitet noch vor
                    self._melden(l, f"Drucker meldet seit {5 * OHNE_SCHICHT} s keine neue Schicht (layer_num {schicht}) – Bilder jetzt nach Zeit")
            else:
                return
            l["schicht"], l["beschaeftigt"], l["versuch"] = nr, True, jetzt
        threading.Thread(target=self._foto, args=(l, k, nr), daemon=True).start()

    def _melden(self, l, text):
        """Grund, warum Bilder fehlen – je Druck nur einmal, landet im Fehlerprotokoll von SchichtLohn."""
        gemeldet = l.setdefault("gemeldet", set())
        if text in gemeldet:
            return
        gemeldet.add(text)
        l["grund"] = text
        (self.fehler or self.log)(f"Schichtfotos {l.get('name') or 'Druck'}: {text}")

    def _ziel(self):
        """basis, wenn beschreibbar (NAS eingehängt) – sonst der Ausweichordner."""
        try:
            os.makedirs(self.basis, exist_ok=True)
            probe = os.path.join(self.basis, ".probe")
            with open(probe, "w") as f:
                f.write("1")
            os.remove(probe)
            return self.basis
        except OSError as e:
            if not self.ersatz:
                return self.basis
            self.log(f"Schichtfotos: {self.basis} nicht beschreibbar ({e}) – nehme {self.ersatz}")
            return self.ersatz

    def umziehen(self):
        """Drucke aus dem Ausweichordner in den NAS-Ordner verschieben, sobald der wieder geht."""
        if not self.ersatz or self._ziel() != self.basis or not os.path.isdir(self.ersatz):
            return
        laufend = {l["ordner"] for l in self.lauf.values()}
        for d in glob.glob(os.path.join(self.ersatz, "*", "*")):
            if os.path.isdir(d) and d not in laufend:
                ziel = os.path.join(self.basis, os.path.relpath(d, self.ersatz))
                try:
                    os.makedirs(os.path.dirname(ziel), exist_ok=True)
                    shutil.move(d, ziel)
                    self.log(f"Schichtfotos: {os.path.basename(d)} auf die NAS verschoben")
                except OSError as e:
                    self.log(f"Schichtfotos: Umzug von {d} fehlgeschlagen: {e}")

    def _foto(self, l, k, schicht):
        try:
            bild = k.holen(warten=12.0, max_alter=MAX_ALTER)
            if not bild:
                l["fehl"] = l.get("fehl", 0) + 1
                l["fehlversuche"] = l.get("fehlversuche", 0) + 1
                if l["fehl"] >= 3:
                    self._melden(l, "Kamera liefert kein Bild" + (f" ({k.fehler})" if getattr(k, "fehler", "") else
                                 " – am Drucker „LAN-Modus Liveansicht“ an?"))
                return
            l["fehl"] = 0
            os.makedirs(l["ordner"], exist_ok=True)
            pfad = os.path.join(l["ordner"], "schicht_%04d.jpg" % schicht)
            with open(pfad + ".tmp", "wb") as f:
                f.write(bild)
            os.replace(pfad + ".tmp", pfad)
            l["bilder"] += 1
        except Exception as e:
            l["fehl"] = l.get("fehl", 0) + 1
            self._melden(l, f"Bild speichern fehlgeschlagen: {e}")
        finally:
            l["beschaeftigt"] = False

    # ---- nach dem Druck
    def _abschluss(self, l, st):
        time.sleep(3)  # letztes Bild fertig schreiben lassen
        ordner = l["ordner"]
        bilder = sorted(glob.glob(os.path.join(ordner, "schicht_*.jpg")))
        if not bilder:
            return
        info = {"name": l.get("name") or "", "start": int(l.get("start") or 0), "ende": int(time.time()),
                "status": "fertig" if st == "FINISH" else "abgebrochen", "bilder": len(bilder), "schichten": l.get("gesamt") or 0,
                "fehlversuche": l.get("fehlversuche", 0), "grund": l.get("grund", "")}
        try:
            with open(os.path.join(ordner, "info.json"), "w", encoding="utf-8") as f:
                json.dump(info, f, ensure_ascii=False)
        except OSError:
            pass
        if len(bilder) >= 2:
            self.zeitraffer(ordner)
            self.ohne_kopf(ordner)
        self.aufraeumen(os.path.dirname(ordner))
        self.umziehen()

    def zeitraffer(self, ordner):
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            return None
        ziel = os.path.join(ordner, "zeitraffer.mp4")
        try:
            subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(FPS),
                            "-pattern_type", "glob", "-i", os.path.join(ordner, "schicht_*.jpg"),
                            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", ziel + ".tmp.mp4"],
                           check=True, timeout=900, stdin=subprocess.DEVNULL, capture_output=True)
            os.replace(ziel + ".tmp.mp4", ziel)
            self.log(f"Schichtfotos: Zeitraffer fertig ({ziel})")
            return ziel
        except Exception as e:
            fehler = getattr(e, "stderr", b"") or b""
            self.log(f"Schichtfotos: Zeitraffer fehlgeschlagen: {e} {fehler[-300:].decode('utf-8', 'replace')}")
            return None

    def ohne_kopf_starten(self, ordner):
        """Fassung ohne Druckkopf im Hintergrund bauen. → True, wenn sie (jetzt oder schon) gebaut wird."""
        with self.lock:
            laufend = getattr(self, "_ok_laufend", None)
            if laufend is None:
                laufend = self._ok_laufend = set()
            if ordner in laufend:
                return True
            laufend.add(ordner)

        def los():
            try:
                self.ohne_kopf(ordner)
            finally:
                with self.lock:
                    laufend.discard(ordner)
        threading.Thread(target=los, daemon=True).start()
        return True

    def ohne_kopf(self, ordner):
        """Zweite Fassung des Zeitraffers ohne Druckkopf (zeitraffer_ohnekopf.mp4) – die Schichtbilder bleiben unverändert."""
        ffmpeg = shutil.which("ffmpeg")
        bilder = sorted(glob.glob(os.path.join(ordner, "schicht_*.jpg")))
        if not ffmpeg or len(bilder) < 5:
            return None
        tmp = os.path.join(ordner, ".ohnekopf")
        ziel = os.path.join(ordner, "zeitraffer_ohnekopf.mp4")
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            os.makedirs(tmp)
            n = 0
            for n, bild in enumerate(ohne_kopf_bilder(bilder)):
                import cv2
                cv2.imwrite(os.path.join(tmp, "b_%05d.jpg" % n), bild, [cv2.IMWRITE_JPEG_QUALITY, 92])
            subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-framerate", str(FPS),
                            "-pattern_type", "glob", "-i", os.path.join(tmp, "b_*.jpg"),
                            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", ziel + ".tmp.mp4"],
                           check=True, timeout=1800, stdin=subprocess.DEVNULL, capture_output=True)
            os.replace(ziel + ".tmp.mp4", ziel)
            self.log(f"Schichtfotos: Zeitraffer ohne Druckkopf fertig ({ziel})")
            return ziel
        except Exception as e:
            self.log(f"Schichtfotos: Zeitraffer ohne Druckkopf fehlgeschlagen: {e}")
            return None
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def aufraeumen(self, drucker_ordner):
        aufheben = AUFHEBEN if self.ersatz and drucker_ordner.startswith(self.ersatz) else self.aufheben
        if not aufheben:
            return  # NAS: alles bleibt
        try:
            drucke = sorted(d for d in os.listdir(drucker_ordner)
                            if not _versteckt(d) and os.path.isdir(os.path.join(drucker_ordner, d)))
        except OSError:
            return
        laufend = {os.path.basename(l["ordner"]) for l in self.lauf.values()}
        for d in drucke[:-aufheben]:
            if d not in laufend:
                shutil.rmtree(os.path.join(drucker_ordner, d), ignore_errors=True)

    # ---- für die App
    def liste(self, pre=None):
        """Alle gespeicherten Drucke mit Schichtfotos, neueste zuerst."""
        aus = []
        laufend = {l["ordner"]: l for l in self.lauf.values()}
        for dp in sorted(glob.glob(os.path.join(self.basis, "*")) + (glob.glob(os.path.join(self.ersatz, "*")) if self.ersatz else [])):
            p = os.path.basename(dp)
            if _versteckt(p) or (pre and p != pre):
                continue
            for d in glob.glob(os.path.join(dp, "*")):
                if _versteckt(os.path.basename(d)) or not os.path.isdir(d):
                    continue
                n = len(glob.glob(os.path.join(d, "schicht_*.jpg")))
                info = {}
                try:
                    with open(os.path.join(d, "info.json"), encoding="utf-8") as f:
                        info = json.load(f)
                except (OSError, ValueError):
                    pass
                l = laufend.get(d)
                aus.append({"pre": p, "id": os.path.basename(d), "name": info.get("name") or (l or {}).get("name") or "",
                            "bilder": n, "schichten": max(info.get("schichten") or (l or {}).get("gesamt") or 0, n if not l else 0),
                            "status": "läuft" if l else info.get("status", ""), "start": info.get("start") or (l or {}).get("start"),
                            "zeitraffer": os.path.exists(os.path.join(d, "zeitraffer.mp4")),
                            "ohnekopf": os.path.exists(os.path.join(d, "zeitraffer_ohnekopf.mp4")),
                            "ohnekopf_laeuft": d in (getattr(self, "_ok_laufend", None) or ())})
        aus.sort(key=lambda x: x["id"], reverse=True)
        return aus

    def ordner(self, pre, druck):
        pre, druck = re.sub(r"[^a-z0-9_]", "", str(pre).lower()), os.path.basename(str(druck))
        if not druck or druck.startswith("."):
            return None
        for b in [self.basis] + ([self.ersatz] if self.ersatz else []):
            d = os.path.join(b, pre, druck)
            if os.path.isdir(d):
                return d
        return None

    def bilder(self, pre, druck):
        d = self.ordner(pre, druck)
        return [os.path.basename(b) for b in sorted(glob.glob(os.path.join(d, "schicht_*.jpg")))] if d else []

    def datei(self, pre, druck, name):
        d = self.ordner(pre, druck)
        if not d or not re.fullmatch(r"schicht_\d{4,}\.jpg|zeitraffer(_ohnekopf)?\.mp4", str(name)):
            return None
        pfad = os.path.join(d, name)
        return pfad if os.path.isfile(pfad) else None

    def loeschen(self, pre, druck):
        d = self.ordner(pre, druck)
        if d and d not in {l["ordner"] for l in self.lauf.values()}:
            shutil.rmtree(d, ignore_errors=True)
            return True
        return False
