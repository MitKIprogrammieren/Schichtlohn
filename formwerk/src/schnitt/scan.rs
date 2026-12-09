//! Scannen nach dem Vorbild von Cleave: Formwerk zerlegt ein Modell selbst in N Teile –
//! an den natürlichen Trennstellen (Hals, Schultern, Hüfte, Gelenke), nie quer durchs Gesicht.
//!
//! Ablauf:
//! 1. Enden des Modells suchen (Kopf, Hände, Füße …): Punkte mit großer Oberflächen-Entfernung
//!    zur Mitte und zueinander (Farthest-Point-Sampling über die Netzkanten).
//! 2. Von jedem Ende aus läuft „Antippen“ (vorschlag.rs) das Glied ab und meldet Engstellen.
//! 3. Die deutlichsten Engstellen werden nacheinander angenommen, solange sie genau ein
//!    bisheriges Teil sauber in zwei Teile zerlegen. Reicht das nicht, teilen gerade Schnitte
//!    das größte Teil an seiner schmalsten Stelle.
//! Ergebnis ist eine Einteilung je Dreieck. Nachbessern (Pinsel, Lasso, Rechteck, Zusammen,
//! Aufteilen, An Kante) ändert nur diese Einteilung; erst „Schneiden“ zerlegt wirklich –
//! ungeänderte Grenzen als ebener Schnitt, nachgemalte als gebogene Naht.
use super::anbau::{self, Anbau};
use super::vorschlag::{self, Nachbarn};
use super::{Rahmen, Stand, Verbindung};
use crate::mesh::{Mesh, V3, add, cross, dot, len, mul, norm, sub};
use crate::section;
use anyhow::{Result, bail};
use serde::{Deserialize, Serialize};
use std::cmp::Ordering;
use std::collections::{BinaryHeap, HashMap, HashSet};
use std::sync::{Arc, Mutex, OnceLock};

/// Wie eine Grenze geschnitten wird
#[derive(Serialize, Deserialize, Clone, Copy, PartialEq, Debug)]
#[serde(rename_all = "lowercase")]
pub enum Art {
    /// ebener Schnitt am Glied (nur dieses Stück)
    Rand,
    /// ebener Schnitt durch das ganze Teil
    Alle,
    /// nachgemalte Grenze: gebogene Naht
    Naht,
    /// Einsatz (z. B. Auge): wird als Scheibe herausgetrennt, das Teil bekommt eine passende Tasche
    Einsatz,
}

#[derive(Serialize, Clone, Debug)]
pub struct Segment {
    pub id: u16,
    /// Teil, von dem dieses abgetrennt wird (0 = Grundteil)
    pub eltern: u16,
    pub art: Art,
    pub punkt: V3,
    pub normale: V3,
    pub ring: Vec<V3>,
    /// weitere Schnittringe (gerader Schnitt durch mehrere Glieder, z. B. beide Beine)
    #[serde(default)]
    pub ringe: Vec<Vec<V3>>,
    pub titel: String,
    /// Verbinder an der Fuge zum Elternteil
    pub anbau: Anbau,
    // für die Anzeige
    pub flaeche: f64,
    pub groesse: V3,
    pub passt: bool,
}

pub struct Scan {
    pub teil: u32,
    pub mesh: Arc<Mesh>,
    nb: Nachbarn,
    /// Teil je Dreieck
    pub labels: Vec<u16>,
    pub segmente: Vec<Segment>,
    flaechen: Vec<f64>,
    pub bett: V3,
}

fn tri_flaeche(t: &[V3; 3]) -> f64 {
    0.5 * len(cross(sub(t[1], t[0]), sub(t[2], t[0])))
}

#[derive(Copy, Clone, PartialEq)]
struct Abst(f64, u32);
impl Eq for Abst {}
impl Ord for Abst {
    fn cmp(&self, o: &Self) -> Ordering {
        o.0.partial_cmp(&self.0).unwrap_or(Ordering::Equal)
    }
}
impl PartialOrd for Abst {
    fn partial_cmp(&self, o: &Self) -> Option<Ordering> {
        Some(self.cmp(o))
    }
}

/// Oberflächen-Abstand (Dijkstra über die Kanten), mehrere Startpunkte, aktualisiert `d`
fn dijkstra(nb: &Nachbarn, start: &[u32], d: &mut [f64]) {
    let mut heap = BinaryHeap::new();
    for &s in start {
        d[s as usize] = 0.0;
        heap.push(Abst(0.0, s));
    }
    while let Some(Abst(x, i)) = heap.pop() {
        if x > d[i as usize] {
            continue;
        }
        for &j in &nb.nb[i as usize] {
            let y = x + len(sub(nb.pos[i as usize], nb.pos[j as usize]));
            if y < d[j as usize] {
                d[j as usize] = y;
                heap.push(Abst(y, j));
            }
        }
    }
}

/// Größe in Drucklage (Hauptachsen), absteigend sortiert
fn hauptmasse(m: &Mesh, tris: impl Iterator<Item = usize> + Clone) -> V3 {
    hauptachsen(m, tris).0
}

/// Hauptachsen mit ihrer Ausdehnung, längste zuerst
fn hauptachsen(m: &Mesh, tris: impl Iterator<Item = usize> + Clone) -> (V3, [V3; 3]) {
    let mut c = [0.0; 3];
    let mut n = 0.0;
    for i in tris.clone() {
        for p in &m.tris[i] {
            c = add(c, *p);
            n += 1.0;
        }
    }
    if n == 0.0 {
        return ([0.0; 3], [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]);
    }
    c = mul(c, 1.0 / n);
    let mut k = [[0.0f64; 3]; 3];
    for i in tris.clone() {
        for p in &m.tris[i] {
            let d = sub(*p, c);
            for a in 0..3 {
                for b in 0..3 {
                    k[a][b] += d[a] * d[b];
                }
            }
        }
    }
    // Hauptachsen per Potenzmethode (drei Achsen nacheinander)
    let mut achsen: Vec<V3> = Vec::new();
    for _ in 0..3 {
        let mut v = [0.577, 0.577, 0.577];
        if achsen.len() == 1 {
            v = norm(cross(achsen[0], [0.3, 0.9, 0.1]));
        }
        for _ in 0..60 {
            let mut w = [0.0; 3];
            for a in 0..3 {
                w[a] = k[a][0] * v[0] + k[a][1] * v[1] + k[a][2] * v[2];
            }
            for e in &achsen {
                w = sub(w, mul(*e, dot(w, *e)));
            }
            if dot(w, w) < 1e-18 {
                break;
            }
            v = norm(w);
        }
        for e in &achsen {
            v = sub(v, mul(*e, dot(v, *e)));
        }
        if dot(v, v) < 1e-12 {
            v = if achsen.len() == 2 { cross(achsen[0], achsen[1]) } else { [0.0, 0.0, 1.0] };
        }
        achsen.push(norm(v));
    }
    let mut s = [0.0; 3];
    for (a, e) in achsen.iter().enumerate() {
        let (mut lo, mut hi) = (f64::MAX, f64::MIN);
        for i in tris.clone() {
            for p in &m.tris[i] {
                let x = dot(*p, *e);
                lo = lo.min(x);
                hi = hi.max(x);
            }
        }
        s[a] = hi - lo;
    }
    let mut ix = [0usize, 1, 2];
    ix.sort_by(|a, b| s[*b].partial_cmp(&s[*a]).unwrap());
    ([s[ix[0]], s[ix[1]], s[ix[2]]], [achsen[ix[0]], achsen[ix[1]], achsen[ix[2]]])
}

fn passt_ins_bett(s: V3, bett: V3) -> bool {
    let mut b = bett;
    b.sort_by(|x, y| y.partial_cmp(x).unwrap());
    s[0] <= b[0] && s[1] <= b[1] && s[2] <= b[2]
}

impl Scan {
    fn neu(teil: u32, mesh: Arc<Mesh>, bett: V3) -> Self {
        let nb = Nachbarn::neu(&mesh);
        let flaechen = mesh.tris.iter().map(tri_flaeche).collect();
        let n = mesh.tris.len();
        Scan {
            teil,
            mesh,
            nb,
            labels: vec![1; n],
            segmente: vec![Segment {
                id: 1,
                eltern: 0,
                art: Art::Alle,
                punkt: [0.0; 3],
                normale: [0.0, 0.0, 1.0],
                ring: vec![],
                ringe: vec![],
                titel: "Grundteil".into(),
                anbau: Anbau::default(),
                flaeche: 0.0,
                groesse: [0.0; 3],
                passt: true,
            }],
            flaechen,
            bett,
        }
    }

    /// Eckpunkt-Nummer je Dreiecksecke (tri*3 + k)
    pub fn ecken(&self) -> &[u32] {
        &self.nb.id
    }

    fn gesamt(&self) -> f64 {
        self.flaechen.iter().sum()
    }

    fn neue_id(&self) -> u16 {
        self.segmente.iter().map(|s| s.id).max().unwrap_or(0) + 1
    }

    fn seg(&self, id: u16) -> Option<&Segment> {
        self.segmente.iter().find(|s| s.id == id)
    }

    fn seg_mut(&mut self, id: u16) -> Option<&mut Segment> {
        self.segmente.iter_mut().find(|s| s.id == id)
    }

    /// Dreiecke, die zu einem Satz Ecken (Läufe über tri*3+k) gehören (mind. 2 Ecken)
    fn dreiecke_aus_laeufen(&self, laeufe: &[[u32; 2]]) -> Vec<usize> {
        let mut z = vec![0u8; self.mesh.tris.len()];
        for l in laeufe {
            for c in l[0]..l[0] + l[1] {
                z[(c / 3) as usize] += 1;
            }
        }
        z.iter().enumerate().filter(|(_, n)| **n >= 2).map(|(i, _)| i).collect()
    }

    /// Prüft, ob `g` genau ein Teil sauber teilt (andere Teile ganz oder gar nicht enthält).
    /// Liefert das geteilte Teil und die Dreiecke, die neu werden.
    fn pruefen(&self, g: &[usize], min_anteil: f64) -> Option<(u16, Vec<usize>)> {
        let mut drin: HashMap<u16, f64> = HashMap::new();
        for &i in g {
            *drin.entry(self.labels[i]).or_default() += self.flaechen[i];
        }
        let mut ganz: HashMap<u16, f64> = HashMap::new();
        for (i, l) in self.labels.iter().enumerate() {
            if drin.contains_key(l) {
                *ganz.entry(*l).or_default() += self.flaechen[i];
            }
        }
        let g_flaeche: f64 = drin.values().sum();
        let mut teil: Option<u16> = None;
        for (l, a) in &drin {
            let t = ganz[l];
            if *a >= 0.97 * t {
                continue; // ganz enthalten (z. B. die schon abgetrennte Hand im Arm)
            }
            if *a <= 0.03 * g_flaeche {
                continue; // nur gestreift
            }
            if teil.is_some() {
                return None; // zwei Teile angeschnitten
            }
            teil = Some(*l);
        }
        let s = teil?;
        let min = min_anteil * self.gesamt();
        let a = drin[&s];
        if a < min || ganz[&s] - a < min {
            return None;
        }
        Some((s, g.iter().copied().filter(|&i| self.labels[i] == s).collect()))
    }

    /// Neues Teil aus den Dreiecken `neu` (bisher Teil `s`) anlegen
    fn abtrennen(&mut self, s: u16, neu: &[usize], g: &[usize], mut seg: Segment) -> u16 {
        let id = self.neue_id();
        for &i in neu {
            self.labels[i] = id;
        }
        // ganz enthaltene Kinder von s hängen jetzt am neuen Teil
        let enthalten: HashSet<u16> = g.iter().map(|&i| self.labels[i]).filter(|l| *l != id).collect();
        for x in self.segmente.iter_mut() {
            if x.eltern == s && enthalten.contains(&x.id) {
                x.eltern = id;
            }
        }
        seg.id = id;
        seg.eltern = s;
        self.segmente.push(seg);
        id
    }

    fn vorschlag_annehmen(&mut self, v: &vorschlag::Vorschlag, min_anteil: f64) -> Option<u16> {
        let mut g = self.dreiecke_aus_laeufen(&v.glied);
        // Das Glied ist immer das kleinere Stück (nach Fläche, nicht nach Eckenzahl)
        let a: f64 = g.iter().map(|&i| self.flaechen[i]).sum();
        if a > 0.5 * self.gesamt() {
            let drin: HashSet<usize> = g.into_iter().collect();
            g = (0..self.labels.len()).filter(|i| !drin.contains(i)).collect();
        }
        let (s, neu) = self.pruefen(&g, min_anteil)?;
        let seg = Segment {
            id: 0,
            eltern: 0,
            art: Art::Rand,
            punkt: v.punkt,
            normale: v.normale,
            ring: v.ring.clone(),
            ringe: vec![],
            titel: v.titel.clone(),
            anbau: Anbau::default(),
            flaeche: 0.0,
            groesse: [0.0; 3],
            passt: true,
        };
        Some(self.abtrennen(s, &neu, &g, seg))
    }

    /// Gerader Schnitt durch ein Teil an seiner schmalsten Stelle (quer zur Längsachse)
    fn eben_teilen(&mut self, s: u16, min_anteil: f64) -> Option<u16> {
        let tris: Vec<usize> = (0..self.labels.len()).filter(|&i| self.labels[i] == s).collect();
        if tris.len() < 8 {
            return None;
        }
        let mut teil = Mesh::new();
        for &i in &tris {
            teil.tris.push(self.mesh.tris[i]);
        }
        // quer zur Längsachse des Teils, an der schmalsten Stelle im mittleren Bereich
        let (_, achsen) = hauptachsen(&self.mesh, tris.iter().copied());
        let mut best: Option<(f64, V3, f64)> = None; // (Fläche, Achse, Höhe)
        for (rang, ax) in achsen.iter().take(2).enumerate() {
            let rf = Rahmen::neu(*ax);
            let lok = rf.netz_hin(&teil);
            let lb = lok.bbox();
            let span = lb.max[2] - lb.min[2];
            for k in 0..=24 {
                let h = lb.min[2] + span * (0.3 + 0.4 * k as f64 / 24.0);
                let a = section::section_area(&lok, 2, h);
                // die Längsachse klar bevorzugen
                let w = a * if rang == 0 { 1.0 } else { 2.5 };
                if a > 1e-6 && best.as_ref().is_none_or(|x| w < x.0) {
                    best = Some((w, *ax, h));
                }
            }
        }
        let (_, ax, h) = best?;
        let rf = Rahmen::neu(ax);
        let oben: Vec<usize> = tris.iter().copied().filter(|&i| {
            let t = &self.mesh.tris[i];
            (rf.hin(t[0])[2] + rf.hin(t[1])[2] + rf.hin(t[2])[2]) / 3.0 > h
        }).collect();
        let (_, neu) = self.pruefen(&oben, min_anteil * 0.5)?;
        let punkt = rf.her([0.0, 0.0, h]);
        let lok = rf.netz_hin(&teil);
        let ring: Vec<V3> = section::section(&lok, 2, h)
            .into_iter()
            .max_by(|a, b| a.area().partial_cmp(&b.area()).unwrap())
            .map(|p| p.outer.iter().map(|q| rf.her([q[0], q[1], h])).collect())
            .unwrap_or_default();
        let punkt = if ring.is_empty() { punkt } else { mul(ring.iter().fold([0.0; 3], |a, p| add(a, *p)), 1.0 / ring.len() as f64) };
        let seg = Segment {
            id: 0,
            eltern: 0,
            art: Art::Alle,
            punkt,
            normale: ax,
            ring,
            ringe: vec![],
            titel: "Gerader Schnitt".into(),
            anbau: Anbau::default(),
            flaeche: 0.0,
            groesse: [0.0; 3],
            passt: true,
        };
        Some(self.abtrennen(s, &neu, &oben, seg))
    }


    /// Elternteil jedes Teils neu bestimmen: das Teil auf der anderen Seite seines Schnittrings
    /// (ohne Ring: das Teil mit der längsten gemeinsamen Grenze). Wurzel ist das größte Teil.
    fn eltern_neu(&mut self) {
        if self.segmente.len() < 2 {
            return;
        }
        let n = self.mesh.tris.len();
        let mut kanten: HashMap<(u32, u32), usize> = HashMap::with_capacity(n * 3);
        for t in 0..n {
            for k in 0..3 {
                kanten.insert((self.nb.id[t * 3 + k], self.nb.id[t * 3 + (k + 1) % 3]), t);
            }
        }
        // Grenzkanten je Teil: (Nachbarteil, Mitte, Länge)
        let mut grenzen: HashMap<u16, Vec<(u16, V3, f64)>> = HashMap::new();
        for t in 0..n {
            let l = self.labels[t];
            for k in 0..3 {
                let a = self.nb.id[t * 3 + k];
                let b = self.nb.id[t * 3 + (k + 1) % 3];
                if let Some(&u) = kanten.get(&(b, a)) {
                    let lu = self.labels[u];
                    if lu != l {
                        let (pa, pb) = (self.nb.pos[a as usize], self.nb.pos[b as usize]);
                        grenzen.entry(l).or_default().push((lu, mul(add(pa, pb), 0.5), len(sub(pa, pb))));
                    }
                }
            }
        }
        let mut je: HashMap<u16, f64> = HashMap::new();
        for (i, l) in self.labels.iter().enumerate() {
            *je.entry(*l).or_default() += self.flaechen[i];
        }
        let wurzel = je.iter().max_by(|a, b| a.1.partial_cmp(b.1).unwrap()).map(|x| *x.0).unwrap_or(1);
        let mut eltern: HashMap<u16, u16> = HashMap::new();
        for s in &self.segmente {
            if s.id == wurzel {
                continue;
            }
            let Some(g) = grenzen.get(&s.id) else { continue };
            let mut stimmen: HashMap<u16, f64> = HashMap::new();
            let ring: Vec<V3> = s.ring.iter().chain(s.ringe.iter().flatten()).copied().collect();
            let r = if ring.len() > 2 {
                let c = mul(ring.iter().fold([0.0; 3], |a, x| add(a, *x)), 1.0 / ring.len() as f64);
                (ring.iter().map(|x| len(sub(*x, c))).sum::<f64>() / ring.len() as f64 * 0.35).max(1.0)
            } else {
                0.0
            };
            for (nb, m, l) in g {
                let nah = r > 0.0 && ring.iter().any(|q| len(sub(*q, *m)) < r);
                *stimmen.entry(*nb).or_default() += if nah { l * 100.0 } else { *l };
            }
            if let Some((e, _)) = stimmen.into_iter().max_by(|a, b| a.1.partial_cmp(&b.1).unwrap()) {
                eltern.insert(s.id, e);
            }
        }
        // Kreise auflösen: wer nicht zur Wurzel führt, hängt direkt an der Wurzel
        for s in self.segmente.iter_mut() {
            if s.id == wurzel {
                s.eltern = 0;
                continue;
            }
            let mut x = s.id;
            let mut ok = false;
            for _ in 0..64 {
                match eltern.get(&x) {
                    Some(&e) if e == wurzel => {
                        ok = true;
                        break;
                    }
                    Some(&e) => x = e,
                    None => break,
                }
            }
            s.eltern = if ok { eltern[&s.id] } else { wurzel };
        }
    }

    /// Kennzahlen je Teil (Fläche, Größe, passt aufs Bett)
    fn auswerten(&mut self) {
        let ges = self.gesamt().max(1e-9);
        let mut je: HashMap<u16, Vec<usize>> = HashMap::new();
        for (i, l) in self.labels.iter().enumerate() {
            je.entry(*l).or_default().push(i);
        }
        // leere Teile entfernen (Kinder an die Eltern hängen)
        let leer: Vec<(u16, u16)> = self.segmente.iter().filter(|s| !je.contains_key(&s.id)).map(|s| (s.id, s.eltern)).collect();
        for (id, el) in leer {
            for x in self.segmente.iter_mut() {
                if x.eltern == id {
                    x.eltern = el;
                }
            }
            self.segmente.retain(|s| s.id != id);
        }
        self.eltern_neu();
        let mesh = self.mesh.clone();
        let bett = self.bett;
        for s in self.segmente.iter_mut() {
            let t = je.get(&s.id).cloned().unwrap_or_default();
            s.flaeche = t.iter().map(|&i| self.flaechen[i]).sum::<f64>() / ges;
            s.groesse = hauptmasse(&mesh, t.iter().copied());
            s.passt = passt_ins_bett(s.groesse, bett);
        }
    }

    /// Enden des Modells: Farthest-Point-Sampling über die Oberfläche
    fn enden(&self, anzahl: usize) -> Vec<u32> {
        let nv = self.nb.pos.len();
        if nv == 0 {
            return vec![];
        }
        // Mitte: Ecke am nächsten am Flächenschwerpunkt
        let mut c = [0.0; 3];
        let mut a = 0.0;
        for (t, f) in self.mesh.tris.iter().zip(&self.flaechen) {
            c = add(c, mul(add(add(t[0], t[1]), t[2]), f / 3.0));
            a += f;
        }
        c = mul(c, 1.0 / a.max(1e-12));
        let mitte = (0..nv).min_by(|&i, &j| len(sub(self.nb.pos[i], c)).partial_cmp(&len(sub(self.nb.pos[j], c))).unwrap()).unwrap() as u32;
        let mut d = vec![f64::INFINITY; nv];
        dijkstra(&self.nb, &[mitte], &mut d);
        let mut gewaehlt = Vec::new();
        // erstes Ende: am weitesten von der Mitte; danach am weitesten von allen bisherigen
        let mut dmin = vec![f64::INFINITY; nv];
        for _ in 0..anzahl {
            let quelle = if gewaehlt.is_empty() { &d } else { &dmin };
            let Some((i, w)) = quelle.iter().enumerate().max_by(|x, y| {
                let a = if x.1.is_finite() { *x.1 } else { 1e18 };
                let b = if y.1.is_finite() { *y.1 } else { 1e18 };
                a.partial_cmp(&b).unwrap()
            }) else {
                break;
            };
            if *w <= 0.0 {
                break;
            }
            gewaehlt.push(i as u32);
            dijkstra(&self.nb, &[i as u32], &mut dmin);
        }
        gewaehlt
    }

    /// Kandidaten für Schnitte an den Enden (parallel gerechnet), beste zuerst
    fn kandidaten(&self, anzahl_enden: usize) -> Vec<vorschlag::Vorschlag> {
        let enden = self.enden(anzahl_enden);
        // Normalen in einem Durchgang
        let mut normalen: HashMap<u32, V3> = enden.iter().map(|e| (*e, [0.0; 3])).collect();
        for (c, id) in self.nb.id.iter().enumerate() {
            if let Some(n) = normalen.get_mut(id) {
                let t = &self.mesh.tris[c / 3];
                *n = add(*n, cross(sub(t[1], t[0]), sub(t[2], t[0])));
            }
        }
        let auftraege: Vec<(V3, V3)> = enden.iter().map(|e| (self.nb.pos[*e as usize], norm(normalen[e]))).collect();
        let faeden = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(2).clamp(1, 8);
        let ergebnis: Mutex<Vec<vorschlag::Vorschlag>> = Mutex::new(Vec::new());
        let naechster = std::sync::atomic::AtomicUsize::new(0);
        std::thread::scope(|sc| {
            for _ in 0..faeden {
                sc.spawn(|| loop {
                    let i = naechster.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                    let Some((p, n)) = auftraege.get(i) else { break };
                    let r = vorschlag::vorschlaege(&self.mesh, *p, *n, 3);
                    if std::env::var("FW_DEBUG").is_ok() {
                        eprintln!("ende {:?} n {:?} → {}", p.map(|x| x.round()), n.map(|x| (x * 10.0).round() / 10.0), r.as_ref().map(|v| v.len().to_string()).unwrap_or_else(|e| e.to_string()));
                    }
                    if let Ok(v) = r {
                        ergebnis.lock().unwrap().extend(v);
                    }
                });
            }
        });
        let mut v = ergebnis.into_inner().unwrap();
        v.sort_by(|a, b| a.guete.partial_cmp(&b.guete).unwrap_or(Ordering::Equal));
        v
    }

    /// Grenze zwischen Teil `l` und seinem Elternteil als geschlossene Linie (längste Schleife)
    pub fn grenze(&self, l: u16, eltern: u16) -> Vec<V3> {
        // Kante (Ecke a, Ecke b) → Dreieck; Grenzkanten: Dreieck in l, Nachbar in eltern
        let mut kanten: HashMap<(u32, u32), usize> = HashMap::with_capacity(self.mesh.tris.len() * 3);
        for t in 0..self.mesh.tris.len() {
            for k in 0..3 {
                let a = self.nb.id[t * 3 + k];
                let b = self.nb.id[t * 3 + (k + 1) % 3];
                kanten.insert((a, b), t);
            }
        }
        let mut naechste: HashMap<u32, u32> = HashMap::new();
        for t in 0..self.mesh.tris.len() {
            if self.labels[t] != l {
                continue;
            }
            for k in 0..3 {
                let a = self.nb.id[t * 3 + k];
                let b = self.nb.id[t * 3 + (k + 1) % 3];
                if let Some(&u) = kanten.get(&(b, a)) {
                    if self.labels[u] == eltern {
                        naechste.insert(a, b);
                    }
                }
            }
        }
        let mut gesehen: HashSet<u32> = HashSet::new();
        let mut beste: Vec<u32> = Vec::new();
        for &s in naechste.keys() {
            if gesehen.contains(&s) {
                continue;
            }
            let mut weg = vec![s];
            gesehen.insert(s);
            let mut x = s;
            while let Some(&y) = naechste.get(&x) {
                if y == s || gesehen.contains(&y) {
                    break;
                }
                gesehen.insert(y);
                weg.push(y);
                x = y;
            }
            if weg.len() > beste.len() {
                beste = weg;
            }
        }
        let schritt = (beste.len() / 240).max(1);
        beste.iter().step_by(schritt).map(|&i| self.nb.pos[i as usize]).collect()
    }

    /// Einteilung als Art::Naht markieren (Grenze wurde von Hand geändert)
    fn gemalt(&mut self, ids: &[u16]) {
        for id in ids {
            if *id == 1 {
                continue;
            }
            if let Some(s) = self.seg_mut(*id) {
                s.art = Art::Naht;
                if s.titel != "Nachgemalt" {
                    s.titel = "Nachgemalt".into();
                }
            }
        }
    }
}


/// Kandidat aus den Höhenlinien der Oberflächen-Entfernung von einem Ende
struct IsoKand {
    guete: f64,
    /// Anteil an der Oberfläche
    anteil: f64,
    tris: Vec<usize>,
    schleifen: Vec<Vec<V3>>,
    durchmesser: f64,
}

impl Scan {
    /// Höhenlinien der Entfernung `d` (je Ecke) auf Höhe `t` als geschlossene Schleifen
    fn hoehenlinien(&self, d: &[f64], t: f64) -> Vec<Vec<V3>> {
        let kante = |a: u32, b: u32| if a < b { (a, b) } else { (b, a) };
        // Stücke je Dreieck: zwei Kanten mit ihren Schnittpunkten
        let mut stuecke: Vec<[(u32, u32); 2]> = Vec::new();
        let mut punkt: HashMap<(u32, u32), V3> = HashMap::new();
        for tri in 0..self.mesh.tris.len() {
            let v = [self.nb.id[tri * 3], self.nb.id[tri * 3 + 1], self.nb.id[tri * 3 + 2]];
            let w = v.map(|i| d[i as usize]);
            let mut pk: Vec<(u32, u32)> = Vec::with_capacity(2);
            for k in 0..3 {
                let (a, b) = (k, (k + 1) % 3);
                if (w[a] < t) != (w[b] < t) {
                    let key = kante(v[a], v[b]);
                    if !punkt.contains_key(&key) {
                        let (i, j) = (key.0 as usize, key.1 as usize);
                        let f = (t - d[i]) / (d[j] - d[i]);
                        punkt.insert(key, add(self.nb.pos[i], mul(sub(self.nb.pos[j], self.nb.pos[i]), f)));
                    }
                    pk.push(key);
                }
            }
            if pk.len() == 2 {
                stuecke.push([pk[0], pk[1]]);
            }
        }
        let mut an: HashMap<(u32, u32), Vec<usize>> = HashMap::new();
        for (i, st) in stuecke.iter().enumerate() {
            an.entry(st[0]).or_default().push(i);
            an.entry(st[1]).or_default().push(i);
        }
        let mut benutzt = vec![false; stuecke.len()];
        let mut out = Vec::new();
        for s0 in 0..stuecke.len() {
            if benutzt[s0] {
                continue;
            }
            benutzt[s0] = true;
            let start = stuecke[s0][0];
            let mut weg = vec![punkt[&start]];
            let mut k = stuecke[s0][1];
            loop {
                if k == start {
                    break;
                }
                weg.push(punkt[&k]);
                let Some(&nx) = an.get(&k).and_then(|v| v.iter().find(|&&j| !benutzt[j])) else { break };
                benutzt[nx] = true;
                k = if stuecke[nx][0] == k { stuecke[nx][1] } else { stuecke[nx][0] };
            }
            if weg.len() >= 3 {
                out.push(weg);
            }
        }
        out
    }

    /// Engstellen von einem Ende aus: Umfang der Höhenlinien über der Entfernung
    fn iso_von(&self, ende: u32) -> Vec<IsoKand> {
        let nv = self.nb.pos.len();
        let mut d = vec![f64::INFINITY; nv];
        dijkstra(&self.nb, &[ende], &mut d);
        let n = self.mesh.tris.len();
        // je Dreieck: kleinste/größte Entfernung
        let mut dmax_tri = vec![0.0f64; n];
        let mut spanne = 0.0f64;
        for t in 0..n {
            let w = [0, 1, 2].map(|k| d[self.nb.id[t * 3 + k] as usize]);
            dmax_tri[t] = w[0].max(w[1]).max(w[2]);
            if dmax_tri[t].is_finite() {
                spanne = spanne.max(dmax_tri[t]);
            }
        }
        if spanne <= 0.0 {
            return vec![];
        }
        let stufen = 160usize;
        let schritt = spanne / stufen as f64;
        // Umfang je Stufe (alle Dreiecke, die die Stufe kreuzen) und Fläche innen
        let mut umfang = vec![0.0f64; stufen + 1];
        let mut flaeche = vec![0.0f64; stufen + 2];
        for t in 0..n {
            let ids = [self.nb.id[t * 3], self.nb.id[t * 3 + 1], self.nb.id[t * 3 + 2]];
            let w = ids.map(|i| d[i as usize]);
            if !(w[0].is_finite() && w[1].is_finite() && w[2].is_finite()) {
                continue;
            }
            let k = ((dmax_tri[t] / schritt).ceil() as usize).min(stufen + 1);
            flaeche[k] += self.flaechen[t];
            let lo = w[0].min(w[1]).min(w[2]);
            let (k0, k1) = (((lo / schritt).ceil() as usize).max(1), ((dmax_tri[t] / schritt).floor() as usize).min(stufen));
            for k in k0..=k1 {
                let h = k as f64 * schritt;
                let mut pk: Vec<V3> = Vec::new();
                for e in 0..3 {
                    let (a, b) = (e, (e + 1) % 3);
                    if (w[a] < h) != (w[b] < h) {
                        let f = (h - w[a]) / (w[b] - w[a]);
                        let pa = self.nb.pos[ids[a] as usize];
                        let pb = self.nb.pos[ids[b] as usize];
                        pk.push(add(pa, mul(sub(pb, pa), f)));
                    }
                }
                if pk.len() == 2 {
                    umfang[k] += len(sub(pk[0], pk[1]));
                }
            }
        }
        for k in 1..flaeche.len() {
            flaeche[k] += flaeche[k - 1];
        }
        let ges = self.gesamt();
        // geglättet
        let p: Vec<f64> = (0..=stufen).map(|k| {
            let a = k.saturating_sub(1);
            let b = (k + 1).min(stufen);
            (umfang[a] + umfang[k] + umfang[b]) / 3.0
        }).collect();
        // nur bis die Hälfte der Oberfläche erreicht ist
        let ende_k = (1..=stufen).find(|&k| flaeche[k] > 0.5 * ges).unwrap_or(stufen);
        if ende_k < 6 {
            return vec![];
        }
        let guete_bei = |k: usize| p[k] / p[k + 1..=ende_k].iter().cloned().fold(0.0, f64::max).max(1e-9);
        let mut stellen: Vec<(f64, usize)> = Vec::new();
        for k in 3..ende_k.saturating_sub(1) {
            if p[k] <= 1e-9 || flaeche[k] < 0.002 * ges {
                continue;
            }
            let g = guete_bei(k);
            if g > 0.75 {
                continue;
            }
            // örtliches Minimum
            let lo = k.saturating_sub(3).max(1);
            let hi = (k + 3).min(ende_k);
            if (lo..=hi).any(|j| p[j] < p[k] - 1e-9) {
                continue;
            }
            // Engstelle: nicht dicker als vorher (sonst Kuppel/Kopf-Mitte)
            let vor_max = p[1..k].iter().cloned().fold(0.0, f64::max);
            if k > 4 && vor_max > 0.0 && p[k] > 1.05 * vor_max {
                continue;
            }
            // auf einem Plateau die Stelle kurz vor dem Anstieg wählen (Schulter, nicht Ellbogen)
            let mut kk = k;
            while kk + 1 < ende_k && p[kk + 1] <= p[k] * 1.04 && kk - k < 40 {
                kk += 1;
            }
            if kk > k && kk + 1 < ende_k && p[kk + 1] > p[kk] * 1.15 {
                kk -= 1;
            }
            if stellen.iter().all(|(_, j)| j.abs_diff(kk) >= 6) {
                stellen.push((g, kk));
            }
        }
        stellen.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap());
        let lang = |l: &Vec<V3>| (0..l.len()).map(|i| len(sub(l[i], l[(i + 1) % l.len()]))).sum::<f64>();
        let mut out = Vec::new();
        for (g, k) in stellen.into_iter().take(4) {
            let t = k as f64 * schritt;
            let tris: Vec<usize> = (0..n).filter(|&i| dmax_tri[i] <= t).collect();
            let a: f64 = tris.iter().map(|&i| self.flaechen[i]).sum();
            if a < 0.002 * ges || a > 0.5 * ges {
                continue;
            }
            let mut schleifen = self.hoehenlinien(&d, t);
            let gesamt_l: f64 = schleifen.iter().map(lang).sum();
            schleifen.retain(|l| lang(l) > 0.15 * gesamt_l);
            schleifen.sort_by(|a, b| lang(b).partial_cmp(&lang(a)).unwrap());
            if schleifen.is_empty() {
                continue;
            }
            let u = lang(&schleifen[0]);
            out.push(IsoKand { guete: g, anteil: a / ges, tris, schleifen, durchmesser: u / std::f64::consts::PI });
        }
        out
    }

    fn iso_annehmen(&mut self, k: &IsoKand, min_anteil: f64) -> Option<u16> {
        let dbg = std::env::var("FW_DEBUG").is_ok();
        let Some((s, neu)) = self.pruefen(&k.tris, min_anteil) else {
            if dbg {
                eprintln!("  abgelehnt (prüfen): güte {:.3} tris {}", k.guete, k.tris.len());
            }
            return None;
        };
        let alle: Vec<V3> = k.schleifen.iter().flatten().copied().collect();
        let (c, nrm) = super::ebene_aus_punkten(&alle)?;
        // Nur echte Fortsätze (Kopf, Arm, Ohr …), keine flachen Flecken auf einer großen Fläche
        let hoehe = k.tris.iter().flat_map(|&i| self.mesh.tris[i].iter()).map(|p| dot(sub(*p, c), nrm)).fold((0.0f64, 0.0f64), |(a, b), x| (a.max(x), b.min(x)));
        let hoch = hoehe.0.max(-hoehe.1);
        let lang = |l: &Vec<V3>| (0..l.len()).map(|i| len(sub(l[i], l[(i + 1) % l.len()]))).sum::<f64>();
        let laengen: Vec<f64> = k.schleifen.iter().map(lang).collect();
        let groesst = laengen.iter().cloned().fold(0.0, f64::max);
        // mehrere Ringe nur bei klarer Engstelle und ähnlich großen Ringen (zwei Beine) – nicht Fleck mit Löchern
        if laengen.len() > 1 && k.guete > 0.35 {
            return None;
        }
        if k.guete > 0.5 || laengen.iter().any(|l| *l < 0.5 * groesst) {
            return None;
        }
        if hoch < 0.6 * groesst / std::f64::consts::PI {
            if dbg {
                eprintln!("  abgelehnt (flach): güte {:.3} hoch {:.1} ringe {:?}", k.guete, hoch, laengen.iter().map(|x| x.round()).collect::<Vec<_>>());
            }
            return None;
        }
        if std::env::var("FW_DEBUG").is_ok() {
            eprintln!("annehmen: güte {:.3} ringe {:?} hoch {:.1} tris {}", k.guete, laengen.iter().map(|x| x.round()).collect::<Vec<_>>(), hoch, k.tris.len());
        }
        let abw = alle.iter().map(|p| dot(sub(*p, c), nrm).abs()).fold(0.0, f64::max);
        let eben = abw < (0.3 * k.durchmesser).max(1.0);
        // Normale vom Teil weg zum Glied (nur für die Anzeige)
        let gm = {
            let mut m = [0.0; 3];
            for &i in &neu {
                m = add(m, self.mesh.tris[i][0]);
            }
            mul(m, 1.0 / neu.len().max(1) as f64)
        };
        let nrm = if dot(sub(gm, c), nrm) < 0.0 { mul(nrm, -1.0) } else { nrm };
        let rf = Rahmen::neu(nrm);
        let flach = |l: &Vec<V3>| -> Vec<V3> {
            let h = rf.hin(c)[2];
            l.iter().map(|p| {
                let q = rf.hin(*p);
                rf.her([q[0], q[1], h])
            }).collect()
        };
        let (art, ring, ringe) = if k.schleifen.len() > 1 {
            if !eben {
                return None;
            }
            (Art::Alle, flach(&k.schleifen[0]), k.schleifen[1..].iter().map(flach).collect())
        } else if eben {
            (Art::Rand, flach(&k.schleifen[0]), vec![])
        } else {
            (Art::Naht, k.schleifen[0].clone(), vec![])
        };
        // Ebener Schnitt am Glied: Die Ebene muss das Glied als eigene Fläche treffen (nicht mitten
        // durch den Körper). Sonst ein Stück weiter zum Glied hin schieben.
        let mut nrm_neu = nrm;
        let (art, ring, neu) = if art == Art::Rand {
            match self.ebene_frei(c, nrm, k.durchmesser) {
                Some((_, r, n2)) => {
                    let rc = mul(r.iter().fold([0.0; 3], |a, x| add(a, *x)), 1.0 / r.len().max(1) as f64);
                    // was diesseits der Ebene liegt (und nah am Ring), bleibt beim Elternteil
                    let neu: Vec<usize> = neu.into_iter().filter(|&i| {
                        let t = &self.mesh.tris[i];
                        let m = mul(add(add(t[0], t[1]), t[2]), 1.0 / 3.0);
                        dot(sub(m, rc), n2) > 0.0 || len(sub(m, rc)) > 1.5 * k.durchmesser
                    }).collect();
                    nrm_neu = n2;
                    (Art::Rand, r, neu)
                }
                None => (Art::Naht, k.schleifen[0].clone(), neu),
            }
        } else {
            (art, ring, neu)
        };
        if neu.is_empty() {
            return None;
        }
        let punkt = if art == Art::Alle { c } else { ring[0] };
        let seg = Segment {
            id: 0,
            eltern: 0,
            art,
            punkt,
            normale: nrm_neu,
            ring,
            ringe,
            titel: if art == Art::Naht { "Engstelle (gebogen)".into() } else { "Engstelle".into() },
            anbau: Anbau::default(),
            flaeche: 0.0,
            groesse: [0.0; 3],
            passt: true,
        };
        let g = k.tris.clone();
        Some(self.abtrennen(s, &neu, &g, seg))
    }

    /// Ebene durch c (Normale n zum Glied hin) so weit verschieben, bis der Querschnitt dort
    /// eine eigene Fläche um die Achse ist. Liefert Verschiebung und Ring (Welt).
    fn ebene_frei(&self, c: V3, n0: V3, dm: f64) -> Option<(f64, Vec<V3>, V3)> {
        let r = 3.0 * dm.max(2.0);
        let nahe_welt = Mesh { tris: self.mesh.tris.iter().filter(|t| t.iter().any(|p| len(sub(*p, c)) < r)).cloned().collect() };
        let soll = std::f64::consts::PI * (dm / 2.0).powi(2);
        // Querschnitt um die Achse bei Verschiebung h (Ebene durch c + h·n)
        let schnitt = |n: V3, h: f64| -> Option<(f64, Vec<V3>)> {
            let rf = Rahmen::neu(n);
            let lok = rf.netz_hin(&nahe_welt);
            let q = rf.hin(c);
            section::section(&lok, 2, q[2] + h)
                .into_iter()
                .filter(|p| {
                    let a = p.area();
                    let k = p.outer.len().max(1) as f64;
                    let m = [p.outer.iter().map(|x| x[0]).sum::<f64>() / k, p.outer.iter().map(|x| x[1]).sum::<f64>() / k];
                    (m[0] - q[0]).hypot(m[1] - q[1]) < 0.6 * dm && a > 0.3 * soll && a < 2.5 * soll
                })
                .min_by(|a, b| a.area().partial_cmp(&b.area()).unwrap())
                .map(|p| (p.area(), p.outer.iter().map(|x| rf.her([x[0], x[1], q[2] + h])).collect()))
        };
        let kipp = |n: V3, a: f64, b: f64| -> V3 {
            let rf = Rahmen::neu(n);
            norm(add(add(n, mul(rf.u, a.to_radians().tan())), mul(rf.v, b.to_radians().tan())))
        };
        for i in 0..=30 {
            let h = i as f64 * 0.05 * dm;
            // quer zum Glied stellen: kleinste Fläche an dieser Stelle
            let mut best: Option<(f64, V3, Vec<V3>)> = schnitt(n0, h).map(|(a, r)| (a, n0, r));
            let Some(_) = best else { continue };
            for schritt in [16.0, 8.0, 4.0] {
                let basis = best.as_ref().unwrap().1;
                for (a, b) in [(-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0), (-1.0, -1.0), (1.0, 1.0), (-1.0, 1.0), (1.0, -1.0)] {
                    let n = kipp(basis, a * schritt, b * schritt);
                    if dot(n, n0) < 0.7 {
                        continue;
                    }
                    if let Some((fl, ring)) = schnitt(n, h) {
                        if fl < best.as_ref().unwrap().0 * 0.995 {
                            best = Some((fl, n, ring));
                        }
                    }
                }
            }
            let (_, n, ring) = best.unwrap();
            return Some((h, ring, n));
        }
        None
    }

    /// Kandidaten von allen Enden (parallel), beste zuerst
    fn iso_kandidaten(&self, anzahl_enden: usize) -> Vec<IsoKand> {
        let enden = self.enden(anzahl_enden);
        let faeden = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(2).clamp(1, 8);
        let ergebnis: Mutex<Vec<IsoKand>> = Mutex::new(Vec::new());
        let naechster = std::sync::atomic::AtomicUsize::new(0);
        std::thread::scope(|sc| {
            for _ in 0..faeden {
                sc.spawn(|| loop {
                    let i = naechster.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                    let Some(e) = enden.get(i) else { break };
                    let v = self.iso_von(*e);
                    ergebnis.lock().unwrap().extend(v);
                });
            }
        });
        let mut v = ergebnis.into_inner().unwrap();
        v.sort_by(|a, b| a.guete.partial_cmp(&b.guete).unwrap_or(Ordering::Equal));
        v
    }
}

/// Grobes Netz zum Scannen (Ecken in einem Raster zusammenfassen)
fn vereinfachen(m: &Mesh, ziel: usize) -> Mesh {
    let b = m.bbox();
    let s = b.size();
    let flaeche = 2.0 * (s[0] * s[1] + s[1] * s[2] + s[0] * s[2]);
    // etwa ziel/2 Ecken auf der Oberfläche
    let mut zelle = (flaeche / (ziel as f64 * 0.5)).sqrt().max(1e-3) * 0.6;
    for _ in 0..6 {
        let k = |p: V3| [((p[0] - b.min[0]) / zelle) as i64, ((p[1] - b.min[1]) / zelle) as i64, ((p[2] - b.min[2]) / zelle) as i64];
        let mut summe: HashMap<[i64; 3], (V3, f64)> = HashMap::new();
        for t in &m.tris {
            for p in t {
                let e = summe.entry(k(*p)).or_insert(([0.0; 3], 0.0));
                e.0 = add(e.0, *p);
                e.1 += 1.0;
            }
        }
        let mut out = Mesh::new();
        let mut gesehen: HashSet<[[i64; 3]; 3]> = HashSet::new();
        for t in &m.tris {
            let c = [k(t[0]), k(t[1]), k(t[2])];
            if c[0] == c[1] || c[1] == c[2] || c[0] == c[2] {
                continue;
            }
            let mut sk = c;
            sk.sort();
            if !gesehen.insert(sk) {
                continue;
            }
            let p = c.map(|z| {
                let (a, n) = summe[&z];
                mul(a, 1.0 / n)
            });
            out.tris.push(p);
        }
        if out.tris.len() <= ziel * 5 / 4 {
            return out;
        }
        zelle *= 1.25;
    }
    m.clone()
}

/// Einteilung vom groben auf das feine Netz übertragen (nächstes grobes Dreieck)
fn uebertragen(grob: &Mesh, labels: &[u16], fein: &Mesh) -> Vec<u16> {
    let mitte = |t: &[V3; 3]| mul(add(add(t[0], t[1]), t[2]), 1.0 / 3.0);
    let b = grob.bbox();
    let zelle = (len(b.size()) / 120.0).max(1e-3);
    let k = |p: V3| [((p[0] - b.min[0]) / zelle).floor() as i64, ((p[1] - b.min[1]) / zelle).floor() as i64, ((p[2] - b.min[2]) / zelle).floor() as i64];
    let mut raster: HashMap<[i64; 3], Vec<usize>> = HashMap::new();
    let mitten: Vec<V3> = grob.tris.iter().map(mitte).collect();
    for (i, c) in mitten.iter().enumerate() {
        raster.entry(k(*c)).or_default().push(i);
    }
    fein.tris
        .iter()
        .map(|t| {
            let c = mitte(t);
            let z = k(c);
            let mut best = (f64::MAX, 0usize);
            for r in 1..6i64 {
                for dx in -r..=r {
                    for dy in -r..=r {
                        for dz in -r..=r {
                            if let Some(v) = raster.get(&[z[0] + dx, z[1] + dy, z[2] + dz]) {
                                for &i in v {
                                    let d = len(sub(mitten[i], c));
                                    if d < best.0 {
                                        best = (d, i);
                                    }
                                }
                            }
                        }
                    }
                }
                if best.0 < f64::MAX {
                    break;
                }
            }
            labels.get(best.1).copied().unwrap_or(1)
        })
        .collect()
}

// ───────────────────────── Öffentliche Schritte ─────────────────────────

/// Modell in `anzahl` Teile zerlegen
pub fn scannen(teil: u32, mesh: Arc<Mesh>, anzahl: usize, bett: V3) -> Result<Scan> {
    if mesh.tris.len() < 20 {
        bail!("Das Teil ist zu klein zum Scannen.");
    }
    const GROB: usize = 60_000;
    if mesh.tris.len() > GROB * 3 / 2 {
        // großes Netz: auf einem groben Netz scannen und die Einteilung übertragen
        let grob = Arc::new(vereinfachen(&mesh, GROB));
        let g = scannen_direkt(teil, grob.clone(), anzahl, bett)?;
        let mut sc = Scan::neu(teil, mesh.clone(), bett);
        sc.labels = uebertragen(&grob, &g.labels, &mesh);
        sc.segmente = g.segmente;
        sc.auswerten();
        return Ok(sc);
    }
    scannen_direkt(teil, mesh, anzahl, bett)
}

fn scannen_direkt(teil: u32, mesh: Arc<Mesh>, anzahl: usize, bett: V3) -> Result<Scan> {
    let anzahl = anzahl.clamp(1, 40);
    let mut sc = Scan::neu(teil, mesh, bett);
    if anzahl > 1 {
        let kand = sc.iso_kandidaten((anzahl * 2 + 6).clamp(10, 40));
        // erst große Stücke (Kopf, Arme, Beine), kleine (Ohren, Finger) nur, wenn noch Teile fehlen
        let mut min = 1.0 / (3.0 * anzahl as f64);
        while sc.segmente.len() < anzahl && min > 0.002 {
            for k in &kand {
                if sc.segmente.len() >= anzahl {
                    break;
                }
                if k.anteil < min {
                    continue;
                }
                sc.iso_annehmen(k, 0.004);
            }
            min *= 0.5;
        }
        // weitere Engstellen über „Antippen“ an den Enden
        if sc.segmente.len() < anzahl {
            let kand = sc.kandidaten((anzahl * 2 + 4).clamp(8, 36));
            for v in &kand {
                if sc.segmente.len() >= anzahl {
                    break;
                }
                if v.guete > 0.6 {
                    continue;
                }
                sc.vorschlag_annehmen(v, 0.01);
            }
        }
        // zu wenige Engstellen: größtes Teil gerade teilen
        let mut versuche = 0;
        while sc.segmente.len() < anzahl && versuche < 3 * anzahl {
            versuche += 1;
            sc.auswerten();
            let mut liste: Vec<(f64, u16)> = sc.segmente.iter().map(|s| (s.groesse[0], s.id)).collect();
            liste.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap());
            if !liste.iter().any(|(_, id)| sc.eben_teilen(*id, 0.01).is_some()) {
                break;
            }
        }
    }
    sc.auswerten();
    Ok(sc)
}

/// „Aufteilen“: an der angetippten Stelle ein Teil in zwei zerlegen
pub fn aufteilen(sc: &mut Scan, punkt: V3, normale: V3) -> Result<()> {
    let vs = vorschlag::vorschlaege(&sc.mesh, punkt, normale, 4).unwrap_or_default();
    for v in &vs {
        if sc.vorschlag_annehmen(v, 0.002).is_some() {
            sc.auswerten();
            return Ok(());
        }
    }
    // kein Glied gefunden: das angetippte Teil gerade teilen
    let t = (0..sc.mesh.tris.len())
        .min_by(|&a, &b| {
            let ca = mul(add(add(sc.mesh.tris[a][0], sc.mesh.tris[a][1]), sc.mesh.tris[a][2]), 1.0 / 3.0);
            let cb = mul(add(add(sc.mesh.tris[b][0], sc.mesh.tris[b][1]), sc.mesh.tris[b][2]), 1.0 / 3.0);
            len(sub(ca, punkt)).partial_cmp(&len(sub(cb, punkt))).unwrap()
        })
        .unwrap_or(0);
    let l = sc.labels[t];
    if sc.eben_teilen(l, 0.002).is_none() {
        bail!("Hier finde ich keine Stelle zum Teilen – das Stück ist schon sehr klein.");
    }
    sc.auswerten();
    Ok(())
}

/// Zwei Teile zusammenlegen
pub fn zusammen(sc: &mut Scan, a: u16, b: u16) -> Result<()> {
    if a == b {
        return Ok(());
    }
    let (Some(sa), Some(sb)) = (sc.seg(a).cloned(), sc.seg(b).cloned()) else { bail!("Teil nicht gefunden.") };
    // Kind ins Elternteil, sonst b in a
    let (bleibt, weg, sauber) = if sb.eltern == a {
        (a, b, true)
    } else if sa.eltern == b {
        (b, a, true)
    } else {
        (a, b, false)
    };
    for l in sc.labels.iter_mut() {
        if *l == weg {
            *l = bleibt;
        }
    }
    let el = sc.seg(weg).map(|s| s.eltern).unwrap_or(0);
    for x in sc.segmente.iter_mut() {
        if x.eltern == weg {
            x.eltern = if sauber { bleibt } else { el.max(1) };
        }
    }
    sc.segmente.retain(|s| s.id != weg);
    if !sauber {
        sc.gemalt(&[bleibt]);
    }
    sc.auswerten();
    Ok(())
}

/// Pinsel, Lasso, Rechteck: Dreiecke einem Teil zuordnen (`ziel` = 0: neues Teil)
pub fn malen(sc: &mut Scan, ziel: u16, tris: &[u32]) -> Result<u16> {
    let tris: Vec<usize> = tris.iter().map(|t| *t as usize).filter(|t| *t < sc.labels.len()).collect();
    if tris.is_empty() {
        return Ok(ziel);
    }
    let mut betroffen: HashSet<u16> = tris.iter().map(|&t| sc.labels[t]).collect();
    let ziel = if ziel == 0 || sc.seg(ziel).is_none() {
        // neues Teil: Elternteil = bisher häufigstes Teil
        let mut z: HashMap<u16, usize> = HashMap::new();
        for &t in &tris {
            *z.entry(sc.labels[t]).or_default() += 1;
        }
        let el = z.into_iter().max_by_key(|x| x.1).map(|x| x.0).unwrap_or(1);
        let id = sc.neue_id();
        sc.segmente.push(Segment {
            id,
            eltern: el,
            art: Art::Naht,
            punkt: [0.0; 3],
            normale: [0.0, 0.0, 1.0],
            ring: vec![],
            ringe: vec![],
            titel: "Nachgemalt".into(),
            anbau: Anbau::default(),
            flaeche: 0.0,
            groesse: [0.0; 3],
            passt: true,
        });
        id
    } else {
        ziel
    };
    for &t in &tris {
        sc.labels[t] = ziel;
    }
    betroffen.insert(ziel);
    let v: Vec<u16> = betroffen.into_iter().collect();
    sc.gemalt(&v);
    sc.auswerten();
    Ok(ziel)
}

/// „Naht“: eine auf die Oberfläche gezeichnete, geschlossene Linie trennt das Stück ab, das sie umschließt
pub fn naht(sc: &mut Scan, pts: &[V3]) -> Result<u16> {
    if pts.len() < 4 {
        bail!("Die Naht ist zu kurz.");
    }
    let n = sc.mesh.tris.len();
    let mitte = |t: usize| mul(add(add(sc.mesh.tris[t][0], sc.mesh.tris[t][1]), sc.mesh.tris[t][2]), 1.0 / 3.0);
    // Breite des Bandes: etwas mehr als eine Kantenlänge an der Naht
    let kante: f64 = {
        let mut s = 0.0;
        let mut k: f64 = 0.0;
        for t in sc.mesh.tris.iter().step_by((n / 2000).max(1)) {
            s += len(sub(t[1], t[0]));
            k += 1.0;
        }
        s / k.max(1.0)
    };
    let breite = (kante * 1.2).max(0.2);
    // Abstand Punkt–Polylinie (geschlossen)
    let nahe = |p: V3| -> bool {
        for i in 0..pts.len() {
            let (a, b) = (pts[i], pts[(i + 1) % pts.len()]);
            let ab = sub(b, a);
            let t = (dot(sub(p, a), ab) / dot(ab, ab).max(1e-12)).clamp(0.0, 1.0);
            if len(sub(p, add(a, mul(ab, t)))) < breite {
                return true;
            }
        }
        false
    };
    let b = {
        let mut mn = [f64::MAX; 3];
        let mut mx = [f64::MIN; 3];
        for p in pts {
            for i in 0..3 {
                mn[i] = mn[i].min(p[i] - breite);
                mx[i] = mx[i].max(p[i] + breite);
            }
        }
        (mn, mx)
    };
    let im_band: Vec<bool> = (0..n)
        .map(|t| {
            let c = mitte(t);
            (0..3).all(|i| c[i] >= b.0[i] && c[i] <= b.1[i]) && nahe(c)
        })
        .collect();
    // Dreiecks-Nachbarn
    let mut kanten: HashMap<(u32, u32), usize> = HashMap::with_capacity(n * 3);
    for t in 0..n {
        for k in 0..3 {
            kanten.insert((sc.nb.id[t * 3 + k], sc.nb.id[t * 3 + (k + 1) % 3]), t);
        }
    }
    // Bereich des Teils, durch das die Naht läuft
    let mut z: HashMap<u16, usize> = HashMap::new();
    for t in 0..n {
        if im_band[t] {
            *z.entry(sc.labels[t]).or_default() += 1;
        }
    }
    let Some((teil, _)) = z.into_iter().max_by_key(|x| x.1) else { bail!("Die Naht liegt nicht auf dem Modell.") };
    let mut komp = vec![usize::MAX; n];
    let mut flaechen: Vec<f64> = Vec::new();
    for s in 0..n {
        if im_band[s] || sc.labels[s] != teil || komp[s] != usize::MAX {
            continue;
        }
        let k = flaechen.len();
        komp[s] = k;
        let mut st = vec![s];
        let mut a = 0.0;
        while let Some(t) = st.pop() {
            a += sc.flaechen[t];
            for e in 0..3 {
                let (x, y) = (sc.nb.id[t * 3 + e], sc.nb.id[t * 3 + (e + 1) % 3]);
                if let Some(&u) = kanten.get(&(y, x)) {
                    if !im_band[u] && sc.labels[u] == teil && komp[u] == usize::MAX {
                        komp[u] = k;
                        st.push(u);
                    }
                }
            }
        }
        flaechen.push(a);
    }
    if flaechen.len() < 2 {
        bail!("Die Naht trennt hier nichts ab – bitte einmal ganz um das Stück herum zeichnen.");
    }
    // das kleinere der beiden größten Stücke wird neu
    let mut ix: Vec<usize> = (0..flaechen.len()).collect();
    ix.sort_by(|a, b| flaechen[*b].partial_cmp(&flaechen[*a]).unwrap());
    let klein = ix[1];
    let tris: Vec<u32> = (0..n).filter(|&t| komp[t] == klein).map(|t| t as u32).collect();
    malen(sc, 0, &tris)
}

/// „An Kante“: Grenze eines Teils in die nächste echte Falte (Tal) legen
pub fn einrasten(sc: &mut Scan, l: u16) -> Result<()> {
    let Some(seg) = sc.seg(l).cloned() else { bail!("Teil nicht gefunden.") };
    if seg.eltern == 0 {
        bail!("Das Grundteil hat keine eigene Grenze – bitte ein anderes Teil wählen.");
    }
    let p = seg.eltern;
    let n = sc.mesh.tris.len();
    // Dreiecks-Nachbarn über gemeinsame Kanten
    let mut kanten: HashMap<(u32, u32), usize> = HashMap::with_capacity(n * 3);
    for t in 0..n {
        for k in 0..3 {
            kanten.insert((sc.nb.id[t * 3 + k], sc.nb.id[t * 3 + (k + 1) % 3]), t);
        }
    }
    let normale = |t: usize| -> V3 {
        let x = &sc.mesh.tris[t];
        norm(cross(sub(x[1], x[0]), sub(x[2], x[0])))
    };
    let mitte = |t: usize| -> V3 { mul(add(add(sc.mesh.tris[t][0], sc.mesh.tris[t][1]), sc.mesh.tris[t][2]), 1.0 / 3.0) };
    // je Dreieck: (Nachbar, Kosten der Kante)
    let mut nachbar: Vec<Vec<(usize, f64)>> = vec![Vec::new(); n];
    for t in 0..n {
        let lt = sc.labels[t];
        if lt != l && lt != p {
            continue;
        }
        for k in 0..3 {
            let a = sc.nb.id[t * 3 + k];
            let b = sc.nb.id[t * 3 + (k + 1) % 3];
            let Some(&u) = kanten.get(&(b, a)) else { continue };
            let lang = len(sub(sc.nb.pos[a as usize], sc.nb.pos[b as usize]));
            let (na, nu) = (normale(t), normale(u));
            let knick = dot(na, nu).clamp(-1.0, 1.0).acos().to_degrees();
            // Tal: Nachbar liegt über der eigenen Fläche
            let tal = dot(sub(mitte(u), mitte(t)), na) > 0.0;
            let w = if knick > 20.0 && tal { 0.05 } else if knick > 35.0 { 0.4 } else { 1.0 + (20.0 - knick).max(0.0) / 20.0 };
            nachbar[t].push((u, lang * w));
        }
    }
    // Band um die bisherige Grenze (Breite ≈ halber Fugendurchmesser)
    let breite = if seg.ring.len() > 2 {
        let c = mul(seg.ring.iter().fold([0.0; 3], |a, x| add(a, *x)), 1.0 / seg.ring.len() as f64);
        seg.ring.iter().map(|x| len(sub(*x, c))).sum::<f64>() / seg.ring.len() as f64 * 0.6
    } else {
        len(sc.mesh.bbox().size()) * 0.03
    };
    let grenz: Vec<V3> = (0..n)
        .filter(|&t| sc.labels[t] == l && nachbar[t].iter().any(|(u, _)| sc.labels[*u] == p))
        .map(mitte)
        .collect();
    if grenz.is_empty() {
        bail!("Dieses Teil grenzt nicht an sein Elternteil.");
    }
    let im_band: Vec<bool> = (0..n)
        .map(|t| {
            let lt = sc.labels[t];
            (lt == l || lt == p) && {
                let c = mitte(t);
                grenz.iter().any(|g| len(sub(*g, c)) < breite)
            }
        })
        .collect();
    // ICM: Dreiecke im Band umfärben, wenn die Grenze dadurch billiger wird
    for _ in 0..40 {
        let mut geaendert = 0;
        for t in 0..n {
            if !im_band[t] {
                continue;
            }
            let lt = sc.labels[t];
            let andere = if lt == l { p } else { l };
            let (mut jetzt, mut dann) = (0.0, 0.0);
            for (u, c) in &nachbar[t] {
                let lu = sc.labels[*u];
                if lu != lt {
                    jetzt += c;
                }
                if lu != andere {
                    dann += c;
                }
            }
            if dann + 1e-9 < jetzt {
                sc.labels[t] = andere;
                geaendert += 1;
            }
        }
        if geaendert == 0 {
            break;
        }
    }
    // Inseln von l, die nicht am größten Stück hängen, zurück zum Elternteil
    let mut komp = vec![usize::MAX; n];
    let mut groessen = Vec::new();
    for s in 0..n {
        if sc.labels[s] != l || komp[s] != usize::MAX {
            continue;
        }
        let k = groessen.len();
        let mut st = vec![s];
        komp[s] = k;
        let mut a = 0.0;
        while let Some(t) = st.pop() {
            a += sc.flaechen[t];
            for (u, _) in &nachbar[t] {
                if sc.labels[*u] == l && komp[*u] == usize::MAX {
                    komp[*u] = k;
                    st.push(*u);
                }
            }
        }
        groessen.push(a);
    }
    if let Some(gross) = (0..groessen.len()).max_by(|a, b| groessen[*a].partial_cmp(&groessen[*b]).unwrap()) {
        for t in 0..n {
            if sc.labels[t] == l && komp[t] != gross {
                sc.labels[t] = p;
            }
        }
    }
    sc.gemalt(&[l]);
    sc.auswerten();
    Ok(())
}

/// Teil in `st` finden, auf dessen Oberfläche die Punkte liegen
fn teil_bei(st: &Stand, pts: &[V3]) -> Option<u32> {
    let proben: Vec<V3> = pts.iter().step_by((pts.len() / 12).max(1)).copied().collect();
    if proben.is_empty() {
        return None;
    }
    st.teile
        .iter()
        .map(|t| {
            let b = t.mesh.bbox();
            let mut summe = 0.0;
            for q in &proben {
                // grob: Abstand zur Box, dann zu den Ecken
                let aussen = (0..3).map(|i| (b.min[i] - q[i]).max(q[i] - b.max[i]).max(0.0)).fold(0.0f64, f64::max);
                if aussen > 1.0 {
                    summe += aussen + 1000.0;
                    continue;
                }
                let mut d = f64::MAX;
                for tri in t.mesh.tris.iter() {
                    for p in tri {
                        d = d.min(len(sub(*p, *q)));
                    }
                }
                summe += d;
            }
            (summe / proben.len() as f64, t.nr)
        })
        .min_by(|a, b| a.0.partial_cmp(&b.0).unwrap())
        .map(|x| x.1)
}

/// Einteilung wirklich schneiden: Teil für Teil vom Elternteil abtrennen, dann Verbinder anbauen
pub fn anwenden(st: &mut Stand, sc: &Scan, nummern: bool, hinweise: &mut Vec<String>) -> Result<usize> {
    if !st.teile.iter().any(|t| t.nr == sc.teil) {
        bail!("Das gescannte Teil gibt es nicht mehr – bitte neu scannen.");
    }
    // Reihenfolge: erst Glieder und Nähte (von außen nach innen), dann gerade Schnitte
    let mut reihe: Vec<&Segment> = sc.segmente.iter().filter(|s| s.eltern != 0).collect();
    // Kinder vor ihren Eltern (Tiefe absteigend), gerade Schnitte zuletzt
    let tiefe = |s: &Segment| -> usize {
        let mut d = 0;
        let mut x = s.eltern;
        while let Some(e) = sc.segmente.iter().find(|y| y.id == x) {
            d += 1;
            x = e.eltern;
            if d > 64 {
                break;
            }
        }
        d
    };
    reihe.sort_by_key(|s| (s.art != Art::Einsatz, s.art == Art::Alle, std::cmp::Reverse(tiefe(s)), s.id));
    // Nummern graviert erst der Anbau (mit Abstand zu den Verbindern)
    let ohne = Verbindung { art: "keine".into(), nummern: false, ..Default::default() };
    let mut schnitte = 0;
    for s in reihe {
        if s.art == Art::Einsatz {
            let g = sc.grenze(s.id, s.eltern);
            let Some(nr) = teil_bei(st, &g) else { continue };
            match super::augen::einsetzen(st, nr, &g, s.normale, s.punkt, s.anbau.spiel, &s.titel) {
                Ok(()) => schnitte += 1,
                Err(e) => hinweise.push(format!("„{}“ ging nicht: {e}", s.titel)),
            }
            continue;
        }
        let (punkte, naht) = match s.art {
            Art::Naht => {
                let g = sc.grenze(s.id, s.eltern);
                if g.len() < 6 {
                    hinweise.push(format!("{}: Grenze zu klein – übersprungen.", s.titel));
                    continue;
                }
                (g.clone(), Some(g))
            }
            _ => (s.ring.clone(), None),
        };
        let Some(nr) = teil_bei(st, &punkte) else { continue };
        let vor: HashSet<u32> = st.fugen.iter().map(|f| f.nr).collect();
        let r = match (&naht, s.art) {
            (Some(n), _) => super::teil_naht(st, nr, n, &ohne, hinweise),
            (None, Art::Alle) => super::teil_schneiden(st, nr, s.punkt, s.normale, "alle", None, &ohne, hinweise),
            (None, _) => super::teil_schneiden(st, nr, s.ring.first().copied().unwrap_or(s.punkt), s.normale, "rand", None, &ohne, hinweise),
        };
        if let Err(e) = r {
            hinweise.push(format!("Schnitt „{}“ ging nicht: {e}", s.titel));
            continue;
        }
        schnitte += 1;
        let neu: Vec<u32> = st.fugen.iter().map(|f| f.nr).filter(|n| !vor.contains(n)).collect();
        for fnr in neu {
            let Some(f) = st.fugen.iter().find(|f| f.nr == fnr).cloned() else { continue };
            // Schnitt über den bisherigen Weg (Flächen eingeflickt): ist ein Teil nicht ganz dicht, reparieren
            for nr in [f.a, f.b] {
                if let Some(t) = st.teile.iter_mut().find(|t| t.nr == nr) {
                    if crate::fest::zu_manifold(&t.mesh).is_none() {
                        let (m, b) = crate::reparatur::reparieren(&t.mesh);
                        if b.dicht {
                            t.mesh = Arc::new(m);
                        }
                    }
                }
            }
            let mut an = s.anbau.clone();
            // Standard: Zapfen am größeren Teil, Loch im kleineren (z. B. Loch im Kopf)
            let va = st.teile.iter().find(|t| t.nr == f.a).map_or(0.0, |t| t.mesh.volume().abs());
            let vb = st.teile.iter().find(|t| t.nr == f.b).map_or(0.0, |t| t.mesh.volume().abs());
            if va < vb {
                an.tauschen = !an.tauschen;
            }
            match anbau::anbauen(st, fnr, &an, hinweise) {
                Ok(plan) => {
                    if nummern {
                        let _ = anbau::nummer(st, fnr, &plan);
                    }
                }
                Err(e) => hinweise.push(format!("Fuge {fnr}: {e}")),
            }
        }
    }
    Ok(schnitte)
}

/// Ring einer Grenze (für Anzeige und Vorschau): eigener Schnittring oder die nachgemalte Grenze
pub fn ring_von(sc: &Scan, s: &Segment) -> Vec<V3> {
    if matches!(s.art, Art::Naht | Art::Einsatz) || s.ring.len() < 3 { sc.grenze(s.id, s.eltern) } else { s.ring.clone() }
}

/// Verbinder-Vorschau je Teil (Lage der Zapfen, Warnungen)
pub fn vorschau(sc: &Scan) -> HashMap<u16, anbau::Plan> {
    let mut out = HashMap::new();
    let Some(ganz) = crate::fest::zu_manifold(&sc.mesh) else { return out };
    for s in &sc.segmente {
        if s.eltern == 0 || s.art == Art::Einsatz {
            continue;
        }
        let ring = ring_von(sc, s);
        if ring.len() < 3 {
            continue;
        }
        let (punkt, normale) = if s.art == Art::Naht {
            match super::ebene_aus_punkten(&ring) {
                Some(x) => x,
                None => continue,
            }
        } else {
            (s.punkt, s.normale)
        };
        out.insert(s.id, anbau::vorschau(&ganz, punkt, normale, &ring, &s.anbau));
    }
    out
}

/// Verbinder eines Teils (oder aller) einstellen
pub fn anbau_setzen(sc: &mut Scan, id: Option<u16>, an: &Anbau) {
    for s in sc.segmente.iter_mut() {
        if id.is_none_or(|i| i == s.id) {
            s.anbau = an.clone();
        }
    }
}

// ───────────────────────── Ablage je Sitzung ─────────────────────────

fn ablage() -> &'static Mutex<HashMap<String, Arc<Mutex<Scan>>>> {
    static S: OnceLock<Mutex<HashMap<String, Arc<Mutex<Scan>>>>> = OnceLock::new();
    S.get_or_init(Default::default)
}

pub fn ablegen(sid: &str, sc: Scan) {
    let mut a = ablage().lock().unwrap();
    if a.len() > 20 {
        a.clear();
    }
    a.insert(sid.to_string(), Arc::new(Mutex::new(sc)));
}

pub fn holen(sid: &str) -> Option<Arc<Mutex<Scan>>> {
    ablage().lock().unwrap().get(sid).cloned()
}

pub fn verwerfen(sid: &str) {
    ablage().lock().unwrap().remove(sid);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fest;
    use manifold_csg::Manifold;

    /// Figur: Sockel, Beine, Rumpf, Arme, Hals und Kopf – als ein Körper
    pub fn figur() -> Mesh {
        let seg = 40;
        let teile = vec![
            Manifold::cube(80.0, 50.0, 10.0, true).translate(0.0, 0.0, 5.0),
            Manifold::cylinder(70.0, 7.0, 7.0, seg, false).translate(-10.0, 0.0, 8.0),
            Manifold::cylinder(70.0, 7.0, 7.0, seg, false).translate(10.0, 0.0, 8.0),
            Manifold::cube(40.0, 24.0, 60.0, true).translate(0.0, 0.0, 105.0),
            Manifold::cylinder(55.0, 5.5, 5.5, seg, false).rotate(0.0, 90.0, 0.0).translate(18.0, 0.0, 125.0),
            Manifold::cylinder(55.0, 5.5, 5.5, seg, false).rotate(0.0, -90.0, 0.0).translate(-18.0, 0.0, 125.0),
            Manifold::cylinder(12.0, 5.0, 5.0, seg, false).translate(0.0, 0.0, 133.0),
            Manifold::sphere(14.0, seg).translate(0.0, 0.0, 156.0),
        ];
        fest::zu_mesh(&Manifold::batch_union(&teile))
    }

    #[test]
    fn scan_findet_die_glieder() {
        let m = Arc::new(figur());
        let t = std::time::Instant::now();
        let sc = scannen(1, m.clone(), 6, [256.0, 256.0, 256.0]).unwrap();
        eprintln!("Scan {} Dreiecke in {:?}", m.tris.len(), t.elapsed());
        for s in &sc.segmente {
            eprintln!("  {} ← {} {:?} {} A={:.3} {:?}", s.id, s.eltern, s.art, s.titel, s.flaeche, s.groesse.map(|x| x.round()));
        }
        assert_eq!(sc.segmente.len(), 6, "6 Teile erwartet");
        // Kopf muss am Hals ab sein: ein Teil enthält den Kopfpunkt oben und reicht nicht tiefer als z≈130
        let kopf = sc.labels[m.tris.iter().position(|t| t.iter().all(|p| p[2] > 168.0)).unwrap()];
        let tiefst = m.tris.iter().zip(&sc.labels).filter(|(_, l)| **l == kopf).flat_map(|(t, _)| t.iter().map(|p| p[2])).fold(f64::MAX, f64::min);
        assert!(tiefst > 128.0, "Kopfteil reicht bis z={tiefst}");
    }

    #[test]
    fn scan_schneiden_und_verbinden() {
        let m = figur();
        let mut st = super::super::stand_aus_objekten(vec![("Figur".into(), m.clone())]);
        let mut sc = scannen(1, Arc::new(m), 4, [256.0, 256.0, 256.0]).unwrap();
        for s in sc.segmente.iter_mut() {
            s.anbau.art = "zapfen".into();
        }
        let mut h = Vec::new();
        let n = anwenden(&mut st, &sc, true, &mut h).unwrap();
        eprintln!("{h:?}");
        assert_eq!(n, 3);
        assert_eq!(st.teile.len(), 4);
        for t in &st.teile {
            assert!(fest::zu_manifold(&t.mesh).is_some(), "Teil {} nicht dicht", t.nr);
        }
        assert!(st.fugen.iter().all(|f| f.anzahl > 0), "Verbinder fehlen {:?}", st.fugen.iter().map(|f| (&f.verbinder, f.anzahl)).collect::<Vec<_>>());
    }

    #[test]
    fn malen_und_naht() {
        let m = figur();
        let mut st = super::super::stand_aus_objekten(vec![("Figur".into(), m.clone())]);
        let mut sc = scannen(1, Arc::new(m.clone()), 1, [256.0, 256.0, 256.0]).unwrap();
        // Kopf grob anmalen (alles über z = 147)
        let tris: Vec<u32> = (0..m.tris.len() as u32).filter(|&i| m.tris[i as usize].iter().all(|p| p[2] > 147.0)).collect();
        let id = malen(&mut sc, 0, &tris).unwrap();
        einrasten(&mut sc, id).unwrap();
        let mut h = Vec::new();
        let n = anwenden(&mut st, &sc, false, &mut h).unwrap();
        eprintln!("{h:?}");
        assert_eq!(n, 1);
        assert_eq!(st.teile.len(), 2);
    }

    #[test]
    fn zusammenlegen() {
        let m = Arc::new(figur());
        let mut sc = scannen(1, m, 5, [256.0, 256.0, 256.0]).unwrap();
        let kind = sc.segmente.iter().find(|s| s.eltern != 0).unwrap().clone();
        zusammen(&mut sc, kind.eltern, kind.id).unwrap();
        assert_eq!(sc.segmente.len(), 4);
        assert!(!sc.labels.contains(&kind.id));
    }
}

#[cfg(test)]
mod augen_test {
    use super::*;

    /// FW_MODELL=fuchs.3mf cargo test --release augen_echt -- --ignored --nocapture
    #[test]
    #[ignore]
    fn augen_echt() {
        let pfad = std::env::var("FW_MODELL").unwrap();
        let bytes = std::fs::read(&pfad).unwrap();
        let objs = crate::mesh::load(&bytes, &pfad).unwrap();
        let mut m = Mesh::new();
        for (_, x) in objs {
            m.extend(&x);
        }
        let m = Arc::new(m);
        let t = std::time::Instant::now();
        let mut sc = scannen(1, m.clone(), 1, [340.0, 320.0, 340.0]).unwrap();
        let ids = super::super::augen::augen_finden(&mut sc).unwrap();
        eprintln!("Augen {:?} in {:?}", ids, t.elapsed());
        for s in &sc.segmente {
            eprintln!("  {} ← {} {} {:?} A={:.4}", s.id, s.eltern, s.titel, s.groesse.map(|x| x.round()), s.flaeche);
        }
        let mut out = String::new();
        for (t, l) in m.tris.iter().zip(&sc.labels) {
            out.push_str(&format!("{} {} {} {} {} {} {} {} {} {}\n", l, t[0][0], t[0][1], t[0][2], t[1][0], t[1][1], t[1][2], t[2][0], t[2][1], t[2][2]));
        }
        std::fs::write("/tmp/scan_labels.txt", out).unwrap();
        if std::env::var("FW_SCHNEIDEN").is_ok() {
            let mut st = super::super::stand_aus_objekten(vec![("M".into(), (*m).clone())]);
            let mut h = Vec::new();
            let k = anwenden(&mut st, &sc, true, &mut h).unwrap();
            eprintln!("geschnitten: {k}, {} Teile\n{h:#?}", st.teile.len());
            for t in &st.teile {
                eprintln!("  Teil {} dicht {} {:?}", t.nr, crate::fest::zu_manifold(&t.mesh).is_some(), t.mesh.bbox().size().map(|x| (x * 10.0).round() / 10.0));
            }
            for f in &st.fugen {
                eprintln!("  Fuge {} {}↔{} {} ×{}", f.nr, f.a, f.b, f.verbinder, f.anzahl);
            }
            let mut z = Vec::new();
            for t in &st.teile {
                z.push((format!("teil{}.stl", t.nr), t.mesh.to_stl("x")));
            }
            std::fs::write("/tmp/fuchs_teile.zip", crate::export::zip_files(&z)).unwrap();
        }
    }
}

#[cfg(test)]
mod echt {
    use super::*;

    /// FW_MODELL=pfad FW_TEILE=8 cargo test --release echtes_modell -- --ignored --nocapture
    #[test]
    #[ignore]
    fn echtes_modell() {
        let pfad = std::env::var("FW_MODELL").unwrap();
        let bytes = std::fs::read(&pfad).unwrap();
        let objs = crate::mesh::load(&bytes, &pfad).unwrap();
        let mut m = Mesh::new();
        for (_, x) in objs {
            m.extend(&x);
        }
        // auf 200 mm Höhe bringen
        let b = m.bbox();
        let s = 200.0 / b.size().iter().cloned().fold(0.0, f64::max);
        m.scale(s);
        let m = Arc::new(m);
        let n: usize = std::env::var("FW_TEILE").ok().and_then(|x| x.parse().ok()).unwrap_or(8);
        let t = std::time::Instant::now();
        let sc = scannen(1, m.clone(), n, [180.0, 180.0, 180.0]).unwrap();
        eprintln!("Scan {} Dreiecke → {} Teile in {:?}", m.tris.len(), sc.segmente.len(), t.elapsed());
        for s in &sc.segmente {
            eprintln!("  {} ← {} {:?} {} A={:.3} {:?} passt {}", s.id, s.eltern, s.art, s.titel, s.flaeche, s.groesse.map(|x| x.round()), s.passt);
        }
        let mut out = String::new();
        for (t, l) in m.tris.iter().zip(&sc.labels) {
            out.push_str(&format!("{} {} {} {} {} {} {} {} {} {}\n", l, t[0][0], t[0][1], t[0][2], t[1][0], t[1][1], t[1][2], t[2][0], t[2][1], t[2][2]));
        }
        std::fs::write("/tmp/scan_labels.txt", out).unwrap();
        if std::env::var("FW_SCHNEIDEN").is_ok() {
            let mut st = super::super::stand_aus_objekten(vec![("M".into(), (*m).clone())]);
            let t = std::time::Instant::now();
            let mut h = Vec::new();
            let k = anwenden(&mut st, &sc, true, &mut h).unwrap();
            eprintln!("geschnitten: {k} Schnitte, {} Teile in {:?}\n{h:#?}", st.teile.len(), t.elapsed());
            for t in &st.teile {
                eprintln!("  Teil {} dicht {} {:?}", t.nr, crate::fest::zu_manifold(&t.mesh).is_some(), t.mesh.bbox().size().map(|x| x.round()));
            }
            for f in &st.fugen {
                eprintln!("  Fuge {} {}↔{} {} ×{}", f.nr, f.a, f.b, f.verbinder, f.anzahl);
            }
        }
    }
}
