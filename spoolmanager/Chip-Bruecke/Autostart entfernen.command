#!/bin/bash
launchctl bootout "gui/$(id -u)/de.filahub.chipbruecke" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/de.filahub.chipbruecke.plist"
echo ""
echo "  ✓ Autostart der Chip-Brücke entfernt. Fenster kann geschlossen werden."
