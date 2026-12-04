"""Spoolman-Brücke: das SchichtLohn-Lager spricht die Spoolman-Schnittstelle (/spoolman/api/v1/…).

Damit kann Bambuddy (bzw. der SchichtLohn-Fork davon) das SL-Lager als „Spoolman“ nutzen: Spulen anzeigen,
AMS-Fächern zuordnen und nach jedem Druck abbuchen – ohne dass Bambuddy selbst geändert werden muss.

SL führt das Lager je Sorte („3 Spulen, Reste 420 g“). Spoolman kennt jede Spule einzeln mit fester Nummer.
Die Brücke legt deshalb für jede Spule einer Sorte einen eigenen Datensatz mit fester Nummer an (Daten „spoolman“)
und gleicht ihn bei jedem Abruf mit der Sorte ab. Änderungen von Bambuddy (Abbuchen, Restgewicht, neue oder
gelöschte Spule) werden sofort in die Sorte zurückgeschrieben – die Sorte bleibt immer die Wahrheit.
"""
import json
import threading
import time

from kern import (ENT, META, _desc, _zahl, daten_lesen, daten_schreiben, liste_aendern, liste_lesen, melden)

DATEN = "spoolman"
_lock = threading.RLock()
LEER_AB = 2.0  # Rolle mit weniger Rest gilt als aufgebraucht (wie bei der Abbuchung im Server)

DICHTE = {"PLA": 1.24, "PETG": 1.27, "PET": 1.27, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21, "PA": 1.14, "PC": 1.20,
          "PVA": 1.23, "HIPS": 1.04, "PP": 0.90, "PEEK": 1.30, "PPS": 1.35}


class BrueckenFehler(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def _jetzt():
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def _zustand():
    z, _ = daten_lesen(DATEN)
    z = z if isinstance(z, dict) else {}
    z.setdefault("spulen", {})    # Nummer → {sorte, rest, extra, location, archived, …}
    z.setdefault("fil", {})       # Sorten-uid → Filament-Nummer
    z.setdefault("ven", {})       # Herstellername → Hersteller-Nummer
    z.setdefault("fil_extra", {})  # Filament-Nummer → extra
    z.setdefault("felder", {"spool": {}, "filament": {}})
    z.setdefault("orte", [])
    z.setdefault("naechste", {"spule": 1, "fil": 1, "ven": 1})
    return z


def _sorten():
    out = []
    for it in liste_lesen(ENT):
        if it["status"] == "completed":
            continue
        d = _desc(it)
        if not d.get("material"):
            continue
        out.append((it, d))
    return out


def _gw(d):
    return _zahl(d.get("gewicht"), 1000) or 1000


def _ziele(d):
    """Sollgewichte der Spulen einer Sorte: angebrochene Reste, dann volle Spulen."""
    gw = _gw(d)
    n = max(0, int(_zahl(d.get("spulen"), 0)))
    rq = d.get("reste") if isinstance(d.get("reste"), list) else ([d["rest"]] if d.get("rest") not in (None, "") else [])
    reste = sorted(x for x in (_zahl(r) for r in rq) if 0 < x < gw)[:n]
    return [float(x) for x in reste] + [float(gw)] * (n - len(reste))


def _nummer(z, art):
    n = int(z["naechste"].get(art, 1))
    z["naechste"][art] = n + 1
    return n


def _fil_id(z, uid):
    if uid not in z["fil"]:
        z["fil"][uid] = _nummer(z, "fil")
    return z["fil"][uid]


def _ven_id(z, name):
    name = (name or "").strip() or "Unbekannt"
    if name not in z["ven"]:
        z["ven"][name] = _nummer(z, "ven")
    return z["ven"][name]


def abgleichen(z=None):
    """Spulen-Datensätze an die Sorten anpassen. → (Zustand, geändert)."""
    with _lock:
        z = z or _zustand()
        geaendert = False
        sorten = _sorten()
        bekannt = set()
        for it, d in sorten:
            uid = it["uid"]
            bekannt.add(uid)
            if uid not in z["fil"]:
                _fil_id(z, uid)
                geaendert = True
            _ven_id(z, d.get("hersteller"))
            aktiv = [(k, s) for k, s in z["spulen"].items() if s.get("sorte") == uid and not s.get("archived")]
            ziele = _ziele(d)
            ist = sorted(round(s.get("rest", 0)) for _, s in aktiv)
            if ist == sorted(round(x) for x in ziele):
                continue
            geaendert = True
            frei = list(aktiv)
            for ziel in sorted(ziele):
                if frei:
                    # nächstliegende Spule nehmen; bei Gleichstand die, die schon in einem Fach steckt
                    i = min(range(len(frei)), key=lambda j: (abs(frei[j][1].get("rest", 0) - ziel), not frei[j][1].get("extra")))
                    k, s = frei.pop(i)
                    s["rest"] = ziel
                else:
                    k = str(_nummer(z, "spule"))
                    z["spulen"][k] = {"sorte": uid, "rest": ziel, "registered": _jetzt(), "extra": {}, "location": None}
            for k, s in frei:  # mehr Datensätze als Spulen: aufgebraucht
                s.update({"archived": True, "rest": 0.0})
        for k, s in z["spulen"].items():  # Sorte gelöscht oder erledigt
            if not s.get("archived") and s.get("sorte") not in bekannt:
                s.update({"archived": True, "rest": 0.0})
                geaendert = True
        if geaendert:
            daten_schreiben(DATEN, z, "spoolman")
        return z, geaendert


def _sorte(uid):
    for it in liste_lesen(ENT):
        if it["uid"] == uid:
            return it, _desc(it)
    return None, None


def _zurueckschreiben(z, uid):
    """Spulen einer Sorte → spulen/reste der Sorte."""
    it, d = _sorte(uid)
    if not it:
        return
    gw = _gw(d)
    aktiv = [s for s in z["spulen"].values() if s.get("sorte") == uid and not s.get("archived")]
    reste = sorted(int(round(s["rest"])) for s in aktiv if s.get("rest", 0) < gw - 0.5)
    neu = {k: v for k, v in d.items() if k != "rest"}
    neu.update({"v": 2, "spulen": len(aktiv), "reste": reste, "refills": min(int(_zahl(d.get("refills"), 0)), len(aktiv))})
    liste_aendern(ENT, "update_item", {"item": it["uid"], "description": json.dumps(neu, ensure_ascii=False)})
    melden({"typ": "liste"})


def _bestand(z, uid):
    return sum(s.get("rest", 0) for s in z["spulen"].values() if s.get("sorte") == uid and not s.get("archived"))


# ---------------------------------------------------------------- Spoolman-Objekte

def _vendor(z, name):
    name = (name or "").strip() or "Unbekannt"
    return {"id": _ven_id(z, name), "registered": "2026-01-01T00:00:00", "name": name, "extra": {}}


def _filament(z, it, d):
    fid = _fil_id(z, it["uid"])
    gw = _gw(d)
    preis = _zahl(d.get("preis"))
    mat = str(d.get("material") or "")
    hexw = str(d.get("hex") or "").lstrip("#")[:8] or None
    f = {"id": fid, "registered": "2026-01-01T00:00:00", "name": it["summary"], "vendor": _vendor(z, d.get("hersteller")),
         "material": mat, "price": round(preis * gw / 1000, 2) if preis else None,
         "density": DICHTE.get(mat.upper().split()[0] if mat else "", 1.24), "diameter": 1.75,
         "weight": gw, "spool_weight": _zahl(d.get("leer_g")) or None, "color_hex": hexw,
         "article_number": d.get("bambu_id") or None, "comment": d.get("farbe") or None,
         "extra": dict(z["fil_extra"].get(str(fid)) or {})}
    if d.get("duese_min") or d.get("duese_max"):
        f["settings_extruder_temp"] = int(_zahl(d.get("duese_max")) or _zahl(d.get("duese_min")))
    return f


def _spool(z, k, s, fil):
    gw = fil["weight"] if fil else 1000
    rest = round(float(s.get("rest", 0)), 1)
    return {"id": int(k), "registered": s.get("registered") or _jetzt(), "first_used": s.get("first_used"),
            "last_used": s.get("last_used"), "filament": fil, "price": None,
            "remaining_weight": rest, "initial_weight": gw, "spool_weight": fil.get("spool_weight") if fil else None,
            "used_weight": round(max(gw - rest, 0), 1), "location": s.get("location"), "lot_nr": s.get("lot_nr"),
            "comment": s.get("comment"), "archived": bool(s.get("archived")), "extra": dict(s.get("extra") or {})}


def _filamente(z):
    return {it["uid"]: _filament(z, it, d) for it, d in _sorten()}


def _spule_holen(z, k):
    s = z["spulen"].get(str(k))
    if not s:
        raise BrueckenFehler(404, f"Spool {k} not found")
    return s


def _uid_fuer_fil(z, fid):
    for uid, n in z["fil"].items():
        if int(n) == int(fid):
            return uid
    raise BrueckenFehler(404, f"Filament {fid} not found")


def _verbrauch_merken(uid, gramm, rest_neu, k):
    it, d = _sorte(uid)
    if not it or gramm <= 0.05:
        return
    preis = _zahl(d.get("preis"))
    log = {"typ": "verbrauch", "v": 1, "zeit": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "drucker": "Bambuddy", "ort": "",
           "sorte": it["summary"], "uid": uid, "hersteller": d.get("hersteller") or "", "material": d.get("material") or "",
           "hex": d.get("hex") or "", "gramm": round(gramm, 1), "preis": preis or None,
           "kosten": round(gramm / 1000 * preis, 2) if preis else None, "anlass": "Druck", "rolle_g": round(rest_neu, 1),
           "quelle": f"Bambuddy · Spule {k}"}
    g = ("%.1f" % gramm).replace(".", ",")
    liste_aendern(META, "add_item", {"item": f"{time.strftime('%d.%m.%Y %H:%M')} · Bambuddy · {g} g · {it['summary']}",
                                     "description": json.dumps(log, ensure_ascii=False)})


# ---------------------------------------------------------------- Anfragen

def anfrage(methode, teile, q, rumpf):
    """teile: Pfad nach /spoolman/api/v1/, q: Abfrage (dict → Liste), rumpf: JSON. → (Code, Antwort)."""
    with _lock:
        z, _ = abgleichen()
        a = teile[0] if teile else ""
        if a == "health":
            return 200, {"status": "healthy"}
        if a == "info":
            return 200, {"version": "0.22.1", "debug_mode": False, "automatic_backups": False, "data_dir": "schichtlohn",
                         "logs_dir": "", "backups_dir": "", "db_type": "schichtlohn", "git_commit": None, "build_date": None}
        if a == "tag":
            raise BrueckenFehler(404, "Not supported")
        if a == "external":
            return 200, []
        if a == "vendor":
            if methode == "POST":
                return 200, _vendor(z, (rumpf or {}).get("name"))
            if len(teile) > 1:
                for name, n in z["ven"].items():
                    if str(n) == teile[1]:
                        return 200, _vendor(z, name)
                raise BrueckenFehler(404, "Vendor not found")
            namen = sorted({(d.get("hersteller") or "Unbekannt").strip() or "Unbekannt" for _, d in _sorten()} | set(z["ven"]))
            r = [_vendor(z, n) for n in namen]
            daten_schreiben(DATEN, z, "spoolman")
            return 200, r
        if a == "location":
            if methode == "PATCH" and len(teile) > 1:
                alt, neu = teile[1], str((rumpf or {}).get("name") or "").strip()
                for s in z["spulen"].values():
                    if s.get("location") == alt:
                        s["location"] = neu or None
                daten_schreiben(DATEN, z, "spoolman")
                return 200, neu
            orte = sorted({s["location"] for s in z["spulen"].values() if s.get("location") and not s.get("archived")} | set(z["orte"]))
            return 200, orte
        if a == "field":
            art = teile[1] if len(teile) > 1 else "spool"
            felder = z["felder"].setdefault(art, {})
            if len(teile) > 2:
                if methode == "POST":
                    f = dict(rumpf or {}, key=teile[2])
                    f.setdefault("entity_type", art)
                    f.setdefault("order", 0)
                    felder[teile[2]] = f
                    daten_schreiben(DATEN, z, "spoolman")
                    return 200, list(felder.values())
                if methode == "DELETE":
                    felder.pop(teile[2], None)
                    daten_schreiben(DATEN, z, "spoolman")
                    return 200, list(felder.values())
            return 200, list(felder.values())
        if a == "filament":
            return _filament_anfrage(z, methode, teile[1:], rumpf)
        if a == "spool":
            return _spool_anfrage(z, methode, teile[1:], q, rumpf)
        raise BrueckenFehler(404, "Not found")


def _filament_anfrage(z, methode, teile, rumpf):
    fils = _filamente(z)
    if methode == "GET" and not teile:
        daten_schreiben(DATEN, z, "spoolman")
        return 200, list(fils.values())
    if methode == "POST" and not teile:
        b = rumpf or {}
        hexw = str(b.get("color_hex") or "").lstrip("#")
        ven = ""
        if b.get("vendor_id"):
            ven = next((n for n, i in z["ven"].items() if int(i) == int(b["vendor_id"])), "")
        d = {"v": 2, "material": b.get("material") or "PLA", "hersteller": ven, "hex": ("#" + hexw[:6]) if hexw else "",
             "farbe": b.get("name") or "", "gewicht": _zahl(b.get("weight"), 1000) or 1000, "spulen": 0, "reste": [],
             "leer_g": _zahl(b.get("spool_weight")) or None, "bambu_id": b.get("article_number") or "",
             "quelle": "Bambuddy"}
        if b.get("price") and d["gewicht"]:
            d["preis"] = round(_zahl(b["price"]) * 1000 / d["gewicht"], 2)
        mat, fn = str(b.get("material") or ""), str(b.get("name") or "")
        if mat and fn.upper().startswith(mat.upper()):
            mat = ""  # „PETG HF“ enthält das Material schon
        name = " ".join(x for x in (ven, mat, fn) if x) or "Neue Sorte"
        liste_aendern(ENT, "add_item", {"item": name, "description": json.dumps(d, ensure_ascii=False)})
        melden({"typ": "liste"})
        it = next(i for i in reversed(liste_lesen(ENT)) if i["summary"] == name)
        if isinstance(b.get("extra"), dict):
            z["fil_extra"][str(_fil_id(z, it["uid"]))] = b["extra"]
        f = _filament(z, it, _desc(it))
        daten_schreiben(DATEN, z, "spoolman")
        return 200, f
    if not teile:
        raise BrueckenFehler(405, "Method not allowed")
    uid = _uid_fuer_fil(z, teile[0])
    if uid not in fils:
        raise BrueckenFehler(404, "Filament not found")
    if methode == "GET":
        return 200, fils[uid]
    if methode == "PATCH":
        b = rumpf or {}
        it, d = _sorte(uid)
        neu = dict(d)
        if b.get("spool_weight") is not None:
            neu["leer_g"] = _zahl(b["spool_weight"])
        if b.get("weight"):
            neu["gewicht"] = _zahl(b["weight"])
        if neu != d:
            liste_aendern(ENT, "update_item", {"item": uid, "description": json.dumps(neu, ensure_ascii=False)})
            melden({"typ": "liste"})
        if isinstance(b.get("extra"), dict):
            fe = z["fil_extra"].setdefault(str(teile[0]), {})
            fe.update(b["extra"])
        daten_schreiben(DATEN, z, "spoolman")
        it, d = _sorte(uid)
        return 200, _filament(z, it, d)
    if methode == "DELETE":
        raise BrueckenFehler(403, "Sorten bitte in SchichtLohn löschen")
    raise BrueckenFehler(405, "Method not allowed")


def _spool_anfrage(z, methode, teile, q, rumpf):
    fils = _filamente(z)
    if methode == "GET" and not teile:
        archiv = (q.get("allow_archived") or ["false"])[0].lower() == "true"
        nur_fil = (q.get("filament.id") or q.get("filament_id") or [None])[0]
        ort = (q.get("location") or [None])[0]
        out = []
        for k, s in sorted(z["spulen"].items(), key=lambda x: int(x[0])):
            if s.get("archived") and not archiv:
                continue
            fil = fils.get(s.get("sorte"))
            if not fil:
                continue
            if nur_fil and str(fil["id"]) != str(nur_fil):
                continue
            if ort and s.get("location") != ort:
                continue
            out.append(_spool(z, k, s, fil))
        return 200, out
    if methode == "POST" and not teile:
        b = rumpf or {}
        uid = _uid_fuer_fil(z, b.get("filament_id") or 0)
        fil = fils.get(uid)
        gw = fil["weight"] if fil else 1000
        rest = _zahl(b.get("remaining_weight"), -1)
        if rest < 0:
            rest = max(_zahl(b.get("initial_weight"), gw) - _zahl(b.get("used_weight")), 0)
        k = str(_nummer(z, "spule"))
        z["spulen"][k] = {"sorte": uid, "rest": float(rest), "registered": _jetzt(), "location": b.get("location"),
                          "lot_nr": b.get("lot_nr"), "comment": b.get("comment"),
                          "extra": dict(b.get("extra") or {}) if isinstance(b.get("extra"), dict) else {}}
        daten_schreiben(DATEN, z, "spoolman")
        _zurueckschreiben(z, uid)
        return 200, _spool(z, k, z["spulen"][k], fil)
    if not teile:
        raise BrueckenFehler(405, "Method not allowed")
    k = teile[0]
    s = _spule_holen(z, k)
    uid = s.get("sorte")
    fil = fils.get(uid)
    if len(teile) > 1 and teile[1] == "use" and methode == "PUT":
        b = rumpf or {}
        g = _zahl(b.get("use_weight"))
        if not g and b.get("use_length") and fil:
            mm = _zahl(b["use_length"])
            g = mm / 10 * 3.14159265 * (0.175 / 2) ** 2 * fil["density"]  # Länge (mm) → Gramm
        if g:
            vorher = s.get("rest", 0)
            s["rest"] = max(vorher - g, 0.0)
            s["last_used"] = _jetzt()
            s.setdefault("first_used", s["last_used"])
            if s["rest"] < LEER_AB:
                s.update({"archived": True, "rest": 0.0})
            daten_schreiben(DATEN, z, "spoolman")
            _zurueckschreiben(z, uid)
            _verbrauch_merken(uid, min(g, vorher), s["rest"], k)
        return 200, _spool(z, k, s, fil)
    if len(teile) > 1 and teile[1] == "measure" and methode == "PUT":
        b = rumpf or {}
        brutto = _zahl(b.get("weight"))
        leer = (fil or {}).get("spool_weight") or 0
        s["rest"] = max(brutto - leer, 0.0)
        daten_schreiben(DATEN, z, "spoolman")
        _zurueckschreiben(z, uid)
        return 200, _spool(z, k, s, fil)
    if methode == "GET":
        return 200, _spool(z, k, s, fil)
    if methode == "PATCH":
        b = rumpf or {}
        zurueck = False
        if "remaining_weight" in b and b["remaining_weight"] is not None:
            s["rest"] = max(_zahl(b["remaining_weight"]), 0.0)
            zurueck = True
        elif "used_weight" in b and b["used_weight"] is not None and fil:
            s["rest"] = max(fil["weight"] - _zahl(b["used_weight"]), 0.0)
            zurueck = True
        for feld in ("location", "lot_nr", "comment", "first_used", "last_used"):
            if feld in b:
                s[feld] = b[feld]
        if isinstance(b.get("extra"), dict):
            ex = dict(s.get("extra") or {})
            ex.update(b["extra"])
            s["extra"] = ex
        if "archived" in b:
            war = bool(s.get("archived"))
            s["archived"] = bool(b["archived"])
            zurueck = zurueck or war != s["archived"]
        if b.get("filament_id") and str(b["filament_id"]) != str((fil or {}).get("id")):
            neu_uid = _uid_fuer_fil(z, b["filament_id"])
            s["sorte"] = neu_uid
            daten_schreiben(DATEN, z, "spoolman")
            _zurueckschreiben(z, uid)
            uid, fil, zurueck = neu_uid, fils.get(neu_uid), True
        daten_schreiben(DATEN, z, "spoolman")
        if zurueck:
            _zurueckschreiben(z, uid)
        return 200, _spool(z, k, s, fil)
    if methode == "DELETE":
        s.update({"archived": True, "rest": 0.0})
        daten_schreiben(DATEN, z, "spoolman")
        _zurueckschreiben(z, uid)
        return 200, {}
    raise BrueckenFehler(405, "Method not allowed")


def info():
    z, _ = abgleichen()
    aktiv = [s for s in z["spulen"].values() if not s.get("archived")]
    return {"spulen": len(aktiv), "sorten": len({s["sorte"] for s in aktiv})}
