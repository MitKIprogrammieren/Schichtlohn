"""ModelBrowser – Archiv für 3D-Druckmodelle (Proxmox-NUC).

Ablage: /daten/<Plattform>/<Modell>/ mit seite.html (SingleFile), Bilder/, Daten/, info.json.
Link-Import: single-file-cli mit Chromium speichert die Seite, Bilder werden aus der Seite gezogen.
"""
import base64, hashlib, hmac, json, os, re, secrets, shutil, subprocess, tempfile, threading, time, urllib.error, urllib.parse, urllib.request, uuid, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8091"))
DATEN = os.environ.get("DATEN", "/daten")
HTML = os.environ.get("HTML", "/srv/index.html")
CHROME = os.environ.get("CHROME", "/usr/bin/chromium-browser")
SL_URL = os.environ.get("SL_URL", "http://192.168.1.30:8093").rstrip("/")
SCHNITTWERK = os.environ.get("SCHNITTWERK", "http://192.168.1.43:8062").rstrip("/")
MELDEWERK_URL = os.environ.get("MELDEWERK_URL", "").rstrip("/")
MELDEWERK_SCHLUESSEL = os.environ.get("MELDEWERK_SCHLUESSEL", "")
MAX_UPLOAD = 2 * 1024 ** 3
AUFTRAEGE = {}
SPERRE = threading.Lock()
TYPEN = {".html": "text/html; charset=utf-8", ".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".png": "image/png", ".gif": "image/gif", ".svg": "image/svg+xml", ".pdf": "application/pdf",
         ".json": "application/json", ".txt": "text/plain; charset=utf-8", ".stl": "model/stl",
         ".3mf": "model/3mf", ".step": "model/step", ".stp": "model/step"}
PLATTFORMEN = {"zou3d": "ZOU3D", "makerworld": "MakerWorld", "printables": "Printables", "cults3d": "Cults 3D", "youmagine": "YouMagine",
               "3dsets": "3D Sets", "stlflix": "STLFLIX", "thingiverse": "Thingiverse", "thangs": "Thangs", "myminifactory": "MyMiniFactory"}
UA = "ModelBrowser/1.1 (privates Modellarchiv)"
ERLAUBT = {"p", "br", "h1", "h2", "h3", "h4", "h5", "ul", "ol", "li", "b", "strong", "i", "em", "u", "a", "img",
           "blockquote", "code", "pre", "hr", "table", "thead", "tbody", "tr", "td", "th", "span", "div", "figure", "figcaption"}
LEER = {"br", "hr", "img"}
COOKIE_WEG = (b'<style>#onetrust-consent-sdk,#onetrust-banner-sdk,.onetrust-pc-dark-filter,#CybotCookiebotDialog,'
              b'#CybotCookiebotDialogBodyUnderlay,.cky-consent-container,.cky-overlay,#usercentrics-root,#didomi-host,'
              b'.qc-cmp2-container,.fc-consent-root,#cookiescript_injected,[id*="cookie-banner" i],[class*="cookie-banner" i],'
              b'[class*="CookieBanner"],[class*="cookieConsent" i],[id*="cookieConsent" i],[class*="cookie-consent" i],'
              b'[id*="cookie-consent" i],[class*="consent-banner" i]{display:none!important}'
              b'html,body{overflow:auto!important}</style>')
COOKIE_SKRIPT = ('<script nonce="mbcookie">addEventListener("DOMContentLoaded",function(){'
                 'document.querySelectorAll("div,section,aside,footer,dialog").forEach(function(e){try{'
                 'var s=getComputedStyle(e);if((s.position=="fixed"||s.position=="sticky")&&/cookie/i.test(e.textContent.slice(0,600))'
                 '&&e.textContent.length<3000)e.remove()}catch(x){}});'
                 'document.querySelectorAll("[class*=mask],[class*=overlay],[class*=backdrop]").forEach(function(e){try{'
                 'var s=getComputedStyle(e);if(s.position=="fixed"&&!e.textContent.trim())e.remove()}catch(x){}})});</script>')


def sauber(name):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", str(name or "")).strip().strip(".")
    name = re.sub(r"\s+", " ", name)[:120]
    return name or "Ohne Namen"


def pfad(*teile):
    p = os.path.realpath(os.path.join(DATEN, *[sauber(t) for t in teile]))
    if not p.startswith(os.path.realpath(DATEN) + os.sep):
        raise ValueError("ungültiger Pfad")
    return p


def dateien(ordner):
    try:
        return sorted([{"name": n, "groesse": os.path.getsize(os.path.join(ordner, n)),
                        "zeit": int(os.path.getmtime(os.path.join(ordner, n)))}
                       for n in os.listdir(ordner) if os.path.isfile(os.path.join(ordner, n)) and not n.startswith(".")],
                      key=lambda d: d["name"].lower())
    except OSError:
        return []


def info_lesen(ordner):
    try:
        with open(os.path.join(ordner, "info.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def info_schreiben(ordner, **werte):
    BAUM_ZWISCHEN["veraltet"] = True
    i = info_lesen(ordner)
    i.update({k: v for k, v in werte.items() if v})
    with open(os.path.join(ordner, "info.json"), "w", encoding="utf-8") as f:
        json.dump(i, f, ensure_ascii=False, indent=1)


def info_setzen(ordner, **werte):
    """Wie info_schreiben, aber leere Werte zählen auch (None entfernt den Schlüssel)."""
    BAUM_ZWISCHEN["veraltet"] = True
    i = info_lesen(ordner)
    for k, v in werte.items():
        if v is None:
            i.pop(k, None)
        else:
            i[k] = v
    with open(os.path.join(ordner, "info.json"), "w", encoding="utf-8") as f:
        json.dump(i, f, ensure_ascii=False, indent=1)


def suchtext(i):
    import html as h
    teile = [i.get("titel", ""), i.get("autor", ""), " ".join(i.get("tags") or []), i.get("notiz", ""), i.get("filament", ""),
             " ".join(i.get("sammlungen") or []), " ".join((e.get("notiz") or "") + " " + (e.get("filament") or "") for e in i.get("tagebuch") or []),
             " ".join(e.get("name", "") for e in i.get("nas") or []),
             re.sub(r"<[^>]+>", " ", h.unescape(i.get("beschreibung", "")))[:1500]]
    return re.sub(r"\s+", " ", " ".join(teile)).lower()


# Die Übersicht liest jeden Modellordner von der DsCLoud – das dauert über das Netz einige Sekunden.
# Darum wird sie zwischengespeichert, im Hintergrund frisch gehalten und nach jeder Änderung neu gebaut.
BAUM_ZWISCHEN = {"daten": None, "zeit": 0, "veraltet": True}
BAUM_SPERRE = threading.Lock()


def baum():
    z = BAUM_ZWISCHEN
    if z["daten"] is not None and not z["veraltet"] and time.time() - z["zeit"] < 600:
        return z["daten"]
    # Läuft gerade schon ein Neuaufbau, sofort den letzten Stand liefern statt zu warten (NAS kann langsam sein)
    if z["daten"] is not None and not BAUM_SPERRE.acquire(blocking=False):
        return z["daten"]
    if z["daten"] is not None:
        BAUM_SPERRE.release()
    with BAUM_SPERRE:
        if z["daten"] is not None and not z["veraltet"] and time.time() - z["zeit"] < 600:
            return z["daten"]
        z["veraltet"] = False
        z["daten"] = baum_lesen()
        z["zeit"] = time.time()
        return z["daten"]


KLEIN_ORDNER = os.path.join(DATEN, ".klein")


def klein_bild(f, breite=480):
    """Verkleinerte Vorschau für Listen und Kacheln (Fotos von Cults & Co. sind oft über 1 MB groß)."""
    try:
        st = os.stat(f)
        if st.st_size < 120 * 1024:
            return None
        k = os.path.join(KLEIN_ORDNER, hashlib.sha1(f"{f}|{st.st_mtime}|{breite}".encode()).hexdigest() + ".jpg")
        if os.path.exists(k):
            return k
        from PIL import Image
        os.makedirs(KLEIN_ORDNER, exist_ok=True)
        with Image.open(f) as b:
            b.thumbnail((breite, breite))
            b.convert("RGB").save(k + ".tmp", "JPEG", quality=80, optimize=True)
        os.replace(k + ".tmp", k)
        return k
    except Exception as ex:
        print("Vorschau klein:", f, ex, flush=True)
        return None


def baum_frisch_halten():
    while True:
        try:
            BAUM_ZWISCHEN["veraltet"] = True
            baum()
        except Exception as e:
            print("Übersicht:", e, flush=True)
        time.sleep(45)


def baum_lesen():
    erg = []
    os.makedirs(DATEN, exist_ok=True)
    for p in sorted(os.listdir(DATEN), key=str.lower):
        pp = os.path.join(DATEN, p)
        if not os.path.isdir(pp) or p.startswith((".", "@", "#")):
            continue
        modelle = []
        for m in sorted(os.listdir(pp), key=str.lower):
            mp = os.path.join(pp, m)
            if not os.path.isdir(mp) or m.startswith((".", "@", "#")):
                continue
            bilder = dateien(os.path.join(mp, "Bilder"))
            daten_liste = dateien(os.path.join(mp, "Daten"))
            i = info_lesen(mp)
            eigene = [b for b in bilder if b["name"].startswith("eigen_")]
            titelbild = (eigene[0] if i.get("status") == "gedruckt" and eigene else (bilder[0] if bilder else {})).get("name", "")
            modelle.append({"name": m, "anzeige": anzeige_titel(m, p) if p in DESIGNER_CULTS else "", "bilder": len(bilder), "dateien": len(daten_liste) + len(i.get("nas") or []),
                            "sammlungen": i.get("sammlungen") or [], "drucke": len(i.get("tagebuch") or []),
                            "titelbild": titelbild, "seite": os.path.exists(os.path.join(mp, "seite.html")),
                            "zeit": int(os.path.getmtime(mp)), "url": i.get("url", ""), "status": i.get("status", ""),
                            "bewertung": i.get("bewertung", 0), "update": bool(i.get("update") or i.get("eigene_veraltet")),
                            "ab": (i.get("cults_abgleich") or {}).get("anzeige", ""), "abv": {k: (i.get("cults_abgleich") or {}).get(k, "")
                                                                                         for k in ("soll", "ist")} if i.get("cults_abgleich") else None,
                            "abf": len((i.get("cults_abgleich") or {}).get("fehlt") or []),
                            "such": suchtext(i) + " " + " ".join(d["name"] for d in daten_liste).lower()})
        erg.append({"name": p, "modelle": modelle})
    return erg


def modell(p, m):
    o = pfad(p, m)
    if not os.path.isdir(o):
        return None
    if sauber(p) == "Telegram" and not info_lesen(o).get("zip_geprueft") and \
            any(d["name"].lower().endswith(".zip") for d in dateien(os.path.join(o, "Daten"))):
        try:
            tg_vorschau_bild(o)
        except Exception as ex:
            print("Telegram-Bilder:", ex, flush=True)
    return {"plattform": sauber(p), "name": sauber(m), "info": info_lesen(o),
            "seite": os.path.exists(os.path.join(o, "seite.html")),
            "bilder": dateien(os.path.join(o, "Bilder")), "dateien": dateien(os.path.join(o, "Daten")),
            "versionen": versionen(o), "stepinfo": step_info(o)}


def versionen(o):
    v = os.path.join(o, "Versionen")
    try:
        namen = sorted((n for n in os.listdir(v) if os.path.isdir(os.path.join(v, n)) and not n.startswith(".")), reverse=True)
    except OSError:
        return []
    return [{"name": n, "dateien": dateien(os.path.join(v, n, "Daten"))} for n in namen]


# ------------------------------------------------------------------ Auf NAS suchen
# Unter /suche sind die NAS-Freigaben nur lesend eingebunden (ein Ordner je Freigabe, z. B. „DS1819-Cloud“).
SUCHE_LOKAL = os.environ.get("SUCHE_LOKAL", "/suche")
SUCH_ENDUNGEN = (".zip", ".rar", ".7z", ".stl", ".3mf", ".step", ".stp", ".obj")
SUCH_WEG = {"@eaDir", "#snapshot", ".papierkorb", ".alt-3dmodelle", ".tmp", "node_modules", ".git", "ModelBrowser"}
SUCH_FUELL = {"with", "and", "the", "for", "version", "versions", "included", "mit", "und", "xl", "xxl", "cut", "flexi", "factory"}
SUCH_INDEX = {"zeit": 0, "liste": [], "pfade": set(), "namen": {}, "ordner": set(), "laeuft": False, "fehler": ""}
SUCH_SPERRE = threading.Lock()


def such_wort(t):
    return re.sub(r"[^a-z0-9äöüß]+", " ", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t or "").lower()).strip()


def such_index_bauen():
    try:
        liste = []
        for w in sorted(os.listdir(SUCHE_LOKAL)):
            for d, ds, fs in os.walk(os.path.join(SUCHE_LOKAL, w)):
                ds[:] = [x for x in ds if x not in SUCH_WEG]
                for f in fs:
                    if f.startswith("._") or not f.lower().endswith(SUCH_ENDUNGEN):
                        continue
                    voll = os.path.join(d, f)
                    rel = os.path.relpath(d, SUCHE_LOKAL)
                    liste.append((voll, f, such_wort(f), such_wort(rel), such_wort(os.path.basename(d)), "#recycle" in voll))
        namen, ordner = {}, set()
        for voll, f, *_ in liste:
            namen.setdefault(f.lower(), []).append(voll)
            ordner.update(such_wort(t) for t in os.path.relpath(os.path.dirname(voll), SUCHE_LOKAL).split(os.sep)[1:])
        SUCH_INDEX.update(liste=liste, pfade={x[0] for x in liste}, namen=namen, ordner=ordner, zeit=time.time(), fehler="")
        print(f"NAS-Suche: {len(liste)} Dateien im Verzeichnis", flush=True)
        speicher_melden("NAS-Verzeichnis")
        threading.Thread(target=downloads_zuordnen, daemon=True, name="downloads").start()
    except OSError as e:
        SUCH_INDEX.update(fehler="NAS nicht lesbar: " + str(e), zeit=time.time())
    finally:
        SUCH_INDEX["laeuft"] = False


def such_ort(voll):
    t = os.path.relpath(os.path.dirname(voll), SUCHE_LOKAL).split(os.sep)
    ort = [t[0].split("-")[0]]
    if "#recycle" in t:
        ort.append("Papierkorb")
    if len(t) > 1 and t[-1] != "#recycle":
        ort.append(t[-1])
    elif "-" in t[0]:
        ort.append(t[0].split("-", 1)[1])
    return " · ".join(ort)


def such_pfad(p):
    """Echter Pfad unterhalb der eingebundenen NAS-Freigaben, sonst ValueError."""
    wurzel = os.path.realpath(SUCHE_LOKAL)
    voll = os.path.realpath(os.path.join(wurzel, str(p or "")))
    teile = os.path.relpath(voll, wurzel).split(os.sep)
    if voll != wurzel and not voll.startswith(wurzel + os.sep) or any(t in SUCH_WEG for t in teile):
        raise ValueError("ungültiger Pfad")
    return voll


def such_anstossen():
    """NAS-Verzeichnis im Hintergrund neu lesen, wenn es älter als eine Stunde ist."""
    with SUCH_SPERRE:
        if time.time() - SUCH_INDEX["zeit"] > 3600 and not SUCH_INDEX["laeuft"]:
            SUCH_INDEX["laeuft"] = True
            threading.Thread(target=such_index_bauen, daemon=True).start()


def auf_nas(name, groesse):
    """NAS-Dateien mit gleichem Namen und gleicher Größe, Papierkorb zuletzt."""
    erg = []
    for voll in sorted(SUCH_INDEX["namen"].get(name.lower(), []), key=lambda x: "#recycle" in x):
        try:
            if os.path.getsize(voll) == groesse:
                erg.append(voll)
        except OSError:
            pass
    return erg


def dbx_pruefsumme(datei):
    """Dropbox content_hash: SHA-256 über die SHA-256-Summen der 4-MB-Blöcke."""
    h = hashlib.sha256()
    with open(datei, "rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(hashlib.sha256(block).digest())
    return h.hexdigest()


def such_datei_ok(p):
    try:
        return isinstance(p, str) and p.lower().endswith(SUCH_ENDUNGEN) and os.path.isfile(such_pfad(p))
    except (ValueError, OSError):
        return False


def nas_ordner(rel):
    """Ordner und 3D-Dateien einer NAS-Freigabe zum Durchblättern."""
    voll, ordner, fs = such_pfad(rel), [], []
    with os.scandir(voll) as it:
        for e in it:
            if e.name.startswith((".", "@")) or e.name in SUCH_WEG:
                continue
            try:
                if e.is_dir(follow_symlinks=False):
                    ordner.append(e.name)
                elif e.name.lower().endswith(SUCH_ENDUNGEN) and e.is_file(follow_symlinks=False):
                    fs.append({"pfad": e.path, "name": e.name, "groesse": e.stat().st_size})
            except OSError:
                continue
    return {"ordner": sorted(ordner, key=lambda n: (n == "#recycle", n.lower())), "dateien": sorted(fs, key=lambda f: f["name"].lower())[:1500]}


def nas_suche(q, plattform="", genau=False):
    """Dateien, in deren Name (oder Ordner) alle Suchwörter vorkommen. Das Verzeichnis wird im Hintergrund gelesen."""
    such_anstossen()
    if SUCH_INDEX["laeuft"] and not SUCH_INDEX["liste"]:
        return {"laeuft": True, "treffer": []}
    if SUCH_INDEX["fehler"]:
        return {"laeuft": False, "text": SUCH_INDEX["fehler"], "treffer": []}
    alle = such_wort(q).split()
    w = alle if genau else [x for x in alle if x not in SUCH_FUELL] or alle
    if not w or len("".join(w)) < 2:
        return {"laeuft": False, "treffer": []}
    pw = such_wort(plattform).replace(" ", "")
    gefunden = []
    for voll, f, fw, dw, ordner, rec in SUCH_INDEX["liste"]:
        if not all(x in fw or x in ordner for x in w):
            continue
        punkte = 4 * (bool(pw) and pw in (dw + fw).replace(" ", "")) + 3 * all(x in fw for x in w) - rec - 0.1 * len(fw.split())
        gefunden.append((-punkte, rec, f.lower(), voll))
    gefunden.sort()
    erg, da = [], set()
    for _, rec, f, voll in gefunden:
        try:
            g = os.path.getsize(voll)
        except OSError:
            continue
        if (f, g) in da:
            continue
        da.add((f, g))
        erg.append({"pfad": voll, "name": os.path.basename(voll), "groesse": g, "ort": such_ort(voll)})
        if len(erg) >= (200 if genau else 60):
            break
    return {"laeuft": False, "treffer": erg}


# ------------------------------------------------------------------ Dropbox-Freigaben
# Geteilte Ordner über die offizielle Dropbox-Schnittstelle (eigene App des Nutzers, PKCE – ohne App-Geheimnis).
# Pfade: „dbx:<Name>:/Ordner/Datei.stl“. Geladen wird nur, was der Nutzer auswählt.
DBX = {"verifier": "", "key": "", "token": "", "bis": 0}
DBX_SPERRE = threading.Lock()
DBX_API, DBX_INHALT = "https://api.dropboxapi.com", "https://content.dropboxapi.com"
DBX_ENDUNGEN = SUCH_ENDUNGEN + (".pdf",)
ORDNER_BILDER = (".jpg", ".jpeg", ".png", ".webp")


def dbx_fehler(e):
    if isinstance(e, urllib.error.HTTPError):
        roh = e.read(2000).decode("utf-8", "replace")
        if e.code == 401:
            return "Dropbox-Anmeldung abgelaufen – bitte unter Konten neu verbinden." if "missing_scope" not in roh else \
                "Der Dropbox-App fehlt eine Berechtigung (sharing.read, files.metadata.read, files.content.read)."
        if e.code == 429:
            return "Dropbox bremst gerade – bitte später nochmal."
        if "access_denied" in roh or "not_found" in roh or "settings_error" in roh:
            return "Dropbox lässt diesen Link nicht zu (abgelaufen, gesperrt oder Herunterladen nicht erlaubt)."
        if "invalid_grant" in roh or "invalid_client" in roh:
            return "Dropbox hat den Code oder App-Schlüssel nicht angenommen."
        return f"Dropbox meldet Fehler {e.code}."
    return "Dropbox ist gerade nicht erreichbar."


def dbx_oauth(**felder):
    req = urllib.request.Request(DBX_API + "/oauth2/token", data=urllib.parse.urlencode(felder).encode(), method="POST")
    with urllib.request.urlopen(req, timeout=30) as a:
        return json.loads(a.read())


def dbx_token():
    with DBX_SPERRE:
        if DBX["token"] and time.time() < DBX["bis"] - 120:
            return DBX["token"]
        k = konten_lesen().get("dropbox") or {}
        if not k.get("refresh"):
            raise ValueError("Dropbox ist noch nicht verbunden (Personen-Symbol → Konten).")
        t = dbx_oauth(grant_type="refresh_token", refresh_token=k["refresh"], client_id=k["key"])
        DBX.update(token=t["access_token"], bis=time.time() + int(t.get("expires_in") or 3600))
        return DBX["token"]


def dbx_post(weg, arg):
    req = urllib.request.Request(DBX_API + weg, data=json.dumps(arg).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + dbx_token(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as a:
        return json.loads(a.read())


def dbx_links():
    return (konten_lesen().get("dropbox") or {}).get("links") or []


def dbx_link(name):
    return next((l["url"] for l in dbx_links() if l["name"] == name), None)


def dbx_liste(rel, endungen=DBX_ENDUNGEN):
    """rel '' = alle eingebundenen Freigaben, sonst 'Name/Unterordner…'."""
    if not rel:
        return {"ordner": [{"t": l["name"], "rel": "dbx/" + l["name"]} for l in dbx_links()], "dateien": []}
    name, _, unter = rel.partition("/")
    url = dbx_link(name)
    if not url:
        raise ValueError("Diese Dropbox-Freigabe gibt es hier nicht mehr.")
    d = dbx_post("/2/files/list_folder", {"path": "/" + unter if unter else "", "shared_link": {"url": url}})
    eintraege = d["entries"]
    while d.get("has_more") and len(eintraege) < 5000:
        d = dbx_post("/2/files/list_folder/continue", {"cursor": d["cursor"]})
        eintraege += d["entries"]
    vor = "/" + unter if unter else ""
    such_anstossen()
    ordner = [{"t": e["name"], "rel": f'dbx/{rel}/{e["name"]}', "nas": such_wort(e["name"]) in SUCH_INDEX["ordner"]} for e in eintraege if e.get(".tag") == "folder"]
    fs = [{"pfad": f'dbx:{name}:{vor}/{e["name"]}', "name": e["name"], "groesse": e.get("size") or 0, "summe": e.get("content_hash") or "",
           "nas": bool(auf_nas(e["name"], e.get("size") or 0))} for e in eintraege
          if e.get(".tag") == "file" and e["name"].lower().endswith(endungen)]
    return {"ordner": sorted(ordner, key=lambda o: o["t"].lower()), "dateien": sorted(fs, key=lambda f: f["name"].lower())}


def dbx_teile(q):
    """„dbx:Name:/Pfad“ → (Freigabe-Link, Pfad) oder None."""
    t = q.split(":", 2) if isinstance(q, str) and q.startswith("dbx:") else []
    url = dbx_link(t[1]) if len(t) == 3 else None
    return (url, t[2]) if url and t[2].startswith("/") and t[2].lower().endswith(DBX_ENDUNGEN + ORDNER_BILDER) else None


def dbx_laden(q, ziel, a):
    url, weg = dbx_teile(q)
    req = urllib.request.Request(DBX_INHALT + "/2/sharing/get_shared_link_file", data=b"", method="POST",
                                 headers={"Authorization": "Bearer " + dbx_token(), "Content-Type": "application/octet-stream",
                                          "Dropbox-API-Arg": json.dumps({"url": url, "path": weg})})  # json.dumps: nur ASCII
    vor = a.get("schritt", "")
    with urllib.request.urlopen(req, timeout=120) as r, open(ziel, "wb") as f:
        soll, da = int(r.headers.get("Content-Length") or 0), 0
        while True:
            stueck = r.read(1 << 20)
            if not stueck:
                break
            f.write(stueck)
            da += len(stueck)
            if soll:
                a["schritt"] = f"{vor} {da * 100 // soll} %"
        if soll and da != soll:
            raise ValueError("Die Verbindung zu Dropbox ist abgebrochen.")


def dbx_aktion(b):
    akt, k = b.get("aktion"), konten_lesen()
    if akt == "liste":
        return dbx_liste(str(b.get("rel") or "").strip("/"))
    if akt == "start":
        key = str(b.get("key") or "").strip()
        if not re.fullmatch(r"[a-z0-9]{10,30}", key):
            raise ValueError("Der App-Schlüssel sieht nicht richtig aus.")
        DBX.update(verifier=secrets.token_urlsafe(64)[:90], key=key)
        ch = base64.urlsafe_b64encode(hashlib.sha256(DBX["verifier"].encode()).digest()).decode().rstrip("=")
        return {"url": "https://www.dropbox.com/oauth2/authorize?" + urllib.parse.urlencode(
            {"client_id": key, "response_type": "code", "code_challenge": ch, "code_challenge_method": "S256", "token_access_type": "offline"})}
    if akt == "code":
        if not DBX["verifier"]:
            raise ValueError("Bitte noch einmal von vorn verbinden.")
        t = dbx_oauth(grant_type="authorization_code", code=str(b.get("code") or "").strip(), client_id=DBX["key"], code_verifier=DBX["verifier"])
        alt = k.get("dropbox") or {}
        k["dropbox"] = {"key": DBX["key"], "refresh": t["refresh_token"], "links": alt.get("links") or []}
        DBX.update(verifier="", token=t["access_token"], bis=time.time() + int(t.get("expires_in") or 3600))
        konten_schreiben(k)
    elif akt == "link":
        url = str(b.get("url") or "").strip()
        if not re.match(r"https://(www\.)?dropbox\.com/(sh|scl/fo)/", url):
            raise ValueError("Bitte den Link zu einem geteilten Dropbox-Ordner einfügen.")
        d = dbx_post("/2/sharing/get_shared_link_metadata", {"url": url})
        if d.get(".tag") != "folder":
            raise ValueError("Der Link führt nicht zu einem Ordner.")
        name = sauber(str(b.get("name") or "").strip() or d.get("name"))
        name, n, basis = name, 2, name
        while any(l["name"] == name for l in dbx_links()):
            name, n = f"{basis} {n}", n + 1
        k.setdefault("dropbox", {}).setdefault("links", []).append({"name": name, "url": url})
        konten_schreiben(k)
    elif akt == "weg":
        dx = k.get("dropbox") or {}
        dx["links"] = [l for l in dx.get("links") or [] if l["name"] != b.get("name")]
        k["dropbox"] = dx
        konten_schreiben(k)
    else:
        raise ValueError("Unbekannte Aktion")
    return konten_status()


# ------------------------------------------------------------------ Google-Drive-Freigaben
# Öffentlich geteilte Ordner („Jeder mit dem Link“) – ohne Konto und ohne Schlüssel. Die Liste kommt aus der
# eingebetteten Ordneransicht, geladen wird über drive.usercontent.google.com. Pfade: „gdr:<Name>:<Datei-ID>:<Dateiname>“.
GDR_ORDNER_IDS = {}  # „Name/Unterordner…“ → Ordner-ID, damit nicht jedes Mal von oben gesucht werden muss
GDR_ID = re.compile(r"[\w-]{10,80}")


def gdr_fehler(e):
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403, 404):
            return "Google Drive lässt das nicht zu – ist der Ordner für „Jeder mit dem Link“ freigegeben?"
        if e.code == 429:
            return "Google Drive bremst gerade – bitte später nochmal."
        return f"Google Drive meldet Fehler {e.code}."
    return "Google Drive ist gerade nicht erreichbar."


def netz_fehler(e, q=""):
    """Verständlicher Text für Fehler beim Laden aus Dropbox oder Google Drive."""
    if not isinstance(e, urllib.error.URLError):
        return str(e)
    return gdr_fehler(e) if str(q).startswith(("gdr", "Google")) else dbx_fehler(e)


def gdr_links():
    return (konten_lesen().get("gdrive") or {}).get("links") or []


def gdr_link(name):
    return next((l["id"] for l in gdr_links() if l["name"] == name), None)


def gdr_ordner_lesen(fid):
    """(Titel, [(art, id, name)]) eines öffentlich geteilten Ordners; art ist „ordner“ oder „datei“."""
    import html as h
    req = urllib.request.Request("https://drive.google.com/embeddedfolderview?id=" + urllib.parse.quote(fid),
                                 headers={"User-Agent": UA, "Accept-Language": "de,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=60) as r:
        if "accounts.google.com" in r.geturl():
            raise ValueError("Dieser Google-Drive-Ordner ist nicht für „Jeder mit dem Link“ freigegeben.")
        seite = r.read(20_000_000).decode("utf-8", "replace")
    titel = re.search(r"<title>([^<]*)</title>", seite)
    if not titel and "flip-entry" not in seite:
        raise ValueError("Google Drive zeigt diesen Ordner nicht an.")
    eintraege = []
    for t in seite.split('class="flip-entry"')[1:]:
        href, name = re.search(r'href="([^"]+)"', t), re.search(r'class="flip-entry-title"[^>]*>([^<]*)<', t)
        if not href or not name:
            continue
        href, name = h.unescape(href.group(1)), h.unescape(name.group(1)).strip()
        m = re.search(r"/folders/([\w-]+)", href)
        if m:
            eintraege.append(("ordner", m.group(1), name))
            continue
        m = re.search(r"/file/d/([\w-]+)", href) or re.search(r"[?&]id=([\w-]+)", href)
        if m:
            eintraege.append(("datei", m.group(1), name))
    return h.unescape(titel.group(1)).strip() if titel else "", eintraege


def gdr_ordner_id(rel):
    """„Name/Unter/Ordner“ → Ordner-ID; unbekannte Stufen werden von oben her nachgelesen."""
    name, _, unter = rel.partition("/")
    fid = gdr_link(name)
    if not fid:
        raise ValueError("Diese Google-Drive-Freigabe gibt es hier nicht mehr.")
    weg = name
    for teil in [x for x in unter.split("/") if x]:
        weg += "/" + teil
        if weg not in GDR_ORDNER_IDS:
            gdr_liste(weg.rsplit("/", 1)[0])
        fid = GDR_ORDNER_IDS.get(weg)
        if not fid:
            raise ValueError("Diesen Google-Drive-Ordner gibt es nicht mehr.")
    return fid


def gdr_liste(rel, endungen=DBX_ENDUNGEN):
    """rel '' = alle eingebundenen Freigaben, sonst 'Name/Unterordner…'. Größen kennt Google hier nicht."""
    if not rel:
        return {"ordner": [{"t": l["name"], "rel": "gdr/" + l["name"]} for l in gdr_links()], "dateien": []}
    _, eintraege = gdr_ordner_lesen(gdr_ordner_id(rel))
    name = rel.split("/")[0]
    such_anstossen()
    ordner, fs = [], []
    for art, i, n in eintraege:
        if art == "ordner":
            t = n.replace("/", "-") or "Ohne Namen"
            GDR_ORDNER_IDS[rel + "/" + t] = i
            ordner.append({"t": t, "rel": f"gdr/{rel}/{t}", "nas": such_wort(t) in SUCH_INDEX["ordner"]})
        elif n.lower().endswith(endungen) and "/" not in n and ":" not in n:
            fs.append({"pfad": f"gdr:{name}:{i}:{n}", "name": n, "groesse": 0, "summe": "",
                       "nas": bool(SUCH_INDEX["namen"].get(n.lower()))})
    return {"ordner": sorted(ordner, key=lambda o: o["t"].lower()), "dateien": sorted(fs, key=lambda f: f["name"].lower())}


def gdr_teile(q):
    """„gdr:Name:ID:Datei.stl“ → (Datei-ID, Dateiname) oder None."""
    t = q.split(":", 3) if isinstance(q, str) and q.startswith("gdr:") else []
    if len(t) == 4 and gdr_link(t[1]) and GDR_ID.fullmatch(t[2]) and "/" not in t[3] and t[3].lower().endswith(DBX_ENDUNGEN + ORDNER_BILDER):
        return t[2], t[3]
    return None


def gdr_laden(q, ziel, a):
    import html as h
    fid, _ = gdr_teile(q)
    url = "https://drive.usercontent.google.com/download?" + urllib.parse.urlencode({"id": fid, "export": "download", "confirm": "t"})
    vor = a.get("schritt", "")
    for _ in range(3):
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=120) as r:
            if "text/html" in (r.headers.get("Content-Type") or ""):
                # Bei großen Dateien kommt erst die Seite „Kann nicht auf Viren geprüft werden“ – deren Formular abschicken
                seite = r.read(2_000_000).decode("utf-8", "replace")
                form = re.search(r'<form[^>]*action="([^"]+)"(.*?)</form>', seite, re.S)
                ziel_url = h.unescape(form.group(1)) if form else ""
                if not ziel_url.startswith(("https://drive.usercontent.google.com/", "https://drive.google.com/")):
                    raise ValueError("Google Drive gibt diese Datei gerade nicht heraus (gesperrt oder zu oft geladen).")
                felder = {k: h.unescape(v) for k, v in re.findall(r'name="([^"]+)"\s+value="([^"]*)"', form.group(2))}
                url = ziel_url + "?" + urllib.parse.urlencode(felder)
                continue
            with open(ziel, "wb") as f:
                soll, da = int(r.headers.get("Content-Length") or 0), 0
                while True:
                    stueck = r.read(1 << 20)
                    if not stueck:
                        break
                    f.write(stueck)
                    da += len(stueck)
                    a["schritt"] = f"{vor} {da * 100 // soll} %" if soll else f"{vor} {da // 1_000_000} MB"
            if soll and da != soll:
                raise ValueError("Die Verbindung zu Google Drive ist abgebrochen.")
            return
    raise ValueError("Google Drive gibt diese Datei gerade nicht heraus.")


def gdr_aktion(b):
    akt, k = b.get("aktion"), konten_lesen()
    if akt == "liste":
        return gdr_liste(str(b.get("rel") or "").strip("/"))
    if akt == "link":
        url = str(b.get("url") or "").strip()
        m = re.match(r"https://drive\.google\.com/(?:drive/(?:u/\d+/)?folders/|open\?id=|embeddedfolderview\?id=)([\w-]{10,80})", url)
        if not m:
            raise ValueError("Bitte den Link zu einem geteilten Google-Drive-Ordner einfügen.")
        titel, _ = gdr_ordner_lesen(m.group(1))
        name = basis = sauber(str(b.get("name") or "").strip() or titel or "Google Drive")
        n = 2
        while any(l["name"] == name for l in gdr_links()):
            name, n = f"{basis} {n}", n + 1
        k.setdefault("gdrive", {}).setdefault("links", []).append({"name": name, "id": m.group(1)})
        konten_schreiben(k)
    elif akt == "weg":
        g = k.get("gdrive") or {}
        g["links"] = [l for l in g.get("links") or [] if l["name"] != b.get("name")]
        k["gdrive"] = g
        konten_schreiben(k)
        for x in [x for x in GDR_ORDNER_IDS if x.split("/")[0] == b.get("name")]:
            GDR_ORDNER_IDS.pop(x, None)
    else:
        raise ValueError("Unbekannte Aktion")
    return konten_status()


# ---- Ganze Ordner übernehmen: jeder Ordner (mit Unterordnern) wird ein eigenes Modell
ORDNER_LAUF = {"laeuft": False, "schritt": "", "nr": 0, "von": 0, "stopp": False, "fehler": [], "plan": None, "aktiv": {}, "grund": "", "pech": 0}
ORDNER_SPERRE = threading.Lock()


def ordner_dateien(rel):
    """Alle Dateien eines Dropbox-, Google-Drive- oder NAS-Ordners als (Quelle, Name, Größe)."""
    erg = []
    if rel.startswith(("dbx/", "gdr/")):
        liste, offen = dbx_liste if rel.startswith("dbx/") else gdr_liste, [rel]
        while offen and len(erg) < 2000:
            d = dbx_geduld(lambda o=offen.pop(): liste(o[4:], DBX_ENDUNGEN + ORDNER_BILDER))
            erg += [(f["pfad"], f["name"], f["groesse"], f["summe"]) for f in d["dateien"]]
            if len(offen) < 300:
                offen += [o["rel"] for o in d["ordner"]]
        return erg
    for d, ds, fs in os.walk(such_pfad(rel)):
        ds[:] = [x for x in ds if x not in SUCH_WEG and not x.startswith(".")]
        for f in fs:
            voll = os.path.join(d, f)
            if f.startswith(".") or os.path.islink(voll) or not f.lower().endswith(DBX_ENDUNGEN + ORDNER_BILDER):
                continue
            erg.append((voll, f, os.path.getsize(voll), ""))
        if len(erg) >= 2000:
            break
    return erg[:2000]


def dbx_geduld(tun):
    """Dropbox- oder Google-Drive-Aufruf; wenn der Dienst bremst oder kurz hakt, warten und nochmal."""
    for v in range(4):
        try:
            return tun()
        except urllib.error.HTTPError as e:
            if v == 3 or e.code != 429 and e.code < 500:
                raise
            time.sleep(min(int(e.headers.get("Retry-After") or 0) or 15 * (v + 1), 120))
        except urllib.error.URLError:
            if v == 3:
                raise
            time.sleep(10)


def nas_gleich(name, groesse, summe):
    """NAS-Datei mit nachweislich gleichem Inhalt (Prüfsumme von Dropbox) oder None."""
    if summe and groesse:
        for voll in auf_nas(name, groesse):
            try:
                if dbx_pruefsumme(voll) == summe:
                    return voll
            except OSError:
                pass
    return None


def datei_holen(q, name, groesse, ziel, stand):
    """Eine Datei nach ziel kopieren; gibt es sie dort schon in gleicher Größe, passiert nichts."""
    stamm, endung = os.path.splitext(sauber(name))
    z, nr = os.path.join(ziel, stamm + endung), 2
    while os.path.exists(z) and groesse and os.path.getsize(z) != groesse:  # Größe 0 = unbekannt (Google Drive)
        z, nr = os.path.join(ziel, f"{stamm} ({nr}){endung}"), nr + 1
    if os.path.exists(z):
        return False
    os.makedirs(ziel, exist_ok=True)
    teil = os.path.join(ziel, "." + uuid.uuid4().hex[:8] + ".teil")
    try:
        if q.startswith("dbx:"):
            dbx_geduld(lambda: dbx_laden(q, teil, stand))
        elif q.startswith("gdr:"):
            dbx_geduld(lambda: gdr_laden(q, teil, stand))
        else:
            shutil.copyfile(q, teil)
        os.replace(teil, z)
    finally:
        if os.path.exists(teil):
            os.remove(teil)
    return True


ORDNER_DATEI = os.path.join(DATEN, ".ordnerlauf.json")  # laufender oder geplanter Auftrag – übersteht einen Neustart


def ordner_modell(p, rel, l):
    """Einen Ordner als Modell übernehmen. Gibt (Modelle, neue Dateien, davon von der NAS) zurück."""
    name = sauber(rel.rsplit("/", 1)[-1])
    stand = l["aktiv"][rel] = {"schritt": name}
    liste = ordner_dateien(rel)
    daten = [x for x in liste if not x[1].lower().endswith(ORDNER_BILDER)]
    bilder = [x for x in liste if x[1].lower().endswith(ORDNER_BILDER) and 8000 < x[2] < 20_000_000][:12]
    # Archive, die zu einem schon vorhandenen Modell der Sammlung gehören, kommen dorthin statt in ein neues Modell
    vorhanden = l.get("modelle") or {}
    zu, rest = [], []
    for x in daten:
        ziel = passendes_modell(x[1], vorhanden, name) if not entpacken_ausgenommen(p, {}) else None
        (zu if ziel else rest).append((x, ziel))
    neu, von_nas = 0, 0
    for (q, n, g, summe), ziel in zu:
        if l["stopp"]:
            return 0, neu, von_nas
        stand["schritt"] = f"{name} → {ziel}"
        lokal = nas_gleich(n, g, summe) if q.startswith("dbx:") else None
        if datei_holen(lokal or q, n, g, os.path.join(pfad(p, ziel), "Daten"), stand):
            neu += 1
            von_nas += bool(lokal)
            print(f"Ordner übernehmen: {n} → {p}/{ziel}", flush=True)
    daten = [x for x, _ in rest]
    if not daten:
        return 0, neu, von_nas
    o = pfad(p, name)
    frisch = not os.path.isdir(o)
    for unter in ("Daten", "Bilder"):  # Reste eines abgebrochenen Laufs
        d = os.path.join(o, unter)
        for x in os.listdir(d) if os.path.isdir(d) else []:
            if x.startswith(".") and x.endswith(".teil"):
                os.remove(os.path.join(d, x))
    for q, n, g, summe in bilder + daten:
        if l["stopp"]:
            return 0, neu, von_nas
        unter = "Bilder" if n.lower().endswith(ORDNER_BILDER) else "Daten"
        stand["schritt"] = name
        lokal = nas_gleich(n, g, summe) if q.startswith("dbx:") else None
        if datei_holen(lokal or q, n, g, os.path.join(o, unter), stand):
            neu += 1
            von_nas += bool(lokal)
    os.makedirs(os.path.join(o, "Daten"), exist_ok=True)
    if frisch or not info_lesen(o):
        info_setzen(o, titel=name, autor=sauber(p), quelle={"dbx/": "Dropbox", "gdr/": "Google Drive"}.get(rel[:4], "NAS"),
                    gespeichert=time.strftime("%Y-%m-%d %H:%M"))
    elif info_lesen(o).get("platzhalter"):
        info_setzen(o, platzhalter=None)
    return 1, neu, von_nas


def ordner_lauf(p, rels):
    from concurrent.futures import ThreadPoolExecutor
    l, summe, sperre = ORDNER_LAUF, [0, 0, 0], threading.Lock()
    l.update(grund="", pech=0, aktiv={})
    try:
        l["modelle"] = sammlung_modelle(p)
    except (OSError, ValueError):
        l["modelle"] = {}

    def einer(rel):
        if l["stopp"] or l["grund"]:
            return
        try:
            ort = pfad(p)
            if shutil.disk_usage(ort if os.path.isdir(ort) else DATEN).free < 20_000_000_000:
                l["grund"] = "Zu wenig Platz auf der NAS. "
                return
            e = ordner_modell(p, rel, l)
            with sperre:
                for k in range(3):
                    summe[k] += e[k]
                l["pech"] = 0
        except Exception as ex:
            text = netz_fehler(ex, rel)
            print("Ordner übernehmen:", rel, text, flush=True)
            with sperre:
                l["fehler"].append(f'{rel.rsplit("/", 1)[-1]}: {text}')
                l["pech"] += 1
                if l["pech"] >= 6:
                    l["grund"] = f"Abgebrochen: {text} "
        finally:
            l["aktiv"].pop(rel, None)
            with sperre:
                l["nr"] += 1
    try:
        if any(x.startswith("dbx/") for x in rels):  # erst wissen, was schon auf den NAS liegt
            l["schritt"] = "NAS-Verzeichnis wird gelesen …"
            such_anstossen()
            for _ in range(600):
                if not SUCH_INDEX["laeuft"] or l["stopp"]:
                    break
                time.sleep(1)
        l["schritt"] = ""
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(einer, rels))
    finally:
        BAUM_ZWISCHEN["veraltet"] = True
        ENTPACK["jetzt"].set()
        fehl, grund = len(l["fehler"]), "Angehalten. " if l["stopp"] else l["grund"]
        text = f"{grund}{summe[0]} Modelle übernommen, {summe[1]} neue Dateien" + \
            (f" (davon {summe[2]} von der NAS)" if summe[2] else "") + (f", {fehl} mit Fehler" if fehl else "")
        l.update(laeuft=False, schritt=text, stopp=False, aktiv={}, plan=None)
        try:
            os.remove(ORDNER_DATEI)
        except OSError:
            pass
        print("Ordner übernehmen:", text, flush=True)
        melden("Ordner übernommen", f"{p}: {text}", "import_fehler" if fehl or l["grund"] else "import_ok")


def ordner_los():
    """Den gespeicherten Auftrag starten."""
    l = ORDNER_LAUF
    with ORDNER_SPERRE:
        j = l.get("plan")
        if l["laeuft"] or not j:
            return
        rels = j.get("rels") or [o["rel"] for o in dbx_liste(j["alle"][4:])["ordner"]]
        l.update(laeuft=True, schritt="Startet …", nr=0, von=len(rels), stopp=False, fehler=[], aktiv={})
    threading.Thread(target=ordner_lauf, args=(j["p"], rels), daemon=True).start()


def ordner_planer():
    """Nach dem Start einen unterbrochenen Auftrag fortsetzen und geplante zur richtigen Zeit beginnen."""
    j = json_lesen(ORDNER_DATEI)
    if isinstance(j, dict) and j.get("p") and (j.get("rels") or str(j.get("alle") or "").startswith("dbx/")):
        ORDNER_LAUF["plan"] = j
    while True:
        time.sleep(10)
        j = ORDNER_LAUF.get("plan")
        if j and not ORDNER_LAUF["laeuft"] and time.time() >= (j.get("ab") or 0):
            try:
                ordner_los()
            except Exception as e:
                print("Ordner-Auftrag:", dbx_fehler(e) if isinstance(e, urllib.error.URLError) else e, flush=True)
                j["ab"] = time.time() + 300


def ordner_starten(p, rels, nachts=False):
    p = sammlung_echt(str(p or "").strip()) if str(p or "").strip() else ""
    gut = []
    for x in rels if isinstance(rels, list) else []:
        t = x.split("/") if isinstance(x, str) else []
        if any(y in ("", ".", "..") for y in t):
            continue
        netz = {"dbx": dbx_link, "gdr": gdr_link}.get(t[0]) if "/" in x else None
        if netz and len(t) >= 3 and netz(t[1]) or not netz and len(t) >= 2 and os.path.isdir(such_pfad(x)):
            gut.append(x)
    if not p or not gut:
        raise ValueError("Bitte Sammlung und mindestens einen Ordner wählen")
    pfad(p, "x")  # prüft den Namen
    ab = 0
    if nachts:
        from datetime import datetime, timedelta
        ab = (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).timestamp()
    with ORDNER_SPERRE:
        if ORDNER_LAUF["laeuft"] or ORDNER_LAUF.get("plan"):
            raise ValueError("Es läuft oder wartet schon ein Download")
        ORDNER_LAUF["plan"] = {"p": p, "rels": gut[:2000], "ab": ab}
    json_schreiben(ORDNER_DATEI, ORDNER_LAUF["plan"])
    if not ab:
        ordner_los()


def ordner_stopp():
    l = ORDNER_LAUF
    if l["laeuft"]:
        l["stopp"] = True
    elif l.get("plan"):
        l["plan"] = None
        try:
            os.remove(ORDNER_DATEI)
        except OSError:
            pass


def ordner_stand():
    l, j = ORDNER_LAUF, ORDNER_LAUF.get("plan") or {}
    akt = [st["schritt"] for st in list((l.get("aktiv") or {}).values())]
    return {"laeuft": l["laeuft"], "nr": l["nr"], "von": l["von"], "schritt": " · ".join(akt) or l["schritt"], "fehler": l["fehler"][-20:],
            "wartet": time.strftime("%H:%M", time.localtime(j["ab"])) if j.get("ab") and not l["laeuft"] else "", "p": j.get("p", "")}


# ---- Archive (ZIP, 7z, RAR) in den Modellen auspacken
# 3D-Dateien und PDFs landen in „Daten“, Bilder in „Bilder“ (nur wenn das Modell noch keine echten hat),
# ein Text wird zur Beschreibung. Das Archiv bleibt liegen. 3D-Sets-Modelle werden nie ausgepackt.
ARCHIV_ENDUNGEN = (".zip", ".7z", ".rar")
ENTPACK_DATEN = (".stl", ".3mf", ".step", ".stp", ".obj", ".pdf", ".f3d", ".scad", ".amf", ".ply", ".gcode")
ENTPACK_GRENZE = 30_000_000_000  # ausgepackt höchstens 30 GB je Archiv
ENTPACK = {"jetzt": threading.Event(), "sperre": threading.Lock()}


class EntpackerFehlt(Exception):
    pass


def entpacker_programm():
    return next((shutil.which(x) for x in ("7zz", "7z", "7za") if shutil.which(x)), None)


def entpacken_ausgenommen(p, i):
    return sauber(p) == "3D Sets" or "3dsets.com" in str(i.get("url") or "")


def entpack_gewollt(n):
    n = n.lower()
    return n.endswith(ENTPACK_DATEN + ARCHIV_ENDUNGEN + ORDNER_BILDER + (".txt", ".md")) and not n.startswith(".")


def platz_pruefen(ort, groesse):
    if shutil.disk_usage(ort).free < groesse + 5_000_000_000:
        raise ValueError("Zu wenig Platz auf der NAS zum Auspacken.")


def archiv_auspacken(archiv, tmp):
    """Gewollte Dateien eines Archivs nach tmp. Ergebnis: [(Unterordner im Archiv, Name, voller Pfad)]."""
    erg = []
    if archiv.lower().endswith(".zip"):
        with zipfile.ZipFile(archiv) as z:
            infos = [i for i in z.infolist() if not i.is_dir() and entpack_gewollt(re.split(r"[\\/]", i.filename)[-1])]
            summe = sum(i.file_size for i in infos)
            if summe > ENTPACK_GRENZE:
                raise ValueError("Archiv ist ausgepackt zu groß.")
            platz_pruefen(tmp, summe)
            for k, i in enumerate(infos):
                teile = [x for x in re.split(r"[\\/]+", i.filename) if x not in ("", ".", "..")]
                if not teile or i.flag_bits & 1:  # verschlüsselte Einträge auslassen
                    continue
                ziel = os.path.join(tmp, f"{k:05d}")
                os.makedirs(ziel)
                voll = os.path.join(ziel, sauber(teile[-1]))
                with z.open(i) as q, open(voll, "wb") as f:
                    shutil.copyfileobj(q, f, 1 << 20)
                erg.append(("/".join(teile[:-1]), sauber(teile[-1]), voll))
        return erg
    prog = entpacker_programm()
    bsdtar = shutil.which("bsdtar")
    if not prog and not bsdtar:
        raise EntpackerFehlt("Zum Auspacken von 7z/RAR fehlt 7-Zip im Container.")
    if prog:
        l = subprocess.run([prog, "l", "-slt", "-p-", "--", archiv], capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
        summe = sum(int(x) for x in re.findall(r"^Size = (\d+)", l.stdout, re.M))
        if summe > ENTPACK_GRENZE:
            raise ValueError("Archiv ist ausgepackt zu groß.")
        platz_pruefen(tmp, summe)
        r = subprocess.run([prog, "x", "-y", "-bd", "-p-", "-o" + tmp, "--", archiv], capture_output=True, text=True,
                           timeout=7200, stdin=subprocess.DEVNULL)
        ok = r.returncode == 0
    else:
        ok = False
    if not ok and bsdtar:  # z. B. neuere RAR-Archive
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        ok = subprocess.run([bsdtar, "-xf", archiv, "-C", tmp], capture_output=True, timeout=7200, stdin=subprocess.DEVNULL).returncode == 0
    if not ok:
        raise ValueError("Archiv ließ sich nicht auspacken (beschädigt oder mit Passwort).")
    for d, ds, fs in os.walk(tmp):
        ds[:] = [x for x in ds if not x.startswith(".") and x.lower() != "__macosx"]
        for f in fs:
            voll = os.path.join(d, f)
            if entpack_gewollt(f) and not os.path.islink(voll) and os.path.isfile(voll):
                rel = os.path.relpath(d, tmp)
                erg.append(("" if rel == "." else rel.replace(os.sep, "/"), f, voll))
    return erg


def freier_platz_name(ordner, name, groesse, unter=""):
    """Zielpfad in ordner; None, wenn die Datei dort schon gleich groß liegt."""
    name = sauber(name)
    z = os.path.join(ordner, name)
    if not os.path.exists(z):
        return z
    if os.path.getsize(z) == groesse:
        return None
    stamm, endung = os.path.splitext(name)
    vor = sauber(unter.rsplit("/", 1)[-1]) + " - " if unter else ""
    for nr in range(1, 500):
        z = os.path.join(ordner, f"{vor}{stamm}{f' ({nr})' if nr > 1 else ''}{endung}")
        if not os.path.exists(z):
            return z
        if os.path.getsize(z) == groesse:
            return None
    raise ValueError("Zu viele gleichnamige Dateien.")


def archiv_entpacken(o, name):
    """Ein Archiv aus „Daten“ eines Modells auspacken. Gibt die Zahl neuer Dateien zurück."""
    daten, bilder = os.path.join(o, "Daten"), os.path.join(o, "Bilder")
    tmp = os.path.join(o, ".entpacken-" + uuid.uuid4().hex[:8])
    neu = nb = 0
    text = ""
    try:
        os.makedirs(tmp)
        liste = archiv_auspacken(os.path.join(daten, name), tmp)
        echte_bilder = any(not b["name"].startswith("vorschau_3d") for b in dateien(bilder))
        stamm = re.sub(r"[^\w-]+", "_", os.path.splitext(name)[0])[:40]
        for unter, n, voll in sorted(liste):
            g, low = os.path.getsize(voll), n.lower()
            if low.endswith(ENTPACK_DATEN + ARCHIV_ENDUNGEN):
                ziel = freier_platz_name(daten, n, g, unter)
                if ziel:
                    os.replace(voll, ziel)
                    neu += 1
            elif low.endswith(ORDNER_BILDER) and not echte_bilder and nb < 20 and 15000 < g < 30_000_000:
                nb += 1
                os.makedirs(bilder, exist_ok=True)
                os.replace(voll, os.path.join(bilder, f"bild_{stamm}_{nb:02d}{os.path.splitext(low)[1].replace('.jpeg', '.jpg')}"))
            elif low.endswith((".txt", ".md")) and g < 20000 and not text:
                with open(voll, encoding="utf-8", errors="replace") as f:
                    text = f.read().strip()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if nb:
        for b in dateien(bilder):
            if b["name"].startswith("vorschau_3d"):
                os.remove(os.path.join(bilder, b["name"]))
    if text:
        i = info_lesen(o)
        if len(re.sub(r"<[^>]+>", " ", i.get("beschreibung") or "").strip()) < 40:
            info_setzen(o, beschreibung=(i.get("beschreibung") or "") + tg_text_html(text))
    return neu + nb


def entpacken_modell(p, o, alle=False):
    """Alle noch nicht ausgepackten Archive eines Modells (auch Archive in Archiven) auspacken.
    alle=True (Knopf „Auspacken“): jedes Archiv, auch bei 3D Sets und selbst gepackten; ein selbst gepacktes
    Archiv wird danach gelöscht, weil seine Dateien wieder einzeln da sind."""
    d = os.path.join(o, "Daten")
    try:
        if not any(x.lower().endswith(ARCHIV_ENDUNGEN) and not x.startswith(".") for x in os.listdir(d)):
            return 0
    except OSError:
        return 0
    i = info_lesen(o)
    if entpacken_ausgenommen(p, i) and not alle:
        return 0
    for x in os.listdir(o):  # Reste eines abgebrochenen Laufs
        if x.startswith(".entpacken-"):
            shutil.rmtree(os.path.join(o, x), ignore_errors=True)
    erledigt, n, gepackt = set(i.get("entpackt") or []), 0, i.get("gepackt") or ""
    schon = set()
    for _ in range(3):
        offen = []
        for x in sorted(os.listdir(d)):
            if x.lower().endswith(ARCHIV_ENDUNGEN) and not x.startswith(".") and os.path.isfile(os.path.join(d, x)):
                k = f"{x}|{os.path.getsize(os.path.join(d, x))}"
                if k not in schon and (alle or k not in erledigt):
                    offen.append((x, k))
        if not offen:
            break
        for x, k in offen:
            schon.add(k)
            try:
                n += archiv_entpacken(o, x)
                erledigt.add(k)
                if alle and x == gepackt:
                    os.remove(os.path.join(d, x))
                    erledigt.discard(k)
                    gepackt = ""
                    info_setzen(o, gepackt=None)
            except EntpackerFehlt as e:
                print("Entpacken:", e, flush=True)
                if alle:
                    raise ValueError(str(e))
                continue
            except Exception as e:
                print("Entpacken:", os.path.basename(o), x, e, flush=True)
                if "Platz" in str(e) or alle:
                    raise
                erledigt.add(k)  # kaputte Archive nicht immer wieder versuchen
            info_setzen(o, entpackt=sorted(erledigt))
    return n


def entpacken_runde():
    with ENTPACK["sperre"]:
        modelle = n = 0
        for p in sorted(os.listdir(DATEN), key=str.lower):
            pp = os.path.join(DATEN, p)
            if p.startswith(".") or not os.path.isdir(pp) or sauber(p) == "3D Sets":
                continue
            for m in sorted(os.listdir(pp), key=str.lower):
                o = os.path.join(pp, m)
                if m.startswith(".") or not os.path.isdir(o):
                    continue
                try:
                    e = entpacken_modell(p, o)
                except Exception as ex:
                    print("Entpacken angehalten:", ex, flush=True)
                    return
                if e:
                    modelle, n = modelle + 1, n + e
                    print(f"Entpacken: {p}/{m}: {e} Dateien", flush=True)
        if n:
            BAUM_ZWISCHEN["veraltet"] = True
            print(f"Entpacken: {n} Dateien in {modelle} Modellen ausgepackt", flush=True)


def entpacker_dienst():
    time.sleep(90)
    while True:
        try:
            entpacken_runde()
        except Exception as e:
            print("Entpacken:", e, flush=True)
        ENTPACK["jetzt"].wait(1800)
        ENTPACK["jetzt"].clear()
        time.sleep(5)


# ---- Knöpfe im Modell: selbst ein- und auspacken
PACK_ENDUNGEN = (".stl", ".3mf", ".step", ".stp", ".obj", ".f3d", ".scad", ".amf", ".ply")


def modell_einpacken(o, a):
    """Alle 3D-Dateien aus „Daten“ in ein Archiv (7z, sonst ZIP) packen, prüfen und die Einzeldateien löschen."""
    d = os.path.join(o, "Daten")
    namen = [x["name"] for x in dateien(d) if x["name"].lower().endswith(PACK_ENDUNGEN)]
    if not namen:
        raise ValueError("Hier liegen keine 3D-Dateien zum Einpacken.")
    groesse = sum(os.path.getsize(os.path.join(d, x)) for x in namen)
    platz_pruefen(d, groesse)
    prog = entpacker_programm()
    endung = ".7z" if prog else ".zip"
    ziel = freier_platz_name(d, os.path.basename(o) + endung, -1)
    teil = os.path.join(d, "." + uuid.uuid4().hex[:8] + ".teil" + endung)
    a["schritt"] = f"Packt {len(namen)} Dateien ({groesse / 1e6:.0f} MB) …"
    try:
        if prog:
            r = subprocess.run([prog, "a", "-t7z", "-mx=7", "-mmt=2", "-bd", "-y", teil, "--", *namen], cwd=d,
                               capture_output=True, text=True, timeout=4 * 3600, stdin=subprocess.DEVNULL)
            if r.returncode != 0:
                raise ValueError("7-Zip konnte nicht packen.")
            a["schritt"] = "Prüft das Archiv …"
            t = subprocess.run([prog, "t", "-bd", teil], capture_output=True, text=True, timeout=4 * 3600, stdin=subprocess.DEVNULL)
            if t.returncode != 0:
                raise ValueError("Das gepackte Archiv ist fehlerhaft – nichts gelöscht.")
            liste = subprocess.run([prog, "l", "-slt", teil], capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL).stdout
            drin = set(re.findall(r"^Path = (.+)$", liste, re.M))
        else:
            with zipfile.ZipFile(teil, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
                for n in namen:
                    z.write(os.path.join(d, n), n)
            a["schritt"] = "Prüft das Archiv …"
            with zipfile.ZipFile(teil) as z:
                if z.testzip() is not None:
                    raise ValueError("Das gepackte Archiv ist fehlerhaft – nichts gelöscht.")
                drin = set(z.namelist())
        if not set(namen) <= drin:
            raise ValueError("Im Archiv fehlen Dateien – nichts gelöscht.")
        os.replace(teil, ziel)
    finally:
        if os.path.exists(teil):
            os.remove(teil)
    for n in namen:
        os.remove(os.path.join(d, n))
    neu = os.path.getsize(ziel)
    i = info_lesen(o)
    erledigt = set(i.get("entpackt") or []) | {f"{os.path.basename(ziel)}|{neu}"}
    info_setzen(o, entpackt=sorted(erledigt), gepackt=os.path.basename(ziel))
    return f"{len(namen)} Dateien eingepackt: {groesse / 1e6:.0f} MB → {neu / 1e6:.0f} MB"


def pack_auftrag(aid, p, m, art):
    a = AUFTRAEGE[aid]
    try:
        o = pfad(p, m)
        if not os.path.isdir(o):
            raise ValueError("Modell nicht gefunden")
        with ENTPACK["sperre"]:  # nie gleichzeitig mit dem Entpacker im Hintergrund
            if art == "ein":
                text = modell_einpacken(o, a)
            else:
                a["schritt"] = "Packt aus …"
                n = entpacken_modell(p, o, alle=True)
                text = f"{n} Dateien ausgepackt" if n else "Nichts Neues zum Auspacken"
        BAUM_ZWISCHEN["veraltet"] = True
        a.update(status="fertig", schritt=text, plattform=sauber(p), modell=sauber(m))
    except Exception as e:
        a.update(status="fehler", schritt=str(e), plattform=sauber(p), modell=sauber(m))


# ---- Einmalig: das automatische Auspacken vom 17.12.2026 rückgängig machen
RUECK_AB = 1797542820  # 17.12.2026 22:27 Uhr – Start des automatischen Auspackens
RUECK_MARKE = os.path.join(DATEN, ".auspacken-rueckgaengig-1")


def archiv_mitglieder(archiv):
    """[(Name, Größe, Text oder None)] der Dateien im Archiv (Text für kleine .txt/.md in ZIPs)."""
    erg = []
    if archiv.lower().endswith(".zip"):
        with zipfile.ZipFile(archiv) as z:
            for i in z.infolist():
                if i.is_dir():
                    continue
                n = sauber(re.split(r"[\\/]", i.filename)[-1])
                t = None
                if n.lower().endswith((".txt", ".md")) and i.file_size < 20000 and "__macosx" not in i.filename.lower():
                    t = z.read(i).decode("utf-8", "replace").strip()
                erg.append((n, i.file_size, t))
        return erg
    prog = entpacker_programm()
    if not prog:
        return erg
    out = subprocess.run([prog, "l", "-slt", "-p-", "--", archiv], capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL).stdout
    for block in out.split("\n\n"):
        p, g = re.search(r"^Path = (.+)$", block, re.M), re.search(r"^Size = (\d+)$", block, re.M)
        if p and g and not re.search(r"^Folder = \+$", block, re.M):
            erg.append((sauber(re.split(r"[\\/]", p.group(1))[-1]), int(g.group(1)), None))
    return erg


def auspacken_rueckgaengig_modell(o):
    """Ausgepackte Dateien eines Modells entfernen: gleicher Name (auch „Ordner - Name“ / „Name (2)“), gleiche Größe,
    seit dem Auspacken angelegt. Archive bleiben. Gibt die Zahl gelöschter Dateien zurück."""
    i = info_lesen(o)
    if not i.get("entpackt"):
        return 0
    d, b = os.path.join(o, "Daten"), os.path.join(o, "Bilder")
    neu = lambda f: os.stat(f).st_ctime >= RUECK_AB
    vorhanden = {x: os.path.getsize(os.path.join(d, x)) for x in os.listdir(d) if os.path.isfile(os.path.join(d, x))} if os.path.isdir(d) else {}
    offen = [k.rsplit("|", 1)[0] for k in i["entpackt"]]
    weg, texte, gesehen = set(), [], set()
    while offen:
        a = offen.pop()
        if a in gesehen or a not in vorhanden or a == i.get("gepackt"):
            continue
        gesehen.add(a)
        try:
            mitglieder = archiv_mitglieder(os.path.join(d, a))
        except Exception as e:
            print("Rückgängig:", os.path.basename(o), a, e, flush=True)
            continue
        for n, g, t in mitglieder:
            if t:
                texte.append(t)
            stamm, endung = os.path.splitext(n)
            muster = re.compile(r"^(?:.+ - )?" + re.escape(stamm) + r"(?: \(\d+\))?" + re.escape(endung) + "$")
            for x, gx in vorhanden.items():
                if x != a and x not in weg and gx == g and muster.match(x) and neu(os.path.join(d, x)):
                    weg.add(x)
                    if x.lower().endswith(ARCHIV_ENDUNGEN):
                        offen.append(x)  # Archiv im Archiv: dessen Inhalt auch entfernen
    n = 0
    for x in weg:
        os.remove(os.path.join(d, x))
        n += 1
    staemme = {re.sub(r"[^\w-]+", "_", os.path.splitext(a)[0])[:40] for a in gesehen}
    for x in os.listdir(b) if os.path.isdir(b) else []:
        if any(x.startswith(f"bild_{s}_") for s in staemme) and neu(os.path.join(b, x)):
            os.remove(os.path.join(b, x))
            n += 1
    besch = i.get("beschreibung") or ""
    for t in texte:
        h = tg_text_html(t)
        if h and h in besch:
            besch = besch.replace(h, "")
    info_setzen(o, entpackt=None, beschreibung=besch if besch != (i.get("beschreibung") or "") else i.get("beschreibung"))
    return n


def auspacken_rueckgaengig():
    """Einmal nach dem Start: alle Modelle durchgehen. Eine Marke verhindert eine Wiederholung."""
    if os.path.exists(RUECK_MARKE):
        return
    time.sleep(20)
    modelle = n = 0
    with ENTPACK["sperre"]:
        for p in sorted(os.listdir(DATEN), key=str.lower):
            pp = os.path.join(DATEN, p)
            if p.startswith(".") or not os.path.isdir(pp):
                continue
            for m in sorted(os.listdir(pp), key=str.lower):
                o = os.path.join(pp, m)
                if m.startswith(".") or not os.path.isdir(o):
                    continue
                try:
                    e = auspacken_rueckgaengig_modell(o)
                except Exception as ex:
                    print("Rückgängig:", p, m, ex, flush=True)
                    continue
                if e:
                    modelle, n = modelle + 1, n + e
                    print(f"Rückgängig: {p}/{m}: {e} Dateien entfernt", flush=True)
    BAUM_ZWISCHEN["veraltet"] = True
    with open(RUECK_MARKE, "w") as f:
        f.write(f"{n} Dateien in {modelle} Modellen entfernt\n")
    print(f"Rückgängig fertig: {n} ausgepackte Dateien in {modelle} Modellen entfernt", flush=True)


# ---- Lose Archive dem passenden Modell einer Sammlung zuordnen
def sammlung_modelle(p):
    """{Ordner: Titel} aller Modelle einer Sammlung."""
    pp, erg = pfad(p), {}
    for m in os.listdir(pp) if os.path.isdir(pp) else []:
        if not m.startswith(".") and os.path.isdir(os.path.join(pp, m)):
            erg[m] = info_lesen(os.path.join(pp, m)).get("titel") or m
    return erg


def sammlung_echt(p):
    """Vorhandene Sammlung mit gleichem Namen – Groß-/Kleinschreibung, Leer- und Unterstriche egal
    („MatMire Makes“ → „Matmire Makes“), sonst der Name selbst."""
    k = lambda x: re.sub(r"[\s_]+", "", x).lower()
    p = sauber(p)
    for g in list(DESIGNER_CULTS) + sorted(os.listdir(DATEN) if os.path.isdir(DATEN) else []):
        if k(g) == k(p) and (g in DESIGNER_CULTS or os.path.isdir(os.path.join(DATEN, g))):
            return g
    return p


def archive_zuordnen(p, m, a):
    """Archive eines Sammel-Modells (z. B. ein ganzer Drive-Ordner) auf die passenden Modelle mit Bildern verteilen:
    erst das passende Cults-Modell des Designers (auch Einträge „Datei fehlt“), dann ein vorhandenes Modell mit
    gleichem Namen, sonst ein neues Modell mit Bildern aus dem Archiv bzw. einer 3D-Vorschau."""
    o = pfad(p, m)
    d = os.path.join(o, "Daten")
    g = sammlung_echt(p)
    archive = [x for x in dateien(d) if x["name"].lower().endswith(ARCHIV_ENDUNGEN)]
    if not archive:
        raise ValueError("Hier liegen keine Archive zum Zuordnen.")
    liste = []
    if g in DESIGNER_CULTS:
        a["schritt"] = "Liest die Modelle des Designers bei Cults …"
        try:
            liste = cults_designer_liste(DESIGNER_CULTS[g])
        except Exception as e:
            print("Zuordnen: Cults nicht lesbar:", e, flush=True)
    pg = os.path.join(DATEN, g)
    modelle = sammlung_modelle(g) if os.path.isdir(pg) else {}
    url_zu = {}
    for x in modelle:
        u = info_lesen(os.path.join(pg, x)).get("url")
        if u:
            url_zu[u] = x
    zu = neu = 0
    for k, f in enumerate(archive, 1):
        n = f["name"]
        a["schritt"] = f"{k} von {len(archive)}: {n}"
        titel = nas_titel(n)
        ziel = None
        c = cults_treffer(titel, liste) if liste else None
        if c:
            ziel = url_zu.get(c.get("url"))
            if not ziel:  # Cults-Modell gibt es hier noch nicht: mit Fotos und Text anlegen
                t = kurz_titel(c.get("nameEn") or c.get("name"))
                ziel = sauber(t)
                o2 = os.path.join(pg, ziel)
                os.makedirs(os.path.join(o2, "Daten"), exist_ok=True)
                if not info_lesen(o2):
                    info_setzen(o2, titel=t, autor=g, quelle="Cults", gespeichert=time.strftime("%Y-%m-%d %H:%M"))
                    try:
                        cults_anreichern(o2, c)
                    except Exception as e:
                        print("Zuordnen: Cults-Bilder:", e, flush=True)
                    info_setzen(o2, titel=t)
                url_zu[c.get("url")] = ziel
                modelle[ziel] = t
        if not ziel:  # vorhandenes Modell mit gleichem Namen (Magnet bleibt Magnet, Anhänger bleibt Anhänger)
            kand = [{"name": t, "_m": x} for x, t in modelle.items() if not (g == sauber(p) and x == sauber(m))]
            treffer = cults_treffer(titel, kand)
            ziel = treffer["_m"] if treffer else None
        if not ziel:
            titel = re.sub(r"\s+p$", "", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", titel)) or titel  # „HighlandCow p“ → „Highland Cow“
            ziel, neu = sauber(titel), neu + 1
            o2 = os.path.join(pg, ziel)
            if not info_lesen(o2):
                os.makedirs(os.path.join(o2, "Daten"), exist_ok=True)
                info_setzen(o2, titel=titel, autor=g, quelle=info_lesen(o).get("quelle") or "NAS", gespeichert=time.strftime("%Y-%m-%d %H:%M"))
            modelle[ziel] = titel
        o2 = pfad(g, ziel)
        if o2 == o:
            continue
        os.makedirs(os.path.join(o2, "Daten"), exist_ok=True)
        z = freier_platz_name(os.path.join(o2, "Daten"), n, f["groesse"])
        if z:
            shutil.move(os.path.join(d, n), z)
        else:
            os.remove(os.path.join(d, n))  # liegt dort schon genau so
        if info_lesen(o2).get("platzhalter"):
            info_setzen(o2, platzhalter=None)
        try:
            tg_vorschau_bild(o2)  # ohne Fotos: Bilder aus dem Archiv, sonst eine 3D-Vorschau
        except Exception as e:
            print("Zuordnen: Vorschau:", ziel, e, flush=True)
        zu += 1
        print(f"Zuordnen: {n} → {g}/{ziel}", flush=True)
    weg = ""
    if not dateien(d):  # Sammel-Modell ist leer: in den Papierkorb, leere Sammlung entfernen
        os.makedirs(os.path.join(DATEN, ".papierkorb"), exist_ok=True)
        shutil.move(o, os.path.join(DATEN, ".papierkorb", f"{sauber(p)} – {sauber(m)} – {int(time.time())}"))
        weg = " Das leere Sammel-Modell ist im Papierkorb."
        try:
            os.rmdir(pfad(p))
        except OSError:
            pass
    BAUM_ZWISCHEN["veraltet"] = True
    return f"{zu} Archive zugeordnet, davon {neu} als neues Modell.{weg}", g


def sammlung_umbenennen(p, np):
    """Sammlung umbenennen. Gibt es den neuen Namen schon (auch anders geschrieben), wandern die Modelle dorthin."""
    alt, ziel = sauber(p), sammlung_echt(np) if str(np or "").strip() else ""
    if not ziel or alt == ziel:
        raise ValueError("Bitte einen neuen Namen eingeben.")
    fest = {"3D Sets", TG_PLATTFORM, "RC-Modelle"} | set(DESIGNER_CULTS) | SAMMLUNG_DIREKT
    if alt in fest:
        raise ValueError(f"„{alt}“ ist eine feste Sammlung und kann nicht umbenannt werden.")
    q = pfad(alt)
    if not os.path.isdir(q):
        raise ValueError("Diese Sammlung gibt es nicht.")
    z = pfad(ziel)
    if not os.path.exists(z):
        shutil.move(q, z)
    else:
        for m in sorted(os.listdir(q)):
            if m.startswith("."):
                continue
            n, nr = m, 2
            while os.path.exists(os.path.join(z, n)):
                n, nr = f"{m} ({nr})", nr + 1
            shutil.move(os.path.join(q, m), os.path.join(z, n))
        shutil.rmtree(q, ignore_errors=True)
    zd = os.path.join(DATEN, ".zuordnung.json")  # feste NAS-Zuordnungen mitnehmen
    zu = json_lesen(zd)
    if isinstance(zu, dict) and any(isinstance(v, list) and v and v[0] == alt for v in zu.values()):
        json_schreiben(zd, {k: [ziel] + v[1:] if isinstance(v, list) and v and v[0] == alt else v for k, v in zu.items()})
    BAUM_ZWISCHEN["veraltet"] = True
    return ziel


def zuordnen_auftrag(aid, p, m):
    a = AUFTRAEGE[aid]
    try:
        text, g = archive_zuordnen(p, m, a)
        a.update(status="fertig", schritt=text, plattform=g, modell="")
        if g in PATREON_KAMPAGNE:  # Originalfotos der neuen Modelle im Hintergrund holen
            threading.Thread(target=designer_patreon_fotos, args=(g,), daemon=True).start()
    except Exception as e:
        a.update(status="fehler", schritt=str(e), plattform=sauber(p), modell=sauber(m))


def passendes_modell(name, modelle, ausser=""):
    """Ordner des vorhandenen Modells, zu dem eine Archivdatei gehört, oder None."""
    if not name.lower().endswith(ARCHIV_ENDUNGEN) or not modelle:
        return None
    kand = {o: t for o, t in modelle.items() if o != ausser}
    return next((k for k in nas_zuordnen_3dsets([{"name": name}], kand) if k), None)


def nas_uebernehmen(aid, p, m, pfade):
    """Ausgewählte NAS-Dateien in den Ordner „Daten“ kopieren. Die Originale bleiben, vorhandene Dateien auch."""
    a = AUFTRAEGE[aid]
    try:
        o = pfad(p, m)
        ziel = os.path.join(o, "Daten")
        os.makedirs(ziel, exist_ok=True)
        n = 0
        for k, q in enumerate(pfade, 1):
            a["schritt"] = f"Kopiert {k} von {len(pfade)} …"
            stamm, endung = os.path.splitext(sauber(os.path.basename(q)))
            netz = q.startswith(("dbx:", "gdr:"))
            z, nr = os.path.join(ziel, stamm + endung), 2
            while os.path.exists(z) and (netz or os.path.getsize(z) != os.path.getsize(q)):
                z, nr = os.path.join(ziel, f"{stamm} ({nr}){endung}"), nr + 1
            if os.path.exists(z):
                continue
            teil = os.path.join(ziel, "." + uuid.uuid4().hex[:8] + ".teil")
            try:
                if q.startswith("dbx:"):
                    dbx_laden(q, teil, a)
                elif q.startswith("gdr:"):
                    gdr_laden(q, teil, a)
                else:
                    shutil.copyfile(q, teil)
                os.replace(teil, z)
            finally:
                if os.path.exists(teil):
                    os.remove(teil)
            n += 1
        info_setzen(o, platzhalter=None)
        ENTPACK["jetzt"].set()
        a.update(status="fertig", schritt=f"{n} Datei{'en' if n != 1 else ''} übernommen", plattform=sauber(p), modell=sauber(m))
    except Exception as e:
        grund = netz_fehler(e, next((x for x in pfade if x.startswith("gdr:")), ""))
        a.update(status="fehler", schritt="Kopieren: " + grund, plattform=sauber(p), modell=sauber(m))


def titel_sauber(t):
    import html as h
    t = h.unescape(str(t or "")).strip()
    for m in (r"\s*[|\-–]\s*(Free\s+)?3D\s+(Print(ing)?|Printable)\s+(Model|File|STL).*$", r"\s*[|\-–]\s*MakerWorld.*$",
              r"\s+by\s+[^|]+\|\s*Download.*$", r"\s*[|\-–]\s*Download\s+(free\s+)?(STL|3D).*$",
              r"\s*[|\-–]\s*(Printables|Cults3?D?|Thingiverse|YouMagine|Thangs|3D\s*Sets|ZOU3D)(\.com)?\s*$",
              r"\s*[|\-–]\s*STL\s+file.*$"):
        t = re.sub(m, "", t, flags=re.I).strip()
    return t


def meta(html, name):
    import html as h
    for tag in re.finditer(r"<meta\b[^>]*>", html[:2000000], re.I):
        at = {k.lower(): (x or y or z) for k, x, y, z in
              re.findall(r'([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>"\']+))', tag.group(0))}
        if (at.get("property") or at.get("name") or "").lower() == name.lower():
            return h.unescape(at.get("content", "")).strip()
    return ""


def titel_aus_html(html):
    t = meta(html, "og:title")
    if not t:
        t = re.search(r"<title[^>]*>([^<]+)</title>", html, re.I)
        t = t.group(1) if t else ""
    return titel_sauber(t)


from html.parser import HTMLParser


class Saeuberer(HTMLParser):
    """Beschreibung auf harmlose Tags reduzieren (keine Skripte, Stile, Event-Handler)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.raus, self.weg = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "iframe", "object", "noscript", "svg", "form"):
            self.weg += 1
            return
        if self.weg or tag not in ERLAUBT:
            return
        a = dict(attrs)
        zus = ""
        if tag == "a" and re.match(r"^https?://", a.get("href") or ""):
            zus = ' href="%s" target="_blank" rel="noopener noreferrer"' % a["href"].replace('"', "%22")
        if tag == "img":
            src = a.get("src") or a.get("data-src") or ""
            if not re.match(r"^(https?://|data:image/(png|jpe?g|webp|gif);)", src):
                return
            zus = ' src="%s" loading="lazy" alt=""' % src.replace('"', "%22")
        self.raus.append("<%s%s>" % (tag, zus))

    def handle_endtag(self, tag):
        if tag in ("script", "style", "iframe", "object", "noscript", "svg", "form"):
            self.weg = max(0, self.weg - 1)
            return
        if not self.weg and tag in ERLAUBT and tag not in LEER:
            self.raus.append("</%s>" % tag)

    def handle_data(self, d):
        if not self.weg:
            import html as h
            self.raus.append(h.escape(d))


def saeubern(html):
    if not html:
        return ""
    p = Saeuberer()
    try:
        p.feed(str(html).replace("&amp;nbsp;", " ").replace("&nbsp;", " "))
        p.close()
    except Exception:
        pass
    return "".join(p.raus)[:300000]


def json_skripte(html):
    for t in re.finditer(r'<script[^>]+type=["\']?application/(?:ld\+)?json["\']?[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            yield json.loads(t.group(1))
        except ValueError:
            continue


def finde(d, schluessel, tiefe=0):
    """Erstes Dict im JSON-Baum, das alle Schlüssel hat."""
    if tiefe > 12:
        return None
    if isinstance(d, dict):
        if all(k in d for k in schluessel):
            return d
        for v in d.values():
            r = finde(v, schluessel, tiefe + 1)
            if r is not None:
                return r
    elif isinstance(d, list):
        for v in d[:200]:
            r = finde(v, schluessel, tiefe + 1)
            if r is not None:
                return r
    return None


def daten_aus_html(html):
    """Titel, Autor, Beschreibung, Galerie, Profile – erst Seitendaten (JSON), sonst Meta-Tags."""
    d = {"titel": titel_aus_html(html), "beschreibung": "", "autor": "", "galerie": [], "profile": [], "tags": [], "stand": ""}
    for j in json_skripte(html):
        de = finde(j, ("title", "instances")) or finde(j, ("title", "designCreator"))
        if de:
            d["titel"] = titel_sauber(de.get("title")) or d["titel"]
            d["beschreibung"] = de.get("summary") or de.get("details") or ""
            cr = de.get("designCreator") or {}
            d["autor"] = cr.get("name") or cr.get("handle") or ""
            ext = de.get("designExtension") or {}
            for b in ext.get("design_pictures") or ext.get("designPictures") or []:
                u = b.get("url") if isinstance(b, dict) else b
                if u:
                    d["galerie"].append(u)
            if not d["galerie"] and de.get("coverUrl"):
                d["galerie"].append(de["coverUrl"])
            for i in de.get("instances") or []:
                zeit = i.get("prediction") or 0
                platten = i.get("plates") or ((i.get("extention") or {}).get("modelInfo") or {}).get("plates") or []
                d["profile"].append({"id": i.get("id"), "titel": titel_sauber(i.get("title")) or "Profil", "stunden": round(zeit / 3600, 1) if zeit else 0,
                                     "platten": len(platten) if isinstance(platten, list) else int(platten or 0),
                                     "gewicht": round(i.get("weight") or 0), "drucker": (i.get("compatibility") or {}).get("devModelName", ""),
                                     "bild_url": i.get("cover") or "", "downloads": int(i.get("downloadCount") or 0),
                                     "drucke": int(i.get("printCount") or 0)})
            d["tags"] = [t if isinstance(t, str) else t.get("name", "") for t in (de.get("tags") or [])][:20]
            d["stand"] = str(de.get("updateTime") or de.get("updatedAt") or "")
            break
        if isinstance(j, dict) and j.get("@type") in ("Product", "CreativeWork", "3DModel", "Thing") and not d["beschreibung"]:
            d["beschreibung"] = j.get("description") or ""
            au = j.get("author") or j.get("creator") or {}
            if isinstance(au, list):
                au = au[0] if au else {}
            d["autor"] = au.get("name", "") if isinstance(au, dict) else str(au)
            bild = j.get("image")
            for u in (bild if isinstance(bild, list) else [bild]):
                if isinstance(u, dict):
                    u = u.get("url")
                if isinstance(u, str) and u.startswith("http"):
                    d["galerie"].append(u)
    if not d["beschreibung"]:
        d["beschreibung"] = meta(html, "og:description") or meta(html, "description")
        if d["beschreibung"]:
            import html as h
            d["beschreibung"] = "<p>" + h.escape(d["beschreibung"]) + "</p>"
    if not d["autor"]:
        d["autor"] = meta(html, "author")
    if not d["galerie"] and meta(html, "og:image").startswith("http"):
        d["galerie"].append(meta(html, "og:image"))
    d["beschreibung"] = saeubern(d["beschreibung"])
    gesehen, gal = set(), []
    for u in d["galerie"]:
        u = u.split("?")[0] if "makerworld" in u or "bblmw" in u else u
        if u not in gesehen:
            gesehen.add(u)
            gal.append(u)
    d["galerie"] = gal[:40]
    if "STLFLIX - The Ultimate" in d["titel"] or "stlflix" in (meta(html, "og:site_name") or "").lower():
        stlflix_daten(html, d)
    return d


def stlflix_daten(html, d):
    """STLFLIX liefert nur allgemeine Meta-Tags – Titel, Bilder und Beschreibung aus der fertigen Seite holen."""
    import html as h
    t = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    if t:
        d["titel"] = titel_sauber(re.sub(r"<[^>]+>", "", h.unescape(t.group(1)))).strip() or d["titel"]
    gal = []
    for u in re.findall(r"https://s3\.[a-z0-9-]+\.amazonaws\.com/static\.stlflix\.com/[^\"' )>]+?\.(?:jpe?g|png|webp)", html, re.I):
        if u not in gal and not re.search(r"(^|/)(thumbnail|small|medium)_", u):
            gal.append(u)
    d["galerie"] = gal[:40]
    d["beschreibung"] = ""
    i = html.find("MODEL DESCRIPTION")
    if i > 0:
        rest = html[i + len("MODEL DESCRIPTION"):]
        e = re.search(r"<h2[^>]*>\s*Filaments in this model|Filaments in this model|<h2", rest)
        stueck = rest[:e.start()] if e else rest[:60000]
        stueck = re.sub(r"^[^<]*>", "", stueck)
        d["beschreibung"] = re.sub(r"^(\s*</[^>]+>)+", "", saeubern(stueck[:120000]))
    tags = []
    for muster in (r"Drop:\s*(?:<[^>]+>\s*)*([^<]{2,60})", r"STL\s*#\s*(\d+)"):
        m = re.search(muster, html)
        if m:
            tags.append(("STL #" if muster.startswith("STL") else "") + m.group(1).strip())
    d["tags"] = tags
    d["autor"] = "STLFLIX"


def stlflix_produkte(html):
    """Alle Modell-Links einer STLFLIX-Drop-Seite."""
    links = []
    for s in re.findall(r"https://platform\.stlflix\.com/product/[a-z0-9-]+", html):
        if s not in links:
            links.append(s)
    return links


def bilder_laden(urls, ziel):
    """Galeriebilder (öffentliche Bild-Links der Seite) herunterladen."""
    os.makedirs(ziel, exist_ok=True)
    n = 0
    for i, u in enumerate(urls, 1):
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "image/*"})
            with urllib.request.urlopen(req, timeout=30) as r:
                roh = r.read(15 * 1024 * 1024 + 1)
                typ = r.headers.get("Content-Type", "")
            if len(roh) > 15 * 1024 * 1024 or len(roh) < 500:
                continue
            endung = {"image/webp": "webp", "image/png": "png", "image/gif": "gif"}.get(typ.split(";")[0], "")
            if not endung:
                endung = (os.path.splitext(urllib.parse.urlparse(u).path)[1][1:].lower() or "jpg")[:4]
            with open(os.path.join(ziel, f"galerie_{i:02d}.{endung}"), "wb") as f:
                f.write(roh)
            n += 1
        except Exception as e:
            print("Bild nicht ladbar:", u, e, flush=True)
    return n


def url_aus_html(html):
    u = re.search(r"<!--\s*Page saved with SingleFile\s*\n\s*url:\s*(\S+)", html)
    if u:
        return u.group(1)
    u = re.search(r'<link[^>]+rel=["\']?canonical["\']?[^>]+href=["\']?([^"\'\s>]+)', html, re.I)
    return u.group(1) if u else ""


def plattform_aus_url(url):
    host = urllib.parse.urlparse(url).hostname or ""
    for k, v in PLATTFORMEN.items():
        if k in host:
            return v
    return sauber(host.replace("www.", "")) if host else "Sonstige"


def bilder_ziehen(html, ziel, min_bytes=25000):
    """Notlösung: große eingebettete Bilder (data:-URIs) aus der SingleFile-Seite schreiben."""
    os.makedirs(ziel, exist_ok=True)
    gesehen = {hashlib.sha1(open(os.path.join(ziel, d["name"]), "rb").read()).hexdigest() for d in dateien(ziel)}
    n = 0
    for t in re.finditer(r"data:image/(jpeg|jpg|png|webp|gif);base64,([A-Za-z0-9+/=]{%d,})" % (min_bytes * 4 // 3), html):
        try:
            roh = base64.b64decode(t.group(2))
        except Exception:
            continue
        h = hashlib.sha1(roh).hexdigest()
        if h in gesehen:
            continue
        gesehen.add(h)
        n += 1
        endung = {"jpeg": "jpg"}.get(t.group(1), t.group(1))
        with open(os.path.join(ziel, f"bild_{n:02d}.{endung}"), "wb") as f:
            f.write(roh)
        if n >= 24:
            break
    return n


def profilbilder_laden(o, profile):
    """Vorschaubild je Druckprofil nach .profile/<id>.<endung> laden (für die Auswahl im Reiter „Dateien“)."""
    ziel = os.path.join(o, ".profile")
    for x in profile or []:
        u, pid = x.get("bild_url"), x.get("id")
        if not u or not pid:
            continue
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "image/*"})
            with urllib.request.urlopen(req, timeout=30) as r:
                roh = r.read(8 * 1024 * 1024 + 1)
                typ = r.headers.get("Content-Type", "")
            if len(roh) > 8 * 1024 * 1024 or len(roh) < 500:
                continue
            endung = {"image/webp": "webp", "image/png": "png", "image/gif": "gif"}.get(typ.split(";")[0], "jpg")
            os.makedirs(ziel, exist_ok=True)
            name = f"{int(pid)}.{endung}"
            with open(os.path.join(ziel, name), "wb") as f:
                f.write(roh)
            x["bild"] = name
        except Exception as e:
            print("Profilbild nicht ladbar:", u, e, flush=True)


def profil_dateien(o, pid):
    """Dateinamen in „Daten“, die zu einem geladenen Druckprofil gehören: die 3MF und die daraus erzeugten STLs."""
    name = (info_lesen(o).get("geladen") or {}).get(str(pid))
    if not name:
        return []
    stamm = os.path.splitext(name)[0] + " - "
    return [d["name"] for d in dateien(os.path.join(o, "Daten")) if d["name"] == name or d["name"].startswith(stamm)]


def seite_ablegen(html_bytes, p=None, m=None, url=""):
    """Gespeicherte Seite einsortieren: Ordner, seite.html, Galerie, info.json."""
    html = html_bytes.decode("utf-8", "replace")
    url = url or url_aus_html(html)
    d = daten_aus_html(html)
    if "3dsets.com" in (url or ""):
        dreidsets_daten(html, d, url)
    elif "youmagine.com" in (url or ""):
        youmagine_daten(html, d)
    p = p or plattform_aus_url(url)
    m = m or d["titel"] or "Neues Modell"
    o = pfad(p, m)
    # Beim Neu-Einlesen den Ordnernamen an den sauberen Titel anpassen
    if d["titel"] and sauber(d["titel"]) != sauber(m) and os.path.isdir(o) and not os.path.exists(pfad(p, d["titel"])):
        neu = pfad(p, d["titel"])
        shutil.move(o, neu)
        o, m = neu, d["titel"]
    os.makedirs(os.path.join(o, "Daten"), exist_ok=True)
    with open(os.path.join(o, "seite.html"), "wb") as f:
        f.write(html_bytes)
    bild_ordner = os.path.join(o, "Bilder")
    os.makedirs(bild_ordner, exist_ok=True)
    for alt in dateien(bild_ordner):  # automatisch erzeugte Bilder ersetzen, eigene behalten
        if re.match(r"^(bild|galerie)_\d+\.", alt["name"]):
            os.remove(os.path.join(bild_ordner, alt["name"]))
    anzahl = bilder_laden(d["galerie"], bild_ordner) if d["galerie"] else 0
    if anzahl == 0:
        anzahl = bilder_ziehen(html, bild_ordner)
    profilbilder_laden(o, d["profile"])
    info_schreiben(o, url=url, titel=d["titel"] or m, autor=d["autor"], beschreibung=d["beschreibung"],
                   profile=d["profile"], tags=d["tags"], gespeichert=time.strftime("%Y-%m-%d %H:%M"), stand=d["stand"],
                   anleitung=d.get("anleitung"), changelog=d.get("changelog"), version=d.get("version"),
                   version_datum=d.get("version_datum"), version_schluessel=d.get("version_schluessel"))
    info_setzen(o, update=None, stand_fp=None)
    return sauber(p), sauber(m), anzahl


def importieren(aid, url, p=None, m=None):
    a = AUFTRAEGE[aid]
    tmp = os.path.join(DATEN, ".tmp", aid)
    os.makedirs(tmp, exist_ok=True)
    datei = os.path.join(tmp, "seite.html")
    try:
        a["schritt"] = "Seite wird im Chrome geöffnet …"
        befehl = ["single-file", url, datei, f"--browser-executable-path={CHROME}",
                  '--browser-args=["--no-sandbox","--disable-dev-shm-usage","--lang=de-DE"]',
                  "--browser-wait-delay=5000", "--browser-load-max-time=90000", "--block-scripts=false",
                  "--browser-width=1400", "--browser-height=1000", "--compress-CSS=true"]
        r = subprocess.run(befehl, capture_output=True, text=True, timeout=240)
        if not os.path.exists(datei) or os.path.getsize(datei) < 5000:
            raise RuntimeError((r.stderr or r.stdout or "keine Seite gespeichert").strip()[-400:])
        with open(datei, "rb") as f:
            roh = f.read()
        text = roh.decode("utf-8", "replace")
        if re.search(r"Just a moment|cf-challenge|challenge-platform|Verify you are human", text[:200000], re.I) and len(roh) < 400000:
            raise RuntimeError("Die Seite hat den Bot-Schutz gezeigt. Bitte mit der SingleFile-Erweiterung speichern und hochladen.")
        t = (titel_aus_html(text) or "").strip()
        if plattform_aus_url(url) in ("STLFLIX", "3D Sets") and len(t) < 40 and \
                re.search(r"\b(log ?in|sign ?in|sign up|anmelden|registrieren|entrar|cadastr\w*)\b", t, re.I):
            raise RuntimeError("Die Seite zeigt nur die Anmeldung (Inhalt nur für Abonnenten). Bitte im eigenen Browser "
                               "angemeldet mit der SingleFile-Erweiterung speichern und über ••• → „SingleFile hochladen“ einspielen.")
        if re.search(r"platform\.stlflix\.com/drops?/", url) and not m:
            produkte = stlflix_produkte(text)
            if not produkte:
                raise RuntimeError("Auf der Drop-Seite wurden keine Modelle gefunden.")
            drop = (titel_aus_html(text) or "").strip()
            t = re.search(r"<h1[^>]*>(.*?)</h1>", text, re.S)
            drop = re.sub(r"<[^>]+>", "", t.group(1)).strip() if t else drop
            fertig, fehler = [], []
            for k, purl in enumerate(produkte, 1):
                unter = aid + "-" + str(k)
                AUFTRAEGE[unter] = {"id": unter, "url": purl, "status": "läuft", "schritt": "", "zeit": int(time.time())}
                a["schritt"] = f"Drop „{drop}“: Modell {k} von {len(produkte)} …"
                importieren(unter, purl)
                u = AUFTRAEGE.pop(unter, {})
                if u.get("status") == "fertig":
                    fertig.append((u.get("plattform"), u.get("modell")))
                    if drop:
                        o2 = pfad(u.get("plattform"), u.get("modell"))
                        i2 = info_lesen(o2)
                        tg = [x for x in (i2.get("tags") or []) if x != "Drop: " + drop] + ["Drop: " + drop]
                        info_setzen(o2, tags=tg)
                else:
                    fehler.append(purl.rsplit("/", 1)[-1])
            if not fertig:
                raise RuntimeError("Kein Modell aus dem Drop gespeichert: " + ", ".join(fehler))
            text = f"Drop „{drop}“: {len(fertig)} Modelle gespeichert" + (f", {len(fehler)} fehlgeschlagen" if fehler else "")
            a.update(status="fertig", schritt=text, plattform=fertig[0][0], modell=fertig[0][1])
            return
        a["schritt"] = "Bilder werden geladen …"
        p, m, n = seite_ablegen(roh, p, m, url=url)
        text = f"Gespeichert mit {n} Bildern"
        if p == "3D Sets":
            a["schritt"] = "Bauanleitung wird gespeichert …"
            try:
                t2 = anleitung_sichern(pfad(p, m), info_lesen(pfad(p, m)).get("titel") or m)
                text += (" + " + t2) if t2 else ""
            except Exception as e:
                text += " – Bauanleitung nicht geladen: " + str(e)
        profile = info_lesen(pfad(p, m)).get("profile") or []
        o = pfad(p, m)
        if p == "MakerWorld" and any(x.get("id") for x in profile) and (konten_lesen().get("makerworld") or {}).get("token"):
            namen, fehler = mw_alle_laden(o, a)
            if namen:
                text += f" + {len(namen)} Druckprofil{'e' if len(namen) != 1 else ''} (3MF)"
            if fehler:
                text += " – nicht geladen: " + "; ".join(fehler)
        a.update(status="fertig", schritt=text, plattform=p, modell=m)
    except Exception as e:
        a.update(status="fehler", schritt=str(e))
        print("Import-Fehler:", url, e, flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def datei_hash(f):
    h = hashlib.sha1()
    with open(f, "rb") as x:
        for b in iter(lambda: x.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def hashes(ordner):
    return {d["name"]: datei_hash(os.path.join(ordner, d["name"])) for d in dateien(ordner)}


def nur_text(html):
    import html as h
    return re.sub(r"\s+", " ", h.unescape(re.sub(r"<[^>]+>", " ", html or ""))).strip()


def zahl(x):
    return str(x).replace(".", ",")


def aenderungen_finden(alt, neu, alt_daten, neu_daten, alt_bilder, neu_bilder):
    punkte, neue_ids = [], []
    ap = {str(p.get("id") or p.get("titel")): p for p in alt.get("profile") or []}
    np_ = {str(p.get("id") or p.get("titel")): p for p in neu.get("profile") or []}
    for k, p in np_.items():
        if k not in ap:
            neue_ids.append(k)
            werte = [zahl(p["stunden"]) + " h" if p.get("stunden") else "", f'{p["platten"]} Platte{"n" if p["platten"] != 1 else ""}' if p.get("platten") else "",
                     f'{p["gewicht"]} g' if p.get("gewicht") else ""]
            punkte.append({"art": "neu", "text": f'Profil „{p.get("titel")}“' + (" · " + " · ".join(w for w in werte if w) if any(werte) else "")})
        else:
            a, teile = ap[k], []
            if a.get("titel") != p.get("titel"):
                teile.append(f'Name „{a.get("titel")}“ → „{p.get("titel")}“')
            for feld, einheit in (("stunden", " h"), ("gewicht", " g"), ("platten", " Platten")):
                if (a.get(feld) or 0) != (p.get(feld) or 0):
                    teile.append(f"{zahl(a.get(feld) or 0)}{einheit} → {zahl(p.get(feld) or 0)}{einheit}")
            if teile:
                punkte.append({"art": "geaendert", "text": f'Profil „{p.get("titel")}“: ' + ", ".join(teile)})
    for k, p in ap.items():
        if k not in np_:
            punkte.append({"art": "entfernt", "text": f'Profil „{p.get("titel")}“'})
    for n, h in neu_daten.items():
        if not n.lower().endswith(".3mf"):
            continue
        if n not in alt_daten:
            punkte.append({"art": "neu", "text": f"Datei {n}"})
        elif alt_daten[n] != h:
            punkte.append({"art": "geaendert", "text": f"3MF {n} ist anders"})
    gleich = [n for n, h in neu_daten.items() if n.lower().endswith(".3mf") and alt_daten.get(n) == h]
    if gleich and not any(p["text"].startswith("3MF") for p in punkte):
        punkte.append({"art": "info", "text": "3MF unverändert: " + ", ".join(gleich)})
    neue_bilder = len(set(neu_bilder.values()) - set(alt_bilder.values()))
    weg_bilder = len(set(alt_bilder.values()) - set(neu_bilder.values()))
    if neue_bilder or weg_bilder:
        punkte.append({"art": "bilder", "text": ", ".join(x for x in (f"{neue_bilder} neue Bilder" if neue_bilder else "",
                                                                     f"{weg_bilder} Bilder entfernt" if weg_bilder else "") if x)})
    if (alt.get("titel") or "") != (neu.get("titel") or ""):
        punkte.append({"art": "geaendert", "text": f'Titel „{alt.get("titel")}“ → „{neu.get("titel")}“'})
    if nur_text(alt.get("beschreibung")) != nur_text(neu.get("beschreibung")):
        punkte.append({"art": "geaendert", "text": "Beschreibung wurde überarbeitet"})
    if alt.get("version_schluessel") and alt.get("version_schluessel") != neu.get("version_schluessel"):
        punkte.insert(0, {"art": "geaendert", "text": f'Version {alt.get("version") or "?"} → {neu.get("version") or "?"}'})
        bekannt = {(e.get("name"), e.get("datum")) for e in alt.get("changelog") or []}
        for e in neu.get("changelog") or []:
            if (e.get("name"), e.get("datum")) not in bekannt:
                punkte.insert(1, {"art": "neu", "text": f'{e.get("name")}: ' + "; ".join(e.get("notizen") or [])})
    if not punkte:
        punkte.append({"art": "info", "text": "Keine Unterschiede bei Profilen, Dateien, Bildern oder Beschreibung gefunden"})
    return punkte, neue_ids


def update_auftrag(aid, p, m):
    """Neue Version laden, alte unter Versionen/<Datum> sichern und Unterschiede festhalten."""
    a = AUFTRAEGE[aid]
    o = pfad(p, m)
    alt = info_lesen(o)
    daten = os.path.join(o, "Daten")
    vname = (alt.get("gespeichert") or time.strftime("%Y-%m-%d"))[:10]
    vdir = os.path.join(o, "Versionen")
    n = 2
    while os.path.exists(os.path.join(vdir, vname)):
        vname = (alt.get("gespeichert") or time.strftime("%Y-%m-%d"))[:10] + f" ({n})"
        n += 1
    ziel = os.path.join(vdir, vname)
    try:
        a["schritt"] = "Alte Version wird gesichert …"
        alt_daten, alt_bilder = hashes(daten), hashes(os.path.join(o, "Bilder"))
        os.makedirs(ziel)
        for f in ("info.json", "seite.html"):
            if os.path.exists(os.path.join(o, f)):
                shutil.copy2(os.path.join(o, f), os.path.join(ziel, f))
        if os.path.isdir(os.path.join(o, "Bilder")):
            shutil.copytree(os.path.join(o, "Bilder"), os.path.join(ziel, "Bilder"))
        if os.path.isdir(daten):
            shutil.move(daten, os.path.join(ziel, "Daten"))
        os.makedirs(daten, exist_ok=True)
        info_setzen(o, geladen=None)
    except Exception as e:
        a.update(status="fehler", schritt="Sichern fehlgeschlagen: " + str(e))
        return
    alt_daten_ordner = os.path.join(ziel, "Daten")
    try:
        unter = aid + "-seite"
        AUFTRAEGE[unter] = {"id": unter, "status": "läuft", "schritt": "", "zeit": int(time.time())}
        a["schritt"] = "Neue Version wird eingelesen …"
        importieren(unter, alt.get("url"), p, m)
        u = AUFTRAEGE.pop(unter, {})
        if u.get("status") != "fertig":
            raise RuntimeError(u.get("schritt") or "Einlesen fehlgeschlagen")
        p, m = u.get("plattform") or p, u.get("modell") or m
        o = pfad(p, m)
        daten = os.path.join(o, "Daten")
        alt_daten_ordner = os.path.join(o, "Versionen", vname, "Daten")
        neu = info_lesen(o)
        ids = {str(p2.get("id")) for p2 in neu.get("profile") or [] if p2.get("id")}
        schon = set((neu.get("geladen") or {}).keys())
        for pid in (alt.get("geladen") or {}):
            if pid in ids and pid not in schon:
                a["schritt"] = "3MF wird neu geladen …"
                try:
                    mw_profil_laden(o, pid)
                except Exception as e:
                    print("Profil beim Update nicht geladen:", pid, e, flush=True)
        hinweis = ""
        modelle = [d for d in dateien(daten) if re.search(r"\.(3mf|stl)$", d["name"], re.I)]
        for d in dateien(alt_daten_ordner):
            if not os.path.exists(os.path.join(daten, d["name"])) and (not modelle or not re.search(r"\.(3mf|stl)$", d["name"], re.I)):
                shutil.copy2(os.path.join(alt_daten_ordner, d["name"]), os.path.join(daten, d["name"]))
        if not modelle and any(re.search(r"\.(3mf|stl)$", d["name"], re.I) for d in dateien(alt_daten_ordner)):
            hinweis = ("Deine Modelldateien sind noch die alte Version – die neue bei 3D Sets selbst herunterladen" if p == "3D Sets"
                       else "Dateien nicht neu geladen – die bisherigen bleiben im Ordner „Daten“")
        neu = info_lesen(o)
        punkte, neue_ids = aenderungen_finden(alt, neu, alt_daten, hashes(daten), alt_bilder, hashes(os.path.join(o, "Bilder")))
        if hinweis:
            punkte.append({"art": "info", "text": hinweis})
        info_setzen(o, update=None, stand_fp=None, aenderungen={"datum": time.strftime("%d.%m.%Y"), "version": vname,
                                                 "punkte": punkte, "neue_profile": neue_ids})
        a.update(status="fertig", schritt=f"Update geladen · alte Version als „{vname}“ gesichert", plattform=p, modell=m)
    except Exception as e:
        # alles zurück wie vorher
        try:
            o = pfad(p, m)
            if os.path.isdir(alt_daten_ordner):
                shutil.rmtree(os.path.join(o, "Daten"), ignore_errors=True)
                shutil.move(alt_daten_ordner, os.path.join(o, "Daten"))
            vb = os.path.join(o, "Versionen", vname, "Bilder")
            if os.path.isdir(vb):
                shutil.rmtree(os.path.join(o, "Bilder"), ignore_errors=True)
                shutil.move(vb, os.path.join(o, "Bilder"))
            with open(os.path.join(o, "info.json"), "w", encoding="utf-8") as f:
                json.dump(alt, f, ensure_ascii=False, indent=1)
            shutil.rmtree(os.path.join(o, "Versionen", vname), ignore_errors=True)
        except Exception as e2:
            print("Zurücksetzen fehlgeschlagen:", e2, flush=True)
        a.update(status="fehler", schritt="Update fehlgeschlagen: " + str(e), plattform=p, modell=m)


def json_holen(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def text_holen(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def version_tupel(text):
    """Versionsnummer aus einem Text. „V8“ (Zylinder) ist keine Version – Nummern mit Punkt gehen vor."""
    t = text or ""
    mit_punkt = re.findall(r"v(?:ersion)?\s*(\d+(?:\.\d+)+)", t, re.I) or re.findall(r"(?<![\d.])(\d+\.\d+(?:\.\d+)*)\s*$", t)
    if mit_punkt:
        return tuple(int(x) for x in mit_punkt[-1].split("."))
    ohne = re.findall(r"(?:^|[\s_-])v(?:ersion)?\s*(\d+)\s*$", t, re.I)
    return (int(ohne[-1]),) if ohne else ()


def version_kleiner(a, b):
    """a < b, wobei v1 == v1.0 == v1.0.0 gilt."""
    a, b = list(a), list(b)
    n = max(len(a), len(b))
    return a + [0] * (n - len(a)) < b + [0] * (n - len(b))


def anleitung_link(html):
    """Link zur neuesten Bauanleitung (Google-Präsentation): „Build Guide“ mit der höchsten Version."""
    kandidaten = []
    for m in re.finditer(r'<a\b[^>]*href=["\']?(https://docs\.google\.com/presentation/d/([\w-]{20,})[^"\' >]*)[^>]*>(.*?)</a>', html, re.S | re.I):
        text = re.sub(r"<[^>]+>|\s+", " ", m.group(3)).strip()
        kandidaten.append((1 if re.search(r"build\s*guide", text, re.I) else 0, version_tupel(text), m.group(2), text))
    if not kandidaten:
        ids = re.findall(r"https://docs\.google\.com/presentation/d/([\w-]{20,})", html)
        return (ids[0], "") if ids else (None, "")
    kandidaten.sort(key=lambda k: (k[0], k[1]), reverse=True)
    return kandidaten[0][2], kandidaten[0][3]


def anleitung_laden(gid, ziel_ordner, name):
    """Öffentliche Google-Präsentation als PDF speichern (keine Modelldatei)."""
    os.makedirs(ziel_ordner, exist_ok=True)
    datei = os.path.join(ziel_ordner, sauber(name) + ".pdf")
    req = urllib.request.Request(f"https://docs.google.com/presentation/d/{gid}/export/pdf", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=600) as r, open(datei + ".laden", "wb") as f:
        if "pdf" not in (r.headers.get("Content-Type") or ""):
            raise RuntimeError("keine PDF (Anleitung nicht öffentlich?)")
        shutil.copyfileobj(r, f, 1024 * 1024)
    os.replace(datei + ".laden", datei)
    return os.path.basename(datei)


def changelog_3dsets(html):
    """Changelog einer 3D-Sets-Produktseite: [{datum, name, version, notizen}], neueste zuerst."""
    i = html.find("product-changelog")
    teil = html[i:] if i >= 0 else ""
    txt = lambda x: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", __import__("html").unescape(x or ""))).strip()
    liste = []
    for blk in re.split(r"changelog-item", teil)[1:61]:
        blk = blk[:30000]
        dm = re.search(r"<h6[^>]*>(.*?)</h6>", blk, re.S)
        pm = re.search(r"<p[^>]*>(.*?)</p>", blk, re.S)
        if not pm:
            continue
        d = re.search(r"(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})", txt(dm.group(1)) if dm else "")
        ul = re.search(r"<ul[^>]*>(.*?)</ul>", blk, re.S)
        name = txt(pm.group(1))
        v = version_tupel(name)
        liste.append({"datum": f"{int(d.group(1)):02d}.{int(d.group(2)):02d}.{d.group(3)}" if d else "",
                      "name": name, "version": "v" + ".".join(map(str, v)) if v else "",
                      "notizen": [txt(li) for li in re.findall(r"<li[^>]*>(.*?)</li>", ul.group(1), re.S)][:30] if ul else []})
    # 3D Sets sortiert nicht immer neueste zuerst – nach Datum und Version ordnen
    def schluessel(e):
        d = re.match(r"(\d{2})\.(\d{2})\.(\d{4})$", e["datum"] or "")
        return ((int(d.group(3)), int(d.group(2)), int(d.group(1))) if d else (0, 0, 0), version_tupel(e["name"]))
    return sorted(liste, key=schluessel, reverse=True)


def dreidsets_daten(html, d, url):
    """3D Sets: Titel, Bilder und Beschreibung aus dem Shop, dazu Changelog, Version und Bauanleitung."""
    import html as h
    slug = re.search(r"3dsets\.com/product/([^/?#\s]+)", url or "")
    if slug:
        try:
            p = (json_holen("https://3dsets.com/wp-json/wc/store/v1/products?slug=" + urllib.parse.quote(slug.group(1))) or [None])[0]
        except Exception as e:
            p = None
            print("3D-Sets-Shopdaten nicht lesbar:", e, flush=True)
        if p:
            d["titel"] = h.unescape(p.get("name") or "").replace("×", "x").strip() or d["titel"]
            d["galerie"] = [b.get("src") for b in p.get("images") or [] if b.get("src")][:40] or d["galerie"]
            d["beschreibung"] = saeubern(p.get("description") or p.get("short_description") or "") or d["beschreibung"]
            d["tags"] = [h.unescape(c.get("name") or "") for c in p.get("categories") or []
                         if c.get("slug") not in ("models", "models-favorite-products", "new-products")]
    d["autor"] = "3D Sets"
    gid, text = anleitung_link(html)
    if gid:
        d["anleitung"] = f"https://docs.google.com/presentation/d/{gid}/edit"
        d["anleitung_text"] = text
    cl = changelog_3dsets(html)
    if cl:
        d["changelog"] = cl
        d["version"] = cl[0]["version"] or cl[0]["name"]
        d["version_datum"] = cl[0]["datum"]
        d["version_schluessel"] = cl[0]["name"] + "|" + cl[0]["datum"]


def div_inhalt(html, start):
    """Inhalt des <div>, das bei start beginnt (verschachtelte divs mitgezählt)."""
    i = html.find(">", start) + 1
    tiefe, pos = 1, i
    for m in re.finditer(r"<(/?)div\b", html[i:]):
        tiefe += -1 if m.group(1) else 1
        if tiefe == 0:
            return html[i:i + m.start()]
    return html[i:i + 50000]


def youmagine_daten(html, d):
    """YouMagine: Bildergalerie, Beschreibung und Designer aus der Seite (Dateien gibt es nur angemeldet)."""
    gal = []
    for u in re.findall(r'data-yslider-url=["\']?([^"\' >]+)', html):
        u = u if u.startswith("http") else "https://youmagine.com" + u
        if u not in gal:
            gal.append(u)
    if gal:
        d["galerie"] = gal[:40]
    m = re.search(r'<div[^>]*class=["\']?prose max-w-none["\' >]', html)
    if m:
        d["beschreibung"] = saeubern(div_inhalt(html, m.start())) or d["beschreibung"]
    og = meta(html, "og:title")
    if og:
        d["titel"] = titel_sauber(og) or d["titel"]
    a = re.search(r'href=["\']?/users/([\w.-]+)["\' >][^<]*(?:<[^>]+>\s*)*([^<]{2,40})', html)
    if a and not d.get("autor"):
        d["autor"] = a.group(1)
    if re.search(r">\s*Giveaway\s*<", html):
        d["tags"] = list(dict.fromkeys((d.get("tags") or []) + ["kostenlos"]))


def anleitung_sichern(o, titel):
    """Bauanleitung als PDF in „Daten“ legen, wenn sie fehlt oder es eine neuere gibt."""
    i = info_lesen(o)
    link = i.get("anleitung") or ""
    if "/d/" not in link:
        return ""
    gid = link.split("/d/")[1].split("/")[0]
    name = "Bauanleitung – " + titel
    datei = os.path.join(o, "Daten", sauber(name) + ".pdf")
    if os.path.exists(datei) and i.get("anleitung_pdf") == gid:
        return ""
    anleitung_laden(gid, os.path.join(o, "Daten"), name)
    info_setzen(o, anleitung_pdf=gid)
    return "Bauanleitung gespeichert"


def katalog_3dsets(aid, kategorie="models"):
    """Alle Modelle aus dem 3D-Sets-Shop: Originalseite, Bilder, Beschreibung, Changelog, Bauanleitung.
    Lädt NIE Modelldateien – die kommen bei 3D Sets nur bewusst vom Nutzer."""
    import html as h
    a = AUFTRAEGE[aid]
    try:
        a["schritt"] = "Modellliste wird geholt …"
        produkte, seite = [], 1
        while True:
            teil = json_holen(f"https://3dsets.com/wp-json/wc/store/v1/products?per_page=100&page={seite}")
            produkte += teil
            if len(teil) < 100:
                break
            seite += 1
        produkte = [p for p in produkte if any(c.get("slug") == kategorie for c in p.get("categories") or [])]
        vorhanden = {}
        pp = os.path.join(DATEN, "3D Sets")
        if os.path.isdir(pp):
            for m in os.listdir(pp):
                u = info_lesen(os.path.join(pp, m)).get("url", "").rstrip("/")
                if u:
                    vorhanden[u] = m
        ok, fehler = 0, []
        for k, p in enumerate(produkte, 1):
            titel = h.unescape(p.get("name") or "").replace("×", "x").strip()
            url = (p.get("permalink") or "").rstrip("/") + "/"
            unter = f"{aid}-{k}"
            AUFTRAEGE[unter] = {"id": unter, "status": "läuft", "schritt": "", "zeit": int(time.time())}
            a["schritt"] = f"{k}/{len(produkte)}: {titel} …"
            importieren(unter, url, "3D Sets", vorhanden.get(url.rstrip("/")) or sauber(titel))
            u = AUFTRAEGE.pop(unter, {})
            if u.get("status") == "fertig":
                ok += 1
            else:
                fehler.append(titel)
                print("3D Sets nicht eingelesen:", titel, u.get("schritt"), flush=True)
            time.sleep(2)
        text = f"3D Sets: {ok} Modelle eingelesen" + (f" · Fehler bei {len(fehler)}: " + ", ".join(fehler) if fehler else "")
        a.update(status="fertig", schritt=text, plattform="3D Sets",
                 modell=sauber(h.unescape(produkte[0]["name"]).replace("×", "x")) if produkte else "")
    except Exception as e:
        a.update(status="fehler", schritt="3D-Sets-Katalog fehlgeschlagen: " + str(e))


# ---------------------------------------------------------------------------
# DsCLoud (NFS, nur lesend) – über libnfs im Benutzerraum, ohne Mount im Container
# ---------------------------------------------------------------------------
import ctypes

NAS_SERVER = os.environ.get("NAS_SERVER", "192.168.1.4")
NAS_EXPORT = os.environ.get("NAS_EXPORT", "/volume2/RC")
NAS_ORDNER = os.environ.get("NAS_ORDNER", "/RC-Modelle")
NAS_UNSICHTBAR = {".DS_Store", "@eaDir", "#recycle", "Thumbs.db", "desktop.ini"}
_LIBNFS = None


class _Dirent(ctypes.Structure):
    pass


_Dirent._fields_ = [("next", ctypes.POINTER(_Dirent)), ("name", ctypes.c_char_p), ("inode", ctypes.c_uint64),
                    ("type", ctypes.c_uint32), ("mode", ctypes.c_uint32), ("size", ctypes.c_uint64),
                    ("atime_s", ctypes.c_long), ("atime_us", ctypes.c_long),
                    ("mtime_s", ctypes.c_long), ("mtime_us", ctypes.c_long)]


class _Stat(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("dev", "ino", "mode", "nlink", "uid", "gid", "rdev", "size", "blksize",
                                              "blocks", "atime", "mtime", "ctime", "atime_nsec", "mtime_nsec",
                                              "ctime_nsec", "used")]


def libnfs():
    global _LIBNFS
    if _LIBNFS:
        return _LIBNFS
    import ctypes.util
    name = ctypes.util.find_library("nfs") or "libnfs.so.14"
    try:
        lib = ctypes.CDLL(name)
    except OSError:
        subprocess.run(["apk", "add", "--no-cache", "libnfs"], capture_output=True, timeout=180)
        lib = ctypes.CDLL(ctypes.util.find_library("nfs") or "libnfs.so.14")
    v = ctypes.c_void_p
    lib.nfs_init_context.restype = v
    lib.nfs_destroy_context.argtypes = [v]
    lib.nfs_mount.argtypes = [v, ctypes.c_char_p, ctypes.c_char_p]
    lib.nfs_get_error.argtypes = [v]
    lib.nfs_get_error.restype = ctypes.c_char_p
    lib.nfs_opendir.argtypes = [v, ctypes.c_char_p, ctypes.POINTER(v)]
    lib.nfs_readdir.argtypes = [v, v]
    lib.nfs_readdir.restype = ctypes.POINTER(_Dirent)
    lib.nfs_closedir.argtypes = [v, v]
    lib.nfs_open.argtypes = [v, ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(v)]
    lib.nfs_close.argtypes = [v, v]
    lib.nfs_stat64.argtypes = [v, ctypes.c_char_p, ctypes.POINTER(_Stat)]
    # libnfs 5.x: nfs_pread(nfs, fh, offset, count, buf)
    lib.nfs_pread.argtypes = [v, v, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_void_p]
    _LIBNFS = lib
    return lib


NAS_LOKAL = os.environ.get("NAS_LOKAL", "/nas")  # RC-Modelle schreibgeschützt eingebunden (bevorzugt)
# Weitere Sammlungen (Freigabe 3DModelle): jeder Unterordner wird ein eigener Ordner im ModelBrowser
SAMMLUNG_ORDNER = "/3DModelle"
SAMMLUNG_LOKAL = os.environ.get("SAMMLUNG_LOKAL", "/sammlungen")


# Sammlungen, deren Modellordner direkt in 3DModelle liegen (in /daten eingehängt): nicht noch einmal einlesen
SAMMLUNG_DIREKT = {x.strip() for x in os.environ.get("SAMMLUNG_DIREKT", "").split(",") if x.strip()}


def sammlungen_frei():
    """Nur ausdrücklich freigegebene Unterordner von 3DModelle werden eingelesen (/daten/.sammlungen.json)."""
    l = json_lesen(os.path.join(DATEN, ".sammlungen.json"))
    return set(l) if isinstance(l, list) else {"Matmire Makes"}


class LokalNas:
    """RC-Modelle als schreibgeschützt eingebundener Ordner – gleiche Schnittstelle wie Nas."""

    def _p(self, pfad):
        if pfad == SAMMLUNG_ORDNER or pfad.startswith(SAMMLUNG_ORDNER + "/"):
            return SAMMLUNG_LOKAL + pfad[len(SAMMLUNG_ORDNER):]
        rest = pfad[len(NAS_ORDNER):] if pfad.startswith(NAS_ORDNER) else pfad
        return NAS_LOKAL + rest

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def schliessen(self):
        pass

    def liste(self, pfad):
        erg = []
        with os.scandir(self._p(pfad)) as it:
            for e in it:
                n = e.name
                if n in NAS_UNSICHTBAR or n.startswith("."):
                    continue
                st = e.stat()
                erg.append({"name": n, "ordner": e.is_dir(), "groesse": 0 if e.is_dir() else st.st_size, "zeit": int(st.st_mtime)})
        return sorted(erg, key=lambda x: x["name"].lower())

    def groesse(self, pfad):
        return os.path.getsize(self._p(pfad))

    def oeffnen(self, pfad):
        return _LokalDatei(open(self._p(pfad), "rb"))


class _LokalDatei:
    def __init__(self, f):
        self.f = f
        self.groesse = os.fstat(f.fileno()).st_size

    def __getattr__(self, n):
        return getattr(self.f, n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.f.close()


def Nas():
    if os.path.isdir(NAS_LOKAL):
        return LokalNas()
    return NfsNas()


class NfsNas:
    """Eine NFS-Verbindung zur DsCLoud. Nur lesen – es gibt hier keine Schreibfunktion."""

    def __init__(self):
        self.lib = libnfs()
        self.ctx = self.lib.nfs_init_context()
        if not self.ctx or self.lib.nfs_mount(self.ctx, NAS_SERVER.encode(), NAS_EXPORT.encode()) != 0:
            fehler = self.lib.nfs_get_error(self.ctx).decode("utf-8", "replace") if self.ctx else "kein Kontext"
            self.schliessen()
            raise RuntimeError("DsCLoud nicht erreichbar: " + fehler)

    def schliessen(self):
        if self.ctx:
            self.lib.nfs_destroy_context(self.ctx)
            self.ctx = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.schliessen()

    def liste(self, pfad):
        d = ctypes.c_void_p()
        if self.lib.nfs_opendir(self.ctx, pfad.encode(), ctypes.byref(d)) != 0:
            raise RuntimeError("Ordner nicht lesbar: " + pfad)
        erg = []
        try:
            while True:
                e = self.lib.nfs_readdir(self.ctx, d)
                if not e:
                    break
                e = e.contents
                n = e.name.decode("utf-8", "replace")
                if n in (".", "..") or n in NAS_UNSICHTBAR or n.startswith("."):
                    continue
                erg.append({"name": n, "ordner": e.type == 2, "groesse": int(e.size), "zeit": int(e.mtime_s)})
        finally:
            self.lib.nfs_closedir(self.ctx, d)
        return sorted(erg, key=lambda x: x["name"].lower())

    def groesse(self, pfad):
        st = _Stat()
        if self.lib.nfs_stat64(self.ctx, pfad.encode(), ctypes.byref(st)) != 0:
            raise FileNotFoundError(pfad)
        return int(st.size)

    def oeffnen(self, pfad):
        return NasDatei(self, pfad)


class NasDatei:
    """Lesbare Datei auf der NAS (für zipfile und zum Ausliefern)."""

    def __init__(self, nas, pfad):
        self.nas, self.pos = nas, 0
        self.groesse = nas.groesse(pfad)
        fh = ctypes.c_void_p()
        if nas.lib.nfs_open(nas.ctx, pfad.encode(), os.O_RDONLY, ctypes.byref(fh)) != 0:
            raise RuntimeError("Datei nicht lesbar: " + pfad)
        self.fh = fh

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.groesse - self.pos
        n = max(0, min(n, self.groesse - self.pos))
        teile, rest = [], n
        while rest > 0:
            stueck = min(rest, 1024 * 1024)
            buf = ctypes.create_string_buffer(stueck)
            r = self.nas.lib.nfs_pread(self.nas.ctx, self.fh, self.pos, stueck, buf)
            if r <= 0:
                break
            teile.append(buf.raw[:r])
            self.pos += r
            rest -= r
        return b"".join(teile)

    def seek(self, off, wo=0):
        self.pos = off if wo == 0 else self.pos + off if wo == 1 else self.groesse + off
        return self.pos

    def tell(self):
        return self.pos

    def seekable(self):
        return True

    def readable(self):
        return True

    def close(self):
        if self.fh:
            self.nas.lib.nfs_close(self.nas.ctx, self.fh)
            self.fh = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


MODELL_ENDUNGEN = (".zip", ".rar", ".7z", ".stl", ".3mf", ".step", ".stp", ".obj")
BILD_ENDUNGEN = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")


def nas_version(name):
    n = re.sub(r"\.(zip|rar|7z|stl|3mf|step|stp|obj|pdf)$", "", name, flags=re.I)
    n = re.sub(r"-\d{8}T\d{6}Z-\d+-\d+$", "", n)
    treffer = re.findall(r"(?:^|[_\s-]|\d)v(?:ersion)?\s*(\d+(?:\.\d+)+|\d+(?=$|[_\s-]))", n, re.I)
    treffer = [t for t in treffer if not re.fullmatch(r"8", t) or "." in t] if re.search(r"v8[_\s-]?engine", n, re.I) else treffer
    if not treffer:
        treffer = re.findall(r"v(\d+\.\d+(?:\.\d+)*)", n, re.I)
    return tuple(int(x) for x in treffer[-1].split(".")) if treffer else ()


def nas_titel(name):
    """Dateiname → lesbarer Titel (ohne Endung, Version, Zeitstempel)."""
    t = re.sub(r"\.(zip|rar|7z|stl|3mf|step|stp|obj|pdf)$", "", name, flags=re.I)
    t = re.sub(r"-\d{8}T\d{6}Z-\d+-\d+$", "", t)
    t = re.sub(r"\.[a-z0-9]{6,10}$", "", t)  # Kürzel wie .sdfds5d5
    t = re.sub(r"[_\s-]*v(?:ersion)?\s*\d+(?:\.\d+)*[a-z]?(_alt)?$", "", t, flags=re.I)
    t = re.sub(r"^MMMini[_ ]", "Mini ", t)  # Matmire Makes
    t = re.sub(r"^MMM[_ ]", "", t)
    t = re.sub(r"[-_](model|print)_files$|_stls$", "", t, flags=re.I)
    t = re.sub(r"-(?=[a-z]*\d)[a-z0-9]{6}$", "", t)  # Kennung wie -l834zy  # Printables/MakerWorld-Anhängsel
    t = t.replace("_", " ").replace("+", " ")
    t = re.sub(r"\s+", " ", t).strip(" -")
    if t and t == t.lower() and "-" in t and " " not in t:  # „eiffel-tower-lamp“ → „Eiffel Tower Lamp“
        t = t.replace("-", " ").title()
    return t or name


def woerter(t):
    t = re.sub(r"(\d)x(\d)", r"\1x\2", t.lower().replace("×", "x"))
    w = set(re.findall(r"[a-z0-9]+", t)) - {"3d", "sets", "for", "the", "and", "model", "v1", "zip", "pack"}
    return {x for x in w if not re.fullmatch(r"v?\d+(\.\d+)+", x)}


def nas_zuordnen_3dsets(eintraege, modelle):
    """3D-Sets-Dateien den Shop-Modellen zuordnen. modelle: {ordnername: titel}. Ergebnis {ordnername|None: [eintrag]}"""
    erg = {}
    for e in eintraege:
        titel = nas_titel(e["name"])
        fw = woerter(titel)
        nr = re.search(r"model[\s_]*(\d+)", e["name"], re.I)
        best, bestwert = None, 0.0
        for ordner, mt in modelle.items():
            mw = woerter(mt)
            mnr = re.search(r"model\s*(\d+)", mt, re.I)
            if nr and (not mnr or mnr.group(1) != nr.group(1)):
                continue
            if not fw or not mw:
                continue
            gemeinsam = len(fw & mw)
            wert = gemeinsam / len(fw | mw)
            if mw <= fw:
                wert += 0.3  # alle Wörter des Modellnamens stehen im Dateinamen
            if wert > bestwert or (wert == bestwert and best and len(mt) < len(modelle[best])):
                best, bestwert = ordner, wert
        if bestwert < 0.55:  # zweiter Versuch: seltene gemeinsame Begriffe zählen (Zubehör heißt in Datei und Shop oft anders)
            import math
            stamm = lambda w: {x[:5].rstrip("s") for x in w if not x.isdigit()} - {"acces", "upgra", "kit", "with", "ranch", "landy", "bambo", "4x4"}
            alle = {o2: stamm(woerter(t2)) for o2, t2 in modelle.items()}
            df = {}
            for ws in alle.values():
                for x in ws:
                    df[x] = df.get(x, 0) + 1
            fs = stamm(fw)
            kand = []
            for ordner, ms in alle.items():
                if nr and nr.group(1) not in re.findall(r"\d+", modelle[ordner]):
                    continue  # Datei nennt eine Modellnummer, die im Shop-Titel nicht vorkommt
                gem = fs & ms
                punkte = sum(math.log(len(alle) / df[x]) for x in gem if df[x] <= 2)
                if punkte >= 1.5:
                    kand.append((punkte, -len(modelle[ordner]), ordner))
            if kand:
                kand.sort(reverse=True)
                best, bestwert = kand[0][2], 0.56
        erg.setdefault(best if bestwert >= 0.55 else None, []).append(e)
    return erg


# ---------- Vorschaubild aus 3D-Dateien ----------
MAX_DREIECKE = 120000

try:
    from PIL import Image, ImageDraw
except ImportError:  # ohne Pillow keine gezeichneten Vorschauen
    Image = ImageDraw = None
import io, math, struct



def stl_lesen(b):
    if b[:5].lower() == b"solid" and b"facet" in b[:2000]:
        v = [tuple(map(float, m)) for m in re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", b)]
        return [v[i:i + 3] for i in range(0, len(v) - 2, 3)]
    n = struct.unpack_from("<I", b, 80)[0]
    n = min(n, (len(b) - 84) // 50)
    schritt = max(1, n // MAX_DREIECKE)
    erg = []
    for i in range(0, n, schritt):
        o = 84 + i * 50 + 12
        x = struct.unpack_from("<9f", b, o)
        erg.append((x[0:3], x[3:6], x[6:9]))
    return erg


def dreimf_lesen(b):
    erg = []
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        for n in z.namelist():
            if not n.lower().endswith(".model"):
                continue
            # schnell per Regex statt kompletten XML-Baum
            t = z.read(n)
            for obj in re.findall(rb"<mesh>(.*?)</mesh>", t, re.S):
                v = [tuple(map(float, m)) for m in re.findall(rb'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', obj)]
                tri = re.findall(rb'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', obj)
                schritt = max(1, len(tri) // MAX_DREIECKE)
                for a, b2, c in tri[::schritt]:
                    try:
                        erg.append((v[int(a)], v[int(b2)], v[int(c)]))
                    except IndexError:
                        pass
    return erg


def dreimf_bild(b):
    """Bambu/Orca/Prusa legen oft schon ein Vorschaubild in die 3MF."""
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        namen = [n for n in z.namelist() if re.search(r"(plate_\d+|thumbnail)[^/]*\.png$", n, re.I) and "small" not in n.lower()]
        namen.sort(key=lambda n: (0 if "plate_1.png" in n.lower() else 1, -z.getinfo(n).file_size))
        return z.read(namen[0]) if namen else None


def rendern3d(dreiecke, groesse=800):
    if not dreiecke or Image is None:
        return None
    # Ansicht: um Z 35°, dann von oben 30° geneigt
    a, e = math.radians(-35), math.radians(-60)
    ca, sa, ce, se = math.cos(a), math.sin(a), math.cos(e), math.sin(e)

    def dreh(p):
        x, y, z = p
        x, y = x * ca - y * sa, x * sa + y * ca
        y, z = y * ce - z * se, y * se + z * ce
        return x, y, z
    d = [tuple(dreh(p) for p in t) for t in dreiecke]
    xs = [p[0] for t in d for p in t]; ys = [p[1] for t in d for p in t]
    mx, my = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    s = (groesse * 0.82) / max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
    licht = (-0.35, 0.45, 0.82)
    ln = math.sqrt(sum(c * c for c in licht)); licht = tuple(c / ln for c in licht)
    liste = []
    for p0, p1, p2 in d:
        ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1
        nx, ny, nz = nx / nl, ny / nl, nz / nl
        if nz < 0:
            nx, ny, nz = -nx, -ny, -nz
        hell = 0.28 + 0.72 * max(0.0, nx * licht[0] + ny * licht[1] + nz * licht[2])
        tiefe = (p0[2] + p1[2] + p2[2])
        pts = [(groesse / 2 + (p[0] - mx) * s, groesse / 2 - (p[1] - my) * s) for p in (p0, p1, p2)]
        liste.append((tiefe, hell, pts))
    liste.sort(key=lambda x: x[0])
    gross = groesse * 2
    img = Image.new("RGB", (gross, gross), (31, 31, 34))
    dr = ImageDraw.Draw(img)
    for _, h, pts in liste:
        c = (int(25 + 150 * h), int(60 + 180 * h), int(40 + 110 * h))
        dr.polygon([(x * 2, y * 2) for x, y in pts], fill=c)
    return img.resize((groesse, groesse), Image.LANCZOS)


def vorschau3d(name, daten):
    """PNG-Bytes für eine STL/3MF-Datei oder None."""
    n = name.lower()
    try:
        if n.endswith(".3mf"):
            b = dreimf_bild(daten)
            if b:
                return b
            img = rendern3d(dreimf_lesen(daten))
        elif n.endswith(".stl"):
            img = rendern3d(stl_lesen(daten))
        else:
            return None
    except Exception:
        return None
    if img is None:
        return None
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


def nas_vorschau(nas, o, eintraege):
    """Bilder und PDF-Anleitungen aus den ZIPs/Ordnern holen (nur kopieren, nichts auf der NAS ändern)."""
    bild_ordner, daten = os.path.join(o, "Bilder"), os.path.join(o, "Daten")
    hat_bilder = any(not d["name"].startswith("eigen_") for d in dateien(bild_ordner))
    n_bild, n_pdf = 0, 0
    for e in eintraege:
        kandidaten = []  # (name, lesen)
        if e["ordner"]:
            try:
                for f in nas_inhalt(nas, e["pfad"]):
                    kandidaten.append((os.path.basename(f["name"]), f["groesse"], ("datei", f["pfad"])))
            except Exception:
                pass
        elif e["name"].lower().endswith((".3mf", ".stl")):
            kandidaten.append((e["name"], e["groesse"], ("datei", e["pfad"])))
        elif e["name"].lower().endswith(".zip") and e["groesse"] < 8 * 1024 ** 3:
            try:
                with nas.oeffnen(e["pfad"]) as fh, zipfile.ZipFile(fh) as z:
                    for info in z.infolist():
                        if not info.is_dir() and "__MACOSX" not in info.filename:
                            kandidaten.append((os.path.basename(info.filename), info.file_size, ("zip", e["pfad"], info.filename)))
                    # ZIP in der ZIP (z. B. Casadio): nur wenn sonst weder Bild noch 3D-Datei drin ist
                    if not any(k[0].lower().endswith(BILD_ENDUNGEN + (".3mf", ".stl")) for k in kandidaten):
                        for info in z.infolist():
                            if info.filename.lower().endswith(".zip") and info.file_size < 2 * 1024 ** 3:
                                try:
                                    with z.open(info) as innen_fh, zipfile.ZipFile(innen_fh) as z2:
                                        for i2 in z2.infolist():
                                            if not i2.is_dir() and "__MACOSX" not in i2.filename and \
                                                    i2.filename.lower().endswith(BILD_ENDUNGEN + (".3mf", ".stl")):
                                                kandidaten.append((os.path.basename(i2.filename), i2.file_size,
                                                                   ("zip2", e["pfad"], info.filename, i2.filename)))
                                except Exception as ex:
                                    print("Innere ZIP nicht lesbar:", info.filename, ex, flush=True)
            except Exception as ex:
                print("ZIP nicht lesbar:", e["name"], ex, flush=True)
        elif e["name"].lower().endswith(".pdf"):
            kandidaten.append((e["name"], e["groesse"], ("datei", e["pfad"])))
        bilder = [k for k in kandidaten if k[0].lower().endswith(BILD_ENDUNGEN) and 20000 < k[1] < 15 * 1024 ** 2]
        bilder.sort(key=lambda k: (0 if re.search(r"cover|render|main|titel|preview|front", k[0], re.I) else 1, -k[1]))
        pdfs = [k for k in kandidaten if k[0].lower().endswith(".pdf") and k[1] < 120 * 1024 ** 2]

        def lesen(q):
            if q[0] == "datei":
                with nas.oeffnen(q[1]) as fh:
                    return fh.read()
            with nas.oeffnen(q[1]) as fh, zipfile.ZipFile(fh) as z:
                if q[0] == "zip2":
                    with z.open(q[2]) as innen_fh, zipfile.ZipFile(innen_fh) as z2:
                        return z2.read(q[3])
                return z.read(q[2])

        if not hat_bilder:
            os.makedirs(bild_ordner, exist_ok=True)
            for name, _, q in bilder[:8]:
                try:
                    n_bild += 1
                    with open(os.path.join(bild_ordner, f"nas_{n_bild:02d}{os.path.splitext(name)[1].lower()}"), "wb") as f:
                        f.write(lesen(q))
                except Exception as ex:
                    print("Bild nicht kopiert:", name, ex, flush=True)
        if not hat_bilder and not n_bild:
            # keine Fotos: Vorschau aus 3MF (eingebautes Plattenbild) oder selbst gezeichnet aus STL/3MF
            modelle3d = [k for k in kandidaten if k[0].lower().endswith((".3mf", ".stl")) and 1000 < k[1] < 80 * 1024 ** 2]
            modelle3d.sort(key=lambda k: (0 if k[0].lower().endswith(".3mf") else 1, -k[1]))
            for name, _, q in modelle3d[:3]:
                try:
                    png = vorschau3d(name, lesen(q))
                except Exception as ex:
                    print("Vorschau nicht gezeichnet:", name, ex, flush=True)
                    png = None
                if png:
                    os.makedirs(bild_ordner, exist_ok=True)
                    with open(os.path.join(bild_ordner, "nas_vorschau.png"), "wb") as f:
                        f.write(png)
                    n_bild += 1
                    hat_bilder = True
                    break
        for name, _, q in pdfs[:3]:
            ziel = os.path.join(daten, sauber(name))
            if os.path.exists(ziel):
                continue
            try:
                os.makedirs(daten, exist_ok=True)
                with open(ziel + ".laden", "wb") as f:
                    f.write(lesen(q))
                os.replace(ziel + ".laden", ziel)
                n_pdf += 1
            except Exception as ex:
                print("PDF nicht kopiert:", name, ex, flush=True)
    return n_bild, n_pdf


def nas_inhalt(nas, pfad, tiefe=3, rel=""):
    """Dateien eines Ordners auf der NAS (mit Unterordnern), höchstens 400."""
    erg = []
    try:
        for f in nas.liste(pfad):
            if f["ordner"]:
                if tiefe > 1:
                    erg += nas_inhalt(nas, pfad + "/" + f["name"], tiefe - 1, rel + f["name"] + "/")
            else:
                erg.append({"name": rel + f["name"], "pfad": pfad + "/" + f["name"], "groesse": f["groesse"]})
            if len(erg) >= 400:
                break
    except Exception as ex:
        print("NAS-Ordner nicht lesbar:", pfad, ex, flush=True)
    return erg[:400]


def nas_pfad_ok(p):
    return isinstance(p, str) and (p.startswith(NAS_ORDNER + "/") or p.startswith(SAMMLUNG_ORDNER + "/")) \
        and "/../" not in p + "/" and "\x00" not in p


def aufraeumen_nas(p, geschrieben):
    """Einträge, deren DsCLoud-Dateien inzwischen woanders zugeordnet sind (oder fehlen), bereinigen.
    Reine DsCLoud-Einträge ohne eigene Notizen wandern in den Papierkorb, sonst wird nur die Verknüpfung entfernt."""
    pp, n = os.path.join(DATEN, p), 0
    if not os.path.isdir(pp):
        return 0
    for m in os.listdir(pp):
        o = os.path.join(pp, m)
        i = info_lesen(o)
        if m in geschrieben or not i.get("nas"):
            continue
        if all("/Cults/" in (x.get("pfad") or "") for x in i["nas"]):
            continue  # nur Cults-Dateien – die verwaltet cults_schreiben
        eigenes = i.get("url") or i.get("notiz") or i.get("status") or i.get("bewertung") or \
            any(not d["name"].lower().endswith(".pdf") for d in dateien(os.path.join(o, "Daten"))) or \
            any(d["name"].startswith("eigen_") for d in dateien(os.path.join(o, "Bilder")))
        if i.get("quelle") == "DsCLoud" and not eigenes:
            os.makedirs(os.path.join(DATEN, ".papierkorb"), exist_ok=True)
            shutil.move(o, os.path.join(DATEN, ".papierkorb", f"{p} – {m} – {int(time.time())}"))
        else:
            info_setzen(o, nas=None, eigene_version=None, eigene_veraltet=None)
        n += 1
    return n


def cults_zuordnen(eintraege, nas=None):
    """Bei Cults gekaufte Dateien (Ordner RC-Modelle/Cults) den Cults-Modellen zuordnen:
    „Download all“-ZIPs beginnen mit dem Kurznamen des Modells, Einzeldateien stehen in .cults_dateien.json."""
    modelle = {}
    for p in os.listdir(DATEN):
        pp = os.path.join(DATEN, p)
        if p.startswith((".", "@", "#")) or not os.path.isdir(pp):
            continue
        for m in os.listdir(pp):
            u = info_lesen(os.path.join(pp, m)).get("url") or ""
            k = re.search(r"cults3d\.com/[a-z]{2}/[^/]+/[^/]+/([^/?#]+)", u)
            if k:
                modelle[k.group(1).lower()] = (p, m)
    karte = {}
    for slug, namen in (json_lesen(os.path.join(DATEN, ".cults_dateien.json")) or {}).items():
        for n in namen:
            karte[re.sub(r"^slice ", "", n.lower())] = slug.lower()  # Cults zeigt manchmal „Slice “ vor dem Namen
    # Unterordner (z. B. Cults/RaBros/…) auflösen, zwei Ebenen tief
    flach = []
    for e in eintraege:
        if e["ordner"] and nas is not None:
            for x in nas.liste(e["pfad"]):
                x = dict(x, pfad=e["pfad"] + "/" + x["name"])
                if x["ordner"]:
                    flach += [dict(y, pfad=x["pfad"] + "/" + y["name"]) for y in nas.liste(x["pfad"])
                              if not y["ordner"] and not y["name"].startswith(".")]
                elif not x["name"].startswith("."):
                    flach.append(x)
        else:
            flach.append(e)
    eintraege = [e for e in flach if e["ordner"] or e["name"].lower().endswith(MODELL_ENDUNGEN + (".pdf",))]
    namen_da = {e["name"].lower() for e in eintraege}
    paare, ohne = {}, []
    for e in eintraege:
        n = e["name"].lower()
        basis = re.sub(r" \(\d+\)(?=\.[^.]+$)", "", n)  # „datei (1).zip“ = doppelter Download
        if basis != n and basis in namen_da:
            continue
        slug = karte.get(basis) or karte.get(re.sub(r"^slice ", "", basis)) or next((s2 for s2 in sorted(modelle, key=len, reverse=True) if basis.startswith(s2)), None)
        if not slug:  # „Download all“-ZIP mit gekürztem Kurznamen: kurzname20240601-1-abc123.zip
            k = re.match(r"(.{12,}?)\d{8}-\d+-\w+\.zip$", basis)
            if k:
                slug = next((s2 for s2 in modelle if s2.startswith(k.group(1))), None)
        pm = modelle.get(slug or "")
        if pm:
            paare.setdefault(pm, []).append(e)
        else:
            ohne.append(e["name"])
    if ohne:
        print("Cults: ohne Zuordnung:", ", ".join(ohne[:30]), flush=True)
    return paare


def cults_schreiben(nas, paare):
    """Cults-Dateien an die Modelle hängen; Verknüpfungen aus anderen DsCLoud-Ordnern bleiben erhalten."""
    n = 0
    for p in os.listdir(DATEN):  # Cults-Verknüpfungen, deren Datei nicht mehr im Cults-Ordner liegt, entfernen
        pp = os.path.join(DATEN, p)
        if p.startswith((".", "@", "#")) or not os.path.isdir(pp):
            continue
        for m in os.listdir(pp):
            if (p, m) in paare:
                continue
            i = info_lesen(os.path.join(pp, m))
            if any("/Cults/" in (x.get("pfad") or "") for x in i.get("nas") or []):
                rest = [x for x in i["nas"] if "/Cults/" not in (x.get("pfad") or "")]
                info_setzen(os.path.join(pp, m), nas=rest or None)
    for (p, m), l in paare.items():
        o = pfad(p, m)
        if not os.path.isdir(o):
            continue
        for e in l:
            if e["ordner"] and "inhalt" not in e:
                e["inhalt"] = nas_inhalt(nas, e["pfad"])
        alt = [x for x in (info_lesen(o).get("nas") or []) if "/Cults/" not in (x.get("pfad") or "")]
        neu = [{"name": e["name"], "pfad": e["pfad"], "groesse": e["groesse"], "zeit": e["zeit"], "ordner": e["ordner"],
                "inhalt": e.get("inhalt") or [], "version": ""} for e in sorted(l, key=lambda e: e["name"].lower())]
        info_setzen(o, nas=alt + neu)
        n += 1
    return n


def nas_scan(aid=None, mit_vorschau=True):
    """RC-Modelle auf der DsCLoud einlesen: jeder Designer-Ordner eine Gruppe, jede ZIP/jeder Unterordner ein Modell.
    3DSets wird den Shop-Modellen zugeordnet. Auf der NAS wird nichts verändert."""
    a = AUFTRAEGE.get(aid) or {}
    gruppen_namen = {"3DSets": "3D Sets", "RC-Modelle": "RC-Modelle"}
    neu = zugeordnet = 0
    cults_paare = {}
    with Nas() as nas:
        a["schritt"] = "DsCLoud wird gelesen …"
        oben = nas.liste(NAS_ORDNER)
        gruppen = {"RC-Modelle": [dict(x, pfad=NAS_ORDNER + "/" + x["name"]) for x in oben
                                  if not x["ordner"] and x["name"].lower().endswith(MODELL_ENDUNGEN)]}
        for g in oben:
            if g["ordner"]:
                gruppen[g["name"]] = [dict(x, pfad=f'{NAS_ORDNER}/{g["name"]}/{x["name"]}') for x in nas.liste(f'{NAS_ORDNER}/{g["name"]}')
                                      if x["ordner"] or x["name"].lower().endswith(MODELL_ENDUNGEN + (".pdf",))]
        if isinstance(nas, LokalNas) and os.path.isdir(SAMMLUNG_LOKAL):
            a["schritt"] = "3DModelle wird gelesen …"
            for g in nas.liste(SAMMLUNG_ORDNER):
                if g["ordner"] and g["name"] not in gruppen and g["name"] in sammlungen_frei() - SAMMLUNG_DIREKT:
                    gruppen[g["name"]] = [dict(x, pfad=f'{SAMMLUNG_ORDNER}/{g["name"]}/{x["name"]}')
                                          for x in nas.liste(f'{SAMMLUNG_ORDNER}/{g["name"]}')
                                          if x["ordner"] or x["name"].lower().endswith(MODELL_ENDUNGEN + (".pdf",))]
            # alle übrigen Ordner gesammelt in EINER Gruppe „3DModelle“, je Ordner ein Modell (lose Dateien bleiben draußen)
            frei = sammlungen_frei()
            rest = []
            for g in nas.liste(SAMMLUNG_ORDNER):
                n = g["name"]
                if not g["ordner"] or n in frei or n in SAMMLUNG_DIREKT or n in gruppen or n[:1] in ".#@" or n.lower().endswith((".app", ".pvm", ".prefpane")):
                    continue
                e = dict(g, pfad=f"{SAMMLUNG_ORDNER}/{n}")
                e["inhalt"] = nas_inhalt(nas, e["pfad"])
                if any(f["name"].lower().endswith(MODELL_ENDUNGEN) for f in e["inhalt"]):
                    rest.append(e)
            if rest:
                gruppen["3DModelle"] = rest
        fest = json_lesen(os.path.join(DATEN, ".zuordnung.json")) or {}  # NAS-Pfad -> [Plattform, Modell]
        fest_paare = {}
        for g in list(gruppen):
            rest = []
            for e in gruppen[g]:
                z = fest.get(e["pfad"])
                if z == NAS_WEG:  # bewusst ohne eigenes Modell (z. B. Bonus-Sammelarchiv)
                    continue
                if z and os.path.isdir(pfad(z[0], z[1])):
                    fest_paare.setdefault((z[0], z[1]), []).append(e)
                else:
                    rest.append(e)
            gruppen[g] = rest
        for g, eintraege in gruppen.items():
            p = gruppen_namen.get(g, g)
            if g == "Cults":
                cults_paare = cults_zuordnen(eintraege, nas)
                continue
            elif g == "3DSets":
                pp = os.path.join(DATEN, "3D Sets")
                modelle = {}
                if os.path.isdir(pp):
                    for m in os.listdir(pp):
                        t = info_lesen(os.path.join(pp, m)).get("titel")
                        if t and info_lesen(os.path.join(pp, m)).get("url"):
                            modelle[m] = t
                zuordnung = nas_zuordnen_3dsets([e for e in eintraege if not e["name"].lower().endswith(".pdf")], modelle)
                # PDFs mit gleichem Namen wie eine ZIP gehören zu dieser
                for e in eintraege:
                    if e["name"].lower().endswith(".pdf"):
                        stamm = e["name"][:-4].lower()
                        for k, l in zuordnung.items():
                            if any(x["name"].lower().startswith(stamm) for x in l):
                                l.append(e)
                                break
                einzeln = zuordnung.pop(None, [])
                paare = list(zuordnung.items())
                buendel = {}
                for e in einzeln:  # Zubehör & Co.: eigenes Modell aus dem Dateinamen (ZIP + gleichnamige PDF zusammen)
                    buendel.setdefault(sauber(re.sub(r"\.pdf$", "", nas_titel(e["name"]), flags=re.I)).lower(), []).append(e)
                for l2 in buendel.values():
                    l2.sort(key=lambda e: e["name"].lower().endswith(".pdf"))
                    paare.append((sauber(re.sub(r"\.pdf$", "", nas_titel(l2[0]["name"]), flags=re.I)), l2))
            else:
                pp = os.path.join(DATEN, p)
                modelle = {}
                # Sammlungen aus 3DModelle: Dateien nur nach eigenem Namen bündeln, nie per Ähnlichkeit an Web-Titel hängen
                if os.path.isdir(pp) and not all(e["pfad"].startswith(SAMMLUNG_ORDNER + "/") for e in eintraege):
                    for m in os.listdir(pp):
                        i0 = info_lesen(os.path.join(pp, m))
                        if i0.get("url") and i0.get("titel"):
                            modelle[m] = i0["titel"]
                # Ordner/Datei, deren Name genau der Anfang eines Modelltitels ist (z. B. „RB90“ → „RB90 Serie …“)
                vorab = {}
                for e in list(eintraege):
                    st = sauber(nas_titel(e["name"])).lower()
                    treffer = [m for m, t in modelle.items() if len(st) >= 3 and (t.lower() + " ").startswith(st + " ")]
                    if len(treffer) == 1:
                        vorab.setdefault(treffer[0], []).append(e)
                        eintraege = [x for x in eintraege if x is not e]
                zuordnung = nas_zuordnen_3dsets(eintraege, modelle) if modelle and eintraege else {None: eintraege}
                for m, l in vorab.items():
                    zuordnung.setdefault(m, []).extend(l)
                paare = [(k, l) for k, l in zuordnung.items() if k]
                buendel = {}
                for e in zuordnung.get(None, []):
                    buendel.setdefault(sauber(nas_titel(e["name"])).lower(), []).append(e)
                platz = {}
                if os.path.isdir(pp) and all(e["pfad"].startswith(SAMMLUNG_ORDNER + "/") for e in eintraege):
                    for m0 in os.listdir(pp):
                        i0 = info_lesen(os.path.join(pp, m0))
                        if i0.get("platzhalter"):
                            platz[m0] = i0.get("titel") or m0
                for l in buendel.values():
                    name = sauber(nas_titel(l[0]["name"]))
                    if platz and not os.path.isdir(os.path.join(pp, name)):
                        for m0, t0 in platz.items():
                            if cults_treffer(huebscher_titel(name), [{"name": t0}]):
                                info_setzen(os.path.join(pp, m0), platzhalter=None)
                                name = m0
                                break
                    paare.append((name, l))
            geschrieben = set()
            for m, l in paare:
                geschrieben.add(sauber(m))
                for e in l:
                    if e["ordner"] and "inhalt" not in e:
                        e["inhalt"] = nas_inhalt(nas, e["pfad"])
                o = pfad(p, m)
                war_da = os.path.isdir(o)
                os.makedirs(os.path.join(o, "Daten"), exist_ok=True)
                i = info_lesen(o)
                l = sorted(l, key=lambda e: (nas_version(e["name"]), e["zeit"]), reverse=True)
                versionen = [v for v in (nas_version(e["name"]) for e in l) if v]
                eigene = "v" + ".".join(map(str, max(versionen))) if versionen else ""
                aktuell = version_tupel(i.get("version") or "")
                cl = i.get("changelog") or []
                if cl and version_tupel(cl[0].get("name") or ""):
                    aktuell = version_tupel(cl[0]["name"])  # neu berechnen (ältere Einträge lasen z. B. „V8“ als Version)
                    if i.get("version") != "v" + ".".join(map(str, aktuell)):
                        info_setzen(o, version="v" + ".".join(map(str, aktuell)))
                werte = {"nas": [{"name": e["name"], "pfad": e["pfad"], "groesse": e["groesse"], "zeit": e["zeit"],
                                  "ordner": e["ordner"], "inhalt": e.get("inhalt") or [], "version": "v" + ".".join(map(str, nas_version(e["name"]))) if nas_version(e["name"]) else ""}
                                 for e in l],
                         "eigene_version": eigene or None,
                         "eigene_veraltet": bool(versionen and aktuell and version_kleiner(max(versionen), aktuell)) or None}
                if not war_da:
                    werte.update(titel=nas_titel(l[0]["name"]), autor="3D Sets" if p == "3D Sets" else g,
                                 gespeichert=time.strftime("%Y-%m-%d %H:%M"), quelle="DsCLoud")
                    neu += 1
                else:
                    zugeordnet += 1
                info_setzen(o, **werte)
                if mit_vorschau and not war_da or mit_vorschau and not dateien(os.path.join(o, "Bilder")):
                    a["schritt"] = f"{p}: {m} – Vorschaubilder …"
                    try:
                        nas_vorschau(nas, o, l)
                    except Exception as ex:
                        print("Vorschau fehlgeschlagen:", m, ex, flush=True)
            weg = aufraeumen_nas(p, geschrieben)
            if weg:
                print(f"DsCLoud: {weg} veraltete Einträge in {p} aufgeräumt", flush=True)
        if cults_paare:
            zugeordnet += cults_schreiben(nas, cults_paare)
        for (p2, m2), l in fest_paare.items():
            o = pfad(p2, m2)
            pfade = {e["pfad"] for e in l}
            alt = [x for x in (info_lesen(o).get("nas") or []) if x.get("pfad") not in pfade and "/Cults/" not in (x.get("pfad") or "")
                   and not any(x.get("pfad") == q for q in fest)]
            cults = [x for x in (info_lesen(o).get("nas") or []) if "/Cults/" in (x.get("pfad") or "")]
            for e in l:
                if e["ordner"] and "inhalt" not in e:
                    e["inhalt"] = nas_inhalt(nas, e["pfad"])
            info_setzen(o, nas=alt + cults + [{"name": e["name"], "pfad": e["pfad"], "groesse": e["groesse"], "zeit": e["zeit"],
                                                "ordner": e["ordner"], "inhalt": e.get("inhalt") or [],
                                                "version": "v" + ".".join(map(str, nas_version(e["name"]))) if nas_version(e["name"]) else ""} for e in l])
            zugeordnet += 1
    try:
        designer_sammlungen()
    except Exception as ex:
        print("Designer-Seiten:", ex, flush=True)
    text = f"DsCLoud eingelesen: {neu} Modelle neu, {zugeordnet} vorhandenen zugeordnet"
    if a:
        a.update(status="fertig", schritt=text, plattform="3D Sets", modell="")
    print(text, flush=True)
    return text


def cults_abfrage(query, zugang=None):
    """Cults-GraphQL (nur lesen) mit Benutzername + API-Schlüssel."""
    import base64
    z = zugang or (konten_lesen().get("cults") or {})
    if not z.get("user") or not z.get("key"):
        raise RuntimeError("Cults-Konto nicht verbunden")
    req = urllib.request.Request("https://cults3d.com/graphql", data=json.dumps({"query": query}).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA,
                                          "Authorization": "Basic " + base64.b64encode(f'{z["user"]}:{z["key"]}'.encode()).decode()})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError("Cults lehnt ab (Benutzername oder Schlüssel falsch?)" if e.code == 401 else f"Cults-Fehler {e.code}")
    if d.get("errors"):
        raise RuntimeError("Cults: " + "; ".join(x.get("message", "") for x in d["errors"])[:300])
    return d["data"]


def cults_text_html(t):
    """Cults-Beschreibung (Text mit [link](url)) in sauberes HTML."""
    import html as h
    t = h.escape(t or "")
    t = re.sub(r"\[creation [^\]]+\]", "", t)
    t = re.sub(r"\[([^\]]{1,80})\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', t)
    t = re.sub(r"(?<![\"=])(https?://[^\s<]+)", r'<a href="\1">\1</a>', t)
    absaetze = [a.strip().replace("\r", "").replace("\n", "<br>") for a in re.split(r"(?:\r?\n){2,}", t) if a.strip()]
    return "".join(f"<p>{a}</p>" for a in absaetze)


CULTS_FELDER = """name(locale:DE) url(locale:DE) slug description(locale:DE) tags(locale:DE) updatedAt publishedAt
    illustrations{imageUrl} creator{nick} license{name(locale:DE)} price(currency:EUR){cents}"""


def katalog_cults(aid):
    """Alle Cults-Käufe und -Downloads (Bestellungen) einlesen. Lädt keine Modelldateien (die API bietet keine)."""
    a = AUFTRAEGE[aid]
    try:
        a["schritt"] = "Cults-Bestellungen werden geholt …"
        modelle, off = [], 0
        while True:
            d = cults_abfrage("{myself{ordersBatch(limit:50,offset:%d){total results{createdAt price{cents} lines{creation{%s}}}}}}" % (off, CULTS_FELDER))
            b = d["myself"]["ordersBatch"]
            for o in b["results"]:
                for l in o.get("lines") or []:
                    if l.get("creation"):
                        modelle.append(dict(l["creation"], gekauft=o["createdAt"][:10]))
            off += 50
            if off >= b["total"] or not b["results"]:
                break
        gruppen = {g.lower(): g for g in os.listdir(DATEN) if not g.startswith(".") and os.path.isdir(os.path.join(DATEN, g))}
        vorhanden = {}
        for g in gruppen.values():
            for m in os.listdir(os.path.join(DATEN, g)):
                u = info_lesen(os.path.join(DATEN, g, m)).get("url", "")
                if "cults3d.com" in u:
                    vorhanden[u.split("/")[-1]] = (g, m)
        neu = 0
        for k, c in enumerate(modelle, 1):
            titel = (c.get("name") or "").strip()
            a["schritt"] = f"{k}/{len(modelle)}: {titel} …"
            nick = (c.get("creator") or {}).get("nick") or ""
            p, m = vorhanden.get(c.get("slug") or "-") or (gruppen.get(nick.lower(), "Cults 3D"), sauber(titel))
            o = pfad(p, m)
            war_da = os.path.isdir(o)
            os.makedirs(os.path.join(o, "Daten"), exist_ok=True)
            bilder = [i["imageUrl"] for i in c.get("illustrations") or [] if i.get("imageUrl")]
            if not any(d2["name"].startswith("galerie_") for d2 in dateien(os.path.join(o, "Bilder"))):
                bilder_laden(bilder[:40], os.path.join(o, "Bilder"))
            beschr = cults_text_html(c.get("description"))
            guides = list(dict.fromkeys(re.findall(r"https://docs\.google\.com/presentation/d/([\w-]{20,})", c.get("description") or "")))
            preis = ((c.get("price") or {}).get("cents") or 0) / 100
            info_schreiben(o, url=c.get("url"), titel=titel, autor=nick, beschreibung=beschr,
                           tags=(c.get("tags") or [])[:20] + ([("kostenlos" if not preis else f"{preis:.2f} €".replace(".", ","))]),
                           gespeichert=time.strftime("%Y-%m-%d %H:%M"), stand=c.get("updatedAt"), quelle="Cults",
                           gekauft=c.get("gekauft"), lizenz=(c.get("license") or {}).get("name"),
                           anleitung=f"https://docs.google.com/presentation/d/{guides[0]}/edit" if guides else None)
            for j, gid in enumerate(guides[:3]):
                name = "Bauanleitung – " + titel + (f" ({j + 1})" if len(guides) > 1 else "")
                if not os.path.exists(os.path.join(o, "Daten", sauber(name) + ".pdf")):
                    a["schritt"] = f"{k}/{len(modelle)}: Bauanleitung für {titel} …"
                    try:
                        anleitung_laden(gid, os.path.join(o, "Daten"), name)
                    except Exception as e:
                        print("Cults-Anleitung nicht geladen:", titel, e, flush=True)
            neu += not war_da
            time.sleep(0.5)
        a.update(status="fertig", schritt=f"Cults: {len(modelle)} Modelle eingelesen ({neu} neu)", plattform="Cults 3D", modell="")
    except Exception as e:
        a.update(status="fehler", schritt="Cults fehlgeschlagen: " + str(e))


KONTEN = os.path.join(DATEN, ".konten.json")
KONTO_SPERRE = threading.Lock()


def konten_lesen():
    try:
        with open(KONTEN, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def konten_schreiben(k):
    with KONTO_SPERRE:
        tmp = KONTEN + ".tmp"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(k, f)
        os.replace(tmp, KONTEN)


def konten_status():
    k = konten_lesen()
    mw = k.get("makerworld") or {}
    return {"makerworld": {"verbunden": bool(mw.get("token")), "name": mw.get("name", ""), "geprueft": mw.get("geprueft", "")},
            "printables": {"bald": True},
            "gdrive": {"links": [l["name"] for l in (k.get("gdrive") or {}).get("links") or []]},
            "dropbox": {"verbunden": bool((k.get("dropbox") or {}).get("refresh")), "links": [l["name"] for l in (k.get("dropbox") or {}).get("links") or []]},
            "cults": {"verbunden": bool((k.get("cults") or {}).get("key")), "name": (k.get("cults") or {}).get("name", ""),
                      "geprueft": (k.get("cults") or {}).get("geprueft", "")}}


def mw_anfrage(url, token, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json",
                                               "Authorization": "Bearer " + token, "Cookie": "token=" + token})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except Exception as e:
        return 0, {"error": "nicht erreichbar: %s" % e}


def mw_verbinden(token):
    token = (token or "").strip().strip('"')
    t = re.search(r"(?:^|;\s*)token=([^;\s]+)", token)
    if t:
        token = t.group(1)
    if len(token) < 20:
        raise ValueError("Das sieht nicht wie ein MakerWorld-Token aus.")
    code, d = mw_anfrage("https://api.bambulab.com/v1/user-service/my/profile", token)
    if code == 0:
        raise ValueError("MakerWorld ist gerade nicht erreichbar – später nochmal versuchen.")
    if code != 200:
        raise ValueError("MakerWorld hat den Token abgelehnt (%s). Ist er abgelaufen oder unvollständig?" % code)
    name = d.get("name") or d.get("handle") or d.get("account") or str(d.get("uid", ""))
    k = konten_lesen()
    k["makerworld"] = {"token": token, "name": name, "geprueft": time.strftime("%Y-%m-%d %H:%M")}
    konten_schreiben(k)
    return name


BAMBU = "https://api.bambulab.com/v1/user-service"
ANMELDUNG = {}  # email -> {"tfa": key, "zeit": t}  (Passwort wird nie gespeichert)


def bambu_post(url, daten):
    req = urllib.request.Request(url, json.dumps(daten).encode(), {"User-Agent": UA, "Content-Type": "application/json",
                                                                    "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}"), r.headers
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}"), e.headers
        except ValueError:
            return e.code, {}, e.headers
    except Exception as e:
        return 0, {"message": "nicht erreichbar: %s" % e}, {}


def bambu_fehler(code, d):
    return "Bambu: " + str(d.get("message") or d.get("error") or d.get("msg") or f"Fehler {code}")


def mw_anmelden(email, passwort=None, code=None):
    """Anmeldung beim Bambu-Konto (MakerWorld): Passwort, Code per E-Mail oder 2FA. Gibt ('fertig', name) oder ('code'|'tfa', text)."""
    email = (email or "").strip()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise ValueError("Bitte die E-Mail deines Bambu-Kontos eingeben.")
    offen = ANMELDUNG.get(email) or {}
    if code and offen.get("tfa"):
        c, d, kopf = bambu_post("https://bambulab.com/api/sign-in/tfa", {"tfaKey": offen["tfa"], "tfaCode": code.strip()})
        token = d.get("accessToken") or d.get("token") or ""
        if not token:
            for z in (kopf.get_all("Set-Cookie") if hasattr(kopf, "get_all") else []) or []:
                t = re.match(r"token=([^;]+)", z)
                if t:
                    token = t.group(1)
        if not token:
            raise ValueError(bambu_fehler(c, d))
    elif code:
        c, d, _ = bambu_post(BAMBU + "/user/login", {"account": email, "code": code.strip()})
        token = d.get("accessToken")
        if not token:
            raise ValueError(bambu_fehler(c, d) + " – Code falsch oder abgelaufen?")
    else:
        if not passwort:
            raise ValueError("Bitte das Passwort eingeben.")
        c, d, _ = bambu_post(BAMBU + "/user/login", {"account": email, "password": passwort, "apiError": ""})
        token = d.get("accessToken")
        art = d.get("loginType") or ""
        if not token and art == "verifyCode":
            c2, d2, _ = bambu_post(BAMBU + "/user/sendemail/code", {"email": email, "type": "codeLogin"})
            if c2 not in (200, 201, 204):
                raise ValueError(bambu_fehler(c2, d2))
            ANMELDUNG[email] = {"zeit": time.time()}
            return "code", f"Bambu hat dir einen Code an {email} geschickt."
        if not token and art == "tfa":
            ANMELDUNG[email] = {"tfa": d.get("tfaKey"), "zeit": time.time()}
            return "tfa", "Bitte den Code aus deiner Authenticator-App eingeben."
        if not token:
            raise ValueError(bambu_fehler(c, d) + " – E-Mail oder Passwort falsch?")
    ANMELDUNG.pop(email, None)
    return "fertig", mw_verbinden(token)


def mw_profil_laden(o, profil_id):
    """3MF eines MakerWorld-Druckprofils mit dem eigenen Konto herunterladen."""
    token = (konten_lesen().get("makerworld") or {}).get("token")
    if not token:
        raise RuntimeError("MakerWorld ist nicht verbunden (oben auf „Konten“).")
    code, d = mw_anfrage(f"https://makerworld.com/api/v1/design-service/instance/{int(profil_id)}/f3mf?type=download", token)
    if code in (401, 403):
        raise RuntimeError("MakerWorld: " + (d.get("error") or "Anmeldung abgelaufen") + " – bitte unter „Konten“ neu verbinden.")
    if code != 200 or not d.get("url"):
        raise RuntimeError("MakerWorld hat keinen Download geliefert (%s %s)" % (code, d.get("error", "")))
    name = sauber(d.get("name") or f"profil_{profil_id}")
    if not name.lower().endswith(".3mf"):
        name += ".3mf"
    ziel = os.path.join(o, "Daten")
    os.makedirs(ziel, exist_ok=True)
    # Gleicher Dateiname bei verschiedenen Profilen (z. B. AMS / ohne AMS) → Profil-ID anhängen statt überschreiben
    belegt = {n: k for k, n in (info_lesen(o).get("geladen") or {}).items()}
    if name in belegt and belegt[name] != str(int(profil_id)):
        name = name[:-4] + f"_{int(profil_id)}.3mf"
    datei = os.path.join(ziel, name)
    req = urllib.request.Request(d["url"], headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r, open(datei + ".laden", "wb") as f:
        shutil.copyfileobj(r, f, 1024 * 1024)
    os.replace(datei + ".laden", datei)
    geladen = dict(info_lesen(o).get("geladen") or {})
    geladen[str(int(profil_id))] = name
    info_setzen(o, geladen=geladen)
    try:
        stl_aus_3mf(datei, ziel)
    except Exception as e:
        print("STL aus 3MF fehlgeschlagen:", name, e, flush=True)
    return name


def mw_alle_laden(o, a=None):
    """Alle Druckprofile (z. B. „No AMS“ und „AMS“) als 3MF laden, die noch nicht im Ordner sind."""
    i = info_lesen(o)
    schon = set((i.get("geladen") or {}).keys())
    offen = [x for x in i.get("profile") or [] if x.get("id") and str(int(x["id"])) not in schon]
    namen, fehler = [], []
    for k, x in enumerate(offen, 1):
        if a is not None:
            a["schritt"] = f"Druckprofil {k} von {len(offen)} (3MF): {x.get('titel') or x['id']} …"
        try:
            namen.append(mw_profil_laden(o, x["id"]))
        except Exception as e:
            fehler.append(f"{x.get('titel') or x['id']}: {e}")
            if "neu verbinden" in str(e) or "nicht verbunden" in str(e):
                break
    return namen, fehler


def profil_auftrag(aid, p, m, profil_id):
    a = AUFTRAEGE[aid]
    try:
        if str(profil_id) == "alle":
            namen, fehler = mw_alle_laden(pfad(p, m), a)
            if not namen and fehler:
                raise RuntimeError("; ".join(fehler))
            text = (f"{len(namen)} Druckprofil{'e' if len(namen) != 1 else ''} gespeichert" if namen else "Alle Druckprofile sind schon geladen")
            if fehler:
                text += " – nicht geladen: " + "; ".join(fehler)
            return a.update(status="fertig", schritt=text, plattform=sauber(p), modell=sauber(m))
        a["schritt"] = "3MF wird geladen …"
        name = mw_profil_laden(pfad(p, m), profil_id)
        a.update(status="fertig", schritt=f"{name} gespeichert", plattform=sauber(p), modell=sauber(m))
    except Exception as e:
        a.update(status="fehler", schritt=str(e), plattform=sauber(p), modell=sauber(m))


def teile_aus_3mf(quelle):
    """Liste (Name, Dreiecke) je Teil auf der Platte, Koordinaten wie im Slicer."""
    import xml.etree.ElementTree as ET
    NS = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
    PR = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}"
    with zipfile.ZipFile(quelle) as z:
        modelle = {}

        def lese(pfad):
            if pfad in modelle:
                return modelle[pfad]
            objs = {}
            with z.open(pfad.lstrip("/")) as f:
                for _, el in ET.iterparse(f):
                    if el.tag == NS + "object":
                        o = {"name": el.get("name") or "", "mesh": None, "comp": []}
                        mesh = el.find(NS + "mesh")
                        if mesh is not None:
                            v = [(float(x.get("x")), float(x.get("y")), float(x.get("z"))) for x in mesh.iter(NS + "vertex")]
                            t = [(int(x.get("v1")), int(x.get("v2")), int(x.get("v3"))) for x in mesh.iter(NS + "triangle")]
                            o["mesh"] = (v, t)
                        comps = el.find(NS + "components")
                        if comps is not None:
                            for c in comps.findall(NS + "component"):
                                o["comp"].append((c.get(PR + "path") or pfad, c.get("objectid"), c.get("transform")))
                        objs[el.get("id")] = o
                        el.clear()
            modelle[pfad] = objs
            return objs

        def matrix(t):
            if not t:
                return (1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0)
            return tuple(float(x) for x in t.split())

        def mal(a, b):  # erst a, dann b (3MF: Zeilenvektor * M)
            r = []
            for i in range(4):
                zeile = a[i * 3:i * 3 + 3] if i < 3 else a[9:12]
                for j in range(3):
                    s_ = zeile[0] * b[j] + zeile[1] * b[3 + j] + zeile[2] * b[6 + j]
                    if i == 3:
                        s_ += b[9 + j]
                    r.append(s_)
            return tuple(r)

        def dreiecke(pfad, oid, m, aus, tiefe=0):
            o = lese(pfad).get(oid)
            if not o or tiefe > 8:
                return
            if o["mesh"]:
                v, t = o["mesh"]
                tv = [(x * m[0] + y * m[3] + zz * m[6] + m[9], x * m[1] + y * m[4] + zz * m[7] + m[10],
                       x * m[2] + y * m[5] + zz * m[8] + m[11]) for x, y, zz in v]
                aus.extend((tv[a], tv[b], tv[c]) for a, b, c in t)
            for cp, cid, ct in o["comp"]:
                dreiecke(cp, cid, mal(matrix(ct), m), aus, tiefe + 1)

        haupt = "3D/3dmodel.model"
        lese(haupt)
        bambu_namen = {}  # Bambu Studio legt die Teilenamen in model_settings.config ab
        try:
            with z.open("Metadata/model_settings.config") as f:
                for o in ET.parse(f).getroot().iter("object"):
                    for md in o.findall("metadata"):
                        if md.get("key") == "name" and md.get("value"):
                            bambu_namen[o.get("id")] = md.get("value")
                            break
        except (KeyError, ET.ParseError):
            pass
        with z.open(haupt) as f:
            wurzel = ET.parse(f).getroot()
        teile = []
        items = wurzel.find(NS + "build")
        for nr, it in enumerate(items.findall(NS + "item") if items is not None else [], 1):
            oid = it.get("objectid")
            tri = []
            dreiecke(it.get(PR + "path") or haupt, oid, matrix(it.get("transform")), tri)
            if tri:
                name = bambu_namen.get(oid) or lese(it.get(PR + "path") or haupt).get(oid, {}).get("name") or f"Teil {nr}"
                teile.append((name, tri))
        return teile


def stl_schreiben(f, tri, auf_null=True):
    import struct
    mx = my = mz = 0.0
    if auf_null and tri:
        mx = min(min(p[0] for p in d) for d in tri); my = min(min(p[1] for p in d) for d in tri)
        mz = min(min(p[2] for p in d) for d in tri)
    f.write(b"ModelBrowser STL".ljust(80, b" "))
    f.write(struct.pack("<I", len(tri)))
    for a, b, c in tri:
        a = (a[0] - mx, a[1] - my, a[2] - mz); b = (b[0] - mx, b[1] - my, b[2] - mz); c = (c[0] - mx, c[1] - my, c[2] - mz)
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        l = (nx * nx + ny * ny + nz * nz) ** 0.5 or 1.0
        f.write(struct.pack("<12fH", nx / l, ny / l, nz / l, *a, *b, *c, 0))


def stl_aus_3mf(quelle, ziel_ordner):
    """Jedes Teil einer 3MF als binäre STL speichern – gleiche Teile nur einmal, mit Anzahl im Namen
    (z. B. „Eiswürfel (47×).stl“). Gibt die Dateinamen zurück."""
    basis = os.path.splitext(os.path.basename(quelle))[0]
    teile = {}  # Inhalt → [Name, Anzahl, Dreiecke]
    for name, tri in teile_aus_3mf(quelle):
        buf = io.BytesIO()
        stl_schreiben(buf, tri)
        roh = buf.getvalue()
        k = hashlib.sha1(roh[84:]).hexdigest()
        if k in teile:
            teile[k][1] += 1
        else:
            teile[k] = [name, 1, roh]
    namen, gemacht = set(), []
    for name, anzahl, roh in teile.values():
        stamm = sauber(f"{basis} - {sauber(name)}") + (f" ({anzahl}×)" if anzahl > 1 else "")
        datei, n = stamm, 2
        while datei.lower() in namen:
            datei = f"{stamm} ({n})"; n += 1
        namen.add(datei.lower())
        ziel = os.path.join(ziel_ordner, datei + ".stl")
        with open(ziel + ".tmp", "wb") as f:
            f.write(roh)
        os.replace(ziel + ".tmp", ziel)
        gemacht.append(datei + ".stl")
    return gemacht


def doppelte_entfernen(ordner, papierkorb):
    """Dateien mit gleichem Inhalt: nur die mit dem kürzesten Namen behalten, den Rest in den Papierkorb."""
    gruppen = {}
    for n in os.listdir(ordner):
        f = os.path.join(ordner, n)
        if os.path.isfile(f) and not n.startswith("."):
            gruppen.setdefault(os.path.getsize(f), []).append(n)
    weg = 0
    for namen in gruppen.values():
        if len(namen) < 2:
            continue
        nach_inhalt = {}
        for n in namen:
            h = hashlib.sha1()
            with open(os.path.join(ordner, n), "rb") as d:
                for stueck in iter(lambda: d.read(1 << 20), b""):
                    h.update(stueck)
            nach_inhalt.setdefault(h.hexdigest(), []).append(n)
        for gleich in nach_inhalt.values():
            gleich.sort(key=lambda x: (len(x), x))
            for n in gleich[1:]:
                os.makedirs(papierkorb, exist_ok=True)
                shutil.move(os.path.join(ordner, n), os.path.join(papierkorb, n))
                weg += 1
    return weg


def vorschau_stl(quelle):
    """Ganze 3MF als eine STL für die 3D-Ansicht (zwischengespeichert)."""
    st = os.stat(quelle)
    schluessel = hashlib.sha1(f"{quelle}|{st.st_size}|{st.st_mtime}".encode()).hexdigest()
    cache = os.path.join(DATEN, ".cache")
    os.makedirs(cache, exist_ok=True)
    ziel = os.path.join(cache, schluessel + ".stl")
    if not os.path.exists(ziel):
        alle = [d for _, tri in teile_aus_3mf(quelle) for d in tri]
        with open(ziel + ".tmp", "wb") as f:
            stl_schreiben(f, alle)
        os.replace(ziel + ".tmp", ziel)
    return ziel


# ---- Vorschau im Mesh2STEP-Stil: Datei als Netz (STL) und kleines Bild dazu
NETZ_SPERRE = threading.Semaphore(1)  # 3MF und STEP umwandeln braucht viel Speicher: immer nur eine zurzeit
NETZ_ENDUNGEN = (".stl", ".3mf", ".step", ".stp")
NETZ_GRENZE = {".stl": 400_000_000, ".3mf": 150_000_000, ".step": 80_000_000, ".stp": 80_000_000}


def netz_datei(q):
    """Pfad der gemeinten Datei: n = NAS-Bereich, s = DsCLoud-Verknüpfung eines Modells, sonst p/m/d = Datei im Modell."""
    try:
        if q.get("n"):
            f = such_pfad(q["n"])
        elif q.get("s"):
            if not nas_pfad_ok(q["s"]):
                return None
            f = os.path.realpath(LokalNas()._p(q["s"]))
            if not any(f.startswith(os.path.realpath(w) + os.sep) for w in (NAS_LOKAL, SAMMLUNG_LOKAL)):
                return None
        else:
            f = os.path.join(pfad(q.get("p"), q.get("m")), "Daten", sauber(q.get("d")))
        return f if f.lower().endswith(NETZ_ENDUNGEN) and os.path.isfile(f) else None
    except (ValueError, OSError):
        return None


def netz_schluessel(f):
    st = os.stat(f)
    return hashlib.sha1(f"{f}|{st.st_size}|{st.st_mtime}".encode()).hexdigest()


def netz_holen(f):
    """Pfad einer STL mit der ganzen Datei (3MF und STEP werden umgewandelt und zwischengespeichert)."""
    endung = os.path.splitext(f)[1].lower()
    if os.path.getsize(f) > NETZ_GRENZE[endung]:
        raise ValueError("Die Datei ist zu groß für die Vorschau.")
    if endung == ".stl":
        return f
    with NETZ_SPERRE:
        if endung == ".3mf":
            return vorschau_stl(f)
        cache = os.path.join(DATEN, ".cache")
        os.makedirs(cache, exist_ok=True)
        ziel = os.path.join(cache, netz_schluessel(f) + ".stl")
        if not os.path.exists(ziel):
            with open(f, "rb") as h:
                roh = h.read()
            req = urllib.request.Request(SCHNITTWERK + "/api/steplesen?defl=0.05", data=roh, method="POST",
                                         headers={"Content-Type": "application/octet-stream"})
            with urllib.request.urlopen(req, timeout=180) as a:
                netz = a.read()
            with open(ziel + ".tmp", "wb") as h:
                h.write(netz)
            os.replace(ziel + ".tmp", ziel)
        return ziel


def netzbild_speichern(f, roh):
    from PIL import Image
    ordner = os.path.join(DATEN, ".netzbilder")
    os.makedirs(ordner, exist_ok=True)
    ziel = os.path.join(ordner, netz_schluessel(f) + "-sl.jpg")
    b = Image.open(io.BytesIO(roh))
    if b.width * b.height > 16_000_000:
        raise ValueError("Bild zu groß")
    b = b.convert("RGBA")
    b.thumbnail((320, 320))
    grund = Image.new("RGB", (max(b.size),) * 2, (15, 31, 22))
    grund.paste(b, ((grund.width - b.width) // 2, (grund.height - b.height) // 2), b)
    tmp = ziel + "." + uuid.uuid4().hex[:6]
    grund.save(tmp, "JPEG", quality=86)
    os.replace(tmp, ziel)
    return ziel


def netzbild(f):
    """Gespeichertes Vorschaubild; bei 3MF notfalls das farbige Plattenbild aus der Datei. Sonst None."""
    ziel = os.path.join(DATEN, ".netzbilder", netz_schluessel(f) + "-sl.jpg")
    if os.path.exists(ziel):
        return ziel
    if f.lower().endswith(".3mf"):
        try:
            with zipfile.ZipFile(f) as z:
                namen = [i for i in z.infolist() if re.search(r"(plate_\d+|thumbnail[^/]*)\.png$", i.filename, re.I) and
                         "small" not in i.filename.lower() and 500 < i.file_size < 8_000_000]
                namen.sort(key=lambda i: (not i.filename.lower().endswith("plate_1.png"), -i.file_size))
                if namen:
                    return netzbild_speichern(f, z.read(namen[0]))
        except Exception as e:
            print("Vorschaubild 3MF:", os.path.basename(f), e, flush=True)
    return None


def stl_auftrag(aid, p, m, datei):
    a = AUFTRAEGE[aid]
    try:
        o = pfad(p, m)
        q = os.path.join(o, "Daten", sauber(datei))
        if not os.path.isfile(q) or not q.lower().endswith(".3mf"):
            raise RuntimeError("3MF-Datei nicht gefunden")
        a["schritt"] = "STL wird erzeugt …"
        namen = stl_aus_3mf(q, os.path.join(o, "Daten"))
        if not namen:
            raise RuntimeError("In der 3MF wurden keine Teile gefunden.")
        a.update(status="fertig", schritt=f"{len(namen)} STL-Datei(en) erzeugt", plattform=sauber(p), modell=sauber(m))
    except Exception as e:
        a.update(status="fehler", schritt="STL: " + str(e), plattform=sauber(p), modell=sauber(m))


EINST = os.path.join(DATEN, ".einstellungen.json")
SITZ = os.path.join(DATEN, ".sitzungen.json")
VERSUCHE = {}
OFFEN = {("GET", "/"), ("GET", "/index.html"), ("GET", "/gesund"), ("GET", "/api/status"),
         ("POST", "/api/anmelden"), ("POST", "/api/import"), ("POST", "/api/import_seite"), ("PUT", "/api/import_seite"),
         ("POST", "/api/import_datei"), ("PUT", "/api/import_datei"),
         ("GET", "/icon.svg"), ("GET", "/icon-180.png"), ("GET", "/icon-512.png")}


def json_lesen(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def json_schreiben(pfad, daten):
    tmp = pfad + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(daten, f)
    os.replace(tmp, pfad)


def pin_hash(pin, salz):
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salz), 200000).hex()


def sitzung_neu():
    t = secrets.token_urlsafe(32)
    s = {k: v for k, v in json_lesen(SITZ).items() if v > time.time()}
    s[hashlib.sha256(t.encode()).hexdigest()] = time.time() + 180 * 86400
    json_schreiben(SITZ, s)
    return t


# ---------- SchichtLohn: Filament aus der 3MF und Lager-Abgleich ----------
FIL_ZWISCHEN, LAGER_ZWISCHEN = {}, {"zeit": 0, "liste": None}


def filamente_aus_3mf(datei):
    """Filamente einer 3MF: [{hex, typ, id (Bambu-Filament-ID), gramm}] – Gramm aus dem Slicer-Ergebnis (slice_info), sonst nur Farben."""
    st = os.stat(datei)
    k = (datei, st.st_size, st.st_mtime)
    if k in FIL_ZWISCHEN:
        return FIL_ZWISCHEN[k]
    import xml.etree.ElementTree as ET
    fil = {}
    with zipfile.ZipFile(datei) as z:
        namen = set(z.namelist())
        if "Metadata/slice_info.config" in namen:
            for el in ET.fromstring(z.read("Metadata/slice_info.config")).iter("filament"):
                fid = el.get("id") or str(len(fil) + 1)
                e = fil.setdefault(fid, {"hex": (el.get("color") or "")[:7].lower(), "typ": el.get("type") or "",
                                         "id": el.get("tray_info_idx") or "", "gramm": 0.0})
                try:
                    e["gramm"] += float(el.get("used_g") or 0)
                except ValueError:
                    pass
        if not fil and "Metadata/project_settings.config" in namen:
            try:
                ps = json.loads(z.read("Metadata/project_settings.config"))
                farben, typen, ids = ps.get("filament_colour") or [], ps.get("filament_type") or [], ps.get("filament_ids") or []
                for n, c in enumerate(farben):
                    fil[str(n + 1)] = {"hex": str(c)[:7].lower(), "typ": typen[n] if n < len(typen) else "",
                                       "id": ids[n] if n < len(ids) else "", "gramm": None}
            except ValueError:
                pass
    erg = [dict(v, gramm=round(v["gramm"]) if v["gramm"] is not None else None) for v in fil.values()
           if v["gramm"] is None or v["gramm"] > 0.05]
    FIL_ZWISCHEN[k] = erg
    return erg


MW_DESIGN_ZWISCHEN = {}


def mw_profil_filamente(url, pid):
    """Filament je Druckprofil von MakerWorld (Typ, Farbe, Gramm) – 1 Stunde zwischengespeichert."""
    t = re.search(r"makerworld\.com/(?:[a-z-]+/)?models/(\d+)", url or "")
    if not t:
        return None
    z = MW_DESIGN_ZWISCHEN.get(t.group(1))
    if not z or time.time() - z[0] > 3600:
        req = urllib.request.Request(f"https://makerworld.com/api/v1/design-service/design/{t.group(1)}",
                                     headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            z = (time.time(), json.loads(r.read()))
        MW_DESIGN_ZWISCHEN[t.group(1)] = z
    for x in z[1].get("instances") or []:
        if str(x.get("id")) == str(pid) and x.get("instanceFilaments"):
            erg = []
            for f in x["instanceFilaments"]:
                try:
                    g = round(float(f.get("usedG") or 0))
                except ValueError:
                    g = None
                erg.append({"hex": str(f.get("color") or "")[:7].lower(), "typ": f.get("type") or "", "id": "", "gramm": g})
            return erg
    return None


def sl_lager():
    """Filamentlager aus SchichtLohn (1 Minute zwischengespeichert)."""
    z = LAGER_ZWISCHEN
    if z["liste"] is not None and time.time() - z["zeit"] < 60:
        return z["liste"]
    with urllib.request.urlopen(SL_URL + "/api/listen/todo.filament", timeout=10) as r:
        d = json.loads(r.read())
    erg = []
    for it in (d.get("items") if isinstance(d, dict) else d) or []:
        try:
            x = json.loads(it.get("description") or "{}")
        except ValueError:
            continue
        if not isinstance(x, dict) or x.get("typ"):
            continue
        try:
            gw = float(x.get("gewicht") or 1000) or 1000
            sp = int(float(x.get("spulen") or 0))
            rs = [float(r) for r in (x.get("reste") or []) if float(r) > 0][:max(sp, 0)]
        except (TypeError, ValueError):
            continue
        try:
            preis_kg = float(x.get("preis") or 0) / gw * 1000
        except (TypeError, ValueError):
            preis_kg = 0
        erg.append({"name": it.get("summary") or "", "material": str(x.get("material") or "").upper(), "hex": str(x.get("hex") or "").lower(),
                    "id": x.get("bambu_id") or "", "bestand": int(round((sp - len(rs)) * gw + sum(rs))) if sp > 0 else 0,
                    "preis_kg": round(preis_kg, 2) if preis_kg > 0 else None})
    z.update(zeit=time.time(), liste=erg)
    return erg


def farbabstand(a, b):
    try:
        x = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
        y = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    except (ValueError, IndexError, TypeError):
        return 999
    return sum((p - q) ** 2 for p, q in zip(x, y)) ** 0.5


def lager_abgleich(filamente, lager):
    erg = []
    for f in filamente:
        typ = (f.get("typ") or "").upper().split("-")[0].strip()
        kand = []
        for l in lager:
            if typ and l["material"] and not (l["material"].startswith(typ) or typ.startswith(l["material"])):
                continue
            ab = farbabstand(f["hex"], l["hex"])
            gleiche_id = bool(f.get("id") and l["id"] and f["id"] == l["id"])
            kand.append((0 if gleiche_id and ab < 45 else 1, ab, -l["bestand"], l))
        kand.sort(key=lambda t: t[:3])
        t = kand[0] if kand and kand[0][1] < 90 else None
        x = dict(f)
        if t:
            l = t[3]
            # gleiche Sorte in mehreren Einträgen (z. B. Spule + Refill) zusammenzählen
            summe = sum(k[3]["bestand"] for k in kand if k[3]["name"] == l["name"] or (l["id"] and k[3]["id"] == l["id"] and k[1] < 25))
            x["lager"] = {"name": l["name"], "hex": l["hex"], "bestand": summe, "genau": t[0] == 0 and t[1] < 25,
                          "preis_kg": l.get("preis_kg")}
            x["ok"] = f.get("gramm") is None or summe >= (f.get("gramm") or 0)
        else:
            x["lager"] = None
            x["ok"] = False
        erg.append(x)
    return erg


# ---------- Gleich berechnen: ungeslicte 3MF schätzen wie SchichtLohn (Volumen aus dem Netz, ohne Slicer) ----------
SLICE_LAUF = {}  # (Ordner, Datei) → "läuft"
SLICE_SPERRE = threading.Lock()
DICHTE = {"PLA": 1.24, "PETG": 1.27, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21, "PA": 1.14, "PC": 1.2, "PVA": 1.23}


def slice_stand(f):
    st = os.stat(f)
    return f"{st.st_size}-{int(st.st_mtime)}"


def _mat3(s_):
    a = [float(x) for x in str(s_ or "").split()]
    return a[:9] if len(a) == 12 else [1, 0, 0, 0, 1, 0, 0, 0, 1]


def _det3(m):
    return (m[0] * (m[4] * m[8] - m[5] * m[7]) - m[1] * (m[3] * m[8] - m[5] * m[6]) + m[2] * (m[3] * m[7] - m[4] * m[6]))


def _mul3(a, b):
    return [sum(a[i * 3 + k] * b[k * 3 + j] for k in range(3)) for i in range(3) for j in range(3)]


def schaetzung_3mf(datei):
    """Gramm und Minuten einer ungeslicten 3MF – gleiche Rechnung wie SchichtLohn: Außenhaut (Wanddicke) voll,
    Inneres mit der Füllung der Datei, mal Dichte; Zeit über 25 g/h plus 8 min."""
    vert_re = re.compile(rb'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"')
    tri_re = re.compile(rb'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"')
    with zipfile.ZipFile(datei) as z:
        namen = z.namelist()
        try:
            ps = json.loads(z.read("Metadata/project_settings.config"))
        except (KeyError, ValueError):
            ps = {}

        def pv(k):
            v = ps.get(k)
            v = v[0] if isinstance(v, list) and v else v
            try:
                return float(str(v).rstrip("%"))
            except (TypeError, ValueError):
                return None
        wl, lw = pv("wall_loops"), pv("inner_wall_line_width") or pv("line_width")
        wand = max(0.4, wl * lw) if wl and lw else 1.2
        fuellung = pv("sparse_infill_density")
        fuellung = 15.0 if fuellung is None else fuellung
        typ = str((ps.get("filament_type") or ["PLA"])[0]).upper().split("-")[0]
        dichte = DICHTE.get(typ, 1.24)
        objekte = {}
        for n in namen:
            if not n.lower().endswith(".model"):
                continue
            pfad_ = "/" + n.lstrip("/")
            roh = z.read(n)
            for block in roh.split(b"<object ")[1:]:
                mid = re.search(rb'id="(\d+)"', block)
                if not mid:
                    continue
                k = pfad_ + "#" + mid.group(1).decode()
                if b"<mesh" in block:
                    vs = [(float(a), float(b_), float(c)) for a, b_, c in vert_re.findall(block)]
                    vol = flaeche = 0.0
                    for t in tri_re.findall(block):
                        try:
                            (ax, ay, az), (bx, by, bz), (cx, cy, cz) = vs[int(t[0])], vs[int(t[1])], vs[int(t[2])]
                        except IndexError:
                            continue
                        vol += (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)) / 6
                        ux, uy, uz, wx, wy, wz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
                        flaeche += ((uy * wz - uz * wy) ** 2 + (uz * wx - ux * wz) ** 2 + (ux * wy - uy * wx) ** 2) ** 0.5 / 2
                    objekte[k] = {"vol": abs(vol), "flaeche": flaeche}
                else:
                    teile = []
                    for c in re.finditer(rb"<component ([^>]*)>", block):
                        at = dict(re.findall(rb'([\w:]+)="([^"]*)"', c.group(1)))
                        ziel = (at.get(b"p:path") or pfad_.encode()).decode()
                        teile.append(("/" + ziel.lstrip("/") + "#" + at.get(b"objectid", b"").decode(), _mat3(at.get(b"transform", b"").decode())))
                    objekte[k] = {"teile": teile}
        try:
            haupt = z.read("3D/3dmodel.model")
        except KeyError:
            haupt = b""
        bau = [("/3D/3dmodel.model#" + a.decode(), _mat3(t.decode())) for a, t in
               re.findall(rb'<item objectid="(\d+)"[^>]*?(?:transform="([^"]*)")?[^>]*>', haupt)]

    def stat(k, m, tiefe=0):
        o = objekte.get(k)
        if not o or tiefe > 8:
            return 0.0, 0.0
        if "vol" in o:
            d = abs(_det3(m))
            return o["vol"] * d, o["flaeche"] * d ** (2 / 3)
        v = f_ = 0.0
        for kk, mm in o["teile"]:
            a, b_ = stat(kk, _mul3(mm, m), tiefe + 1)
            v, f_ = v + a, f_ + b_
        return v, f_
    vol = flaeche = 0.0
    for k, m in bau:
        a, b_ = stat(k, m)
        vol, flaeche = vol + a, flaeche + b_
    if vol <= 0:
        raise ValueError("Im Modell ist kein Netz zum Schätzen")
    vcm = vol / 1000
    haut = min(vcm, flaeche * wand / 1000)
    gramm = (haut + (vcm - haut) * fuellung / 100) * dichte
    return {"gramm": round(gramm), "sekunden": int((gramm / 25 * 60 + 8) * 60)}


def slice_lauf(o, f):
    """Schätzung im Hintergrund rechnen und im Modell merken (große Netze brauchen ein paar Sekunden)."""
    name = os.path.basename(f)
    erg = {"stand": slice_stand(f), "geschaetzt": True}
    try:
        with SLICE_SPERRE:
            erg.update(schaetzung_3mf(f))
        print(f"Geschätzt: {name} – {erg['gramm']} g, {erg['sekunden'] // 60} min", flush=True)
    except Exception as e:
        erg["fehler"] = str(e)[:300]
        print("Schätzen:", name, e, flush=True)
    finally:
        SLICE_LAUF.pop((o, f), None)
    sl = info_lesen(o).get("slice") or {}
    sl[name] = erg
    info_setzen(o, slice=sl)


def slice_ergaenzen(o, f, fil):
    """Bei ungeslicten 3MF Gesamtgramm und Zeit schätzen (einmal, dann gemerkt). Gibt (Filamente, Zusatzangaben) zurück."""
    if fil and all(x.get("gramm") is not None for x in fil):
        return fil, {}
    s = (info_lesen(o).get("slice") or {}).get(os.path.basename(f))
    if s and s.get("stand") == slice_stand(f) and s.get("geschaetzt"):
        if s.get("fehler"):
            return fil, {"slice_fehler": s["fehler"]}
        return fil, {"gramm_gesamt": s.get("gramm"), "sekunden": s.get("sekunden"), "geschaetzt": True}
    if (o, f) not in SLICE_LAUF:
        SLICE_LAUF[(o, f)] = "läuft"
        threading.Thread(target=slice_lauf, args=(o, f), daemon=True).start()
    return fil, {"slicen": True}


# ---------- Mesh2STEP (über den Schnittwerk-Server auf dem NUC) ----------
def step_auftrag(aid, p, m, datei):
    a = AUFTRAEGE[aid]
    try:
        o = pfad(p, m)
        q = os.path.join(o, "Daten", sauber(datei))
        if not os.path.isfile(q) or not re.search(r"\.(stl|3mf)$", q, re.I):
            raise RuntimeError("STL- oder 3MF-Datei nicht gefunden")
        a["schritt"] = "Wird an Mesh2STEP geschickt …"
        with open(q, "rb") as f:
            roh = f.read()
        stamm = os.path.splitext(os.path.basename(q))[0]

        def schicken(pfad_, daten, timeout=600):
            req = urllib.request.Request(SCHNITTWERK + pfad_ + "?name=" + urllib.parse.quote(stamm), data=daten, method="POST",
                                         headers={"Content-Type": "application/octet-stream"})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return r.read()
            except urllib.error.HTTPError as e:
                try:
                    t = json.loads(e.read()).get("fehler") or str(e)
                except ValueError:
                    t = str(e)
                raise RuntimeError(t)

        vereinfacht = False
        try:
            jid = json.loads(schicken("/api/umwandeln", roh, 120))["id"]
        except RuntimeError as e:
            if "Dreiecke" not in str(e) or "vereinfachen" not in str(e):
                raise
            # Zu fein: erst mit dem Schnittwerk vereinfachen (bis knapp unter die Grenze), dann umwandeln
            a["schritt"] = "Netz ist sehr fein – wird erst vereinfacht …"
            roh = schicken("/api/vereinfachen", roh, 1200)
            vereinfacht = True
            a["schritt"] = "Vereinfacht – wird umgewandelt …"
            jid = json.loads(schicken("/api/umwandeln", roh, 120))["id"]
        start = time.time()
        while True:
            time.sleep(2)
            with urllib.request.urlopen(SCHNITTWERK + "/api/auftrag/" + jid, timeout=30) as r:
                j = json.loads(r.read())
            if j.get("fehler"):
                raise RuntimeError(j["fehler"])
            a["schritt"] = f'{j.get("schritt") or "Wandelt um"} … {int((j.get("fortschritt") or 0) * 100)} %'
            if j.get("fertig"):
                break
            if time.time() - start > 1800:
                raise RuntimeError("Dauert zu lange – abgebrochen")
        with urllib.request.urlopen(SCHNITTWERK + "/api/step/" + jid, timeout=120) as r:
            text = r.read()
        ziel = os.path.join(o, "Daten", sauber(stamm) + ".step")
        with open(ziel + ".tmp", "wb") as f:
            f.write(text)
        os.replace(ziel + ".tmp", ziel)
        b = j.get("bericht") or {}
        step_info_setzen(o, os.path.basename(ziel), quelle=os.path.basename(q), bericht=b, vereinfacht=vereinfacht,
                         zeit=time.strftime("%Y-%m-%d %H:%M"), vergleich=None)
        a.update(status="fertig", schritt=f'STEP fertig: {os.path.basename(ziel)}' + (f' ({b.get("flaechen")} Flächen)' if b.get("flaechen") else "")
                 + (" – Netz vorher vereinfacht" if vereinfacht else ""),
                 plattform=sauber(p), modell=sauber(m))
    except Exception as e:
        a.update(status="fehler", schritt="STEP: " + str(e), plattform=sauber(p), modell=sauber(m))


def step_info(o):
    """Zu jeder STEP im Ordner „Daten“: Quelle, Bericht von Mesh2STEP und letzter Vergleich (liegt in .step/<Datei>.json)."""
    d = os.path.join(o, ".step")
    erg = {}
    if os.path.isdir(d):
        for n in os.listdir(d):
            if n.endswith(".json") and os.path.isfile(os.path.join(o, "Daten", n[:-5])):
                erg[n[:-5]] = json_lesen(os.path.join(d, n))
    return erg


def step_info_setzen(o, datei, **werte):
    d = os.path.join(o, ".step")
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, sauber(datei) + ".json")
    x = json_lesen(f)
    for k, v in werte.items():
        if v is None:
            x.pop(k, None)
        else:
            x[k] = v
    with open(f + ".tmp", "w", encoding="utf-8") as h:
        json.dump(x, h, ensure_ascii=False)
    os.replace(f + ".tmp", f)


# ---------- Meldewerk (WhatsApp) ----------
# Meldungen: jede Art einzeln abschaltbar, sofort oder gesammelt, mit Nachtruhe (Personen-Symbol → Meldungen)
MELD_ARTEN = {"version": True, "import_ok": False, "import_fehler": True, "nas": True, "telegram": True}
MELD_STANDARD = dict(MELD_ARTEN, wann="sofort", uhr="18:00", tag=6, ruhe=True, von="22:00", bis="06:00")
MELD_DATEI = os.path.join(DATEN, ".meldungen.json")  # wartende Meldungen
MELD = {"einst": None, "warten": []}
MELD_SPERRE = threading.Lock()


def meldungen_lesen():
    if MELD["einst"] is None:  # im Speicher halten: bei einem NAS-Ausfall ist die Datei nicht lesbar
        alt = (json_lesen(EINST) or {}).get("meldungen") or {}
        MELD["einst"] = dict(MELD_STANDARD, **{k: v for k, v in alt.items() if k in MELD_STANDARD and type(v) is type(MELD_STANDARD[k])})
    return dict(MELD["einst"])


def meldungen_setzen(b):
    m = meldungen_lesen()
    for k, std in MELD_STANDARD.items():
        v = b.get(k)
        if isinstance(std, bool):
            ok = isinstance(v, bool)
        elif k == "wann":
            ok = v in ("sofort", "tag", "woche")
        elif k == "tag":
            ok = type(v) is int and 0 <= v <= 6
        else:
            ok = isinstance(v, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v)
        if ok:
            m[k] = v
    e = json_lesen(EINST) or {}
    e["meldungen"] = m
    json_schreiben(EINST, e)
    MELD["einst"] = m
    return dict(m)


def meld_ruhe(e, jetzt):
    if not e["ruhe"] or e["von"] == e["bis"]:
        return False
    t = time.strftime("%H:%M", time.localtime(jetzt))
    return e["von"] <= t < e["bis"] if e["von"] < e["bis"] else t >= e["von"] or t < e["bis"]


def meld_faellig(m, e, jetzt):
    """Darf eine wartende Meldung jetzt raus? Gesammelte warten auf den nächsten Termin, nachts wartet alles."""
    if meld_ruhe(e, jetzt):
        return False
    if e["wann"] == "sofort" or m.get("eilig"):
        return True
    from datetime import datetime, timedelta
    n = datetime.fromtimestamp(jetzt)
    h, mi = map(int, e["uhr"].split(":"))
    termin = n.replace(hour=h, minute=mi, second=0, microsecond=0)
    while termin > n or e["wann"] == "woche" and termin.weekday() != e["tag"]:
        termin -= timedelta(days=1)
    return m["zeit"] <= termin.timestamp()


def meld_senden(titel, text):
    if not (MELDEWERK_URL and MELDEWERK_SCHLUESSEL):
        return False
    req = urllib.request.Request(MELDEWERK_URL + "/api/senden", method="POST",
                                 data=json.dumps({"quelle": "modelbrowser", "titel": titel, "text": text, "alexa": False}).encode(),
                                 headers={"Content-Type": "application/json", "X-Schluessel": MELDEWERK_SCHLUESSEL})
    try:
        with urllib.request.urlopen(req, timeout=40):
            return True
    except Exception as e:
        print("Meldewerk:", e, flush=True)
        return False


def meld_sichern():
    try:
        json_schreiben(MELD_DATEI, [m for m in MELD["warten"] if not m.get("eilig")])
    except OSError as e:
        print("Meldungen:", e, flush=True)


def melden(titel, text, art):
    """Meldung nach den Einstellungen verschicken oder zurückstellen. NAS-Ausfälle sind eilig (nur die Nachtruhe gilt)."""
    e, jetzt = meldungen_lesen(), time.time()
    if not e.get(art):
        return False
    m = {"titel": titel, "text": text, "zeit": jetzt, "eilig": art == "nas"}
    if (e["wann"] == "sofort" or m["eilig"]) and not meld_ruhe(e, jetzt):
        return meld_senden(titel, text)
    with MELD_SPERRE:
        MELD["warten"] = (MELD["warten"] + [m])[-100:]
    if not m["eilig"]:
        meld_sichern()
    return True


def meld_schleife():
    alt = json_lesen(MELD_DATEI)
    with MELD_SPERRE:
        MELD["warten"] = (alt if isinstance(alt, list) else []) + MELD["warten"]
    while True:
        time.sleep(30)
        try:
            e, jetzt = meldungen_lesen(), time.time()
            raus = [m for m in list(MELD["warten"]) if meld_faellig(m, e, jetzt)]
            if not raus:
                continue
            if len(raus) == 1:
                ok = meld_senden(raus[0]["titel"], raus[0]["text"])
            else:
                ok = meld_senden(f"ModelBrowser: {len(raus)} Meldungen", "\n\n".join(f'*{m["titel"]}*\n{m["text"]}' for m in raus)[:3500])
            if ok:
                with MELD_SPERRE:
                    MELD["warten"] = [m for m in MELD["warten"] if m not in raus]
                if any(not m.get("eilig") for m in raus):
                    meld_sichern()
        except Exception as ex:
            print("Meldungen:", ex, flush=True)


NAS_PRUEFEN = os.environ.get("NAS_PRUEFEN", "DsCLoud=192.168.1.4:2049,DS1819=192.168.1.2:2049")


def nas_wache():
    """Alle zwei Minuten anklopfen; nach drei Fehlversuchen melden. Eine nie erreichte NAS löst nichts aus."""
    import socket
    stand = {}
    ziele = [z.split("=", 1) for z in NAS_PRUEFEN.split(",") if "=" in z]
    while True:
        for name, adr in ziele:
            host, _, port = adr.partition(":")
            try:
                socket.create_connection((host, int(port or 2049)), 5).close()
                da = True
            except (OSError, ValueError):
                da = False
            alt = stand.get(name)
            if da:
                if alt is not None and alt >= 3:
                    melden("NAS wieder da", f"{name} ist wieder erreichbar.", "nas")
                stand[name] = 0
            elif alt is not None:
                stand[name] = alt + 1
                if stand[name] == 3:
                    melden("NAS nicht erreichbar", f"{name} antwortet seit etwa 5 Minuten nicht.", "nas")
        time.sleep(120)


LETZTER_IMPORT = os.path.join(DATEN, ".letzter_import.json")  # Ziel für „Datei an ModelBrowser“ (Kurzbefehl)
DATEI_IMPORT_FRIST = 6 * 3600


def datei_endung(kopf, zipnamen=None):
    """Endung aus dem Dateianfang, wenn der Kurzbefehl keinen Namen mitschickt."""
    if kopf.startswith(b"PK"):
        return ".3mf" if zipnamen and any(n.lower().startswith("3d/") and n.lower().endswith(".model") for n in zipnamen) else ".zip"
    if kopf.startswith(b"Rar!"):
        return ".rar"
    if kopf.startswith(b"7z\xbc\xaf\x27\x1c"):
        return ".7z"
    if kopf.startswith(b"%PDF"):
        return ".pdf"
    return ".stl"  # STL hat keine feste Kennung (binär: 80 Byte freier Kopf)


def datei_import(datei, name="", p=None, m=None):
    """Datei ins zuletzt per Kurzbefehl importierte Modell (oder p/m) legen. Gibt (p, m, dateiname) zurück."""
    if not (p and m):
        l = json_lesen(LETZTER_IMPORT) or {}
        if not l.get("p") or time.time() - (l.get("zeit") or 0) > DATEI_IMPORT_FRIST:
            raise ValueError("Kein Ziel: erst die Modellseite mit „An ModelBrowser senden“ schicken, dann die Datei.")
        p, m = l["p"], l["m"]
    o = pfad(p, m)
    if not os.path.isdir(o):
        raise ValueError("Das Modell gibt es nicht mehr.")
    with open(datei, "rb") as f:
        kopf = f.read(8)
    namen = None
    if kopf.startswith(b"PK"):
        try:
            with zipfile.ZipFile(datei) as z:
                namen = z.namelist()
        except zipfile.BadZipFile:
            pass
    endung = datei_endung(kopf, namen)
    name = sauber(os.path.basename(name or "")) if name else ""
    if not name or "." not in name:
        name = sauber((info_lesen(o).get("titel") or m)[:80]) + endung
    d = os.path.join(o, "Daten")
    os.makedirs(d, exist_ok=True)
    z = freier_platz_name(d, name, os.path.getsize(datei))
    if z:
        os.replace(datei, z)
        name = os.path.basename(z)
    else:
        os.remove(datei)
    if info_lesen(o).get("platzhalter"):
        info_setzen(o, platzhalter=None)
    if name.lower().endswith(ARCHIV_ENDUNGEN):
        ENTPACK["jetzt"].set()
    BAUM_ZWISCHEN["veraltet"] = True
    return p, m, name


def seite_import_auftrag(aid, roh):
    """Vom iPhone-Kurzbefehl geschickte Seite (Safari, also ohne Bot-Sperre wie bei Printables/Cults) einlesen."""
    a = AUFTRAEGE[aid]
    try:
        a["schritt"] = "Seite wird eingelesen …"
        p, m, anz = seite_ablegen(roh)
        json_schreiben(LETZTER_IMPORT, {"p": p, "m": m, "zeit": int(time.time())})
        a.update(status="fertig", plattform=p, modell=m, schritt=f"{anz} Bilder")
        melden("Import fertig", f"{m}\n{anz} Bilder", "import_ok")
    except Exception as e:
        a.update(status="fehler", schritt=str(e)[:400])
        print("Seiten-Import:", e, flush=True)
        melden("Import fehlgeschlagen", str(e)[:300], "import_fehler")


def import_mit_meldung(aid, url, p=None, m=None):
    importieren(aid, url, p, m)
    a = AUFTRAEGE.get(aid) or {}
    if a.get("status") == "fertig":
        melden("Import fertig", f'{a.get("modell") or url}\n{a.get("schritt") or ""}'.strip(), "import_ok")
    elif a.get("status") == "fehler":
        melden("Import fehlgeschlagen", f'{url}\n{a.get("schritt") or ""}'.strip(), "import_fehler")


# Drucker für den Hinweis „passt auf …“ in der 3D-Ansicht
DRUCKER_STANDARD = {"an": True, "liste": [{"n": "A1 mini", "x": 180, "y": 180, "z": 180, "an": True},
                                          {"n": "H2C", "x": 300, "y": 320, "z": 325, "an": True},
                                          {"n": "H2S", "x": 340, "y": 320, "z": 340, "an": True}]}


def drucker_lesen():
    return (json_lesen(EINST) or {}).get("drucker") or DRUCKER_STANDARD


def drucker_setzen(b):
    liste = []
    for d in (b.get("liste") or [])[:8]:
        mass = [d.get(k) for k in "xyz"]
        if not str(d.get("n") or "").strip() or any(type(v) not in (int, float) or not 10 <= v <= 2000 for v in mass):
            raise ValueError("Bitte Maße zwischen 10 und 2000 mm eintragen")
        liste.append({"n": str(d["n"]).strip()[:30], "x": mass[0], "y": mass[1], "z": mass[2], "an": d.get("an") is not False})
    e = json_lesen(EINST) or {}
    e["drucker"] = {"an": b.get("an") is not False, "liste": liste}
    json_schreiben(EINST, e)
    return e["drucker"]


FREIGABE_DATEI = os.path.join(DATEN, ".freigabe_schluessel")


def freigabe_schluessel():
    try:
        with open(FREIGABE_DATEI, "rb") as f:
            k = f.read()
        if len(k) >= 32:
            return k
    except OSError:
        pass
    k = secrets.token_bytes(32)
    with open(FREIGABE_DATEI, "wb") as f:
        f.write(k)
    return k


def freigabe_zeichen(rest, bis):
    return hmac.new(freigabe_schluessel(), f"{bis}|{rest}".encode(), hashlib.sha256).hexdigest()[:32]


def freigabe_link(p, m, datei, stunden=6):
    """Kurzzeit-Link ohne Anmeldung (für Bambu Studio): /f/<bis>/<zeichen>/<Plattform>/<Modell>/Daten/<Datei>"""
    rest = "/".join(urllib.parse.quote(x, safe="") for x in (sauber(p), sauber(m), "Daten", sauber(datei)))
    bis = int(time.time()) + stunden * 3600
    return f"/f/{bis}/{freigabe_zeichen(rest, bis)}/{rest}"


def sitzung_ok(t):
    if not t:
        return False
    return json_lesen(SITZ).get(hashlib.sha256(t.encode()).hexdigest(), 0) > time.time()


def mw_fingerabdruck(d):
    """Was sich bei einem echten Update ändert: Titel, Beschreibung und die Druckprofile des Erstellers."""
    ersteller = str(((d.get("designCreator") or {}).get("uid")) or "")
    profile = sorted((x.get("id"), x.get("profileId"), x.get("title")) for x in (d.get("instances") or [])
                     if not ersteller or str(((x.get("instanceCreator") or {}).get("uid")) or "") in ("", ersteller))
    roh = json.dumps([d.get("title"), d.get("summary"), profile], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(roh.encode()).hexdigest()[:16] if (d.get("title") or profile) else ""


def updates_pruefen():
    """MakerWorld-Modelle mit dem öffentlichen Stand vergleichen."""
    neu = 0
    namen = []
    for p in os.listdir(DATEN):
        pp = os.path.join(DATEN, p)
        if p.startswith(".") or not os.path.isdir(pp):
            continue
        for m in os.listdir(pp):
            o = os.path.join(pp, m)
            i = info_lesen(o)
            if re.search(r"3dsets\.com/product/", i.get("url", "")) and os.path.isdir(o):
                try:
                    cl = changelog_3dsets(text_holen(i["url"]))
                except Exception as e:
                    print("Update-Prüfung fehlgeschlagen:", m, e, flush=True)
                    continue
                if cl:
                    schluessel = cl[0]["name"] + "|" + cl[0]["datum"]
                    vt, eig = version_tupel(cl[0]["name"]), version_tupel(i.get("eigene_version") or "")
                    # Deine Dateien sind schon so neu wie der Changelog → kein Update, nur Stand nachtragen
                    schon_da = bool(vt and eig and not version_kleiner(eig, vt))
                    if not i.get("version_schluessel") or schon_da:
                        if schluessel != i.get("version_schluessel") or (schon_da and i.get("update")):
                            info_setzen(o, version_schluessel=schluessel, changelog=cl, version=cl[0]["version"] or cl[0]["name"],
                                        version_datum=cl[0]["datum"], **({"update": None} if schon_da else {}))
                    elif schluessel != i.get("version_schluessel") and not i.get("update"):
                        info_setzen(o, update=True)
                        neu += 1
                        namen.append(f'{i.get("titel") or m} ({p}, {cl[0]["version"] or cl[0]["name"]})')
                time.sleep(2)
                continue
            t = re.search(r"makerworld\.com/(?:[a-z-]+/)?models/(\d+)", i.get("url", ""))
            if not t or not os.path.isdir(o):
                continue
            try:
                req = urllib.request.Request(f"https://makerworld.com/api/v1/design-service/design/{t.group(1)}",
                                             headers={"User-Agent": UA, "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    d = json.loads(r.read())
            except Exception as e:
                print("Update-Prüfung fehlgeschlagen:", m, e, flush=True)
                continue
            # „updateTime“ ändert sich schon bei jedem Druck/Like – taugt nicht als Update-Zeichen.
            # Echte Änderung = der Ersteller ändert Beschreibung oder lädt Druckprofile (3MF) neu hoch/hinzu.
            fp = mw_fingerabdruck(d)
            if not fp:
                continue
            if not i.get("stand_fp"):
                # erster Abgleich nach der Umstellung: heutigen Stand merken, alte Fehlalarme zurücknehmen
                info_setzen(o, stand_fp=fp, update=None, stand=str(d.get("updateTime") or ""))
            elif fp != i.get("stand_fp") and not i.get("update"):
                info_setzen(o, update=True, stand=str(d.get("updateTime") or ""))
                neu += 1
                namen.append(f'{i.get("titel") or m} ({p})')
            time.sleep(2)
    if namen:
        melden("ModelBrowser: " + (f"{len(namen)} neue Versionen" if len(namen) > 1 else "neue Version"),
               "\n".join("• " + n for n in namen[:20]) + "\n\nIm ModelBrowser auf „Update laden“ tippen.", "version")
    return neu


def update_schleife():
    time.sleep(120)
    while True:
        try:
            n = updates_pruefen()
            print(f"Update-Prüfung fertig, {n} neue Updates", flush=True)
            try:
                nas_scan()
            except Exception as e:
                print("DsCLoud-Abgleich:", e, flush=True)
        except Exception as e:
            print("Update-Prüfung:", e, flush=True)
        time.sleep(24 * 3600)


# ---------------------------------------------------------------- Telegram
# Konto (eigene Kanäle/Gruppen lesen) und eigener Bot (Dateien hinschicken) über Telethon (MTProto, bis 2 GB).
import asyncio

TG_ORDNER = os.path.join(DATEN, ".telegram")
TG_EINST = os.path.join(TG_ORDNER, "einstellungen.json")
TG_LISTE = os.path.join(TG_ORDNER, "dateien.json")
TG = {"loop": None, "konto": None, "bot": None, "bot_name": "", "bot_fehler": "", "telefon": "", "code_hash": "",
      "scan": {"laeuft": False, "text": "", "zeit": 0, "neu": 0}}
TG_SPERRE = threading.Lock()
TG_LSPERRE = threading.Lock()
TG_ARCHIV = {"zeit": 0, "daten": None}
TG_PLATTFORM = "Telegram"


def tg_ssl_finden():
    """Alpine hat kein ldconfig – ctypes findet libssl sonst nicht, und Telethon entschlüsselt dann in reinem
    Python (etwa 15× langsamer)."""
    import ctypes.util
    import glob
    if getattr(ctypes.util, "_mb_ssl", False):
        return
    alt = ctypes.util.find_library

    def finde(n):
        r_ = alt(n)
        if r_ or n not in ("ssl", "crypto"):
            return r_
        for k in sorted(glob.glob(f"/usr/lib/lib{n}.so.*") + glob.glob(f"/lib/lib{n}.so.*")):
            return os.path.basename(k)
        return None
    ctypes.util.find_library = finde
    ctypes.util._mb_ssl = True


def tg_mod():
    try:
        tg_ssl_finden()
        import telethon
        return telethon
    except ImportError:
        raise ValueError("Der Telegram-Baustein (telethon) fehlt im Container – der Container muss neu gebaut werden.")


def tg_einst():
    return json_lesen(TG_EINST)


def tg_einst_schreiben(e):
    os.makedirs(TG_ORDNER, exist_ok=True)
    json_schreiben(TG_EINST, e)


def tg_loop():
    if TG["loop"] is None:
        with TG_SPERRE:
            if TG["loop"] is None:
                loop = asyncio.new_event_loop()
                threading.Thread(target=loop.run_forever, daemon=True, name="telegram").start()
                TG["loop"] = loop
    return TG["loop"]


def tg(coro, timeout=120):
    return asyncio.run_coroutine_threadsafe(coro, tg_loop()).result(timeout)


TG_LCACHE = {"mtime": None, "daten": {}}


def tg_liste_lesen():
    try:
        mt = os.path.getmtime(TG_LISTE)
    except OSError:
        return {}
    if TG_LCACHE["mtime"] != mt:
        TG_LCACHE["daten"], TG_LCACHE["mtime"] = json_lesen(TG_LISTE) or {}, mt
    return TG_LCACHE["daten"]


TG_RANG = {"geholt": 0, "da": 0, "version": 1, "neu": 2, "aus": 3}


def tg_doppelt_schluessel(e):
    """Gleiche Datei = gleicher Name (ohne Sonderzeichen/Endung) und gleiche Größe auf ~0,1 MB genau."""
    n = re.sub(r"[^a-z0-9]", "", os.path.splitext(e.get("name") or "")[0].lower())
    return n, round((e.get("groesse") or 0) / 100000)


def tg_doppelt_vertreter(l):
    l.sort(key=lambda e: (TG_RANG.get(e.get("status"), 2), -(e.get("zeit") or 0)))
    e = l[0]
    if len(l) > 1:
        e["auch"] = sorted({x.get("kanal") or "" for x in l[1:]} - {e.get("kanal") or ""})
        e["doppelt"] = len(l) - 1
    return e


def tg_doppelte_weg(liste):
    gruppen = {}
    for e in liste:
        gruppen.setdefault(tg_doppelt_schluessel(e), []).append(e)
    return [tg_doppelt_vertreter(l) for l in gruppen.values()]


def tg_liste_abfrage(q):
    """Gefilterte, durchsuchte Liste mit Zahlen über alle Einträge (nicht nur die angezeigten)."""
    arch = tg_archiv()
    alle = list(tg_liste_lesen().values())
    such = [w for w in (q.get("q") or "").lower().split() if w]
    kanal = q.get("k") or ""
    filt = q.get("f") or "neu"
    try:
        n = max(1, min(int(q.get("n") or 200), 1000))
    except ValueError:
        n = 200
    zahl = {"neu": 0, "version": 0, "da": 0, "alle": 0, "aus": 0}
    treffer, kanaele = [], set()
    gruppen = {}  # gleiche Datei (Name + Größe) aus mehreren Kanälen nur einmal zeigen
    for e0 in alle:
        kanaele.add(e0.get("kanal") or "")
        if kanal and e0.get("kanal") != kanal:
            continue
        if such:
            t = (e0["name"] + " " + (e0.get("text") or "") + " " + (e0.get("kanal") or "")).lower()
            if not all(w in t for w in such):
                continue
        e = dict(e0)
        tr = e.get("treffer") or {}
        if e.get("status") == "geholt" and not os.path.isdir(os.path.join(DATEN, tr.get("p", "-"), tr.get("m", "-"))):
            e["status"] = "neu"  # Modell wurde verschoben oder gelöscht
        if e.get("status") not in ("aus", "geholt"):
            st, a = tg_abgleich(e["name"], e["groesse"], arch)
            e["status"], e["treffer"] = st, tg_treffer(a)
        gruppen.setdefault(tg_doppelt_schluessel(e), []).append(e)
    for l in gruppen.values():
        e = tg_doppelt_vertreter(l)
        st = "da" if e["status"] == "geholt" else e["status"]
        zahl[st] = zahl.get(st, 0) + 1
        if st != "aus":
            zahl["alle"] += 1
        if (filt == "alle" and st != "aus") or st == filt:
            treffer.append(e)
    treffer.sort(key=lambda e: -e.get("zeit", 0))
    return {"dateien": treffer[:n], "gefunden": len(treffer), "anzahl": zahl, "gesamt": len(alle),
            "kanaele": sorted((k for k in kanaele if k), key=str.lower)}


def tg_liste_aendern(fn):
    with TG_LSPERRE:
        l = tg_liste_lesen()
        erg = fn(l)
        os.makedirs(TG_ORDNER, exist_ok=True)
        json_schreiben(TG_LISTE, l)
        return erg


async def tg_konto():
    tl = tg_mod()
    e = tg_einst()
    if not e.get("api_id") or not e.get("api_hash"):
        raise ValueError("Erst api_id und api_hash eintragen.")
    c = TG["konto"]
    if c is None:
        os.makedirs(TG_ORDNER, exist_ok=True)
        # Sitzung als Text in der (nur für root lesbaren) Einstellungsdatei – SQLite mag die NAS-Freigabe nicht
        from telethon.sessions import StringSession
        c = tl.TelegramClient(StringSession(e.get("sitzung") or ""), int(e["api_id"]), e["api_hash"],
                              device_model="ModelBrowser", system_version="NUC", app_version="1.0")
        TG["konto"] = c
    if not c.is_connected():
        await c.connect()
    return c


async def tg_trennen_alle():
    for k in ("konto", "bot"):
        c = TG[k]
        TG[k] = None
        if c is not None:
            try:
                await c.disconnect()
            except Exception:
                pass


def tg_bot_info(e):
    i = {"bot_modus": ("api" if e.get("api_id") and e.get("api_hash") else "botapi") if e.get("bot_token") else "",
         "gekoppelt": bool(tg_besitzer(e))}
    if e.get("bot_token") and not i["gekoppelt"]:
        if not e.get("kopplung"):
            e["kopplung"] = "%06d" % secrets.randbelow(10 ** 6)
            tg_einst_schreiben(e)
        i["kopplung"] = e["kopplung"]
    return i


def tg_laden_liste():
    return [{"name": x["name"], "groesse": x["groesse"], "geladen": x["geladen"], "wartet": x["wartet"]}
            for x in sorted(TG_LADEN.values(), key=lambda x: (x["wartet"], x["start"]))]


async def tg_status_a():
    e = tg_einst()
    s = {**tg_bot_info(e), "laden": tg_laden_liste(), "eingerichtet": bool(e.get("api_id") and e.get("api_hash")), "bot": bool(e.get("bot_token")),
         "verbunden": False, "name": "", "kanaele": e.get("kanaele") or [], "bot_name": TG["bot_name"],
         "bot_fehler": TG["bot_fehler"], "scan": TG["scan"], "code_offen": bool(TG["code_hash"])}
    if s["eingerichtet"]:
        c = await tg_konto()
        if await c.is_user_authorized():
            s["verbunden"] = True
            s["name"] = (e.get("ich") or {}).get("name", "")
    return s


def tg_status():
    try:
        return tg(tg_status_a(), 25)
    except Exception as ex:
        e = tg_einst()
        return {**tg_bot_info(e), "laden": tg_laden_liste(), "eingerichtet": bool(e.get("api_id")), "bot": bool(e.get("bot_token")), "verbunden": False,
                "kanaele": e.get("kanaele") or [], "fehler": tg_fehlertext(ex), "scan": TG["scan"],
                "bot_name": TG["bot_name"], "bot_fehler": TG["bot_fehler"]}


def tg_fehlertext(ex):
    n = ex.__class__.__name__
    texte = {"PhoneNumberInvalidError": "Die Handynummer ist ungültig (Format +49…).",
             "PhoneCodeInvalidError": "Der Code stimmt nicht.", "PhoneCodeExpiredError": "Der Code ist abgelaufen – bitte neu anfordern.",
             "PasswordHashInvalidError": "Das Passwort (zweistufige Bestätigung) stimmt nicht.",
             "ApiIdInvalidError": "api_id oder api_hash stimmen nicht.", "AccessTokenInvalidError": "Der Bot-Token stimmt nicht.",
             "TimeoutError": "Telegram ist gerade nicht erreichbar.", "ConnectionError": "Telegram ist gerade nicht erreichbar.",
             "FloodWaitError": "Telegram bremst gerade – bitte %s Sekunden warten." % getattr(ex, "seconds", "einige")}
    return texte.get(n) or str(ex) or n


async def tg_code_a(telefon):
    c = await tg_konto()
    r = await c.send_code_request(telefon)
    TG["telefon"], TG["code_hash"] = telefon, r.phone_code_hash


async def tg_anmelden_a(code, passwort):
    tg_mod()
    from telethon.errors import SessionPasswordNeededError
    c = await tg_konto()
    if passwort:
        await c.sign_in(password=passwort)
    else:
        try:
            await c.sign_in(TG["telefon"], code, phone_code_hash=TG["code_hash"])
        except SessionPasswordNeededError:
            return "passwort"
    ich = await c.get_me()
    e = tg_einst()
    e["sitzung"] = c.session.save()
    e["ich"] = {"id": ich.id, "name": " ".join(x for x in (ich.first_name, ich.last_name) if x) or (ich.username or "")}
    tg_einst_schreiben(e)
    TG["telefon"] = TG["code_hash"] = ""
    await c.get_dialogs(limit=None)  # füllt den Zwischenspeicher der Kanäle
    return "fertig"


async def tg_abmelden_a():
    c = await tg_konto()
    try:
        await c.log_out()
    except Exception:
        pass
    TG["konto"] = None
    e = tg_einst()
    for k in ("ich", "stand", "sitzung"):
        e.pop(k, None)
    tg_einst_schreiben(e)


async def tg_dialoge_a():
    c = await tg_konto()
    l = []
    async for d in c.iter_dialogs(limit=500):
        if d.is_channel or d.is_group:
            l.append({"id": d.id, "name": d.name or "", "art": "Kanal" if getattr(d.entity, "broadcast", False) else "Gruppe"})
    return l


async def tg_nachricht(c, chat, mid):
    try:
        return await c.get_messages(chat, ids=mid)
    except ValueError:  # Kanal noch nicht im Zwischenspeicher (nach Neustart)
        await c.get_dialogs(limit=None)
        return await c.get_messages(chat, ids=mid)


def tg_link(ent, mid):
    u = getattr(ent, "username", None)
    return f"https://t.me/{u}/{mid}" if u else f"https://t.me/c/{ent.id}/{mid}"


def tg_norm(n):
    s = os.path.splitext(str(n))[0].lower().strip()
    s = re.sub(r"\(\d+\)$", "", s)
    s = re.sub(r"(?<![a-z])v(?:er(?:sion)?)?[\s_.-]*\d+(?:[._]\d+)*", "", s)
    return re.sub(r"[^a-z0-9äöüß]+", "", s)


def tg_archiv(frisch=False):
    z = TG_ARCHIV
    if not frisch and z["daten"] is not None and time.time() - z["zeit"] < 300:
        return z["daten"]
    groesse, norm = {}, {}
    for p in os.listdir(DATEN):
        pp = os.path.join(DATEN, p)
        if p.startswith((".", "@", "#")) or not os.path.isdir(pp):
            continue
        for m in os.listdir(pp):
            o = os.path.join(pp, m)
            if m.startswith((".", "@", "#")) or not os.path.isdir(o):
                continue
            eintr = [dict(d, pfad=os.path.join(o, "Daten", d["name"])) for d in dateien(os.path.join(o, "Daten"))]
            eintr += [{"name": n["name"], "groesse": n.get("groesse") or 0, "nas": True}
                      for n in (info_lesen(o).get("nas") or []) if not n.get("ordner")]
            for d in eintr:
                if not d["name"].lower().endswith(MODELL_ENDUNGEN):
                    continue
                t = {"p": p, "m": m, "name": d["name"], "pfad": d.get("pfad"), "groesse": d["groesse"]}
                if d["groesse"]:
                    groesse.setdefault(d["groesse"], []).append(t)
                n = tg_norm(d["name"])
                if len(n) >= 3:
                    norm.setdefault(n, []).append(t)
    z["daten"], z["zeit"] = {"groesse": groesse, "norm": norm}, time.time()
    return z["daten"]


def tg_abgleich(name, groesse_, arch, sha=None):
    ext = os.path.splitext(name)[1].lower()
    gleich = [a for a in arch["groesse"].get(groesse_, []) if os.path.splitext(a["name"])[1].lower() == ext]
    if sha and gleich:
        for a in gleich:
            if a.get("pfad") and datei_hash(a["pfad"]) == sha:
                return "da", a
    if gleich and (not sha or all(not a.get("pfad") for a in gleich)):
        return "da", gleich[0]
    n = tg_norm(name)
    if len(n) >= 3 and n in arch["norm"]:
        return "version", arch["norm"][n][0]
    return "neu", None


def tg_treffer(a):
    return {"p": a["p"], "m": a["m"], "name": a["name"]} if a else None


def tg_alle_abgleichen():
    arch = tg_archiv(frisch=True)

    def fn(l):
        for e in l.values():
            if e.get("status") in ("aus", "geholt"):
                continue
            st, a = tg_abgleich(e["name"], e["groesse"], arch)
            e["status"], e["treffer"] = st, tg_treffer(a)
    tg_liste_aendern(fn)


async def tg_scan_a(nur=None):
    c = await tg_konto()
    if not await c.is_user_authorized():
        return 0
    e = tg_einst()
    stand = e.get("stand") or {}
    arch = tg_archiv(frisch=True)
    bilder = os.path.join(TG_ORDNER, "bilder")
    os.makedirs(bilder, exist_ok=True)
    vorhanden = tg_liste_lesen()
    neu_ges = 0
    for k in e.get("kanaele") or []:
        cid = k["id"]
        if nur and cid not in nur:
            continue
        TG["scan"]["text"] = f"Liest {k['name']} …"
        try:
            ent = await c.get_entity(cid)
        except Exception:
            try:
                await c.get_dialogs(limit=None)
                ent = await c.get_entity(cid)
            except Exception as ex:
                print("Telegram: Kanal nicht lesbar", k.get("name"), ex, flush=True)
                continue
        letzte = int(stand.get(str(cid), 0))
        msgs = []
        async for m in c.iter_messages(ent, limit=None if letzte else 600, min_id=letzte):
            msgs.append(m)
            if len(msgs) >= 3000:
                break
        if not msgs:
            continue
        msgs.sort(key=lambda m: m.id)
        nach_id = {m.id: m for m in msgs}
        gruppen = {}
        for m in msgs:
            if m.grouped_id:
                gruppen.setdefault(m.grouped_id, []).append(m)
        neue = {}
        for m in msgs:
            f = m.file
            if not (m.document and f and f.name and f.name.lower().endswith(MODELL_ENDUNGEN)):
                continue
            key = f"{cid}:{m.id}"
            if key in vorhanden:
                continue
            umfeld = gruppen.get(m.grouped_id, []) if m.grouped_id else []
            if not umfeld:  # Bild oder Text kommt oft als eigener Beitrag direkt davor
                umfeld = [nach_id[i] for i in range(m.id - 3, m.id) if i in nach_id]
                umfeld = [x for x in umfeld if not x.document] + [m]
            text = m.message or next((x.message for x in reversed(umfeld) if x.message), "")
            fotos = [x.id for x in umfeld if x.photo]
            bild = ""
            ziel = os.path.join(bilder, key.replace(":", "_").replace("-", "m") + ".jpg")
            try:
                if fotos:
                    await c.download_media(nach_id[fotos[-1]], file=ziel, thumb=-1)
                    bild = os.path.basename(ziel)
                elif m.document.thumbs:
                    await c.download_media(m, file=ziel, thumb=-1)
                    bild = os.path.basename(ziel)
            except Exception:
                bild = ""
            st, a = tg_abgleich(f.name, f.size or 0, arch)
            neue[key] = {"key": key, "chat": cid, "kanal": k["name"], "msg": m.id, "datum": m.date.strftime("%Y-%m-%d %H:%M"),
                         "zeit": int(m.date.timestamp()), "name": f.name, "groesse": f.size or 0, "text": (text or "")[:600],
                         "bild": bild, "fotos": fotos, "link": tg_link(ent, m.id), "status": st, "treffer": tg_treffer(a)}
        if neue:
            tg_liste_aendern(lambda l: l.update(neue))
            vorhanden.update(neue)
            neu_ges += sum(1 for x in neue.values() if x["status"] == "neu")
        stand[str(cid)] = max(letzte, msgs[-1].id)
        e2 = tg_einst()
        e2["stand"] = stand
        tg_einst_schreiben(e2)
    return neu_ges


TG_SUCHE = {}  # Treffer der Suche über ganz Telegram (key → Eintrag), nur im Speicher


async def tg_global_a(text, limit=80):
    """Telegrams eigene Suche über alle Chats, Kanäle und Gruppen des Kontos – nur Dateien."""
    tg_mod()
    from telethon.tl.types import InputMessagesFilterDocument
    c = await tg_konto()
    if not await c.is_user_authorized():
        raise ValueError("Erst unter Konten → Telegram anmelden.")
    arch = tg_archiv()
    bilder = os.path.join(TG_ORDNER, "bilder")
    os.makedirs(bilder, exist_ok=True)
    liste = tg_liste_lesen()
    erg = []
    async for m in c.iter_messages(None, search=text, filter=InputMessagesFilterDocument(), limit=limit * 3):
        f = m.file
        if not (m.document and f and f.name and f.name.lower().endswith(MODELL_ENDUNGEN)):
            continue
        key = f"{m.chat_id}:{m.id}"
        if key in liste:
            e = dict(liste[key])
        else:
            try:
                ent = await m.get_chat()
            except Exception:
                ent = None
            bild = ""
            ziel = os.path.join(bilder, key.replace(":", "_").replace("-", "m") + ".jpg")
            try:
                if os.path.exists(ziel):
                    bild = os.path.basename(ziel)
                elif m.document.thumbs:
                    await c.download_media(m, file=ziel, thumb=-1)
                    bild = os.path.basename(ziel)
            except Exception:
                bild = ""
            e = {"key": key, "chat": m.chat_id, "kanal": getattr(ent, "title", None) or getattr(ent, "first_name", None) or "Chat",
                 "msg": m.id, "datum": m.date.strftime("%Y-%m-%d %H:%M"), "zeit": int(m.date.timestamp()), "name": f.name,
                 "groesse": f.size or 0, "text": (m.message or "")[:600], "bild": bild, "fotos": [],
                 "link": tg_link(ent, m.id) if ent is not None else "", "status": "neu", "treffer": None}
            TG_SUCHE[key] = e
        if e.get("status") not in ("aus", "geholt"):
            st, a = tg_abgleich(e["name"], e["groesse"], arch)
            e["status"], e["treffer"] = st, tg_treffer(a)
        erg.append(e)
        if len(erg) >= limit:
            break
    return erg


def tg_scan(nur=None, melden_=False):
    s = TG["scan"]
    if s["laeuft"]:
        return
    s.update(laeuft=True, text="Startet …")
    try:
        n = tg(tg_scan_a(nur), 3600)
        s.update(text=f"{n} neue Dateien gefunden" if n else "Nichts Neues", neu=n)
        if n and melden_:
            melden("Telegram", f"{n} neue 3D-Datei{'en' if n != 1 else ''} in deinen Telegram-Kanälen.", "telegram")
    except Exception as ex:
        s["text"] = "Fehler: " + tg_fehlertext(ex)
        print("Telegram-Scan:", ex, flush=True)
    finally:
        s.update(laeuft=False, zeit=int(time.time()))


def tg_modell_neu(titel):
    titel = sauber(titel)[:80]
    m, n = titel, 2
    while os.path.exists(pfad(TG_PLATTFORM, m)):
        m, n = f"{titel} ({n})", n + 1
    o = pfad(TG_PLATTFORM, m)
    os.makedirs(os.path.join(o, "Daten"), exist_ok=True)
    os.makedirs(os.path.join(o, "Bilder"), exist_ok=True)
    return o, m


def tg_titel(text, dateiname):
    for z in (text or "").splitlines():
        z = re.sub(r"[*_`#>\[\]]+", "", z).strip(" -–:|")
        z = re.sub(r"https?://\S+", "", z).strip()
        z = re.sub(r"^[^\wÄÖÜäöü(]+|[^\wÄÖÜäöü)!?]+$", "", z).strip()
        # nur Kürzel wie „MMM“ oder „NEW“ sind kein Titel – dann lieber den Dateinamen nehmen
        if len(z) >= 3 and re.search(r"[A-Za-zÄÖÜäöü]", z) and (" " in z or len(z) >= 6 or not z.isupper()):
            return z[:80]
    return re.sub(r"^\d+[_ -]+", "", os.path.splitext(dateiname)[0]).replace("_", " ").strip()


def tg_text_html(t):
    t = (t or "").replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"(https?://\S+)", lambda m: "\x00" + m.group(1) + "\x01", t or "")
    h = html_escape(t).replace("\n", "<br>")
    return "<p>" + re.sub(r"\x00(.*?)\x01", lambda m: f'<a href="{m.group(1)}">{m.group(1)}</a>', h) + "</p>" if t.strip() else ""


def html_escape(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def tg_freier_name(ordner, name):
    name = sauber(name)
    s, e = os.path.splitext(name)
    n = 2
    while os.path.exists(os.path.join(ordner, name)):
        name, n = f"{s} ({n}){e}", n + 1
    return name


TG_LADEN = {}  # laufende/wartende Downloads: id → {name, groesse, geladen, wartet, start}
TG_DL = {"sperre": None}


def tg_laden_eintrag(name, groesse):
    lid = uuid.uuid4().hex[:8]
    TG_LADEN[lid] = {"id": lid, "name": re.sub(r"^[0-9a-f]{32}_", "", os.path.basename(name)), "groesse": groesse or 0,
                     "geladen": 0, "wartet": True, "start": time.time()}
    return lid


async def tg_laden(client, msg, ziel, a=None):
    tmp = ziel + ".teil"
    nm = re.sub(r"^[0-9a-f]{32}_", "", os.path.basename(ziel))
    lid = tg_laden_eintrag(nm, getattr(getattr(msg, "file", None), "size", 0))
    if TG_DL["sperre"] is None:
        TG_DL["sperre"] = asyncio.Semaphore(3)

    def fortschritt(x, g):
        TG_LADEN.get(lid, {}).update(geladen=x, groesse=g, wartet=False)
        if a is not None:
            a["schritt"] = f"Lädt {nm} … {int(x * 100 / max(g, 1))} %"
    try:
        async with TG_DL["sperre"]:
            TG_LADEN[lid].update(wartet=False, start=time.time())
            groesse = getattr(getattr(msg, "file", None), "size", 0) or 0
            if groesse > 32 * 1024 ** 2 and getattr(msg, "document", None):
                try:
                    await tg_laden_parallel(client, msg.document, tmp, groesse, fortschritt)
                except Exception as ex:
                    print("Paralleles Laden fehlgeschlagen, lade normal:", nm, ex, flush=True)
                    await client.download_media(msg, file=tmp, progress_callback=fortschritt)
            else:
                await client.download_media(msg, file=tmp, progress_callback=fortschritt)
        os.replace(tmp, ziel)
    finally:
        TG_LADEN.pop(lid, None)
        if os.path.exists(tmp):
            os.remove(tmp)


TG_TEIL = 512 * 1024  # größte Blockgröße, die Telegram erlaubt


async def tg_laden_parallel(client, doc, tmp, groesse, fortschritt, stuecke=4):
    """Große Datei in mehreren Abschnitten gleichzeitig holen – eine einzelne Verbindung schafft bei Telegram
    nur wenige MB/s, mehrere parallel ein Vielfaches."""
    bloecke = -(-groesse // TG_TEIL)
    je = -(-bloecke // stuecke)
    with open(tmp, "wb") as f:
        f.truncate(groesse)
    geladen = [0]
    lock = threading.Lock()

    async def abschnitt(start):
        anzahl = min(je, bloecke - start)
        if anzahl <= 0:
            return
        with open(tmp, "r+b") as f:
            f.seek(start * TG_TEIL)
            async for teil in client.iter_download(doc, offset=start * TG_TEIL, limit=anzahl, request_size=TG_TEIL,
                                                   file_size=groesse):
                f.write(teil)
                with lock:
                    geladen[0] += len(teil)
                fortschritt(min(geladen[0], groesse), groesse)

    await asyncio.gather(*(abschnitt(i * je) for i in range(stuecke)))
    if geladen[0] < groesse:
        raise RuntimeError(f"nur {geladen[0]} von {groesse} Bytes")


def tg_laden_text():
    """Kurzer Stand für die Fortschritts-Nachricht im Chat."""
    l = list(TG_LADEN.values())
    if not l:
        return ""
    aktiv = [x for x in l if not x["wartet"]]
    teile = [f"⏳ Lade {len(l)} Datei{'en' if len(l) != 1 else ''} …"]
    for x in aktiv[:3]:
        teile.append(f"• {x['name']}: {int(x['geladen'] * 100 / max(x['groesse'], 1))} %")
    if len(l) > len(aktiv):
        teile.append(f"({len(l) - len(aktiv)} warten)")
    return "\n".join(teile)


async def tg_import_a(aid, key, p=None, m=None):
    a = AUFTRAEGE[aid]
    e = tg_liste_lesen().get(key) or TG_SUCHE.get(key)
    if not e:
        raise RuntimeError("Eintrag nicht gefunden")
    c = await tg_konto()
    msg = await tg_nachricht(c, e["chat"], e["msg"])
    if not msg or not msg.document:
        raise RuntimeError("Die Nachricht gibt es in Telegram nicht mehr")
    if p and m:
        o = pfad(p, m)
        if not os.path.isdir(o):
            raise RuntimeError("Modell nicht gefunden")
        neu = False
    else:
        o, m = tg_modell_neu(tg_titel(e.get("text"), e["name"]))
        p, neu = TG_PLATTFORM, True
    os.makedirs(os.path.join(o, "Daten"), exist_ok=True)
    ziel = os.path.join(o, "Daten", tg_freier_name(os.path.join(o, "Daten"), e["name"]))
    await tg_laden(c, msg, ziel, a)
    if neu:
        a["schritt"] = "Bilder …"
        n = 0
        for fid in (e.get("fotos") or [])[:12]:
            try:
                fm = await tg_nachricht(c, e["chat"], fid)
                if fm and fm.photo:
                    n += 1
                    await c.download_media(fm, file=os.path.join(o, "Bilder", f"bild_{n:02d}.jpg"))
            except Exception:
                pass
        if not n and e.get("bild"):
            shutil.copy(os.path.join(TG_ORDNER, "bilder", e["bild"]), os.path.join(o, "Bilder", "bild_01.jpg"))
        info_schreiben(o, url=e.get("link"), titel=tg_titel(e.get("text"), e["name"]), autor=e.get("kanal"),
                       beschreibung=tg_text_html(e.get("text")), gespeichert=time.strftime("%Y-%m-%d %H:%M"), quelle="Telegram")
        tg_nachbereiten(o, m, e.get("text"))
    tg_liste_aendern(lambda l: l.get(key, {}).update(status="geholt", treffer={"p": sauber(p), "m": sauber(m), "name": os.path.basename(ziel)}))
    TG_ARCHIV["daten"] = None
    return sauber(p), sauber(m), os.path.basename(ziel)


def tg_import_auftrag(aid, key, p=None, m=None):
    a = AUFTRAEGE[aid]
    try:
        pp, mm, name = tg(tg_import_a(aid, key, p, m), 6 * 3600)
        a.update(status="fertig", schritt=f"„{name}“ ist im Archiv", plattform=pp, modell=mm)
    except Exception as ex:
        a.update(status="fehler", schritt="Telegram: " + tg_fehlertext(ex))


# ---- Fehlende Modelle einer Designer-Sammlung in den eigenen Telegram-Kanälen suchen und holen
TG_FEHLENDE = {"laeuft": False, "text": ""}


def tg_fehlende_holen(g="Matmire Makes"):
    """Für jedes Modell ohne Dateien (Cults-Eintrag „Fehlt“) die Datei in den Telegram-Chats suchen – nur Treffer
    mit genau gleichem Namen (MMM_Fox_v01m.zip → „Fox“) – und ins Modell laden."""
    if TG_FEHLENDE["laeuft"]:
        return
    TG_FEHLENDE.update(laeuft=True, text="Startet …")
    pg, geholt, gesucht = os.path.join(DATEN, g), 0, 0
    try:
        fehlend = []
        for m in sorted(os.listdir(pg)) if os.path.isdir(pg) else []:
            o = os.path.join(pg, m)
            i = info_lesen(o) if os.path.isdir(o) and not m.startswith(".") else {}
            if i and not dateien(os.path.join(o, "Daten")) and not i.get("nas") and not i.get("tg_gesucht"):
                fehlend.append((m, anzeige_titel(i.get("titel") or m, g)))
        for k, (m, t) in enumerate(fehlend, 1):
            TG_FEHLENDE["text"] = f"{k} von {len(fehlend)}: {t}"
            o = os.path.join(pg, m)
            try:
                erg = tg(tg_global_a(("MMM " if g == "Matmire Makes" else "") + t, 40), 300)
            except Exception as ex:
                print("Telegram-Suche:", t, tg_fehlertext(ex), flush=True)
                if "wait" in str(ex).lower():
                    time.sleep(120)
                continue
            gesucht += 1
            kand = [e for e in erg if anzeige_titel(os.path.splitext(e["name"])[0], g).lower() == t.lower()
                    and (g != "Matmire Makes" or e["name"].lower().startswith("mmm"))]
            if kand:
                e = max(kand, key=lambda e: (e.get("zeit") or 0, e.get("groesse") or 0))
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Telegram …", "zeit": int(time.time())}
                try:
                    tg(tg_import_a(aid, e["key"], g, m), 3600)
                    info_setzen(o, platzhalter=None)
                    geholt += 1
                    print(f"Telegram: {e['name']} → {g}/{m} (aus {e.get('kanal')})", flush=True)
                except Exception as ex:
                    print("Telegram-Laden:", e["name"], tg_fehlertext(ex), flush=True)
                    continue
            info_setzen(o, tg_gesucht=int(time.time()))
            time.sleep(4)  # Telegram nicht überlasten
        TG_FEHLENDE["text"] = f"{geholt} von {len(fehlend)} fehlenden Modellen aus Telegram geholt"
        print(f"Telegram ({g}): {geholt} von {len(fehlend)} fehlenden Modellen geholt", flush=True)
        if geholt:
            BAUM_ZWISCHEN["veraltet"] = True
            melden("Telegram", f"{geholt} fehlende {g}-Modelle aus Telegram geholt.", "telegram")
    except Exception as ex:
        TG_FEHLENDE["text"] = "Fehler: " + str(ex)
        print("Telegram-Fehlende:", ex, flush=True)
    finally:
        TG_FEHLENDE["laeuft"] = False


def tg_fehlende_einmal():
    marke = os.path.join(DATEN, ".tg-fehlende-1")
    if os.path.exists(marke):
        return
    time.sleep(300)  # erst nach dem Einlesen und Zusammenlegen
    tg_fehlende_holen("Matmire Makes")
    with open(marke, "w") as f:
        f.write(TG_FEHLENDE["text"] + "\n")


# ---- Bot: Dateien an den eigenen Bot schicken oder weiterleiten → landen im Archiv
TG_BOT_PUFFER = {}
TG_BOT_HILFE = ("Schick mir STL-, 3MF-, STEP- oder ZIP-Dateien – oder leite Beiträge aus Kanälen weiter. "
                "Ich lege sie im ModelBrowser unter „Telegram“ ab und sage dir, wenn es sie schon gibt.")


def tg_ablegen(dateien_, fotos, text, quelle):
    """Gemeinsamer Teil für beide Bot-Arten: dateien_ = [(name, tmp_pfad)], fotos = [tmp_pfad]. Gibt die Antwort zurück."""
    try:
        if not dateien_:
            return TG_BOT_HILFE if (text or "").strip().startswith("/start") or not fotos else \
                "Darin war keine 3D-Datei (STL, 3MF, STEP, OBJ, ZIP …)."
        arch = tg_archiv(frisch=True)
        schon, neu = [], []
        for name, z in dateien_:
            st, a = tg_abgleich(name, os.path.getsize(z), arch, datei_hash(z))
            if st == "da":
                schon.append((name, a))
            else:
                neu.append((name, z, st, a))
        antwort = []
        if neu:
            titel = tg_titel(text, neu[0][0])
            o, m = tg_modell_neu(titel)
            for name, z, st, a in neu:
                shutil.move(z, os.path.join(o, "Daten", tg_freier_name(os.path.join(o, "Daten"), name)))
            for n, f in enumerate(fotos[:12], 1):
                shutil.move(f, os.path.join(o, "Bilder", f"bild_{n:02d}.jpg"))
            info_schreiben(o, titel=titel, autor=quelle or "Telegram-Bot", beschreibung=tg_text_html(text),
                           gespeichert=time.strftime("%Y-%m-%d %H:%M"), quelle="Telegram")
            TG_ARCHIV["daten"] = None
            antwort.append(f"✓ Im ModelBrowser: {TG_PLATTFORM} › {m} ({len(neu)} Datei{'en' if len(neu) != 1 else ''})"
                           + tg_nachbereiten(o, m, text))
            for name, z, st, a in neu:
                if st == "version" and a:
                    antwort.append(f"≈ {name}: ähnliche Datei schon in {a['p']} › {a['m']} – evtl. andere Version")
        for name, a in schon:
            antwort.append(f"• {name} ist schon da: {a['p']} › {a['m']}")
        return "\n".join(antwort)
    finally:
        for f in [z for _, z in dateien_] + list(fotos):
            if os.path.exists(f):
                os.remove(f)


# ---- Telegram-Modelle mit der Webseite (MakerWorld, Printables …) verknüpfen
TG_LINK_RE = re.compile(r"https?://(?:www\.)?(?:makerworld\.com|printables\.com|cults3d\.com|thingiverse\.com|thangs\.com|"
                        r"myminifactory\.com|youmagine\.com|3dsets\.com|platform\.stlflix\.com)/[^\s<>\"')\]]+", re.I)


def tg_link_aus_text(text):
    m = TG_LINK_RE.search(text or "")
    return m.group(0).rstrip(".,;:!?") if m else ""


def tg_zip_inhalt(o):
    """Bilder und Text-Beschreibung aus mitgelieferten ZIPs übernehmen (viele Designer legen IMG/ und eine .txt bei)."""
    bilder, n, text = os.path.join(o, "Bilder"), 0, ""
    os.makedirs(bilder, exist_ok=True)
    for d in dateien(os.path.join(o, "Daten")):
        if not d["name"].lower().endswith(".zip"):
            continue
        try:
            with zipfile.ZipFile(os.path.join(o, "Daten", d["name"])) as z:
                for zi in sorted(z.infolist(), key=lambda x: x.filename.lower()):
                    fn = zi.filename.lower()
                    basis = os.path.basename(fn)
                    if zi.is_dir() or basis.startswith(".") or "__macosx" in fn:
                        continue
                    if fn.endswith((".jpg", ".jpeg", ".png", ".webp")) and 15000 < zi.file_size < 30 * 1024 * 1024 and n < 20:
                        n += 1
                        ext = os.path.splitext(fn)[1].replace(".jpeg", ".jpg")
                        with open(os.path.join(bilder, f"bild_zip_{n:02d}{ext}"), "wb") as h:
                            h.write(z.read(zi))
                    elif fn.endswith((".txt", ".md")) and zi.file_size < 20000 and not text:
                        text = z.read(zi).decode("utf-8", "replace").strip()
        except Exception as ex:
            print("ZIP-Inhalt:", d["name"], ex, flush=True)
    if n:
        for b in dateien(bilder):
            if b["name"].startswith("vorschau_3d"):
                os.remove(os.path.join(bilder, b["name"]))
    if text:
        i = info_lesen(o)
        alt = re.sub(r"<[^>]+>", " ", i.get("beschreibung") or "").strip()
        if len(alt) < 40:
            info_setzen(o, beschreibung=tg_text_html(text) if not alt else i["beschreibung"] + tg_text_html(text))
        m = re.match(r"\s*([^\n]{2,40}?)\s*[-–:]\s*https?://", text)
        if m and i.get("autor") in (None, "", "Telegram-Bot"):
            info_setzen(o, autor=m.group(1).strip())
    info_setzen(o, zip_geprueft=True)
    return n


def tg_vorschau_bild(o):
    """Ohne Foto: erst Bilder aus der ZIP, sonst ein Vorschaubild aus der ersten STL/3MF erzeugen (auch aus einer ZIP)."""
    bilder = os.path.join(o, "Bilder")
    if any(not b["name"].startswith("vorschau_3d") for b in dateien(bilder)):
        return
    if tg_zip_inhalt(o) or dateien(bilder):
        return
    for d in dateien(os.path.join(o, "Daten")):
        f = os.path.join(o, "Daten", d["name"])
        try:
            png = None
            if d["name"].lower().endswith((".stl", ".3mf")) and d["groesse"] < 150 * 1024 * 1024:
                with open(f, "rb") as h:
                    png = vorschau3d(d["name"], h.read())
            elif d["name"].lower().endswith(".zip"):
                with zipfile.ZipFile(f) as z:
                    for zi in z.infolist():
                        if zi.filename.lower().endswith((".stl", ".3mf")) and zi.file_size < 150 * 1024 * 1024:
                            png = vorschau3d(zi.filename, z.read(zi))
                            if png:
                                break
            if png:
                os.makedirs(bilder, exist_ok=True)
                with open(os.path.join(bilder, "vorschau_3d.png"), "wb") as h:
                    h.write(png)
                return
        except Exception as ex:
            print("Vorschau:", d["name"], ex, flush=True)


TG_IMPORT_SPERRE = threading.Semaphore(1)


def tg_verknuepfen(aid, url, p, m):
    """Seite importieren und die Dateien des Telegram-Modells dorthin umziehen (immer nur ein Chrome gleichzeitig)."""
    a = AUFTRAEGE[aid]
    alt = pfad(p, m)
    a["schritt"] = "Wartet auf freien Browser …"
    with TG_IMPORT_SPERRE:
        if not os.path.isdir(alt):
            a.update(status="fehler", schritt="Modell nicht mehr da")
            return
        importieren(aid, url)
    if a.get("status") != "fertig":
        a["schritt"] = "Webseite nicht geladen: " + a.get("schritt", "")
        return
    neu = pfad(a["plattform"], a["modell"])
    if neu == alt:
        return
    vorhanden = {datei_hash(os.path.join(neu, "Daten", d["name"])) for d in dateien(os.path.join(neu, "Daten"))
                 if d["groesse"] < 2 * 1024 ** 3}
    for d in dateien(os.path.join(alt, "Daten")):
        q = os.path.join(alt, "Daten", d["name"])
        if datei_hash(q) not in vorhanden:
            shutil.move(q, os.path.join(neu, "Daten", tg_freier_name(os.path.join(neu, "Daten"), d["name"])))
    zip_fotos = any(b["name"].startswith("bild_zip_") for b in dateien(os.path.join(alt, "Bilder")))
    if zip_fotos:  # echte Fotos des Designers statt allgemeiner Webseiten-Bilder
        for b in dateien(os.path.join(neu, "Bilder")):
            if not b["name"].startswith("eigen_"):
                os.remove(os.path.join(neu, "Bilder", b["name"]))
    if zip_fotos or not any(not b["name"].startswith("vorschau_3d") for b in dateien(os.path.join(neu, "Bilder"))):
        for b in dateien(os.path.join(alt, "Bilder")):
            shutil.move(os.path.join(alt, "Bilder", b["name"]), os.path.join(neu, "Bilder", tg_freier_name(os.path.join(neu, "Bilder"), b["name"])))
    i_alt = info_lesen(alt)
    i_neu = info_lesen(neu)
    for k in ("status", "bewertung", "notiz", "sammlungen", "tagebuch"):
        if i_alt.get(k) and not i_neu.get(k):
            info_setzen(neu, **{k: i_alt[k]})
    info_setzen(neu, telegram=i_alt.get("autor") or "Telegram")
    if i_alt.get("beschreibung") and i_alt["beschreibung"] not in (i_neu.get("beschreibung") or ""):
        info_setzen(neu, beschreibung=(i_neu.get("beschreibung") or "") + i_alt["beschreibung"])
    shutil.rmtree(alt, ignore_errors=True)
    try:
        os.rmdir(os.path.dirname(alt))
    except OSError:
        pass
    TG_ARCHIV["daten"] = None
    a["schritt"] += " – Dateien aus Telegram übernommen"


# Designer mit eigener Webseite: Name (= Ordner im ModelBrowser) und Muster der Modellseite
# Erkennungsmerkmal (Text, Titel oder Dateiname) → (Ordner, Muster der Modellseite oder "" ohne Seitensuche)
TG_DESIGNER = {"zou3d": ("ZOU3D", "https://zou3d.com/{slug}/"),
               "flexi factory": ("Flexi Factory", ""), "flexifactory": ("Flexi Factory", ""),
               "matmire": ("Matmire Makes", ""), "mmmini": ("Matmire Makes", ""), "mmm_": ("Matmire Makes", ""),
               "mmm-": ("Matmire Makes", ""), "mmm ": ("Matmire Makes", "")}


def tg_designer(o, seite_suchen=True):
    """Erkennt einen bekannten Designer am Text (aus Beitrag oder ZIP). Gibt (Name, Modellseite oder "") zurück."""
    i = info_lesen(o)
    alles = " ".join([i.get("titel") or "", i.get("autor") or "", re.sub(r"<[^>]+>", " ", i.get("beschreibung") or "")]).lower()
    namen = [i.get("titel") or ""] + [re.sub(r"^\d+[_ -]+", "", os.path.splitext(d["name"])[0]) for d in dateien(os.path.join(o, "Daten"))]
    alles += " " + " ".join(d["name"] for d in dateien(os.path.join(o, "Daten"))).lower()
    for kenn, (name, muster) in TG_DESIGNER.items():
        if kenn not in alles:
            continue
        if not seite_suchen or not muster:
            return name, ""
        for slug in dict.fromkeys(re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-") for n in namen if n):
            if len(slug) < 3:
                continue
            url = muster.format(slug=slug)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ModelBrowser)"})
                with urllib.request.urlopen(req, timeout=15) as rr:
                    if rr.status == 200 and kenn in rr.read(400000).decode("utf-8", "replace").lower():
                        return name, url
            except Exception:
                pass
        return name, ""
    return "", ""


def tg_designer_seite(o):
    return tg_designer(o)[1]


def tg_umziehen(o, plattform):
    """Telegram-Modell in den Ordner des Designers verschieben. Gibt den neuen Modellnamen zurück."""
    m0 = os.path.basename(o)
    if re.fullmatch(r"[A-Z]{2,5}( \(\d+\))?", m0):  # nur ein Kürzel wie „MMM (2)“ → Name aus der Datei
        d0 = [d["name"] for d in dateien(os.path.join(o, "Daten"))]
        if d0:
            t = sauber(nas_titel(re.sub(r"^\d+[_ -]+", "", d0[0])))
            if t:
                m0 = t
                info_setzen(o, titel=t)
    m, n = m0, 2
    while os.path.exists(pfad(plattform, m)):
        m, n = f"{m0} ({n})", n + 1
    ziel = pfad(plattform, m)
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    shutil.move(o, ziel)
    try:
        os.rmdir(os.path.dirname(o))
    except OSError:
        pass
    BAUM_ZWISCHEN["veraltet"] = True
    TG_ARCHIV["daten"] = None
    if plattform in DESIGNER_CULTS:  # gleich mit dem passenden Modell zusammenlegen (z. B. Cults-Eintrag „Fehlt“)
        threading.Thread(target=doppelte_zusammenfuehren, args=(plattform,), daemon=True).start()
    return m


def tg_nachbereiten(o, m, text):
    """Nach dem Ablegen: Bilder/Text aus der ZIP, Link im Text oder bekannter Designer → Webseite holen
    bzw. in den Designer-Ordner legen. Gibt einen Hinweis für die Antwort zurück."""
    tg_vorschau_bild(o)
    url = tg_link_aus_text(text)
    designer = ""
    if not url:
        designer, url = tg_designer(o)
    if not url:
        if designer:
            return f"\n→ liegt unter {designer} › {tg_umziehen(o, designer)}"
        return ""
    aid = uuid.uuid4().hex[:10]
    AUFTRAEGE[aid] = {"id": aid, "url": url, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}
    threading.Thread(target=tg_verknuepfen, args=(aid, url, TG_PLATTFORM, m), daemon=True).start()
    return f"\n🔗 Hole Beschreibung von {plattform_aus_url(url)} …"


def tg_aufraeumen():
    """Einmalig: Telegram-Modelle bekannter Designer in deren Ordner, und bei verknüpften Modellen die echten
    Fotos aus der ZIP statt der allgemeinen Webseiten-Bilder verwenden."""
    e = tg_einst()
    if e.get("aufgeraeumt", 0) >= 3:  # 3: auch „MMM Name“ (mit Leerzeichen) zu Matmire Makes
        return
    tp = os.path.join(DATEN, TG_PLATTFORM)
    for m in (sorted(os.listdir(tp)) if os.path.isdir(tp) else []):
        o = os.path.join(tp, m)
        if os.path.isdir(o):
            name = tg_designer(o, seite_suchen=False)[0]
            if name:
                print("Telegram → " + name + ":", m, flush=True)
                tg_umziehen(o, name)
    for name, _ in TG_DESIGNER.values():
        dp = os.path.join(DATEN, name)
        for m in (sorted(os.listdir(dp)) if os.path.isdir(dp) else []):
            o = os.path.join(dp, m)
            if os.path.isdir(o) and info_lesen(o).get("telegram"):
                tg_zip_bilder_bevorzugen(o)
    e = tg_einst()
    e["aufgeraeumt"] = 3
    tg_einst_schreiben(e)


def tg_zip_bilder_bevorzugen(o):
    bo = os.path.join(o, "Bilder")
    if any(b["name"].startswith("bild_zip_") for b in dateien(bo)):
        return
    alt = [b["name"] for b in dateien(bo) if not b["name"].startswith("eigen_")]
    if tg_zip_inhalt(o):
        for n in alt:
            if os.path.exists(os.path.join(bo, n)):
                os.remove(os.path.join(bo, n))


def tg_ablegen_mehr(dateien_, fotos, text, quelle):
    """Mehrere ZIPs auf einmal sind meist verschiedene Modelle – dann jede ZIP einzeln ablegen."""
    zips = [d for d in dateien_ if d[0].lower().endswith(".zip")]
    if len(dateien_) > 1 and len(zips) == len(dateien_) and len({tg_norm(n) for n, _ in zips}) > 1:
        for f in fotos:
            if os.path.exists(f):
                os.remove(f)
        return "\n\n".join(tg_ablegen([d], [], "", quelle) for d in zips)
    return tg_ablegen(dateien_, fotos, text, quelle)


def tg_eingang_nachholen():
    """Dateien, die vor einem Neustart schon geladen, aber noch nicht abgelegt waren, nachträglich ablegen."""
    d = tg_eingang()
    reste = [f for f in sorted(os.listdir(d)) if os.path.isfile(os.path.join(d, f)) and not f.endswith(".teil")]
    for f in os.listdir(d):
        if f.endswith(".teil"):
            os.remove(os.path.join(d, f))
    if not reste:
        return ""
    name = lambda f: re.sub(r"^[0-9a-f]{32}_", "", f)
    dat = [(name(f), os.path.join(d, f)) for f in reste if name(f).lower().endswith(MODELL_ENDUNGEN)]
    for f in reste:
        if not name(f).lower().endswith(MODELL_ENDUNGEN):
            os.remove(os.path.join(d, f))
    if not dat:
        return ""
    zips = [x for x in dat if x[0].lower().endswith(".zip")]
    rest = [x for x in dat if not x[0].lower().endswith(".zip")]
    teile = [tg_ablegen([z], [], "", "Telegram-Bot") for z in zips]
    if rest:
        teile.append(tg_ablegen(rest, [], "", "Telegram-Bot"))
    return "Nach einem Neustart nachgeholt:\n\n" + "\n\n".join(t for t in teile if t)


def tg_eingang():
    d = os.path.join(TG_ORDNER, ".eingang")
    os.makedirs(d, exist_ok=True)
    return d


def tg_besitzer(e=None):
    e = e or tg_einst()
    return e.get("bot_besitzer") or (e.get("ich") or {}).get("id")


async def tg_bot_verarbeiten(msgs):
    b = TG["bot"]
    erste = msgs[0]
    docs = [m for m in msgs if m.document and m.file and m.file.name and m.file.name.lower().endswith(MODELL_ENDUNGEN)]
    text = next((m.message for m in msgs if m.message), "")
    quelle = ""
    try:
        fw = erste.forward
        if fw:
            ch = await fw.get_chat() if hasattr(fw, "get_chat") else None
            quelle = getattr(ch, "title", "") or fw.from_name or ""
    except Exception:
        pass
    d = tg_eingang()
    dat, fot = [], []
    zeiger = None
    if docs:
        namen = ", ".join(m.file.name for m in docs[:3]) + (f" und {len(docs) - 3} weitere" if len(docs) > 3 else "")
        try:
            zeiger = await erste.reply(f"⏳ Lade {namen} …")
        except Exception:
            zeiger = None
    fertig = {"n": 0}

    async def anzeigen():
        alt = ""
        while True:
            await asyncio.sleep(6)
            t = f"⏳ {fertig['n']}/{len(docs)} fertig\n" + tg_laden_text()
            if zeiger is not None and t != alt:
                try:
                    await zeiger.edit(t)
                    alt = t
                except Exception:
                    pass
    aufgabe = asyncio.create_task(anzeigen()) if zeiger is not None else None
    try:
        async def eins(m):
            z = os.path.join(d, uuid.uuid4().hex + "_" + sauber(m.file.name))
            await tg_laden(b, m, z)
            dat.append((m.file.name, z))
            fertig["n"] += 1
        await asyncio.gather(*(eins(m) for m in docs))
        for m in [m for m in msgs if m.photo][:12]:
            z = os.path.join(d, uuid.uuid4().hex + ".jpg")
            await b.download_media(m, file=z)
            fot.append(z)
    finally:
        if aufgabe is not None:
            aufgabe.cancel()
    antwort = await asyncio.to_thread(tg_ablegen_mehr, dat, fot, text, quelle)
    teile = [antwort[i:i + 3900] for i in range(0, len(antwort), 3900)] or [""]
    if zeiger is not None:
        try:
            await zeiger.edit(teile[0])
            teile = teile[1:]
        except Exception:
            pass
    for t in teile:
        await erste.reply(t)


# ---- Bot nur mit Token (Bot-API, ohne api_id): Dateien bis 20 MB, Kopplung per Code
TGB = {"stop": None}
TGB_GRENZE = 20 * 1024 * 1024
TGB_BASIS = os.environ.get("TG_BOT_API", "https://api.telegram.org").rstrip("/")


def tgb_api(token, methode, daten=None, timeout=40):
    req = urllib.request.Request(f"{TGB_BASIS}/bot{token}/{methode}",
                                 data=json.dumps(daten).encode() if daten is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as ex:
        try:
            d = json.loads(ex.read())
        except Exception:
            d = {"description": "HTTP %d" % ex.code}
        d["error_code"] = ex.code
    if not d.get("ok"):
        f = RuntimeError(d.get("description") or "Telegram-Fehler")
        f.code = d.get("error_code")
        raise f
    return d["result"]


def tgb_antwort(token, m, text):
    try:
        tgb_api(token, "sendMessage", {"chat_id": m["chat"]["id"], "text": text,
                                       "reply_parameters": {"message_id": m["message_id"], "allow_sending_without_reply": True}})
    except Exception as ex:
        print("Telegram-Bot (Antwort):", ex, flush=True)


def tgb_laden(token, file_id, ziel):
    f = tgb_api(token, "getFile", {"file_id": file_id})
    lid = tg_laden_eintrag(ziel, f.get("file_size"))
    TG_LADEN[lid]["wartet"] = False
    try:
        with urllib.request.urlopen(f"{TGB_BASIS}/file/bot{token}/{f['file_path']}", timeout=900) as r, open(ziel, "wb") as o:
            while True:
                b = r.read(1024 * 1024)
                if not b:
                    break
                o.write(b)
                TG_LADEN[lid]["geladen"] += len(b)
    finally:
        TG_LADEN.pop(lid, None)


def tgb_nachricht(token, msgs):
    erste = msgs[0]
    try:
        e = tg_einst()
        von = (erste.get("from") or {}).get("id")
        text = next((m.get("text") or m.get("caption") for m in msgs if m.get("text") or m.get("caption")), "")
        besitzer = tg_besitzer(e)
        if not besitzer:
            code = e.get("kopplung")
            if code and code in text:
                e["bot_besitzer"] = von
                tg_einst_schreiben(e)
                return tgb_antwort(token, erste, "✓ Gekoppelt. Ab jetzt nehme ich nur noch Dateien von dir an.\n\n" + TG_BOT_HILFE)
            return tgb_antwort(token, erste, "Bitte zuerst koppeln: Im ModelBrowser unter Konten → Telegram steht ein Code – schick ihn mir.")
        if von != besitzer:
            return tgb_antwort(token, erste, "Das ist der private Bot eines ModelBrowsers.")
        docs = [m["document"] for m in msgs if (m.get("document") or {}).get("file_name", "").lower().endswith(MODELL_ENDUNGEN)]
        zu_gross = [x["file_name"] for x in docs if (x.get("file_size") or 0) > TGB_GRENZE]
        docs = [x for x in docs if (x.get("file_size") or 0) <= TGB_GRENZE]
        quelle = ""
        for m in msgs:
            fo = m.get("forward_origin") or {}
            quelle = (fo.get("chat") or {}).get("title") or (fo.get("sender_user") or {}).get("first_name") or fo.get("sender_user_name") or quelle
            if quelle:
                break
        d = tg_eingang()
        dat, fot = [], []
        for x in docs:
            z = os.path.join(d, uuid.uuid4().hex + "_" + sauber(x["file_name"]))
            tgb_laden(token, x["file_id"], z)
            dat.append((x["file_name"], z))
        for m in msgs:
            if m.get("photo") and len(fot) < 12:
                z = os.path.join(d, uuid.uuid4().hex + ".jpg")
                tgb_laden(token, m["photo"][-1]["file_id"], z)
                fot.append(z)
        if zu_gross and not dat:
            for z in fot:
                os.remove(z)
            antwort = ""
        else:
            antwort = tg_ablegen_mehr(dat, fot, text, quelle)
        if zu_gross:
            antwort += ("\n" if antwort else "") + "✗ Zu groß für den Bot (über 20 MB): " + ", ".join(zu_gross) + \
                       "\nSobald api_id und api_hash eingetragen sind, gehen bis 2 GB."
        tgb_antwort(token, erste, antwort)
    except Exception as ex:
        print("Telegram-Bot:", ex, flush=True)
        tgb_antwort(token, erste, "Fehler: " + tg_fehlertext(ex))


def tgb_schleife(token, stop):
    try:
        TG["bot_name"] = tgb_api(token, "getMe").get("username", "")
        tgb_api(token, "deleteWebhook")
        TG["bot_fehler"] = ""
    except Exception as ex:
        TG["bot_fehler"] = "Der Bot-Token stimmt nicht." if getattr(ex, "code", 0) in (401, 404) else tg_fehlertext(ex)
        return
    try:
        nach = tg_eingang_nachholen()
        if nach and tg_besitzer():
            tgb_api(token, "sendMessage", {"chat_id": tg_besitzer(), "text": nach})
    except Exception as ex:
        print("Telegram-Bot (Nachholen):", ex, flush=True)
    off, gruppen = 0, {}
    while not stop.is_set():
        try:
            ups = tgb_api(token, "getUpdates", {"offset": off, "timeout": 2 if gruppen else 25, "allowed_updates": ["message"]}, timeout=45)
            TG["bot_fehler"] = ""
        except Exception as ex:
            if stop.is_set():
                break
            if getattr(ex, "code", 0) == 401:
                TG["bot_fehler"] = "Der Bot-Token stimmt nicht mehr."
                break
            if getattr(ex, "code", 0) != 409:  # 409: alte Abfrage läuft noch kurz
                TG["bot_fehler"] = tg_fehlertext(ex)
            time.sleep(5)
            continue
        if stop.is_set():
            break
        for u in ups:
            off = u["update_id"] + 1
            m = u.get("message")
            if not m or m.get("chat", {}).get("type") != "private":
                continue
            if m.get("media_group_id"):
                g = gruppen.setdefault(m["media_group_id"], {"msgs": [], "zeit": 0})
                g["msgs"].append(m)
                g["zeit"] = time.time()
            else:
                threading.Thread(target=tgb_nachricht, args=(token, [m]), daemon=True).start()
        for k, g in list(gruppen.items()):
            if time.time() - g["zeit"] > 2.5:
                gruppen.pop(k)
                threading.Thread(target=tgb_nachricht, args=(token, sorted(g["msgs"], key=lambda x: x["message_id"])), daemon=True).start()
    if TGB["stop"] is stop:
        TG["bot_name"] = ""


async def tg_botchat_nachholen_a(bis):
    """Nach einem Neustart: Was du dem Bot geschickt hast, aber noch nicht im Archiv liegt, über dein eigenes
    Konto aus dem Bot-Chat nachladen (der Bot selbst kann alte Nachrichten nicht abrufen)."""
    await asyncio.sleep(20)
    if not TG["bot_name"] or not tg_besitzer():
        return
    c = await tg_konto()
    if not await c.is_user_authorized():
        return
    e = tg_einst()
    seit = int(e.get("botchat_stand") or 0)
    arch = tg_archiv(frisch=True)
    gruppen, hoechste = {}, seit
    async for m in c.iter_messages(TG["bot_name"], min_id=seit, limit=None if seit else 400):
        if m.date.timestamp() > bis - 5:
            continue  # das hat der laufende Bot selbst bekommen
        hoechste = max(hoechste, m.id)
        f = m.file
        if not (m.out and m.document and f and f.name and f.name.lower().endswith(MODELL_ENDUNGEN)):
            continue
        if tg_abgleich(f.name, f.size or 0, arch)[0] == "da":
            continue
        gruppen.setdefault(m.grouped_id or m.id, []).append(m)
    if gruppen:
        anzahl = sum(len(g) for g in gruppen.values())
        print(f"Telegram: hole {anzahl} Dateien aus dem Bot-Chat nach", flush=True)
        d = tg_eingang()
        antworten, fertig = [], {"n": 0}
        zeiger = None
        if TG["bot"] is not None:
            try:
                zeiger = await TG["bot"].send_message(tg_besitzer(), f"⏳ Nach einem Neustart: hole {anzahl} Dateien aus unserem Chat nach …")
            except Exception:
                zeiger = None

        async def anzeigen():
            alt = ""
            while True:
                await asyncio.sleep(8)
                t = f"⏳ Nachholen: {fertig['n']}/{anzahl} fertig\n" + tg_laden_text()
                if zeiger is not None and t != alt:
                    try:
                        await zeiger.edit(t)
                        alt = t
                    except Exception:
                        pass
        aufgabe = asyncio.create_task(anzeigen())

        async def gruppe(g):
            dat = []

            async def eins(m):
                z = os.path.join(d, uuid.uuid4().hex + "_" + sauber(m.file.name))
                try:
                    await tg_laden(c, m, z)
                    dat.append((m.file.name, z))
                except Exception as ex:
                    print("Nachholen:", m.file.name, ex, flush=True)
                fertig["n"] += 1
            await asyncio.gather(*(eins(m) for m in g))
            if dat:
                antworten.append(await asyncio.to_thread(tg_ablegen_mehr, dat, [], "", "Telegram-Bot"))
        try:
            await asyncio.gather(*(gruppe(g) for g in gruppen.values()))
        finally:
            aufgabe.cancel()
        text = "Nach einem Neustart aus dem Chat nachgeholt:\n\n" + "\n\n".join(antworten)
        if TG["bot"] is not None:
            try:
                for i in range(0, len(text), 3900):  # Telegram erlaubt 4096 Zeichen pro Nachricht
                    if i == 0 and zeiger is not None:
                        await zeiger.edit(text[:3900])
                    else:
                        await TG["bot"].send_message(tg_besitzer(), text[i:i + 3900])
            except Exception as ex:
                print("Telegram-Bot (Nachholen):", ex, flush=True)
    e = tg_einst()
    e["botchat_stand"] = max(hoechste, int(e.get("botchat_stand") or 0))
    tg_einst_schreiben(e)


async def tg_bot_starten_a():
    tl = tg_mod()
    from telethon import events
    e = tg_einst()
    if TG["bot"] is not None:
        try:
            await TG["bot"].disconnect()
        except Exception:
            pass
        TG["bot"] = None
    TG["bot_name"] = ""
    if not e.get("bot_token") or not e.get("api_id"):
        return
    from telethon.sessions import StringSession
    b = tl.TelegramClient(StringSession(e.get("bot_sitzung") or ""), int(e["api_id"]), e["api_hash"])
    await b.start(bot_token=e["bot_token"])
    e = tg_einst()
    e["bot_sitzung"] = b.session.save()
    tg_einst_schreiben(e)
    TG["bot_name"] = (await b.get_me()).username or ""
    try:
        nach = await asyncio.to_thread(tg_eingang_nachholen)
        if nach and tg_besitzer():
            await b.send_message(tg_besitzer(), nach)
    except Exception as ex:
        print("Telegram-Bot (Nachholen):", ex, flush=True)

    @b.on(events.NewMessage(incoming=True, func=lambda ev: ev.is_private))
    async def eingang(ev):
        e = tg_einst()
        ich = tg_besitzer(e)
        if not ich:
            if e.get("kopplung") and e["kopplung"] in (ev.raw_text or ""):
                e["bot_besitzer"] = ev.sender_id
                tg_einst_schreiben(e)
                await ev.reply("✓ Gekoppelt. Ab jetzt nehme ich nur noch Dateien von dir an.\n\n" + TG_BOT_HILFE)
            else:
                await ev.reply("Bitte zuerst koppeln: Im ModelBrowser unter Konten → Telegram steht ein Code – schick ihn mir.")
            return
        if ev.sender_id != ich:
            await ev.reply("Das ist der private Bot eines ModelBrowsers.")
            return
        m = ev.message
        try:
            if m.grouped_id:  # Alben kommen als einzelne Nachrichten – kurz sammeln
                l = TG_BOT_PUFFER.setdefault(m.grouped_id, [])
                l.append(m)
                if len(l) > 1:
                    return
                await asyncio.sleep(3)
                await tg_bot_verarbeiten(sorted(TG_BOT_PUFFER.pop(m.grouped_id), key=lambda x: x.id))
            else:
                await tg_bot_verarbeiten([m])
        except Exception as ex:
            print("Telegram-Bot:", ex, flush=True)
            try:
                await m.reply("Fehler: " + tg_fehlertext(ex))
            except Exception:
                pass
    TG["bot"] = b
    TG["bot_fehler"] = ""
    if tg_besitzer():
        start_zeit = time.time()

        async def nachholen():
            try:
                await tg_botchat_nachholen_a(start_zeit)
            except Exception as ex:
                print("Telegram (Bot-Chat nachholen):", ex, flush=True)
        TG["nachholen"] = asyncio.create_task(nachholen())


def tg_bot_starten():
    if TGB["stop"] is not None:
        TGB["stop"].set()
        TGB["stop"] = None
    e = tg_einst()
    TG["bot_name"] = TG["bot_fehler"] = ""
    mit_api = bool(e.get("api_id") and e.get("api_hash"))
    if TG["bot"] is not None and (not mit_api or not e.get("bot_token")):
        try:
            tg(TG["bot"].disconnect(), 20)
        except Exception:
            pass
        TG["bot"] = None
    if not e.get("bot_token"):
        return
    if not mit_api:
        stop = threading.Event()
        TGB["stop"] = stop
        threading.Thread(target=tgb_schleife, args=(e["bot_token"], stop), daemon=True, name="telegram-bot").start()
        for _ in range(16):
            if TG["bot_name"] or TG["bot_fehler"]:
                break
            time.sleep(0.5)
        return
    try:
        tg(tg_bot_starten_a(), 60)
    except Exception as ex:
        TG["bot_fehler"] = tg_fehlertext(ex)
        print("Telegram-Bot:", ex, flush=True)


def tg_hintergrund():
    time.sleep(15)
    try:
        tg_aufraeumen()
    except Exception as ex:
        print("Telegram-Aufräumen:", ex, flush=True)
    if tg_einst().get("bot_token"):
        tg_bot_starten()
    while True:
        try:
            e = tg_einst()
            if e.get("api_id") and e.get("ich") and e.get("kanaele"):
                tg_scan(melden_=True)
        except Exception as ex:
            print("Telegram:", ex, flush=True)
        time.sleep(1800)


# ------------------------------------------------------------------ Schnittstelle für Claude (über Werke)
# Werke (192.168.1.30) ruft /api/claude auf; ohne Anmeldung, aber nur von den Adressen in CLAUDE_IPS.
# Ein Ringpuffer hält die letzten Protokollzeilen, damit Claude nicht über Docker-Logs suchen muss.
import builtins, collections, sys
import ipaddress
# Werke läuft im selben LXC (192.168.1.43): seine Aufrufe kommen über ein Docker-Netz (172.16.0.0/12) an.
CLAUDE_IPS = {x.strip() for x in os.environ.get("CLAUDE_IPS", "127.0.0.1,192.168.1.43,172.16.0.0/12").split(",") if x.strip()}


def claude_ip_ok(ip):
    try:
        a = ipaddress.ip_address(ip.removeprefix("::ffff:"))
        return any(a in ipaddress.ip_network(n, strict=False) for n in CLAUDE_IPS)
    except ValueError:
        return False
PROTOKOLL = collections.deque(maxlen=3000)
_print_echt = builtins.print


def _print_mit_protokoll(*a, **k):
    if k.get("file") in (None, sys.stdout, sys.stderr):
        try:
            PROTOKOLL.append(time.strftime("%H:%M:%S ") + k.get("sep", " ").join(str(x) for x in a))
        except Exception:
            pass
    return _print_echt(*a, **k)


builtins.print = _print_mit_protokoll


def claude_modelle(text="", plattform=""):
    w = such_wort(text).split()
    erg = []
    for p in sorted(os.listdir(DATEN), key=str.lower):
        pp = os.path.join(DATEN, p)
        if p.startswith((".", "@", "#")) or not os.path.isdir(pp) or plattform and p.lower() != plattform.lower():
            continue
        for m in sorted(os.listdir(pp), key=str.lower):
            o = os.path.join(pp, m)
            if m.startswith(".") or not os.path.isdir(o):
                continue
            i = info_lesen(o)
            t = such_wort(" ".join([m, i.get("titel") or "", anzeige_titel(m, p)]))
            if w and not all(x in t for x in w):
                continue
            erg.append({"plattform": p, "modell": m, "anzeige": anzeige_titel(m, p) if p in DESIGNER_CULTS else m,
                        "dateien": len(dateien(os.path.join(o, "Daten"))), "nas": len(i.get("nas") or []),
                        "bilder": len(dateien(os.path.join(o, "Bilder"))), "platzhalter": bool(i.get("platzhalter")),
                        "url": i.get("url", ""), "sammlungen": i.get("sammlungen") or []})
            if len(erg) >= 300:
                return erg
    return erg


def claude_nas_ordner(p):
    voll = such_pfad(p)
    if not os.path.isdir(voll):
        raise ValueError("kein Ordner: " + p)
    erg = []
    for n in sorted(os.listdir(voll), key=str.lower)[:500]:
        f = os.path.join(voll, n)
        try:
            erg.append({"name": n, "ordner": os.path.isdir(f), "groesse": 0 if os.path.isdir(f) else os.path.getsize(f)})
        except OSError:
            pass
    return {"pfad": os.path.relpath(voll, os.path.realpath(SUCHE_LOKAL)), "eintraege": erg}


def claude_nas_kopieren(quelle, p, m):
    voll = such_pfad(quelle)
    if not os.path.isfile(voll):
        raise ValueError("Datei nicht gefunden: " + quelle)
    o = pfad(p, m)
    if not os.path.isdir(o):
        raise ValueError(f"Modell {p}/{m} gibt es nicht")
    d = os.path.join(o, "Daten")
    os.makedirs(d, exist_ok=True)
    f = os.path.basename(voll)
    z = freier_platz_name(d, f, os.path.getsize(voll))
    if not z:
        return {"ok": True, "text": f"{f} liegt schon in {p}/{m}."}
    shutil.copy2(voll, z + ".teil")
    os.replace(z + ".teil", z)
    info_setzen(o, platzhalter=None)
    BAUM_ZWISCHEN["veraltet"] = True
    print(f"Claude: {f} → {p}/{m} kopiert", flush=True)
    return {"ok": True, "text": f"{f} nach {p}/{m}/Daten kopiert (Original bleibt auf der NAS)."}


def claude_aktion(a):
    if a == "nas_einlesen":
        with SUCH_SPERRE:
            if SUCH_INDEX["laeuft"]:
                return {"ok": True, "text": "NAS wird schon eingelesen."}
            SUCH_INDEX["laeuft"] = True
        threading.Thread(target=such_index_bauen, daemon=True).start()
        return {"ok": True, "text": "NAS wird neu eingelesen (dauert einige Minuten, danach läuft die Download-Zuordnung)."}
    ziele = {"downloads_zuordnen": downloads_zuordnen, "designer_abgleich": designer_abgleich, "cults_dateien": cults_dateien_abgleich,
             "telegram_fehlende": tg_fehlende_holen}
    if a not in ziele:
        raise ValueError("unbekannte Aktion: " + a)
    threading.Thread(target=ziele[a], daemon=True, name="claude-" + a).start()
    return {"ok": True, "text": a + " läuft im Hintergrund – Ergebnis im Protokoll."}


def claude_api(w, a):
    if w == "uebersicht":
        pl = [{"plattform": p, "modelle": len([m for m in os.listdir(os.path.join(DATEN, p)) if not m.startswith(".")])}
              for p in sorted(os.listdir(DATEN), key=str.lower)
              if not p.startswith((".", "@", "#")) and os.path.isdir(os.path.join(DATEN, p))]
        return {"plattformen": pl, "nas": {"dateien": len(SUCH_INDEX["liste"]), "laeuft": SUCH_INDEX["laeuft"],
                "alter_min": int((time.time() - SUCH_INDEX["zeit"]) / 60) if SUCH_INDEX["zeit"] else None,
                "fehler": SUCH_INDEX["fehler"]},
                "auftraege": [{k: v for k, v in x.items() if k in ("id", "status", "schritt", "url", "text")} for x in list(AUFTRAEGE.values())[-20:]]}
    if w == "modelle":
        return {"modelle": claude_modelle(a.get("text", ""), a.get("plattform", ""))}
    if w == "zip_inhalt":  # Inhalt eines Archivs im Modell (datei) oder auf der NAS (nas_pfad wie in info.nas)
        if a.get("nas_pfad"):
            f = LokalNas()._p(a["nas_pfad"])
        else:
            f = os.path.join(pfad(a.get("plattform", ""), a.get("modell", "")), "Daten", sauber(a.get("datei", "")))
        if not os.path.isfile(f):
            raise ValueError("Archiv nicht gefunden")
        m = archiv_mitglieder(f)
        return {"datei": os.path.basename(f), "groesse": os.path.getsize(f), "anzahl": len(m),
                "inhalt": [{"name": n, "groesse": g} for n, g, _ in m]}
    if w == "ausgepackt_entfernen":  # ausgepackte Einzeldateien wieder weg, die Archive bleiben
        o = pfad(a.get("plattform", ""), a.get("modell", ""))
        n = auspacken_rueckgaengig_modell(o)
        BAUM_ZWISCHEN["veraltet"] = True
        return {"ok": True, "entfernt": n}
    if w == "datei_weg":  # eine Datei des Modells in den Papierkorb
        o = pfad(a.get("plattform", ""), a.get("modell", ""))
        f = os.path.join(o, "Daten", sauber(a.get("datei", "")))
        if not os.path.isfile(f):
            raise ValueError("Datei nicht gefunden")
        pk = os.path.join(DATEN, ".papierkorb", f"{os.path.basename(os.path.dirname(o))} – {os.path.basename(o)} – Datei – {int(time.time())}")
        os.makedirs(pk, exist_ok=True)
        shutil.move(f, os.path.join(pk, os.path.basename(f)))
        BAUM_ZWISCHEN["veraltet"] = True
        return {"ok": True, "papierkorb": os.path.basename(pk)}
    if w == "zusammenlegen":
        return modell_zusammenlegen(a.get("von_plattform", ""), a.get("von_modell", ""), a.get("ziel_plattform", ""),
                                    a.get("ziel_modell", ""), a.get("neu_plattform") or None, a.get("neu_modell") or None)
    if w == "modell":
        r = modell(a.get("plattform", ""), a.get("modell", ""))
        if not r:
            raise ValueError("Modell nicht gefunden")
        return r
    if w == "nas_suchen":
        return nas_suche(a.get("text", ""), genau=bool(a.get("genau")))
    if w == "nas_ordner":
        return claude_nas_ordner(a.get("pfad", ""))
    if w == "nas_kopieren":
        return claude_nas_kopieren(a.get("quelle", ""), a.get("plattform", ""), a.get("modell", ""))
    if w == "protokoll":
        such = str(a.get("suche") or "").lower()
        z = [x for x in PROTOKOLL if such in x.lower()] if such else list(PROTOKOLL)
        return {"zeilen": z[-int(a.get("zeilen") or 100):]}
    if w == "cults_abgleich":
        erg = []
        for x in claude_modelle(a.get("text", ""), a.get("plattform", "")):
            i = info_lesen(pfad(x["plattform"], x["modell"]))
            if i.get("cults_abgleich"):
                erg.append({"plattform": x["plattform"], "modell": x["modell"], **i["cults_abgleich"],
                            "cults_dateien": i.get("cults_dateien")})
        return {"modelle": erg}
    if w == "aktion":
        return claude_aktion(str(a.get("aktion", "")))
    raise ValueError("unbekanntes Werkzeug: " + w)


class StillerServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionResetError, BrokenPipeError, TimeoutError)):
            return  # Browser hat die Verbindung geschlossen – kein Fehler
        super().handle_error(request, client_address)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def senden(self, code, body, typ="application/json; charset=utf-8", kopf=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        kopf = dict(kopf or {})
        self.send_header("Cache-Control", kopf.pop("Cache-Control", "no-store"))
        for k, v in kopf.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def datei_senden(self, f, herunterladen=False):
        typ = TYPEN.get(os.path.splitext(f)[1].lower(), "application/octet-stream")
        name = urllib.parse.quote(os.path.basename(f))
        if f.endswith("seite.html") and not herunterladen:
            with open(f, "rb") as d:
                roh = d.read()
            zusatz = COOKIE_WEG + COOKIE_SKRIPT.encode()
            i = roh.lower().find(b"</head>")
            roh = roh[:i] + zusatz + roh[i:] if i >= 0 else zusatz + roh
            return self.senden(200, roh, typ, {"Content-Security-Policy": "script-src 'nonce-mbcookie'; object-src 'none'; frame-src 'none'; form-action 'none'",
                                               "Cache-Control": "private, max-age=60"})
        groesse = os.path.getsize(f)
        self.send_response(200)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(groesse))
        self.send_header("Cache-Control", "private, max-age=300")
        self.send_header("Content-Disposition", f"{'attachment' if herunterladen else 'inline'}; filename*=UTF-8''{name}")
        self.end_headers()
        with open(f, "rb") as d:
            shutil.copyfileobj(d, self.wfile, 1024 * 1024)

    def sitzung(self):
        for teil in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = teil.strip().partition("=")
            if k == "mb_sitzung":
                return v
        return ""

    def claude(self, a):
        ip = self.client_address[0]
        if not claude_ip_ok(ip):
            return self.senden(403, {"ok": False, "text": f"Adresse {ip} ist nicht freigegeben (CLAUDE_IPS)."})
        try:
            return self.senden(200, claude_api(str(a.get("w", "")), a))
        except Exception as e:
            return self.senden(400, {"ok": False, "text": str(e)})

    def erlaubt(self, methode, pfad):
        if (methode, pfad) in OFFEN:
            return True
        if methode == "GET" and pfad.startswith("/f/"):
            return True  # prüft der Freigabe-Link selbst
        if sitzung_ok(self.sitzung()):
            return True
        self.senden(401, {"ok": False, "anmelden": True, "text": "Bitte anmelden"})
        return False

    def zip_senden(self, o, name, nur=None):
        dat = [d for d in dateien(os.path.join(o, "Daten")) if nur is None or d["name"] in nur]
        with tempfile.TemporaryFile(dir=os.path.join(DATEN, ".tmp")) as tmp:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
                for d in dat:
                    z.write(os.path.join(o, "Daten", d["name"]), d["name"])
            groesse = tmp.tell()
            tmp.seek(0)
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(groesse))
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(name + ".zip"))
            self.end_headers()
            shutil.copyfileobj(tmp, self.wfile, 1024 * 1024)

    def nas_senden(self, p):
        """Datei von der DsCLoud durchreichen (nur lesen)."""
        try:
            nas = Nas()
        except Exception as e:
            return self.senden(502, {"ok": False, "text": str(e)})
        try:
            with nas.oeffnen(p) as fh:
                name = p.rsplit("/", 1)[-1]
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(fh.groesse))
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(name))
                self.end_headers()
                while True:
                    b = fh.read(4 * 1024 * 1024)
                    if not b:
                        break
                    self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except FileNotFoundError:
            return self.senden(404, {"ok": False})
        finally:
            nas.schliessen()

    def icon_senden(self, name):
        """App-Symbol aus dem Code-Ordner; fehlt es, einmal vom selben Commit holen."""
        ordner = os.path.dirname(HTML)
        f = os.path.join(ordner, name)
        if not os.path.exists(f):
            try:
                sha = open(os.path.join(ordner, "STAND")).read().strip()
                repo = os.environ.get("REPO", "MitKIprogrammieren/Schichtlohn")
                req = urllib.request.Request(f"https://cdn.jsdelivr.net/gh/{repo}@{sha}/modelbrowser/{name}", headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=20) as r:
                    daten = r.read()
                with open(f + ".tmp", "wb") as x:
                    x.write(daten)
                os.replace(f + ".tmp", f)
            except Exception:
                return self.senden(404, {"ok": False})
        with open(f, "rb") as x:
            daten = x.read()
        return self.senden(200, daten, "image/svg+xml" if name.endswith(".svg") else "image/png")

    def seite_import(self):
        """Kurzbefehl „An ModelBrowser senden“: rohe HTML-Seite im Hauptteil (POST oder PUT), offen wie /api/import."""
        n = int(self.headers.get("Content-Length") or 0)
        if n < 500 or n > MAX_UPLOAD:
            return self.senden(400, {"ok": False, "text": "Keine Seite angekommen – den Kurzbefehl bitte aus Safari starten."})
        roh = self.rfile.read(n)
        aid = uuid.uuid4().hex[:10]
        AUFTRAEGE[aid] = {"id": aid, "url": url_aus_html(roh.decode("utf-8", "replace")) or "Seite vom iPhone", "status": "läuft",
                          "schritt": "Startet …", "zeit": int(time.time())}
        threading.Thread(target=seite_import_auftrag, args=(aid, roh), daemon=True).start()
        return self.senden(200, {"ok": True, "id": aid, "text": "Seite angekommen, wird eingelesen"})

    def datei_empfangen(self):
        """Kurzbefehl „Datei an ModelBrowser“: Datei im Hauptteil, landet im zuletzt geschickten Modell."""
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_UPLOAD:
            return self.senden(400, {"ok": False, "text": "Keine Datei angekommen."})
        os.makedirs(os.path.join(DATEN, ".tmp"), exist_ok=True)
        tmp = os.path.join(DATEN, ".tmp", "kurzbefehl-" + uuid.uuid4().hex[:8])
        rest = n
        with open(tmp, "wb") as f:
            while rest:
                stueck = self.rfile.read(min(rest, 1024 * 1024))
                if not stueck:
                    break
                f.write(stueck)
                rest -= len(stueck)
        if rest:
            os.remove(tmp)
            return self.senden(400, {"ok": False, "text": "Übertragung abgebrochen."})
        try:
            p, m, name = datei_import(tmp, q.get("name", ""), q.get("p"), q.get("m"))
        except ValueError as e:
            if os.path.exists(tmp):
                os.remove(tmp)
            return self.senden(400, {"ok": False, "text": str(e)})
        return self.senden(200, {"ok": True, "text": f"{name} → {m}", "plattform": p, "modell": m})

    def json_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n < 1_000_000 else {}

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/api/claude":
            return self.claude(q)
        if not self.erlaubt("GET", u.path):
            return
        try:
            if u.path in ("/api/netz", "/api/netzbild"):
                f = netz_datei(q)
                if not f:
                    return self.senden(404, {"ok": False, "text": "Datei nicht gefunden"})
                if u.path == "/api/netzbild":
                    b = netzbild(f)
                    if not b:
                        return self.senden(404, {"ok": False})
                    with open(b, "rb") as h:
                        return self.senden(200, h.read(), "image/jpeg", {"Cache-Control": "private, max-age=3600"})
                try:
                    n = netz_holen(f)
                except Exception as e:
                    print("Vorschau:", os.path.basename(f), e, flush=True)
                    return self.senden(502, {"ok": False, "text": str(e) if isinstance(e, ValueError) else "Die Datei lässt sich nicht anzeigen."})
                return self.datei_senden(n)
            if u.path == "/api/steplesen":
                # STEP mit dem eigenen Mesh2STEP-Leser (Schnittwerk) in ein Netz umwandeln
                o = pfad(q.get("p", ""), q.get("m", ""))
                f = os.path.join(o, "Daten", sauber(q.get("d", "")))
                if not os.path.isfile(f) or not re.search(r"\.(step|stp)$", f, re.I):
                    return self.senden(404, {"fehler": "STEP-Datei nicht gefunden"})
                with open(f, "rb") as h:
                    roh = h.read()
                req = urllib.request.Request(SCHNITTWERK + "/api/steplesen?defl=" + urllib.parse.quote(q.get("defl", "0.01")),
                                             data=roh, method="POST", headers={"Content-Type": "application/octet-stream"})
                try:
                    with urllib.request.urlopen(req, timeout=300) as r:
                        daten = r.read()
                        kopf = {k: r.headers.get(k, "") for k in ("X-Flaechen", "X-Einheit", "X-Warnungen")}
                except urllib.error.HTTPError as e:
                    try:
                        msg = json.loads(e.read()).get("fehler", "")
                    except Exception:
                        msg = ""
                    return self.senden(502, {"fehler": msg or "Mesh2STEP konnte die STEP nicht lesen (%d)" % e.code})
                except Exception as e:
                    return self.senden(502, {"fehler": "Schnittwerk nicht erreichbar: %s" % e})
                return self.senden(200, daten, "application/octet-stream", kopf)
            if u.path == "/api/status":
                e = json_lesen(EINST)
                return self.senden(200, {"angemeldet": sitzung_ok(self.sitzung()), "pin": bool(e.get("pin"))})
            if u.path.startswith("/zip/") or u.path.startswith("/vorschau/"):
                teile = [urllib.parse.unquote(t) for t in u.path.split("/")[2:]]
                if len(teile) < 2 or any(t in ("", ".", "..") for t in teile):
                    return self.senden(404, {"ok": False})
                o = pfad(teile[0], teile[1])
                if u.path.startswith("/zip/"):
                    os.makedirs(os.path.join(DATEN, ".tmp"), exist_ok=True)
                    v = q.get("v", "")
                    if v:
                        if v in (".", "..") or "/" in v or not os.path.isdir(os.path.join(o, "Versionen", v)):
                            return self.senden(404, {"ok": False})
                        return self.zip_senden(os.path.join(o, "Versionen", v), sauber(teile[1]) + " – Version " + v)
                    if q.get("profil"):
                        nur = profil_dateien(o, q["profil"])
                        if not nur:
                            return self.senden(404, {"ok": False})
                        titel = next((x.get("titel") for x in info_lesen(o).get("profile") or [] if str(x.get("id")) == q["profil"]), q["profil"])
                        return self.zip_senden(o, sauber(teile[1]) + " – " + sauber(titel or q["profil"]), set(nur))
                    return self.zip_senden(o, sauber(teile[1]))
                f = os.path.join(o, "Daten", sauber(teile[2]) if len(teile) > 2 else "")
                if not os.path.isfile(f):
                    return self.senden(404, {"ok": False})
                if f.lower().endswith(".3mf"):
                    f = vorschau_stl(f)
                return self.datei_senden(f)
            if u.path in ("/", "/index.html"):
                with open(HTML, "rb") as f:
                    return self.senden(200, f.read(), "text/html; charset=utf-8")
            if u.path == "/nas":
                p = q.get("pfad", "")
                if not nas_pfad_ok(p):
                    return self.senden(404, {"ok": False})
                return self.nas_senden(p)
            if u.path in ("/icon.svg", "/icon-180.png", "/icon-512.png"):
                return self.icon_senden(u.path[1:])
            if u.path == "/gesund":
                return self.senden(200, {"ok": True})
            if u.path == "/api/baum":
                return self.senden(200, baum())
            if u.path == "/api/modell":
                d = modell(q.get("p"), q.get("m"))
                return self.senden(200 if d else 404, d or {"ok": False})
            if u.path == "/api/konten":
                return self.senden(200, konten_status())
            if u.path == "/api/telegram":
                if q.get("nur") == "status":
                    return self.senden(200, {"status": tg_status()})
                return self.senden(200, dict(tg_liste_abfrage(q), status=tg_status()))
            if u.path == "/api/telegram/suche":
                text = (q.get("q") or "").strip()
                if len(text) < 2:
                    return self.senden(400, {"ok": False, "text": "Bitte mindestens 2 Zeichen eingeben"})
                try:
                    return self.senden(200, {"dateien": tg_doppelte_weg(tg(tg_global_a(text), 120))})
                except ValueError:
                    raise
                except Exception as ex:
                    return self.senden(400, {"ok": False, "text": tg_fehlertext(ex)})
            if u.path == "/api/telegram/dialoge":
                try:
                    return self.senden(200, tg(tg_dialoge_a(), 90))
                except ValueError:
                    raise
                except Exception as ex:
                    return self.senden(400, {"ok": False, "text": tg_fehlertext(ex)})
            if u.path.startswith("/api/tgbild/"):
                n = u.path[len("/api/tgbild/"):]
                f = os.path.join(TG_ORDNER, "bilder", n)
                if not re.fullmatch(r"[\w.-]+\.jpg", n) or not os.path.isfile(f):
                    return self.senden(404, {"ok": False})
                with open(f, "rb") as h:
                    return self.senden(200, h.read(), "image/jpeg", {"Cache-Control": "max-age=86400"})
            if u.path == "/api/auftraege":
                return self.senden(200, list(AUFTRAEGE.values())[-20:])
            if u.path.startswith("/f/"):
                stuecke = u.path[3:].split("/", 2)
                if len(stuecke) < 3 or not stuecke[0].isdigit() or int(stuecke[0]) < time.time() or \
                        not hmac.compare_digest(stuecke[1], freigabe_zeichen(stuecke[2], int(stuecke[0]))):
                    return self.senden(403, {"ok": False, "text": "Link abgelaufen"})
                teile = [urllib.parse.unquote(t) for t in stuecke[2].split("/")]
                if len(teile) < 3 or any(t in ("", ".", "..") for t in teile):
                    return self.senden(404, {"ok": False})
                f = os.path.realpath(os.path.join(pfad(teile[0], teile[1]), *teile[2:]))
                if not f.startswith(os.path.realpath(DATEN) + os.sep) or not os.path.isfile(f):
                    return self.senden(404, {"ok": False})
                return self.datei_senden(f, True)
            if u.path.startswith("/d/"):
                teile = [urllib.parse.unquote(t) for t in u.path[3:].split("/")]
                if len(teile) < 3 or any(t in ("", ".", "..") for t in teile):
                    return self.senden(404, {"ok": False})
                f = os.path.realpath(os.path.join(pfad(teile[0], teile[1]), *teile[2:]))
                if not f.startswith(os.path.realpath(DATEN) + os.sep) or not os.path.isfile(f):
                    return self.senden(404, {"ok": False})
                if "klein" in q and f.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                    k = klein_bild(f)
                    if k:
                        return self.datei_senden(k, False)
                return self.datei_senden(f, "dl" in q)
        except ValueError as e:
            return self.senden(400, {"ok": False, "text": str(e)})
        self.senden(404, {"ok": False})

    def do_PUT(self):
        BAUM_ZWISCHEN["veraltet"] = True
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if not self.erlaubt("PUT", u.path):
            return
        if u.path == "/api/import_seite":
            return self.seite_import()
        if u.path == "/api/import_datei":
            return self.datei_empfangen()
        if u.path != "/api/hochladen":
            return self.senden(404, {"ok": False})
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_UPLOAD:
            return self.senden(413, {"ok": False, "text": "Datei fehlt oder ist zu groß"})
        art = q.get("art", "daten")
        try:
            if art == "seite":
                roh = self.rfile.read(n)
                p, m, anz = seite_ablegen(roh, q.get("p") or None, q.get("m") or None)
                return self.senden(200, {"ok": True, "plattform": p, "modell": m, "bilder": anz})
            o = pfad(q.get("p"), q.get("m"))
            ziel_ordner = os.path.join(o, "Bilder" if art == "bilder" else "Daten")
            os.makedirs(ziel_ordner, exist_ok=True)
            ziel = os.path.join(ziel_ordner, sauber(q.get("name")))
            tmp = ziel + ".hochladen"
            rest = n
            with open(tmp, "wb") as f:
                while rest:
                    stueck = self.rfile.read(min(rest, 1024 * 1024))
                    if not stueck:
                        break
                    f.write(stueck)
                    rest -= len(stueck)
            if rest:
                os.remove(tmp)
                return self.senden(400, {"ok": False, "text": "Upload abgebrochen"})
            os.replace(tmp, ziel)
            if ziel.lower().endswith(ARCHIV_ENDUNGEN) and art != "bilder":
                ENTPACK["jetzt"].set()
            return self.senden(200, {"ok": True})
        except ValueError as e:
            return self.senden(400, {"ok": False, "text": str(e)})

    def telegram_post(self, b):
        akt = b.get("aktion")
        try:
            if akt == "einrichten":
                e = tg_einst()
                if "api_id" in b:
                    v = str(b.get("api_id") or "").strip()
                    if not re.fullmatch(r"\d{3,12}", v):
                        return self.senden(400, {"ok": False, "text": "Die api_id besteht nur aus Ziffern."})
                    e["api_id"] = v
                if b.get("api_hash"):
                    v = str(b["api_hash"]).strip().lower()
                    if not re.fullmatch(r"[0-9a-f]{32}", v):
                        return self.senden(400, {"ok": False, "text": "Der api_hash hat 32 Zeichen (0–9, a–f)."})
                    e["api_hash"] = v
                if b.get("bot_token"):
                    v = str(b["bot_token"]).strip()
                    if not re.fullmatch(r"\d{5,15}:[\w-]{30,50}", v):
                        return self.senden(400, {"ok": False, "text": "Der Bot-Token sieht so aus: 123456789:ABC… (von @BotFather)."})
                    if v != e.get("bot_token"):
                        for k in ("bot_sitzung", "bot_besitzer", "kopplung"):
                            e.pop(k, None)
                    e["bot_token"] = v
                if b.get("bot_entfernen"):
                    for k in ("bot_token", "bot_sitzung", "bot_besitzer", "kopplung"):
                        e.pop(k, None)
                if bool(e.get("api_id")) != bool(e.get("api_hash")):
                    return self.senden(400, {"ok": False, "text": "api_id und api_hash gehören zusammen."})
                if not e.get("api_id") and not e.get("bot_token") and not b.get("bot_entfernen"):
                    return self.senden(400, {"ok": False, "text": "Bitte den Bot-Token oder api_id und api_hash eintragen."})
                tg_einst_schreiben(e)
                tg(tg_trennen_alle(), 30)
                tg_bot_starten()
                return self.senden(200, dict(tg_status(), ok=True))
            if akt == "code":
                t = re.sub(r"[\s/()-]", "", str(b.get("telefon") or ""))
                if t.startswith("00"):
                    t = "+" + t[2:]
                elif t.startswith("0"):
                    t = "+49" + t[1:]
                if not re.fullmatch(r"\+\d{7,15}", t):
                    return self.senden(400, {"ok": False, "text": "Bitte die Handynummer mit Vorwahl eingeben, z. B. +49 170 …"})
                tg(tg_code_a(t), 60)
                return self.senden(200, {"ok": True, "text": "Telegram hat dir einen Code geschickt – meist in der Telegram-App selbst."})
            if akt == "anmelden":
                r = tg(tg_anmelden_a(str(b.get("code") or "").strip(), str(b.get("passwort") or "")), 60)
                if r == "passwort":
                    return self.senden(200, {"ok": True, "weiter": "passwort"})
                return self.senden(200, dict(tg_status(), ok=True))
            if akt == "abmelden":
                tg(tg_abmelden_a(), 60)
                return self.senden(200, dict(tg_status(), ok=True))
            if akt == "kanaele":
                l = [{"id": int(k["id"]), "name": str(k.get("name") or "")[:120]} for k in (b.get("kanaele") or [])]
                e = tg_einst()
                alt = {k["id"] for k in e.get("kanaele") or []}
                e["kanaele"] = l
                tg_einst_schreiben(e)
                neu = [k["id"] for k in l if k["id"] not in alt]
                if neu:
                    threading.Thread(target=tg_scan, args=(neu,), daemon=True).start()
                return self.senden(200, dict(tg_status(), ok=True))
            if akt == "scan":
                threading.Thread(target=tg_scan, daemon=True).start()
                return self.senden(200, {"ok": True})
            if akt == "bot":
                tg_bot_starten()
                return self.senden(200, dict(tg_status(), ok=True))
            if akt == "ausblenden":
                key = str(b.get("key") or "")
                tg_liste_aendern(lambda l: l.get(key, {}).update(status="aus" if b.get("aus", True) else "neu"))
                return self.senden(200, {"ok": True})
            if akt == "verknuepfen":
                url = str(b.get("url") or "").strip()
                if not re.match(r"^https?://", url):
                    return self.senden(400, {"ok": False, "text": "Bitte einen Link mit https:// einfügen"})
                if not os.path.isdir(pfad(b.get("p"), b.get("m"))):
                    return self.senden(404, {"ok": False, "text": "Modell nicht gefunden"})
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "url": url, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}
                threading.Thread(target=tg_verknuepfen, args=(aid, url, b.get("p"), b.get("m")), daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if akt == "import":
                key = str(b.get("key") or "")
                if key not in tg_liste_lesen() and key not in TG_SUCHE:
                    return self.senden(404, {"ok": False, "text": "Eintrag nicht gefunden"})
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Holt aus Telegram …", "zeit": int(time.time())}
                threading.Thread(target=tg_import_auftrag, args=(aid, key, b.get("p"), b.get("m")), daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
        except ValueError:
            raise
        except Exception as ex:
            return self.senden(400, {"ok": False, "text": tg_fehlertext(ex)})
        return self.senden(400, {"ok": False, "text": "Unbekannte Aktion"})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/claude":
            return self.claude(self.json_body())
        if not self.erlaubt("POST", u.path):
            return
        BAUM_ZWISCHEN["veraltet"] = True
        if u.path == "/api/import_seite":
            return self.seite_import()
        if u.path == "/api/import_datei":
            return self.datei_empfangen()
        try:
            b = self.json_body()
            if u.path == "/api/anmelden":
                ip = self.client_address[0]
                fenster = [t for t in VERSUCHE.get(ip, []) if t > time.time() - 600]
                if len(fenster) >= 8:
                    return self.senden(429, {"ok": False, "text": "Zu viele Versuche – bitte 10 Minuten warten."})
                pin = str(b.get("pin", "")).strip()
                e = json_lesen(EINST)
                if not e.get("pin"):
                    if not re.fullmatch(r"\d{4,8}", pin):
                        return self.senden(400, {"ok": False, "text": "Die PIN muss 4 bis 8 Ziffern haben."})
                    salz = secrets.token_hex(16)
                    e.update(pin=pin_hash(pin, salz), salz=salz)
                    json_schreiben(EINST, e)
                elif not hmac.compare_digest(pin_hash(pin, e["salz"]), e["pin"]):
                    VERSUCHE[ip] = fenster + [time.time()]
                    return self.senden(403, {"ok": False, "text": "PIN falsch"})
                VERSUCHE.pop(ip, None)
                t = sitzung_neu()
                return self.senden(200, {"ok": True}, kopf={"Set-Cookie": f"mb_sitzung={t}; Path=/; Max-Age={180 * 86400}; HttpOnly; SameSite=Lax"})
            if u.path == "/api/abmelden":
                s_ = json_lesen(SITZ)
                s_.pop(hashlib.sha256(self.sitzung().encode()).hexdigest(), None)
                json_schreiben(SITZ, s_)
                return self.senden(200, {"ok": True}, kopf={"Set-Cookie": "mb_sitzung=; Path=/; Max-Age=0"})
            if u.path == "/api/pin_aendern":
                e = json_lesen(EINST)
                if not hmac.compare_digest(pin_hash(str(b.get("alt", "")), e["salz"]), e["pin"]):
                    return self.senden(403, {"ok": False, "text": "Alte PIN falsch"})
                neu = str(b.get("neu", "")).strip()
                if not re.fullmatch(r"\d{4,8}", neu):
                    return self.senden(400, {"ok": False, "text": "Die PIN muss 4 bis 8 Ziffern haben."})
                salz = secrets.token_hex(16)
                e.update(pin=pin_hash(neu, salz), salz=salz)
                json_schreiben(EINST, e)
                return self.senden(200, {"ok": True})
            if u.path == "/api/notiz":
                o = pfad(b.get("p"), b.get("m"))
                if not os.path.isdir(o):
                    return self.senden(404, {"ok": False})
                status = b.get("status") if b.get("status") in ("", "will", "gedruckt") else ""
                info_setzen(o, status=status, bewertung=max(0, min(5, int(b.get("bewertung") or 0))),
                            notiz=str(b.get("notiz", ""))[:5000], filament=str(b.get("filament", ""))[:200])
                return self.senden(200, {"ok": True})
            if u.path == "/api/update_laden":
                o = pfad(b.get("p"), b.get("m"))
                if not os.path.isdir(o) or not info_lesen(o).get("url"):
                    return self.senden(404, {"ok": False, "text": "Modell ohne Link"})
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}
                threading.Thread(target=update_auftrag, args=(aid, b.get("p"), b.get("m")), daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if u.path == "/api/katalog":
                ziel = {"3dsets": katalog_3dsets, "cults": katalog_cults}.get(b.get("plattform"))
                if not ziel:
                    return self.senden(400, {"ok": False, "text": "Unbekannte Plattform"})
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}
                threading.Thread(target=ziel, args=(aid,), daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if u.path == "/api/nas_scan":
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}

                def lauf(aid=aid):
                    try:
                        nas_scan(aid)
                    except Exception as e:
                        AUFTRAEGE[aid].update(status="fehler", schritt=str(e))
                threading.Thread(target=lauf, daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if u.path == "/api/aenderungen_weg":
                o = pfad(b.get("p"), b.get("m"))
                if os.path.isdir(o):
                    info_setzen(o, aenderungen=None)
                return self.senden(200, {"ok": True})
            if u.path == "/api/updates":
                return self.senden(200, {"ok": True, "neu": updates_pruefen()})
            if u.path == "/api/import":
                url = str(b.get("url", "")).strip()
                if not re.match(r"^https?://", url):
                    return self.senden(400, {"ok": False, "text": "Bitte einen Link mit https:// einfügen"})
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "url": url, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}
                ziel = (b.get("p"), b.get("m")) if b.get("p") and b.get("m") else (None, None)
                threading.Thread(target=import_mit_meldung, args=(aid, url) + ziel, daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if u.path == "/api/nas_suche":
                return self.senden(200, nas_suche(str(b.get("q") or "")[:120], str(b.get("plattform") or ""), bool(b.get("genau"))))
            if u.path == "/api/ordnerlauf":
                if b.get("ordner"):
                    ordner_starten(b.get("p"), b["ordner"], bool(b.get("nachts")))
                elif b.get("stopp"):
                    ordner_stopp()
                elif b.get("jetzt"):
                    ordner_los()
                return self.senden(200, ordner_stand())
            if u.path == "/api/gdrive":
                try:
                    return self.senden(200, gdr_aktion(b))
                except urllib.error.URLError as e:
                    return self.senden(502, {"ok": False, "text": gdr_fehler(e)})
            if u.path == "/api/dropbox":
                try:
                    return self.senden(200, dbx_aktion(b))
                except urllib.error.URLError as e:
                    return self.senden(502, {"ok": False, "text": dbx_fehler(e)})
            if u.path == "/api/drucker":
                return self.senden(200, drucker_setzen(b) if b else drucker_lesen())
            if u.path == "/api/meldung_test":
                ok = meld_senden("ModelBrowser", "Testmeldung – deine Meldungen funktionieren.")
                return self.senden(200 if ok else 502, {"ok": ok, "text": "" if ok else "Meldewerk ist nicht erreichbar."})
            if u.path == "/api/meldungen":
                return self.senden(200, meldungen_setzen(b) if b else meldungen_lesen())
            if u.path == "/api/netzbild":
                f = netz_datei(b)
                try:
                    if not f:
                        raise ValueError
                    netzbild_speichern(f, base64.b64decode(str(b.get("bild") or "").split(",", 1)[-1]))
                except Exception:
                    return self.senden(400, {"ok": False, "text": "Bild nicht lesbar"})
                return self.senden(200, {"ok": True})
            if u.path == "/api/nas_ordner":
                try:
                    return self.senden(200, nas_ordner(b.get("rel")))
                except OSError:
                    return self.senden(404, {"ok": False, "text": "Dieser NAS-Ordner ist gerade nicht lesbar."})
            if u.path == "/api/nas_uebernehmen":
                pfade = [x for x in (b.get("pfade") or []) if such_datei_ok(x) or dbx_teile(x) or gdr_teile(x)][:500]
                if not pfade or not os.path.isdir(pfad(b.get("p"), b.get("m"))):
                    return self.senden(400, {"ok": False, "text": "Keine Datei ausgewählt"})
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Kopiert …", "zeit": int(time.time())}
                threading.Thread(target=nas_uebernehmen, args=(aid, b.get("p"), b.get("m"), pfade), daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if u.path == "/api/telegram":
                return self.telegram_post(b)
            if u.path == "/api/konten":
                if b.get("trennen"):
                    k = konten_lesen()
                    k.pop(b.get("plattform", ""), None)
                    if b.get("plattform") == "dropbox":
                        DBX.update(token="", bis=0)
                    konten_schreiben(k)
                    return self.senden(200, konten_status())
                if b.get("plattform") == "cults":
                    z = {"user": str(b.get("user") or "").strip(), "key": str(b.get("key") or "").strip()}
                    nick = cults_abfrage("{myself{user{nick}}}", z)["myself"]["user"]["nick"]
                    k = konten_lesen()
                    k["cults"] = dict(z, name=nick, geprueft=time.strftime("%d.%m.%Y %H:%M"))
                    konten_schreiben(k)
                    return self.senden(200, dict(konten_status(), ok=True, name=nick))
                if b.get("plattform") != "makerworld":
                    return self.senden(400, {"ok": False, "text": "Diese Plattform folgt noch."})
                if b.get("email"):
                    schritt, text = mw_anmelden(b.get("email"), b.get("passwort"), b.get("code"))
                    if schritt != "fertig":
                        return self.senden(200, dict(konten_status(), ok=True, weiter=schritt, text=text))
                    return self.senden(200, dict(konten_status(), ok=True, name=text))
                name = mw_verbinden(b.get("token"))
                return self.senden(200, dict(konten_status(), ok=True, name=name))
            if u.path == "/api/profil_laden":
                pfad(b.get("p"), b.get("m"))
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}
                threading.Thread(target=profil_auftrag, args=(aid, b.get("p"), b.get("m"), b.get("id")), daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if u.path == "/api/sammlung_umbenennen":
                return self.senden(200, {"ok": True, "plattform": sammlung_umbenennen(b.get("p"), b.get("np"))})
            if u.path == "/api/tg_fehlende":
                g = sammlung_echt(b.get("p") or "Matmire Makes")
                threading.Thread(target=tg_fehlende_holen, args=(g,), daemon=True).start()
                return self.senden(200, {"ok": True})
            if u.path == "/api/zuordnen":
                pfad(b.get("p"), b.get("m"))
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}
                threading.Thread(target=zuordnen_auftrag, args=(aid, b.get("p"), b.get("m")), daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if u.path == "/api/cults_pruefen":
                o = pfad(b.get("p"), b.get("m"))
                i = info_lesen(o)
                url = i.get("cults_url") or i.get("url") or ""
                if "cults3d.com" not in url:
                    return self.senden(400, {"ok": False, "text": "Kein Cults-Link"})
                liste = i.get("cults_dateien")
                try:
                    if not liste:
                        liste = cults_dateien_api(url)
                        info_setzen(o, cults_dateien=liste, cults_dateien_zeit=int(time.time()))
                    slug = urllib.parse.urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]
                    inh = (CULTS_INHALT or cults_inhalt_laden()).get(slug)
                    if inh and len(liste) == 1 and not liste[0]["inhalt"]:
                        liste = [{"name": liste[0]["name"], "inhalt": inh}]
                    v = cults_vergleich(o, liste)
                    if b.get("p") == "Matmire Makes" and (v["fehlt"] or v["anders"]) and SUCH_INDEX["liste"] and cults_nas_holen(o, liste, v):
                        v = cults_vergleich(o, liste)
                except Exception as e:
                    return self.senden(400, {"ok": False, "text": str(e)})
                info_setzen(o, cults_abgleich=v)
                BAUM_ZWISCHEN["veraltet"] = True
                return self.senden(200, {"ok": True, "abgleich": v})
            if u.path == "/api/packen":
                pfad(b.get("p"), b.get("m"))
                if b.get("art") not in ("ein", "aus"):
                    return self.senden(400, {"ok": False, "text": "Unbekannte Aktion"})
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}
                threading.Thread(target=pack_auftrag, args=(aid, b.get("p"), b.get("m"), b["art"]), daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if u.path == "/api/stl":
                pfad(b.get("p"), b.get("m"))
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}
                threading.Thread(target=stl_auftrag, args=(aid, b.get("p"), b.get("m"), b.get("datei")), daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if u.path == "/api/neu":
                o = pfad(b.get("p"), b.get("m"))
                os.makedirs(os.path.join(o, "Daten"), exist_ok=True)
                os.makedirs(os.path.join(o, "Bilder"), exist_ok=True)
                if b.get("url"):
                    info_schreiben(o, url=b["url"])
                return self.senden(200, {"ok": True, "plattform": sauber(b.get("p")), "modell": sauber(b.get("m"))})
            if u.path == "/api/freigabe":
                return self.senden(200, {"ok": True, "pfad": freigabe_link(b.get("p"), b.get("m"), b.get("datei"))})
            if u.path == "/api/step":
                pfad(b.get("p"), b.get("m"))
                aid = uuid.uuid4().hex[:10]
                AUFTRAEGE[aid] = {"id": aid, "status": "läuft", "schritt": "Startet …", "zeit": int(time.time())}
                threading.Thread(target=step_auftrag, args=(aid, b.get("p"), b.get("m"), b.get("datei")), daemon=True).start()
                return self.senden(200, AUFTRAEGE[aid])
            if u.path == "/api/stepvergleich":
                o = pfad(b.get("p"), b.get("m"))
                if not os.path.isfile(os.path.join(o, "Daten", sauber(b.get("datei") or ""))):
                    return self.senden(404, {"ok": False})
                w = b.get("werte") if isinstance(b.get("werte"), dict) else {}
                w = {k: w[k] for k in ("max", "mittel", "p95", "rueck_max", "vol_stl", "vol_step", "vol_delta", "flaechen", "verschoben", "tol")
                     if isinstance(w.get(k), (int, float, bool))}
                step_info_setzen(o, b["datei"], vergleich=dict(w, gegen=sauber(b.get("quelle") or ""), zeit=time.strftime("%Y-%m-%d %H:%M")))
                return self.senden(200, {"ok": True})
            if u.path == "/api/lagercheck":
                o = pfad(b.get("p"), b.get("m"))
                f = os.path.join(o, "Daten", sauber(b.get("datei") or ""))
                if not os.path.isfile(f) or not f.lower().endswith(".3mf"):
                    return self.senden(404, {"ok": False, "text": "3MF nicht gefunden"})
                fil = filamente_aus_3mf(f)
                info = info_lesen(o)
                pid = next((k for k, v in (info.get("geladen") or {}).items() if v == os.path.basename(f)), None)
                if pid:
                    try:
                        mwf = mw_profil_filamente(info.get("url"), pid)
                    except Exception as e:
                        mwf = None
                        print("MakerWorld-Filamente:", e, flush=True)
                    if mwf:
                        # Bambu-Filament-ID aus der 3MF übernehmen (gleiche Farbe und Sorte)
                        for m_ in mwf:
                            m_["id"] = next((x["id"] for x in fil if x["hex"] == m_["hex"] and x["typ"] == m_["typ"]), "")
                        fil = mwf
                fil, extra = slice_ergaenzen(o, f, fil)
                try:
                    lager = sl_lager()
                except Exception as e:
                    return self.senden(200, {"ok": True, "filamente": fil, "sl": False, "text": "SchichtLohn nicht erreichbar: " + str(e), **extra})
                ab = lager_abgleich(fil, lager)
                preise = [(x.get("gramm") or 0) * x["lager"]["preis_kg"] / 1000 for x in ab if x.get("lager") and x["lager"].get("preis_kg")]
                if preise and len(preise) == len([x for x in ab if x.get("gramm")]):
                    extra["material_euro"] = round(sum(preise), 2)
                elif extra.get("gramm_gesamt"):  # Schätzung: Preis der Hauptfarbe (erste Farbe der Datei)
                    pk = next((x["lager"]["preis_kg"] for x in ab if x.get("lager") and x["lager"].get("preis_kg")), None)
                    if pk:
                        extra["material_euro"] = round(extra["gramm_gesamt"] * pk / 1000, 2)
                return self.senden(200, {"ok": True, "filamente": ab, "sl": True, **extra})
            if u.path == "/api/sammlung":
                o = pfad(b.get("p"), b.get("m"))
                name = re.sub(r"\s+", " ", str(b.get("name") or "")).strip()[:40]
                if not name or not os.path.isdir(o):
                    return self.senden(400, {"ok": False, "text": "Name fehlt"})
                l = [x for x in info_lesen(o).get("sammlungen") or [] if x != name]
                if b.get("an"):
                    l.append(name)
                info_setzen(o, sammlungen=l or None)
                return self.senden(200, {"ok": True, "sammlungen": l})
            if u.path == "/api/tagebuch":
                o = pfad(b.get("p"), b.get("m"))
                if not os.path.isdir(o):
                    return self.senden(404, {"ok": False})
                l = [x for x in info_lesen(o).get("tagebuch") or [] if x.get("id") != b.get("loeschen")]
                e = b.get("eintrag")
                if isinstance(e, dict):
                    e = {"id": str(e.get("id") or uuid.uuid4().hex[:8]), "datum": str(e.get("datum") or time.strftime("%Y-%m-%d"))[:10],
                         "filament": str(e.get("filament") or "")[:120], "notiz": str(e.get("notiz") or "")[:2000],
                         "sterne": max(0, min(5, int(e.get("sterne") or 0))), "foto": sauber(e.get("foto") or "") if e.get("foto") else "",
                         "drucker": str(e.get("drucker") or "")[:40]}
                    l = [x for x in l if x.get("id") != e["id"]] + [e]
                l.sort(key=lambda x: x.get("datum") or "", reverse=True)
                info_setzen(o, tagebuch=l or None, **({"status": "gedruckt"} if isinstance(e, dict) else {}))
                return self.senden(200, {"ok": True, "tagebuch": l})
            if u.path == "/api/doppelte":
                o = pfad(b.get("p"), b.get("m"))
                weg = doppelte_entfernen(os.path.join(o, "Daten"),
                                         os.path.join(DATEN, ".papierkorb", time.strftime("%Y%m%d-%H%M%S")))
                return self.senden(200, {"ok": True, "weg": weg})
            if u.path == "/api/loeschen":
                o = pfad(b.get("p"), b.get("m"))
                papierkorb = os.path.join(DATEN, ".papierkorb", time.strftime("%Y%m%d-%H%M%S"))
                os.makedirs(papierkorb, exist_ok=True)
                if b.get("datei"):
                    unter = "Bilder" if b.get("art") == "bilder" else "Daten"
                    f = os.path.join(o, unter, sauber(b["datei"]))
                    if os.path.isfile(f):
                        shutil.move(f, os.path.join(papierkorb, os.path.basename(f)))
                elif os.path.isdir(o):
                    shutil.move(o, os.path.join(papierkorb, os.path.basename(o)))
                    try:
                        os.rmdir(os.path.dirname(o))
                    except OSError:
                        pass
                return self.senden(200, {"ok": True})
            if u.path == "/api/umbenennen":
                alt = pfad(b.get("p"), b.get("m"))
                neu = pfad(b.get("np") or b.get("p"), b.get("nm") or b.get("m"))
                if os.path.exists(neu):
                    return self.senden(409, {"ok": False, "text": "Diesen Namen gibt es schon"})
                os.makedirs(os.path.dirname(neu), exist_ok=True)
                shutil.move(alt, neu)
                try:
                    os.rmdir(os.path.dirname(alt))
                except OSError:
                    pass
                return self.senden(200, {"ok": True, "plattform": os.path.basename(os.path.dirname(neu)), "modell": os.path.basename(neu)})
        except ValueError as e:
            return self.senden(400, {"ok": False, "text": str(e)})
        self.senden(404, {"ok": False})


# ------------------------------------------------------------------ Designer-Sammlungen hübsch machen
# Bekannte Modellseiten für NAS-Modelle (Gruppe/Modell → Seite). Bilder, Titel und Beschreibung kommen von dort,
# die Dateien bleiben auf der NAS. Eigene Ergänzungen: /daten/.designer_links.json mit gleichem Aufbau.
MMF = "https://www.myminifactory.com/object/3d-print-"
DESIGNER_LINKS = {
    "Matmire Makes": {
        "Ball Python Snake": MMF + "ball-python-snake-articulated-toy-print-in-place-body-snap-fit-head-cute-flexi-252304",
        "Capybara": MMF + "capybara-articulated-figure-print-in-place-body-snap-fit-head-cute-flexi-333746",
        "CrestedGecko": MMF + "crested-gecko-articulated-toy-snap-fit-head-cute-flexi-285281",
        "Ferret": MMF + "ferret-articulated-fidget-print-in-place-body-snap-fit-head-cute-flexi-327340",
        "GhostCrab": MMF + "ghost-crab-articulated-cute-figure-print-in-place-339977",
        "HammerShark": MMF + "hammerhead-shark-articulated-toy-print-in-place-body-snap-fit-head-cute-flexi-258863",
        "Leopard Gecko": MMF + "leopard-gecko-articulated-toy-print-in-place-body-snap-fit-head-cute-flexi-241472",
        "Platypus": MMF + "platypus-articulated-fidget-print-in-place-cute-animal-361678",
        "Rat": MMF + "rat-articulated-fidget-print-in-place-body-snap-fit-head-cute-flexi-375496",
        "RoboLotl": MMF + "robolotl-robot-axolotl-print-in-place-body-snap-fit-head-cute-flexi-306479",
        "Tardigrade": MMF + "tardigrade-water-bear-print-in-place-body-snap-fit-head-cute-flexi-292305",
        "Triceratops": MMF + "triceratops-articulated-fidget-dinosaur-print-in-place-cute-animal-368153",
        "Tarantula r": MMF + "tarantula-articulated-figure-snap-fit-assembly-cute-posable-flexi-spider-405145",
        "WhitesTreeFrog": MMF + "tree-frog-articulated-fidget-print-in-place-body-snap-fit-head-cute-flexi-321299",
        "great white shark": MMF + "great-white-shark-print-in-place-body-snap-fit-head-cute-flexi-271122",
        "rattlesnake": MMF + "rattlesnake-print-in-place-body-snap-fit-head-cute-flexi-265275",
        "SantaBeardie": MMF + "santa-beardie-variants-subscriber-exclusive-265524",
        "Tortoise": MMF + "tortoise-articulated-fidget-print-in-place-cute-turtle-flexi-355609",
        "Mini Cat": "https://www.myminifactory.com/tribes/MatMireMakes/posts/Exclusive_MMMini_Cat-46561",
        "Mini Axolotl": "https://www.myminifactory.com/tribes/MatMireMakes/posts/Exclusive_MMMini_Axolotl-34656",
        "Mini BeardedDragon": "https://www.myminifactory.com/tribes/MatMireMakes/posts/Exclusive_MMMini_Bearded_Dragon-33056",
        "Mini Ferret": "https://www.myminifactory.com/tribes/MatMireMakes/posts/Subscriber_Exclusive_MMMini_Ferret-38106",
        "Mini Tiger": "https://www.myminifactory.com/tribes/MatMireMakes/posts/Exclusive_MMMini_Tiger-39723",
        "Jackalope": "https://www.myminifactory.com/tribes/MatMireMakes/posts/BONUS_MMMini_Jackalopes-46897",
        "WinterFerret": "https://www.myminifactory.com/tribes/MatMireMakes/posts/November_Exclusive_Winter_Ferret-29403",
    },
}


def bild_art(kopf):
    """Echte Bildart aus den ersten Bytes – Cults liefert als „Bild“ manchmal ein MP4-Video."""
    if kopf[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if kopf[:4] == b"\x89PNG":
        return ".png"
    if kopf[:4] == b"RIFF" and kopf[8:12] == b"WEBP":
        return ".webp"
    if kopf[:4] == b"GIF8":
        return ".gif"
    if kopf[4:8] == b"ftyp" and kopf[8:12] in (b"avif", b"avis"):
        return ".avif"
    return None  # Video, HTML-Fehlerseite o. Ä.


def web_bilder_pruefen():
    """Einmalig: bereits geholte Web-Bilder mit falscher Endung umbenennen, Videos entfernen."""
    marke = os.path.join(DATEN, ".web_bilder_geprueft")
    if os.path.exists(marke):
        return
    n = 0
    for g in set(DESIGNER_LINKS) | set(DESIGNER_CULTS):
        pg = os.path.join(DATEN, g)
        if not os.path.isdir(pg):
            continue
        for m in os.listdir(pg):
            bo = os.path.join(pg, m, "Bilder")
            if not os.path.isdir(bo):
                continue
            for d in dateien(bo):
                if not d["name"].startswith("0web_"):
                    continue
                f = os.path.join(bo, d["name"])
                with open(f, "rb") as h:
                    art = bild_art(h.read(16))
                if art is None:
                    os.remove(f)
                    n += 1
                elif not d["name"].lower().endswith(art):
                    os.replace(f, os.path.splitext(f)[0] + art)
                    n += 1
    with open(marke, "w") as h:
        h.write(time.strftime("%Y-%m-%d %H:%M"))
    BAUM_ZWISCHEN["veraltet"] = True
    print(f"Web-Bilder geprüft: {n} korrigiert", flush=True)


def huebscher_titel(t):
    """„WhitesTreeFrog“ → „Whites Tree Frog“, „Tarantula r“ → „Tarantula“, „great white shark“ → „Great White Shark“."""
    t = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t or "")
    t = re.sub(r"\s+[rR]$", "", t).strip()
    if t and t == t.lower():
        t = t.title()
    return t


def mmf_seite(url):
    """MyMiniFactory-Modellseite lesen: Titel, Beschreibung (Text) und große Bilder."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                                                             "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"})
    with urllib.request.urlopen(req, timeout=30) as r:
        h = r.read().decode("utf-8", "replace")
    titel, text = "", ""
    for roh in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S):
        try:
            j = json.loads(roh)
        except ValueError:
            continue
        if isinstance(j, dict) and j.get("@type") == "Product":
            titel, text = j.get("name") or "", j.get("description") or ""
            break
    if "/tribes/" in url:  # Tribe-Beitrag: Text aus der Meta-Beschreibung, Bilder aus den Beitragsbildern
        import html as hh
        m = re.search(r"<title>([^<|]+)", h)
        titel = re.sub(r"^\s*(?:Subscriber\s+)?(?:Exclusive|BONUS|Out of the Vault|November Exclusive)\s*:\s*", "",
                       (m.group(1) if m else "").strip(), flags=re.I).rstrip("! ").replace("MMMini", "Mini")
        m = re.search(r'<meta name="description" content="([^"]*)"', h)
        roh = hh.unescape(m.group(1)) if m else ""
        roh = roh.split("Pictured Prints")[0]
        roh = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", roh)
        text = "\n".join(z for z in (x.strip(" *") for x in roh.split("\n"))
                         if z and "NO LONGER INCLUDED" not in z.upper() and "re-released" not in z)
        bilder = list(dict.fromkeys(re.findall(r'https://cdn2\.myminifactory\.com/assets/images/static-page/[^"\'\s)<>]+', h)))
        return {"titel": titel, "text": text, "bilder": bilder[:12]}
    bilder = []
    for b in re.findall(r'https://assets\.myminifactory\.com/object-images/[^"\'\s)<>]+\.(?:jpg|jpeg|png|webp)', h, re.I):
        b = re.sub(r"/images/\d+X\d+-", "/images/", b)
        if b not in bilder:
            bilder.append(b)
    return {"titel": titel, "text": text, "bilder": bilder[:12]}


def designer_anreichern(o, url):
    """Bilder, Titel und Beschreibung einer Designer-Seite in ein vorhandenes Modell übernehmen."""
    s = mmf_seite(url)
    bo = os.path.join(o, "Bilder")
    os.makedirs(bo, exist_ok=True)
    n = 0
    for b in s["bilder"]:
        try:
            req = urllib.request.Request(b, headers={"User-Agent": "Mozilla/5.0 (ModelBrowser)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                daten = r.read(15 * 1024 ** 2)
            if len(daten) < 5000:
                continue
            art = bild_art(daten[:16])
            if not art:
                continue
            n += 1
            with open(os.path.join(bo, f"0web_{n:02d}{art}"), "wb") as f:
                f.write(daten)
        except Exception as ex:
            print("Bild nicht geladen:", b, ex, flush=True)
    if n:  # echte Fotos vorhanden → selbst erzeugte 3D-Vorschau weg
        for d in dateien(bo):
            if d["name"].startswith("vorschau_3d"):
                os.remove(os.path.join(bo, d["name"]))
    werte = {"url": url, "web_geholt": True}
    kurz = re.split(r"\s*[,(]", s["titel"])[0].strip()
    if kurz:
        werte["titel"] = kurz
    if s["text"]:
        absaetze = [__import__("html").escape(a.strip()) for a in s["text"].split("\n") if a.strip()]
        werte["beschreibung"] = "".join(f"<p>{a}</p>" for a in absaetze[:12])
    info_setzen(o, **werte)
    return n


DESIGNER_SPERRE = threading.Lock()


def designer_sammlungen():
    """Nie zweimal gleichzeitig (Start und Einlesen können zusammenfallen)."""
    if DESIGNER_SPERRE.acquire(blocking=False):
        try:
            designer_abgleich()
        finally:
            DESIGNER_SPERRE.release()


def designer_abgleich():
    """Einmalig je Modell: Designer-Seite holen bzw. Titel aufhübschen."""
    links = {g: dict(l) for g, l in DESIGNER_LINKS.items()}
    for g, l in (json_lesen(os.path.join(DATEN, ".designer_links.json")) or {}).items():
        if isinstance(l, dict):
            links.setdefault(g, {}).update(l)
    for g, l in links.items():
        pg = os.path.join(DATEN, g)
        if not os.path.isdir(pg):
            continue
        for m in sorted(os.listdir(pg)):
            o = os.path.join(pg, m)
            i = info_lesen(o)
            if not i or i.get("web_geholt"):
                continue
            url = l.get(m) or l.get(i.get("titel") or "")
            try:
                if url and not i.get("url"):
                    n = designer_anreichern(o, url)
                    print(f"{g}: {m} – {n} Bilder von der Designer-Seite", flush=True)
                    continue
            except Exception as ex:
                print(f"{g}: {m} – Seite nicht lesbar: {ex}", flush=True)
            if not i.get("url"):
                t = huebscher_titel(i.get("titel") or m)
                if t != i.get("titel"):
                    info_setzen(o, titel=t, autor=g)
    try:
        designer_cults()
    except Exception as ex:
        print("Cults-Designer:", ex, flush=True)
    try:
        designer_patreon()
    except Exception as ex:
        print("Patreon-Links:", ex, flush=True)
    try:
        designer_patreon_fotos()
    except Exception as ex:
        print("Patreon-Fotos:", ex, flush=True)
    try:
        patreon_cults_verknuepfen()
    except Exception as ex:
        print("Patreon → Cults:", ex, flush=True)
    try:
        doppelte_rueckgaengig()
    except Exception as ex:
        print("Doppelte rückgängig:", ex, flush=True)
    for g in DESIGNER_CULTS:
        try:
            doppelte_zusammenfuehren(g)
        except Exception as ex:
            print("Doppelte:", g, ex, flush=True)
    try:
        downloads_falsch_entfernen()
    except Exception as ex:
        print("Falsche Kopien:", ex, flush=True)
    if time.time() - SUCH_INDEX["zeit"] < 3600:  # Downloads (JDownloader) gleich prüfen, sonst nach dem Neueinlesen der NAS
        threading.Thread(target=downloads_zuordnen, daemon=True).start()
    such_anstossen()
    try:
        web_bilder_pruefen()
    except Exception as ex:
        print("Web-Bilder prüfen:", ex, flush=True)



# Designer, deren Modelle auf Cults liegen (Gruppe → Cults-Nick). Abfrage über das verbundene Cults-Konto (nur lesen).
DESIGNER_CULTS = {"Matmire Makes": "MatMire_Makes", "Flexi Factory": "FlexiFactory", "PA1 Maker": "PA1_MAKER", "Koza Design": "KOZA"}
# Designer mit Patreon-Seite: Link steht am Ende der Beschreibung jedes Modells.
DESIGNER_PATREON = {"Koza Design": "https://www.patreon.com/KozaDesign"}


# Patreon-Kampagnen, deren Bonus-Beiträge (Magnete, Anhänger …) die Originalfotos liefern
PATREON_KAMPAGNE = {"Matmire Makes": "8698472"}
BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"
ART_WOERTER = {"magnet": "magnet", "keychain": "keychain", "ornament": "ornament"}


def patreon_beitraege(kampagne):
    """Alle Beiträge einer Kampagne: [{titel, url, bild}]. Öffentliche Schnittstelle, ohne Anmeldung."""
    url = ("https://www.patreon.com/api/posts?filter[campaign_id]=" + kampagne +
           "&filter[contains_exclusive_posts]=true&sort=-published_at&fields[post]=title,url,image,content&page[count]=50"
           "&include=images,media&fields[media]=image_urls")
    erg = []
    for _ in range(40):
        req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=40) as r:
            j = json.loads(r.read())
        medien = {}
        for x in j.get("included") or []:
            u = (x.get("attributes") or {}).get("image_urls") or {}
            if x.get("type") == "media" and (u.get("original") or u.get("default")):
                medien[str(x.get("id"))] = u.get("original") or u.get("default")
        for p in j.get("data") or []:
            a = p.get("attributes") or {}
            bild = (a.get("image") or {}).get("large_url") or (a.get("image") or {}).get("url") or ""
            rel = p.get("relationships") or {}
            ids = [str(x.get("id")) for k in ("images", "media") for x in ((rel.get(k) or {}).get("data") or [])]
            alle = list(dict.fromkeys(medien[i] for i in ids if i in medien))
            if a.get("title") and a.get("url"):
                erg.append({"titel": a["title"], "url": a["url"], "bild": bild, "bilder": alle, "id": str(p.get("id") or ""),
                            "text": a.get("content") or ""})
        url = (j.get("links") or {}).get("next")
        if not url:
            break
    return erg


from html import unescape as html_unescape
CULTS_LINK_RE = re.compile(r'<a[^>]+href="(https?://(?:www\.)?cults3d\.com/[^"]+)"[^>]*>(.*?)</a>', re.S)
TITEL_FUELL = {"santa", "hat", "version", "with", "w", "3mf", "v", "included", "currently", "vaulted", "the"}


def titel_kern(t, g):
    """„MMMini Sloth + Santa Hat (v02)“ und „MMMini Sloth mini sloth santa“ → {"mini", "sloth"}."""
    t = re.sub(r"\([^)]*\)", " ", html_unescape(re.sub(r"<[^>]+>", " ", t or "")))
    t = re.split(r"\s\+\s", t)[0]
    w = re.findall(r"[a-z0-9]+", anzeige_titel(t.strip(" -"), g).lower().replace("mmmini", "mini "))
    return frozenset(x for x in w if x not in TITEL_FUELL and not re.fullmatch(r"v\d+[a-z]*", x))


def patreon_cults_verknuepfen(g="Matmire Makes"):
    """Subscriber-Exclusives (Minis …) liegen als nicht öffentliche Cults-Seiten vor; die Links stehen in den
    Patreon-Beiträgen. Passende Modelle bekommen cults_url, damit der Cults-Abgleich auch sie prüft."""
    k = PATREON_KAMPAGNE.get(g)
    pg = os.path.join(DATEN, g)
    if not k or not os.path.isdir(pg):
        return 0
    links = {}
    try:  # Links aus dem Repo (Patreon-Beitrag ist nur für Mitglieder lesbar)
        sha = open(os.path.join(DATEN, ".code", "STAND")).read().strip() or "main"
        req = urllib.request.Request(f"https://cdn.jsdelivr.net/gh/MitKIprogrammieren/Schichtlohn@{sha}/modelbrowser/cults_links.txt",
                                     headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            for z in r.read().decode("utf-8").splitlines():
                if "=" in z and not z.startswith("#"):
                    t, u = z.split("=", 1)
                    kern = titel_kern(t, g)
                    if kern and kern not in links:
                        links[kern] = u.strip()
    except Exception as e:
        print("Cults-Links nicht geladen:", e, flush=True)
    beitr = patreon_beitraege(k)
    for p in beitr:  # die Übersicht liefert keinen Text – einzeln nachladen (nur öffentliche Beiträge)
        if p.get("text") or not p.get("id"):
            continue
        try:
            req = urllib.request.Request(f"https://www.patreon.com/api/posts/{p['id']}?fields[post]=content",
                                         headers={"User-Agent": BROWSER_UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                p["text"] = ((json.loads(r.read()).get("data") or {}).get("attributes") or {}).get("content") or ""
        except Exception:
            pass
        time.sleep(0.3)
    mit = [p for p in beitr if "cults3d" in (p.get("text") or "")]
    print(f"Patreon → Cults: {len(beitr)} Beiträge, {sum(1 for p in beitr if p.get('text'))} mit Text, {len(mit)} mit Cults-Link"
          + (": " + " | ".join(re.findall(r'cults3d\.com[^"<\s]{0,80}', mit[0]["text"])[:3]) if mit else ""), flush=True)
    for p in beitr:
        for u, t in CULTS_LINK_RE.findall(p.get("text") or ""):
            kern = titel_kern(t, g)
            if kern and kern not in links:
                links[kern] = html_unescape(u).split("?")[0]
    n = 0
    for m in sorted(os.listdir(pg)):
        o = os.path.join(pg, m)
        i = info_lesen(o)
        if m.startswith(".") or not i or "cults3d.com" in (i.get("url") or "") + (i.get("cults_url") or ""):
            continue
        u = links.get(titel_kern(m, g)) or links.get(titel_kern(i.get("titel") or "", g))
        if u:
            info_setzen(o, cults_url=u)
            n += 1
            print(f"{g}: {m} – Cults-Seite aus Patreon: {u}", flush=True)
    print(f"Patreon → Cults: {len(links)} Links, {n} Modelle verknüpft", flush=True)
    return n


def art_woerter(t):
    w = set(re.findall(r"[a-z0-9]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t or "").lower().replace("key chain", "keychain")))
    return {k for k, v in ART_WOERTER.items() if any(x.startswith(v) for x in w)}


def anzeige_titel(t, g=None):
    """Dateiname eines Designers → lesbarer Name: „MMM_Sloth_R (1)“ → „Sloth“, „MMMini Jackalopes v01 @Print3DWorld“ → „Mini Jackalopes“,
    „MatMire Maker - Bunny Rabbit“ (in Sammlung Matmire Makes) → „Bunny Rabbit“."""
    t = str(t or "").replace("_", " ")
    vor, strich, rest = t.partition(" - ")
    kurz = lambda x: re.sub(r"[^a-z0-9]", "", x.lower())
    if strich and rest.strip() and (kurz(vor) in ("mmm", "mmmini") or g and kurz(vor)[:6] == kurz(g)[:6] and len(kurz(vor)) >= 6):
        t = ("Mini " if kurz(vor) == "mmmini" else "") + rest
    t = re.sub(r"\s*@\S+", "", t)
    t = re.sub(r"\s*\(\d+\)$", "", t)
    t = re.sub(r"^MMMini\s*", "Mini ", t)
    t = re.sub(r"^MMM\s+", "", t)
    for _ in range(6):  # Anhängsel wie „4Color v01 BambuEtc“, „NoAMS“, „Multicolor“ weg
        t = re.sub(r"\s+(v\d+(\.\d+)*[a-z]?|[pPrR])$", "", t.strip())  # „V2“ groß bleibt: oft ein eigenes Modell
        t = re.sub(r"\s+(\d+\s*colou?rs?|multi\s*colou?r|(no\s*)?ams|bambu\w*|prusa\w*|etc)$", "", t, flags=re.I)
    t = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:1].upper() + t[1:] if t else t


def patreon_treffer(titel, beitraege):
    """Bonus-Beitrag zu einem Modell: alle Namenswörter (Tippfehler erlaubt) und die Art (Magnet/Anhänger) passen.
    Eine Figur nimmt bevorzugt einen Beitrag ohne Magnet/Anhänger im Titel."""
    import difflib
    titel = anzeige_titel(titel)
    kern = wort_set(titel) - {"magnet", "magnets", "keychain", "key", "chain", "and", "ornament", "bonu", "model", "10x2", "p"}
    kern = {w for w in kern if not re.fullmatch(r"\d+(x\d+)?", w)}
    art = art_woerter(titel)
    if not kern:
        return None
    kand = []
    for b in beitraege:
        bw = wort_set(b["titel"])
        if art and not art <= art_woerter(b["titel"]):
            continue
        if all(any(w == x or len(w) >= 3 and x.startswith(w) or
                   abs(len(w) - len(x)) <= 2 and difflib.SequenceMatcher(None, w, x).ratio() >= 0.8 for x in bw) or
               any(w == x + y for x in bw for y in bw) for w in kern):
            kand.append((art_woerter(b["titel"]) != art, "mini" in bw and "mini" not in kern, len(b["titel"]), b["titel"], b))
    return min(kand, key=lambda x: x[:4])[4] if kand else None


def patreon_bilder(b):
    """Fotos eines Beitrags: alle Bilder des Beitrags, sonst aus der Beitragsseite, sonst das Titelbild."""
    if len(b.get("bilder") or []) > 1:
        return b["bilder"][:10]
    urls = []
    try:
        req = urllib.request.Request(b["url"], headers={"User-Agent": BROWSER_UA})
        with urllib.request.urlopen(req, timeout=40) as r:
            h = r.read().decode("utf-8", "replace").replace("\\u0026", "&").replace("\\/", "/").replace("&amp;", "&")
        for u in re.findall(r'https://c\d+\.patreonusercontent\.com/[^"\'\s\\]+/p/post/' + re.escape(b["id"]) + r'/[^"\'\s\\]+', h):
            schluessel = re.search(r"/p/post/\d+/([0-9a-f]+)/", u)
            if schluessel and all(schluessel.group(1) not in x for x in urls):
                urls.append(u)
    except Exception as e:
        print("Patreon-Seite:", b["url"], e, flush=True)
    if not urls and b.get("bild"):
        urls = [b["bild"]]
    return urls[:10]


def patreon_anreichern(o, b):
    bo = os.path.join(o, "Bilder")
    os.makedirs(bo, exist_ok=True)
    n = 0
    for alt in dateien(bo):  # beim erneuten Holen die alten Patreon-Fotos ersetzen
        if alt["name"].startswith("0web_") and info_lesen(o).get("quelle_bilder") == "Patreon":
            os.remove(os.path.join(bo, alt["name"]))
    for u in patreon_bilder(b):
        try:
            req = urllib.request.Request(u, headers={"User-Agent": BROWSER_UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                daten = r.read(15 * 1024 ** 2)
            art = bild_art(daten[:16])
            if len(daten) < 5000 or not art:
                continue
            n += 1
            with open(os.path.join(bo, f"0web_{n:02d}{art}"), "wb") as f:
                f.write(daten)
        except Exception as ex:
            print("Patreon-Bild nicht geladen:", ex, flush=True)
    if n:  # 3D-Vorschau und Plattenbilder aus dem Archiv weichen den echten Fotos
        for d in dateien(bo):
            if d["name"].startswith(("vorschau_3d", "bild_zip_")):
                os.remove(os.path.join(bo, d["name"]))
    info_setzen(o, url=b["url"], quelle_bilder="Patreon", patreon_geprueft=4)
    return n


def designer_patreon_fotos(nur_gruppe=None):
    """Modelle ohne Modellseite (z. B. Bonus-Magnete aus dem Drive-Ordner) bekommen die Fotos ihres Patreon-Beitrags."""
    for g, kampagne in PATREON_KAMPAGNE.items():
        pg = os.path.join(DATEN, g)
        if nur_gruppe and g != nur_gruppe or not os.path.isdir(pg):
            continue
        offen = []
        for m in sorted(os.listdir(pg)):
            i = info_lesen(os.path.join(pg, m))
            fotos = any(d["name"].startswith(("0web_", "eigen_")) for d in dateien(os.path.join(pg, m, "Bilder")))
            if i and (not i.get("patreon_geprueft") and designer_offen(i) or
                      i.get("quelle_bilder") == "Patreon" and i.get("patreon_geprueft") not in (3, 4) or
                      not fotos and i.get("patreon_geprueft") != 4):  # nur 3D-Vorschau/Slicerbild: Originalfotos suchen
                offen.append(m)
        if not offen:
            continue
        try:
            beitraege = patreon_beitraege(kampagne)
        except Exception as ex:
            print(f"Patreon ({g}):", ex, flush=True)
            continue
        print(f"Patreon: {len(beitraege)} Beiträge von {g}", flush=True)
        for m in offen:
            o = os.path.join(pg, m)
            i = info_lesen(o)
            b = patreon_treffer(i.get("titel") or m, beitraege)
            if b and i.get("quelle_bilder") == "Patreon" and b["url"] == i.get("url") and i.get("patreon_geprueft") == 2:
                info_setzen(o, patreon_geprueft=4)  # war schon richtig
            elif b:
                print(f"{g}: {m} – {patreon_anreichern(o, b)} Fotos von Patreon ({b['titel']})", flush=True)
                if i.get("titel") in (None, "", m) or i.get("titel") != anzeige_titel(i.get("titel")):
                    info_setzen(o, titel=anzeige_titel(i.get("titel") or m))
            elif i.get("quelle_bilder") == "Patreon":  # früher falsch zugeordnet: Fotos und Link wieder weg
                bo = os.path.join(o, "Bilder")
                for d in dateien(bo):
                    if d["name"].startswith("0web_"):
                        os.remove(os.path.join(bo, d["name"]))
                info_setzen(o, url=None, quelle_bilder=None, patreon_geprueft=4)
                print(f"{g}: {m} – Patreon-Fotos entfernt (passten nicht)", flush=True)
            else:
                info_setzen(o, patreon_geprueft=4)
        BAUM_ZWISCHEN["veraltet"] = True


def doppelte_zusammenfuehren(g):
    """Modelle einer Designer-Sammlung mit gleichem Namen („MMMini Spider“ / „MMMini Spider (1)“) zu einem zusammenlegen.
    Gleiche Dateien (Name und Größe) werden nicht doppelt behalten; das leere Doppel kommt in den Papierkorb."""
    pg = os.path.join(DATEN, g)
    if not os.path.isdir(pg):
        return 0
    gruppen = {}
    for m in sorted(os.listdir(pg)):
        o = os.path.join(pg, m)
        if m.startswith(".") or not os.path.isdir(o):
            continue
        k = anzeige_titel(m, g).lower()  # nur der Ordnername zählt – Titel sind oft zu allgemein
        if g == "Matmire Makes":  # „Snail & Slug with Holiday Extras“ (Cults) = „MMM Snail Slug v01m“ (Download)
            k = " ".join(re.sub(r"\s+with\s+.*$", "", k).replace("&", " ").replace(" and ", " ").split())
        if k:
            gruppen.setdefault(k, []).append(m)
    n = 0
    for k, liste in gruppen.items():
        if len(liste) < 2:
            continue
        def rang(m):
            i, b = info_lesen(os.path.join(pg, m)), dateien(os.path.join(pg, m, "Bilder"))
            return (not any(x["name"].startswith(("0web_", "eigen_")) for x in b), not i.get("url"), len(m), m)
        liste.sort(key=rang)
        haupt = os.path.join(pg, liste[0])
        hi = info_lesen(haupt)
        for m in liste[1:]:
            o = os.path.join(pg, m)
            for unter in ("Daten", "Bilder"):
                q = os.path.join(o, unter)
                if not os.path.isdir(q):
                    continue
                if unter == "Bilder" and any(x["name"].startswith(("0web_", "eigen_")) for x in dateien(os.path.join(haupt, "Bilder"))):
                    if not any(x["name"].startswith("eigen_") for x in dateien(q)):
                        continue  # Hauptmodell hat schon Fotos; eigene Fotos vom Doppel aber mitnehmen
                os.makedirs(os.path.join(haupt, unter), exist_ok=True)
                for x in dateien(q):
                    if unter == "Bilder" and not x["name"].startswith("eigen_") and \
                            any(y["name"].startswith(("0web_", "eigen_")) for y in dateien(os.path.join(haupt, "Bilder"))):
                        continue
                    z = freier_platz_name(os.path.join(haupt, unter), x["name"], x["groesse"])
                    if z:
                        shutil.move(os.path.join(q, x["name"]), z)
            i = info_lesen(o)
            werte = {}
            for f in ("status", "notiz", "bewertung", "filament", "url"):
                if i.get(f) and not hi.get(f):
                    werte[f] = i[f]
            for f in ("tagebuch", "sammlungen", "nas"):
                if i.get(f):
                    werte[f] = (hi.get(f) or []) + [x for x in i[f] if x not in (hi.get(f) or [])]
            if hi.get("platzhalter") and dateien(os.path.join(haupt, "Daten")):
                werte["platzhalter"] = None
            if werte:
                info_setzen(haupt, **werte)
                hi = info_lesen(haupt)
            zd = os.path.join(DATEN, ".zuordnung.json")  # feste NAS-Zuordnungen umbiegen, sonst entsteht das Doppel neu
            zu = json_lesen(zd) or {}
            nas_pfade = [e.get("pfad") for e in i.get("nas") or [] if e.get("pfad")]
            if isinstance(zu, dict) and (any(v == [g, m] for v in zu.values()) or nas_pfade):
                zu = {a: [g, liste[0]] if v == [g, m] else v for a, v in zu.items()}
                zu.update({x: [g, liste[0]] for x in nas_pfade})  # sonst legt das Einlesen das Doppel immer wieder an
                json_schreiben(zd, zu)
            os.makedirs(os.path.join(DATEN, ".papierkorb"), exist_ok=True)
            shutil.move(o, os.path.join(DATEN, ".papierkorb", f"{g} – {m} – doppelt – {int(time.time())}"))
            n += 1
            print(f"{g}: „{m}“ mit „{liste[0]}“ zusammengelegt", flush=True)
    if n:
        BAUM_ZWISCHEN["veraltet"] = True
    return n



def modell_zusammenlegen(p_von, m_von, p_ziel, m_ziel, np=None, nm=None):
    """Ein Modell in ein anderes legen – auch über Plattformen hinweg (z. B. Cults-Seite + NAS-ZIP aus 3D Sets).
    Dateien, Bilder, NAS-Verknüpfungen, Notizen und (falls dem Ziel fehlt) die gespeicherte Seite wandern mit;
    das leere Modell kommt in den Papierkorb. Mit np/nm wird das Ergebnis danach noch verschoben/umbenannt."""
    von, ziel = pfad(p_von, m_von), pfad(p_ziel, m_ziel)
    if von == ziel or not os.path.isdir(von) or not os.path.isdir(ziel):
        raise ValueError("Beide Modelle müssen existieren und verschieden sein.")
    vi, zi = info_lesen(von), info_lesen(ziel)
    ziel_hat_fotos = any(x["name"].startswith(("0web_", "eigen_")) for x in dateien(os.path.join(ziel, "Bilder")))
    n = 0
    for unter in ("Daten", "Bilder"):
        q = os.path.join(von, unter)
        if not os.path.isdir(q):
            continue
        os.makedirs(os.path.join(ziel, unter), exist_ok=True)
        for x in dateien(q):
            if unter == "Bilder" and ziel_hat_fotos and not x["name"].startswith("eigen_"):
                continue
            z = freier_platz_name(os.path.join(ziel, unter), x["name"], x["groesse"])
            if z:
                shutil.move(os.path.join(q, x["name"]), z)
                n += 1
    if os.path.exists(os.path.join(von, "seite.html")) and not os.path.exists(os.path.join(ziel, "seite.html")):
        shutil.move(os.path.join(von, "seite.html"), os.path.join(ziel, "seite.html"))
    werte = {}
    for f in ("status", "notiz", "bewertung", "filament", "url", "titel", "beschreibung", "autor", "cults_url"):
        if vi.get(f) and not zi.get(f):
            werte[f] = vi[f]
    for f in ("tagebuch", "sammlungen", "nas"):
        if vi.get(f):
            werte[f] = (zi.get(f) or []) + [x for x in vi[f] if x not in (zi.get(f) or [])]
    if zi.get("platzhalter") and dateien(os.path.join(ziel, "Daten")) + (werte.get("nas") or zi.get("nas") or []):
        werte["platzhalter"] = None
    if werte:
        info_setzen(ziel, **werte)
    if np or nm:
        neu = pfad(np or p_ziel, nm or m_ziel)
        if neu != ziel:
            if os.path.exists(neu):
                raise ValueError("Am neuen Platz gibt es schon ein Modell mit dem Namen.")
            os.makedirs(os.path.dirname(neu), exist_ok=True)
            shutil.move(ziel, neu)
            try:
                os.rmdir(os.path.dirname(ziel))
            except OSError:
                pass
            ziel = neu
    gz, mz = os.path.basename(os.path.dirname(ziel)), os.path.basename(ziel)
    zd = os.path.join(DATEN, ".zuordnung.json")  # NAS-Zuordnungen umbiegen, sonst entsteht das Doppel beim Einlesen neu
    zu = json_lesen(zd) or {}
    if isinstance(zu, dict):
        alt = {(p_von, m_von), (p_ziel, m_ziel)}
        zu = {a: [gz, mz] if isinstance(v, list) and tuple(v) in alt else v for a, v in zu.items()}
        zu.update({e["pfad"]: [gz, mz] for e in info_lesen(ziel).get("nas") or [] if e.get("pfad")})
        json_schreiben(zd, zu)
    os.makedirs(os.path.join(DATEN, ".papierkorb"), exist_ok=True)
    shutil.move(von, os.path.join(DATEN, ".papierkorb", f"{p_von} – {m_von} – zusammengelegt – {int(time.time())}"))
    try:
        os.rmdir(os.path.dirname(von))
    except OSError:
        pass
    BAUM_ZWISCHEN["veraltet"] = True
    print(f"Zusammengelegt: „{p_von}/{m_von}“ → „{gz}/{mz}“ ({n} Dateien/Bilder)", flush=True)
    return {"ok": True, "plattform": gz, "modell": mz, "verschoben": n}

DOPPEL_RUECK_AB = 1797616800  # 18.12.2026 19:00 Uhr: an dem Abend wurden über Titel falsche Modelle zusammengelegt
DOPPEL_RUECK_MARKE = os.path.join(DATEN, ".doppelte-rueckgaengig-1")


def doppelte_rueckgaengig():
    """Einmalig: falsch zusammengelegte Modelle (PA1 Maker, Flexi Factory usw.) aus dem Papierkorb zurückholen –
    samt ihrer Dateien, die ins andere Modell gewandert waren, und ihrer NAS-Verknüpfungen."""
    if os.path.exists(DOPPEL_RUECK_MARKE):
        return
    pk = os.path.join(DATEN, ".papierkorb")
    liste = []
    for x in os.listdir(pk) if os.path.isdir(pk) else []:
        mm = re.fullmatch(r"(.+) – (.+) – doppelt – (\d+)", x)
        if mm and int(mm.group(3)) >= DOPPEL_RUECK_AB and mm.group(1) != "Matmire Makes":
            liste.append((os.stat(os.path.join(pk, x)).st_ctime, x, mm.group(1), mm.group(2)))
    liste.sort()
    vorher = liste[0][0] - 5 if liste else 0
    n = 0
    for ende, x, g, m in liste:
        pg, q = os.path.join(DATEN, g), os.path.join(pk, x)
        ziel = os.path.join(pg, m)
        if os.path.exists(ziel):
            vorher = ende
            continue
        shutil.move(q, ziel)
        zurueck = 0
        for andere in os.listdir(pg):  # Dateien, die genau bei diesem Zusammenlegen ins andere Modell gewandert sind
            if andere == m or andere.startswith("."):
                continue
            for unter in ("Daten", "Bilder"):
                d = os.path.join(pg, andere, unter)
                for f in os.listdir(d) if os.path.isdir(d) else []:
                    fp = os.path.join(d, f)
                    if os.path.isfile(fp) and vorher < os.stat(fp).st_ctime <= ende + 0.001:
                        os.makedirs(os.path.join(ziel, unter), exist_ok=True)
                        shutil.move(fp, os.path.join(ziel, unter, f))
                        zurueck += 1
        nas = {e.get("pfad") for e in info_lesen(ziel).get("nas") or [] if e.get("pfad")}
        if nas:
            for andere in os.listdir(pg):
                o = os.path.join(pg, andere)
                if andere != m and os.path.isdir(o):
                    i = info_lesen(o)
                    if any(e.get("pfad") in nas for e in i.get("nas") or []):
                        info_setzen(o, nas=[e for e in i["nas"] if e.get("pfad") not in nas])
            zd = os.path.join(DATEN, ".zuordnung.json")
            zu = json_lesen(zd)
            if isinstance(zu, dict) and any(k in nas for k in zu):
                json_schreiben(zd, {k: [g, m] if k in nas else v for k, v in zu.items()})
        vorher = ende
        n += 1
        print(f"Zurückgeholt: {g}/{m} ({zurueck} Dateien)", flush=True)
    BAUM_ZWISCHEN["veraltet"] = True
    with open(DOPPEL_RUECK_MARKE, "w") as f:
        f.write(f"{n} Modelle zurückgeholt\n")
    print(f"Doppelte rückgängig: {n} Modelle zurückgeholt", flush=True)


def downloads_zuordnen():
    """Leere Designer-Modelle („Fehlt“) mit Dateien von der NAS füllen, die z. B. JDownloader in einen Download-Ordner
    gelegt hat – nur bei genau gleichem Namen (MMM_Beaver_v01.zip → „Beaver“). Kopiert, das Original bleibt liegen."""
    try:
        jd_aufgeteilt_zusammenlegen()
    except Exception as e:
        print("Zusammenlegen:", e, flush=True)
    for g in DESIGNER_CULTS:
        pg = os.path.join(DATEN, g)
        if not os.path.isdir(pg):
            continue
        leer, alle, angelegt = {}, set(), 0
        for m in os.listdir(pg):
            o = os.path.join(pg, m)
            if m.startswith(".") or not os.path.isdir(o):
                continue
            i = info_lesen(o)
            alle.update({anzeige_titel(m, g).lower(), anzeige_titel(i.get("titel") or m, g).lower()})
            if dateien(os.path.join(o, "Daten")):
                continue
            if i and not i.get("nas"):
                leer[anzeige_titel(i.get("titel") or m, g).lower()] = o
        if not leer and g != "Matmire Makes":
            continue
        for voll, f, *_rest in list(SUCH_INDEX["liste"]):
            if _rest[-1] or not f.lower().endswith(MODELL_ENDUNGEN):
                continue
            name = os.path.splitext(f)[0]
            if g == "Matmire Makes":
                # von JDownloader ausgepackt: Ordner „MMM_Beaver_p“ – der Ordner ist das Modell, nicht jede Datei darin
                teile = os.path.relpath(os.path.dirname(voll), SUCHE_LOKAL).split(os.sep)[1:]
                ordner_name = next((t for t in teile if t.lower().startswith("mmm")), "")
                if ordner_name:
                    name = ordner_name
                elif not f.lower().startswith("mmm"):
                    continue
            elif re.sub(r"[^a-z0-9]", "", g.lower())[:6] not in re.sub(r"[^a-z0-9]", "", voll.lower()):
                continue  # andere Designer: nur, wenn ihr Name im Pfad steht (sonst passt „Foot.stl“ auf alles)
            schl = anzeige_titel(name, g).lower()
            o = leer.get(schl)
            if not o and g == "Matmire Makes" and schl and schl not in alle and \
                    os.path.relpath(voll, SUCHE_LOKAL).split(os.sep)[0] == "DsCLoud-JDownloader":
                # Matmire-Download von JDownloader, für den es noch kein Modell gibt (z. B. Sloth): neu anlegen
                t = anzeige_titel(name, g)
                o = os.path.join(pg, sauber(t))
                os.makedirs(os.path.join(o, "Daten"), exist_ok=True)
                if not info_lesen(o):
                    info_setzen(o, titel=t, autor=g, quelle="JDownloader", gespeichert=time.strftime("%Y-%m-%d %H:%M"))
                leer[schl] = o
                alle.add(schl)
                angelegt += 1
                print(f"NAS-Download: neues Modell {g}/{os.path.basename(o)}", flush=True)
            if not o:
                continue
            try:
                d = os.path.join(o, "Daten")
                os.makedirs(d, exist_ok=True)
                z = freier_platz_name(d, f, os.path.getsize(voll))
                if z:
                    shutil.copy2(voll, z + ".teil")
                    os.replace(z + ".teil", z)
                    info_setzen(o, platzhalter=None)
                    print(f"NAS-Download: {f} → {g}/{os.path.basename(o)}", flush=True)
                    BAUM_ZWISCHEN["veraltet"] = True
            except OSError as e:
                print("NAS-Download:", f, e, flush=True)
        if angelegt:
            try:
                designer_patreon_fotos(g)  # Originalfotos vom Patreon-Beitrag
            except Exception as e:
                print("NAS-Download: Patreon-Fotos:", e, flush=True)


JD_AUFGETEILT = {"Beaver": ["Beaver Body", "Beaver Connector Head", "Beaver Head", "Beaver Head Santa Hat", "Tool Connector Helper",
                            "Beaver 4Color standard", "Beaver 5Color Santa Hat", "Beaver 4Color Santa Hat"],
                 "Mini Reindeer": ["Mini Reindeer Santa Hat", "Mini Reindeer keychain", "Mini Reindeer Santa Hat keychain",
                                   "Mini Reindeer Santa Hat 4Slots 5Color With Red Swap"],
                 "Mini Octopus": ["Mini Octopus Santa Hat", "Mini Octopus Santa Hat keychain", "Mini Octopus keychain"]}


def jd_aufgeteilt_zusammenlegen():
    """Einmalig: am 18.12. hat die Download-Zuordnung aus den ausgepackten JDownloader-Ordnern je Datei ein eigenes
    Modell angelegt. Die Dateien kommen ins eigentliche Modell, die Einzel-Modelle in den Papierkorb."""
    g = "Matmire Makes"
    marke = os.path.join(DATEN, g, ".jd-aufgeteilt-1")
    if os.path.exists(marke) or not os.path.isdir(os.path.join(DATEN, g)):
        return
    for ziel, teile in JD_AUFGETEILT.items():
        zo = os.path.join(DATEN, g, ziel)
        bewegt = False
        for t in teile:
            o = os.path.join(DATEN, g, t)
            if not os.path.isdir(o) or info_lesen(o).get("quelle") != "JDownloader":
                continue
            zd = os.path.join(zo, "Daten")
            os.makedirs(zd, exist_ok=True)
            for d in dateien(os.path.join(o, "Daten")):
                q = os.path.join(o, "Daten", d["name"])
                z = freier_platz_name(zd, d["name"], d["groesse"])
                if z:
                    shutil.move(q, z)
            os.makedirs(os.path.join(DATEN, ".papierkorb"), exist_ok=True)
            shutil.move(o, os.path.join(DATEN, ".papierkorb", f"{g} – {t} – aufgeteilt – {int(time.time())}"))
            print(f"Zusammengelegt: {g}/{t} → {ziel}", flush=True)
            bewegt = True
        if bewegt and info_lesen(zo).get("platzhalter"):
            info_setzen(zo, platzhalter=None)
    open(marke, "w").close()
    BAUM_ZWISCHEN["veraltet"] = True


# ------------------------------------------------------------------ Cults-Dateiliste abgleichen
# Auf jeder Cults-Seite steht unter „3D design format“, wie die ZIP heißt und was darin liegt
# (z. B. MMM_GuineaPig_v01c.zip → Multicolor_Files/MMM_GuineaPig_6Color_v01_prusa.3mf …).
# Damit wird je Modell geprüft, ob die richtigen Dateien da sind; fehlende mit genau gleichem Namen kommen von der NAS.
CULTS_DATEI_RE = re.compile(r"^[^<>\n]{1,250}\.(zip|rar|7z|3mf|stl|step|stp|obj|pdf|f3d|blend)$", re.I)
CULTS_DATEIEN_ALTER = 14 * 86400


class _CultsListe(HTMLParser):
    """Sammelt die Einträge verschachtelter Listen als (Tiefe, Text)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tiefe, self.text, self.erg = 0, [], []

    def _fertig(self):
        t = " ".join("".join(self.text).split())
        if t and CULTS_DATEI_RE.match(t):
            self.erg.append((self.tiefe, t))
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in ("ul", "ol", "li"):
            self._fertig()
            if tag in ("ul", "ol"):
                self.tiefe += 1

    def handle_endtag(self, tag):
        if tag in ("ul", "ol", "li"):
            self._fertig()
            if tag in ("ul", "ol"):
                self.tiefe = max(0, self.tiefe - 1)

    def handle_data(self, d):
        self.text.append(d)


def cults_dateiliste_lesen(html_text):
    """[{"name": "MMM_GuineaPig_v01c.zip", "inhalt": ["MMM_GuineaPig_6Color_v01_prusa.3mf", …]}, …]"""
    p = _CultsListe()
    try:
        p.feed(html_text)
        p.close()
    except Exception:
        pass
    if not p.erg:
        return []
    oben = min(t for t, _ in p.erg)
    erg = []
    for t, name in p.erg:
        if t == oben:
            erg.append({"name": name, "inhalt": []})
        elif erg:
            erg[-1]["inhalt"].append(name.rsplit("/", 1)[-1])
    return erg


CULTS_INHALT = {}


def cults_inhalt_laden():
    """ZIP-Inhalte laut Cults-Seite (über Chrome geholt, im Repo: modelbrowser/cults_inhalt.txt, „Modell=Datei|Datei“)."""
    try:
        sha = open(os.path.join(DATEN, ".code", "STAND")).read().strip() or "main"
        req = urllib.request.Request(f"https://cdn.jsdelivr.net/gh/MitKIprogrammieren/Schichtlohn@{sha}/modelbrowser/cults_inhalt.txt",
                                     headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            t = r.read().decode("utf-8")
    except Exception as e:
        print("Cults-Inhalte nicht geladen:", e, flush=True)
        return CULTS_INHALT
    CULTS_INHALT.clear()
    for z in t.splitlines():
        if "=" in z and not z.startswith("#"):
            m, l = z.split("=", 1)
            CULTS_INHALT[m.strip()] = [x for x in l.split("|") if x]
    return CULTS_INHALT


def cults_dateien_api(url):
    """Dateinamen über die Cults-Schnittstelle (ZIP-Name, ohne Inhalt); die Webseite selbst blockt Cloudflare."""
    slug = urllib.parse.urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]
    q = '{creation(slug:%s){blueprints{fileName position}}}' % json.dumps(slug)
    try:
        d = cults_abfrage(q)
    except RuntimeError as e:
        if "429" not in str(e):
            raise
        time.sleep(90)  # Cults bremst: kurz warten, dann noch einmal
        d = cults_abfrage(q)
    bp = sorted((d.get("creation") or {}).get("blueprints") or [], key=lambda x: x.get("position") or 0)
    time.sleep(2)
    return [{"name": x["fileName"], "inhalt": []} for x in bp if x.get("fileName")]


def zip_namen(f):
    try:
        with zipfile.ZipFile(f) as z:
            return [n.rsplit("/", 1)[-1] for n in z.namelist() if not n.endswith("/")]
    except Exception:
        return []


def ohne_version(n):
    return re.sub(r"[_\- ]v\d+[a-z]*(?=[_.\- ]|$)", "", os.path.splitext(n)[0].lower())


def cults_vergleich(o, liste):
    """Was laut Cults da sein sollte und was im Modell liegt (auch in den ZIPs)."""
    da = set()
    for d in dateien(os.path.join(o, "Daten")):
        da.add(d["name"].lower())
        if d["name"].lower().endswith(".zip"):
            da.update(n.lower() for n in zip_namen(os.path.join(o, "Daten", d["name"])))
    for x in info_lesen(o).get("nas") or []:  # mit der NAS verknüpfte Dateien zählen mit (z. B. 3DModelle/Matmire Makes/…zip)
        da.add((x.get("name") or "").lower())
        da.update(n.rsplit("/", 1)[-1].lower() for n in x.get("inhalt") or [] if isinstance(n, str))
        try:
            lokal = LokalNas()._p(x.get("pfad") or "")
            if lokal.lower().endswith(".zip") and os.path.isfile(lokal):
                da.update(n.lower() for n in zip_namen(lokal))
        except Exception:
            pass
    da.discard("")
    da_stamm = {ohne_version(n) for n in da}
    fehlt, anders = [], []
    for a in liste:
        n = a["name"]
        if n.lower() in da:
            continue
        innen = [x for x in a["inhalt"] if not x.lower().endswith(".pdf")]
        if innen:  # ZIP-Inhalt laut Cults-Seite bekannt: Datei für Datei prüfen
            for x in innen:
                if x.lower() in da:
                    continue
                (anders if ohne_version(x) in da_stamm else fehlt).append(x)
            continue
        # Gleiche Dateien unter anderem ZIP-Namen (MMM_DairyCow_p.zip statt MMM_DairyCow_v02c.zip):
        # zählt, wenn Dateien desselben Modells mit derselben oder neuerer Version da sind
        mv = re.match(r"(.+?)[_\- ]v(\d+)", n.lower())
        if mv:
            stamm, soll = mv.group(1), int(mv.group(2))
            ist = [int(x.group(1)) for d in da if d.startswith(stamm + "_") or d.startswith(stamm + ".")
                   for x in [re.search(r"[_\- ]v(\d+)", d[len(stamm):])] if x]
            if ist and max(ist) >= soll:
                continue
            if ist:
                anders.append(n)
                continue
        if ohne_version(n) in da_stamm:
            anders.append(n)  # gleiche Datei, andere Version (v01b statt v01c)
        else:
            fehlt.append(n)
    status = "leer" if not da else "vollständig" if not fehlt and not anders else "andere Version" if not fehlt else "andere Dateien"
    ver = lambda n: (re.search(r"[_\- ]v(\d+)", n.lower()) or [None, ""])[1]
    ist_je = {}
    for n in anders:  # welche Version du von dieser Datei hast
        st = ohne_version(n)
        v = sorted({ver(d) for d in da if ohne_version(d) == st and ver(d)})
        if v:
            ist_je[n] = "v" + v[-1]
    gleich = [x for a in liste for x in ([a["name"]] if not a["inhalt"] else a["inhalt"])
              if x.lower() in da and not x.lower().endswith(".pdf")]
    soll = sorted({ver(a["name"]) for a in liste if ver(a["name"])})
    ist = sorted({v[1:] for v in ist_je.values()} | {ver(x) for x in gleich if ver(x)})
    anzeige = "ok" if status == "vollständig" else "fehlt" if status == "leer" else "alt" if anders else "teil"
    return {"status": status, "fehlt": fehlt, "anders": anders, "gleich": gleich, "ist_je": ist_je, "anzeige": anzeige,
            "soll": "v" + soll[-1] if soll else "", "ist": "v" + ist[-1] if ist else "",
            "zip": ", ".join(a["name"] for a in liste)}


def allgemeine_datei(n):
    """Dateien, die in vielen ZIPs eines Designers gleich heißen (Werkzeug, Testteile, Lizenz) – kein Hinweis aufs Modell."""
    return bool(re.match(r"(mmm__|_|test_|tolerance_|z_magnet)", n.lower())) or "license" in n.lower()


def hilfsdatei_aufraeumen():
    """Einmalig: am 19.12. hat der Abgleich nur die Hilfsdatei MMM__Tool_ConnectorHelper in leere Modelle kopiert."""
    pg = os.path.join(DATEN, "Matmire Makes")
    marke = os.path.join(pg, ".hilfsdatei-1")
    if os.path.exists(marke) or not os.path.isdir(pg):
        return
    for m in os.listdir(pg):
        o = os.path.join(pg, m)
        d = dateien(os.path.join(o, "Daten")) if os.path.isdir(o) else []
        if len(d) == 1 and d[0]["name"] == "MMM__Tool_ConnectorHelper_v01.stl":
            os.remove(os.path.join(o, "Daten", d[0]["name"]))
            info_setzen(o, platzhalter=True)
            print(f"Hilfsdatei entfernt: Matmire Makes/{m}", flush=True)
    open(marke, "w").close()
    BAUM_ZWISCHEN["veraltet"] = True


def cults_nas_holen(o, liste, vergl):
    """Fehlende Dateien mit genau gleichem Namen von der NAS ins Modell kopieren (erst die ZIP, sonst ihr Inhalt)."""
    n = 0
    d = os.path.join(o, "Daten")
    for a in liste:
        offen = vergl["fehlt"] + vergl["anders"]
        if a["name"] not in offen and not any(x in offen for x in a["inhalt"]):
            continue
        namen = [a["name"]]
        if not any(x for x in SUCH_INDEX["namen"].get(a["name"].lower(), []) if "#recycle" not in x):
            namen = [x for x in a["inhalt"] if not x.lower().endswith(".pdf") and not allgemeine_datei(x)]
        for name in namen:
            quellen = [x for x in SUCH_INDEX["namen"].get(name.lower(), []) if "#recycle" not in x]
            if not quellen:
                continue
            try:
                os.makedirs(d, exist_ok=True)
                z = freier_platz_name(d, name, os.path.getsize(quellen[0]))
                if z:
                    shutil.copy2(quellen[0], z + ".teil")
                    os.replace(z + ".teil", z)
                    n += 1
            except OSError as e:
                print("Cults-Abgleich: NAS-Kopie", name, e, flush=True)
    if n:
        info_setzen(o, platzhalter=None)
        BAUM_ZWISCHEN["veraltet"] = True
    return n


def cults_dateien_abgleich(nur=None):
    """Alle Designer-Modelle mit Cults-Link: Dateiliste holen (alle 14 Tage neu), vergleichen, Fehlendes von der NAS."""
    zahl = {}
    print("Cults-Abgleich: startet", flush=True)
    try:
        hilfsdatei_aufraeumen()
    except Exception as e:
        print("Hilfsdatei:", e, flush=True)
    inhalt = cults_inhalt_laden()
    for g in sorted(DESIGNER_CULTS, key=lambda x: x != "Matmire Makes"):
        gelesen = leer = 0
        pg = os.path.join(DATEN, g)
        if nur and g != nur or not os.path.isdir(pg):
            continue
        for m in sorted(os.listdir(pg)):
            o = os.path.join(pg, m)
            i = info_lesen(o)
            if m.startswith(".") or not i or "cults3d.com" not in (i.get("url") or "") + (i.get("cults_url") or ""):
                continue
            if "cults3d.com" not in (i.get("url") or ""):
                i = dict(i, url=i["cults_url"])
            liste = i.get("cults_dateien")
            sl0 = urllib.parse.urlparse(i["url"]).path.rstrip("/").rsplit("/", 1)[-1]
            if inhalt.get(sl0) and not liste:  # Dateiliste schon bekannt (cults_inhalt.txt): ohne Schnittstelle
                dat = inhalt[sl0]
                z = [x for x in dat if x.lower().endswith((".zip", ".7z", ".rar"))]
                liste = [{"name": z[0] if z else sl0, "inhalt": [x for x in dat if x not in z]}]
                info_setzen(o, cults_dateien=liste, cults_dateien_zeit=int(time.time()))
                i = dict(i, cults_dateien_zeit=int(time.time()))
            if not liste or time.time() - (i.get("cults_dateien_zeit") or 0) > CULTS_DATEIEN_ALTER:
                try:
                    liste = cults_dateien_api(i["url"])
                    sl = urllib.parse.urlparse(i["url"]).path.rstrip("/").rsplit("/", 1)[-1]
                    if not liste and (CULTS_INHALT or cults_inhalt_laden()).get(sl):
                        dat = CULTS_INHALT[sl]
                        z = [x for x in dat if x.lower().endswith((".zip", ".7z", ".rar"))]
                        liste = [{"name": z[0] if z else sl, "inhalt": [x for x in dat if x not in z]}]
                except Exception as e:
                    if not liste:
                        print(f"Cults-Abgleich: {g}/{m}: Seite nicht lesbar ({e})", flush=True)
                        continue
                    liste = liste  # Schnittstelle bremst: mit der gespeicherten Liste weiter
                info_setzen(o, cults_dateien=liste, cults_dateien_zeit=int(time.time()))
                gelesen += 1
                if gelesen <= 2 or not liste and leer < 2:
                    print(f"Cults-Abgleich: {g}/{m}: " + (", ".join(x["name"] for x in liste) or "keine Dateien"), flush=True)
            if not liste:
                leer += 1
                continue
            slug = urllib.parse.urlparse(i.get("cults_url") or i["url"]).path.rstrip("/").rsplit("/", 1)[-1]
            if inhalt.get(slug) and len(liste) == 1 and not liste[0]["inhalt"]:
                liste = [{"name": liste[0]["name"], "inhalt": [x for x in inhalt[slug] if not x.lower().endswith((".zip", ".7z", ".rar"))]}]
            v = cults_vergleich(o, liste)
            if g == "Matmire Makes" and (v["fehlt"] or v["anders"]) and SUCH_INDEX["liste"]:
                k = cults_nas_holen(o, liste, v)
                if k:
                    print(f"Cults-Abgleich: {g}/{m}: {k} Datei(en) von der NAS geholt", flush=True)
                    v = cults_vergleich(o, liste)
            info_setzen(o, cults_abgleich=v)
            zahl[v["status"]] = zahl.get(v["status"], 0) + 1
            if v["status"] != "vollständig":
                print(f"Cults-Abgleich: {g}/{m}: {v['status']}"
                      + (" – fehlt " + ", ".join(v["fehlt"]) if v["fehlt"] else "")
                      + (" – andere Version statt " + ", ".join(v["anders"]) if v["anders"] else ""), flush=True)
        if gelesen or leer:
            print(f"Cults-Abgleich: {g} – {gelesen} Seiten gelesen, {leer} ohne Dateiliste", flush=True)
    print("Cults-Abgleich fertig:", ", ".join(f"{k} {n}" for k, n in sorted(zahl.items())) or "nichts zu prüfen", flush=True)
    return zahl


# ------------------------------------------------------------------ Speicher-Wächter
# Am 19.12. lief der Werke-LXC voll (7,7 GB). Damit sich zeigt, ob und wann der ModelBrowser wächst:
# alle 10 Minuten und nach jedem großen Arbeitsschritt den eigenen Speicher ins Protokoll; über SPEICHER_GRENZE_MB
# brechen die Hintergrund-Abgleiche ab, statt den Rechner zu blockieren.
SPEICHER_GRENZE_MB = int(os.environ.get("SPEICHER_GRENZE_MB", "1500") or 1500)


def speicher_mb():
    try:
        with open("/proc/self/status") as f:
            for z in f:
                if z.startswith("VmRSS:"):
                    return int(z.split()[1]) // 1024
    except OSError:
        pass
    return 0


def speicher_melden(schritt):
    mb = speicher_mb()
    print(f"Speicher nach {schritt}: {mb} MB" + (" – ÜBER DER GRENZE" if mb > SPEICHER_GRENZE_MB else ""), flush=True)
    return mb


def speicher_zu_voll():
    return speicher_mb() > SPEICHER_GRENZE_MB


def speicher_waechter():
    while True:
        time.sleep(600)
        speicher_melden("10 Minuten")


def cults_abgleich_schleife():
    time.sleep(90)  # erst NAS-Verzeichnis
    speicher_melden("Start und NAS-Verzeichnis")
    try:
        bonus_aufbauen()
    except Exception as ex:
        print("Bonus:", ex, flush=True)
    speicher_melden("Bonus")
    try:
        patreon_cults_verknuepfen()
    except Exception as ex:
        print("Patreon → Cults:", ex, flush=True)
    speicher_melden("Patreon → Cults")
    while True:
        if speicher_zu_voll():
            print("Cults-Abgleich: ausgelassen, Speicher zu voll", flush=True)
        else:
            try:
                cults_dateien_abgleich()
            except Exception as e:
                print("Cults-Abgleich:", e, flush=True)
            speicher_melden("Cults-Abgleich")
        time.sleep(86400)


# ------------------------------------------------------------------ Matmire-Bonus (Welcome Pack) neu aufbauen
# Liste im Repo: modelbrowser/bonus_liste.txt „Name|Version|Drive-ID|bisherige Ordner“ (aus Matmires Patreon-Beitrag).
# Je Bonus-Teil ein Modell mit sauberem Namen, Doppel zusammengelegt, aktuelle Datei direkt von Google Drive.
BONUS_SAMMEL = ["BonusFiles", "BonusFiles Keychains", "BonusFiles Magnets Part 1", "BonusFiles Magnets Part 2"]
# In .zuordnung.json: diese NAS-Datei bekommt kein eigenes Modell (z. B. die Bonus-Sammelarchive in 3DModelle/Matmire Makes,
# deren Teile längst eigene Modelle haben – sonst legt das NAS-Einlesen „BonusFiles …“ immer wieder neu an).
NAS_WEG = ["-", "-"]
BONUS_SAMMEL_DATEI = re.compile(r"^MMM_BonusFiles\b.*\.(zip|rar|7z)$", re.I)


def bonus_sammel_ausblenden(g, sammel_infos=()):
    """Die Sammelarchive auf der NAS für das NAS-Einlesen dauerhaft ausblenden. Gibt die Zahl neuer Einträge zurück."""
    pfade = set()
    for i in sammel_infos:
        pfade.update(e["pfad"] for e in i.get("nas") or [] if e.get("pfad"))
    sl = os.path.join(SAMMLUNG_LOKAL, g)
    for f in os.listdir(sl) if os.path.isdir(sl) else []:
        if BONUS_SAMMEL_DATEI.match(f):
            pfade.add(f"{SAMMLUNG_ORDNER}/{g}/{f}")
    if not pfade:
        return 0
    zd = os.path.join(DATEN, ".zuordnung.json")
    zu = json_lesen(zd) or {}
    if not isinstance(zu, dict):
        return 0
    neu = {x: NAS_WEG for x in pfade if zu.get(x) != NAS_WEG}
    if neu:
        zu.update(neu)
        json_schreiben(zd, zu)
    return len(neu)


def bonus_liste_laden():
    sha = open(os.path.join(DATEN, ".code", "STAND")).read().strip() or "main"
    req = urllib.request.Request(f"https://cdn.jsdelivr.net/gh/MitKIprogrammieren/Schichtlohn@{sha}/modelbrowser/bonus_liste.txt",
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        t = r.read().decode("utf-8")
    erg = []
    for z in t.splitlines():
        teile = z.split("|")
        if z.startswith("#") or len(teile) < 3:
            continue
        erg.append({"name": teile[0].strip(), "version": teile[1].strip(), "id": teile[2].strip(),
                    "alt": [x.strip() for x in (teile[3] if len(teile) > 3 else "").split(";") if x.strip()]})
    return erg


def gdr_datei_laden(fid, ordner):
    """Eine einzelne Google-Drive-Datei in den Ordner laden; Name aus dem Download. Gibt den Dateinamen zurück."""
    tmp = os.path.join(ordner, f".gdr-{fid}.teil")
    name = {}
    url = "https://drive.usercontent.google.com/download?" + urllib.parse.urlencode({"id": fid, "export": "download", "confirm": "t"})
    import html as h
    for _ in range(3):
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=180) as r:
            if "text/html" in (r.headers.get("Content-Type") or ""):
                seite = r.read(2_000_000).decode("utf-8", "replace")
                form = re.search(r'<form[^>]*action="([^"]+)"(.*?)</form>', seite, re.S)
                ziel_url = h.unescape(form.group(1)) if form else ""
                if not ziel_url.startswith(("https://drive.usercontent.google.com/", "https://drive.google.com/")):
                    raise ValueError("Google Drive gibt diese Datei gerade nicht heraus")
                felder = {k: h.unescape(v) for k, v in re.findall(r'name="([^"]+)"\s+value="([^"]*)"', form.group(2))}
                url = ziel_url + "?" + urllib.parse.urlencode(felder)
                continue
            cd = r.headers.get("Content-Disposition") or ""
            m = re.search(r"filename\*=UTF-8''([^;]+)", cd) or re.search(r'filename="?([^";]+)"?', cd)
            name["n"] = os.path.basename(urllib.parse.unquote(m.group(1))) if m else f"{fid}.zip"
            with open(tmp, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            break
    else:
        raise ValueError("Google Drive gibt diese Datei gerade nicht heraus")
    z = freier_platz_name(ordner, name["n"], os.path.getsize(tmp))
    if z:
        os.replace(tmp, z)
    else:
        os.remove(tmp)  # liegt schon da
    return name["n"]


def bonus_einlegen(g, haupt, o):
    """Modell o in haupt einlegen (Dateien, eigene Fotos, Notizen, NAS-Verknüpfungen) und in den Papierkorb."""
    for unter in ("Daten", "Bilder"):
        q = os.path.join(o, unter)
        if not os.path.isdir(q):
            continue
        os.makedirs(os.path.join(haupt, unter), exist_ok=True)
        hat_fotos = any(x["name"].startswith(("0web_", "eigen_")) for x in dateien(os.path.join(haupt, "Bilder")))
        for x in dateien(q):
            if unter == "Bilder" and hat_fotos and not x["name"].startswith("eigen_"):
                continue
            z = freier_platz_name(os.path.join(haupt, unter), x["name"], x["groesse"])
            if z:
                shutil.move(os.path.join(q, x["name"]), z)
    i, hi = info_lesen(o), info_lesen(haupt)
    werte = {f: i[f] for f in ("status", "notiz", "bewertung", "filament") if i.get(f) and not hi.get(f)}
    for f in ("tagebuch", "sammlungen", "nas"):
        if i.get(f):
            werte[f] = (hi.get(f) or []) + [x for x in i[f] if x not in (hi.get(f) or [])]
    if werte:
        info_setzen(haupt, **werte)
    m = os.path.basename(o)
    zd = os.path.join(DATEN, ".zuordnung.json")
    zu = json_lesen(zd) or {}
    if isinstance(zu, dict):
        neu_z = {a: [g, os.path.basename(haupt)] if v == [g, m] else v for a, v in zu.items()}
        neu_z.update({e["pfad"]: [g, os.path.basename(haupt)] for e in i.get("nas") or [] if e.get("pfad")})
        if neu_z != zu:
            json_schreiben(zd, neu_z)
    os.makedirs(os.path.join(DATEN, ".papierkorb"), exist_ok=True)
    shutil.move(o, os.path.join(DATEN, ".papierkorb", f"{g} – {m} – Bonus neu – {int(time.time())}"))


def bonus_umbenennen(g, o, neu):
    """Ordner umbenennen und feste NAS-Zuordnungen mitziehen."""
    alt = os.path.basename(o)
    ziel = os.path.join(os.path.dirname(o), neu)
    if alt == neu or os.path.exists(ziel):
        return o
    os.rename(o, ziel)
    zd = os.path.join(DATEN, ".zuordnung.json")
    zu = json_lesen(zd) or {}
    if isinstance(zu, dict) and any(v == [g, alt] for v in zu.values()):
        json_schreiben(zd, {a: [g, neu] if v == [g, alt] else v for a, v in zu.items()})
    return ziel


def bonus_aufbauen(g="Matmire Makes"):
    pg = os.path.join(DATEN, g)
    if not os.path.isdir(pg):
        return
    try:
        liste = bonus_liste_laden()
    except Exception as e:
        print("Bonus-Liste nicht geladen:", e, flush=True)
        return
    geladen = fehler = 0
    for b in liste:
        ordner = sauber(b["name"])
        kandidaten = [os.path.join(pg, x) for x in [ordner] + b["alt"] if os.path.isdir(os.path.join(pg, x))]
        kandidaten = list(dict.fromkeys(kandidaten))
        if kandidaten:
            haupt = max(kandidaten, key=lambda o: (len(dateien(os.path.join(o, "Daten"))), os.path.basename(o) == ordner))
            for o in kandidaten:
                if o != haupt:
                    bonus_einlegen(g, haupt, o)
                    print(f"Bonus: „{os.path.basename(o)}“ in „{os.path.basename(haupt)}“ eingelegt", flush=True)
            haupt = bonus_umbenennen(g, haupt, ordner)
        else:
            haupt = os.path.join(pg, ordner)
            os.makedirs(os.path.join(haupt, "Daten"), exist_ok=True)
            print(f"Bonus: {ordner} neu angelegt", flush=True)
        i = info_lesen(haupt)
        bd = i.get("bonus") or {}
        d = os.path.join(haupt, "Daten")
        os.makedirs(d, exist_ok=True)
        if bd.get("id") != b["id"] or not os.path.exists(os.path.join(d, bd.get("datei") or "-")):
            try:
                datei = gdr_datei_laden(b["id"], d)
                bd = {"id": b["id"], "datei": datei, "version": b["version"]}
                geladen += 1
                time.sleep(2)
            except Exception as e:
                fehler += 1
                print(f"Bonus: {b['name']} – Google Drive: {e}", flush=True)
        werte = {"titel": b["name"], "autor": g, "bonus": bd, "platzhalter": None if dateien(d) else True}
        if not i.get("quelle"):
            werte["quelle"] = "Patreon Bonus"
        if bd.get("datei"):
            werte["cults_abgleich"] = cults_vergleich(haupt, [{"name": bd["datei"], "inhalt": []}])
            werte["cults_dateien"] = [{"name": bd["datei"], "inhalt": []}]
        info_setzen(haupt, **werte)
    # Die Sammel-Modelle aus dem Drive-Ordner sind jetzt aufgeteilt – in den Papierkorb, wenn alles geladen ist
    if not fehler:
        k = bonus_sammel_ausblenden(g, [info_lesen(os.path.join(pg, m)) for m in BONUS_SAMMEL])
        if k:
            print(f"Bonus: {k} Sammelarchiv(e) auf der NAS ausgeblendet (kein eigenes Modell mehr)", flush=True)
        for m in BONUS_SAMMEL:
            o = os.path.join(pg, m)
            if os.path.isdir(o):
                os.makedirs(os.path.join(DATEN, ".papierkorb"), exist_ok=True)
                shutil.move(o, os.path.join(DATEN, ".papierkorb", f"{g} – {m} – Bonus aufgeteilt – {int(time.time())}"))
                print(f"Bonus: Sammel-Modell „{m}“ in den Papierkorb (Teile haben jetzt eigene Modelle)", flush=True)
    BAUM_ZWISCHEN["veraltet"] = True
    print(f"Bonus: {len(liste)} Teile, {geladen} von Google Drive geladen, {fehler} Fehler", flush=True)
    try:
        designer_patreon_fotos(g)
    except Exception as e:
        print("Bonus-Fotos:", e, flush=True)


DL_FALSCH = [("Flexi Factory", "Foot", "Foot.stl"), ("Flexi Factory", "Skeleton", "Skeleton.stl"), ("Flexi Factory", "Hand", "hand.step"),
            ("Flexi Factory", "Turtle", "TURTLE.3mf"), ("Flexi Factory", "Kitten", "KITTEN.stl"), ("Flexi Factory", "Owl", "OWL.stl"),
            ("Flexi Factory", "Sloth", "MMM_Sloth_R.zip"), ("Flexi Factory", "Triceratops", "MMM_Triceratops.zip"),
            ("PA1 Maker", "storage box", "_Storage Box.stl"), ("Koza Design", "Teddy Bear Ride", "TEDDY BEAR RIDE.zip"),
            ("Koza Design", "Seashell House Box", "SEASHELL HOUSE BOX.3mf"), ("Koza Design", "ICEBERG IGLOO HOUSE", "ICEBERG IGLOO HOUSE.3mf"),
            ("Koza Design", "Pumpkin Cat", "PUMPKIN CAT bambu ams.3mf")]


def downloads_falsch_entfernen():
    """Einmalig: am 18.12. per Namensgleichheit falsch kopierte Download-Dateien wieder aus den Modellen nehmen
    (es waren Kopien – die Originale liegen weiter im Download-Ordner)."""
    marke = os.path.join(DATEN, ".downloads-falsch-1")
    if os.path.exists(marke):
        return
    for g, m, f in DL_FALSCH:
        d = os.path.join(DATEN, g, m, "Daten")
        for x in os.listdir(d) if os.path.isdir(d) else []:
            if x == f or re.fullmatch(re.escape(os.path.splitext(f)[0]) + r"( \(\d+\))?" + re.escape(os.path.splitext(f)[1]), x):
                os.remove(os.path.join(d, x))
                print(f"Falsche Kopie entfernt: {g}/{m}/{x}", flush=True)
        if os.path.isdir(d) and not os.listdir(d) and info_lesen(os.path.join(DATEN, g, m)).get("url"):
            info_setzen(os.path.join(DATEN, g, m), platzhalter=True)
    BAUM_ZWISCHEN["veraltet"] = True
    with open(marke, "w") as fh:
        fh.write("ok\n")


def designer_patreon():
    n = 0
    for g, url in DESIGNER_PATREON.items():
        pg = os.path.join(DATEN, g)
        for m in sorted(os.listdir(pg)) if os.path.isdir(pg) else []:
            o = os.path.join(pg, m)
            i = info_lesen(o)
            alt = i.get("beschreibung") or ""
            if i and url not in alt:
                info_setzen(o, beschreibung=alt + f'<p><a href="{url}" target="_blank" rel="noopener">{g} auf Patreon</a></p>')
                n += 1
    return n


MERKMALE = ("mini", "magnet", "bonus", "robo", "winter", "santa", "zombie", "little", "baby", "set", "skeleton", "cyber", "plaque", "planter")


def cults_designer_liste(nick):
    erg, off = [], 0
    while off < 1000:
        try:
            d = cults_abfrage('{user(nick:"%s"){creationsBatch(limit:50,offset:%d){total results{nameEn:name(locale:EN) %s}}}}' % (nick, off, CULTS_FELDER))
            b = (d.get("user") or {}).get("creationsBatch") or {}
            l = b.get("results") or []
        except RuntimeError as ex:
            if off or "creationsBatch" not in str(ex):
                raise
            erg2, o2 = [], 0
            while o2 < 1000:
                d = cults_abfrage('{user(nick:"%s"){creations(limit:100,offset:%d){nameEn:name(locale:EN) %s}}}' % (nick, o2, CULTS_FELDER))
                l2 = (d.get("user") or {}).get("creations") or []
                erg2 += l2
                if len(l2) < 100:
                    break
                o2 += 100
            return erg2
        erg += l
        if len(l) < 50:
            break
        off += 50
    return erg


def wort_set(t):
    t = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", t or "").lower().replace("mmmini", "mini ")
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9]+", t) if not re.fullmatch(r"v\d+[a-z]*", w)} - \
        {"the", "and", "a", "of", "with", "for", "3mf", "r"}


def cults_treffer(titel, liste):
    w = wort_set(titel)
    if not w:
        return None
    beste = None
    for c in liste:
        cw = wort_set(c.get("nameEn") or c.get("name"))
        if not w <= cw or any((m.rstrip("s") in w) != (m.rstrip("s") in cw) for m in MERKMALE) or ("keychain" in w) > ("keychain" in cw):
            continue
        if beste is None or len(cw) < len(wort_set(beste.get("nameEn") or beste.get("name"))):
            beste = c
    return beste


def kurz_titel(name):
    """„Caterpillar Articulated fidget figure, 3mf included“ → „Caterpillar“."""
    t = re.split(r"\s*[,(|–]\s*|\s+-\s+", name or "")[0]
    t = re.sub(r"\bflexi[ _-]*factory\b|\s+(now\s+)?(with|w/)\s+3mf\b.*|\s+now\s+with\b.*|!", " ", t, flags=re.I)
    t = re.sub(r"\b(articulated|fidget|figure|toy|print[- ]in[- ]place|cute|flexi|snap[- ]fit|3mf|included|multicolor|"
               r"posable|desk|pet|body|head|assembly)\b", " ", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" -,") or (name or "").strip()


def cults_anreichern(o, c):
    bo = os.path.join(o, "Bilder")
    os.makedirs(bo, exist_ok=True)
    n = 0
    for b in (c.get("illustrations") or [])[:12]:
        u = b.get("imageUrl")
        if not u:
            continue
        try:
            req = urllib.request.Request(u, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                daten = r.read(15 * 1024 ** 2)
            if len(daten) < 5000:
                continue
            art = bild_art(daten[:16])
            if not art:
                continue
            n += 1
            with open(os.path.join(bo, f"0web_{n:02d}{art}"), "wb") as f:
                f.write(daten)
        except Exception as ex:
            print("Cults-Bild nicht geladen:", u, ex, flush=True)
    if n:
        for d in dateien(bo):
            if d["name"].startswith("vorschau_3d"):
                os.remove(os.path.join(bo, d["name"]))
    werte = {"url": c.get("url"), "web_geholt": True}
    kurz = kurz_titel(c.get("nameEn") or c.get("name"))
    if kurz:
        werte["titel"] = kurz
    if c.get("description"):
        werte["beschreibung"] = cults_text_html(c["description"])
    info_setzen(o, **werte)
    return n


def designer_offen(i):
    """Noch ohne echte Modellseite: kein Link, nur ein Telegram-Link oder eine Seite, die Cults blockiert hat."""
    return not i.get("url") or i["url"].startswith("https://t.me/") or (i.get("titel") or "").startswith("Just a moment")


def designer_reihenfolge():
    """Kleine Sammlungen zuerst – sonst wartet eine neue, bis Hunderte andere Modelle durch sind."""
    def anzahl(g):
        pg = os.path.join(DATEN, g)
        return len(os.listdir(pg)) if os.path.isdir(pg) else 0
    return sorted(DESIGNER_CULTS.items(), key=lambda x: anzahl(x[0]))


def designer_cults():
    for g, nick in designer_reihenfolge():
        pg = os.path.join(DATEN, g)
        if not os.path.isdir(pg):
            continue
        for m in os.listdir(pg):  # von Hand abgelegte Modellordner ohne Angaben
            o = os.path.join(pg, m)
            if os.path.isdir(os.path.join(o, "Daten")) and not info_lesen(o):
                info_setzen(o, titel=m.title().replace("'S", "'s") if m == m.upper() else m, autor=g, quelle="NAS", gespeichert=time.strftime("%Y-%m-%d %H:%M"))
        offen = [m for m in sorted(os.listdir(pg)) if info_lesen(os.path.join(pg, m)) and
                 designer_offen(info_lesen(os.path.join(pg, m)))]
        try:
            liste = cults_designer_liste(nick)
        except Exception as ex:
            print(f"Cults ({nick}):", ex, flush=True)
            continue
        print(f"Cults: {len(liste)} Modelle von {nick}", flush=True)
        for m in offen:
            o = os.path.join(pg, m)
            c = cults_treffer(info_lesen(o).get("titel") or m, liste) or cults_treffer(m, liste)
            kern = re.sub(r"^.*?\s-\s", "", m)  # „BIRDHOUSES - FIRE HYDRANT“ → „FIRE HYDRANT“
            if not c and kern != m and len(wort_set(kern)) >= 2:
                c = cults_treffer(kern, liste)
            if c:
                try:
                    print(f"{g}: {m} – {cults_anreichern(o, c)} Bilder von Cults ({c.get('name')})", flush=True)
                except Exception as ex:
                    print(f"{g}: {m} – Cults nicht lesbar: {ex}", flush=True)
        try:
            cults_verknuepfen(g, pg, liste)
        except Exception as ex:
            print("Cults verknüpfen:", ex, flush=True)
        try:
            platzhalter_anlegen(g, pg, liste)
        except Exception as ex:
            print("Platzhalter:", ex, flush=True)
        designer_patreon()


def cults_verknuepfen(g, pg, liste):
    """Cults-Modelle, die schon als Modell da sind, aber auf MyMiniFactory/Patreon zeigen (z. B. Tarantula, Rat):
    Name, Fotos und Beschreibung von Cults übernehmen. Der alte Link bleibt als url_vorher erhalten."""
    modelle = {}
    for m in os.listdir(pg):
        o = os.path.join(pg, m)
        i = info_lesen(o)
        if i and not m.startswith("."):
            modelle[m] = (o, i)
    urls = {i.get("url") for _, i in modelle.values()} | {i.get("cults_url") for _, i in modelle.values()}
    n = 0
    for c in liste:
        if not c.get("url") or c["url"] in urls:
            continue
        kandidaten = []
        for m, (o, i) in modelle.items():
            if "cults3d.com" in (i.get("url") or "") or i.get("platzhalter"):
                continue
            if cults_treffer(i.get("titel") or m, [c]) or cults_treffer(anzeige_titel(m, g), [c]):
                kandidaten.append((not dateien(os.path.join(o, "Daten")), len(wort_set(i.get("titel") or m)), m))
        if not kandidaten:
            continue
        m = sorted(kandidaten)[0][2]
        o, i = modelle[m]
        bo = os.path.join(o, "Bilder")
        alt = os.path.join(bo, ".vor_cults")
        os.makedirs(alt, exist_ok=True)
        for d in dateien(bo):
            if d["name"].startswith("0web_"):
                os.replace(os.path.join(bo, d["name"]), os.path.join(alt, d["name"]))
        try:
            k = cults_anreichern(o, c)
        except Exception as ex:
            k = 0
            print(f"{g}: {m} – Cults nicht lesbar: {ex}", flush=True)
        for d in os.listdir(alt):  # ohne Cults-Fotos die alten zurück, sonst weg
            if k:
                os.remove(os.path.join(alt, d))
            else:
                os.replace(os.path.join(alt, d), os.path.join(bo, d))
        os.rmdir(alt)
        werte = {"cults_url": c["url"], "quelle_bilder": "Cults" if k else i.get("quelle_bilder")}
        if i.get("url") and "cults3d.com" not in i["url"]:
            werte["url_vorher"] = i["url"]
        if not k:
            werte["url"] = i.get("url") or c["url"]
        info_setzen(o, **werte)
        urls.add(c["url"])
        n += 1
        print(f"{g}: {m} mit Cults verknüpft ({c.get('name')}) – {k} Fotos", flush=True)
    if n:
        BAUM_ZWISCHEN["veraltet"] = True
    return n


def platzhalter_anlegen(g, pg, liste):
    """Jedes Cults-Modell des Designers, das hier noch fehlt, als Eintrag „Datei fehlt“ anlegen (Fotos + Text).
    Legst du die Datei später in die Sammlung, hängt das Einlesen sie an diesen Eintrag."""
    da_urls, da_titel = set(), []
    for m in os.listdir(pg):
        i = info_lesen(os.path.join(pg, m))
        if i:
            da_urls.add(i.get("url"))
            da_titel += [i.get("titel") or m, m]
    n = 0
    for c in liste:
        if c.get("url") in da_urls:
            continue
        if any(cults_treffer(t, [c]) for t in da_titel):
            continue  # gibt es schon (z. B. mit Seite von MyMiniFactory)
        t = kurz_titel(c.get("nameEn") or c.get("name"))
        m = sauber(t)
        if not m or os.path.exists(os.path.join(pg, m)):
            continue
        o = os.path.join(pg, m)
        os.makedirs(os.path.join(o, "Daten"), exist_ok=True)
        info_setzen(o, titel=t, autor=g, quelle="Cults", platzhalter=True, gespeichert=time.strftime("%Y-%m-%d %H:%M"))
        cults_anreichern(o, c)
        info_setzen(o, titel=t)
        da_titel.append(t)
        n += 1
        print(f"{g}: Platzhalter {t} angelegt (Datei fehlt)", flush=True)
    return n


if __name__ == "__main__":
    os.makedirs(DATEN, exist_ok=True)
    shutil.rmtree(os.path.join(DATEN, ".tmp"), ignore_errors=True)
    os.makedirs(os.path.join(DATEN, ".tmp"), exist_ok=True)
    threading.Thread(target=update_schleife, daemon=True).start()
    threading.Thread(target=baum_frisch_halten, daemon=True).start()
    threading.Thread(target=tg_hintergrund, daemon=True).start()
    threading.Thread(target=meld_schleife, daemon=True).start()
    threading.Thread(target=ordner_planer, daemon=True).start()
    threading.Thread(target=auspacken_rueckgaengig, daemon=True, name="rueckgaengig").start()
    threading.Thread(target=tg_fehlende_einmal, daemon=True, name="tg-fehlende").start()
    # Automatisches Auspacken ist aus (Wunsch des Nutzers) – ausgepackt wird nur noch über den Knopf im Modell.
    threading.Thread(target=nas_wache, daemon=True).start()
    threading.Thread(target=designer_sammlungen, daemon=True, name="designer").start()
    threading.Thread(target=cults_abgleich_schleife, daemon=True, name="cults-dateien").start()
    threading.Thread(target=speicher_waechter, daemon=True, name="speicher").start()
    print(f"ModelBrowser läuft auf Port {PORT}, Ablage {DATEN}", flush=True)
    StillerServer(("0.0.0.0", PORT), H).serve_forever()
