"""AnyWatch – Spulenverwaltung.

- Inventar aller Spulen (im Drucker und im Lager) mit Restmenge, Preis, Hersteller, Farbe.
- Einwiegen: Bruttogewicht minus Leerspulengewicht (SpoolmanDB oder selbst gewogen).
- Erkennt neu eingelegte Spulen in den Drucker-Slots und fragt nach der Zuordnung.
- Zieht nach jedem Druck den Verbrauch von der/den benutzten Spule(n) ab.
Gespeichert in ~/.anywatch_spools.json – bei mehreren Druckern (Profile, ab 1.10) ein GEMEINSAMES Lager für alle
AnyWatch-Instanzen: jede Spule merkt sich, in welchem Drucker (printer = Profilname, "" = Standard) und Slot sie steckt.
Mehrere Prozesse schreiben dieselbe Datei → jede Änderung läuft unter einer Datei-Sperre und liest vorher den neuesten Stand.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import threading
import time
import uuid

SPOOLS_PATH = os.path.expanduser("~/.anywatch_spools.json")

try:
    import fcntl   # macOS/Linux: Sperre zwischen mehreren AnyWatch-Prozessen
except ImportError:  # Windows
    fcntl = None
try:
    import msvcrt  # Windows: Sperre über msvcrt.locking (ab 2.9)
except ImportError:
    msvcrt = None


def _lock_file(fh):
    """Datei-Sperre über Prozesse hinweg (macOS/Linux: flock, Windows: msvcrt.locking auf Byte 0)."""
    if fcntl is not None:
        fcntl.flock(fh, fcntl.LOCK_EX)
    elif msvcrt is not None:
        fh.seek(0)
        for _ in range(30):                      # LK_LOCK wartet selbst ~10 s; insgesamt höchstens ~5 min
            try:
                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
                return
            except OSError:
                continue
        raise OSError("Sperre nicht bekommen")


def _unlock_file(fh):
    if fcntl is not None:
        fcntl.flock(fh, fcntl.LOCK_UN)
    elif msvcrt is not None:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "spooldb.json")
LOW_GRAMS = 100

# Selbst gemessene Leergewichte (frisch geöffnete 1-kg-Spule brutto minus 1000 g), haben Vorrang vor SpoolmanDB.
# Schlüssel: "hersteller|spulenart" (klein). Gilt auch bei unbekannter Spulenart.
MEASURED_EMPTY = {
    "sunlu|plastic": 188.0,      # leere Spule gewogen 11.11.2026 (vorher 173 g aus brutto 1173 g geschätzt)
    "jayo|plastic": 188.0,       # gleiche Spule wie Sunlu (nachgewogen; Datenbank: 120 g)
    "anycubic|plastic": 210.0,   # leere Originalspule gewogen 25.10.2026 (vorher 218 g aus brutto 1218 g geschätzt)
}
MEASURED_TAG = "measured-2026-11-11"   # neue Kennung → Umrechnung läuft beim Update einmal erneut (Sunlu 173 → 188, JAYO → 188 g)


def _f(v, default=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _close(a, b, tol=60) -> bool:
    """Farben fast gleich? Der S1 rastet gesendete Farben auf seine Palette ein (#ffffff → 239,240,241) – ab 2.5.3."""
    try:
        a, b = str(a or "").lstrip("#"), str(b or "").lstrip("#")
        va = [int(a[i:i + 2], 16) for i in (0, 2, 4)]
        vb = [int(b[i:i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        return False
    return sum((x - y) ** 2 for x, y in zip(va, vb)) ** .5 <= tol


def _hex(rgb):
    if isinstance(rgb, (list, tuple)) and len(rgb) >= 3:
        return "#%02x%02x%02x" % tuple(max(0, min(255, int(c))) for c in rgb[:3])
    return None


SUBTYPE_KEYS = ("standard", "plus", "matte", "silk", "galaxy", "wood", "marble", "highspeed", "glow", "translucent", "clear",
                "metal", "se", "cf", "ace", "hf")      # ab 2.5 alle Sorten aus aw_filaments.json


def _sub(v) -> str:
    """Filament-Untertyp (ab 2.4) – leer = nicht gesetzt (wird dann aus dem Materialnamen abgeleitet)."""
    v = str(v or "").strip().lower().replace(" ", "")
    return v if v in SUBTYPE_KEYS else ""


def _norm_mat(s):
    return "".join(ch for ch in (s or "").split(" ")[0].upper() if ch.isalnum() or ch == "+")


# ---------------------------------------------------------------- 2.10.9: gleiche Spulen = gleicher Farbcode
# ACE (Anycubic) und AMS (Bambu) vergleichen beim Filament-Backup nur Material + Farbcode, nicht den Farbnamen.
COLOR_TAG = "colors-aligned-2.10.9"


def _nk(v) -> str:
    """Vergleichsschlüssel: Groß-/Kleinschreibung und Leerzeichen egal."""
    return "".join(str(v or "").split()).lower()


def _eff_sub(s: dict) -> str:
    """Untertyp; nicht gesetzt → aus dem Materialnamen („PLA Matte“), sonst Standard."""
    sub = _sub(s.get("subtype"))
    if sub:
        return sub
    for w in str(s.get("material") or "").lower().replace("-", " ").split()[1:]:
        if _sub(w):
            return _sub(w)
    return "standard"


def group_key(s: dict):
    """Hersteller + Material + Untertyp + Farbname – None, wenn Hersteller oder Farbname fehlen."""
    if not _nk(s.get("color_name")) or not _nk(s.get("manufacturer")):
        return None
    return f"{_nk(s.get('manufacturer'))}|{_norm_mat(s.get('material'))}|{_eff_sub(s)}|{_nk(s.get('color_name'))}"


def _ncol(c) -> str:
    return "#" + str(c or "#cccccc").strip().lstrip("#").lower()[:6]


def _winner(members: list[dict]) -> str:
    """Farbcode, den die meisten Spulen der Gruppe haben; bei Gleichstand der der ältesten Spule."""
    cnt: dict[str, int] = {}
    for m in members:
        cnt[_ncol(m.get("color"))] = cnt.get(_ncol(m.get("color")), 0) + 1
    top = max(cnt.values())
    tied = {c for c, n in cnt.items() if n == top}
    oldest = min((m for m in members if _ncol(m.get("color")) in tied), key=lambda m: (m.get("created") or 0, m.get("id") or ""))
    return _ncol(oldest.get("color"))


def _label(s: dict) -> str:
    sub = _eff_sub(s)
    mat = str(s.get("material") or "")
    if sub != "standard" and sub not in mat.lower():
        mat = f"{mat} {sub.capitalize()}".strip()
    return " ".join(x for x in (s.get("manufacturer"), mat, s.get("color_name")) if x)


class SpoolDB:
    def __init__(self, path: str = DB_PATH):
        try:
            with open(path, "r", encoding="utf-8") as f:
                self.data = json.load(f).get("manufacturers", {})
        except (OSError, ValueError):
            self.data = {}

    def find_manufacturer(self, name: str):
        n = (name or "").strip().lower()
        for m in self.data:
            if m.lower() == n:
                return m
        return None

    def empty_options(self, manufacturer, material=None, spool_type=None, net=1000):
        """Alle passenden Leergewichte, häufigste zuerst: [(gramm, anzahl), …]"""
        m = self.find_manufacturer(manufacturer)
        if not m:
            return []
        opts = self.data[m]
        for cond in (lambda o: _norm_mat(o["material"]) == _norm_mat(material) and o["net"] == net and (not spool_type or o["type"] == spool_type),
                     lambda o: _norm_mat(o["material"]) == _norm_mat(material) and (not spool_type or o["type"] == spool_type),
                     lambda o: o["net"] == net and (not spool_type or o["type"] == spool_type),
                     lambda o: _norm_mat(o["material"]) == _norm_mat(material),
                     lambda o: True):
            hits = [o for o in opts if cond(o)]
            if hits:
                cnt = {}
                for o in hits:
                    cnt[o["empty"]] = cnt.get(o["empty"], 0) + o.get("n", 1)
                return sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))
        return []

    def empty_weight(self, manufacturer, material=None, spool_type=None, net=1000):
        opts = self.empty_options(manufacturer, material, spool_type, net)
        return opts[0][0] if opts else None


class SpoolStore:
    def __init__(self, path: str = SPOOLS_PATH, persist: bool = True, printer: str = ""):
        self.path = path
        self.persist = persist
        self.printer = printer or ""               # Profilname dieses AnyWatch ("" = Standard-Drucker)
        self.lock = threading.RLock()
        self._depth = 0
        self._lockfh = None
        self._stamp = None
        self.db = SpoolDB()
        self.spools: list[dict] = []
        self.own_empty: dict[str, float] = {}     # "hersteller|typ" -> selbst gewogenes Leergewicht
        self.slot_seen: dict[str, str] = {}        # Slot -> Signatur des zuletzt gesehenen Inhalts
        self.pending: list[dict] = []              # erkannte neue Spulen, die noch zugeordnet werden wollen
        self.recent_out: dict[str, tuple] = {}     # 2.6.3: Slot -> (Spulen-ID, Zeit), als der Slot „leer“ meldete
        self.migrations: list[str] = []            # bereits ausgeführte Datenkorrekturen
        self.resync: list[str] = []                # 2.10.9: Spulen-IDs, deren Farbe noch an den Drucker-Slot muss
        self.last_group_change: list[str] = []     # 2.10.9: Meldung nach add/update (Farbe von gleichen Spulen)
        self._load()

    # ---------------------------------------------------------------- Persistenz
    def _file_stamp(self):
        try:
            st = os.stat(self.path)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def _refresh(self):
        """Hat ein anderer AnyWatch-Prozess (zweiter Drucker) die Datei geändert? Dann neu einlesen."""
        if self.persist and self._file_stamp() != self._stamp:
            self._load()

    @contextlib.contextmanager
    def _tx(self):
        """Änderung: Thread-Sperre + Datei-Sperre (über Prozesse hinweg) + vorher neuesten Stand lesen."""
        with self.lock:
            outer = self._depth == 0
            if outer and self.persist and (fcntl is not None or msvcrt is not None):
                try:
                    self._lockfh = open(self.path + ".lock", "a+")
                    _lock_file(self._lockfh)
                except OSError:
                    self._lockfh = None
            self._depth += 1
            try:
                if outer and self.persist:
                    self._load()          # unter der Sperre immer frisch lesen (kleine Datei, sicher auch bei grober mtime)
                yield
            finally:
                self._depth -= 1
                if outer and self._lockfh is not None:
                    try:
                        _unlock_file(self._lockfh)
                        self._lockfh.close()
                    except OSError:
                        pass
                    self._lockfh = None

    def _mine(self, s) -> bool:
        return (s.get("printer") or "") == self.printer

    def _load(self):
        if not self.persist:
            return
        try:
            stamp = self._file_stamp()
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            self._stamp = stamp
            self.spools = [s for s in d.get("spools", []) if isinstance(s, dict)]
            self.own_empty = dict(d.get("own_empty", {}))
            self.slot_seen = dict(d.get("slot_seen", {}))
            self.pending = [p for p in d.get("pending", []) if str(p.get("type") or "").strip()]   # 2.7.3: Zwischenstände ohne Material weg
            self.migrations = list(d.get("migrations", []))
            self.resync = [x for x in d.get("resync", []) if isinstance(x, str)]
        except (OSError, ValueError):
            pass

    def _save(self):
        if not self.persist:
            return
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"spools": self.spools, "own_empty": self.own_empty, "slot_seen": self.slot_seen,
                           "pending": self.pending, "migrations": self.migrations, "resync": self.resync}, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
            self._stamp = self._file_stamp()
        except OSError:
            pass

    # ---------------------------------------------------------------- Hilfen
    def empty_weight_for(self, manufacturer, material=None, spool_type=None, net=1000):
        key = f"{(manufacturer or '').strip().lower()}|{spool_type or ''}"
        if key in self.own_empty:
            return self.own_empty[key], "selbst gewogen"
        key2 = f"{(manufacturer or '').strip().lower()}|"
        if key2 in self.own_empty:
            return self.own_empty[key2], "selbst gewogen"
        mw = self.measured_for(manufacturer, spool_type)
        if mw is not None:
            return mw, "gemessen"
        w = self.db.empty_weight(manufacturer, material, spool_type, net)
        return (w, "Datenbank") if w is not None else (None, None)

    @staticmethod
    def measured_for(manufacturer, spool_type):
        m = (manufacturer or "").strip().lower()
        if spool_type:
            return MEASURED_EMPTY.get(f"{m}|{spool_type}")
        return MEASURED_EMPTY.get(f"{m}|plastic")

    def apply_measured(self) -> list[str]:
        """Einmalig: bestehende Spulen auf die gemessenen Leergewichte umstellen.
        Eingewogene Spulen: Restmenge um die Differenz verschieben. Als voll angelegte: nur Leergewicht ersetzen."""
        changes = []
        with self._tx():
            if MEASURED_TAG in self.migrations:
                return changes
            for sp in self.spools:
                if sp.get("archived"):
                    continue
                m = (sp.get("manufacturer") or "").strip().lower()
                if f"{m}|{sp.get('spool_type') or ''}" in self.own_empty or f"{m}|" in self.own_empty:
                    continue
                new = self.measured_for(sp.get("manufacturer"), sp.get("spool_type"))
                old = _f(sp.get("empty_weight"))
                if new is None or old == new:
                    continue
                net = _f(sp.get("net"), 1000) or 1000
                rem = _f(sp.get("remaining"), net)
                weighed = bool(sp.get("weighed"))   # 2.7.9: nur echt eingewogene Spulen; voll angelegte/von Hand korrigierte behalten ihren Rest
                name = " ".join(x for x in (sp.get("manufacturer"), sp.get("material"), sp.get("color_name")) if x)
                if weighed and old is not None:
                    new_rem = round(max(0.0, rem - (new - old)), 1)
                    changes.append(f"{name}: Leergewicht {old:.0f} → {new:.0f} g, Rest {rem:.0f} → {new_rem:.0f} g")
                    sp["remaining"] = new_rem
                else:
                    changes.append(f"{name}: Leergewicht {old:.0f} → {new:.0f} g" if old is not None else f"{name}: Leergewicht {new:.0f} g")
                sp["empty_weight"] = new
            self.migrations.append(MEASURED_TAG)
            self._save()
        return changes

    def empty_alternatives(self, manufacturer, material=None, spool_type=None, net=1000):
        key = f"{(manufacturer or '').strip().lower()}|{spool_type or ''}"
        if key in self.own_empty or f"{(manufacturer or '').strip().lower()}|" in self.own_empty:
            return []
        if self.measured_for(manufacturer, spool_type) is not None:
            return []
        return [g for g, _ in self.db.empty_options(manufacturer, material, spool_type, net)]

    def _get(self, sid):
        return next((s for s in self.spools if s["id"] == sid), None)

    def by_slot(self, slot):
        with self.lock:
            if self._depth == 0:
                self._refresh()
            return next((s for s in self.spools if s.get("slot") == slot and self._mine(s) and not s.get("archived")), None)

    # ---------------------------------------------------------------- Bearbeitung
    def add(self, d: dict) -> dict:
        with self._tx():
            net = _f(d.get("net"), 1000) or 1000
            empty = _f(d.get("empty_weight"))
            if empty is None:
                empty, _ = self.empty_weight_for(d.get("manufacturer"), d.get("material"), d.get("spool_type"), int(net))
            gross = _f(d.get("gross"))
            remaining = _f(d.get("remaining"))
            if gross is not None and empty is not None:
                remaining = max(0.0, gross - empty)
            if remaining is None:
                remaining = net
            s = {
                "id": uuid.uuid4().hex[:10], "manufacturer": (d.get("manufacturer") or "").strip(),
                "material": (d.get("material") or "").strip(), "color": d.get("color") or "#cccccc",
                "color_name": (d.get("color_name") or "").strip(), "sku": d.get("sku") or "",
                "subtype": _sub(d.get("subtype")),
                "spool_type": d.get("spool_type") or "", "net": net, "empty_weight": empty,
                "remaining": round(remaining, 1), "price": _f(d.get("price")),
                "slot": d.get("slot") if d.get("slot") in range(16) else None,
                "created": int(time.time()), "last_used": None, "used_total": 0.0, "archived": False,
            }
            if gross is not None and empty is not None:
                s["weighed"] = int(time.time())
            self.last_group_change = []
            grp = self._group(s)
            if grp:                       # 2.10.9: gleiche Spule schon im Lager → deren Farbcode übernehmen
                win = _winner(grp)
                if _ncol(s["color"]) != win:
                    self.last_group_change = [f"{_label(s)}: Farbcode {win} von {len(grp)} gleichen Spule{'n' if len(grp) > 1 else ''} übernommen"]
                s["color"] = win
            if s["slot"] is not None:
                s["printer"] = self.printer
                for o in self.spools:
                    if o.get("slot") == s["slot"] and self._mine(o):
                        o["slot"] = None
            self.spools.append(s)
            if s["slot"] is not None:
                self._drop_pending(s["slot"])
            self._save()
            return s

    def update(self, sid, d: dict):
        with self._tx():
            s = self._get(sid)
            if not s:
                raise ValueError("Spule nicht gefunden")
            key0, col0 = group_key(s), _ncol(s.get("color"))
            for k in ("manufacturer", "material", "color", "color_name", "spool_type", "sku"):
                if k in d:
                    s[k] = (d[k] or "").strip() if isinstance(d[k], str) else d[k]
            if "subtype" in d:
                s["subtype"] = _sub(d["subtype"])
            for k in ("net", "empty_weight", "price", "remaining"):
                if k in d and d[k] not in (None, ""):
                    s[k] = _f(d[k], s.get(k))
            if "remaining" in d and d["remaining"] not in (None, "") and d.get("weighed_now"):
                s["weighed"] = int(time.time())
                s.pop("weigh_due", None)
            if "slot" in d and not (d["slot"] is None and s.get("slot") is not None and not self._mine(s)):
                self._assign_locked(s, d["slot"])    # Spule im anderen Drucker bleibt dort, wenn hier nur bearbeitet
            if (s.get("remaining") or 0) >= LOW_GRAMS:
                s.pop("low_ack", None)
            # 2.10.9: Farbcode innerhalb gleicher Spulen einheitlich halten
            self.last_group_change = []
            grp = self._group(s)
            if grp and not s.get("archived"):
                if _ncol(s.get("color")) != col0 and "color" in d and group_key(s) == key0:
                    # Farbe bewusst geändert → für alle gleichen Spulen übernehmen (sonst greift das Backup nicht)
                    ch = self._set_color(grp, _ncol(s["color"]))
                    if ch:
                        self.last_group_change = [f"{_label(s)}: neuer Farbcode {_ncol(s['color'])} auch für {len(ch)} gleiche Spule{'n' if len(ch) > 1 else ''} übernommen"]
                elif group_key(s) != key0 or _ncol(s.get("color")) != _winner(grp):
                    win = _winner(grp)      # jetzt gleich benannt wie vorhandene Spulen → deren Farbcode
                    if _ncol(s.get("color")) != win:
                        self.last_group_change = [f"{_label(s)}: Farbcode {win} von den gleichen Spulen übernommen"]
                        s["color"] = win
            self._save()
            return s

    # ---------------------------------------------------------------- 2.10.9: Farbcodes gleicher Spulen
    def _group(self, s: dict) -> list[dict]:
        """Andere (nicht archivierte) Spulen mit gleichem Hersteller/Material/Untertyp/Farbnamen."""
        k = group_key(s)
        if not k:
            return []
        return [o for o in self.spools if o is not s and o.get("id") != s.get("id") and not o.get("archived") and group_key(o) == k]

    def _set_color(self, members: list[dict], color: str) -> list[dict]:
        """Farbcode setzen; Spulen in einem Drucker-Slot zum Nachsenden vormerken. → geänderte Spulen"""
        ch = []
        for m in members:
            if _ncol(m.get("color")) != color:
                m["color"] = color
                ch.append(m)
                if m.get("slot") is not None and m["id"] not in self.resync:
                    self.resync.append(m["id"])
        return ch

    def plan_alignment(self) -> list[dict]:
        """Gruppen mit unterschiedlichen Farbcodes → [{"label", "color", "spools": [...], "change": n}]"""
        groups: dict[str, list[dict]] = {}
        for sp in self.spools:
            k = None if sp.get("archived") else group_key(sp)
            if k:
                groups.setdefault(k, []).append(sp)
        out = []
        for k, mem in groups.items():
            if len(mem) < 2 or len({_ncol(m.get("color")) for m in mem}) < 2:
                continue
            win = _winner(mem)
            out.append({"key": k, "label": _label(mem[0]), "color": win, "spools": mem,
                        "change": sum(1 for m in mem if _ncol(m.get("color")) != win)})
        return out

    def migrate_colors(self, backup_root: str) -> dict | None:
        """Einmalig (erster Start mit 2.10.9): vorher Sicherung, dann alle Gruppen angleichen.
        → None (schon erledigt) oder {"spools": n, "groups": g, "lines": [...], "backup": Ordner}"""
        with self._tx():
            if COLOR_TAG in self.migrations:
                return None
            plan = self.plan_alignment()
            res = {"spools": 0, "groups": 0, "lines": [], "backup": None}
            if plan and self.persist and os.path.isfile(self.path):
                bdir = os.path.join(backup_root, time.strftime("%Y-%m-%d %H-%M") + " vor Farbangleich")
                os.makedirs(bdir, exist_ok=True)
                shutil.copy2(self.path, os.path.join(bdir, os.path.basename(self.path).lstrip(".")))
                with open(os.path.join(bdir, "LIESMICH.txt"), "w", encoding="utf-8") as f:
                    f.write("AnyWatch 2.10.9 – Sicherung des Spulenlagers vor dem Angleichen der Farbcodes gleicher Spulen.\n\n"
                            "Zurückholen: AnyWatch beenden, die Datei als ~/" + os.path.basename(self.path) +
                            " (mit Punkt vorne) zurückkopieren, AnyWatch starten.\n")
                res["backup"] = bdir
            for g in plan:
                ch = self._set_color(g["spools"], g["color"])
                if ch:
                    res["spools"] += len(ch)
                    res["groups"] += 1
                    res["lines"].append(f"{g['label']}: {len(ch)} von {len(g['spools'])} Spulen → {g['color']}")
            self.migrations.append(COLOR_TAG)
            self._save()
            return res

    def resync_mine(self) -> list[dict]:
        """Vorgemerkte Spulen, die in einem Slot DIESES Druckers stecken."""
        with self.lock:
            if self._depth == 0:
                self._refresh()
            ids = set(self.resync)
            return [dict(s) for s in self.spools if s["id"] in ids and s.get("slot") is not None and self._mine(s)]

    def resync_done(self, sids):
        with self._tx():
            gone = set(sids)
            # erledigt, oder Spule steckt in keinem Slot mehr (wird beim nächsten Zuordnen ohnehin gesendet)
            self.resync = [x for x in self.resync if x not in gone and (self._get(x) or {}).get("slot") is not None]
            self._save()

    def color_conflicts(self, slots: list[dict]) -> list[tuple]:
        """2.10.9: zwei Slots dieses Druckers mit gleicher Spule, aber unterschiedlichem Farbcode am Drucker.
        slots aus build_view. → [(label, [Slot-Indizes])]"""
        with self.lock:
            bound = {s["slot"]: s for s in self.spools if s.get("slot") is not None and self._mine(s) and not s.get("archived")}
        groups: dict[str, list] = {}
        for sl in slots:
            sp = bound.get(sl["n"] - 1)
            k = group_key(sp) if sp and not sl.get("empty") else None
            if k and sl.get("rgb"):
                groups.setdefault(k, []).append((sl["n"] - 1, tuple(sl["rgb"][:3]), sp))
        return [(_label(v[0][2]), sorted(x[0] for x in v)) for v in groups.values()
                if len(v) > 1 and len({x[1] for x in v}) > 1]

    def weigh(self, sid, gross, empty=None):
        with self._tx():
            s = self._get(sid)
            if not s:
                raise ValueError("Spule nicht gefunden")
            gross = _f(gross)
            if gross is None or gross <= 0:
                raise ValueError("Bitte Bruttogewicht in Gramm angeben")
            e = _f(empty, s.get("empty_weight"))
            if e is None:
                e, _ = self.empty_weight_for(s["manufacturer"], s["material"], s.get("spool_type"), int(s.get("net") or 1000))
            if e is None:
                raise ValueError("Leergewicht unbekannt – bitte eintragen")
            s["empty_weight"] = e
            s["remaining"] = round(max(0.0, gross - e), 1)
            s["weighed"] = int(time.time())
            s.pop("weigh_due", None)            # 3.0: Hinweis „bitte wiegen“ erledigt
            if s["remaining"] >= LOW_GRAMS:
                s.pop("low_ack", None)
            self._save()
            return s

    def mark_weigh(self, sid=None, opened_only=True) -> int:
        """3.0: Spule(n) auf „bitte wiegen“ setzen – eine (sid) oder alle angebrochenen."""
        n = 0
        with self._tx():
            for s in self.spools:
                if s.get("archived") or (sid and s["id"] != sid):
                    continue
                net = _f(s.get("net"), 1000) or 1000
                if opened_only and (_f(s.get("remaining"), net) or 0) >= net - 5:
                    continue
                if not s.get("weigh_due"):
                    s["weigh_due"] = int(time.time())
                    n += 1
            self._save()
        return n

    def set_own_empty(self, manufacturer, spool_type, grams):
        g = _f(grams)
        if not g or g <= 0 or g > 1000:
            raise ValueError("Leergewicht unplausibel")
        with self._tx():
            self.own_empty[f"{(manufacturer or '').strip().lower()}|{spool_type or ''}"] = g
            self._save()

    def assign(self, sid, slot):
        with self._tx():
            s = self._get(sid)
            if not s:
                raise ValueError("Spule nicht gefunden")
            self._assign_locked(s, slot)
            pe = next((p for p in self.pending if p.get("slot") == slot and self._mine(p)), None)
            # 2.7.10: Zuordnung von Hand gilt – Chip-Kennung, die der Slot gerade meldet, IMMER übernehmen. Vorher nur, wenn die
            # Spule noch keine hatte: stand eine alte (andere Spule / frühere Fehlzuordnung) drin, löste der nächste Chip-Bericht
            # die Zuordnung sofort wieder („Neue Spule erkannt“ in Dauerschleife, Kobra X 11.11.)
            cur = self.slot_seen.get(f"{self.printer}:{slot}" if self.printer else str(slot)) if slot in range(16) else None
            sku_now = (pe or {}).get("sku") or (cur.split("|")[0] if cur and cur != "empty" else "")
            if sku_now and sku_now != "None":
                s["sku"] = sku_now
            self._drop_pending(slot)
            self._save()

    def release_printer(self, printer: str) -> int:
        """2.10.7: Drucker entfernt – seine Spulen zurück ins Lager, offene Zuordnungen und Slot-Merker verwerfen."""
        printer = printer or ""
        n = 0
        with self._tx():
            for s in self.spools:
                if (s.get("printer") or "") == printer and s.get("slot") is not None:
                    s["slot"] = None
                    s.pop("printer", None)
                    n += 1
            self.pending = [p for p in self.pending if (p.get("printer") or "") != printer]
            pre = f"{printer}:"
            self.slot_seen = {k: v for k, v in self.slot_seen.items()
                              if not (k.startswith(pre) if printer else ":" not in k)}
            self._save()
        return n

    def _drop_pending(self, slot):
        self.pending = [p for p in self.pending if not (p.get("slot") == slot and self._mine(p))]

    def _assign_locked(self, s, slot):
        slot = slot if slot in range(16) or slot in (254, 255) else None      # 2.10.15: 254/255 = externer Halter (Bambu)
        if slot is not None:
            for o in self.spools:
                if o is not s and o.get("slot") == slot and self._mine(o):
                    o["slot"] = None
            s["printer"] = self.printer      # steckt jetzt in DIESEM Drucker (auch wenn sie vorher im anderen war)
        else:
            s.pop("printer", None)          # Lager
        s["slot"] = slot

    def undo_booking(self, sid: str, bid: str) -> float:
        """Eine Buchung zurücknehmen: Gramm wieder gutschreiben."""
        with self._tx():
            s = self._get(sid)
            if not s:
                raise ValueError("Spule nicht gefunden")
            b = next((x for x in s.get("log", []) if x.get("id") == bid), None)
            if not b or b.get("undone"):
                raise ValueError("Buchung nicht gefunden oder schon zurückgenommen")
            g = float(b.get("g") or 0)
            s["remaining"] = round(min(float(s.get("net") or 1000) * 1.05, (s.get("remaining") or 0) + g), 1)
            s["used_total"] = round(max(0.0, (s.get("used_total") or 0) - g), 1)
            b["undone"] = int(time.time())
            if s["remaining"] >= LOW_GRAMS:
                s.pop("low_ack", None)
            self._save()
            return g

    def undo_entry(self, entry_id: str) -> list[str]:
        """Alle Buchungen zu einem Verlaufseintrag zurücknehmen (beim Löschen des Eintrags)."""
        done = []
        with self._tx():
            pairs = [(s["id"], b["id"]) for s in self.spools for b in s.get("log", [])
                     if b.get("entry") == entry_id and not b.get("undone")]
        for sid, bid in pairs:
            g = self.undo_booking(sid, bid)
            done.append(f"{round(g)} g")
        return done

    def delete(self, sid):
        with self._tx():
            self.spools = [s for s in self.spools if s["id"] != sid]
            self._save()

    def archive(self, sid, on: bool = True):
        """3.5.6: leere Spule ins Archiv statt löschen – Verbrauch, Preis und Chip-ID bleiben erhalten."""
        with self._tx():
            s = self._get(sid)
            if not s:
                raise ValueError("Spule nicht gefunden")
            s["archived"] = bool(on)
            if on:
                s["archived_at"] = int(time.time())
                s["slot"] = None
                s.pop("printer", None)
            else:
                s.pop("archived_at", None)
            self._save()

    def ack_low(self, sid):
        """Hinweis „fast leer“ für diese Spule ausblenden (bis sie wieder über LOW_GRAMS liegt)."""
        with self._tx():
            s = self._get(sid)
            if not s:
                raise ValueError("Spule nicht gefunden")
            s["low_ack"] = True
            self._save()

    def dismiss(self, slot):
        with self._tx():
            self._drop_pending(slot)
            self._save()

    # ---------------------------------------------------------------- Slot-Beobachtung
    def expect_slot(self, slot: int, sig: str):
        """AnyWatch hat Material/Farbe selbst an den Drucker geschickt → diese Änderung nicht als neue Spule werten."""
        with self._tx():
            if not hasattr(self, "expected"):
                self.expected = {}
            self.expected[str(slot)] = (sig, time.time())

    @staticmethod
    def _same_spool(s: dict, sl: dict) -> bool:
        """Meldet der Slot noch diese Spule? Gleiche RFID-SKU → ja; andere SKU → nein; sonst Material gleich + Farbe nah."""
        sku_s, sku_l = str(s.get("sku") or "").strip(), str(sl.get("sku") or "").strip()
        if sku_s and sku_l:
            return sku_s == sku_l
        if _norm_mat(s.get("material")) != _norm_mat(sl.get("type")) or not _hex(sl.get("rgb")):
            return False
        if sku_l:
            # Chip gelesen (z. B. nach Druckende: Farbe kommt dann vom Chip statt von AnyWatch, Beige 212/185/150 statt der
            # Lagerfarbe) – Chips haben nur Anycubic-Spulen: gleiche Spule, wenn die zugeordnete eine Anycubic gleichen Materials ist
            tol = 100 if "anycubic" in str(s.get("manufacturer") or "").lower() else 60
            return _close(s.get("color"), _hex(sl.get("rgb")), tol)
        return _close(s.get("color"), _hex(sl.get("rgb")))

    def observe_slots(self, slots: list[dict]):
        """slots aus build_view (n, empty, type, rgb, brand, sku). Erkennt Wechsel."""
        changed = False
        with self._tx():
            for sl in slots:
                idx = sl["n"] - 1
                key = f"{self.printer}:{idx}" if self.printer else str(idx)   # je Drucker getrennt
                if sl.get("empty"):
                    sig = "empty"
                elif not str(sl.get("type") or "").strip():
                    # 2.7.3: Zwischenstand ohne Material (ACE liest beim Spulenwechsel alle Slots neu, meldet kurz
                    # Typ „“ / Farbe schwarz) → ignorieren: Zuordnung bleibt, keine „Neue Spule erkannt“-Meldung
                    continue
                else:
                    sig = f"{sl.get('sku')}|{sl.get('type')}|{_hex(sl.get('rgb'))}"
                prev = self.slot_seen.get(key)
                if prev == sig:
                    continue
                self.slot_seen[key] = sig
                changed = True
                exp = getattr(self, "expected", {}).get(str(idx))
                if exp and time.time() - exp[1] < 120 and sig != "empty" and (exp[0] == sig or (
                        exp[0].split("|")[1:2] == sig.split("|")[1:2] and _close(exp[0].split("|")[-1], sig.split("|")[-1]))):
                    self.expected.pop(str(idx), None)
                    continue                       # eigene Änderung aus AnyWatch (Farbe evtl. vom Drucker eingerastet)
                bound = self.by_slot(idx)
                if sig == "empty":
                    if bound:
                        bound["slot"] = None        # Spule wurde entnommen → ins (gemeinsame) Lager
                        bound.pop("printer", None)
                        self.recent_out[key] = (bound["id"], time.time())
                    self._drop_pending(idx)
                    continue
                # 2.6.3: Slot war kurz „leer“ (S1 nach Druckende/Zurückziehen) und meldet wieder dieselbe Spule
                # → stillschweigend wieder zuordnen statt „Neue Spule erkannt“
                ro = self.recent_out.pop(key, None)
                if not bound and ro and time.time() - ro[1] < 1800:
                    cand = self._get(ro[0])
                    if cand and cand.get("slot") is None and not cand.get("archived") and self._same_spool(cand, sl):
                        self._assign_locked(cand, idx)
                        self._drop_pending(idx)
                        continue
                if prev is None and bound:
                    continue                       # erster Lauf, Zuordnung besteht schon
                if bound and self._same_spool(bound, sl):
                    if sl.get("sku") and not bound.get("sku"):
                        bound["sku"] = sl["sku"]           # Chip-Kennung merken → ab jetzt eindeutig
                    continue                       # gleiche Spule (Farbe ± Palette des Druckers, oder gleiche RFID-SKU)
                if bound:
                    bound["slot"] = None
                    bound.pop("printer", None)
                    self.recent_out[key] = (bound["id"], time.time())   # 2.7.3: kommt sie zurück → still wieder zuordnen
                self._drop_pending(idx)
                self.pending.append({"slot": idx, "printer": self.printer, "type": sl.get("type") or "", "color": _hex(sl.get("rgb")) or "#cccccc",
                                     "brand": sl.get("brand") or "", "sku": sl.get("sku") or "", "t": int(time.time())})
            if changed:
                self._save()

    # ---------------------------------------------------------------- Verbrauch
    def uncertainty(self, s: dict) -> dict:
        """Wie genau ist der Rest? Seit dem letzten Wiegen gebuchte Menge → ± Gramm (Buchungen sind Schätzungen:
        Spülen, Fehlstarts, Slicer-Abweichung)."""
        w = s.get("weighed")
        since = sum(_f(l.get("g"), 0) or 0 for l in (s.get("log") or []) if not w or (l.get("t") or 0) > w)
        base = 4.0 if w else 20.0          # nie gewogen: Herstellerangabe ±20 g
        return {"unc": round(base + 0.06 * since), "weighed": w or None, "since": round(since)}

    def consume(self, split: dict, by_id: bool = False, label: str = "", entry_id: str = "") -> dict:
        """split: {slot_index: gramm} (oder {spulen_id: gramm} mit by_id). Gibt {"cost": €, "spools": [...]} zurück.
        Jede Buchung landet im Buchungsprotokoll der Spule (s["log"]) und lässt sich dort rückgängig machen."""
        out = {"cost": 0.0, "known": True, "spools": []}
        with self._tx():
            for slot, grams in split.items():
                grams = _f(grams, 0) or 0
                if grams <= 0:
                    continue
                s = self._get(slot) if by_id else self.by_slot(int(slot))
                if not s:
                    out["known"] = False
                    continue
                s["remaining"] = round(max(0.0, (s.get("remaining") or 0) - grams), 1)
                s["used_total"] = round((s.get("used_total") or 0) + grams, 1)
                s["last_used"] = int(time.time())
                log_ = s.setdefault("log", [])
                log_.append({"id": uuid.uuid4().hex[:8], "t": int(time.time()), "g": round(grams, 1),
                             "what": label or "Druck", "entry": entry_id})
                del log_[:-50]
                if s.get("price") and s.get("net"):
                    out["cost"] += grams / s["net"] * s["price"]
                else:
                    out["known"] = False
                out["spools"].append({"id": s["id"], "grams": round(grams, 1), "remaining": s["remaining"],
                                      "color": s.get("color"), "material": s.get("material"), "slot": s.get("slot"),
                                      "low": s["remaining"] < LOW_GRAMS,
                                      "label": f"{s['manufacturer']} {s['material']} {s.get('color_name') or ''}".strip()})
            self._save()
        out["cost"] = round(out["cost"], 2)
        return out

    # ---------------------------------------------------------------- Ausgabe
    def snapshot(self) -> dict:
        with self._tx():
            spools = [dict(s) for s in self.spools if not s.get("archived")]
            pending = [p for p in self.pending if self._mine(p)]
        for s in spools:
            if s.get("slot") is not None and not self._mine(s):
                s["elsewhere"] = {"printer": s.get("printer") or "", "slot": s["slot"]}   # steckt im anderen Drucker
                s["slot"] = None
            s["percent"] = round(100 * (s.get("remaining") or 0) / (s.get("net") or 1000))
            s["low"] = (s.get("remaining") or 0) < LOW_GRAMS
            s["low_ack"] = bool(s.get("low_ack")) and s["low"]
            s["price_per_kg"] = round(s["price"] / s["net"] * 1000, 2) if s.get("price") and s.get("net") else None
        spools.sort(key=lambda s: (s.get("slot") is None, s.get("slot") if s.get("slot") is not None else 99,
                                   s.get("manufacturer", ""), s.get("material", "")))
        arch = sorted(({"id": s["id"], "manufacturer": s.get("manufacturer", ""), "material": s.get("material", ""),
                        "color": s.get("color") or "#cccccc", "color_name": s.get("color_name", ""), "rfid": bool(s.get("rfid")),
                        "used_total": round(s.get("used_total") or 0), "archived_at": s.get("archived_at") or 0}
                       for s in self.spools if s.get("archived")), key=lambda a: -a["archived_at"])
        return {"spools": spools, "pending": pending, "archived": arch[:100], "archived_n": len(arch)}

    def manufacturers(self) -> dict:
        return {m: sorted({(o["material"], o["net"], o["empty"], o["type"]) for o in opts})
                for m, opts in self.db.data.items()}
