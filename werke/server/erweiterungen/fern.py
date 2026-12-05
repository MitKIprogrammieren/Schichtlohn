"""Werke-Erweiterung „Fern-LXCs“: Docker-Stacks in anderen LXCs auf demselben Proxmox verwalten.

Werke legt dafür einen eigenen SSH-Schlüssel an (/opt/stacks/werke/fern/). Neue LXCs bekommen beim Anlegen den
öffentlichen Schlüssel; danach richtet Werke dort per SSH Docker ein und legt Stacks unter /opt/stacks/<name> an.
SSH läuft über ein kleines lokales Hilfs-Image („werke-ssh“, einmal gebaut), damit Werke selbst beim Start nichts
nachladen muss. Lange Aufgaben (LXC anlegen, Docker einrichten, Images holen, Daten kopieren) laufen im Hintergrund;
ihren Stand zeigt fern_liste bzw. fern_aufgabe.
"""
import json
import os
import shlex
import subprocess
import threading
import time

ORDNER = "/opt/stacks/werke/fern"
SCHLUESSEL = ORDNER + "/id_ed25519"
BEKANNT = ORDNER + "/known_hosts"
HOSTS = ORDNER + "/hosts.json"
BILD = "werke-ssh:1"
DOCKERFILE = "FROM alpine:3.20\nRUN apk add --no-cache openssh-client-default openssh-keygen tar\n"
AUFGABEN = {}          # Name -> {"was", "laeuft", "ok", "log", "start", "ende"}
_SPERRE = threading.Lock()


# ---------- Hilfen ----------
def _bild():
    r = subprocess.run(["docker", "image", "inspect", BILD], capture_output=True)
    if r.returncode != 0:
        r = subprocess.run(["docker", "build", "-t", BILD, "-"], input=DOCKERFILE.encode(), capture_output=True, timeout=600)
        if r.returncode != 0:
            raise RuntimeError("Hilfs-Image werke-ssh ließ sich nicht bauen: " + r.stderr.decode(errors="replace")[-800:])


def _lauf(befehl, eingabe=None, timeout=900):
    """Einen Befehl im Hilfs-Image ausführen (Host-Netz, Schlüsselordner und /opt/stacks eingehängt)."""
    _bild()
    r = subprocess.run(["docker", "run", "--rm", "-i", "--network", "host",
                        "-v", ORDNER + ":" + ORDNER, "-v", "/opt/stacks:/opt/stacks:ro",
                        BILD, "sh", "-c", befehl], input=eingabe, capture_output=True, timeout=timeout)
    return r.returncode == 0, (r.stdout + r.stderr).decode(errors="replace")[-12000:]


def schluessel():
    os.makedirs(ORDNER, exist_ok=True)
    if not os.path.exists(SCHLUESSEL + ".pub"):
        ok, txt = _lauf(f"ssh-keygen -t ed25519 -N '' -C werke -f {SCHLUESSEL} && chmod 600 {SCHLUESSEL}")
        if not ok:
            raise RuntimeError("Schlüssel ließ sich nicht anlegen: " + txt)
    return open(SCHLUESSEL + ".pub").read().strip()


def _ssh_teil(ip):
    return (f"ssh -i {SCHLUESSEL} -o BatchMode=yes -o StrictHostKeyChecking=accept-new "
            f"-o UserKnownHostsFile={BEKANNT} -o ConnectTimeout=10 -o ServerAliveInterval=30 root@{ip}")


def ssh(ip, befehl, eingabe=None, timeout=900):
    return _lauf(_ssh_teil(ip) + " " + shlex.quote(befehl), eingabe, timeout)


def hosts():
    try:
        return json.load(open(HOSTS))
    except Exception:
        return {}


def _hosts_speichern(h):
    os.makedirs(ORDNER, exist_ok=True)
    tmp = HOSTS + ".tmp"
    json.dump(h, open(tmp, "w"), indent=2, ensure_ascii=False)
    os.replace(tmp, HOSTS)


def host(name):
    h = hosts().get(str(name))
    if not h:
        raise RuntimeError(f"Fern-LXC „{name}“ ist nicht bekannt. Vorhanden: {', '.join(hosts()) or 'keiner'}")
    return h


def _sauber(name):
    name = str(name).strip()
    if not name or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in name):
        raise RuntimeError("Namen nur aus Kleinbuchstaben, Ziffern, - und _")
    return name


def hintergrund(schluessel_name, was, fn):
    """fn(log) im Hintergrund ausführen; log(text) hängt eine Zeile an."""
    with _SPERRE:
        a = AUFGABEN.get(schluessel_name)
        if a and a["laeuft"]:
            raise RuntimeError(f"Für „{schluessel_name}“ läuft schon: {a['was']}")
        a = AUFGABEN[schluessel_name] = {"was": was, "laeuft": True, "ok": None, "log": "", "start": time.time(), "ende": None}

    def log(t):
        a["log"] = (a["log"] + time.strftime("%H:%M:%S ") + str(t).rstrip() + "\n")[-20000:]

    def lauf():
        try:
            fn(log)
            a["ok"] = True
        except Exception as e:
            log("FEHLER: " + str(e))
            a["ok"] = False
        a["laeuft"] = False
        a["ende"] = time.time()

    threading.Thread(target=lauf, daemon=True).start()
    return {"gestartet": was, "aufgabe": schluessel_name, "hinweis": "Stand mit fern_aufgabe abfragen."}


DOCKER_EINRICHTEN = (
    "set -e; export DEBIAN_FRONTEND=noninteractive; "
    "if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then "
    "  apt-get update -qq && apt-get install -y -qq curl ca-certificates >/dev/null; "
    "  curl -fsSL https://get.docker.com | sh >/dev/null 2>&1 || apt-get install -y -qq docker.io docker-compose; "
    "fi; systemctl enable --now docker >/dev/null 2>&1 || true; mkdir -p /opt/stacks; docker --version; docker compose version"
)


def _docker_einrichten(ip, log):
    for i in range(40):
        ok, txt = ssh(ip, "echo bereit", timeout=30)
        if ok:
            break
        time.sleep(5)
    else:
        raise RuntimeError("SSH zum LXC kommt nicht zustande: " + txt[-400:])
    log("SSH steht, richte Docker ein …")
    ok, txt = ssh(ip, DOCKER_EINRICHTEN, timeout=1200)
    log(txt[-600:])
    if not ok:
        raise RuntimeError("Docker-Einrichtung fehlgeschlagen")


# ---------- Werkzeuge ----------
def erweitern(sw):
    lxc_anlegen = sw.W_NACH_NAME["lxc_anlegen"][5]
    gast_konfig = sw.W_NACH_NAME.get("gast_konfig", (None,) * 6)[5]

    def _w_anlegen(a):
        name = _sauber(a["name"])
        if name in hosts():
            raise RuntimeError(f"„{name}“ gibt es schon.")
        pub = schluessel()

        def arbeit(log):
            log("Lege LXC an …")
            erg = lxc_anlegen({"hostname": name, "ram_mb": a.get("ram_mb") or 2048, "disk_gb": a.get("disk_gb") or 16,
                               "kerne": a.get("kerne") or 2, "ssh_schluessel": pub, "tags": "docker;werke-fern",
                               "beschreibung": a.get("beschreibung") or "Fern-LXC von Werke (Docker, per SSH verwaltet)"})
            if erg.get("laeuft") or erg.get("ergebnis") != "OK" or not erg.get("ip"):
                raise RuntimeError("Anlegen hat nicht geklappt: " + json.dumps({k: erg.get(k) for k in ("ergebnis", "ip", "log")})[-800:])
            h = hosts()
            h[name] = {"vmid": erg["vmid"], "ip": erg["ip"], "angelegt": time.strftime("%Y-%m-%d %H:%M")}
            _hosts_speichern(h)
            log(f"LXC {erg['vmid']} läuft unter {erg['ip']}")
            _docker_einrichten(erg["ip"], log)
            log("Fertig – Docker läuft.")

        return hintergrund(name, "LXC anlegen und Docker einrichten", arbeit)

    def _w_liste(a):
        out = []
        for n, h in hosts().items():
            ok, txt = ssh(h["ip"], "docker ps -a --format '{{.Names}}|{{.State}}|{{.Status}}|{{.Image}}'; echo ---; ls /opt/stacks 2>/dev/null", timeout=60)
            cont, stacks = [], []
            if ok:
                teil = txt.split("---")
                cont = [dict(zip(("name", "zustand", "status", "bild"), z.split("|"))) for z in teil[0].split("\n") if z.count("|") == 3]
                stacks = [s for s in (teil[1] if len(teil) > 1 else "").split() if s]
            out.append({"name": n, **h, "erreichbar": ok, "stacks": stacks, "container": cont,
                        "aufgabe": {k: v for k, v in (AUFGABEN.get(n) or {}).items() if k != "log"} or None,
                        "fehler": "" if ok else txt[-300:]})
        return {"fern_lxcs": out}

    def _w_aufgabe(a):
        x = AUFGABEN.get(str(a["name"]))
        if not x:
            return {"fehler": "Keine Aufgabe unter diesem Namen", "vorhanden": list(AUFGABEN)}
        return dict(x, dauer_s=round((x["ende"] or time.time()) - x["start"]))

    def _pfad(n):
        return "/opt/stacks/" + _sauber(n)

    def _w_stack_speichern(a):
        h = host(a["lxc"])
        n = _sauber(a["name"])
        d = _pfad(n)
        befehl = f"mkdir -p {d} && cat > {d}/compose.yaml.neu && mv {d}/compose.yaml.neu {d}/compose.yaml"
        ok, txt = ssh(h["ip"], befehl, eingabe=str(a["compose"]).encode(), timeout=60)
        if not ok:
            raise RuntimeError("Speichern fehlgeschlagen: " + txt[-500:])
        env = a.get("env_setzen") or {}
        if env:
            zeilen = "".join(f"{k}={v}\n" for k, v in env.items())
            skript = ("set -e; touch {d}/.env; " + "; ".join(f"sed -i '/^{k}=/d' {d}/.env" for k in env) + f"; cat >> {d}/.env").format(d=d)
            ok, txt = ssh(h["ip"], skript, eingabe=zeilen.encode(), timeout=60)
            if not ok:
                raise RuntimeError(".env fehlgeschlagen: " + txt[-500:])
        if a.get("starten", True):
            return dict(hintergrund(f"{a['lxc']}/{n}", "Stack starten (Images holen, up -d)",
                                    lambda log: _compose(h, n, "up -d --remove-orphans", log)), gespeichert=True)
        return {"gespeichert": True}

    def _compose(h, n, args, log):
        ok, txt = ssh(h["ip"], f"cd {_pfad(n)} && docker compose {args} 2>&1 | tail -40", timeout=1800)
        log(txt)
        if not ok or "error" in txt.lower() and "Started" not in txt and "Running" not in txt:
            ok2, ps = ssh(h["ip"], f"cd {_pfad(n)} && docker compose ps -a", timeout=60)
            log(ps)
            if not ok:
                raise RuntimeError("docker compose " + args + " fehlgeschlagen")

    def _w_stack_aktion(a):
        h = host(a["lxc"])
        n = _sauber(a["name"])
        args = {"up": "up -d --remove-orphans", "down": "down", "restart": "restart",
                "update": "pull", "stop": "stop"}[a["aktion"]]
        if a["aktion"] == "update":
            return hintergrund(f"{a['lxc']}/{n}", "Stack aktualisieren",
                               lambda log: (_compose(h, n, "pull", log), _compose(h, n, "up -d --remove-orphans", log)))
        return hintergrund(f"{a['lxc']}/{n}", "Stack " + a["aktion"], lambda log: _compose(h, n, args, log))

    def _w_stack_lesen(a):
        h = host(a["lxc"])
        n = _sauber(a["name"])
        ok, txt = ssh(h["ip"], f"cat {_pfad(n)}/compose.yaml; echo; echo '--- .env (Schlüssel)'; cut -d= -f1 {_pfad(n)}/.env 2>/dev/null", timeout=60)
        return {"ok": ok, "inhalt": txt}

    def _w_logs(a):
        h = host(a["lxc"])
        z = max(1, min(int(a.get("zeilen") or 150), 1000))
        ok, txt = ssh(h["ip"], f"docker logs --tail {z} --timestamps {shlex.quote(str(a['container']))} 2>&1", timeout=60)
        return {"ok": ok, "logs": txt}

    def _w_kopieren(a):
        """Ordner aus dem Werke-LXC (unter /opt/stacks) in einen Fern-LXC kopieren (tar über SSH)."""
        h = host(a["lxc"])
        quelle = os.path.normpath(str(a["quelle"]))
        if not quelle.startswith("/opt/stacks/") or not os.path.isdir(quelle):
            raise RuntimeError("Quelle muss ein Ordner unter /opt/stacks/ sein")
        ziel = os.path.normpath(str(a.get("ziel") or "/opt/stacks"))
        eltern, teil = os.path.dirname(quelle), os.path.basename(quelle)

        def arbeit(log):
            log(f"Kopiere {quelle} nach {h['ip']}:{ziel}/{teil} …")
            ok, txt = _lauf(f"tar -C {shlex.quote(eltern)} -cf - {shlex.quote(teil)} | {_ssh_teil(h['ip'])} "
                            + shlex.quote(f"mkdir -p {ziel} && tar -C {ziel} -xf - && du -sh {ziel}/{teil}"), timeout=7200)
            log(txt[-800:])
            if not ok:
                raise RuntimeError("Kopieren fehlgeschlagen")

        return hintergrund(f"{a['lxc']}/kopie", "Ordner kopieren", arbeit)

    def _w_einbinden(a):
        """Einen schon vorhandenen LXC aufnehmen, in dem der Werke-Schlüssel bereits eingetragen ist."""
        name = _sauber(a["name"])
        ip = str(a["ip"]).strip()
        schluessel()

        def arbeit(log):
            _docker_einrichten(ip, log)
            h = hosts()
            h[name] = {"vmid": a.get("vmid"), "ip": ip, "angelegt": time.strftime("%Y-%m-%d %H:%M")}
            _hosts_speichern(h)
            log("Eingebunden.")
        return hintergrund(name, "LXC einbinden und Docker einrichten", arbeit)

    S = {"type": "string"}
    LXC = {"type": "string", "description": "Name des Fern-LXC (siehe fern_liste)"}
    neu = [
        ("fern_lxc_anlegen", "Neuen LXC für schwere Werke anlegen: Werke trägt seinen SSH-Schlüssel ein und richtet darin Docker ein "
         "(läuft im Hintergrund, Stand mit fern_aufgabe). Danach dort Stacks mit fern_stack_speichern anlegen. Vorher kurz sagen, was entsteht.",
         {"name": S, "ram_mb": {"type": "integer"}, "disk_gb": {"type": "integer"}, "kerne": {"type": "integer"}, "beschreibung": S},
         ["name"], False, _w_anlegen),
        ("fern_liste", "Alle Fern-LXCs mit IP, Stacks, Containern und laufender Aufgabe.", {}, [], True, _w_liste),
        ("fern_aufgabe", "Stand und Protokoll einer Hintergrund-Aufgabe (Name des LXC oder lxc/stack).", {"name": S}, ["name"], True, _w_aufgabe),
        ("fern_stack_speichern", "Stack in einem Fern-LXC anlegen oder ersetzen (/opt/stacks/<name>/compose.yaml) und standardmäßig starten. "
         "Passwörter nicht ins compose, sondern über env_setzen.",
         {"lxc": LXC, "name": S, "compose": S, "env_setzen": {"type": "object", "additionalProperties": S}, "starten": {"type": "boolean"}},
         ["lxc", "name", "compose"], False, _w_stack_speichern),
        ("fern_stack_aktion", "Stack in einem Fern-LXC starten (up), stoppen (stop), abbauen (down), neu starten oder aktualisieren (Images holen).",
         {"lxc": LXC, "name": S, "aktion": {"type": "string", "enum": ["up", "stop", "down", "restart", "update"]}},
         ["lxc", "name", "aktion"], False, _w_stack_aktion),
        ("fern_stack_lesen", "compose.yaml eines Stacks in einem Fern-LXC lesen (von .env nur die Schlüssel).", {"lxc": LXC, "name": S}, ["lxc", "name"], True, _w_stack_lesen),
        ("fern_logs", "Log-Zeilen eines Containers in einem Fern-LXC.", {"lxc": LXC, "container": S, "zeilen": {"type": "integer"}},
         ["lxc", "container"], True, _w_logs),
        ("fern_kopieren", "Ordner aus dem Werke-LXC (unter /opt/stacks) in einen Fern-LXC kopieren, z. B. Daten beim Umzug eines Werks. "
         "Läuft im Hintergrund; das Werk vorher stoppen.", {"lxc": LXC, "quelle": S, "ziel": S}, ["lxc", "quelle"], False, _w_kopieren),
        ("fern_einbinden", "Vorhandenen LXC aufnehmen, in dem der Werke-SSH-Schlüssel schon eingetragen ist (Docker wird bei Bedarf eingerichtet).",
         {"name": S, "ip": S, "vmid": {"type": "integer"}}, ["name", "ip"], False, _w_einbinden),
    ]
    sw.WERKZEUGE.extend(neu)
    sw.W_NACH_NAME.update({w[0]: w for w in neu})
    sw.FERN = {"hosts": hosts, "ssh": ssh, "schluessel": schluessel, "aufgaben": AUFGABEN}
    return len(neu)
