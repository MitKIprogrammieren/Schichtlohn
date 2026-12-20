"""Kamera von selbst einmessen: die gedruckten Teile im Kamerabild suchen und die Kameralage daraus ausrechnen.

Die Druckdatei sagt, wo welches Teil steht. Für jedes Teil (bzw. jede Insel auf der Platte) wird seine Form im Bild dorthin
geschoben, wo sie sich am deutlichsten von der Platte abhebt; aus den Verschiebungen folgt die Kamera. Das läuft in mehreren
Runden mit immer kleinerem Suchbereich. Der Druckkopf wird vorher aus vielen Bildern herausgerechnet.

Kameramodell wie in der App (l3Bildpunkt): p = [x, y, z, gier, neigung, rollen, brennweite, wölbung], Düsenebene z = 0.
"""
import math
import threading
import time

import cv2
import numpy as np

VORGABE = {"h2": [-38.4, 3.4, 37.1, .659, .296, -.053, .627, -.1], "x1": [-31, 34, 21, 1.04, .18, 0, .66, -.1]}
# so weit weicht die Kamera etwa von der Vorgabe ab (mm, Bogenmaß, Bildbreiten); beim X1 ist die Vorgabe ungenauer
SPIEL = {True: np.array([10, 10, 8, .05, .05, .04, .02]), False: np.array([20, 20, 15, .12, .1, .08, .04])}
BREITE = 960        # Arbeitsbreite in Pixeln
RASTER = 0.5        # mm je Pixel beim Lesen der Schichten
BILDER, DAUER = 45, 60  # so viele Bilder in so vielen Sekunden
STUFEN_MM = (14, 45, 100)  # Grenzen der Abschnitte bei hohen Teilen
MIN_HOEHE = 0.5     # mm; darunter sind die Teile im Bild kaum zu sehen


def vorgabe(modell):
    return list(VORGABE["h2" if (modell or "").startswith(("h2", "x2")) else "x1"])


def bildpunkte(p, w, asp):
    """Punkte (n×3, mm) → Bildstellen (n×2, 0…1) und ob sie vor der Kamera liegen"""
    cy, sy, cp, sp, cr, sr = math.cos(p[3]), math.sin(p[3]), math.cos(p[4]), math.sin(p[4]), math.cos(p[5]), math.sin(p[5])
    v, r, u = np.array([cy * cp, sy * cp, -sp]), np.array([sy, -cy, 0]), np.array([-cy * sp, -sy * sp, -cp])
    e = (np.asarray(w, float) - np.asarray(p[:3], float)) @ np.array([r * cr + u * sr, u * cr - r * sr, v]).T
    q = np.maximum(np.hypot(e[:, 0], e[:, 1]), 1e-9)
    t = np.arctan2(q, e[:, 2])
    tt = np.minimum(1.45, t)
    s = p[6] * tt * (1 + p[7] * tt * tt) / q
    return np.stack([.5 + e[:, 0] * s, .5 + e[:, 1] * s * asp], 1), t < 1.45


# ---- Bilder
def ruhebild(bilder):
    """Aus vielen Bildern das, was stillsteht: je Bildpunkt die Mitte der dichtesten Hälfte der Werte (der Druckkopf fährt durchs Bild)."""
    a = np.stack(bilder)
    n = len(a)
    if n < 4:
        return np.median(a, 0).astype(np.uint8)
    h, aus = n // 2 + 1, np.empty(a.shape[1:], np.uint8)
    for y in range(0, a.shape[1], 60):
        s = a[:, y:y + 60]
        hell = s.sum(3, dtype=np.int32)
        i = np.argsort(hell, 0)
        g = np.take_along_axis(hell, i, 0)
        k = np.argmin(g[h - 1:] - g[:n - h + 1], 0) + h // 2
        j = np.take_along_axis(i, k[None], 0)[0]
        aus[y:y + 60] = np.take_along_axis(s, j[None, :, :, None], 0)[0]
    return aus


def vorbereiten(bild):
    h, w = bild.shape[:2]
    b = cv2.resize(bild, (BREITE, round(BREITE * h / w)), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(cv2.cvtColor(b, cv2.COLOR_BGR2LAB), (0, 0), 2).astype(np.float32)


# ---- Teile aus der Druckdatei
def _flaeche(b, nx, ny, rand):
    """Eine Schicht als Maske. Füllmuster zählt als voll, echte Löcher (von der Außenwand umrandet) bleiben Löcher."""
    m, innen = np.zeros((ny, nx), np.uint8), np.zeros((ny, nx), np.uint8)
    f = 16 / (100 * RASTER)
    pkt = np.stack([np.stack([b["x0"], b["y0"]], 1), np.stack([b["x1"], b["y1"]], 1)], 1).astype(np.float64) * f
    pkt = np.rint(pkt).astype(np.int32)
    ist_innen = (b["art"] & 1).astype(bool)
    for ziel, welche in ((innen, ist_innen), (m, ~ist_innen)):
        if welche.any():
            cv2.polylines(ziel, pkt[welche], False, 1, 2, cv2.LINE_8, 4)
    alles = m | innen
    n, lab, st, _ = cv2.connectedComponentsWithStats((alles == 0).astype(np.uint8), connectivity=4)
    if n > 2:
        rk = cv2.dilate(innen & ~m, np.ones((3, 3), np.uint8))
        rand_innen = np.bincount(lab[(alles == 0) & (rk > 0)], minlength=n)
        rd = cv2.dilate(m, np.ones((3, 3), np.uint8))
        rand_aussen = np.bincount(lab[(alles == 0) & (rd > 0)], minlength=n)
        fuellen = (rand_innen > rand_aussen) | (st[:, 4] < 12)
        fuellen[0] = fuellen[lab[0, 0]] = False
        alles = alles | fuellen[lab].astype(np.uint8)
    return alles


def teile(b, schicht, bett, rand, hoechstens=14):
    """Inseln auf der Platte → ([[(Umrisse in mm, z), …] je Insel], Druckhöhe)"""
    b = b[(b["schicht"] <= schicht) & (b["schicht"] > 0)]
    if not len(b):
        return [], 0.0
    hoehe = float(b["z"][b["schicht"] == b["schicht"].max()].max()) / 100
    nx, ny = int((bett[0] + 2 * rand) / RASTER), int((bett[1] + 2 * rand) / RASTER)
    nummern = np.unique(b["schicht"])
    nummern = nummern[np.unique(np.rint(np.linspace(0, len(nummern) - 1, min(len(nummern), 28))).astype(int))]
    lagen, grund = [], np.zeros((ny, nx), np.uint8)
    for s in nummern:
        x = b[b["schicht"] == s]
        m = _flaeche(x, nx, ny, rand)
        lagen.append((m, float(x["z"].max()) / 100))
        grund |= m
    # nah beieinander liegende Stücke gehören zusammen
    n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(grund, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))))
    out = []
    for i in range(1, n):
        x, y, w, h, _ = st[i]
        flaeche = int(grund[lab == i].sum()) * RASTER ** 2
        mx, my = (x + w / 2) * RASTER - rand, (y + h / 2) * RASTER - rand
        if flaeche < 40 or not (-2 <= mx <= bett[0] + 2 and -2 <= my <= bett[1] + 2):  # Spülstellen und Krümel
            continue
        stuecke = []
        for m, z in lagen:
            a = (m[y:y + h, x:x + w] & (lab[y:y + h, x:x + w] == i)).astype(np.uint8)
            k, _ = cv2.findContours(a, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
            k = [cv2.approxPolyDP(c, .7, True).reshape(-1, 2) for c in k if len(c) > 5]
            k = [(c + (x + .5, y + .5)) * RASTER - rand for c in k if len(c) > 2]
            if k:
                stuecke.append((k, z))
        if stuecke:
            out.append((flaeche, (mx, my), stuecke))
    # bei sehr vielen Teilen eine über die Platte verteilte Auswahl
    out.sort(key=lambda t: -t[0])
    wahl = out[:1]
    rest = out[1:]
    while rest and len(wahl) < hoechstens:
        j = max(range(len(rest)), key=lambda j: min(math.dist(rest[j][1], w[1]) for w in wahl) * rest[j][0] ** .25)
        wahl.append(rest.pop(j))
    return [w[2] for w in wahl], hoehe


def umriss(p, stuecke, hoehe, gr, boden=0.0):
    """Sichtbare Form eines Teils im Bild als Maske → (Maske, x, y) oder None, wenn es nicht ganz im Bild ist"""
    asp, alle = gr[0] / gr[1], []
    for k, z in stuecke:
        for c in k:
            lang = np.vstack([c, c[:1]])
            fein = [lang[:1]]
            for a, e in zip(lang[:-1], lang[1:]):
                q = max(1, int(math.dist(a, e) / 4))
                fein.append(a + (e - a) * (np.arange(1, q + 1) / q)[:, None])
            c = np.vstack(fein)
            o, ok = bildpunkte(p, np.column_stack([c, np.full(len(c), z - hoehe)]), asp)
            if not ok.all():
                return None
            alle.append((o * gr, z, c))
    pk = np.vstack([a[0] for a in alle])
    x0, y0 = np.floor(pk.min(0)).astype(int) - 2
    x1, y1 = np.ceil(pk.max(0)).astype(int) + 3
    if x1 - x0 > 2 * gr[0] or x1 <= 0 or y1 <= 0 or x0 >= gr[0] or y0 >= gr[1]:
        return None
    m = np.zeros((y1 - y0, x1 - x0), np.uint8)
    zs = sorted({a[1] for a in alle})
    for z in zs:
        lage = np.zeros_like(m)
        cv2.fillPoly(lage, [np.rint((a[0] - (x0, y0)) * 16).astype(np.int32) for a in alle if a[1] == z], 1, cv2.LINE_8, 4)
        m |= lage
    for o, z, c in alle:  # Seitenwände bis zur Lage darunter
        i = zs.index(z)
        u, _ = bildpunkte(p, np.column_stack([c, np.full(len(c), (zs[i - 1] if i else boden) - hoehe)]), asp)
        u = u * gr
        for a, e, f, g in zip(o[:-1], o[1:], u[1:], u[:-1]):
            cv2.fillConvexPoly(m, np.rint((np.array([a, e, f, g]) - (x0, y0)) * 16).astype(np.int32), 1, cv2.LINE_8, 4)
    return m, int(x0), int(y0)


def abschnitte(tt, hoechstens=26):
    """Hohe Teile in Abschnitte teilen: unten steht der Fuß vor der Platte, oben der Rest vor dem Innenraum – als eine Fläche wäre beides
    schlecht zu erkennen. Was nur unten zusammenhängt (Rand, gemeinsamer Fuß), zählt oben einzeln. → [(Stücke, Boden in mm, Nummer des Teils)]"""
    out = []
    for n, t in enumerate(tt):
        boden = 0.0
        for von, bis in zip((0, *STUFEN_MM), (*STUFEN_MM, math.inf)):
            s = [x for x in t if von < x[1] <= bis]
            if not s:
                continue
            if boden and s[-1][1] - boden < 3:  # zu niedrig für einen eigenen Abschnitt
                out[-1][0].extend(s)
            else:
                out.append((s, boden, n))
            boden = s[-1][1]
    einzeln = [(i, u, n) for s, u, n in out for i in (_inseln(s) if u else [s])]
    einzeln.sort(key=lambda x: -sum(cv2.contourArea(c.astype(np.float32)) for c in x[0][0][0]))
    return einzeln[:hoechstens]


def _inseln(stuecke):
    """Stücke eines Abschnitts nach Inseln trennen; Krümel fallen weg."""
    alle = np.vstack([c for k, _ in stuecke for c in k])
    u = alle.min(0) - 5
    g = np.ceil((alle.max(0) - u + 5) / RASTER).astype(int)
    m = np.zeros((g[1], g[0]), np.uint8)
    for k, _ in stuecke:
        for c in k:
            cv2.fillPoly(m, [np.rint((c - u) / RASTER).astype(np.int32)], 1)
    n, lab = cv2.connectedComponents(cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))))
    out = []
    for i in range(1, n):
        if int(m[lab == i].sum()) * RASTER ** 2 < 15:
            continue
        s = []
        for k, z in stuecke:
            p = [c for c in k if lab[tuple(np.rint((c[0] - u) / RASTER).astype(int)[::-1])] == i]
            if p:
                s.append((p, z))
        out.append(s)
    return out


# ---- Suchen
def _karte(bild, m, x0, y0, weit, andere):
    """Wie deutlich hebt sich die Form m vom Rand ringsum ab, wenn man sie um dx, dy verschiebt? → Karte (2·weit+1)², Mitte = keine Verschiebung"""
    r = max(4, min(14, int(round(math.sqrt(m.sum()) * .22))))
    s = r + 2
    M = cv2.copyMakeBorder(m, s, s, s, s, cv2.BORDER_CONSTANT)
    # ein Pixel Saum weglassen (Unschärfe), dann der Ring drumherum
    drei = np.ones((3, 3), np.uint8)
    ring = cv2.dilate(M, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))) - cv2.dilate(M, drei)
    kern = cv2.erode(M, drei)
    if kern.sum() < 25:
        kern = M
    H, W = M.shape
    X, Y, h, w = x0 - s - weit, y0 - s - weit, *bild.shape[:2]
    karte = np.zeros((2 * weit + 1, 2 * weit + 1), np.float32)
    ya, xa, yb, xb = max(0, Y), max(0, X), min(h, Y + H + 2 * weit), min(w, X + W + 2 * weit)
    if yb - ya < H or xb - xa < W or not ring.any():
        return karte
    aus = bild[ya:yb, xa:xb]
    frei = (1 - andere[ya:yb, xa:xb]).astype(np.float32)  # Nachbarteile nicht als Platte zählen
    k, g = kern.astype(np.float32), ring.astype(np.float32)

    def corr(a, t):
        return cv2.matchTemplate(a, t, cv2.TM_CCORR)
    nk, ng = float(k.sum()), np.maximum(corr(frei, g), 1)
    zaehler = nenner = 0
    for c in range(3):
        a = np.ascontiguousarray(aus[:, :, c]) - float(aus[:, :, c].mean())
        mk, mg = corr(a, k) / nk, corr(a * frei, g) / ng
        vk, vg = corr(a * a, k) / nk - mk * mk, corr(a * a * frei, g) / ng - mg * mg
        f = .5 if c == 0 else 1.6  # Farbe sagt mehr als Helligkeit (Lichtfleck der Lampe)
        zaehler, nenner = zaehler + f * (mk - mg) ** 2, nenner + f * (np.maximum(vk, 0) + np.maximum(vg, 0))
    q = np.log1p(zaehler / (nenner + 12))
    q[ng < .35 * g.sum()] = 0
    karte[ya - Y:ya - Y + q.shape[0], xa - X:xa - X + q.shape[1]] = q
    return karte


def _masken(p, tt, hoehe, gr):
    """Je Abschnitt (Maske, x, y, Maske aller anderen) oder None"""
    roh = [umriss(p, s, hoehe, gr, boden) for s, boden, _ in tt]
    summe = np.zeros((int(gr[1]), int(gr[0])), np.uint8)
    for r in roh:
        if r:
            _kleben(summe, r, 1)
    out = []
    for r in roh:
        if r:
            a = summe.copy()
            _kleben(a, r, -1)
            r = (*r, (a > 0).astype(np.uint8))
        out.append(r)
    return out


def _kleben(ziel, r, f):
    m, x, y = r[:3]
    h, w = ziel.shape
    a, b, c, d = max(0, y), min(h, y + m.shape[0]), max(0, x), min(w, x + m.shape[1])
    if b > a and d > c:
        st = m[a - y:b - y, c - x:d - x]
        ziel[a:b, c:d] = ziel[a:b, c:d] + st if f > 0 else ziel[a:b, c:d] - st


def _bildpunkte_viele(P, w, asp):
    """bildpunkte für viele Kameras auf einmal: P (k×8), w (n×3) → k×n×2"""
    cy, sy, cp, sp, cr, sr = (f(P[:, i])[:, None] for i in (3, 4, 5) for f in (np.cos, np.sin))
    n = np.zeros_like(cy)
    v, r, u = np.hstack([cy * cp, sy * cp, -sp]), np.hstack([sy, -cy, n]), np.hstack([-cy * sp, -sy * sp, -cp])
    R = np.stack([r * cr + u * sr, u * cr - r * sr, v], 1)
    e = np.einsum("kij,knj->kni", R, w[None] - P[:, None, :3])
    q = np.maximum(np.hypot(e[:, :, 0], e[:, :, 1]), 1e-9)
    t = np.minimum(1.45, np.arctan2(q, e[:, :, 2]))
    s = P[:, 6:7] * t * (1 + P[:, 7:8] * t * t) / q
    return np.stack([.5 + e[:, :, 0] * s, .5 + e[:, :, 1] * s * asp], 2)


# Suchweite in Pixeln, Streuung der Versuche (Anteil des Spielraums), Glättung der Karte
STUFEN = ((56, 1.0, 2.5), (36, .6, 2.0), (20, .35, 1.2), (12, .2, .8), (8, .12, 0), (6, .08, 0))
KAPPE = 1.2  # darüber zählt ein einzelnes Teil nur noch wenig mehr – alle Teile zusammen müssen passen


def suchen(bild, b, schicht, bett, rand, start, modell="h2", versuche=5000):
    """Kamera aus einem Standbild bestimmen. start = Liste möglicher Anfangslagen → {"p", "gefunden", "teile", "guete"} oder {"grund"}"""
    tt, hoehe = teile(b, schicht, bett, rand)
    if not tt or hoehe < MIN_HOEHE:
        return {"grund": "Es ist noch zu wenig gedruckt. Bitte in ein paar Schichten noch einmal versuchen."}
    zahl, tt = len(tt), abschnitte(tt)
    lab = vorbereiten(bild)
    gr = np.array([lab.shape[1], lab.shape[0]], float)
    asp, best, zufall = gr[0] / gr[1], None, np.random.default_rng(1)
    spiel = SPIEL[(modell or "").startswith(("h2", "x2"))]
    # Passpunkte je Teil: Mitte zwischen Fuß und Oberkante
    mitte = np.array([np.append((np.vstack(t[0][0]).mean(0) + np.vstack(t[-1][0]).mean(0)) / 2, (u + t[-1][1]) / 2 - hoehe) for t, u, _ in tt])
    gew = np.array([1.0 if u == 0 else .5 for _, u, _ in tt])  # der Fuß steht sicher vor der Platte, oben stört der Innenraum
    for basis in start:
        basis = np.array(basis, float)
        p = basis.copy()
        for weit, streu, glatt in STUFEN:
            mk = _masken(p, tt, hoehe, gr)
            karten = [_karte(lab, *r[:3], weit, r[3]) if r else None for r in mk]
            if glatt:
                karten = [k if k is None else cv2.GaussianBlur(k, (0, 0), glatt) for k in karten]
            da = [i for i, k in enumerate(karten) if k is not None]
            if not da:
                break
            # bei der Feinsuche zählt die genaue Spitze, sonst bliebe bei kräftigen Farben ein flacher Gipfel
            karten = [k if k is None else np.where(k > KAPPE, KAPPE + (k - KAPPE) * (.2 if weit > 12 else .7), k).astype(np.float32) for k in karten]
            o0 = _bildpunkte_viele(p[None], mitte[da], asp)[0] * gr

            def wert(P):
                d = (_bildpunkte_viele(P, mitte[da], asp) * gr - o0 + weit).astype(np.float32)
                s = sum(gew[i] * cv2.remap(karten[i], d[:, j, 0:1], d[:, j, 1:2], cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)[:, 0] for j, i in enumerate(da))
                return s / gew[da].sum() - .02 * (((P[:, :7] - basis[:7]) / spiel) ** 2).sum(1)
            mu, sig = p[:7].copy(), spiel * streu
            for runde in range(7):
                P = np.tile(p, (versuche, 1))
                P[1:, :7] = mu + zufall.standard_normal((versuche - 1, 7)) * sig
                P[0, :7] = mu
                w = wert(P)
                oben = P[np.argsort(-w)[:versuche // 25], :7]
                mu, sig = oben.mean(0), oben.std(0) * 1.1 + spiel * 1e-4
            p[:7] = mu
        g = []
        for r in _masken(p, tt, hoehe, gr):
            g.append(float(_karte(lab, *r[:3], 0, r[3])[0, 0]) if r else 0.0)
        if best is None or gew @ g > gew @ best[1]:
            best = (p, g)
    p, g = best
    # Grenzwerte aus Versuchen mit echten Kamerabildern: darunter lag die gefundene Stelle oft daneben
    gefunden = sum(x >= .35 for x in g)
    sicher = float(np.median(g)) >= (1.2 if len(g) == 1 else .75 if len(g) < 4 else .6) and gefunden >= .7 * len(g)
    return {"p": [round(float(v), 6) for v in p], "sicher": sicher, "teile": len(g), "gefunden": gefunden, "guete": [round(x, 2) for x in g], "hoehe": hoehe}


# ---- Ablauf im Hintergrund
_LOCK = threading.Lock()


def stand(dr):
    """Für die App: {"prozent"} solange es läuft, danach {"ok", "text", "t"} – oder None"""
    e = getattr(dr, "einmessen", None)
    return {k: v for k, v in e.items() if not k.startswith("_")} if e else None


def nachmessen_faellig(dr, bahnen, schicht):
    """Früh im Druck gemessen, passt es oben an hohen Teilen noch nicht ganz: im selben Druck noch einmal, wenn er deutlich höher ist."""
    m = getattr(dr, "einmess_bei", None)
    if not m or not schicht or m[0] is not dr.auftrag or (stand(dr) or {}).get("prozent") is not None:
        return False
    h = bahnen["z"][bahnen["schicht"] == schicht]
    return len(h) > 0 and float(h.max()) / 100 >= max(2 * m[1], m[1] + 10)


def starten(dr, kam, modell, bahnen, bett, rand, start, laeuft, merken, log=print, dauer=DAUER, anzahl=BILDER, nach=False):
    """Bilder sammeln, einmessen, bei sicherem Ergebnis merken(p) → False, wenn es schon läuft.
    bahnen() liefert die Druckbahnen, laeuft() die aktuelle Schicht oder 0, wenn der Drucker gerade nicht druckt."""
    with _LOCK:
        if (stand(dr) or {}).get("prozent") is not None:
            return False
        dr.einmessen = {"prozent": 0, "nach": nach}
    auftrag = dr.auftrag

    def lauf():
        bilder, zuletzt, t0 = [], 0.0, time.time()
        while time.time() - t0 < dauer + 25 and len(bilder) < anzahl:
            if not laeuft() or dr.auftrag is not auftrag:
                return False, "Der Drucker hat angehalten. Bitte noch einmal starten, wenn er wieder druckt."
            roh, t = kam.naechstes(zuletzt, 5)
            if roh and t > zuletzt:
                zuletzt = t
                b = cv2.imdecode(np.frombuffer(roh, np.uint8), cv2.IMREAD_COLOR)
                if b is not None:
                    b = cv2.resize(b, (BREITE, round(BREITE * b.shape[0] / b.shape[1])), interpolation=cv2.INTER_AREA)
                    if not bilder or b.shape == bilder[0].shape:
                        bilder.append(b)
                        dr.einmessen = {"prozent": min(95, round(95 * len(bilder) / anzahl)), "nach": nach}
            time.sleep(max(0.0, t0 + dauer * len(bilder) / anzahl - time.time()) if bilder else 0.2)
        if len(bilder) < min(8, anzahl):
            return False, "Es kam kein Kamerabild vom Drucker."
        schicht = laeuft()
        if not schicht:
            return False, "Der Drucker hat angehalten. Bitte noch einmal starten, wenn er wieder druckt."
        e = suchen(ruhebild(bilder), bahnen(), schicht, bett, rand, start, modell)
        log(f"Kamera einmessen {modell}: {e}")
        if e.get("grund"):
            return False, e["grund"]
        if e["sicher"] or nach:
            dr.einmess_bei = (auftrag, e["hoehe"])
        if not e["sicher"]:
            return False, "Die Teile waren im Bild nicht sicher zu erkennen. Es wurde nichts geändert. Versuch es in ein paar Minuten noch einmal."
        merken(e["p"])
        if nach:
            return True, "Nachgemessen: Jetzt passt es auch weiter oben."
        if e["teile"] == 1:
            return True, "Fertig. Es liegt nur ein Teil auf der Platte, genau dort passt es. Mit mehreren verteilten Teilen wird es überall genau."
        return True, f"Fertig und gespeichert: {e['gefunden']} von {e['teile']} Stellen erkannt." + ("" if (modell or "").startswith(("h2", "x2")) else " Bitte kurz prüfen, ob der Umriss auf den Teilen sitzt.")

    def rahmen():
        try:
            ok, text = lauf()
        except Exception as e:
            ok, text = False, "Das hat nicht geklappt. Bitte noch einmal versuchen."
            log(f"Kamera einmessen: {type(e).__name__}: {e}")
        if nach and not ok:
            text = ""  # die bisherige Einmessung gilt weiter
        dr.einmessen = {"ok": ok, "text": text, "t": round(time.time(), 1)}
    threading.Thread(target=rahmen, daemon=True, name="einmessen").start()
    return True
