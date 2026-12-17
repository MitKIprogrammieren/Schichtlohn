# NUC – Bauplan für den Server

Hier liegt alles, was man braucht, um den Werke-Server auf einem frischen Proxmox neu aufzubauen.
Passwörter und Schlüssel stehen **nicht** hier, die liegen nur in den `.env`-Dateien auf dem Server.

## Inhalt

| Ordner / Datei | Was |
|---|---|
| `stacks/<name>/compose.yaml` | Alle Docker-Stacks so, wie sie auf dem alten NUC laufen (Stand 03.12.2026, ohne Test-Stacks) |
| `../werke/server/kern/` | Der Werke-Server (früher Schaltwerk): `schaltwerk.py`, `start.py`, `pve_werkzeuge.py` |
| `../werke/server/erweiterungen/` | Erweiterungen, die Werke beim Start von GitHub lädt |
| `werke-lxc.sh` | Legt auf dem neuen Proxmox den LXC „werke“ an und startet Werke darin |

## Hardware

| | Alter NUC | Neuer NUC |
|---|---|---|
| Modell | NUC8i5BEK2 (mit Lüfter) | NUC10i7FNK im Akasa-Passivgehäuse |
| CPU | i5-8259U | i7-10710U (BIOS: 15 W dauerhaft / 25 W kurz) |
| RAM | 8 + 32 GB | 16 GB, Memtest ohne Fehler – nach dem Umzug kommt der 32-GB-Riegel aus dem alten NUC dazu (48 GB), danach Memtest |
| SSD | ca. 256 GB | Samsung 256 GB NVMe – Tausch gegen 1 TB NVMe M.2 2280 geplant (Slot: PCIe 3.0 x4) |
| IP Proxmox | jetzt 192.168.1.55 (Knoten pxx) | jetzt 192.168.1.5 (Knoten pve10) |

## Aufteilung auf dem neuen NUC

Jede Gruppe bekommt einen eigenen LXC mit Docker. Werke steuert alle von einer Stelle aus.

| LXC | Stacks |
|---|---|
| **werke** (CT 110, .43) | werke (Startseite, Server-Verwaltung, Claude-Schnittstelle), Tailscale nuc-werke, pulswerk, meldewerk (seit 04.12.2026) |
| **schichtlohn** | schichtlohn |
| **werkstatt** | etikettwerk, gridwerk, lichtwerk, backwerk, formwerk, kraftwerk, bauwerk, konturwerk, schnittwerk, fraeswerk, zeichnemichnach, skizze-zeichnung, modelbrowser, tracefinity, paketwerk, piwerk, ordnerwerk, galerie |

Pulswerk-Messdienst (Port 9105) läuft seit 04.12.2026 auf pve10.
| **fotowerk** | fotowerk, fotowerk-gphotos, fotowerk-icloud, fotowerk-anmeldung, immich |
| **spurwerk** | spurwerk, spurwerk-valhalla |
| **kinowerk** | kinowerk, kinowerk-sicherung |
| **wolkenwerk** | wolkenwerk |
| **netzwerk** | netzwerk (Headscale wird nicht mehr gebraucht und zieht nicht mit um) |
| adguard, jdownloader, plex | aus den Proxmox-Sicherungen vom 30.11.2026 wiederherstellen |
| **home-assistant** (VM) | Home Assistant OS, 2 Kerne, 4 GB RAM, 32 GB Disk, feste IP `192.168.1.66` – Umzug per HA-Sicherung; Zigbee (SLZB) hängt am LAN, nichts durchzureichen |

## Ablauf

1. Proxmox VE 9 auf dem neuen NUC installieren: ext4, Hostname `pve2`, IP `192.168.1.6/24`,
   Gateway `192.168.1.1`, DNS `192.168.1.34`.
2. Auf DsCLoud (.4) und DS1819+ (.2) die NFS-Freigaben zusätzlich für `192.168.1.6` freigeben.
3. Auf dem neuen Proxmox (Shell) ausführen:
   ```
   bash <(curl -fsSL https://raw.githubusercontent.com/MitKIprogrammieren/Schichtlohn/main/nuc/werke-lxc.sh)
   ```
   Danach Tailscale anmelden (Befehl steht am Ende der Ausgabe) und die Claude-Schnittstelle in claude.ai eintragen.
4. Ab hier übernimmt Claude über Werke: NFS-Speicher anlegen, LXCs anlegen, Stacks Gruppe für Gruppe
   mit Daten vom alten NUC umziehen. Der alte NUC läuft so lange unverändert weiter.
5. Home Assistant: VM anlegen, letzte HA-Sicherung einspielen, alten HA-Server ausschalten, VM übernimmt `.66`.
   Der alte HA-Server bleibt als Notfall-Gerät liegen.
6. Zum Schluss bekommt der neue NUC die IP `.5`, der alte wird abgeschaltet.

## Noch offen

- Werke kann bisher nur Docker im eigenen LXC steuern. Für die Aufteilung bekommt es eine Erweiterung,
  die die Stacks in den anderen LXCs per SSH mitverwaltet.
- `start.py` spricht Headscale per `docker exec` an. Headscale fällt weg – die Netz-Werkzeuge melden dann nur „nicht da“.
- Viele Stacks verweisen fest auf `192.168.1.30` (z. B. Spurwerk → Valhalla, Werke → Piwerk).
  Diese Adressen werden beim Umzug auf die neuen LXCs angepasst.
