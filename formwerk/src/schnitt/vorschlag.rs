//! „Antippen und fertig“: Formwerk sucht selbst die beste Schnittstelle an einem Glied.
//!
//! Ablauf: Am Tipp-Punkt wird die Richtung mit dem kleinsten Umfang gesucht (das ist die Achse
//! des Glieds). Dann läuft Formwerk das Glied in beide Richtungen ab und misst den Querschnitt.
//! Wo der Querschnitt plötzlich stark wächst, beginnt der Körper (Übergang); wo er verschwindet,
//! ist das Ende (Spitze). Die schmalste Stelle kurz vor dem Übergang ist der beste Schnitt.
//! Zum Schluss wird die Ebene noch etwas gekippt, bis sie wirklich quer zum Glied liegt.
use super::{Ort, Rahmen, innen_radius, schleifen, waehlen};
use crate::mesh::{Mesh, V3, add, cross, dot, mul, norm, sub};
use crate::section::{self, P2, Poly, to3};
use anyhow::{Result, bail};
use serde::Serialize;
use std::collections::HashMap;

#[derive(Serialize, Clone, Debug)]
pub struct Vorschlag {
    /// Punkt auf dem Schnittrand und Normale – so an /schneiden mit ort = "rand" geben
    pub punkt: V3,
    pub normale: V3,
    /// Umriss der Schnittfläche (Welt)
    pub ring: Vec<V3>,
    /// gleich große Kreisfläche als Durchmesser (mm)
    pub durchmesser: f64,
    /// Platz für einen Zapfen?
    pub zapfen: bool,
    /// kurze Begründung für die Anzeige
    pub titel: String,
    /// Ecken des abgetrennten Stücks (Glied) als Läufe [Anfang, Anzahl] über tri*3 + k
    pub glied: Vec<[u32; 2]>,
    /// Güte (kleiner = deutlichere Engstelle), für den Scan
    #[serde(skip)]
    pub guete: f64,
}

/// Eine Querschnittsfläche
struct Scheibe {
    poly: Poly,
    flaeche: f64,
    mitte: V3,
    val: f64,
}

/// Netz mit vorberechneten Höhen je Ecke für eine feste Richtung – schnelles Scheibenschneiden
struct Hoehen<'a> {
    mesh: &'a Mesh,
    rf: Rahmen,
    h: Vec<[f64; 3]>,
}

impl<'a> Hoehen<'a> {
    fn neu(mesh: &'a Mesh, n: V3) -> Self {
        let n = norm(n);
        Hoehen { mesh, rf: Rahmen::neu(n), h: mesh.tris.iter().map(|t| [dot(t[0], n), dot(t[1], n), dot(t[2], n)]).collect() }
    }

    /// Scheibe in Höhe `hoehe`; gewählt wird die Fläche, die `bei` (Welt) enthält bzw. deren Rand durch `bei` geht
    fn scheibe(&self, hoehe: f64, bei: V3, rand: bool) -> Option<Scheibe> {
        let mut teil = Mesh::new();
        for (t, h) in self.mesh.tris.iter().zip(&self.h) {
            let lo = h[0].min(h[1]).min(h[2]);
            let hi = h[0].max(h[1]).max(h[2]);
            // Spielraum: die Ebene darf danach noch bis 0,1 mm ausweichen (safe_value)
            if lo <= hoehe + 0.15 && hi >= hoehe - 0.15 {
                teil.tris.push(t.map(|p| self.rf.hin(p)));
            }
        }
        if teil.tris.is_empty() {
            return None;
        }
        let val = section::safe_value(&teil, 2, hoehe);
        let (sl, winzig) = schleifen(&teil, val);
        let q = self.rf.hin(bei);
        let ort = if rand { Ort::Rand([q[0], q[1]]) } else { Ort::Innen([q[0], q[1]]) };
        let w = waehlen(&sl, &winzig, ort)?;
        let poly = w.polys.into_iter().max_by(|a, b| a.area().partial_cmp(&b.area()).unwrap())?;
        let flaeche = poly.area();
        if flaeche < 0.05 {
            return None;
        }
        let c = schwerpunkt(&poly.outer);
        let mitte = self.rf.her([c[0], c[1], val]);
        Some(Scheibe { poly, flaeche, mitte, val })
    }
}

fn schwerpunkt(r: &[P2]) -> P2 {
    let (mut a, mut cx, mut cy) = (0.0, 0.0, 0.0);
    for i in 0..r.len() {
        let (p, q) = (r[i], r[(i + 1) % r.len()]);
        let k = p[0] * q[1] - q[0] * p[1];
        a += k;
        cx += (p[0] + q[0]) * k;
        cy += (p[1] + q[1]) * k;
    }
    if a.abs() < 1e-12 {
        let n = r.len().max(1) as f64;
        return [r.iter().map(|p| p[0]).sum::<f64>() / n, r.iter().map(|p| p[1]).sum::<f64>() / n];
    }
    [cx / (3.0 * a), cy / (3.0 * a)]
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum Ende {
    /// Querschnitt verschwindet – Spitze des Glieds
    Spitze,
    /// Querschnitt springt – hier beginnt der Körper
    Uebergang,
    /// Grenze der Suche erreicht
    Offen,
}

struct Probe {
    flaeche: f64,
    mitte: V3,
}

/// Das Glied ab der Tipp-Höhe in eine Richtung ablaufen
fn ablaufen(hh: &Hoehen, start: &Scheibe, h0: f64, s: f64, schritt: f64, max: usize) -> (Vec<Probe>, Ende, f64) {
    let mut out = Vec::new();
    let mut vorher = start.mitte;
    let mut vorher_ring: Vec<P2> = start.poly.outer.clone();
    let mut a_min = start.flaeche;
    let d0 = 2.0 * (start.flaeche / std::f64::consts::PI).sqrt();
    for k in 1..=max {
        let hoehe = h0 + s * schritt * k as f64;
        let Some(sc) = hh.scheibe(hoehe, vorher, false) else { return (out, Ende::Spitze, 0.0) };
        if sc.flaeche < 0.04 * start.flaeche {
            return (out, Ende::Spitze, 0.0);
        }
        let sprung = len3(sub(sc.mitte, vorher));
        // Übergang: plötzlicher Sprung der Fläche, der nicht zum bisherigen Verlauf passt
        // (eine Kuppel wächst gleichmäßig – das ist kein Übergang)
        let a1 = out.last().map_or(start.flaeche, |p: &Probe| p.flaeche);
        let a2 = if out.len() >= 2 { Some(out[out.len() - 2].flaeche) } else if !out.is_empty() { Some(start.flaeche) } else { None };
        let springt = match a2 {
            Some(a2) => {
                let erwartet = a1 + (a1 - a2).max(0.0);
                sc.flaeche > (1.5 * erwartet).max(1.3 * a1)
            }
            None => sc.flaeche > 4.0 * a1,
        };
        if springt || sprung > 0.6 * d0.max(2.0) {
            // Echter Übergang: der bisherige Querschnitt liegt im neuen (das Glied mündet in den Körper).
            // Sonst ist das Glied zu Ende und die Ebene trifft nur etwas anderes dahinter.
            let drin = vorher_ring.iter().filter(|p| sc.poly.contains(**p)).count() as f64 / vorher_ring.len().max(1) as f64;
            return if drin >= 0.5 { (out, Ende::Uebergang, sc.flaeche) } else { (out, Ende::Spitze, 0.0) };
        }
        vorher_ring = sc.poly.outer.clone();
        a_min = a_min.min(sc.flaeche);
        vorher = sc.mitte;
        out.push(Probe { flaeche: sc.flaeche, mitte: sc.mitte });
    }
    (out, Ende::Offen, 0.0)
}

fn len3(a: V3) -> f64 {
    dot(a, a).sqrt()
}

/// Normale n um die Achsen a und b kippen (Grad)
fn gekippt(n: V3, a: f64, b: f64) -> V3 {
    let r = Rahmen::neu(n);
    norm(add(add(n, mul(r.u, a.to_radians().tan())), mul(r.v, b.to_radians().tan())))
}

fn umfang(r: &[P2]) -> f64 {
    (0..r.len()).map(|k| {
        let (x, y) = (r[k], r[(k + 1) % r.len()]);
        ((x[0] - y[0]).powi(2) + (x[1] - y[1]).powi(2)).sqrt()
    }).sum()
}

/// Querschnitt durch einen Punkt knapp unter der Oberfläche mit Normale n bewerten: Umfang,
/// wenn es ein echter, rundlicher Querschnitt ist (kein dünner Streifen)
fn querschnitt(nahe: &Mesh, innen: V3, n: V3) -> Option<f64> {
    let hh = Hoehen::neu(nahe, n);
    let sc = hh.scheibe(dot(innen, n), innen, false)?;
    let u = umfang(&sc.poly.outer);
    // Kreis: A/U² = 0,08; ein Streifschnitt ist viel flacher
    if sc.flaeche < 0.5 || sc.flaeche / (u * u) < 0.025 {
        return None;
    }
    Some(u)
}

/// Mögliche Achsen des Glieds: Richtungen mit dem kleinsten echten Querschnitt durch `innen`.
/// Bei runden Formen (Kopf) sind mehrere fast gleich gut – dann werden alle geprüft.
fn achsen_suchen(mesh: &Mesh, innen: V3) -> Vec<V3> {
    let r = 0.45 * len3(mesh.bbox().size());
    let nahe = Mesh { tris: mesh.tris.iter().filter(|t| t.iter().any(|p| len3(sub(*p, innen)) < r)).cloned().collect() };
    let mut alle: Vec<(f64, V3)> = Vec::new();
    let k = 140;
    let gold = std::f64::consts::PI * (3.0 - 5f64.sqrt());
    for i in 0..k {
        let z = 1.0 - (i as f64 + 0.5) / k as f64;
        let rr = (1.0 - z * z).sqrt();
        let th = gold * i as f64;
        let n = [rr * th.cos(), rr * th.sin(), z];
        if let Some(u) = querschnitt(&nahe, innen, n) {
            alle.push((u, n));
        }
    }
    alle.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap());
    let Some(&(u0, _)) = alle.first() else { return vec![] };
    let mut gewaehlt: Vec<V3> = Vec::new();
    for (u, n) in &alle {
        if *u > 1.15 * u0 || gewaehlt.len() >= 6 {
            break;
        }
        if gewaehlt.iter().all(|g| dot(*g, *n).abs() < 0.9) {
            gewaehlt.push(*n);
        }
    }
    // Rund (viele fast gleich gute Richtungen, z. B. ein Kopf): zusätzlich die Hauptrichtungen –
    // Figuren stehen fast immer aufrecht
    let fast_gleich = alle.len();
    if fast_gleich >= 1 {
        for n in [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]] {
            if querschnitt(&nahe, innen, n).is_some_and(|u| u <= 1.3 * u0) && gewaehlt.iter().all(|g| dot(*g, n).abs() < 0.97) {
                gewaehlt.push(n);
            }
        }
    }
    // fein nachstellen
    gewaehlt
        .into_iter()
        .map(|mut bn| {
            let mut bu = querschnitt(&nahe, innen, bn).unwrap_or(f64::MAX);
            for schritt in [6.0, 3.0, 1.5] {
                for (a, b) in [(-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0), (-1.0, -1.0), (1.0, 1.0), (-1.0, 1.0), (1.0, -1.0)] {
                    let n = gekippt(bn, a * schritt, b * schritt);
                    if let Some(u) = querschnitt(&nahe, innen, n) {
                        if u < bu {
                            bu = u;
                            bn = n;
                        }
                    }
                }
            }
            bn
        })
        .collect()
}

/// Ein möglicher Schnittort auf einer Achse
struct Kandidat {
    score: f64,
    achse: V3,
    mitte: V3,
    flaeche: f64,
    titel: &'static str,
    d0: f64,
}

/// Glied entlang einer Achse ablaufen und Engstellen bewerten
fn entlang(mesh: &Mesh, achse: V3, innen: V3) -> Vec<Kandidat> {
    let achse = norm(achse);
    let hh = Hoehen::neu(mesh, achse);
    let h0 = dot(innen, achse);
    let Some(start) = hh.scheibe(h0, innen, false) else { return vec![] };
    let d0 = 2.0 * (start.flaeche / std::f64::consts::PI).sqrt();
    let diag = len3(mesh.bbox().size());
    let schritt = (d0 / 10.0).clamp(0.25, diag / 60.0);
    let max = ((diag / schritt).ceil() as usize).min(400);
    let (plus, ende_plus, sprung_plus) = ablaufen(&hh, &start, h0, 1.0, schritt, max);
    let (minus, ende_minus, sprung_minus) = ablaufen(&hh, &start, h0, -1.0, schritt, max);
    if std::env::var("FW_DEBUG").is_ok() {
        eprintln!("achse {:?} A0={:.0} plus {:?} {} minus {:?} {}", achse, start.flaeche, ende_plus, plus.len(), ende_minus, minus.len());
    }

    // Proben der Reihe nach: minus (umgedreht) · Start · plus
    let mut reihe: Vec<&Probe> = minus.iter().rev().collect();
    let start_probe = Probe { flaeche: start.flaeche, mitte: start.mitte };
    reihe.push(&start_probe);
    reihe.extend(plus.iter());
    let n = reihe.len();
    let a: Vec<f64> = reihe.iter().map(|p| p.flaeche).collect();

    // An einer Spitze wird das Glied zum Ende hin nur noch dünner – dieser Bereich ist kein Schnittort
    let mut gesperrt = vec![false; n];
    let a_max = a.iter().cloned().fold(0.0f64, f64::max);
    for (ende, spitze) in [(0usize, ende_minus == Ende::Spitze), (n - 1, ende_plus == Ende::Spitze)] {
        if !spitze {
            continue;
        }
        let mut i = ende;
        loop {
            gesperrt[i] = true;
            let j = if ende == 0 { i + 1 } else { i.wrapping_sub(1) };
            if j >= n || a[j] < a[i] * 1.02 {
                break;
            }
            i = j;
        }
    }
    for i in 0..n {
        if a[i] < 0.2 * a_max {
            gesperrt[i] = true;
        }
    }
    // Bezug: dickster Querschnitt entlang der Achse (auch der Körper hinter einem Übergang)
    let a_bezug = a_max.max(sprung_plus).max(sprung_minus).max(1e-9);
    let ueb_minus = ende_minus == Ende::Uebergang;
    let ueb_plus = ende_plus == Ende::Uebergang;

    // Größter Querschnitt links/rechts von jeder Probe (inkl. Körper hinter einem Übergang)
    let mut links = vec![0.0f64; n];
    let mut rechts = vec![0.0f64; n];
    let mut m = sprung_minus;
    for i in 0..n {
        m = m.max(a[i]);
        links[i] = m;
    }
    let mut m = sprung_plus;
    for i in (0..n).rev() {
        m = m.max(a[i]);
        rechts[i] = m;
    }
    // Engstelle: schmaler als beide Seiten (Mittel aus schwächerer und stärkerer Seite)
    let enge = |i: usize| -> f64 {
        let (l, r) = (links[i].max(1e-9), rechts[i].max(1e-9));
        ((a[i] / l) * (a[i] / r)).sqrt()
    };
    let _ = a_bezug;

    let mut kand: Vec<(f64, usize, &'static str)> = Vec::new();
    for i in 0..n {
        if gesperrt[i] {
            continue;
        }
        let lo = i.saturating_sub(2);
        let hi = (i + 2).min(n - 1);
        if (lo..=hi).any(|j| a[j] < a[i] - 1e-9) {
            continue;
        }
        let zum_ueb = [ueb_minus.then_some(i), ueb_plus.then_some(n - 1 - i)].into_iter().flatten().min();
        // je tiefer die Engstelle im Vergleich zum dicksten Querschnitt, desto besser
        let mut score = enge(i);
        let mut titel = "Engstelle";
        if let Some(d) = zum_ueb {
            let anteil = d as f64 / n as f64;
            if anteil < 0.4 {
                score *= 0.8 + 0.5 * anteil; // nahe am Übergang zum Körper: leicht bevorzugt
                titel = "Übergang zum Körper";
            }
        }
        kand.push((score, i, titel));
    }
    // Engstelle direkt vor dem Körper immer als Kandidat
    if ueb_minus && !gesperrt[0] {
        kand.push((enge(0) * 0.8, 0, "Übergang zum Körper"));
    }
    if ueb_plus && !gesperrt[n - 1] {
        kand.push((enge(n - 1) * 0.8, n - 1, "Übergang zum Körper"));
    }
    kand.into_iter()
        .map(|(sc, i, t)| Kandidat {
            score: sc,
            achse,
            mitte: reihe[i].mitte,
            flaeche: reihe[i].flaeche,
            titel: t,
            d0,
        })
        .collect()
}

/// Dicke des Modells am Punkt p in Richtung dir (erster Treffer von innen)
fn dicke(mesh: &Mesh, p: V3, dir: V3) -> Option<f64> {
    let d = norm(dir);
    let o = add(p, mul(d, 0.01));
    let mut best: Option<f64> = None;
    for t in &mesh.tris {
        let e1 = sub(t[1], t[0]);
        let e2 = sub(t[2], t[0]);
        let pv = cross(d, e2);
        let det = dot(e1, pv);
        if det.abs() < 1e-12 {
            continue;
        }
        let inv = 1.0 / det;
        let tv = sub(o, t[0]);
        let u = dot(tv, pv) * inv;
        if !(0.0..=1.0).contains(&u) {
            continue;
        }
        let qv = cross(tv, e1);
        let v = dot(d, qv) * inv;
        if v < 0.0 || u + v > 1.0 {
            continue;
        }
        let s = dot(e2, qv) * inv;
        if s > 1e-6 && best.is_none_or(|b| s < b) {
            best = Some(s);
        }
    }
    best
}

/// Bis zu `anzahl` Schnittvorschläge für ein Glied am Tipp-Punkt, der beste zuerst
pub fn vorschlaege(mesh: &Mesh, tipp: V3, flaeche_n: V3, anzahl: usize) -> Result<Vec<Vorschlag>> {
    let sn = norm(flaeche_n);
    // durch die Mitte des Glieds schneiden: halbe Dicke unter der Tipp-Stelle
    let tiefe = dicke(mesh, tipp, mul(sn, -1.0)).map_or(1.0, |d| (0.5 * d).max(0.3));
    let innen = sub(tipp, mul(sn, tiefe));
    let achsen = achsen_suchen(mesh, innen);
    if achsen.is_empty() {
        bail!("Hier finde ich kein Glied – tippe auf einen Arm, ein Bein oder einen Kopf.");
    }
    let mut kand: Vec<Kandidat> = achsen.iter().flat_map(|a| entlang(mesh, *a, innen)).collect();
    if kand.is_empty() {
        bail!("Hier finde ich keine gute Schnittstelle.");
    }
    kand.sort_by(|x, y| x.score.partial_cmp(&y.score).unwrap());
    if std::env::var("FW_DEBUG").is_ok() {
        for k in kand.iter().take(8) {
            eprintln!("  kand {:.3} {} A={:.0} mitte {:?}", k.score, k.titel, k.flaeche, k.mitte.map(|x| (x * 10.0).round() / 10.0));
        }
    }
    let mut gewaehlt: Vec<Kandidat> = Vec::new();
    for k in kand {
        if gewaehlt.iter().all(|g| len3(sub(g.mitte, k.mitte)) > g.d0.max(k.d0).max(3.0)) {
            gewaehlt.push(k);
        }
        if gewaehlt.len() >= anzahl {
            break;
        }
    }

    let gesamt_flaeche: f64 = mesh.tris.iter().map(|t| 0.5 * len3(cross(sub(t[1], t[0]), sub(t[2], t[0])))).sum();
    let nachbarn = Nachbarn::neu(mesh);
    let mut out = Vec::new();
    for k in gewaehlt {
        // Ebene noch etwas kippen: kleinste Fläche, die die Mitte enthält
        let mut best: Option<(f64, V3, Scheibe)> = None;
        for ka in [-16.0, 0.0, 16.0] {
            for kb in [-16.0, 0.0, 16.0] {
                let nn = gekippt(k.achse, ka, kb);
                let h = Hoehen::neu(mesh, nn);
                if let Some(sc) = h.scheibe(dot(k.mitte, nn), k.mitte, false) {
                    // nur echte Querschnitte desselben Glieds
                    if sc.flaeche <= k.flaeche * 1.02 && best.as_ref().is_none_or(|b| sc.flaeche < b.0) {
                        best = Some((sc.flaeche, nn, sc));
                    }
                }
            }
        }
        let Some((_, nn, sc)) = best else { continue };
        let rf = Rahmen::neu(nn);
        let ring: Vec<V3> = sc.poly.outer.iter().map(|q| rf.her(to3(*q, 2, sc.val))).collect();
        let durchmesser = 2.0 * (sc.flaeche / std::f64::consts::PI).sqrt();
        let zapfen = innen_radius(&sc.poly) >= 4.5;
        let glied = nachbarn.glied(mesh, tipp, nn, sc.val, &sc.poly, &rf, gesamt_flaeche);
        out.push(Vorschlag { punkt: ring[0], normale: nn, ring, durchmesser, zapfen, titel: k.titel.to_string(), glied, guete: k.score });
    }
    if out.is_empty() {
        bail!("Hier finde ich keine gute Schnittstelle.");
    }
    Ok(out)
}

/// Eckpunkt-Nachbarschaft (für das Einfärben des abgetrennten Stücks)
pub(super) struct Nachbarn {
    /// Eckpunkt-Nummer je Dreiecksecke (tri*3 + k)
    pub(super) id: Vec<u32>,
    pub(super) pos: Vec<V3>,
    pub(super) nb: Vec<Vec<u32>>,
}

impl Nachbarn {
    pub(super) fn neu(mesh: &Mesh) -> Self {
        let k = |p: V3| [(p[0] * 1e4).round() as i64, (p[1] * 1e4).round() as i64, (p[2] * 1e4).round() as i64];
        let mut index: HashMap<[i64; 3], u32> = HashMap::with_capacity(mesh.tris.len());
        let mut pos = Vec::new();
        let mut id = Vec::with_capacity(mesh.tris.len() * 3);
        for t in &mesh.tris {
            for p in t {
                let n = *index.entry(k(*p)).or_insert_with(|| {
                    pos.push(*p);
                    (pos.len() - 1) as u32
                });
                id.push(n);
            }
        }
        let mut nb = vec![Vec::new(); pos.len()];
        for t in id.chunks(3) {
            for e in 0..3 {
                let (a, b) = (t[e], t[(e + 1) % 3]);
                if a != b && !nb[a as usize].contains(&b) {
                    nb[a as usize].push(b);
                    nb[b as usize].push(a);
                }
            }
        }
        Nachbarn { id, pos, nb }
    }

    /// Eckpunkte auf der Seite des Tipp-Punkts; Kanten, die die Schnittfläche durchstoßen, sind gesperrt.
    /// Ist das mehr als die Hälfte, wird umgedreht (das Glied ist das kleinere Stück).
    /// Ergebnis: Läufe [Anfang, Anzahl] über die Dreiecksecken (tri*3 + k).
    fn glied(&self, _mesh: &Mesh, tipp: V3, n: V3, val: f64, poly: &Poly, rf: &Rahmen, _gesamt: f64) -> Vec<[u32; 2]> {
        let h = |p: V3| dot(p, n) - val;
        let gesperrt = |a: V3, b: V3| -> bool {
            let (ha, hb) = (h(a), h(b));
            if (ha > 0.0) == (hb > 0.0) {
                return false;
            }
            let t = ha / (ha - hb);
            let q = rf.hin(add(a, mul(sub(b, a), t)));
            poly.contains([q[0], q[1]]) || poly.boundary_dist([q[0], q[1]]) < 0.5
        };
        let Some(start) = (0..self.pos.len()).min_by(|&a, &b| len3(sub(self.pos[a], tipp)).partial_cmp(&len3(sub(self.pos[b], tipp))).unwrap()) else {
            return vec![];
        };
        let mut drin = vec![false; self.pos.len()];
        drin[start] = true;
        let mut stapel = vec![start as u32];
        let mut anzahl = 1usize;
        while let Some(i) = stapel.pop() {
            for &j in &self.nb[i as usize] {
                if !drin[j as usize] && !gesperrt(self.pos[i as usize], self.pos[j as usize]) {
                    drin[j as usize] = true;
                    anzahl += 1;
                    stapel.push(j);
                }
            }
        }
        if anzahl * 2 > self.pos.len() {
            for d in drin.iter_mut() {
                *d = !*d;
            }
        }
        let mut laeufe: Vec<[u32; 2]> = Vec::new();
        for (i, &v) in self.id.iter().enumerate() {
            if !drin[v as usize] {
                continue;
            }
            match laeufe.last_mut() {
                Some(l) if l[0] + l[1] == i as u32 => l[1] += 1,
                _ => laeufe.push([i as u32, 1]),
            }
        }
        laeufe
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fest;
    use manifold_csg::Manifold;

    /// Figur: Rumpf (Quader) mit Arm (Zylinder) – als ein Körper vereinigt
    fn figur() -> Mesh {
        let rumpf = Manifold::cube(40.0, 30.0, 100.0, true);
        let arm = Manifold::cylinder(70.0, 7.0, 7.0, 48, false).rotate(0.0, 90.0, 0.0).translate(15.0, 0.0, 25.0);
        fest::zu_mesh(&rumpf.union(&arm))
    }

    #[test]
    fn findet_die_schulter() {
        let m = figur();
        // auf die Oberseite des Arms tippen, etwa in der Mitte (x = 55)
        let v = vorschlaege(&m, [55.0, 0.0, 32.0], [0.0, 0.0, 1.0], 3).unwrap();
        let b = &v[0];
        // Schnitt quer zum Arm (Normale ~ x) und nahe am Rumpf (x ≈ 20…30)
        assert!(b.normale[0].abs() > 0.95, "Normale {:?}", b.normale);
        let x: f64 = b.ring.iter().map(|p| p[0]).sum::<f64>() / b.ring.len() as f64;
        assert!(x > 19.0 && x < 32.0, "Schnitt bei x = {x}");
        assert!((b.durchmesser - 14.0).abs() < 1.5, "Ø {}", b.durchmesser);
        assert!(!b.glied.is_empty());
    }
}

