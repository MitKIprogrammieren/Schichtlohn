// Formwerk · Tiefziehen – Rechnen im Hintergrund (Manifold), damit die Oberfläche flüssig bleibt
import Module from '/vendor/manifold.js';
import opentype from '/vendor/opentype.min.js';
import { bauen, formen, dreiecke, umriss, FORMEN } from '/js/tiefziehen_geo.js';

let M = null;
const schriften = {};
async function schrift(name, daten) {
  if (daten) return (schriften['eigen'] = opentype.parse(daten));
  if (name === 'eigen' && schriften.eigen) return schriften.eigen;
  if (!schriften[name]) {
    const datei = { lobster: 'lobster.woff', pacifico: 'pacifico.woff', standard: 'schrift.woff' }[name] || 'lobster.woff';
    schriften[name] = opentype.parse(await (await fetch('/vendor/' + datei)).arrayBuffer());
  }
  return schriften[name];
}

self.onmessage = async (e) => {
  if (e.data.typ === 'vorschauen') {
    if (!M) { M = await Module(); M.setup(); }
    const out = {};
    for (const f of Object.keys(FORMEN)) out[f] = umriss(M, { form: f, groesse: 30 }).toPolygons();
    self.postMessage({ typ: 'vorschauen', formen: out });
    return;
  }
  const { id, p, namen, hintenNamen, hinten, mitFormen, geformtAlle, schriftName, schriftDaten, eigene } = e.data;
  try {
    if (!M) { M = await Module(); M.setup(); }
    const font = await schrift(schriftName, schriftDaten);
    const r = bauen(M, p, font, namen, { hinten, hintenNamen, formen: mitFormen, eigene });
    const transfer = [];
    const t = (m) => { if (!m) return null; const a = dreiecke(m); transfer.push(a.buffer); return a; };
    const schale = (s, i) => {
      const o = { name: s.name, rand: t(s.rand), flaeche: t(s.flaeche), text: t(s.text) };
      if (geformtAlle || i === 0) o.geformt = { rand: t(formen(s.rand, r.feld, p.woelbung)), flaeche: t(formen(s.flaeche, r.feld, p.woelbung)), text: t(formen(s.text, r.feld, p.woelbung)) };
      return o;
    };
    const antwort = {
      id, ok: true,
      vorne: r.vorne.map(schale),
      hinten: r.hinten.map(schale),
      pressformen: r.pressformen.map(f => ({ name: f.name, matrize: t(f.matrize), stempel: t(f.stempel), hoehe: f.hoehe })),
      masse: r.masse, symmetrisch: r.symmetrisch, umriss: r.umrissPolys,
    };
    self.postMessage(antwort, transfer);
  } catch (err) {
    self.postMessage({ id, ok: false, fehler: String(err && err.message || err) });
  }
};
