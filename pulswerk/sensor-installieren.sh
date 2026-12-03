#!/bin/bash
# Installiert oder aktualisiert den Pulswerk-Messdienst (mit Strom-Wächter) auf dem Proxmox-Host.
# Aufruf auf dem Host (als root):
#   bash <(curl -fsSL https://raw.githubusercontent.com/MitKIprogrammieren/Schichtlohn/main/pulswerk/sensor-installieren.sh)
set -euo pipefail

QUELLE="https://raw.githubusercontent.com/MitKIprogrammieren/Schichtlohn/main/pulswerk/sensor.py"
[ "$(id -u)" = 0 ] || { echo "Bitte als root ausführen."; exit 1; }

# Läuft der Messdienst schon irgendwo? Dann genau diese Datei ersetzen.
EINHEIT=$(grep -l "sensor.py" /etc/systemd/system/*.service 2>/dev/null | head -n1 || true)
if [ -n "$EINHEIT" ]; then
  ZIEL=$(grep -oE '/[^ ]*sensor\.py' "$EINHEIT" | head -n1)
  DIENST=$(basename "$EINHEIT")
  echo "Vorhandener Messdienst: $DIENST ($ZIEL)"
else
  ZIEL=/opt/pulswerk/sensor.py
  DIENST=pulswerk-sensor.service
  echo "Neuer Messdienst wird angelegt: $DIENST"
fi

mkdir -p "$(dirname "$ZIEL")"
curl -fsSL "$QUELLE" -o "$ZIEL.neu"
python3 -m py_compile "$ZIEL.neu"
grep -q "waechter_schleife" "$ZIEL.neu" || { echo "Heruntergeladene Datei unerwartet – Abbruch."; exit 1; }
mv "$ZIEL.neu" "$ZIEL"

if [ -z "$EINHEIT" ]; then
  cat > "/etc/systemd/system/$DIENST" <<EOF
[Unit]
Description=Pulswerk-Messdienst (Werte und Strom-Wächter)
After=network-online.target

[Service]
ExecStart=/usr/bin/python3 -u $ZIEL
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
fi

# Alten Einzel-Wächter (usv-waechter.sh) abschalten, falls er installiert wurde
if systemctl list-unit-files usv-waechter.timer >/dev/null 2>&1 && systemctl is-enabled usv-waechter.timer >/dev/null 2>&1; then
  systemctl disable --now usv-waechter.timer
  echo "Alter usv-waechter.timer abgeschaltet – der Wächter steckt jetzt im Messdienst."
fi

command -v intel_gpu_top >/dev/null || echo "Hinweis: intel-gpu-tools fehlt (apt install intel-gpu-tools) – nur für die Grafik-Werte nötig."

systemctl daemon-reload
systemctl enable "$DIENST" >/dev/null
systemctl restart "$DIENST"
sleep 2
if curl -fsS http://127.0.0.1:9105/strom >/dev/null; then
  echo "Fertig. Der Strom-Wächter läuft und beobachtet nur, bis du ihn in Pulswerk → Strom scharf schaltest."
else
  echo "Messdienst antwortet noch nicht – Log ansehen: journalctl -u $DIENST -n 30"
fi
