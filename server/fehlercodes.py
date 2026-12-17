"""Fehlercodes der Bambu-Drucker (HMS und Druckfehler) mit Bambus eigener Erklärung auf Deutsch.

Die Texte stammen aus Bambu Studio (resources/hms/hms_de_*.json, fehlende auf Englisch) und liegen
zusammengefasst in fehlercodes_de.json.gz. Dazu der Link zur Bambu-Wiki-Seite mit der ausführlichen Anleitung.
"""
import gzip
import json
import os

_DATEN = None
ABGEBROCHEN = "0300400C"  # „Die Aufgabe wurde abgebrochen“ – von Hand gestoppt, kein Fehler
STUFEN = {1: "fehler", 2: "warnung", 3: "hinweis", 4: "hinweis"}


def _daten():
    global _DATEN
    if _DATEN is None:
        try:
            with gzip.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fehlercodes_de.json.gz"), "rt", encoding="utf-8") as f:
                _DATEN = json.load(f)
        except (OSError, ValueError):
            _DATEN = {"hms": {}, "err": {}}
    return _DATEN


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _familie(modell):
    m = str(modell or "").lower()
    return "h2" if m.startswith(("h2", "x2")) else "x1"


def anzeige(ecode):
    """0700200000020001 → 0700-2000-0002-0001, 0300400C → 0300-400C"""
    e = str(ecode).upper()
    return "-".join(e[i:i + 4] for i in range(0, len(e), 4))


def hms(attr, code, modell=""):
    e = "%08X%08X" % (_int(attr) & 0xFFFFFFFF, _int(code) & 0xFFFFFFFF)
    text = _daten()["hms"].get(e, "")
    return {"art": "hms", "code": anzeige(e), "text": text or "Unbekannter Fehlercode – Bambu hat dazu keinen Text.",
            "stufe": STUFEN.get(int(e[8:12], 16), "warnung"),
            "link": "https://wiki.bambulab.com/en/%s/troubleshooting/hmscode/%s" % (_familie(modell), "_".join(anzeige(e).split("-")))}


def druckfehler(nummer, modell=""):
    e = "%08X" % (_int(nummer) & 0xFFFFFFFF)
    text = _daten()["err"].get(e, "")
    return {"art": "fehler", "code": anzeige(e), "text": text or "Unbekannter Fehlercode – Bambu hat dazu keinen Text.",
            "stufe": "fehler", "link": "https://wiki.bambulab.com/en/hms/error-code"}


def aktuelle(p, modell=""):
    """Alle Fehler, die der Drucker gerade meldet (HMS-Liste und print_error), ohne doppelte."""
    aus, gesehen = [], set()
    for h in (p.get("hms") or []):
        if isinstance(h, dict):
            x = hms(h.get("attr"), h.get("code"), modell)
            if x["code"] not in gesehen:
                gesehen.add(x["code"])
                aus.append(x)
    pe = _int(p.get("print_error"))
    # print_error bleibt nach dem Druckende stehen – nur zeigen, solange der Drucker deswegen steht
    if pe and str(p.get("gcode_state") or "").upper() in ("PAUSE", "FAILED") and "%08X" % (pe & 0xFFFFFFFF) != ABGEBROCHEN:
        x = druckfehler(pe, modell)
        if x["code"] not in gesehen:
            aus.append(x)
    return aus
