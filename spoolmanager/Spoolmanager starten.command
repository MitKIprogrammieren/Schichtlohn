#!/bin/bash
# Spoolmanager im Terminalfenster starten (zum Ausprobieren). Dauerbetrieb: "Autostart einrichten.command".
cd "$(dirname "$0")"
clear
/usr/bin/env python3 anywatch.py
