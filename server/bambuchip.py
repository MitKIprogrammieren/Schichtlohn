"""Bambu-Lab-Chip → Lager: Die Waage liest Material, Farbe und Gewicht vom Chip einer Bambu-Rolle und schickt sie her.
Gibt es die Sorte schon (gleiche Artikelnummer oder gleiche Linie und Farbe), bekommt sie die Chip-Nummer –
sonst entsteht eine neue Sorte mit einer Spule. Danach erkennt die Waage die Rolle beim Auflegen."""
import json
import re
import time

from kern import *  # noqa: F401,F403
from einstellungen import *  # noqa: F401,F403
from kern import _db_lock, _desc, _zahl  # noqa: F401
from zugang import _BAMBU_LINIE, _lager, _summary  # noqa: F401
from zugang import abgleichen
from waagen import nfc_tag_zuordnen
from bambufarben import BAMBU_FARBEN


def _hex_abstand(a, b):
    try:
        x = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
        y = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    except (ValueError, TypeError, IndexError):
        return 10 ** 6
    return sum((p - q) ** 2 for p, q in zip(x, y))


def bambu_farbe(material_id, variante, hexwert):
    """Eintrag aus der Bambu-Farbliste: erst über den Farbcode vom Chip („A00-K0“ → K0), sonst die nächste Farbe derselben Linie."""
    mid = str(material_id or "").upper()
    code = str(variante or "").split("-")[-1].upper() if "-" in str(variante or "") else ""
    linie = [z for z in BAMBU_FARBEN if z[0] == mid]
    treffer = next((z for z in linie if code and z[1] == code), None)
    if treffer:
        return treffer
    if linie and hexwert:
        z = min(linie, key=lambda z: _hex_abstand(z[6], hexwert))
        if _hex_abstand(z[6], hexwert) < 1200:
            return z
    return None


def _material(linie):
    for rx, m, b in _BAMBU_LINIE:
        if re.search(rx, linie or "", re.I):
            return m, list(b)
    return "", []


def _int(x, unten, oben):
    try:
        v = int(float(x))
    except (TypeError, ValueError):
        return None
    return v if unten <= v <= oben else None


def bambu_chip_anlegen(rumpf):
    """rumpf = {"tag": Chip-Nummer, "bambu": {material_id, variante, typ, detail, farbe (RRGGBBAA), gewicht, …}}.
    Liefert {"ok", "text", "sorte", "neu"}."""
    tag = re.sub(r"[^0-9A-F]", "", str(rumpf.get("tag") or "").upper())[:32]
    b = rumpf.get("bambu") if isinstance(rumpf.get("bambu"), dict) else {}
    if not tag or not b:
        raise Fehler(400, "Chip-Nummer oder Chip-Daten fehlen")
    hexwert = "#" + re.sub(r"[^0-9A-Fa-f]", "", str(b.get("farbe") or ""))[:6].upper()
    if len(hexwert) != 7:
        hexwert = ""
    z = bambu_farbe(b.get("material_id"), b.get("variante"), hexwert)
    linie = (z[3] if z else "") or str(b.get("detail") or b.get("typ") or "")
    material, bes = _material(linie)
    if not material:
        material = str(b.get("typ") or "").strip()[:20]
    if not material:
        raise Fehler(400, "Material auf dem Chip nicht lesbar")
    gewicht = _int(b.get("gewicht"), 100, 5000) or 1000
    e = {"hersteller": "Bambu Lab", "material": material, "besonderheiten": bes, "farbe": z[4] if z else "",
         "gewicht": gewicht, "refill": False, "fcode": z[2] if z else ""}
    with _db_lock:
        # Chip schon bei einer Sorte? Dann nichts tun.
        for it in liste_lesen(ENT):
            d = _desc(it)
            if tag in [str(t).upper() for t in (d.get("nfc") or [])]:
                return {"ok": True, "text": f"Rolle gehört schon zu {it['summary']}", "sorte": it["uid"], "neu": False}
        vorhanden = abgleichen(e, _lager()) if e["farbe"] or e["fcode"] else None
        if vorhanden:
            nfc_tag_zuordnen(vorhanden["uid"], tag)
            return {"ok": True, "text": f"Rolle zu {vorhanden['summary']} gelegt", "sorte": vorhanden["uid"], "neu": False}
        d = {"v": 2, "hersteller": "Bambu Lab", "material": material, "besonderheiten": bes,
             "farbe": e["farbe"] or (hexwert or "Unbekannt"), "hex": (z[6] if z else hexwert) or "#808080",
             "gewicht": gewicht, "spulen": 1, "refills": 0, "reste": [], "codes": [], "codes_refill": [],
             "durchmesser": 2.85 if 2.5 < _zahl(b.get("durchmesser"), 1.75) < 3.2 else 1.75,
             "ausfuehrung": "spule", "nfc": [tag], "bambu_id": str(b.get("material_id") or "")[:12],
             "gekauft": {"quelle": "Bambu-Chip", "datum": time.strftime("%Y-%m-%d")}}
        if e["fcode"]:
            d["fcode"] = e["fcode"]
        for k, u, o in (("trocknen_c", 30, 120), ("trocknen_h", 1, 48)):
            v = _int(b.get(k), u, o)
            if v:
                d[k] = v
        if not z:
            d["pruefen"] = "Farbe auf dem Bambu-Chip nicht in der Bambu-Farbliste – Farbname bitte nachtragen"
            d["pruefen_seit"] = time.strftime("%Y-%m-%d")
        name = _summary(d)
        liste_aendern(ENT, "add_item", {"item": name, "description": json.dumps(d, ensure_ascii=False)})
        neu = next((it for it in liste_lesen(ENT) if tag in [str(t).upper() for t in (_desc(it).get("nfc") or [])]), None)
    return {"ok": True, "text": f"{name} angelegt", "sorte": neu["uid"] if neu else "", "neu": True}
