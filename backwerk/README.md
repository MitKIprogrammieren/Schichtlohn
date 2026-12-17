# Backwerk – Lebkuchen-Anhänger

Web-App auf dem Proxmox-NUC (Port 8106) für mehrfarbige Lebkuchenmännchen als Christbaumanhänger, nach dem Vorbild
„Custom Gingerbread Ornament Maker“ (MakerWorld, SirDavid) – gleiche Einstellungen, eigener Code:

- **Persönlich** – Name (auf der Mützenkrempe, ohne Mütze auf der Stirn), Jahr, Schrift für Name und Zahlen.
- **Form** – Umriss millimetergenau an der Original-3MF nachgemessen (Kopf, Arme, Bauch, Beine, Zipfelmütze mit Kerbe, Öse).
- **Stil** – Weihnachtsmütze, Wintermütze oder keine; Blume und Schleife, Fliege, Schal, Zuckerherz, Stechpalme, Schneeflocke, Geschenk; Gesicht; Figur klassisch/mollig; Mützenrichtung.
- **Zuckerguss** – Wolken, Muscheln, Perlen, Wellen, Bündchen an Händen und/oder Füßen, Größe und Breite.
- **Mützendetails, Feinheiten** – Strickmuster, Bommel, Krempe, Schalmuster, Knöpfe, Bäckchen, Augenglanz.
- **Größe und Druck** – Höhe, Dicke, Höhe der Verzierung, Linienbreite, Öse mit Lochdurchmesser, **Kanten abrunden** (oben rundherum, Unterseite bleibt flach).
- **Farben** – Teig, Zuckerguss, Bonbon, Blatt, Tinte mit AMS-Fach; Palette mit 5, 4 (Augen in Blattfarbe), 2 oder 1 Farbe.

**Original-Vorlage** – eine fertige 3MF aus dem MakerWorld-Customizer hochladen: Backwerk findet darin Name (auf der Krempe) und Jahr, trägt sie ab und setzt neue genauso hoch und in derselben Farbe ein. Form, Farben, Bemalung und Filament-Einstellungen bleiben exakt wie im Original. Die Vorlage liegt nur auf dem NUC (`/daten/vorlage.3mf`), nie im Repo – sie steht unter der Lizenz ihres Erstellers.

Export als Bambu-Studio-3MF (ein Teil je Farbe, AMS-Fach schon zugewiesen), alle Anhänger auf eine Platte oder STL je Farbe.

## Aufbau

- `src/keks.js` – Geometrie (Manifold), `src/vorlage.js` – Vorlage lesen/Name und Jahr tauschen/bemalte 3MF schreiben, `src/app.html` – Oberfläche
- `build.py` – baut daraus `index.html` (eine Datei)
- `server.py` – kleiner Server im Stack `backwerk` (`nuc/stacks/backwerk`): liefert die Seite aus (jsDelivr, neuester Commit), speichert die Anhänger unter `/daten/liste.json`

Nach Änderungen in `src/` immer `python3 backwerk/build.py` ausführen und `index.html` mit committen. Der Selbsttest baut sieben Varianten und prüft Teig, Farbteile (ohne Überschneidung) und das Loch der Öse.
