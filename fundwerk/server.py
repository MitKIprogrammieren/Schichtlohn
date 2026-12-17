"""Fundwerk – Modelle entdecken wie in 3Drop: ein Feed aus Printables, MakerWorld, Thingiverse, Cults 3D, Thangs
und eigenen Quellen (RSS-Feeds, Links). Läuft als Stack auf dem Proxmox-NUC.

Holt die Oberfläche aus dem Schichtlohn-Repo (fundwerk/index.html über jsDelivr, fest auf den neuesten Commit).
Ein Modell lässt sich mit einem Knopf an den ModelBrowser übergeben (dessen /api/import).
Daten: /daten/einstellungen.json (Schlüssel, nur lesbar für den Server), merkliste.json, archiviert.json, bilder/.
"""
import base64, collections, concurrent.futures, hashlib, ipaddress, json, os, queue, re, socket, threading, time, urllib.error, urllib.parse, urllib.request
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
    return e


def holen(url, data=None, kopf=None, timeout=20, roh=False):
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
    t = (einstellungen().get("thingiverse") or {}).get("token", "")
    if not t:
        raise RuntimeError("Schlüssel fehlt – in den Einstellungen eintragen")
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
        raise RuntimeError("Konto fehlt – Benutzername und API-Schlüssel in den Einstellungen eintragen")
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
            e = eintraege("thangs", holen(u, kopf=TH_KOPF), th_url)
            if e:
                return e
        except Exception as ex:
            letzter = ex
    raise letzter or RuntimeError("Thangs liefert nichts Lesbares")


def thangs_feed(sort, seite):
    art = {"neueste": "newest", "monat": "popular"}.get(sort, "trending")
    return thangs_versuch([f"https://thangs.com/api/models/{art}?page={seite}&pageSize={SEITE}",
                           f"https://thangs.com/api/search/v5/{art}?page={seite}&pageSize={SEITE}",
                           f"https://thangs.com/api/models/v3/search-by-text?searchTerm=&page={seite}&pageSize={SEITE}&sortBy={art}"])


def thangs_suche(q, seite):
    q = urllib.parse.quote(q)
    return thangs_versuch([f"https://thangs.com/api/models/v3/search-by-text?searchTerm={q}&page={seite}&pageSize={SEITE}&scope=all",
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
            if not eq or eq.get("art") not in ("rss", "drive"):
                return []
            leser = drive_lesen if eq.get("art") == "drive" else rss_lesen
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
    q += [f"eigen{i}" for i, x in enumerate(e["eigene"]) if x.get("art") in ("rss", "drive") and x.get("aktiv", True)]
    return q


def feed(quellen, sort, seite, q=""):
    erg, fehler = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        auftraege = {pool.submit(eine_quelle, x, sort, seite, q): x for x in quellen}
        for f, x in auftraege.items():
            try:
                erg[x] = f.result(timeout=40)
            except Exception as e:
                fehler[x] = str(e)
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


def browser_bereit():
    try:
        with open(os.path.join(DATEN, "einrichten.log"), encoding="utf-8", errors="replace") as f:
            return "Anmelde-Browser bereit" in f.read()
    except OSError:
        return True  # ohne Einrichtungs-Protokoll (z. B. lokal) als bereit annehmen


def einrichtung_melden():
    for _ in range(180):
        if browser_bereit():
            print("Anmelde-Browser bereit", flush=True)
            return
        time.sleep(10)
    try:
        with open(os.path.join(DATEN, "einrichten.log"), encoding="utf-8", errors="replace") as f:
            print("Anmelde-Browser nicht fertig eingerichtet:", f.read()[-1500:], flush=True)
    except OSError:
        pass


def schleife():
    threading.Thread(target=einrichtung_melden, daemon=True).start()
    while True:
        aktualisieren()
        bilder_aufraeumen()
        time.sleep(600)


# ---------- Anmelde-Browser auf dem NUC (wie die Anmeldung in 3Drop) ----------
# Die echte Anmeldeseite läuft in Chromium auf dem NUC; die Oberfläche zeigt Bilder davon und schickt Tipper und Text.
# Nach der Anmeldung wird der Browser-Zustand (Cookies, Speicher) je Plattform gespeichert – Passwörter nie.

ANMELDE_URL = {
    "printables": "https://www.printables.com/login",
    "makerworld": "https://bambulab.com/de/sign-in?redirect=https%3A%2F%2Fmakerworld.com%2Fde",
    "thingiverse": "https://www.thingiverse.com/login",
    "cults": "https://cults3d.com/de/benutzer/anmelden",
    "thangs": "https://thangs.com/?signin=true",
}
# Cookie, an dem die Anmeldung sicher zu erkennen ist (sonst Knopf „Fertig angemeldet“)
ANMELDE_COOKIE = {"makerworld": "token"}
API_HOSTS = ("api.printables.com", "makerworld.com/api", "api.bambulab.com", "thingiverse.com/api", "api.thingiverse.com",
             "cults3d.com/graphql", "thangs.com/api")
BREITE, HOEHE = 390, 720
UA_HANDY = UA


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


def sitzung_info(quelle):
    z = sitzung_lesen(quelle)
    if not z:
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


class Anmeldebrowser:
    def __init__(self):
        self.auftraege = queue.Queue()
        self.pw = self.browser = self.ctx = self.page = None
        self.quelle = None
        self.zuletzt = 0
        self.netz = collections.deque(maxlen=400)
        threading.Thread(target=self._schleife, daemon=True).start()

    def _schleife(self):
        while True:
            try:
                f, args, ergebnis = self.auftraege.get(timeout=30)
            except queue.Empty:
                if self.ctx and time.time() - self.zuletzt > 600:
                    self._schliessen()
                if self.browser and not self.ctx and time.time() - self.zuletzt > 900:
                    try:
                        self.browser.close()
                        self.pw.stop()
                    except Exception:
                        pass
                    self.browser = self.pw = None
                continue
            try:
                ergebnis.put((True, f(*args)))
            except Exception as e:
                ergebnis.put((False, e))

    def rufen(self, f, *args, timeout=60):
        r = queue.Queue()
        self.auftraege.put((f, args, r))
        ok, wert = r.get(timeout=timeout)
        if not ok:
            raise wert
        return wert

    def _browser(self):
        if self.browser:
            return
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(headless=True, args=[
            "--no-sandbox", "--disable-dev-shm-usage", "--lang=de-DE"])

    def _schliessen(self):
        try:
            if self.ctx:
                self.ctx.close()
        except Exception:
            pass
        self.ctx = self.page = self.quelle = None

    def _netz(self, req):
        try:
            if req.resource_type in ("xhr", "fetch") and any(h in req.url for h in API_HOSTS):
                u = urllib.parse.urlparse(req.url)
                eintrag = f"{req.method} {u.netloc}{u.path}" + ("?" + "&".join(sorted(urllib.parse.parse_qs(u.query))) if u.query else "")
                if not self.netz or self.netz[-1] != eintrag:
                    self.netz.append(eintrag)
                    print(f"NETZ {self.quelle}: {eintrag}", flush=True)
        except Exception:
            pass

    def _start(self, quelle, url=None):
        self._browser()
        self._schliessen()
        alt = sitzung_lesen(quelle) if url else None
        self.ctx = self.browser.new_context(
            viewport={"width": BREITE, "height": HOEHE}, device_scale_factor=2, is_mobile=True, has_touch=True,
            user_agent=UA_HANDY, locale="de-DE", timezone_id="Europe/Berlin",
            storage_state=(alt or {}).get("zustand"))
        self.page = self.ctx.new_page()
        self.page.on("request", self._netz)
        self.ctx.on("page", self._neue_seite)
        self.quelle = quelle
        self.zuletzt = time.time()
        try:
            self.page.goto(url or ANMELDE_URL[quelle], wait_until="domcontentloaded", timeout=45000)
        except Exception as e:
            print("Anmeldeseite:", e, flush=True)
        return {"ok": True}

    def _neue_seite(self, p):
        # Fenster wie „Mit Google anmelden“ öffnen sich als neue Seite – die zeigen wir dann an
        self.page = p
        p.on("request", self._netz)
        p.on("close", lambda *_: self._zurueck_zur_ersten())

    def _zurueck_zur_ersten(self):
        try:
            offen = [x for x in self.ctx.pages if not x.is_closed()]
            if offen:
                self.page = offen[0]
        except Exception:
            pass

    def _bild(self):
        if not self.page:
            return None
        self.zuletzt = time.time()
        try:
            return self.page.screenshot(type="jpeg", quality=60, timeout=10000)
        except Exception:
            self._zurueck_zur_ersten()
            return self.page.screenshot(type="jpeg", quality=60, timeout=10000)

    def _aktion(self, b):
        if not self.page:
            raise RuntimeError("Kein Anmeldefenster offen")
        self.zuletzt = time.time()
        art = b.get("art")
        p = self.page
        if art == "tippen":
            x, y = float(b.get("x", 0)) * BREITE, float(b.get("y", 0)) * HOEHE
            try:
                p.touchscreen.tap(x, y)
            except Exception:
                p.mouse.click(x, y)
        elif art == "text":
            p.keyboard.type(str(b.get("text", ""))[:500], delay=25)
        elif art == "taste":
            t = str(b.get("taste", ""))
            if t in ("Enter", "Backspace", "Tab", "Escape", "ArrowDown", "ArrowUp"):
                p.keyboard.press(t)
        elif art == "scroll":
            p.mouse.wheel(0, max(-2000, min(2000, float(b.get("dy", 0)))))
        elif art == "zurueck":
            p.go_back(timeout=15000)
        elif art == "neu":
            p.reload(timeout=30000)
        return {"ok": True}

    def _status(self):
        if not self.ctx:
            return {"offen": False}
        name = ANMELDE_COOKIE.get(self.quelle)
        fertig = False
        if name:
            fertig = any(c["name"] == name and c.get("value") for c in self.ctx.cookies())
        try:
            url = urllib.parse.urlparse(self.page.url).netloc
        except Exception:
            url = ""
        return {"offen": True, "quelle": self.quelle, "host": url, "fertig": fertig, "auto": bool(name)}

    def _fertig(self):
        if not self.ctx:
            raise RuntimeError("Kein Anmeldefenster offen")
        quelle = self.quelle
        zustand = self.ctx.storage_state()
        name = ""
        if quelle == "makerworld":
            t = next((c["value"] for c in zustand["cookies"] if c["name"] == "token"), "")
            name = mw_name(t)[0] if t else ""
        os.makedirs(SITZUNGEN, exist_ok=True)
        json_schreiben(sitzung_pfad(quelle), {"zustand": zustand, "name": name or "angemeldet", "seit": int(time.time()),
                                              "geprueft": int(time.time()), "gueltig": True}, geheim=True)
        self._schliessen()
        ZWISCHEN.clear()
        print(f"Anmeldung {quelle} gespeichert", flush=True)
        return sitzung_info(quelle)

    def _abbrechen(self):
        self._schliessen()
        return {"ok": True}

    start = lambda self, q, url=None: self.rufen(self._start, q, url, timeout=90)
    bild = lambda self: self.rufen(self._bild, timeout=30)
    aktion = lambda self, b: self.rufen(self._aktion, b, timeout=45)
    status = lambda self: self.rufen(self._status, timeout=20)
    fertig = lambda self: self.rufen(self._fertig, timeout=40)
    abbrechen = lambda self: self.rufen(self._abbrechen, timeout=20)


BROWSER = None


def anmeldebrowser():
    global BROWSER
    if BROWSER is None:
        BROWSER = Anmeldebrowser()
    return BROWSER


HOST_QUELLE = (("printables.com", "printables"), ("makerworld.com", "makerworld"), ("bambulab.com", "makerworld"),
               ("thingiverse.com", "thingiverse"), ("cults3d.com", "cults"), ("thangs.com", "thangs"))


def sitzung_empfangen(b):
    """Vom Kurzbefehl „An Fundwerk senden“: Cookies und Seitenspeicher der Seite, auf der man in Safari angemeldet ist."""
    url = str(b.get("url", ""))
    host = (urllib.parse.urlparse(url).hostname or "").lower()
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
    return {"ok": True, "quelle": quelle, "text": f"{PLATTFORMEN[quelle]['name']}: angemeldet" + (f" als {name}" if name else "")}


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
            konto = "Schlüssel hinterlegt" if (e.get("thingiverse") or {}).get("token") else "Schlüssel fehlt"
        elif k == "cults":
            c = e.get("cults") or {}
            konto = c["user"] if c.get("key") and c.get("user") else "Konto fehlt"
        elif k == "makerworld":
            konto = "Token hinterlegt" if (e.get("makerworld") or {}).get("token") else "ohne Anmeldung"
        else:
            konto = "ohne Anmeldung"
        status[k] = dict(p, aktiv=e["aktiv"].get(k, True), konto=konto, zustand=ZUSTAND.get(k), sitzung=sitzung_info(k))
    eigene = [dict(x, qid=f"eigen{i}", zustand=ZUSTAND.get(f"eigen{i}")) for i, x in enumerate(e["eigene"])]
    return {"plattformen": status, "eigene": eigene, "modelbrowser": MODELBROWSER, "browser_bereit": browser_bereit()}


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
                            "url": url, "art": "drive" if drive_ordner_id(url) else ("rss" if x.get("art") == "rss" else "link"),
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
            if p == "/api/anmelden/bild":
                b = anmeldebrowser().bild()
                if not b:
                    return self.senden(404, "kein Fenster", "text/plain; charset=utf-8")
                return self.senden(200, b, "image/jpeg")
            if p == "/api/anmelden/status":
                return self.senden(200, anmeldebrowser().status() if BROWSER else {"offen": False})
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
            if p == "/api/anmelden/start":
                q = str(b.get("quelle", ""))
                if q not in ANMELDE_URL:
                    return self.senden(400, {"ok": False, "text": "Unbekannte Plattform"})
                try:
                    return self.senden(200, anmeldebrowser().start(q))
                except ImportError:
                    return self.senden(503, {"ok": False, "text": "Der Anmelde-Browser wird auf dem NUC noch eingerichtet – in ein paar Minuten nochmal versuchen"})
            if p == "/api/sitzung_empfangen":
                try:
                    return self.senden(200, sitzung_empfangen(b))
                except ValueError as e:
                    return self.senden(200, {"ok": False, "text": str(e)})
            if p == "/api/anmelden/aktion":
                return self.senden(200, anmeldebrowser().aktion(b))
            if p == "/api/anmelden/fertig":
                return self.senden(200, anmeldebrowser().fertig())
            if p == "/api/anmelden/abbrechen":
                return self.senden(200, anmeldebrowser().abbrechen() if BROWSER else {"ok": True})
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
