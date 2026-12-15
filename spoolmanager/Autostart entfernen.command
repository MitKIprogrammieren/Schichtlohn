#!/bin/bash
# Hintergrunddienst beenden und Autostart entfernen. Daten (~/.anywatch_*, ~/.filahub_*, ~/.kobra_dashboard.json) bleiben.
LABEL="de.anywatch.dashboard"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
echo ""
echo "  ✓ Spoolmanager-Autostart entfernt. Programmkopie liegt noch unter ~/Library/Application Support/Spoolmanager."
echo ""
