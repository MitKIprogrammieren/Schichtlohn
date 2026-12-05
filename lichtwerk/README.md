# Lichtwerk – Projektionslampen

Web-App auf dem Proxmox-NUC (Port 8100) für Leuchtschilder mit IKEA KAPPLAKE (Diffusor abnehmen):

- **Formen** – Rechteck, Haus, Pfeil links/rechts, Doppelpfeil, Sechseck, Sprechblase, Wolke; Größe, Tiefe, Ecken, Dachneigung frei.
- **Vorderseite** – Name, Motiv oder eigenes SVG als transparente Einlage, die leuchtet.
- **Projektionen** – jede gerade Seite bekommt eigenen Text/Motiv/SVG. Die Schrift wird schräg zur LED hin ausgeschnitten, sodass sie an Decke oder Wand gerade und unverzerrt ankommt (auch über schräge Dachflächen). Ziel je Seite: Decke, Wand dahinter, Wand links/rechts oder gerade raus.
- **Montage** – stehend (Lampe in der Rückwand, leuchtet nach vorn) oder an der Wand (Lampe vorn innen, leuchtet zur Wand; Rückwand mit Schraublöchern).
- **Füllung** – Projektionsschrift transparent gefüllt oder offen mit Stegen (Schablone).
- **Probering** – nur der Klemmring, um die Passung der KAPPLAKE zu testen.

Export als Bambu-Studio-3MF (Gehäuse Filament 1, Leuchtschrift Filament 2, Rückwand) oder STL. Das Gehäuse liegt mit der Vorderseite auf dem Druckbett.

## Aufbau

- `src/lampe.js` – Geometrie (Manifold), `src/app.html` – Oberfläche
- `build.py` – baut daraus `index.html` (eine Datei)
- `server.py` – kleiner Server im Stack `lichtwerk` (`nuc/stacks/lichtwerk`): liefert die Seite aus (jsDelivr, neuester Commit), speichert die Lampen unter `/daten/liste.json`

Nach Änderungen in `src/` immer `python3 lichtwerk/build.py` ausführen und `index.html` mit committen. Der Selbsttest (`tools/selbsttest.py`) prüft das und baut Probelampen, bei denen jeder Lichtstrahl frei durch die Schrift gehen muss.
