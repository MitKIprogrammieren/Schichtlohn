# Formwerk Werkstatt – Server. Rechnet mit Blender (bpy) und dem Teilwerk-Kern.
# Eine Sitzung = ein Projekt; jeder Schritt wird als .blend gesichert (Rückgängig).
import os, sys, json, time, uuid, shutil, zipfile, io, re, traceback, math
import xml.etree.ElementTree as ET
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import threading, queue
AUFTRAEGE = queue.Queue()   # Blender läuft nur im Hauptfaden

def im_hauptfaden(fn):
    fertig = threading.Event(); box = {}
    def lauf():
        try:
            fn()
        except BaseException as x:
            box['x'] = x
        finally:
            fertig.set()
    AUFTRAEGE.put(lauf); fertig.wait()
    if 'x' in box:
        raise box['x']
from urllib.parse import urlparse, parse_qs
import numpy as np

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import bpy, bmesh
from mathutils import Vector, Matrix
import teilwerk as tw
from teilwerk import kurven as kv

PORT = int(os.environ.get("PORT", "8104"))
DATEN = os.environ.get("WERKSTATT_DATEN", os.path.join(HIER, "daten"))
STATIC = os.path.join(HIER, "static")
MAX_SITZUNGEN = 8
os.makedirs(os.path.join(DATEN, "sitzungen"), exist_ok=True)

tw.register()
GELADEN = {"sid": None}


# ------------------------------------------------------------ Hilfen

def e():
    return bpy.context.scene.teilwerk

def neue_szene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if not hasattr(bpy.context.scene, "teilwerk"):
        tw.register()
    e().mm_pro_einheit = 1.0

def teile():
    return sorted([o for o in bpy.context.scene.objects if o.type == 'MESH' and "ws_nr" in o], key=lambda o: o["ws_nr"])

def teil(nr):
    for o in teile():
        if o["ws_nr"] == int(nr):
            return o
    raise Fehler("Teil nicht gefunden – Seite neu laden.")

class Fehler(Exception):
    pass

def sdir(sid):
    if not re.fullmatch(r"[0-9a-f]{12}", sid or ""):
        raise Fehler("Unbekannte Sitzung.")
    return os.path.join(DATEN, "sitzungen", sid)

def meta_lesen(sid):
    with open(os.path.join(sdir(sid), "meta.json")) as f:
        return json.load(f)

def meta_schreiben(sid, m):
    with open(os.path.join(sdir(sid), "meta.json"), "w") as f:
        json.dump(m, f)

def schritte(sid):
    return sorted(f for f in os.listdir(sdir(sid)) if f.startswith("schritt_") and f.endswith(".blend"))

def sichern(sid):
    aufraeumen()
    n = len(schritte(sid))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(sdir(sid), f"schritt_{n:03d}.blend"), compress=True, copy=True)
    # höchstens 15 Schritte zurück
    alle = schritte(sid)
    for f in alle[:-15]:
        os.remove(os.path.join(sdir(sid), f))

def laden_sitzung(sid):
    if GELADEN["sid"] == sid:
        return
    s = schritte(sid)
    if not s:
        raise Fehler("Sitzung ist leer.")
    bpy.ops.wm.open_mainfile(filepath=os.path.join(sdir(sid), s[-1]))
    if not hasattr(bpy.context.scene, "teilwerk"):
        tw.register()
    e().mm_pro_einheit = 1.0
    GELADEN["sid"] = sid

def aufraeumen():
    """Hilfsobjekte und Sicherungen weg (Rückgängig läuft über die Schritte)."""
    for o in list(bpy.data.objects):
        if o.type == 'MESH' and "ws_nr" in o and "_vor_" not in o.name and not o.hide_get():
            continue
        bpy.data.objects.remove(o, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.curves):
        for d in list(coll):
            if d.users == 0:
                coll.remove(d)

def nummerieren(vorher, geaendert, praefix="Teil"):
    """Neue Teile bekommen Nummer + Name, geänderte eine neue Version."""
    nr = max([o["ws_nr"] for o in teile()] + [0])
    for o in list(bpy.context.scene.objects):
        if o.type != 'MESH' or o.name.startswith("TW_") or "_vor_" in o.name or o.hide_get():
            continue
        if o not in vorher:
            nr += 1
            o["ws_nr"] = nr; o["ws_v"] = 1
            o.name = f"{praefix} {nr}"
    for o in geaendert:
        if o and o.name in bpy.data.objects:
            o["ws_v"] = int(o.get("ws_v", 1)) + 1

def offen(o):
    return kv.offen(o)

def stand(sid, meldung=None):
    m = meta_lesen(sid)
    obs = teile()
    lo = np.array([1e9] * 3); hi = -lo
    infos = []
    for o in obs:
        v = np.array([o.matrix_world @ Vector(c) for c in o.bound_box])
        lo = np.minimum(lo, v.min(0)); hi = np.maximum(hi, v.max(0))
    ges = (hi - lo).tolist() if obs else [0, 0, 0]
    mitte = ((hi + lo) / 2) if obs else np.zeros(3)
    cache = m.setdefault("dicht", {})
    for o in obs:
        key = f'{o["ws_nr"]}_{o.get("ws_v", 1)}'
        if key not in cache:
            cache[key] = offen(o) == 0
        n = o.get("tw_n")
        if n is None:
            c = np.array([o.matrix_world @ Vector(c) for c in o.bound_box]).mean(0)
            d = c - mitte
            n = (d / (np.linalg.norm(d) + 1e-9)).tolist() if np.linalg.norm(d) > 1 else [0, 0, 0]
        infos.append({
            "nr": int(o["ws_nr"]), "name": o.name, "version": int(o.get("ws_v", 1)),
            "dreiecke": sum(len(p.vertices) - 2 for p in o.data.polygons),
            "mm": [round(x, 1) for x in o.dimensions], "gesamt_mm": [round(x, 1) for x in ges],
            "dicht": cache[key], "richtung": [float(x) for x in n],
        })
    m["version"] = m.get("version", 0)
    meta_schreiben(sid, m)
    out = {"sid": sid, "name": m.get("name", ""), "teile": infos, "version": m["version"],
           "schritte": len(schritte(sid))}
    if meldung:
        out["meldung"] = meldung
    return out


# ------------------------------------------------------------ Laden

def lies_3mf(pfad):
    """3MF (auch Bambu/Orca): Objekte mit Bemalung (paint_color -> Filament)."""
    z = zipfile.ZipFile(pfad)
    ns = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
    P = "{http://schemas.microsoft.com/3dmanufacturing/2013/01/production}path"
    modelle = {}
    for n in z.namelist():
        if n.lower().endswith(".model"):
            modelle["/" + n.lstrip("/")] = ET.fromstring(z.read(n))

    def mat(s):
        if not s:
            return np.eye(4)
        a = [float(x) for x in s.split()]
        M = np.eye(4)
        M[:3, :3] = np.array(a[:9]).reshape(4, 3)[:3].T if False else np.array([[a[0], a[3], a[6]], [a[1], a[4], a[7]], [a[2], a[5], a[8]]])
        M[:3, 3] = a[9:12]
        return M

    def code_zu_fil(c):
        if not c:
            return 1
        c = c.upper()
        if c == "4": return 1
        if c == "8": return 2
        if len(c) == 2 and c[1] == "C":
            return int(c[0], 16) + 3
        # unterteiltes Dreieck: häufigsten Zustand nehmen
        teile_ = re.findall(r"[0-9A-F]C|8|4", c)
        if teile_:
            from collections import Counter
            return code_zu_fil(Counter(teile_).most_common(1)[0][0])
        return 1

    objekte = {}  # (datei, id) -> element
    for datei, root in modelle.items():
        for ob in root.iter("{%s}object" % ns["m"]):
            objekte[(datei, ob.get("id"))] = ob

    def netz(datei, oid, M, tiefe=0):
        ob = objekte.get((datei, oid))
        if ob is None or tiefe > 8:
            return []
        out = []
        me = ob.find("m:mesh", ns)
        if me is not None:
            vs = np.array([[float(v.get("x")), float(v.get("y")), float(v.get("z"))] for v in me.find("m:vertices", ns)])
            tri = me.find("m:triangles", ns)
            ts = np.array([[int(t.get("v1")), int(t.get("v2")), int(t.get("v3"))] for t in tri])
            fil = [code_zu_fil(t.get("paint_color") or t.get("{http://schemas.slic3r.org/3mf/2017/06}mmu_segmentation") or t.get("mmu_segmentation")) for t in tri]
            vs = vs @ M[:3, :3].T + M[:3, 3]
            out.append((vs, ts, np.array(fil)))
        comps = ob.find("m:components", ns)
        if comps is not None:
            for c in comps:
                d = next((v for k, v in c.attrib.items() if k.endswith("}path")), None) or datei
                out += netz("/" + d.lstrip("/"), c.get("objectid"), M @ mat(c.get("transform")), tiefe + 1)
        return out

    haupt = modelle.get("/3D/3dmodel.model") or list(modelle.values())[0]
    hauptdatei = [k for k, v in modelle.items() if v is haupt][0]
    ergebnis = []
    build = haupt.find("m:build", ns)
    for i, it in enumerate(build if build is not None else [], 1):
        teile_ = netz(hauptdatei, it.get("objectid"), mat(it.get("transform")))
        if not teile_:
            continue
        name = objekte.get((hauptdatei, it.get("objectid"))).get("name") or f"Objekt {i}"
        V = []; T = []; F = []; off = 0
        for vs, ts, fil in teile_:
            V.append(vs); T.append(ts + off); F.append(fil); off += len(vs)
        ergebnis.append((name, np.vstack(V), np.vstack(T), np.concatenate(F)))
    return ergebnis

def objekt_aus_arrays(name, V, T, F=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(V.tolist(), [], T.tolist())
    if F is not None and len(F):
        n = int(F.max())
        for k in range(1, n + 1):
            mat = bpy.data.materials.get(f"Filament {k}") or bpy.data.materials.new(f"Filament {k}")
            me.materials.append(mat)
        me.polygons.foreach_set("material_index", (F - 1).astype(np.int32))
    me.update()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob

def modell_laden(pfad, name):
    ext = os.path.splitext(pfad)[1].lower()
    vorher = set(bpy.data.objects)
    meldung = None
    if ext == ".3mf":
        for nm, V, T, F in lies_3mf(pfad):
            objekt_aus_arrays(nm, V, T, F)
    elif ext == ".stl": bpy.ops.wm.stl_import(filepath=pfad)
    elif ext == ".obj": bpy.ops.wm.obj_import(filepath=pfad)
    elif ext in (".glb", ".gltf"): bpy.ops.import_scene.gltf(filepath=pfad)
    elif ext == ".fbx": bpy.ops.import_scene.fbx(filepath=pfad)
    else:
        raise Fehler("Dieses Format kenne ich nicht. Bitte STL, 3MF, OBJ, GLB oder FBX.")
    neu = [o for o in bpy.data.objects if o not in vorher and o.type == 'MESH']
    if not neu:
        raise Fehler("In der Datei ist kein Modell.")
    # Transformationen übernehmen, Eltern lösen
    for o in neu:
        mw = o.matrix_world.copy(); o.parent = None; o.matrix_world = Matrix.Identity(4)
        o.data.transform(mw)
    for o in [o for o in bpy.data.objects if o not in vorher and o.type != 'MESH']:
        bpy.data.objects.remove(o, do_unlink=True)
    if ext != ".3mf" and len(neu) > 1:
        # ein Modell aus mehreren Netzen -> ein Teil
        bm = bmesh.new()
        mats = []
        for o in neu:
            for m in o.data.materials:
                if m and m not in mats: mats.append(m)
        for o in neu:
            tmp = o.data.copy()
            mapping = [mats.index(m) if m in mats else 0 for m in tmp.materials] or [0]
            for p in tmp.polygons:
                p.material_index = mapping[p.material_index] if p.material_index < len(mapping) else 0
            bm.from_mesh(tmp); bpy.data.meshes.remove(tmp)
        haupt = neu[0]
        bm.to_mesh(haupt.data); bm.free()
        haupt.data.materials.clear()
        for m in mats: haupt.data.materials.append(m)
        for o in neu[1:]:
            bpy.data.objects.remove(o, do_unlink=True)
        neu = [haupt]
    for o in neu:
        kv.verschweissen(o)
    # Größe: KI-Modelle (GLB) haben oft 1 Einheit = 1 m -> auf 10 cm
    lo, hi = gesamt_box()
    groesste = float((hi - lo).max())
    if groesste < 5.0:
        skalieren(100.0 / max(groesste, 1e-9))
        meldung = "Das Modell war sehr klein und ist jetzt 10 cm groß. Unter „Größe“ änderbar."
    # aufs Bett stellen, mittig
    lo, hi = gesamt_box()
    versatz = Vector((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]))
    for o in neu:
        o.data.transform(Matrix.Translation(versatz))
    for i, o in enumerate(neu, 1):
        o["ws_nr"] = i; o["ws_v"] = 1
        o.name = (name if len(neu) == 1 else (o.name or f"Teil {i}"))[:60]
    return meldung

def gesamt_box():
    lo = np.array([1e18] * 3); hi = -lo
    for o in bpy.context.scene.objects:
        if o.type != 'MESH': continue
        v = np.array([o.matrix_world @ Vector(c) for c in o.bound_box])
        lo = np.minimum(lo, v.min(0)); hi = np.maximum(hi, v.max(0))
    return lo, hi

def skalieren(f):
    lo, hi = gesamt_box()
    c = Vector(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]))
    M = Matrix.Translation(c) @ Matrix.Scale(f, 4) @ Matrix.Translation(-c)
    for o in bpy.context.scene.objects:
        if o.type == 'MESH':
            o.data.transform(M)
            if "tw_p" in o:
                o["tw_p"] = list(M @ Vector(o["tw_p"]))


# ------------------------------------------------------------ Werkzeuge

ACHSEN = [np.array([0, 0, 1.0]), np.array([1.0, 0, 0]), np.array([0, 1.0, 0])]
_netz_cache = {}

def arrays(o):
    key = (GELADEN["sid"], o["ws_nr"], o.get("ws_v", 1))
    if key not in _netz_cache:
        _netz_cache.clear()
        _netz_cache[key] = kv.welt_arrays(o)
    return _netz_cache[key]

def ring_normale(achse, kipp):
    n = ACHSEN[int(achse) % 3].copy()
    if kipp:
        ax = kv.rahmen(n)[0]
        n = np.array(Matrix.Rotation(math.radians(float(kipp)), 3, Vector(list(ax))) @ Vector(list(n)))
    return n / np.linalg.norm(n)

def ring_berechnen(d):
    o = teil(d["nr"])
    V, T = arrays(o)
    p = np.array(d["punkt"], float)
    n = ring_normale(d.get("achse", 0), d.get("kipp", 0))
    L = kv.ebenen_schleife(V, T, p, n, p)
    if L is None or len(L) < 3:
        raise Fehler("Hier findet sich kein geschlossener Ring – andere Stelle oder Richtung probieren.")
    c = L.mean(0)
    e1, e2 = kv.rahmen(n)
    x = (L - c) @ e1; y = (L - c) @ e2
    mitte = c + (x.max() + x.min()) / 2 * e1 + (y.max() + y.min()) / 2 * e2
    radius = max(x.max() - x.min(), y.max() - y.min()) / 2
    seite = float(d.get("seite") or 0) or kv.seite_kleiner(V, mitte, n, radius)
    return o, L, n, mitte, seite

def api_ring(sid, d):
    o, L, n, mitte, seite = ring_berechnen(d)
    schritt = max(1, len(L) // 240)
    return {"punkte": L[::schritt].round(3).tolist(), "mitte": mitte.round(3).tolist(),
            "richtung": (n * seite).round(4).tolist(), "seite": seite}

def verbinder_setzen(v):
    v = v or {}
    s = e()
    s.verbinder = {"ZAPFEN": "ZAPFEN", "STIFT": "STIFT", "MAGNET": "MAGNET"}.get(v.get("art"), "KEINER")
    s.position = 'AUTO'
    s.zapfen_d = float(v.get("d", 5)); s.zapfen_l = float(v.get("l", 4))
    s.spiel = float(v.get("spiel", 0.15)); s.wand = 0.8

def api_ring_schneiden(sid, d):
    o, L, n, mitte, seite = ring_berechnen(d)
    n = n * seite
    e1, e2 = kv.rahmen(n)
    x = (L - mitte) @ e1; y = (L - mitte) @ e2
    hx, hy = np.abs(x).max() + 1.0, np.abs(y).max() + 1.0
    bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
    eb = tw.neues_objekt("TW_Schnitt", bm); bm.free()
    M = Matrix((list(e1 * 2 * hx) + [0], list(e2 * 2 * hy) + [0], list(n) + [0], [0, 0, 0, 1])).transposed()
    M.translation = Vector(list(mitte)); eb.matrix_world = M
    s = e(); s.ziel = o; s.schnitt = eb; s.einzeln = True; s.name_teil = "Teil"
    verbinder_setzen(d.get("verbinder"))
    vorher = set(bpy.context.scene.objects)
    r = bpy.ops.teilwerk.teilen()
    if 'FINISHED' not in r:
        raise Fehler("Schnitt hat nicht geklappt – Ring etwas verschieben.")
    alt_max = max([x["ws_nr"] for x in teile() if x in vorher] + [0])
    nummerieren(vorher, [o])
    neu = [x for x in teile() if x["ws_nr"] > alt_max and "_vor_" not in x.name and not x.hide_get()]
    m = e().verbinder
    return ("Geschnitten" + (f", {len(neu)} Stücke" if len(neu) > 1 else "") +
            ({"ZAPFEN": " – Zapfen gesetzt.", "STIFT": " – Löcher für den Stift gebohrt.", "MAGNET": " – Magnettaschen gesetzt."}.get(m, ".")))

def api_linie(sid, d):
    o = teil(d["nr"])
    P = np.array(d["punkte"], float)
    if len(P) < 3:
        raise Fehler("Mindestens 3 Punkte setzen.")
    k = kv.kurve_obj("TW_Kurve", P, {"teilwerk_kurve": "PUNKTE"})
    if d.get("wechseln"):
        V, _ = arrays(o); c, n = kv.ebene_fit(P)
        k["tw_seite"] = -kv.seite_kleiner(V, c, n, float(np.linalg.norm(P - c, axis=1).max()))
    verbinder_setzen(d.get("verbinder"))
    if e().verbinder not in ("ZAPFEN", "KEINER"):
        e().verbinder = "ZAPFEN"
    vorher = set(bpy.context.scene.objects)
    t, msg = kv.schnitt_entlang(bpy.context, o, k, "Teil", verbinder=(e().verbinder == 'ZAPFEN'))
    if t is None:
        raise Fehler(msg)
    nummerieren(vorher, [o])
    return msg

def api_bereich(sid, d):
    o = teil(d["nr"])
    P = np.array(d["punkte"], float)
    if len(P) < 3:
        raise Fehler("Mindestens 3 Punkte setzen.")
    k = kv.kurve_obj("TW_Umriss", P, {"teilwerk_kurve": "BEREICH"})
    e().spiel = float(d.get("spiel", 0.15))
    vorher = set(bpy.context.scene.objects)
    t, msg = kv.bereich_ausschneiden(bpy.context, o, k, float(d.get("tiefe", 2.0)), "Bereich")
    if t is None:
        raise Fehler(msg)
    nummerieren(vorher, [o], "Einsatz")
    return msg

def api_groesse(sid, d):
    cm = float(d.get("cm", 10))
    if not 0.5 <= cm <= 100:
        raise Fehler("Größe zwischen 0,5 und 100 cm.")
    lo, hi = gesamt_box()
    skalieren(cm * 10.0 / float((hi - lo).max()))
    for o in teile():
        o["ws_v"] = int(o.get("ws_v", 1)) + 1
    return f"Längste Seite jetzt {cm:.1f} cm."

def api_verkleinern(sid, d):
    ziel = int(float(d.get("tsd", 300)) * 1000)
    txt = []
    for o in teile():
        n = sum(len(p.vertices) - 2 for p in o.data.polygons)
        if n <= ziel * 1.05:
            continue
        m = o.modifiers.new("TW_Dez", 'DECIMATE'); m.ratio = ziel / n; m.use_collapse_triangulate = True
        dg = bpy.context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        o.modifiers.remove(m); tw._ersetzen(o, me)
        o["ws_v"] = int(o.get("ws_v", 1)) + 1
        txt.append(f"{o.name}: {n:,} → {len(o.data.polygons):,}".replace(",", "."))
    return ("Verkleinert: " + ", ".join(txt)) if txt else "Alle Teile sind schon klein genug."

def api_export(sid, art):
    obs = teile()
    pfad = os.path.join(sdir(sid), "export")
    shutil.rmtree(pfad, ignore_errors=True); os.makedirs(pfad)
    name = re.sub(r"[^\w .-]", "_", meta_lesen(sid).get("name", "Modell")) or "Modell"
    if art == "3mf":
        s = e(); s.export_pfad = os.path.join(pfad, name + ".3mf"); s.ausrichten = True; s.abstand = 5.0; s.platte_b = 320.0
        for o in bpy.context.scene.objects: o.select_set(o in obs)
        bpy.ops.teilwerk.export()
        return s.export_pfad, "application/vnd.ms-package.3dmanufacturing-3dmodel+xml", name + ".3mf"
    zp = os.path.join(pfad, name + "_STL.zip")
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for o in obs:
            for x in bpy.context.scene.objects: x.select_set(x == o)
            bpy.context.view_layer.objects.active = o
            f = os.path.join(pfad, re.sub(r"[^\w .-]", "_", o.name) + ".stl")
            bpy.ops.wm.stl_export(filepath=f, export_selected_objects=True, global_scale=1.0, use_scene_unit=False, apply_modifiers=True)
            z.write(f, os.path.basename(f))
    return zp, "application/zip", name + "_STL.zip"

def teil_binaer(o):
    V, T = arrays(o)
    return (np.array([len(V), len(T)], dtype=np.uint32).tobytes() + V.astype(np.float32).tobytes()
            + T.astype(np.uint32).tobytes())

def alte_sitzungen_weg():
    pfad = os.path.join(DATEN, "sitzungen")
    alle = sorted((os.path.getmtime(os.path.join(pfad, d)), d) for d in os.listdir(pfad))
    for _, d in alle[:-MAX_SITZUNGEN]:
        shutil.rmtree(os.path.join(pfad, d), ignore_errors=True)


# ------------------------------------------------------------ HTTP

AKTIONEN = {"ring/schneiden": api_ring_schneiden, "linie/schneiden": api_linie, "bereich": api_bereich,
            "groesse": api_groesse, "verkleinern": api_verkleinern}

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, f, *a):
        sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), f % a))

    def senden(self, code, body, typ="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store" if typ == "application/json" else "public, max-age=300")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        im_hauptfaden(self._get)

    def do_POST(self):
        im_hauptfaden(self._post)

    def _get(self):
        u = urlparse(self.path); p = u.path
        try:
            if p in ("/", "/index.html"):
                return self.datei("index.html")
            if p.startswith("/vendor/") or p in ("/app.js", "/demo.stl"):
                return self.datei(p.lstrip("/"))
            if p == "/gesund":
                return self.senden(200, "ok", "text/plain")
            m = re.fullmatch(r"/api/([0-9a-f]{12})/(stand|teil/(\d+)|export)", p)
            if m:
                sid = m.group(1); laden_sitzung(sid)
                if m.group(2) == "stand":
                    return self.senden(200, stand(sid))
                if m.group(3):
                    return self.senden(200, teil_binaer(teil(int(m.group(3)))), "application/octet-stream")
                art = parse_qs(u.query).get("art", ["3mf"])[0]
                pfad, typ, name = api_export(sid, art)
                with open(pfad, "rb") as f:
                    body = f.read()
                return self.senden(200, body, typ, {"Content-Disposition": f"attachment; filename*=UTF-8''{__import__('urllib.parse').parse.quote(name)}"})
            self.senden(404, {"fehler": "Nicht gefunden"})
        except Fehler as x:
            self.senden(400, {"fehler": str(x)})
        except Exception as x:
            traceback.print_exc(); self.senden(500, {"fehler": "Interner Fehler: " + str(x)})

    def datei(self, rel):
        pfad = os.path.normpath(os.path.join(STATIC, rel))
        if not pfad.startswith(STATIC) or not os.path.isfile(pfad):
            return self.senden(404, {"fehler": "Nicht gefunden"})
        typ = {"html": "text/html; charset=utf-8", "js": "text/javascript", "stl": "application/octet-stream"}.get(pfad.rsplit(".", 1)[-1], "application/octet-stream")
        with open(pfad, "rb") as f:
            self.senden(200, f.read(), typ)

    def koerper(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _post(self):
        p = urlparse(self.path).path
        try:
            if p == "/api/laden":
                return self.laden()
            m = re.fullmatch(r"/api/([0-9a-f]{12})/(.+)", p)
            if not m:
                return self.senden(404, {"fehler": "Nicht gefunden"})
            sid, was = m.group(1), m.group(2)
            d = json.loads(self.koerper() or b"{}")
            laden_sitzung(sid)
            if was == "ring":
                return self.senden(200, api_ring(sid, d))
            if was == "zurueck":
                s = schritte(sid)
                if len(s) <= 1:
                    return self.senden(200, stand(sid, "Nichts mehr rückgängig zu machen."))
                os.remove(os.path.join(sdir(sid), s[-1])); GELADEN["sid"] = None; laden_sitzung(sid)
                _netz_cache.clear()
                return self.senden(200, stand(sid, "Rückgängig gemacht."))
            fn = AKTIONEN.get(was)
            if not fn:
                return self.senden(404, {"fehler": "Unbekannte Aktion"})
            try:
                msg = fn(sid, d)
            except Exception:
                GELADEN["sid"] = None   # halbfertigen Zustand verwerfen
                raise
            mt = meta_lesen(sid); mt["version"] = mt.get("version", 0) + 1; meta_schreiben(sid, mt)
            sichern(sid)
            return self.senden(200, stand(sid, msg))
        except Fehler as x:
            self.senden(400, {"fehler": str(x)})
        except Exception as x:
            traceback.print_exc(); self.senden(500, {"fehler": "Interner Fehler: " + str(x)})

    def laden(self):
        typ = self.headers.get("Content-Type", "")
        roh = self.koerper()
        mb = re.search(r"boundary=(.+)", typ)
        if not mb:
            raise Fehler("Keine Datei bekommen.")
        grenze = mb.group(1).strip('"').encode()
        dateiname, inhalt = None, None
        for teil_ in roh.split(b"--" + grenze):
            kopf, _, rumpf = teil_.partition(b"\r\n\r\n")
            mn = re.search(rb'filename="([^"]*)"', kopf)
            if mn:
                dateiname = mn.group(1).decode("utf-8", "replace"); inhalt = rumpf[:-2] if rumpf.endswith(b"\r\n") else rumpf
        if not inhalt:
            raise Fehler("Leere Datei.")
        alte_sitzungen_weg()
        sid = uuid.uuid4().hex[:12]
        os.makedirs(sdir(sid))
        ext = os.path.splitext(dateiname)[1].lower()
        pfad = os.path.join(sdir(sid), "original" + ext)
        with open(pfad, "wb") as f:
            f.write(inhalt)
        name = os.path.splitext(os.path.basename(dateiname))[0]
        meta_schreiben(sid, {"name": name, "version": 0, "zeit": time.time()})
        neue_szene(); GELADEN["sid"] = None; _netz_cache.clear()
        try:
            msg = modell_laden(pfad, name)
        except Fehler:
            shutil.rmtree(sdir(sid), ignore_errors=True); raise
        sichern(sid); GELADEN["sid"] = sid
        st = stand(sid, msg)
        dr = sum(t["dreiecke"] for t in st["teile"])
        if dr > 1_200_000 and not msg:
            st["meldung"] = f"Großes Modell ({dr:,} Dreiecke). Unter „Größe“ kannst du es verkleinern, dann geht alles flotter.".replace(",", ".")
        self.senden(200, st)


if __name__ == "__main__":
    print("Werkstatt läuft auf Port", PORT, flush=True)
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H); srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    while True:
        AUFTRAEGE.get()()
