//! Tiefziehen: fertige Netze aus dem Browser als Bambu-3MF ausgeben – mit Objekt- und Teil-Einstellungen
//! (z. B. Gitter über die Füllung: 0 obere/untere Schichten, Gyroid 25 %) und Filamentfarben.
use crate::mesh::V3;
use anyhow::{Result, bail};
use serde::Deserialize;
use std::collections::BTreeMap;
use std::fmt::Write as _;
use std::io::{Cursor, Write};

#[derive(Deserialize)]
pub struct Teil {
    pub name: String,
    pub ext: u32,
    /// Dreiecke als Float32 (little endian, x y z je Ecke), Base64
    pub pos: String,
    #[serde(default)]
    pub einst: BTreeMap<String, String>,
}

#[derive(Deserialize)]
pub struct Objekt {
    pub name: String,
    pub plate: usize,
    pub x: f64,
    pub y: f64,
    pub teile: Vec<Teil>,
    #[serde(default)]
    pub einst: BTreeMap<String, String>,
}

#[derive(Deserialize)]
pub struct Auftrag {
    /// h2c, h2s, a1m …
    #[serde(default)]
    pub drucker_id: String,
    pub drucker: String,
    pub bett: [f64; 2],
    #[serde(default)]
    pub titel: String,
    #[serde(default)]
    pub filamente: Vec<String>,
    #[serde(default)]
    pub platten_namen: Vec<String>,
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

fn esc(s: &str) -> String {
    s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;").replace('"', "&quot;")
}

fn zahl(v: f64) -> String {
    let s = format!("{v:.4}");
    let s = s.trim_end_matches('0').trim_end_matches('.').to_string();
    if s == "-0" { "0".into() } else { s }
}

fn uuid(a: usize, b: usize) -> String {
    format!("{a:08x}-7a1e-4c03-9d28-{b:012x}")
}

/// Kurzname des Druckers für Bambu-Profile („@BBL H2C“)
fn profil_kurz(id: &str) -> (&'static str, &'static str, usize) {
    match id {
        "h2s" => ("H2S", "Bambu Lab H2S", 1),
        "a1m" => ("A1M", "Bambu Lab A1 mini", 1),
        "a1" => ("A1", "Bambu Lab A1", 1),
        "p1s" => ("P1S", "Bambu Lab P1S", 1),
        "x1c" => ("X1C", "Bambu Lab X1 Carbon", 1),
        _ => ("H2C", "Bambu Lab H2C", 2),
    }
}

/// Knappe Projekt-Einstellungen (wie MakerLab-Dateien): Drucker, Filamentfarben, Grundprofil
fn projekt_einstellungen(a: &Auftrag) -> String {
    let (kurz, modell, duesen) = profil_kurz(&a.drucker_id);
    let n = a.filamente.len().max(1);
    let farben: Vec<String> = if a.filamente.is_empty() { vec!["#FFFFFF".into()] } else { a.filamente.iter().map(|c| c.to_uppercase()).collect() };
    let liste = |v: &str| serde_json::Value::Array((0..n).map(|_| serde_json::Value::String(v.to_string())).collect());
    let mut m = serde_json::Map::new();
    let s = |v: &str| serde_json::Value::String(v.to_string());
    m.insert("printer_model".into(), s(modell));
    m.insert("printer_settings_id".into(), s(&format!("{modell} 0.4 nozzle")));
    m.insert("print_settings_id".into(), s(&format!("0.20mm Standard @BBL {kurz}")));
    m.insert("printer_variant".into(), s("0.4"));
    m.insert("nozzle_diameter".into(), serde_json::Value::Array((0..duesen).map(|_| s("0.4")).collect()));
    m.insert("printable_area".into(), serde_json::json!(["0x0", format!("{}x0", zahl(a.bett[0])), format!("{}x{}", zahl(a.bett[0]), zahl(a.bett[1])), format!("0x{}", zahl(a.bett[1]))]));
    m.insert("curr_bed_type".into(), s("Textured PEI Plate"));
    m.insert("layer_height".into(), s("0.2"));
    m.insert("wall_generator".into(), s("arachne"));
    m.insert("enable_support".into(), s("0"));
    m.insert("filament_colour".into(), serde_json::json!(farben));
    m.insert("filament_multi_colour".into(), serde_json::json!(farben));
    m.insert("filament_settings_id".into(), liste(&format!("Bambu PLA Basic @BBL {kurz}")));
    m.insert("filament_type".into(), liste("PLA"));
    m.insert("filament_vendor".into(), liste("Bambu Lab"));
    m.insert("filament_ids".into(), liste("GFA00"));
    m.insert("filament_diameter".into(), liste("1.75"));
    m.insert("filament_density".into(), liste("1.26"));
    m.insert("filament_is_support".into(), liste("0"));
    m.insert("filament_soluble".into(), liste("0"));
    m.insert("filament_prime_volume".into(), liste("30"));
    m.insert("nozzle_temperature".into(), liste("220"));
    m.insert("nozzle_temperature_initial_layer".into(), liste("220"));
    m.insert("textured_plate_temp".into(), liste("55"));
    m.insert("textured_plate_temp_initial_layer".into(), liste("55"));
    m.insert("hot_plate_temp".into(), liste("55"));
    m.insert("hot_plate_temp_initial_layer".into(), liste("55"));
    m.insert("different_settings_to_system".into(), serde_json::Value::Array((0..=n).map(|i| s(if i == 0 { "wall_generator;enable_support" } else { "" })).collect()));
    serde_json::to_string_pretty(&serde_json::Value::Object(m)).unwrap_or_default()
}

pub fn ausgeben(a: &Auftrag) -> Result<(String, Vec<u8>)> {
    if a.objekte.is_empty() {
        bail!("Nichts zum Ausgeben.");
    }
    let n_pl = a.objekte.iter().map(|o| o.plate + 1).max().unwrap_or(1);
    let cols = {
        let v = (n_pl as f64).sqrt();
        let r = v.round();
        (if v > r { r + 1.0 } else { r }).max(1.0) as usize
    };
    let mut dateien: Vec<(String, Vec<u8>)> = Vec::new();
    let (mut top, mut build, mut cfg, mut rels) = (String::new(), String::new(), String::new(), String::new());
    let mut plate_xml: Vec<String> = vec![String::new(); n_pl];
    let mut sub_id = 1usize;
    for (n, o) in a.objekte.iter().enumerate() {
        let pfad = format!("/3D/Objects/object_{}.model", n + 1);
        let (mut res, mut comps, mut parts) = (String::new(), String::new(), String::new());
        let mut erst = 0u32;
        for t in &o.teile {
            let tris = dreiecke(&t.pos)?;
            if tris.is_empty() {
                continue;
            }
            let ext = t.ext.max(1);
            if erst == 0 {
                erst = ext;
            }
            let mut idx: std::collections::HashMap<(u32, u32, u32), usize> = std::collections::HashMap::new();
            let mut verts: Vec<V3> = Vec::new();
            let mut tri_s = String::with_capacity(tris.len() * 48);
            let mut face = 0usize;
            for tri in &tris {
                let mut k = [0usize; 3];
                for j in 0..3 {
                    let v = tri[j];
                    let key = ((v[0] as f32).to_bits(), (v[1] as f32).to_bits(), (v[2] as f32).to_bits());
                    k[j] = *idx.entry(key).or_insert_with(|| {
                        verts.push(v);
                        verts.len() - 1
                    });
                }
                if k[0] == k[1] || k[1] == k[2] || k[0] == k[2] {
                    continue;
                }
                face += 1;
                let _ = writeln!(tri_s, "     <triangle v1=\"{}\" v2=\"{}\" v3=\"{}\"/>", k[0], k[1], k[2]);
            }
            let mut vs = String::with_capacity(verts.len() * 48);
            for v in &verts {
                let _ = writeln!(vs, "     <vertex x=\"{}\" y=\"{}\" z=\"{}\"/>", zahl(v[0]), zahl(v[1]), zahl(v[2]));
            }
            let _ = write!(res, "  <object id=\"{sub_id}\" p:UUID=\"{}\" type=\"model\">\n   <mesh>\n    <vertices>\n{vs}    </vertices>\n    <triangles>\n{tri_s}    </triangles>\n   </mesh>\n  </object>\n", uuid(0x10000 + sub_id, sub_id));
            let _ = writeln!(comps, "    <component p:path=\"{pfad}\" objectid=\"{sub_id}\" p:UUID=\"{}\" transform=\"1 0 0 0 1 0 0 0 1 0 0 0\"/>", uuid(0x20000 + sub_id, sub_id));
            let _ = write!(parts, "    <part id=\"{sub_id}\" subtype=\"normal_part\">\n      <metadata key=\"name\" value=\"{}\"/>\n      <metadata key=\"matrix\" value=\"1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1\"/>\n      <metadata key=\"extruder\" value=\"{ext}\"/>\n", esc(&t.name));
            for (k, v) in &t.einst {
                let _ = writeln!(parts, "      <metadata key=\"{}\" value=\"{}\"/>", esc(k), esc(v));
            }
            let _ = write!(parts, "      <mesh_stat face_count=\"{face}\" edges_fixed=\"0\" degenerate_facets=\"0\" facets_removed=\"0\" facets_reversed=\"0\" backwards_edges=\"0\"/>\n    </part>\n");
            sub_id += 1;
        }
        if comps.is_empty() {
            continue;
        }
        dateien.push((pfad[1..].to_string(), format!("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<model unit=\"millimeter\" xml:lang=\"en-US\" xmlns=\"http://schemas.microsoft.com/3dmanufacturing/core/2015/02\" xmlns:BambuStudio=\"http://schemas.bambulab.com/package/2021\" xmlns:p=\"http://schemas.microsoft.com/3dmanufacturing/production/2015/06\" requiredextensions=\"p\">\n <metadata name=\"BambuStudio:3mfVersion\">1</metadata>\n <resources>\n{res} </resources>\n <build/>\n</model>\n").into_bytes()));
        let _ = writeln!(rels, " <Relationship Target=\"{pfad}\" Id=\"rel-{}\" Type=\"http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel\"/>", n + 1);
        let oid = 10000 + n;
        let _ = write!(top, "  <object id=\"{oid}\" p:UUID=\"{}\" type=\"model\">\n   <components>\n{comps}   </components>\n  </object>\n", uuid(n + 1, oid));
        let col = o.plate % cols;
        let row = o.plate / cols;
        let ox = col as f64 * a.bett[0] * 1.2 + o.x;
        let oy = -(row as f64) * a.bett[1] * 1.2 + o.y;
        let _ = writeln!(build, "  <item objectid=\"{oid}\" p:UUID=\"{}\" transform=\"1 0 0 0 1 0 0 0 1 {} {} 0\" printable=\"1\"/>", uuid(0x30000 + n, oid), zahl(ox), zahl(oy));
        let _ = write!(cfg, "  <object id=\"{oid}\">\n    <metadata key=\"name\" value=\"{}\"/>\n    <metadata key=\"extruder\" value=\"{}\"/>\n", esc(&o.name), erst.max(1));
        for (k, v) in &o.einst {
            let _ = writeln!(cfg, "    <metadata key=\"{}\" value=\"{}\"/>", esc(k), esc(v));
        }
        cfg.push_str(&parts);
        cfg.push_str("  </object>\n");
        let _ = write!(plate_xml[o.plate], "    <model_instance>\n      <metadata key=\"object_id\" value=\"{oid}\"/>\n      <metadata key=\"instance_id\" value=\"0\"/>\n      <metadata key=\"identify_id\" value=\"{}\"/>\n    </model_instance>\n", 100 + n);
    }
    let titel = if a.titel.is_empty() { "Tiefziehen".to_string() } else { a.titel.clone() };
    dateien.push((
        "3D/3dmodel.model".into(),
        format!(
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<model unit=\"millimeter\" xml:lang=\"de-DE\" xmlns=\"http://schemas.microsoft.com/3dmanufacturing/core/2015/02\" xmlns:BambuStudio=\"http://schemas.bambulab.com/package/2021\" xmlns:p=\"http://schemas.microsoft.com/3dmanufacturing/production/2015/06\" requiredextensions=\"p\">\n <metadata name=\"Application\">BambuStudio-02.04.00.70</metadata>\n <metadata name=\"BambuStudio:3mfVersion\">1</metadata>\n <metadata name=\"Title\">{}</metadata>\n <metadata name=\"Description\">Formwerk · Tiefziehen · {}</metadata>\n <resources>\n{top} </resources>\n <build p:UUID=\"2c7c17d8-22b5-4d84-8835-1976022ea36a\">\n{build} </build>\n</model>\n",
            esc(&titel),
            esc(&a.drucker)
        )
        .into_bytes(),
    ));
    dateien.push(("3D/_rels/3dmodel.model.rels".into(), format!("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">\n{rels}</Relationships>\n").into_bytes()));
    let mut c = format!("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<config>\n{cfg}");
    for (i, px) in plate_xml.iter().enumerate() {
        let name = a.platten_namen.get(i).cloned().unwrap_or_default();
        let _ = write!(c, "  <plate>\n    <metadata key=\"plater_id\" value=\"{}\"/>\n    <metadata key=\"plater_name\" value=\"{}\"/>\n    <metadata key=\"locked\" value=\"false\"/>\n{px}  </plate>\n", i + 1, esc(&name));
    }
    c.push_str("  <assemble>\n  </assemble>\n</config>\n");
    dateien.push(("Metadata/model_settings.config".into(), c.into_bytes()));
    dateien.push(("Metadata/project_settings.config".into(), projekt_einstellungen(a).into_bytes()));
    dateien.push(("[Content_Types].xml".into(), br#"<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
 <Default Extension="png" ContentType="image/png"/>
 <Default Extension="config" ContentType="text/xml"/>
 <Default Extension="xml" ContentType="text/xml"/>
</Types>"#.to_vec()));
    dateien.push(("_rels/.rels".into(), br#"<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>"#.to_vec()));
    let mut buf = Cursor::new(Vec::new());
    {
        let mut z = zip::ZipWriter::new(&mut buf);
        let opt = zip::write::SimpleFileOptions::default().compression_method(zip::CompressionMethod::Deflated).large_file(false);
        for (n, d) in &dateien {
            z.start_file(n.as_str(), opt)?;
            z.write_all(d)?;
        }
        z.finish()?;
    }
    let datei = {
        let t: String = titel.chars().filter(|c| c.is_alphanumeric() || "-_ ".contains(*c)).collect();
        if t.trim().is_empty() { "tiefziehen".to_string() } else { t.trim().replace(' ', "_") }
    };
    Ok((format!("{datei}.3mf"), buf.into_inner()))
}

#[cfg(test)]
mod tests {
    #[test]
    fn b64() {
        assert_eq!(super::base64("SGFsbG8=").unwrap(), b"Hallo");
    }
}
