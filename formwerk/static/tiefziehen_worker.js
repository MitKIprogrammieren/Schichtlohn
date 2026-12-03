// Formwerk · Tiefziehen – Rechnen im Hintergrund (Manifold), damit die Oberfläche flüssig bleibt
import Module from '/vendor/manifold.js';
import opentype from '/vendor/opentype.min.js';
import { bauen, formen, dreiecke, formUmriss, kappenUmriss, FORMEN, KAPPEN } from '/js/tiefziehen_geo.js';

let M = null;
const SCHRIFTEN = { lobster: 'lobster.woff', pacifico: 'pacifico.woff', lilita: 'lilita.woff', christmas: 'christmas.woff', fredoka: 'fredoka.woff', standard: 'schrift.woff' };
const fonts = {};
async function bereit() {
  if (!M) { M = await Module(); M.setup(); }
  await Promise.all(Object.entries(SCHRIFTEN).filter(([k]) => !fonts[k]).map(async ([k, d]) => {
    try { fonts[k] = opentype.parse(await (await fetch('/vendor/' + d)).arrayBuffer()); } catch { }
  }));
}

self.onmessage = async (e) => {
  const a = e.data;
  try {
    await bereit();
    if (a.typ === 'vorschauen') {
      const formen = {}, kappen = {};
      for (const f of Object.keys(FORMEN)) formen[f] = formUmriss(M, f, 30);
      for (const k of Object.keys(KAPPEN)) kappen[k] = kappenUmriss(M, k);
      self.postMessage({ typ: 'vorschauen', formen, kappen });
      return;
    }
    if (a.schriften) for (const [k, buf] of Object.entries(a.schriften)) { try { fonts[k] = opentype.parse(buf); } catch { } }
    const r = bauen(M, a.S, fonts, null, { namen: a.namen, vorschau: a.vorschau, formen: a.formen, eigeneForm: a.eigeneForm });
    const transfer = [];
    const t = (m) => { if (!m || m.isEmpty()) return null; const x = dreiecke(m); transfer.push(x.buffer); return x; };
    const tiefe = a.S.wand?.tiefe ?? 16;
    const haelfte = (h, i) => ({
      name: h.name, seite: h.seite,
      teile: h.teile.map(tl => ({
        name: tl.name, rolle: tl.rolle, fil: tl.fil, gitter: tl.gitter, el: tl.el,
        pos: t(tl.m),
        geformt: a.geformt && i === 0 ? t(formen(tl.m, h.feld, tiefe)) : null,
      })),
    });
    self.postMessage({
      id: a.id, ok: true,
      vorne: r.vorne.map(haelfte), hinten: r.hinten.map(haelfte),
      extras: r.extras.map(x => ({ name: x.name, rolle: x.rolle, pos: t(x.m), zunge: x.zunge ? { x: x.zunge.x, y: x.zunge.y, nx: x.zunge.nx, ny: x.zunge.ny } : null })),
      pressformen: r.pressformen.map(x => ({ name: x.name, rolle: x.rolle, pos: t(x.m) })),
      masse: r.masse, symmetrisch: r.symmetrisch, warnungen: r.warnungen, cx: r.cx, topY: r.topY, botY: r.botY,
    }, transfer);
  } catch (err) {
    self.postMessage({ id: a.id, ok: false, fehler: String(err && err.message || err) });
  }
};
