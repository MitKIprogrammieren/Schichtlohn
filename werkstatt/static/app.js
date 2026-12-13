// Formwerk Werkstatt – Bedienung fürs iPad. Rechnen macht Blender auf dem Server.
import * as THREE from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';

const $ = (s) => document.querySelector(s);
const FARBEN = ['#F0A040', '#4C8DF0', '#3CB371', '#E0567A', '#9B6CE0', '#20B2AA', '#D9A520', '#E07B39', '#6C8EAD', '#B5651D'];
const S = {
  sid: null, teile: [], version: 0, wz: 'ring', auseinander: false, gewaehlt: null,
  ring: { punkt: null, nr: null, achse: 0, kipp: 0, seite: 0, linie: null },
  linie: { punkte: [], nr: null, seite: 0 },
  bereich: { punkte: [], nr: null, tiefe: 2.0 },
  verbinder: { art: 'ZAPFEN', d: 5, l: 4, spiel: 0.15 },
  groesse: 0, zielTsd: 300,
};
const API = location.search.includes('demo') ? null : './api';

// ------------------------------------------------------------ 3D-Ansicht
const ansicht = $('#ansicht');
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
ansicht.prepend(renderer.domElement);
const szene = new THREE.Scene();
const kamera = new THREE.PerspectiveCamera(35, 1, 0.5, 5000);
kamera.up.set(0, 0, 1);
kamera.position.set(160, -220, 120);
const steuerung = new OrbitControls(kamera, renderer.domElement);
steuerung.enableDamping = true;
steuerung.touches = { ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN };
szene.add(new THREE.HemisphereLight(0xffffff, 0x888888, 1.6));
const sonne = new THREE.DirectionalLight(0xffffff, 1.6); sonne.position.set(1, -1.4, 2); szene.add(sonne);
const sonne2 = new THREE.DirectionalLight(0xffffff, 0.6); sonne2.position.set(-1, 1, 0.5); szene.add(sonne2);
const gruppe = new THREE.Group(); szene.add(gruppe);
const hilfen = new THREE.Group(); szene.add(hilfen);
const netze = new Map();   // nr -> Mesh

function groesseAnpassen() {
  const r = ansicht.getBoundingClientRect();
  renderer.setSize(r.width, r.height, false);
  kamera.aspect = r.width / Math.max(r.height, 1); kamera.updateProjectionMatrix();
}
new ResizeObserver(groesseAnpassen).observe(ansicht);
(function schleife() { requestAnimationFrame(schleife); steuerung.update(); renderer.render(szene, kamera); })();

function ansichtEinpassen() {
  const box = new THREE.Box3().setFromObject(gruppe);
  if (box.isEmpty()) return;
  const m = box.getCenter(new THREE.Vector3()), g = box.getSize(new THREE.Vector3()).length();
  steuerung.target.copy(m);
  kamera.position.copy(m).add(new THREE.Vector3(0.55, -0.85, 0.45).normalize().multiplyScalar(g * 1.35));
  kamera.near = g / 200; kamera.far = g * 20; kamera.updateProjectionMatrix();
}

function netzBauen(nr, pos, idx) {
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setIndex(new THREE.BufferAttribute(idx, 1));
  geo.computeVertexNormals(); geo.computeBoundingBox(); geo.computeBoundingSphere();
  const mat = new THREE.MeshStandardMaterial({ color: FARBEN[(nr - 1) % FARBEN.length], roughness: 0.75, metalness: 0.0 });
  const m = new THREE.Mesh(geo, mat); m.userData.nr = nr;
  return m;
}

function versatzSetzen() {
  for (const t of S.teile) {
    const m = netze.get(t.nr); if (!m) continue;
    const n = t.richtung || [0, 0, 0];
    const k = S.auseinander ? 12 : 0;
    m.position.set(n[0] * k, n[1] * k, n[2] * k);
    m.material.emissive.setHex(S.gewaehlt === t.nr ? 0x2a4a2a : 0x000000);
  }
}

// ------------------------------------------------------------ Server
async function api(pfad, daten, art = 'json') {
  const r = await fetch(`${API}/${pfad}`, daten instanceof FormData ? { method: 'POST', body: daten }
    : daten !== undefined ? { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(daten) } : {});
  if (!r.ok) { let t = await r.text(); try { t = JSON.parse(t).fehler || t; } catch (e) {} throw new Error(t); }
  return art === 'json' ? r.json() : r.arrayBuffer();
}

async function standUebernehmen(st) {
  S.teile = st.teile; S.version = st.version;
  for (const [nr, m] of netze) if (!S.teile.find(t => t.nr === nr && t.version === m.userData.version)) { gruppe.remove(m); m.geometry.dispose(); netze.delete(nr); }
  for (const t of S.teile) {
    if (netze.has(t.nr)) continue;
    const buf = await api(`${S.sid}/teil/${t.nr}?v=${t.version}`, undefined, 'bin');
    const kopf = new Uint32Array(buf, 0, 2);
    const pos = new Float32Array(buf, 8, kopf[0] * 3);
    const idx = new Uint32Array(buf, 8 + kopf[0] * 12, kopf[1] * 3);
    const m = netzBauen(t.nr, pos, idx); m.userData.version = t.version;
    netze.set(t.nr, m); gruppe.add(m);
  }
  $('#leer').hidden = S.teile.length > 0;
  versatzSetzen(); hilfenLeeren(); panel();
}

function warten(an, text = 'Rechne …') { $('#warte').classList.toggle('an', an); $('#warteText').textContent = text; }
function chip(html) { const c = $('#chip'); c.hidden = !html; c.innerHTML = html || ''; }
let meldungTimer;
function meldung(text, fehler) {
  const p = $('#seite'); let el = p.querySelector('.hinweis');
  if (!el) { el = document.createElement('div'); el.className = 'hinweis'; p.prepend(el); }
  el.textContent = text; el.classList.toggle('fehler', !!fehler);
  clearTimeout(meldungTimer); meldungTimer = setTimeout(() => el.remove(), 7000);
}
async function aktion(text, fn) {
  warten(true, text);
  try { await fn(); } catch (e) { meldung(e.message || String(e), true); }
  finally { warten(false); }
}

// ------------------------------------------------------------ Hilfslinien
function hilfenLeeren() { while (hilfen.children.length) { const c = hilfen.children.pop(); c.geometry?.dispose(); } }
function linieZeichnen(pkte, geschlossen, farbe = 0xff3b1f) {
  if (pkte.length < 2) return;
  const p = pkte.map(q => new THREE.Vector3(...q));
  const kurve = new THREE.CatmullRomCurve3(p, geschlossen, 'centripetal', 0);
  const r = Math.max(0.25, (new THREE.Box3().setFromObject(gruppe).getSize(new THREE.Vector3()).length()) / 450);
  const rohr = new THREE.Mesh(new THREE.TubeGeometry(kurve, Math.max(64, p.length * 3), r, 8, geschlossen),
    new THREE.MeshBasicMaterial({ color: farbe, depthTest: false, transparent: true, opacity: 0.95 }));
  rohr.renderOrder = 10; hilfen.add(rohr);
}
function punkteZeichnen(pkte) {
  const r = Math.max(0.5, (new THREE.Box3().setFromObject(gruppe).getSize(new THREE.Vector3()).length()) / 220);
  for (const q of pkte) {
    const k = new THREE.Mesh(new THREE.SphereGeometry(r, 16, 12), new THREE.MeshBasicMaterial({ color: 0xffd21f, depthTest: false }));
    k.position.set(...q); k.renderOrder = 11; hilfen.add(k);
  }
}
function pfeilZeichnen(von, richtung, laenge) {
  const a = new THREE.ArrowHelper(new THREE.Vector3(...richtung).normalize(), new THREE.Vector3(...von), laenge, 0x00ae42, laenge * 0.35, laenge * 0.22);
  a.traverse(o => { if (o.material) { o.material.depthTest = false; o.renderOrder = 12; } });
  hilfen.add(a);
}
function zeichneWerkzeug() {
  hilfenLeeren();
  if (S.wz === 'ring' && S.ring.linie) {
    linieZeichnen(S.ring.linie.punkte, true);
    const g = new THREE.Box3().setFromObject(gruppe).getSize(new THREE.Vector3()).length();
    pfeilZeichnen(S.ring.linie.mitte, S.ring.linie.richtung, g * 0.08);
  }
  if (S.wz === 'linie') { linieZeichnen(S.linie.punkte, S.linie.punkte.length > 2); punkteZeichnen(S.linie.punkte); }
  if (S.wz === 'bereich') { linieZeichnen(S.bereich.punkte, S.bereich.punkte.length > 2, 0x1f8bff); punkteZeichnen(S.bereich.punkte); }
}

// ------------------------------------------------------------ Antippen
const ray = new THREE.Raycaster(); let unten = null, ziehen = null; const aktiveFinger = new Set();
function bildschirm(p, nr) {
  const m = netze.get(nr); const v = new THREE.Vector3(...p); if (m) v.add(m.position);
  v.project(kamera); const r = renderer.domElement.getBoundingClientRect();
  return { x: (v.x + 1) / 2 * r.width + r.left, y: (1 - v.y) / 2 * r.height + r.top };
}
function treffer(e, nurNr) {
  const r = renderer.domElement.getBoundingClientRect();
  ray.setFromCamera({ x: (e.clientX - r.left) / r.width * 2 - 1, y: -(e.clientY - r.top) / r.height * 2 + 1 }, kamera);
  const ziele = nurNr ? [netze.get(nurNr)].filter(Boolean) : [...netze.values()];
  return ray.intersectObjects(ziele, false)[0];
}
function punktListe() { return S.wz === 'linie' ? S.linie : S.wz === 'bereich' ? S.bereich : null; }
renderer.domElement.addEventListener('pointerdown', e => {
  aktiveFinger.add(e.pointerId);
  unten = aktiveFinger.size === 1 ? { x: e.clientX, y: e.clientY, t: performance.now() } : null;
  const L = punktListe();
  if (L && L.punkte.length && aktiveFinger.size === 1) {
    let best = -1, bd = 20;
    L.punkte.forEach((p, i) => { const s = bildschirm(p, L.nr); const d = Math.hypot(s.x - e.clientX, s.y - e.clientY); if (d < bd) { bd = d; best = i; } });
    if (best >= 0) { ziehen = { i: best, bewegt: false, d: bd }; steuerung.enabled = false; renderer.domElement.setPointerCapture(e.pointerId); }
  }
});
renderer.domElement.addEventListener('pointermove', e => {
  if (!ziehen) return;
  if (!ziehen.bewegt && unten && Math.hypot(e.clientX - unten.x, e.clientY - unten.y) < 6) return;
  const L = punktListe(); const t = treffer(e, L.nr);
  if (t) { L.punkte[ziehen.i] = t.point.clone().sub(t.object.position).toArray(); ziehen.bewegt = true; zeichneWerkzeug(); }
});
const loslassen = e => {
  aktiveFinger.delete(e.pointerId);
  if (ziehen) {
    const war = ziehen; ziehen = null; steuerung.enabled = true;
    if (war.bewegt || war.d < 10) { unten = null; if (war.bewegt) panel(); return; }   // gezogen oder genau auf den Punkt getippt
  }
  if (!unten || e.type !== 'pointerup') { unten = null; return; }
  const weg = Math.hypot(e.clientX - unten.x, e.clientY - unten.y), dauer = performance.now() - unten.t;
  unten = null;
  if (weg > 8 || dauer > 450) return;
  // Tipp auf die rote Linie zwischen zwei Punkten -> Punkt einfügen
  const L = punktListe();
  if (L && L.punkte.length >= 2) {
    const n = L.punkte.length, geschl = n > 2;
    let best = -1, bd = 16;
    for (let i = 0; i < (geschl ? n : n - 1); i++) {
      const a = bildschirm(L.punkte[i], L.nr), b = bildschirm(L.punkte[(i + 1) % n], L.nr);
      const dx = b.x - a.x, dy = b.y - a.y, l2 = dx * dx + dy * dy || 1;
      const u = Math.max(0, Math.min(1, ((e.clientX - a.x) * dx + (e.clientY - a.y) * dy) / l2));
      const d = Math.hypot(a.x + u * dx - e.clientX, a.y + u * dy - e.clientY);
      if (d < bd && u > 0.08 && u < 0.92) { bd = d; best = i; }
    }
    if (best >= 0) {
      const t = treffer(e, L.nr);
      if (t) { L.punkte.splice(best + 1, 0, t.point.clone().sub(t.object.position).toArray()); zeichneWerkzeug(); panel(); return; }
    }
  }
  const t = treffer(e);
  if (t) angetippt(t);
};
renderer.domElement.addEventListener('pointerup', loslassen);
renderer.domElement.addEventListener('pointercancel', loslassen);

async function angetippt(t) {
  const nr = t.object.userData.nr;
  const p = t.point.clone().sub(t.object.position).toArray();
  if (S.wz === 'ring') { S.ring.punkt = p; S.ring.nr = nr; S.ring.seite = 0; await ringVorschau(); }
  else if (S.wz === 'linie') {
    if (S.linie.nr && S.linie.nr !== nr) { meldung('Alle Punkte müssen auf demselben Teil liegen.'); return; }
    S.linie.nr = nr; S.linie.punkte.push(p); zeichneWerkzeug(); panel();
  } else if (S.wz === 'bereich') {
    if (S.bereich.nr && S.bereich.nr !== nr) { meldung('Alle Punkte müssen auf demselben Teil liegen.'); return; }
    S.bereich.nr = nr; S.bereich.punkte.push(p); zeichneWerkzeug(); panel();
  } else if (S.wz === 'teile') { S.gewaehlt = S.gewaehlt === nr ? null : nr; versatzSetzen(); panel(); }
}

async function ringVorschau() {
  if (!S.ring.punkt) return;
  await aktion('Suche den Ring …', async () => {
    S.ring.linie = await api(`${S.sid}/ring`, { nr: S.ring.nr, punkt: S.ring.punkt, achse: S.ring.achse, kipp: S.ring.kipp, seite: S.ring.seite });
    zeichneWerkzeug(); panel();
  });
}

// ------------------------------------------------------------ Seitenleiste
function regler(id, min, max, schritt, wert, einheit) {
  return `<div class="zeile"><input type="range" id="${id}" min="${min}" max="${max}" step="${schritt}" value="${wert}"><span class="wert" id="${id}W">${(+wert).toLocaleString('de-DE')} ${einheit}</span></div>`;
}
function verbinderHtml(nurZapfen) {
  const v = S.verbinder;
  const arten = nurZapfen ? [['ZAPFEN', 'Zapfen'], ['KEINER', 'Keiner']] : [['ZAPFEN', 'Zapfen'], ['STIFT', 'Stift 1,75'], ['MAGNET', 'Magnet'], ['KEINER', 'Keiner']];
  return `<div class="lbl">Verbinder</div><div class="wahl" id="vArt">${arten.map(([w, t]) => `<button data-w="${w}" class="${v.art === w ? 'an' : ''}">${t}</button>`).join('')}</div>
    ${v.art === 'ZAPFEN' ? `<div class="lbl">Zapfen Ø</div>${regler('vD', 2, 12, 0.5, v.d, 'mm')}<div class="lbl">Zapfen Länge</div>${regler('vL', 2, 12, 0.5, v.l, 'mm')}` : ''}
    ${v.art !== 'KEINER' ? `<div class="lbl">Spiel</div>${regler('vS', 0.05, 0.4, 0.05, v.spiel, 'mm')}` : ''}`;
}
function verbinderBinden() {
  document.querySelectorAll('#vArt button').forEach(b => b.onclick = () => { S.verbinder.art = b.dataset.w; panel(); });
  for (const [id, k] of [['vD', 'd'], ['vL', 'l'], ['vS', 'spiel']]) {
    const el = $('#' + id); if (!el) continue;
    el.oninput = () => { S.verbinder[k] = +el.value; $('#' + id + 'W').textContent = (+el.value).toLocaleString('de-DE') + ' mm'; };
  }
}

function panel() {
  const p = $('#seite'); let h = '';
  document.querySelectorAll('.wz').forEach(b => b.classList.toggle('an', b.dataset.wz === S.wz));
  if (!S.teile.length) {
    chip(''); p.innerHTML = `<p class="titel">Willkommen</p><p class="info">Öffne ein Modell. Danach links ein Werkzeug wählen und aufs Modell tippen.<br><br>Ein Finger dreht, zwei Finger zoomen und verschieben.</p>`; return;
  }
  if (S.wz === 'ring') {
    chip(S.ring.linie ? 'Passt der Ring? Sonst <b>andere Stelle antippen</b>' : 'Tippe auf die Stelle, an der <b>geschnitten</b> werden soll');
    h = `<p class="titel">Ring-Schnitt</p><p class="info">Ein gerader Schnitt rund um die angetippte Stelle, z. B. um ein Bein oder ein Horn. Der grüne Pfeil zeigt auf das Stück, das abgetrennt wird.</p>
      <div class="lbl">Richtung</div><div class="wahl" id="rAchse">${[['0', 'Waagerecht'], ['1', 'Senkrecht ↔'], ['2', 'Senkrecht ↕']].map(([w, t]) => `<button data-w="${w}" class="${S.ring.achse == w ? 'an' : ''}">${t}</button>`).join('')}</div>
      <div class="lbl">Kippen</div><div class="paar"><button class="btn" id="rKm">− 5°</button><button class="btn" id="rKp">+ 5°</button></div>
      <p class="info" style="margin:6px 2px 0">Neigung: ${S.ring.kipp}°</p>
      <button class="btn zart" id="rSeite" style="width:100%;margin-top:12px" ${S.ring.linie ? '' : 'disabled'}>⇅ Andere Seite abtrennen</button>
      ${verbinderHtml(false)}
      <div class="fuss"><button class="btn gruen gross" id="rGo" ${S.ring.linie ? '' : 'disabled'}>Schneiden</button></div>`;
  } else if (S.wz === 'linie') {
    const n = S.linie.punkte.length;
    chip(n < 3 ? `Tippe Punkte <b>rund um die Stelle</b> (${n} gesetzt)` : `Punkte ziehen zum Verschieben · auf die Linie tippen fügt einen ein`);
    h = `<p class="titel">Linien-Schnitt</p><p class="info">Für schräge oder gebogene Schnitte, z. B. entlang einer Fellkante. Punkte rundherum antippen, die Linie legt sich selbst auf die Oberfläche. Gelbe Punkte lassen sich ziehen, ein Tipp auf die rote Linie fügt einen Punkt ein.</p>
      <div class="paar"><button class="btn" id="lWeg" ${n ? '' : 'disabled'}>Letzten Punkt weg</button><button class="btn" id="lAlle" ${n ? '' : 'disabled'}>Neu anfangen</button></div>
      <button class="btn zart" id="lSeite" style="width:100%;margin-top:8px">⇅ Andere Seite abtrennen ${S.linie.seite ? '(gewechselt)' : ''}</button>
      ${verbinderHtml(true)}
      <div class="fuss"><button class="btn gruen gross" id="lGo" ${n >= 3 ? '' : 'disabled'}>Schneiden</button></div>`;
  } else if (S.wz === 'bereich') {
    const n = S.bereich.punkte.length;
    chip(n < 3 ? `Tippe <b>rund um den Bereich</b> (Auge, Nase …) – ${n} Punkte` : `Punkte ziehen zum Verschieben · auf die Linie tippen fügt einen ein`);
    h = `<p class="titel">Bereich ausschneiden</p><p class="info">Der umrandete Bereich wird ein eigenes Steckteil, z. B. für eine andere Farbe. Das Modell bekommt die passende Mulde.</p>
      <div class="paar"><button class="btn" id="bWeg" ${n ? '' : 'disabled'}>Letzten Punkt weg</button><button class="btn" id="bAlle" ${n ? '' : 'disabled'}>Neu anfangen</button></div>
      <div class="lbl">Tiefe</div>${regler('bT', 0.5, 10, 0.5, S.bereich.tiefe, 'mm')}
      <div class="lbl">Spiel</div>${regler('vS', 0.05, 0.4, 0.05, S.verbinder.spiel, 'mm')}
      <div class="fuss"><button class="btn gruen gross" id="bGo" ${n >= 3 ? '' : 'disabled'}>Ausschneiden</button></div>`;
  } else if (S.wz === 'teile') {
    chip('Teil antippen zum Hervorheben');
    h = `<p class="titel">Teile (${S.teile.length})</p><p class="info">Alle Teile sind geschlossen und druckbar, wenn „dicht“ dasteht.</p><div class="teile">` +
      S.teile.map(t => `<div class="teil ${S.gewaehlt === t.nr ? 'an' : ''}" data-nr="${t.nr}"><i style="background:${FARBEN[(t.nr - 1) % FARBEN.length]}"></i><span class="n">${t.name}</span><span class="m">${t.mm.map(x => x.toFixed(0)).join('×')} mm</span>${t.dicht ? '<span class="dicht">dicht</span>' : '<span class="zugross">offen</span>'}</div>`).join('') + '</div>';
  } else if (S.wz === 'modell') {
    chip('');
    const g = S.teile.reduce((a, t) => a + t.dreiecke, 0);
    const t0 = S.teile[0];
    h = `<p class="titel">Größe & Netz</p><p class="info">${S.teile.length} Teil(e), zusammen ${g.toLocaleString('de-DE')} Dreiecke.</p>
      <div class="lbl">Längste Seite</div>${regler('mG', 2, 40, 0.5, S.groesse || (Math.max(...t0.gesamt_mm) / 10).toFixed(1), 'cm')}
      <button class="btn" id="mGo" style="width:100%;margin-top:8px">Größe übernehmen</button>
      <div class="lbl">Netz verkleinern</div><p class="info" style="margin-bottom:6px">Schwere KI-Modelle werden flüssiger. Ziel je Teil:</p>${regler('mZ', 50, 1000, 50, S.zielTsd, 'Tsd.')}
      <button class="btn" id="mZgo" style="width:100%;margin-top:8px">Verkleinern</button>`;
  }
  p.innerHTML = h;
  binden();
}

function binden() {
  const klick = (id, fn) => { const el = $('#' + id); if (el) el.onclick = fn; };
  document.querySelectorAll('#rAchse button').forEach(b => b.onclick = () => { S.ring.achse = +b.dataset.w; S.ring.kipp = 0; ringVorschau(); panel(); });
  klick('rKm', () => { S.ring.kipp -= 5; ringVorschau(); panel(); });
  klick('rKp', () => { S.ring.kipp += 5; ringVorschau(); panel(); });
  klick('rSeite', () => { S.ring.seite = -(S.ring.linie?.seite || 1); ringVorschau(); });
  klick('rGo', () => aktion('Schneide …', async () => {
    const st = await api(`${S.sid}/ring/schneiden`, { nr: S.ring.nr, punkt: S.ring.punkt, achse: S.ring.achse, kipp: S.ring.kipp, seite: S.ring.linie.seite, verbinder: S.verbinder });
    S.ring.linie = null; S.ring.punkt = null; await standUebernehmen(st); meldung(st.meldung || 'Geschnitten.');
  }));
  klick('lWeg', () => { S.linie.punkte.pop(); if (!S.linie.punkte.length) S.linie.nr = null; zeichneWerkzeug(); panel(); });
  klick('lAlle', () => { S.linie = { punkte: [], nr: null, seite: 0 }; zeichneWerkzeug(); panel(); });
  klick('lSeite', () => { S.linie.seite = S.linie.seite ? 0 : 1; panel(); });
  klick('lGo', () => aktion('Schneide entlang der Linie …', async () => {
    const st = await api(`${S.sid}/linie/schneiden`, { nr: S.linie.nr, punkte: S.linie.punkte, wechseln: !!S.linie.seite, verbinder: S.verbinder });
    S.linie = { punkte: [], nr: null, seite: 0 }; await standUebernehmen(st); meldung(st.meldung || 'Geschnitten.');
  }));
  klick('bWeg', () => { S.bereich.punkte.pop(); if (!S.bereich.punkte.length) S.bereich.nr = null; zeichneWerkzeug(); panel(); });
  klick('bAlle', () => { S.bereich.punkte = []; S.bereich.nr = null; zeichneWerkzeug(); panel(); });
  const bT = $('#bT'); if (bT) bT.oninput = () => { S.bereich.tiefe = +bT.value; $('#bTW').textContent = (+bT.value).toLocaleString('de-DE') + ' mm'; };
  klick('bGo', () => aktion('Schneide den Bereich aus …', async () => {
    const st = await api(`${S.sid}/bereich`, { nr: S.bereich.nr, punkte: S.bereich.punkte, tiefe: S.bereich.tiefe, spiel: S.verbinder.spiel });
    S.bereich.punkte = []; S.bereich.nr = null; await standUebernehmen(st); meldung(st.meldung || 'Ausgeschnitten.');
  }));
  document.querySelectorAll('.teil').forEach(el => el.onclick = () => { const nr = +el.dataset.nr; S.gewaehlt = S.gewaehlt === nr ? null : nr; versatzSetzen(); panel(); });
  const mG = $('#mG'); if (mG) mG.oninput = () => { S.groesse = +mG.value; $('#mGW').textContent = (+mG.value).toLocaleString('de-DE') + ' cm'; };
  const mZ = $('#mZ'); if (mZ) mZ.oninput = () => { S.zielTsd = +mZ.value; $('#mZW').textContent = mZ.value + ' Tsd.'; };
  klick('mGo', () => aktion('Ändere die Größe …', async () => { await standUebernehmen(await api(`${S.sid}/groesse`, { cm: +$('#mG').value })); ansichtEinpassen(); }));
  klick('mZgo', () => aktion('Verkleinere das Netz …', async () => { const st = await api(`${S.sid}/verkleinern`, { tsd: S.zielTsd }); await standUebernehmen(st); meldung(st.meldung || 'Fertig.'); }));
  verbinderBinden();
}

// ------------------------------------------------------------ Knöpfe oben
document.querySelectorAll('.wz').forEach(b => b.onclick = () => { S.wz = b.dataset.wz; zeichneWerkzeug(); panel(); });
const oeffnen = () => $('#datei').click();
$('#btnOeffnen').onclick = oeffnen; $('#btnLeer').onclick = oeffnen;
$('#datei').onchange = () => {
  const f = $('#datei').files[0]; if (!f) return;
  aktion('Lade das Modell …', async () => {
    const fd = new FormData(); fd.append('datei', f, f.name);
    const st = await api('laden', fd);
    S.sid = st.sid; try { localStorage.setItem('werkstatt_sid', st.sid); } catch (e) {}
    netze.forEach(m => gruppe.remove(m)); netze.clear();
    $('#dateiname').textContent = f.name;
    await standUebernehmen(st); ansichtEinpassen();
    if (st.meldung) meldung(st.meldung);
  });
  $('#datei').value = '';
};
$('#btnZurueck').onclick = () => S.sid && aktion('Mache rückgängig …', async () => { await standUebernehmen(await api(`${S.sid}/zurueck`, {})); });
$('#btnAuseinander').onclick = () => { S.auseinander = !S.auseinander; $('#btnAuseinander').classList.toggle('an', S.auseinander); versatzSetzen(); };
$('#btnMitte').onclick = ansichtEinpassen;
$('#btnSpeichern').onclick = () => {
  if (!S.sid) return;
  const p = $('#seite');
  p.innerHTML = `<p class="titel">Speichern</p><p class="info">Alle Teile auf einmal.</p>
    <button class="btn gruen gross" id="sB">Bambu-3MF (für Bambu Studio)</button>
    <button class="btn gross" id="sS">STL-Dateien (ZIP)</button>
    <button class="btn zart" id="sZ" style="width:100%;margin-top:12px">Zurück</button>`;
  const laden = (art) => { location.href = `${API}/${S.sid}/export?art=${art}`; };
  $('#sB').onclick = () => laden('3mf'); $('#sS').onclick = () => laden('stl'); $('#sZ').onclick = panel;
};

// ------------------------------------------------------------ Vorschau ohne Server (?demo)
async function demo() {
  const { STLLoader } = await import('./vendor/STLLoader.js');
  const geo = new STLLoader().parse(await (await fetch('./demo.stl')).arrayBuffer());
  geo.computeBoundingBox();
  const pos = geo.attributes.position.array; const idx = new Uint32Array(pos.length / 3).map((_, i) => i);
  const m = netzBauen(1, pos, idx); netze.set(1, m); gruppe.add(m);
  S.teile = [{ nr: 1, name: 'Hochlandrind', mm: [85.5, 70.6, 100], gesamt_mm: [85.5, 70.6, 100], dreiecke: 250000, dicht: true, version: 1 }];
  $('#leer').hidden = true; $('#dateiname').textContent = 'Hochlandrind.glb';
  ansichtEinpassen();
  const ring = []; for (let i = 0; i < 64; i++) { const a = i / 64 * Math.PI * 2; ring.push([15 + 8.4 * Math.cos(a), 26 + 8.1 * Math.sin(a), -43.6]); }
  S.ring.linie = { punkte: ring, mitte: [15, 26, -43.6], richtung: [0, 0, -1], seite: 1 }; S.ring.punkt = [23, 26, -43.6];
  if (location.search.includes('linie')) {
    S.wz = 'linie'; S.ring.linie = null;
    const pk = []; for (let i = 0; i < 7; i++) { const a = -0.4 + i / 7 * Math.PI * 2; pk.push([15 + 8.6 * Math.cos(a), 26 + 8.3 * Math.sin(a), -42.6 + 1.6 * Math.sin(a + 0.5)]); }
    S.linie = { punkte: pk, nr: 1, seite: 0 };
  }
  zeichneWerkzeug(); panel();
  steuerung.target.set(10, 12, -30); kamera.position.set(95, -95, 5);
}
async function wiederaufnehmen() {
  let sid = null; try { sid = localStorage.getItem('werkstatt_sid'); } catch (e) {}
  panel();
  if (!sid) return;
  try {
    S.sid = sid; warten(true, 'Lade das letzte Projekt …');
    const st = await api(`${sid}/stand`); $('#dateiname').textContent = st.name || 'Projekt';
    await standUebernehmen(st); ansichtEinpassen();
  } catch (e) { S.sid = null; try { localStorage.removeItem('werkstatt_sid'); } catch (x) {} panel(); }
  finally { warten(false); }
}
window.werkstatt = { S, bildschirm, netze, treffer };   // für Tests
if (!API) demo(); else wiederaufnehmen();
