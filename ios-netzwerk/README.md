# Netzwerk – iPhone-App

AdGuard, FritzBox und alle Geräte im Heimnetz auf einen Blick. Die App spricht mit Pulswerk
(`pulswerk/server.py`, Endpunkte unter `/api/app/…`) im LXC „werke“ (192.168.1.43:8088),
unterwegs automatisch über Tailscale (100.73.46.70:8088).

Reiter:
- **Übersicht** – AdGuard (Schutz an/aus/Pause, Statistik, Top-Blockiert), FritzBox-Leitung, Durchsatz 24 h, Geräte und Dienste, Warnungen
- **Live** – DNS-Anfragen in Echtzeit, Blockiertes rot, Wischen zum Blockieren/Freigeben, Live-Durchsatz der FritzBox
- **Geräte** – FritzBox-Geräteliste (LAN/WLAN, Tempo, Verbrauch heute)
- **Speedtest** – Leitung (misst der NUC) oder dieses iPhone (WLAN + Internet), mit Verlauf

Gebaut wird per GitHub Actions (`.github/workflows/ios-netzwerk.yml`); die IPA liegt unter
Releases → „Netzwerk-App (neueste)“ und wird mit SideStore installiert.
