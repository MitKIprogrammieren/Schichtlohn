# Teilwerk 0.3 – Modelle für den 3D-Druck teilen, Verbinder setzen, 3MF exportieren
# Eigenes Add-on für Benny (MitKIprogrammieren). Getestet mit Blender 5.2/5.3.

bl_info = {
    "name": "Teilwerk",
    "author": "MitKIprogrammieren",
    "version": (0, 3, 0),
    "blender": (4, 2, 0),
    "location": "3D-Ansicht › Seitenleiste (N) › Teilwerk",
    "description": "Modelle für den 3D-Druck teilen (Ebene, Punkte, Ring), Bereiche ausschneiden, Verbinder setzen, 3MF/STL exportieren",
    "category": "Object",
}

import bpy, bmesh, math, os, zipfile, uuid
import numpy as np
from mathutils import Vector, Matrix
from bpy.props import (FloatProperty, EnumProperty, PointerProperty, BoolProperty,
                       StringProperty, IntProperty)


# ---------------------------------------------------------------- Hilfen

def einst(ctx):
    return ctx.scene.teilwerk

def mm(ctx, wert):
    """mm -> Blender-Einheiten"""
    return wert / einst(ctx).mm_pro_einheit

def welt_mesh(obj):
    """Vertices (Welt) und Dreiecke eines Objekts als numpy."""
    me = obj.data
    me.calc_loop_triangles()
    mw = obj.matrix_world
    v = np.array([mw @ x.co for x in me.vertices], dtype=np.float64)
    t = np.array([lt.vertices[:] for lt in me.loop_triangles], dtype=np.int64)
    mi = np.array([lt.material_index for lt in me.loop_triangles], dtype=np.int64)
    return v, t, mi

def neues_objekt(name, bm, vorlage=None, sammlung=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    ob = bpy.data.objects.new(name, me)
    (sammlung or bpy.context.scene.collection).objects.link(ob)
    if vorlage is not None:
        for m in vorlage.data.materials:
            me.materials.append(m)
    return ob

def _mem(tag):
    if os.environ.get("TW_DEBUG"):
        import resource; print("TW", tag, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024, "MB", flush=True)

def _bool_mod(obj, werkzeug, op, solver, selbst):
    mod = obj.modifiers.new("TW_Bool", 'BOOLEAN')
    mod.operation = op; mod.solver = solver; mod.object = werkzeug
    if solver == 'EXACT':
        mod.use_self = selbst; mod.use_hole_tolerant = selbst
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    obj.modifiers.remove(mod)
    return me

def _ersetzen(obj, me):
    alt = obj.data; obj.data = me
    if alt.users == 0: bpy.data.meshes.remove(alt)

def boolean_lokal(ziel, werkzeug, op, rand_rel=0.15):
    """Boolean nur auf dem Bereich um das Werkzeug: Stück herauslösen, exakt mit
    Selbstschnitt rechnen, wieder einsetzen und verschweißen. Spart viel Speicher."""
    mw_inv = ziel.matrix_world.inverted()
    wb = [mw_inv @ (werkzeug.matrix_world @ Vector(c)) for c in werkzeug.bound_box]
    lo = Vector([min(v[i] for v in wb) for i in range(3)]); hi = Vector([max(v[i] for v in wb) for i in range(3)])
    r = (hi - lo).length * rand_rel + 1e-9
    lo -= Vector((r, r, r)); hi += Vector((r, r, r))
    bm = bmesh.new(); bm.from_mesh(ziel.data)
    drin = lambda co: all(lo[i] <= co[i] <= hi[i] for i in range(3))
    patch_f = [f for f in bm.faces if all(drin(v.co) for v in f.verts)]
    if not patch_f:
        bm.free(); return False
    # Stück als eigenes Objekt
    pbm = bmesh.new()
    vmap = {}
    for f in patch_f:
        vs = []
        for v in f.verts:
            if v not in vmap: vmap[v] = pbm.verts.new(v.co)
            vs.append(vmap[v])
        nf = pbm.faces.new(vs); nf.material_index = f.material_index; nf.smooth = f.smooth
    bmesh.ops.delete(bm, geom=patch_f, context='FACES_ONLY')
    patch = ziel.copy(); patch.data = ziel.data.copy(); patch.name = "TW_Patch"
    for c in ziel.users_collection: c.objects.link(patch)
    pbm.to_mesh(patch.data); pbm.free()
    me = _bool_mod(patch, werkzeug, op, 'EXACT', True)
    ok = len(me.polygons) > 0
    if not ok:
        bpy.data.meshes.remove(me); entfernen(patch)
        bm.free()
        return False
    # Ergebnis zurück in den Körper
    me.transform(Matrix.Identity(4))
    n0 = len(bm.verts)
    bm.from_mesh(me)
    bpy.data.meshes.remove(me); entfernen(patch)
    eps = (hi - lo).length * 1e-6
    rand_v = [v for v in bm.verts if v.is_boundary]
    bmesh.ops.remove_doubles(bm, verts=rand_v, dist=eps)
    bm.to_mesh(ziel.data); bm.free(); ziel.data.update()
    return True

def boolean(ziel, werkzeug, op):
    """Boolean, direkt angewendet. Kleine Netze: exakt, notfalls mit Selbstschnitt.
    Große Netze: nur im Bereich ums Werkzeug (lokal)."""
    _mem("bool vor " + op)
    if False and len(ziel.data.polygons) > 300000:  # lokaler Weg vorerst aus (unzuverlässig)
        sich = ziel.data.copy()
        if boolean_lokal(ziel, werkzeug, op):
            bm = bmesh.new(); bm.from_mesh(ziel.data)
            offen = sum(1 for ed in bm.edges if not ed.is_manifold); bm.free()
            if offen == 0:
                bpy.data.meshes.remove(sich); return True
            print("Teilwerk: lokaler Boolean ließ", offen, "offene Kanten – verworfen")
        _ersetzen(ziel, sich)
    for solver, selbst in (('EXACT', False), ('EXACT', True), ('FLOAT', False)):
        if len(ziel.data.polygons) > 300000 and selbst: continue
        me = _bool_mod(ziel, werkzeug, op, solver, selbst)
        if len(me.polygons) > 0 or op == 'INTERSECT':
            _ersetzen(ziel, me); return True
        bpy.data.meshes.remove(me)
        print("Teilwerk: Boolean", solver, "selbst" if selbst else "", "leer – nächster Versuch")
    return False

def ebenen_rahmen(n):
    n = Vector(n).normalized()
    t = n.cross(Vector((0, 0, 1)) if abs(n.z) < 0.9 else Vector((1, 0, 0))).normalized()
    b = n.cross(t)
    return t, b, n

def halbraum_obj(p, n, groesse, name="TW_Halbraum"):
    """Großer Quader auf der +n-Seite der Ebene (p, n)."""
    t, b, n = ebenen_rahmen(n)
    S = groesse
    bm = bmesh.new()
    ecken = []
    for z in (0.0, S):
        for (u, w) in ((-S, -S), (S, -S), (S, S), (-S, S)):
            ecken.append(bm.verts.new(p + t * u + b * w + n * z))
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    for q in f:
        bm.faces.new([ecken[i] for i in q])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = neues_objekt(name, bm)
    bm.free()
    return ob

def zylinder_obj(p0, achse, radius, laenge, name="TW_Zyl", segmente=48, fase=0.0):
    """Zylinder von p0 entlang achse (Länge laenge). Optional Fase am Ende."""
    achse = Vector(achse).normalized()
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segmente, radius1=radius, radius2=radius,
                          depth=laenge)
    if fase > 0:
        # obere Kante leicht anfasen: oberste Vertices nach innen ziehen
        for v in bm.verts:
            if v.co.z > laenge / 2 - 1e-9:
                v.co.x *= max(0.0, (radius - fase)) / radius
                v.co.y *= max(0.0, (radius - fase)) / radius
    rot = Vector((0, 0, 1)).rotation_difference(achse).to_matrix().to_4x4()
    M = Matrix.Translation(Vector(p0) + achse * (laenge / 2)) @ rot
    bmesh.ops.transform(bm, matrix=M, verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    ob = neues_objekt(name, bm)
    bm.free()
    return ob

def entfernen(ob):
    me = ob.data
    bpy.data.objects.remove(ob, do_unlink=True)
    if me and me.users == 0:
        bpy.data.meshes.remove(me)

def inseln(ob):
    """Liste von Face-Index-Mengen zusammenhängender Teile."""
    bm = bmesh.new(); bm.from_mesh(ob.data); bm.faces.ensure_lookup_table()
    gesehen = set(); out = []
    for f in bm.faces:
        if f.index in gesehen: continue
        stapel = [f]; insel = []
        gesehen.add(f.index)
        while stapel:
            g = stapel.pop(); insel.append(g.index)
            for e in g.edges:
                for h in e.link_faces:
                    if h.index not in gesehen:
                        gesehen.add(h.index); stapel.append(h)
        out.append(insel)
    bm.free()
    return out

def teil_aus_inseln(ob, behalten, name):
    """Neues Objekt mit nur den angegebenen Faces (Rest bleibt in ob)."""
    neu = ob.copy(); neu.data = ob.data.copy(); neu.name = name
    for c in ob.users_collection: c.objects.link(neu)
    for (obj, keep) in ((neu, True), (ob, False)):
        bm = bmesh.new(); bm.from_mesh(obj.data); bm.faces.ensure_lookup_table()
        weg = [f for f in bm.faces if (f.index in behalten) != keep]
        bmesh.ops.delete(bm, geom=weg, context='FACES')
        bm.to_mesh(obj.data); bm.free()
    return neu

def schnittflaechen_2d(ob, p, n, seite):
    """Dreiecke der Schnittfläche eines Teils in Ebenenkoordinaten.
    seite=+1: Teil liegt auf +n-Seite (Kappe zeigt nach -n)."""
    v, t, _ = welt_mesh(ob)
    if len(t) == 0: return None, None
    tri = v[t]
    c = tri.mean(1)
    nn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    l = np.linalg.norm(nn, axis=1); ok = l > 0
    nn[ok] /= l[ok, None]
    P = np.array(p); N = np.array(n)
    d = (c - P) @ N
    eps = max(1e-6, 1e-5 * np.ptp(v, axis=0).max())
    kappe = ok & (np.abs(d) < eps) & ((nn @ N) * (-seite) > 0.99)
    if not kappe.any(): return None, None
    T, B, _ = [np.array(x) for x in ebenen_rahmen(n)]
    q = tri[kappe] - P
    pts = np.stack([q @ T, q @ B], -1)  # (k,3,2)
    return pts, (T, B)

def innenpunkt(tris2d, gitter=70):
    """Punkt mit größtem Abstand zum Rand (grob) + dieser Abstand."""
    # Randkanten: Kanten, die nur einmal vorkommen
    from collections import Counter
    rund = lambda a: tuple(np.round(a, 9))
    kanten = Counter()
    for tr in tris2d:
        for i in range(3):
            a, b = rund(tr[i]), rund(tr[(i + 1) % 3])
            kanten[tuple(sorted((a, b)))] += 1
    rand = np.array([k for k, c in kanten.items() if c == 1])  # (m,2,2)
    if len(rand) == 0: return None, 0.0
    lo = tris2d.reshape(-1, 2).min(0); hi = tris2d.reshape(-1, 2).max(0)

    def bewerte(pts):
        # innen?
        A = tris2d[:, 0]; Bv = tris2d[:, 1]; C = tris2d[:, 2]
        innen = np.zeros(len(pts), bool)
        for s in range(0, len(pts), 512):
            P = pts[s:s + 512, None, :]
            v0 = C - A; v1 = Bv - A; v2 = P - A
            d00 = (v0 * v0).sum(-1); d01 = (v0 * v1).sum(-1); d11 = (v1 * v1).sum(-1)
            d20 = (v2 * v0).sum(-1); d21 = (v2 * v1).sum(-1)
            den = d00 * d11 - d01 * d01; den[den == 0] = 1e-30
            u = (d11 * d20 - d01 * d21) / den; w = (d00 * d21 - d01 * d20) / den
            innen[s:s + 512] = ((u >= 0) & (w >= 0) & (u + w <= 1)).any(1)
        # Abstand zum Rand
        a = rand[:, 0]; b = rand[:, 1]; ab = b - a; L = (ab * ab).sum(-1); L[L == 0] = 1e-30
        dist = np.full(len(pts), np.inf)
        for s in range(0, len(pts), 256):
            P = pts[s:s + 256, None, :]
            tt = np.clip(((P - a) * ab).sum(-1) / L, 0, 1)
            proj = a + tt[..., None] * ab
            dist[s:s + 256] = np.sqrt(((P - proj) ** 2).sum(-1)).min(1)
        dist[~innen] = -1
        return dist

    xs = np.linspace(lo[0], hi[0], gitter); ys = np.linspace(lo[1], hi[1], gitter)
    G = np.stack(np.meshgrid(xs, ys), -1).reshape(-1, 2)
    d = bewerte(G); i = int(d.argmax()); best = G[i]; bd = d[i]
    schritt = (hi - lo) / gitter
    for _ in range(3):
        xs = np.linspace(best[0] - schritt[0], best[0] + schritt[0], 15)
        ys = np.linspace(best[1] - schritt[1], best[1] + schritt[1], 15)
        G = np.stack(np.meshgrid(xs, ys), -1).reshape(-1, 2)
        d = bewerte(G); i = int(d.argmax())
        if d[i] > bd: best, bd = G[i], d[i]
        schritt = schritt / 7
    return best, float(bd)


def querschnitt_schleifen(ob, p, n, versatz):
    """Geschlossene Schnittlinien des Objekts in der Ebene p + n*versatz (Weltkoordinaten)."""
    bm = bmesh.new(); bm.from_mesh(ob.data); bm.transform(ob.matrix_world)
    P = Vector(p) + Vector(n) * versatz
    res = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=P, plane_no=Vector(n))
    kanten = [e for e in res['geom_cut'] if isinstance(e, bmesh.types.BMEdge)]
    nachbar = {}
    for e in kanten:
        a, b = e.verts
        nachbar.setdefault(a, []).append(b); nachbar.setdefault(b, []).append(a)
    benutzt = set(); schleifen = []
    for start in list(nachbar):
        if start in benutzt: continue
        kette = [start]; benutzt.add(start); vor = None; cur = start
        while True:
            nxt = [v for v in nachbar[cur] if v is not vor and v not in benutzt]
            if not nxt: break
            vor, cur = cur, nxt[0]; benutzt.add(cur); kette.append(cur)
        if len(kette) >= 6:
            schleifen.append(np.array([v.co[:] for v in kette]))
    bm.free()
    return schleifen

def schrumpfen(pts2d, d, max_punkte=240):
    """Polygon (2D) um d nach innen versetzen (über die konvexe Hülle, damit es nie verdreht)."""
    from mathutils.geometry import convex_hull_2d
    idx = convex_hull_2d([Vector((float(a), float(b))) for a, b in pts2d])
    pts2d = pts2d[idx]
    # Hülle gleichmäßig nachverdichten
    seg = np.roll(pts2d, -1, 0) - pts2d; L = np.linalg.norm(seg, axis=1); ges = L.sum()
    if ges > 0:
        tt = np.linspace(0, ges, 160, endpoint=False); cum = np.concatenate([[0], np.cumsum(L)])
        k = np.searchsorted(cum, tt, side='right') - 1; k = np.clip(k, 0, len(pts2d) - 1)
        f = ((tt - cum[k]) / np.where(L[k] == 0, 1, L[k]))[:, None]
        pts2d = pts2d[k] + seg[k] * f
    if len(pts2d) > max_punkte:
        pts2d = pts2d[np.linspace(0, len(pts2d) - 1, max_punkte).astype(int)]
    x, y = pts2d[:, 0], pts2d[:, 1]
    flaeche = 0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)
    if flaeche < 0: pts2d = pts2d[::-1]
    nxt = np.roll(pts2d, -1, 0); prv = np.roll(pts2d, 1, 0)
    def links(v):
        l = np.linalg.norm(v, axis=1, keepdims=True); l[l == 0] = 1
        v = v / l; return np.stack([-v[:, 1], v[:, 0]], 1)
    n1 = links(pts2d - prv); n2 = links(nxt - pts2d)
    m = n1 + n2; ml = np.linalg.norm(m, axis=1, keepdims=True); ml[ml == 0] = 1; m = m / ml
    cosh = np.clip((m * n1).sum(1, keepdims=True), 0.35, 1)
    return pts2d + m * (d / cosh), abs(flaeche)

def prisma_obj(pts2d, T, B, basis, richtung, laenge, name="TW_Profil"):
    d = np.linalg.norm(np.roll(pts2d, -1, 0) - pts2d, axis=1)
    pts2d = pts2d[d > 1e-9 * max(1.0, float(np.abs(pts2d).max()))]
    bm = bmesh.new()
    unten = [bm.verts.new(Vector(basis + x * T + y * B)) for x, y in pts2d]
    oben = [bm.verts.new(v.co + Vector(richtung) * laenge) for v in unten]
    bm.faces.new(unten); bm.faces.new(oben[::-1])
    k = len(unten)
    for i in range(k):
        j = (i + 1) % k
        bm.faces.new([unten[i], unten[j], oben[j], oben[i]])
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    ob = neues_objekt(name, bm); bm.free()
    return ob


# ---------------------------------------------------------------- Einstellungen

class TW_Einstellungen(bpy.types.PropertyGroup):
    mm_pro_einheit: FloatProperty(name="mm pro Blender-Einheit", default=1000.0, min=0.001,
                                  description="1000 = Szene in Metern. Für KI-Modelle (GLB) oft 100")
    ziel: PointerProperty(name="Modell", type=bpy.types.Object,
                          poll=lambda s, o: o.type == 'MESH')
    schnitt: PointerProperty(name="Schnittebene", type=bpy.types.Object)
    name_teil: StringProperty(name="Name neues Teil", default="Teil")
    verbinder: EnumProperty(name="Verbinder", default='ZAPFEN', items=[
        ('KEINER', "Keiner", "Nur schneiden"),
        ('ZAPFEN', "Zapfen", "Zapfen am abgetrennten Teil, passendes Loch im Rest"),
        ('STIFT', "Stift (Filament)", "Loch in beiden Teilen für ein Stück 1,75-mm-Filament"),
        ('MAGNET', "Magnet", "Tasche in beiden Teilen für einen Scheibenmagnet"),
        ('PROFIL', "Profil-Stecker", "Querschnitt des Teils wird als Stecker ins Gegenstück verlängert – Naht versteckt (z. B. Hufe im Fell)"),
    ])
    profil_h: FloatProperty(name="Stecker Höhe (mm)", default=4.0, min=0.5)
    profil_rand: FloatProperty(name="Stecker Rand (mm)", default=0.8, min=0.0,
                               description="So viel kleiner als der Querschnitt wird der Stecker")
    einzeln: BoolProperty(name="Getrennte Stücke einzeln", default=True,
                          description="Mehrere abgetrennte Stücke (z. B. 4 Hufe) werden eigene Teile")
    position: EnumProperty(name="Position", default='AUTO', items=[
        ('AUTO', "Automatisch", "Dickste Stelle der Schnittfläche"),
        ('CURSOR', "3D-Cursor", "An der Stelle des 3D-Cursors (auf die Ebene projiziert)"),
    ])
    zapfen_d: FloatProperty(name="Zapfen Ø (mm)", default=5.0, min=0.5)
    zapfen_l: FloatProperty(name="Zapfen Länge (mm)", default=5.0, min=0.5)
    stift_d: FloatProperty(name="Stift Ø (mm)", default=1.75, min=0.5)
    stift_t: FloatProperty(name="Stift Tiefe je Seite (mm)", default=5.0, min=0.5)
    magnet_d: FloatProperty(name="Magnet Ø (mm)", default=6.0, min=1.0)
    magnet_h: FloatProperty(name="Magnet Höhe (mm)", default=2.0, min=0.5)
    spiel: FloatProperty(name="Spiel (mm)", default=0.15, min=0.0, max=1.0,
                         description="Luft je Seite. Bambu-PLA: 0,10–0,20 mm")
    wand: FloatProperty(name="Mindestwand (mm)", default=0.8, min=0.0)
    explosion: FloatProperty(name="Abstand Explosion (mm)", default=10.0, min=0.0)
    export_pfad: StringProperty(name="Datei", subtype='FILE_PATH', default="//teile.3mf")
    ausrichten: BoolProperty(name="Schnittfläche nach unten", default=True)
    abstand: FloatProperty(name="Abstand auf Platte (mm)", default=5.0, min=0.0)
    platte_b: FloatProperty(name="Plattenbreite (mm)", default=320.0, min=50.0)
    kurve: PointerProperty(name="Linie", type=bpy.types.Object,
                           poll=lambda self, o: o.type == 'CURVE')
    bereich_tiefe: FloatProperty(name="Tiefe (mm)", default=2.0, min=0.2, max=50.0)
    groesse_cm: FloatProperty(name="Größe (cm)", default=0.0, min=0.0,
                              description="Längste Seite beim Öffnen. 0 = Größe der Datei behalten")
    ziel_dreiecke: IntProperty(name="Ziel (Tsd. Dreiecke)", default=300, min=5)
    stl_ordner: StringProperty(name="Ordner", subtype='DIR_PATH', default="//STL/")


# ---------------------------------------------------------------- Operatoren

class TW_OT_ebene(bpy.types.Operator):
    """Schnittebene am Modell anlegen. Danach verschieben/drehen/skalieren: nur was im Rechteck liegt, wird abgetrennt"""
    bl_idname = "teilwerk.ebene"
    bl_label = "Schnittebene anlegen"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, ctx):
        e = einst(ctx)
        ziel = e.ziel or (ctx.active_object if ctx.active_object and ctx.active_object.type == 'MESH' else None)
        if not ziel:
            self.report({'ERROR'}, "Erst ein Modell auswählen."); return {'CANCELLED'}
        e.ziel = ziel
        bb = [ziel.matrix_world @ Vector(c) for c in ziel.bound_box]
        mitte = sum(bb, Vector()) / 8
        groesse = max((max(v[i] for v in bb) - min(v[i] for v in bb)) for i in range(3))
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        ob = neues_objekt("TW_Schnitt", bm); bm.free()
        ob.location = ctx.scene.cursor.location if (ctx.scene.cursor.location - mitte).length < groesse else mitte
        ob.scale = (groesse * 0.5, groesse * 0.5, 1)
        ob.display_type = 'WIRE'; ob.show_in_front = True; ob.hide_render = True
        ob["teilwerk_ebene"] = 1
        e.schnitt = ob
        for o in ctx.selected_objects: o.select_set(False)
        ob.select_set(True); ctx.view_layer.objects.active = ob
        self.report({'INFO'}, "Ebene mit G/R/S platzieren. Pfeil (Z der Ebene) zeigt zum Teil, das abgetrennt wird.")
        return {'FINISHED'}


def netz_teilen(ziel, p, n, ex, ey, hx, hy, name_teil):
    """Schneidet ziel an der Ebene. Abgetrennt wird nur, was auf der +n-Seite liegt und
    über das Rechteck (ex/ey, halbe Größen hx/hy) mit der Ebene verbunden ist.
    Gibt das neue Teil zurück (oder None)."""
    mw = ziel.matrix_world.copy()
    bm = bmesh.new(); bm.from_mesh(ziel.data)
    bm.transform(mw)
    P, N = Vector(p), Vector(n).normalized()
    ausdehnung = max((max(v.co[i] for v in bm.verts) - min(v.co[i] for v in bm.verts)) for i in range(3))
    eps = 1e-6 * ausdehnung
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=eps)  # Textur-Nähte verschweißen
    res = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                                 plane_co=P, plane_no=N, dist=eps)
    auf = lambda v: abs((v.co - P).dot(N)) <= eps * 4
    schnitt = set(e for e in bm.edges if auf(e.verts[0]) and auf(e.verts[1]))
    bm.faces.ensure_lookup_table()
    plus = {f.index for f in bm.faces if (f.calc_center_median() - P).dot(N) > 0}
    def im_rechteck(e):
        m = (e.verts[0].co + e.verts[1].co) / 2 - P
        return abs(m.dot(ex)) <= hx and abs(m.dot(ey)) <= hy
    aktiv = [e for e in schnitt if im_rechteck(e)]
    if not aktiv:
        bm.free(); return None
    # Startflächen: Plus-Flächen an aktiven Schnittkanten
    start = {f.index for e in aktiv for f in e.link_faces if f.index in plus}
    A = set(start); stapel = list(start)
    while stapel:
        f = bm.faces[stapel.pop()]
        for e in f.edges:
            if e in schnitt: continue
            for g in e.link_faces:
                if g.index in plus and g.index not in A:
                    A.add(g.index); stapel.append(g.index)
    if not A:
        bm.free(); return None
    def baue(behalten_A, kappen_normal):
        b2 = bm.copy(); b2.faces.ensure_lookup_table()
        weg = [f for f in b2.faces if (f.index in A) != behalten_A]
        bmesh.ops.delete(b2, geom=weg, context='FACES')
        rand = [e for e in b2.edges if e.is_boundary]
        if rand:
            neu = bmesh.ops.triangle_fill(b2, use_beauty=True, use_dissolve=False, edges=rand, normal=kappen_normal)
            kappe = [f for f in neu['geom'] if isinstance(f, bmesh.types.BMFace)]
            for f in kappe:
                f.material_index = 0
                if f.normal.dot(kappen_normal) < 0: f.normal_flip()
            # Material der Kappe vom Nachbarn übernehmen
            for f in kappe:
                for e in f.edges:
                    for g in e.link_faces:
                        if g not in kappe: f.material_index = g.material_index; break
        b2.transform(mw.inverted())
        return b2
    bA = baue(True, -N)
    bB = baue(False, N)
    bm.free()
    teil = ziel.copy(); teil.data = ziel.data.copy(); teil.name = name_teil
    for c in ziel.users_collection: c.objects.link(teil)
    bA.to_mesh(teil.data); bA.free()
    bB.to_mesh(ziel.data); bB.free()
    teil.data.update(); ziel.data.update()
    return teil


class TW_OT_umdrehen(bpy.types.Operator):
    """Schnittebene umdrehen: abgetrennt wird dann die andere Seite"""
    bl_idname = "teilwerk.umdrehen"
    bl_label = "Richtung umdrehen"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, ctx):
        eb = einst(ctx).schnitt
        if not eb:
            self.report({'ERROR'}, "Keine Schnittebene."); return {'CANCELLED'}
        eb.matrix_world = eb.matrix_world @ Matrix.Rotation(math.pi, 4, 'X')
        return {'FINISHED'}


class TW_OT_teilen(bpy.types.Operator):
    """Modell an der Schnittebene teilen und Verbinder setzen"""
    bl_idname = "teilwerk.teilen"
    bl_label = "Teilen"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, ctx):
        e = einst(ctx)
        ziel, eb = e.ziel, e.schnitt
        if not ziel or not eb:
            self.report({'ERROR'}, "Modell und Schnittebene fehlen."); return {'CANCELLED'}
        mw = eb.matrix_world
        p = mw.translation.copy()
        n = (mw.to_3x3() @ Vector((0, 0, 1))).normalized()
        ex = (mw.to_3x3() @ Vector((1, 0, 0))); ey = (mw.to_3x3() @ Vector((0, 1, 0)))
        hx, hy = ex.length * 0.5, ey.length * 0.5
        ex.normalize(); ey.normalize()
        sich = ziel.copy(); sich.data = ziel.data.copy(); sich.name = ziel.name + "_vor_Teilen"
        for c in ziel.users_collection: c.objects.link(sich)
        sich.hide_set(True); sich.hide_render = True
        # Textur-Nähte verschweißen, damit das Netz geschlossen ist
        bmw = bmesh.new(); bmw.from_mesh(ziel.data)
        ausd = max(ziel.dimensions) / max(max(ziel.scale), 1e-9)
        bmesh.ops.remove_doubles(bmw, verts=bmw.verts[:], dist=1e-6 * ausd)
        bmw.to_mesh(ziel.data); bmw.free(); ziel.data.update()
        if e.verbinder == 'PROFIL':
            self.profil_aufnahmen(ctx, ziel, p, n, ex, ey, hx, hy)
        teil = netz_teilen(ziel, p, n, ex, ey, hx, hy, e.name_teil)
        if teil is None:
            entfernen(sich)
            self.report({'ERROR'}, "Im Rechteck der Ebene wird nichts geschnitten. Ebene verschieben/vergrößern.")
            return {'CANCELLED'}
        teile = [teil]
        if e.einzeln:
            isl = inseln(teil)
            if len(isl) > 1:
                isl.sort(key=len, reverse=True)
                # Krümel (< 2 % des größten Stücks) verwerfen
                isl = [i for i in isl if len(i) >= 0.02 * len(isl[0])]
                teile = []
                for k, ins in enumerate(isl, 1):
                    t = teil.copy(); t.data = teil.data.copy(); t.name = f"{e.name_teil}_{k}"
                    for c in teil.users_collection: c.objects.link(t)
                    bmx = bmesh.new(); bmx.from_mesh(t.data); bmx.faces.ensure_lookup_table()
                    keep = set(ins)
                    bmesh.ops.delete(bmx, geom=[f for f in bmx.faces if f.index not in keep], context='FACES')
                    bmx.to_mesh(t.data); bmx.free()
                    teile.append(t)
                entfernen(teil)
                if len(teile) == 1:
                    teile[0].name = e.name_teil
        ziel["tw_p"] = list(p); ziel["tw_n"] = list(n * -1)
        meldungen = []
        for t in teile:
            t["tw_p"] = list(p); t["tw_n"] = list(n); t["tw_partner"] = ziel.name
            meldungen.append(self.verbinder(ctx, t, ziel, p, n))
        msg = meldungen[0] if len(meldungen) == 1 else f"{len(teile)} Teile: " + " | ".join(meldungen)
        if any(m.startswith("Achtung") for m in meldungen) and not msg.startswith("Achtung"): msg = "Achtung: " + msg
        eb.hide_set(True)
        for o in ctx.selected_objects: o.select_set(False)
        for t in teile: t.select_set(True)
        ctx.view_layer.objects.active = teile[0]
        self.report({'WARNING'} if msg.startswith("Achtung") else {'INFO'}, msg)
        return {'FINISHED'}

    def verbinder(self, ctx, teil, rest, p, n):
        e = einst(ctx)
        if e.verbinder == 'KEINER':
            return "Geteilt."
        if e.verbinder == 'PROFIL':
            return self.profil(ctx, teil, rest, p, n)
        tris2d, rahmen = schnittflaechen_2d(teil, p, n, +1)
        if tris2d is None:
            return "Achtung: Schnittfläche nicht gefunden – kein Verbinder gesetzt."
        T, B = rahmen
        if e.position == 'CURSOR':
            c = np.array(ctx.scene.cursor.location) - np.array(p)
            pt = np.array([c @ T, c @ B])
            # Abstand zum Rand für die Prüfung
            _, maxd = innenpunkt(tris2d)
            dist = None
        else:
            pt, dist = innenpunkt(tris2d)
            if pt is None:
                return "Achtung: Kein Platz für einen Verbinder gefunden."
        mitte = Vector(np.array(p) + pt[0] * T + pt[1] * B)
        n = Vector(n)
        u = mm(ctx, 1.0)
        if e.verbinder == 'ZAPFEN':
            r = e.zapfen_d / 2
            need = r + e.spiel + e.wand
            zap = zylinder_obj(mitte + n * (0.3 * u), -n, r * u, (e.zapfen_l + 0.3) * u, "TW_Zapfen", fase=0.3 * u)
            boolean(teil, zap, 'UNION'); entfernen(zap)
            loch = zylinder_obj(mitte + n * (0.1 * u), -n, (r + e.spiel) * u, (e.zapfen_l + 0.4 + 0.1) * u, "TW_Loch")
            boolean(rest, loch, 'DIFFERENCE'); entfernen(loch)
        elif e.verbinder == 'STIFT':
            r = e.stift_d / 2 + e.spiel; need = r + e.wand
            for ob, richt in ((teil, n), (rest, -n)):
                z = zylinder_obj(mitte - richt * (0.1 * u), richt, r * u, (e.stift_t + 0.1) * u, "TW_Stift")
                boolean(ob, z, 'DIFFERENCE'); entfernen(z)
        else:
            r = e.magnet_d / 2 + e.spiel; need = r + e.wand
            for ob, richt in ((teil, n), (rest, -n)):
                z = zylinder_obj(mitte - richt * (0.1 * u), richt, r * u, (e.magnet_h + 0.15 + 0.1) * u, "TW_Magnet")
                boolean(ob, z, 'DIFFERENCE'); entfernen(z)
        if dist is not None:
            platz_mm = dist / u
            if platz_mm < need:
                return f"Achtung: Verbinder knapp! Platz nur {platz_mm:.1f} mm Radius, nötig {need:.1f} mm. Kleiner wählen."
            return f"Geteilt, Verbinder gesetzt (Platz {platz_mm:.1f} mm Radius)."
        return "Geteilt, Verbinder am 3D-Cursor gesetzt."



def _profil_polys(ob, p, n, u, ex=None, ey=None, hx=None, hy=None):
    schl = querschnitt_schleifen(ob, p, n, 0.2 * u)
    T, B, _ = [np.array(x) for x in ebenen_rahmen(Vector(n))]
    P = np.array(p); polys = []
    for sl in schl:
        if ex is not None:
            q = sl.mean(0) - P
            if abs(q @ np.array(ex)) > hx or abs(q @ np.array(ey)) > hy: continue
        q = sl - P; polys.append(np.stack([q @ T, q @ B], 1))
    return polys, T, B, P

def _profil_aufnahmen(self, ctx, ziel, p, n, ex, ey, hx, hy):
    """Aufnahmen ins noch ungeteilte Modell schneiden (robuster als danach)."""
    e = einst(ctx); u = mm(ctx, 1.0); n = Vector(n)
    polys, T, B, P = _profil_polys(ziel, p, n, u, ex, ey, hx, hy)
    for pts in polys:
        aufnahme, fl = schrumpfen(pts, (e.profil_rand - e.spiel) * u)
        if fl < (2 * e.profil_rand * u) ** 2 * 4: continue
        a = prisma_obj(aufnahme, T, B, P + np.array(n) * (0.05 * u), -np.array(n), (e.profil_h + 0.35) * u, "TW_Aufnahme")
        boolean(ziel, a, 'DIFFERENCE'); entfernen(a)
        _mem(f'aufnahme -> {len(ziel.data.polygons)} faces')

def _profil(self, ctx, teil, rest, p, n):
    e = einst(ctx); u = mm(ctx, 1.0); n = Vector(n)
    polys, T, B, P = _profil_polys(teil, p, n, u)
    if not polys:
        return "Achtung: Kein Querschnitt gefunden – kein Stecker gesetzt."
    polys.sort(key=lambda a: -abs(0.5 * np.sum(a[:, 0] * np.roll(a[:, 1], -1) - np.roll(a[:, 0], -1) * a[:, 1])))
    stecker, fl = schrumpfen(polys[0], e.profil_rand * u)
    if fl < (2 * e.profil_rand * u) ** 2 * 4:
        return "Achtung: Querschnitt zu klein für einen Stecker."
    z = prisma_obj(stecker, T, B, P + np.array(n) * (0.3 * u), -np.array(n), (e.profil_h + 0.3) * u, "TW_Stecker")
    ok = boolean(teil, z, 'UNION'); entfernen(z)
    return "Geteilt, Profil-Stecker gesetzt." if ok else "Achtung: Stecker konnte nicht angesetzt werden."


class TW_OT_explosion(bpy.types.Operator):
    """Abgetrennte Teile auseinanderziehen bzw. wieder zusammensetzen"""
    bl_idname = "teilwerk.explosion"
    bl_label = "Auseinander / Zusammen"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, ctx):
        e = einst(ctx)
        teile = [o for o in ctx.scene.objects if "tw_partner" in o]
        if not teile:
            self.report({'INFO'}, "Noch keine geteilten Teile."); return {'CANCELLED'}
        for o in teile:
            if o.get("tw_versatz"):
                o.location -= Vector(o["tw_versatz"]); del o["tw_versatz"]
            else:
                d = Vector(o["tw_n"]) * mm(ctx, e.explosion)
                o.location += d; o["tw_versatz"] = list(d)
        return {'FINISHED'}


class TW_OT_pruefen(bpy.types.Operator):
    """Prüft ausgewählte Teile: geschlossen (druckbar) und Größe in mm"""
    bl_idname = "teilwerk.pruefen"
    bl_label = "Teile prüfen"

    def execute(self, ctx):
        zeilen = []
        for o in ctx.selected_objects:
            if o.type != 'MESH': continue
            bm = bmesh.new(); bm.from_mesh(o.data)
            offen = sum(1 for ed in bm.edges if not ed.is_manifold)
            bm.free()
            dims = [d * einst(ctx).mm_pro_einheit for d in o.dimensions]
            zeilen.append(f"{o.name}: {'dicht' if offen == 0 else f'{offen} offene Kanten'}, "
                          f"{dims[0]:.1f} × {dims[1]:.1f} × {dims[2]:.1f} mm")
        if not zeilen:
            self.report({'INFO'}, "Nichts ausgewählt."); return {'CANCELLED'}
        for z in zeilen: print("Teilwerk:", z)
        self.report({'INFO'}, " | ".join(zeilen))
        return {'FINISHED'}


def paint_code(k):
    """Bambu/Orca paint_color für Filament k (1-basiert)."""
    if k <= 1: return ""
    if k == 2: return "8"
    return format(k - 3, 'X') + "C"


class TW_OT_export(bpy.types.Operator):
    """Ausgewählte Teile als 3MF exportieren (Farben aus Materialien als Bemalung)"""
    bl_idname = "teilwerk.export"
    bl_label = "3MF exportieren"

    def execute(self, ctx):
        e = einst(ctx)
        obs = [o for o in ctx.selected_objects if o.type == 'MESH']
        if not obs:
            self.report({'ERROR'}, "Teile zum Export auswählen."); return {'CANCELLED'}
        pfad = bpy.path.abspath(e.export_pfad)
        if not pfad.lower().endswith(".3mf"): pfad += ".3mf"
        # Materialliste -> Filamentnummer
        mats = []
        for o in obs:
            for m in o.data.materials:
                if m and m.name not in mats: mats.append(m.name)
        s = e.mm_pro_einheit
        objekte = []
        x = y = zeile_h = 0.0
        for o in obs:
            v, t, mi = welt_mesh(o)
            v = v * s
            if e.ausrichten and "tw_n" in o:
                n = np.array(o["tw_n"])  # zeigt vom Schnitt weg ins Teil
                R = np.array(Vector(n).rotation_difference(Vector((0, 0, 1))).to_matrix())
                v = v @ R.T
            lo = v.min(0); hi = v.max(0); gr = hi - lo
            if x + gr[0] > e.platte_b and x > 0:
                x = 0; y += zeile_h + e.abstand; zeile_h = 0
            v = v - lo + np.array([x, y, 0])
            x += gr[0] + e.abstand; zeile_h = max(zeile_h, gr[1])
            fil = []
            for k in mi:
                m = o.data.materials[k] if k < len(o.data.materials) else None
                fil.append(mats.index(m.name) + 1 if m else 1)
            objekte.append((o.name, v, t, fil))
        # 3MF schreiben
        teile = ['<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="de-DE" '
                 'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
                 ' <metadata name="Application">Teilwerk</metadata>\n <resources>\n']
        for i, (name, v, t, fil) in enumerate(objekte, 1):
            teile.append(f'  <object id="{i}" name="{name}" type="model">\n   <mesh>\n    <vertices>\n')
            teile.append("".join(f'     <vertex x="{a:.4f}" y="{b:.4f}" z="{c:.4f}"/>\n' for a, b, c in v))
            teile.append('    </vertices>\n    <triangles>\n')
            for (a, b, c), k in zip(t.tolist(), fil):
                pc = paint_code(k)
                teile.append(f'     <triangle v1="{a}" v2="{b}" v3="{c}"' + (f' paint_color="{pc}"' if pc else '') + '/>\n')
            teile.append('    </triangles>\n   </mesh>\n  </object>\n')
        teile.append(' </resources>\n <build>\n')
        for i in range(1, len(objekte) + 1):
            teile.append(f'  <item objectid="{i}"/>\n')
        teile.append(' </build>\n</model>\n')
        with zipfile.ZipFile(pfad, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('[Content_Types].xml',
                       '<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                       '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
            z.writestr('_rels/.rels',
                       '<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
            z.writestr('3D/3dmodel.model', "".join(teile))
        liste = ", ".join(f"{i}={m}" for i, m in enumerate(mats, 1)) or "1=Standard"
        self.report({'INFO'}, f"Gespeichert: {pfad}  Filamente: {liste}")
        print("Teilwerk Export:", pfad, "Filamente:", liste)
        return {'FINISHED'}


# ---------------------------------------------------------------- Oberfläche

class TW_PT_haupt(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'; bl_region_type = 'UI'; bl_category = "Teilwerk"
    bl_label = "Teilwerk"

    def draw(self, ctx):
        e = einst(ctx); L = self.layout
        L.prop(e, "mm_pro_einheit")
        kurven.panel_oben(L, e)
        L.prop(e, "ziel")
        b = L.box(); b.label(text="1  Schnitt", icon='MOD_BOOLEAN')
        b.prop(e, "name_teil")
        b.label(text="Gerade Ebene:")
        b.operator("teilwerk.ebene", icon='MESH_PLANE')
        b.operator("teilwerk.umdrehen", icon='ARROW_LEFTRIGHT')
        b.prop(e, "schnitt"); b.prop(e, "einzeln")
        b.label(text="Freie Linie oder Ring:")
        kurven.panel_schnitt(b, e)
        kurven.panel_bereich(L, e)
        b = L.box(); b.label(text="2  Verbinder", icon='MOD_SCREW')
        b.prop(e, "verbinder")
        if e.verbinder not in ('KEINER', 'PROFIL'):
            b.prop(e, "position")
            if e.verbinder == 'ZAPFEN': b.prop(e, "zapfen_d"); b.prop(e, "zapfen_l")
            if e.verbinder == 'STIFT': b.prop(e, "stift_d"); b.prop(e, "stift_t")
            if e.verbinder == 'MAGNET': b.prop(e, "magnet_d"); b.prop(e, "magnet_h")
            if e.verbinder == 'PROFIL': b.prop(e, "profil_h"); b.prop(e, "profil_rand")
            b.prop(e, "spiel"); b.prop(e, "wand")
        L.operator("teilwerk.teilen", icon='MOD_EXPLODE')
        b = L.box(); b.label(text="3  Prüfen", icon='VIEWZOOM')
        r = b.row(); r.prop(e, "explosion"); b.operator("teilwerk.explosion", icon='ARROW_LEFTRIGHT')
        b.operator("teilwerk.pruefen", icon='CHECKMARK')
        b = L.box(); b.label(text="4  Export", icon='EXPORT')
        b.prop(e, "export_pfad"); b.prop(e, "ausrichten"); b.prop(e, "abstand"); b.prop(e, "platte_b")
        b.operator("teilwerk.export", icon='FILE_3D')
        b.separator()
        kurven.panel_stl(b, e)


TW_OT_teilen.profil = _profil
TW_OT_teilen.profil_aufnahmen = _profil_aufnahmen

from . import kurven

klassen = (TW_Einstellungen, TW_OT_ebene, TW_OT_umdrehen, TW_OT_teilen, TW_OT_explosion, TW_OT_pruefen, TW_OT_export) + kurven.klassen + (TW_PT_haupt,)

def register():
    for k in klassen: bpy.utils.register_class(k)
    bpy.types.Scene.teilwerk = PointerProperty(type=TW_Einstellungen)

def unregister():
    del bpy.types.Scene.teilwerk
    for k in reversed(klassen): bpy.utils.unregister_class(k)

if __name__ == "__main__":
    register()
