#!/usr/bin/env python3
"""SL-Look für Repetier Touch: färbt die installierte Oberfläche um und hängt die SchichtLohn-Kachel ein.
Aufruf: sl_look.py <www-Ordner von Repetier> <Zielordner (Shadow-Verzeichnis)> <SL-Adresse> <Ordner mit sl-kachel.js>
Die Originaldateien bleiben unverändert – alles Neue landet im Zielordner, den Repetier über die Originale legt."""
import os
import re
import shutil
import sys

FARBEN = [  # Gold → SchichtLohn-Grün, Grautöne → SL-Töne
    (r"#c89b4d", "#00ae42"), (r"rgba\(\s*200\s*,\s*155\s*,\s*77\s*,", "rgba(0,174,66,"),
    (r"rgb\(\s*190\.4\d*\s*,\s*142\.3\d*\s*,\s*58\.8\d*\s*\)", "rgb(0,150,57)"),
    (r"#9d6c1c", "#00893a"), (r"#ecdcb8", "#c9f2d6"), (r"#cbb083", "#7ee2a2"),
    (r"#26262b", "#1f2328"), (r"#16161a", "#14171a"), (r"rgba\(\s*22\s*,\s*22\s*,\s*26\s*,", "rgba(20,23,26,"),
    (r"#1a1a1e", "#1b1f23"), (r"#1d1d22", "#1b1f23"), (r"#1f1f24", "#1b1f23"), (r"#2c2c32", "#24282d"),
    (r"#3a3a42", "#3a4047"), (r"#44444d", "#4a5058"), (r"#e8e8ea", "#e8eaed"),
]


def main(www, ziel, sl, quelle):
    css_q = os.path.join(www, "modules/front2/www/css/ui.css")
    app_q = os.path.join(www, "modules/front2/app/app.html")
    for p in (css_q, app_q):
        if not os.path.isfile(p):
            sys.exit(f"Nicht gefunden: {p} – ist das wirklich Repetier-Server 2.x?")
    css = open(css_q, encoding="utf-8").read()
    n = 0
    for a, b in FARBEN:
        css, k = re.subn(a, b, css, flags=re.I)
        n += k
    if n < 100:
        sys.exit(f"Nur {n} Farben gefunden – die Oberfläche hat sich geändert, SL-Look nicht angewendet")
    symbole = os.path.join(quelle, "sl-symbole.css")
    if os.path.isfile(symbole):  # SL-Strich-Symbole statt der Repetier-Symbole
        css += "\n" + open(symbole, encoding="utf-8").read()
    app = open(app_q, encoding="utf-8").read()
    app = re.sub(r"(ui\.css\?v=)([^\"']*)", r"\1\2sl", app, count=1)  # Browser lädt die neue Stildatei sicher neu
    zusatz = ('<script>window.SL_URL=%r;</script><script src="/modules/front2/app/sl-kachel.js?v=1"></script>' % sl.rstrip("/"))
    if "sl-kachel.js" not in app:
        app = app.replace("</body>", zusatz + "\n</body>", 1) if "</body>" in app else app + zusatz
    for pfad, text in ((os.path.join(ziel, "modules/front2/www/css/ui.css"), css),
                       (os.path.join(ziel, "modules/front2/app/app.html"), app)):
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(text)
    shutil.copy(os.path.join(quelle, "sl-kachel.js"), os.path.join(ziel, "modules/front2/app/sl-kachel.js"))
    print(f"SL-Look: {n} Farben getauscht, Kachel eingebunden (SchichtLohn unter {sl})")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
