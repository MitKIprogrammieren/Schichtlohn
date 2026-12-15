"""AnyWatch – Spule per Foto anlegen (ab 2.3).

Foto vom Etikett → Texterkennung → Vorschlag (Hersteller, Material, Farbe, Füllmenge).
Texterkennung, der Reihe nach:
  1. macOS: Apples eingebaute Texterkennung (Vision) über osascript/JavaScript – keine Installation nötig
  2. macOS: dieselbe über die Python-Erweiterung pyobjc (wird bei Bedarf einmalig im Hintergrund installiert)
  3. Windows 10/11: eingebaute Texterkennung (Windows.Media.Ocr) über PowerShell (aw_winocr.ps1, ab 2.9)
  4. tesseract, falls vorhanden (Linux)
Etiketten ohne Herstellernamen (z. B. Sunlu) erkennt AnyWatch an typischen Textbausteinen; weitere lernt es,
wenn man den Hersteller einmal bestätigt. Gelerntes liegt in ~/.anywatch_labels.json.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

LEARN_PATH = os.path.expanduser("~/.anywatch_labels.json")
HERE = os.path.dirname(os.path.abspath(__file__))

JXA = r'''
ObjC.import('Vision'); ObjC.import('Foundation');
function run(argv) {
  var url = $.NSURL.fileURLWithPath(argv[0]);
  var req = $.VNRecognizeTextRequest.alloc.init;
  req.recognitionLevel = 0;
  req.usesLanguageCorrection = false;
  var h = $.VNImageRequestHandler.alloc.initWithURLOptions(url, $({}));
  h.performRequestsError($([req]), null);
  var res = req.results, out = [];
  if (!res) return '[]';
  for (var i = 0; i < res.count; i++) {
    var c = res.objectAtIndex(i).topCandidates(1);
    if (c.count > 0) out.push(c.objectAtIndex(0).string.js);
  }
  return JSON.stringify(out);
}
'''

_state = {"engine": None, "installing": False, "install_error": None}


def _jxa(path: str) -> list | None:
    if sys.platform != "darwin":
        return None
    try:
        r = subprocess.run(["osascript", "-l", "JavaScript", "-e", JXA, path], capture_output=True, text=True, timeout=60)
        if r.returncode == 0 and r.stdout.strip().startswith("["):
            return [x for x in json.loads(r.stdout.strip()) if x.strip()]
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def _pyobjc(path: str) -> list | None:
    if sys.platform != "darwin":
        return None
    try:
        import Vision  # type: ignore
        from Foundation import NSURL  # type: ignore
    except ImportError:
        _install_pyobjc()
        return None
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(0)
    req.setUsesLanguageCorrection_(False)
    h = Vision.VNImageRequestHandler.alloc().initWithURL_options_(NSURL.fileURLWithPath_(path), {})
    h.performRequests_error_([req], None)
    return [o.topCandidates_(1)[0].string() for o in (req.results() or []) if o.topCandidates_(1)]


def _install_pyobjc():
    """Python-Erweiterung für die Texterkennung einmalig im Hintergrund nachinstallieren."""
    if _state["installing"] or _state["install_error"]:
        return
    _state["installing"] = True

    def run():
        try:
            r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--quiet", "pyobjc-framework-Vision"],
                               capture_output=True, text=True, timeout=900)
            if r.returncode != 0:
                _state["install_error"] = (r.stderr or r.stdout or "pip-Fehler").strip().splitlines()[-1][:200]
        except Exception as e:  # noqa: BLE001
            _state["install_error"] = str(e)[:200]
        finally:
            _state["installing"] = False
    threading.Thread(target=run, daemon=True).start()


def _winocr(path: str) -> list | None:
    """Windows 10/11: eingebaute Texterkennung (Windows.Media.Ocr) über PowerShell – dreht selbst, wenn nötig (ab 2.9)."""
    if sys.platform != "win32":
        return None
    ps1 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aw_winocr.ps1")
    best, bs = None, -1
    for deg in (0, 90, 270, 180):
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", ps1, path, str(deg)],
                               capture_output=True, timeout=90, creationflags=0x08000000)
            out = r.stdout.decode("utf-8", "replace").strip().lstrip("\ufeff")
            if r.returncode != 0 or not out.startswith(("[", '"')):
                if deg == 0:
                    return None          # Texterkennung nicht verfügbar → nächstes Verfahren
                continue
            v = json.loads(out)
            lines = [x for x in ([v] if isinstance(v, str) else v) if str(x).strip()]
        except (OSError, ValueError, subprocess.SubprocessError):
            return best
        sc = _score(lines)
        if sc > bs:
            best, bs = lines, sc
        if bs >= 3:
            break
    return best


def _tesseract(path: str) -> list | None:
    exe = shutil.which("tesseract")
    if not exe:
        return None
    lines = []
    for psm in ("11", "6"):
        try:
            r = subprocess.run([exe, path, "-", "-l", "eng", "--psm", psm], capture_output=True, text=True, timeout=60)
            lines += [x.strip() for x in r.stdout.splitlines() if x.strip()]
        except (OSError, subprocess.SubprocessError):
            pass
    return lines or None


def _score(lines: list) -> int:
    """Wie „etikettartig“ ist der erkannte Text? (Material, Artikelnummer, Temperatur, Farbnamen)"""
    t = " ".join(lines or []).upper()
    sc = len(re.findall(r"\b(PLA|PETG|ABS|ASA|TPU|SKU|COLOU?R|TEMP|1[.,]75|KG)\b", t))
    sc += 2 * len(re.findall(r"\bA[HC][A-Z]{2}[A-Z0-9]*-\d{2,4}\b", t))
    sc += sum(1 for c in COLORS if re.search(r"\b" + re.escape(c.upper()) + r"\b", t))
    return sc


def _rotated(path: str, deg: int) -> str | None:
    """Bild drehen (Etiketten kleben oft quer auf der Spule) – macOS: sips, sonst Pillow."""
    out = path[:-4] + f"_{deg}.jpg"
    try:
        if sys.platform == "darwin" and shutil.which("sips"):
            shutil.copy(path, out)
            r = subprocess.run(["sips", "-r", str(deg), out], capture_output=True, timeout=30)
            return out if r.returncode == 0 else None
        from PIL import Image  # type: ignore
        Image.open(path).rotate(-deg, expand=True).save(out)
        return out
    except Exception:  # noqa: BLE001
        return None


def recognize(data: bytes) -> tuple[list, str | None, str | None]:
    """Bild → (Textzeilen, verwendetes Verfahren, Hinweis). Probiert bei Bedarf auch quer gedrehte Fassungen."""
    fd, path = tempfile.mkstemp(suffix=".jpg")
    extra = []
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        for name, fn in (("macOS", _jxa), ("macOS (pyobjc)", _pyobjc), ("Windows", _winocr), ("tesseract", _tesseract)):
            try:
                lines = fn(path)
            except Exception:  # noqa: BLE001
                lines = None
            if lines is None:
                continue
            best, bs = lines, _score(lines)
            if bs < 3 and name != "Windows":      # Windows dreht schon selbst
                for deg in (90, 270, 180):
                    rp = _rotated(path, deg)
                    if not rp:
                        continue
                    extra.append(rp)
                    try:
                        l2 = fn(rp) or []
                    except Exception:  # noqa: BLE001
                        l2 = []
                    if _score(l2) > bs:
                        best, bs = l2, _score(l2)
                    if bs >= 3:
                        break
            if best:
                _state["engine"] = name
                return best, name, None
        if _state["installing"]:
            return [], None, "Texterkennung wird gerade eingerichtet (einmalig, 1–3 Minuten) – gleich noch einmal fotografieren."
        if _state["install_error"]:
            return [], None, "Texterkennung nicht verfügbar – bitte die Angaben von Hand ergänzen."
        return [], None, "Kein Text erkannt – Etikett gerade und scharf fotografieren oder Angaben von Hand ergänzen."
    finally:
        for p_ in [path] + extra:
            try:
                os.remove(p_)
            except OSError:
                pass


# ---------------------------------------------------------------- Auswerten

# Etiketten ohne Herstellername: typische Textbausteine (klein, nur Buchstaben)
BUILTIN_LABELS = [
    {"manufacturer": "Sunlu", "phrases": ["spooltemperatureresistance", "printtemp", "bedtemp"], "need": 2},
    {"manufacturer": "Anycubic", "phrases": ["anycubic", "stickercontainsidchip"], "need": 1},
]
MATERIALS = [  # (Muster, Name wie im Spulen-Formular) – längere zuerst
    (r"PLA\s*\+", "PLA+"), (r"PLA[\s-]*MAT+E?", "PLA Matt"), (r"PLA[\s-]*SILK|SILK[\s-]*PLA", "PLA Silk"),
    (r"PLA[\s-]*(HS|HIGH[\s-]*SPEED)", "PLA High Speed"), (r"PLA[\s-]*CF", "PLA-CF"), (r"PETG[\s-]*CF", "PETG-CF"),
    (r"PETG[\s-]*HF", "PETG HF"), (r"PETG", "PETG"), (r"PLA", "PLA"), (r"ABS\s*\+", "ABS+"), (r"ABS", "ABS"),
    (r"ASA", "ASA"), (r"TPU\s*95A?", "TPU 95A"), (r"TPU", "TPU 95A"),
]
SKU_MAT = {"PL": "PLA", "PE": "PETG", "AB": "ABS", "AS": "ASA", "TP": "TPU 95A"}
COLORS = {  # Farbname → Farbcode (deutsch/englisch, häufige Herstellerbezeichnungen)
    "white": "#f4f4f2", "weiss": "#f4f4f2", "weiß": "#f4f4f2", "bone white": "#e9dfc8", "ivory": "#ece4cf",
    "black": "#1d1d1f", "schwarz": "#1d1d1f", "grey": "#8a8a8e", "gray": "#8a8a8e", "grau": "#8a8a8e",
    "light grey": "#c4c4c6", "light gray": "#c4c4c6", "dark grey": "#4a4a4d", "texture grey": "#8a8a8e",
    "silver": "#b7b9bd", "silber": "#b7b9bd", "red": "#d33a2c", "rot": "#d33a2c", "orange": "#ff6a13",
    "sunny orange": "#ff6a13", "yellow": "#f5d000", "gelb": "#f5d000", "green": "#2e9e4f", "grün": "#2e9e4f",
    "gruen": "#2e9e4f", "olive green": "#6b7a3a", "sage green": "#9caf88", "blue": "#2f6fd6", "blau": "#2f6fd6",
    "sky blue": "#6fb6ea", "navy": "#1f2f5a", "purple": "#7b4bb8", "lila": "#7b4bb8", "violet": "#7b4bb8",
    "pink": "#f08cb4", "rosa": "#f08cb4", "brown": "#7a4e2d", "braun": "#7a4e2d", "beige": "#e3d3b0",
    "oak": "#c9b48a", "eiche": "#c9b48a", "wood": "#b58b5a", "gold": "#c9a227", "transparent": "#dfe6ea",
    "clear": "#dfe6ea", "natural": "#ece6d6", "cyan": "#22b8cf", "magenta": "#d0308f", "teal": "#1f8a8a",
}
NOISE = re.compile(r"^(sku|s/?n|color|colour|farbe|print\s*temp|bed\s*temp|spool|heat|sticker|diameter|net|nw|"
                   r"\d|ø|φ|anycubic|sunlu|1\.75|made in)", re.I)


def _flat(t: str) -> str:
    return re.sub(r"[^a-z]", "", (t or "").lower())


def _learned() -> dict:
    try:
        with open(LEARN_PATH, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_learned(d: dict):
    tmp = LEARN_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, LEARN_PATH)

# ab 3.5.1: Bambu-Etikett – steht kein „Bambu“ drauf, aber Filament Code / 耗材编码 / EAN 6937285…
BAMBU_MARKS = ("FILAMENTCODE", "耗材编码", "打印温度", "烘烤温度", "BAMBULAB", "BAMBU")
BAMBU_SUFFIX = [("BASIC", "Basic"), ("MATTE", "Matte"), ("MATT", "Matte"), ("HF", "HF"), ("SILK", "Silk+"),
                ("MARBLE", "Marble"), ("WOOD", "Wood"), ("GLOW", "Glow"), ("GALAXY", "Galaxy"), ("SPARKLE", "Sparkle"),
                ("METAL", "Metal"), ("TRANSLUCENT", "Translucent"), ("TOUGH", "Tough+"), ("CF", "CF"), ("FOR AMS", "for AMS"),
                ("GRADIENT", "Basic Gradient"), ("AERO", "Aero"), ("LITE", "Lite"), ("PURE", "Pure")]
# Bambu-Sorte → (Material wie im Spulen-Formular, Untertyp)
BAMBU_FH = {"PLA Basic": ("PLA", "standard"), "PLA Matte": ("PLA Matt", "matte"), "PLA Silk+": ("PLA Silk", "silk"),
            "PLA Marble": ("PLA Marmor", "marble"), "PLA Wood": ("PLA Holz", "wood"), "PLA Glow": ("PLA Glow", "glow"),
            "PLA Galaxy": ("PLA", "galaxy"), "PLA Sparkle": ("PLA", "galaxy"), "PLA Metal": ("PLA", "metal"),
            "PLA Translucent": ("PLA", "translucent"), "PLA-CF": ("PLA-CF", "cf"), "PLA Lite": ("PLA", "standard"), "PLA Pure": ("PLA", "standard"), "PLA Tough+": ("PLA+", "plus"),
            "PLA Basic Gradient": ("PLA", "standard"), "PETG HF": ("PETG HF", "hf"), "PETG Matte": ("PETG Matt", "matte"),
            "PETG Basic": ("PETG", "standard"), "PETG Translucent": ("PETG", "translucent"), "PETG CF": ("PETG-CF", "cf"),
            "ABS": ("ABS", ""), "ASA": ("ASA", ""), "TPU for AMS": ("TPU 95A", "")}


def bambu_label(lines: list):
    """Bambu-Etikett? → {"type": "PETG Matte", "code": "35100"} oder None."""
    text = "\n".join(lines)
    up = text.upper()
    sq = re.sub(r"\s", "", up)
    digits = re.sub(r"\D", "", text)
    strong = any(mk in sq for mk in BAMBU_MARKS) or "6937285" in digits
    weak = sum(1 for mk in ("WITHSPOOL", "REFILL", "DRYINGCONDITION", "PRINTINGTEMP", "NETWEIGHT") if mk in sq)
    if not strong and weak < 3:
        return None
    best = None
    for m in re.finditer(r"(?<![A-Z])(PLA|PETG|ABS|ASA|TPU)(?:[\s\-]*(BASIC|MATTE?|HF|SILK\+?|MARBLE|WOOD|GLOW|GALAXY|SPARKLE|"
                         r"METAL|TRANSLUCENT|TOUGH\+?|CF|FOR\s*AMS|AERO|LITE|PURE))?(?:[\s\-]*(GRADIENT|BASIC))?(?![A-Z])", up):
        base, suf = m.group(1), (m.group(2) or "").replace("+", "").strip()
        name = base
        if suf:
            name += " " + next(w for k, w in BAMBU_SUFFIX if re.sub(r"\s", "", suf) == re.sub(r"\s", "", k))
        elif base == "PLA":
            name = "PLA Basic"
        elif base == "PETG":
            name = "PETG Basic"
        elif base == "TPU":
            name = "TPU for AMS"
        if m.group(3) == "GRADIENT":
            name = "PLA Basic Gradient"
        if name == "PLA CF":
            name = "PLA-CF"
        if best is None or (suf and " " not in best):
            best = name
    m = re.search(r"(?:FILAMENT\s*CODE|耗材编码)[^0-9A-Z]{0,40}([A-Z]?\d{5})", up) or \
        re.search(r"(?<![\d.,])(1[0-3]\d{3}|3[0-5]\d{3})(?![\d.,°])", up)
    code = m.group(1) if m else ""
    # 3.5.2: Sorte und Zusatz stehen auf dem Aufkleber in zwei Zeilen („PLA“ / „Matte“), dazwischen liest die
    # Texterkennung oft andere Zeilen → Zusatz irgendwo im Text suchen; sonst Filament-Code (10… Basic, 11… Matte)
    if best in ("PLA Basic", "PETG Basic", "") or best is None:
        base = (best or "").split(" ")[0] or ("PLA" if re.search(r"(?<![A-Z])PLA(?![A-Z])", up) else
                                              "PETG" if "PETG" in up else "")
        for k, w in BAMBU_SUFFIX:
            if k != "BASIC" and base and re.search(r"(?<![A-Z])" + k.replace(" ", r"\s*") + r"(?![A-Z])", up):
                best = "PLA-CF" if (base, w) == ("PLA", "CF") else f"{base} {w}"
                break
        else:
            hint = {"10": "PLA Basic", "11": "PLA Matte"}.get(code[:2]) if code else None
            if hint and (not base or hint.startswith(base)):
                best = hint
    return {"type": best or "", "code": code}


def parse(lines: list, makers: list, spools: list) -> dict:
    """Textzeilen → Vorschlag {manufacturer, material, color_name, color, net, sku, how}."""
    text = "\n".join(lines)
    flat_all = _flat(text)
    up = text.upper()
    out = {"manufacturer": "", "material": "", "color_name": "", "color": "", "net": None, "sku": "", "how": ""}
    # Untertyp (ab 2.4): Matte, Silk, Galaxy, Wood, Marble, High Speed – steht meist neben dem Material
    for key, rx in (("highspeed", r"HIGH\s*SPEED|HYPER"), ("matte", r"MATT?E?\b"), ("wood", r"\bWOOD|\bHOLZ"),
                    ("marble", r"MARBLE|MARMOR"), ("galaxy", r"GALAXY|SPARKL"), ("silk", r"\bSILK|SEIDE")):
        if re.search(rx, up):
            out["subtype"] = key
            break
    # ab 3.5.1: Bambu-Etikett zuerst – sonst greift ein anderer Hersteller (Etikett ohne Bambu-Schriftzug)
    bl = bambu_label(lines)
    if bl:
        out["manufacturer"] = next((mk for mk in makers if "bambu" in mk.lower()), "Bambu Lab")
        out["how"] = "Bambu-Etikett"
        out["bambu_type"], out["bambu_code"] = bl["type"], bl["code"]
        if bl["type"] in BAMBU_FH:
            out["material"], sub = BAMBU_FH[bl["type"]]
            out["subtype"] = sub or out.get("subtype", "")
            if not sub:
                out.pop("subtype", None)
        kc = _learned().get("codes", {}).get(bl["code"]) if bl["code"] else None
        if kc:                                   # Filament-Code schon einmal bestätigt → Farbe direkt
            out["color_name"], out["color"], out["color_src"] = kc[0], kc[1], "Filament-Code"
    # Hersteller: Name im Text
    for mk in ([] if bl else sorted(makers, key=len, reverse=True)):
        if len(mk) >= 4 and _flat(mk) and _flat(mk) in flat_all:
            out["manufacturer"], out["how"] = mk, "Name auf dem Etikett"
            break
    # … oder bekanntes / gelerntes Etikett
    if not out["manufacturer"]:
        for lb in _learned().get("labels", []) + BUILTIN_LABELS:
            hits = sum(1 for ph in lb["phrases"] if ph and ph in flat_all)
            if hits >= lb.get("need", min(2, len(lb["phrases"]))):
                out["manufacturer"], out["how"] = lb["manufacturer"], "Etikett erkannt"
                break
    # Schreibweise wie in der Herstellerliste (z. B. „ANYCUBIC“)
    if out["manufacturer"]:
        out["manufacturer"] = next((mk for mk in makers if mk.lower() == out["manufacturer"].lower()), out["manufacturer"])
    # Anycubic-Artikelnummer: AHPL… = PLA, AHPE… = PETG
    m = None if bl else re.search(r"\bA[HC]([A-Z]{2})[A-Z0-9]*-\d{2,4}\b", up)
    if m:
        out["sku"] = m.group(0)
        out["material"] = SKU_MAT.get(m.group(1), "")
        if not out["manufacturer"]:
            out["manufacturer"] = next((mk for mk in makers if mk.lower() == "anycubic"), "Anycubic")
            out["how"] = "Artikelnummer"
    # Material
    if not out["material"]:
        for pat, name in MATERIALS:
            if re.search(r"(?<![A-Z])" + pat + r"(?![A-Z])", up):
                out["material"] = name
                break
    # Farbe: „Color: Orange“ / Zeile nach der Artikelnummer / Material-Zeile „PLA+ Oak Ø1.75mm“
    cand = [] if out["color_name"] else None
    for i, ln in enumerate(lines if cand is not None else []):
        mm = re.search(r"(?:colou?r|farbe)\s*[:：]\s*(.+)", ln, re.I)
        if mm:
            cand.append(mm.group(1))
        if out["sku"] and out["sku"] in ln.upper() and i + 1 < len(lines):
            cand.append(lines[i + 1])
        if out["material"] and re.search(r"\b(PLA|PETG|ABS|ASA|TPU)\b", ln.upper()):
            rest = re.sub(r"(?i)\b(PLA|PETG|ABS|ASA|TPU)\s*\+?|[ØΦ]?\s*1[.,]75\s*mm|\d+(?:[.,]\d+)?\s*kg", " ", ln)
            rest = re.sub(r"(?i)\b(high\s*speed|hyper|matte?|silk|galaxy|wood|marble|holz|marmor)\b", " ", rest)
            cand.append(rest)
    for c in cand or []:
        c = re.sub(r"[^A-Za-zÄÖÜäöüß \-]", " ", c).strip(" -")
        c = " ".join(w for w in c.split() if len(w) > 2 or w.lower() in ("de", "of"))   # Lesefehler-Schnipsel weg
        known = [k for k in sorted(COLORS, key=len, reverse=True) if re.search(r"\b" + re.escape(k) + r"\b", c, re.I)]
        if known and len(c) > len(known[0]) + 12:
            c = known[0]
        if 2 < len(c) <= 30 and not NOISE.match(c):
            out["color_name"] = c.title() if c.isupper() or c.islower() else c
            break
    if not out["color_name"]:
        for name in sorted(COLORS, key=len, reverse=True):
            if re.search(r"\b" + re.escape(name) + r"\b", text, re.I):
                out["color_name"] = name.title()
                break
    # Farbcode: eigene Spulen gleicher Sorte → Gelerntes → Tabelle
    cn = out["color_name"].lower()
    if cn and not out["color"]:
        for sp in spools or []:
            if (sp.get("color_name") or "").lower() == cn and (not out["manufacturer"] or
                                                               (sp.get("manufacturer") or "").lower() == out["manufacturer"].lower()):
                out["color"] = sp.get("color") or ""
                break
        if not out["color"]:
            out["color"] = _learned().get("colors", {}).get(f"{out['manufacturer'].lower()}|{cn}") or COLORS.get(cn, "")
            if not out["color"]:
                for name, hx in sorted(COLORS.items(), key=lambda x: -len(x[0])):
                    if name in cn:
                        out["color"] = hx
                        break
    # Füllmenge
    m = re.search(r"(\d(?:[.,]\d+)?)\s*KG\b", up)
    if m:
        out["net"] = int(round(float(m.group(1).replace(",", ".")) * 1000))
    else:
        m = re.search(r"\b(250|500|750|1000|2000|3000)\s*G\b", up)
        if m:
            out["net"] = int(m.group(1))
    # ab 2.6: JAYO und Sunlu haben dasselbe Etikett ohne Herstellername – Unterschied ist die Füllmenge (1,1 kg / 1 kg)
    if out["how"] == "Etikett erkannt" and out["manufacturer"].lower() in ("sunlu", "jayo") and out["net"] in (1000, 1100):
        want = "JAYO" if out["net"] == 1100 else "Sunlu"
        out["manufacturer"] = next((mk for mk in makers if mk.lower() == want.lower()), want)
        out["how"] = "Etikett + Gewicht"
    return out


def learn(lines: list, manufacturer: str, color_name: str, color: str, detected: str):
    """Bestätigte Spule merken: Etikett-Bausteine → Hersteller (falls nicht erkannt), Farbname → Farbcode."""
    d = _learned()
    mk = (manufacturer or "").strip()
    if mk and color_name and re.fullmatch(r"#[0-9A-Fa-f]{6}", color or ""):
        d.setdefault("colors", {})[f"{mk.lower()}|{color_name.lower()}"] = color
    bl = bambu_label(lines)
    if bl and bl["code"] and color_name and re.fullmatch(r"#[0-9A-Fa-f]{6}", color or ""):   # 3.5.1
        d.setdefault("codes", {})[bl["code"]] = [color_name, color]
    if bl:
        _save_learned(d)
        return
    flat_l = _flat(" ".join(lines))
    builtin = any(sum(1 for ph in lb["phrases"] if ph in flat_l) >= lb.get("need", 2) for lb in BUILTIN_LABELS)
    if mk and not builtin and (detected or "").lower() != mk.lower() and _flat(mk) not in flat_l:   # ab 2.6: bekanntes Muster nicht umlernen
        phrases = []
        for ln in lines:
            f = _flat(re.sub(r"\d", " ", ln))
            if len(f) >= 8 and _flat(color_name) not in f and not re.fullmatch(r"(pla|petg|abs|asa|tpu|mm|kg)+", f):
                phrases.append(f[:40])
        phrases = list(dict.fromkeys(phrases))[:6]
        if len(phrases) >= 2:
            labels = [x for x in d.get("labels", []) if x.get("manufacturer", "").lower() != mk.lower()]
            labels.append({"manufacturer": mk, "phrases": phrases, "need": 2, "t": int(time.time())})
            d["labels"] = labels[-30:]
    _save_learned(d)


def status() -> dict:
    return {"engine": _state["engine"], "installing": _state["installing"], "error": _state["install_error"]}
