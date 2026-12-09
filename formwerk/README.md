# Formwerk

**Druckvorbereitung fürs Handy** (Startseite `/`) – nach dem Vorbild der App „Druckvorbereitung“:

1. **Modell** – Drucker wählen (eigene Bambu-, Snapmaker- und Creality-Drucker oder eigene Maße), STL/3MF/OBJ öffnen
   (mehrfarbige 3MF behalten Teile, Filamente und Bemalung), Favoriten auf dem Gerät, **Selbst gestalten**:
   Vorlagen mit Maßen, Schild & QR, Lithophane und Logo aus Bild, Zeichnen mit dem Finger, Modellsuche
2. **Anpassen** – 3D-Druckbett, Größe, Drehen, Flach hinlegen, Anzahl, **Bett füllen**, automatisch auf mehrere Platten,
   Farbe je Teil, **Bereiche einfärben**, Farbwechsel ab Höhe, Platz für den Reinigungsturm, Zerlegen zu großer Modelle
3. **Drucken** – Druck-Check (beste Drucklage, Stützen, Rand, Farbwechsel, zu groß …), Schätzung von Zeit und Filament,
   Download als Bambu-3MF (Platten, Filament je Teil, Bemalung, Einstellungen je Objekt) oder STL je Platte

## Tiefziehen (`/tiefziehen`) – Anhänger mit Wölbung

Zwei flache Schalen drucken, warm machen, in der eigenen Pressform wölben und Rücken an Rücken verbinden
(nach dem Vorbild des „Ultimate Thermoform Maker“ von MakerWorld):

- **Aufbau wie das Vorbild:** Sichtseite oben, Platte massiv (das Gitter macht der Slicer: Füllung ohne obere/untere
  Schichten), Randwand ringsum (innere Hälfte wahlweise in Plattenfarbe), Design erhaben auf der Platte
- **Dein Design:** beliebig viele Texte, Icons (Material Design Icons, Suche auf Englisch) und Bilder (SVG oder
  PNG/JPG mit Schwelle) je Seite – Filament, Massiv/Gitter, Verschieben, Drehen, Größe, Höhe über der Platte;
  „Design automatisch einpassen“; **Viele Namen** (je Zeile ein Anhänger)
- **Vorlagen:** Weihnachten, Adventskalender (1–24), Valentinstag, Ostern, Halloween, Babyparty, Geburtstag, Hochzeit
- **Formen:** 32 fertige Formen in 4 Gruppen, „Um das Design herum“, „Aus Datei“ (SVG/Bild); Größe, Breite/Höhe getrennt,
  Ecken abrunden
- **Hälften verschließen:** Schraube & Mutter (halbe Gewindeschraube je Hälfte, Mutter mit Innengewinde, Deko-Kappe
  Öse/Stern/Herz/Krone/Hasenohren/Geweih/Hexenhut, Clip unten, auf Wunsch an den Seiten), Clips, Magnete
- **Platte & Gitter:** Gyroid, Waben, Raster, Dreiecke, Kubisch, 3D-Waben oder massiv; Dichte, Platten-/Designdicke,
  Design als Gitter, Randbreite und -höhe
- **Wölbung:** Tiefe, Wandrundung, Wandform (klassisch, kugelig, Kissen, schräg), Steilheit, sanfter Rand – mit Profilkurve
- **Pressformen:** Unterform mit Tasche, Nut für die Randwand und Mulde; Oberform mit Sockel und Kuppel; eigene Formen
  für vorne/hinten oder Umriss angleichen; Wand, Boden, Sockel, Plattenspiel, Randspiel
- **Filamente:** eigene Palette, Zuordnung für Platte, Rand, Mutter/Clip, Kappe, Formen
- **Export:** Bambu-3MF mit Filamentfarben und Objekt-Einstellungen – Schalen (Gitter über die Füllung), Mutter & Clip
  (mit Rand), jede Pressform auf eigener Platte (0,28 mm, 10 %); „Nur Schalen“ / „Nur Formen“
- Ansichten Flach, Geformt, Zusammen, Formen; Rückgängig/Wiederholen
- Die Geometrie rechnet im Browser (Manifold, WebAssembly, im Web Worker); der Server baut nur die 3MF.

## Scannen & Nachbessern (`/teilen`) – nach dem Vorbild von Cleave

Große Modelle selbst zerlegen lassen – an den natürlichen Trennstellen, nie quer durchs Gesicht:

1. **Scannen** – Anzahl Teile mit dem Regler wählen. Formwerk sucht die Enden des Modells (Kopf, Hände, Füße, Schwanz …),
   misst von dort die Oberfläche ab und schneidet an den deutlichsten Engstellen (Hals, Schulter, Ellbogen, Hüfte, Knie).
   Reicht das nicht, teilt ein gerader Schnitt das größte Teil quer zu seiner Längsachse. Jedes Teil wird gegen den
   gewählten Drucker geprüft (passt / zu groß). **Netz reparieren** verschweißt offene Nähte und füllt Löcher (KI-Netze aus
   Meshy, Tripo …; stark kaputte Netze lassen sich nicht immer retten).
2. **Nachbessern** – Pinsel, Lasso, Rechteck (Fläche einem Teil zuordnen oder neues Teil), Naht (rund um ein Stück tippen),
   Zusammen, Aufteilen (Stelle antippen), An Kante (Grenze rutscht in die nächste Falte), Stöpsel (dünne Teile wie Augen
   bekommen einen Stöpsel zum Einstecken – mit Ringen, Fase und Neigung)
3. **Verbinder** je Fuge oder für alle: Zapfen (eckig, rund, D, Schwalbenschwanz), Dübel (loser Stift), Stab (Kanal für einen
   Verstärkungsstab, nötige Länge wird angezeigt), Magnet, Kugelgelenk (Kugel am Teil oder Doppelkugel-Stift, Pfanne mit
   Schlitzen). Maße in mm, Zapfen/Loch tauschen, grüne Griffe in der Ansicht verschieben, Warnung wenn ein Verbinder nicht passt.
4. **Schneiden ✓** – ungeänderte Grenzen als ebener Schnitt, nachgemalte als gebogene Naht; Verbinder und Fugennummern
   werden als echte Körper (Manifold) angesetzt, die Teile bleiben dicht.
   **Auseinander / Zusammenbauen / Druckplatten** – Druckplatten verteilen die Teile auf möglichst wenige Platten
   (grün passt, rot zu groß); Export als Bambu-3MF, STL je Teil oder **eine 3MF je Platte** (ZIP).

Kugel und Stab gibt es auch bei den klassischen Werkzeugen (Band, Naht, Ebene …) und am Handy (`/teilen/handy`:
„Wie viele Teile?“-Regler, „Teil antippen“ teilt weiter, Schneiden).

## Teilen am Handy (`/teilen/handy`) – Antippen und fertig

Am Handy öffnet `/teilen` automatisch diese Seite (Profi-Werkzeuge über `/teilen?klassisch=1`):

- **Antippen** (Arm, Bein, Kopf …): Formwerk sucht die Achse des Glieds, läuft es ab und schlägt die
  beste Schnittstelle vor – meist den Übergang zum Körper. Das abgetrennte Stück wird orange, der Schnitt als Ring gezeigt.
- **Schneiden** / **Andere Stelle** (bis zu 3 Vorschläge) / ✕ – sonst keine Ebenen, Winkel oder Regler
- Ein Finger dreht, zwei Finger zoomen; Rückgängig, Auseinander (Explosionsansicht)
- **Alles automatisch** zerlegt alle zu großen Teile für den gewählten Drucker (H2S, H2C, A1 mini)
- Verbinder (Zapfen, loser Stift, Magnet 6×3, keiner), Speichern als Bambu-3MF oder STL-ZIP
- Ebene, Mehrfach und Auto schneiden über Manifold (fester Kern) – Teile kommen immer dicht heraus

## Teilen (`/teilen`) – nach dem Vorbild von ModelSplitter

Modelle frei zerteilen, mit Verbindern und eingravierten Nummern (Desktop/Tablet, läuft auf dem Server):

- **Naht (gebogener Schnitt, wie CatPin):** die Trennlinie direkt auf die Oberfläche setzen – entlang von Gürtel,
  Haaransatz, Bart oder Kanten. Nur Tippen/Klicken: jeder Tipp setzt einen Punkt, dazwischen legt sich die Naht von selbst
  auf die Oberfläche; Ziehen dreht wie gewohnt (Handy und Rechner gleich). Wenn die Naht rundherum läuft, den grünen
  Startpunkt antippen. „↶ Punkt“ nimmt den letzten Punkt zurück. Die Schnittfläche wölbt sich glatt in die Naht,
  Verbinder und Nummern kommen wie gewohnt dazu.
- **Schnittwerkzeuge:** Band (auf ein Glied klicken – Formwerk sucht die schmalste Stelle quer herum, kippen/verschieben),
  Bemalen (Stück anmalen, der Pinsel wirkt durch das ganze Glied), Linie (in Blickrichtung, nur was die Linie überquert),
  Ebene (X/Y/Z, Lage, zwei Kippwinkel), Mehrfach (gleichmäßig je Achse), Auto (möglichst wenige Stücke fürs Druckbett)
- Band, Bemalen und Linie trennen nur die getroffene Stelle ab – der Rest des Modells bleibt ganz.
  Überlappende Körper (Figuren aus mehreren Teilen) bleiben bei dem Stück, mit dem sie sich überlappen.
- **Verbinder:** fester Zapfen, loser Zapfen (als eigenes Druckteil), Magnet (Ø × Höhe), Steckzapfen, keiner;
  Formen rund, Vierkant, Kegel-Vierkant, Kreuz, Stern, Sechskant; Spiel, Durchmesser und Anzahl einstellbar.
  Zapfen werden nur gesetzt, wo das Teil dick genug ist.
- **Nummern:** Fugennummer in beide Schnittflächen eingraviert (oben gespiegelt, damit von außen lesbar)
- Rückgängig (30 Schritte), Teile umbenennen, Explosionsansicht, Nummern in der Ansicht
- **Export:** Bambu-3MF mit Platten (Teile mit Schnittfläche nach unten), STL je Teil als ZIP,
  Montage-PDF (Übersicht + ein Bild je Fuge), Projekt als 3MF (lässt sich mit allen Fugen wieder öffnen)
- **Farben:** bemalte 3MF aus Bambu Studio, Orca oder PrusaSlicer öffnen – jede gemalte Fläche wird ein festes Teil
  mit einstellbarer Tiefe, der Grundkörper bekommt passende Taschen. Zwei Arten:
  *Zum Einstecken* (jedes Teil einfarbig einzeln drucken, mit Spiel, Sichtseite unten) oder
  *Im Objekt (AMS)* (ein Objekt mit passgenauen Teilen je Filament). Kleine Flecken lassen sich weglassen,
  gleiche Farben zu einem Teil zusammenfassen. An dünnen Wänden werden die Farbteile automatisch flacher.
  Mehrteilige 3MF: unbemalte Teile in anderer Farbe werden direkt eigene Teile.
- STEP wird noch nicht gelesen (bitte als STL/3MF speichern)

Die frühere Oberfläche liegt unter `/teilen/klassisch`.

---

## Großformat teilen (`/teilen/klassisch`)

Zerlegt große 3D-Modelle so, dass jedes Teil auf das Druckbett passt – im Bambu-Studio-Look,
angelehnt an „Mesh → Cut“ aus LuBan 3D. Läuft als Web-App (z. B. auf dem Proxmox-NUC) und im
Browser auf Mac, iPhone und Windows.

- Eingabe: STL, 3MF oder OBJ (Objekte eines 3MF werden einzeln behandelt)
- Originalgröße bleibt, Maßstab oder größte Kante auf Wunsch
- Was passt, wird nur angeordnet; zu große Objekte werden zuerst gedreht, dann Schritt für Schritt
  an der dünnsten Stelle geteilt – ohne Kleinteile, jedes Teil mit einer Schnittfläche nach unten
- Mehrere Drucker: Teile werden nach Tempo verteilt
- Verbinder: Dübel rund/eckig, Steckzapfen rund/eckig, Kegelzapfen, Magnettaschen
- Ausgabe: Bambu-3MF mit mehreren Platten, STL je Teil, `montage.txt`, `duebel.stl`

## Starten

```bash
docker compose up -d --build
# → http://<server>:8097
```

Ohne Docker: `cargo run --release` (Port und Datenordner: `PORT=8097 FORMWERK_DATA=./data`).
Ergebnisse liegen 24 Stunden unter `data/jobs/` und werden danach gelöscht.

## Aufbau

- `src/mesh.rs` – Dreiecksnetz, Laden von STL/OBJ/3MF, STL schreiben
- `src/section.rs` – Ebenenschnitte, geschlossene Schnittflächen, Taschen und Zapfen
- `src/werk.rs` – Teilen, Verbinder, Druckerzuteilung, Montagereihenfolge (klassisch)
- `src/schnitt.rs` – freie und örtliche Schnitte, Verbinderformen, Nummern, Sitzungen mit Rückgängig
- `src/farben.rs` – Bemalung lesen (TriangleSelector-Format), Farbflächen zu Teilen mit Taschen
- `src/teilen_api.rs` – Schnittstelle der Teilen-Seite
- `static/teilen.html`, `static/teilen_app.js` – Teilen-Oberfläche inkl. Montage-PDF
- `src/export.rs` – Platten packen, Bambu-3MF, ZIP
- `src/prep.rs` – Druckvorbereitung: Laden mit Farben, Drucklagen, Bambu-3MF/STL-Ausgabe
- `src/main.rs` – Web-Server (axum)
- `static/druck.html`, `static/druck_app.js`, `static/druck_gestalten.js` – Handy-Oberfläche
- `static/index.html` – Oberfläche mit 3D-Vorschau (three.js, lokal eingebunden)
