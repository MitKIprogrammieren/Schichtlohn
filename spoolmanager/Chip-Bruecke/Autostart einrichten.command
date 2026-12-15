#!/bin/bash
# Chip-Brücke im Hintergrund starten – bei jeder Anmeldung automatisch, ohne Terminalfenster
set -e
cd "$(dirname "$0")"
DEST="$HOME/Library/Application Support/ChipBruecke"
PLIST="$HOME/Library/LaunchAgents/de.filahub.chipbruecke.plist"
LOG="$HOME/Library/Logs/ChipBruecke.log"
mkdir -p "$DEST" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cp chip_bruecke.py "$DEST/chip_bruecke.py"          # außerhalb von Dokumente/Schreibtisch (sonst blockiert macOS den Hintergrunddienst)
PY="$(command -v python3 || echo /usr/bin/python3)"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>de.filahub.chipbruecke</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$DEST/chip_bruecke.py</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/de.filahub.chipbruecke" 2>/dev/null || true
sleep 1
launchctl bootstrap "gui/$(id -u)" "$PLIST"
sleep 2
clear
echo ""
echo "  ✓ Chip-Brücke läuft jetzt im Hintergrund – auch nach Neustart."
echo ""
tail -n 8 "$LOG" 2>/dev/null | grep -E "Brücke|Proxmark|:8766" || true
echo ""
echo "  Dieses Fenster kannst du schließen."
