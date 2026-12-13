# Werkstatt (Formwerk)

Modelle am iPad (oder jedem Browser) öffnen, teilen und für den Druck speichern – ohne Blender-Bedienung.
Gerechnet wird im Container mit Blender als Python-Modul (`bpy`) und dem Teilwerk-Kern (`teilwerk/`).

- **Öffnen:** STL, 3MF (auch Bambu, Bemalung bleibt), OBJ, GLB/GLTF, FBX. Sehr kleine Modelle (KI-GLB) werden auf 10 cm gesetzt.
- **Ring:** Stelle antippen → Ring um den Querschnitt (waagerecht/senkrecht, kippen, andere Seite) → Schneiden mit Zapfen, Stift, Magnet oder ohne.
- **Linie:** Punkte rundherum antippen, ziehen zum Verschieben, Tipp auf die Linie fügt einen Punkt ein → gebogener Schnitt mit Zapfen.
- **Bereich:** Umriss antippen, Tiefe wählen → Einsatzteil mit passender Mulde (Spiel einstellbar).
- **Teile, Größe, Netz verkleinern, Rückgängig** (15 Schritte), **Speichern** als Bambu-3MF oder STL-ZIP.

Port 8104, Daten unter `/daten` (die letzten 8 Projekte). Läuft im Stack `druckwerk` auf dem NUC.
