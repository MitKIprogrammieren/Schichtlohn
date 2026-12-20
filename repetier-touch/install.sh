#!/bin/bash
# SL-Look für Repetier Touch (Prusa BEAR) – auf dem Raspberry Pi ausführen:
#   curl -fsSL https://raw.githubusercontent.com/MitKIprogrammieren/schichtlohn/main/repetier-touch/install.sh | sudo bash
# Rückgängig:
#   curl -fsSL https://raw.githubusercontent.com/MitKIprogrammieren/schichtlohn/main/repetier-touch/install.sh | sudo bash -s -- --entfernen
# Andere SchichtLohn-Adresse: … | sudo SL=http://sl.home:8093 bash
set -euo pipefail
SL="${SL:-http://192.168.1.30:8093}"
QUELLE="https://raw.githubusercontent.com/MitKIprogrammieren/schichtlohn/main/repetier-touch"
[ "$(id -u)" = 0 ] || { echo "Bitte mit sudo starten."; exit 1; }
# Einstellungsdatei suchen – je nach Installation liegt sie woanders (z. B. /var/lib/Repetier-Server/…)
XML=""
for k in /var/lib/RepetierServer/database/RepetierServer.xml /var/lib/Repetier-Server/database/RepetierServer.xml \
         /usr/local/Repetier-Server/database/RepetierServer.xml /opt/Repetier-Server/database/RepetierServer.xml; do
  [ -f "$k" ] && { XML="$k"; break; }
done
[ -n "$XML" ] || XML=$(find /var/lib /usr/local /opt /home /etc -name RepetierServer.xml -not -path '*sl-look*' 2>/dev/null | head -n1)
[ -n "$XML" ] && [ -f "$XML" ] || { echo "Repetier-Einstellungen (RepetierServer.xml) nicht gefunden."; exit 1; }
DB=$(dirname "$XML")
SPEICHER=$(dirname "$DB")
SHADOW="$SPEICHER/sl-look"
SICHERUNG="$SPEICHER/sl-look-sicherung"
echo "Repetier-Einstellungen: $XML"
DIENST=$(systemctl list-unit-files --type=service 2>/dev/null | awk 'tolower($1) ~ /repetierserver/ {print $1; exit}')
DIENST="${DIENST:-RepetierServer.service}"

neustart() { echo "Starte Repetier-Server neu …"; systemctl restart "$DIENST"; sleep 3
  echo "Fertig. Falls das Display noch die alte Oberfläche zeigt: im Menü „GUI restarten“ antippen."; }

if [ "${1:-}" = "--entfernen" ]; then
  systemctl stop "$DIENST"
  python3 - "$XML" "$SHADOW" <<'PY'
import re, sys
p, shadow = sys.argv[1], sys.argv[2]
s = open(p, encoding="utf-8").read()
s = re.sub(r"\s*<shadow-www-directory>" + re.escape(shadow) + r"</shadow-www-directory>", "", s)
s = re.sub(r"\s*<branding>\s*</branding>", "", s)  # leerer Block, den die Installation angelegt hat
open(p, "w", encoding="utf-8").write(s)
PY
  rm -rf "$SHADOW"; neustart
  echo "SL-Look entfernt – Originaloberfläche ist zurück. Sicherungen liegen weiter in $SICHERUNG."; exit 0
fi

# 1. Sicherung des kompletten Einstellungsordners
STEMPEL=$(date +%Y-%m-%d_%H-%M-%S)
mkdir -p "$SICHERUNG/$STEMPEL"; cp -a "$DB/." "$SICHERUNG/$STEMPEL/"
echo "Sicherung angelegt: $SICHERUNG/$STEMPEL"

# 2. Installierte Oberfläche finden (Originale, nicht unser Shadow-Ordner)
APP=$(find /usr/local /opt "$SPEICHER" -path "$SHADOW" -prune -o -path '*modules/front2/app/app.html' -print 2>/dev/null | head -n1)
[ -n "$APP" ] || { echo "Touch-Oberfläche (modules/front2/app/app.html) nicht gefunden."; exit 1; }
WWW="${APP%/modules/front2/app/app.html}"
echo "Repetier-Oberfläche: $WWW"

# 3. Vorhandenes Shadow-Verzeichnis eines anderen Umbaus nicht überschreiben
ALT=$(grep -o '<shadow-www-directory>[^<]*</shadow-www-directory>' "$XML" | sed 's/<[^>]*>//g' || true)
if [ -n "$ALT" ] && [ "$ALT" != "$SHADOW" ]; then echo "Es ist schon ein anderes Oberflächen-Verzeichnis eingetragen ($ALT) – Abbruch."; exit 1; fi

# 4. SL-Look bauen
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
curl -fsSL "$QUELLE/sl_look.py" -o "$TMP/sl_look.py"
curl -fsSL "$QUELLE/sl-kachel.js" -o "$TMP/sl-kachel.js"
curl -fsSL "$QUELLE/sl-symbole.css" -o "$TMP/sl-symbole.css"
rm -rf "$SHADOW.neu"; mkdir -p "$SHADOW.neu"
python3 "$TMP/sl_look.py" "$WWW" "$SHADOW.neu" "$SL" "$TMP"
rm -rf "$SHADOW"; mv "$SHADOW.neu" "$SHADOW"
chown -R --reference="$DB" "$SHADOW" 2>/dev/null || true

# 5. In Repetier eintragen
systemctl stop "$DIENST"
python3 - "$XML" "$SHADOW" <<'PY'
import re, sys
p, shadow = sys.argv[1], sys.argv[2]
s = open(p, encoding="utf-8").read()
eintrag = f"<shadow-www-directory>{shadow}</shadow-www-directory>"
if "<shadow-www-directory>" in s:
    s = re.sub(r"<shadow-www-directory>[^<]*</shadow-www-directory>", eintrag, s, count=1)
elif re.search(r"<branding\s*/>", s):
    s = re.sub(r"<branding\s*/>", f"<branding>{eintrag}</branding>", s, count=1)
elif "<branding>" in s:
    s = s.replace("<branding>", "<branding>\n        " + eintrag, 1)
else:
    m = list(re.finditer(r"</[A-Za-z_][\w.-]*>\s*$", s))
    if not m:
        sys.exit("RepetierServer.xml hat ein unerwartetes Format – nichts geändert")
    i = m[-1].start()
    s = s[:i] + f"    <branding>\n        {eintrag}\n    </branding>\n" + s[i:]
open(p, "w", encoding="utf-8").write(s)
print("Oberflächen-Verzeichnis in RepetierServer.xml eingetragen")
PY
neustart
echo "SL-Look installiert. Nach einem Repetier-Update diesen Befehl einfach noch einmal ausführen."
