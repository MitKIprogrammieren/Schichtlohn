//! „Augen finden“: modellierte Augen (glatte Kugelkappen im Gesicht) erkennen und als eigene
//! Teile heraustrennen – mit Stöpsel, damit sie sich einzeln (z. B. weiß/schwarz) drucken und
//! einstecken lassen.
//!
//! Ein Auge ist eine auffallend glatte, runde Kugelkappe: Von vielen glatten Startstellen aus wächst
//! ein Bereich, solange die Oberfläche auf derselben Kugel liegt. Gute Kandidaten sind sehr glatt,
//! rundlich (nicht gestreckt wie eine Fellsträhne), bilden eine deutliche Kappe und liegen nicht in
//! einer Rille (Zehen, Ballen). Zum Schluss wird das ähnlichste Paar gewählt.
use super::scan::{self, Scan};
use super::{Fuge, Rahmen, Stand, Teil};
use crate::fest::{zu_manifold, zu_mesh};
use manifold_csg::{CrossSection, FillRule, JoinType, Manifold};
use std::sync::Arc;
use crate::mesh::{V3, add, cross, dot, len, mul, norm, sub};
use anyhow::{Result, bail};
use std::collections::{HashMap, VecDeque};

struct Kappe {
    tris: Vec<usize>,
    flaeche: f64,
    r: f64,
    /// Punkt auf der Oberfläche (Mitte der Kappe)
    spitze: V3,
    /// Kugelmitte
    mitte: V3,
    glatt: f64,
}

/// Kugel durch Punkte (algebraisch, kleinste Quadrate) aus aufsummierten Normalgleichungen
#[derive(Clone, Copy, Default)]
struct Summen {
    m: [[f64; 4]; 4],
    b: [f64; 4],
}

impl Summen {
    fn dazu(&mut self, p: V3) {
        let z = [2.0 * p[0], 2.0 * p[1], 2.0 * p[2], 1.0];
        let f = dot(p, p);
        for i in 0..4 {
            for j in 0..4 {
                self.m[i][j] += z[i] * z[j];
            }
            self.b[i] += z[i] * f;
        }
    }
    fn kugel(&self) -> Option<(V3, f64)> {
        let mut a = self.m;
        let mut b = self.b;
        for k in 0..4 {
            let p = (k..4).max_by(|x, y| a[*x][k].abs().partial_cmp(&a[*y][k].abs()).unwrap())?;
            if a[p][k].abs() < 1e-12 {
                return None;
            }
            a.swap(k, p);
            b.swap(k, p);
            for i in k + 1..4 {
                let f = a[i][k] / a[k][k];
                for j in k..4 {
                    a[i][j] -= f * a[k][j];
                }
                b[i] -= f * b[k];
            }
        }
        let mut x = [0.0; 4];
        for i in (0..4).rev() {
            let mut s = b[i];
            for j in i + 1..4 {
                s -= a[i][j] * x[j];
            }
            x[i] = s / a[i][i];
        }
        let c = [x[0], x[1], x[2]];
        let r2 = x[3] + dot(c, c);
        (r2 > 0.0).then(|| (c, r2.sqrt()))
    }
}

fn kappen(sc: &Scan) -> Vec<Kappe> {
    let m = &sc.mesh;
    let n = m.tris.len();
    let normale: Vec<V3> = m.tris.iter().map(|t| norm(cross(sub(t[1], t[0]), sub(t[2], t[0])))).collect();
    let mitte = |t: usize| mul(add(add(m.tris[t][0], m.tris[t][1]), m.tris[t][2]), 1.0 / 3.0);
    let flaeche = |t: usize| 0.5 * len(cross(sub(m.tris[t][1], m.tris[t][0]), sub(m.tris[t][2], m.tris[t][0])));
    // Nachbardreiecke über gemeinsame Kanten
    let id = sc.ecken();
    let mut kanten: HashMap<(u32, u32), usize> = HashMap::with_capacity(n * 3);
    for t in 0..n {
        for k in 0..3 {
            kanten.insert((id[t * 3 + k], id[t * 3 + (k + 1) % 3]), t);
        }
    }
    let mut nb = vec![[usize::MAX; 3]; n];
    let mut maxd = vec![0.0f64; n];
    for t in 0..n {
        for k in 0..3 {
            if let Some(&u) = kanten.get(&(id[t * 3 + (k + 1) % 3], id[t * 3 + k])) {
                nb[t][k] = u;
                let d = dot(normale[t], normale[u]).clamp(-1.0, 1.0).acos().to_degrees();
                maxd[t] = maxd[t].max(d);
            }
        }
    }
    drop(kanten);
    let b = m.bbox();
    let hoehe = b.size().iter().cloned().fold(0.0, f64::max);
    let gesamt: f64 = (0..n).map(flaeche).sum();
    let mut reihe: Vec<usize> = (0..n).filter(|&t| maxd[t] <= 6.0).collect();
    reihe.sort_by(|a, b| maxd[*a].partial_cmp(&maxd[*b]).unwrap());
    let schritt = (n / 20000).max(1);
    let mut benutzt = vec![false; n];
    let mut drin = vec![0u32; n]; // Stempel je Lauf
    let mut lauf = 0u32;
    let mut out = Vec::new();
    for &s in reihe.iter().step_by(schritt) {
        if benutzt[s] {
            continue;
        }
        lauf += 1;
        // Startscheibe
        let mut reg = vec![s];
        drin[s] = lauf;
        let mut q = VecDeque::from([s]);
        while let Some(t) = q.pop_front() {
            if reg.len() >= 40 {
                break;
            }
            for &u in &nb[t] {
                if u != usize::MAX && drin[u] != lauf && maxd[u] < 15.0 {
                    drin[u] = lauf;
                    reg.push(u);
                    q.push_back(u);
                }
            }
        }
        if reg.len() < 40 {
            continue;
        }
        let mut sum = Summen::default();
        for &t in &reg {
            for p in &m.tris[t] {
                sum.dazu(*p);
            }
        }
        let Some((mut c, mut r)) = sum.kugel() else { continue };
        if r > 0.25 * hoehe || r < 0.005 * hoehe {
            continue;
        }
        let mut rand: Vec<usize> = reg.clone();
        for _ in 0..80 {
            let mut neu = Vec::new();
            for &t in &rand {
                for &u in &nb[t] {
                    if u == usize::MAX || drin[u] == lauf {
                        continue;
                    }
                    let tol = 0.06 * r + 0.05;
                    let ok = m.tris[u].iter().all(|p| (len(sub(*p, c)) - r).abs() < tol)
                        && dot(norm(sub(mitte(u), c)), normale[u]).abs() > 0.9;
                    if ok {
                        drin[u] = lauf;
                        neu.push(u);
                        for p in &m.tris[u] {
                            sum.dazu(*p);
                        }
                    }
                }
            }
            if neu.is_empty() {
                break;
            }
            reg.extend_from_slice(&neu);
            match sum.kugel() {
                Some(k) => (c, r) = k,
                None => break,
            }
            rand = neu;
        }
        for &t in &reg {
            benutzt[t] = true;
        }
        // Kennzahlen
        let fl: f64 = reg.iter().map(|&t| flaeche(t)).sum();
        if fl < 0.0002 * gesamt || r < 0.02 * hoehe || r > 0.15 * hoehe {
            continue;
        }
        let mut achse = [0.0; 3];
        for &t in &reg {
            achse = add(achse, mul(norm(sub(mitte(t), c)), flaeche(t)));
        }
        let achse = norm(achse);
        let mut kappe = 0.0f64;
        let mut glatt = 0.0;
        let mut abw = 0.0;
        for &t in &reg {
            let rad = norm(sub(mitte(t), c));
            kappe = kappe.max(dot(rad, achse).clamp(-1.0, 1.0).acos().to_degrees());
            glatt += dot(rad, normale[t]) * flaeche(t);
            abw += m.tris[t].iter().map(|p| (len(sub(*p, c)) - r).abs()).sum::<f64>() / 3.0;
        }
        glatt /= fl;
        abw /= reg.len() as f64 * r;
        // rundlich? Streuung quer zur Achse
        let u = norm(cross(achse, if achse[0].abs() < 0.9 { [1.0, 0.0, 0.0] } else { [0.0, 1.0, 0.0] }));
        let v = cross(achse, u);
        let pts: Vec<[f64; 2]> = reg.iter().map(|&t| [dot(mitte(t), u), dot(mitte(t), v)]).collect();
        let k = pts.len() as f64;
        let mx = [pts.iter().map(|p| p[0]).sum::<f64>() / k, pts.iter().map(|p| p[1]).sum::<f64>() / k];
        let (mut sxx, mut syy, mut sxy) = (0.0, 0.0, 0.0);
        for p in &pts {
            let (dx, dy) = (p[0] - mx[0], p[1] - mx[1]);
            sxx += dx * dx;
            syy += dy * dy;
            sxy += dx * dy;
        }
        let spur = sxx + syy;
        let det = sxx * syy - sxy * sxy;
        let w = (spur * spur / 4.0 - det).max(0.0).sqrt();
        let iso = (spur / 2.0 - w) / (spur / 2.0 + w).max(1e-12);
        // liegt die Kappe in einer Rille (Zehen, Ballen)? Nachbarn außen tiefer als die Kugel
        let mut aussen = 0.0;
        let mut tiefer = 0.0;
        for &t in &reg {
            for &u2 in &nb[t] {
                if u2 != usize::MAX && drin[u2] != lauf {
                    aussen += 1.0;
                    if len(sub(mitte(u2), c)) < 0.97 * r {
                        tiefer += 1.0;
                    }
                }
            }
        }
        let tief = if aussen > 0.0 { tiefer / aussen } else { 1.0 };
        let gut = glatt >= 0.97 && iso >= 0.3 && abw <= 0.02 && kappe >= 38.0 && tief <= 0.12;
        if std::env::var("FW_DEBUG").is_ok() && glatt > 0.96 && iso > 0.25 {
            eprintln!("kappe r {r:.1} A {fl:.0} glatt {glatt:.3} iso {iso:.2} abw {abw:.4} kappe {kappe:.0} tief {tief:.2} → {gut} bei {:?}", add(c, mul(achse, r)).map(|x| x.round()));
        }
        if gut {
            out.push(Kappe { tris: reg, flaeche: fl, r, spitze: add(c, mul(achse, r)), mitte: c, glatt });
        }
    }
    // doppelte (dasselbe Auge von zwei Startstellen) zusammenfassen: die größere bleibt
    out.sort_by(|a, b| b.flaeche.partial_cmp(&a.flaeche).unwrap());
    let mut ohne: Vec<Kappe> = Vec::new();
    for k in out {
        if ohne.iter().all(|o| len(sub(o.spitze, k.spitze)) > 0.6 * o.r.max(k.r)) {
            ohne.push(k);
        }
    }
    ohne
}

/// Augen suchen und als eigene Teile (mit Stöpsel) anlegen. Liefert die neuen Teile.
pub fn augen_finden(sc: &mut Scan) -> Result<Vec<u16>> {
    let k = kappen(sc);
    if k.is_empty() {
        bail!("Ich finde keine modellierten Augen. Augen, die nur aufgemalt sind, lassen sich mit Pinsel oder Lasso als Teil markieren.");
    }
    // ähnlichstes Paar
    let mut best: Option<(f64, usize, usize)> = None;
    for i in 0..k.len() {
        for j in i + 1..k.len() {
            let (a, b) = (&k[i], &k[j]);
            let rr = a.r.min(b.r) / a.r.max(b.r);
            let ar = a.flaeche.min(b.flaeche) / a.flaeche.max(b.flaeche);
            let d = len(sub(a.spitze, b.spitze)) / ((a.r + b.r) / 2.0);
            if rr > 0.7 && ar > 0.5 && d > 1.5 && d < 6.0 {
                let s = rr * ar * (a.glatt + b.glatt);
                if best.is_none_or(|x| s > x.0) {
                    best = Some((s, i, j));
                }
            }
        }
    }
    let wahl: Vec<usize> = match best {
        Some((_, i, j)) => vec![i, j],
        None => vec![0],
    };
    let mut ids = Vec::new();
    for w in wahl {
        let tris: Vec<u32> = k[w].tris.iter().map(|t| *t as u32).collect();
        let id = scan::malen(sc, 0, &tris)?;
        let achse = norm(sub(k[w].spitze, k[w].mitte));
        if let Some(s) = sc.segmente.iter_mut().find(|s| s.id == id) {
            s.titel = "Auge".into();
            s.art = scan::Art::Einsatz;
            s.normale = achse;
            s.punkt = k[w].spitze;
            s.anbau.art = "keine".into();
        }
        ids.push(id);
    }
    Ok(ids)
}

/// Einsatz heraustrennen: Scheibe unter dem Rand (entlang der Achse) wird ein eigenes Teil,
/// das Teil bekommt eine Tasche mit Spiel. `rand`: Grenze auf der Oberfläche.
pub fn einsetzen(st: &mut Stand, nr: u32, rand: &[V3], achse: V3, spitze: V3, spiel: f64, name: &str) -> Result<()> {
    let Some(i) = st.teile.iter().position(|t| t.nr == nr) else { bail!("Teil fehlt") };
    let Some(mf) = zu_manifold(&st.teile[i].mesh) else { bail!("Das Teil ist nicht dicht – bitte zuerst „Netz reparieren“.") };
    if rand.len() < 6 {
        bail!("Rand zu klein");
    }
    let n = norm(achse);
    let u = Rahmen::neu(n).u;
    let v = cross(n, u);
    let lok: Vec<[f64; 3]> = rand.iter().map(|p| {
        let d = sub(*p, spitze);
        [dot(d, u), dot(d, v), dot(d, n)]
    }).collect();
    let zmin = lok.iter().map(|p| p[2]).fold(f64::MAX, f64::min);
    let breite = {
        let (mut a, mut b) = ([f64::MAX; 2], [f64::MIN; 2]);
        for p in &lok {
            a = [a[0].min(p[0]), a[1].min(p[1])];
            b = [b[0].max(p[0]), b[1].max(p[1])];
        }
        (b[0] - a[0]).min(b[1] - a[1])
    };
    let tiefe = (0.15 * breite).clamp(1.0, 2.5);
    let cs = CrossSection::from_polygons_with_fill_rule(&[lok.iter().map(|p| [p[0], p[1]]).collect::<Vec<_>>()], FillRule::NonZero).simplify(0.02);
    if cs.is_empty() || cs.area() < 1.0 {
        bail!("Die Fläche ist zu klein.");
    }
    let mat = [u[0], u[1], u[2], v[0], v[1], v[2], n[0], n[1], n[2], spitze[0], spitze[1], spitze[2]];
    let z0 = zmin - tiefe;
    let z1 = 3.0 + breite * 0.2;
    let koerper = |c: &CrossSection, unten: f64| Manifold::extrude(c, z1 - unten).translate(0.0, 0.0, unten).transform(&mat);
    let auge = mf.intersection(&koerper(&cs, z0));
    let g = spiel.clamp(0.0, 0.6);
    let tasche = koerper(&cs.offset(g, JoinType::Round, 2.0, 24), z0 - g);
    let rest = mf.difference(&tasche);
    if auge.is_empty() || rest.is_empty() || auge.volume() < 0.5 {
        bail!("Das Stück ließ sich nicht heraustrennen.");
    }
    // nur das größte Stück des Einsatzes behalten (Splitter vom Lid gehören zum Teil)
    let stuecke = auge.decompose();
    let auge = stuecke.into_iter().max_by(|a, b| a.volume().partial_cmp(&b.volume()).unwrap()).unwrap();
    st.teile[i].mesh = Arc::new(zu_mesh(&rest));
    let neu = st.next_teil;
    st.next_teil += 1;
    let mut m = zu_mesh(&auge);
    m.fix_orientation();
    st.teile.push(Teil { nr: neu, name: format!("{name} {neu}"), mesh: Arc::new(m), flaechen: vec![mul(n, -1.0)], farbe: 0, gruppe: 0 });
    let f = st.next_fuge;
    st.next_fuge += 1;
    st.fugen.push(Fuge { nr: f, a: nr, b: neu, punkt: add(spitze, mul(n, zmin)), normale: n, ring: rand.to_vec(), verbinder: "Einsatz".into(), anzahl: 1, gebogen: true });
    Ok(())
}
