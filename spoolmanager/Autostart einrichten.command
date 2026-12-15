#!/bin/bash
# Spoolmanager im Hintergrund starten – bei jeder Anmeldung automatisch, ohne Terminalfenster, Neustart nach Absturz/Update.
set -e
cd "$(dirname "$0")"
DEST="$HOME/Library/Application Support/Spoolmanager"
LABEL="de.anywatch.dashboard"                       # Name bleibt so – das Update im Dashboard erwartet ihn
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/AnyWatch.log"
mkdir -p "$DEST" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
# Programm außerhalb von Dokumente/Schreibtisch/Downloads ablegen (dort blockiert macOS Hintergrunddienste)
cp -f anywatch.py aw_*.py aw_winocr.ps1 dashboard.html spooldb.json icon-*.png anywatch.ico "$DEST/"
PY="$(command -v python3 || echo /usr/bin/python3)"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$DEST/anywatch.py</string></array>
  <key>WorkingDirectory</key><string>$DEST</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
sleep 1
launchctl bootstrap "gui/$(id -u)" "$PLIST"
sleep 4
clear
echo ""
echo "  ✓ Spoolmanager läuft jetzt im Hintergrund – auch nach Neustart."
echo ""
tail -n 12 "$LOG" 2>/dev/null | grep -E "http://" || echo "  Adresse: http://localhost:8080  (Handy: http://<IP dieses Macs>:8080)"
echo ""
echo "  Updates später über ⚙️ → Spoolmanager-Update einspielen (nicht nochmal diesen Ordner kopieren)."
echo "  Dieses Fenster kannst du schließen."
