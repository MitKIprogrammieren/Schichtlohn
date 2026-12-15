"""AnyWatch – Druckhistorie und Statistik.

Beobachtet die info-Reports des Druckers und legt für jeden abgeschlossenen Druck einen Eintrag an.
Gespeichert in ~/.anywatch_prints.json.
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid

PRINTS_PATH = os.path.expanduser("~/.anywatch_prints.json")
MAX_ENTRIES = 3000          # 2.10.7: Verlauf eines entfernten Druckers kommt dazu
GRAMS_PER_MM = 3.14159265 * (1.75 / 2) ** 2 * 1.24 / 1000  # 1,75 mm Filament, Dichte ~1,24 g/cm³

ACTIVE = {"printing", "paused", "pause", "pausing", "resuming", "preheating", "auto_leveling",
          "checking", "downloading", "slicing", "flow_calibrating", "vibrating", "busy"}
RESULT_DE = {"finished": "fertig", "finish": "fertig", "complete": "fertig", "failed": "fehlgeschlagen",
             "stoped": "abgebrochen", "stopped": "abgebrochen", "canceled": "abgebrochen", "cancel": "abgebrochen"}
RESULT_STATE = {"fertig": "finished", "abgebrochen": "stoped", "fehlgeschlagen": "failed"}


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def grams_from_mm(mm):
    mm = _num(mm)
    return round(mm * GRAMS_PER_MM, 1) if mm is not None else None


def _backup_candidates(lst: list) -> list:
    """Nur Wechsel auf gleiches Filament behalten (mögliches Backup) + ob der alte Slot später wieder aktiv wurde."""
    out = []
    for i, x in enumerate(lst):
        if isinstance(x, dict) and x.get("same"):
            out.append(dict(x, back=any(y.get("to") == x.get("from") for y in lst[i + 1:] if isinstance(y, dict)),
                            seen_b=any(x.get("to") in (y.get("from"), y.get("to")) for y in lst[:i] if isinstance(y, dict))))
    return out[-20:]


class PrintHistory:
    def __init__(self, path: str = PRINTS_PATH, persist: bool = True):
        self.path = path
        self.persist = persist
        self.lock = threading.Lock()
        self.entries: list[dict] = []
        self.seen_last: list[str] = []       # Signaturen bereits erfasster last_project-Einträge
        self.active: dict | None = None      # gerade beobachteter Druck
        self._load()

    # ---------------------------------------------------------------- Persistenz
    def _load(self):
        if not self.persist:
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                d = json.load(f)
            self.entries = [e for e in d.get("entries", []) if isinstance(e, dict)]
            for e in self.entries:
                e.setdefault("id", uuid.uuid4().hex[:10])
            self.seen_last = list(d.get("seen_last", []))[-50:]
            self.active = d.get("active") if isinstance(d.get("active"), dict) else None
            self.fixed = list(d.get("fixed") or [])
            if "263" not in self.fixed:
                self._fix_263()
        except (OSError, ValueError):
            pass

    @staticmethod
    def _is_dup(entries: list, i: int) -> bool:
        """last_project-Doppel eines schon über den print-Report erfassten Drucks (Kobra S1 meldet beides)."""
        e = entries[i]
        return bool(e.get("before_anywatch")) and any(
            p.get("filename") == e.get("filename") and not p.get("before_anywatch") for p in entries[max(0, i - 3):i])

    def _fix_263(self):
        """2.6.3: Doppel-Einträge entfernen und Dauer auf die echte Laufzeit begrenzen (S1 meldet bei Abbruch die Schätzung)."""
        keep = [e for i, e in enumerate(self.entries) if not self._is_dup(self.entries, i)]
        for e in keep:
            if e.get("started") and e.get("ended") and e.get("duration_min") is not None:
                wall = max(1, round((e["ended"] - e["started"]) / 60))
                if e["duration_min"] > wall + 1:
                    e["duration_min"] = wall
        self.entries = keep
        self.fixed = getattr(self, "fixed", []) + ["263"]
        self._save()

    def _save(self):
        if not self.persist:
            return
        data = {"entries": self.entries[-MAX_ENTRIES:], "seen_last": self.seen_last[-50:], "active": self.active,
                "fixed": getattr(self, "fixed", [])}
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            pass

    # ---------------------------------------------------------------- Beobachtung
    @staticmethod
    def _sig(p: dict) -> str:
        return f"{p.get('task_id')}|{p.get('filename')}|{p.get('total_layers')}|{p.get('print_time')}"

    def observe_info(self, info: dict) -> dict | None:
        """Mit jedem info-Report aufrufen. Gibt einen neu angelegten Eintrag zurück (oder None)."""
        if not isinstance(info, dict):
            return None
        proj = info.get("project") if isinstance(info.get("project"), dict) else {}
        last = info.get("last_project") if isinstance(info.get("last_project"), dict) else {}
        now = time.time()
        new_entry = None
        with self.lock:
            state = str(proj.get("state") or "").lower()
            busy_like = state.endswith(("heating", "feeding", "leveling", "calibrating", "changing"))
            if proj and (state in ACTIVE or busy_like or not state) and proj.get("filename"):
                pt = _num(proj.get("print_time")) or 0
                if not self.active or self.active.get("filename") != proj.get("filename"):
                    self.active = {"filename": proj.get("filename"), "started": now - pt * 60,
                                   "total_layers": proj.get("total_layers")}
                self.active.update(print_time=pt, supplies_usage=proj.get("supplies_usage"),
                                   progress=proj.get("progress"), curr_layer=proj.get("curr_layer"),
                                   state=state or "printing", seen=now)
            elif proj and state in RESULT_DE and self.active and self.active.get("filename") == proj.get("filename"):
                self.active.update(state=state, supplies_usage=proj.get("supplies_usage") or self.active.get("supplies_usage"),
                                   progress=proj.get("progress"), seen=now)

            # Abschluss über last_project (zuverlässigste Quelle)
            if last.get("filename"):
                sig = self._sig(last)
                if sig not in self.seen_last:
                    observed = bool(self.active and self.active.get("filename") == last.get("filename"))
                    if not observed and any(e.get("filename") == last.get("filename") and e.get("source") == "print"
                                            and now - (e.get("ended") or 0) < 3600 for e in self.entries[-3:]):
                        self.seen_last.append(sig)   # 2.6.3: schon über den print-Report erfasst (S1) – kein Doppel
                        self._save()
                        return None
                    new_entry = self._make_entry(last, self.active if observed else None, now)
                    self.seen_last.append(sig)
                    if observed:
                        self.active = None
                    self.entries.append(new_entry)
                    self._save()
                    return new_entry

            # Fallback: Druck verschwunden, ohne dass last_project aktualisiert wurde
            printer_busy = str(info.get("state") or "").lower() == "busy"
            if self.active and not proj and not printer_busy and now - self.active.get("seen", now) > 90:
                act = dict(self.active)
                if (_num(act.get("progress")) or 0) >= 98 and str(act.get("state", "")).lower() in ACTIVE | {"printing", ""}:
                    act["state"] = "finished"           # Kobra X meldet LAN-Drucke nicht in last_project
                new_entry = self._make_entry({}, act, now)
                new_entry["source"] = "fallback"
                self.entries.append(new_entry)
                self.active = None
                self._save()
                return new_entry
            self._save_throttled(now)
        return None

    _last_save = 0.0

    def observe_print_report(self, data: dict, state: str) -> tuple[dict | None, bool]:
        """type=print-Report (kommt bei LAN-/Bibliotheksdrucken zuverlässig, last_project dagegen nicht).
        Gibt (Eintrag, neu_angelegt) zurück."""
        state = str(state or "").lower()
        if state not in RESULT_DE or not isinstance(data, dict):
            return None, False
        fn = data.get("filename") or ""
        now = time.time()
        with self.lock:
            if self.active and self.active.get("filename") == fn:
                act = dict(self.active)
                act["state"] = state
                if data.get("progress") is not None:
                    act["progress"] = data.get("progress")
                entry = self._make_entry({}, act, now)
                entry["source"] = "print"
                self.entries.append(entry)
                self.active = None
                self._save()
                return entry, True
            # schon per Fallback erfasst? → Ergebnis korrigieren
            for e in reversed(self.entries[-5:]):
                if e.get("filename") == fn and e.get("source") == "fallback" and now - (e.get("ended") or 0) < 6 * 3600:
                    if e.get("state") != state:
                        e["state"] = state
                        e["result"] = RESULT_DE[state]
                        e["progress"] = data.get("progress", e.get("progress"))
                        self._save()
                    return e, False
        return None, False

    def get(self, eid: str):
        with self.lock:
            return next((x for x in self.entries if x.get("id") == eid), None)

    def edit(self, eid: str, result: str | None = None, delete: bool = False):
        with self.lock:
            e = next((x for x in self.entries if x.get("id") == eid), None)
            if not e:
                raise ValueError("Eintrag nicht gefunden")
            if delete:
                self.entries.remove(e)
            elif result in RESULT_STATE:
                e["result"] = result
                e["state"] = RESULT_STATE[result]
                e["edited"] = int(time.time())
            else:
                raise ValueError("Ergebnis unbekannt")
            self._save()

    def note_slot(self, slot):
        """Während eines Drucks: welcher Slot ist gerade aktiv (für die Aufteilung auf Spulen)."""
        if slot is None:
            return
        with self.lock:
            if self.active and str(self.active.get("state", "printing")) in ACTIVE | {"printing"}:
                samples = self.active.setdefault("slot_samples", {})
                samples[str(int(slot))] = samples.get(str(int(slot)), 0) + 1

    def note_swap(self, slot: int, spool_id: str) -> bool:
        """Während eines Drucks wurde die Spule in einem Slot getauscht (z. B. nach „Filament leer“).
        Merken, damit der Verbrauch bis zum Wechsel der alten Spule gebucht wird."""
        with self.lock:
            if not self.active or str(self.active.get("state", "printing")) not in ACTIVE | {"printing", "paused", "pause"}:
                return False
            sw = self.active.setdefault("swaps", [])
            if any(x.get("spool") == spool_id and x.get("slot") == slot for x in sw):
                return False
            sw.append({"slot": int(slot), "spool": spool_id, "t": int(time.time())})
            self._save()
            return True

    def note_slot_switch(self, sw: dict):
        """2.10.9: aktiver Slot hat während des Drucks gewechselt (Farbwechsel oder Filament-Backup) – Auswertung beim Druckende."""
        with self.lock:
            if not self.active or str(self.active.get("state", "printing")) not in ACTIVE | {"printing", "paused", "pause"}:
                return
            lst = self.active.setdefault("slot_switches", [])
            lst.append(sw)
            del lst[:-200]                     # Mehrfarbdrucke wechseln oft – nur die letzten behalten
            self._save_throttled(time.time()) if len(lst) > 5 else self._save()

    def note_runout(self, slot):
        with self.lock:
            if self.active and slot is not None:
                r = self.active.setdefault("runout_slots", [])
                if int(slot) not in r:
                    r.append(int(slot))
                    self._save()

    def add_external(self, entry: dict):
        """2.10.15: Druck eines anderen Druckers (z. B. Bambu X2D, gelesen) – trägt „printer“, zählt nicht in die Gerätezähler."""
        with self.lock:
            self.entries.append(entry)
            self.entries.sort(key=lambda e: e.get("ended") or e.get("started") or 0)
            self._save()

    def update_entry(self, entry: dict, **fields):
        with self.lock:
            entry.update(fields)
            self._save()

    def _save_throttled(self, now):
        if now - self._last_save > 60:
            self._last_save = now
            self._save()

    def _make_entry(self, last: dict, active: dict | None, now: float) -> dict:
        src = last or active or {}
        state = str(last.get("state") or (active or {}).get("state") or "").lower()
        if state in ACTIVE:
            state = "stopped"
        pt = _num(last.get("print_time")) if last else None
        if pt is None and active:
            pt = _num(active.get("print_time"))
        if active and active.get("started"):
            wall = max(0.0, (now - active["started"]) / 60)
            if pt is None or (pt < 1 and wall > 2):      # Drucker meldet bei LAN-Drucken oft 0 → echte Zeit nehmen
                pt = wall
            elif pt > wall + 1:                           # 2.6.3: S1 meldet bei Abbruch die geschätzte Gesamtzeit
                pt = wall
        mm = last.get("supplies_usage") if last else None
        if not _num(mm) and active and _num(active.get("supplies_usage")):
            mm = active.get("supplies_usage")         # Drucker meldete am Ende 0 (z. B. nach Temperaturänderung)
        return {
            "id": uuid.uuid4().hex[:10],
            "filename": src.get("filename") or "",
            "result": RESULT_DE.get(state, state or "unbekannt"),
            "state": state,
            "started": round(active["started"]) if active and active.get("started") else None,
            "ended": round(now) if active else None,
            "before_anywatch": active is None,
            "duration_min": round(pt) if pt is not None else None,
            "filament_mm": round(_num(mm)) if _num(mm) is not None else None,
            "grams": grams_from_mm(mm),
            "layers": src.get("total_layers"),
            "progress": src.get("progress"),
            "slot_samples": dict((active or {}).get("slot_samples") or {}),
            "swaps": list((active or {}).get("swaps") or []),
            "runout_slots": list((active or {}).get("runout_slots") or []),
            "slot_switches": _backup_candidates((active or {}).get("slot_switches") or []),
        }

    # ---------------------------------------------------------------- Auswertung
    def summary(self, price_per_kg: float | None = None, limit: int = 30) -> dict:
        with self.lock:
            entries = list(self.entries)
        total_min = sum(e.get("duration_min") or 0 for e in entries)
        total_g = sum(e.get("grams") or 0 for e in entries)

        def cost(e):
            if e.get("spool_cost") is not None:
                return e["spool_cost"]
            return (e.get("grams") or 0) / 1000 * price_per_kg if price_per_kg else None
        done = [e for e in entries if e.get("result") == "fertig"]
        month = time.strftime("%Y-%m")
        month_entries = [e for e in entries if e.get("ended") and time.strftime("%Y-%m", time.localtime(e["ended"])) == month]
        month_g = sum(e.get("grams") or 0 for e in month_entries)
        out = {
            "count": len(entries), "finished": len(done),
            "success_rate": round(100 * len(done) / len(entries)) if entries else None,
            "hours": round(total_min / 60, 1), "kg": round(total_g / 1000, 2),
            "month_count": len(month_entries), "month_g": round(month_g),
            "price_per_kg": price_per_kg,
            "cost_total": round(sum(cost(e) or 0 for e in entries), 2) if (price_per_kg or any(e.get("spool_cost") is not None for e in entries)) else None,
            "cost_month": round(sum(cost(e) or 0 for e in month_entries), 2) if (price_per_kg or any(e.get("spool_cost") is not None for e in month_entries)) else None,
            "recent": [],
        }
        for e in reversed(entries[-limit:]):
            r = dict(e)
            if e.get("spool_cost") is not None:
                r["cost"] = e["spool_cost"]
            elif price_per_kg and e.get("grams") is not None:
                r["cost"] = round(e["grams"] / 1000 * price_per_kg, 2)
            out["recent"].append(r)
        return out

    def clear(self):
        with self.lock:
            self.entries = []
            self._save()
