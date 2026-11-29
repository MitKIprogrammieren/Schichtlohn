"""Baut server/bambufarben.py aus der Farbliste von Bambu Studio (filaments_color_codes.json).
Aufruf: python3 tools/bambu_farben.py [pfad/zur/filaments_color_codes.json]
Ohne Pfad wird die Datei von GitHub geladen."""
import json
import pathlib
import sys
import urllib.request

QUELLE = "https://raw.githubusercontent.com/bambulab/BambuStudio/master/resources/profiles/BBL/filament/filaments_color_codes.json"
ZIEL = pathlib.Path(__file__).resolve().parent.parent / "server" / "bambufarben.py"


def main():
    if len(sys.argv) > 1:
        roh = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
    else:
        with urllib.request.urlopen(QUELLE, timeout=30) as r:
            roh = r.read().decode("utf-8")
    zeilen = []
    for e in json.loads(roh)["data"]:
        n = e.get("fila_color_name") or {}
        hexe = [str(h)[:7].upper() for h in (e.get("fila_color") or []) if str(h).startswith("#")]
        if not (e.get("fila_id") and e.get("color_code") and e.get("fila_color_code") and hexe):
            continue
        zeilen.append((e["fila_id"], e["color_code"], e["fila_color_code"], e.get("fila_type") or "",
                       n.get("en") or "", n.get("de") or n.get("en") or "", hexe[0]))
    zeilen.sort()
    text = ['"""Bambu-Lab-Farben: (Filament-ID, Farbcode vom Chip, Artikelnummer, Linie, Name englisch, Name deutsch, Hex).',
            'Erzeugt von tools/bambu_farben.py aus der Farbliste von Bambu Studio – nicht von Hand ändern."""',
            "", "BAMBU_FARBEN = ("]
    text += [f"    {z!r}," for z in zeilen]
    text += [")", ""]
    ZIEL.write_text("\n".join(text), encoding="utf-8")
    print(f"{len(zeilen)} Farben → {ZIEL}")


if __name__ == "__main__":
    main()
