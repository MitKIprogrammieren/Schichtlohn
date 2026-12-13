# Teilwerk 0.3 – freie Schnitte (Punkte, Ring), Bereich ausschneiden,
# Import mit Größe/Netz verkleinern, alle Teile als STL.
# Eigene Umsetzung für Benny (MitKIprogrammieren).

import bpy, bmesh, math, os, time
import numpy as np
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree
from bpy_extras import view3d_utils
import gpu
from gpu_extras.batch import batch_for_shader
from bpy.props import FloatProperty, StringProperty, BoolProperty, EnumProperty, IntProperty

from . import (einst, mm, neues_objekt, boolean, entfernen, inseln, zylinder_obj,
               _bool_mod, _ersetzen)


# ---------------------------------------------------------------- Hilfen

def welt_arrays(ob):
    me = ob.data
    me.calc_loop_triangles()
    n = len(me.vertices)
    co = np.empty(n * 3); me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    M = np.array(ob.matrix_world)
    V = co @ M[:3, :3].T + M[:3, 3]
    t = np.empty(len(me.loop_triangles) * 3, dtype=np.int64)
    me.loop_triangles.foreach_get("vertices", t)
    return V, t.reshape(-1, 3)


def bvh_welt(ob):
    """BVH in Weltkoordinaten (für Klicks und Einrasten)."""
    V, T = welt_arrays(ob)
    return BVHTree.FromPolygons(V.tolist(), T.tolist(), all_triangles=True), V, T


def offen(ob):
    bm = bmesh.new(); bm.from_mesh(ob.data)
    k = sum(1 for e in bm.edges if not e.is_manifold); bm.free(); return k


def verschweissen(ob):
    bm = bmesh.new(); bm.from_mesh(ob.data)
    ausd = max(ob.dimensions) / max(max(ob.scale), 1e-9)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6 * max(ausd, 1e-9))
    bm.to_mesh(ob.data); bm.free(); ob.data.update()


def sicherung(ziel, zusatz):
    s = ziel.copy(); s.data = ziel.data.copy(); s.name = ziel.name + zusatz
    for c in ziel.users_collection: c.objects.link(s)
    s.hide_set(True); s.hide_render = True
    return s


def ebene_fit(P):
    c = P.mean(0)
    n = np.linalg.svd(P - c)[2][2]
    return c, n / np.linalg.norm(n)


def rahmen(n):
    n = np.asarray(n, float); n = n / np.linalg.norm(n)
    h = np.array([0, 0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0, 0])
    e1 = np.cross(n, h); e1 /= np.linalg.norm(e1)
    return e1, np.cross(n, e1)


def ebenen_schleife(V, T, p, n, nahe):
    """Querschnitt Netz/Ebene, nur die Schleife, die am Punkt 'nahe' liegt.
    Schnell mit numpy (für die Live-Vorschau des Rings)."""
    d = (V - p) @ n
    d[np.abs(d) < 1e-12] = 1e-12
    s = d > 0
    st = s[T]
    m = st.any(1) & ~st.all(1)
    if not m.any():
        return None
    Tm = T[m]
    pts = []; keys = []
    for a_, b_ in ((0, 1), (1, 2), (2, 0)):
        A = Tm[:, a_]; B = Tm[:, b_]
        x = s[A] != s[B]
        pts.append(np.where(x[:, None], V[A] + (V[B] - V[A]) * (d[A] / (d[A] - d[B]))[:, None], np.nan))
        keys.append(np.where(x, np.minimum(A, B) * (len(V) + 1) + np.maximum(A, B), -1))
    pts = np.stack(pts, 1); keys = np.stack(keys, 1)
    ok = keys >= 0
    if (ok.sum(1) != 2).any():
        sel = ok.sum(1) == 2; pts = pts[sel]; keys = keys[sel]; ok = ok[sel]
    idx = np.argsort(~ok, axis=1, kind='stable')[:, :2]
    k2 = np.take_along_axis(keys, idx, 1)
    p2 = np.take_along_axis(pts, idx[:, :, None], 1)
    # nächstes Segment zum Punkt
    mid = p2.mean(1)
    start = int(np.argmin(np.linalg.norm(mid - np.asarray(nahe), axis=1)))
    nach = {}
    for i, (ka, kb) in enumerate(k2):
        nach.setdefault(ka, []).append(i); nach.setdefault(kb, []).append(i)
    schleife = [p2[start, 0]]
    seg = start; k = k2[start, 1]; erste = k2[start, 0]
    for _ in range(len(k2) + 1):
        schleife.append(p2[seg, 1] if k2[seg, 1] == k else p2[seg, 0])
        if k == erste:
            break
        weiter = [j for j in nach.get(k, []) if j != seg]
        if not weiter:
            return None
        seg = weiter[0]
        k = k2[seg, 1] if k2[seg, 0] == k else k2[seg, 0]
    else:
        return None
    return np.array(schleife[:-1])


def kurve_obj(name, punkte, eigenschaften):
    cu = bpy.data.curves.new(name, 'CURVE'); cu.dimensions = '3D'
    sp = cu.splines.new('POLY'); sp.points.add(len(punkte) - 1)
    for i, q in enumerate(punkte):
        sp.points[i].co = (float(q[0]), float(q[1]), float(q[2]), 1.0)
    sp.use_cyclic_u = True
    cu.bevel_depth = 0.0
    ob = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(ob)
    ob.show_in_front = True; ob.hide_render = True
    for k, v in eigenschaften.items(): ob[k] = v
    return ob


def kurven_punkte(ob):
    sp = ob.data.splines[0]
    M = ob.matrix_world
    return np.array([list(M @ Vector(p.co[:3])) for p in sp.points])


def auf_flaeche(bvh, P, schritt):
    """Strecken zwischen den Punkten verdichten und auf die Oberfläche legen."""
    out = []
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        k = max(1, int(np.linalg.norm(b - a) / schritt))
        for t in range(k):
            q = a + (b - a) * t / k
            hit = bvh.find_nearest(Vector(q))
            out.append(list(hit[0]) if hit[0] is not None else list(q))
    return np.array(out)


def innen(bvh, p, richtung=(0.31, 0.52, 0.79)):
    d = Vector(richtung).normalized(); o = Vector(p); k = 0
    while k < 200:
        h = bvh.ray_cast(o, d)
        if h[0] is None: break
        k += 1; o = h[0] + d * 1e-6
    return k % 2 == 1


def koerper_aus_ringen(ringe, oben=None, unten=None, name="TW_Schneider"):
    """Geschlossener Körper aus gleich langen Ringen (+ optional Spitze oben/unten)."""
    bm = bmesh.new()
    R = [[bm.verts.new(Vector(list(q))) for q in r] for r in ringe]
    n = len(ringe[0])
    for k in range(len(R) - 1):
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new([R[k][i], R[k][j], R[k + 1][j], R[k + 1][i]])
    for spitze, ring, umkehr in ((oben, R[0], True), (unten, R[-1], False)):
        if spitze is None:
            f = bm.faces.new(ring[::-1] if umkehr else ring)
        else:
            sv = bm.verts.new(Vector(list(spitze)))
            for i in range(n):
                j = (i + 1) % n
                bm.faces.new([sv, ring[j], ring[i]] if umkehr else [sv, ring[i], ring[j]])
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if bm.calc_volume(signed=True) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    ob = neues_objekt(name, bm); bm.free()
    ob.display_type = 'WIRE'; ob.hide_render = True
    return ob


def polygon_versatz(P2, d):
    """2D-Polygon um d nach außen versetzen (einfacher Gehrungs-Versatz)."""
    P2 = np.asarray(P2, float)
    flaeche = 0.5 * np.sum(P2[:, 0] * np.roll(P2[:, 1], -1) - np.roll(P2[:, 0], -1) * P2[:, 1])
    s = 1.0 if flaeche > 0 else -1.0
    a = np.roll(P2, 1, 0); b = np.roll(P2, -1, 0)
    def nrm(u):
        u = u / (np.linalg.norm(u, axis=1, keepdims=True) + 1e-12)
        return s * np.stack([u[:, 1], -u[:, 0]], 1)
    n1 = nrm(P2 - a); n2 = nrm(b - P2)
    m = n1 + n2; m /= (np.linalg.norm(m, axis=1, keepdims=True) + 1e-12)
    cosh = np.clip((m * n1).sum(1), 0.35, 1.0)
    return P2 + m * (d / cosh)[:, None]


# ---------------------------------------------------------------- Kern: Schnitt entlang Kurve

def seite_kleiner(V, c, n, radius):
    """Welche Seite der Schleife ist das kleinere Stück? (+1 = +n)"""
    q = V - c; h = q @ n; r = np.linalg.norm(q - np.outer(h, n), axis=1)
    nah = r < radius * 1.5
    return 1.0 if (h[nah] > 0).sum() <= (h[nah] < 0).sum() else -1.0


def schneider_kurve(L, n, rand, laenge):
    """'Socke' über der Schleife L auf der +n-Seite: Membran (Fächer) durch die Schleife,
    Rand nach außen, Wände entlang n, Deckel."""
    c = L.mean(0)
    q = L - c; q_eb = q - np.outer(q @ n, n)
    u = q_eb / (np.linalg.norm(q_eb, axis=1, keepdims=True) + 1e-12)
    aussen = L + u * rand
    weit = aussen + n * laenge
    # Membran: zur Mitte hin eben (Ausgleichsebene), außen genau durch die Linie
    L_eb = c + q_eb
    innen = []
    for f in (0.2, 0.4, 0.6, 0.8):
        innen.append(c + f * q_eb + (f ** 3) * (L - L_eb))
    return innen + [L, aussen, weit], c + n * laenge


def schnitt_entlang(ctx, ziel, kurve, name_teil, verbinder=True):
    e = einst(ctx); u = mm(ctx, 1.0)
    L = kurven_punkte(kurve)
    if len(L) < 3:
        return None, "Kurve hat zu wenige Punkte."
    verschweissen(ziel)
    bvh, V, T = bvh_welt(ziel)
    L = auf_flaeche(bvh, L, 0.6 * u)
    c, n = ebene_fit(L)
    radius = float(np.linalg.norm(L - c, axis=1).max())
    seite = kurve.get("tw_seite", 0) or seite_kleiner(V, c, n, radius)
    n = n * seite
    ausd = float(np.linalg.norm(V.max(0) - V.min(0)))
    rand = (kurve.get("tw_rand") or 3.0) * u   # so weit geht der Schnitt über die Linie hinaus
    ringe, spitze_o = schneider_kurve(L, n, rand, ausd * 1.2)
    sch = koerper_aus_ringen(ringe, oben=c, unten=spitze_o, name="TW_Schneider")
    sch2 = None; zapfen_msg = ""
    if verbinder and e.verbinder == 'ZAPFEN':
        # Zapfen gleich in den Schneider einbauen (robuster als hinterher)
        if innen(bvh, c - n * (e.zapfen_l * u)) and innen(bvh, c - n * (0.5 * u)):
            r = e.zapfen_d / 2
            sch2 = sch.copy(); sch2.data = sch.data.copy()
            for col in sch.users_collection: col.objects.link(sch2)
            zap = zylinder_obj(Vector(list(c + n * (0.5 * u))), -Vector(list(n)), r * u, (e.zapfen_l + 0.5) * u, "TW_Zapfen", fase=0.3 * u)
            loch = zylinder_obj(Vector(list(c + n * (0.5 * u))), -Vector(list(n)), (r + e.spiel) * u, (e.zapfen_l + 0.5 + 0.4) * u, "TW_Loch")
            ok1 = boolean(sch, zap, 'UNION'); ok2 = boolean(sch2, loch, 'UNION')
            entfernen(zap); entfernen(loch)
            if ok1 and ok2 and not offen(sch) and not offen(sch2):
                zapfen_msg = " Zapfen gesetzt."
            else:
                entfernen(sch); entfernen(sch2); sch2 = None; zapfen_msg = " (ohne Zapfen)"
                sch = koerper_aus_ringen(ringe, oben=c, unten=spitze_o, name="TW_Schneider")
        else:
            zapfen_msg = " Kein Zapfen: Mitte der Linie liegt nicht im Material."
    sich = sicherung(ziel, "_vor_Teilen")
    teil = ziel.copy(); teil.data = ziel.data.copy(); teil.name = name_teil
    for col in ziel.users_collection: col.objects.link(teil)
    me = _bool_mod(teil, sch, 'INTERSECT', 'EXACT', False); _ersetzen(teil, me)
    me = _bool_mod(ziel, sch2 or sch, 'DIFFERENCE', 'EXACT', False); _ersetzen(ziel, me)
    entfernen(sch)
    if sch2: entfernen(sch2)
    if len(teil.data.polygons) == 0 or offen(teil) or offen(ziel):
        k1, k2 = offen(teil), offen(ziel)
        entfernen(teil); _ersetzen(ziel, sich.data.copy()); entfernen(sich)
        return None, f"Schnitt nicht sauber ({k1}/{k2} offene Kanten) – Kurve etwas verschieben oder mehr Punkte setzen."
    # Fremde Stücke, die der Schneider mitgenommen hat, zurück an den Rest
    isl = inseln(teil)
    msg = "Entlang der Kurve geteilt."
    if len(isl) > 1:
        Vt, Tt = welt_arrays(teil)
        tree = BVHTree.FromPolygons(L.tolist(), [[i, (i + 1) % len(L), (i + 1) % len(L)] for i in range(len(L))])
        def an_linie(ins):
            cc = Vt[Tt[ins]].mean(1)
            d = [tree.find_nearest(Vector(list(q)))[3] for q in cc[::max(1, len(cc) // 400)]]
            return min(d) < 1.0 * u
        haupt = [i for i in isl if an_linie(i)] or [max(isl, key=len)]
        fremd = set(f for i in isl if i not in haupt for f in i)
        if fremd:
            st = teil.copy(); st.data = teil.data.copy()
            for col in teil.users_collection: col.objects.link(st)
            for ob_, keep in ((st, True), (teil, False)):
                bm = bmesh.new(); bm.from_mesh(ob_.data); bm.faces.ensure_lookup_table()
                bmesh.ops.delete(bm, geom=[f for f in bm.faces if (f.index in fremd) != keep], context='FACES')
                bm.to_mesh(ob_.data); bm.free()
            vorher = ziel.data.copy()
            me = _bool_mod(ziel, st, 'UNION', 'EXACT', False); _ersetzen(ziel, me); entfernen(st)
            if offen(ziel):
                _ersetzen(ziel, vorher)
                msg = "Achtung: Der Schnitt hat ein Nachbarstück erwischt – Linie enger setzen."
            elif vorher.users == 0:
                bpy.data.meshes.remove(vorher)
    teil["tw_p"] = [float(x) for x in c]; teil["tw_n"] = [float(x) for x in n]; teil["tw_partner"] = ziel.name
    msg += zapfen_msg
    kurve.hide_set(True)
    return teil, msg


def bereich_ausschneiden(ctx, ziel, kurve, tiefe_mm, name_teil):
    """Umriss auf der Oberfläche -> Einsatzteil mit Tiefe, Mulde mit Spiel."""
    e = einst(ctx); u = mm(ctx, 1.0)
    L = kurven_punkte(kurve)
    verschweissen(ziel)
    bvh, V, T = bvh_welt(ziel)
    L = auf_flaeche(bvh, L, 0.4 * u)
    # Richtung: mittlere Flächennormale am Umriss (nach außen)
    nsum = Vector()
    for q in L:
        h = bvh.find_nearest(Vector(q))
        if h[1] is not None: nsum += h[1]
    n = np.array(nsum.normalized())
    c = L.mean(0)
    e1, e2 = rahmen(n)
    P2 = np.stack([(L - c) @ e1, (L - c) @ e2], 1)
    h = (L - c) @ n
    vorn = float(h.max()) + 2.0 * u
    hinten = float(h.min()) - tiefe_mm * u

    def prisma(P, z0, z1):
        ringe = [np.array([c + x * e1 + y * e2 + z0 * n for x, y in P]),
                 np.array([c + x * e1 + y * e2 + z1 * n for x, y in P])]
        return koerper_aus_ringen(ringe, name="TW_Bereich")
    sich = sicherung(ziel, "_vor_Bereich")
    teil = ziel.copy(); teil.data = ziel.data.copy(); teil.name = name_teil
    for col in ziel.users_collection: col.objects.link(teil)
    pr = prisma(P2, hinten, vorn)
    me = _bool_mod(teil, pr, 'INTERSECT', 'EXACT', False); _ersetzen(teil, me); entfernen(pr)
    pr2 = prisma(polygon_versatz(P2, e.spiel * u), hinten - e.spiel * u, vorn)
    me = _bool_mod(ziel, pr2, 'DIFFERENCE', 'EXACT', False); _ersetzen(ziel, me); entfernen(pr2)
    if len(teil.data.polygons) == 0 or offen(teil) or offen(ziel):
        k1, k2 = offen(teil), offen(ziel)
        entfernen(teil); _ersetzen(ziel, sich.data.copy()); entfernen(sich)
        return None, f"Ausschneiden nicht sauber ({k1}/{k2} offene Kanten) – Umriss etwas ändern."
    # Krümel (abgeschnittene Spitzen außerhalb) entfernen
    isl = inseln(teil)
    if len(isl) > 1:
        isl.sort(key=len, reverse=True)
        bm = bmesh.new(); bm.from_mesh(teil.data); bm.faces.ensure_lookup_table()
        behalten = set(isl[0])
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in behalten], context='FACES')
        bm.to_mesh(teil.data); bm.free()
    teil["tw_p"] = [float(x) for x in c]; teil["tw_n"] = [float(x) for x in n]; teil["tw_partner"] = ziel.name
    kurve.hide_set(True)
    return teil, f"Bereich ausgeschnitten: {tiefe_mm:.1f} mm tief, {e.spiel:.2f} mm Spiel."


# ---------------------------------------------------------------- Zeichnen (Vorschau)

_shader = {}
def _sh(name):
    if name not in _shader:
        try:
            _shader[name] = gpu.shader.from_builtin(name)
        except Exception:
            _shader[name] = gpu.shader.from_builtin('UNIFORM_COLOR')
    return _shader[name]


def _zeichne(op):
    reg = bpy.context.region
    gpu.state.depth_test_set('NONE'); gpu.state.blend_set('ALPHA')
    if op.modus == 'RING':
        pts = [tuple(p) for p in op.vorschau] if op.vorschau is not None else []
        linie = pts + pts[:1]
    else:
        pts = [tuple(p) for p in op.punkte]
        linie = pts + ([tuple(op.maus3d)] if op.maus3d is not None and pts else [])
    if len(linie) >= 2:
        sh = _sh('POLYLINE_UNIFORM_COLOR')
        b = batch_for_shader(sh, 'LINE_STRIP', {"pos": linie})
        sh.bind()
        try:
            sh.uniform_float("viewportSize", (reg.width, reg.height)); sh.uniform_float("lineWidth", 3.0)
        except Exception:
            pass
        sh.uniform_float("color", (1.0, 0.25, 0.1, 1.0)); b.draw(sh)
    if op.modus != 'RING' and pts:
        sh = _sh('POINT_UNIFORM_COLOR')
        gpu.state.point_size_set(10.0)
        b = batch_for_shader(sh, 'POINTS', {"pos": pts})
        sh.bind(); sh.uniform_float("color", (1.0, 0.9, 0.1, 1.0)); b.draw(sh)
        gpu.state.point_size_set(1.0)
    gpu.state.depth_test_set('LESS_EQUAL'); gpu.state.blend_set('NONE')


class TW_OT_zeichnen(bpy.types.Operator):
    """Schnittlinie auf das Modell zeichnen.
    Punkte: Klicken setzt Punkte, Enter schließt, Rücktaste nimmt den letzten weg.
    Ring: Ring folgt der Maus, Tab = waagerecht/senkrecht, Q/E = kippen, Klick = übernehmen.
    Esc bricht ab"""
    bl_idname = "teilwerk.zeichnen"
    bl_label = "Linie zeichnen"
    bl_options = {'REGISTER', 'UNDO'}

    modus: EnumProperty(items=[('PUNKTE', "Punkte", ""), ('RING', "Ring", ""), ('BEREICH', "Bereich", "")], default='PUNKTE')

    def invoke(self, ctx, event):
        e = einst(ctx)
        ziel = e.ziel or (ctx.active_object if ctx.active_object and ctx.active_object.type == 'MESH' else None)
        if not ziel or ctx.area.type != 'VIEW_3D':
            self.report({'ERROR'}, "Erst ein Modell als Ziel wählen (in der 3D-Ansicht)."); return {'CANCELLED'}
        e.ziel = ziel
        ctx.window.cursor_set('WAIT')
        self.bvh, self.V, self.T = bvh_welt(ziel)
        ctx.window.cursor_set('CROSSHAIR')
        self.punkte = []; self.maus3d = None; self.vorschau = None
        self.achsen = [np.array([0, 0, 1.0]), np.array([1.0, 0, 0]), np.array([0, 1.0, 0])]
        self.achse_i = 0; self.kipp = 0.0; self.letzt = 0.0; self.treffer = None
        self._h = bpy.types.SpaceView3D.draw_handler_add(_zeichne, (self,), 'WINDOW', 'POST_VIEW')
        ctx.window_manager.modal_handler_add(self)
        hilfe = {"PUNKTE": "Klick: Punkt · Enter: schließen · Rücktaste: zurück · Esc: abbrechen",
                 "BEREICH": "Umriss klicken · Enter: schließen · Rücktaste: zurück · Esc: abbrechen",
                 "RING": "Maus über die Stelle · Tab: waagerecht/senkrecht · Q/E: kippen · Klick: übernehmen · Esc"}[self.modus]
        ctx.workspace.status_text_set(hilfe)
        return {'RUNNING_MODAL'}

    def strahl(self, ctx, event):
        reg, rv3d = ctx.region, ctx.region_data
        xy = (event.mouse_region_x, event.mouse_region_y)
        o = view3d_utils.region_2d_to_origin_3d(reg, rv3d, xy)
        d = view3d_utils.region_2d_to_vector_3d(reg, rv3d, xy)
        return self.bvh.ray_cast(o, d)

    def ring_normale(self, ctx):
        n = self.achsen[self.achse_i].copy()
        if self.kipp:
            sicht = np.array(ctx.region_data.view_rotation @ Vector((0, 0, -1)))
            ax = np.cross(n, sicht)
            if np.linalg.norm(ax) < 1e-6: ax = rahmen(n)[0]
            ax /= np.linalg.norm(ax)
            n = np.array(Matrix.Rotation(math.radians(self.kipp), 3, Vector(ax)) @ Vector(n))
        return n / np.linalg.norm(n)

    def ring_aktualisieren(self, ctx):
        if self.treffer is None: return
        self.vorschau = ebenen_schleife(self.V, self.T, np.array(self.treffer), self.ring_normale(ctx), np.array(self.treffer))

    def ende(self, ctx):
        bpy.types.SpaceView3D.draw_handler_remove(self._h, 'WINDOW')
        ctx.workspace.status_text_set(None)
        ctx.window.cursor_set('DEFAULT')
        ctx.area.tag_redraw()

    def modal(self, ctx, event):
        ctx.area.tag_redraw()
        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM'} or \
           event.type.startswith('NDOF') or (event.type.startswith('NUMPAD') and event.type not in {'NUMPAD_ENTER'}):
            return {'PASS_THROUGH'}
        if event.type == 'MOUSEMOVE':
            h = self.strahl(ctx, event)
            self.maus3d = np.array(h[0]) if h[0] is not None else None
            if self.modus == 'RING' and h[0] is not None and time.time() - self.letzt > 0.08:
                self.treffer = np.array(h[0]); self.letzt = time.time(); self.ring_aktualisieren(ctx)
            return {'RUNNING_MODAL'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        if event.type == 'ESC':
            self.ende(ctx); return {'CANCELLED'}
        if self.modus == 'RING':
            if event.type == 'TAB':
                self.achse_i = (self.achse_i + 1) % 3; self.ring_aktualisieren(ctx)
            elif event.type in {'Q', 'E'}:
                self.kipp += 5 if event.type == 'E' else -5; self.ring_aktualisieren(ctx)
            elif event.type == 'LEFTMOUSE' and self.vorschau is not None:
                self.ende(ctx); return self.ring_fertig(ctx)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE':
            h = self.strahl(ctx, event)
            if h[0] is not None: self.punkte.append(np.array(h[0]))
        elif event.type == 'BACK_SPACE' and self.punkte:
            self.punkte.pop()
        elif event.type in {'RET', 'NUMPAD_ENTER'}:
            if len(self.punkte) < 3:
                self.report({'WARNING'}, "Mindestens 3 Punkte setzen."); return {'RUNNING_MODAL'}
            self.ende(ctx)
            name = "TW_Bereich_Umriss" if self.modus == 'BEREICH' else "TW_Kurve"
            ob = kurve_obj(name, self.punkte, {"teilwerk_kurve": self.modus})
            einst(ctx).kurve = ob
            self.report({'INFO'}, "Linie fertig. Jetzt „Entlang Linie teilen“." if self.modus == 'PUNKTE' else "Umriss fertig. Jetzt „Bereich ausschneiden“.")
            return {'FINISHED'}
        return {'RUNNING_MODAL'}

    def ring_fertig(self, ctx):
        """Ring -> Schnittebene (planar, robust) im Teilwerk-Ablauf."""
        e = einst(ctx)
        L = self.vorschau; n = self.ring_normale(ctx); c = L.mean(0)
        e1, e2 = rahmen(n)
        x = (L - c) @ e1; y = (L - c) @ e2
        rand = mm(ctx, 1.0)
        mx, my = (x.max() + x.min()) / 2, (y.max() + y.min()) / 2
        hx, hy = (x.max() - x.min()) / 2 + rand, (y.max() - y.min()) / 2 + rand
        mitte = c + mx * e1 + my * e2
        radius = max(hx, hy)
        n = n * seite_kleiner(self.V, mitte, n, radius)
        e1, e2 = rahmen(n)
        x = (L - mitte) @ e1; y = (L - mitte) @ e2
        hx, hy = np.abs(x).max() + rand, np.abs(y).max() + rand
        if e.schnitt and e.schnitt.name in bpy.data.objects:
            entfernen(e.schnitt)
        bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
        ob = neues_objekt("TW_Schnitt", bm); bm.free()
        M = Matrix((list(e1 * 2 * hx) + [0], list(e2 * 2 * hy) + [0], list(n) + [0], [0, 0, 0, 1])).transposed()
        M.translation = Vector(list(mitte))
        ob.matrix_world = M
        ob.display_type = 'WIRE'; ob.show_in_front = True; ob.hide_render = True
        ob["teilwerk_ebene"] = 1
        e.schnitt = ob
        for o in ctx.selected_objects: o.select_set(False)
        ob.select_set(True); ctx.view_layer.objects.active = ob
        self.report({'INFO'}, "Ring übernommen. Pfeil zeigt zum abgetrennten Teil – sonst „Richtung umdrehen“. Dann „Teilen“.")
        return {'FINISHED'}


class TW_OT_kurve_teilen(bpy.types.Operator):
    """Modell entlang der gezeichneten Linie in zwei Teile trennen (mit Zapfen, wenn gewählt)"""
    bl_idname = "teilwerk.kurve_teilen"
    bl_label = "Entlang Linie teilen"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, ctx):
        e = einst(ctx)
        if not e.ziel or not e.kurve:
            self.report({'ERROR'}, "Erst Ziel wählen und eine Linie zeichnen."); return {'CANCELLED'}
        teil, msg = schnitt_entlang(ctx, e.ziel, e.kurve, e.name_teil, verbinder=(e.verbinder == 'ZAPFEN'))
        if teil is None:
            self.report({'ERROR'}, msg); return {'CANCELLED'}
        for o in ctx.selected_objects: o.select_set(False)
        teil.select_set(True); ctx.view_layer.objects.active = teil
        self.report({'WARNING'} if msg.startswith("Achtung") else {'INFO'}, msg)
        return {'FINISHED'}


class TW_OT_kurve_umdrehen(bpy.types.Operator):
    """Andere Seite der Linie abtrennen"""
    bl_idname = "teilwerk.kurve_umdrehen"
    bl_label = "Seite wechseln"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, ctx):
        k = einst(ctx).kurve
        if not k:
            return {'CANCELLED'}
        if not k.get("tw_seite"):
            ziel = einst(ctx).ziel
            V, _ = welt_arrays(ziel); L = kurven_punkte(k); c, n = ebene_fit(L)
            k["tw_seite"] = seite_kleiner(V, c, n, float(np.linalg.norm(L - c, axis=1).max()))
        k["tw_seite"] = -k["tw_seite"]
        self.report({'INFO'}, "Seite gewechselt.")
        return {'FINISHED'}


class TW_OT_bereich(bpy.types.Operator):
    """Umrandeten Bereich (z. B. Auge, Nase) mit der eingestellten Tiefe als eigenes Steckteil ausschneiden"""
    bl_idname = "teilwerk.bereich"
    bl_label = "Bereich ausschneiden"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, ctx):
        e = einst(ctx)
        if not e.ziel or not e.kurve:
            self.report({'ERROR'}, "Erst Ziel wählen und einen Umriss zeichnen."); return {'CANCELLED'}
        teil, msg = bereich_ausschneiden(ctx, e.ziel, e.kurve, e.bereich_tiefe, e.name_teil)
        if teil is None:
            self.report({'ERROR'}, msg); return {'CANCELLED'}
        for o in ctx.selected_objects: o.select_set(False)
        teil.select_set(True); ctx.view_layer.objects.active = teil
        self.report({'INFO'}, msg)
        return {'FINISHED'}


# ---------------------------------------------------------------- Import / Netz / STL

class TW_OT_import(bpy.types.Operator):
    """STL, OBJ, GLB/GLTF oder FBX öffnen, auf Größe bringen und als Ziel setzen"""
    bl_idname = "teilwerk.oeffnen"
    bl_label = "Modell öffnen"
    bl_options = {'REGISTER', 'UNDO'}

    filepath: StringProperty(subtype='FILE_PATH')
    filter_glob: StringProperty(default="*.stl;*.obj;*.glb;*.gltf;*.fbx", options={'HIDDEN'})

    def invoke(self, ctx, event):
        ctx.window_manager.fileselect_add(self); return {'RUNNING_MODAL'}

    def execute(self, ctx):
        e = einst(ctx)
        ext = os.path.splitext(self.filepath)[1].lower()
        vorher = set(bpy.data.objects)
        if ext == ".stl": bpy.ops.wm.stl_import(filepath=self.filepath)
        elif ext == ".obj": bpy.ops.wm.obj_import(filepath=self.filepath)
        elif ext in (".glb", ".gltf"): bpy.ops.import_scene.gltf(filepath=self.filepath)
        elif ext == ".fbx": bpy.ops.import_scene.fbx(filepath=self.filepath)
        else:
            self.report({'ERROR'}, "Format nicht unterstützt."); return {'CANCELLED'}
        neu = [o for o in bpy.data.objects if o not in vorher and o.type == 'MESH']
        if not neu:
            self.report({'ERROR'}, "Keine Netze gefunden."); return {'CANCELLED'}
        for o in ctx.selected_objects: o.select_set(False)
        for o in neu: o.select_set(True)
        ctx.view_layer.objects.active = neu[0]
        if len(neu) > 1: bpy.ops.object.join()
        ob = ctx.view_layer.objects.active
        bpy.ops.object.parent_clear(type='CLEAR_KEEP_TRANSFORM')
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        verschweissen(ob)
        if e.groesse_cm > 0:
            ziel_einh = mm(ctx, e.groesse_cm * 10.0)
            f = ziel_einh / max(max(ob.dimensions), 1e-12)
            ob.scale = (f, f, f)
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
        ob.name = os.path.splitext(os.path.basename(self.filepath))[0]
        e.ziel = ob
        for a in (ctx.screen.areas if ctx.screen else []):
            if a.type == 'VIEW_3D':
                with ctx.temp_override(area=a, region=[r for r in a.regions if r.type == 'WINDOW'][0]):
                    bpy.ops.view3d.view_selected()
        d = [x * e.mm_pro_einheit for x in ob.dimensions]
        self.report({'INFO'}, f"{ob.name}: {len(ob.data.polygons)} Flächen, {d[0]:.0f} × {d[1]:.0f} × {d[2]:.0f} mm")
        return {'FINISHED'}


class TW_OT_verkleinern(bpy.types.Operator):
    """Netz verkleinern (weniger Dreiecke), damit schwere KI-Modelle flüssig laufen"""
    bl_idname = "teilwerk.verkleinern"
    bl_label = "Netz verkleinern"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, ctx):
        e = einst(ctx); ob = e.ziel
        if not ob:
            self.report({'ERROR'}, "Kein Ziel."); return {'CANCELLED'}
        vor = len(ob.data.polygons)
        sich = sicherung(ob, "_vor_Verkleinern")
        ziel_n = e.ziel_dreiecke * 1000
        verh = min(1.0, ziel_n / max(1, sum(len(p.vertices) - 2 for p in ob.data.polygons)))
        if verh >= 0.999:
            entfernen(sich); self.report({'INFO'}, "Netz ist schon klein genug."); return {'CANCELLED'}
        m = ob.modifiers.new("TW_Dezimieren", 'DECIMATE'); m.ratio = verh; m.use_collapse_triangulate = True
        dg = ctx.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        ob.modifiers.remove(m); _ersetzen(ob, me)
        k = offen(ob)
        self.report({'INFO'} if k == 0 else {'WARNING'},
                    f"{vor} → {len(ob.data.polygons)} Flächen" + ("" if k == 0 else f", Achtung {k} offene Kanten") +
                    f". Original gesichert als {sich.name}.")
        return {'FINISHED'}


class TW_OT_stl_alle(bpy.types.Operator):
    """Alle sichtbaren Teile einzeln als STL (in mm) in den gewählten Ordner exportieren"""
    bl_idname = "teilwerk.stl_alle"
    bl_label = "Alle Teile als STL"

    def execute(self, ctx):
        e = einst(ctx)
        ordner = bpy.path.abspath(e.stl_ordner)
        if not ordner:
            self.report({'ERROR'}, "Ordner wählen."); return {'CANCELLED'}
        os.makedirs(ordner, exist_ok=True)
        teile = [o for o in ctx.view_layer.objects if o.type == 'MESH' and o.visible_get()
                 and not o.name.startswith("TW_") and "teilwerk_ebene" not in o]
        if not teile:
            self.report({'ERROR'}, "Keine sichtbaren Teile."); return {'CANCELLED'}
        sel = list(ctx.selected_objects); akt = ctx.view_layer.objects.active
        namen = []
        for o in teile:
            for s in ctx.selected_objects: s.select_set(False)
            o.select_set(True); ctx.view_layer.objects.active = o
            name = "".join(ch if (ch.isalnum() or ch in " ._-") else "_" for ch in o.name)
            pfad = os.path.join(ordner, name + ".stl")
            bpy.ops.wm.stl_export(filepath=pfad, export_selected_objects=True, global_scale=e.mm_pro_einheit,
                                  use_scene_unit=False, apply_modifiers=True, ascii_format=False)
            namen.append(name)
        for s in ctx.selected_objects: s.select_set(False)
        for s in sel: s.select_set(True)
        ctx.view_layer.objects.active = akt
        self.report({'INFO'}, f"{len(namen)} STL-Dateien gespeichert in {ordner}")
        return {'FINISHED'}


klassen = (TW_OT_zeichnen, TW_OT_kurve_teilen, TW_OT_kurve_umdrehen, TW_OT_bereich,
           TW_OT_import, TW_OT_verkleinern, TW_OT_stl_alle)


def panel_oben(L, e):
    b = L.box(); b.label(text="0  Modell", icon='IMPORT')
    b.prop(e, "groesse_cm")
    b.operator("teilwerk.oeffnen", icon='FILE_FOLDER')
    r = b.row(); r.prop(e, "ziel_dreiecke"); r.operator("teilwerk.verkleinern", text="", icon='MOD_DECIM')


def panel_schnitt(b, e):
    r = b.row(align=True)
    r.operator("teilwerk.zeichnen", text="Punkte", icon='CURVE_PATH').modus = 'PUNKTE'
    r.operator("teilwerk.zeichnen", text="Ring", icon='MESH_CIRCLE').modus = 'RING'
    b.prop(e, "kurve")
    r = b.row(align=True)
    r.operator("teilwerk.kurve_teilen", icon='MOD_EXPLODE')
    r.operator("teilwerk.kurve_umdrehen", text="", icon='ARROW_LEFTRIGHT')


def panel_bereich(L, e):
    b = L.box(); b.label(text="Bereich ausschneiden (Augen, Nase …)", icon='SELECT_SUBTRACT')
    b.operator("teilwerk.zeichnen", text="Umriss zeichnen", icon='GREASEPENCIL').modus = 'BEREICH'
    b.prop(e, "bereich_tiefe")
    b.operator("teilwerk.bereich", icon='MOD_BOOLEAN')


def panel_stl(b, e):
    b.prop(e, "stl_ordner")
    b.operator("teilwerk.stl_alle", icon='EXPORT')
