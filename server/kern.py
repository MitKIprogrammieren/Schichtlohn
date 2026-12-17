"""Kern des SchichtLohn-Servers: Einstellungen, Datenbank (SQLite), Listen und Daten, Fehlerprotokoll,
Filament-Datenbank und Live-Meldungen. Alle anderen Teile bauen darauf auf."""
import datetime
import hashlib
import io
import json
import os
import queue
import re
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
import uuid
from urllib.parse import quote, unquote, urlparse

import web


class Fehler(Exception):
    """Fehler mit HTTP-Code, wird als JSON {"fehler": text} beantwortet."""
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


# Signale an Hintergrund-Schleifen im Server: „Lager hat sich geändert“
BFM_NEU = threading.Event()    # Filament Manager in Bambu Studio nachziehen
LEER_NEU = threading.Event()   # Leerspulen-Gewichte je Hersteller nachziehen

# Als Home-Assistant-App: Optionen aus /data/options.json übernehmen
try:
    with open("/data/options.json", encoding="utf-8") as _f:
        _opt = json.load(_f)
    if _opt.get("lesemodell") and _opt["lesemodell"] != "auto":
        os.environ.setdefault("LESEMODELL", str(_opt["lesemodell"]))
    if _opt.get("token"):
        os.environ.setdefault("TOKEN", str(_opt["token"]))
except (OSError, ValueError):
    pass
HA_APP = bool(os.environ.get("SUPERVISOR_TOKEN"))

PORT = int(os.environ.get("PORT", "8093"))
DB_PFAD = os.environ.get("DB", "/daten/schichtlohn.db")
WEB = web.Ordner(os.path.dirname(os.path.abspath(DB_PFAD)))  # App-Dateien und Bibliotheken im Datenordner
TOKEN_UMGEBUNG = os.environ.get("TOKEN", "").strip()  # aus der HA-Konfiguration (token) bzw. docker-compose (TOKEN=…)
ZUGANG_KEY = "_zugang"   # in der App gesetzter Schlüssel, falls keiner aus der Umgebung kommt
_zugang_cache = {"t": None}


def token_aktuell():
    """Gültiger App-Schlüssel: der aus der Umgebung hat Vorrang, sonst der in der App gesetzte, sonst keiner."""
    if TOKEN_UMGEBUNG:
        return TOKEN_UMGEBUNG
    if _zugang_cache["t"] is None:
        try:
            w, _ = daten_lesen(ZUGANG_KEY)
        except Exception:
            w = None
        _zugang_cache["t"] = str((w or {}).get("token") or "") if isinstance(w, dict) else ""
    return _zugang_cache["t"]


def zugang_setzen(token):
    if token:
        daten_schreiben(ZUGANG_KEY, {"token": token, "seit": time.strftime("%Y-%m-%dT%H:%M:%S")}, "zugang")
    else:
        daten_schreiben(ZUGANG_KEY, {"token": "", "seit": time.strftime("%Y-%m-%dT%H:%M:%S")}, "zugang")
    _zugang_cache["t"] = token or ""


def zugang_erzeugen():
    import secrets
    abc = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"  # ohne leicht verwechselbare Zeichen
    return "-".join("".join(secrets.choice(abc) for _ in range(4)) for _ in range(4))
MAX_BILD = 15 * 1024 * 1024
MAX_JSON = 32 * 1024 * 1024
MAX_SEITE = int(os.environ.get("MAX_SEITE", "1600"))
OCR_AN = os.environ.get("OCR", "1") != "0"
MERKMAL_MODELL = os.environ.get("MERKMAL_MODELL", "/app/modelle/mnv2_merkmale.onnx")
MODELLE = os.environ.get("MODELLE", os.path.dirname(MERKMAL_MODELL))


# ---------------------------------------------------------------- Fehlerprotokoll
# Was im Hintergrund schiefgeht (Cloud, NAS, MQTT, Meldungen …), landet hier und ist in der App unter
# Einstellungen → System → Fehlerprotokoll zu sehen. Gleiche Meldungen werden zusammengefasst.
import collections
import traceback
_FL = collections.OrderedDict()
_FL_LOCK = threading.Lock()
_FL_MAX = 150
_FL_DATEI = None
_FL_GESCHRIEBEN = [0.0]


def _fl_datei():
    return os.path.join(os.path.dirname(os.path.abspath(DB_PFAD)), "fehlerprotokoll.json")


def fehler_log(bereich, ex=None, stapel=False, extra=None):
    """Fehler merken und wie bisher ins Protokoll schreiben. bereich: „Preisvergleich:“, ex: die Ausnahme oder Text."""
    bereich = str(bereich).strip().rstrip(":")
    text = "" if ex is None else (str(ex) or type(ex).__name__)
    print(f"{bereich}: {text}" if text else bereich, flush=True)
    schluessel = bereich + "|" + re.sub(r"\d+", "#", text)[:200]
    jetzt = time.time()
    with _FL_LOCK:
        e = _FL.pop(schluessel, None) or {"bereich": bereich, "text": text[:500], "erst": jetzt, "anzahl": 0}
        e["text"], e["zuletzt"] = text[:500], jetzt
        e["anzahl"] += 1
        if extra:
            e.update(extra)
        if stapel and isinstance(ex, BaseException):
            e["stapel"] = "".join(traceback.format_exception(type(ex), ex, ex.__traceback__))[-3000:]
        _FL[schluessel] = e
        while len(_FL) > _FL_MAX:
            _FL.popitem(last=False)
        if jetzt - _FL_GESCHRIEBEN[0] > 10:
            _FL_GESCHRIEBEN[0] = jetzt
            try:
                with open(_fl_datei() + ".teil", "w") as f:
                    json.dump(list(_FL.values()), f, ensure_ascii=False)
                os.replace(_fl_datei() + ".teil", _fl_datei())
            except OSError:
                pass


def fehler_liste():
    with _FL_LOCK:
        return sorted(_FL.values(), key=lambda x: x["zuletzt"], reverse=True)


def fehler_leeren():
    with _FL_LOCK:
        _FL.clear()
    try:
        os.remove(_fl_datei())
    except OSError:
        pass


def _fl_laden():
    try:
        with open(_fl_datei()) as f:
            for e in json.load(f):
                _FL[e["bereich"] + "|" + re.sub(r"\d+", "#", e.get("text", ""))[:200]] = e
    except (OSError, ValueError, KeyError, TypeError):
        pass


def _thread_absturz(a):
    if a.exc_type is SystemExit:
        return
    fehler_log("Absturz im Hintergrund (" + (a.thread.name if a.thread else "?") + ")", a.exc_value, stapel=True)


threading.excepthook = _thread_absturz

# ---------------------------------------------------------------- Datenbank

_db_lock = threading.RLock()  # auch Lesen sperren: eine gemeinsame Verbindung für alle Threads


def db():
    if not hasattr(db, "con"):
        os.makedirs(os.path.dirname(os.path.abspath(DB_PFAD)), exist_ok=True)
        con = sqlite3.connect(DB_PFAD, check_same_thread=False, isolation_level=None)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.executescript("""
            CREATE TABLE IF NOT EXISTS eintraege(
              liste TEXT NOT NULL, uid TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
              status TEXT NOT NULL DEFAULT 'needs_action', description TEXT NOT NULL DEFAULT '',
              pos INTEGER NOT NULL DEFAULT 0, geaendert REAL NOT NULL,
              PRIMARY KEY(liste, uid));
            CREATE TABLE IF NOT EXISTS daten(
              schluessel TEXT PRIMARY KEY, wert TEXT NOT NULL, geaendert REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS stand(name TEXT PRIMARY KEY, rev INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS abdruecke(id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL, vek BLOB NOT NULL, zeit REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS abdruecke_uid ON abdruecke(uid);
        """)
        db.con = con
    return db.con


def rev(name, erhoehen=False):
    con = db()
    with _db_lock:
        if erhoehen:
            con.execute("INSERT INTO stand(name, rev) VALUES(?, 1) ON CONFLICT(name) DO UPDATE SET rev = rev + 1", (name,))
        r = con.execute("SELECT rev FROM stand WHERE name=?", (name,)).fetchone()
    return r[0] if r else 0


def liste_lesen(name):
    with _db_lock:  # eine gemeinsame Verbindung: ohne Sperre bricht SQLite bei gleichzeitigem Schreiben ab („API misuse“)
        rows = db().execute("SELECT uid, summary, status, description FROM eintraege WHERE liste=? ORDER BY pos, rowid", (name,)).fetchall()
    return [{"uid": u, "summary": s, "status": st, "description": d} for u, s, st, d in rows]


def liste_aendern(name, service, data):
    con = db()
    jetzt = time.time()
    with _db_lock:
        con.execute("BEGIN IMMEDIATE")
        try:
            if service == "add_item":
                pos = (con.execute("SELECT COALESCE(MAX(pos), 0) FROM eintraege WHERE liste=?", (name,)).fetchone()[0] or 0) + 1
                uid = str(data.get("uid") or uuid.uuid4())
                con.execute("INSERT INTO eintraege(liste, uid, summary, status, description, pos, geaendert) VALUES(?,?,?,?,?,?,?)",
                            (name, uid, str(data.get("item") or ""), str(data.get("status") or "needs_action"),
                             str(data.get("description") or ""), pos, jetzt))
                ergebnis = {"uid": uid}
            elif service == "update_item":
                item = str(data.get("item") or "")
                r = con.execute("SELECT uid FROM eintraege WHERE liste=? AND uid=?", (name, item)).fetchone() or \
                    con.execute("SELECT uid FROM eintraege WHERE liste=? AND summary=? ORDER BY pos LIMIT 1", (name, item)).fetchone()
                if not r:
                    raise KeyError("Eintrag nicht gefunden")
                felder, werte = [], []
                for k, spalte in (("rename", "summary"), ("description", "description"), ("status", "status")):
                    if data.get(k) is not None:
                        felder.append(spalte + "=?")
                        werte.append(str(data[k]))
                felder.append("geaendert=?")
                werte.append(jetzt)
                con.execute(f"UPDATE eintraege SET {', '.join(felder)} WHERE liste=? AND uid=?", (*werte, name, r[0]))
                ergebnis = {"uid": r[0]}
            elif service == "remove_item":
                ids = data.get("item")
                ids = ids if isinstance(ids, list) else [ids]
                n = 0
                for i in ids:
                    n += con.execute("DELETE FROM eintraege WHERE liste=? AND (uid=? OR summary=?)", (name, str(i), str(i))).rowcount
                ergebnis = {"entfernt": n}
            else:
                raise ValueError("Nicht unterstützt: " + str(service))
            r = rev(name, True)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    melden({"typ": "liste", "name": name, "rev": r})
    if name in ("todo.filament", "todo.filament_verbrauch"):
        LEER_NEU.set()  # Leerspulen-Gewichte je Hersteller nachziehen (neue Sorte, geänderte Einstellung)
    ergebnis["rev"] = r
    return ergebnis


def ersetzen_schutz(name, neu_anzahl):
    """Schutz vor versehentlichem Leeren: Hat die Liste mindestens 5 Einträge und wäre die neue weniger als halb so groß,
    gibt es einen Fehler 409 – außer es wird ausdrücklich bestätigt (erzwingen). Gibt die bisherige Anzahl zurück."""
    with _db_lock:
        alt = db().execute("SELECT COUNT(*) FROM eintraege WHERE liste=?", (name,)).fetchone()[0]
    return alt


def ersetzen_gefaehrlich(alt, neu):
    return alt >= 5 and neu < alt * 0.5


def liste_ersetzen(name, items, erzwingen=False):
    alt = ersetzen_schutz(name, len(items))
    if not erzwingen and ersetzen_gefaehrlich(alt, len(items)):
        raise Fehler(409, f"Schutz: „{name}“ hat auf dem Server {alt} Einträge, die neuen Daten nur {len(items)}. "
                          f"Ersetzen würde {alt - len(items)} Einträge löschen.")
    con = db()
    jetzt = time.time()
    with _db_lock:
        con.execute("BEGIN IMMEDIATE")
        try:
            con.execute("DELETE FROM eintraege WHERE liste=?", (name,))
            for pos, it in enumerate(items, 1):
                con.execute("INSERT OR REPLACE INTO eintraege(liste, uid, summary, status, description, pos, geaendert) VALUES(?,?,?,?,?,?,?)",
                            (name, str(it.get("uid") or uuid.uuid4()), str(it.get("summary") or ""),
                             str(it.get("status") or "needs_action"), str(it.get("description") or ""), pos, jetzt))
            r = rev(name, True)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
    melden({"typ": "liste", "name": name, "rev": r})
    return {"anzahl": len(items), "rev": r}


def daten_lesen(k):
    with _db_lock:
        r = db().execute("SELECT wert, geaendert FROM daten WHERE schluessel=?", (k,)).fetchone()
    if r and r[0] is None:
        raise RuntimeError(f"Daten „{k}“ nicht lesbar")
    return (json.loads(r[0]), r[1]) if r else (None, None)


def daten_schreiben(k, wert, quelle=""):
    with _db_lock:
        db().execute("INSERT INTO daten(schluessel, wert, geaendert) VALUES(?,?,?) ON CONFLICT(schluessel) DO UPDATE SET wert=excluded.wert, geaendert=excluded.geaendert",
                     (k, json.dumps(wert, ensure_ascii=False), time.time()))
        r = rev("daten:" + k, True)
    melden({"typ": "daten", "name": k, "rev": r, "quelle": quelle})
    return r


def sorten():
    out = []
    for it in liste_lesen("todo.filament"):
        try:
            d = json.loads(it["description"] or "{}")
        except ValueError:
            continue
        if not isinstance(d, dict) or not d.get("material"):
            continue
        out.append({"uid": it["uid"], "name": it["summary"], "hersteller": d.get("hersteller"), "material": d.get("material"),
                    "farbe": d.get("farbe"), "hex": d.get("hex"), "besonderheiten": d.get("besonderheiten") or [],
                    "gewicht": d.get("gewicht"), "spulen": d.get("spulen"), "reste": d.get("reste") or [],
                    "codes": d.get("codes") or [], "bambu_id": d.get("bambu_id") or ""})
    return out


# ---------------------------------------------------------------- Filament-Datenbank (Open Filament Database + SpoolmanDB)
# Liegt als Datei auf der Synology, damit die Suche auch ohne Internet funktioniert.
# Eine Grundversion steckt im Container; „Aktualisieren“ holt die wöchentlich gebaute neue Fassung.

HERSTELLER_ORDNER = ["/homeassistant/www/hersteller", "/config/www/hersteller",
                     os.path.join(os.path.dirname(os.path.abspath(DB_PFAD)), "hersteller")]
FDB_URL = os.environ.get("FDB_URL", "")  # leer = über jsDelivr, neuester Stand
FDB_DATEI = os.path.join(os.path.dirname(os.path.abspath(DB_PFAD)), "filamentdb.json")
FDB_EINGEBAUT = "/app/modelle/filamentdb.json"


def fdb_pfad():
    if os.path.exists(FDB_DATEI):
        return FDB_DATEI
    return FDB_EINGEBAUT if os.path.exists(FDB_EINGEBAUT) else None


def fdb_info(pfad=None):
    pfad = pfad or fdb_pfad()
    if not pfad:
        return {"vorhanden": False}
    try:
        with open(pfad, encoding="utf-8") as f:
            d = json.load(f)
    except Exception as e:
        return {"vorhanden": False, "fehler": str(e)}
    return {"vorhanden": True, "stand": d.get("stand"), "marken": len(d.get("b", [])), "farben": len(d.get("c", [])),
            "barcodes": len(d.get("g", {})), "quelle": "auf dem Server gespeichert" if pfad == FDB_DATEI else "im Container mitgeliefert",
            "geladen": time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(pfad)))}


def fdb_aktualisieren():
    import urllib.request
    try:
        with urllib.request.urlopen(urllib.request.Request(FDB_URL or web.cdn_basis() + "filamentdb.json", headers={"User-Agent": "SchichtLohn-Server"}), timeout=60) as r:
            roh = r.read()
    except Exception as e:
        raise Fehler(502, "Download fehlgeschlagen (Internet an der Synology?): " + str(e))
    try:
        d = json.loads(roh.decode("utf-8"))
        assert isinstance(d.get("c"), list) and isinstance(d.get("l"), list) and isinstance(d.get("b"), list) and len(d["c"]) > 1000
    except Exception:
        raise Fehler(502, "Die geladene Datenbank ist unvollständig, die bisherige bleibt erhalten")
    alt = fdb_info().get("stand")
    if alt and d.get("stand") == alt and os.path.exists(FDB_DATEI):
        info = fdb_info(FDB_DATEI)
        info["vorher"] = alt
        return info  # schon aktuell, nichts ersetzen
    tmp = FDB_DATEI + ".neu"
    with open(tmp, "wb") as f:
        f.write(roh)
    os.replace(tmp, FDB_DATEI)
    info = fdb_info(FDB_DATEI)
    info["vorher"] = alt
    melden({"typ": "filamentdb", "stand": info.get("stand")})
    return info


# Automatisch: beim Start (nach 1 Minute) und dann alle 6 Stunden App und Filament-Datenbank holen
AUTO = {"geprueft": None, "fehler": None, "alle_h": 6}


def auto_aktualisieren():
    time.sleep(60)
    while True:
        fehler = []
        try:
            fdb_aktualisieren()
        except Exception as e:
            fehler.append("Filament-Datenbank: " + str(getattr(e, "text", e)))
        try:
            vorher = web.app_info(WEB).get("stand")
            info = web.aktualisieren(WEB)
            if info.get("stand") != vorher:
                melden({"typ": "app", "stand": info.get("stand")})
        except Exception as e:
            fehler.append("App: " + str(e))
        AUTO["geprueft"] = time.strftime("%Y-%m-%d %H:%M")
        AUTO["fehler"] = "; ".join(fehler) or None
        time.sleep(AUTO["alle_h"] * 3600)


# ---------------------------------------------------------------- Live-Meldungen

_hoerer = set()
_hoerer_lock = threading.Lock()


def melden(ev):
    if ev.get("typ") == "liste":
        BFM_NEU.set()  # Lager geändert → Filament Manager in Bambu Studio nachziehen (falls eingeschaltet)
    with _hoerer_lock:
        for q in list(_hoerer):
            try:
                q.put_nowait(ev)
            except queue.Full:
                pass


# ---------------------------------------------------------------- Helfer fürs Lager
# Listen: Lager (Sorten) und Verbrauch; Fach-Entitäten der AMS-Einheiten
ENT, META = "todo.filament", "todo.filament_verbrauch"


def _desc(it):
    try:
        d = json.loads(it.get("description") or "{}")
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _zahl(x, std=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return std


FACH_RE = re.compile(r"_(?:ams_(\d+)_slot_(\d+)(?:_\d+)?|externalspool(\d*)_externe_spule)$")
