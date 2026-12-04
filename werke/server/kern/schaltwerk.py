#!/usr/bin/env python3
"""Schaltwerk – Server-Übersicht im SchichtLohn-Look.

Zeigt die Docker-Container (Status, RAM, CPU), kann sie starten, stoppen,
neu starten, aktualisieren und ihre Logs zeigen. Dazu Werte vom Proxmox-Knoten
(über einen Nur-Lese-Token) und Schnelllinks zu anderen Geräten.

Umgebung:
  PASSWORT     Pflicht. Anmeldung an der Oberfläche.
  PORT         Standard 8080
  PVE_URL      z. B. https://192.168.1.28:8006   (optional)
  PVE_NODE     z. B. pxx
  PVE_TOKEN    z. B. root@pam!werkbank=xxxxxxxx-xxxx-...
  LINKS        "Name|URL;Name|URL"
"""
import hashlib
import hmac
import json
import os
import secrets
import ssl
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.2.0"
PORT = int(os.environ.get("PORT", "8080"))
APP_NAME = os.environ.get("NAME", "Schaltwerk").strip() or "Schaltwerk"
PASSWORT = os.environ.get("PASSWORT", "")
GEHEIM = secrets.token_bytes(32)
PVE_URL = os.environ.get("PVE_URL", "").rstrip("/")
PVE_NODE = os.environ.get("PVE_NODE", "")
PVE_TOKEN = os.environ.get("PVE_TOKEN", "")
LINKS = [
    {"name": t.split("|", 1)[0].strip(), "url": t.split("|", 1)[1].strip()}
    for t in os.environ.get("LINKS", "").split(";") if "|" in t
]
SELBST = os.environ.get("HOSTNAME", "")
NAMEN = {"schichtlohn": "SchichtLohn", "dockge": "Dockge", "werkbank": "Werkbank", "schaltwerk": "Schaltwerk", "nextcloud": "Nextcloud", "immich": "Immich"}

UPDATES = {}          # image -> {"neu": bool, "geprueft": ts}
AKTION = {}           # container -> laufende Aktion
_lock = threading.Lock()


# ---------------------------------------------------------------- Docker
def docker(*args, timeout=60):
    r = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-400:] or "docker-Fehler")
    return r.stdout


def labels_lesen(s):
    out = {}
    for teil in (s or "").split(","):
        if "=" in teil:
            k, v = teil.split("=", 1)
            out[k] = v
    return out


def container_liste():
    zeilen = docker("ps", "-a", "--no-trunc", "--format", "{{json .}}").splitlines()
    stats = {}
    try:
        for z in docker("stats", "--no-stream", "--format", "{{json .}}", timeout=30).splitlines():
            s = json.loads(z)
            stats[s.get("Name")] = s
    except Exception:
        pass
    liste = []
    for z in zeilen:
        c = json.loads(z)
        name = c.get("Names", "")
        lab = labels_lesen(c.get("Labels", ""))
        st = stats.get(name, {})
        status = c.get("Status", "")
        gesund = "healthy" if "(healthy)" in status else "unhealthy" if "(unhealthy)" in status else ""
        bild = c.get("Image", "")
        ports = []
        for p in (c.get("Ports") or "").split(","):
            p = p.strip()
            if "->" in p and p.startswith("0.0.0.0:"):
                ports.append(p.split("->")[0].split(":")[-1])
        liste.append({
            "name": name,
            "anzeige": lab.get("werkbank.name") or NAMEN.get(lab.get("com.docker.compose.project", ""), "") or (lab.get("com.docker.compose.project") or name).capitalize(),
            "bild": bild,
            "zustand": c.get("State", ""),
            "status": status,
            "gesund": gesund,
            "ports": sorted(set(ports), key=lambda x: int(x) if x.isdigit() else 0),
            "pfad": lab.get("werkbank.pfad", "/app/" if "schichtlohn" in bild else "/"),
            "url": lab.get("werkbank.url", ""),
            "compose": bool(lab.get("com.docker.compose.project")),
            "ram": st.get("MemUsage", "").split("/")[0].strip(),
            "cpu": st.get("CPUPerc", ""),
            "update": UPDATES.get(bild, {}).get("neu", False),
            "selbst": bool(SELBST) and c.get("ID", "").startswith(SELBST),
            "aktion": AKTION.get(name, ""),
        })
    liste.sort(key=lambda x: (x["selbst"], x["zustand"] != "running", x["anzeige"].lower()))
    return liste


def compose_aufruf(name):
    lab = json.loads(docker("inspect", "--format", "{{json .Config.Labels}}", name)) or {}
    proj = lab.get("com.docker.compose.project")
    dateien = lab.get("com.docker.compose.project.config_files", "")
    ordner = lab.get("com.docker.compose.project.working_dir", "")
    if not proj or not dateien:
        return None
    args = ["compose", "-p", proj, "--project-directory", ordner]
    for d in dateien.split(","):
        args += ["-f", d]
    dienst = lab.get("com.docker.compose.service")
    return args, dienst


def aktualisieren(name):
    bild = docker("inspect", "--format", "{{.Config.Image}}", name).strip()
    vorher = docker("image", "inspect", "--format", "{{.Id}}", bild).strip()
    docker("pull", "-q", bild, timeout=900)
    nachher = docker("image", "inspect", "--format", "{{.Id}}", bild).strip()
    if vorher == nachher:
        UPDATES[bild] = {"neu": False, "geprueft": time.time()}
        return "schon aktuell"
    c = compose_aufruf(name)
    if not c:
        raise RuntimeError("Neues Image geladen. Der Container ist nicht per Compose gestartet und muss von Hand neu erstellt werden.")
    args, dienst = c
    docker(*args, "up", "-d", *([dienst] if dienst else []), timeout=600)
    UPDATES[bild] = {"neu": False, "geprueft": time.time()}
    return "aktualisiert"


def aktion_ausfuehren(name, was):
    try:
        if was in ("start", "stop", "restart"):
            docker(was, name, timeout=120)
            return {"ok": True, "text": {"start": "gestartet", "stop": "gestoppt", "restart": "neu gestartet"}[was]}
        if was == "update":
            return {"ok": True, "text": aktualisieren(name)}
        raise RuntimeError("Unbekannte Aktion")
    finally:
        AKTION.pop(name, None)


def update_pruefung():
    """Alle 6 Stunden: liegt in der Registry ein neueres Image?"""
    time.sleep(30)
    while True:
        try:
            bilder = {c["bild"] for c in container_liste() if c["zustand"] == "running"}
            for b in bilder:
                try:
                    lokal = docker("image", "inspect", "--format", "{{json .RepoDigests}}", b)
                    digests = [d.split("@")[-1] for d in (json.loads(lokal) or [])]
                    if not digests:
                        continue
                    fern = docker("buildx", "imagetools", "inspect", b, "--format", "{{json .Manifest}}", timeout=60)
                    fd = (json.loads(fern) or {}).get("digest", "")
                    UPDATES[b] = {"neu": bool(fd) and fd not in digests, "geprueft": time.time()}
                except Exception:
                    pass
        except Exception:
            pass
        time.sleep(6 * 3600)



# ---------------------------------------------------------------- Stacks
import re as _re
import shutil as _shutil
import tempfile as _tempfile

STACKS = os.environ.get("STACKS", "/opt/stacks").rstrip("/")
DATEINAMEN = ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml")
NAME_OK = _re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}$")


def _datei_in(ordner):
    for n in DATEINAMEN:
        if os.path.isfile(os.path.join(ordner, n)):
            return os.path.join(ordner, n)
    return ""


def eigenes_projekt():
    try:
        lab = json.loads(docker("inspect", "--format", "{{json .Config.Labels}}", SELBST)) or {}
        return lab.get("com.docker.compose.project", "")
    except Exception:
        return ""


def stack_liste():
    stacks = {}
    if os.path.isdir(STACKS):
        for n in sorted(os.listdir(STACKS)):
            o = os.path.join(STACKS, n)
            d = _datei_in(o) if os.path.isdir(o) else ""
            if d:
                stacks[n] = {"name": n, "ordner": o, "datei": d, "extern": False}
    # Compose-Projekte, die woanders liegen (z. B. /root/schichtlohn)
    zaehler = {}
    try:
        for z in docker("ps", "-a", "--format", "{{json .}}").splitlines():
            c = json.loads(z)
            lab = labels_lesen(c.get("Labels", ""))
            pj = lab.get("com.docker.compose.project")
            if not pj:
                continue
            zz = zaehler.setdefault(pj, [0, 0])
            zz[1] += 1
            if c.get("State") == "running":
                zz[0] += 1
            if pj not in stacks:
                ordner = lab.get("com.docker.compose.project.working_dir", "")
                datei = (lab.get("com.docker.compose.project.config_files", "") or "").split(",")[0]
                if datei and os.path.isfile(datei):
                    stacks[pj] = {"name": pj, "ordner": ordner, "datei": datei, "extern": True}
    except Exception:
        pass
    selbst = eigenes_projekt()
    out = []
    for n, st in stacks.items():
        l, g = zaehler.get(n, [0, 0])
        st.update({"laufen": l, "gesamt": g, "selbst": n == selbst, "schreibbar": os.access(st["datei"], os.W_OK),
                   "anzeige": NAMEN.get(n, n.capitalize())})
        out.append(st)
    out.sort(key=lambda x: (x["selbst"], x["anzeige"].lower()))
    return out


def stack_holen(name):
    for st in stack_liste():
        if st["name"] == name:
            return st
    raise RuntimeError("Stack nicht gefunden")


def _lesen(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def stack_inhalt(name):
    st = stack_holen(name)
    return {**st, "compose": _lesen(st["datei"]), "env": _lesen(os.path.join(st["ordner"], ".env"))}


def _compose(st, *args, timeout=900):
    r = subprocess.run(["docker", "compose", "-p", st["name"], "--project-directory", st["ordner"], "-f", st["datei"], *args],
                       capture_output=True, text=True, timeout=timeout)
    text = (r.stdout + r.stderr).strip()
    return r.returncode == 0, text


def stack_pruefen(st, compose, env):
    """Compose-Text prüfen, ohne die echte Datei anzufassen."""
    tmp = _tempfile.mkdtemp(prefix="pruef-")
    try:
        d = os.path.join(tmp, "compose.yaml")
        with open(d, "w", encoding="utf-8") as f:
            f.write(compose)
        e = os.path.join(tmp, ".env")
        with open(e, "w", encoding="utf-8") as f:
            f.write(env or "")
        projekt = st["ordner"] if os.path.isdir(st["ordner"]) else tmp
        r = subprocess.run(["docker", "compose", "-p", st["name"], "--project-directory", projekt, "-f", d,
                            "--env-file", e, "config", "-q"], capture_output=True, text=True, timeout=60)
        fehler = (r.stdout + r.stderr).strip().replace(d, "compose.yaml")
        return r.returncode == 0, fehler
    finally:
        _shutil.rmtree(tmp, ignore_errors=True)


def selbst_helfer(st, *args):
    """Eigenen Stack über einen kurzlebigen Helfer-Container ändern – sonst würde sich das Schaltwerk selbst beenden."""
    bild = docker("inspect", "--format", "{{.Config.Image}}", SELBST).strip()
    befehl = " ".join(["docker", "compose", "-p", st["name"], "--project-directory", st["ordner"], "-f", st["datei"], *args])
    try:
        docker("rm", "-f", "schaltwerk-helfer", timeout=30)
    except Exception:
        pass
    # Alpine-Bild (alter Aufbau): Docker-Werkzeuge per apk holen. Debian-Bild (neuer Aufbau): die Werkzeuge des
    # LXC einhängen – dann hängt nichts mehr am Alpine-Paketserver.
    if _shutil.which("apk"):
        extra, vorher = [], "apk add --no-cache -q docker-cli docker-cli-compose && "
    else:
        extra = ["-v", "/usr/bin/docker:/usr/bin/docker:ro",
                 "-v", "/usr/libexec/docker/cli-plugins:/usr/libexec/docker/cli-plugins:ro"]
        vorher = ""
    docker("run", "-d", "--rm", "--name", "schaltwerk-helfer", "-v", "/var/run/docker.sock:/var/run/docker.sock",
           *extra, "-v", f"{st['ordner']}:{st['ordner']}", bild, "sh", "-c",
           f"sleep 2 && {vorher}{befehl}", timeout=120)
    return "Das Schaltwerk startet gleich neu. Die Seite lädt sich in etwa einer Minute selbst neu."


def stack_aktion(name, was, daten=None):
    daten = daten or {}
    if was == "pruefen":
        try:
            st = stack_holen(name)
        except Exception:
            st = {"name": name if NAME_OK.match(name) else "neu", "ordner": os.path.join(STACKS, name), "datei": ""}
        ok, txt = stack_pruefen(st, daten.get("compose", ""), daten.get("env", ""))
        return {"ok": ok, "text": txt or "Compose-Datei ist gültig"}
    st = stack_holen(name)
    if was == "pruefen":
        ok, txt = stack_pruefen(st, daten.get("compose", ""), daten.get("env", ""))
        return {"ok": ok, "text": txt or "Compose-Datei ist gültig"}
    if was == "speichern":
        compose, env = daten.get("compose", ""), daten.get("env", "")
        ok, txt = stack_pruefen(st, compose, env)
        if not ok:
            return {"ok": False, "text": txt}
        if not st["schreibbar"]:
            return {"ok": False, "text": f"{st['datei']} ist schreibgeschützt eingebunden."}
        alt = _lesen(st["datei"])
        if alt and alt != compose:
            with open(st["datei"] + ".bak", "w", encoding="utf-8") as f:
                f.write(alt)
        with open(st["datei"], "w", encoding="utf-8") as f:
            f.write(compose)
        envpfad = os.path.join(st["ordner"], ".env")
        if env.strip() or os.path.exists(envpfad):
            with open(envpfad, "w", encoding="utf-8") as f:
                f.write(env)
        if not daten.get("deploy"):
            return {"ok": True, "text": "Gespeichert"}
        was = "up"
    if st["selbst"] and was in ("up", "update", "restart", "down"):
        if was == "down":
            return {"ok": False, "text": "Das Schaltwerk kann sich nicht selbst stoppen."}
        args = {"up": ["up", "-d"], "update": ["up", "-d", "--pull", "always"], "restart": ["restart"]}[was]
        return {"ok": True, "text": selbst_helfer(st, *args), "selbst": True}
    if was == "up":
        ok, txt = _compose(st, "up", "-d", "--remove-orphans")
    elif was == "update":
        ok, txt = _compose(st, "pull")
        if ok:
            ok, t2 = _compose(st, "up", "-d", "--remove-orphans")
            txt = (txt + "\n" + t2).strip()
    elif was == "down":
        ok, txt = _compose(st, "stop", timeout=180)
    elif was == "restart":
        ok, txt = _compose(st, "restart", timeout=180)
    else:
        raise RuntimeError("Unbekannte Aktion")
    return {"ok": ok, "text": txt or "Fertig"}


def stack_neu(name, compose, env):
    if not NAME_OK.match(name or ""):
        raise RuntimeError("Name nur aus Kleinbuchstaben, Ziffern, - und _")
    o = os.path.join(STACKS, name)
    if os.path.exists(o):
        raise RuntimeError("Diesen Stack gibt es schon")
    st = {"name": name, "ordner": o, "datei": os.path.join(o, "compose.yaml")}
    ok, txt = stack_pruefen(st, compose, env)
    if not ok:
        return {"ok": False, "text": txt}
    os.makedirs(o)
    with open(st["datei"], "w", encoding="utf-8") as f:
        f.write(compose)
    if env.strip():
        with open(os.path.join(o, ".env"), "w", encoding="utf-8") as f:
            f.write(env)
    ok, txt = _compose(st, "up", "-d")
    return {"ok": ok, "text": txt or "Angelegt und gestartet"}


# ---------------------------------------------------------------- MCP (Claude)
# Adresse: /mcp/<MCP_SCHLUESSEL>. Der Schlüssel steht in der Adresse, weil claude.ai bei eigenen Konnektoren keine Kopfzeilen setzen kann.
MCP_SCHLUESSEL = os.environ.get("MCP_SCHLUESSEL", "").strip()
MCP_PROTOKOLLE = ("2025-06-18", "2025-03-26", "2024-11-05")
GEHEIM_WORT = _re.compile(r"(pass|secret|token|key|schl|kennwort|pwd)", _re.I)


def env_maskiert(text):
    out = []
    for z in (text or "").splitlines():
        k, gl, v = z.partition("=")
        if gl and not z.lstrip().startswith("#") and GEHEIM_WORT.search(k) and v.strip():
            out.append(f"{k}=•••")
        else:
            out.append(z)
    return "\n".join(out)


def env_setzen(text, werte):
    zeilen, gesetzt = (text or "").splitlines(), set()
    for i, z in enumerate(zeilen):
        k = z.partition("=")[0].strip()
        if k in werte:
            zeilen[i] = f"{k}={werte[k]}"
            gesetzt.add(k)
    zeilen += [f"{k}={v}" for k, v in werte.items() if k not in gesetzt]
    return "\n".join(zeilen) + "\n"


def _w_uebersicht(a):
    h = host_werte()
    h.pop("fehler", None)
    return {"host": h, "container": [{k: c[k] for k in ("name", "anzeige", "bild", "zustand", "status", "gesund", "ports", "ram", "cpu", "update")}
                                     for c in container_liste()]}


def _w_logs(a):
    r = subprocess.run(["docker", "logs", "--tail", str(min(int(a.get("zeilen") or 150), 1000)), "--timestamps", str(a["name"])],
                       capture_output=True, text=True, timeout=30)
    return {"name": a["name"], "logs": (r.stdout + r.stderr)[-60000:]}


def _w_container(a):
    name, was = str(a["name"]), str(a["aktion"])
    if was not in ("start", "stop", "restart", "update"):
        raise RuntimeError("aktion: start, stop, restart oder update")
    if any(c["selbst"] for c in container_liste() if c["name"] == name):
        raise RuntimeError("Das Schaltwerk steuert sich über stack_aktion, nicht über container_aktion.")
    AKTION[name] = was
    return aktion_ausfuehren(name, was)


def _w_stacks(a):
    return {"stacks_ordner": STACKS, "stacks": [{k: st[k] for k in ("name", "ordner", "datei", "laufen", "gesamt", "extern", "selbst", "schreibbar")}
                                                for st in stack_liste()]}


def _w_stack_lesen(a):
    i = stack_inhalt(str(a["name"]))
    i["env"] = env_maskiert(i["env"])
    return {k: i[k] for k in ("name", "datei", "compose", "env", "laufen", "gesamt", "selbst")}


def _w_stack_pruefen(a):
    name = str(a.get("name") or "neu")
    try:
        st = stack_holen(name)
    except Exception:
        st = {"name": name, "ordner": os.path.join(STACKS, name), "datei": ""}
    ok, txt = stack_pruefen(st, a["compose"], a.get("env", ""))
    return {"gueltig": ok, "meldung": txt or "Compose-Datei ist gültig"}


def _w_stack_speichern(a):
    i = stack_inhalt(str(a["name"]))
    env = env_setzen(i["env"], a["env_setzen"]) if a.get("env_setzen") else i["env"]
    return stack_aktion(i["name"], "speichern", {"compose": a["compose"], "env": env, "deploy": bool(a.get("deploy", True))})


def _w_stack_anlegen(a):
    env = env_setzen("", a.get("env_setzen") or {}) if a.get("env_setzen") else ""
    return stack_neu(str(a["name"]).strip(), a["compose"], env)


def _w_stack_aktion(a):
    was = str(a["aktion"])
    if was not in ("up", "down", "update", "restart"):
        raise RuntimeError("aktion: up, down, update oder restart")
    return stack_aktion(str(a["name"]), was)


S_NAME = {"type": "string", "description": "Name des Stacks bzw. Containers"}
WERKZEUGE = [
    ("uebersicht", "Zustand des Servers: Proxmox-Werte (CPU, RAM, SSD, Gäste) und alle Docker-Container mit Status, RAM und Ports.", {}, [], True, _w_uebersicht),
    ("container_logs", "Die letzten Log-Zeilen eines Containers.", {"name": S_NAME, "zeilen": {"type": "integer", "description": "Standard 150, höchstens 1000"}}, ["name"], True, _w_logs),
    ("container_aktion", "Einen Container starten, stoppen, neu starten oder aktualisieren (neues Image holen und neu erstellen).",
     {"name": S_NAME, "aktion": {"type": "string", "enum": ["start", "stop", "restart", "update"]}}, ["name", "aktion"], False, _w_container),
    ("stacks_liste", "Alle Compose-Stacks (Ordner unter /opt/stacks und laufende Compose-Projekte) mit Status.", {}, [], True, _w_stacks),
    ("stack_lesen", "compose.yaml und .env eines Stacks lesen. Geheime Werte in .env (Passwörter, Tokens) sind maskiert.", {"name": S_NAME}, ["name"], True, _w_stack_lesen),
    ("stack_pruefen", "Einen Compose-Text prüfen (docker compose config), ohne etwas zu speichern. Vor jedem Speichern oder Anlegen benutzen.",
     {"name": S_NAME, "compose": {"type": "string"}, "env": {"type": "string", "description": "optional, Inhalt der .env zum Prüfen"}}, ["compose"], True, _w_stack_pruefen),
    ("stack_speichern", "compose.yaml eines bestehenden Stacks ersetzen (alte Fassung bleibt als .bak) und standardmäßig deployen. "
     "Die .env bleibt erhalten; einzelne Werte über env_setzen ergänzen oder ändern.",
     {"name": S_NAME, "compose": {"type": "string", "description": "kompletter neuer Inhalt der compose.yaml"},
      "env_setzen": {"type": "object", "description": "Schlüssel → Wert, wird in die .env geschrieben", "additionalProperties": {"type": "string"}},
      "deploy": {"type": "boolean", "description": "Standard true"}}, ["name", "compose"], False, _w_stack_speichern),
    ("stack_anlegen", "Neuen Stack unter /opt/stacks/<name> anlegen und starten. Daten-Ordner am besten unter /opt/stacks/<name>/daten einbinden.",
     {"name": {"type": "string", "description": "Kleinbuchstaben, Ziffern, - und _"}, "compose": {"type": "string"},
      "env_setzen": {"type": "object", "additionalProperties": {"type": "string"}}}, ["name", "compose"], False, _w_stack_anlegen),
    ("stack_aktion", "Stack starten (up), stoppen (down), aktualisieren (update = Images holen und neu starten) oder neu starten (restart).",
     {"name": S_NAME, "aktion": {"type": "string", "enum": ["up", "down", "update", "restart"]}}, ["name", "aktion"], False, _w_stack_aktion),
]
W_NACH_NAME = {w[0]: w for w in WERKZEUGE}


def mcp_bearbeiten(n):
    if not isinstance(n, dict) or n.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Ungültige Anfrage"}}
    mid, methode, p = n.get("id"), n.get("method"), n.get("params") or {}
    if mid is None:
        return None
    if methode == "initialize":
        v = p.get("protocolVersion")
        erg = {"protocolVersion": v if v in MCP_PROTOKOLLE else MCP_PROTOKOLLE[0], "capabilities": {"tools": {"listChanged": False}},
               "serverInfo": {"name": "Schaltwerk", "title": f"{APP_NAME} – Docker-Server", "version": VERSION},
               "instructions": "Schaltwerk steuert die Docker-Container auf dem Proxmox-NUC (LXC 100, 192.168.1.30) des Nutzers. "
                               "Neue Dienste als Stack anlegen: erst stack_pruefen, dann stack_anlegen. Daten in /opt/stacks/<name>/… ablegen. "
                               "Freie Ports vorher mit uebersicht prüfen. Vor Änderungen kurz sagen, was passiert; Passwörter nie ins compose schreiben, "
                               "sondern über env_setzen und ${VARIABLE}."}
    elif methode == "ping":
        erg = {}
    elif methode == "tools/list":
        erg = {"tools": [{"name": w[0], "description": w[1], "inputSchema": {"type": "object", "properties": w[2], "required": w[3]},
                          "annotations": {"readOnlyHint": w[4], "destructiveHint": not w[4]}} for w in WERKZEUGE]}
    elif methode == "tools/call":
        w = W_NACH_NAME.get(p.get("name"))
        if not w:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "Unbekanntes Werkzeug"}}
        try:
            d = w[5](p.get("arguments") or {})
            erg = {"content": [{"type": "text", "text": json.dumps(d, ensure_ascii=False)}], "structuredContent": d,
                   "isError": isinstance(d, dict) and d.get("ok") is False}
        except Exception as e:
            erg = {"content": [{"type": "text", "text": "Fehler: " + str(e)}], "isError": True}
    elif methode in ("resources/list", "prompts/list"):
        erg = {methode.split("/")[0]: []}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Unbekannte Methode"}}
    return {"jsonrpc": "2.0", "id": mid, "result": erg}

# ---------------------------------------------------------------- Proxmox
def pve(pfad):
    req = urllib.request.Request(PVE_URL + "/api2/json" + pfad,
                                 headers={"Authorization": "PVEAPIToken=" + PVE_TOKEN})
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with urllib.request.urlopen(req, timeout=8, context=ctx) as r:
        return json.loads(r.read().decode())["data"]


def lokal_werte():
    mem = {}
    with open("/proc/meminfo") as f:
        for z in f:
            k, v = z.split(":", 1)
            mem[k] = int(v.split()[0]) * 1024
    st = os.statvfs("/")
    return {"ram": mem.get("MemTotal", 0) - mem.get("MemAvailable", 0), "ram_max": mem.get("MemTotal", 0),
            "disk": (st.f_blocks - st.f_bfree) * st.f_frsize, "disk_max": st.f_blocks * st.f_frsize}


def host_werte():
    if PVE_URL and PVE_NODE and PVE_TOKEN:
        try:
            s = pve(f"/nodes/{PVE_NODE}/status")
            gaeste = []
            for art in ("lxc", "qemu"):
                try:
                    for g in pve(f"/nodes/{PVE_NODE}/{art}"):
                        gaeste.append({"id": g.get("vmid"), "name": g.get("name"), "art": "CT" if art == "lxc" else "VM",
                                       "zustand": g.get("status"), "ram": g.get("mem", 0), "ram_max": g.get("maxmem", 0),
                                       "cpu": g.get("cpu", 0)})
                except Exception:
                    pass
            gaeste.sort(key=lambda g: int(g["id"] or 0))
            return {"quelle": "proxmox", "knoten": PVE_NODE,
                    "cpu": s.get("cpu", 0), "kerne": (s.get("cpuinfo") or {}).get("cpus"),
                    "cpu_name": (s.get("cpuinfo") or {}).get("model", ""),
                    "ram": s["memory"]["used"], "ram_max": s["memory"]["total"],
                    "disk": s["rootfs"]["used"], "disk_max": s["rootfs"]["total"],
                    "laufzeit": s.get("uptime", 0), "version": s.get("pveversion", ""),
                    "last": s.get("loadavg", []), "gaeste": gaeste, "lokal": lokal_werte()}
        except Exception as e:
            fehler = str(e)
    else:
        fehler = ""
    # Ohne Proxmox: Werte des eigenen Containers (LXC zeigt seine Grenzen)
    mem = {}
    with open("/proc/meminfo") as f:
        for z in f:
            k, v = z.split(":", 1)
            mem[k] = int(v.split()[0]) * 1024
    st = os.statvfs("/")
    with open("/proc/uptime") as f:
        lz = float(f.read().split()[0])
    with open("/proc/loadavg") as f:
        last = f.read().split()[:3]
    kerne = os.cpu_count() or 1
    return {"quelle": "container", "fehler": fehler, "cpu": min(1.0, float(last[0]) / kerne), "kerne": kerne,
            "ram": mem.get("MemTotal", 0) - mem.get("MemAvailable", 0), "ram_max": mem.get("MemTotal", 0),
            "disk": (st.f_blocks - st.f_bfree) * st.f_frsize, "disk_max": st.f_blocks * st.f_frsize,
            "laufzeit": lz, "last": last, "gaeste": [], "lokal": None}


# ---------------------------------------------------------------- Anmeldung
def sitzung_neu():
    t = str(int(time.time()))
    sig = hmac.new(GEHEIM, t.encode(), hashlib.sha256).hexdigest()
    return f"{t}.{sig}"


def sitzung_ok(wert):
    try:
        t, sig = wert.split(".", 1)
        if time.time() - int(t) > 30 * 86400:
            return False
        return hmac.compare_digest(sig, hmac.new(GEHEIM, t.encode(), hashlib.sha256).hexdigest())
    except Exception:
        return False


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "Schaltwerk/" + VERSION

    def log_message(self, *a):
        pass

    def _antwort(self, code, body, typ="application/json; charset=utf-8", kopf=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (kopf or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _angemeldet(self):
        for teil in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = teil.strip().partition("=")
            if k == "wb" and sitzung_ok(v):
                return True
        return False

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self._antwort(200, SEITE.replace("__NAME__", APP_NAME.replace("<", "").replace(">", "")), "text/html; charset=utf-8")
        if u.path.startswith("/mcp"):
            return self._antwort(405, {"fehler": "nur POST"}, kopf={"Allow": "POST"})
        if u.path == "/gesund":
            return self._antwort(200, {"ok": True})
        if not self._angemeldet():
            return self._antwort(401, {"fehler": "anmelden"})
        try:
            if u.path == "/api/uebersicht":
                return self._antwort(200, {"host": host_werte(), "container": container_liste(),
                                           "links": LINKS, "version": VERSION, "mcp": bool(MCP_SCHLUESSEL)})
            if u.path == "/api/stacks":
                return self._antwort(200, stack_liste())
            if u.path.startswith("/api/stacks/"):
                return self._antwort(200, stack_inhalt(urllib.parse.unquote(u.path.split("/", 3)[3])))
            if u.path.startswith("/api/logs/"):
                name = urllib.parse.unquote(u.path.split("/", 3)[3])
                n = urllib.parse.parse_qs(u.query).get("n", ["300"])[0]
                r = subprocess.run(["docker", "logs", "--tail", str(int(n)), "--timestamps", name],
                                   capture_output=True, text=True, timeout=30)
                return self._antwort(200, {"text": (r.stdout + r.stderr)[-200000:]})
        except Exception as e:
            return self._antwort(500, {"fehler": str(e)})
        self._antwort(404, {"fehler": "nicht gefunden"})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        laenge = int(self.headers.get("Content-Length") or 0)
        roh = self.rfile.read(laenge) if laenge else b"{}"
        try:
            daten = json.loads(roh or b"{}")
        except Exception:
            daten = {}
        if u.path.startswith("/mcp"):
            if not MCP_SCHLUESSEL or not hmac.compare_digest(u.path.rstrip("/"), "/mcp/" + MCP_SCHLUESSEL):
                time.sleep(1)
                return self._antwort(404, {"fehler": "nicht gefunden"})
            if isinstance(daten, list):
                antw = [a for a in (mcp_bearbeiten(x) for x in daten) if a is not None]
            else:
                antw = mcp_bearbeiten(daten)
            if antw is None or antw == []:
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            return self._antwort(200, antw)
        if u.path == "/api/anmelden":
            if not PASSWORT:
                return self._antwort(503, {"fehler": "PASSWORT ist in der Compose-Datei nicht gesetzt"})
            if hmac.compare_digest(str(daten.get("passwort", "")), PASSWORT):
                return self._antwort(200, {"ok": True}, kopf={
                    "Set-Cookie": f"wb={sitzung_neu()}; Path=/; HttpOnly; SameSite=Strict; Max-Age={30*86400}"})
            time.sleep(1)
            return self._antwort(403, {"fehler": "Passwort stimmt nicht"})
        if u.path == "/api/abmelden":
            return self._antwort(200, {"ok": True}, kopf={"Set-Cookie": "wb=; Path=/; Max-Age=0"})
        if not self._angemeldet():
            return self._antwort(401, {"fehler": "anmelden"})
        teile = u.path.strip("/").split("/")
        if teile == ["api", "stacks"]:
            try:
                return self._antwort(200, stack_neu(str(daten.get("name", "")).strip(), daten.get("compose", ""), daten.get("env", "")))
            except Exception as e:
                return self._antwort(400, {"fehler": str(e)})
        if len(teile) == 4 and teile[:2] == ["api", "stacks"]:
            name, was = urllib.parse.unquote(teile[2]), teile[3]
            schluessel = "stack:" + name
            with _lock:
                if AKTION.get(schluessel) and was != "pruefen":
                    return self._antwort(409, {"fehler": "Läuft schon: " + AKTION[schluessel]})
                if was != "pruefen":
                    AKTION[schluessel] = was
            try:
                return self._antwort(200, stack_aktion(name, was, daten))
            except Exception as e:
                return self._antwort(500, {"fehler": str(e)})
            finally:
                if was != "pruefen":
                    AKTION.pop(schluessel, None)
        if len(teile) == 4 and teile[:2] == ["api", "c"]:
            name, was = urllib.parse.unquote(teile[2]), teile[3]
            with _lock:
                if AKTION.get(name):
                    return self._antwort(409, {"fehler": "Läuft schon: " + AKTION[name]})
                AKTION[name] = was
            try:
                return self._antwort(200, aktion_ausfuehren(name, was))
            except Exception as e:
                return self._antwort(500, {"fehler": str(e)})
        self._antwort(404, {"fehler": "nicht gefunden"})


SEITE = r"""<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="theme-color" content="#050706">
<title>__NAME__</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@500;600&family=IBM+Plex+Mono&family=IBM+Plex+Sans:wght@400;500&display=swap" rel="stylesheet">
<style>
:root{--bg:#050706;--glass:rgba(255,255,255,.045);--glass-2:rgba(255,255,255,.075);--line:rgba(190,255,215,.10);--line-2:rgba(190,255,215,.18);
--fg:#eef4f0;--fg-2:#a9b7ae;--fg-3:#6f7d74;--accent:#3fd47f;--accent-ink:#04140a;--accent-soft:rgba(63,212,127,.14);--warn:#f2b84b;--bad:#ff6b5e;
--track:rgba(255,255,255,.12);--f-display:"Chakra Petch","Segoe UI",system-ui,sans-serif;--f-body:"IBM Plex Sans",system-ui,-apple-system,sans-serif;
--f-mono:"IBM Plex Mono",ui-monospace,Menlo,monospace;--r:14px;--r-s:9px}
*{box-sizing:border-box}
html,body{margin:0;background:radial-gradient(1200px 600px at 85% -10%,rgba(63,212,127,.09),transparent 60%),radial-gradient(900px 500px at -10% 110%,rgba(63,212,127,.05),transparent 60%),var(--bg);
color:var(--fg);font:15px/1.5 var(--f-body);min-height:100vh}
.wrap{max-width:980px;margin:0 auto;padding:max(18px,env(safe-area-inset-top)) 18px 40px}
header{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:20px}
.marke{display:flex;align-items:center;gap:12px}
.logo{width:38px;height:38px;border-radius:11px;background:var(--accent-soft);display:grid;place-items:center;color:var(--accent)}
h1{font:600 20px/1.1 var(--f-display);margin:0;letter-spacing:.2px}
.sub{font-size:12.5px;color:var(--fg-3)}
.pill{font-size:12px;padding:4px 11px;border-radius:20px;background:var(--accent-soft);color:var(--accent);white-space:nowrap}
.pill.warn{background:rgba(242,184,75,.13);color:var(--warn)}.pill.bad{background:rgba(255,107,94,.13);color:var(--bad)}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin-bottom:22px}
@media(max-width:720px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
.kachel{background:var(--glass);border:1px solid var(--line);border-radius:var(--r);padding:13px 14px}
.kachel .l{font-size:12px;color:var(--fg-2)}.kachel .w{font:500 22px/1.25 var(--f-display)}.kachel .w small{font:400 12.5px var(--f-body);color:var(--fg-3)}
.bar{height:4px;background:var(--track);border-radius:2px;margin-top:9px;overflow:hidden}.bar i{display:block;height:100%;background:var(--accent);border-radius:2px;transition:width .5s}
.bar i.warn{background:var(--warn)}.bar i.bad{background:var(--bad)}
h2{font:500 13px var(--f-body);color:var(--fg-2);margin:0 0 9px;display:flex;justify-content:space-between}
.liste{display:flex;flex-direction:column;gap:8px;margin-bottom:22px}
.dienst{display:flex;align-items:center;gap:12px;background:var(--glass);border:1px solid var(--line);border-radius:var(--r);padding:12px 14px;flex-wrap:wrap}
.dot{width:9px;height:9px;border-radius:50%;background:var(--fg-3);flex:none}.dot.an{background:var(--accent)}.dot.warn{background:var(--warn)}.dot.bad{background:var(--bad)}
.info{flex:1;min-width:160px}.info b{font-weight:500;font-size:14.5px}.info .m{font-size:12px;color:var(--fg-3);font-family:var(--f-mono);word-break:break-all}
.knoepfe{display:flex;gap:6px;flex-wrap:wrap}
button,.btn{font:500 12.5px var(--f-body);color:var(--fg-2);background:transparent;border:1px solid var(--line-2);border-radius:var(--r-s);padding:6px 11px;cursor:pointer;
display:inline-flex;align-items:center;gap:6px;text-decoration:none;transition:background .15s,color .15s}
button:hover,.btn:hover{background:var(--glass-2);color:var(--fg)}button:disabled{opacity:.5;cursor:wait}
.btn.prim{background:var(--accent);color:var(--accent-ink);border-color:var(--accent)}.btn.prim:hover{filter:brightness(1.08)}
button.gefahr:hover{color:var(--bad);border-color:rgba(255,107,94,.4)}
.gaeste{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:8px;margin-bottom:22px}
.gast{background:var(--glass);border:1px solid var(--line);border-radius:var(--r);padding:10px 12px;display:flex;align-items:center;gap:10px;font-size:13px}
.gast .m{color:var(--fg-3);font-size:12px}
.links{display:flex;gap:8px;flex-wrap:wrap}
svg{width:16px;height:16px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none}
.logo svg{width:20px;height:20px}
.modal{position:fixed;inset:0;background:rgba(0,0,0,.6);display:none;align-items:center;justify-content:center;padding:16px;z-index:9}
.modal.auf{display:flex}
.fenster{background:#0b100d;border:1px solid var(--line-2);border-radius:var(--r);width:min(920px,100%);max-height:86vh;display:flex;flex-direction:column}
.fenster header{margin:0;padding:12px 14px;border-bottom:1px solid var(--line)}
pre{margin:0;padding:14px;overflow:auto;font:12px/1.5 var(--f-mono);color:var(--fg-2);white-space:pre-wrap;word-break:break-all}
.login{max-width:340px;margin:18vh auto 0;text-align:center}
.login input{width:100%;font:15px var(--f-body);color:var(--fg);background:var(--glass);border:1px solid var(--line-2);border-radius:var(--r-s);padding:11px 13px;margin:18px 0 10px;outline:none}
.login input:focus{border-color:var(--accent)}
.login .btn{width:100%;justify-content:center;padding:10px}
.fehler{color:var(--bad);font-size:13px;min-height:20px}
.toast{position:fixed;left:50%;bottom:22px;transform:translateX(-50%) translateY(20px);background:#0b100d;border:1px solid var(--line-2);border-radius:var(--r-s);padding:9px 14px;
font-size:13.5px;opacity:0;transition:.25s;pointer-events:none;z-index:10}.toast.auf{opacity:1;transform:translateX(-50%)}
.leer{color:var(--fg-3);font-size:13px;padding:6px 2px}
.dreh{animation:dreh 1s linear infinite}@keyframes dreh{to{transform:rotate(360deg)}}
.kopf-logo{width:42px;height:42px;border-radius:11px;background:#1d1f23;display:grid;place-items:center;flex:none}
.ringe{display:flex;gap:4px;background:var(--glass);border:1px solid var(--line);border-radius:var(--r);padding:14px 6px;margin-bottom:22px}
.ring{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;gap:3px;text-align:center}
.ring .rk{position:relative;width:84px;height:84px}.ring .rk svg.rs{width:84px;height:84px;stroke:none}
.ring .ri{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center}
.ring .rv{font:500 15px var(--f-display);margin-top:2px}.ring .rl{font-size:12.5px;color:var(--fg-2)}.ring .rs2{font-size:11.5px;color:var(--fg-3)}
.ring circle{fill:none;stroke-width:6.5}.ring .bg{stroke:var(--track)}.ring .vg{stroke:var(--accent);stroke-linecap:round;transition:stroke-dasharray .6s}.ring .vg.warn{stroke:var(--warn)}.ring .vg.bad{stroke:var(--bad)}
.kacheln{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:10px;margin-bottom:22px}
.dk{background:var(--glass);border:1px solid var(--line);border-radius:var(--r);padding:14px;display:flex;flex-direction:column;gap:10px}
.dk.aus{opacity:.75}.dk .oben{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
.dk .sym{width:46px;height:46px;border-radius:12px;background:var(--accent-soft);display:grid;place-items:center;color:var(--accent);flex:none}
.dk.aus .sym{background:var(--glass-2);color:var(--fg-3)}.dk .rechts{display:flex;gap:6px;align-items:center}
.dk b{font-weight:500;font-size:15px;display:block}.dk .m{font-size:12px;color:var(--fg-3);font-family:var(--f-mono);word-break:break-word}
.dk .knoepfe{display:grid;grid-template-columns:repeat(auto-fit,minmax(70px,1fr));gap:6px}.dk .knoepfe>*{justify-content:center}
svg.sl{stroke:none;fill:none}
@media(max-width:560px){.ring .rk,.ring .rk svg.rs{width:68px;height:68px}.ring .rv{font-size:13px}}
.reiter{display:flex;gap:6px;margin-bottom:18px}.reiter button.on{background:var(--accent-soft);color:var(--accent);border-color:rgba(63,212,127,.35)}
.st-grid{display:grid;grid-template-columns:220px minmax(0,1fr);gap:12px}@media(max-width:760px){.st-grid{grid-template-columns:1fr}}
.st-liste{display:flex;flex-direction:column;gap:6px}
.st-e{text-align:left;display:block;width:100%;padding:10px 12px;border-radius:12px;border:1px solid var(--line);background:transparent;color:var(--fg);cursor:pointer;font:inherit}
.st-e:hover{background:var(--glass)}.st-e.on{background:var(--accent-soft);border-color:rgba(63,212,127,.35)}
.st-e .n{display:flex;align-items:center;gap:8px;font-size:14px;font-weight:500}.st-e .z{font-size:11.5px;color:var(--fg-3);margin-left:17px}
.st-ed{background:var(--glass);border:1px solid var(--line);border-radius:var(--r);padding:14px;min-width:0}
.st-kopf{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.st-kopf .pfad{font:11.5px var(--f-mono);color:var(--fg-3);word-break:break-all}
.st-tabs{display:flex;gap:4px;margin-bottom:8px}.st-tabs button{padding:4px 10px;font-size:12px}.st-tabs button.on{background:var(--glass-2);color:var(--fg)}
.ed{position:relative;display:flex;background:#030504;border:1px solid var(--line);border-radius:10px;height:min(62vh,560px);overflow:hidden;font:12.5px/1.6 var(--f-mono)}
.ed .nr{padding:10px 8px 10px 10px;color:var(--fg-3);text-align:right;user-select:none;white-space:pre;overflow:hidden;min-width:38px;border-right:1px solid var(--line)}
.ed .feld{position:relative;flex:1;min-width:0}
.ed pre,.ed textarea{position:absolute;inset:0;margin:0;padding:10px 12px;font:inherit;white-space:pre;overflow:auto;tab-size:2;border:0;outline:none}
.ed pre{color:var(--fg-2);pointer-events:none}.ed textarea{background:transparent;color:transparent;caret-color:var(--fg);resize:none}
.ed textarea::selection{background:rgba(63,212,127,.25);color:transparent}
.hk{color:var(--accent)}.hs{color:var(--warn)}.hc{color:var(--fg-3);font-style:italic}.hv{color:#6aa9ff}
.ausgabe{background:#030504;border:1px solid var(--line);border-radius:10px;height:min(62vh,560px);overflow:auto;margin:0;padding:12px}
.meld{font-size:12.5px;margin-top:8px;min-height:18px;white-space:pre-wrap}.meld.ok{color:var(--accent)}.meld.f{color:var(--bad)}
.st-leer{color:var(--fg-3);padding:30px;text-align:center}
.neu-form{display:flex;gap:8px;align-items:center;margin-bottom:10px}.neu-form input{flex:1;font:14px var(--f-mono);color:var(--fg);background:#030504;border:1px solid var(--line-2);border-radius:9px;padding:8px 10px;outline:none}
</style></head><body>
<div class="wrap" id="app"></div>
<div class="modal" id="modal"><div class="fenster"><header><b id="mtitel"></b><button onclick="zu()">Schließen</button></header><pre id="mtext"></pre></div></div>
<div class="toast" id="toast"></div>
<script>
const I={
srv:'<svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/></svg>',
up:'<svg viewBox="0 0 24 24"><path d="M4 12a8 8 0 0 1 14-5.3L20 8M20 4v4h-4M20 12a8 8 0 0 1-14 5.3L4 16M4 20v-4h4"/></svg>',
log:'<svg viewBox="0 0 24 24"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/></svg>',
open:'<svg viewBox="0 0 24 24"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
stop:'<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>',
play:'<svg viewBox="0 0 24 24"><path d="M7 4v16l13-8z"/></svg>',
neu:'<svg viewBox="0 0 24 24"><path d="M20 11A8 8 0 1 0 18 17M20 4v7h-7"/></svg>',
link:'<svg viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
aus:'<svg viewBox="0 0 24 24"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/></svg>'};
const F={
logo:"M8 5.5h8a6.5 6.5 0 0 1 0 13H8a6.5 6.5 0 0 1 0-13Zm8 2.8a3.7 3.7 0 1 0 0 7.4 3.7 3.7 0 0 0 0-7.4Z",
sl:"M3.2 11 11 3.2h9.3a1.5 1.5 0 0 1 1.5 1.5V14L14 21.8a1.5 1.5 0 0 1-2.1 0l-8.7-8.7a1.5 1.5 0 0 1 0-2.1Zm13.7-5.6a2.3 2.3 0 1 0 0 4.6 2.3 2.3 0 0 0 0-4.6Z",
stack:"M12 2.2 22 7.4 12 12.6 2 7.4Zm-10 7.9 10 5.2 10-5.2v3.6l-10 5.2-10-5.2Zm0 6 10 5.2 10-5.2v2.4l-10 5.2-10-5.2Z",
cloud:"M7 20a5.4 5.4 0 0 1-.9-10.7A6.8 6.8 0 0 1 19 8.7 5.6 5.6 0 0 1 18.4 20Z",
cpu:"M6 6h12v12H6Zm3.4 3.4v5.2h5.2V9.4ZM8 1.5h2v3.2H8Zm6 0h2v3.2h-2ZM8 19.3h2v3.2H8Zm6 0h2v3.2h-2ZM1.5 8h3.2v2H1.5Zm0 6h3.2v2H1.5Zm17.8-6h3.2v2h-3.2Zm0 6h3.2v2h-3.2Z",
ram:"M1.5 6h21v9h-21Zm3 2.6v3.8h2.6V8.6Zm5 0v3.8h2.6V8.6Zm5 0v3.8h2.6V8.6ZM3 16.5h2.2V19H3Zm4.4 0h2.2V19H7.4Zm4.4 0H14V19h-2.2Zm4.4 0h2.2V19h-2.2Z",
ssd:"M4 3h16v18H4Zm3 3v4h10V6Zm8.5 9.2a1.8 1.8 0 1 0 0 3.6 1.8 1.8 0 0 0 0-3.6Z",
ct:"M12 2 21.5 7.2v9.6L12 22l-9.5-5.2V7.2Z",
foto:"M2 7h5l2-3h6l2 3h5v14H2Zm10 3.2a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z",
haus:"M12 2.2 1.8 11H5v10.8h5.6v-6.2h2.8v6.2H19V11h3.2Z"};
let icN=0;const ic=(k,w)=>{const d=F[k]||F.ct,id="f"+(icN++);let r="";for(let y=.8;y<24;y+=2.6)r+=`<rect x="0" y="${y.toFixed(1)}" width="24" height="1.8"/>`;
 return `<svg class="sl" viewBox="0 0 24 24" style="width:${w}px;height:${w}px" aria-hidden="true"><defs><clipPath id="${id}"><path fill-rule="evenodd" clip-rule="evenodd" d="${d}"/></clipPath></defs><g clip-path="url(#${id})" fill="currentColor">${r}</g></svg>`};
const symFuer=c=>{const t=(c.bild+" "+c.name).toLowerCase();return t.includes("schichtlohn")?"sl":t.includes("dockge")?"stack":t.includes("nextcloud")?"cloud":t.includes("immich")?"foto":t.includes("homeassistant")||t.includes("home-assistant")?"haus":c.selbst||t.includes("schaltwerk")?"logo":"ct"};
const $=s=>document.querySelector(s), app=$("#app");
let daten=null, timer=null;
const gb=b=>(b/1073741824).toLocaleString("de-DE",{maximumFractionDigits:1});
const pz=x=>Math.round(x*100);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const dauer=s=>{s=Math.floor(s);const d=Math.floor(s/86400),h=Math.floor(s%86400/3600),m=Math.floor(s%3600/60);return d?`${d} T ${h} Std`:h?`${h} Std ${m} Min`:`${m} Min`};
const deutsch=s=>String(s||"").replace(/^Up /,"läuft seit ").replace(/^Exited \((\d+)\).*/,(m,c)=>c==="0"?"gestoppt":"abgestürzt (Code "+c+")").replace(/^Created$/,"angelegt").replace(/^Restarting.*/,"startet neu").replace(/ \(healthy\)/,"").replace(/ \(unhealthy\)/," · gestört").replace(/ \(health: starting\)/," · startet").replace("About an hour","1 Std").replace("About a minute","1 Min").replace(/Less than a second/,"gerade").replace(/ seconds?/," Sek").replace(/ minutes?/," Min").replace(/ hours?/," Std").replace(/ days?/," Tagen").replace(/ weeks?/," Wochen").replace(/ months?/," Monaten");
const stufe=p=>p>=90?"bad":p>=75?"warn":"";
function toast(t){const e=$("#toast");e.textContent=t;e.classList.add("auf");clearTimeout(e._t);e._t=setTimeout(()=>e.classList.remove("auf"),3200)}
async function api(m,p,b){const r=await fetch(p,{method:m,headers:{"Content-Type":"application/json"},body:b?JSON.stringify(b):undefined,credentials:"same-origin"});
 const j=await r.json().catch(()=>({}));if(r.status===401){login();throw new Error("anmelden")}if(!r.ok)throw new Error(j.fehler||r.statusText);return j}
function login(fehler=""){clearInterval(timer);app.innerHTML=`<div class="login"><div class="kopf-logo" style="margin:0 auto 14px;width:56px;height:56px;color:var(--accent)">${ic("logo",38)}</div>
 <h1>__NAME__</h1><div class="sub">Server-Übersicht</div><form id="lf"><input type="password" id="pw" placeholder="Passwort" autocomplete="current-password" autofocus>
 <div class="fehler" id="lfe">${esc(fehler)}</div><button class="btn prim" type="submit">Anmelden</button></form></div>`;
 $("#lf").onsubmit=async e=>{e.preventDefault();const pw=$("#pw").value;if(!pw){$("#lfe").textContent="Passwort eingeben";return}
  try{await api("POST","/api/anmelden",{passwort:pw});start()}catch(x){$("#lfe").textContent=x.message}}}
function ring(p,k,l,v,sub){const r=36,u=2*Math.PI*r,d=Math.max(.5,Math.min(100,p))/100*u;
 return `<div class="ring"><div class="rk"><svg class="rs" viewBox="0 0 84 84"><circle class="bg" cx="42" cy="42" r="${r}"/><circle class="vg ${stufe(p)}" cx="42" cy="42" r="${r}" stroke-dasharray="${d} ${u}" transform="rotate(-90 42 42)"/></svg>
 <div class="ri" style="color:${p>=90?"var(--bad)":p>=75?"var(--warn)":"var(--accent)"}">${ic(k,18)}<div class="rv" style="color:var(--fg)">${v}</div></div></div><div class="rl">${l}</div><div class="rs2">${sub}</div></div>`}
function dienst(c){
 const an=c.zustand==="running", port=c.ports[0], url=c.url||(port?`${location.protocol}//${location.hostname}:${port}${c.pfad}`:"");
 const meta=[deutsch(c.status), an&&c.ram?c.ram:"", c.ports.length?":"+c.ports.join(" :"):""].filter(Boolean).join(" · ");
 const lauf=c.aktion, dreh=I.up.replace("<svg",'<svg class="dreh"'), k=[];
 if(!c.selbst){ if(an) k.push(`<button data-a="restart" data-c="${esc(c.name)}" ${lauf?"disabled":""}>${lauf==="restart"?dreh:I.neu} Neustart</button>`);
  else k.push(`<button data-a="start" data-c="${esc(c.name)}" ${lauf?"disabled":""}>${I.play} Starten</button>`);}
 k.push(`<button data-a="logs" data-c="${esc(c.name)}">${I.log} Logs</button>`);
 if(an&&url) k.push(`<a class="btn prim" href="${esc(url)}" target="_blank" rel="noopener">${I.open} Öffnen</a>`);
 const zusatz=[];
 if(c.compose&&!c.selbst) zusatz.push(`<button data-a="update" data-c="${esc(c.name)}" ${lauf?"disabled":""} title="Neueste Version holen">${lauf==="update"?dreh:I.up} Update</button>`);
 if(!c.selbst&&an) zusatz.push(`<button class="gefahr" data-a="stop" data-c="${esc(c.name)}" ${lauf?"disabled":""}>${I.stop} Stopp</button>`);
 const dot=!an?"":c.gesund==="unhealthy"?"bad":"an";
 return `<div class="dk ${an?"":"aus"}"><div class="oben"><div class="sym">${ic(symFuer(c),30)}</div><div class="rechts">${c.update?`<span class="pill warn">Update da</span>`:""}${c.gesund==="unhealthy"?`<span class="pill bad">gestört</span>`:""}<span class="dot ${dot}"></span></div></div>
 <div><b>${esc(c.anzeige)}</b><div class="m">${esc(meta)}</div></div><div class="knoepfe">${k.join("")}</div>${zusatz.length?`<div class="knoepfe">${zusatz.join("")}</div>`:""}</div>`}
function zeichnen(){
 const h=daten.host, c=daten.container, laufen=c.filter(x=>x.zustand==="running").length, krank=c.filter(x=>x.gesund==="unhealthy").length;
 const ram=h.ram_max?h.ram/h.ram_max*100:0, disk=h.disk_max?h.disk/h.disk_max*100:0, cpu=h.cpu*100;
 const zust=krank?`<span class="pill bad">${krank} gestört</span>`:laufen<c.length?`<span class="pill warn">${c.length-laufen} gestoppt</span>`:`<span class="pill">alles läuft</span>`;
 const titel=h.quelle==="proxmox"?`${esc(h.knoten)} · Proxmox ${esc((h.version||"").split("/")[1]||"")} · läuft seit ${dauer(h.laufzeit)}`:`Werte des Containers · läuft seit ${dauer(h.laufzeit)}`;
 const L=h.lokal, lp=L&&L.ram_max?L.ram/L.ram_max*100:0;
 app.innerHTML=`<header><div class="marke"><div class="kopf-logo" style="color:var(--accent)">${ic("logo",30)}</div><div><h1>__NAME__</h1><div class="sub">${titel}</div></div></div>
  <div style="display:flex;gap:8px;align-items:center">${zust}<button onclick="abmelden()" title="Abmelden" aria-label="Abmelden">${I.aus}</button></div></header>
 ${reiter()}
 <div class="ringe">${ring(cpu,"cpu","CPU",Math.round(cpu)+" %",h.kerne?h.kerne+" Kerne":"")}${ring(ram,"ram","RAM",Math.round(ram)+" %",gb(h.ram)+" / "+gb(h.ram_max)+" GB")}
  ${ring(disk,"ssd","SSD",Math.round(disk)+" %",gb(h.disk)+" / "+gb(h.disk_max)+" GB")}${L?ring(lp,"ct","Docker-CT",Math.round(lp)+" %",gb(L.ram)+" / "+gb(L.ram_max)+" GB"):""}</div>
 <h2><span>Dienste</span><span>${laufen} von ${c.length} laufen</span></h2>
 <div class="kacheln">${c.length?c.map(dienst).join(""):`<div class="leer">Keine Container gefunden.</div>`}</div>
 ${h.gaeste&&h.gaeste.length?`<h2><span>Proxmox</span><span>${h.gaeste.length} ${h.gaeste.length===1?"Gast":"Gäste"}</span></h2><div class="gaeste">${h.gaeste.map(g=>`<div class="gast"><span style="color:${g.zustand==="running"?"var(--accent)":"var(--fg-3)"}">${ic("ct",22)}</span>
  <div><b style="font-weight:500">${g.art} ${g.id} · ${esc(g.name)}</b><div class="m">${g.zustand==="running"?gb(g.ram)+" / "+gb(g.ram_max)+" GB · "+Math.round(g.cpu*100)+" % CPU":"aus"}</div></div></div>`).join("")}</div>`:""}
 ${daten.links.length?`<h2><span>Schnelllinks</span></h2><div class="links">${daten.links.map(l=>`<a class="btn" href="${esc(l.url)}" target="_blank" rel="noopener">${I.link} ${esc(l.name)}</a>`).join("")}</div>`:""}
 <div class="sub" style="margin-top:26px;text-align:center">__NAME__ ${esc(daten.version)}${daten.mcp?" · Claude-Anbindung an":""}</div>`;
 app.querySelectorAll("button[data-a]").forEach(b=>b.onclick=()=>knopf(b.dataset.a,b.dataset.c));}

let ansicht="uebersicht", S={liste:[],akt:null,inhalt:null,tab:"compose",compose:"",env:"",ausgabe:"",meld:"",meldOk:true,laeuft:"",neu:false};
const VORLAGE="services:\n  dienst:\n    image: \n    restart: unless-stopped\n    ports:\n      - \"8000:80\"\n    volumes:\n      - ./daten:/daten\n";
function reiter(){return `<div class="reiter"><button class="${ansicht==="uebersicht"?"on":""}" onclick="zeige('uebersicht')">Übersicht</button><button class="${ansicht==="stacks"?"on":""}" onclick="zeige('stacks')">Stacks</button></div>`}
function geaendert(){return S.inhalt&&(S.compose!==S.inhalt.compose||S.env!==S.inhalt.env)||S.neu&&S.compose!==VORLAGE}
function zeige(a){if(a===ansicht)return;if(ansicht==="stacks"&&geaendert()&&!confirm("Ungespeicherte Änderungen verwerfen?"))return;ansicht=a;
 if(a==="stacks"){S.neu=false;stacksLaden()}else{zeichnen()}}
function hl(t){return esc(t).split("\n").map(z=>{const c=z.indexOf("#");let code=z,kom="";
  if(c>=0&&!/["'][^"']*#/.test(z.slice(0,c))){code=z.slice(0,c);kom=`<span class="hc">${z.slice(c)}</span>`}
  code=code.replace(/^(\s*-?\s*)([\w.\-\/]+)(:)(?=\s|$)/,'$1<span class="hk">$2</span>$3').replace(/(&quot;[^&]*?&quot;|'[^']*')/g,'<span class="hs">$1</span>').replace(/\$\{[^}]+\}/g,m=>`<span class="hv">${m}</span>`);
  return code+kom}).join("\n")+"\n"}
async function stacksLaden(wahl){try{S.liste=await api("GET","/api/stacks")}catch(e){if(e.message==="anmelden")return;S.liste=[];toast(e.message)}
 const n=wahl||(S.akt&&S.liste.some(x=>x.name===S.akt)?S.akt:(S.liste[0]||{}).name);if(n&&!S.neu)await stackOeffnen(n,true);else stacksZeichnen()}
async function stackOeffnen(n,still){if(!still&&geaendert()&&!confirm("Ungespeicherte Änderungen verwerfen?"))return;
 try{const i=await api("GET","/api/stacks/"+encodeURIComponent(n));S.akt=n;S.neu=false;S.inhalt=i;S.compose=i.compose;S.env=i.env;S.tab="compose";S.meld="";S.ausgabe=S.akt===n?S.ausgabe:""}catch(e){toast(e.message)}stacksZeichnen()}
function stacksZeichnen(){
 const L=S.liste.map(st=>`<button class="st-e ${S.akt===st.name&&!S.neu?"on":""}" data-st="${esc(st.name)}"><div class="n"><span class="dot ${st.laufen?"an":""}"></span>${esc(st.anzeige)}</div>
  <div class="z">${st.gesamt?st.laufen+" von "+st.gesamt+" laufen":"nicht gestartet"}${st.extern?" · extern":""}</div></button>`).join("");
 let rechts="";
 if(S.neu){rechts=`<div class="st-ed"><div class="st-kopf"><div><b style="font-weight:500;font-size:15px">Neuer Stack</b><div class="pfad">wird unter /opt/stacks/&lt;name&gt; angelegt</div></div>
  <div class="knoepfe"><button onclick="sAktion('pruefen')">Prüfen</button><button class="btn prim" onclick="sNeu()" ${S.laufen?"disabled":""}>Anlegen &amp; starten</button></div></div>
  <div class="neu-form"><input id="nname" placeholder="name, z. B. nextcloud" autocapitalize="off" spellcheck="false" value="${esc(S.nname||"")}"></div>${editor()}</div>`}
 else if(S.inhalt){const i=S.inhalt;rechts=`<div class="st-ed"><div class="st-kopf"><div><b style="font-weight:500;font-size:15px">${esc(NAMEN_ANZ(i))}</b><div class="pfad">${esc(i.datei)}</div></div>
  <div class="knoepfe"><button onclick="sAktion('pruefen')">Prüfen</button>${i.selbst?"":`<button class="gefahr" onclick="sAktion('down')" ${S.laufen?"disabled":""}>Stoppen</button>`}
  <button onclick="sAktion('update')" ${S.laufen?"disabled":""} title="Images neu holen und neu starten">${S.laufen==="update"?I.up.replace("<svg",'<svg class="dreh"'):I.up} Update</button>
  <button class="btn prim" onclick="sAktion('speichern')" ${S.laufen||!i.schreibbar?"disabled":""}>${S.laufen==="speichern"?I.up.replace("<svg",'<svg class="dreh"'):""}${geaendert()?"Speichern &amp; Deployen":"Deployen"}</button></div></div>${editor()}</div>`}
 else rechts=`<div class="st-ed st-leer">Noch keine Stacks. Leg mit „Neuer Stack“ den ersten an.</div>`;
 const kopf=app.querySelector("header");
 app.innerHTML=(kopf?kopf.outerHTML:"")+reiter()+`<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px"><h2 style="margin:0">Stacks</h2>
  <button class="btn prim" onclick="sNeuOeffnen()">+ Neuer Stack</button></div><div class="st-grid"><div class="st-liste">${L||'<div class="leer">keine</div>'}</div>${rechts}</div>
  <div class="sub" style="margin-top:26px;text-align:center">__NAME__ ${esc(daten?daten.version:"")}</div>`;
 app.querySelectorAll("[data-st]").forEach(b=>b.onclick=()=>stackOeffnen(b.dataset.st));
 const ta=app.querySelector(".ed textarea");if(ta){const pre=app.querySelector(".ed pre"),nr=app.querySelector(".ed .nr");
  const sync=()=>{pre.scrollTop=ta.scrollTop;pre.scrollLeft=ta.scrollLeft;nr.scrollTop=ta.scrollTop};
  ta.addEventListener("scroll",sync);ta.addEventListener("input",()=>{if(S.tab==="compose")S.compose=ta.value;else S.env=ta.value;pre.innerHTML=hl(ta.value);
   nr.textContent=ta.value.split("\n").map((_,i)=>i+1).join("\n");const p=app.querySelector(".btn.prim[onclick=\"sAktion('speichern')\"]");if(p&&!S.laufen)p.textContent=geaendert()?"Speichern & Deployen":"Deployen";sync()});
  ta.addEventListener("keydown",e=>{if(e.key==="Tab"){e.preventDefault();const a=ta.selectionStart,b=ta.selectionEnd;ta.setRangeText("  ",a,b,"end");ta.dispatchEvent(new Event("input"))}
   if((e.metaKey||e.ctrlKey)&&e.key==="s"){e.preventDefault();S.neu?sNeu():sAktion("speichern")}})}
 app.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>{S.tab=b.dataset.tab;stacksZeichnen()});
 const nn=app.querySelector("#nname");if(nn)nn.oninput=()=>S.nname=nn.value.trim().toLowerCase();
 const au=app.querySelector(".ausgabe");if(au)au.scrollTop=au.scrollHeight}
const NAMEN_ANZ=i=>(S.liste.find(x=>x.name===i.name)||{}).anzeige||i.name;
function editor(){const t=S.tab==="env"?S.env:S.compose;
 const tabs=`<div class="st-tabs"><button data-tab="compose" class="${S.tab==="compose"?"on":""}">compose.yaml</button><button data-tab="env" class="${S.tab==="env"?"on":""}">.env</button><button data-tab="ausgabe" class="${S.tab==="ausgabe"?"on":""}">Ausgabe</button></div>`;
 const m=S.meld?`<div class="meld ${S.meldOk?"ok":"f"}">${S.meldOk?"✓ ":"✗ "}${esc(S.meld)}</div>`:`<div class="meld"></div>`;
 if(S.tab==="ausgabe")return tabs+`<pre class="ausgabe">${esc(S.ausgabe||"Noch nichts ausgeführt.")}</pre>`+m;
 return tabs+`<div class="ed"><div class="nr">${t.split("\n").map((_,i)=>i+1).join("\n")}</div><div class="feld"><pre>${hl(t)}</pre><textarea spellcheck="false" autocapitalize="off" autocomplete="off" wrap="off">${esc(t)}</textarea></div></div>`+m}
function sNeuOeffnen(){if(geaendert()&&!confirm("Ungespeicherte Änderungen verwerfen?"))return;S.neu=true;S.inhalt=null;S.compose=VORLAGE;S.env="";S.tab="compose";S.meld="";S.nname="";stacksZeichnen()}
async function sNeu(){const n=(S.nname||"").trim();if(!/^[a-z0-9][a-z0-9_-]{0,40}$/.test(n)){S.meld="Name: nur Kleinbuchstaben, Ziffern, - und _";S.meldOk=false;stacksZeichnen();return}
 S.laufen="neu";S.meld="Wird angelegt und gestartet …";S.meldOk=true;stacksZeichnen();
 try{const j=await api("POST","/api/stacks",{name:n,compose:S.compose,env:S.env});S.ausgabe=j.text;S.meld=j.ok?"Angelegt und gestartet":"Fehler, siehe Ausgabe";S.meldOk=j.ok;
  if(j.ok){S.neu=false;S.laufen="";await stacksLaden(n);S.tab="ausgabe";stacksZeichnen();return}S.tab="ausgabe"}catch(e){S.meld=e.message;S.meldOk=false}S.laufen="";stacksZeichnen()}
async function sAktion(was){
 const n=S.neu?(S.nname||"neu"):S.akt;if(!n)return;
 if(was==="down"&&!confirm(n+" stoppen?"))return;
 if(was==="pruefen"&&S.neu){try{const j=await api("POST","/api/stacks/"+encodeURIComponent(S.nname||"neu")+"/pruefen",{compose:S.compose,env:S.env});S.meld=j.text;S.meldOk=j.ok}catch(e){S.meld=e.message;S.meldOk=false}stacksZeichnen();return}
 const txt={pruefen:"Prüfe …",speichern:"Speichere und deploye …",down:"Stoppe …",update:"Hole neue Images …",up:"Starte …"}[was];
 if(was!=="pruefen"){S.laufen=was;S.meld=txt;S.meldOk=true;stacksZeichnen()}
 try{const j=await api("POST","/api/stacks/"+encodeURIComponent(n)+"/"+was,{compose:S.compose,env:S.env,deploy:true});
  if(was==="pruefen"){S.meld=j.text;S.meldOk=j.ok}else{S.ausgabe=j.text;S.meld=j.ok?(j.selbst?j.text:"Fertig"):"Fehler, siehe Ausgabe";S.meldOk=j.ok;if(!j.ok&&was!=="speichern")S.tab="ausgabe";
   if(!j.ok&&was==="speichern"&&j.text)S.meld=j.text;
   if(j.ok&&was==="speichern"&&S.inhalt){S.inhalt.compose=S.compose;S.inhalt.env=S.env}
   if(j.selbst)setTimeout(()=>location.reload(),60000)}}
 catch(e){S.meld=e.message;S.meldOk=false}
 S.laufen="";if(was!=="pruefen"){try{S.liste=await api("GET","/api/stacks")}catch(e){}}stacksZeichnen()}
async function laden(){try{daten=await api("GET","/api/uebersicht");if(ansicht==="uebersicht")zeichnen()}catch(e){if(e.message!=="anmelden")toast("Laden fehlgeschlagen: "+e.message)}}
async function knopf(a,c){
 if(a==="logs"){$("#mtitel").textContent="Logs · "+c;$("#mtext").textContent="lädt …";$("#modal").classList.add("auf");
  try{const j=await api("GET","/api/logs/"+encodeURIComponent(c)+"?n=400");$("#mtext").textContent=j.text||"(leer)";const p=$("#mtext");p.scrollTop=p.scrollHeight}catch(e){$("#mtext").textContent=e.message}return}
 if(a==="stop"&&!confirm(c+" wirklich stoppen?"))return;
 const t={update:"Update läuft …",restart:"Startet neu …",stop:"Stoppt …",start:"Startet …"}[a];toast(t);
 const x=daten.container.find(y=>y.name===c);if(x){x.aktion=a;zeichnen()}
 try{const j=await api("POST","/api/c/"+encodeURIComponent(c)+"/"+a);toast(c+": "+j.text)}catch(e){toast(c+": "+e.message)}laden()}
function zu(){$("#modal").classList.remove("auf")}
$("#modal").onclick=e=>{if(e.target.id==="modal")zu()};
async function abmelden(){await fetch("/api/abmelden",{method:"POST"});login()}
function start(){laden();clearInterval(timer);timer=setInterval(()=>{if(!document.hidden)laden()},5000)}
start();
</script></body></html>"""


if __name__ == "__main__":
    if not PASSWORT:
        print("Hinweis: PASSWORT ist nicht gesetzt – Anmeldung nicht möglich.", flush=True)
    threading.Thread(target=update_pruefung, daemon=True).start()
    print(f"{APP_NAME} {VERSION} · Port {PORT} · Proxmox {'an' if PVE_URL else 'aus'} · Claude {'an' if MCP_SCHLUESSEL else 'aus'}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
