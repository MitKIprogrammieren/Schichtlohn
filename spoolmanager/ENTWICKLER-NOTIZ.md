# Spoolmanager – Entwickler-Notiz (für Claude / andere Entwickler)

> **An Claude:** Diese ZIP ist ein lauffähiges, privates Hobby-Programm (MIT-Lizenz). Es wurde in vielen Sitzungen mit Claude entwickelt. Lies diese Notiz zuerst. Sie erklärt Aufbau, Datenfluss, getestete Protokolle und die Konventionen, nach denen Änderungen und Updates gebaut werden. Der Nutzer, der dir das schickt, möchte das Programm bei sich betreiben und gegebenenfalls erweitern. Sprache der Oberfläche und der Kommentare ist Deutsch.

Stand: **Version 3.7.2**, getestet mit Bambu Lab **X2D** und **P2S** (AMS 2 Pro / AMS), macOS (Intel und Apple Silicon), Python 3 von Apple.

---

## 1. Was das Programm tut

Spoolmanager ist ein lokaler Webserver (nur Python-Standardbibliothek). Er liest Bambu-Drucker im LAN per MQTT mit und führt ein Spulenlager. Nach jedem Druck bucht er den Verbrauch je AMS-Slot auf die richtige Spule. Die Oberfläche ist eine einzige HTML-Datei, die alle 2 s `/api/state` abfragt und für Handy-Bedienung optimiert ist.

Es wird **nichts gesteuert**: kein Druckstart, kein Pausieren. Das Programm liest nur.

Kernideen:

- **Spoolmanager ist die Quelle der Wahrheit** für Spulen. Das AMS kennt nur Material, Farbe und gegebenenfalls Chip-ID. Spoolmanager weiß, welche echte Spule (Hersteller, Name, Restgewicht, Preis) im Slot steckt.
- **Verbrauch** kommt aus den Slicer-Gramm, nicht aus der Restmengen-Schätzung des AMS:
  - Cloud-Drucke: aus dem Bambu-Konto, Endpunkt Aufgabenliste mit Gramm je Filament/Slot.
  - Drucke per LAN oder USB-Stick: aus der `.gcode.3mf` auf dem Drucker per FTPS, darin `Metadata/slice_info.config`.
- **Klon-Chips:** Fremdspulen bekommen einen geklonten Bambu-RFID-Tag. Das AMS meldet dann dessen `tray_uuid`. Spoolmanager hat diese UUID beim Schreiben bzw. Verknüpfen an der echten Spule gespeichert (`spool.rfid`) und ordnet sie automatisch zu. Wird die Spule herausgenommen, bucht er sie automatisch zurück ins Lager.

## 2. Dateien

| Datei | Inhalt |
|---|---|
| `anywatch.py` | Hauptprogramm: `Hub` (ein Thread je Drucker, Ereignisse, Buchung, Chip-Zuordnung), HTTP-Server mit allen `/api/*`-Routen und Befehlen, Start/Sperre/Ports. Der Dateiname bleibt aus Kompatibilitätsgründen so. |
| `aw_bambu.py` | Bambu-Anbindung: Druckerliste/Config, eigener schlanker **MQTT-Client** (TLS 8883, Benutzer `bblp`, Passwort = LAN-Zugangscode), `deep_merge` der Teil-Reports, `view()` (Aufbereitung für die Oberfläche), HMS-Fehlertexte, **Cloud-API** (Login per E-Mail-Code/Passwort, Token, Aufgabenliste, Vorschaubild). |
| `aw_spools.py` | `SpoolStore`: Spulenlager in `~/.anywatch_spools.json` mit Dateisperre (mehrere Prozesse möglich), Zuordnung Slot ↔ Spule, Wiegen (brutto − Leerspule), Verbrauch abziehen (`consume`), Buchungen zurücknehmen, Archiv. `SpoolDB`: Leerspulengewichte aus `spooldb.json` plus selbst gemessene Werte (`MEASURED_EMPTY`). |
| `aw_tags.py` | Chips: Bambu-RFID-Bibliothek finden und indexieren (`parse_bin`: Block 2/4 Material, 5 Farbe RGBA, 9 = `tray_uuid`), Farben, Auswahl eines unbenutzten Tags, **Schreiben** (lokal per `pm3` oder über die Chip-Brücke), Bambu-Farbcodes und -namen. |
| `aw_scan.py` | Spule per Foto: Texterkennung (macOS Vision über osascript/JXA → pyobjc → Windows OCR → tesseract), `parse()` für Hersteller/Material/Farbe/Menge, `bambu_label()` für Bambu-Etiketten, `learn()` merkt Etikett-Typen und Farbcodes (`~/.anywatch_labels.json`). |
| `aw_localfile.py` | FTPS-Abruf der Druckdatei vom Drucker (implizites TLS, Port 990, `bblp`/Zugangscode, Datenkanal mit derselben TLS-Sitzung) und Zuordnung der Filamente zu Slots. |
| `aw_history.py` | Druckverlauf (`~/.filahub_prints.json`), Statistik, Kosten. |
| `aw_push.py` | Push über **ntfy** (Thema = geheimer Name, JSON-POST). |
| `aw_update.py` | Update aus dem Dashboard: ZIP prüfen (`inspect_zip`), Programmdateien sichern und ersetzen, Wächterprozess prüft die neue Version und spielt sonst die Sicherung zurück. |
| `aw_service.py`, `aw_winocr.ps1` | Reste der Windows-Unterstützung aus der AnyWatch-Zeit. Unter macOS ungenutzt, bleiben aber drin. |
| `aw_slicer.py`, `aw_library.py` | Leere Platzhalter: Das Update-Prüfprogramm alter Versionen verlangt sie in der ZIP. |
| `dashboard.html` | Komplette Oberfläche (HTML/CSS/JS, keine externen Abhängigkeiten). Reiter: Drucker, Spulen, Chips, Verlauf, ⚙️. Der Platzhalter `__AW_VERSION__` wird beim Ausliefern ersetzt. |
| `spooldb.json` | Leerspulengewichte (SpoolmanDB, MIT). |
| `*.command` | Start im Terminal, Autostart (LaunchAgent `de.anywatch.dashboard`, Programmkopie unter `~/Library/Application Support/Spoolmanager`, Log `~/Library/Logs/AnyWatch.log`), Autostart entfernen. |
| `Chip-Bruecke/` | Eigenständiger Mini-Dienst für einen **anderen** Mac mit Proxmark (siehe Abschnitt 6). |

Start: `python3 anywatch.py [--port 8080] [--demo]`. `--demo` spielt Drucker vor und eignet sich zum Testen der Oberfläche ohne Hardware.

## 3. Gespeicherte Daten (Benutzerordner)

| Datei | Inhalt |
|---|---|
| `~/.kobra_dashboard.json` | Allgemeine Einstellungen: `port`, `price_per_kg`, `push{topic,server,events,click}`, `tag_lib` (Bibliotheksordner), `tag_bridge` („host:port“), `tag_write` (Schreiben freigeschaltet), optional `tag_write_cmd`, `extra_ports`. Der Name stammt aus der Kobra-Zeit. |
| `~/.anywatch_bambu.json` (chmod 600) | `printers: [{key,name,ip,sn,code,enabled,show_ext}]` und Cloud-Token. `key` bleibt fest, auch wenn der Name geändert wird. |
| `~/.anywatch_spools.json` | Spulen, Buchungen, offene Zuordnungen. |
| `~/.filahub_prints.json` | Druckverlauf. |
| `~/.filahub_rfid.json`, `~/.filahub_tags.json` | Ignorierte Chips bzw. Protokoll der geschriebenen Tags (verhindert Doppelvergabe). |
| `~/.filahub_hms.json` | Cache der HMS-Fehlertexte (14 Tage). |
| `~/.filahub_covers/` | Vorschaubilder der Drucke. |
| `~/.anywatch_labels.json` | Gelernte Etiketten und Filament-Code → Farbe. |
| `~/.filahub.lock`, `~/.filahub_port` | Einzelinstanz-Sperre und aktueller Port. |

**Spule** (Auszug): `id, manufacturer, material, subtype, color (#hex), color_name, net, remaining, price, spool_type, slot, printer, rfid (tray_uuid, Großbuchstaben), tag {type,color_name,color,uids,clip,t}, archived, weigh_due, bookings[]`.

## 4. Bambu-Protokoll (getestet)

- **MQTT:** `mqtts://<ip>:8883`, Benutzer `bblp`, Passwort = LAN-Zugangscode. Das Zertifikat ist selbstsigniert und wird nicht geprüft. Abo `device/<SN>/report`, Abfrage `device/<SN>/request` mit `{"pushing":{"command":"pushall"}}`. `pushall` sparsam schicken (alle 300 s), die Drucker senden sonst nur Änderungen → `deep_merge`.
  - CONNACK 4/5 bedeutet: Zugangscode falsch oder LAN-Zugriff gesperrt.
- **Leerer AMS-Slot:** Die Meldung `{id}` bzw. `{id,state:0}` **ersetzt** den alten Slot-Stand und wird nicht gemischt. Sonst bleibt die `tray_uuid` der herausgenommenen Spule hängen. Zusätzlich wird `tray_exist_bits` ausgewertet.
- **Chip-ID:** `tray_uuid` (32 Hex-Zeichen) entspricht Block 9 des Tags. Die zwei Tags einer Originalspule haben dieselbe `tray_uuid`. Bei leerem Chip ist sie `000…0`.
- **Externe Spule:** `id` 254/255. Der P2S nutzt sie nicht, Anzeige je Drucker abschaltbar (`show_ext`).
- **HMS-Codes:** Modul = die ersten zwei Hex-Zeichen. `07`, `12`, `18` betreffen AMS bzw. Filament (`spool_related`). Seit 3.7.2 werden nur diese angezeigt, im Verlauf vermerkt und gepusht. Den Rest meldet Bambu Handy selbst. Texte kommen von `e.bambulab.com/query.php?lang=de`.
- **Druckende:** Aus `gcode_state` (FINISH/FAILED/…) entstehen die Ereignisse `finish`/`failed`/`stop` → `Hub.event` → Verlaufseintrag → Buchung im Hintergrund:
  - `source == cloud` und angemeldet: Auftrag im Konto suchen (erscheint mit Verzögerung, bis zu 12 Versuche im Minutentakt), Gramm je Slot buchen.
  - sonst zuerst die Druckdatei per FTPS (`aw_localfile`), danach das Konto.
  - Abgebrochene Drucke werden anteilig nach Fortschritt gebucht.
- **Cloud-API:** Login per E-Mail-Code oder Passwort, Token ca. 90 Tage gültig. Fallback über `curl`, falls urllib von Cloudflare geblockt wird.

## 5. Chip-Logik (`Hub._check_rfid`)

Pro Statusmeldung wird für jeden AMS-Slot mit `uuid` Folgendes geprüft:

1. **Bekannte Spule** (`spool.rfid == uuid`, nicht archiviert): Ist sie nicht schon diesem Slot zugeordnet, wird sie zugeordnet und gemeldet („wiedererkannt“).
2. **Unbekannt, im Slot war eine Bambu-Spule von Hand eingetragen:** Die UUID wird still an diese Spule gehängt.
3. **Sonst** entsteht `rfid_pending`. Die Oberfläche bietet an:
   - „Neu anlegen“ (`rfid_confirm`),
   - „Das ist <Lagerspule>“ (`rfid_to_stock`; Vorschläge aus `_stock_matches`, also gleiche Sorte und Farbabstand ≤ 40),
   - „Ignorieren“ (`rfid_dismiss`).
4. **Auto-Lager (3.6.x):** Eine Chip-Spule, deren Slot ihre UUID nicht mehr meldet, geht zurück ins Lager:
   - nach **90 s**, wenn der Slot leer ist oder eine andere UUID meldet;
   - nach **10 min**, wenn eine Spule drin ist, aber noch kein Chip gelesen wurde (das AMS liest nach dem Aufwachen neu ein);
   - nur bei Verbindungsstatus „verbunden“, sonst wird der Zähler zurückgesetzt. Im Leerlauf hält der Drucker die alten Daten, deshalb gibt es kein falsches Auslagern.
5. **`rfid_hold`:** Eine von Hand ins Lager genommene oder archivierte Chip-Spule wird im selben Slot nicht sofort wieder zugeordnet, solange der Drucker die alte UUID noch meldet.

Befehle rund um Tags:
- `tag_pick`: unbenutztes Tag einer Farbe wählen, bevorzugt ein ungenutztes Paar.
- `tag_write`: schreiben.
- `tag_bind` (nur verknüpfen, mit `clip`).
- `tag_clip`: Clip-Nummer ändern. Die Nummer steht auf dem gedruckten Halter und ist eindeutig.
- `tag_move`: Chip auf die nächste Rolle umziehen.
- `tag_unbind`.
- `tag_settings`.

In der Oberfläche zeigen „🏷 Chip“ bzw. „🏷 Clip N“ Klon-Spulen an (`rfid` und Hersteller ≠ Bambu).

## 6. Chips schreiben – getestetes Rezept

Hardware: Proxmark3 Easy, Iceman-Firmware (getestet v4.23346), Sticker **MIFARE Classic 1K Gen2/CUID** (Gen1a lehnt das AMS ab). Dumps aus der **Bambu Research Group RFID-Library** (GitHub), je Tag `hf-mf-<UID>-dump.bin` und `…-key.bin`.

```
hf mf wrbl --blk 0 -k FFFFFFFFFFFF -d <erste 16 Byte des Dumps, hex> --force
hf mf restore --1k --uid <UID> -k <key.bin> -f <dump.bin> --force
hf mf info        # Kontrolle: UID stimmt
```

- **Beide `--force` sind Pflicht.** Ohne `--force` überspringt `restore` Sektor 0 und die Trailer. Dann fehlen die Bambu-Schlüssel und das AMS erkennt den Tag nicht.
- **Erfolgszeichen:** Danach öffnet Sektor 0 nicht mehr mit FFFFFFFFFFFF.
- **Schon beschriebener Sticker:** vorher `hf mf wipe -f <alte key.bin>`. Die Brücke kann das, wenn `old_key` mitgeschickt wird. Spoolmanager schickt `old_key` noch nicht (offener Punkt).

**Wo das ausgeführt wird:**
- **Proxmark am selben Mac:** `aw_tags.write_chip` ruft `pm3 -c "<befehl>"` dreimal nacheinander auf, genau mit dem Rezept oben. `pm3` wird auch unter `/opt/homebrew/bin` und `/usr/local/bin` gesucht, weil launchd Homebrew nicht im PATH hat. Ein eigener Befehl ist über `tag_write_cmd` möglich, mit den Platzhaltern `{bin} {key} {uid}`.
  - *Hinweis:* Dieser lokale Weg ist in dieser Blanko-Version auf das Rezept umgestellt. Im Original lief das Schreiben über die Brücke, deshalb ist der lokale Weg **noch nicht am Gerät getestet**. Beim ersten Einsatz die Ausgabe im Chips-Reiter prüfen.
- **Proxmark an einem anderen Mac:** `Chip-Bruecke/chip_bruecke.py` (Version 1.2.0, nur Standardbibliothek, Port 8766, nimmt nur Anfragen aus privaten oder Tailscale-Netzen an, führt nur feste Befehle aus).
  - Routen: `GET /ping`, `POST /check`, `POST /write {uid, bin(base64), key(base64), old_key?, label}`.
  - Spoolmanager nutzt die Brücke, sobald `tag_bridge` gesetzt ist.
  - Dieser Weg ist am Gerät getestet.
- **Freischaltung:** Schreiben ist gesperrt, bis `tag_write = true` gesetzt ist (Schalter in den Chips-Einstellungen).

**Physisch:** Der Leser im AMS sitzt im Steg zwischen Slot 1/2 bzw. 3/4. Der Tag muss also in Slot 1 und 3 rechts, in Slot 2 und 4 links an der Spule sitzen. Ein Tag pro Spule reicht. Die Restmengen-Anzeige des AMS ist eine Schätzung und nicht maßgeblich.

## 7. HTTP-API (Auszug)

- **GET:**
  - `/api/state`: alles für die Oberfläche (Drucker-Views, Spulen-Snapshot, Meldungen, `rfid_pending`, Cloud- und Push-Status).
  - `/api/spools`, `/api/history`.
  - `/api/tags/meta|colors|check|log|bambuhex`, `/api/spools/db|empty`.
  - `/api/cover/<id>`, `/api/diagnose.zip` (Logs und Config ohne Geheimnisse).
- **POST:**
  - `/api/cmd {cmd, arg}` für alle Befehle (siehe `_cmd` in `anywatch.py`: `spool_*`, `rfid_*`, `tag_*`, `bb_assign`, `hist_*`, `push_*`, `set_price`, `scan_learn` …).
  - `/api/bambu/config` (Drucker anlegen, ändern, entfernen), `/api/bambu/cloud` (Login).
  - `/api/spools/scan` (Foto), `/api/system/update|restore`.
- **Schutz:** Schreibende Aufrufe nur von LAN- oder Tailscale-Hostnamen und nur mit passendem `Origin` (`_foreign`). Es gibt keine Benutzeranmeldung: Das Programm ist für das Heimnetz gedacht und darf nicht ins Internet freigegeben werden.

## 8. Konventionen für Änderungen

- **Nur Standardbibliothek** in Python. Kein Build-Schritt, keine externen JS-Bibliotheken.
- **Version** steht in `anywatch.py` als `VERSION = "x.y.z"`. Jede Änderung trägt eine kurze Zeile oben in dieser Notiz unter „Änderungen“ ein: was, warum, welche Datei.
- **Update-ZIP:** Ordner `Spoolmanager <Version>/` mit allen Programmdateien (`anywatch.py`, `aw_*.py`, `aw_winocr.ps1`, `dashboard.html`, `spooldb.json`, `icon-*.png`, `anywatch.ico`, Lizenzen, Notiz). Dateiname: `Spoolmanager <Version> (Ordner fuer Update).zip`.
  - Vor der Ausgabe mit `aw_update.inspect_zip(open(zip,'rb').read())` prüfen: kompiliert alles, ist die Version erkennbar.
  - Der Nutzer spielt die ZIP über ⚙️ → Update ein.
- **Interne Namen nicht umbenennen:** `anywatch.py`, `~/.anywatch_*`, `~/.filahub_*`, `~/.kobra_dashboard.json`, LaunchAgent `de.anywatch.dashboard`, Header `X-AnyWatch`. Sonst brechen Update und bestehende Daten.
- **Oberfläche:** handytauglich (große Tipp-Flächen), deutsch, kurze Texte. Spulen-Icon über `spoolIcon(farbe, prozent, größe, slot)`.
- **Testen** ohne Drucker mit `--demo`. Einen frischen Start mit leerem `HOME` testen: `HOME=/tmp/x python3 anywatch.py --port 18555`.

## 9. Bekannte offene Punkte / Ideen

- Spoolmanager schickt beim Neuschreiben eines schon benutzten Stickers noch nicht die alten Schlüssel (`old_key`) an die Brücke bzw. an den lokalen Weg. Bis dahin solche Sticker vorher im Terminal mit `hf mf wipe` zurücksetzen.
- Den lokalen Schreibweg (Proxmark am selben Mac) am Gerät bestätigen (siehe Abschnitt 6).
- Die Etikett-Erkennung ist auf die Etiketten von Jayo, Sunlu, Anycubic und Bambu trainiert. Weitere Hersteller lernt das Programm über die Bestätigung im Dialog.
- Windows-Reste (`aw_service.py`, `aw_winocr.ps1`) werden aktuell nicht gepflegt.

## Änderungen

3.7.2 (Blanko) – Weitergabe-Version ohne persönliche Daten:
- Willkommensmeldung beim ersten Start.
- Lokales Chip-Schreiben auf das getestete Rezept umgestellt (Block 0, `restore --force`, Prüfen).
- Start- und Autostart-Skripte für macOS beigelegt.
- Chip-Brücke 1.2.0 beigelegt.
- Notiz neu geschrieben.
