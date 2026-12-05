"""Bambu-Profile (aus Bambu Studio oder OrcaSlicer) lesen und für die Kommandozeile auflösen.

Beide Slicer legen ihre Systemprofile gleich ab: resources/profiles/BBL/{machine,process,filament}/*.json.
Ein Profil erbt über "inherits" von einem Elternprofil und holt über "include" Vorlagen dazu (z. B. das
Start-G-Code). Die Kommandozeile löst das nicht selbst auf – sie braucht ein vollständiges Profil.
"""
import json
import os
import threading

META = {"inherits", "include", "instantiation", "setting_id", "base_id", "is_custom_defined", "renamed_from"}


class Bibliothek:
    def __init__(self, ordner: str):
        self.ordner = ordner  # .../profiles/BBL
        self.index = {}       # Name -> (Typ, Pfad)
        self.cache = {}
        self.sperre = threading.Lock()
        for typ in ("machine", "process", "filament"):
            d = os.path.join(ordner, typ)
            if not os.path.isdir(d):
                continue
            for wurzel, _, dateien in os.walk(d):
                for f in dateien:
                    if not f.endswith(".json"):
                        continue
                    p = os.path.join(wurzel, f)
                    try:
                        with open(p, encoding="utf-8") as fh:
                            name = json.load(fh).get("name") or f[:-5]
                    except (OSError, ValueError):
                        continue
                    self.index[name] = (typ, p)

    def roh(self, name: str) -> dict:
        typ, p = self.index[name]
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        d.setdefault("type", typ)
        return d

    def aufloesen(self, name: str, _tiefe=0) -> dict:
        """Vollständiges Profil: Eltern zuerst, dann Vorlagen, dann eigene Werte."""
        if _tiefe > 30:
            raise ValueError(f"Profilkette zu tief bei {name}")
        with self.sperre:
            if name in self.cache:
                return dict(self.cache[name])
        d = self.roh(name)
        cfg = {}
        eltern = d.get("inherits")
        if eltern:
            if eltern not in self.index:
                raise KeyError(f"Elternprofil fehlt: {eltern}")
            cfg.update(self.aufloesen(eltern, _tiefe + 1))
        for inc in d.get("include") or []:
            if inc in self.index:
                cfg.update({k: v for k, v in self.roh(inc).items() if k not in META and k not in ("name", "type", "from")})
        cfg.update({k: v for k, v in d.items() if k not in META})
        cfg["name"] = d.get("name", name)
        cfg["type"] = d.get("type")
        with self.sperre:
            self.cache[name] = cfg
        return dict(cfg)

    def fuer_cli(self, name: str, aenderungen: dict | None = None) -> dict:
        cfg = self.aufloesen(name)
        cfg.update(aenderungen or {})
        # Immer als vollständiges Systemprofil übergeben: bei "User" will die Kommandozeile das Elternprofil
        # selbst nachladen und findet es im entpackten Programm nicht (Fehler -5).
        cfg["from"] = "system"
        cfg.pop("compatible_printers_condition", None)
        cfg.pop("compatible_prints_condition", None)
        return cfg

    def _sichtbar(self, name):
        try:
            return str(self.roh(name).get("instantiation", "true")).lower() == "true"
        except (KeyError, OSError, ValueError):
            return False

    def maschinen(self, modell: str | None = None) -> list[str]:
        """Instanziierbare Druckerprofile, optional nur für ein Modell (z. B. „H2S“)."""
        aus = []
        for n, (t, _) in self.index.items():
            if t != "machine" or not self._sichtbar(n):
                continue
            if modell and not n.startswith(f"Bambu Lab {modell} "):
                continue
            aus.append(n)
        return sorted(aus)

    def passend(self, typ: str, maschine: str) -> list[str]:
        """Prozess- bzw. Filamentprofile, die zum Druckerprofil passen."""
        aus = []
        for n, (t, _) in self.index.items():
            if t != typ or not self._sichtbar(n):
                continue
            kp = self.aufloesen(n).get("compatible_printers") or []
            if maschine in kp:
                aus.append(n)
        return sorted(aus)
