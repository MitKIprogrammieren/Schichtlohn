"""Etikett-Leser: Text und Barcodes von Spulenfotos, Fingerabdruck und Farbe der Spule"""
import base64
import datetime
import hashlib
import io
import json
import os
import queue
import re
import threading
import time
import urllib.parse
import urllib.request
import uuid
from urllib.parse import parse_qs, quote, unquote, urlparse

from kern import *  # noqa: F401,F403
from kern import _db_lock, _hoerer, _hoerer_lock  # noqa: F401


# ---------------------------------------------------------------- Etikett-Leser

_ocr = None
_ocr_lock = threading.Lock()


_ocr_lade_lock = threading.Lock()
_ocr_genau = None


def ocr(genau=False):
    """Lesemodell wählen:
    Standard: PaddleOCR PP-OCRv4 mobil (schnell und genauer als das eingebaute v3).
    LESEMODELL=genau: zusätzlich das große PP-OCRv4-Server-Modell für Ausschnitte (nur für starke Rechner).
    LESEMODELL=standard: nur das eingebaute PP-OCRv3."""
    global _ocr, _ocr_genau
    modus = os.environ.get("LESEMODELL", "auto")
    det = os.path.join(MODELLE, "ocr_det.onnx")
    mobil, gross = os.path.join(MODELLE, "ocr_rec_mobil.onnx"), os.path.join(MODELLE, "ocr_rec.onnx")
    with _ocr_lade_lock:  # jedes Modell nur einmal laden
        from rapidocr_onnxruntime import RapidOCR
        if genau and modus == "genau" and os.path.exists(det) and os.path.exists(gross):
            if _ocr_genau is None:
                _ocr_genau = RapidOCR(det_model_path=det, rec_model_path=gross)
                print("Lesemodell geladen: PP-OCRv4 Server (genau)", flush=True)
            return _ocr_genau
        if _ocr is None:
            if modus != "standard" and os.path.exists(det) and os.path.exists(mobil):
                _ocr = RapidOCR(det_model_path=det, rec_model_path=mobil)
                print("Lesemodell geladen: PP-OCRv4 mobil", flush=True)
            else:
                _ocr = RapidOCR()
                print("Lesemodell geladen: PP-OCRv3 (eingebaut)", flush=True)
        return _ocr


# ---------------------------------------------------------------- Fingerabdruck (Aussehen der Spule)
# MobileNetV2 liefert für jedes Foto 1280 Merkmale (Form, Lochmuster, Etikett-Layout, Farben).
# Ordnet man ein Foto einer Sorte zu, wird der Fingerabdruck gespeichert; spätere Fotos
# werden damit verglichen. Gelernt wird nur aus den eigenen Fotos.

_merkmal = None
_merkmal_lock = threading.Lock()
_vid_cache = {}
_vid_reihe = []


def merkmal_sitzung():
    global _merkmal
    if _merkmal is None:
        if not os.path.exists(MERKMAL_MODELL):
            _merkmal = False
        else:
            import onnxruntime as ort
            _merkmal = ort.InferenceSession(MERKMAL_MODELL, providers=["CPUExecutionProvider"])
    return _merkmal or None


def lesemodell_name():
    m = os.environ.get("LESEMODELL", "auto")
    if m == "standard" or not os.path.exists(os.path.join(MODELLE, "ocr_rec_mobil.onnx")):
        return "PP-OCRv3"
    return "PP-OCRv4 + Server-Modell für Ausschnitte" if m == "genau" and os.path.exists(os.path.join(MODELLE, "ocr_rec.onnx")) else "PP-OCRv4"


def fingerabdruck(img):
    import numpy as np
    from PIL import ImageOps
    sitz = merkmal_sitzung()
    if sitz is None:
        return None
    x = np.asarray(ImageOps.fit(img, (224, 224)), dtype=np.float32) / 255.0
    x = ((x - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]).transpose(2, 0, 1)[None].astype(np.float32)
    with _merkmal_lock:
        v = sitz.run(["464"], {"input": x})[0].reshape(-1)
    n = float(np.linalg.norm(v)) or 1.0
    return (v / n).astype(np.float16)


def vid_merken(v):
    vid = uuid.uuid4().hex[:16]
    _vid_cache[vid] = v
    _vid_reihe.append(vid)
    while len(_vid_reihe) > 300:
        _vid_cache.pop(_vid_reihe.pop(0), None)
    return vid


def aehnliche(v, grenze=0.72, anzahl=6):
    import numpy as np
    with _db_lock:
        rows = db().execute("SELECT uid, vek FROM abdruecke").fetchall()
    if not rows:
        return []
    M = np.stack([np.frombuffer(b, dtype=np.float16) for _, b in rows]).astype(np.float32)
    sc = M @ v.astype(np.float32)
    best = {}
    for (uid, _), x in zip(rows, sc):
        if x >= grenze and x > best.get(uid, 0):
            best[uid] = float(x)
    return [{"uid": u, "score": round(x, 3)} for u, x in sorted(best.items(), key=lambda t: -t[1])[:anzahl]]


def abdruck_speichern(uid, vid):
    v = _vid_cache.get(vid)
    if v is None:
        raise Fehler(404, "Fingerabdruck abgelaufen, bitte Foto neu aufnehmen")
    with _db_lock:
        con = db()
        con.execute("INSERT INTO abdruecke(uid, vek, zeit) VALUES(?,?,?)", (uid, v.tobytes(), time.time()))
        alte = con.execute("SELECT id FROM abdruecke WHERE uid=? ORDER BY zeit DESC LIMIT -1 OFFSET 20", (uid,)).fetchall()
        for (i,) in alte:
            con.execute("DELETE FROM abdruecke WHERE id=?", (i,))
        n = con.execute("SELECT COUNT(*) FROM abdruecke WHERE uid=?", (uid,)).fetchone()[0]
    return {"ok": True, "anzahl": n}

# ---------------------------------------------------------------- Farbe des Filaments
# Kräftige Farben in der Bildmitte zählen am meisten; ein weißes Etikett oder eine weiße Spule
# gleicht das Licht ab. Liefert bis zu drei Vorschläge – die App lässt den richtigen antippen.


def _kmeans(X, w, k=5, it=12):
    import numpy as np
    rng = np.random.default_rng(0)
    k = min(k, len(X))
    C = X[rng.choice(len(X), k, replace=False, p=w / w.sum())]
    for _ in range(it):
        lab = ((X[:, None, :] - C[None]) ** 2).sum(-1).argmin(1)
        for j in range(k):
            m = lab == j
            if m.any():
                C[j] = (X[m] * w[m, None]).sum(0) / w[m].sum()
    return C, lab


def farben(img):
    import numpy as np
    im = img.copy()
    im.thumbnail((200, 200))
    a = np.asarray(im, dtype=np.float32) / 255.0
    h, wd, _ = a.shape

    def satwert(x):
        mx = x.max(2)
        return (mx - x.min(2)) / np.maximum(mx, 1e-6), mx
    sat, mx = satwert(a)
    weiss = (mx > 0.75) & (sat < 0.12)
    if weiss.sum() > h * wd * 0.01:
        ref = a[weiss].mean(0)
        a = np.clip(a * np.clip(ref.mean() / np.maximum(ref, 1e-3), 0.8, 1.25), 0, 1)
        sat, mx = satwert(a)
    yy, xx = np.mgrid[0:h, 0:wd]
    cw = np.exp(-((((yy - h / 2) / h) ** 2 + ((xx - wd / 2) / wd) ** 2) / 0.38 ** 2))
    hex_ = lambda c: "#%02x%02x%02x" % tuple(int(max(0, min(1, v)) * 255) for v in c)
    out = []
    m = (sat > 0.18) & (mx > 0.35)  # auch Pastelltöne (Rosa, Hellblau …)
    if m.sum() >= h * wd * 0.004:
        X, W = a[m], cw[m] * sat[m] ** 1.5 * mx[m] ** 2  # helle, kräftige Farben zählen mehr als Haut und Schatten
        C, lab = _kmeans(X, W + 1e-6)
        sc = sorted(((W[lab == j].sum(), j) for j in range(len(C)) if (lab == j).any()), reverse=True)
        out += [hex_(C[j]) for _, j in sc[:3]]
    # unbunte Kandidaten (Schwarz, Weiß, Grau) aus der Bildmitte
    mitte = a[h // 3:2 * h // 3, wd // 3:2 * wd // 3].reshape(-1, 3)
    s2, _ = satwert(mitte[None])
    grau = mitte[s2[0] < 0.2]
    if len(grau) > 20 and len(out) < 4:
        C, lab = _kmeans(grau, np.ones(len(grau)), k=2)
        j = np.bincount(lab).argmax()
        out.append(hex_(C[j]))
    return out[:4]

# ---------------------------------------------------------------- Bild auswerten


def bild_lesen(daten, ausschnitt=False):
    import numpy as np
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(daten))).convert("RGB")
    if max(img.size) > MAX_SEITE:
        img.thumbnail((MAX_SEITE, MAX_SEITE))
    codes = []
    try:
        import zxingcpp
        for kandidat in (img, ImageOps.autocontrast(img.convert("L"))):
            for r in zxingcpp.read_barcodes(kandidat):
                t = (r.text or "").strip()
                if t and t not in codes:
                    codes.append(t)
            if codes:
                break
    except Exception:
        pass
    zeilen = []
    if OCR_AN:
        def lesen(bild, genau=False):
            t0 = time.time()
            modell = ocr(genau=genau)
            with _ocr_lock:
                res, _ = modell(np.asarray(bild)[:, :, ::-1])
            print(f"Gelesen in {time.time() - t0:.1f} s ({'Ausschnitt' if ausschnitt else 'Foto'}{', genau' if genau else ''}, {bild.size[0]}×{bild.size[1]})", flush=True)
            z = []
            for box, t, p in res or []:
                try:
                    p = float(p)
                except (TypeError, ValueError):
                    p = 0.0
                if p < 0.4 or not str(t).strip():
                    continue
                xs = [pt[0] for pt in box]
                ys = [pt[1] for pt in box]
                z.append({"t": str(t).strip(), "p": round(p, 3),
                          "box": [int(min(xs)), int(min(ys)), int(max(xs) - min(xs)), int(max(ys) - min(ys))]})
            return z
        if ausschnitt and max(img.size) > 1000:
            img.thumbnail((1000, 1000))  # Ausschnitt reicht in 1000 px, das genaue Modell bleibt so schnell
        zeilen = []
        if ausschnitt:
            try:
                zeilen = lesen(img, genau=True)
            except Exception as e:  # z. B. zu wenig Speicher für das genaue Modell
                fehler_log("Genaues Lesen fehlgeschlagen, nehme schnelles:", e)
        if not zeilen:
            zeilen = lesen(img)
        if ausschnitt and len(zeilen) < 4:
            # blasser oder schräger Druck: weitere Versuche mit verstärktem Kontrast und leicht gedreht
            kon = ImageOps.autocontrast(img.convert("L"), cutoff=1).convert("RGB")
            gesehen = {z["t"] for z in zeilen}
            for bild in (kon, kon.rotate(-25, expand=True, fillcolor="white"), kon.rotate(25, expand=True, fillcolor="white"),
                         kon.rotate(90, expand=True), kon.rotate(270, expand=True), kon.rotate(180)):
                for z in lesen(bild):
                    if z["t"] not in gesehen:
                        gesehen.add(z["t"])
                        zeilen.append(z)
                if len(zeilen) >= 4:
                    break
    r = {"text": zeilen, "codes": codes, "w": img.size[0], "h": img.size[1]}
    if not ausschnitt:
        try:
            r["farben"] = farben(img)
        except Exception:
            r["farben"] = []
        try:
            v = fingerabdruck(img)
            if v is not None:
                r["vid"] = vid_merken(v)
                r["aehnlich"] = aehnliche(v)
        except Exception as e:
            fehler_log("Fingerabdruck:", e)
    return r
