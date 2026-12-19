"""mcpserver – eigene, schlanke Claude-Schnittstelle für Proxmox (pve10).

Läuft in einem eigenen kleinen LXC, damit Claude Proxmox auch dann steuern kann, wenn Werke hängt.
Nur Python-Standardbibliothek. Spricht Proxmox über die API an (PVE_TOKEN).
Adresse für claude.ai: https://<tailscale-name>/mcp/<MCP_SCHLUESSEL>
"""
import hmac
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.0.1"
PORT = int(os.environ.get("PORT", "8099"))
PVE_URL = os.environ.get("PVE_URL", "https://192.168.1.5:8006").rstrip("/")
PVE_NODE = os.environ.get("PVE_NODE", "pve10")
PVE_TOKEN = os.environ.get("PVE_TOKEN", "").strip()
MCP_SCHLUESSEL = os.environ.get("MCP_SCHLUESSEL", "").strip()
SELBST_VMID = int(os.environ.get("SELBST_VMID", "0") or 0)
WERKE_VMID = int(os.environ.get("WERKE_VMID", "110") or 110)
PROTOKOLLE = ("2025-06-18", "2025-03-26", "2024-11-05")

_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE


def anfrage(methode, pfad, daten=None, timeout=30):
    if not PVE_TOKEN:
        raise RuntimeError("PVE_TOKEN fehlt")
    kopf = {"Authorization": "PVEAPIToken=" + PVE_TOKEN}
    body = None
    if daten is not None:
        werte = {k: (int(v) if isinstance(v, bool) else v) for k, v in daten.items() if v not in (None, "")}
        body = urllib.parse.urlencode(werte).encode()
        kopf["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(PVE_URL + "/api2/json" + pfad, data=body, method=methode, headers=kopf)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
            return json.loads(r.read().decode() or "{}").get("data")
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")
        try:
            j = json.loads(text)
            text = j.get("errors") or j.get("message") or text
        except Exception:
            pass
        raise RuntimeError("Proxmox " + str(e.code) + ": " + str(text).strip()[:500])


N = "/nodes/" + PVE_NODE


def aufgabe(upid, warten=120):
    q = urllib.parse.quote(str(upid), safe="")
    ende = time.time() + warten
    while True:
        st = anfrage("GET", N + "/tasks/" + q + "/status") or {}
        if st.get("status") == "stopped" or time.time() > ende:
            break
        time.sleep(2)
    try:
        log = anfrage("GET", N + "/tasks/" + q + "/log?limit=500") or []
    except Exception:
        log = []
    return {"upid": upid, "laeuft": st.get("status") != "stopped", "ergebnis": st.get("exitstatus"),
            "log": "\n".join(z.get("t", "") for z in log)[-4000:]}


def art_von(vmid):
    for art in ("lxc", "qemu"):
        for g in anfrage("GET", N + "/" + art) or []:
            if int(g.get("vmid")) == int(vmid):
                return art
    raise RuntimeError("Gast " + str(vmid) + " nicht gefunden")


def gb(x):
    return round((x or 0) / 1073741824, 1)

# ------------------------------------------------------------------ Werkzeuge


def w_host(a):
    s = anfrage("GET", N + "/status") or {}
    m = s.get("memory") or {}
    sw = s.get("swap") or {}
    r = s.get("rootfs") or {}
    return {"knoten": PVE_NODE, "version": (s.get("pveversion") or ""), "cpu_prozent": round((s.get("cpu") or 0) * 100, 1),
            "kerne": (s.get("cpuinfo") or {}).get("cpus"), "last": s.get("loadavg"),
            "ram_gb": gb(m.get("used")), "ram_max_gb": gb(m.get("total")),
            "swap_gb": gb(sw.get("used")), "swap_max_gb": gb(sw.get("total")),
            "platte_gb": gb(r.get("used")), "platte_max_gb": gb(r.get("total")),
            "laufzeit_h": round((s.get("uptime") or 0) / 3600, 1)}


def w_gaeste(a):
    out = []
    for art in ("lxc", "qemu"):
        for g in anfrage("GET", N + "/" + art) or []:
            mx = g.get("maxmem") or 0
            out.append({"vmid": g.get("vmid"), "name": g.get("name"), "art": "CT" if art == "lxc" else "VM",
                        "zustand": g.get("status"), "ram_mb": int((g.get("mem") or 0) / 1048576), "ram_max_mb": int(mx / 1048576),
                        "ram_prozent": round(100 * (g.get("mem") or 0) / mx) if mx else 0,
                        "swap_mb": int((g.get("swap") or 0) / 1048576), "cpu_prozent": round((g.get("cpu") or 0) * 100, 1),
                        "kerne": g.get("cpus"), "tags": g.get("tags", ""), "laufzeit_s": g.get("uptime", 0)})
    out.sort(key=lambda g: int(g["vmid"]))
    return {"gaeste": out}


def w_konfig(a):
    vmid = int(a["vmid"])
    art = art_von(vmid)
    k = anfrage("GET", N + "/" + art + "/" + str(vmid) + "/config") or {}
    k.pop("digest", None)
    netz = []
    if art == "lxc":
        try:
            netz = [n for n in anfrage("GET", N + "/lxc/" + str(vmid) + "/interfaces") or [] if n.get("name") != "lo"]
        except Exception:
            pass
    return {"vmid": vmid, "art": art, "konfig": k, "netz": netz}


def w_aktion(a):
    vmid, was = int(a["vmid"]), str(a["aktion"])
    if was not in ("start", "shutdown", "stop", "reboot"):
        raise RuntimeError("aktion: start, shutdown, stop oder reboot")
    if vmid == SELBST_VMID and was != "start" and not a.get("bestaetigt"):
        raise RuntimeError("CT " + str(vmid) + " ist der mcpserver selbst – danach ist diese Verbindung weg. Nur mit bestaetigt=true.")
    art = art_von(vmid)
    erg = aufgabe(anfrage("POST", N + "/" + art + "/" + str(vmid) + "/status/" + was, {}), 150)
    erg["vmid"] = vmid
    return erg


def w_werke_neustart(a):
    """Werke hängt? Erst sauber neu starten, klappt das nicht, hart stoppen und starten."""
    art = art_von(WERKE_VMID)
    p = N + "/" + art + "/" + str(WERKE_VMID) + "/status/"
    if not a.get("hart"):
        erg = aufgabe(anfrage("POST", p + "reboot", {"timeout": 60}), 120)
        if erg["ergebnis"] == "OK":
            return {"ok": True, "weg": "reboot", **erg}
    aufgabe(anfrage("POST", p + "stop", {}), 90)
    erg = aufgabe(anfrage("POST", p + "start", {}), 90)
    return {"ok": erg["ergebnis"] == "OK", "weg": "stop+start", **erg}


def w_ram(a):
    vmid, mb = int(a["vmid"]), int(a["ram_mb"])
    if mb < 256:
        raise RuntimeError("mindestens 256 MB")
    art = art_von(vmid)
    daten = {"memory": mb}
    if a.get("swap_mb") is not None and art == "lxc":
        daten["swap"] = int(a["swap_mb"])
    anfrage("PUT", N + "/" + art + "/" + str(vmid) + "/config", daten)
    return {"ok": True, "vmid": vmid, "ram_mb": mb, "hinweis": "Bei LXC sofort wirksam, bei VMs nach Neustart."}


def w_speicher(a):
    st = {s["storage"]: s for s in anfrage("GET", N + "/storage") or []}
    return {"speicher": [{"id": k, "typ": v.get("type"), "aktiv": bool(v.get("active")), "belegt_gb": gb(v.get("used")),
                          "gesamt_gb": gb(v.get("total"))} for k, v in sorted(st.items())]}


def w_aufgaben(a):
    q = "?limit=" + str(int(a.get("anzahl") or 15)) + ("&errors=1" if a.get("nur_fehler") else "")
    return {"aufgaben": [{"upid": t.get("upid"), "art": t.get("type"), "id": t.get("id"), "benutzer": t.get("user"),
                          "start": time.strftime("%d.%m. %H:%M", time.localtime(t.get("starttime") or 0)),
                          "status": t.get("status") or "läuft"} for t in anfrage("GET", N + "/tasks" + q) or []]}


def w_aufgabe_log(a):
    return aufgabe(a["upid"], int(a.get("warten") or 0))


def w_verlauf(a):
    vmid = int(a["vmid"])
    art = art_von(vmid)
    z = a.get("zeitraum") or "hour"
    pkt = [p for p in anfrage("GET", N + "/" + art + "/" + str(vmid) + "/rrddata?timeframe=" + z) or [] if p.get("mem") is not None]
    n = max(1, int(a.get("punkte") or 72))
    schritt = max(1, -(-len(pkt) // n))
    gruppen = [pkt[i:i + schritt] for i in range(0, len(pkt), schritt)]
    return {"vmid": vmid, "zeitraum": z, "punkte": [
        {"zeit": time.strftime("%d.%m. %H:%M", time.localtime(g[0].get("time") or 0)),
         "cpu_prozent": round(max((p.get("cpu") or 0) for p in g) * 100, 1),
         "ram_mb": int(max((p.get("mem") or 0) for p in g) / 1048576),
         "swap_mb": int(max((p.get("swap") or 0) for p in g) / 1048576)} for g in gruppen]}


VMID = {"type": "integer", "description": "ID des Gasts, z. B. 110"}
WERKZEUGE = [
    ("host_status", "Proxmox-Host pve10: CPU, RAM, Swap, Platte, Laufzeit.", {}, [], True, w_host),
    ("gaeste_liste", "Alle LXCs und VMs mit Zustand, RAM (auch in Prozent), Swap, CPU und Tags.", {}, [], True, w_gaeste),
    ("gast_konfig", "Konfiguration eines Gasts (Netz, Mounts, RAM) und bei LXC die IP-Adressen.", {"vmid": VMID}, ["vmid"], True, w_konfig),
    ("gast_verlauf", "CPU- und RAM-Verlauf eines Gasts (z. B. um zu sehen, wann er volllief).",
     {"vmid": VMID, "zeitraum": {"type": "string", "enum": ["hour", "day", "week"]},
      "punkte": {"type": "integer", "description": "Anzahl Punkte über den ganzen Zeitraum (Höchstwerte je Abschnitt), Standard 72"}}, ["vmid"], True, w_verlauf),
    ("gast_aktion", "Gast starten, herunterfahren (shutdown), hart stoppen (stop) oder neu starten (reboot).",
     {"vmid": VMID, "aktion": {"type": "string", "enum": ["start", "shutdown", "stop", "reboot"]},
      "bestaetigt": {"type": "boolean", "description": "nur für den mcpserver selbst nötig"}}, ["vmid", "aktion"], False, w_aktion),
    ("werke_neustart", "Notfall: Werke-LXC (CT 110) neu starten – erst sauber, sonst hart (stop+start). hart=true überspringt den sauberen Versuch.",
     {"hart": {"type": "boolean"}}, [], False, w_werke_neustart),
    ("gast_ram", "Arbeitsspeicher (und bei LXC Swap) eines Gasts ändern.",
     {"vmid": VMID, "ram_mb": {"type": "integer"}, "swap_mb": {"type": "integer"}}, ["vmid", "ram_mb"], False, w_ram),
    ("speicher_liste", "Proxmox-Speicher mit Belegung.", {}, [], True, w_speicher),
    ("aufgaben_liste", "Die letzten Proxmox-Aufgaben mit Status.", {"anzahl": {"type": "integer"}, "nur_fehler": {"type": "boolean"}}, [], True, w_aufgaben),
    ("aufgabe_log", "Status und Log einer Proxmox-Aufgabe (UPID).", {"upid": {"type": "string"}, "warten": {"type": "integer"}}, ["upid"], True, w_aufgabe_log),
]
NACH_NAME = {w[0]: w for w in WERKZEUGE}
HINWEIS = ("mcpserver steuert den Proxmox-Host pve10 des Nutzers unabhängig von Werke. CT 110 ist Werke, CT 104 SchichtLohn, "
           "CT 100 Spurwerk. Hängt Werke, hilft werke_neustart. Vor Stopps und Neustarts kurz sagen, was passiert.")


def mcp(n):
    if not isinstance(n, dict) or n.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Ungültige Anfrage"}}
    mid, methode, p = n.get("id"), n.get("method"), n.get("params") or {}
    if mid is None:
        return None
    if methode == "initialize":
        v = p.get("protocolVersion")
        erg = {"protocolVersion": v if v in PROTOKOLLE else PROTOKOLLE[0], "capabilities": {"tools": {"listChanged": False}},
               "serverInfo": {"name": "mcpserver", "title": "mcpserver – Proxmox", "version": VERSION}, "instructions": HINWEIS}
    elif methode == "ping":
        erg = {}
    elif methode == "tools/list":
        erg = {"tools": [{"name": w[0], "description": w[1], "inputSchema": {"type": "object", "properties": w[2], "required": w[3]},
                          "annotations": {"readOnlyHint": w[4], "destructiveHint": not w[4]}} for w in WERKZEUGE]}
    elif methode == "tools/call":
        w = NACH_NAME.get(p.get("name"))
        if not w:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "Unbekanntes Werkzeug"}}
        try:
            d = w[5](p.get("arguments") or {})
            erg = {"content": [{"type": "text", "text": json.dumps(d, ensure_ascii=False)}], "structuredContent": d, "isError": False}
        except Exception as e:
            erg = {"content": [{"type": "text", "text": "Fehler: " + str(e)}], "isError": True}
    elif methode in ("resources/list", "prompts/list"):
        erg = {methode.split("/")[0]: []}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Unbekannte Methode"}}
    return {"jsonrpc": "2.0", "id": mid, "result": erg}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _antwort(self, code, body):
        b = json.dumps(body, ensure_ascii=False).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _schluessel_ok(self):
        pfad = urllib.parse.urlparse(self.path).path.rstrip("/")
        return bool(MCP_SCHLUESSEL) and hmac.compare_digest(pfad, "/mcp/" + MCP_SCHLUESSEL)

    def do_GET(self):
        if urllib.parse.urlparse(self.path).path in ("/", "/gesund"):
            return self._antwort(200, {"name": "mcpserver", "version": VERSION, "proxmox": bool(PVE_TOKEN), "claude": bool(MCP_SCHLUESSEL)})
        if self.path.startswith("/mcp"):
            return self._antwort(405 if self._schluessel_ok() else 404, None)
        self._antwort(404, None)

    def do_DELETE(self):
        self._antwort(405, None)

    def do_POST(self):
        if not self.path.startswith("/mcp") or not self._schluessel_ok():
            return self._antwort(404, None)
        try:
            daten = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        except Exception:
            return self._antwort(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Kein JSON"}})
        if isinstance(daten, list):
            antw = [x for x in (mcp(d) for d in daten) if x is not None]
            return self._antwort(200, antw) if antw else self._antwort(202, None)
        antw = mcp(daten)
        return self._antwort(200, antw) if antw is not None else self._antwort(202, None)


if __name__ == "__main__":
    print(f"mcpserver {VERSION} · Port {PORT} · Proxmox {PVE_NODE} {'an' if PVE_TOKEN else 'AUS'} · Claude {'an' if MCP_SCHLUESSEL else 'AUS'}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
