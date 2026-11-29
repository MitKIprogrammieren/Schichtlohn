# Hinweise für Claude

- Jede neue Server-Version (`schichtlohn/config.yaml` und `VERSION` in `server/app.py`) bekommt einen Eintrag oben in `schichtlohn/CHANGELOG.md`: Version, Datum, was sich für den Nutzer ändert – auf Deutsch, kurz, ohne Technik-Jargon. Home Assistant zeigt diese Datei beim Update an.
- Nach Änderungen an `app/index.html` immer `python3 tools/karte.py` ausführen (baut die HA-Karte neu).
- Commits als MitKIprogrammieren (`-c user.name="MitKIprogrammieren" -c user.email="MitKIprogrammieren@users.noreply.github.com"`).
- Bei allem Optischen erst eine Vorschau rendern und zeigen, dann einbauen.
- Vor jedem Hochladen `python3 tools/selbsttest.py` laufen lassen – nur hochladen, wenn „Alles in Ordnung.“ kommt. Neue Funktionen bekommen dort eine eigene Prüfung.
- Der Server ist aufgeteilt: `kern.py` (Einstellungen, Datenbank, Listen, Fehlerprotokoll, Live-Meldungen), `einstellungen.py` (Server-Einstellungen, Zustände, Home Assistant), `etikett.py` (Etikett-Leser), `meldungen.py` (Telegram, WhatsApp), `preisvergleich.py`, `rechnungen.py`, `waagen.py` (Waagen, NFC, Leerspulen), `druckwerte.py`, `zugang.py` (Rechnungen → Lager), `drucke.py` (Abbuchung, AMS-Fächer, Trocknung, Alexa, Druckprotokoll, verpasste Drucke, Fach prüfen, Filament Manager); `app.py` (Waage-Antworten wie HA, HTTP, Start) bindet sie mit `from … import *` ein. Neue Teile: im Dockerfile eintragen, Signale zwischen Teilen über Objekte in `kern.py` (z. B. `BFM_NEU`), nie per `try: … except NameError`. Der Selbsttest prüft fehlende und doppelt angelegte Namen.
