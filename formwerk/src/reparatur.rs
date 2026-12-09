//! „Netz reparieren“ (wie Make Manifold in Cleave): offene Nähte verschweißen, doppelte und
//! kaputte Dreiecke entfernen, Ausrichtung angleichen und Löcher füllen – vor allem für
//! Netze aus KI-Generatoren (Meshy, Tripo …). Stark zerstörte Netze lassen sich nicht immer retten.
use crate::mesh::{Mesh, V3, add, cross, dot, len, mul, norm, sub};
use serde::Serialize;
use std::collections::{HashMap, HashSet, VecDeque};

#[derive(Serialize, Default, Debug, Clone)]
pub struct Bericht {
    pub geschweisst: usize,
    pub entfernt: usize,
    pub gedreht: usize,
    pub loecher: usize,
    pub dicht: bool,
}

/// Ecken zusammenlegen (Raster mit Toleranz), Dreiecke als Indizes
fn schweissen(m: &Mesh, tol: f64) -> (Vec<V3>, Vec<[usize; 3]>) {
    let zelle = |p: V3| [(p[0] / tol).floor() as i64, (p[1] / tol).floor() as i64, (p[2] / tol).floor() as i64];
    let mut raster: HashMap<[i64; 3], Vec<usize>> = HashMap::new();
    let mut pos: Vec<V3> = Vec::new();
    let mut id = |p: V3, pos: &mut Vec<V3>| -> usize {
        let z = zelle(p);
        for dx in -1..=1 {
            for dy in -1..=1 {
                for dz in -1..=1 {
                    if let Some(v) = raster.get(&[z[0] + dx, z[1] + dy, z[2] + dz]) {
                        for &i in v {
                            if len(sub(pos[i], p)) <= tol {
                                return i;
                            }
                        }
                    }
                }
            }
        }
        pos.push(p);
        raster.entry(z).or_default().push(pos.len() - 1);
        pos.len() - 1
    };
    let mut tris = Vec::with_capacity(m.tris.len());
    for t in &m.tris {
        tris.push([id(t[0], &mut pos), id(t[1], &mut pos), id(t[2], &mut pos)]);
    }
    (pos, tris)
}

fn flaeche(pos: &[V3], t: &[usize; 3]) -> f64 {
    0.5 * len(cross(sub(pos[t[1]], pos[t[0]]), sub(pos[t[2]], pos[t[0]])))
}

/// Ausrichtung je zusammenhängendem Stück angleichen (Breitensuche über Kanten)
fn ausrichten(pos: &[V3], tris: &mut [[usize; 3]]) -> usize {
    let mut kanten: HashMap<(usize, usize), Vec<usize>> = HashMap::new();
    for (i, t) in tris.iter().enumerate() {
        for k in 0..3 {
            let (a, b) = (t[k], t[(k + 1) % 3]);
            kanten.entry((a.min(b), a.max(b))).or_default().push(i);
        }
    }
    let mut gesehen = vec![false; tris.len()];
    let mut gedreht = 0;
    for s in 0..tris.len() {
        if gesehen[s] {
            continue;
        }
        let mut stueck = vec![s];
        gesehen[s] = true;
        let mut q = VecDeque::from([s]);
        while let Some(i) = q.pop_front() {
            let t = tris[i];
            for k in 0..3 {
                let (a, b) = (t[k], t[(k + 1) % 3]);
                let Some(v) = kanten.get(&(a.min(b), a.max(b))) else { continue };
                if v.len() != 2 {
                    continue; // Rand oder nicht-mannigfaltig: dort nicht weiterlaufen
                }
                let j = if v[0] == i { v[1] } else { v[0] };
                if gesehen[j] {
                    continue;
                }
                // Nachbar muss die Kante gegenläufig haben (b → a)
                let u = tris[j];
                let gleich = (0..3).any(|m| u[m] == a && u[(m + 1) % 3] == b);
                if gleich {
                    tris[j].swap(1, 2);
                    gedreht += 1;
                }
                gesehen[j] = true;
                stueck.push(j);
                q.push_back(j);
            }
        }
        // nach außen: Volumen positiv
        let vol: f64 = stueck.iter().map(|&i| {
            let t = tris[i];
            dot(pos[t[0]], cross(pos[t[1]], pos[t[2]]))
        }).sum();
        if vol < 0.0 {
            for &i in &stueck {
                tris[i].swap(1, 2);
            }
            gedreht += stueck.len();
        }
    }
    gedreht
}

/// Randkanten zu geschlossenen Schleifen verketten
fn rand_schleifen(tris: &[[usize; 3]]) -> Vec<Vec<usize>> {
    let mut gerichtet: HashSet<(usize, usize)> = HashSet::new();
    for t in tris {
        for k in 0..3 {
            gerichtet.insert((t[k], t[(k + 1) % 3]));
        }
    }
    // Randkante: (a,b) ohne (b,a); das Loch läuft andersherum: b → a
    let mut weiter: HashMap<usize, Vec<usize>> = HashMap::new();
    for &(a, b) in &gerichtet {
        if !gerichtet.contains(&(b, a)) {
            weiter.entry(b).or_default().push(a);
        }
    }
    let mut out = Vec::new();
    let starts: Vec<usize> = weiter.keys().copied().collect();
    for s in starts {
        while weiter.get(&s).is_some_and(|v| !v.is_empty()) {
            let mut weg = vec![s];
            let mut x = s;
            loop {
                let Some(v) = weiter.get_mut(&x) else { break };
                let Some(y) = v.pop() else { break };
                if y == s {
                    break;
                }
                if weg.contains(&y) {
                    // Achterschleife: an der Wiederholung abschneiden
                    let p = weg.iter().position(|z| *z == y).unwrap();
                    let teil: Vec<usize> = weg.drain(p..).collect();
                    if teil.len() >= 3 {
                        out.push(teil);
                    }
                    weg.push(y);
                    x = y;
                    continue;
                }
                weg.push(y);
                x = y;
                if weg.len() > 200_000 {
                    break;
                }
            }
            if weg.len() >= 3 {
                out.push(weg);
            }
        }
    }
    out
}

/// Loch füllen: kleine Löcher per Ohrschneiden in der Ausgleichsebene, sonst Fächer zur Mitte
fn fuellen(pos: &mut Vec<V3>, tris: &mut Vec<[usize; 3]>, loch: &[usize]) {
    let n = loch.len();
    if n == 3 {
        tris.push([loch[0], loch[1], loch[2]]);
        return;
    }
    let pts: Vec<V3> = loch.iter().map(|&i| pos[i]).collect();
    let c = mul(pts.iter().fold([0.0; 3], |a, p| add(a, *p)), 1.0 / n as f64);
    // Normale nach Newell
    let mut nn = [0.0; 3];
    for i in 0..n {
        let (a, b) = (pts[i], pts[(i + 1) % n]);
        nn[0] += (a[1] - b[1]) * (a[2] + b[2]);
        nn[1] += (a[2] - b[2]) * (a[0] + b[0]);
        nn[2] += (a[0] - b[0]) * (a[1] + b[1]);
    }
    if dot(nn, nn) > 1e-18 {
        let nz = norm(nn);
        let hilf = if nz[0].abs() < 0.9 { [1.0, 0.0, 0.0] } else { [0.0, 1.0, 0.0] };
        let u = norm(cross(hilf, nz));
        let v = cross(nz, u);
        let flach: Vec<f64> = pts.iter().flat_map(|p| {
            let d = sub(*p, c);
            [dot(d, u), dot(d, v)]
        }).collect();
        if let Ok(idx) = earcutr::earcut(&flach, &[], 2) {
            if idx.len() == (n - 2) * 3 {
                for t in idx.chunks(3) {
                    tris.push([loch[t[0]], loch[t[1]], loch[t[2]]]);
                }
                return;
            }
        }
    }
    pos.push(c);
    let m = pos.len() - 1;
    for i in 0..n {
        tris.push([loch[i], loch[(i + 1) % n], m]);
    }
}

fn zu_netz(pos: &[V3], tris: &[[usize; 3]]) -> Mesh {
    Mesh { tris: tris.iter().map(|t| [pos[t[0]], pos[t[1]], pos[t[2]]]).collect() }
}

pub fn reparieren(m: &Mesh) -> (Mesh, Bericht) {
    let mut b = Bericht::default();
    let diag = len(m.bbox().size()).max(1e-6);
    if crate::fest::zu_manifold(m).is_some() {
        b.dicht = true;
        return (m.clone(), b);
    }
    let mut bestes = m.clone();
    for tol in [diag * 1e-6, diag * 2e-5, diag * 2e-4] {
        let (mut pos, roh) = schweissen(m, tol);
        let vorher = m.tris.len() * 3;
        b.geschweisst = vorher.saturating_sub(pos.len());
        // kaputte und doppelte Dreiecke weg
        let mut gesehen: HashSet<[usize; 3]> = HashSet::new();
        let mut tris: Vec<[usize; 3]> = Vec::with_capacity(roh.len());
        for t in roh {
            if t[0] == t[1] || t[1] == t[2] || t[0] == t[2] || flaeche(&pos, &t) < 1e-14 {
                continue;
            }
            let mut k = t;
            k.sort();
            if gesehen.insert(k) {
                tris.push(t);
            }
        }
        // Kanten mit mehr als zwei Dreiecken: die kleinsten überzähligen entfernen
        let mut kanten: HashMap<(usize, usize), Vec<usize>> = HashMap::new();
        for (i, t) in tris.iter().enumerate() {
            for k in 0..3 {
                let (a, c) = (t[k], t[(k + 1) % 3]);
                kanten.entry((a.min(c), a.max(c))).or_default().push(i);
            }
        }
        let mut weg: HashSet<usize> = HashSet::new();
        for v in kanten.values() {
            if v.len() > 2 {
                let mut w = v.clone();
                w.sort_by(|x, y| flaeche(&pos, &tris[*y]).partial_cmp(&flaeche(&pos, &tris[*x])).unwrap());
                weg.extend(w.into_iter().skip(2));
            }
        }
        b.entfernt = m.tris.len() - tris.len() + weg.len();
        let mut tris: Vec<[usize; 3]> = tris.into_iter().enumerate().filter(|(i, _)| !weg.contains(i)).map(|(_, t)| t).collect();
        b.gedreht = ausrichten(&pos, &mut tris);
        let loecher = rand_schleifen(&tris);
        b.loecher = loecher.len();
        for l in &loecher {
            fuellen(&mut pos, &mut tris, l);
        }
        let mut netz = zu_netz(&pos, &tris);
        netz.fix_orientation();
        if let Some(mf) = crate::fest::zu_manifold(&netz) {
            b.dicht = true;
            let mut r = crate::fest::zu_mesh(&mf);
            r.fix_orientation();
            return (r, b);
        }
        bestes = netz;
    }
    (bestes, b)
}

#[cfg(test)]
mod tests {
    use super::*;
    use manifold_csg::Manifold;

    #[test]
    fn loch_und_naht_werden_dicht() {
        let mut m = crate::fest::zu_mesh(&Manifold::sphere(20.0, 48));
        // Loch: alle Dreiecke oben weg
        m.tris.retain(|t| t.iter().any(|p| p[2] < 17.0));
        // Naht öffnen: Punkte rechts minimal verschieben
        m.map(|p| if p[0] > 0.0 { [p[0] + 1e-7, p[1], p[2]] } else { p });
        // ein Dreieck umdrehen, eins doppelt
        m.tris[5].swap(1, 2);
        let d = m.tris[9];
        m.tris.push(d);
        assert!(crate::fest::zu_manifold(&m).is_none());
        let (r, b) = reparieren(&m);
        assert!(b.dicht, "{b:?}");
        assert!(b.loecher >= 1);
        assert!(r.volume() > 30000.0, "Volumen {}", r.volume());
    }
}
