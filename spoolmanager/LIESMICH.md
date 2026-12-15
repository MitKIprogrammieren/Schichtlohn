# Spoolmanager 3.7.2

Spulen- und Druckübersicht für **Bambu-Lab-Drucker** im Heimnetz. Läuft auf einem Mac, die Bedienung erfolgt im Browser am Mac, iPad oder Handy.

- **Drucker:** Status, Temperaturen, AMS und externe Spule je Drucker. Mehrere Drucker sind möglich. Das Programm liest nur mit, gesteuert wird weiter über Bambu Studio oder Bambu Handy.
- **Spulen:** Lager mit Restmengen. Anlegen per Foto vom Etikett oder von Hand, wiegen, Archiv für leere Spulen.
- **Verbrauch:** Nach jedem Druck werden die Gramm je Slot von der richtigen Spule abgezogen, aus dem Bambu-Konto oder aus der Druckdatei auf dem Drucker.
- **Chips (optional):** Fremdspulen (Jayo, Sunlu …) bekommen einen geklonten Bambu-RFID-Chip. Das AMS erkennt sie dann automatisch, Spoolmanager führt sie aber unter ihrem echten Namen. Dafür braucht man einen Proxmark3.
- **Push (optional):** Meldungen aufs Handy über die kostenlose App ntfy.
- **Verlauf:** Drucke mit Gramm, Dauer und Kosten.

## Voraussetzungen

- Ein Mac, der dauerhaft läuft. Python 3 reicht: Beim ersten `python3` im Terminal bietet macOS an, die Befehlszeilentools zu installieren.
- Bambu-Drucker im selben Netz. Gebraucht werden **IP-Adresse, Seriennummer und LAN-Zugangscode**, alles am Drucker unter Einstellungen bzw. Netzwerk.
- Für den Verbrauch aus dem Bambu-Konto die Anmeldung mit dem Bambu-Konto im Programm (⚙️).

## Installation

1. Den Ordner irgendwo ablegen, z. B. unter Downloads.
2. **Zum Testen:** Rechtsklick auf `Spoolmanager starten.command`, dann Öffnen und bestätigen (nur beim ersten Mal). Danach den Browser öffnen: http://localhost:8080
3. **Dauerbetrieb:** Rechtsklick auf `Autostart einrichten.command`, dann Öffnen. Das Programm wird nach `~/Library/Application Support/Spoolmanager` kopiert und läuft unsichtbar, auch nach einem Neustart.
4. Im Browser unter ⚙️ → Drucker → ＋ Drucker hinzufügen. Danach unter ⚙️ das Bambu-Konto anmelden.
5. **Handy:** `http://<IP des Macs>:8080` öffnen und über Teilen → „Zum Home-Bildschirm“ als App ablegen. Für unterwegs geht das auch per Tailscale.

Fragt macOS, ob eingehende Verbindungen erlaubt werden sollen: Erlauben.

## Chips schreiben (optional)

1. **Proxmark3** (Easy reicht) mit Iceman-Client: `brew install --with-generic rfidresearchgroup/proxmark3/proxmark3`. Für den Easy die Generic-Variante nehmen.
2. **Flashen:** erst `pm3-flash-bootrom`, dann `pm3-flash-fullimage`, dabei den Knopf gedrückt halten.
3. **Chip-Bibliothek** von GitHub laden (Bambu Research Group, „RFID-Library“) und auf Schreibtisch, Dokumente oder Downloads entpacken. Spoolmanager findet sie dort selbst.
4. **Sticker:** MIFARE Classic 1K **Gen2/CUID**, 25 mm. Gen1a lehnt das AMS ab.
5. **Proxmark am selben Mac** wie Spoolmanager: Er wird direkt benutzt. **Proxmark an einem anderen Mac:** Dort den Ordner `Chip-Bruecke` einrichten (siehe die LIESMICH darin) und in Spoolmanager → Chips → ⚙️ die Adresse der Brücke eintragen.
6. Schreiben unter Chips → Einstellungen freischalten, Farbe wählen, Lagerspule wählen, Clip-Nummer vergeben und Chip schreiben.

**Im AMS:** Der Leser sitzt zwischen Slot 1/2 bzw. 3/4. Der Chip muss also in Slot 1 und 3 rechts, in Slot 2 und 4 links an der Spule sitzen.

## Update

⚙️ → Spoolmanager-Update einspielen → die ZIP mit der neuen Version wählen. Bei Fehlern wird automatisch die alte Version zurückgespielt.

## Daten

Alle Einstellungen und Daten liegen im Benutzerordner (`~/.anywatch_*`, `~/.filahub_*`, `~/.kobra_dashboard.json`), nicht im Programmordner. Die internen Namen „anywatch“ und „filahub“ stammen aus früheren Versionen und bleiben aus Kompatibilitätsgründen so.
