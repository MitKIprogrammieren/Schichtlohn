"""Schichtfotos (für den Selbsttest): Kamera fällt kurz aus → dieselbe Schicht wird nachgeholt; hängt die Schichtnummer, gibt es Bilder nach Zeit."""
import sys, os, time, tempfile, glob
sys.path.insert(0, sys.argv[1])
import schichtfotos as sf
sf.OHNE_SCHICHT, sf.NOCHMAL = 0.3, 0.1
class K:
    fehler = ""
    def __init__(s): s.n = 0; s.anfrage = 0
    def holen(s, warten=0, max_alter=0):
        s.n += 1
        return None if s.n in (2, 3) else b"\xff\xd8" + b"x" * 600 + b"\xff\xd9"
class D: serial = "S1"; p = {}
k, d, meld = K(), D(), []
tmp = tempfile.mkdtemp()
f = sf.Schichtfotos(tmp, lambda dr: k, lambda dr: "h2s", log=lambda t: None, fehler=meld.append)
def tick(layer, st="RUNNING"):
    d.p = {"gcode_state": st, "layer_num": layer, "subtask_name": "Test", "total_layer_num": 10}
    f.pruefen(d); time.sleep(0.05)
    while any(l["beschaeftigt"] for l in f.lauf.values()): time.sleep(0.01)
tick(1); tick(2); time.sleep(0.15); tick(2); time.sleep(0.15); tick(2); tick(3)   # Schicht 2: zwei Fehlversuche, dann klappt es
for _ in range(7):  # Schichtnummer hängt bei 3 → Bilder nach Zeit
    time.sleep(0.35); tick(3)
ordner = glob.glob(os.path.join(tmp, "h2s", "*"))[0]
n = len(glob.glob(os.path.join(ordner, "schicht_*.jpg")))
ok = os.path.exists(os.path.join(ordner, "schicht_0002.jpg")) and n >= 8 and any("keine neue Schicht" in m for m in meld)
print(n, meld, ok)
