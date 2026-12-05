# Fernwerk

Schlichte Fernbedienung für den LG-TV (webOS) und den Apple TV – direkt im Heimnetz, ohne Home Assistant.
Läuft als Stack `fernwerk` im LXC „werke“ (Port 8113, `network_mode: host`).

- LG: einmalig am TV „Zulassen“ drücken, Einschalten per Wake-on-LAN (am TV „Mit Mobilgerät einschalten“ aktiv lassen).
- Apple TV: in der App „Koppeln“ und den Code vom Fernseher eingeben.

## Kurzbefehle (iPhone-Kontrollzentrum)

`GET http://192.168.1.43:8113/k/<gerät>/<aktion>` – Gerät `lg` oder `atv`,
Aktion `an`, `aus`, `umschalten`, `lauter`, `leiser`, `stumm`, `hdmi1`–`hdmi4`, `playpause`, `home`.
