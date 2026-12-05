// Selbsttest Lichtwerk: baut zwei Lampen (stehend + Wand) und prüft Gehäuse, Leuchtschrift, Rückwand und Projektionen.
// Aufruf: node tools/lichtwerk_test.mjs <lichtwerk/src/lampe.js> <schrift.woff> <node_modules>
import fs from 'fs';
import path from 'path';
import { pathToFileURL } from 'url';
const nm = process.argv[4], url = p => pathToFileURL(path.resolve(p)).href;
const Module = (await import(url(path.join(nm, 'manifold-3d', 'manifold.js')))).default;
const opentype = (await import(url(path.join(nm, 'opentype.js', 'dist', 'opentype.module.js')))).default;
const { makeLampe, meshDaten } = await import(url(process.argv[2]));
const w = await Module(); w.setup();
const font = opentype.parse(fs.readFileSync(process.argv[3]).buffer.slice(0));
const { baue } = makeLampe(w);
let ok = true;
for (const montage of ['stehend', 'wand']) {
  const L = { name: 'MAJA', form: 'haus', breite: 110, hoehe: 125, tiefe: 60, dach: 35, ecken: 4, montage, fuellung: 'transparent',
    front: { typ: 'text', text: 'MAJA' }, flaechen: { 'Dach links': { typ: 'text', text: 'PAPA' }, 'Dach rechts': { typ: 'motiv', motiv: 'herz' } } };
  const r = baue(L, {}, { _standard: font }, {});
  const pruef = r.projektionen.length === 2 && r.licht && r.licht.volume() > 50 && r.gehaeuse.volume() > 10000 && r.rueck.volume() > 5000
    && r.warnungen.length === 0 && meshDaten(r.gehaeuse).idx.length > 0;
  // Strahlprobe: Mittelpunkt der Projektion → LED muss durch die geschnittene Wand frei sein (kein Gehäuse im Weg)
  let frei = true;
  for (const p of r.projektionen) {
    const cs = new w.CrossSection(p.polys, 'NonZero'), b = cs.bounds();
    const innen = cs.offset(-0.08 * Math.min(b.max[0] - b.min[0], b.max[1] - b.min[1]), 'Round').toPolygons();
    const [u, v] = innen.reduce((a, c) => c.length > a.length ? c : a)[0];
    const X = [0, 1, 2].map(i => p.F[i] + p.right[i] * u + p.up[i] * v);
    const d = X.map((x, i) => x - r.lampe[i]), len = Math.hypot(...d);
    const stab = w.Manifold.cylinder(len, 0.05, 0.05, 6);
    const z = [0, 0, 1], a = d.map(x => x / len), ax = [z[1] * a[2] - z[2] * a[1], z[2] * a[0] - z[0] * a[2], z[0] * a[1] - z[1] * a[0]];
    const ang = Math.acos(Math.max(-1, Math.min(1, a[2]))) * 180 / Math.PI, axl = Math.hypot(...ax);
    let s = axl > 1e-9 ? stab.rotate([0, 0, 0]) : stab;
    if (axl > 1e-9) { const k = ax.map(x => x / axl), c = Math.cos(ang * Math.PI / 180), sn = Math.sin(ang * Math.PI / 180), t = 1 - c;
      const R = [[t * k[0] * k[0] + c, t * k[0] * k[1] - sn * k[2], t * k[0] * k[2] + sn * k[1]], [t * k[0] * k[1] + sn * k[2], t * k[1] * k[1] + c, t * k[1] * k[2] - sn * k[0]], [t * k[0] * k[2] - sn * k[1], t * k[1] * k[2] + sn * k[0], t * k[2] * k[2] + c]];
      s = stab.transform([R[0][0], R[1][0], R[2][0], 0, R[0][1], R[1][1], R[2][1], 0, R[0][2], R[1][2], R[2][2], 0, 0, 0, 0, 1]); }
    s = s.translate(r.lampe);
    if (s.intersect(r.gehaeuse).volume() > 1e-4) frei = false;
  }
  if (!pruef || !frei) { ok = false; console.error(montage, { pruef, frei, warn: r.warnungen, proj: r.projektionen.length }); }
}
console.log(ok);
