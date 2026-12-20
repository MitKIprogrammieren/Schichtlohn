"""Live-3D-Ansicht des laufenden Drucks: Bahnen aus der Druckdatei (.3mf) und die geschätzte Stelle der Düse.

Der Drucker meldet nur die Schicht, nicht die Position der Düse. Innerhalb einer Schicht wird sie deshalb aus Weg und
Geschwindigkeit im G-Code gerechnet; bei jedem Schichtwechsel wird neu abgeglichen und das Tempo aus den letzten
Schichten nachgeführt. Pausen und Filamentwechsel zählen nicht mit.

Die Bahnen gehen gepackt an die App (20 Byte je Bahn, siehe BAHN); bei großen Drucken nur die Hülle aller Schichten
und alle Bahnen rund um die aktuelle Schicht.
"""
import io
import json
import math
import os
import re
import threading
import time
import zipfile

import numpy as np

import einmessen

# x/y/z in 1/100 mm, x/y um RAND verschoben (Spülstellen liegen teils außerhalb der Platte); t = Sekunde, in der die Bahn fertig ist
RAND = 20
BAHN = np.dtype([("x0", "<u2"), ("y0", "<u2"), ("x1", "<u2"), ("y1", "<u2"), ("z", "<u2"), ("b", "u1"), ("h", "u1"),
                 ("t", "<f4"), ("farbe", "u1"), ("art", "u1"), ("schicht", "<u2")])
MAX_BAHNEN = 400_000
VOR, NACH = 8, 4  # Schichten mit allen Bahnen vor und nach der aktuellen
BETT = {"a1mini": (180, 180), "h2d": (350, 320), "h2s": (340, 320), "h2c": (330, 320)}
INNEN = ("inner wall", "sparse infill", "internal solid infill", "gap infill", "internal bridge")
AUS = ("custom",)

_RE_WERT = re.compile(r"([XYZEFIJR])(-?\d*\.?\d+)")
_RE_SCHICHT = re.compile(r";\s*layer num/total_layer_count:\s*(\d+)")
_RE_OBJ = re.compile(r";\s*(?:start printing object, unique label id:\s*(\d+)|printing object .*?\bid:\s*(\d+))")
_RE_OBJ_ENDE = re.compile(r";\s*stop printing object")


def _bogen(x0, y0, x1, y1, i, j, links):
    """Kreisbogen (G2/G3) in kurze Geraden zerlegen → Punkte ohne den Startpunkt."""
    cx, cy, r = x0 + i, y0 + j, math.hypot(i, j)
    if r < 1e-4:
        return [(x1, y1)]
    a, b = math.atan2(y0 - cy, x0 - cx), math.atan2(y1 - cy, x1 - cx)
    w = b - a
    if links and w <= 1e-6:
        w += 2 * math.pi
    elif not links and w >= -1e-6:
        w -= 2 * math.pi
    schritt = 2 * math.acos(max(0.0, 1 - 0.04 / r)) if r > 0.04 else 1.0
    n = max(1, min(180, math.ceil(abs(w) / max(schritt, 0.02))))
    return [(cx + r * math.cos(a + w * k / n), cy + r * math.sin(a + w * k / n)) for k in range(1, n)] + [(x1, y1)]


def bahnen_lesen(daten, platte=None):
    """3MF (Bytes oder Dateipfad) → {"b": Bahnen, "obj": Objekt je Bahn, "start": {schicht: t}, "ende": t, "bett": (x, y) oder None}
    oder None, wenn kein G-Code drin ist."""
    with zipfile.ZipFile(io.BytesIO(daten) if isinstance(daten, bytes) else daten) as z:
        namen = sorted(n for n in z.namelist() if re.fullmatch(r"Metadata/plate_\d+\.gcode", n))
        if not namen:
            return None
        wunsch = f"Metadata/plate_{platte}.gcode"
        teile, objekte, start, bett = [], [], {}, None
        puffer, opuf = [], []
        x = y = zh = e_alt = t = 0.0
        tempo, absolut_e, relativ = 50.0, False, False
        schicht, zaehler, nummer_da = 0, 0, False
        breite, hoehe, werkzeug, art, aus, obj = 0.42, 0.2, 0, 0, False, 0

        def leeren():
            if puffer:
                teile.append(np.array(puffer, dtype=np.float32))
                objekte.append(np.array(opuf, dtype=np.int32))
                puffer.clear()
                opuf.clear()

        with z.open(wunsch if wunsch in namen else namen[0]) as roh:
            for zeile in io.TextIOWrapper(roh, encoding="utf-8", errors="replace"):
                c = zeile[:1]
                if c == ";":
                    if zeile.startswith("; FEATURE:"):
                        f = zeile[10:].strip().lower()
                        art, aus = (1 if f in INNEN else 0), f in AUS
                    elif zeile.startswith("; LINE_WIDTH:"):
                        breite = float(zeile[13:].strip() or 0.42)
                    elif zeile.startswith("; LAYER_HEIGHT:"):
                        hoehe = float(zeile[15:].strip() or 0.2)
                    elif zeile.startswith("; CHANGE_LAYER"):
                        zaehler += 1
                        if not nummer_da:
                            schicht = zaehler
                            start.setdefault(schicht, t)
                    elif zeile.startswith("; printable_area"):
                        p = re.findall(r"(-?[\d.]+)x(-?[\d.]+)", zeile)
                        if p:
                            bett = (max(float(a) for a, _ in p), max(float(b) for _, b in p))
                    else:
                        m = _RE_SCHICHT.match(zeile)
                        if m:
                            schicht, nummer_da = int(m.group(1)), True
                            start.setdefault(schicht, t)
                            continue
                        m = _RE_OBJ.match(zeile)
                        if m:
                            obj = int(m.group(1) or m.group(2))
                        elif _RE_OBJ_ENDE.match(zeile):
                            obj = 0
                    continue
                if c == "G":
                    befehl = zeile[:3]
                    if befehl in ("G1 ", "G0 ", "G2 ", "G3 "):
                        w = dict(_RE_WERT.findall(zeile.split(";", 1)[0]))
                        if "F" in w:
                            tempo = max(1.0, float(w["F"]) / 60)
                        nx, ny, nz = float(w.get("X", 0 if relativ else x)), float(w.get("Y", 0 if relativ else y)), float(w.get("Z", 0 if relativ else zh))
                        if relativ:
                            nx, ny, nz = x + nx, y + ny, zh + nz
                        e = 0.0
                        if "E" in w:
                            e = float(w["E"])
                            if absolut_e:
                                e, e_alt = e - e_alt, e
                        if befehl in ("G2 ", "G3 ") and ("I" in w or "J" in w):
                            punkte = _bogen(x, y, nx, ny, float(w.get("I", 0)), float(w.get("J", 0)), befehl == "G3 ")
                        else:
                            punkte = [(nx, ny)]
                        malen = e > 0 and schicht > 0 and not aus and (nx != x or ny != y or len(punkte) > 1)
                        for px, py in punkte:
                            l = math.hypot(px - x, py - y)
                            t += l / tempo
                            if malen and l > 0.005:
                                puffer.append((x, y, px, py, nz, breite, hoehe, t, werkzeug, art, schicht))
                                opuf.append(obj)
                            x, y = px, py
                        if not punkte or nz != zh:
                            t += abs(nz - zh) / tempo
                        zh = nz
                        if len(puffer) >= 50000:
                            leeren()
                    elif befehl == "G90":
                        relativ = False
                    elif befehl == "G91":
                        relativ = True
                    elif befehl == "G92":
                        m = re.search(r"E(-?\d*\.?\d+)", zeile)
                        if m:
                            e_alt = float(m.group(1))
                elif c == "T":
                    m = re.match(r"T(\d+)\b", zeile)
                    if m and int(m.group(1)) < 64:
                        werkzeug = int(m.group(1))
                elif c == "M":
                    if zeile.startswith("M82"):
                        absolut_e = True
                    elif zeile.startswith("M83"):
                        absolut_e = False
        leeren()
    if not teile:
        return None
    a = np.concatenate(teile)
    del teile
    b = np.zeros(len(a), dtype=BAHN)
    for i, n in enumerate(("x0", "y0", "x1", "y1")):
        b[n] = np.clip(np.rint((a[:, i] + RAND) * 100), 0, 65535)
    b["z"] = np.clip(np.rint(a[:, 4] * 100), 0, 65535)
    b["b"] = np.clip(np.rint(a[:, 5] * 100), 5, 255)
    b["h"] = np.clip(np.rint(a[:, 6] * 100), 4, 255)
    obj = np.concatenate(objekte)
    # art: Bit 0 = innen liegende Bahn, Bits 1–7 = laufende Nummer des Teils (für den Umriss je Teil)
    b["t"], b["farbe"], b["schicht"] = a[:, 7], a[:, 8], np.clip(a[:, 10], 0, 65535)
    b["art"] = a[:, 9].astype(np.uint8) | ((np.unique(obj, return_inverse=True)[1].reshape(-1) % 127).astype(np.uint8) << 1)
    return {"b": b, "obj": obj, "start": start, "ende": t, "bett": bett}


def ohne_uebersprungene(g, skip):
    """Übersprungene Teile ab der Schicht weglassen, in der sie übersprungen wurden. skip = {objekt: schicht}"""
    b = g["b"]
    if not skip:
        return b
    ok = np.ones(len(b), dtype=bool)
    for o, s in skip.items():
        ok &= ~((g["obj"] == o) & (b["schicht"] > s))
    return b[ok]


def _verdichten(b, toleranz):
    """Aufeinanderfolgende kurze Stücke derselben Linie zusammenfassen, bis sie toleranz (mm) lang sind."""
    if len(b) < 2:
        return b
    weiter = np.zeros(len(b), dtype=bool)  # schließt an die Bahn davor an
    weiter[1:] = ((b["x0"][1:] == b["x1"][:-1]) & (b["y0"][1:] == b["y1"][:-1]) & (b["schicht"][1:] == b["schicht"][:-1])
                  & (b["farbe"][1:] == b["farbe"][:-1]) & (b["art"][1:] == b["art"][:-1]))
    dx, dy = b["x1"].astype(np.float64) - b["x0"], b["y1"].astype(np.float64) - b["y0"]
    weg = np.cumsum(np.hypot(dx, dy)) / 100
    zug = np.cumsum(~weiter)
    anfang = np.flatnonzero(~weiter)
    vor = np.concatenate(([0.0], weg[:-1]))
    stueck = np.floor((vor - vor[anfang][zug - 1]) / toleranz)
    neu = ~weiter
    neu[1:] |= stueck[1:] != stueck[:-1]
    i = np.flatnonzero(neu)
    j = np.concatenate((i[1:], [len(b)])) - 1
    out = b[i].copy()
    for n in ("x1", "y1", "t"):
        out[n] = b[n][j]
    return out


def auswahl(b, schicht, hoechstens=MAX_BAHNEN):
    """Bahnen so ausdünnen, dass ein Handy sie flüssig zeigt → (bahnen, letzte Schicht mit allen Bahnen oder 0 = überall alle)."""
    if len(b) <= hoechstens:
        return b, 0
    von, bis = schicht - NACH, schicht + VOR
    for tol in (0, 0.4, 0.8, 1.5, 3, 6):
        nah = (b["schicht"] >= von) & (b["schicht"] <= bis)
        x = b[nah | (b["art"] & 1 == 0)]
        if tol:
            x = _verdichten(x, tol)
        if len(x) <= hoechstens:
            return x, bis
    for n in (2, 3, 4, 6, 8, 12, 16):  # sehr hohe Drucke: fern der Düse nur jede n-te Schicht, dafür entsprechend dicker
        nah = (x["schicht"] >= von) & (x["schicht"] <= bis)
        y = x[nah | (x["schicht"] % n == 0)].copy()
        fern = (y["schicht"] < von) | (y["schicht"] > bis)
        y["h"][fern] = np.clip(y["h"][fern].astype(int) * n, 4, 255)
        if len(y) <= hoechstens:
            break
    return y, bis


class Takt:
    """Wie lange läuft die aktuelle Schicht schon, und wie schnell ist der Drucker gegenüber der Rechnung?"""

    def __init__(self):
        self.schicht, self.aktiv, self.zuletzt, self.laeuft = None, 0.0, None, False
        self.ganz = False       # Schicht von Anfang an gesehen?
        self.dauern = {}        # {schicht: gemessene Sekunden}

    def melden(self, schicht, laeuft, jetzt):
        if self.zuletzt is not None and self.laeuft:
            self.aktiv += max(0.0, jetzt - self.zuletzt)
        self.zuletzt, self.laeuft = jetzt, laeuft
        if schicht != self.schicht:
            if self.schicht is not None and schicht < self.schicht:
                self.dauern = {}
            elif self.schicht is not None and self.ganz and schicht == self.schicht + 1:
                self.dauern[self.schicht] = self.aktiv
                self.dauern.pop(self.schicht - 6, None)
            self.ganz = self.schicht is not None
            self.schicht, self.aktiv = schicht, 0.0

    def stand(self, g, jetzt):
        """→ (t, faktor, grenze): Stelle in der Rechnung (s), Rechensekunden je echter Sekunde, Ende der Schicht"""
        s, start = self.schicht or 0, g["start"]
        if s <= 0 or not start:
            return 0.0, 0.0, 0.0
        spaeter = [v for k, v in start.items() if k > s]
        ende = min(spaeter) if spaeter else g["ende"]
        anfang = start.get(s)
        if anfang is None:
            frueher = [v for k, v in start.items() if k < s]
            anfang = max(frueher) if frueher else 0.0
        plan = echt = 0.0
        for k, d in self.dauern.items():
            if k in start and k + 1 in start and d > 1:
                plan += start[k + 1] - start[k]
                echt += d
        # Ohne Messung: Drucker sind wegen der Beschleunigung etwas langsamer als Weg durch Tempo
        f = min(3.0, max(0.1, plan / echt)) if echt > 0 and plan > 0 else 0.75
        sek = self.aktiv + (max(0.0, jetzt - self.zuletzt) if self.laeuft and self.zuletzt else 0.0)
        return min(ende, anfang + sek * f), (f if self.laeuft else 0.0), ende


_LOCK = threading.Lock()


def datei_pfad(ordner, serial):
    return os.path.join(ordner, re.sub(r"[^A-Za-z0-9_-]", "_", serial or "drucker") + ".3mf")


def datei_merken(pfad, daten):
    """Druckdatei des laufenden Drucks ablegen; gelesen wird sie erst, wenn jemand die 3D-Ansicht öffnet."""
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad + ".neu", "wb") as f:
        f.write(daten)
    os.replace(pfad + ".neu", pfad)


def vorbereiten(a, log):
    """Bahnen des Auftrags im Hintergrund lesen → True, wenn sie fertig sind."""
    if a.get("live"):
        return True
    with _LOCK:
        if a.get("live_lauf") or a.get("live_grund"):
            return False
        a["live_lauf"] = True

    def lesen():
        try:
            g = bahnen_lesen(a["live_datei"], a.get("live_platte"))
            if g:
                a["live"] = g
            else:
                a["live_grund"] = "In der Druckdatei ist kein G-Code"
        except Exception as e:
            a["live_grund"] = "Druckdatei nicht lesbar"
            log(f"3D-Ansicht: {type(e).__name__}: {e}")
        finally:
            a["live_lauf"] = False
    threading.Thread(target=lesen, daemon=True, name="live3d").start()
    return False


def _skip(a):
    return {o: s.get("schicht", 0) for o, s in (a.get("skip") or {}).items()}


def aktive_duese(p, modell):
    """Drucker mit zwei Düsen: welche arbeitet gerade? → "L", "R" oder "" (eine Düse oder nicht gemeldet).
    device.extruder.state, Bits 4–7: 0 = rechts, 1 = links"""
    if modell not in ("h2d", "h2c", "h2dpro", "x2d"):
        return ""
    dev = p.get("device") if isinstance(p.get("device"), dict) else {}
    ex = dev.get("extruder") if isinstance(dev.get("extruder"), dict) else {}
    try:
        return {0: "R", 1: "L"}.get(int(ex["state"]) >> 4 & 0xF, "")
    except (KeyError, TypeError, ValueError):
        return ""


def filamente(dr, lager=None):
    """Farben für die Ansicht → [{i, farbe, echt, quelle, name, eigen}]. Reihenfolge: selbst gewählt, sonst die Rolle im Fach
    (Lagerfarbe, wenn die Rolle dort eingetragen ist, sonst die Farbe laut Drucker), sonst die Druckdatei.
    lager = {ort: {"sorte", "hex", "eingetragen"}}"""
    eigene, out = (dr.auftrag or {}).get("live_farben") or {}, []
    for fi, f in dr.filament_faecher():
        i = max(0, (fi.get("id") or 1) - 1)
        echt, quelle, name = fi.get("farbe") or "", "Druckdatei", fi.get("typ") or ""
        if f:
            la = (lager or {}).get(f["ort"]) or {}
            hexwert = str(la.get("hex") or "").lower()
            # #808080 und #888888 stehen im Lager für „Farbe unbekannt“
            if la.get("eingetragen") and re.fullmatch(r"#[0-9a-f]{6}", hexwert) and hexwert not in ("#808080", "#888888"):
                echt = hexwert
            else:
                echt = f["farbe"] or echt
            quelle, name = f["ort"], la.get("sorte") or f["name"] or name
        eigen = eigene.get(str(i)) or ""
        out.append({"i": i, "farbe": eigen or echt, "echt": echt, "quelle": quelle, "name": name, "eigen": bool(eigen)})
    return out


def umriss_geht(modell):
    """Kamera + Umriss nur, wo die Platte nach unten fährt; beim A1 bewegt sie sich unter der Kamera hin und her."""
    return not (modell or "").startswith("a1")


def kamera_pruefen(p):
    """Eingemessene Kamera aus der App: [x, y, z, gier, neigung, rollen, brennweite, wölbung] → Liste oder None"""
    if not isinstance(p, list) or len(p) != 8 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in p):
        return None
    if max(abs(v) for v in p[:3]) > 2000 or not 0.1 < p[6] < 5 or abs(p[7]) > 0.5:
        return None
    return [round(float(v), 6) for v in p]


def stand(dr, laufend, modell, jetzt=None, lager=None, kamera=None):
    """Antwort für GET /api/live3d/<präfix>"""
    a = dr.auftrag
    st = str(dr.p.get("gcode_state") or "").upper()
    if not a or st not in laufend:
        return {"da": False, "grund": "Es läuft gerade kein Druck"}
    if not a.get("live_datei"):
        if not (dr.d.get("ip") and dr.d.get("code")):
            return {"da": False, "grund": "IP-Adresse und Zugangscode des Druckers fehlen (Einstellungen → Drucker)"}
        if a.get("live_fehlt"):
            dr.datei_nochmal()
            return {"da": False, "grund": a["live_fehlt"]}
        return {"da": False, "laedt": True, "grund": "Druckdatei wird vom Drucker geladen …"}
    if not vorbereiten(a, dr.wirt.log):
        g = a.get("live_grund")
        return {"da": False, "grund": g} if g else {"da": False, "laedt": True, "grund": "Druckdatei wird gelesen …"}
    g, skip = a["live"], _skip(a)
    t, tempo, grenze = dr.takt.stand(g, jetzt or time.time())
    fil = filamente(dr, lager)
    farben = {f["i"]: f["farbe"] for f in fil}
    return {"da": True, "id": "%d-%s" % (int(a.get("start") or 0), "_".join(f"{o}.{s}" for o, s in sorted(skip.items()))),
            "schicht": dr.takt.schicht or 0, "schichten": max(g["start"] or {0: 0}), "pause": st == "PAUSE", "duese": aktive_duese(dr.p, modell),
            "modell": modell or "", "umriss": umriss_geht(modell), "kamera": {"p": kamera} if kamera else None, "einmessen": einmessen.stand(dr),
            "t": round(t, 2), "tempo": round(tempo, 3), "grenze": round(grenze, 2), "ende": round(g["ende"], 2),
            "bett": g["bett"] or BETT.get(modell, (256, 256)), "rand": RAND, "filamente": fil,
            "farben": [farben.get(i, "") for i in range(max(farben, default=0) + 1)]}


def paket(dr):
    """Bahnen für die App: 4 Byte Länge, JSON-Kopf (auf 4 Byte aufgefüllt), danach BAHN-Sätze – oder None."""
    a = dr.auftrag
    if not a or not a.get("live"):
        return None
    schluessel = json.dumps(sorted(_skip(a).items()))
    s = dr.takt.schicht or 0
    alt = a.get("live_paket")
    if alt and alt[0] == schluessel and (not alt[1] or alt[1] - VOR <= s < alt[1]):
        return alt[2]
    b, bis = auswahl(ohne_uebersprungene(a["live"], _skip(a)), s)
    kopf = json.dumps({"n": len(b), "bis": bis}).encode()
    kopf += b" " * (-len(kopf) % 4)
    roh = len(kopf).to_bytes(4, "little") + kopf + b.tobytes()
    a["live_paket"] = (schluessel, bis, roh)
    return roh
