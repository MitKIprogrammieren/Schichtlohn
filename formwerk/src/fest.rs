//! Fester Schnittkern auf Basis von Manifold (manifold3d).
//!
//! Der Ebenenschnitt (Ebene, Mehrfach, Auto) läuft hierüber: Manifold schneidet exakt und
//! liefert garantiert geschlossene Teile. Zapfen, Taschen, Magnetlöcher und Nummern werden
//! als echte Körper angefügt bzw. abgezogen statt als Flächen eingeflickt.
//! Ist das Ausgangsmodell selbst nicht geschlossen (kaputte Download-STL), liefert
//! `zu_manifold` None und der bisherige Weg wird benutzt.
use crate::mesh::{Mesh, V3};
use crate::section::{P2, Poly};
use manifold_csg::{CrossSection, FillRule, Manifold};
use std::collections::HashMap;

/// Überstand, mit dem Zapfen in den Körper bzw. Taschen über die Schnittfläche hinaus reichen,
/// damit sich keine Flächen genau decken.
const UEBERSTAND: f64 = 0.3;

/// Dreieckssuppe → Manifold. None, wenn das Netz nicht geschlossen ist.
pub fn zu_manifold(m: &Mesh) -> Option<Manifold> {
    if m.tris.len() < 4 {
        return None;
    }
    let mut index: HashMap<[i64; 3], u64> = HashMap::with_capacity(m.tris.len());
    let mut verts: Vec<f64> = Vec::with_capacity(m.tris.len() * 3);
    let mut tris: Vec<u64> = Vec::with_capacity(m.tris.len() * 3);
    for t in &m.tris {
        let mut ids = [0u64; 3];
        for (k, p) in t.iter().enumerate() {
            let key = [(p[0] * 1e6).round() as i64, (p[1] * 1e6).round() as i64, (p[2] * 1e6).round() as i64];
            ids[k] = *index.entry(key).or_insert_with(|| {
                verts.extend_from_slice(p);
                (verts.len() / 3 - 1) as u64
            });
        }
        if ids[0] == ids[1] || ids[1] == ids[2] || ids[0] == ids[2] {
            continue;
        }
        tris.extend_from_slice(&ids);
    }
    let mf = match Manifold::from_mesh_f64(&verts, 3, &tris) {
        Ok(x) => x,
        Err(e) => {
            eprintln!("Fester Kern nicht möglich ({e}) – bisheriger Weg");
            return None;
        }
    };
    if mf.status().is_err() || mf.is_empty() || mf.volume() <= 0.0 {
        eprintln!("Fester Kern: Netz nicht geschlossen – bisheriger Weg");
        return None;
    }
    Some(mf)
}

/// Netz für Speichern/Export säubern: Ist es schon sauber geschlossen, bleibt es unverändert.
/// Sonst Rechen-Splitter zusammenlegen (bisheriger Weg bei Band/Linie/Naht).
pub fn sauber(m: &Mesh) -> Mesh {
    if geschlossen(m) { m.clone() } else { m.aufraeumen() }
}

/// Jede Kante genau zweimal, gegenläufig (Punkte auf 1e-7 mm genau verglichen)
fn geschlossen(m: &Mesh) -> bool {
    let k = |p: &V3| [(p[0] * 1e7).round() as i64, (p[1] * 1e7).round() as i64, (p[2] * 1e7).round() as i64];
    let mut kanten: HashMap<([i64; 3], [i64; 3]), i32> = HashMap::with_capacity(m.tris.len() * 3);
    for t in &m.tris {
        for i in 0..3 {
            let (a, b) = (k(&t[i]), k(&t[(i + 1) % 3]));
            if a == b {
                return false;
            }
            *kanten.entry((a, b)).or_default() += 1;
        }
    }
    kanten.iter().all(|(&(a, b), &n)| n == 1 && kanten.get(&(b, a)) == Some(&1))
}

/// Kanten unter 1 µm fasst Manifold vorher zusammen: sonst fallen ihre Endpunkte beim
/// Speichern als STL (32-Bit-Zahlen) zusammen, und das Teil wäre undicht.
pub fn zu_mesh(m: &Manifold) -> Mesh {
    let m = m.simplify(1e-3);
    let (v, n, idx) = m.to_mesh_f64();
    let p = |i: u64| -> V3 {
        let i = i as usize * n;
        [v[i], v[i + 1], v[i + 2]]
    };
    Mesh { tris: idx.chunks(3).map(|c| [p(c[0]), p(c[1]), p(c[2])]).collect() }
}

/// Punkte, die (fast) auf z = val liegen, genau darauf setzen – der restliche Code erkennt
/// Schnittflächen an z == val.
pub fn einrasten(m: &mut Mesh, val: f64) {
    for t in m.tris.iter_mut() {
        for p in t.iter_mut() {
            if (p[2] - val).abs() < 1e-6 {
                p[2] = val;
            }
        }
    }
}

/// Netz in der Ebene z = val zerteilen → (unten, oben). None, wenn Manifold nicht geht.
pub fn teilen(m: &Mesh, val: f64) -> Option<(Manifold, Manifold)> {
    let mf = zu_manifold(m)?;
    let (oben, unten) = mf.split_by_plane([0.0, 0.0, 1.0], val);
    if oben.is_empty() || unten.is_empty() {
        return None;
    }
    Some((unten, oben))
}

/// Gerader Körper aus einem Umriss: beginnt bei z0 mit dem Umriss, endet bei z1 mit dem
/// um `center` skalierten Umriss (Kegelform bei Skalierung ≠ 1).
fn prisma(ring: &[P2], center: P2, z0: f64, z1: f64, skal_ende: f64) -> Manifold {
    let lokal: Vec<[f64; 2]> = ring.iter().map(|p| [p[0] - center[0], p[1] - center[1]]).collect();
    let cs = CrossSection::from_polygons_with_fill_rule(&[lokal], FillRule::EvenOdd);
    let h = (z1 - z0).abs().max(1e-3);
    let s = skal_ende.max(0.01);
    let mut k = Manifold::extrude_with_options(&cs, h, 0, 0.0, s, s);
    if z1 < z0 {
        k = k.mirror([0.0, 0.0, 1.0]);
    }
    k.translate(center[0], center[1], z0)
}

/// Fläche (mit Löchern) als Körper von z0 bis z1
fn platte(g: &Poly, z0: f64, z1: f64) -> Manifold {
    let mut ringe = vec![g.outer.clone()];
    ringe.extend(g.holes.iter().cloned());
    let cs = CrossSection::from_polygons_with_fill_rule(&ringe, FillRule::EvenOdd);
    let (a, b) = if z0 < z1 { (z0, z1) } else { (z1, z0) };
    Manifold::extrude(&cs, (b - a).max(1e-3)).translate(0.0, 0.0, a)
}

/// Ein Verbinder an einer Fuge (Werte wie im bisherigen Kern)
pub struct Zapfen<'a> {
    pub center: P2,
    pub ring_lo: &'a [P2],
    pub ring_hi: &'a [P2],
    /// > 0 Tasche, < 0 Zapfen; Länge
    pub ext_lo: f64,
    pub ext_hi: f64,
    pub es_lo: f64,
    pub es_hi: f64,
}

/// Zapfen/Taschen und Nummern an beiden Teilen anbringen.
/// Unteres Teil: Zapfen wächst nach +z, Tasche geht nach −z; oberes Teil umgekehrt.
pub fn verbinden(lo: &mut Manifold, hi: &mut Manifold, val: f64, zapfen: &[Zapfen], glyph_lo: &[Poly], glyph_hi: &[Poly], tiefe: f64) {
    let mut lo_dazu = Vec::new();
    let mut lo_weg = Vec::new();
    let mut hi_dazu = Vec::new();
    let mut hi_weg = Vec::new();
    for z in zapfen {
        let l = z.ext_lo.abs();
        if z.ext_lo < 0.0 {
            lo_dazu.push(prisma(z.ring_lo, z.center, val - UEBERSTAND, val + l, z.es_lo));
        } else if l > 0.0 {
            lo_weg.push(prisma(z.ring_lo, z.center, val + UEBERSTAND, val - l, z.es_lo));
        }
        let l = z.ext_hi.abs();
        if z.ext_hi < 0.0 {
            hi_dazu.push(prisma(z.ring_hi, z.center, val + UEBERSTAND, val - l, z.es_hi));
        } else if l > 0.0 {
            hi_weg.push(prisma(z.ring_hi, z.center, val - UEBERSTAND, val + l, z.es_hi));
        }
    }
    for g in glyph_lo {
        lo_weg.push(platte(g, val + UEBERSTAND, val - tiefe));
    }
    for g in glyph_hi {
        hi_weg.push(platte(g, val - UEBERSTAND, val + tiefe));
    }
    let anwenden = |m: &Manifold, dazu: Vec<Manifold>, weg: Vec<Manifold>| -> Manifold {
        let mut r = m.clone();
        if !dazu.is_empty() {
            let mut alle = vec![r];
            alle.extend(dazu);
            r = Manifold::batch_union(&alle);
        }
        if !weg.is_empty() {
            r = r.difference(&Manifold::batch_union(&weg));
        }
        r
    };
    *lo = anwenden(lo, lo_dazu, lo_weg);
    *hi = anwenden(hi, hi_dazu, hi_weg);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::section::circle;

    fn wuerfel() -> Mesh {
        zu_mesh(&Manifold::cube(40.0, 30.0, 20.0, true))
    }

    #[test]
    fn schnitt_ist_dicht_und_volumen_stimmt() {
        let (lo, hi) = teilen(&wuerfel(), 1.234).unwrap();
        assert!((lo.volume() + hi.volume() - 40.0 * 30.0 * 20.0).abs() < 1e-6);
        assert!(lo.genus() == 0 && hi.genus() == 0);
    }

    #[test]
    fn zapfen_und_tasche() {
        let (mut lo, mut hi) = teilen(&wuerfel(), 0.0).unwrap();
        let (v_lo, v_hi) = (lo.volume(), hi.volume());
        let r = circle([0.0, 0.0], 3.0, 32);
        let r2 = circle([0.0, 0.0], 3.2, 32);
        let z = Zapfen { center: [0.0, 0.0], ring_lo: &r, ring_hi: &r2, ext_lo: -5.0, ext_hi: 5.3, es_lo: 1.0, es_hi: 1.0 };
        verbinden(&mut lo, &mut hi, 0.0, &[z], &[], &[], 0.6);
        assert!(lo.volume() > v_lo + 100.0, "Zapfen fehlt");
        assert!(hi.volume() < v_hi - 100.0, "Tasche fehlt");
        assert!(lo.status().is_ok() && hi.status().is_ok());
    }

    #[test]
    fn offenes_netz_geht_nicht() {
        let mut m = wuerfel();
        m.tris.pop();
        assert!(zu_manifold(&m).is_none());
    }
}
