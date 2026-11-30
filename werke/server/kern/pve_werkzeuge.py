"""Proxmox-Werkzeuge für Schaltwerk (braucht einen PVE_TOKEN mit Schreibrechten)."""
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

VERSION = "1.3.0"


def erweitern(sw):
    URL, NODE, TOKEN = sw.PVE_URL, sw.PVE_NODE, sw.PVE_TOKEN
    SELBST_VMID = int(os.environ.get("SELBST_VMID", "100") or 100)

    def anfrage(methode, pfad, daten=None, timeout=30):
        if not (URL and NODE and TOKEN):
            raise RuntimeError("PVE_URL, PVE_NODE und PVE_TOKEN müssen gesetzt sein")
        kopf = {"Authorization": "PVEAPIToken=" + TOKEN}
        body = None
        if daten is not None:
            werte = {}
            for k, v in daten.items():
                if v is None or v == "":
                    continue
                werte[k] = int(v) if isinstance(v, bool) else v
            body = urllib.parse.urlencode(werte).encode()
            kopf["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(URL + "/api2/json" + pfad, data=body, method=methode, headers=kopf)
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                return json.loads(r.read().decode() or "{}").get("data")
        except urllib.error.HTTPError as e:
            text = e.read().decode(errors="replace")
            try:
                j = json.loads(text)
                fehler = j.get("errors") or j.get("message") or text
            except Exception:
                fehler = text or e.reason
            raise RuntimeError("Proxmox " + str(e.code) + ": " + str(fehler).strip())

    def aufgabe(upid, warten=120):
        q = urllib.parse.quote(str(upid), safe="")
        ende = time.time() + warten
        st = {}
        while True:
            st = anfrage("GET", "/nodes/" + NODE + "/tasks/" + q + "/status") or {}
            if st.get("status") == "stopped" or time.time() > ende:
                break
            time.sleep(2)
        try:
            log = anfrage("GET", "/nodes/" + NODE + "/tasks/" + q + "/log?limit=500") or []
        except Exception:
            log = []
        return {"upid": upid, "laeuft": st.get("status") != "stopped", "ergebnis": st.get("exitstatus"),
                "log": "\n".join(z.get("t", "") for z in log)[-6000:]}

    def art_von(vmid):
        for art in ("lxc", "qemu"):
            for g in anfrage("GET", "/nodes/" + NODE + "/" + art) or []:
                if int(g.get("vmid")) == int(vmid):
                    return art
        raise RuntimeError("Gast " + str(vmid) + " nicht gefunden")

    def vorlagen_speicher():
        return [s["storage"] for s in anfrage("GET", "/nodes/" + NODE + "/storage?content=vztmpl") or []]

    def vorlagen_lokal():
        out = []
        for s in vorlagen_speicher():
            for v in anfrage("GET", "/nodes/" + NODE + "/storage/" + s + "/content?content=vztmpl") or []:
                out.append(v["volid"])
        return out

    def vorlage_besorgen(muster):
        lokal = sorted(v for v in vorlagen_lokal() if muster in v)
        if lokal:
            return lokal[-1]
        verf = sorted(t["template"] for t in (anfrage("GET", "/nodes/" + NODE + "/aplinfo") or [])
                      if str(t.get("template", "")).startswith(muster))
        if not verf:
            raise RuntimeError("Keine Vorlage gefunden, die mit " + muster + " beginnt")
        ziel = (vorlagen_speicher() or ["local"])[0]
        erg = aufgabe(anfrage("POST", "/nodes/" + NODE + "/aplinfo", {"storage": ziel, "template": verf[-1]}), 600)
        if erg["ergebnis"] != "OK":
            raise RuntimeError("Vorlage laden fehlgeschlagen: " + erg["log"][-600:])
        return ziel + ":vztmpl/" + verf[-1]

    # ------------------------------------------------------------ Werkzeuge

    def _w_rechte(a):
        p = anfrage("GET", "/access/permissions") or {}
        return {"token": TOKEN.split("=")[0], "rechte": {pfad: sorted(k for k, v in r.items() if v) for pfad, r in p.items()}}

    def _w_gaeste(a):
        out = []
        for art in ("lxc", "qemu"):
            for g in anfrage("GET", "/nodes/" + NODE + "/" + art) or []:
                out.append({"vmid": g.get("vmid"), "name": g.get("name"), "art": "CT" if art == "lxc" else "VM",
                            "zustand": g.get("status"), "ram_mb": int((g.get("mem") or 0) / 1048576),
                            "ram_max_mb": int((g.get("maxmem") or 0) / 1048576), "kerne": g.get("cpus"),
                            "tags": g.get("tags", ""), "laufzeit_s": g.get("uptime", 0)})
        out.sort(key=lambda g: int(g["vmid"]))
        return {"gaeste": out}

    def _w_gast_konfig(a):
        vmid = int(a["vmid"])
        art = art_von(vmid)
        k = anfrage("GET", "/nodes/" + NODE + "/" + art + "/" + str(vmid) + "/config") or {}
        k.pop("digest", None)
        ips = []
        if art == "lxc":
            try:
                ips = [n for n in anfrage("GET", "/nodes/" + NODE + "/lxc/" + str(vmid) + "/interfaces") or [] if n.get("name") != "lo"]
            except Exception:
                pass
        return {"vmid": vmid, "art": art, "konfig": k, "netz": ips}

    def _w_gast_aktion(a):
        vmid, was = int(a["vmid"]), str(a["aktion"])
        if was not in ("start", "shutdown", "stop", "reboot"):
            raise RuntimeError("aktion: start, shutdown, stop oder reboot")
        if vmid == SELBST_VMID and was in ("shutdown", "stop", "reboot") and not a.get("bestaetigt"):
            raise RuntimeError("CT " + str(vmid) + " ist der Container, in dem Schaltwerk läuft. Danach ist Schaltwerk (und diese Verbindung) weg. "
                               "Nur mit bestaetigt=true, wenn der Nutzer das ausdrücklich will.")
        art = art_von(vmid)
        upid = anfrage("POST", "/nodes/" + NODE + "/" + art + "/" + str(vmid) + "/status/" + was, {})
        erg = aufgabe(upid, 120)
        erg["vmid"] = vmid
        return erg

    def _w_vorlagen(a):
        verf = [{"vorlage": t.get("template"), "beschreibung": t.get("headline")}
                for t in anfrage("GET", "/nodes/" + NODE + "/aplinfo") or [] if t.get("section") == "system"]
        return {"heruntergeladen": vorlagen_lokal(), "verfuegbar": verf}

    def _w_lxc_anlegen(a):
        name = str(a["hostname"]).strip()
        speicher = a.get("speicher") or "local-lvm"
        vorlage = a.get("vorlage") or vorlage_besorgen("debian-13")
        if ":" not in vorlage:
            vorlage = vorlage_besorgen(vorlage)
        vmid = int(a.get("vmid") or anfrage("GET", "/cluster/nextid"))
        daten = {"vmid": vmid, "hostname": name, "ostemplate": vorlage,
                 "rootfs": speicher + ":" + str(int(a.get("disk_gb") or 8)),
                 "memory": int(a.get("ram_mb") or 2048), "swap": 512, "cores": int(a.get("kerne") or 2),
                 "net0": "name=eth0,bridge=" + (a.get("bridge") or "vmbr0") + ",ip=dhcp",
                 "unprivileged": 1, "onboot": 1, "start": 1, "cmode": "shell",
                 "tags": a.get("tags") or "schaltwerk", "description": a.get("beschreibung") or "Angelegt von Schaltwerk"}
        if a.get("docker", True):
            daten["features"] = "nesting=1"
        if a.get("ssh_schluessel"):
            daten["ssh-public-keys"] = a["ssh_schluessel"]
        try:
            upid = anfrage("POST", "/nodes/" + NODE + "/lxc", daten, timeout=60)
        except RuntimeError as e:
            if "features" in str(e) or "keyctl" in str(e):
                daten["features"] = "nesting=1"
                upid = anfrage("POST", "/nodes/" + NODE + "/lxc", daten, timeout=60)
            else:
                raise
        erg = aufgabe(upid, 600)
        ip = ""
        if not erg["laeuft"] and erg["ergebnis"] == "OK":
            for _ in range(20):
                try:
                    for n in anfrage("GET", "/nodes/" + NODE + "/lxc/" + str(vmid) + "/interfaces") or []:
                        if n.get("name") == "eth0" and n.get("inet"):
                            ip = n["inet"].split("/")[0]
                except Exception:
                    pass
                if ip:
                    break
                time.sleep(3)
        erg.update({"vmid": vmid, "hostname": name, "vorlage": vorlage, "ip": ip, "features": daten.get("features", ""),
                    "hinweis": "Konsole öffnet ohne Passwort direkt eine root-Shell (cmode=shell). Befehle im Container "
                               "kann Schaltwerk nicht ausführen; Docker installiert man dort mit: curl -fsSL https://get.docker.com | sh"})
        return erg

    def _w_storage_liste(a):
        status = {s["storage"]: s for s in anfrage("GET", "/nodes/" + NODE + "/storage") or []}
        out = []
        for s in anfrage("GET", "/storage") or []:
            st = status.get(s["storage"], {})
            out.append({"id": s["storage"], "typ": s.get("type"), "inhalt": s.get("content"), "server": s.get("server", ""),
                        "export": s.get("export", s.get("path", "")), "aktiv": bool(st.get("active")),
                        "belegt_gb": round((st.get("used") or 0) / 1073741824, 1), "gesamt_gb": round((st.get("total") or 0) / 1073741824, 1)})
        return {"speicher": out}

    def _w_nfs_freigaben(a):
        return {"server": a["server"], "freigaben": anfrage("GET", "/nodes/" + NODE + "/scan/nfs?server=" + urllib.parse.quote(str(a["server"]))) or []}

    def _w_storage_nfs(a):
        sid = str(a["id"]).strip()
        daten = {"storage": sid, "type": "nfs", "server": a["server"], "export": a["export"],
                 "content": a.get("inhalt") or "images", "nodes": NODE}
        if a.get("optionen"):
            daten["options"] = a["optionen"]
        anfrage("POST", "/storage", daten)
        return {"ok": True, "text": "Storage " + sid + " angelegt, auf dem Host eingehängt unter /mnt/pve/" + sid}

    def _w_updates(a):
        erg = aufgabe(anfrage("POST", "/nodes/" + NODE + "/apt/update", {}), 240)
        pakete = [{"paket": p.get("Package"), "aktuell": p.get("OldVersion"), "neu": p.get("Version"), "titel": p.get("Title")}
                  for p in anfrage("GET", "/nodes/" + NODE + "/apt/update") or []]
        return {"aktualisierung": erg["ergebnis"], "log": erg["log"][-2500:], "pakete": pakete,
                "hinweis": "Einspielen geht nicht über die API, nur in der Proxmox-Shell bzw. mit dem Upgrade-Knopf."}

    def _w_aufgaben(a):
        q = "?limit=" + str(int(a.get("anzahl") or 15)) + ("&errors=1" if a.get("nur_fehler") else "")
        out = []
        for t in anfrage("GET", "/nodes/" + NODE + "/tasks" + q) or []:
            out.append({"upid": t.get("upid"), "art": t.get("type"), "id": t.get("id"), "benutzer": t.get("user"),
                        "start": time.strftime("%d.%m. %H:%M", time.localtime(t.get("starttime") or 0)),
                        "status": t.get("status") or "läuft"})
        return {"aufgaben": out}

    def _w_aufgabe_log(a):
        return aufgabe(a["upid"], int(a.get("warten") or 0))

    VMID = {"type": "integer", "description": "ID des Gasts, z. B. 101"}
    neu = [
        ("proxmox_rechte", "Welche Proxmox-Rechte der Token von Schaltwerk hat (pro Pfad).", {}, [], True, _w_rechte),
        ("gaeste_liste", "Alle LXC-Container und VMs auf dem Proxmox-Knoten mit Status, RAM, Kernen und Tags.", {}, [], True, _w_gaeste),
        ("gast_konfig", "Konfiguration eines Gasts (Netz, Mounts, Features, RAM) und bei LXC die aktuellen IP-Adressen.", {"vmid": VMID}, ["vmid"], True, _w_gast_konfig),
        ("gast_aktion", "Gast starten, herunterfahren (shutdown), hart stoppen (stop) oder neu starten (reboot). CT 100 (Schaltwerk selbst) nur mit bestaetigt=true.",
         {"vmid": VMID, "aktion": {"type": "string", "enum": ["start", "shutdown", "stop", "reboot"]},
          "bestaetigt": {"type": "boolean", "description": "nur für CT 100 nötig"}}, ["vmid", "aktion"], False, _w_gast_aktion),
        ("vorlagen", "Heruntergeladene und verfügbare LXC-Vorlagen (Debian, Ubuntu, Alpine …).", {}, [], True, _w_vorlagen),
        ("lxc_anlegen", "Neuen unprivilegierten LXC anlegen und starten (DHCP, Start beim Booten, Konsole ohne Passwort). "
                        "Standard: neueste Debian-13-Vorlage (wird bei Bedarf geladen), 2 Kerne, 2048 MB, 8 GB auf local-lvm, Docker-tauglich (nesting).",
         {"hostname": {"type": "string"}, "vmid": {"type": "integer", "description": "optional, sonst nächste freie"},
          "vorlage": {"type": "string", "description": "volid oder Namensanfang, z. B. debian-13 oder ubuntu-24.04"},
          "ram_mb": {"type": "integer"}, "kerne": {"type": "integer"}, "disk_gb": {"type": "integer"},
          "speicher": {"type": "string", "description": "Standard local-lvm"}, "bridge": {"type": "string", "description": "Standard vmbr0"},
          "docker": {"type": "boolean", "description": "Standard true (nesting)"}, "ssh_schluessel": {"type": "string"},
          "tags": {"type": "string"}, "beschreibung": {"type": "string"}}, ["hostname"], False, _w_lxc_anlegen),
        ("storage_liste", "Alle Proxmox-Speicher (local, local-lvm, NFS …) mit Typ, Inhalt und Belegung.", {}, [], True, _w_storage_liste),
        ("nfs_freigaben", "NFS-Freigaben eines Servers (z. B. der Synology) auflisten.", {"server": {"type": "string"}}, ["server"], True, _w_nfs_freigaben),
        ("storage_nfs_anlegen", "NFS-Freigabe als Proxmox-Storage einbinden (auf dem Host unter /mnt/pve/<id>).",
         {"id": {"type": "string"}, "server": {"type": "string"}, "export": {"type": "string", "description": "z. B. /volume1/downloads"},
          "inhalt": {"type": "string", "description": "Proxmox-Inhaltstypen, Standard images"}, "optionen": {"type": "string", "description": "z. B. vers=4.1"}},
         ["id", "server", "export"], False, _w_storage_nfs),
        ("updates_pruefen", "Paketliste des Proxmox-Hosts aktualisieren (apt update) und anstehende Updates zeigen. Einspielen nicht möglich.", {}, [], False, _w_updates),
        ("aufgaben_liste", "Die letzten Proxmox-Aufgaben (Backups, Updates, Starts …) mit Status.",
         {"anzahl": {"type": "integer"}, "nur_fehler": {"type": "boolean"}}, [], True, _w_aufgaben),
        ("aufgabe_log", "Status und Log einer Proxmox-Aufgabe (UPID); optional bis zu warten Sekunden auf das Ende warten.",
         {"upid": {"type": "string"}, "warten": {"type": "integer"}}, ["upid"], True, _w_aufgabe_log),
    ]
    sw.WERKZEUGE.extend(neu)
    sw.W_NACH_NAME.update({w[0]: w for w in neu})
    sw.VERSION = VERSION

    alt = sw.mcp_bearbeiten

    def mcp_neu(n):
        antw = alt(n)
        try:
            if isinstance(n, dict) and n.get("method") == "initialize" and antw and "result" in antw:
                antw["result"]["instructions"] += (
                    " Zusätzlich Proxmox-Knoten verwalten: gaeste_liste, gast_aktion, lxc_anlegen, storage_*, updates_pruefen, aufgaben_liste. "
                    "CT 100 ist der Container von Schaltwerk selbst – nicht ohne ausdrückliche Bitte stoppen. Vor dem Anlegen kurz sagen, was entsteht.")
        except Exception:
            pass
        return antw

    sw.mcp_bearbeiten = mcp_neu
    return len(neu)
