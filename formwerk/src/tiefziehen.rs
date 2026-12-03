//! Tiefziehen: fertige Netze aus dem Browser als Bambu-3MF (Schalen mehrfarbig, Pressformen) ausgeben
use crate::mesh::V3;
use anyhow::{Result, bail};
use serde::Deserialize;

#[derive(Deserialize)]
pub struct Teil {
    pub name: String,
    pub ext: u32,
    /// Dreiecke als Float32 (little endian, x y z je Ecke), Base64
    pub pos: String,
}

#[derive(Deserialize)]
pub struct Objekt {
    pub name: String,
    pub plate: usize,
    pub x: f64,
    pub y: f64,
    pub teile: Vec<Teil>,
}

#[derive(Deserialize)]
pub struct Auftrag {
    pub drucker: String,
    pub bett: [f64; 2],
    #[serde(default)]
    pub titel: String,
    pub objekte: Vec<Objekt>,
}

fn base64(s: &str) -> Result<Vec<u8>> {
    let mut out = Vec::with_capacity(s.len() * 3 / 4);
    let (mut acc, mut n) = (0u32, 0u32);
    for c in s.bytes() {
        let v = match c {
            b'A'..=b'Z' => c - b'A',
            b'a'..=b'z' => c - b'a' + 26,
            b'0'..=b'9' => c - b'0' + 52,
            b'+' | b'-' => 62,
            b'/' | b'_' => 63,
            b'=' | b'\n' | b'\r' | b' ' => continue,
            _ => bail!("Ungültige Netzdaten"),
        } as u32;
        acc = (acc << 6) | v;
        n += 6;
        if n >= 8 {
            n -= 8;
            out.push((acc >> n) as u8);
        }
    }
    Ok(out)
}

fn dreiecke(pos: &str) -> Result<Vec<[V3; 3]>> {
    let b = base64(pos)?;
    if b.len() % 36 != 0 {
        bail!("Netzdaten unvollständig");
    }
    let f: Vec<f64> = b.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]]) as f64).collect();
    Ok(f.chunks_exact(9).map(|v| [[v[0], v[1], v[2]], [v[3], v[4], v[5]], [v[6], v[7], v[8]]]).collect())
}

pub fn ausgeben(a: &Auftrag) -> Result<(String, Vec<u8>)> {
    if a.objekte.is_empty() {
        bail!("Nichts zum Ausgeben.");
    }
    let mut objs = Vec::new();
    for o in &a.objekte {
        let mut teile = Vec::new();
        for t in &o.teile {
            let tris = dreiecke(&t.pos)?;
            if !tris.is_empty() {
                teile.push((t.name.clone(), t.ext.max(1), tris, vec![], vec![]));
            }
        }
        if !teile.is_empty() {
            objs.push(crate::prep::Obj { name: o.name.clone(), plate: o.plate, x: o.x, y: o.y, stuetzen: Some(false), rand: None, teile });
        }
    }
    let titel = {
        let t: String = a.titel.chars().filter(|c| c.is_alphanumeric() || "-_ ".contains(*c)).collect();
        if t.trim().is_empty() { "tiefziehen".to_string() } else { t.trim().replace(' ', "_") }
    };
    let data = crate::prep::bambu_objekte(&objs, a.bett, &a.drucker, &titel)?;
    Ok((format!("{titel}.3mf"), data))
}

#[cfg(test)]
mod tests {
    #[test]
    fn b64() {
        assert_eq!(super::base64("SGFsbG8=").unwrap(), b"Hallo");
    }
}
