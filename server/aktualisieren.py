"""Selbst-Update des SchichtLohn-Servers im Docker-Container (z. B. auf dem Proxmox-NUC).

Voraussetzung: der Docker-Socket ist in den Container eingebunden (- /var/run/docker.sock:/var/run/docker.sock).
Ablauf:
  1. pruefen()  – läuft der Server in Docker und ist der Socket da?
  2. starten()  – neues Image holen; ist es neuer, startet ein kurzer Helfer-Container aus dem NEUEN Image
                  mit „python aktualisieren.py ersetzen <alter Container>“ und meldet sich ab.
  3. ersetzen() – (im Helfer) alten Container anhalten, mit gleichen Einstellungen neu anlegen und starten,
                  danach den alten löschen. Geht etwas schief, läuft der alte Container wieder an.
Nur Python-Standardbibliothek; Docker-Schnittstelle direkt über den Unix-Socket.
"""
import http.client
import json
import os
import socket
import sys
import time
import urllib.parse

SOCK = "/var/run/docker.sock"


class _Verbindung(http.client.HTTPConnection):
    def __init__(self, timeout=600):
        super().__init__("localhost", timeout=timeout)

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(SOCK)
        self.sock = s


def _docker(methode, pfad, rumpf=None, timeout=600):
    c = _Verbindung(timeout)
    kopf = {"Content-Type": "application/json"} if rumpf is not None else {}
    c.request(methode, pfad, body=json.dumps(rumpf) if rumpf is not None else None, headers=kopf)
    r = c.getresponse()
    daten = r.read()
    c.close()
    if r.status >= 400:
        try:
            msg = json.loads(daten.decode("utf-8")).get("message")
        except Exception:
            msg = daten[:200].decode("utf-8", "replace")
        raise RuntimeError(f"Docker {r.status}: {msg}")
    if not daten:
        return None
    try:
        return json.loads(daten.decode("utf-8"))
    except ValueError:
        return daten.decode("utf-8", "replace")  # z. B. Fortschritt beim Image-Holen


def _selbst():
    """Eigener Container (Hostname = kurze Container-ID)."""
    return _docker("GET", "/containers/%s/json" % socket.gethostname(), timeout=15)


def _docker_strom(pfad, zeile_fn, timeout=900):
    """POST mit Antwort als Strom (eine JSON-Zeile je Fortschrittsmeldung, z. B. beim Image-Holen)."""
    c = _Verbindung(timeout)
    c.request("POST", pfad)
    r = c.getresponse()
    if r.status >= 400:
        daten = r.read()
        c.close()
        try:
            msg = json.loads(daten.decode("utf-8")).get("message")
        except Exception:
            msg = daten[:200].decode("utf-8", "replace")
        raise RuntimeError(f"Docker {r.status}: {msg}")
    try:
        while True:
            z = r.readline()
            if not z:
                break
            z = z.strip()
            if not z:
                continue
            try:
                d = json.loads(z.decode("utf-8"))
            except ValueError:
                continue
            if d.get("error"):
                raise RuntimeError("Image holen: " + str(d.get("error"))[:200])
            zeile_fn(d)
    finally:
        c.close()


class _Ziehen:
    """Fortschritt beim Image-Holen über alle Schichten (Layer) zusammenrechnen."""

    def __init__(self, melden):
        self.melden = melden or (lambda **k: None)
        self.l = {}
        self.t = 0

    def __call__(self, d):
        lid, st, pd = d.get("id"), str(d.get("status") or ""), d.get("progressDetail") or {}
        if not lid or len(lid) < 8:
            return
        x = self.l.setdefault(lid, {"dl": 0, "dlg": 0, "ex": 0, "exg": 0, "da": False, "fertig": False})
        if st.startswith("Already exists"):
            x.update(da=True, fertig=True)
        elif st.startswith("Downloading"):
            x["dl"], x["dlg"] = pd.get("current") or x["dl"], pd.get("total") or x["dlg"]
        elif st.startswith("Download complete") or st.startswith("Verifying"):
            x["dl"] = x["dlg"] = x["dlg"] or x["dl"]
        elif st.startswith("Extracting"):
            x["dl"] = x["dlg"] = x["dlg"] or x["dl"]
            x["ex"], x["exg"] = pd.get("current") or x["ex"], pd.get("total") or x["exg"]
        elif st.startswith("Pull complete"):
            x.update(fertig=True)
            x["ex"] = x["exg"] = x["exg"] or x["dlg"]
            x["dl"] = x["dlg"] = x["dlg"] or x["ex"]
        if time.time() - self.t < 0.7:
            return
        self.t = time.time()
        self.stand()

    def stand(self):
        neu = [x for x in self.l.values() if not x["da"]]
        if not neu:
            return
        dl, dlg = sum(x["dl"] for x in neu), sum(x["dlg"] for x in neu)
        laden_fertig = all(x["fertig"] or (x["dlg"] and x["dl"] >= x["dlg"]) for x in neu)
        if laden_fertig:
            exg = sum(x["exg"] or x["dlg"] for x in neu)
            ex = sum((x["exg"] or x["dlg"]) if x["fertig"] else x["ex"] for x in neu)
            self.melden(schritt="entpacken", prozent=round(ex * 100 / exg) if exg else None, mb=round(ex / 1e6), mbges=round(exg / 1e6))
        else:
            self.melden(schritt="laden", prozent=round(dl * 100 / dlg) if dlg else None, mb=round(dl / 1e6), mbges=round(dlg / 1e6))


def pruefen():
    if not os.path.exists(SOCK):
        return {"moeglich": False, "grund": "kein Docker-Socket eingebunden"}
    try:
        s = _selbst()
        return {"moeglich": True, "container": s["Name"].lstrip("/"), "image": s["Config"]["Image"]}
    except Exception as e:
        return {"moeglich": False, "grund": str(e)[:200]}


PAKET = "mitkiprogrammieren/schichtlohn-server"
_BEREIT = {}  # Version -> (Zeit, True/False)


def bereit(version):
    """Ist das Server-Paket dieser Version schon fertig gebaut (ghcr.io)? True/False, None = nicht feststellbar.
    Die neue Version steht schon in config.yaml, sobald sie hochgeladen ist – gebaut ist sie erst 10–15 Minuten später."""
    import urllib.error
    import urllib.request
    version = str(version or "").strip()
    if not version or not all(t.isdigit() for t in version.split(".")):
        return None
    alt = _BEREIT.get(version)
    if alt and (alt[1] or time.time() - alt[0] < 60):
        return alt[1]
    try:
        tok = json.loads(urllib.request.urlopen("https://ghcr.io/token?scope=repository:%s:pull" % PAKET, timeout=10).read())["token"]
        rq = urllib.request.Request("https://ghcr.io/v2/%s/manifests/%s" % (PAKET, version), method="HEAD", headers={
            "Authorization": "Bearer " + tok,
            "Accept": ", ".join(("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json",
                                 "application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json"))})
        urllib.request.urlopen(rq, timeout=10)
        ja = True
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return None
        ja = False
    except Exception:
        return None
    _BEREIT[version] = (time.time(), ja)
    return ja


def starten(melden=None):
    """melden(schritt=…, prozent=…, mb=…, mbges=…) bekommt den Fortschritt (laden → entpacken → neustart)."""
    s = _selbst()
    bild = s["Config"]["Image"]
    name, _, tag = bild.rpartition(":") if ":" in bild.split("/")[-1] else (bild, "", "latest")
    zieh = _Ziehen(melden)
    _docker_strom("/images/create?" + urllib.parse.urlencode({"fromImage": name, "tag": tag or "latest"}), zieh)
    zieh.stand()
    neu = _docker("GET", "/images/%s/json" % urllib.parse.quote(bild, safe=""), timeout=30)
    if neu["Id"] == s["Image"]:
        return {"ok": True, "neu": False}
    helfer = _docker("POST", "/containers/create?" + urllib.parse.urlencode({"name": "schichtlohn-update-%d" % int(time.time())}), {
        "Image": bild, "Cmd": ["python", "aktualisieren.py", "ersetzen", s["Id"]],
        "Env": ["PYTHONUNBUFFERED=1"],
        "HostConfig": {"Binds": ["%s:%s" % (SOCK, SOCK)], "AutoRemove": True},
        "Labels": {"schichtlohn.helfer": "update"}}, timeout=30)
    if melden:
        melden(schritt="neustart", prozent=None)
    _docker("POST", "/containers/%s/start" % helfer["Id"], timeout=30)
    return {"ok": True, "neu": True}


def ersetzen(alt_id):
    time.sleep(2)  # Antwort an die App noch durchlassen
    alt = _docker("GET", "/containers/%s/json" % alt_id, timeout=15)
    name = alt["Name"].lstrip("/")
    cfg = dict(alt["Config"])
    for k in ("Hostname", "Domainname"):  # neuer Container bekommt eigene ID als Hostnamen
        cfg.pop(k, None)
    hc = alt["HostConfig"]
    netze = {n: {"Aliases": [a for a in (v.get("Aliases") or []) if a != alt_id[:12]]}
             for n, v in (alt.get("NetworkSettings") or {}).get("Networks", {}).items()}
    cfg["HostConfig"] = hc
    cfg["NetworkingConfig"] = {"EndpointsConfig": netze}
    print("Halte", name, "an …", flush=True)
    _docker("POST", "/containers/%s/stop?t=15" % alt_id, timeout=60)
    _docker("POST", "/containers/%s/rename?name=%s" % (alt_id, urllib.parse.quote(name + "-alt")), timeout=15)
    try:
        neu = _docker("POST", "/containers/create?name=%s" % urllib.parse.quote(name), cfg, timeout=60)
        _docker("POST", "/containers/%s/start" % neu["Id"], timeout=60)
    except Exception as e:
        print("Neuer Container ging nicht:", e, "– alter läuft wieder an", flush=True)
        try:
            _docker("DELETE", "/containers/%s?force=1" % urllib.parse.quote(name), timeout=30)
        except Exception:
            pass
        _docker("POST", "/containers/%s/rename?name=%s" % (alt_id, urllib.parse.quote(name)), timeout=15)
        _docker("POST", "/containers/%s/start" % alt_id, timeout=60)
        return
    _docker("DELETE", "/containers/%s?force=1" % alt_id, timeout=60)
    try:  # altes Image aufräumen, wenn es nicht mehr gebraucht wird
        _docker("DELETE", "/images/%s" % alt["Image"], timeout=60)
    except Exception:
        pass
    print("Fertig:", name, "läuft mit dem neuen Image", flush=True)


if __name__ == "__main__" and len(sys.argv) > 2 and sys.argv[1] == "ersetzen":
    ersetzen(sys.argv[2])
