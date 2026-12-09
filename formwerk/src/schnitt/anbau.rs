//! Verbinder als echte Körper an eine fertige Fuge anbauen – nach dem Vorbild von Cleave.
//!
//! Nach dem Schnitt liegen beide Teile dicht vor. Hier werden Zapfen (rund, eckig, D, Schwalbe …),
//! Dübel, Stabkanal, Magnettaschen, Kugelgelenke und Stöpsel per Manifold angesetzt bzw.
//! ausgespart. Jeder Verbinder lebt in einem eigenen Rahmen: z zeigt von Teil a nach Teil b,
//! der Ursprung liegt auf der Schnittfläche. Das klappt so auch bei gebogenen Nähten.
use super::{Fuge, Rahmen, Stand, form_ausdehnung, form_ring, innen_radius, stellen};
use crate::fest::{zu_manifold, zu_mesh};
use crate::mesh::{Mesh, V3, add, cross, dot, mul, norm, sub};
use crate::section::{self, P2, Poly};
use anyhow::{Result, bail};
use manifold_csg::{CrossSection, FillRule, JoinType, Manifold};
use serde::{Deserialize, Serialize};
use std::sync::Arc;

/// Überstand, damit sich keine Flächen genau decken
const UEB: f64 = 0.3;
/// Mindestwand um einen Verbinder herum
const WAND: f64 = 1.2;

#[derive(Deserialize, Serialize, Clone, Debug)]
#[serde(default)]
pub struct Anbau {
    /// zapfen | duebel | stab | magnet | kugel | kugel2 | stoepsel | keine
    pub art: String,
    /// rund | eckig | d | schwalbe | kreuz | sechs | stern | kegel
    pub form: String,
    /// Durchmesser (mm), 0 = automatisch
    pub d: f64,
    /// Tiefe je Seite (mm), 0 = automatisch
    pub laenge: f64,
    pub spiel: f64,
    /// Anzahl, 0 = automatisch
    pub anzahl: usize,
    /// Zapfen und Loch tauschen
    pub tauschen: bool,
    /// eigene Lage der Verbinder (Welt), sonst automatisch
    pub mitte: Option<Vec<V3>>,
    pub magnet_d: f64,
    pub magnet_h: f64,
    /// Stab-Durchmesser (z. B. 3 mm Messing oder Carbon)
    pub stab_d: f64,
    /// Kugelgelenk: Schlitze in der Pfanne, damit sie federt
    pub schlitze: bool,
    /// Stöpsel: Ringe, Fase an der Spitze (mm), Neigung (Grad), Wand zum Rand (mm)
    pub ringe: usize,
    pub fase: f64,
    pub neigung: f64,
    pub rand: f64,
}

impl Default for Anbau {
    fn default() -> Self {
        Anbau {
            art: "zapfen".into(),
            form: "rund".into(),
            d: 0.0,
            laenge: 0.0,
            spiel: 0.15,
            anzahl: 0,
            tauschen: false,
            mitte: None,
            magnet_d: 6.0,
            magnet_h: 3.0,
            stab_d: 3.0,
            schlitze: true,
            ringe: 0,
            fase: 0.5,
            neigung: 0.0,
            rand: 0.8,
        }
    }
}

pub fn art_name(a: &Anbau) -> String {
    let form = match a.form.as_str() {
        "eckig" => "eckig",
        "d" => "D-Form",
        "schwalbe" => "Schwalbenschwanz",
        "kreuz" => "Kreuz",
        "sechs" => "Sechskant",
        "stern" => "Stern",
        "kegel" => "Kegel",
        _ => "rund",
    };
    match a.art.as_str() {
        "duebel" => "Dübel".into(),
        "stab" => "Stab".into(),
        "magnet" => format!("Magnet {}×{}", a.magnet_d, a.magnet_h),
        "kugel" => "Kugelgelenk".into(),
        "kugel2" => "Doppelkugel".into(),
        "stoepsel" => "Stöpsel".into(),
        "keine" => "keiner".into(),
        _ => format!("Zapfen {form}"),
    }
}

/// Umriss einer Profilform (um c, Radius r, um g vergrößert)
fn profil(form: &str, c: P2, r: f64, g: f64) -> Vec<P2> {
    match form {
        "d" => {
            // Kreis mit einer flachen Seite (verdrehsicher)
            let rr = r + g;
            let flach = r * 0.55 + g;
            let mut v = Vec::new();
            for i in 0..40 {
                let a = i as f64 / 40.0 * std::f64::consts::TAU;
                let p = [rr * a.cos(), rr * a.sin()];
                v.push([p[0].min(flach), p[1]]);
            }
            v.dedup_by(|a, b| (a[0] - b[0]).abs() < 1e-9 && (a[1] - b[1]).abs() < 1e-9);
            v.into_iter().map(|p| [c[0] + p[0], c[1] + p[1]]).collect()
        }
        "schwalbe" => {
            // Trapez: außen breit, innen schmal
            let (w1, w2, h) = (r + g, 0.55 * r + g, r + g);
            vec![[c[0] - w2, c[1] - h], [c[0] + w2, c[1] - h], [c[0] + w1, c[1] + h], [c[0] - w1, c[1] + h]]
        }
        _ => form_ring(form, c, r, g),
    }
}

fn profil_ausdehnung(form: &str, r: f64) -> f64 {
    match form {
        "schwalbe" => r * 1.415,
        "d" => r,
        _ => form_ausdehnung(form, r),
    }
}

fn querschnitt(ring: &[P2]) -> CrossSection {
    CrossSection::from_polygons_with_fill_rule(&[ring.to_vec()], FillRule::EvenOdd)
}

/// Gerader Körper von z0 bis z1 (lokal), Ende um `skal` skaliert
fn prisma(ring: &[P2], z0: f64, z1: f64, skal: f64) -> Manifold {
    let cs = querschnitt(ring);
    let h = (z1 - z0).abs().max(1e-3);
    let mut k = Manifold::extrude_with_options(&cs, h, 0, 0.0, skal.max(0.01), skal.max(0.01));
    if z1 < z0 {
        k = k.mirror([0.0, 0.0, 1.0]);
    }
    k.translate(0.0, 0.0, z0)
}

/// Rahmen eines Verbinders: Ursprung o, z = n
struct Lage {
    o: V3,
    u: V3,
    v: V3,
    n: V3,
}

impl Lage {
    fn neu(o: V3, n: V3, u0: V3) -> Self {
        let n = norm(n);
        let mut u = sub(u0, mul(n, dot(u0, n)));
        if dot(u, u) < 1e-12 {
            u = Rahmen::neu(n).u;
        }
        let u = norm(u);
        let v = cross(n, u);
        Lage { o, u, v, n }
    }
    fn mat(&self) -> [f64; 12] {
        [self.u[0], self.u[1], self.u[2], self.v[0], self.v[1], self.v[2], self.n[0], self.n[1], self.n[2], self.o[0], self.o[1], self.o[2]]
    }
    fn setzen(&self, m: &Manifold) -> Manifold {
        m.transform(&self.mat())
    }
}

/// Ebene einer Fuge: Rahmen, Höhe, Umriss in der Ebene
pub struct FugenEbene {
    pub rf: Rahmen,
    pub val: f64,
    pub poly: Poly,
}

pub fn fugen_ebene(f: &Fuge) -> FugenEbene {
    let rf = Rahmen::neu(f.normale);
    let pts: Vec<V3> = f.ring.iter().map(|p| rf.hin(*p)).collect();
    let val = if pts.is_empty() { rf.hin(f.punkt)[2] } else { pts.iter().map(|p| p[2]).sum::<f64>() / pts.len() as f64 };
    let mut outer: Vec<P2> = pts.iter().map(|p| [p[0], p[1]]).collect();
    if section::ring_area(&outer) < 0.0 {
        outer.reverse();
    }
    FugenEbene { rf, val, poly: Poly { outer, holes: vec![] } }
}

/// Trefferabstand eines Strahls im Körper (erster Austritt hinter `ab`)
fn frei(m: &Manifold, o: V3, dir: V3, ab: f64, bis: f64) -> f64 {
    let s = add(o, mul(dir, ab));
    let e = add(o, mul(dir, bis));
    // distance ist der Anteil der Strecke (0…1); nur Austritte zählen (Gravuren, Spalten überspringen)
    m.ray_cast(s, e)
        .iter()
        .filter(|h| dot(h.normal, dir) > 0.0)
        .map(|h| h.distance * (bis - ab) + ab)
        .filter(|d| *d > ab + 1e-4)
        .fold(f64::INFINITY, f64::min)
}

/// Punkt der echten Schnittfläche über/unter `p` (wichtig bei gebogenen Nähten)
fn auf_flaeche(a: &Manifold, p: V3, n: V3, spanne: f64) -> V3 {
    let s = sub(p, mul(n, spanne));
    let e = add(p, mul(n, spanne));
    let hits = a.ray_cast(s, e);
    // Austritt aus a in Richtung n, am nächsten bei p
    hits.iter()
        .filter(|h| dot(h.normal, n) > 0.3)
        .map(|h| h.position)
        .min_by(|x, y| crate::mesh::len(sub(*x, p)).partial_cmp(&crate::mesh::len(sub(*y, p))).unwrap())
        .unwrap_or(p)
}

/// Geplanter Verbinder (für die Vorschau)
#[derive(Serialize, Clone, Debug)]
pub struct Stelle {
    pub punkt: V3,
    pub normale: V3,
    /// größte Ausdehnung quer (mm)
    pub radius: f64,
    /// Länge in a- und b-Richtung (mm)
    pub tief_a: f64,
    pub tief_b: f64,
    pub passt: bool,
}

#[derive(Serialize, Clone, Debug, Default)]
pub struct Plan {
    pub stellen: Vec<Stelle>,
    pub hinweise: Vec<String>,
    /// nötige Stablänge (mm), nur bei „stab“
    pub stab_mm: f64,
}

struct Maße {
    r: f64,
    form: String,
}

fn masse(an: &Anbau, ir: f64) -> Maße {
    match an.art.as_str() {
        "magnet" => Maße { r: an.magnet_d.max(1.0) / 2.0 + an.spiel.max(0.1), form: "rund".into() },
        "stab" => Maße { r: an.stab_d.max(1.0) / 2.0 + an.spiel.max(0.1), form: "rund".into() },
        "kugel" | "kugel2" => {
            let r = if an.d > 0.0 { an.d / 2.0 } else { (ir * 0.42).clamp(2.0, 8.0) };
            Maße { r, form: "rund".into() }
        }
        _ => {
            let r = if an.d > 0.0 { an.d / 2.0 } else { (ir * 0.28).clamp(1.5, 5.0) };
            Maße { r, form: an.form.clone() }
        }
    }
}

/// Verbinder einer Fuge planen (Lage, Längen, Warnungen) – ohne etwas zu ändern
pub fn planen(st: &Stand, fuge: &Fuge, an: &Anbau) -> Result<Plan> {
    let ta = st.teile.iter().find(|t| t.nr == fuge.a).ok_or_else(|| anyhow::anyhow!("Teil {} fehlt", fuge.a))?;
    let tb = st.teile.iter().find(|t| t.nr == fuge.b).ok_or_else(|| anyhow::anyhow!("Teil {} fehlt", fuge.b))?;
    let (Some(ma), Some(mb)) = (zu_manifold(&ta.mesh), zu_manifold(&tb.mesh)) else {
        bail!("Ein Teil an dieser Fuge ist nicht dicht – bitte zuerst „Netz reparieren“.");
    };
    Ok(planen_mit(fuge, an, &ma, &mb, true))
}

fn planen_mit(fuge: &Fuge, an: &Anbau, ma: &Manifold, mb: &Manifold, flaeche_suchen: bool) -> Plan {
    let mut plan = Plan::default();
    if an.art == "keine" {
        return plan;
    }
    let fe = fugen_ebene(fuge);
    let n = norm(fuge.normale);
    let ir = innen_radius(&fe.poly);
    let m = masse(an, ir);
    let aus = profil_ausdehnung(&m.form, m.r) + an.spiel;
    if an.art == "stoepsel" {
        // Stöpsel: eine Stelle in der Mitte der Fläche
        let c = stellen(&fe.poly, 0.0, 1).first().copied().unwrap_or(fe.poly.outer[0]);
        let p = if flaeche_suchen { auf_flaeche(ma, fe.rf.her([c[0], c[1], fe.val]), n, 50.0) } else { fe.rf.her([c[0], c[1], fe.val]) };
        let tief = frei(ma, p, mul(n, -1.0), 0.05, 400.0);
        let l = if an.laenge > 0.0 { an.laenge } else { (2.0 * ir).clamp(3.0, 8.0) };
        let passt = tief > l + 0.8;
        if !passt {
            plan.hinweise.push(format!("Fuge {}: Für den Stöpsel ist der Körper nur {:.1} mm tief.", fuge.nr, tief));
        }
        plan.stellen.push(Stelle { punkt: p, normale: n, radius: ir, tief_a: l, tief_b: 0.0, passt });
        return plan;
    }
    let mut spots: Vec<P2> = match &an.mitte {
        Some(v) if !v.is_empty() => v.iter().map(|p| {
            let q = fe.rf.hin(*p);
            [q[0], q[1]]
        }).collect(),
        _ => {
            let want = if matches!(an.art.as_str(), "stab" | "kugel" | "kugel2") {
                1
            } else if an.anzahl > 0 {
                an.anzahl.min(12)
            } else {
                ((fe.poly.area() / 2500.0).sqrt().ceil() as usize).clamp(1, 6)
            };
            stellen(&fe.poly, aus + WAND, want)
        }
    };
    if spots.is_empty() {
        // zu schmal: trotzdem die beste Stelle zeigen (mit Warnung)
        spots = stellen(&fe.poly, 0.0, 1);
        plan.hinweise.push(format!("Fuge {}: Schnittfläche ist zu schmal für {} (Ø {:.1} mm).", fuge.nr, art_name(an), 2.0 * m.r));
    }
    let mut stab = 0.0f64;
    for c in spots {
        let rand = fe.poly.boundary_dist(c) * if fe.poly.contains(c) { 1.0 } else { -1.0 };
        let p = if flaeche_suchen { auf_flaeche(ma, fe.rf.her([c[0], c[1], fe.val]), n, 50.0) } else { fe.rf.her([c[0], c[1], fe.val]) };
        let fa = frei(ma, p, mul(n, -1.0), 0.05, 400.0);
        let fb = frei(mb, p, n, 0.05, 400.0);
        let len0 = if an.laenge > 0.0 { an.laenge } else { (2.0 * m.r + 3.0).clamp(4.0, 14.0) };
        let (ta, tb, ok) = match an.art.as_str() {
            "magnet" => {
                let d = an.magnet_h.max(0.5) + 0.2;
                (d, d, fa > d + 0.8 && fb > d + 0.8)
            }
            "stab" => {
                let (a, b) = ((fa - 1.5).max(0.0), (fb - 1.5).max(0.0));
                stab += (a + b - 1.0).max(0.0);
                (a, b, a > 3.0 && b > 3.0)
            }
            "kugel" => {
                let r = m.r;
                (r, 2.0 * r + 1.0, fb > 2.0 * r + 1.0 + 1.2 && fa > 2.0)
            }
            "kugel2" => {
                let r = m.r;
                (2.0 * r, 2.0 * r, fa > 2.0 * r + 1.2 && fb > 2.0 * r + 1.2)
            }
            "duebel" => {
                let d = len0.min(fa - 1.5).min(fb - 1.5);
                (d, d, d >= 2.5)
            }
            _ => {
                let l = len0.min(fb - 1.6);
                let (a, b) = if an.tauschen { (l + 0.4, l) } else { (l, l + 0.4) };
                let frei_ok = if an.tauschen { fa - 1.6 >= 2.5 } else { l >= 2.5 };
                (a, b, frei_ok)
            }
        };
        let quer = rand >= aus + 0.6;
        if !quer {
            plan.hinweise.push(format!("Fuge {}: {} ragt aus dem Teil – kleiner machen oder verschieben.", fuge.nr, art_name(an)));
        } else if !ok {
            plan.hinweise.push(format!("Fuge {}: Teil zu dünn für {} an dieser Stelle.", fuge.nr, art_name(an)));
        }
        plan.stellen.push(Stelle { punkt: p, normale: n, radius: aus, tief_a: ta, tief_b: tb, passt: quer && ok });
    }
    if an.art == "stab" {
        plan.stab_mm = (stab * 10.0).round() / 10.0;
    }
    plan.hinweise.dedup();
    plan
}

/// Vorschau vor dem Schneiden: Verbinder an einem geplanten Ring im ganzen Modell
pub fn vorschau(ganz: &Manifold, punkt: V3, normale: V3, ring: &[V3], an: &Anbau) -> Plan {
    let f = Fuge { nr: 0, a: 0, b: 0, punkt, normale, ring: ring.to_vec(), verbinder: String::new(), anzahl: 0, gebogen: false };
    let mut p = planen_mit(&f, an, ganz, ganz, false);
    for h in p.hinweise.iter_mut() {
        *h = h.replacen("Fuge 0: ", "", 1);
    }
    p
}

/// Lose Teile, die mitgedruckt werden (Dübel, Doppelkugel-Stift)
fn lose_teil(m: &Manifold) -> Mesh {
    let mut x = zu_mesh(m);
    x.fix_orientation();
    x
}

/// Verbinder an Fuge `nr` anbauen. Liefert Hinweise und ändert beide Teile.
pub fn anbauen(st: &mut Stand, nr: u32, an: &Anbau, hinweise: &mut Vec<String>) -> Result<Plan> {
    let Some(fuge) = st.fugen.iter().find(|f| f.nr == nr).cloned() else { bail!("Fuge {nr} gibt es nicht.") };
    if an.art == "keine" {
        if let Some(f) = st.fugen.iter_mut().find(|f| f.nr == nr) {
            f.verbinder = "keiner".into();
            f.anzahl = 0;
        }
        return Ok(Plan::default());
    }
    let ia = st.teile.iter().position(|t| t.nr == fuge.a).ok_or_else(|| anyhow::anyhow!("Teil {} fehlt", fuge.a))?;
    let ib = st.teile.iter().position(|t| t.nr == fuge.b).ok_or_else(|| anyhow::anyhow!("Teil {} fehlt", fuge.b))?;
    let (Some(ma), Some(mb)) = (zu_manifold(&st.teile[ia].mesh), zu_manifold(&st.teile[ib].mesh)) else {
        bail!("Ein Teil an Fuge {nr} ist nicht dicht – bitte zuerst „Netz reparieren“.");
    };
    let plan = planen_mit(&fuge, an, &ma, &mb, true);
    let fe = fugen_ebene(&fuge);
    let n = norm(fuge.normale);
    let mut a_dazu: Vec<Manifold> = Vec::new();
    let mut a_weg: Vec<Manifold> = Vec::new();
    let mut b_dazu: Vec<Manifold> = Vec::new();
    let mut b_weg: Vec<Manifold> = Vec::new();
    let mut lose: Vec<Mesh> = Vec::new();
    let g = an.spiel.clamp(0.0, 1.0);
    let m = masse(an, innen_radius(&fe.poly));
    let mut gesetzt = 0usize;
    for s in &plan.stellen {
        if !s.passt {
            continue;
        }
        let lage = Lage::neu(s.punkt, n, fe.rf.u);
        let o = [0.0, 0.0];
        match an.art.as_str() {
            "magnet" => {
                let ring = section::circle(o, m.r, 40);
                a_weg.push(lage.setzen(&prisma(&ring, UEB, -s.tief_a, 1.0)));
                b_weg.push(lage.setzen(&prisma(&ring, -UEB, s.tief_b, 1.0)));
            }
            "stab" => {
                let ring = section::circle(o, m.r, 32);
                a_weg.push(lage.setzen(&prisma(&ring, UEB, -s.tief_a, 1.0)));
                b_weg.push(lage.setzen(&prisma(&ring, -UEB, s.tief_b, 1.0)));
            }
            "duebel" => {
                let loch = profil(&m.form, o, m.r, g);
                a_weg.push(lage.setzen(&prisma(&loch, UEB, -(s.tief_a + 0.3), 1.0)));
                b_weg.push(lage.setzen(&prisma(&loch, -UEB, s.tief_b + 0.3, 1.0)));
                // Stift mit Fase an beiden Enden
                let pin = profil(&m.form, o, m.r, 0.0);
                let l = s.tief_a + s.tief_b;
                let f = 0.4f64.min(m.r * 0.3);
                let k = ((m.r - f) / m.r).max(0.3);
                let mitte = prisma(&pin, f, l - f, 1.0);
                let unten = prisma(&pin, f, 0.0, k);
                let oben = prisma(&pin, l - f, l, k);
                lose.push(lose_teil(&Manifold::batch_union(&[mitte, unten, oben])));
            }
            "kugel" | "kugel2" => {
                let r = m.r;
                let seg = 48;
                // Pfanne: Hohlkugel mit Spiel, Öffnung kleiner als die Kugel (schnappt ein)
                let pfanne = |zc: f64, s: f64| -> Vec<Manifold> {
                    let mut v = vec![Manifold::sphere(r + g, seg).translate(0.0, 0.0, zc)];
                    // Hals-Öffnung mit Kegel zum Schwenken
                    let hals = r * 0.62;
                    let kegel = Manifold::cylinder(zc.abs(), hals * 1.7, hals + g, seg, false);
                    v.push(if s > 0.0 { kegel.translate(0.0, 0.0, -UEB) } else { kegel.mirror([0.0, 0.0, 1.0]).translate(0.0, 0.0, UEB) });
                    if an.schlitze {
                        let tief = zc.abs() + r * 0.4;
                        let breite = 2.0 * (r + 2.5);
                        for w in [0.0, 90.0] {
                            let b = Manifold::cube(breite, 0.8, tief + UEB, false).translate(-breite / 2.0, -0.4, if s > 0.0 { -UEB } else { -tief });
                            v.push(b.rotate(0.0, 0.0, w));
                        }
                    }
                    v
                };
                if an.art == "kugel" {
                    // Kugel auf einem Hals an Teil a (oder b, wenn getauscht), Pfanne im anderen
                    let zc = r * 0.95;
                    let hals = r * 0.62;
                    let kopf = Manifold::batch_union(&[Manifold::cylinder(zc + UEB, hals, hals, seg, false).translate(0.0, 0.0, -UEB), Manifold::sphere(r, seg).translate(0.0, 0.0, zc)]);
                    if an.tauschen {
                        b_dazu.push(lage.setzen(&kopf.mirror([0.0, 0.0, 1.0])));
                        a_weg.extend(pfanne(-zc, -1.0).iter().map(|k| lage.setzen(k)));
                    } else {
                        a_dazu.push(lage.setzen(&kopf));
                        b_weg.extend(pfanne(zc, 1.0).iter().map(|k| lage.setzen(k)));
                    }
                } else {
                    // Doppelkugel-Stift (lose), Pfannen in beiden Teilen
                    let zc = r * 0.95 + 0.4;
                    a_weg.extend(pfanne(-zc, -1.0).iter().map(|k| lage.setzen(k)));
                    b_weg.extend(pfanne(zc, 1.0).iter().map(|k| lage.setzen(k)));
                    let hals = r * 0.62;
                    let stift = Manifold::batch_union(&[
                        Manifold::sphere(r, seg).translate(0.0, 0.0, -zc),
                        Manifold::sphere(r, seg).translate(0.0, 0.0, zc),
                        Manifold::cylinder(2.0 * zc, hals, hals, seg, false).translate(0.0, 0.0, -zc),
                    ]);
                    lose.push(lose_teil(&stift.translate(0.0, 0.0, zc + r)));
                }
            }
            "stoepsel" => {
                // kleineres Teil bekommt den Stöpsel, das größere die Tasche
                let klein_a = st.teile[ia].mesh.volume().abs() < st.teile[ib].mesh.volume().abs();
                let lokal: Vec<P2> = fe.poly.outer.iter().map(|q| {
                    let w = fe.rf.her([q[0], q[1], fe.val]);
                    let d = sub(w, s.punkt);
                    [dot(d, lage.u), dot(d, lage.v)]
                }).collect();
                let cs = querschnitt(&lokal);
                let innen = cs.offset(-an.rand.max(0.3), JoinType::Round, 2.0, 24);
                if innen.is_empty() || innen.area() < 1.0 {
                    hinweise.push(format!("Fuge {nr}: Fläche zu klein für einen Stöpsel."));
                    continue;
                }
                let l = s.tief_a;
                let f = an.fase.clamp(0.0, l * 0.4);
                let neig = an.neigung.clamp(-45.0, 45.0).to_radians().tan();
                let bau = |c: &CrossSection, l: f64, f: f64| -> Manifold {
                    let schaft = Manifold::extrude(c, (l - f).max(0.1));
                    let mut teile = vec![schaft.translate(0.0, 0.0, -UEB)];
                    if f > 0.0 {
                        let spitze = c.offset(-f, JoinType::Round, 2.0, 24);
                        if !spitze.is_empty() {
                            teile.push(Manifold::batch_hull(&[Manifold::extrude(c, 0.01).translate(0.0, 0.0, l - f - UEB), Manifold::extrude(&spitze, 0.01).translate(0.0, 0.0, l - UEB)]));
                        }
                    }
                    for i in 0..an.ringe.min(6) {
                        let z = (l - f) * (i as f64 + 1.0) / (an.ringe as f64 + 1.0);
                        let ring = c.offset(0.25, JoinType::Round, 2.0, 24);
                        teile.push(Manifold::extrude(&ring, 0.6).translate(0.0, 0.0, z - 0.3 - UEB));
                    }
                    let k = Manifold::batch_union(&teile);
                    // Neigung: entlang u scheren
                    k.transform(&[1.0, 0.0, 0.0, 0.0, 1.0, 0.0, neig, 0.0, 1.0, 0.0, 0.0, 0.0])
                };
                let stoepsel = bau(&innen, l, f);
                let tasche = bau(&innen.offset(g.max(0.1), JoinType::Round, 2.0, 24), l + 0.4, 0.0);
                if klein_a {
                    // Stöpsel geht von a nach +n in b
                    a_dazu.push(lage.setzen(&stoepsel));
                    b_weg.push(lage.setzen(&tasche));
                } else {
                    b_dazu.push(lage.setzen(&stoepsel.mirror([0.0, 0.0, 1.0])));
                    a_weg.push(lage.setzen(&tasche.mirror([0.0, 0.0, 1.0])));
                }
            }
            _ => {
                // Zapfen: auf a, Loch in b (getauscht: umgekehrt)
                let kegel = m.form == "kegel";
                let k = if kegel { 0.6 } else { 1.0 };
                let zap = profil(&m.form, o, m.r, 0.0);
                let loch = profil(&m.form, o, m.r, g);
                let es_loch = if kegel { (m.r * k + g) / (m.r + g) } else { 1.0 };
                if an.tauschen {
                    b_dazu.push(lage.setzen(&prisma(&zap, UEB, -s.tief_b, k)));
                    a_weg.push(lage.setzen(&prisma(&loch, UEB, -s.tief_a, es_loch)));
                } else {
                    a_dazu.push(lage.setzen(&prisma(&zap, -UEB, s.tief_a, k)));
                    b_weg.push(lage.setzen(&prisma(&loch, -UEB, s.tief_b, es_loch)));
                }
            }
        }
        gesetzt += 1;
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
    let na = anwenden(&ma, a_dazu, a_weg);
    let nb = anwenden(&mb, b_dazu, b_weg);
    if na.is_empty() || nb.is_empty() {
        bail!("Die Verbinder an Fuge {nr} haben ein Teil zerstört – bitte kleiner wählen.");
    }
    st.teile[ia].mesh = Arc::new(zu_mesh(&na));
    st.teile[ib].mesh = Arc::new(zu_mesh(&nb));
    st.lose.extend(lose.into_iter().map(Arc::new));
    if let Some(f) = st.fugen.iter_mut().find(|f| f.nr == nr) {
        f.verbinder = art_name(an);
        f.anzahl = gesetzt;
    }
    for h in &plan.hinweise {
        hinweise.push(h.clone());
    }
    if an.art == "stab" && plan.stab_mm > 0.0 {
        hinweise.push(format!("Fuge {nr}: Stab Ø {} mm, Länge {:.0} mm zuschneiden.", an.stab_d, plan.stab_mm));
    }
    Ok(plan)
}

/// Fugennummer in beide Schnittflächen gravieren – mit Abstand zu den Verbindern
pub fn nummer(st: &mut Stand, nr: u32, plan: &Plan) -> Result<()> {
    let Some(fuge) = st.fugen.iter().find(|f| f.nr == nr).cloned() else { return Ok(()) };
    let ia = st.teile.iter().position(|t| t.nr == fuge.a).ok_or_else(|| anyhow::anyhow!("Teil fehlt"))?;
    let ib = st.teile.iter().position(|t| t.nr == fuge.b).ok_or_else(|| anyhow::anyhow!("Teil fehlt"))?;
    let (Some(ma), Some(mb)) = (zu_manifold(&st.teile[ia].mesh), zu_manifold(&st.teile[ib].mesh)) else { return Ok(()) };
    let fe = fugen_ebene(&fuge);
    let n = norm(fuge.normale);
    let mm: Vec<super::Merkmal> = plan
        .stellen
        .iter()
        .filter(|s| s.passt)
        .map(|s| {
            let q = fe.rf.hin(s.punkt);
            super::Merkmal { center: [q[0], q[1]], ring_lo: vec![], ring_hi: vec![], ext_lo: 0.0, ext_hi: 0.0, es_lo: 1.0, es_hi: 1.0, ausdehnung: s.radius + 0.6 }
        })
        .collect();
    let ir = innen_radius(&fe.poly);
    let mut hh = (ir * 0.7).clamp(2.5, 9.0);
    while hh >= 2.5 {
        let (g, w) = super::ziffern(&nr.to_string(), hh);
        let halb = 0.5 * (w * w + hh * hh).sqrt() + 0.4;
        if let Some(at) = super::nummer_platz(&fe.poly, &mm, halb) {
            let p = auf_flaeche(&ma, fe.rf.her([at[0], at[1], fe.val]), n, 50.0);
            let lage = Lage::neu(p, n, fe.rf.u);
            let platte = |sx: f64, z0: f64, z1: f64| -> Manifold {
                let ringe: Vec<Vec<P2>> = g.iter().flat_map(|q| std::iter::once(&q.outer).chain(q.holes.iter())).map(|r| r.iter().map(|x| [x[0] * sx, x[1]]).collect()).collect();
                let cs = CrossSection::from_polygons_with_fill_rule(&ringe, FillRule::EvenOdd);
                Manifold::extrude(&cs, (z1 - z0).abs()).translate(0.0, 0.0, z0.min(z1))
            };
            let na = ma.difference(&lage.setzen(&platte(1.0, -0.6, UEB)));
            // oben gespiegelt, damit die Zahl von außen lesbar ist
            let nb = mb.difference(&lage.setzen(&platte(-1.0, -UEB, 0.6)));
            if !na.is_empty() && !nb.is_empty() {
                st.teile[ia].mesh = Arc::new(zu_mesh(&na));
                st.teile[ib].mesh = Arc::new(zu_mesh(&nb));
            }
            return Ok(());
        }
        hh *= 0.8;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::schnitt::{Teil, Verbindung, stand_aus_objekten, teil_schneiden};

    fn saeule() -> Stand {
        let m = zu_mesh(&Manifold::cylinder(80.0, 15.0, 15.0, 64, false));
        stand_aus_objekten(vec![("Säule".into(), m)])
    }

    fn geschnitten() -> (Stand, u32) {
        let mut st = saeule();
        let mut h = Vec::new();
        let vb = Verbindung { art: "keine".into(), nummern: false, ..Default::default() };
        teil_schneiden(&mut st, 1, [0.0, 0.0, 40.0], [0.0, 0.0, 1.0], "alle", None, &vb, &mut h).unwrap();
        let nr = st.fugen[0].nr;
        (st, nr)
    }

    fn vol(st: &Stand) -> f64 {
        st.teile.iter().map(|t: &Teil| t.mesh.volume().abs()).sum::<f64>()
    }

    #[test]
    fn alle_arten_bleiben_dicht() {
        for art in ["zapfen", "duebel", "stab", "magnet", "kugel", "kugel2", "stoepsel"] {
            for form in ["rund", "d", "schwalbe", "eckig"] {
                if art != "zapfen" && form != "rund" {
                    continue;
                }
                let (mut st, nr) = geschnitten();
                let v0 = vol(&st);
                let mut h = Vec::new();
                let an = Anbau { art: art.into(), form: form.into(), ringe: 2, neigung: 10.0, ..Default::default() };
                let plan = anbauen(&mut st, nr, &an, &mut h).unwrap_or_else(|e| panic!("{art}/{form}: {e}"));
                assert!(plan.stellen.iter().any(|s| s.passt), "{art}/{form}: nichts gesetzt {:?}", plan.hinweise);
                for t in &st.teile {
                    assert!(zu_manifold(&t.mesh).is_some(), "{art}/{form}: Teil {} nicht dicht", t.nr);
                }
                for l in &st.lose {
                    assert!(zu_manifold(l).is_some(), "{art}: loses Teil nicht dicht");
                }
                let v1 = vol(&st);
                assert!((v1 - v0).abs() > 1.0, "{art}/{form}: Volumen unverändert");
                if art == "stab" {
                    assert!(plan.stab_mm > 40.0, "Stab {:?}", plan.stab_mm);
                }
                if matches!(art, "duebel" | "kugel2") {
                    assert_eq!(st.lose.len(), 1, "{art}: loses Teil fehlt");
                }
            }
        }
    }

    #[test]
    fn tauschen_dreht_zapfen_um() {
        let (mut st, nr) = geschnitten();
        let f = st.fugen[0].clone();
        let va = st.teile.iter().find(|t| t.nr == f.a).unwrap().mesh.volume().abs();
        let mut h = Vec::new();
        anbauen(&mut st, nr, &Anbau { tauschen: true, ..Default::default() }, &mut h).unwrap();
        let va2 = st.teile.iter().find(|t| t.nr == f.a).unwrap().mesh.volume().abs();
        assert!(va2 < va, "a sollte das Loch haben");
    }

    #[test]
    fn warnt_wenn_zu_gross() {
        let (st, nr) = geschnitten();
        let f = st.fugen.iter().find(|f| f.nr == nr).unwrap();
        let p = planen(&st, f, &Anbau { d: 40.0, ..Default::default() }).unwrap();
        assert!(!p.hinweise.is_empty());
    }
}
