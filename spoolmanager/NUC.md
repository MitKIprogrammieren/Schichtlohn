# Spoolmanager auf dem Proxmox-NUC

Läuft als Stack `spoolmanager` (Docker, 192.168.1.30), Oberfläche: http://192.168.1.30:8105

- Daten: `/opt/stacks/spoolmanager/daten` (im Container `HOME=/daten`).
- Das Update im Programm (⚙️ → Update-ZIP) ist für macOS gebaut (launchctl) und greift im Container nicht.
  Neue Version: Dateien hier im Zweig `spoolmanager` ersetzen, dann Stack neu bauen.
- Chips: Proxmark nicht im Container – Chip-Brücke auf dem Mac mit Proxmark einrichten und unter Chips → ⚙️ eintragen.
