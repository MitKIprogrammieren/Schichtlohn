"""Abgebrochene Drucke (für den Selbsttest): Ein Druck, der nie über die Vorbereitung hinauskommt, bucht 0 g –
auch wenn vom letzten Druck noch 100 % im Zustand stehen. Ein halber Druck bucht anteilig, ein fertiger voll."""
import sys
sys.path.insert(0, sys.argv[1])
import drucker as dm


class W:
    def cloud(self): return {}
    def zustaende(self, dr, z): pass
    def log(self, t): pass


def lauf(meldungen):
    dr = dm.Drucker({"serial": "S1", "modell": "H2C"}, W())
    erg = []
    dr._abschluss = lambda a, st, anteil, p: erg.append((st, anteil))
    dm.threading.Thread = lambda target, args=(), daemon=None: type("T", (), {"start": lambda s: target(*args)})()
    for m in meldungen:
        dr.verarbeiten({"print": m})
    return erg


alt = [{"gcode_state": "RUNNING", "subtask_name": "Alt", "mc_percent": 50, "layer_num": 20},
       {"gcode_state": "FINISH", "mc_percent": 100, "layer_num": 40}]
# 1) neuer Druck bleibt in der Vorbereitung hängen, Drucker meldet keinen Fortschritt, Abbruch über IDLE/FINISH/FAILED
haengt = alt + [{"gcode_state": "PREPARE", "subtask_name": "Neu"}, {"gcode_state": "RUNNING"}, {"gcode_state": "FINISH"}]
a = lauf(haengt)[-1]
haengt2 = alt + [{"gcode_state": "PREPARE", "subtask_name": "Neu", "mc_percent": 0, "layer_num": 0}, {"gcode_state": "FAILED"}]
b = lauf(haengt2)[-1]
c = lauf([{"gcode_state": "RUNNING", "subtask_name": "X", "mc_percent": 40, "layer_num": 9}, {"gcode_state": "FAILED"}])[-1]
d = lauf([{"gcode_state": "RUNNING", "subtask_name": "X", "mc_percent": 99, "layer_num": 90},
          {"gcode_state": "FINISH", "mc_percent": 100}])[-1]
ok = a[1] == 0 and b[1] == 0 and abs(c[1] - 0.4) < 1e-9 and d == ("FINISH", 1.0)
print(a, b, c, d, ok)
