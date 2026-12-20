"""Werke-Erweiterung: ModelBrowser-Werkzeuge für Claude.

Ruft die Schnittstelle /api/claude des ModelBrowsers auf (http://192.168.1.43:8091, änderbar über MODELBROWSER).
Der ModelBrowser lässt sie nur von Werke aus zu (CLAUDE_IPS).
"""
import json
import os
import urllib.error
import urllib.request

MB = os.environ.get("MODELBROWSER", "http://192.168.1.43:8091").rstrip("/")


def mb(werkzeug, **a):
    a = {k: v for k, v in a.items() if v not in (None, "")}
    a["w"] = werkzeug
    req = urllib.request.Request(MB + "/api/claude", data=json.dumps(a).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            text = json.loads(e.read()).get("text")
        except Exception:
            text = ""
        raise RuntimeError(f"ModelBrowser {e.code}: {text or e.reason}")
    except OSError as e:
        raise RuntimeError(f"ModelBrowser nicht erreichbar ({MB}): {e}")


def erweitern(sw):
    S = {"type": "string"}
    P = {"type": "string", "description": "Plattform/Sammlung, z. B. „Matmire Makes“, „Telegram“, „MakerWorld“"}
    M = {"type": "string", "description": "Ordnername des Modells (aus mb_modelle)"}
    neu = [
        ("mb_uebersicht", "ModelBrowser: Plattformen mit Modellanzahl, Stand des NAS-Verzeichnisses und laufende Aufträge.",
         {}, [], True, lambda a: mb("uebersicht")),
        ("mb_modelle", "ModelBrowser: Modelle suchen (alle Wörter im Namen/Titel). Leerer Text + Plattform = alle Modelle der Plattform.",
         {"text": S, "plattform": P}, [], True, lambda a: mb("modelle", text=a.get("text"), plattform=a.get("plattform"))),
        ("mb_modell", "ModelBrowser: ein Modell mit info.json, Dateien, Bildern und Versionen.",
         {"plattform": P, "modell": M}, ["plattform", "modell"], True, lambda a: mb("modell", plattform=a["plattform"], modell=a["modell"])),
        ("mb_nas_suchen", "ModelBrowser: Dateien auf der NAS suchen (Name oder Ordner, z. B. Download-Ordner von JDownloader).",
         {"text": S, "genau": {"type": "boolean"}}, ["text"], True, lambda a: mb("nas_suchen", text=a["text"], genau=a.get("genau"))),
        ("mb_nas_ordner", "ModelBrowser: Inhalt eines NAS-Ordners (Pfad relativ zu /suche, z. B. „DsCLoud-Downloads“ oder „DsCLoud-Downloads/Unterordner“; leer = Freigaben).",
         {"pfad": S}, [], True, lambda a: mb("nas_ordner", pfad=a.get("pfad") or ".")),
        ("mb_nas_kopieren", "ModelBrowser: eine NAS-Datei in ein Modell kopieren (Original bleibt liegen). Quelle = Pfad aus mb_nas_suchen/mb_nas_ordner.",
         {"quelle": S, "plattform": P, "modell": M}, ["quelle", "plattform", "modell"], False,
         lambda a: mb("nas_kopieren", quelle=a["quelle"], plattform=a["plattform"], modell=a["modell"])),
        ("mb_cults_abgleich", "ModelBrowser: Ergebnis des Abgleichs mit den Cults-Dateilisten je Modell (Status, fehlende Dateien, andere Version, erwartete ZIP und Inhalt).",
         {"text": S, "plattform": P}, [], True, lambda a: mb("cults_abgleich", text=a.get("text"), plattform=a.get("plattform"))),
        ("mb_zusammenlegen", "ModelBrowser: ein Modell in ein anderes legen, auch über Plattformen hinweg (Dateien, Bilder, NAS-Verknüpfungen, Seite); das leere kommt in den Papierkorb. Mit neu_plattform/neu_modell das Ergebnis gleich verschieben/umbenennen.",
         {"von_plattform": P, "von_modell": M, "ziel_plattform": P, "ziel_modell": M, "neu_plattform": S, "neu_modell": S},
         ["von_plattform", "von_modell", "ziel_plattform", "ziel_modell"], False,
         lambda a: mb("zusammenlegen", **{k: a.get(k) for k in ("von_plattform", "von_modell", "ziel_plattform", "ziel_modell", "neu_plattform", "neu_modell")})),
        ("mb_befehl", "ModelBrowser: weitere Befehle der Claude-Schnittstelle direkt aufrufen – z. B. zip_inhalt {plattform, modell, datei | nas_pfad}, ausgepackt_entfernen {plattform, modell}, datei_weg {plattform, modell, datei} (in den Papierkorb).",
         {"befehl": S, "werte": {"type": "object", "description": "Werte für den Befehl"}}, ["befehl"], False,
         lambda a: mb(a["befehl"], **(a.get("werte") or {}))),
        ("mb_protokoll", "ModelBrowser: letzte Protokollzeilen, optional gefiltert (Text kommt in der Zeile vor).",
         {"suche": S, "zeilen": {"type": "integer"}}, [], True, lambda a: mb("protokoll", suche=a.get("suche"), zeilen=a.get("zeilen"))),
        ("mb_aktion", "ModelBrowser: Hintergrund-Aktion anstoßen – nas_einlesen, downloads_zuordnen, designer_abgleich, telegram_fehlende, cults_dateien (Dateilisten der Cults-Seiten abgleichen).",
         {"aktion": {"type": "string", "enum": ["nas_einlesen", "downloads_zuordnen", "designer_abgleich", "telegram_fehlende", "cults_dateien"]}},
         ["aktion"], False, lambda a: mb("aktion", aktion=a["aktion"])),
    ]
    sw.WERKZEUGE.extend(neu)
    sw.W_NACH_NAME.update({w[0]: w for w in neu})
    return len(neu)
