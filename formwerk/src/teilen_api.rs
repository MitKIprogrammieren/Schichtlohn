//! Web-Schnittstelle der neuen Teilen-Seite (/teilen)
use crate::mesh::{self, V3};
use crate::schnitt::{self, Drucker, Stand, Verbindung};
use axum::{
    Json,
    extract::{Multipart, Path},
    http::{StatusCode, header},
    response::{IntoResponse, Response},
};
use serde::Deserialize;
use serde_json::{Value, json};

use super::err;

fn stand_json(sid: &str, name: &str, st: &Stand, zurueck: bool, hinweise: &[String]) -> Value {
    let teile: Vec<Value> = st
        .teile
        .iter()
        .map(|t| {
            let b = t.mesh.bbox();
            json!({
                "nr": t.nr, "name": t.name, "min": b.min, "max": b.max, "groesse": b.size(),
                "dreiecke": t.mesh.tris.len(), "volumen": t.mesh.volume().abs() / 1000.0,
                "farbe": t.farbe, "gruppe": t.gruppe
            })
        })
        .collect();
    let bemalung: Vec<Value> = st
        .bemalung
        .iter()
        .filter(|b| st.teile.iter().any(|t| t.nr == b.teil))
        .map(|b| json!({ "teil": b.teil, "basis": b.basis, "farben": b.bereiche.iter().map(|(f, a)| json!({"f": f, "bereiche": a})).collect::<Vec<_>>() }))
        .collect();
    json!({ "sid": sid, "name": name, "teile": teile, "fugen": st.fugen, "lose": st.lose.len(), "zurueck": zurueck, "hinweise": hinweise,
            "bemalung": bemalung, "filamente": st.filamente })
}

async fn blocking<T: Send + 'static>(f: impl FnOnce() -> anyhow::Result<T> + Send + 'static) -> Result<T, Response> {
    match tokio::task::spawn_blocking(f).await {
        Ok(Ok(x)) => Ok(x),
        Ok(Err(e)) => Err(err(e)),
        Err(_) => Err(err("Die Berechnung ist abgestürzt.")),
    }
}

pub async fn laden(mut mp: Multipart) -> Response {
    let mut file: Option<(String, Vec<u8>)> = None;
    while let Ok(Some(field)) = mp.next_field().await {
        if field.name() == Some("file") {
            let fname = field.file_name().unwrap_or("upload.stl").to_string();
            match field.bytes().await {
                Ok(b) => file = Some((fname, b.to_vec())),
                Err(e) => return err(format!("Upload fehlgeschlagen: {e}")),
            }
        }
    }
    let Some((fname, bytes)) = file else { return err("Keine Datei") };
    let name = fname.rsplit(['/', '\\']).next().unwrap_or(&fname).rsplit_once('.').map(|x| x.0.to_string()).unwrap_or(fname.clone());
    let lower = fname.to_lowercase();
    if ![".stl", ".obj", ".3mf"].iter().any(|e| lower.ends_with(e)) {
        return err(if lower.ends_with(".step") || lower.ends_with(".stp") {
            "STEP kann Formwerk noch nicht lesen – bitte als STL oder 3MF speichern (z. B. mit Mesh2STEP oder Fusion)."
        } else {
            "Bitte ein 3D-Modell laden (STL, 3MF oder OBJ)."
        });
    }
    let st = match blocking(move || {
        if lower.ends_with(".3mf") {
            if let Some(st) = bemalt_laden(&bytes) {
                return Ok(st);
            }
        }
        let objs = mesh::load(&bytes, &fname)?;
        Ok(if lower.ends_with(".3mf") { schnitt::projekt_laden(&bytes, objs) } else { schnitt::stand_aus_objekten(objs) })
    })
    .await
    {
        Ok(s) => s,
        Err(e) => return e,
    };
    let sid = schnitt::neu(name.clone(), st.clone());
    Json(stand_json(&sid, &name, &st, false, &[])).into_response()
}

/// Bemalte oder mehrfarbige 3MF (Bambu Studio / Orca / PrusaSlicer) mit Farben laden.
/// `None`, wenn die Datei keine Farben hat oder ein Formwerk-Projekt ist – dann wie bisher.
fn bemalt_laden(bytes: &[u8]) -> Option<Stand> {
    use crate::farben;
    use std::sync::Arc;
    let projekt = zip::ZipArchive::new(std::io::Cursor::new(bytes)).ok()?.by_name("Metadata/formwerk_teilen.json").is_ok();
    if projekt {
        return None;
    }
    let modelle = crate::prep::laden(bytes, "x.3mf").ok()?;
    let farbig = modelle.iter().any(|m| {
        let mut e: Vec<u32> = m.teile.iter().map(|t| t.extruder).collect();
        e.dedup();
        m.teile.iter().any(|t| t.paint.iter().any(|p| p.is_some())) || e.len() > 1
    });
    if !farbig {
        return None;
    }
    let mut st = Stand { next_teil: 1, next_fuge: 1, filamente: crate::prep::filamentfarben(bytes), ..Default::default() };
    let viele = modelle.len() > 1;
    for m in &modelle {
        let nr = st.next_teil;
        st.next_teil += 1;
        // Grundfarbe des Objekts: Filament des größten Teils
        let groesstes = m.teile.iter().max_by(|a, b| a.mesh.volume().abs().partial_cmp(&b.mesh.volume().abs()).unwrap()).map(|t| t.extruder).unwrap_or(1);
        let mut tris = Vec::new();
        let mut koerper = Vec::new();
        for t in &m.teile {
            let bemalt = t.paint.iter().any(|p| p.is_some());
            if !bemalt && t.extruder != groesstes {
                koerper.push((t.name.clone(), t.mesh.clone(), t.extruder));
                continue;
            }
            for (i, tri) in t.mesh.tris.iter().enumerate() {
                farben::dekodieren(*tri, t.paint.get(i).and_then(|p| p.as_deref()), t.extruder, t.gespiegelt, &mut tris);
            }
        }
        let bem = farben::vorbereiten(nr, tris, koerper);
        let hat = bem.bereiche.iter().any(|b| !b.1.is_empty()) || !bem.koerper.is_empty();
        let name = if viele { m.name.clone() } else { format!("Teil {nr}") };
        st.teile.push(schnitt::Teil { nr, name, mesh: Arc::new(m.alles()), flaechen: vec![], farbe: if hat { 0 } else { bem.basis }, gruppe: 0 });
        if hat {
            st.bemalung.push(Arc::new(bem));
        }
    }
    Some(st)
}

#[derive(Deserialize)]
pub struct FarbAnfrage {
    teil: u32,
    #[serde(default)]
    stecken: bool,
    tiefe: f64,
    #[serde(default)]
    spiel: f64,
    #[serde(default)]
    min_flaeche: f64,
    #[serde(default)]
    zusammen: bool,
}

pub async fn farben(Path(sid): Path<String>, Json(a): Json<FarbAnfrage>) -> Response {
    aendern(sid, move |st, h| {
        let o = crate::farben::Optionen { stecken: a.stecken, tiefe: a.tiefe, spiel: a.spiel, min_flaeche: a.min_flaeche, zusammen: a.zusammen };
        schnitt::farben_herausloesen(st, a.teil, &o, h)
    })
    .await
}

fn abgelaufen() -> Response {
    err("Die Sitzung ist abgelaufen – bitte das Modell neu laden.")
}

pub async fn stand(Path(sid): Path<String>) -> Response {
    let Some((name, st, z)) = schnitt::aktuell(&sid) else { return abgelaufen() };
    Json(stand_json(&sid, &name, &st, z, &[])).into_response()
}

/// Bemalte Oberfläche eines Teils: u32 Dreiecke, dann je Dreieck 9 × f32, danach je Dreieck 1 Byte Filament
pub async fn bemalung_bin(Path((sid, nr)): Path<(String, u32)>) -> Response {
    let Some((_, st, _)) = schnitt::aktuell(&sid) else { return (StatusCode::NOT_FOUND, "abgelaufen").into_response() };
    let Some(b) = st.bemalung.iter().find(|b| b.teil == nr).cloned() else { return (StatusCode::NOT_FOUND, "keine Bemalung").into_response() };
    let v = tokio::task::spawn_blocking(move || {
        let mut tris: Vec<([V3; 3], u32)> = b.tris.clone();
        for (_, m, f) in &b.koerper {
            tris.extend(m.tris.iter().map(|t| (*t, *f)));
        }
        let mut v = Vec::with_capacity(4 + tris.len() * 37);
        v.extend_from_slice(&(tris.len() as u32).to_le_bytes());
        for (t, _) in &tris {
            for p in t {
                for c in p {
                    v.extend_from_slice(&(*c as f32).to_le_bytes());
                }
            }
        }
        v.extend(tris.iter().map(|(_, f)| (*f).min(255) as u8));
        v
    })
    .await
    .unwrap_or_default();
    ([(header::CONTENT_TYPE, "application/octet-stream"), (header::CACHE_CONTROL, "private, max-age=3600")], v).into_response()
}

/// Dreiecke eines Teils als Float32 (9 Werte je Dreieck)
pub async fn teil_bin(Path((sid, nr)): Path<(String, u32)>) -> Response {
    let Some((_, st, _)) = schnitt::aktuell(&sid) else { return (StatusCode::NOT_FOUND, "abgelaufen").into_response() };
    let Some(t) = st.teile.iter().find(|t| t.nr == nr).cloned() else { return (StatusCode::NOT_FOUND, "unbekannt").into_response() };
    let b = tokio::task::spawn_blocking(move || {
        let mut v = Vec::with_capacity(t.mesh.tris.len() * 36);
        for tri in &t.mesh.tris {
            for p in tri {
                for c in p {
                    v.extend_from_slice(&(*c as f32).to_le_bytes());
                }
            }
        }
        v
    })
    .await
    .unwrap_or_default();
    ([(header::CONTENT_TYPE, "application/octet-stream"), (header::CACHE_CONTROL, "private, max-age=3600")], b).into_response()
}

#[derive(Deserialize)]
pub struct RingAnfrage {
    teil: u32,
    #[serde(default)]
    punkt: Option<V3>,
    #[serde(default)]
    normale: Option<V3>,
    /// alle | rand | innen
    ort: String,
    /// Band: Flächennormale am Klickpunkt → Richtung automatisch
    #[serde(default)]
    flaeche_n: Option<V3>,
    #[serde(default)]
    kipp: f64,
    /// Bemalen: Randpunkte der bemalten Fläche
    #[serde(default)]
    rand_punkte: Option<Vec<V3>>,
    /// Linie: Anfang, Ende, Blickrichtung
    #[serde(default)]
    linie: Option<[V3; 3]>,
}

pub async fn ring(Path(sid): Path<String>, Json(a): Json<RingAnfrage>) -> Response {
    let Some((_, st, _)) = schnitt::aktuell(&sid) else { return abgelaufen() };
    let Some(t) = st.teile.iter().find(|t| t.nr == a.teil).cloned() else { return err("Teil nicht gefunden") };
    match blocking(move || {
        let (mut p, mut n) = (a.punkt.unwrap_or([0.0; 3]), a.normale.unwrap_or([0.0, 0.0, 1.0]));
        if let Some(rp) = &a.rand_punkte {
            let Some((c, nn)) = schnitt::ebene_aus_punkten(rp) else { anyhow::bail!("Bitte eine größere Fläche bemalen.") };
            p = c;
            n = nn;
        } else if let Some(sn) = a.flaeche_n {
            let Some(nn) = schnitt::band_richtung(&t.mesh, p, sn, a.kipp) else { anyhow::bail!("Hier lässt sich kein Band legen.") };
            n = nn;
        }
        let r = schnitt::ringe(&t.mesh, p, n, &a.ort, a.linie);
        Ok(json!({ "punkt": p, "normale": n, "ringe": r }))
    })
    .await
    {
        Ok(v) => Json(v).into_response(),
        Err(e) => e,
    }
}

#[derive(Deserialize)]
pub struct VorschlagAnfrage {
    teil: u32,
    punkt: V3,
    /// Flächennormale am Tipp-Punkt
    normale: V3,
    #[serde(default)]
    anzahl: Option<usize>,
}

/// „Antippen“: beste Schnittstellen an einem Glied suchen
pub async fn vorschlag(Path(sid): Path<String>, Json(a): Json<VorschlagAnfrage>) -> Response {
    let Some((_, st, _)) = schnitt::aktuell(&sid) else { return abgelaufen() };
    let Some(t) = st.teile.iter().find(|t| t.nr == a.teil).cloned() else { return err("Teil nicht gefunden") };
    match blocking(move || {
        let v = schnitt::vorschlag::vorschlaege(&t.mesh, a.punkt, a.normale, a.anzahl.unwrap_or(3).clamp(1, 5))?;
        Ok(json!({ "teil": a.teil, "vorschlaege": v }))
    })
    .await
    {
        Ok(v) => Json(v).into_response(),
        Err(e) => e,
    }
}

#[derive(Deserialize)]
pub struct SchnittAnfrage {
    teil: u32,
    punkt: V3,
    normale: V3,
    ort: String,
    #[serde(default)]
    linie: Option<[V3; 3]>,
    /// gezeichnete, geschlossene Naht auf der Oberfläche (gebogener Schnitt)
    #[serde(default)]
    naht: Option<Vec<V3>>,
    #[serde(default)]
    verbindung: Verbindung,
}

async fn aendern(sid: String, f: impl FnOnce(&mut Stand, &mut Vec<String>) -> anyhow::Result<()> + Send + 'static) -> Response {
    let Some((name, mut st, _)) = schnitt::aktuell(&sid) else { return abgelaufen() };
    let r = blocking(move || {
        let mut h = Vec::new();
        f(&mut st, &mut h)?;
        Ok((st, h))
    })
    .await;
    match r {
        Ok((st, h)) => {
            schnitt::setzen(&sid, st.clone());
            Json(stand_json(&sid, &name, &st, true, &h)).into_response()
        }
        Err(e) => e,
    }
}

pub async fn schneiden(Path(sid): Path<String>, Json(a): Json<SchnittAnfrage>) -> Response {
    aendern(sid, move |st, h| {
        match &a.naht {
            Some(n) => schnitt::teil_naht(st, a.teil, n, &a.verbindung, h)?,
            None => schnitt::teil_schneiden(st, a.teil, a.punkt, a.normale, &a.ort, a.linie, &a.verbindung, h)?,
        };
        Ok(())
    })
    .await
}

#[derive(Deserialize)]
pub struct MehrfachAnfrage {
    teil: u32,
    anzahl: [usize; 3],
    #[serde(default)]
    verbindung: Verbindung,
}

pub async fn mehrfach(Path(sid): Path<String>, Json(a): Json<MehrfachAnfrage>) -> Response {
    aendern(sid, move |st, h| schnitt::mehrfach(st, a.teil, a.anzahl, &a.verbindung, h)).await
}

#[derive(Deserialize)]
pub struct AutoAnfrage {
    teil: u32,
    drucker: Drucker,
    #[serde(default)]
    rand: f64,
    #[serde(default)]
    verbindung: Verbindung,
}

pub async fn auto(Path(sid): Path<String>, Json(a): Json<AutoAnfrage>) -> Response {
    aendern(sid, move |st, h| {
        let n = schnitt::auto(st, a.teil, [a.drucker.x, a.drucker.y, a.drucker.z], a.rand, &a.verbindung, h)?;
        if n == 0 {
            h.push("Das Teil passt schon aufs Druckbett – nichts zu schneiden.".into());
        }
        Ok(())
    })
    .await
}

#[derive(Deserialize)]
pub struct NameAnfrage {
    teil: u32,
    name: String,
}

pub async fn umbenennen(Path(sid): Path<String>, Json(a): Json<NameAnfrage>) -> Response {
    aendern(sid, move |st, _| {
        if let Some(t) = st.teile.iter_mut().find(|t| t.nr == a.teil) {
            t.name = a.name.trim().chars().take(60).collect();
        }
        Ok(())
    })
    .await
}

pub async fn zurueck(Path(sid): Path<String>) -> Response {
    schnitt::zurueck(&sid);
    stand(Path(sid)).await
}

#[derive(Deserialize)]
pub struct ExportAnfrage {
    /// 3mf | stl | projekt
    art: String,
    drucker: Drucker,
    #[serde(default)]
    rand: f64,
}

pub async fn export(Path(sid): Path<String>, Json(a): Json<ExportAnfrage>) -> Response {
    let Some((name, st, _)) = schnitt::aktuell(&sid) else { return abgelaufen() };
    let art = a.art.clone();
    let name_z = name.clone();
    let r = blocking(move || {
        Ok(match a.art.as_str() {
            "stl" => schnitt::stl_zip(&st, &a.drucker),
            "platten" => schnitt::platten_zip(&st, &a.drucker, a.rand, &name_z),
            "projekt" => schnitt::projekt(&st),
            _ => schnitt::bambu(&st, &a.drucker, a.rand),
        })
    })
    .await;
    let bytes = match r {
        Ok(b) => b,
        Err(e) => return e,
    };
    let safe: String = name.chars().map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' }).collect();
    let (fname, ct) = match art.as_str() {
        "stl" => (format!("{safe}_teile.zip"), "application/zip"),
        "platten" => (format!("{safe}_platten.zip"), "application/zip"),
        "projekt" => (format!("{safe}_projekt.3mf"), "model/3mf"),
        _ => (format!("{safe}_geteilt.3mf"), "model/3mf"),
    };
    ([(header::CONTENT_TYPE, ct.to_string()), (header::CONTENT_DISPOSITION, format!("attachment; filename=\"{fname}\""))], bytes).into_response()
}

// ───────────────────────── Scannen (nach Cleave) ─────────────────────────

use crate::schnitt::anbau::Anbau;
use crate::schnitt::scan;

fn scan_json(sc: &scan::Scan, mit_labels: bool, hinweise: &[String]) -> Value {
    let vs = scan::vorschau(sc);
    let segmente: Vec<Value> = sc
        .segmente
        .iter()
        .map(|s| {
            let mut v = serde_json::to_value(s).unwrap_or(Value::Null);
            if let Some(p) = vs.get(&s.id) {
                v["vorschau"] = serde_json::to_value(p).unwrap_or(Value::Null);
            }
            if matches!(s.art, scan::Art::Naht | scan::Art::Einsatz) {
                v["ring"] = json!(scan::ring_von(sc, s));
            }
            v
        })
        .collect();
    let mut out = json!({ "teil": sc.teil, "segmente": segmente, "hinweise": hinweise, "bett": sc.bett });
    if mit_labels {
        out["labels"] = json!(sc.labels);
    }
    out
}

#[derive(Deserialize)]
pub struct ScanAnfrage {
    teil: u32,
    anzahl: usize,
    drucker: Drucker,
    #[serde(default)]
    anbau: Option<Anbau>,
}

pub async fn scan_start(Path(sid): Path<String>, Json(a): Json<ScanAnfrage>) -> Response {
    let Some((_, st, _)) = schnitt::aktuell(&sid) else { return abgelaufen() };
    let Some(t) = st.teile.iter().find(|t| t.nr == a.teil).cloned() else { return err("Teil nicht gefunden") };
    let sid2 = sid.clone();
    match blocking(move || {
        let mut sc = scan::scannen(a.teil, t.mesh.clone(), a.anzahl, [a.drucker.x, a.drucker.y, a.drucker.z])?;
        if let Some(an) = &a.anbau {
            scan::anbau_setzen(&mut sc, None, an);
        }
        let mut h = Vec::new();
        let zu_gross = sc.segmente.iter().filter(|s| !s.passt).count();
        if zu_gross > 0 {
            h.push(format!("{zu_gross} Teil(e) passen noch nicht auf den {} – mehr Teile wählen oder aufteilen.", a.drucker.name));
        }
        if sc.segmente.len() < a.anzahl {
            h.push(format!("Nur {} sinnvolle Teile gefunden.", sc.segmente.len()));
        }
        let v = scan_json(&sc, true, &h);
        scan::ablegen(&sid2, sc);
        Ok(v)
    })
    .await
    {
        Ok(v) => Json(v).into_response(),
        Err(e) => e,
    }
}

/// Einen Schritt am abgelegten Scan ausführen und den neuen Stand liefern
async fn scan_schritt(sid: String, mit_labels: bool, f: impl FnOnce(&mut scan::Scan) -> anyhow::Result<Vec<String>> + Send + 'static) -> Response {
    let Some(sc) = scan::holen(&sid) else { return err("Kein Scan vorhanden – bitte zuerst scannen.") };
    match blocking(move || {
        let mut g = sc.lock().unwrap();
        let h = f(&mut g)?;
        Ok(scan_json(&g, mit_labels, &h))
    })
    .await
    {
        Ok(v) => Json(v).into_response(),
        Err(e) => e,
    }
}

pub async fn scan_holen(Path(sid): Path<String>) -> Response {
    if scan::holen(&sid).is_none() {
        return Json(Value::Null).into_response();
    }
    scan_schritt(sid, true, |_| Ok(vec![])).await
}

#[derive(Deserialize)]
pub struct AufteilenAnfrage {
    punkt: V3,
    normale: V3,
}

pub async fn scan_aufteilen(Path(sid): Path<String>, Json(a): Json<AufteilenAnfrage>) -> Response {
    scan_schritt(sid, true, move |sc| {
        scan::aufteilen(sc, a.punkt, a.normale)?;
        Ok(vec![])
    })
    .await
}

#[derive(Deserialize)]
pub struct ZusammenAnfrage {
    a: u16,
    b: u16,
}

pub async fn scan_zusammen(Path(sid): Path<String>, Json(a): Json<ZusammenAnfrage>) -> Response {
    scan_schritt(sid, true, move |sc| {
        scan::zusammen(sc, a.a, a.b)?;
        Ok(vec![])
    })
    .await
}

#[derive(Deserialize)]
pub struct MalAnfrage {
    #[serde(default)]
    ziel: u16,
    tris: Vec<u32>,
}

pub async fn scan_malen(Path(sid): Path<String>, Json(a): Json<MalAnfrage>) -> Response {
    scan_schritt(sid, true, move |sc| {
        let id = scan::malen(sc, a.ziel, &a.tris)?;
        Ok(vec![format!("ziel:{id}")])
    })
    .await
}

#[derive(Deserialize)]
pub struct NahtAnfrage {
    pts: Vec<V3>,
}

pub async fn scan_naht(Path(sid): Path<String>, Json(a): Json<NahtAnfrage>) -> Response {
    scan_schritt(sid, true, move |sc| {
        let id = scan::naht(sc, &a.pts)?;
        Ok(vec![format!("ziel:{id}")])
    })
    .await
}

pub async fn scan_augen(Path(sid): Path<String>) -> Response {
    scan_schritt(sid, true, move |sc| {
        let ids = crate::schnitt::augen::augen_finden(sc)?;
        Ok(vec![format!("{} {} gefunden – sie werden als Einsatz herausgetrennt, das Teil bekommt passende Taschen.", ids.len(), if ids.len() == 1 { "Auge" } else { "Augen" })])
    })
    .await
}

#[derive(Deserialize)]
pub struct EinrastAnfrage {
    teil: u16,
}

pub async fn scan_einrasten(Path(sid): Path<String>, Json(a): Json<EinrastAnfrage>) -> Response {
    scan_schritt(sid, true, move |sc| {
        scan::einrasten(sc, a.teil)?;
        Ok(vec![])
    })
    .await
}

#[derive(Deserialize)]
pub struct ScanAnbauAnfrage {
    /// Teil (Grenze zum Elternteil); fehlt es, gilt die Einstellung für alle
    #[serde(default)]
    teil: Option<u16>,
    anbau: Anbau,
}

pub async fn scan_anbau(Path(sid): Path<String>, Json(a): Json<ScanAnbauAnfrage>) -> Response {
    scan_schritt(sid, false, move |sc| {
        scan::anbau_setzen(sc, a.teil, &a.anbau);
        Ok(vec![])
    })
    .await
}

#[derive(Deserialize)]
pub struct AnwendenAnfrage {
    #[serde(default = "ja")]
    nummern: bool,
}

fn ja() -> bool {
    true
}

pub async fn scan_anwenden(Path(sid): Path<String>, Json(a): Json<AnwendenAnfrage>) -> Response {
    let Some(sc) = scan::holen(&sid) else { return err("Kein Scan vorhanden – bitte zuerst scannen.") };
    let sid2 = sid.clone();
    let r = aendern(sid, move |st, h| {
        let g = sc.lock().unwrap();
        let n = scan::anwenden(st, &g, a.nummern, h)?;
        if n == 0 {
            anyhow::bail!("Es gab nichts zu schneiden.");
        }
        Ok(())
    })
    .await;
    if r.status().is_success() {
        scan::verwerfen(&sid2);
    }
    r
}

pub async fn scan_verwerfen(Path(sid): Path<String>) -> Response {
    scan::verwerfen(&sid);
    Json(json!({ "ok": true })).into_response()
}

// ───────────────────────── Verbinder an fertiger Fuge, Reparatur, Druckplatten ─────────────────────────

#[derive(Deserialize)]
pub struct FugenAnbau {
    fuge: u32,
    anbau: Anbau,
    #[serde(default)]
    nur_planen: bool,
}

pub async fn fuge_anbau(Path(sid): Path<String>, Json(a): Json<FugenAnbau>) -> Response {
    if a.nur_planen {
        let Some((_, st, _)) = schnitt::aktuell(&sid) else { return abgelaufen() };
        return match blocking(move || {
            let f = st.fugen.iter().find(|f| f.nr == a.fuge).cloned().ok_or_else(|| anyhow::anyhow!("Fuge fehlt"))?;
            Ok(serde_json::to_value(schnitt::anbau::planen(&st, &f, &a.anbau)?)?)
        })
        .await
        {
            Ok(v) => Json(v).into_response(),
            Err(e) => e,
        };
    }
    aendern(sid, move |st, h| {
        let plan = schnitt::anbau::anbauen(st, a.fuge, &a.anbau, h)?;
        if !plan.stellen.iter().any(|s| s.passt) {
            anyhow::bail!("{}", plan.hinweise.first().cloned().unwrap_or_else(|| "Kein Platz für diesen Verbinder.".into()));
        }
        Ok(())
    })
    .await
}

#[derive(Deserialize)]
pub struct ReparaturAnfrage {
    teil: u32,
}

pub async fn reparieren(Path(sid): Path<String>, Json(a): Json<ReparaturAnfrage>) -> Response {
    scan::verwerfen(&sid);
    aendern(sid, move |st, h| {
        let Some(t) = st.teile.iter_mut().find(|t| t.nr == a.teil) else { anyhow::bail!("Teil nicht gefunden") };
        let (m, b) = crate::reparatur::reparieren(&t.mesh);
        if b.dicht && b.loecher == 0 && b.entfernt == 0 && b.gedreht == 0 {
            h.push("Das Netz ist schon dicht – nichts zu reparieren.".into());
        } else if b.dicht {
            h.push(format!("Repariert: {} Löcher gefüllt, {} Dreiecke entfernt, {} umgedreht – jetzt dicht.", b.loecher, b.entfernt, b.gedreht));
        } else {
            h.push(format!("Teilweise repariert ({} Löcher gefüllt) – das Netz ist aber noch nicht ganz dicht. Stark kaputte Netze lassen sich nicht immer retten.", b.loecher));
        }
        t.mesh = std::sync::Arc::new(m);
        st.bemalung.retain(|x| x.teil != a.teil);
        Ok(())
    })
    .await
}

#[derive(Deserialize)]
pub struct PlattenAnfrage {
    drucker: Drucker,
    #[serde(default)]
    rand: f64,
}

/// Druckansicht: Teile auf den Platten. Antwort: JSON-Länge (u32), JSON, dann je Teil Float32-Dreiecke
pub async fn platten(Path(sid): Path<String>, Json(a): Json<PlattenAnfrage>) -> Response {
    let Some((_, st, _)) = schnitt::aktuell(&sid) else { return abgelaufen() };
    let r = blocking(move || {
        let pp = schnitt::platten(&st, &a.drucker, a.rand);
        let n = pp.iter().map(|p| p.0.plate + 1).max().unwrap_or(0);
        let mut daten: Vec<u8> = Vec::new();
        let mut teile = Vec::new();
        for (p, ok) in &pp {
            teile.push(json!({ "name": p.name, "platte": p.plate, "passt": ok, "dreiecke": p.mesh.tris.len() }));
            for t in &p.mesh.tris {
                for q in t {
                    for c in q {
                        daten.extend_from_slice(&(*c as f32).to_le_bytes());
                    }
                }
            }
        }
        let kopf = serde_json::to_vec(&json!({ "platten": n, "teile": teile, "bett": [a.drucker.x, a.drucker.y, a.drucker.z] }))?;
        let mut out = Vec::with_capacity(8 + kopf.len() + daten.len());
        out.extend_from_slice(&(kopf.len() as u32).to_le_bytes());
        out.extend_from_slice(&kopf);
        while out.len() % 4 != 0 {
            out.push(b' ');
        }
        out.extend_from_slice(&daten);
        Ok(out)
    })
    .await;
    match r {
        Ok(b) => ([(header::CONTENT_TYPE, "application/octet-stream")], b).into_response(),
        Err(e) => e,
    }
}
