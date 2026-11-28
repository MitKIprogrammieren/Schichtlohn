"""Automatische Sicherung der SchichtLohn-Datenbank.

Jede Nacht (und beim Start, wenn die letzte Sicherung älter als einen Tag ist) wird die ganze
SQLite-Datenbank als gepackte Kopie abgelegt: <ordner>/schichtlohn_JJJJ-MM-TT_HH-MM.db.gz
Es bleiben die letzten BEHALTEN Sicherungen.

Ordner über SICHERUNG_ORDNER (z. B. NAS-Ordner, im Container eingehängt). Ist er nicht beschreibbar,
landet die Sicherung im Datenordner des Servers (ersatz) – besser als gar keine.

Zurückspielen: vorher wird automatisch eine Sicherung „vor_zurueckspielen“ gemacht, dann wird der
Inhalt der gewählten Sicherung in die laufende Datenbank kopiert (ohne Neustart).
"""
import gzip
import os
import re
import shutil
import sqlite3
import tempfile
import threading
import time

BEHALTEN = 30
UHRZEIT = 3          # nächtliche Sicherung um 3 Uhr
_NAME = re.compile(r"^schichtlohn_(\d{4}-\d{2}-\d{2}_\d{2}-\d{2})(_[a-z_]+)?\.db\.gz$")


class Sicherungen:
    def __init__(self, ordner, ersatz, db, lock, log=print, behalten=BEHALTEN):
        self.ordner, self.ersatz, self.db, self.lock, self.log = ordner, ersatz, db, lock, log
        self.behalten = behalten
        self.stand = {"letzte": None, "ort": None, "fehler": None, "laeuft": False}
        self._lauf = threading.Lock()

    # ---------------------------------------------------------------- Ablage
    def _schreibbar(self, d):
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, ".probe")
            with open(probe, "w") as f:
                f.write("1")
            os.remove(probe)
            return True
        except OSError:
            return False

    def _ziel(self):
        if self.ordner and self._schreibbar(self.ordner):
            return self.ordner, "nas"
        if self.ersatz and self._schreibbar(self.ersatz):
            return self.ersatz, "server"
        raise OSError("Kein Ordner für die Sicherung beschreibbar")

    def liste(self):
        out = []
        for d, ort in ((self.ordner, "nas"), (self.ersatz, "server")):
            if not d or not os.path.isdir(d):
                continue
            for n in os.listdir(d):
                m = _NAME.match(n)
                if not m:
                    continue
                p = os.path.join(d, n)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                out.append({"name": n, "ort": ort, "groesse": st.st_size, "zeit": st.st_mtime,
                            "art": (m.group(2) or "").strip("_") or "auto"})
        out.sort(key=lambda x: x["zeit"], reverse=True)
        return out

    def _pfad(self, name):
        if not _NAME.match(name or ""):
            raise ValueError("Unbekannte Sicherung")
        for d in (self.ordner, self.ersatz):
            if d and os.path.isfile(os.path.join(d, name)):
                return os.path.join(d, name)
        raise ValueError("Sicherung nicht gefunden")

    def _aufraeumen(self, d):
        alle = sorted((n for n in os.listdir(d) if _NAME.match(n)), reverse=True)
        for n in alle[self.behalten:]:
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass

    # ---------------------------------------------------------------- Sichern
    def jetzt(self, art=""):
        with self._lauf:
            self.stand["laeuft"] = True
            try:
                d, ort = self._ziel()
                name = "schichtlohn_" + time.strftime("%Y-%m-%d_%H-%M") + (("_" + art) if art else "") + ".db.gz"
                fd, tmp = tempfile.mkstemp(suffix=".db")
                os.close(fd)
                try:
                    ziel = sqlite3.connect(tmp)
                    with self.lock:
                        self.db().backup(ziel)   # konsistente Kopie, auch während geschrieben wird
                    ziel.close()
                    teil = os.path.join(d, name + ".teil")
                    with open(tmp, "rb") as q, gzip.open(teil, "wb", compresslevel=6) as z:
                        shutil.copyfileobj(q, z)
                    os.replace(teil, os.path.join(d, name))
                finally:
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
                self._aufraeumen(d)
                self.stand.update(letzte=time.time(), ort=ort, fehler=None)
                self.log(f"Sicherung: {name} ({ort})")
                return {"name": name, "ort": ort}
            except Exception as e:
                self.stand["fehler"] = str(e)
                self.log(f"Sicherung fehlgeschlagen: {e}")
                raise
            finally:
                self.stand["laeuft"] = False

    # ---------------------------------------------------------------- Zurückspielen
    def zurueckspielen(self, name):
        pfad = self._pfad(name)
        fd, tmp = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            with gzip.open(pfad, "rb") as z, open(tmp, "wb") as f:
                shutil.copyfileobj(z, f)
            quelle = sqlite3.connect(tmp)
            pruef = quelle.execute("PRAGMA integrity_check").fetchone()[0]
            if pruef != "ok":
                quelle.close()
                raise ValueError("Sicherung ist beschädigt: " + pruef)
            self.jetzt("vor_zurueckspielen")
            with self.lock:
                quelle.backup(self.db())
            quelle.close()
            self.log(f"Sicherung zurückgespielt: {name}")
            return {"ok": True, "name": name}
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass

    # ---------------------------------------------------------------- Zeitplan
    def _letzte_zeit(self):
        l = [x for x in self.liste() if x["art"] == "auto"]
        return l[0]["zeit"] if l else 0

    def schleife(self):
        time.sleep(120)
        letzte = self._letzte_zeit()
        if letzte:
            self.stand["letzte"] = letzte
        while True:
            try:
                jetzt = time.time()
                lt = time.localtime(jetzt)
                faellig = jetzt - letzte > 24 * 3600 or (lt.tm_hour == UHRZEIT and jetzt - letzte > 3 * 3600)
                if faellig:
                    self.jetzt()
                    letzte = time.time()
            except Exception:
                pass  # Fehler steht in self.stand und im Log; in 10 Minuten neuer Versuch
            time.sleep(600)
