// Formwerk · Tiefziehen – Oberfläche
import * as THREE from 'three';
import { OrbitControls } from '/vendor/OrbitControls.js';
import { SVGLoader } from '/vendor/SVGLoader.js';
import { FORMEN, KAPPEN, MUSTER, VORGABEN, profil } from '/js/tiefziehen_geo.js';
import { VORLAGEN, NEU } from '/js/tiefziehen_vorlagen.js';

const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const tief = (o) => JSON.parse(JSON.stringify(o));

// ---------- Drucker & Schriften ----------
const DRUCKER = [
  { id: 'h2c', name: 'Bambu Lab H2C', x: 325, y: 320 },
  { id: 'h2s', name: 'Bambu Lab H2S', x: 340, y: 320 },
  { id: 'a1m', name: 'Bambu Lab A1 mini', x: 180, y: 180 },
];
const SCHRIFTEN = { lilita: 'Lilita One', lobster: 'Lobster', pacifico: 'Pacifico', christmas: 'Mountains of Christmas', fredoka: 'Fredoka', standard: 'Schlicht' };
const BELIEBTE_ICONS = ['ghost', 'halloween', 'spider', 'bat', 'skull', 'candy', 'heart', 'star', 'snowflake', 'pine-tree', 'gift', 'snowman', 'rabbit', 'egg-easter', 'paw', 'cat', 'crown', 'rocket', 'soccer', 'music', 'flower', 'horse', 'cake-variant', 'balloon', 'bell', 'candycane', 'teddy-bear', 'baby-bottle', 'ring', 'bow-tie', 'home', 'car'];

// ---------- Zustand ----------
const druckGespeichert = (() => { try { return JSON.parse(localStorage.getItem('fw_druck') || '{}'); } catch { return {}; } })();
function grundzustand() {
  return {
    ...tief(VORGABEN),
    vorlage: 'stern',
    vorne: [NEU.I('snowflake', { y: 12, groesse: 70 }), NEU.T('Merry\nChristmas', { y: -8, groesse: 70 })],
    hinten: [],
    viele: { an: false, liste: 'Maja\nFelix\nWilli' },
    filamente: ['#FF4D6D', '#1D1B24', '#FFFFFF', '#9AA5B1'],
    zu: { platte: 1, rand: 2, innenRand: true, mutter: 2, kappe: 1, formen: 4 },
    druckerId: DRUCKER.some(d => d.id === druckGespeichert.druckerId) ? druckGespeichert.druckerId : 'h2c',
  };
}
let S = (() => {
  try {
    const g = JSON.parse(localStorage.getItem('fw_tiefziehen2') || 'null');
    if (g && g.form && g.verschluss) { const b = grundzustand(); for (const k of Object.keys(b)) if (g[k] === undefined) g[k] = b[k]; return g; }
  } catch { }
  return grundzustand();
})();
if (!FORMEN[S.form.id]) S.form.id = 'stern';
if (S.formen.fase === undefined) S.formen.fase = 1;
if (S.form.art === 'datei') S.form.art = 'fertig';
let seite = 'vorne', offenesEl = 0, modus = 'flach';
let eigeneForm = null; // Ringe aus SVG/Bild (Form „Aus Datei“)
const eigeneSchriften = {}; // name → ArrayBuffer
const schriftNamen = {};
function speichern() { try { localStorage.setItem('fw_tiefziehen2', JSON.stringify(S)); } catch { } }
function toast(t, ms = 2600) { const e = $('#toast'); e.textContent = t; e.classList.add('an'); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove('an'), ms); }

// ---------- Rückgängig ----------
const verlauf = [JSON.stringify(S)]; let vPos = 0, vT = null;
function merken() {
  clearTimeout(vT);
  vT = setTimeout(() => {
    const j = JSON.stringify(S);
    if (j === verlauf[vPos]) return;
    verlauf.splice(vPos + 1); verlauf.push(j); if (verlauf.length > 60) verlauf.shift(); vPos = verlauf.length - 1; knoepfeVerlauf();
  }, 400);
}
function knoepfeVerlauf() { $('#zurueck').disabled = vPos <= 0; $('#vor').disabled = vPos >= verlauf.length - 1; }
$('#zurueck').onclick = () => { if (vPos > 0) { vPos--; S = JSON.parse(verlauf[vPos]); allesZeigen(); neu(); knoepfeVerlauf(); speichern(); } };
$('#vor').onclick = () => { if (vPos < verlauf.length - 1) { vPos++; S = JSON.parse(verlauf[vPos]); allesZeigen(); neu(); knoepfeVerlauf(); speichern(); } };

// ---------- Icons ----------
let ICONS = null, iconsP = null;
function iconsLaden() { return iconsP || (iconsP = fetch('/vendor/icons.json').then(r => r.json()).then(j => (ICONS = j))); }
const iconSvg = (d) => `<svg viewBox="0 0 24 24"><path d="${d}"/></svg>`;

// ---------- 3D-Ansicht ----------
const cv = $('#cv');
const renderer = new THREE.WebGLRenderer({ canvas: cv, antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
const szene = new THREE.Scene();
const kamera = new THREE.PerspectiveCamera(35, 1, 1, 5000);
kamera.up.set(0, 0, 1);
kamera.position.set(0, -190, 150);
const steuerung = new OrbitControls(kamera, cv);
steuerung.enableDamping = true;
szene.add(new THREE.HemisphereLight(0xffffff, 0x8a8f96, 2.1));
const licht = new THREE.DirectionalLight(0xffffff, 1.5); licht.position.set(-80, -120, 220); szene.add(licht);
const licht2 = new THREE.DirectionalLight(0xffffff, 0.5); licht2.position.set(120, 80, 60); szene.add(licht2);
const boden = new THREE.Mesh(new THREE.CircleGeometry(600, 64), new THREE.MeshBasicMaterial({ color: '#D9DCE0' }));
boden.position.z = -0.05; szene.add(boden);
const gruppe = new THREE.Group(); szene.add(gruppe);
function groesseAnpassen() {
  const r = cv.parentElement.getBoundingClientRect();
  renderer.setSize(r.width, r.height, false);
  kamera.aspect = r.width / Math.max(1, r.height); kamera.updateProjectionMatrix();
}
new ResizeObserver(groesseAnpassen).observe(cv.parentElement);
(function lauf() { requestAnimationFrame(lauf); steuerung.update(); renderer.render(szene, kamera); })();

// ---------- Thema ----------
function thema() {
  const dunkel = druckGespeichert.thema ? druckGespeichert.thema === 'dunkel' : matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.classList.toggle('dunkel', dunkel);
  document.querySelector('meta[name=theme-color]').content = dunkel ? '#141517' : '#F4F5F6';
  szene.background = new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue('--cv').trim() || '#EDEFF1');
  boden.material.color.set(dunkel ? '#2C2F34' : '#D9DCE0');
}
thema();
$('#thema').onclick = () => {
  druckGespeichert.thema = document.documentElement.classList.contains('dunkel') ? 'hell' : 'dunkel';
  try { const a = JSON.parse(localStorage.getItem('fw_druck') || '{}'); a.thema = druckGespeichert.thema; localStorage.setItem('fw_druck', JSON.stringify(a)); } catch { }
  thema();
};

// ---------- Rechner (Web Worker) ----------
let worker = null, auftraege = 0, naechsteId = 1;
const offen = new Map();
let gesendeteSchriften = new Set();
function neuerWorker() {
  if (worker) worker.terminate();
  worker = new Worker('/js/tiefziehen_worker.js', { type: 'module' });
  auftraege = 0; gesendeteSchriften = new Set();
  worker.onmessage = (e) => {
    if (e.data.typ === 'vorschauen') { formKacheln(e.data.formen); kappenKacheln(e.data.kappen); return; }
    const f = offen.get(e.data.id); if (!f) return;
    offen.delete(e.data.id);
    e.data.ok ? f.ok(e.data) : f.nein(new Error(e.data.fehler));
  };
  worker.onerror = (e) => { for (const f of offen.values()) f.nein(new Error(e.message || 'Rechner abgestürzt')); offen.clear(); worker = null; };
}
const namenListe = () => S.viele.liste.split('\n').map(s => s.trim()).filter(Boolean);
async function rechnen({ alle = false, vorschau = true, formen = false, geformt = false } = {}) {
  const brauchtIcons = [...S.vorne, ...S.hinten].some(e => e.typ === 'icon');
  if (brauchtIcons) await iconsLaden();
  if (!worker || (auftraege > 30 && offen.size === 0)) neuerWorker();
  auftraege++;
  const mitPfad = (l) => l.map(e => e.typ === 'icon' ? { ...e, pfad: ICONS && ICONS[e.icon] } : e);
  const St = { ...S, vorne: mitPfad(S.vorne), hinten: mitPfad(S.hinten) };
  const schriften = {};
  for (const [k, buf] of Object.entries(eigeneSchriften)) if (!gesendeteSchriften.has(k)) { schriften[k] = buf.slice(0); gesendeteSchriften.add(k); }
  const id = naechsteId++;
  let namen = null;
  if (S.viele.an && namenListe().length) namen = alle ? namenListe() : [namenListe()[0]];
  return new Promise((ok, nein) => {
    offen.set(id, { ok, nein });
    worker.postMessage({ id, S: St, namen, vorschau, formen, geformt, eigeneForm: S.form.art === 'datei' ? eigeneForm : null, schriften });
  });
}

const farbeFil = (n) => S.filamente[(n || 1) - 1] || S.filamente[0] || '#cccccc';
function filFuer(rolle, fil) {
  switch (rolle) {
    case 'platte': return S.zu.platte;
    case 'rand': return S.zu.rand;
    case 'randInnen': return S.zu.innenRand ? S.zu.platte : S.zu.rand;
    case 'design': return Math.min(fil || 2, S.filamente.length);
    case 'mutter': case 'clip': return S.zu.mutter;
    case 'kappe': return S.zu.kappe;
    case 'formen': return S.zu.formen;
  }
  return 1;
}
function netz(pos, farbe) {
  if (!pos || !pos.length) return null;
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.computeVertexNormals();
  return new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: farbe, roughness: 0.55, metalness: 0.02 }));
}
function haelfteGruppe(h, geformt) {
  const g = new THREE.Group();
  for (const t of h.teile) { const m = netz(geformt && t.geformt ? t.geformt : t.pos, farbeFil(filFuer(t.rolle, t.fil))); if (m) g.add(m); }
  return g;
}
function leeren(o) { o.traverse(c => { if (c.geometry) c.geometry.dispose(); if (c.material) c.material.dispose(); }); o.clear(); }
function reihe(objs, abst = 12, y = 0) {
  const boxen = objs.map(o => new THREE.Box3().setFromObject(o));
  const gesamt = boxen.reduce((s, b) => s + (b.max.x - b.min.x), 0) + abst * (objs.length - 1);
  let x = -gesamt / 2;
  objs.forEach((o, i) => { const b = boxen[i]; o.position.x += x - b.min.x; o.position.y += y - (b.min.y + b.max.y) / 2; x += b.max.x - b.min.x + abst; gruppe.add(o); });
}
let kameraNeu = true;
let letztes = null;
function extrasGruppe(r) {
  const out = [];
  const mutter = r.extras.find(x => x.rolle === 'mutter'), kappe = r.extras.find(x => x.rolle === 'kappe');
  if (mutter) { const g = new THREE.Group(); const a = netz(mutter.pos, farbeFil(S.zu.mutter)); if (a) g.add(a); const b = kappe && netz(kappe.pos, farbeFil(S.zu.kappe)); if (b) g.add(b); out.push(g); }
  for (const c of r.extras.filter(x => x.rolle === 'clip')) { const m = netz(c.pos, farbeFil(S.zu.mutter)); if (m) out.push(m); }
  return out;
}
function zeigen(r) {
  leeren(gruppe);
  const v = r.vorne[0], h = r.hinten[0];
  if (modus === 'flach' || modus === 'geformt') {
    const g = modus === 'geformt';
    reihe([haelfteGruppe(v, g), haelfteGruppe(h, g), ...extrasGruppe(r)]);
  } else if (modus === 'zusammen') {
    const a = new THREE.Group();
    a.add(haelfteGruppe(v, true));
    const b = haelfteGruppe(h, true); b.rotation.y = Math.PI; a.add(b);
    const mutter = r.extras.find(x => x.rolle === 'mutter'), kappe = r.extras.find(x => x.rolle === 'kappe');
    if (mutter) {
      const g = new THREE.Group();
      const m1 = netz(mutter.pos, farbeFil(S.zu.mutter)); if (m1) g.add(m1);
      const m2 = kappe && netz(kappe.pos, farbeFil(S.zu.kappe)); if (m2) g.add(m2);
      g.rotation.x = -Math.PI / 2; g.position.set(r.cx, r.topY + 0.8, 0); a.add(g);
    }
    for (const c of r.extras.filter(x => x.rolle === 'clip' && x.zunge)) {
      const z = c.zunge, m = netz(c.pos, farbeFil(S.zu.mutter)); if (!m) continue;
      const tiefeAussen = 3.2 + 0.4 + 1.1;
      const X = new THREE.Vector3(0, 0, 1), Y = new THREE.Vector3(-z.nx, -z.ny, 0), Z = new THREE.Vector3(z.ny, -z.nx, 0);
      const mat = new THREE.Matrix4().makeBasis(X, Y, Z);
      const o = new THREE.Vector3(z.x + z.nx * tiefeAussen, z.y + z.ny * tiefeAussen, 0).addScaledVector(Z, -2.2);
      mat.setPosition(o); m.applyMatrix4(mat); a.add(m);
    }
    a.rotation.x = Math.PI / 2;
    const box = new THREE.Box3().setFromObject(a);
    a.position.z = -box.min.z;
    gruppe.add(a);
  } else {
    const formen = r.pressformen.map(f => netz(f.pos, farbeFil(S.zu.formen))).filter(Boolean);
    reihe(formen, 14, 0);
    const b = new THREE.Box3().setFromObject(gruppe);
    const flach = [haelfteGruppe(v, false), haelfteGruppe(h, false), ...extrasGruppe(r)];
    const boxen = flach.map(o => new THREE.Box3().setFromObject(o));
    const gesamt = boxen.reduce((s, bb) => s + (bb.max.x - bb.min.x), 0) + 12 * (flach.length - 1);
    let x = -gesamt / 2;
    flach.forEach((o, i) => { const bb = boxen[i]; o.position.x += x - bb.min.x; o.position.y += (b.isEmpty() ? 0 : b.max.y + 14) - bb.min.y; x += bb.max.x - bb.min.x + 12; gruppe.add(o); });
  }
  if (kameraNeu) { kameraNeu = false; kameraSetzen(modus === 'zusammen' ? 'vorne' : 'schraeg'); }
}
function kameraSetzen(art) {
  const b = new THREE.Box3().setFromObject(gruppe);
  if (b.isEmpty()) return;
  const mitte = b.getCenter(new THREE.Vector3()), radius = b.getSize(new THREE.Vector3()).length() / 2;
  const richtung = (art === 'oben' ? new THREE.Vector3(0, -0.001, 1) : art === 'vorne' ? new THREE.Vector3(0.25, -1, 0.35) : new THREE.Vector3(0, -1, 1.15)).normalize();
  const dist = radius / Math.sin(THREE.MathUtils.degToRad(kamera.fov / 2)) * (kamera.aspect < 1 ? 1.0 / kamera.aspect * 0.85 : 1.02);
  steuerung.target.copy(mitte); kamera.position.copy(mitte).addScaledVector(richtung, dist);
}
$('#vAnsicht').onclick = () => kameraSetzen(modus === 'zusammen' ? 'vorne' : 'schraeg');
$('#vOben').onclick = () => kameraSetzen('oben');
$('#vVorne').onclick = () => kameraSetzen('vorne');

// ---------- Neu rechnen ----------
let laeuft = false, nochmal = false, warteT = null;
async function neu() {
  if (laeuft) { nochmal = true; return; }
  laeuft = true; nochmal = false;
  clearTimeout(warteT); warteT = setTimeout(() => $('#warte').classList.add('an'), 400);
  try {
    const r = await rechnen({ formen: modus === 'formen', geformt: modus === 'geformt' || modus === 'zusammen' });
    letztes = r; zeigen(r); infos(r);
  } catch (e) {
    $('#pruef').textContent = e.message; $('#pruef').className = 'warn';
  } finally {
    clearTimeout(warteT); $('#warte').classList.remove('an');
    laeuft = false;
    if (nochmal) neu();
  }
}
let neuT = null;
function bald(ms = 220) { speichern(); merken(); werteZeigen(); clearTimeout(neuT); neuT = setTimeout(neu, ms); }

function infos(r) {
  const [w, h, z] = r.masse;
  $('#mass').textContent = `Fertig ${Math.round(w)} × ${Math.round(h)} × ${Math.round(z)} mm`;
  $('#pruef').textContent = r.warnungen.length ? '⚠ ' + r.warnungen[0] : '✓ Druckprüfung: alles gut';
  $('#pruef').className = r.warnungen.length ? 'warn' : 'ok';
  const n = S.viele.an ? Math.max(1, namenListe().length) : 1;
  const formenN = S.formen.an ? ((r.symmetrisch || !S.formen.eigene) ? 2 : 4) : 0;
  $('#info').innerHTML = `<b>${n} Anhänger</b> · ${n * 2} Schalen${S.verschluss.art === 'schraube' ? ` · ${n} Mutter` : ''}${formenN ? ` · ${formenN} Pressformen` : ''} · ${benutzteFilamente().length} Filamente`;
}
function benutzteFilamente() {
  const s = new Set([S.zu.platte, S.zu.rand, S.zu.innenRand ? S.zu.platte : S.zu.rand, ...[...S.vorne, ...S.hinten].map(e => e.fil || 2)]);
  if (S.verschluss.art === 'schraube') { s.add(S.zu.mutter); s.add(S.zu.kappe); } else if (S.verschluss.art === 'clips') s.add(S.zu.mutter);
  return [...s].filter(x => x <= S.filamente.length);
}

// ---------- Regler ----------
const R = (pfad, min, max, step, fmt) => ({ pfad, min, max, step, fmt });
const mm = (d = 1) => (v) => v.toFixed(d).replace('.', ',') + ' mm';
const pz = (v) => Math.round(v) + ' %';
const REGLER = {
  groesse: R('form.groesse', 40, 160, 1, mm(0)), breite: R('form.breite', 30, 160, 1, mm(0)), hoeheF: R('form.hoehe', 30, 160, 1, mm(0)),
  randUmDesign: R('form.randUmDesign', 1, 15, 0.5, mm()), ecken: R('form.ecken', 0, 10, 0.5, mm()),
  schraubeL: R('verschluss.schraubeL', 3.5, 10, 0.5, mm()), schraubeD: R('verschluss.schraubeD', 6, 14, 0.5, mm()), steigung: R('verschluss.steigung', 1, 3, 0.25, mm(2)),
  magnetD: R('verschluss.magnetD', 3, 12, 0.5, mm()), magnetH: R('verschluss.magnetH', 1, 4, 0.5, mm()), magnetN: R('verschluss.magnetN', 2, 8, 1, (v) => String(v)),
  mutterSpiel: R('verschluss.mutterSpiel', 0.05, 0.5, 0.05, mm(2)), clipSpiel: R('verschluss.clipSpiel', 0.05, 0.4, 0.05, mm(2)),
  dichte: R('platte.dichte', 10, 60, 1, pz), dicke: R('platte.dicke', 0.4, 1.6, 0.1, mm()), designDicke: R('platte.designDicke', 0.2, 2, 0.1, mm()), designDichte: R('platte.designDichte', 10, 90, 1, pz),
  randBreite: R('platte.randBreite', 1, 4, 0.1, mm()), randHoehe: R('platte.randHoehe', 1.5, 8, 0.5, mm()),
  tiefe: R('wand.tiefe', 3, 30, 0.5, mm()), rundung: R('wand.rundung', 3, 40, 0.5, mm()), steil: R('wand.steil', 0, 100, 1, pz), sanft: R('wand.sanft', 0, 100, 1, pz),
  fWand: R('formen.wand', 3, 12, 0.5, mm()), fBoden: R('formen.boden', 0.6, 4, 0.1, mm()), fSockel: R('formen.sockel', 1.5, 8, 0.5, mm()), fPlatte: R('formen.plattenSpiel', 0, 0.5, 0.05, mm(2)), fRand: R('formen.randSpiel', 0.05, 0.6, 0.05, mm(2)), fFase: R('formen.fase', 0, 3, 0.25, mm(2)),
};
const holen = (p) => p.split('.').reduce((o, k) => o[k], S);
const setzen = (p, v) => { const k = p.split('.'); const l = k.pop(); k.reduce((o, x) => o[x], S)[l] = v; };
for (const [id, r] of Object.entries(REGLER)) {
  const el = $('#' + id); if (!el) continue;
  Object.assign(el, { min: r.min, max: r.max, step: r.step });
  el.oninput = () => { setzen(r.pfad, +el.value); $('#' + id + 'O').textContent = r.fmt(+el.value); if (['tiefe', 'rundung', 'steil', 'sanft'].includes(id)) profilZeigen(); bald(); };
}
const SCHALTER = { getrennt: 'form.getrennt', einpassen: 'form.einpassen', seitenClips: 'verschluss.seitenClips', designGitter: 'platte.designGitter', formenAn: 'formen.an', formenEigene: 'formen.eigene', formenAngleichen: 'formen.angleichen', vieleAn: 'viele.an' };
for (const [id, p] of Object.entries(SCHALTER)) $('#' + id).onchange = () => { setzen(p, $('#' + id).checked); sichtbarkeit(); bald(); };
function seg(sel, holenF, setzenF) {
  $(sel).onclick = (e) => { const b = e.target.closest('button'); if (!b) return; if (setzenF(b.dataset.v) === false) return; $$(sel + ' button').forEach(x => x.classList.toggle('an', x === b)); };
  return () => $$(sel + ' button').forEach(x => x.classList.toggle('an', x.dataset.v === holenF()));
}
const segForm = seg('#formArt', () => S.form.art, (v) => { if (v === 'datei' && !eigeneForm) { $('#formDateiInput').click(); return false; } S.form.art = v; sichtbarkeit(); bald(); });
const segV = seg('#vArt', () => S.verschluss.art, (v) => { S.verschluss.art = v; sichtbarkeit(); bald(); });
$('#wandForm').onchange = () => { S.wand.form = $('#wandForm').value; profilZeigen(); bald(); };
$('#vieleListe').oninput = () => { S.viele.liste = $('#vieleListe').value; bald(400); };

function sichtbarkeit() {
  const a = S.verschluss.art;
  $('#vSchraube').hidden = a !== 'schraube';
  $('#vMagnete').hidden = a !== 'magnete';
  $('#mutterSpielBox').hidden = a !== 'schraube';
  $('#clipBox').hidden = a === 'magnete';
  $('#seitenClips').closest('.schalter').hidden = a !== 'schraube';
  $('#vText').textContent = { schraube: 'Jede Hälfte hat eine halbe Schraube; die Mutter hält sie zusammen. Unten schiebt sich ein kleiner Clip über die Zungen und hält beide Ränder.', clips: 'Unten und an den Seiten halten Clips die beiden Ränder zusammen. Oben sitzt eine Öse zum Aufhängen.', magnete: 'Runde Magnete in Taschen am Rand halten die Hälften zusammen. Oben sitzt eine Öse.' }[a];
  $('#getrenntBox').hidden = !S.form.getrennt || S.form.art === 'design';
  $('#groesse').closest('.regler').hidden = S.form.getrennt || S.form.art === 'design';
  $('#getrennt').closest('.schalter').hidden = S.form.art === 'design';
  $('#randDesignBox').hidden = S.form.art !== 'design';
  $('#formFertig').hidden = S.form.art !== 'fertig';
  $('#formDatei').hidden = S.form.art !== 'datei';
  $('#einpassen').closest('.schalter').hidden = S.form.art === 'design';
  $('#designDichteBox').hidden = !S.platte.designGitter;
}

function werteZeigen() {
  $('#w1').textContent = VORLAGEN.find(v => v.id === S.vorlage)?.name || 'Eigene';
  $('#w2').textContent = (S.form.art === 'design' ? 'Um das Design' : S.form.art === 'datei' ? 'Aus Datei' : FORMEN[S.form.id]?.name) + (S.form.art === 'design' ? '' : ' · ' + (S.form.getrennt ? `${S.form.breite}×${S.form.hoehe}` : S.form.groesse) + ' mm');
  $('#w3').textContent = { schraube: 'Schraube & Mutter', clips: 'Clips', magnete: 'Magnete' }[S.verschluss.art];
  $('#w4').textContent = (MUSTER[S.platte.muster]?.name || '') + (S.platte.muster !== 'massiv' ? ' · ' + S.platte.dichte + ' %' : '');
  $('#w5').textContent = `${String(S.wand.tiefe).replace('.', ',')} mm · ${($('#wandForm').selectedOptions[0]?.textContent || '').split(' ')[0]}`;
  $('#w6').textContent = S.formen.an ? 'An' : 'Aus';
  $('#w7').innerHTML = S.filamente.map(c => `<span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:${c};border:1px solid rgba(0,0,0,.2);margin-left:3px;vertical-align:-1px"></span>`).join('');
  $('#w8').textContent = (DRUCKER.find(d => d.id === S.druckerId) || DRUCKER[0]).name.replace('Bambu Lab ', '');
  $('#vieleInfo').textContent = S.viele.an ? namenListe().length + ' Namen' : 'aus';
}

function reglerZeigen() {
  for (const [id, r] of Object.entries(REGLER)) { const el = $('#' + id); if (!el) continue; el.value = holen(r.pfad); $('#' + id + 'O').textContent = r.fmt(+el.value); }
  for (const [id, p] of Object.entries(SCHALTER)) $('#' + id).checked = !!holen(p);
  segForm(); segV();
  $('#wandForm').value = S.wand.form;
  $('#vieleListe').value = S.viele.liste;
}

// ---------- Kacheln: Formen, Kappen, Muster, Vorlagen ----------
let formPolys = null;
const polySvg = (pp, box = 36, farbe = '') => {
  if (!pp || !pp.length) return '';
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const r of pp) for (const [x, y] of r) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
  const s = (box - 4) / Math.max(x1 - x0, y1 - y0), ox = (box - (x1 - x0) * s) / 2, oy = (box - (y1 - y0) * s) / 2;
  const d = pp.map(r => 'M' + r.map(([x, y]) => `${(ox + (x - x0) * s).toFixed(1)} ${(oy + (y1 - y) * s).toFixed(1)}`).join('L') + 'Z').join('');
  return `<svg viewBox="0 0 ${box} ${box}"><path fill-rule="evenodd" d="${d}"${farbe ? ` style="fill:${farbe};stroke:rgba(0,0,0,.25);stroke-width:.6"` : ''}/></svg>`;
};
function formKacheln(polys) {
  formPolys = polys;
  const gruppen = {};
  for (const [id, f] of Object.entries(FORMEN)) (gruppen[f.gruppe] ||= []).push(id);
  $('#formFertig').innerHTML = Object.entries(gruppen).map(([g, ids]) => `<details class="gruppe" ${ids.includes(S.form.id) ? 'open' : ''}><summary>${g} <span>${ids.length}</span></summary><div><div class="kacheln">${ids.map(id => `<button data-f="${id}" class="${S.form.id === id ? 'an' : ''}">${polySvg(polys[id])}${FORMEN[id].name}</button>`).join('')}</div></div></details>`).join('');
  vorlagenKacheln();
}
$('#formFertig').onclick = (e) => { const b = e.target.closest('button[data-f]'); if (!b) return; S.form.id = b.dataset.f; S.form.art = 'fertig'; segForm(); $$('#formFertig button[data-f]').forEach(x => x.classList.toggle('an', x === b)); bald(); };
let kappenPolys = null;
function kappenKacheln(polys) {
  kappenPolys = polys;
  $('#kappen').innerHTML = Object.entries(KAPPEN).map(([id, n]) => `<button data-k="${id}" class="${S.verschluss.kappe === id ? 'an' : ''}">${polySvg(polys[id])}${n}</button>`).join('');
}
$('#kappen').onclick = (e) => { const b = e.target.closest('button'); if (!b) return; S.verschluss.kappe = b.dataset.k; $$('#kappen button').forEach(x => x.classList.toggle('an', x === b)); bald(); };
const MUSTER_SVG = {
  gyroid: '<path d="M3 9c3-4 6 4 9 0s6-4 9 0M3 15c3-4 6 4 9 0s6-4 9 0" fill="none" stroke="currentColor" stroke-width="1.8"/>',
  waben: '<path d="M8 4l4 2.3v4.6L8 13.2 4 10.9V6.3zM16 4l4 2.3v4.6l-4 2.3-4-2.3V6.3zM12 11l4 2.3v4.6L12 20.2l-4-2.3v-4.6z" fill="none" stroke="currentColor" stroke-width="1.6"/>',
  raster: '<path d="M4 4l16 16M20 4L4 20M4 12l8-8M12 20l8-8M4 12l8 8M12 4l8 8" fill="none" stroke="currentColor" stroke-width="1.6"/>',
  dreiecke: '<path d="M12 4l9 16H3z M7.5 12h9M12 20l4.5-8M12 20l-4.5-8" fill="none" stroke="currentColor" stroke-width="1.6"/>',
  kubisch: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9zM12 12l8-4.5M12 12v9M12 12L4 7.5" fill="none" stroke="currentColor" stroke-width="1.6"/>',
  waben3d: '<path d="M4 6h5l3 6-3 6H4M20 6h-5l-3 6 3 6h5" fill="none" stroke="currentColor" stroke-width="1.6"/>',
  massiv: '<rect x="4" y="4" width="16" height="16" rx="3" fill="currentColor"/>',
};
$('#muster').innerHTML = Object.entries(MUSTER).map(([id, m]) => `<button data-m="${id}"><svg viewBox="0 0 24 24" style="color:var(--tx)">${MUSTER_SVG[id]}</svg>${m.name}</button>`).join('');
$('#muster').onclick = (e) => { const b = e.target.closest('button'); if (!b) return; S.platte.muster = b.dataset.m; musterZeigen(); bald(); };
function musterZeigen() { $$('#muster button').forEach(x => x.classList.toggle('an', x.dataset.m === S.platte.muster)); }

function vorlagenKacheln() {
  const gruppen = {};
  for (const v of VORLAGEN) (gruppen[v.gruppe] ||= []).push(v);
  $('#vorlagen').innerHTML = Object.entries(gruppen).map(([g, l]) => `<details class="gruppe" ${l.some(v => v.id === S.vorlage) ? 'open' : ''}><summary>${g} <span>${l.length}</span></summary><div><div class="kacheln drei">${l.map(v => `<button data-v="${v.id}" class="${S.vorlage === v.id ? 'an' : ''}">${formPolys ? polySvg(formPolys[v.form], 36, v.farbe) : ''}${esc(v.name)}</button>`).join('')}</div></div></details>`).join('') +
    `<button class="btn voll" id="leer" style="margin-top:4px">Leer anfangen</button>`;
  $('#leer').onclick = () => { S.vorlage = ''; S.vorne = [NEU.T('Name', { schrift: 'lobster' })]; S.hinten = []; offenesEl = 0; allesZeigen(); bald(); };
}
$('#vorlagen').addEventListener('click', (e) => {
  const b = e.target.closest('button[data-v]'); if (!b) return;
  const v = VORLAGEN.find(x => x.id === b.dataset.v); if (!v) return;
  S.vorlage = v.id; S.form.art = 'fertig'; S.form.id = v.form;
  S.vorne = tief(v.vorne); S.hinten = tief(v.hinten || []);
  S.filamente[S.zu.platte - 1] = v.farbe;
  if (v.namenListe) S.viele = { an: true, liste: v.namenListe };
  else S.viele.an = false;
  seite = 'vorne'; offenesEl = 0; kameraNeu = true;
  allesZeigen(); bald(50);
  toast(`Vorlage „${v.name}“ geladen`);
});

// ---------- Design-Elemente ----------
const liste = () => S[seite];
function seiteZeigen() {
  $$('#seite button').forEach(b => { b.classList.toggle('an', b.dataset.v === seite); b.textContent = (b.dataset.v === 'vorne' ? 'Vorne' : 'Hinten') + ` (${S[b.dataset.v].length})`; });
}
$('#seite').onclick = (e) => { const b = e.target.closest('button'); if (!b) return; seite = b.dataset.v; offenesEl = 0; seiteZeigen(); elementeZeigen(); };
$('#addText').onclick = () => { liste().push(NEU.T(seite === 'vorne' ? 'Name' : 'Frohe\nWeihnachten', { schrift: 'lobster', y: liste().length ? -14 : 0 })); offenesEl = liste().length - 1; seiteZeigen(); elementeZeigen(); bald(); };
$('#addIcon').onclick = async () => { await iconsLaden(); liste().push(NEU.I('star', { y: liste().length ? 14 : 0 })); offenesEl = liste().length - 1; seiteZeigen(); elementeZeigen(); bald(); };
let bildZiel = 'neu';
$('#addBild').onclick = () => { bildZiel = 'neu'; $('#bildDatei').click(); };

function filDots(aktiv, attr) {
  return `<div class="dots">${S.filamente.map((c, i) => `<button ${attr}="${i + 1}" class="${aktiv === i + 1 ? 'an' : ''}" style="background:${c}" aria-label="Filament ${i + 1}"><span>${i + 1}</span></button>`).join('')}</div>`;
}
const fmtE = (v, e) => (Number.isInteger(+v) ? String(+v) : (+v).toFixed(1)).replace('.', ',') + (e ? ' ' + e : '');
const eregler = (k, label, min, max, step, v, einheit) => `<div class="regler"><span>${label}</span><input type="range" data-k="${k}" data-e="${einheit}" min="${min}" max="${max}" step="${step}" value="${v}"><output>${fmtE(v, einheit)}</output></div>`;
function elementHtml(e, i) {
  const offenE = i === offenesEl;
  const titel = e.typ === 'text' ? esc(String(e.text).replace(/\n/g, ' ')) : e.typ === 'icon' ? esc(e.icon) : 'Bild';
  let inhalt = '';
  if (offenE) {
    if (e.typ === 'text') {
      inhalt += `<div class="feld" style="margin-top:10px"><span>Text${seite === 'vorne' && S.viele.an && S.vorne.findIndex(x => x.typ === 'text') === i ? ' · wird durch „Viele Namen“ ersetzt' : ''}</span><textarea class="eing" data-k="text" rows="2">${esc(e.text)}</textarea></div>
      <div class="feld"><span style="display:flex;justify-content:space-between">Schrift <a href="#" data-a="schriftHoch" style="color:var(--gr-t);text-transform:none">+ Schrift hochladen</a></span><select data-k="schrift">${Object.entries({ ...SCHRIFTEN, ...schriftNamen }).map(([k, n]) => `<option value="${k}" ${e.schrift === k ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></div>
      ${eregler('abstand', 'Abstand zwischen Buchstaben', -10, 40, 1, e.abstand ?? 0, '%')}
      ${eregler('dicker', 'Dickere Buchstaben', 0, 1, 0.1, e.dicker ?? 0, 'mm')}
      <label class="schalter"><span class="gr"><b>Fett</b></span><input type="checkbox" data-k="fett" ${e.fett ? 'checked' : ''}></label>`;
    } else if (e.typ === 'icon') {
      inhalt += `<div class="feld" style="margin-top:10px"><span>Icon · ${esc(e.icon)}</span><input class="eing" data-a="iconSuche" placeholder="Icons suchen (auf Englisch), z. B. ghost, cat, star …"></div><div class="iconraster" data-raster="${i}"></div>`;
    } else {
      inhalt += `<div class="knopfreihe" style="margin-top:10px"><button class="btn" data-a="bildNeu">Anderes Bild wählen</button></div>${e.bildArt === 'raster' ? eregler('schwelle', 'Schwelle', 10, 245, 1, e.schwelle ?? 128, '') : ''}`;
    }
    inhalt += `<div class="unter">Filament</div>${filDots(e.fil || 2, 'data-fil')}
      <div class="unter" style="margin-top:20px">Aussehen</div>
      <div class="seg" data-seg="aussehen"><button data-v="massiv" class="${e.aussehen !== 'gitter' ? 'an' : ''}">Massiv</button><button data-v="gitter" class="${e.aussehen === 'gitter' ? 'an' : ''}">Gitter</button></div>
      <div class="unter">Platzierung</div>
      ${eregler('x', 'Links ↔ rechts', -60, 60, 0.5, e.x ?? 0, 'mm')}
      ${eregler('y', 'Unten ↔ oben', -60, 60, 0.5, e.y ?? 0, 'mm')}
      ${eregler('dreh', 'Drehen', -180, 180, 1, e.dreh ?? 0, '°')}
      ${eregler('groesse', 'Größe', 20, 300, 1, e.groesse ?? 100, '%')}
      <div class="knopfreihe"><button class="btn" data-a="zentrieren">Zentrieren</button><button class="btn" data-a="gerade">Gerade stellen</button><button class="btn" data-a="original">Originalgröße</button></div>
      ${eregler('hoehe', 'Höhe über der Platte', 0, 3, 0.1, e.hoehe ?? 0, 'mm')}`;
  }
  return `<div class="element ${offenE ? 'an' : ''}" data-i="${i}"><div class="ek" data-a="auf"><span class="typ">${e.typ === 'text' ? 'TEXT' : e.typ === 'icon' ? 'ICON' : 'BILD'}</span><span class="tt">${titel}</span><button data-a="hoch" aria-label="nach oben">▲</button><button data-a="runter" aria-label="nach unten">▼</button><button data-a="weg" aria-label="entfernen">✕</button></div>${offenE ? `<div class="eb">${inhalt}</div>` : ''}</div>`;
}
function elementeZeigen() {
  const l = liste();
  $('#elemente').innerHTML = l.length ? l.map(elementHtml).join('') : `<div class="leer klein">Noch nichts auf der ${seite === 'vorne' ? 'Vorderseite' : 'Rückseite'} – füge Text, ein Icon oder ein Bild hinzu.</div>`;
  const raster = $('#elemente .iconraster');
  if (raster) iconRaster(raster, '');
}
async function iconRaster(box, such) {
  await iconsLaden();
  const i = +box.dataset.raster, e = liste()[i];
  let namen;
  if (!such) namen = BELIEBTE_ICONS.filter(n => ICONS[n]);
  else { const q = such.toLowerCase().trim(); namen = Object.keys(ICONS).filter(n => n.includes(q)).sort((a, b) => (a.startsWith(q) ? 0 : 1) - (b.startsWith(q) ? 0 : 1) || a.length - b.length).slice(0, 64); }
  box.innerHTML = namen.length ? namen.map(n => `<button data-icon="${n}" class="${e && e.icon === n ? 'an' : ''}" title="${n}">${iconSvg(ICONS[n])}</button>`).join('') : '<div class="klein" style="grid-column:1/-1">Nichts gefunden.</div>';
}
$('#elemente').addEventListener('input', (ev) => {
  const t = ev.target, box = t.closest('.element'); if (!box) return;
  const i = +box.dataset.i, e = liste()[i];
  if (t.dataset.a === 'iconSuche') { clearTimeout(iconRaster.t); iconRaster.t = setTimeout(() => iconRaster(box.querySelector('.iconraster'), t.value), 150); return; }
  const k = t.dataset.k; if (!k) return;
  if (t.type === 'range') { e[k] = +t.value; t.nextElementSibling.textContent = fmtE(t.value, t.dataset.e); if (k === 'schwelle') bildNeuBerechnen(e); }
  else if (t.type === 'checkbox') e[k] = t.checked;
  else e[k] = t.value;
  if (k === 'text') box.querySelector('.tt').textContent = t.value.replace(/\n/g, ' ');
  bald();
});
$('#elemente').addEventListener('change', (ev) => { const t = ev.target; if (t.tagName === 'SELECT') { const box = t.closest('.element'); liste()[+box.dataset.i][t.dataset.k] = t.value; bald(); } });
$('#elemente').addEventListener('click', (ev) => {
  const t = ev.target, box = t.closest('.element'); if (!box) return;
  const i = +box.dataset.i, l = liste(), e = l[i];
  if (t.closest('[data-icon]')) { e.icon = t.closest('[data-icon]').dataset.icon; box.querySelectorAll('[data-icon]').forEach(x => x.classList.toggle('an', x.dataset.icon === e.icon)); box.querySelector('.tt').textContent = e.icon; bald(); return; }
  if (t.closest('[data-fil]')) { e.fil = +t.closest('[data-fil]').dataset.fil; box.querySelectorAll('[data-fil]').forEach(x => x.classList.toggle('an', +x.dataset.fil === e.fil)); bald(); return; }
  if (t.closest('[data-seg]')) { const b = t.closest('button'); if (!b) return; e.aussehen = b.dataset.v; t.closest('[data-seg]').querySelectorAll('button').forEach(x => x.classList.toggle('an', x === b)); bald(); return; }
  const aEl = t.closest('[data-a]'); if (!aEl) return;
  const a = aEl.dataset.a;
  if (a === 'iconSuche') return;
  if (a === 'auf') { if (t.closest('button')) return; offenesEl = offenesEl === i ? -1 : i; elementeZeigen(); return; }
  ev.preventDefault();
  if (a === 'hoch') { if (i === 0) return; [l[i - 1], l[i]] = [l[i], l[i - 1]]; offenesEl = i - 1; }
  else if (a === 'runter') { if (i >= l.length - 1) return; [l[i + 1], l[i]] = [l[i], l[i + 1]]; offenesEl = i + 1; }
  else if (a === 'weg') { l.splice(i, 1); offenesEl = -1; }
  else if (a === 'zentrieren') { e.x = 0; e.y = 0; }
  else if (a === 'gerade') e.dreh = 0;
  else if (a === 'original') e.groesse = 100;
  else if (a === 'schriftHoch') { schriftZiel = e; $('#schriftDatei').click(); return; }
  else if (a === 'bildNeu') { bildZiel = i; $('#bildDatei').click(); return; }
  else return;
  seiteZeigen(); elementeZeigen(); bald();
});
let schriftZiel = null;
$('#schriftDatei').onchange = async (ev) => {
  const f = ev.target.files[0]; if (!f) return;
  const key = 'eigen-' + f.name.replace(/\W+/g, '').slice(0, 20);
  eigeneSchriften[key] = await f.arrayBuffer(); schriftNamen[key] = f.name.replace(/\.[^.]+$/, '');
  if (schriftZiel) schriftZiel.schrift = key;
  ev.target.value = ''; elementeZeigen(); bald();
  toast('Schrift geladen (nur für diese Sitzung)');
};

// ---------- Bilder: SVG oder Rasterbild → Umriss ----------
async function bildRinge(datei, schwelle = 128) {
  if (/svg/i.test(datei.type) || /\.svg$/i.test(datei.name)) {
    const daten = new SVGLoader().parse(await datei.text());
    const ringe = [];
    for (const pfad of daten.paths) {
      const stil = pfad.userData && pfad.userData.style;
      if (stil && stil.fill === 'none') continue;
      for (const form of SVGLoader.createShapes(pfad)) {
        const { shape, holes } = form.extractPoints(16);
        for (const r of [shape, ...holes]) if (r.length > 2) ringe.push(r.map(p => [p.x, -p.y]));
      }
    }
    if (!ringe.length) throw new Error('Keine gefüllte Fläche in der SVG gefunden.');
    return { ringe, art: 'svg' };
  }
  const url = URL.createObjectURL(datei);
  const img = await new Promise((ok, nein) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => nein(new Error('Bild konnte nicht gelesen werden')); i.src = url; });
  return { ...rasterUmriss(img, schwelle), art: 'raster', img };
}
// Binärbild → Ringe (Pixelkanten zwischen innen/außen verketten, dann glätten)
function rasterUmriss(img, schwelle) {
  const N = 220, s = N / Math.max(img.width, img.height);
  const w = Math.max(2, Math.round(img.width * s)), h = Math.max(2, Math.round(img.height * s));
  const c = document.createElement('canvas'); c.width = w + 2; c.height = h + 2;
  const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, w + 2, h + 2); g.drawImage(img, 1, 1, w, h);
  const d = g.getImageData(0, 0, w + 2, h + 2).data;
  const W = w + 2, H = h + 2;
  const innen = (x, y) => { if (x < 0 || y < 0 || x >= W || y >= H) return false; const k = (y * W + x) * 4; const a = d[k + 3] / 255; const l = (0.299 * d[k] + 0.587 * d[k + 1] + 0.114 * d[k + 2]) * a + 255 * (1 - a); return l < schwelle; };
  const kanten = new Map();
  const add = (x1, y1, x2, y2) => { kanten.set(x1 + ',' + y1, [x2, y2]); };
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    if (!innen(x, y)) continue;
    if (!innen(x, y - 1)) add(x, y, x + 1, y);
    if (!innen(x + 1, y)) add(x + 1, y, x + 1, y + 1);
    if (!innen(x, y + 1)) add(x + 1, y + 1, x, y + 1);
    if (!innen(x - 1, y)) add(x, y + 1, x, y);
  }
  const ringe = [];
  while (kanten.size) {
    const [start] = kanten.keys(); let k = start; const r = [];
    for (let n = 0; n < 200000; n++) { const nxt = kanten.get(k); if (!nxt) break; kanten.delete(k); const [x, y] = k.split(',').map(Number); r.push([x, -y]); k = nxt[0] + ',' + nxt[1]; if (k === start) break; }
    if (r.length > 8) ringe.push(glaetten(r));
  }
  if (!ringe.length) throw new Error('Im Bild wurde keine Form gefunden – Schwelle ändern.');
  return { ringe };
}
function glaetten(r) {
  let p = r;
  for (let k = 0; k < 2; k++) { const q = []; for (let i = 0; i < p.length; i++) { const a = p[i], b = p[(i + 1) % p.length]; q.push([a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25], [a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75]); } p = q; }
  const out = [p[0]];
  for (let i = 1; i < p.length; i++) { const a = out[out.length - 1]; if (Math.hypot(p[i][0] - a[0], p[i][1] - a[1]) > 0.6) out.push(p[i]); }
  return out;
}
const bildCache = new WeakMap();
function bildNeuBerechnen(e) {
  const img = bildCache.get(e); if (!img) return;
  try { e.ringe = rasterUmriss(img, e.schwelle ?? 128).ringe; } catch (err) { toast(err.message); }
}
$('#bildDatei').onchange = async (ev) => {
  const f = ev.target.files[0]; if (!f) return;
  try {
    const b = await bildRinge(f);
    let e;
    if (bildZiel === 'neu') { e = { typ: 'bild', fil: 2, aussehen: 'massiv', x: 0, y: 0, dreh: 0, groesse: 100, hoehe: 0 }; liste().push(e); offenesEl = liste().length - 1; }
    else e = liste()[bildZiel];
    e.ringe = b.ringe; e.bildArt = b.art; e.schwelle = 128;
    if (b.img) bildCache.set(e, b.img);
    seiteZeigen(); elementeZeigen(); bald();
  } catch (err) { toast(err.message || 'Bild konnte nicht gelesen werden'); }
  ev.target.value = '';
};
$('#formDateiKnopf').onclick = () => $('#formDateiInput').click();
$('#formDateiInput').onchange = async (ev) => {
  const f = ev.target.files[0]; if (!f) return;
  try { const b = await bildRinge(f); eigeneForm = b.ringe; S.form.art = 'datei'; segForm(); sichtbarkeit(); $('#formDateiInfo').textContent = `${f.name} geladen.`; bald(); }
  catch (err) { toast(err.message); }
  ev.target.value = '';
};

// ---------- Wandprofil-Grafik ----------
function profilZeigen() {
  const p = profil(S.wand), W = 300, H = 120, T = S.wand.tiefe, B = S.wand.rundung;
  const pts = []; for (let i = 0; i <= 60; i++) { const u = i / 60; pts.push([(10 + u * (W - 20)).toFixed(1), (22 + p(u) * (H - 40)).toFixed(1)]); }
  $('#profil').innerHTML = `<path d="M10 22 L${pts.map(q => q.join(' ')).join(' L')} L${W - 10} ${H} L10 ${H}Z" fill="var(--ln)"/><path d="M${pts.map(q => q.join(' ')).join(' L')}" fill="none" stroke="var(--tx)" stroke-width="2.5"/><line x1="10" y1="22" x2="${W - 10}" y2="22" stroke="var(--mu2)" stroke-dasharray="5 4"/><text x="${W - 12}" y="16" text-anchor="end" font-size="11" fill="var(--mu)">${String(B).replace('.', ',')} mm breit</text><text x="${W - 12}" y="${H - 6}" text-anchor="end" font-size="11" fill="var(--mu)">${String(T).replace('.', ',')} mm tief</text>`;
}

// ---------- Filamente ----------
function paletteZeigen() {
  $('#palette').innerHTML = S.filamente.map((c, i) => `<div class="slot"><input type="color" value="${c}" data-slot="${i}"><span>${i + 1}${S.filamente.length > 1 ? ` <a href="#" data-weg="${i}" style="color:var(--mu)">✕</a>` : ''}</span></div>`).join('') + (S.filamente.length < 8 ? '<button class="plus" id="filPlus" aria-label="Filament hinzufügen">+</button>' : '');
  const zeile = (k, n) => `<div class="zuord"><b>${n}</b>${filDots(S.zu[k], 'data-zu="' + k + '" data-n')}</div>`;
  $('#zuordnung').innerHTML = zeile('platte', 'Gitter (Platte)') + zeile('rand', 'Rand') +
    `<label class="schalter"><span class="gr"><b>Innere Randhälfte in der Plattenfarbe</b><div class="klein">Der Rand wird in eigener Farbe auf die Platte gedruckt.</div></span><input type="checkbox" id="innenRand" ${S.zu.innenRand ? 'checked' : ''}></label>` +
    zeile('mutter', 'Mutter und Clip') + zeile('kappe', 'Kappen-Details') + zeile('formen', 'Formen');
  $('#innenRand').onchange = () => { S.zu.innenRand = $('#innenRand').checked; neuFarben(); };
}
$('#palette').addEventListener('input', (e) => { const t = e.target; if (t.dataset.slot === undefined) return; S.filamente[+t.dataset.slot] = t.value; neuFarben(false); });
$('#palette').addEventListener('change', () => { paletteZeigen(); elementeZeigen(); werteZeigen(); merken(); });
$('#palette').addEventListener('click', (e) => {
  if (e.target.id === 'filPlus') { S.filamente.push('#2E7D32'); paletteZeigen(); elementeZeigen(); neuFarben(); return; }
  const w = e.target.dataset.weg; if (w === undefined) return; e.preventDefault();
  const i = +w; S.filamente.splice(i, 1);
  const fix = (n) => n === i + 1 ? 1 : n > i + 1 ? n - 1 : n;
  for (const k of ['platte', 'rand', 'mutter', 'kappe', 'formen']) S.zu[k] = fix(S.zu[k]);
  for (const el of [...S.vorne, ...S.hinten]) el.fil = fix(el.fil || 2);
  paletteZeigen(); elementeZeigen(); neuFarben();
});
$('#zuordnung').addEventListener('click', (e) => { const b = e.target.closest('[data-zu]'); if (!b) return; S.zu[b.dataset.zu] = +b.dataset.n; paletteZeigen(); neuFarben(); });
function neuFarben(merk = true) { speichern(); if (merk) merken(); werteZeigen(); if (letztes) { zeigen(letztes); infos(letztes); } }

function druckerZeigen() { $('#drucker').innerHTML = DRUCKER.map(d => `<button class="chip ${d.id === S.druckerId ? 'an' : ''}" data-d="${d.id}">${d.name.replace('Bambu Lab ', '')}</button>`).join(''); }
$('#drucker').onclick = (e) => { const b = e.target.closest('button'); if (!b) return; S.druckerId = b.dataset.d; speichern(); druckerZeigen(); werteZeigen(); };

$('#modus').onclick = (e) => { const b = e.target.closest('button'); if (!b) return; modus = b.dataset.m; $$('#modus button').forEach(x => x.classList.toggle('an', x === b)); kameraNeu = true; neu(); };

function allesZeigen() {
  reglerZeigen(); sichtbarkeit(); seiteZeigen(); elementeZeigen(); musterZeigen(); paletteZeigen(); druckerZeigen(); profilZeigen(); werteZeigen();
  if (formPolys) formKacheln(formPolys);
  if (kappenPolys) kappenKacheln(kappenPolys);
}

// ---------- Ausgabe ----------
function b64(f32) {
  const u = new Uint8Array(f32.buffer, f32.byteOffset, f32.byteLength);
  let s = '';
  for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000));
  return btoa(s);
}
function mitteUnten(teile) {
  let lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (const t of teile) for (let i = 0; i < t.pos.length; i += 3) for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], t.pos[i + k]); hi[k] = Math.max(hi[k], t.pos[i + k]); }
  const c = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]];
  for (const t of teile) for (let i = 0; i < t.pos.length; i += 3) for (let k = 0; k < 3; k++) t.pos[i + k] -= c[k];
  return [hi[0] - lo[0], hi[1] - lo[1]];
}
function packen(objekte, bett, start, jeEigene = false) {
  const rand = 8, abst = 6, W = bett[0] - 2 * rand, H = bett[1] - 2 * rand;
  let platte = start, x = 0, y = 0, zeile = 0, erste = true;
  for (const o of objekte.slice().sort((a, b) => b.gr[1] - a.gr[1])) {
    const [w, h] = o.gr;
    if (jeEigene) { if (!erste) platte++; o.plate = platte; o.x = bett[0] / 2; o.y = bett[1] / 2; erste = false; continue; }
    if (x > 0 && x + w > W) { x = 0; y += zeile + abst; zeile = 0; }
    if (y > 0 && y + h > H) { platte++; x = 0; y = 0; zeile = 0; }
    o.plate = platte; o.x = rand + x + w / 2; o.y = bett[1] - (rand + y + h / 2);
    x += w + abst; zeile = Math.max(zeile, h);
  }
  return objekte.length ? Math.max(...objekte.map(o => o.plate)) + 1 : start;
}
async function ausgeben(was) {
  const knopf = { alles: '#export', schalen: '#nurSchalen', formen: '#nurFormen' }[was];
  const alt = $(knopf).textContent; $(knopf).disabled = true; $(knopf).textContent = 'Rechnet …';
  try {
    const mitFormen = was === 'formen' || (was === 'alles' && S.formen.an);
    const r = await rechnen({ alle: true, vorschau: false, formen: mitFormen });
    const dr = DRUCKER.find(d => d.id === S.druckerId) || DRUCKER[0];
    const bett = [dr.x, dr.y];
    const gitter = S.platte.muster !== 'massiv';
    const objEinst = gitter ? {
      top_shell_layers: '0', bottom_shell_layers: '0', wall_loops: '3', sparse_infill_pattern: MUSTER[S.platte.muster].slicer,
      sparse_infill_density: S.platte.dichte + '%', skeleton_infill_density: S.platte.dichte + '%', skin_infill_density: S.platte.dichte + '%',
      infill_wall_overlap: '45%', sparse_infill_anchor: '1000', sparse_infill_anchor_max: '1000', layer_height: '0.2', infill_combination: '0', wall_generator: 'arachne',
    } : { layer_height: '0.2', wall_generator: 'arachne' };
    const voll = { sparse_infill_density: '100%', top_shell_layers: '4', bottom_shell_layers: '3' };
    const schalen = [], kleinteile = [], formen = [];
    if (was !== 'formen') {
      const mk = (h, nr) => {
        const teile = h.teile.filter(t => t.pos).map(t => ({
          name: t.name, ext: filFuer(t.rolle, t.fil), pos: t.pos,
          einst: t.rolle === 'design' ? (t.gitter ? { sparse_infill_density: S.platte.designDichte + '%', top_shell_layers: '0', bottom_shell_layers: '0' } : voll) : (t.rolle === 'rand' || t.rolle === 'randInnen') ? voll : {},
        }));
        const gr = mitteUnten(teile);
        const titel = h.name || ('Anhänger ' + (nr + 1));
        return { name: `${titel} ${h.seite === 'vorne' ? 'vorne' : 'hinten'}`, teile, gr, einst: objEinst };
      };
      r.vorne.forEach((h, i) => { schalen.push(mk(h, i)); schalen.push(mk(r.hinten[i] || r.hinten[0], i)); });
      const n = r.vorne.length;
      const mut = r.extras.find(x => x.rolle === 'mutter'), kap = r.extras.find(x => x.rolle === 'kappe');
      for (let i = 0; i < n; i++) {
        if (mut) {
          const teile = [{ name: 'Mutter', ext: S.zu.mutter, pos: mut.pos.slice(), einst: {} }];
          if (kap) teile.push({ name: 'Kappe', ext: S.zu.kappe, pos: kap.pos.slice(), einst: {} });
          kleinteile.push({ name: 'Mutter ' + (i + 1), teile, gr: mitteUnten(teile), einst: { brim_type: 'outer_only', brim_object_gap: '0.2', top_shell_layers: '4', bottom_shell_layers: '3', wall_generator: 'arachne' } });
        }
        for (const c of r.extras.filter(x => x.rolle === 'clip')) {
          const teile = [{ name: c.name, ext: S.zu.mutter, pos: c.pos.slice(), einst: {} }];
          kleinteile.push({ name: c.name + ' · ' + (i + 1), teile, gr: mitteUnten(teile), einst: { brim_type: 'outer_only', brim_object_gap: '0.2', wall_generator: 'arachne' } });
        }
      }
    }
    if (mitFormen) for (const f of r.pressformen) {
      const teile = [{ name: f.name, ext: S.zu.formen, pos: f.pos, einst: {} }];
      formen.push({ name: f.name, teile, gr: mitteUnten(teile), einst: { layer_height: '0.28', top_shell_layers: '5', bottom_shell_layers: '3', wall_loops: '3', sparse_infill_density: '10%', skeleton_infill_density: '10%', skin_infill_density: '10%', wall_generator: 'arachne' } });
    }
    const zuGross = [...schalen, ...kleinteile, ...formen].find(o => o.gr[0] > bett[0] - 16 || o.gr[1] > bett[1] - 16);
    if (zuGross) throw new Error(`${zuGross.name} passt nicht auf das Druckbett des ${dr.name}.`);
    const plattenNamen = [];
    const p = packen(schalen, bett, 0); for (let i = 0; i < p; i++) plattenNamen.push('Schalen');
    const p2 = packen(kleinteile, bett, p); for (let i = p; i < p2; i++) plattenNamen.push(S.verschluss.art === 'schraube' ? 'Mutter & Clip' : 'Clips');
    packen(formen, bett, p2, true); formen.forEach(f => { plattenNamen[f.plate] = f.name; });
    const objekte = [...schalen, ...kleinteile, ...formen].map(o => ({ name: o.name, plate: o.plate, x: o.x, y: o.y, einst: o.einst, teile: o.teile.map(t => ({ name: t.name, ext: t.ext, einst: t.einst, pos: b64(t.pos) })) }));
    const basis = (VORLAGEN.find(v => v.id === S.vorlage)?.name || FORMEN[S.form.id]?.name || 'Anhaenger');
    const titel = 'Tiefziehen ' + basis + (was === 'schalen' ? ' Schalen' : was === 'formen' ? ' Formen' : '');
    const res = await fetch('/api/tiefziehen/export', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ drucker_id: dr.id, drucker: dr.name, bett, titel, filamente: S.filamente, platten_namen: plattenNamen, objekte }) });
    if (!res.ok) { let m = 'Ausgabe fehlgeschlagen'; try { m = (await res.json()).error || m; } catch { } throw new Error(m); }
    const blob = await res.blob();
    const name = (res.headers.get('content-disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'tiefziehen.3mf';
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    toast('3MF gespeichert');
  } catch (e) { toast(e.message || 'Fehler bei der Ausgabe', 4000); }
  finally { $(knopf).disabled = false; $(knopf).textContent = alt; }
}
$('#export').onclick = () => ausgeben('alles');
$('#nurSchalen').onclick = () => ausgeben('schalen');
$('#nurFormen').onclick = () => ausgeben('formen');

// ---------- Start ----------
neuerWorker();
worker.postMessage({ typ: 'vorschauen' });
allesZeigen();
knoepfeVerlauf();
$('#s3').open = true;
neu();
