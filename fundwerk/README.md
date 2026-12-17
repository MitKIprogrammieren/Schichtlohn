# Fundwerk – Modelle entdecken

Web-App auf dem Proxmox-NUC (Port 8107), Nachbau der iOS-App 3Drop: ein Feed aus Printables, MakerWorld,
Thingiverse, Cults 3D, Thangs und eigenen Quellen.

- **Startseite** – Wettbewerbe bzw. Trend-Modelle als Banner, Heute / Neueste / Monat, Raster mit Plattform, Likes und Ersteller, lädt beim Scrollen nach.
- **Website** – eine Plattform allein mit eigener Suche (farbiger Kopf wie in 3Drop); Links aus „Eigene Quellen“ öffnen sich direkt.
- **Modell antippen** – bei der Plattform öffnen, merken oder **ins Archiv** (übergibt den Link an den ModelBrowser, der Seite, Bilder und Dateien lädt).
- **Konten** – Anmeldung wie in 3Drop, aber über Safari: normal anmelden, dann Teilen → Kurzbefehl „An Fundwerk senden“ (Anleitung in Konten). Der Kurzbefehl schickt Cookies und Seitenspeicher an `/api/sitzung_empfangen`; gespeichert wird nur die Sitzung (`/daten/sitzungen/<plattform>.json`), nie das Passwort. Abmelden und Prüfen je Plattform. Ein Browser auf dem NUC scheitert an Cloudflare und ist deshalb nicht mehr drin.
- **Einstellungen** – Plattformen ein/aus, Zugänge (Thingiverse-App-Schlüssel, Cults-Name + API-Schlüssel, MakerWorld-Token freiwillig), eigene Quellen (RSS-Feeds im Feed, Links zum Öffnen).

## Aufbau

- `server.py` – holt die Listen (Printables-GraphQL, MakerWorld-Suche, Thingiverse-API, Cults-GraphQL, Thangs), mischt sie reihum,
  merkt sie 10 Minuten, reicht Bilder über den NUC durch (`/bild`, Zwischenspeicher bis 800 MB) und liefert `index.html`
  aus dem Repo (jsDelivr, neuester Commit). Daten unter `/daten` (`einstellungen.json` nur für den Server lesbar).
- `index.html` – Oberfläche in einer Datei.
- Stack `nuc/stacks/fundwerk` – holt `server.py` bei jedem Start frisch aus dem Repo (Neustart genügt nach Änderungen).

Thingiverse und Cults liefern nur mit eigenem Schlüssel. Thangs hat keine offene Schnittstelle – Fundwerk probiert mehrere
bekannte Wege und zeigt sonst den Fehler oben im Feed.
