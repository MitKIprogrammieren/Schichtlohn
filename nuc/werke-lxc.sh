#!/usr/bin/env bash
# Legt auf einem frischen Proxmox den LXC „werke“ an: Debian 13, Docker, Tailscale und den Werke-Stack
# (Startseite, Server-Verwaltung, Claude-Schnittstelle). Alles andere richtet Claude danach über Werke ein.
#
# Auf dem Proxmox-Host als root ausführen:
#   bash <(curl -fsSL https://raw.githubusercontent.com/MitKIprogrammieren/Schichtlohn/main/nuc/werke-lxc.sh)
#
# Einstellbar: CTID (Standard 110), KERNE (2), RAM (1024), DISK (8)
set -euo pipefail

CTID=${CTID:-110}
KERNE=${KERNE:-2}
RAM=${RAM:-1024}
DISK=${DISK:-8}
REPO=https://raw.githubusercontent.com/MitKIprogrammieren/Schichtlohn/main
KNOTEN=$(hostname)
HOST_IP=$(hostname -I | awk '{print $1}')

if pct status "$CTID" >/dev/null 2>&1; then
  echo "Container $CTID gibt es schon – mit CTID=… eine andere Nummer wählen." >&2
  exit 1
fi

echo "== Debian-13-Vorlage holen"
pveam update >/dev/null
VORLAGE=$(pveam available --section system | awk '/debian-13-standard_.*_amd64/ {print $2}' | sort -V | tail -1)
[ -n "$VORLAGE" ] || { echo "Keine Debian-13-Vorlage gefunden." >&2; exit 1; }
pveam list local | grep -q "$VORLAGE" || pveam download local "$VORLAGE"

echo "== LXC $CTID „werke“ anlegen"
pct create "$CTID" "local:vztmpl/$VORLAGE" \
  --hostname werke --cores "$KERNE" --memory "$RAM" --swap 512 \
  --rootfs "local-lvm:$DISK" --net0 name=eth0,bridge=vmbr0,ip=dhcp \
  --unprivileged 1 --features nesting=1,keyctl=1 --onboot 1 \
  --timezone Europe/Berlin --tags "werke;docker;tailscale"
# Tailscale braucht /dev/net/tun
cat >> "/etc/pve/lxc/$CTID.conf" <<'EOF'
lxc.cgroup2.devices.allow: c 10:200 rwm
lxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file
EOF
pct start "$CTID"
echo -n "Warte auf Netz"
for _ in $(seq 1 30); do
  pct exec "$CTID" -- getent hosts deb.debian.org >/dev/null 2>&1 && break
  echo -n "."; sleep 2
done
echo

echo "== Docker und Tailscale installieren"
pct exec "$CTID" -- bash -c 'apt-get update -qq && apt-get install -y -qq curl ca-certificates >/dev/null \
  && curl -fsSL https://get.docker.com | sh >/dev/null && curl -fsSL https://tailscale.com/install.sh | sh >/dev/null'

echo "== Proxmox-Zugang (API-Token) für Werke anlegen"
pveum user token remove root@pam werke >/dev/null 2>&1 || true
TOKEN_WERT=$(pveum user token add root@pam werke --privsep 0 --output-format json \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["value"])')
MCP=$(head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32)
read -r -s -p "Passwort für Werke (für den Zugriff von unterwegs): " PW; echo

echo "== Werke-Stack holen und starten"
pct exec "$CTID" -- bash -s <<EOF
set -e
mkdir -p /opt/stacks/werke/server /root/schichtlohn
cd /opt/stacks/werke
curl -fsSLo compose.yaml $REPO/nuc/stacks/werke/compose.yaml
for f in schaltwerk.py start.py pve_werkzeuge.py; do curl -fsSLo server/\$f $REPO/werke/server/kern/\$f; done
umask 077
cat > .env <<'ENV'
PASSWORT=$PW
PVE_URL=https://$HOST_IP:8006
PVE_NODE=$KNOTEN
PVE_TOKEN=root@pam!werke=$TOKEN_WERT
MCP_SCHLUESSEL=$MCP
SELBST_VMID=$CTID
ENV
docker compose up -d
EOF

IP=$(pct exec "$CTID" -- hostname -I | awk '{print $1}')
echo
echo "Fertig. Werke läuft unter http://$IP:8090"
echo "Nächster Schritt: Tailscale anmelden →  pct exec $CTID -- tailscale up --hostname nuc-werke"
echo "Claude-Schnittstelle (geheim halten): /mcp/$MCP"
