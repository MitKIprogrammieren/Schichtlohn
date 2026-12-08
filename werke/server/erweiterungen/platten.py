"""Werke-Erweiterung: Zustand der SSDs (Temperatur, Verschleiß) aus Proxmox.

GET /api/platten – nur lesend, fragt Proxmox höchstens alle 5 Minuten.
"""
import threading
import time
import urllib.parse

_stand = {"zeit": 0, "daten": None}
_schloss = threading.Lock()


def _zahl(x):
    try:
        return int(float(str(x).split()[0]))
    except (ValueError, IndexError):
        return None


def _temperatur(smart):
    for a in smart.get("attributes") or []:
        if str(a.get("id", "")).strip() in ("190", "194"):
            t = _zahl(a.get("raw"))
            if t is not None and 0 < t < 120:
                return t
    for z in (smart.get("text") or "").splitlines():       # NVMe liefert nur Text
        if z.startswith("Temperature:"):
            return _zahl(z.split(":", 1)[1])
    return None


def _lesen(sw):
    liste = []
    for d in sw.pve(f"/nodes/{sw.PVE_NODE}/disks/list"):
        e = {"geraet": d.get("devpath"), "modell": d.get("model"), "groesse": d.get("size"),
             "zustand": d.get("health"), "rest": _zahl(d.get("wearout")), "temperatur": None}
        try:
            s = sw.pve(f"/nodes/{sw.PVE_NODE}/disks/smart?disk=" + urllib.parse.quote(d["devpath"], safe=""))
            e["temperatur"] = _temperatur(s)
            e["zustand"] = s.get("health") or e["zustand"]
        except Exception as x:
            e["fehler"] = str(x)[:200]
        liste.append(e)
    return liste


def erweitern(sw):
    H = sw.Handler
    alt_get = H.do_GET

    def do_GET(self):
        if urllib.parse.urlparse(self.path).path != "/api/platten":
            return alt_get(self)
        if not self._angemeldet():
            return self._antwort(401, {"fehler": "anmelden"})
        try:
            with _schloss:
                if time.time() - _stand["zeit"] > 300 or _stand["daten"] is None:
                    _stand["daten"] = _lesen(sw)
                    _stand["zeit"] = time.time()
            return self._antwort(200, {"platten": _stand["daten"]})
        except Exception as e:
            return self._antwort(500, {"fehler": str(e)[:300]})

    H.do_GET = do_GET
    return "an"
