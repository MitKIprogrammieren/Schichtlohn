"""Spoolmanager 3.2 – Tags: Bambu-RFID-Bibliothek (queengooborg/Bambu-Lab-RFID-Library) + Proxmark3.

Idee: Fremdspulen (Jayo, Sunlu …) bekommen einen geklonten Bambu-Chip. Das AMS meldet dann die Spulen-ID des
Originals (tray_uuid = Block 9 des Tags) – Spoolmanager ordnet über spool["rfid"] die echte Spule zu.

- Bibliothek: Ordner „Bambu-Lab-RFID-Library-main“ (Pfad in der Config „tag_lib“ oder automatisch gesucht).
  Aufbau: Kategorie / Material / Farbe / <UID>[ - 250g] / hf-mf-<UID>-dump.bin (+ -key.bin, -dump.json, .nfc).
  250-g-Musterspulen werden ausgelassen.
- Die beiden Chips einer Originalspule haben dieselbe tray_uuid → „Paar“ (für zwei Chips je Spule: einer pro Seite).
- Benutzt = tray_uuid hängt an einer Spule (rfid) oder steht im Tag-Protokoll (~/.filahub_tags.json).
- Schreiben: gesperrt, bis cfg["tag_write"] = true (erst nach erfolgreichem Test im Terminal freischalten).
"""
from __future__ import annotations

import base64
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request

TAGLOG_PATH = os.path.expanduser("~/.filahub_tags.json")
LIB_NAME = "Bambu-Lab-RFID-Library"

_lock = threading.Lock()
_index: dict = {"root": None, "tags": [], "t": 0, "err": ""}


# --------------------------------------------------------------------------- Bibliothek
def _ascii(b: bytes) -> str:
    return b.split(b"\x00")[0].decode("ascii", "ignore").strip()


def parse_bin(path: str) -> dict | None:
    try:
        with open(path, "rb") as f:
            d = f.read(1024)
    except OSError:
        return None
    if len(d) < 1024:
        return None
    blk = [d[i * 16:(i + 1) * 16] for i in range(64)]
    rgba = blk[5][:4]
    return {
        "uid": blk[0][:4].hex().upper(),
        "variant": _ascii(blk[1][:8]),
        "material": _ascii(blk[2]),             # z. B. PLA
        "material_name": _ascii(blk[4]),        # z. B. PLA Matte
        "color": "#%02X%02X%02X" % (rgba[0], rgba[1], rgba[2]),
        "nozzle_max": int.from_bytes(blk[6][8:10], "little"),
        "nozzle_min": int.from_bytes(blk[6][10:12], "little"),
        "tray_uuid": blk[9].hex().upper(),      # Spulen-ID – meldet das AMS als tray_uuid
    }


def find_library(cfg_path: str | None = None) -> str | None:
    """Konfigurierter Pfad, sonst in Schreibtisch/Dokumente/Downloads (bis 4 Ebenen) nach dem Ordner suchen."""
    def ok(p):
        return p and os.path.isdir(p) and os.path.isdir(os.path.join(p, "PLA"))
    if ok(cfg_path):
        return cfg_path
    home = os.path.expanduser("~")
    for base in ("Desktop", "Schreibtisch", "Documents", "Dokumente", "Downloads", ""):
        b = os.path.join(home, base)
        if not os.path.isdir(b):
            continue
        for depth in range(0, 4):
            pat = os.path.join(b, *(["*"] * depth), LIB_NAME + "*")
            for p in sorted(glob.glob(pat)):
                if ok(p):
                    return p
                inner = os.path.join(p, LIB_NAME + "-main")     # ZIP doppelt entpackt
                if ok(inner):
                    return inner
    return None


def scan(root: str) -> list[dict]:
    tags = []
    for dirpath, _dirs, files in os.walk(root):
        dump = [f for f in files if f.endswith("-dump.bin")]
        if not dump:
            continue
        rel = os.path.relpath(dirpath, root).split(os.sep)
        if len(rel) < 4:
            continue
        folder = rel[3]
        if "250g" in folder.replace(" ", "").lower():
            continue
        info = parse_bin(os.path.join(dirpath, dump[0]))
        if not info:
            continue
        key = [f for f in files if f.endswith("-key.bin")]
        info.update(cat=rel[0], type=rel[1], color_name=rel[2], dir=dirpath,
                    bin=os.path.join(dirpath, dump[0]), key=os.path.join(dirpath, key[0]) if key else None)
        tags.append(info)
    return tags


def index(cfg: dict, force: bool = False) -> dict:
    with _lock:
        root = find_library(cfg.get("tag_lib"))
        if not root:
            _index.update(root=None, tags=[], err="Bibliothek nicht gefunden")
            return _index
        if force or root != _index["root"] or not _index["tags"]:
            try:
                _index.update(root=root, tags=scan(root), t=time.time(), err="")
            except Exception as e:  # noqa: BLE001
                _index.update(root=root, tags=[], err=str(e))
        return _index


# --------------------------------------------------------------------------- Protokoll
def load_log() -> list[dict]:
    try:
        with open(TAGLOG_PATH, encoding="utf-8") as f:
            return json.load(f).get("log") or []
    except (OSError, ValueError):
        return []


def add_log(entry: dict) -> None:
    log = load_log()
    log.append({"t": int(time.time()), **entry})
    try:
        with open(TAGLOG_PATH, "w", encoding="utf-8") as f:
            json.dump({"log": log[-2000:]}, f, ensure_ascii=False, indent=1)
    except OSError:
        pass


def used_uuids(spools: list[dict]) -> set[str]:
    u = {str(s.get("rfid") or "").upper() for s in spools if s.get("rfid")}
    u |= {str(e.get("tray_uuid") or "").upper() for e in load_log() if e.get("tray_uuid")}
    u.discard("")
    return u


# --------------------------------------------------------------------------- Abfragen
def meta(cfg: dict) -> dict:
    ix = index(cfg)
    cats: dict = {}
    for t in ix["tags"]:
        cats.setdefault(t["cat"], {}).setdefault(t["type"], set()).add(t["color_name"])
    br = bridge_ping(cfg)
    return {"lib": ix["root"], "err": ix["err"], "total": len(ix["tags"]),
            "cats": {c: {ty: len(v) for ty, v in sorted(d.items())} for c, d in sorted(cats.items())},
            "pm3": bool(pm3_path()), "write": bool(cfg.get("tag_write")),
            "bridge": cfg.get("tag_bridge") or "", "bridge_ok": br.get("ok", False), "bridge_pm3": br.get("pm3", False),
            "bridge_host": br.get("host", "")}


def _spools_of(tags: list[dict]) -> dict[str, list[dict]]:
    by: dict[str, list[dict]] = {}
    for t in tags:
        by.setdefault(t["tray_uuid"], []).append(t)
    return by


def colors(cfg: dict, cat: str, typ: str, spools: list[dict], q: str = "") -> list[dict]:
    ix = index(cfg)
    used = used_uuids(spools)
    groups: dict[str, list[dict]] = {}
    for t in ix["tags"]:
        if (cat and t["cat"] != cat) or (typ and t["type"] != typ):
            continue
        if q and q.lower() not in f"{t['color_name']} {t['type']}".lower():
            continue
        groups.setdefault(f"{t['cat']}|{t['type']}|{t['color_name']}", []).append(t)
    out = []
    for k, ts in groups.items():
        sp = _spools_of(ts)
        free = [u for u in sp if u not in used]
        t0 = ts[0]
        out.append({"key": k, "cat": t0["cat"], "type": t0["type"], "color_name": t0["color_name"], "color": t0["color"],
                    "material": t0["material"], "material_name": t0["material_name"],
                    "nozzle": f"{t0['nozzle_min']}–{t0['nozzle_max']} °C" if t0["nozzle_max"] else "",
                    "spools": len(sp), "free": len(free), "pairs_free": sum(1 for u in free if len(sp[u]) >= 2)})
    out.sort(key=lambda x: (x["type"], x["color_name"]))
    return out


def pick(cfg: dict, key: str, spools: list[dict], want_pair: bool = True) -> dict:
    """Unbenutzte Originalspule dieser Farbe – bevorzugt ein Paar (zwei Chips, gleiche Spulen-ID)."""
    cat, typ, cn = (key.split("|") + ["", "", ""])[:3]
    ix = index(cfg)
    ts = [t for t in ix["tags"] if t["cat"] == cat and t["type"] == typ and t["color_name"] == cn]
    if not ts:
        raise ValueError("Farbe nicht in der Bibliothek")
    used = used_uuids(spools)
    by = _spools_of(ts)
    free = [u for u in by if u not in used]
    if not free:
        free = list(by)            # alle schon vergeben → doppelt verwenden (Hinweis im Ergebnis)
        reused = True
    else:
        reused = False
    if want_pair:
        free.sort(key=lambda u: -min(2, len(by[u])))
    u = free[0]
    chips = by[u][:2]
    t0 = chips[0]
    return {"tray_uuid": u, "reused": reused, "key": key, "cat": cat, "type": typ, "color_name": cn,
            "color": t0["color"], "material": t0["material"], "material_name": t0["material_name"],
            "chips": [{"uid": c["uid"], "bin": c["bin"], "key": c["key"]} for c in chips]}


# --------------------------------------------------------------------------- Proxmark3
def pm3_path() -> str | None:
    """Autostart (launchd) kennt Homebrew nicht im PATH → feste Orte mitprüfen."""
    return shutil.which("pm3") or next((p for p in ("/opt/homebrew/bin/pm3", "/usr/local/bin/pm3")
                                        if os.path.isfile(p) and os.access(p, os.X_OK)), None)


def run_pm3(cmd: str, timeout: int = 60) -> dict:
    exe = pm3_path()
    if not exe:
        return {"ok": False, "out": "pm3 nicht gefunden – Proxmark-Client per Homebrew installieren."}
    try:
        env = dict(os.environ)
        env["PATH"] = os.path.dirname(exe) + os.pathsep + env.get("PATH", "/usr/bin:/bin")   # pm3 ist ein Skript, ruft proxmark3 auf
        p = subprocess.run([exe, "-c", cmd], capture_output=True, text=True, timeout=timeout, env=env)
        out = (p.stdout or "") + (p.stderr or "")
        return {"ok": p.returncode == 0 and "[!!]" not in out, "out": out[-6000:]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "out": "Keine Antwort – Proxmark angeschlossen?"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "out": str(e)}


# --------------------------------------------------------------------------- 3.3: Chip-Brücke (Proxmark an einem anderen Mac)
_NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _bridge_url(cfg: dict, path: str) -> str | None:
    a = str(cfg.get("tag_bridge") or "").strip().rstrip("/")
    if not a:
        return None
    if not a.startswith("http"):
        a = "http://" + a
    if a.count(":") < 2:                     # ohne Port → Standard 8766
        a += ":8766"
    return a + path


def _bridge(cfg: dict, path: str, body: dict | None = None, timeout: float = 5) -> dict:
    url = _bridge_url(cfg, path)
    if not url:
        return {"ok": False, "out": "Keine Chip-Brücke eingetragen"}
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with _NOPROXY.open(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "out": f"Chip-Brücke nicht erreichbar ({e.__class__.__name__}). Läuft sie auf dem Mac mit dem Proxmark?"}


def bridge_ping(cfg: dict) -> dict:
    return _bridge(cfg, "/ping", None, 1.5) if cfg.get("tag_bridge") else {}


def check_chip(cfg: dict | None = None) -> dict:
    if cfg and cfg.get("tag_bridge"):
        r = _bridge(cfg, "/check", {}, 40)
        r.setdefault("out", "")
        return r
    r = run_pm3("hf mf info", 30)
    o = r["out"]
    kind = "Gen2 / CUID ✓" if ("CUID" in o or "Gen 2" in o or "gen2" in o.lower()) else \
           "Gen1a – vom AMS abgelehnt ✗" if ("Gen 1a" in o or "gen1a" in o.lower()) else ""
    return {**r, "kind": kind}


def write_chip(cfg: dict, chip: dict, label: str = "") -> dict:
    """Schreiben – erst freigeschaltet (cfg["tag_write"]), wenn der Befehl im Terminal bestätigt ist."""
    if not cfg.get("tag_write"):
        return {"ok": False, "locked": True,
                "out": "Schreiben ist noch gesperrt. Erst den ersten Chip im Terminal schreiben und im AMS testen."}
    if cfg.get("tag_bridge"):                 # Proxmark hängt am anderen Mac
        try:
            with open(chip["bin"], "rb") as f:
                b = f.read()
            k = b""
            if chip.get("key"):
                with open(chip["key"], "rb") as f:
                    k = f.read()
        except OSError as e:
            return {"ok": False, "out": f"Chip-Daten nicht lesbar: {e}"}
        r = _bridge(cfg, "/write", {"uid": chip["uid"], "label": label, "bin": base64.b64encode(b).decode(),
                                    "key": base64.b64encode(k).decode() if k else ""}, 110)
        r.setdefault("out", "")
        return r
    if cfg.get("tag_write_cmd"):              # eigener Befehl (Experten), Platzhalter {bin} {key} {uid}
        return run_pm3(cfg["tag_write_cmd"].format(bin=chip["bin"], key=chip.get("key") or "", uid=chip["uid"]), 90)
    # Proxmark am selben Mac: getesteter Ablauf wie in der Chip-Brücke 1.2.0
    #   1. Block 0 (UID) mit Werksschlüssel, 2. restore --force (sonst fehlen Sektor 0 + Trailer = Bambu-Schlüssel), 3. prüfen
    try:
        with open(chip["bin"], "rb") as f:
            b0 = f.read(16).hex().upper()
    except OSError as e:
        return {"ok": False, "out": f"Chip-Daten nicht lesbar: {e}"}
    if not chip.get("key"):
        return {"ok": False, "out": "Zur Farbe fehlt die …-key.bin in der Bibliothek."}
    outs = []
    for name, cmd, t in (("Chip-Nummer", f"hf mf wrbl --blk 0 -k FFFFFFFFFFFF -d {b0} --force", 30),
                         ("Inhalt + Schlüssel", f'hf mf restore --1k --uid {chip["uid"]} -k "{chip["key"]}" -f "{chip["bin"]}" --force', 120)):
        r = run_pm3(cmd, t)
        outs.append(f"== {name}\n{r['out'][-1500:]}")
        if not r["ok"]:
            return {"ok": False, "out": "\n".join(outs)}
    chk = run_pm3("hf mf info", 30)
    outs.append("== Prüfen\n" + chk["out"][-1500:])
    ok = chip["uid"].upper() in chk["out"].replace(" ", "").upper()
    return {"ok": ok, "out": "\n".join(outs) + ("" if ok else "\nUID nach dem Schreiben nicht gefunden – Sticker Gen2/CUID?")}


# --------------------------------------------------------------------------- 3.5: Bambu-Farbcodes aus der Bibliothek
_colors: dict = {"root": None, "by_name": {}, "by_hex": {}}


def _cn(n) -> str:
    """Farbname vergleichbar machen: klein, Grey = Gray, Leerzeichen einheitlich (3.5.3)."""
    return " ".join(str(n or "").lower().replace("grey", "gray").split())


def _color_tables(cfg: dict) -> dict:
    ix = index(cfg)
    if _colors["root"] != ix["root"]:
        by_name, by_hex = {}, {}
        for t in ix["tags"]:
            by_name.setdefault((t["type"], _cn(t["color_name"])), (t["color"], t["color_name"]))
            by_hex.setdefault((t["type"], t["color"].upper()), t["color_name"])
        _colors.update(root=ix["root"], by_name=by_name, by_hex=by_hex)
    return _colors


def _types_for(material: str, subtype: str = "") -> list[str]:
    """Spoolmanager-Material/Untertyp → wahrscheinliche Bambu-Sorten (beste zuerst)."""
    m = f"{material or ''} {subtype or ''}".upper()
    base = "PETG" if "PETG" in m else "ABS" if "ABS" in m else "ASA" if "ASA" in m else "TPU" if "TPU" in m else "PLA"
    words = [("MATT", "Matte"), ("SILK", "Silk+"), ("GALAXY", "Galaxy"), ("MARBLE", "Marble"), ("MARMOR", "Marble"),
             ("SPARKLE", "Sparkle"), ("METAL", "Metal"), ("WOOD", "Wood"), ("HOLZ", "Wood"), ("GLOW", "Glow"),
             ("TRANSLUC", "Translucent"), ("TOUGH", "Tough+"), ("HF", "HF"), ("CF", "CF"), ("GRADIENT", "Basic Gradient")]
    out = [f"{base} {w}" for k, w in words if k in m]
    if base == "PLA" and "SILK" in m:
        out.append("PLA Silk")
    out += {"PLA": ["PLA Basic", "PLA Matte"], "PETG": ["PETG HF", "PETG Basic", "PETG Matte"],
            "ABS": ["ABS"], "ASA": ["ASA"], "TPU": ["TPU for AMS"]}[base]
    return list(dict.fromkeys(out)) + [base]


def bambu_hex(cfg: dict, material: str, subtype: str, color_name: str, prefer: str = ""):
    """Farbname vom Etikett → (Farbcode, genaue Bambu-Schreibweise) oder None."""
    cn = _cn(color_name)
    if not cn:
        return None
    try:
        T = _color_tables(cfg)
    except Exception:  # noqa: BLE001
        return None
    if not T["by_name"]:
        return None
    types = list(dict.fromkeys(([prefer] if prefer else []) + _types_for(material, subtype)))
    for ty in types:
        if (ty, cn) in T["by_name"]:
            return T["by_name"][(ty, cn)]
    # 3.5.1: Teiltreffer zuerst in den wahrscheinlichen Sorten (in Reihenfolge), erst dann irgendeine der Grundsorte
    base = types[-1]
    rest = sorted({ty for ty, _ in T["by_name"] if ty.startswith(base) and ty not in types})
    for ty in types[:-1] + rest:
        for (t2, n), v in T["by_name"].items():
            if t2 == ty and (n in cn or cn in n):
                return v
    import difflib                                   # 3.5.3: Tippfehler („Ash Grau“, „Terracota“)
    best, score = None, 0.0
    for ty in types[:-1]:
        for (t2, n), v in T["by_name"].items():
            if t2 == ty:
                r = difflib.SequenceMatcher(None, cn, n).ratio()
                if r > score:
                    best, score = v, r
    return best if score >= 0.8 else None


def bambu_names(cfg: dict, btype: str = "", material: str = "", subtype: str = "") -> list:
    """3.5.3: alle Farben einer Bambu-Sorte [[Name, Farbcode], …] – zum Antippen beim Foto-Anlegen."""
    try:
        T = _color_tables(cfg)
    except Exception:  # noqa: BLE001
        return []
    for ty in ([btype] if btype else []) + _types_for(material, subtype)[:-1]:
        rows = sorted({v[1]: v[0] for (t2, _), v in T["by_name"].items() if t2 == ty}.items())
        if rows:
            return [[n, h] for n, h in rows]
    return []


# 3.5.3: Filament-Code (z. B. 11102) → Farbe aus der Farbtabelle von Bambu Studio, falls auf diesem Rechner installiert
_STUDIO = {"t": 0, "map": {}}


def studio_code(code: str):
    code = str(code or "").strip()
    if not code:
        return None
    if time.time() - _STUDIO["t"] > 3600:
        mp = {}
        pats = ["/Applications/BambuStudio.app/Contents/Resources/profiles/BBL/filament/*.json",
                os.path.expanduser("~/Library/Application Support/BambuStudio/system/BBL/filament/*.json"),
                os.path.expanduser("~/Library/Application Support/BambuStudio/system/BBL/*.json")]
        files = [f for pt in pats for f in glob.glob(pt) if "color" in os.path.basename(f).lower()]
        for f in files[:20]:
            try:
                with open(f, encoding="utf-8") as fh:
                    _walk_codes(json.load(fh), mp)
            except (OSError, ValueError):
                continue
        _STUDIO.update(t=time.time(), map=mp)
    return _STUDIO["map"].get(code)


def _walk_codes(o, mp):
    """Tolerant: jedes Objekt mit 5-stelligem Code + Farbcode + (englischem) Namen."""
    if isinstance(o, list):
        for x in o:
            _walk_codes(x, mp)
        return
    if not isinstance(o, dict):
        return
    code = next((str(v) for k, v in o.items() if "code" in k.lower() and re.fullmatch(r"\d{5}", str(v))), None)
    col = None
    for k, v in o.items():
        if "color" in k.lower() and "code" not in k.lower() and "name" not in k.lower():
            v = v[0] if isinstance(v, list) and v else v
            if isinstance(v, str) and re.fullmatch(r"#?[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?", v):
                col = "#" + v.lstrip("#")[:6].upper()
    name = None
    for k, v in o.items():
        if "name" in k.lower() and "color" in k.lower():
            name = v.get("en") or v.get("EN") or next(iter(v.values()), None) if isinstance(v, dict) else v
    if code and col and isinstance(name, str) and name:
        mp.setdefault(code, (col, name))
    for v in o.values():
        if isinstance(v, (dict, list)):
            _walk_codes(v, mp)


def bambu_color_in_text(cfg: dict, btype: str, text: str):
    """3.5.1: Bambu-Etikett – Farbnamen der Sorte im erkannten Text suchen (längster zuerst) → (Farbcode, Name)."""
    try:
        T = _color_tables(cfg)
    except Exception:  # noqa: BLE001
        return None
    t = _cn(text)
    names = sorted(((n, v) for (ty, n), v in T["by_name"].items() if ty == btype), key=lambda x: -len(x[0]))
    for n, v in names:
        if re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", t):
            return v
    # 3.5.2: Lesefehler („Terracota“, „Terrac0tta“) – ähnlichstes Wort bzw. Wortpaar der Sorte
    import difflib
    words = re.findall(r"[a-z0-9]+", t.replace("0", "o"))
    grams = set(words) | {f"{a} {b}" for a, b in zip(words, words[1:])}
    best, score = None, 0.0
    for n, v in names:
        if len(n) < 4:
            continue
        for g in grams:
            if abs(len(g) - len(n)) <= 3:
                r = difflib.SequenceMatcher(None, g, n).ratio()
                if r > score:
                    best, score = v, r
    return best if score >= 0.84 else None


def bambu_name(cfg: dict, material: str, subtype: str, hexcol: str) -> str:
    """Farbcode vom Chip → Bambu-Farbname (alle Sorten, nicht nur Basic/Matte)."""
    h = "#" + str(hexcol or "").lstrip("#").upper()[:6]
    try:
        T = _color_tables(cfg)
    except Exception:  # noqa: BLE001
        return ""
    for ty in _types_for(material, subtype):
        if (ty, h) in T["by_hex"]:
            return T["by_hex"][(ty, h)]
    return ""
