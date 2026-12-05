# Düsenwerk

Vom Handy slicen und auf die Bambu-Drucker schicken – Werk auf dem Proxmox-NUC (Port 8102).

- **Slicer:** Bambu Studio oder OrcaSlicer, jeweils die echte Kommandozeile im Container.
- **Modelle:** 3MF (mit Projekteinstellungen oder eigenen Profilen) und STL.
- **Drucken:** direkt im LAN – Datei per FTPS (Port 990), Start per MQTT (Port 8883). Am Drucker muss der
  LAN-Modus mit Entwicklermodus an sein. Eingerichtet werden die Drucker über ⚙︎ (IP, Seriennummer, Zugangscode).
- **Daten:** `/daten` (Drucker, hochgeladene Modelle, geslicte Aufträge – Aufträge werden nach 2 Tagen gelöscht).

Aufbau: `server.py` (HTTP), `slicer.py` (Slicen, Ergebnis lesen), `profile.py` (Bambu-Profile mit Vererbung
auflösen), `drucker.py` (MQTT/FTPS), `static/index.html` (Oberfläche).

Der Druckstart folgt dem Format von Bambu Studio, abgeglichen mit Bambuddy (AGPL-3.0).
