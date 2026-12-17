// Selbsttest Backwerk: baut Lebkuchen in vielen Varianten und prüft Teig, Verzierungen und Öse.
// Aufruf: node tools/backwerk_test.mjs <backwerk/src/keks.js> <schrift.woff> <node_modules> [ausgabe.json]
import fs from 'fs';
import path from 'path';
import { pathToFileURL } from 'url';
const nm = process.argv[4], url = p => pathToFileURL(path.resolve(p)).href;
const Module = (await import(url(path.join(nm, 'manifold-3d', 'manifold.js')))).default;
const opentype = (await import(url(path.join(nm, 'opentype.js', 'dist', 'opentype.module.js')))).default;
const { makeKeks, meshDaten, OPTIONEN } = await import(url(process.argv[2]));
const w = await Module(); w.setup();
const font = opentype.parse(fs.readFileSync(process.argv[3]).buffer.slice(0));
const { baue } = makeKeks(w);
const fonts = { name: font, zahlen: font };
const varianten = [
  { name: 'Noel' },
  { name: 'Christmas', muetze: 'weihnacht', richtung: 'links', deko: 'fliege', gesicht: 'zwinkern', figur: 'klassisch', guss: 'wellen' },
  { name: 'CUSTOM', muetze: 'winter', deko: 'stechpalme', gesicht: 'staunen', knoepfe: 'flach', strick: 'zopf' },
  { name: 'Felix', muetze: 'keine', deko: 'schal', gesicht: 'froh', guss: 'perlen', oese: false },
  { name: 'Maja', deko: 'geschenk', guss: 'muscheln', krempe: 'wellen', bommel: 'rund', palette: 'fuenf' },
  { name: 'Oma', deko: 'herz', guss: 'buendchen', knoepfe: 'herzen', palette: 'eine' },
  { name: 'Opa', deko: 'schneeflocke', guss: 'keiner', krempe: 'flach', bommel: 'keiner', qualitaet: 'entwurf' },
];
let ok = true;
const dump = [];
for (const V of varianten) {
  const r = baue(V, fonts);
  const teig = r.teile.find(t => t.farbe === 'teig');
  const vol = teig ? teig.mesh.volume() : 0;
  const fehler = [];
  if (!teig || vol < 3000) fehler.push('Teig fehlt/zu klein ' + vol);
  if (Math.abs(r.hoehe - 110) > 14) fehler.push('Höhe ' + r.hoehe);
  if (V.palette !== 'eine' && r.teile.length < 3) fehler.push('zu wenig Farben ' + r.teile.length);
  for (const t of r.teile) if (t.mesh.status() !== 'NoError' || !meshDaten(t.mesh).idx.length) fehler.push('Netz kaputt ' + t.farbe);
  // Farben dürfen sich nicht überschneiden
  for (let i = 0; i < r.teile.length; i++) for (let j = i + 1; j < r.teile.length; j++) {
    const v = r.teile[i].mesh.intersect(r.teile[j].mesh).volume();
    if (v > 0.5) fehler.push(`Überschneidung ${r.teile[i].farbe}/${r.teile[j].farbe} ${v.toFixed(2)}`);
  }
  // Öse: Loch muss durchgehen
  if (V.oese !== false) {
    const bb = teig.mesh.boundingBox();
    const sp = w.Manifold.cylinder(20, 0.3, 0.3, 8).translate([0, 0, -5]);
    let gefunden = false;
    for (let y = bb.max[1] - 1; y > bb.max[1] - 10 && !gefunden; y -= 0.5) for (let x = -12; x <= 12 && !gefunden; x += 0.5)
      if (sp.translate([x, y, 0]).intersect(teig.mesh).volume() < 1e-6 && w.CrossSection.circle(6, 24).translate([x, y]).intersect(teig.mesh.slice(1)).area() > 20) gefunden = true;
    if (!gefunden) fehler.push('kein Loch für den Faden');
  }
  if (fehler.length) { ok = false; console.error(V.name, fehler); }
  if (process.argv[5]) dump.push({ name: V.name, teile: r.teile.map(t => ({ farbe: t.farbe, z: t.mesh.boundingBox().max[2], polys: t.mesh.project().toPolygons() })), farben: r.K.farben });
}
if (process.argv[5]) fs.writeFileSync(process.argv[5], JSON.stringify(dump));
console.log(ok);
