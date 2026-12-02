"""Zugang aus Rechnungen: Filament-Posten erkennen (Hersteller, Material, Farbe, Gewicht, Refill) und ins Lager eintragen.

Neue Rechnungen (Amazon, AliExpress, Bambu Lab, andere Shops) werden automatisch abgeglichen:
  – Sorte schon im Lager → gekaufte Spulen kommen dazu, Preis wird aktualisiert
  – Sorte fehlt → neue Sorte mit Vermerk „beim Verwenden prüfen“ (die Erkennung aus Rechnungstexten kann danebenliegen)
  – Farbe nicht erkennbar (z. B. AliExpress-Sets ohne Farbangabe) → nur gemeldet, nicht eingetragen
Einmalig lassen sich auch ältere Rechnungen nachtragen (nur fehlende Sorten anlegen, vorhandene Bestände bleiben).
"""
import json
import re
import threading
import time

from kern import *  # noqa: F401,F403
from kern import _desc, _zahl, _db_lock  # noqa: F401
from einstellungen import *  # noqa: F401,F403

RECHNUNG_ZUGANG_KEY = "_zugang_rechnungen"
RECHNUNG_QUELLEN_ALLE = {"amazon": "Amazon", "aliexpress": "AliExpress", "bambu": "Bambu", "andere": ""}
_zugang_lock = threading.Lock()

# ---------------------------------------------------------------- Hersteller
# So, wie sie im Lager heißen (Schreibweise des Nutzers). Schlüssel: kleingeschrieben, ohne Leerzeichen/Bindestriche.
MARKEN = ["Bambu Lab", "eSUN", "Extrudr", "Sunlu", "MarsWork", "IEMAI", "Jayo", "ERYONE", "TINMORRY", "Geeetech",
          "Stronghero3D", "Eono", "Eolas Prints", "Creality", "Polymaker", "Filaxix", "Nobufil", "Siraya Tech", "QIDI TECH",
          "Devil Design", "Princore", "CR3D", "Spectrum", "3DJAKE", "colorFabb", "Elegoo", "Anycubic", "Kingroon", "Overture",
          "Prusament", "Fiberlogy", "Das Filament", "Formfutura", "Amolen", "Ziro", "Sovol", "Flashforge", "Hatchbox",
          "Kexcelled", "Azurefilm", "3DO", "Meltbro", "Material4Print", "GratKit", "iFilament", "3dk.Berlin", "Winkle",
          "Fillamentum", "R3D", "Kingfil", "Snapmaker", "Anker", "Voxelab", "Yousu", "Duramic", "Gizmo Dorks", "Ninjatek"]
_MK = {re.sub(r"[^a-z0-9]", "", m.lower()): m for m in MARKEN}
_MK.update({"3djayo": "Jayo", "bambulab": "Bambu Lab", "bambu": "Bambu Lab", "sirayatech": "Siraya Tech", "qidi": "QIDI TECH",
            "devildesign": "Devil Design", "eolas": "Eolas Prints", "eonobyamazon": "Eono", "3djake": "3DJAKE",
            "colorfabb": "colorFabb", "extrudr®": "Extrudr"})
# Namen, die in Titeln nur als „passt für …“ vorkommen
_KOMPAT = r"(?:kompatibel|compatible|passend|passt|geeignet|für|for|fit)\s+(?:mit|with|für|for)?\s*"


def _mk_schluessel(t):
    return re.sub(r"[^a-z0-9]", "", str(t or "").lower())


def _marke(titel, verkaeufer):
    t = re.sub(_KOMPAT + r"[^,]*", " ", titel, flags=re.I)
    anfang = " ".join(re.findall(r"[\w®.+-]+", t)[:3])
    for wort in re.findall(r"[\w®.+-]+(?:\s+[\w.]+)?", anfang):
        for k in (_mk_schluessel(wort), _mk_schluessel(wort.split()[0])):
            if k in _MK:
                return _MK[k]
    v = _mk_schluessel(re.sub(r"\b(official|store|shop|direct|eu|de|online|offizieller|flagship|filament)\b", "", str(verkaeufer or ""), flags=re.I))
    for k, m in _MK.items():
        if v and (v == k or v.startswith(k)) and len(k) >= 3:
            return m
    for k, m in sorted(_MK.items(), key=lambda x: -len(x[0])):
        if len(k) >= 4 and re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", _mk_schluessel_wortweise(t)):
            return m
    v = re.sub(r"\b(official|store|shop|direct|eu|de|online|flagship)\b", "", str(verkaeufer or ""), flags=re.I).strip(" -")
    return v if v and not re.search(r"amazon|aliexpress", v, re.I) else ""


def _mk_schluessel_wortweise(t):
    w = [_mk_schluessel(x) for x in str(t).split()]
    return " ".join(w + [a + b for a, b in zip(w, w[1:])])


# ---------------------------------------------------------------- Material und Besonderheiten
_MATERIAL = [
    ("PEBA", r"\bPEBA\b"), ("PCABS", r"\bPC[- ]?ABS\b"), ("PAHT", r"\bPAHT\b"),
    ("PA", r"\bPA(?:6|12)?(?:[- ](?:CF|GF))?\b|\bNylon\b"), ("PETG", r"\bPETG\b"), ("PET", r"\bPET\b(?![- ]?G)"),
    ("PLA+", r"\bPLA\s?\+|\bPLA\s?Plus\b|\bPLAPlus\b"), ("APLA", r"\bAPLA\b"), ("PLAx", r"\bPLAx\b"), ("ABSx", r"\bABSx\b"),
    ("ABS+", r"\bABS\s?\+|\bABS\s?Plus\b"), ("ABS", r"\bABS\b"), ("ASA", r"\bASA\b"), ("TPU", r"\bTPU\b"),
    ("HIPS", r"\bHIPS\b"), ("PC", r"\bPC\b"), ("PVA", r"\bPVA\b"), ("PMMA", r"\bPMMA\b"),
    ("BDP", r"\bBDP\b|Greentec"), ("PLA", r"\bPLA\b|PolyTerra|Panchroma"),
]
_BES = [("Seide", r"\bsilk\b|seide|seidig|silky"), ("Holz", r"\bwood\b|\bholz\b"), ("Marmor", r"marmor|marble"),
        ("Glitzer", r"glitzer|glitter|sparkle"), ("Galaxy", r"\bgalaxy\b"), ("Metallic", r"metallic"),
        ("Leuchtend", r"glow|leucht"), ("Matt", r"\bmatt(?:e|iert)?\b|polyterra|frosted"),
        ("HF", r"high[- ]?speed|hochgeschwindigkeit|speedy|high[- ]?flow|\bHF\b"),
        ("CF", r"kohlefaser|carbon|[- ]CF\b|\bCF\d*\b"), ("GF", r"glasfaser|glass fiber|[- ]GF\b|\bGF\b")]
# Für den Abgleich wichtig (anders = andere Sorte); Matt/HF/Metallic weichen im Lager oft ab und zählen nicht
_BES_WICHTIG = {"Seide", "Holz", "Marmor", "CF", "GF", "Leuchtend"}

# ---------------------------------------------------------------- Farben
_FARBEN = ["schwarz", "black", "weiß", "weiss", "white", "grau", "grey", "gray", "silber", "silver", "rot", "red", "blau",
           "blue", "grün", "gruen", "green", "gelb", "yellow", "orange", "lila", "violett", "violet", "purple", "pink", "rosa",
           "rose", "magenta", "braun", "brown", "beige", "gold", "bronze", "kupfer", "copper", "türkis", "turquoise", "teal",
           "transparent", "clear", "natur", "natural", "creme", "cream", "elfenbein", "ivory", "anthrazit", "oliv", "olive",
           "mint", "banana", "peach", "lavender", "coffee", "kaffee", "khaki", "navy", "cyan", "aqua", "limette", "lime",
           "limegreen", "smaragdgrün", "indigo", "bordeaux", "burgundy", "terracotta", "sand", "alu", "aluminium",
           "holzfarbe", "walnuss", "glow", "mehrfarbig", "regenbogen", "rainbow", "kürbisoran", "kürbisorange",
           "mistelgrün", "indigoviol", "dunkelgrau", "hellgrau", "hellblau", "dunkelblau", "dunkelrot", "dunkelgrün",
           "hellgrün", "blaugrau", "weltraumgrau", "feuerrot", "feuerwehrauto", "knochen", "klar", "mitternacht", "skin",
           "grünblau", "blaugrün", "kastanie", "chestnut", "telegrau", "wasserblau", "brilliantrot", "anthrazitgrau",
           "aluminium", "fossil", "lava", "sapphire", "lavender", "banana", "peach", "magic", "apricot", "aprikose",
           "olive", "oliv", "kiefer", "pine", "salbei", "sage", "taupe", "champagner", "champagne", "koralle", "coral", "lachs", "salmon"]
_VOR = r"(?:hell|dunkel|neon|pastell|matt|metallic|transparent|solid|solide|kaltes|kalt|knochen|feuerwehrauto|spitze|army|light|dark|" \
       r"military|frosted|deep|sky|space|silk|ice|cool|warm|jet|galaxy)"
_FARB_RE = re.compile(r"(?:\b" + _VOR + r"[\s-]+){0,2}(?:" + "|".join(sorted(map(re.escape, _FARBEN), key=len, reverse=True)) + r")\w*", re.I)
_WEG = re.compile(r"\b(1[.,]75 ?mm|\d+[.,]?\d*\s?(?:kg|g|gr)\b|spule|spool|rolle|filament|refill|stück|1st|pack)\b", re.I)


def _farbe_aus(titel, marke):
    t = re.sub(r"\s*-?\s*\b3\s?D[- ]?(?:Drucker|Druck|Printer)[- ]?(?:Filament)?\b\s*-?", " - ", titel, flags=re.I)
    t = re.sub(r"(?:\s*-\s*){2,}", " - ", t)
    # extrudr: „(1.1kg) SCHWARZ (RGB …)“, „(1.1kg)"ORANGE"“, „Greentec PRO Silber -“, „(750gr) - NEON ORANGE (RAL2005)“
    m = re.search(r"\(\d[\d.,]*\s?(?:kg|gr?)\)\s*(?:-\s*)?\"?([^\"(]+?)\"?\s*(?:\(RGB|\(RAL|-|$)", t, re.I)
    if marke == "Extrudr" and m:
        f = m.group(1)
        f = re.sub(r"^(Greentec PRO|Wood/Holz/FICHTE|Dark Wood/Holz/FICHTE)\s*", lambda x: "Holz " if "Wood" in x.group(0) and "Dark" not in x.group(0) else ("Dunkles Holz " if "Dark" in x.group(0) else ""), f, flags=re.I)
        f = re.sub(r"\s*-\s*.*$", "", f).strip()
        if f:
            return _schoen(f)
    m = re.search(r"\(([A-ZÄÖÜa-zäöüß ]+?)\s*\((?:black|white|red|blue|green|grey|gray|yellow)\)", t)
    if m:
        return _schoen(m.group(1))
    # englische Dopplungen „Blau (blue)“ weg
    t = re.sub(r"\s*\((?:black|white|red|blue|green|grey|gray|yellow|orange|silver|natural)\)", "", t, flags=re.I)
    # „PolyTerra PLA Fossil Grey - 1.75mm“, „PolyLite ASA Dark Grey 1,75 mm“, „ASA Hellgrau 1,75 mm“
    m = re.search(r"\b(?:PLA|PETG|ASA|ABS|TPU|PLAx|ABSx)\s+((?:(?!Filament|Plus|Matte?\b)[A-ZÄÖÜ][\wäöüß-]*\s?){1,3}?)\s*(?:-\s*1[.,]75|1[.,]75\s?mm|·|/\s*\d|\s-\s|\d+\s?kg)", t)
    if m and _FARB_RE.search(m.group(1)) or (m and len(m.group(1).split()) <= 3 and marke in ("Polymaker", "3DJAKE", "Nobufil")):
        return _schoen(m.group(1))
    # „1,75mm Alu-Grau - 1KG“, „1.75mm Schwarz 1.1KG“
    m = re.search(r"1[.,]75\s?mm\s+([A-ZÄÖÜ][\wäöüß -]{1,25}?)\s*(?:-\s|\d[\d.,]*\s?kg)", t, re.I)
    if m and _FARB_RE.search(m.group(1)) and not re.search(r"PLA|PETG|ABS|ASA|TPU|Filament", m.group(1), re.I):
        return _schoen(m.group(1))
    # „Silk Gold PLA“
    m = re.search(r"\b(?:Silk|Seide)\s+([A-ZÄÖÜ][a-zäöüß]+)\s+PLA", t)
    if m and _FARB_RE.search(m.group(1)):
        return _schoen(m.group(1))
    # zwei Farben „Schwarz/Weiß“ (Doppelpack)
    m = re.search(r"\b([A-ZÄÖÜ][a-zäöüß]+)/([A-ZÄÖÜ][a-zäöüß]+)\b", t)
    if m and all(_FARB_RE.fullmatch(x) for x in m.groups()) and farb_schluessel(m.group(1)) != farb_schluessel(m.group(2)) \
            and not re.search(r"red/rot|green/grün|violett/lila|copper/kupfer", m.group(0), re.I):
        return m.group(1) + "+" + m.group(2)
    # Mehrere Farben in einem Set: „Schwarz+Weiß“
    m = re.search(r"((?:[A-ZÄÖÜ][a-zäöüß]+\s?\+\s?){1,12}[A-ZÄÖÜ][a-zäöüß]+)", t)
    if m and "+" in m.group(1) and all(_FARB_RE.fullmatch(x.strip()) for x in re.split(r"\s?\+\s?", m.group(1))):
        return "+".join(_schoen(x) for x in re.split(r"\s?\+\s?", m.group(1)))
    # Letzter Abschnitt nach Komma, wenn er eine Farbe enthält
    teile = [x.strip() for x in re.split(r",|·|\|", t) if x.strip()]
    for teil in reversed(teile[1:] if len(teile) > 1 else teile):
        rein = _WEG.sub(" ", teil)
        rein = re.sub(r"\d*[.,]?\d+\s?mm|\b(?:polyterra|polylite|panchroma|" + re.escape(marke or "-") + r")\b", " ", rein, flags=re.I).strip(" -()/")
        if rein and _FARB_RE.search(rein) and len(rein) <= 30:
            rein = re.sub(r"^(?:PLA|PETG|ABS|ASA|TPU|PLA\+|PETG Matt|Matt|Matte)\s+", "", rein, flags=re.I)
            rein = re.sub(r"\b(95A|TPU|PLA\+?|PETG|ABS\+?|ASA|APLA|Matte?|Zähigkeit|Spitze(?= Grün)X)\b", " ", rein, flags=re.I).strip(" -/")
            if rein and _FARB_RE.search(rein):
                return _schoen(rein)
    treffer = list(_FARB_RE.finditer(t))
    if treffer:
        return _schoen(treffer[-1].group(0))
    return ""


_KAPUTT = {"Kürbisoran": "Kürbisorange", "Indigoviol": "Indigoviolett", "Feuerwehraut": "Feuerwehrauto Rot", "Kaltes Wei": "Kaltes Weiß"}


def _schoen(f):
    f = re.sub(r"\b3\s?D[- ]?(?:Drucker|Druck|Printer|Printing)?[- ]?(?:Filament|Material)?\b|\bFilament\b|\bDrucker\b", " ", str(f), flags=re.I)
    f = re.sub(r"\b(?:PLAx|ABSx|PLA\+?|PETG|ABS\+?|ASA|TPU|APLA|CF|GF)\b(?=\s+\S)", " ", str(f), flags=re.I) if len(str(f).split()) > 1 else str(f)
    f = re.sub(r"/?\s*\d+\s?x\s.*$|\bBundle\b", "", f, flags=re.I)
    f = re.sub(r"\s+", " ", f).strip(" -,.()\"+/")
    f = re.sub(r"\s*/\s*.*$", "", f) if re.search(r"\w/\w", f) else f  # „HELLFIRE RED/ROT“ → erste Angabe
    f = " ".join(w if w in ("RAL", "CF", "GF", "HT", "UV", "RGB") else (w[:1].upper() + w[1:].lower()) for w in f.split(" ") if w)
    f = re.sub(r"(?<=\w)-(\w)", lambda m: "-" + m.group(1).upper(), f)
    return _KAPUTT.get(f, f)


_SYN = {"black": "schwarz", "white": "weiss", "weiß": "weiss", "grey": "grau", "gray": "grau", "silver": "silber", "red": "rot",
        "blue": "blau", "green": "gruen", "grün": "gruen", "yellow": "gelb", "purple": "lila", "violet": "violett", "brown": "braun",
        "clear": "transparent", "natural": "natur", "cream": "creme", "copper": "kupfer", "turquoise": "tuerkis", "türkis": "tuerkis",
        "bone": "knochen", "fire engine": "feuerwehrauto", "feuerrot": "feuerwehrauto rot", "cold": "kaltes", "kalt": "kaltes",
        "space": "weltraum", "light": "hell", "dark": "dunkel", "lime": "limette", "rose": "rosa", "orange": "orange",
        "coffee": "kaffee", "roasted chestnut": "geroestete kastanie", "geröstete kastanie": "geroestete kastanie",
        "glow yellow": "leuchtgelb", "luminous yellow": "leuchtgelb", "aluminum": "aluminium"}


def farb_schluessel(f):
    """Farbname → Vergleichsschlüssel (Deutsch/Englisch gleich, Füllwörter weg)."""
    t = str(f or "").lower()
    t = re.sub(r"panchroma matte|polyterra|\bsolid(?:e|es)?\b|\bmatt[e]?\b|\bfrosted\b|\(.*?\)|\d{5}", " ", t)
    for a, b in sorted(_SYN.items(), key=lambda x: -len(x[0])):
        t = re.sub(r"(?<![a-zäöü])" + re.escape(a) + r"(?![a-zäöü])", b, t)
    t = t.replace("ß", "ss").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    t = re.sub(r"[^a-z]+", "", t)
    t = t.replace("feuerwehrautorot", "feuerwehrauto").replace("knochenweiss", "knochen")
    return t


# ---------------------------------------------------------------- Gewicht, Refill, „ist das Filament?“
def _gewicht(titel, marke):
    t = titel.replace(",", ".")
    m = re.search(r"\((\d+(?:\.\d+)?)\s?kg\)", t, re.I) or re.search(r"(\d+(?:\.\d+)?)\s?kg\b", t, re.I)
    g = None
    if m:
        g = float(m.group(1)) * 1000
    m2 = re.search(r"\(?(\d{3,4})\s?(?:gr|g)\)?\b", t, re.I)
    if (g is None or g > 3000) and m2 and 200 <= int(m2.group(1)) <= 3000:
        g = int(m2.group(1))
    if g is None:
        g = 1100 if marke == "Jayo" else 1000
    # 1,1-kg-Spulen gibt es nur bei Jayo – Extrudr u. a. schreiben „(1.1kg)“ in den Titel, liefern aber 1 kg
    if marke != "Jayo" and 1050 <= g <= 1150:
        g = 1000
    return int(round(g))


def _ist_filament(titel):
    t = titel.lower()
    if re.search(r"ptfe|teflon|schlauch|\brohr\b|\btube\b|extruder(?!.*\d\s?kg)|düse|nozzle|hotend|hot-end|heatbreak|sensor|"
                 r"halter|trockner|dryer|aufbewahr|bondic|reinigung|kartusche|bowden|gehäuse|housing|drive gear|prusa mini|kleber|klebstoff|"
                 r"glue|kleb|spray|druckbett|druckplatte|build plate|pei\b", t):
        return False
    if not any(re.search(rx, titel, re.I) for _, rx in _MATERIAL):
        return False
    if re.search(r"\b(ram|ssd|cpu|intel|ryzen|mini pc|laptop|notebook|monitor)\b", t):
        return False
    return bool(re.search(r"filament|refill|spulenlos|\d\s?kg|\d{3}\s?g", t))


# ---------------------------------------------------------------- Posten einer Rechnung erkennen
def posten_erkennen(quelle, r):
    """r: Rechnung (JSON aus der Rechnungsliste). Gibt je Filament-Posten einen erkannten Eintrag zurück."""
    aus = []
    datum, bestellung = str(r.get("d") or ""), str(r.get("o") or "")
    shop = r.get("shop") or RECHNUNG_QUELLEN_ALLE.get(quelle) or quelle
    for it in r.get("items") or []:
        it = list(it) + [None] * 6
        if quelle == "bambu":
            name, var, anzahl, summe, code, kat = it[:6]
            if not (kat == "Filament" or (kat is None and re.match(r"^(PLA|PETG|ABS|ASA|PAHT|PA6|PC|TPU|PET|PPS|PPA|PVA|Support)\b", str(name or ""), re.I))):
                continue
            anzahl = int(_zahl(anzahl, 1) or 1)
            e = _bambu_posten(str(name or ""), str(var or ""), str(code or ""))
            e.update(anzahl=anzahl, preis=round(_zahl(summe) / max(1, anzahl), 2), titel=f"{name} {var}".strip(), artikel=str(code or ""))
        else:
            titel, verkaeufer, anzahl, preis, art, erst = it[:6]
            titel = str(titel or "")
            if erst or not _ist_filament(titel):
                continue
            anzahl = int(_zahl(anzahl, 1) or 1)
            preis = _zahl(preis)
            if quelle == "andere":
                preis = preis / max(1, anzahl)  # andere Shops: Gesamtpreis der Zeile
            e = titel_erkennen(titel, verkaeufer)
            mal = re.search(r"\b(\d{1,2})\s?x\s?1[.,]?000\s?g|\b(\d)\s?er[- ]?pack|\b(\d)\s?packs?\b", titel, re.I)
            if mal and "+" not in e["farbe"]:
                k = int(next(g for g in mal.groups() if g))
                preis, anzahl = preis / k, anzahl * k
            e.update(anzahl=anzahl, preis=round(preis, 2), titel=titel, artikel=str(art or ""))
        e.update(quelle=quelle, shop=shop, datum=datum, bestellung=bestellung)
        # Sets mit mehreren Farben („Schwarz+Weiß“) → je Farbe ein Posten
        farben = [f for f in str(e.get("farbe") or "").split("+") if f]
        if len(farben) > 1:
            g_je = e["gewicht"] if e["gewicht"] <= 1250 else max(500, int(round(e["gewicht"] / len(farben) / 100.0)) * 100)
            for f in farben:
                aus.append(dict(e, farbe=f, gewicht=g_je, preis=round(e["preis"] / len(farben), 2)))
        else:
            aus.append(e)
    return aus


def _material(t):
    for m, rx in (("APLA", r"\bAPLA\b"), ("PLAx", r"\bPLAx\b"), ("ABSx", r"\bABSx\b")):
        if re.search(rx, t):
            return m
    t = re.sub(r"(?:als|than|statt|wie)\s+PLA\s?\+?", " ", t, flags=re.I)  # „Bessere Leistung als PLA+“
    best = None
    for m, rx in _MATERIAL:
        f = re.search(rx, t, re.I)
        if f and (best is None or f.start() < best[0] or (f.start() == best[0] and len(f.group(0)) > best[1])):
            best = (f.start(), len(f.group(0)), m)
    return best[2] if best else ""


def titel_erkennen(titel, verkaeufer=""):
    marke = _marke(titel, verkaeufer)
    t_ohne_kompat = re.sub(_KOMPAT + r"[^,]*", " ", titel, flags=re.I)
    material = _material(t_ohne_kompat)
    bes = [b for b, rx in _BES if re.search(rx, t_ohne_kompat, re.I)]
    if material in ("PLA+", "ABS+") and "Matt" in bes and not re.search(r"\bmatt", titel, re.I):
        bes.remove("Matt")
    if re.search(r"PolyTerra|Panchroma", titel, re.I) and "Matt" not in bes:
        bes.append("Matt")
    if re.search(r"Coextrusion|dual|zweifarb", titel, re.I) and "Seide" in bes:
        bes.append("Dual")
    farbe = _farbe_aus(titel, marke)
    refill = bool(re.search(r"refill|refilament|spulenlos|spool-?less|nachfüll", titel, re.I))
    return {"hersteller": marke, "material": material, "besonderheiten": bes, "farbe": farbe,
            "gewicht": _gewicht(titel, marke), "refill": refill}


_BAMBU_LINIE = [(r"^PLA Basic", "PLA", ["Basic"]), (r"^PLA Matte", "PLA", ["Matt"]), (r"^PLA Metal", "PLA", ["Metallic"]),
                (r"^PLA Silk", "PLA", ["Seide"]), (r"^PLA Sparkle", "PLA", ["Glitzer"]), (r"^PLA Tough\+", "PLA", ["Tough+"]),
                (r"^PLA Galaxy", "PLA", ["Glitzer", "Glänzend"]), (r"^PLA Wood", "PLA+", ["Holz"]), (r"^PLA-CF", "PLA", ["CF"]),
                (r"^ABS-GF", "ABS", ["GF"]), (r"^ASA-CF", "ASA", ["CF"]), (r"^ABS", "ABS", []), (r"^ASA", "ASA", []),
                (r"^PC FR", "PC", []), (r"^PC", "PC", []), (r"^PETG Basic", "PETG", ["Basic"]), (r"^PETG Translucent", "PETG", ["Transparent"]),
                (r"^PETG HF", "PETG", ["HF"]), (r"^PETG-CF", "PETG", ["CF"]), (r"^PETG Matte", "PETG", ["Matt"]), (r"^PAHT-CF", "PAHT-CF", ["CF"]),
                (r"^TPU", "TPU", []), (r"^PLA", "PLA", []), (r"^PETG", "PETG", [])]


def _bambu_posten(name, var, code):
    material, bes = "", []
    for rx, m, b in _BAMBU_LINIE:
        if re.search(rx, name, re.I):
            material, bes = m, list(b)
            break
    # Die Farbe steht je nach Bestelljahr an anderer Stelle: „Gelb (41400) / Filament mit Spule / 1 kg“ (neu),
    # „Refill / 1kg / Matte Lemon Yellow (11400)“ oder „Filament with spool / 1 kg / Black (HEX Code #000000)“ (2023/24)
    teile = [x.strip() for x in var.split("/") if x.strip()]
    sonst = re.compile(r"^(filament\s+(with|mit)\s+spo?o?le?|refill|nachfüll\w*|spool|spule|\d+(?:[.,]\d+)?\s?kg|\d+\s?kg\s?\*\s?\d+)$", re.I)
    farbteil = next((t for t in teile if re.search(r"\(\d{5}\)|\(hex code", t, re.I)), None) or next((t for t in teile if not sonst.match(t)), "")
    m = re.search(r"\((\d{5})\)", farbteil)
    if m and not code:
        code = m.group(1)
    farbe = re.sub(r"\s*\((\d{5}|hex code[^)]*)\)", "", farbteil, flags=re.I).strip()
    farbe = re.sub(r"^(matte|matt)\s+", "", farbe, flags=re.I).strip()  # „Matte Lemon Yellow“ → im Lager „PLA Matt · Lemon Yellow“
    if material and re.match(re.escape(material.split("-")[0]) + r"\s+", farbe, re.I):
        farbe = farbe[len(material.split("-")[0]):].strip()  # „ABS Black“ → „Black“
    refill = bool(re.search(r"refill|nachfüll", var, re.I))
    g = re.search(r"(\d+(?:[.,]\d+)?)\s?kg", var)
    return {"hersteller": "Bambu Lab", "material": material, "besonderheiten": bes, "farbe": farbe,
            "gewicht": int(float(g.group(1).replace(",", ".")) * 1000) if g else 1000, "refill": refill, "fcode": code}


# ---------------------------------------------------------------- Abgleich mit dem Lager
def _mat_familie(m):
    m = str(m or "").upper().replace(" ", "")
    m = {"PLA+": "PLA", "PLAX": "PLA", "APLA": "PLA", "ABS+": "ABS", "ABSX": "ABS", "PLAPLUS": "PLA"}.get(m, m)
    return m.replace("-CF", "").replace("-GF", "")


def _lager():
    aus = []
    for it in liste_lesen(ENT):
        d = _desc(it)
        if not d or d.get("typ"):
            continue
        aus.append({"uid": it["uid"], "summary": it["summary"], "d": d, "hk": _mk_schluessel(d.get("hersteller")),
                    "mf": _mat_familie(d.get("material")), "fk": farb_schluessel(d.get("farbe")),
                    "bw": {str(b) for b in (d.get("besonderheiten") or []) if str(b) in _BES_WICHTIG} |
                          ({"CF"} if "CF" in str(d.get("material") or "").upper() else set()) |
                          ({"GF"} if "GF" in str(d.get("material") or "").upper() else set())})
    return aus


def abgleichen(e, lager):
    """Passende Sorte im Lager finden (oder None)."""
    if e.get("fcode"):
        for l in lager:
            if str(l["d"].get("fcode") or "") == str(e["fcode"]):
                return l
    hk, mf, fk = _mk_schluessel(e["hersteller"]), _mat_familie(e["material"]), farb_schluessel(e["farbe"])
    if not (hk and mf and fk):
        return None
    bw = {b for b in e["besonderheiten"] if b in _BES_WICHTIG}
    kand = [l for l in lager if l["hk"] == hk and l["mf"] == mf and l["bw"] == bw and l["fk"] and
            (l["fk"] == fk or l["fk"].endswith(fk) or fk.endswith(l["fk"]))]
    mat = str(e["material"]).upper()
    em, eh = "Matt" in e["besonderheiten"], "HF" in e["besonderheiten"]

    def art(l):
        b = {str(x) for x in (l["d"].get("besonderheiten") or [])}
        return str(l["d"].get("material") or "").upper(), "Matt" in b, "HF" in b
    # streng: gleiches Material (PLA ≠ PLA+), Matt gleich
    streng = [l for l in kand if art(l)[0] == mat and art(l)[1] == em]
    if not streng:
        # locker: Titel lassen „matt“/„PLA+“ oft weg – aber nie eine HF-/Matt-Linie für einen schlichten Posten nehmen,
        # wenn die Lagersorte HF ist und der Posten nicht (z. B. Jayo PETG ≠ Jayo PETG Matt HF)
        nah = lambda a, b: a == b or {a, b} in ({"PLA", "PLA+"}, {"ABS", "ABS+"})  # APLA, PLAx usw. bleiben eigene Sorten
        streng = [l for l in kand if nah(art(l)[0], mat) and not (art(l)[2] and not eh) and not (em and not art(l)[1])]
    if not streng:
        return None
    streng.sort(key=lambda l: (l["fk"] != fk, art(l)[0] != mat, (l["d"].get("ausfuehrung") == "refill") != e["refill"],
                               abs(_zahl(l["d"].get("gewicht"), 1000) - e["gewicht"])))
    return streng[0]


def _hex(e):
    """Farbwert aus der Filament-Datenbank (Hersteller + Farbname), sonst grob nach Farbwort."""
    try:
        with open(fdb_pfad(), encoding="utf-8") as f:
            db = json.load(f)
        marken = {i for i, b in enumerate(db.get("b", [])) if _mk_schluessel(b) == _mk_schluessel(e["hersteller"])}
        linien = {i: l for i, l in enumerate(db.get("l", [])) if l[0] in marken}
        fk = farb_schluessel(e["farbe"])
        for c in db.get("c", []):
            if c[0] in linien and farb_schluessel(c[1]) == fk and _mat_familie(linien[c[0]][1]) == _mat_familie(e["material"]):
                return c[2]
    except Exception:
        pass
    grob = [("schwarz", "#1a1a1a"), ("weiss", "#f2f2f2"), ("knochen", "#e8dcc8"), ("dunkelgrau", "#4a4a4a"), ("hellgrau", "#c0c0c0"),
            ("grau", "#8a8a8a"), ("silber", "#c4c4c8"), ("rot", "#c62828"), ("blau", "#1e5bb8"), ("tuerkis", "#30c0b8"),
            ("gruen", "#2e8b3a"), ("gelb", "#f2c500"), ("orange", "#f08a00"), ("lila", "#7b3fa0"), ("violett", "#6a3fa0"),
            ("pink", "#e0559a"), ("rosa", "#f0a8c0"), ("braun", "#7a4a2a"), ("gold", "#c9a227"), ("bronze", "#a0703a"),
            ("kupfer", "#b5653a"), ("transparent", "#e8eef0"), ("natur", "#efe6d2"), ("creme", "#f1e6cc"), ("holz", "#a0703a")]
    fk = farb_schluessel(e["farbe"])
    return next((h for k, h in grob if k in fk), "#808080")


def _neuer_eintrag(e, menge):
    d = {"v": 2, "hersteller": e["hersteller"], "material": e["material"], "farbe": e["farbe"], "hex": _hex(e),
         "besonderheiten": [b for b in e["besonderheiten"]], "gewicht": e["gewicht"], "spulen": menge["spulen"],
         "refills": menge["refills"], "reste": [], "codes": [], "codes_refill": [], "durchmesser": 1.75,
         "ausfuehrung": "refill" if menge["refills"] and menge["refills"] >= menge["spulen"] else "spule",
         "preis": _je_kg(e["preis"], e["gewicht"]), "preis_datum": e["datum"], "preis_quelle": f"{e['shop']}-Rechnung",
         "gekauft": {"shop": e["shop"], "datum": e["datum"], "bestellung": e["bestellung"], "artikel": e["titel"][:160]},
         "pruefen": f"Aus {e['shop']}-Rechnung vom {_datum_de(e['datum'])} übernommen – beim Verwenden prüfen (Sorte, Farbe, Bestand)",
         "pruefen_seit": time.strftime("%Y-%m-%d")}
    if e.get("fcode"):
        d["fcode"] = e["fcode"]
    return d


def _je_kg(preis_spule, gewicht):
    """Das Lager rechnet in €/kg: Spulenpreis auf ein Kilo umrechnen (1,1-kg-Spule für 42 € → 38,18 €/kg)."""
    if not preis_spule:
        return None
    return round(float(preis_spule) / (max(100.0, float(gewicht or 1000)) / 1000.0), 2)


def _datum_de(d):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(d or ""))
    return f"{m.group(3)}.{m.group(2)}.{m.group(1)}" if m else str(d or "")


def _summary(d):
    from_bes = " ".join([d.get("hersteller") or "", d.get("material") or ""] + list(d.get("besonderheiten") or [])).strip()
    g = int(d.get("gewicht") or 1000)
    gt = "" if g == 1000 else (" · " + (str(g / 1000).replace(".", ",").rstrip("0").rstrip(",") + " kg" if g >= 1000 else f"{g} g"))
    return from_bes + (" · " + d["farbe"] if d.get("farbe") else "") + gt


# ---------------------------------------------------------------- Ablauf
def zugang(quelle=None, nur_fehlende=False, probe=True, bestellungen=None, ab=None, ohne=None):
    """Rechnungen abgleichen.
    nur_fehlende: vorhandene Sorten nicht anfassen (fürs einmalige Nachtragen alter Rechnungen).
    bestellungen: nur diese Bestellnummern (je Quelle), sonst alle. ab: nur Rechnungen ab diesem Datum."""
    lager = _lager()
    quellen = [quelle] if quelle else list(RECHNUNG_QUELLEN_ALLE)
    erg = {"neu": {}, "dazu": [], "vorhanden": [], "unklar": [], "probe": probe, "bestellungen": []}
    for q in quellen:
        for it in liste_lesen("rechnungen_" + q):
            r = _desc(it)
            if not r.get("o") or (bestellungen is not None and f"{q}:{r['o']}" not in bestellungen):
                continue
            if ab and str(r.get("d") or "") < ab:
                continue
            erg["bestellungen"].append(f"{q}:{r['o']}")
            for e in posten_erkennen(q, r):
                if ohne and _mk_schluessel(e["hersteller"]) in {_mk_schluessel(x) for x in ohne}:
                    continue
                kurz = f"{e['datum']} · {e['titel'][:90]}"
                if not (e["hersteller"] and e["material"] and e["farbe"]):
                    fehlt = [n for n, w in (("Hersteller", e["hersteller"]), ("Material", e["material"]), ("Farbe", e["farbe"])) if not w]
                    erg["unklar"].append({"posten": kurz, "anzahl": e["anzahl"], "fehlt": fehlt, "bestellung": e["bestellung"], "quelle": q})
                    continue
                l = abgleichen(e, lager)
                if l:
                    if nur_fehlende:
                        erg["vorhanden"].append({"posten": kurz, "lager": l["summary"]})
                    else:
                        erg["dazu"].append({"posten": kurz, "lager": l["summary"], "uid": l["uid"], "anzahl": e["anzahl"],
                                            "refill": e["refill"], "e": e})
                    continue
                key = (_mk_schluessel(e["hersteller"]), str(e["material"]).upper(), tuple(sorted(e["besonderheiten"])),
                       farb_schluessel(e["farbe"]), e["gewicht"])
                n = erg["neu"].setdefault(key, {"e": e, "spulen": 0, "refills": 0, "posten": []})
                n["spulen"] += e["anzahl"]
                n["refills"] += e["anzahl"] if e["refill"] else 0
                n["posten"].append(kurz)
                if e["datum"] >= n["e"]["datum"]:
                    n["e"] = e  # jüngster Kauf bestimmt Preis und Herkunft
    if not probe:
        _anwenden(erg)
    return _bericht(erg)


def _anwenden(erg):
    for key, n in erg["neu"].items():
        d = _neuer_eintrag(n["e"], n)
        liste_aendern(ENT, "add_item", {"item": _summary(d), "description": json.dumps(d, ensure_ascii=False)})
    for x in erg["dazu"]:
        it = next((i for i in liste_lesen(ENT) if i["uid"] == x["uid"]), None)
        if not it:
            continue
        d = _desc(it)
        e = x["e"]
        d["spulen"] = int(_zahl(d.get("spulen"), 0)) + x["anzahl"]
        if x["refill"]:
            d["refills"] = int(_zahl(d.get("refills"), 0)) + x["anzahl"]
        if e.get("preis") and (not d.get("preis_datum") or str(d.get("preis_datum")) <= e["datum"]):
            d.pop("preis_herkunft", None)
            d.update(preis=_je_kg(e["preis"], _zahl(d.get("gewicht"), 1000) or 1000), preis_datum=e["datum"], preis_quelle=f"{e['shop']}-Rechnung")
        d["gekauft"] = {"shop": e["shop"], "datum": e["datum"], "bestellung": e["bestellung"], "artikel": e["titel"][:160]}
        liste_aendern(ENT, "update_item", {"item": it["uid"], "description": json.dumps(d, ensure_ascii=False)})


def _bericht(erg):
    return {"probe": erg["probe"],
            "neu": sorted([{"sorte": _summary(_neuer_eintrag(n["e"], n)), "spulen": n["spulen"], "refills": n["refills"],
                            "posten": n["posten"][:6]} for n in erg["neu"].values()], key=lambda x: x["sorte"].lower()),
            "dazu": [{k: v for k, v in x.items() if k != "e"} for x in erg["dazu"]],
            "vorhanden": erg["vorhanden"], "unklar": erg["unklar"], "bestellungen": len(erg["bestellungen"]),
            "_bestellungen": erg["bestellungen"]}


# ---------------------------------------------------------------- Abgleich Rechnungen ↔ Lager (Ansicht in SL)
ABGLEICH_KEY = "abgleich_erledigt"


def _abgleich_erledigt():
    d, _ = daten_lesen(ABGLEICH_KEY)
    return d if isinstance(d, dict) else {}


def _abgleich_rechnen():
    """Alle Rechnungen gegen das Lager halten: fehlende Sorten, Posten ohne Farbe, Sorten mit weniger Rollen als gekauft."""
    lager = _lager()
    fehlt, unklar, gekauft, posten_je, passend = {}, {}, {}, {}, 0
    # Bestellungen, auf die schon eine Lager-Sorte verweist (z. B. von Hand angelegt „Farbe nachtragen“)
    im_lager = {str((_desc(i).get("gekauft") or {}).get("bestellung") or "") for i in liste_lesen(ENT)} - {""}
    for q in RECHNUNG_QUELLEN_ALLE:
        for it in liste_lesen("rechnungen_" + q):
            r = _desc(it)
            if not r.get("o"):
                continue
            for e in posten_erkennen(q, r):
                kurz = f"{e['datum']} · {e['shop'] or q} · {e['titel'][:80]}"
                if not (e["hersteller"] and e["material"] and e["farbe"]):
                    if str(r["o"]) in im_lager:
                        continue
                    k = f"unklar:{q}:{r['o']}:{_mk_schluessel(e['titel'])[:60]}"
                    u = unklar.setdefault(k, {"key": k, "typ": "unklar", "titel": e["titel"][:120], "anzahl": 0, "e": e,
                                              "posten": [], "fehlt": [n for n, w in (("Hersteller", e["hersteller"]), ("Material", e["material"]), ("Farbe", e["farbe"])) if not w]})
                    u["anzahl"] += e["anzahl"]
                    u["posten"].append(kurz)
                    continue
                l = abgleichen(e, lager)
                if l:
                    passend += 1
                    gekauft[l["uid"]] = gekauft.get(l["uid"], 0) + e["anzahl"]
                    posten_je.setdefault(l["uid"], []).append(kurz)
                    continue
                k = "fehlt:" + "|".join([_mk_schluessel(e["hersteller"]), str(e["material"]).upper(), ",".join(sorted(e["besonderheiten"])),
                                         farb_schluessel(e["farbe"]), str(e["gewicht"])])
                n = fehlt.setdefault(k, {"key": k, "typ": "fehlt", "e": e, "spulen": 0, "refills": 0, "posten": []})
                n["spulen"] += e["anzahl"]
                n["refills"] += e["anzahl"] if e["refill"] else 0
                n["posten"].append(kurz)
                if e["datum"] >= n["e"]["datum"]:
                    n["e"] = e
    weniger = []
    for it in liste_lesen(ENT):
        if it["uid"] not in gekauft:
            continue
        d = _desc(it)
        im_lager = int(_zahl(d.get("spulen"), 0))
        if gekauft[it["uid"]] > im_lager:
            k = f"weniger:{it['uid']}:{gekauft[it['uid']]}"  # neue Käufe öffnen den Posten wieder
            weniger.append({"key": k, "typ": "weniger", "uid": it["uid"], "sorte": it["summary"], "gekauft": gekauft[it["uid"]],
                            "lager": im_lager, "posten": sorted(posten_je[it["uid"]], reverse=True)})
    return fehlt, unklar, weniger, passend


def abgleich_offen():
    fehlt, unklar, weniger, passend = _abgleich_rechnen()
    erl = _abgleich_erledigt()
    raus = lambda x: {k: v for k, v in x.items() if k != "e"}
    f = []
    for n in fehlt.values():
        d = _neuer_eintrag(n["e"], n)
        f.append(dict(raus(n), sorte=_summary(d), hex=d.get("hex", ""), posten=sorted(n["posten"], reverse=True)[:6]))
    u = [dict(raus(x), posten=sorted(x["posten"], reverse=True)[:6], hersteller=x["e"]["hersteller"], material=x["e"]["material"]) for x in unklar.values()]
    offen = lambda l: [x for x in l if x["key"] not in erl]
    return {"fehlt": sorted(offen(f), key=lambda x: x["sorte"].lower()), "unklar": sorted(offen(u), key=lambda x: x["posten"][0], reverse=True),
            "weniger": sorted(offen(weniger), key=lambda x: x["posten"][0], reverse=True), "passend": passend,
            "erledigt": {"verbraucht": sum(1 for v in erl.values() if v.get("s") == "verbraucht"),
                         "ignoriert": sum(1 for v in erl.values() if v.get("s") == "ignoriert")}}


def abgleich_aktion(key, was):
    """was: „ist_da“ (ins Lager übernehmen), „verbraucht“ oder „ignorieren“. Gibt einen Satz für die Meldung zurück."""
    if was not in ("ist_da", "verbraucht", "ignorieren"):
        raise ValueError("Unbekannte Aktion")
    heute = time.strftime("%d.%m.%Y")
    text = "Erledigt"
    if was == "ist_da":
        fehlt, unklar, weniger, _ = _abgleich_rechnen()
        if key in fehlt:
            n = fehlt[key]
            d = _neuer_eintrag(n["e"], n)
            d.update(pruefen="Aus dem Rechnungsabgleich übernommen – beim Verwenden prüfen", pruefen_seit=heute)
            liste_aendern(ENT, "add_item", {"item": _summary(d), "description": json.dumps(d, ensure_ascii=False)})
            text = f"{_summary(d)}: {n['spulen']} {'Rolle' if n['spulen'] == 1 else 'Rollen'} ins Lager übernommen"
        elif key in unklar:
            u = unklar[key]
            e = u["e"]
            d = {"v": 2, "hersteller": e["hersteller"] or "Unbekannt", "material": e["material"] or "?", "besonderheiten": e["besonderheiten"],
                 "farbe": "Farbe nachtragen", "hex": "#9e9e9e", "gewicht": e["gewicht"] or 1000, "spulen": u["anzahl"], "refills": 0, "reste": [],
                 "codes": [], "codes_refill": [], "durchmesser": 1.75, "ausfuehrung": "refill" if e["refill"] else "spule",
                 "gekauft": {"shop": e["shop"], "datum": e["datum"], "bestellung": e["bestellung"], "artikel": e["titel"][:160]},
                 "pruefen": f"{u['anzahl']} {'Rolle' if u['anzahl'] == 1 else 'Rollen'} aus der Rechnung vom {_datum_de(e['datum'])} – "
                            f"{', '.join(u['fehlt'])} stand nicht auf der Rechnung. Bitte nachtragen.", "pruefen_seit": heute}
            if e.get("preis"):
                d.update(preis=_je_kg(e["preis"], d["gewicht"]), preis_datum=e["datum"], preis_quelle=f"{e['shop']}-Rechnung")
            liste_aendern(ENT, "add_item", {"item": _summary(d), "description": json.dumps(d, ensure_ascii=False)})
            text = f"{_summary(d)} angelegt – Farbe bitte nachtragen"
        else:
            w = next((x for x in weniger if x["key"] == key), None)
            if not w:
                raise KeyError("Posten nicht mehr offen")
            it = next((i for i in liste_lesen(ENT) if i["uid"] == w["uid"]), None)
            if not it:
                raise KeyError("Sorte nicht gefunden")
            d = _desc(it)
            d["spulen"] = w["gekauft"]
            d.update(pruefen=f"Laut Rechnungen {w['gekauft']} Rollen – im Abgleich als vorhanden bestätigt, beim Verwenden prüfen", pruefen_seit=heute)
            liste_aendern(ENT, "update_item", {"item": it["uid"], "description": json.dumps(d, ensure_ascii=False)})
            text = f"{it['summary']}: jetzt {w['gekauft']} Rollen"
    elif was == "verbraucht":
        text = "Als verbraucht vermerkt"
    else:
        text = "Ausgeblendet"
    erl = _abgleich_erledigt()
    erl[key] = {"s": {"ist_da": "da", "verbraucht": "verbraucht", "ignorieren": "ignoriert"}[was], "t": time.strftime("%Y-%m-%d %H:%M")}
    daten_schreiben(ABGLEICH_KEY, erl, "abgleich")
    return text


# ---------------------------------------------------------------- Automatisch bei neuen Rechnungen
def zugang_stand():
    s, _ = daten_lesen(RECHNUNG_ZUGANG_KEY)
    return s if isinstance(s, dict) else {}


def zugang_auto_lauf():
    """Neue Rechnungen seit dem Einschalten abgleichen. Beim ersten Lauf gelten alle vorhandenen als erledigt."""
    if not einstellungen().get("zugang_auto", True):
        return None
    if not _zugang_lock.acquire(blocking=False):
        return None
    try:
        s = zugang_stand()
        erledigt = set(s.get("erledigt") or [])
        alle = set()
        for q in RECHNUNG_QUELLEN_ALLE:
            for it in liste_lesen("rechnungen_" + q):
                r = _desc(it)
                if r.get("o"):
                    alle.add(f"{q}:{r['o']}")
        if not s.get("seit"):
            s = {"seit": time.strftime("%Y-%m-%d %H:%M"), "erledigt": sorted(alle), "laeufe": []}
            daten_schreiben(RECHNUNG_ZUGANG_KEY, s)
            return None
        offen = alle - erledigt
        if not offen:
            return None
        b = zugang(probe=False, bestellungen=offen)
        s["erledigt"] = sorted(erledigt | offen)
        lauf = {"zeit": time.strftime("%Y-%m-%d %H:%M"), "neu": [x["sorte"] + f" ({x['spulen']}×)" for x in b["neu"]],
                "dazu": [f"{x['lager']} +{x['anzahl']}" for x in b["dazu"]], "unklar": [x["posten"] for x in b["unklar"]]}
        if lauf["neu"] or lauf["dazu"] or lauf["unklar"]:
            s["laeufe"] = ([lauf] + list(s.get("laeufe") or []))[:20]
            teile = []
            if lauf["dazu"]:
                teile.append("Ins Lager gebucht: " + ", ".join(lauf["dazu"][:8]))
            if lauf["neu"]:
                teile.append("Neue Sorten (bitte prüfen): " + ", ".join(lauf["neu"][:8]))
            if lauf["unklar"]:
                teile.append(f"{len(lauf['unklar'])} Posten ohne erkennbare Farbe – bitte von Hand eintragen")
            try:
                melden({"typ": "toast", "text": "Rechnung ins Lager übernommen"})
            except Exception:
                pass
            print("Zugang aus Rechnungen: " + " · ".join(teile), flush=True)
        daten_schreiben(RECHNUNG_ZUGANG_KEY, s)
        return lauf
    finally:
        _zugang_lock.release()


# ---------------------------------------------------------------- Käufe von Hand nachtragen (einmalig)
# Käufe ohne Rechnung im eigenen Konto (z. B. über das Amazon-Konto der Freundin). Jeder Eintrag wird genau einmal
# gebucht (gemerkt unter HAND_NACHTRAG_KEY): passende Sorte bekommt die Spulen dazu, sonst wird sie neu angelegt.
# Alles bekommt den Vermerk „Prüfen“, damit es beim Verwenden kontrolliert wird.
HAND_NACHTRAG_KEY = "_hand_nachtrag"
_FREUNDIN = "Amazon (Konto der Freundin)"
HAND_KAEUFE = [
    {"id": "fx-gf-schwarz-2026", "sorte": "Filaxix PETG GF · Black", "anzahl": 15, "preis": 26.99, "datum": "2026-01-30",
     "bestellung": "303-7137646-5742700, 303-7199982-6196322, 303-0720748-4496362",
     "artikel": "Filaxix Glasfaser PETG Filament 1,75 mm Schwarz (3 × 5 Rollen)",
     "neu": {"hersteller": "Filaxix", "material": "PETG", "besonderheiten": ["GF"], "farbe": "Black", "gewicht": 1000}},
    {"id": "tm-water-blue-2025", "sorte": "TINMORRY PETG Matt GF · Water Blue", "anzahl": 2, "preis": 24.99, "datum": "2025-12-19",
     "artikel": "TINMORRY Glasfaser PETG Filament Wasserblau (2 Bestellungen)",
     "neu": {"hersteller": "TINMORRY", "material": "PETG", "besonderheiten": ["Matt", "GF"], "farbe": "Water Blue", "gewicht": 1000}},
    {"id": "tm-frosted-grey-2025", "sorte": "TINMORRY PETG Matt GF · Frosted Grey", "anzahl": 2, "preis": 22.99, "datum": "2025-12-19",
     "artikel": "TINMORRY Glasfaserverstärktes PETG Grau",
     "neu": {"hersteller": "TINMORRY", "material": "PETG", "besonderheiten": ["Matt", "GF"], "farbe": "Frosted Grey", "gewicht": 1000}},
    {"id": "tm-frosted-beige-2025", "sorte": "TINMORRY PETG Matt GF · Frosted Beige", "anzahl": 2, "preis": 22.99, "datum": "2025-12-19",
     "artikel": "TINMORRY Glasfaserverstärktes PETG Beige",
     "neu": {"hersteller": "TINMORRY", "material": "PETG", "besonderheiten": ["Matt", "GF"], "farbe": "Frosted Beige", "gewicht": 1000}},
    {"id": "esun-plus-rot-2023", "sorte": "eSUN PLA · Fire Engine Red", "anzahl": 1, "preis": 19.99, "datum": "2023-11-26",
     "artikel": "eSUN PLA+ Filament 1,75 mm Rot",
     "neu": {"hersteller": "eSUN", "material": "PLA+", "besonderheiten": [], "farbe": "Fire Engine Red", "gewicht": 1000}},
    {"id": "esun-plus-beige-2023", "sorte": "eSUN PLA · Bone White", "anzahl": 1, "preis": 19.99, "datum": "2023-11-26",
     "artikel": "eSUN PLA+ Filament 1,75 mm Beige", "hinweis": "Farbe prüfen: Beige oder Bone White",
     "neu": {"hersteller": "eSUN", "material": "PLA+", "besonderheiten": [], "farbe": "Beige", "gewicht": 1000}},
    {"id": "esun-matt-khaki-2023", "anzahl": 1, "preis": 21.99, "datum": "2023-11-26",
     "artikel": "eSUN Upgraded Matte PLA (ePLA-Matte) Hell Khaki 1 kg",
     "neu": {"hersteller": "eSUN", "material": "PLA", "besonderheiten": ["Matt"], "farbe": "Hell Khaki", "gewicht": 1000}},
    {"id": "jayo-petg-transparent-2025", "sorte": "Jayo PETG · Transparent", "anzahl": 2, "datum": "2025-01-19",
     "artikel": "JAYO PETG Filament 1,75 mm Transparent 1,1 kg",
     "neu": {"hersteller": "Jayo", "material": "PETG", "besonderheiten": [], "farbe": "Transparent", "gewicht": 1100}},
    {"id": "eryone-petg-weiss-2020", "anzahl": 1, "datum": "2020-09-28", "artikel": "ERYONE PETG 1,75 mm Weiß",
     "neu": {"hersteller": "ERYONE", "material": "PETG", "besonderheiten": [], "farbe": "Weiß", "gewicht": 1000}},
    {"id": "esun-plus-weiss-2020", "anzahl": 1, "datum": "2020-09-28", "artikel": "eSUN PLA+ Filament 1,75 mm Weiß",
     "neu": {"hersteller": "eSUN", "material": "PLA+", "besonderheiten": [], "farbe": "Weiß", "gewicht": 1000}},
    {"id": "sunlu-petg-weiss-2020", "anzahl": 1, "datum": "2020-09-28", "artikel": "SUNLU PETG 1,75 mm Weiß",
     "neu": {"hersteller": "Sunlu", "material": "PETG", "besonderheiten": [], "farbe": "Weiß", "gewicht": 1000}},
    {"id": "geeetech-petg-weiss-2020", "anzahl": 1, "datum": "2020-09-28", "artikel": "GEEETECH PETG 1,75 mm Weiß",
     "neu": {"hersteller": "Geeetech", "material": "PETG", "besonderheiten": [], "farbe": "Weiß", "gewicht": 1000}},
    {"id": "sunlu-petg-schwarz-2020", "sorte": "Sunlu PETG · Black", "anzahl": 1, "datum": "2020-09-06",
     "artikel": "SUNLU PETG 1,75 mm Schwarz",
     "neu": {"hersteller": "Sunlu", "material": "PETG", "besonderheiten": [], "farbe": "Black", "gewicht": 1000}},
]


def hand_nachtrag():
    """Noch nicht gebuchte HAND_KAEUFE ins Lager übernehmen. Gibt die gebuchten Zeilen zurück."""
    stand, _ = daten_lesen(HAND_NACHTRAG_KEY)
    erledigt = set((stand or {}).get("erledigt") or []) if isinstance(stand, dict) else set()
    offen = [k for k in HAND_KAEUFE if k["id"] not in erledigt]
    if not offen:
        return []
    gebucht = []
    with _zugang_lock:
        for k in offen:
            e = dict(k["neu"], refill=False, preis=k.get("preis"), datum=k["datum"], bestellung=k.get("bestellung", ""),
                     titel=k["artikel"], shop=_FREUNDIN, quelle="hand")
            lager = _lager()
            ziel = next((l for l in lager if l["summary"].strip().lower() == str(k.get("sorte") or "").strip().lower()), None) \
                if k.get("sorte") else None
            ziel = ziel or abgleichen(e, lager)
            vermerk = f"Kauf über {_FREUNDIN} vom {_datum_de(k['datum'])} nachgetragen – beim Verwenden prüfen" + \
                (f" ({k['hinweis']})" if k.get("hinweis") else "")
            if ziel:
                it = next((i for i in liste_lesen(ENT) if i["uid"] == ziel["uid"]), None)
                if not it:
                    continue
                d = _desc(it)
                d["spulen"] = int(_zahl(d.get("spulen"), 0)) + k["anzahl"]
                if k.get("preis") and (not d.get("preis_datum") or str(d.get("preis_datum")) <= k["datum"]):
                    d.pop("preis_herkunft", None)
                    d.update(preis=_je_kg(k["preis"], _zahl(d.get("gewicht"), 1000) or 1000), preis_datum=k["datum"],
                             preis_quelle=_FREUNDIN)
                d["gekauft"] = {"shop": _FREUNDIN, "datum": k["datum"], "bestellung": e["bestellung"], "artikel": k["artikel"][:160]}
                d["pruefen"], d["pruefen_seit"] = vermerk, time.strftime("%Y-%m-%d")
                liste_aendern(ENT, "update_item", {"item": it["uid"], "description": json.dumps(d, ensure_ascii=False)})
                gebucht.append(f"{it['summary']} +{k['anzahl']}")
            else:
                d = _neuer_eintrag(dict(e, preis=k.get("preis") or 0), {"spulen": k["anzahl"], "refills": 0})
                if not k.get("preis"):
                    for f in ("preis", "preis_datum", "preis_quelle"):
                        d.pop(f, None)
                d["pruefen"] = vermerk
                liste_aendern(ENT, "add_item", {"item": _summary(d), "description": json.dumps(d, ensure_ascii=False)})
                gebucht.append(f"{_summary(d)} neu ({k['anzahl']}×)")
            erledigt.add(k["id"])
            daten_schreiben(HAND_NACHTRAG_KEY, {"erledigt": sorted(erledigt), "zuletzt": time.strftime("%Y-%m-%d %H:%M")})
    if gebucht:
        print("Käufe nachgetragen: " + ", ".join(gebucht), flush=True)
        try:
            melden({"typ": "toast", "text": f"{len(gebucht)} Käufe ins Lager nachgetragen (bitte prüfen)"})
        except Exception:
            pass
    return gebucht


# ---------------------------------------------------------------- 1,1 kg nur bei Jayo (einmalige Korrektur)
GEWICHT_KORR_KEY = "_gewicht_11kg_korrigiert"


def gewicht_korrigieren():
    """Sorten, die fälschlich mit 1,1 kg angelegt wurden (alles außer Jayo), auf 1 kg setzen. Läuft einmal.
    Der Kilopreis aus Rechnungen war durch 1,1 geteilt – er wird mit umgerechnet."""
    stand, _ = daten_lesen(GEWICHT_KORR_KEY)
    if stand:
        return []
    geaendert = []
    for it in liste_lesen(ENT):
        d = _desc(it)
        if not d or d.get("typ") or _mk_schluessel(d.get("hersteller")) == "jayo":
            continue
        if not 1050 <= _zahl(d.get("gewicht"), 1000) <= 1150:
            continue
        d["gewicht"] = 1000
        if d.get("preis") and "Rechnung" in str(d.get("preis_quelle") or ""):
            d["preis"] = round(_zahl(d["preis"]) * 1.1, 2)
        liste_aendern(ENT, "update_item", {"item": it["uid"], "rename": _summary(d) if it["summary"] == _summary(dict(d, gewicht=1100)) else it["summary"],
                                           "description": json.dumps(d, ensure_ascii=False)})
        geaendert.append(it["summary"])
    daten_schreiben(GEWICHT_KORR_KEY, {"zeit": time.strftime("%Y-%m-%d %H:%M"), "sorten": geaendert})
    if geaendert:
        print("Auf 1 kg korrigiert: " + ", ".join(geaendert), flush=True)
    return geaendert


def hand_nachtrag_start():
    time.sleep(30)  # erst Datenbank und Lager bereit
    try:
        gewicht_korrigieren()
    except Exception as e:
        fehler_log("Gewicht korrigieren:", e)
    try:
        hand_nachtrag()
    except Exception as e:
        fehler_log("Käufe nachtragen:", e)
