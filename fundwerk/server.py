"""Fundwerk – Modelle entdecken wie in 3Drop: ein Feed aus Printables, MakerWorld, Thingiverse, Cults 3D, Thangs
und eigenen Quellen (RSS-Feeds, Links). Läuft als Stack auf dem Proxmox-NUC.

Holt die Oberfläche aus dem Schichtlohn-Repo (fundwerk/index.html über jsDelivr, fest auf den neuesten Commit).
Ein Modell lässt sich mit einem Knopf an den ModelBrowser übergeben (dessen /api/import).
Daten: /daten/einstellungen.json (Schlüssel, nur lesbar für den Server), merkliste.json, archiviert.json, bilder/.
"""
import base64, concurrent.futures, hashlib, ipaddress, json, os, re, socket, threading, time, urllib.error, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.environ.get("REPO", "MitKIprogrammieren/Schichtlohn")
DATEI = "fundwerk/index.html"
PORT = int(os.environ.get("PORT", "8107"))
DATEN = os.environ.get("DATEN", "/daten")
MODELBROWSER = os.environ.get("MODELBROWSER", "http://192.168.1.43:8091").rstrip("/")
CACHE = os.path.join(DATEN, "fundwerk.html")
EINST = os.path.join(DATEN, "einstellungen.json")
MERK = os.path.join(DATEN, "merkliste.json")
ARCHIV = os.path.join(DATEN, "archiviert.json")
BILDER = os.path.join(DATEN, "bilder")
SITZUNGEN = os.path.join(DATEN, "sitzungen")   # Browser-Zustand je Plattform nach der Anmeldung (nur für den Server lesbar)
STAND = {"html": None, "sha": ""}
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
SEITE = 24
ZWISCHEN = {}            # Schlüssel -> (zeit, daten)
ZUSTAND = {}             # Quelle -> {"ok": bool, "text": str, "zeit": int}
CURSOR = {}              # Printables blättert mit Cursor statt Seitenzahl
SPERRE = threading.Lock()

PLATTFORMEN = {
    "printables": {"name": "Printables", "farbe": "#fa6831", "web": "https://www.printables.com"},
    "makerworld": {"name": "MakerWorld", "farbe": "#00ae42", "web": "https://makerworld.com/de"},
    "thingiverse": {"name": "Thingiverse", "farbe": "#248bfb", "web": "https://www.thingiverse.com"},
    "cults": {"name": "Cults 3D", "farbe": "#8b3dff", "web": "https://cults3d.com/de"},
    "thangs": {"name": "Thangs", "farbe": "#e9e9e9", "web": "https://thangs.com"},
}


# ---------- Hilfen ----------

def json_lesen(pfad, leer):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return leer


def json_schreiben(pfad, daten, geheim=False):
    tmp = pfad + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600 if geheim else 0o644)
    with open(fd, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False)
    os.replace(tmp, pfad)


def einstellungen():
    e = json_lesen(EINST, {})
    e.setdefault("aktiv", {k: True for k in PLATTFORMEN})
    e.setdefault("eigene", [])
    for x in e["eigene"]:  # ältere Einträge: Patreon- und Drive-Adressen erkennen
        if x.get("art") in ("link", "rss") and patreon_name(x.get("url", "")):
            x["art"] = "patreon"
        elif x.get("art") in ("link", "rss") and drive_ordner_id(x.get("url", "")):
            x["art"] = "drive"
    return e


def holen(url, data=None, kopf=None, timeout=20, roh=False):
    try:
        return _holen(url, data, kopf, timeout, roh)
    except urllib.error.HTTPError as e:
        try:
            koerper = e.read()[:300].decode("utf-8", "replace").replace("\n", " ")
        except Exception:
            koerper = ""
        u = urllib.parse.urlparse(url)
        print(f"  Antwort {e.code} von {u.netloc}{u.path}: {koerper}", flush=True)
        raise


def _holen(url, data=None, kopf=None, timeout=20, roh=False):
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*", "Accept-Language": "de-DE,de;q=0.9,en;q=0.8"}
    h.update(kopf or {})
    if data is not None and not isinstance(data, bytes):
        data = json.dumps(data).encode()
        h.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        b = r.read(30 * 1024 * 1024)
        return (b, r.headers.get("Content-Type", "")) if roh else json.loads(b or b"{}")


def gemerkt(schluessel, dauer, f):
    jetzt = time.time()
    z = ZWISCHEN.get(schluessel)
    if z and jetzt - z[0] < dauer:
        return z[1]
    d = f()
    ZWISCHEN[schluessel] = (jetzt, d)
    if len(ZWISCHEN) > 400:
        for k in sorted(ZWISCHEN, key=lambda k: ZWISCHEN[k][0])[:200]:
            ZWISCHEN.pop(k, None)
    return d


def fehlertext(e):
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (401, 403):
            return f"Zugang abgelehnt ({e.code}) – Schlüssel prüfen oder die Seite sperrt Abrufe"
        if e.code == 429:
            return "Zu viele Abrufe – gleich nochmal versuchen"
        return f"Antwort {e.code}"
    if isinstance(e, (urllib.error.URLError, socket.timeout, TimeoutError)):
        return "nicht erreichbar"
    return str(e)[:200]


# ---------- Einträge aus beliebigem JSON ziehen ----------

TITEL = ("title", "name", "titel", "modelTitle", "modelName")
BILD = ("cover", "coverUrl", "thumbnail", "thumbnailUrl", "illustrationImageUrl", "previewImage", "preview_image",
        "image", "imageUrl", "images", "thumbnails", "previewUrl", "featuredImage", "default_image", "coverImage")
AUTOR = ("designCreator", "creator", "user", "owner", "author", "designer", "ownerUser")


def textwert(v):
    return v.strip() if isinstance(v, str) else ""


def bild_aus(v, vorne=""):
    if isinstance(v, str):
        v = v.strip()
        if not v:
            return ""
        if v.startswith("//"):
            return "https:" + v
        if v.startswith("http"):
            return v
        return vorne + v.lstrip("/") if vorne else ""
    if isinstance(v, list):
        for x in v:
            b = bild_aus(x, vorne)
            if b:
                return b
        return ""
    if isinstance(v, dict):
        for k in ("filePath", "url", "src", "large", "medium", "originalUrl", "imageUrl", "thumbnailUrl", "path", "sizes"):
            if k in v:
                b = bild_aus(v[k], vorne)
                if b:
                    return b
    return ""


def zahl(it, *schluessel):
    for k in schluessel:
        v = it.get(k)
        if isinstance(v, (int, float)):
            return int(v)
        if isinstance(v, str) and v.isdigit():
            return int(v)
    return None


def autor_aus(it, vorne=""):
    for k in AUTOR:
        a = it.get(k)
        if isinstance(a, dict):
            name = ""
            for n in ("name", "publicUsername", "nick", "username", "handle", "displayName", "nickname"):
                name = textwert(a.get(n))
                if name:
                    break
            bild = ""
            for n in ("avatar", "avatarUrl", "avatarFilePath", "thumbnail", "imageUrl", "image", "profileImage"):
                bild = bild_aus(a.get(n), vorne)
                if bild:
                    break
            if name:
                return name, bild
    for k in ("creatorName", "ownerName", "authorName", "username"):
        if textwert(it.get(k)):
            return textwert(it[k]), ""
    return "", ""


def listen_sammeln(o, aus, tiefe=0):
    if tiefe > 7:
        return
    if isinstance(o, list):
        dicts = [x for x in o if isinstance(x, dict)]
        if dicts:
            aus.append(dicts)
        for x in dicts[:3]:
            listen_sammeln(x, aus, tiefe + 1)
    elif isinstance(o, dict):
        for v in o.values():
            listen_sammeln(v, aus, tiefe + 1)


def eintraege_finden(d):
    """Die Liste im JSON, die am meisten nach Modellen aussieht (Titel + Bild)."""
    listen = []
    listen_sammeln(d, listen)
    beste, wert = [], 0
    for l in listen:
        w = sum(1 for x in l if any(textwert(x.get(k)) for k in TITEL)) * 2 + sum(1 for x in l if any(k in x for k in BILD))
        if w > wert:
            beste, wert = l, w
    return beste


def eintrag(quelle, it, url_bauen, vorne=""):
    titel = next((textwert(it.get(k)) for k in TITEL if textwert(it.get(k))), "")
    if not titel:
        return None
    bild = ""
    for k in BILD:
        bild = bild_aus(it.get(k), vorne)
        if bild:
            break
    url = ""
    for k in ("url", "public_url", "publicUrl", "modelUrl", "link", "permalink"):
        u = textwert(it.get(k))
        if u.startswith("http"):
            url = u
            break
    url = url or url_bauen(it)
    if not url:
        return None
    autor, avatar = autor_aus(it, vorne)
    return {"quelle": quelle, "id": f"{quelle}:{it.get('id') or hashlib.sha1(url.encode()).hexdigest()[:12]}",
            "titel": titel[:160], "bild": bild, "url": url, "autor": autor, "avatar": avatar,
            "likes": zahl(it, "likeCount", "likesCount", "like_count", "likes", "likesTotal"),
            "downloads": zahl(it, "downloadCount", "download_count", "downloadsCount", "downloads")}


def eintraege(quelle, d, url_bauen, vorne=""):
    aus, gesehen = [], set()
    for it in eintraege_finden(d):
        e = eintrag(quelle, it, url_bauen, vorne)
        if e and e["url"] not in gesehen:
            gesehen.add(e["url"])
            aus.append(e)
    return aus


# ---------- Printables (offene GraphQL-Schnittstelle) ----------

PR_API = "https://api.printables.com/graphql/"
PR_MEDIEN = "https://media.printables.com/"
PR_FELDER = "id name slug likesCount downloadCount image{filePath} user{publicUsername handle avatarFilePath}"
PR_SORT = {"heute": ["-popularity", "-likes_count_7_days"], "neueste": ["-first_publish", "-date_published"],
           "monat": ["-likes_count_30_days", "-likes_count_7_days"]}


def pr_url(it):
    return f"https://www.printables.com/model/{it.get('id')}-{it.get('slug') or ''}".rstrip("-") if it.get("id") else ""


def pr_graphql(query, var):
    d = holen(PR_API, {"query": query, "variables": var}, {"Origin": "https://www.printables.com", "Referer": "https://www.printables.com/"})
    if d.get("errors") and not d.get("data"):
        raise RuntimeError("Printables: " + "; ".join(x.get("message", "") for x in d["errors"])[:200])
    return d


def printables_feed(sort, seite):
    schl = ("printables", sort)
    cursor = None if seite == 0 else CURSOR.get(schl + (seite,))
    if seite and cursor is None:
        return []
    letzter = None
    for o in PR_SORT.get(sort, PR_SORT["heute"]):
        try:
            d = pr_graphql("query($l:Int!,$c:String,$o:String){morePrints(limit:$l,cursor:$c,ordering:$o){cursor items{%s}}}" % PR_FELDER,
                           {"l": SEITE, "c": cursor, "o": o})
            mp = (d.get("data") or {}).get("morePrints") or {}
            if mp.get("items"):
                CURSOR[schl + (seite + 1,)] = mp.get("cursor")
                return eintraege("printables", mp["items"], pr_url, PR_MEDIEN)
        except Exception as e:
            letzter = e
    if letzter:
        raise letzter
    return []


def printables_suche(q, seite):
    letzter = None
    for feld in ("searchPrints2", "searchPrints"):
        try:
            d = pr_graphql("query($q:String!,$l:Int,$o:Int){%s(query:$q,limit:$l,offset:$o){items{%s}}}" % (feld, PR_FELDER),
                           {"q": q, "l": SEITE, "o": seite * SEITE})
            return eintraege("printables", d.get("data"), pr_url, PR_MEDIEN)
        except Exception as e:
            letzter = e
    raise letzter


# ---------- MakerWorld ----------

MW_NAV = {"heute": ["Trending", "Hot"], "neueste": ["New", "Newest"], "monat": ["Popular", "Trending"]}


def mw_kopf():
    t = (einstellungen().get("makerworld") or {}).get("token", "") or sitzung_cookie("makerworld", "token")
    k = {"Referer": "https://makerworld.com/", "Origin": "https://makerworld.com", "x-bbl-client-type": "web"}
    if t:
        k.update({"Authorization": "Bearer " + t, "Cookie": "token=" + t})
    return k


def mw_url(it):
    return f"https://makerworld.com/de/models/{it['id']}" if it.get("id") else ""


def makerworld_feed(sort, seite):
    letzter = None
    for nav in MW_NAV.get(sort, MW_NAV["heute"]):
        try:
            d = holen(f"https://makerworld.com/api/v1/search-service/select/design/nav?navKey={nav}&offset={seite * SEITE}&limit={SEITE}",
                      kopf=mw_kopf())
            e = eintraege("makerworld", d, mw_url)
            if e:
                return e
        except Exception as ex:
            letzter = ex
    if letzter:
        raise letzter
    return []


def makerworld_suche(q, seite):
    d = holen("https://makerworld.com/api/v1/search-service/select/design2?" +
              urllib.parse.urlencode({"keyword": q, "offset": seite * SEITE, "limit": SEITE}), kopf=mw_kopf())
    return eintraege("makerworld", d, mw_url)


def makerworld_wettbewerbe():
    return []
    for pfad in ("contest-service/contests?offset=0&limit=8&status=1", "contest-service/contest/list?offset=0&limit=8"):
        try:
            d = holen("https://makerworld.com/api/v1/" + pfad, kopf=mw_kopf())
            aus = []
            for it in eintraege_finden(d):
                titel = next((textwert(it.get(k)) for k in TITEL if textwert(it.get(k))), "")
                bild = next((bild_aus(it.get(k)) for k in ("banner", "bannerUrl", "appBanner", "cover", "coverUrl", "image") if bild_aus(it.get(k))), "")
                cid = it.get("id") or it.get("contestId")
                if titel and bild:
                    aus.append({"quelle": "makerworld", "titel": titel, "bild": bild,
                                "url": textwert(it.get("url")) or (f"https://makerworld.com/de/contests/{cid}" if cid else "https://makerworld.com/de/contests")})
            if aus:
                return aus
        except Exception:
            pass
    return []


# ---------- Thingiverse (App-Schlüssel nötig) ----------

def tv_kopf():
    t = (einstellungen().get("thingiverse") or {}).get("token", "") or sitzung_token("thingiverse")
    if t and not getattr(tv_kopf, "gemeldet", False):
        tv_kopf.gemeldet = True
        print(f"  Thingiverse-Zugang: {len(t)} Zeichen, Anfang {'{' if t.startswith('{') else ('Anführung' if t[:1] in chr(34) + chr(39) else 'Text')}", flush=True)
    if not t:
        raise RuntimeError("Nicht angemeldet – unter Konten anmelden")
    return {"Authorization": "Bearer " + t}


def tv_url(it):
    return f"https://www.thingiverse.com/thing:{it['id']}" if it.get("id") else ""


def thingiverse_feed(sort, seite):
    p = {"type": "things", "page": seite + 1, "per_page": SEITE,
         "sort": {"neueste": "newest"}.get(sort, "popular")}
    if sort == "monat":
        p["posted_after"] = "now-30d"
    elif sort == "heute":
        p["posted_after"] = "now-7d"
    d = holen("https://api.thingiverse.com/search/?" + urllib.parse.urlencode(p), kopf=tv_kopf())
    return eintraege("thingiverse", d, tv_url)


def thingiverse_suche(q, seite):
    d = holen(f"https://api.thingiverse.com/search/{urllib.parse.quote(q)}?" +
              urllib.parse.urlencode({"type": "things", "page": seite + 1, "per_page": SEITE}), kopf=tv_kopf())
    return eintraege("thingiverse", d, tv_url)


# ---------- Cults 3D (GraphQL mit Benutzername + API-Schlüssel) ----------

CU_SORT = {"heute": ["BY_DOWNLOADS"], "neueste": ["BY_PUBLICATION"], "monat": ["BY_SALES", "BY_DOWNLOADS"]}


def cults_abfrage(query):
    z = einstellungen().get("cults") or {}
    if not z.get("user") or not z.get("key"):
        raise RuntimeError("Nicht angemeldet – API-Schlüssel unter Einstellungen eintragen")
    d = holen("https://cults3d.com/graphql", {"query": query},
              {"Authorization": "Basic " + base64.b64encode(f'{z["user"]}:{z["key"]}'.encode()).decode()})
    if d.get("errors"):
        raise RuntimeError("Cults: " + "; ".join(x.get("message", "") for x in d["errors"])[:200])
    return d.get("data") or {}


def cults_mit_feldern(rumpf):
    letzter = None
    for felder in ("name url illustrationImageUrl likesCount downloadsCount creator{nick imageUrl}",
                   "name url illustrationImageUrl creator{nick}"):
        try:
            return eintraege("cults", cults_abfrage(rumpf % felder), lambda it: "")
        except RuntimeError as e:
            letzter = e
            if "Konto fehlt" in str(e):
                raise
    raise letzter


def cults_feed(sort, seite):
    letzter = None
    for s in CU_SORT.get(sort, CU_SORT["heute"]):
        try:
            return cults_mit_feldern("{creationsBatch(limit:%d,offset:%d,sort:%s,direction:DESC){results{%%s}}}" % (SEITE, seite * SEITE, s))
        except RuntimeError as e:
            letzter = e
            if "Konto fehlt" in str(e):
                raise
    raise letzter


def cults_suche(q, seite):
    return cults_mit_feldern("{creationsSearchBatch(query:%s,limit:%d,offset:%d){results{%%s}}}" % (json.dumps(q), SEITE, seite * SEITE))


# ---------- Thangs (keine offene Schnittstelle – mehrere bekannte Wege probieren) ----------

TH_KOPF = {"Referer": "https://thangs.com/", "Origin": "https://thangs.com"}


def th_url(it):
    for k in ("modelUrl", "url", "permalink"):
        u = textwert(it.get(k))
        if u:
            return u if u.startswith("http") else "https://thangs.com/" + u.lstrip("/")
    return f"https://thangs.com/m/{it['id']}" if it.get("id") else ""


def thangs_versuch(urls):
    letzter = None
    for u in urls:
        try:
            t = sitzung_token("thangs")
            e = eintraege("thangs", holen(u, kopf=dict(TH_KOPF, **({"Authorization": "Bearer " + t} if t else {}))), th_url)
            if e:
                return e
        except Exception as ex:
            letzter = ex
    raise letzter or RuntimeError("Thangs liefert nichts Lesbares")


def thangs_feed(sort, seite):
    art = {"neueste": "newest", "monat": "popular"}.get(sort, "trending")
    return thangs_versuch([f"https://thangs.com/api/models/{art}?page={seite}&pageSize={SEITE}&period=week&timeRange=week",
                           f"https://thangs.com/api/models/v3/search-by-text?searchTerm=*&page={seite}&pageSize={SEITE}&scope=all&sortBy=popular",
                           f"https://thangs.com/api/search/v5/{art}?page={seite}&pageSize={SEITE}",
                           f"https://thangs.com/api/models/v3/search-by-text?searchTerm=&page={seite}&pageSize={SEITE}&sortBy={art}"])


def thangs_suche(q, seite):
    q = urllib.parse.quote(q)
    return thangs_versuch([f"https://thangs.com/api/models/v3/search-by-text?searchTerm={q}&page={seite}&pageSize={SEITE}&scope=all&sortBy=relevance&freeOnly=false",
                           f"https://thangs.com/api/models/v3/search-by-text?searchTerm={q}&page={seite}&pageSize={SEITE}&scope=all",
                           f"https://thangs.com/api/search/v5/search-by-text?searchTerm={q}&page={seite}&pageSize={SEITE}"])


# ---------- Eigene Quellen (RSS/Atom) ----------

def rss_lesen(quelle, url, tiefe=0):
    b, _ = holen(url, kopf={"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"}, roh=True)
    try:
        wurzel = ET.fromstring(b)
    except ET.ParseError:
        # eine normale Webseite: Feed-Adresse aus <link rel="alternate"> suchen
        m = re.search(rb'<link[^>]+type="application/(?:rss|atom)\+xml"[^>]*>', b[:300000], re.I)
        h = re.search(rb'href="([^"]+)"', m.group(0)) if m else None
        if h and tiefe == 0:
            return rss_lesen(quelle, urllib.parse.urljoin(url, h.group(1).decode("utf-8", "replace").replace("&amp;", "&")), 1)
        raise RuntimeError("Das ist kein RSS-Feed – die Seite als „Link“ eintragen oder die Feed-Adresse nehmen")
    aus = []

    def lokal(t):
        return t.rsplit("}", 1)[-1]

    for el in wurzel.iter():
        if lokal(el.tag) not in ("item", "entry"):
            continue
        titel, link, bild, autor = "", "", "", ""
        for k in el:
            n = lokal(k.tag)
            if n == "title":
                titel = (k.text or "").strip()
            elif n == "link":
                link = link or (k.get("href") or (k.text or "")).strip()
            elif n in ("thumbnail", "content") and k.get("url") and not bild:
                bild = k.get("url")
            elif n == "enclosure" and (k.get("type") or "").startswith("image") and not bild:
                bild = k.get("url")
            elif n in ("creator", "author"):
                autor = (k.text or "").strip() or next(((x.text or "").strip() for x in k if lokal(x.tag) == "name"), "")
            elif n in ("description", "summary", "encoded") and not bild:
                m = re.search(r'<img[^>]+src="([^"]+)"', k.text or "")
                if m:
                    bild = m.group(1)
            elif n == "group" and not bild:
                for x in k:
                    if lokal(x.tag) == "thumbnail" and x.get("url"):
                        bild = x.get("url")
        if titel and link.startswith("http"):
            aus.append({"quelle": quelle, "id": f"{quelle}:{hashlib.sha1(link.encode()).hexdigest()[:12]}", "titel": titel[:160],
                        "bild": bild or "", "url": link, "autor": autor, "avatar": "", "likes": None, "downloads": None})
    return aus


def drive_ordner_id(url):
    m = re.search(r"drive\.google\.com/(?:drive/(?:u/\d+/)?folders/|embeddedfolderview\?id=|open\?id=)([\w-]{10,})", url)
    return m.group(1) if m else ""


def drive_lesen(quelle, url):
    """Freigegebener Google-Drive-Ordner („Jeder mit dem Link“): Dateien und Unterordner als Einträge."""
    fid = drive_ordner_id(url)
    b, _ = holen(f"https://drive.google.com/embeddedfolderview?id={fid}#list", kopf={"Accept": "text/html"}, roh=True)
    html = b.decode("utf-8", "replace")
    if "flip-entry" not in html:
        raise RuntimeError("Ordner nicht lesbar – in Google Drive auf „Jeder mit dem Link“ freigeben")
    import html as h
    aus = []
    for m in re.finditer(r'<div class="flip-entry" id="entry-([\w-]+)".*?<a href="([^"]+)".*?<div class="flip-entry-title">(.*?)</div>', html, re.S):
        eid, link, name = m.group(1), h.unescape(m.group(2)), h.unescape(re.sub(r"<[^>]+>", "", m.group(3))).strip()
        ordner = "/folders/" in link
        aus.append({"quelle": quelle, "id": f"{quelle}:{eid}", "titel": ("📁 " if ordner else "") + name[:160],
                    "bild": "" if ordner else f"https://drive.google.com/thumbnail?id={eid}&sz=w600",
                    "url": link, "autor": "", "avatar": "", "likes": None, "downloads": None})
    return aus


def patreon_name(url):
    m = re.search(r"patreon\.com/(?:cw?/)?([A-Za-z0-9_.-]+)/?(?:posts)?/?(?:[?#]|$)", url)
    if not m or m.group(1).lower() in ("home", "login", "posts", "explore", "messages", "settings", "notifications", "c", "cw"):
        return ""
    return m.group(1)


PATREON_KOPF = {"Referer": "https://www.patreon.com/", "Accept": "application/vnd.api+json"}


def patreon_kampagne(name):
    try:
        d = holen("https://www.patreon.com/api/campaigns?" + urllib.parse.urlencode({"filter[vanity]": name}), kopf=PATREON_KOPF)
        if d.get("data"):
            return str(d["data"][0]["id"])
    except Exception:
        pass
    b, _ = holen(f"https://www.patreon.com/{urllib.parse.quote(name)}", kopf={"Accept": "text/html"}, roh=True)
    m = re.search(rb'"campaign":\{"data":\{"id":"(\d+)"', b) or re.search(rb'campaign/(\d+)', b)
    if not m:
        raise RuntimeError("Patreon-Seite gefunden, aber keine Kampagne darin")
    return m.group(1).decode()


def patreon_lesen(quelle, url):
    """Öffentliche Liste der Beiträge eines Patreon-Designers – gesperrte Beiträge mit Schloss, Inhalt dann in Safari."""
    name = patreon_name(url)
    ablage = json_lesen(os.path.join(PATREON_ABLAGE, name.lower() + ".json"), None)
    try:
        cid = gemerkt(("patreon-id", name), 86400 * 7, lambda: patreon_kampagne(name))
    except Exception:
        if ablage:
            return patreon_eintraege(quelle, name, ablage.get("data") or [])
        raise RuntimeError("Patreon sperrt Abrufe vom NUC – auf der Patreon-Seite in Safari „An Fundwerk senden“ tippen")
    q = {"filter[campaign_id]": cid, "filter[contains_exclusive_posts]": "true", "filter[is_draft]": "false",
         "sort": "-published_at", "page[count]": "40",
         "fields[post]": "title,url,image,thumbnail,published_at,current_user_can_view,like_count"}
    try:
        d = holen("https://www.patreon.com/api/posts?" + urllib.parse.urlencode(q), kopf=PATREON_KOPF)
    except Exception:
        if ablage:
            return patreon_eintraege(quelle, name, ablage.get("data") or [])
        raise
    return patreon_eintraege(quelle, name, d.get("data") or [])


def patreon_eintraege(quelle, name, daten):
    aus = []
    for p in daten:
        a = p.get("attributes") or {}
        titel = (a.get("title") or "").strip()
        link = a.get("url") or ""
        if not titel or not link:
            continue
        bild = bild_aus((a.get("image") or {}).get("large_url") or (a.get("image") or {}).get("url") or (a.get("thumbnail") or {}).get("url") or "")
        offen = a.get("current_user_can_view", True)
        aus.append({"quelle": quelle, "id": f"{quelle}:{p.get('id')}", "titel": ("🔒 " if not offen else "") + titel[:160],
                    "bild": bild, "url": link if link.startswith("http") else "https://www.patreon.com" + link,
                    "autor": name, "avatar": "", "likes": a.get("like_count"), "downloads": None})
    return aus


def eigene_als_link(qid):
    """Eigene Quelle ist eine normale Webseite: als Link führen (unter „Website“), nicht im Feed."""
    with SPERRE:
        e = einstellungen()
        i = int(qid[5:]) if qid[5:].isdigit() else -1
        if 0 <= i < len(e["eigene"]) and e["eigene"][i].get("art") == "rss":
            e["eigene"][i]["art"] = "link"
            json_schreiben(EINST, e, geheim=True)
            print(f"Eigene Quelle {e['eigene'][i].get('name')} ist kein Feed – jetzt als Link", flush=True)


def eigene_quelle(qid):
    for i, q in enumerate(einstellungen()["eigene"]):
        if f"eigen{i}" == qid or q.get("id") == qid:
            return q
    return None


# ---------- Zusammenführen ----------

FEED = {"printables": printables_feed, "makerworld": makerworld_feed, "thingiverse": thingiverse_feed,
        "cults": cults_feed, "thangs": thangs_feed}
SUCHE = {"printables": printables_suche, "makerworld": makerworld_suche, "thingiverse": thingiverse_suche,
         "cults": cults_suche, "thangs": thangs_suche}


def zustand(quelle, ok, text=""):
    ZUSTAND[quelle] = {"ok": ok, "text": text, "zeit": int(time.time())}


def eine_quelle(quelle, sort, seite, q):
    try:
        if quelle.startswith("eigen"):
            eq = eigene_quelle(quelle)
            if not eq or eq.get("art") not in ("rss", "drive", "patreon"):
                return []
            leser = {"drive": drive_lesen, "patreon": patreon_lesen}.get(eq.get("art"), rss_lesen)
            alle = gemerkt((eq["art"], eq["url"]), 900, lambda: leser(quelle, eq["url"]))
            if q:
                alle = [x for x in alle if q.lower() in x["titel"].lower()]
            erg = alle[seite * SEITE:(seite + 1) * SEITE]
        elif q:
            erg = gemerkt((quelle, "suche", q.lower(), seite), 600, lambda: SUCHE[quelle](q, seite))
        else:
            erg = gemerkt((quelle, sort, seite), 600, lambda: FEED[quelle](sort, seite))
        zustand(quelle, True)
        return erg
    except Exception as e:
        t = fehlertext(e)
        zustand(quelle, False, t)
        print(f"{quelle}: {t}", flush=True)
        raise RuntimeError(t)


def aktive_quellen():
    e = einstellungen()
    q = [k for k in PLATTFORMEN if e["aktiv"].get(k, True)]
    q += [f"eigen{i}" for i, x in enumerate(e["eigene"]) if x.get("art") in ("rss", "drive", "patreon") and x.get("aktiv", True)]
    return q


def feed(quellen, sort, seite, q=""):
    erg, fehler = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        auftraege = {pool.submit(eine_quelle, x, sort, seite, q): x for x in quellen}
        for f, x in auftraege.items():
            try:
                erg[x] = f.result(timeout=40)
            except Exception as e:
                t = str(e)
                if t.startswith("Nicht angemeldet") and len(quellen) > 1:
                    continue  # steht unter Konten, nicht als Fehler im Feed
                if x.startswith("eigen") and "kein RSS-Feed" in t:
                    eigene_als_link(x)
                    continue
                fehler[x] = t
    # reihum mischen, damit keine Plattform den Anfang belegt
    aus, i = [], 0
    while any(i < len(v) for v in erg.values()):
        for x in quellen:
            if x in erg and i < len(erg[x]):
                aus.append(erg[x][i])
        i += 1
    archiv = set(json_lesen(ARCHIV, {}).keys())
    for e in aus:
        e["archiv"] = e["url"] in archiv
    return {"eintraege": aus, "fehler": fehler, "seite": seite}


def wettbewerbe():
    def bauen():
        w = makerworld_wettbewerbe()
        if not w:
            # kein Wettbewerb lesbar: die beliebtesten Modelle als Banner
            try:
                top = feed([x for x in ("makerworld", "printables") if x in aktive_quellen()] or aktive_quellen()[:2], "heute", 0)["eintraege"]
                w = [{"quelle": e["quelle"], "titel": e["titel"], "bild": e["bild"], "url": e["url"], "modell": True} for e in top if e["bild"]][:5]
            except Exception:
                w = []
        return w
    return gemerkt(("wettbewerbe",), 1800, bauen)


# ---------- Bilder über den NUC (zwischengespeichert) ----------

def adresse_erlaubt(url):
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        return False
    try:
        for info in socket.getaddrinfo(u.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
    except (socket.gaierror, ValueError):
        return False
    return True


def bild_holen(url):
    os.makedirs(BILDER, exist_ok=True)
    ziel = os.path.join(BILDER, hashlib.sha1(url.encode()).hexdigest())
    if os.path.exists(ziel):
        with open(ziel, "rb") as f:
            typ = f.readline().decode().strip()
            return f.read(), typ
    if not adresse_erlaubt(url):
        return None, None
    host = urllib.parse.urlparse(url).hostname or ""
    ref = next((r for stich, r in (("printables", "https://www.printables.com/"), ("makerworld", "https://makerworld.com/"),
                                    ("bambulab", "https://makerworld.com/"), ("thingiverse", "https://www.thingiverse.com/"),
                                    ("cults3d", "https://cults3d.com/"), ("thangs", "https://thangs.com/")) if stich in host), "")
    daten, typ = holen(url, kopf={"Accept": "image/avif,image/webp,image/*,*/*", "Referer": ref}, roh=True, timeout=25)
    if not typ.startswith("image/") or len(daten) > 15 * 1024 * 1024:
        return None, None
    with open(ziel + ".tmp", "wb") as f:
        f.write(typ.encode() + b"\n" + daten)
    os.replace(ziel + ".tmp", ziel)
    return daten, typ


def bilder_aufraeumen():
    """Zwischenspeicher für Bilder auf etwa 800 MB halten (älteste zuerst weg)."""
    try:
        d = [(e.stat().st_mtime, e.stat().st_size, e.path) for e in os.scandir(BILDER) if e.is_file()]
    except OSError:
        return
    summe = sum(x[1] for x in d)
    for _, groesse, pfad in sorted(d):
        if summe < 800 * 1024 * 1024:
            break
        try:
            os.remove(pfad)
            summe -= groesse
        except OSError:
            pass


# ---------- Oberfläche aktuell halten ----------

def aktualisieren():
    try:
        sha = holen(f"https://api.github.com/repos/{REPO}/commits/main", kopf={"Accept": "application/vnd.github.sha"}, roh=True)[0].decode().strip()
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            sha = "main"
    except Exception:
        sha = "main"
    if sha != "main" and sha == STAND["sha"] and STAND["html"]:
        return
    try:
        html = holen(f"https://cdn.jsdelivr.net/gh/{REPO}@{sha}/{DATEI}", roh=True, timeout=30)[0]
        if b"Fundwerk" not in html:
            raise ValueError("unerwarteter Inhalt")
        STAND.update(html=html, sha=sha)
        with open(CACHE, "wb") as f:
            f.write(html)
        print(f"Fundwerk-Stand {sha[:7]} geladen", flush=True)
    except Exception as e:
        print("Aktualisieren fehlgeschlagen:", e, flush=True)


def schleife():
    while True:
        aktualisieren()
        bilder_aufraeumen()
        time.sleep(600)


# ---------- Konten: Sitzungen aus Safari (Kurzbefehl „An Fundwerk senden“) ----------
# Man meldet sich in Safari an; der Kurzbefehl schickt Cookies und Seitenspeicher. Passwörter nie.

def sitzung_pfad(quelle):
    return os.path.join(SITZUNGEN, quelle + ".json")


def sitzung_lesen(quelle):
    return json_lesen(sitzung_pfad(quelle), None)


def sitzung_cookie(quelle, name):
    z = sitzung_lesen(quelle) or {}
    for c in (z.get("zustand") or {}).get("cookies") or []:
        if c.get("name") == name and c.get("value"):
            return c["value"]
    return ""


def sitzung_speicher(quelle, name):
    z = sitzung_lesen(quelle) or {}
    for o in (z.get("zustand") or {}).get("origins") or []:
        for e in o.get("localStorage") or []:
            if e.get("name") == name and e.get("value"):
                v = e["value"]
                try:
                    v = json.loads(v) if v.startswith('"') else v
                except ValueError:
                    pass
                return str(v)
    return ""


# Woran Fundwerk eine brauchbare Anmeldung erkennt (Printables und Cults legen sie geschützt ab – da hilft der Kurzbefehl nicht)
def sitzung_token(quelle):
    if quelle == "makerworld":
        return sitzung_cookie(quelle, "token")
    if quelle == "thingiverse":
        t = sitzung_speicher(quelle, "tv_access_token")
        if t.startswith("{"):
            try:
                d = json.loads(t)
                kand = [v for k, v in d.items() if isinstance(v, str) and "token" in k.lower()] or \
                       [v for v in d.values() if isinstance(v, str) and len(v) > 20]
                t = max(kand, key=len) if kand else ""
                if not getattr(sitzung_token, "tv_gemeldet", False):
                    sitzung_token.tv_gemeldet = True
                    print(f"  Thingiverse-Zugang ist verpackt, Felder: {sorted(d.keys())}", flush=True)
            except ValueError:
                t = ""
        return t
    if quelle == "thangs":
        return sitzung_cookie(quelle, "accessToken") or sitzung_speicher(quelle, "accessToken")
    return ""


def sitzung_info(quelle):
    z = sitzung_lesen(quelle)
    if not z or not sitzung_token(quelle):
        return {"angemeldet": False}
    jetzt = time.time()
    abl = [c.get("expires", -1) for c in (z.get("zustand") or {}).get("cookies") or [] if c.get("expires", -1) > 0]
    gueltig = z.get("gueltig", True) and (not abl or max(abl) > jetzt)
    return {"angemeldet": True, "name": z.get("name", ""), "seit": z.get("seit", 0), "gueltig": bool(gueltig),
            "geprueft": z.get("geprueft", 0)}


def mw_name(token):
    try:
        d = holen("https://api.bambulab.com/v1/user-service/my/profile",
                  kopf={"Authorization": "Bearer " + token, "Cookie": "token=" + token}, timeout=15)
        return d.get("name") or d.get("handle") or d.get("nickname") or "angemeldet", True
    except urllib.error.HTTPError as e:
        return "", e.code not in (401, 403)
    except Exception:
        return "", True


HOST_QUELLE = (("printables.com", "printables"), ("makerworld.com", "makerworld"), ("bambulab.com", "makerworld"),
               ("thingiverse.com", "thingiverse"), ("cults3d.com", "cults"), ("thangs.com", "thangs"))


PATREON_ABLAGE = os.path.join(DATEN, "patreon")


def patreon_empfangen(b):
    """Der Kurzbefehl hat auf einer Patreon-Seite in Safari die Beitragsliste geholt (dort ist man angemeldet)."""
    p = b.get("patreon") or {}
    name = str(p.get("name", "")).strip()
    if not b.get("v") and not b.get("patreon"):
        raise ValueError("Im Kurzbefehl steckt noch der alte Code – in Fundwerk unter Konten den Code neu kopieren und im JavaScript-Schritt ersetzen")
    if not name or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", name):
        raise ValueError("Patreon: bitte auf der Seite eines Designers senden (patreon.com/name)" +
                         (f" – {b.get('fehler')}" if b.get("fehler") else ""))
    beitraege = p.get("posts") or []
    os.makedirs(PATREON_ABLAGE, exist_ok=True)
    json_schreiben(os.path.join(PATREON_ABLAGE, name.lower() + ".json"), {"zeit": int(time.time()), "data": beitraege[:200]})
    with SPERRE:
        e = einstellungen()
        if not any(patreon_name(x.get("url", "")).lower() == name.lower() for x in e["eigene"]):
            e["eigene"].append({"name": name, "url": f"https://www.patreon.com/{name}", "art": "patreon", "farbe": "#f96854", "aktiv": True})
            json_schreiben(EINST, e, geheim=True)
    ZWISCHEN.clear()
    print(f"Patreon {name}: {len(beitraege)} Beiträge übernommen", flush=True)
    return {"ok": True, "text": f"Patreon {name}: {len(beitraege)} Beiträge übernommen"}


def sitzung_empfangen(b):
    """Vom Kurzbefehl „An Fundwerk senden“: Cookies und Seitenspeicher der Seite, auf der man in Safari angemeldet ist."""
    url = str(b.get("url", ""))
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if host == "patreon.com" or host.endswith(".patreon.com"):
        return patreon_empfangen(b)
    quelle = next((q for h, q in HOST_QUELLE if host == h or host.endswith("." + h)), None)
    if not quelle:
        raise ValueError(f"Diese Seite ({host or 'unbekannt'}) kennt Fundwerk nicht")
    cookies = []
    for teil in str(b.get("cookies", "")).split(";"):
        if "=" in teil:
            n, v = teil.strip().split("=", 1)
            cookies.append({"name": n, "value": v[:8000], "domain": "." + host.split(".", host.count(".") - 1)[-1],
                            "path": "/", "expires": -1, "httpOnly": False, "secure": True, "sameSite": "Lax"})
    speicher = b.get("speicher") or {}
    if isinstance(speicher, str):
        try:
            speicher = json.loads(speicher)
        except ValueError:
            speicher = {}
    eintraege = [{"name": str(k)[:200], "value": str(v)[:20000]} for k, v in list(speicher.items())[:300]]
    print(f"Sitzung {quelle} empfangen: Cookies {[c['name'] for c in cookies]}, Speicher {[e['name'] for e in eintraege]}", flush=True)
    if not cookies and not eintraege:
        raise ValueError("Keine Anmeldedaten gefunden – erst auf der Seite anmelden, dann senden")
    if quelle in ("printables", "cults"):
        raise ValueError(f"{PLATTFORMEN[quelle]['name']} legt die Anmeldung geschützt ab – der Kurzbefehl kommt nicht heran"
                         + (". Für den Feed ist sie nicht nötig." if quelle == "printables" else ". Cults bitte mit API-Schlüssel verbinden."))
    name = ""
    if quelle == "makerworld":
        t = next((c["value"] for c in cookies if c["name"] == "token"), "")
        if not t:
            raise ValueError("MakerWorld: kein Anmelde-Token gefunden – bist du auf makerworld.com angemeldet?")
        name, ok = mw_name(t)
        if not ok:
            raise ValueError("MakerWorld lehnt das Token ab – neu anmelden und nochmal senden")
    os.makedirs(SITZUNGEN, exist_ok=True)
    json_schreiben(sitzung_pfad(quelle), {"zustand": {"cookies": cookies, "origins": [{"origin": f"https://{host}", "localStorage": eintraege}]},
                                          "name": name or "angemeldet", "seit": int(time.time()), "geprueft": int(time.time()),
                                          "gueltig": True, "weg": "kurzbefehl"}, geheim=True)
    ZWISCHEN.clear()
    if not sitzung_token(quelle):
        os.remove(sitzung_pfad(quelle))
        raise ValueError(f"{PLATTFORMEN[quelle]['name']}: keine Anmeldung gefunden – bist du auf der Seite angemeldet?")
    return {"ok": True, "quelle": quelle, "text": f"{PLATTFORMEN[quelle]['name']}: angemeldet" + (f" als {name}" if name else "")}


BAMBU_API = "https://api.bambulab.com/v1/user-service"


def mw_sitzung_speichern(token):
    name, ok = mw_name(token)
    if not ok:
        raise ValueError("MakerWorld lehnt die Anmeldung ab")
    os.makedirs(SITZUNGEN, exist_ok=True)
    json_schreiben(sitzung_pfad("makerworld"), {
        "zustand": {"cookies": [{"name": "token", "value": token, "domain": ".makerworld.com", "path": "/", "expires": -1}], "origins": []},
        "name": name or "angemeldet", "seit": int(time.time()), "geprueft": int(time.time()), "gueltig": True, "weg": "bambu"}, geheim=True)
    ZWISCHEN.clear()
    return {"ok": True, "fertig": True, "text": "MakerWorld: angemeldet" + (f" als {name}" if name else "")}


def bambu_post(pfad, daten):
    try:
        return holen(BAMBU_API + pfad, daten, timeout=25)
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read() or b"{}")
        except ValueError:
            d = {}
        raise ValueError(d.get("message") or d.get("error") or f"Bambu-Anmeldung abgelehnt ({e.code})")


def mw_login(b):
    """Anmeldung wie in Bambu Studio: E-Mail + Passwort, danach ggf. Code aus der Mail. Das Passwort wird nicht gespeichert."""
    email = str(b.get("email", "")).strip().lower()
    if b.get("nur_code"):
        # ohne Passwort: Bambu schickt einen Anmeldecode an die E-Mail
        bambu_post("/user/sendemail/code", {"email": email, "type": "codeLogin"})
        return {"ok": True, "code": True, "text": "Code an deine E-Mail geschickt"}
    if b.get("code"):
        d = bambu_post("/user/login", {"account": email, "code": str(b["code"]).strip()})
        if not d.get("accessToken"):
            raise ValueError("Code falsch oder abgelaufen")
        return mw_sitzung_speichern(d["accessToken"])
    d = bambu_post("/user/login", {"account": email, "password": str(b.get("password", ""))})
    if d.get("accessToken"):
        return mw_sitzung_speichern(d["accessToken"])
    art = d.get("loginType", "")
    if art == "verifyCode":
        bambu_post("/user/sendemail/code", {"email": email, "type": "codeLogin"})
        return {"ok": True, "code": True, "text": "Code an deine E-Mail geschickt"}
    if art == "tfa":
        raise ValueError("Dein Konto nutzt eine Authenticator-App – das kann Fundwerk noch nicht")
    raise ValueError("Anmeldung nicht möglich – E-Mail oder Passwort prüfen")


def konto_pruefen(quelle):
    z = sitzung_lesen(quelle)
    if not z:
        return sitzung_info(quelle)
    if quelle == "makerworld":
        t = sitzung_cookie(quelle, "token")
        name, ok = mw_name(t) if t else ("", False)
        z["gueltig"] = ok
        if name:
            z["name"] = name
    z["geprueft"] = int(time.time())
    json_schreiben(sitzung_pfad(quelle), z, geheim=True)
    return sitzung_info(quelle)


def abmelden(quelle):
    if quelle == "cults":
        with SPERRE:
            e = einstellungen()
            e["cults"] = {}
            json_schreiben(EINST, e, geheim=True)
    try:
        os.remove(sitzung_pfad(quelle))
    except OSError:
        pass
    ZWISCHEN.clear()
    return sitzung_info(quelle)


# ---------- Einstellungen nach außen (ohne Geheimnisse) ----------

def einstellungen_oeffentlich():
    e = einstellungen()
    status = {}
    for k, p in PLATTFORMEN.items():
        konto = ""
        if k == "thingiverse":
            konto = "angemeldet" if (e.get("thingiverse") or {}).get("token") or sitzung_token(k) else "nicht angemeldet"
        elif k == "cults":
            c = e.get("cults") or {}
            konto = c["user"] if c.get("key") and c.get("user") else "Konto fehlt"
        elif k == "makerworld":
            konto = "Token hinterlegt" if (e.get("makerworld") or {}).get("token") else "ohne Anmeldung"
        else:
            konto = "ohne Anmeldung"
        status[k] = dict(p, aktiv=e["aktiv"].get(k, True), konto=konto, zustand=ZUSTAND.get(k), sitzung=sitzung_info(k))
    eigene = [dict(x, qid=f"eigen{i}", zustand=ZUSTAND.get(f"eigen{i}")) for i, x in enumerate(e["eigene"])]
    return {"plattformen": status, "eigene": eigene, "modelbrowser": MODELBROWSER}


def einstellungen_aendern(b):
    with SPERRE:
        e = einstellungen()
        for k, v in (b.get("aktiv") or {}).items():
            if k in PLATTFORMEN:
                e["aktiv"][k] = bool(v)
        if "thingiverse" in b:
            t = str((b["thingiverse"] or {}).get("token", "")).strip()
            e["thingiverse"] = {"token": t} if t else {}
        if "makerworld" in b:
            t = str((b["makerworld"] or {}).get("token", "")).strip().strip('"')
            m = re.search(r"(?:^|;\s*)token=([^;\s]+)", t)
            e["makerworld"] = {"token": m.group(1) if m else t} if t else {}
        if "cults" in b:
            c = b["cults"] or {}
            e["cults"] = {"user": str(c.get("user", "")).strip(), "key": str(c.get("key", "")).strip()} if c.get("key") else {}
        if "eigene" in b:
            neu = []
            for x in b["eigene"][:40]:
                url = str(x.get("url", "")).strip()
                if not re.match(r"^https?://", url):
                    continue
                neu.append({"name": str(x.get("name", "")).strip()[:40] or urllib.parse.urlparse(url).hostname,
                            "url": url, "art": "drive" if drive_ordner_id(url) else "patreon" if patreon_name(url) else ("rss" if x.get("art") == "rss" else "link"),
                            "farbe": x.get("farbe") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(x.get("farbe", ""))) else "#19d36b",
                            "aktiv": bool(x.get("aktiv", True))})
            e["eigene"] = neu
        json_schreiben(EINST, e, geheim=True)
    ZWISCHEN.clear()
    CURSOR.clear()
    return einstellungen_oeffentlich()


def ins_archiv(url):
    if not re.match(r"^https?://", url):
        raise ValueError("Kein gültiger Link")
    d = holen(MODELBROWSER + "/api/import", {"url": url}, timeout=20)
    with SPERRE:
        a = json_lesen(ARCHIV, {})
        a[url] = int(time.time())
        json_schreiben(ARCHIV, a)
    return d


# ---------- HTTP ----------

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def senden(self, code, body, typ="application/json; charset=utf-8", cache="no-store"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def json_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 2 * 1024 * 1024:
            raise ValueError("zu groß")
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}
        p = u.path
        try:
            if p in ("/", "/index.html"):
                if not STAND["html"]:
                    return self.senden(503, "Fundwerk wird geladen – gleich neu laden.", "text/plain; charset=utf-8")
                return self.senden(200, STAND["html"], "text/html; charset=utf-8")
            if p == "/gesund":
                return self.senden(200 if STAND["html"] else 503, {"ok": bool(STAND["html"]), "stand": STAND["sha"][:7]})
            if p == "/api/feed":
                quellen = [x for x in (q.get("quellen") or "").split(",") if x] or aktive_quellen()
                quellen = [x for x in quellen if x in PLATTFORMEN or x.startswith("eigen")][:20]
                seite = max(0, min(50, int(q.get("seite", "0") or 0)))
                return self.senden(200, feed(quellen, q.get("sort", "heute"), seite, (q.get("q") or "").strip()[:120]))
            if p == "/api/wettbewerbe":
                return self.senden(200, wettbewerbe())
            if p == "/api/einstellungen":
                return self.senden(200, einstellungen_oeffentlich())
            if p == "/api/merkliste":
                return self.senden(200, json_lesen(MERK, []))
            if p == "/bild":
                url = q.get("u", "")
                try:
                    daten, typ = bild_holen(url)
                except Exception:
                    daten, typ = None, None
                if not daten:
                    return self.senden(404, "kein Bild", "text/plain; charset=utf-8")
                return self.senden(200, daten, typ, cache="public, max-age=604800")
            self.senden(404, {"ok": False})
        except Exception as e:
            self.senden(500, {"ok": False, "text": str(e)[:300]})

    def do_PUT(self):
        p = urllib.parse.urlparse(self.path).path
        try:
            b = self.json_body()
            if p == "/api/einstellungen":
                return self.senden(200, einstellungen_aendern(b))
            if p == "/api/merkliste":
                if not isinstance(b, list):
                    return self.senden(400, {"ok": False})
                with SPERRE:
                    json_schreiben(MERK, b[:2000])
                return self.senden(200, {"ok": True})
            self.senden(404, {"ok": False})
        except Exception as e:
            self.senden(400, {"ok": False, "text": str(e)[:300]})

    def do_POST(self):
        p = urllib.parse.urlparse(self.path).path
        try:
            b = self.json_body()
            if p == "/api/archiv":
                try:
                    d = ins_archiv(str(b.get("url", "")).strip())
                except (urllib.error.URLError, socket.timeout):
                    return self.senden(502, {"ok": False, "text": "ModelBrowser ist nicht erreichbar"})
                return self.senden(200, {"ok": True, "auftrag": d})
            if p == "/api/mw_login":
                try:
                    return self.senden(200, mw_login(b))
                except ValueError as e:
                    return self.senden(200, {"ok": False, "text": str(e)})
            if p == "/api/sitzung_empfangen":
                try:
                    return self.senden(200, sitzung_empfangen(b))
                except ValueError as e:
                    return self.senden(200, {"ok": False, "text": str(e)})
            if p == "/api/abmelden":
                return self.senden(200, abmelden(str(b.get("quelle", ""))) if b.get("quelle") in PLATTFORMEN else {"ok": False})
            if p == "/api/konto_pruefen":
                q = str(b.get("quelle", ""))
                return self.senden(200, konto_pruefen(q) if q in PLATTFORMEN else {"ok": False})
            if p == "/api/neu_laden":
                ZWISCHEN.clear()
                CURSOR.clear()
                return self.senden(200, {"ok": True})
            self.senden(404, {"ok": False})
        except Exception as e:
            print(f"Fehler bei {p}: {type(e).__name__}: {e}"[:600], flush=True)
            self.senden(400, {"ok": False, "text": str(e)[:300]})


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        import sys
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


if __name__ == "__main__":
    os.makedirs(DATEN, exist_ok=True)
    try:
        with open(CACHE, "rb") as f:
            STAND["html"] = f.read()
    except OSError:
        pass
    threading.Thread(target=schleife, daemon=True).start()
    print(f"Fundwerk läuft auf Port {PORT}", flush=True)
    Server(("0.0.0.0", PORT), H).serve_forever()
