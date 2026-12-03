// Formwerk · Tiefziehen – Oberfläche
import * as THREE from 'three';
import { OrbitControls } from '/vendor/OrbitControls.js';
import { SVGLoader } from '/vendor/SVGLoader.js';
import { FORMEN, VORGABEN } from '/js/tiefziehen_geo.js';

const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];

// ---------- Zustand ----------
const DRUCKER = [
  { id: 'h2c', name: 'Bambu Lab H2C', x: 325, y: 320 },
  { id: 'h2s', name: 'Bambu Lab H2S', x: 340, y: 320 },
  { id: 'a1m', name: 'Bambu Lab A1 mini', x: 180, y: 180 },
];
const PALETTE = ['#E8A33D', '#F2F2EE', '#C62D2D', '#2E7D32', '#1F5FAF', '#D4AF37', '#B8BCC2', '#222222', '#E91E8C', '#7A4A2A'];
const druckGespeichert = (() => { try { return JSON.parse(localStorage.getItem('fw_druck') || '{}'); } catch { return {}; } })();
const gespeichert = (() => { try { return JSON.parse(localStorage.getItem('fw_tiefziehen') || '{}'); } catch { return {}; } })();
const S = {
  p: { ...VORGABEN, ...(gespeichert.p || {}) },
  namen: gespeichert.namen ?? 'Willi',
  schrift: gespeichert.schrift && gespeichert.schrift !== 'eigen' ? gespeichert.schrift : 'lobster',
  farben: gespeichert.farben || { rand: '#C62D2D', flaeche: '#E8A33D', text: '#2E7D32' },
  hinten: !!gespeichert.hinten,
  hintenText: gespeichert.hintenText || 'gleich',
  hintenNamen: gespeichert.hintenNamen ?? 'Frohe Weihnachten',
  druckerId: gespeichert.druckerId || (DRUCKER.some(d => d.id === druckGespeichert.druckerId) ? druckGespeichert.druckerId : 'h2c'),
  modus: 'flach',
};
let eigeneForm = null; // Ringe aus SVG
let eigeneSchrift = null; // ArrayBuffer (wird einmal an den Rechner geschickt)
function speichern() {
  const { p, namen, schrift, farben, hinten, hintenText, hintenNamen, druckerId } = S;
  try { localStorage.setItem('fw_tiefziehen', JSON.stringify({ p, namen, schrift, farben, hinten, hintenText, hintenNamen, druckerId })); } catch { }
}
function toast(t, ms = 2600) { const e = $('#toast'); e.textContent = t; e.classList.add('an'); clearTimeout(toast.t); toast.t = setTimeout(() => e.classList.remove('an'), ms); }

// ---------- Thema (wie Druckvorbereitung) ----------
function thema() {
  const dunkel = druckGespeichert.thema ? druckGespeichert.thema === 'dunkel' : matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.classList.toggle('dunkel', dunkel);
  document.querySelector('meta[name=theme-color]').content = dunkel ? '#141517' : '#F4F5F6';
  if (szene) { szene.background = new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue('--cv').trim() || '#EDEFF1'); boden.material.color.set(dunkel ? '#2C2F34' : '#D9DCE0'); }
}
$('#thema').onclick = () => {
  druckGespeichert.thema = document.documentElement.classList.contains('dunkel') ? 'hell' : 'dunkel';
  try { const a = JSON.parse(localStorage.getItem('fw_druck') || '{}'); a.thema = druckGespeichert.thema; localStorage.setItem('fw_druck', JSON.stringify(a)); } catch { }
  thema();
};

// ---------- Rechner (Web Worker, wird ab und zu neu gestartet, um Speicher freizugeben) ----------
let worker = null, auftraege = 0, naechsteId = 1;
const offen = new Map();
let schriftGesendet = false;
function neuerWorker() {
  if (worker) worker.terminate();
  worker = new Worker('/js/tiefziehen_worker.js', { type: 'module' });
  auftraege = 0; schriftGesendet = false;
  worker.onmessage = (e) => {
    if (e.data.typ === 'vorschauen') return formVorschauen(e.data.formen);
    const f = offen.get(e.data.id); if (!f) return;
    offen.delete(e.data.id);
    e.data.ok ? f.ok(e.data) : f.nein(new Error(e.data.fehler));
  };
  worker.onerror = (e) => { for (const f of offen.values()) f.nein(new Error(e.message || 'Rechner abgestürzt')); offen.clear(); worker = null; };
}
function rechnen(auftrag) {
  if (!worker || (auftraege > 40 && offen.size === 0)) neuerWorker();
  auftraege++;
  const id = naechsteId++;
  const msg = { id, ...auftrag, schriftName: S.schrift };
  if (S.schrift === 'eigen' && eigeneSchrift && !schriftGesendet) { msg.schriftDaten = eigeneSchrift.slice(0); schriftGesendet = true; }
  if (eigeneForm) msg.eigene = eigeneForm;
  return new Promise((ok, nein) => { offen.set(id, { ok, nein }); worker.postMessage(msg); });
}
const namenListe = () => S.namen.split('\n').map(s => s.trim()).filter(Boolean);
function auftrag(alle, mitFormen) {
  const vn = namenListe();
  const namen = alle ? (vn.length ? vn : ['']) : [vn[0] || ''];
  let hintenNamen = null;
  if (S.hinten) {
    if (S.hintenText === 'gleich') hintenNamen = namen;
    else if (S.hintenText === 'ohne') hintenNamen = namen.map(() => '');
    else { const h = S.hintenNamen.split('\n').map(s => s.trim()); hintenNamen = namen.map((_, i) => h[i] ?? h[h.length - 1] ?? ''); }
  }
  return { p: S.p, namen, hinten: S.hinten, hintenNamen, mitFormen, geformtAlle: false };
}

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
const boden = new THREE.Mesh(new THREE.CircleGeometry(400, 64), new THREE.MeshBasicMaterial({ color: '#D9DCE0' }));
boden.position.z = -0.05; szene.add(boden);
const gruppe = new THREE.Group(); szene.add(gruppe);
thema();
function groesse() {
  const r = cv.parentElement.getBoundingClientRect();
  renderer.setSize(r.width, r.height, false);
  kamera.aspect = r.width / Math.max(1, r.height); kamera.updateProjectionMatrix();
}
new ResizeObserver(groesse).observe(cv.parentElement);
(function lauf() { requestAnimationFrame(lauf); steuerung.update(); renderer.render(szene, kamera); })();

function netz(pos, farbe) {
  if (!pos || !pos.length) return null;
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.computeVertexNormals();
  return new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: farbe, roughness: 0.55, metalness: 0.02, flatShading: false }));
}
function schaleGruppe(s, geformt) {
  const q = geformt ? s.geformt : s;
  const g = new THREE.Group();
  for (const [k, f] of [['rand', S.farben.rand], ['flaeche', S.farben.flaeche], ['text', S.farben.text]]) { const m = netz(q[k], f); if (m) g.add(m); }
  return g;
}
function leeren(o) { o.traverse(c => { if (c.geometry) c.geometry.dispose(); if (c.material) c.material.dispose(); }); o.clear(); }
let ersteAnsicht = true;
function zeigen(r) {
  leeren(gruppe);
  const reihe = [];
  const v = r.vorne[0], h = r.hinten[0];
  if (S.modus === 'flach' || S.modus === 'geformt') {
    const geformt = S.modus === 'geformt';
    reihe.push(schaleGruppe(v, geformt));
    if (h) reihe.push(schaleGruppe(h, geformt));
  } else if (S.modus === 'zusammen') {
    const a = schaleGruppe(v, true);
    if (h) { const b = schaleGruppe(h, true); b.rotation.y = Math.PI; a.add(b); }
    a.rotation.x = Math.PI / 2; // aufrecht hinstellen
    const box = new THREE.Box3().setFromObject(a);
    a.position.z = -box.min.z;
    reihe.push(a);
  } else {
    for (const f of r.pressformen) {
      const mat = netz(f.matrize, '#B8BCC2'), st = netz(f.stempel, '#9AA3AD');
      if (mat) reihe.push(mat); if (st) reihe.push(st);
    }
  }
  // nebeneinander legen
  let x = 0; const abst = 12;
  const breiten = reihe.map(o => { const b = new THREE.Box3().setFromObject(o); return b; });
  const gesamt = breiten.reduce((s, b) => s + (b.max.x - b.min.x), 0) + abst * (reihe.length - 1);
  x = -gesamt / 2;
  reihe.forEach((o, i) => { const b = breiten[i]; o.position.x += x - b.min.x; x += b.max.x - b.min.x + abst; gruppe.add(o); });
  if (ersteAnsicht) {
    ersteAnsicht = false;
    const b = new THREE.Box3().setFromObject(gruppe);
    const mitte = b.getCenter(new THREE.Vector3()), radius = b.getSize(new THREE.Vector3()).length() / 2;
    const richtung = (S.modus === 'zusammen' ? new THREE.Vector3(0.25, -1, 0.35) : new THREE.Vector3(0, -1, 1.15)).normalize();
    const dist = radius / Math.sin(THREE.MathUtils.degToRad(kamera.fov / 2)) * (kamera.aspect < 1 ? 1.25 / kamera.aspect * 0.8 : 1.05);
    steuerung.target.copy(mitte); kamera.position.copy(mitte).addScaledVector(richtung, dist);
  }
}

// ---------- Neu rechnen ----------
let letztes = null, laeuft = false, nochmal = false, warteT = null;
async function neu() {
  if (laeuft) { nochmal = true; return; }
  laeuft = true; nochmal = false;
  clearTimeout(warteT); warteT = setTimeout(() => $('#warte').classList.add('an'), 350);
  try {
    const r = await rechnen(auftrag(false, S.modus === 'formen'));
    letztes = r;
    zeigen(r);
    infos(r);
  } catch (e) {
    $('#pruef').textContent = e.message; $('#pruef').className = 'warn';
  } finally {
    clearTimeout(warteT); $('#warte').classList.remove('an');
    laeuft = false;
    if (nochmal) neu();
  }
}
let neuT = null;
function bald() { speichern(); clearTimeout(neuT); neuT = setTimeout(neu, 180); }

function slots() {
  const reihen = ['rand', 'flaeche', 'text'];
  const benutzt = [];
  for (const k of reihen) { if (k === 'flaeche' || k === 'rand' || k === 'text') if (!benutzt.includes(S.farben[k])) benutzt.push(S.farben[k]); }
  return Object.fromEntries(reihen.map(k => [k, benutzt.indexOf(S.farben[k]) + 1]));
}
function infos(r) {
  const [w, h, z] = r.masse;
  $('#mass').textContent = `Fertig ${Math.round(w)} × ${Math.round(h)} × ${Math.round(z * 10) / 10} mm`;
  const warn = [];
  if (S.p.dicke > 0.9) warn.push('dicke Schale lässt sich schwer formen');
  if (S.p.dicke < 0.5) warn.push('sehr dünn – kann beim Formen reißen');
  if (S.p.woelbung > Math.min(w, h) * 0.22) warn.push('starke Wölbung – vorsichtig erwärmen');
  if (S.p.muster === 'gitter' && S.p.gitterSteg < 1.0) warn.push('feines Gitter – Düse 0,4 mm reicht knapp');
  $('#pruef').textContent = warn.length ? '⚠ ' + warn[0] : '✓ Druckprüfung: alles gut';
  $('#pruef').className = warn.length ? 'warn' : 'ok';
  const n = Math.max(1, namenListe().length);
  const sl = slots();
  const anzF = r.symmetrisch || !S.hinten ? 1 : 2;
  $('#info').innerHTML = `<b>${n * (S.hinten ? 2 : 1)} Schale${n * (S.hinten ? 2 : 1) > 1 ? 'n' : ''}</b> · ${anzF * 2} Pressformen · Filament ${[...new Set(Object.values(sl))].length > 1 ? Object.entries(sl).map(([k, v]) => ({ rand: 'Rand', flaeche: 'Fläche', text: 'Text' })[k] + ' ' + v).join(', ') : '1'}`;
  farbenZeigen();
}

// ---------- Bedienelemente ----------
function formVorschauen(polys) {
  const box = $('#formen');
  box.innerHTML = Object.entries(FORMEN).map(([id, f]) => {
    const pp = polys[id] || [];
    const d = pp.map(r => 'M' + r.map(([x, y]) => `${(x + 18).toFixed(1)} ${(18 - y).toFixed(1)}`).join('L') + 'Z').join('');
    return `<button data-f="${id}" class="${!eigeneForm && S.p.form === id ? 'an' : ''}"><svg viewBox="0 0 36 36"><path fill-rule="evenodd" d="${d}"/></svg>${f.name}</button>`;
  }).join('');
  box.onclick = (e) => { const b = e.target.closest('button'); if (!b) return; eigeneForm = null; $('#svgWeg').hidden = true; S.p.form = b.dataset.f; $$('#formen button').forEach(x => x.classList.toggle('an', x === b)); bald(); };
}
neuerWorker();
worker.postMessage({ typ: 'vorschauen' });

const REGLER = { textHoehe: v => v > 0 ? v + ' mm' : 'Auto', abstand: v => v + ' %', dickerText: v => v.toFixed(1) + ' mm', gitterWeite: v => v + ' mm', gitterSteg: v => v.toFixed(1) + ' mm', groesse: v => v + ' mm', rand: v => v + ' mm', dicke: v => v.toFixed(1) + ' mm', woelbung: v => v + ' mm', kissen: v => v + ' %', oeseD: v => v + ' mm' };
for (const [k, fmt] of Object.entries(REGLER)) {
  const el = $('#' + k), o = $('#' + k + 'O');
  el.value = S.p[k]; o.textContent = fmt(+el.value);
  el.oninput = () => { S.p[k] = +el.value; o.textContent = fmt(+el.value); bald(); };
}
function seg(sel, wert, beiWahl) {
  const box = $(sel);
  const setzen = (v) => $$(sel + ' button').forEach(b => b.classList.toggle('an', b.dataset.v === v));
  setzen(wert);
  box.onclick = (e) => { const b = e.target.closest('button'); if (!b) return; if (beiWahl(b.dataset.v) !== false) setzen(b.dataset.v); };
}
seg('#muster', S.p.muster, v => { S.p.muster = v; $('#gitterBox').hidden = v !== 'gitter'; bald(); });
$('#gitterBox').hidden = S.p.muster !== 'gitter';
seg('#schrift', S.schrift, v => {
  if (v === 'eigen') { $('#schriftDatei').click(); return false; }
  S.schrift = v; bald();
});
$('#schriftDatei').onchange = async (e) => {
  const f = e.target.files[0]; if (!f) return;
  eigeneSchrift = await f.arrayBuffer(); schriftGesendet = false; S.schrift = 'eigen';
  $$('#schrift button').forEach(b => b.classList.toggle('an', b.dataset.v === 'eigen'));
  $('#schrift [data-v=eigen]').textContent = f.name.replace(/\.[^.]+$/, '').slice(0, 12);
  bald();
};
$('#namen').value = S.namen;
$('#namen').oninput = () => { S.namen = $('#namen').value; bald(); };
$('#hinten').checked = S.hinten; $('#hintenBox').hidden = !S.hinten;
$('#hinten').onchange = () => { S.hinten = $('#hinten').checked; $('#hintenBox').hidden = !S.hinten; bald(); };
seg('#hintenText', S.hintenText, v => { S.hintenText = v; $('#hintenNamenBox').hidden = v !== 'eigen'; bald(); });
$('#hintenNamenBox').hidden = S.hintenText !== 'eigen';
$('#hintenNamen').value = S.hintenNamen;
$('#hintenNamen').oninput = () => { S.hintenNamen = $('#hintenNamen').value; bald(); };
$('#oese').checked = S.p.oese; $('#oeseBox').hidden = !S.p.oese;
$('#oese').onchange = () => { S.p.oese = $('#oese').checked; $('#oeseBox').hidden = !S.p.oese; bald(); };
$('#modus').onclick = (e) => { const b = e.target.closest('button'); if (!b) return; S.modus = b.dataset.m; $$('#modus button').forEach(x => x.classList.toggle('an', x === b)); ersteAnsicht = true; neu(); };

function farbenZeigen() {
  const sl = slots();
  $('#farben').innerHTML = [['rand', 'Rand'], ['flaeche', 'Fläche'], ['text', 'Text']].map(([k, n]) =>
    `<div class="farbzeile"><span>${n}</span><div class="dots">${PALETTE.map(c => `<button data-k="${k}" data-c="${c}" style="background:${c}" class="${S.farben[k] === c ? 'an' : ''}" aria-label="${c}"></button>`).join('')}</div><span class="slot">Fil. ${sl[k]}</span></div>`).join('');
}
$('#farben').onclick = (e) => {
  const b = e.target.closest('button'); if (!b) return;
  S.farben[b.dataset.k] = b.dataset.c; speichern(); farbenZeigen();
  if (letztes) { zeigen(letztes); infos(letztes); }
};
farbenZeigen();

function druckerZeigen() {
  $('#drucker').innerHTML = DRUCKER.map(d => `<button class="chip ${d.id === S.druckerId ? 'an' : ''}" data-d="${d.id}">${d.name.replace('Bambu Lab ', '')}</button>`).join('');
}
$('#drucker').onclick = (e) => { const b = e.target.closest('button'); if (!b) return; S.druckerId = b.dataset.d; speichern(); druckerZeigen(); };
druckerZeigen();

// ---------- Eigene Form aus SVG ----------
$('#svgKnopf').onclick = () => $('#svgDatei').click();
$('#svgWeg').onclick = () => { eigeneForm = null; $('#svgWeg').hidden = true; $$('#formen button').forEach(x => x.classList.toggle('an', x.dataset.f === S.p.form)); bald(); };
$('#svgDatei').onchange = async (e) => {
  const f = e.target.files[0]; if (!f) return;
  try {
    const daten = new SVGLoader().parse(await f.text());
    const ringe = [];
    for (const pfad of daten.paths) {
      const stil = pfad.userData && pfad.userData.style;
      if (stil && stil.fill === 'none' && !(stil.stroke && stil.stroke !== 'none')) continue;
      for (const form of SVGLoader.createShapes(pfad)) {
        const { shape, holes } = form.extractPoints(16);
        for (const r of [shape, ...holes]) if (r.length > 2) ringe.push(r.map(p => [p.x, -p.y]));
      }
    }
    if (!ringe.length) throw new Error('Keine gefüllte Fläche in der SVG gefunden.');
    eigeneForm = ringe;
    $('#svgWeg').hidden = false;
    $$('#formen button').forEach(x => x.classList.remove('an'));
    toast('Eigene Form geladen');
    bald();
  } catch (err) { toast(err.message || 'SVG konnte nicht gelesen werden'); }
  e.target.value = '';
};

// ---------- Ausgabe ----------
function b64(f32) {
  const u = new Uint8Array(f32.buffer, f32.byteOffset, f32.byteLength);
  let s = '';
  for (let i = 0; i < u.length; i += 0x8000) s += String.fromCharCode.apply(null, u.subarray(i, i + 0x8000));
  return btoa(s);
}
// Ansicht → Druck: um Y um 180° drehen (Sichtseite aufs Bett): x → −x, z → t − z
function zumDruck(pos, t) {
  if (!pos) return null;
  const o = new Float32Array(pos.length);
  for (let i = 0; i < pos.length; i += 3) { o[i] = -pos[i]; o[i + 1] = pos[i + 1]; o[i + 2] = t - pos[i + 2]; }
  return o;
}
function mitteUnten(teile) {
  let lo = [Infinity, Infinity, Infinity], hi = [-Infinity, -Infinity, -Infinity];
  for (const t of teile) for (let i = 0; i < t.pos.length; i += 3) for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], t.pos[i + k]); hi[k] = Math.max(hi[k], t.pos[i + k]); }
  const c = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]];
  for (const t of teile) for (let i = 0; i < t.pos.length; i += 3) for (let k = 0; k < 3; k++) t.pos[i + k] -= c[k];
  return [hi[0] - lo[0], hi[1] - lo[1]];
}
// Regal-Packen auf Platten
function packen(objekte, bett, startPlatte) {
  const rand = 8, abst = 6, W = bett[0] - 2 * rand, H = bett[1] - 2 * rand;
  let platte = startPlatte, x = 0, y = 0, zeile = 0;
  const sortiert = objekte.slice().sort((a, b) => b.gr[1] - a.gr[1]);
  for (const o of sortiert) {
    const [w, h] = o.gr;
    if (x > 0 && x + w > W) { x = 0; y += zeile + abst; zeile = 0; }
    if (y > 0 && y + h > H) { platte++; x = 0; y = 0; zeile = 0; }
    o.plate = platte; o.x = rand + x + w / 2; o.y = bett[1] - (rand + y + h / 2);
    x += w + abst; zeile = Math.max(zeile, h);
  }
  return objekte.length ? Math.max(...objekte.map(o => o.plate)) + 1 : startPlatte;
}
async function ausgeben(was) {
  const knopf = { alles: '#export', schalen: '#nurSchalen', formen: '#nurFormen' }[was];
  const alt = $(knopf).textContent; $(knopf).disabled = true; $(knopf).textContent = 'Rechnet …';
  try {
    const r = await rechnen(auftrag(true, was !== 'schalen'));
    const dr = DRUCKER.find(d => d.id === S.druckerId) || DRUCKER[0];
    const bett = [dr.x, dr.y];
    const t = S.p.dicke, sl = slots();
    const schalen = [];
    if (was !== 'formen') {
      const mk = (s, seite) => {
        const teile = [['Rand', 'rand'], ['Fläche', 'flaeche'], ['Text', 'text']].filter(([, k]) => s[k]).map(([n, k]) => ({ name: n, ext: sl[k], pos: zumDruck(s[k], t) }));
        const gr = mitteUnten(teile);
        return { name: `${s.name || 'Schale'}${seite}`, teile, gr };
      };
      r.vorne.forEach(s => schalen.push(mk(s, S.hinten ? ' vorne' : '')));
      r.hinten.forEach(s => schalen.push(mk(s, ' hinten')));
    }
    const formen = [];
    if (was !== 'schalen') {
      for (const f of r.pressformen) {
        for (const [n, k] of [['Matrize', 'matrize'], ['Stempel', 'stempel']]) {
          const teile = [{ name: n, ext: 1, pos: f[k] }];
          const gr = mitteUnten(teile);
          formen.push({ name: `${n}${f.name ? ' ' + f.name : ''}`, teile, gr });
        }
      }
    }
    const zuGross = [...schalen, ...formen].find(o => o.gr[0] > bett[0] - 16 || o.gr[1] > bett[1] - 16);
    if (zuGross) throw new Error(`${zuGross.name} passt nicht auf das Druckbett des ${dr.name}.`);
    const naechste = packen(schalen, bett, 0);
    packen(formen, bett, schalen.length ? naechste : 0);
    const objekte = [...schalen, ...formen].map(o => ({ name: o.name, plate: o.plate, x: o.x, y: o.y, teile: o.teile.map(t => ({ name: t.name, ext: t.ext, pos: b64(t.pos) })) }));
    const titel = 'Tiefziehen ' + (namenListe()[0] || FORMEN[S.p.form]?.name || 'Form') + (was === 'schalen' ? ' Schalen' : was === 'formen' ? ' Pressformen' : '');
    const res = await fetch('/api/tiefziehen/export', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ drucker: dr.name, bett, titel, objekte }) });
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

neu();
