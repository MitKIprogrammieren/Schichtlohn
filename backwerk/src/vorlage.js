// Backwerk – Vorlage: eine fertige, bemalte Bambu-3MF (z. B. aus dem MakerWorld-Customizer) einlesen und darin
// Name und Jahr austauschen. Die Form selbst bleibt unverändert. Die Vorlage wird nie ins Repo gelegt, sie liegt
// nur auf dem NUC (/daten/vorlage.3mf).

export function makeVorlage(wasm) {
  const { Manifold, CrossSection: C, Mesh } = wasm;
  const leer = cs => !cs || cs.isEmpty() || cs.area() < 1e-4;

  // Bambu-Bemalung: Fach n → Code ('4' = 1, '8' = 2, '0C' = 3, '1C' = 4, '2C' = 5 …)
  const codeZuFach = c => { if (!c) return 0; const v = parseInt(c, 16); return c.length > 1 && (v & 0xF) === 0xC ? (v >> 4) + 3 : v >> 2; };
  const fachZuCode = n => n < 3 ? (n << 2).toString(16).toUpperCase() : (((n - 3) << 4) | 0xC).toString(16).toUpperCase().padStart(2, '0');

  // ---------- 3MF lesen ----------
  function lies(zipDaten, unzipSync, strFromU8) {
    const z = unzipSync(zipDaten);
    const namen = Object.keys(z);
    const modelle = namen.filter(n => /\.model$/i.test(n)).map(n => strFromU8(z[n]));
    const mitNetz = modelle.filter(m => /<triangle /.test(m)).sort((a, b) => b.length - a.length);
    if (!mitNetz.length) throw new Error('keine Form in der 3MF gefunden');
    const t = mitNetz[0];
    const V = [], T = [], P = [];
    for (const m of t.matchAll(/<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"/g)) V.push(+m[1], +m[2], +m[3]);
    for (const m of t.matchAll(/<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"([^>]*)>/g)) {
      T.push(+m[1], +m[2], +m[3]);
      const p = /paint_color="([0-9A-Fa-f]+)"/.exec(m[4]);
      P.push(p ? p[1].toUpperCase() : '');
    }
    let einstellungen = null, farben = null;
    const ps = namen.find(n => /project_settings\.config$/i.test(n));
    if (ps) { einstellungen = z[ps]; try { farben = JSON.parse(strFromU8(z[ps])).filament_colour; } catch {} }
    const ms = namen.find(n => /model_settings\.config$/i.test(n));
    let fach = 1;
    if (ms) { const m = /<metadata key="extruder" value="(\d+)"/.exec(strFromU8(z[ms])); if (m) fach = +m[1]; }
    return { V: new Float32Array(V), T: new Uint32Array(T), P, einstellungen, farben: (farben || []).map(f => String(f).slice(0, 7)), fach };
  }

  // ---------- Vorlage untersuchen: Name und Jahr finden ----------
  function untersuche(roh) {
    const { V, T, P } = roh, n = T.length / 3;
    const fachVon = i => codeZuFach(P[i]) || roh.fach;
    const cen = new Float32Array(n * 3), nz = new Float32Array(n), fl = new Float32Array(n);
    let ymin = 1e9, ymax = -1e9, xmin = 1e9, xmax = -1e9;
    for (let i = 0; i < n; i++) {
      const a = T[i * 3] * 3, b = T[i * 3 + 1] * 3, c = T[i * 3 + 2] * 3;
      for (let k = 0; k < 3; k++) cen[i * 3 + k] = (V[a + k] + V[b + k] + V[c + k]) / 3;
      const u = [V[b] - V[a], V[b + 1] - V[a + 1], V[b + 2] - V[a + 2]], v = [V[c] - V[a], V[c + 1] - V[a + 1], V[c + 2] - V[a + 2]];
      const N = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]], l = Math.hypot(...N) || 1;
      nz[i] = N[2] / l; fl[i] = l / 2;
      ymin = Math.min(ymin, cen[i * 3 + 1]); ymax = Math.max(ymax, cen[i * 3 + 1]); xmin = Math.min(xmin, cen[i * 3]); xmax = Math.max(xmax, cen[i * 3]);
    }
    const H = ymax - ymin;
    const oben = i => nz[i] > 0.99;
    const fussabdruck = ids => {
      const polys = [];
      for (const i of ids) {
        const p = [0, 1, 2].map(k => [V[T[i * 3 + k] * 3], V[T[i * 3 + k] * 3 + 1]]);
        if (Math.abs((p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[2][0] - p[0][0]) * (p[1][1] - p[0][1])) > 1e-7) polys.push(p);
      }
      return polys.length ? C.union(polys.map(p => new C([p], 'NonZero'))) : null;
    };
    // Höhen: Teigoberseite (häufigste Höhe des Teigs) und Verzierungsoberseite
    const zaehle = (filter) => { const h = new Map(); for (let i = 0; i < n; i++) if (filter(i)) { const z = Math.round(cen[i * 3 + 2] * 100) / 100; h.set(z, (h.get(z) || 0) + fl[i]); } return [...h.entries()].sort((a, b) => b[1] - a[1]); };
    const teigFach = (() => { const h = new Map(); for (let i = 0; i < n; i++) if (oben(i)) h.set(fachVon(i), (h.get(fachVon(i)) || 0) + fl[i]); return [...h.entries()].sort((a, b) => b[1] - a[1])[0][0]; })();
    const zTeig = zaehle(i => oben(i) && fachVon(i) === teigFach)[0][0];
    const zDeko = (zaehle(i => oben(i) && fachVon(i) !== teigFach && cen[i * 3 + 2] > zTeig + 0.3)[0] || [zTeig + 1.2])[0];

    // Name: größte flache Fläche einer Farbe oberhalb der Verzierungen im oberen Drittel
    let name = null;
    {
      const gruppen = new Map();
      for (let i = 0; i < n; i++) {
        if (!oben(i) || cen[i * 3 + 1] < ymin + H * 0.6 || cen[i * 3 + 2] < zDeko + 0.15) continue;
        const k = fachVon(i) + '@' + Math.round(cen[i * 3 + 2] * 50) / 50;
        gruppen.set(k, (gruppen.get(k) || []).concat(i));
      }
      const best = [...gruppen.entries()].sort((a, b) => b[1].length - a[1].length)[0];
      if (best && best[1].length > 40) {
        const [f, zs] = best[0].split('@'), fach = +f, zOben = +zs;
        const fuss = fussabdruck(best[1]);
        const bb = fuss.bounds();
        // Unterkante der Buchstaben (Seitenwände derselben Farbe im Bereich)
        let zUnten = zOben;
        for (let i = 0; i < n; i++) if (fachVon(i) === fach && Math.abs(nz[i]) < 0.5 && cen[i * 3] > bb.min[0] - 0.3 && cen[i * 3] < bb.max[0] + 0.3 && cen[i * 3 + 1] > bb.min[1] - 0.3 && cen[i * 3 + 1] < bb.max[1] + 0.3)
          for (let k = 0; k < 3; k++) zUnten = Math.min(zUnten, V[T[i * 3 + k] * 3 + 2]);
        // Schreibrichtung: Hauptachse der Buchstabenflächen
        let sx = 0, sy = 0, sw = 0;
        for (const i of best[1]) { sx += cen[i * 3] * fl[i]; sy += cen[i * 3 + 1] * fl[i]; sw += fl[i]; }
        const mx = sx / sw, my = sy / sw; let cxx = 0, cyy = 0, cxy = 0;
        for (const i of best[1]) { const dx = cen[i * 3] - mx, dy = cen[i * 3 + 1] - my; cxx += dx * dx * fl[i]; cyy += dy * dy * fl[i]; cxy += dx * dy * fl[i]; }
        let winkel = 0.5 * Math.atan2(2 * cxy, cxx - cyy) * 180 / Math.PI;
        // genauer: Richtung der Fläche unter den Buchstaben (Krempe) – Buchstaben wie M oder j verfälschen die Achse
        const untergrund = new Map();
        {
          const ca = Math.cos(-winkel * Math.PI / 180), sa = Math.sin(-winkel * Math.PI / 180);
          let qx = 0, qy = 0, qw = 0; const ids2 = [];
          for (let i = 0; i < n; i++) {
            if (!oben(i) || fachVon(i) === fach || Math.abs(cen[i * 3 + 2] - zUnten) > 0.08) continue;
            const dx = cen[i * 3] - mx, dy = cen[i * 3 + 1] - my, u = dx * ca - dy * sa, v = dx * sa + dy * ca;
            if (Math.abs(v) < 6 && Math.abs(u) < 30) { ids2.push(i); qx += cen[i * 3] * fl[i]; qy += cen[i * 3 + 1] * fl[i]; qw += fl[i]; untergrund.set(fachVon(i), (untergrund.get(fachVon(i)) || 0) + fl[i]); }
          }
          if (qw > 0) {
            const ux = qx / qw, uy = qy / qw; let a = 0, b = 0, c = 0;
            for (const i of ids2) { const dx = cen[i * 3] - ux, dy = cen[i * 3 + 1] - uy; a += dx * dx * fl[i]; b += dy * dy * fl[i]; c += dx * dy * fl[i]; }
            winkel = 0.5 * Math.atan2(2 * c, a - b) * 180 / Math.PI;
          }
        }
        // in Schreibrichtung drehen: Grundlinie = Median der Buchstaben-Unterkanten, Oberkante = höchster Punkt
        const lokal = fuss.translate([-mx, -my]).rotate(-winkel);
        const lb = lokal.bounds();
        const unterkanten = lokal.decompose().map(c => c.bounds().min[1]).sort((a, b) => a - b);
        const grund = unterkanten[Math.floor(unterkanten.length / 2)];
        // Platz auf dem Untergrund (Krempe): Ausdehnung der Flächen auf Höhe der Buchstabenunterkante in diesem Band
        let u0 = 1e9, u1 = -1e9;
        const ca = Math.cos(-winkel * Math.PI / 180), sa = Math.sin(-winkel * Math.PI / 180);
        for (let i = 0; i < n; i++) {
          if (!oben(i) || fachVon(i) === fach || Math.abs(cen[i * 3 + 2] - zUnten) > 0.08) continue;
          const dx = cen[i * 3] - mx, dy = cen[i * 3 + 1] - my, u = dx * ca - dy * sa, v = dx * sa + dy * ca;
          if (v > grund - 0.5 && v < lb.max[1] + 0.5) { u0 = Math.min(u0, u); u1 = Math.max(u1, u); }
        }
        if (u0 > u1) { u0 = lb.min[0] - 4; u1 = lb.max[0] + 4; }
        name = { fach, untergrund: ([...untergrund.entries()].sort((a, b) => b[1] - a[1])[0] || [0])[0], zOben, zUnten, fuss, mitte: [mx, my], winkel, grund, oben: lb.max[1], mitteU: (lb.min[0] + lb.max[0]) / 2, platz: [u0, u1], breite: lb.max[0] - lb.min[0] };
      }
    }

    // Jahr: Reihe aus mindestens 3 einzelnen Ziffern in einer Farbe auf dem Teig, untere Körperhälfte
    let jahr = null;
    {
      const nachFach = new Map();
      for (let i = 0; i < n; i++) {
        if (!oben(i) || Math.abs(cen[i * 3 + 2] - zDeko) > 0.08 || cen[i * 3 + 1] > ymin + H * 0.5) continue;
        nachFach.set(fachVon(i), (nachFach.get(fachVon(i)) || []).concat(i));
      }
      for (const [fach, ids] of nachFach) {
        const fuss = fussabdruck(ids); if (!fuss) continue;
        const teile = fuss.decompose().map(c => ({ c, b: c.bounds() })).filter(({ b }) => { const h = b.max[1] - b.min[1], w = b.max[0] - b.min[0]; return h > 3 && h < 14 && w > 0.8 && w < 11 && Math.abs((b.min[0] + b.max[0]) / 2) < (xmax - xmin) * 0.25; });
        // gleiche Zeile
        const zeilen = [];
        for (const t of teile) { const y = (t.b.min[1] + t.b.max[1]) / 2; let z = zeilen.find(z => Math.abs(z.y - y) < 2); if (!z) zeilen.push(z = { y, t: [] }); z.t.push(t); }
        const z = zeilen.filter(z => z.t.length >= 3).sort((a, b) => b.t.length - a.t.length)[0];
        if (z) {
          const fussJ = C.union(z.t.map(t => t.c)), b = fussJ.bounds();
          jahr = { fach, fuss: fussJ, mitte: [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2], hoehe: b.max[1] - b.min[1], breite: b.max[0] - b.min[0] };
          break;
        }
      }
    }
    // Form als Manifold, jedes Dreieck behält seine Nummer (für die Bemalung)
    const mesh = new Mesh({ numProp: 3, vertProperties: V, triVerts: T, faceID: new Uint32Array(n).map((_, i) => i) });
    mesh.merge();
    const form = new Manifold(mesh);   // nicht asOriginal(): das würde die Dreiecksnummern neu vergeben
    if (form.status() !== 'NoError') throw new Error('Form der Vorlage ist nicht geschlossen');
    const gussFach = jahr ? jahr.fach : name && name.untergrund ? name.untergrund : (() => { // häufigste Verzierungsfarbe ≠ Teig ≠ Name (meist Zuckerguss)
      const h = new Map(); for (let i = 0; i < n; i++) if (oben(i) && Math.abs(cen[i * 3 + 2] - zDeko) < 0.08 && fachVon(i) !== teigFach && (!name || fachVon(i) !== name.fach)) h.set(fachVon(i), (h.get(fachVon(i)) || 0) + fl[i]);
      return ([...h.entries()].sort((a, b) => b[1] - a[1])[0] || [teigFach])[0];
    })();
    return { roh, form, formID: form.originalID(), name, jahr, zTeig, zDeko, teigFach, gussFach, box: { xmin, xmax, ymin, ymax } };
  }

  // ---------- Neuen Text setzen ----------
  function textPolys(font, s, sperren) {
    const polys = []; let x = 0;
    for (const ch of s) {
      const g = font.charToGlyph(ch), p = g.getPath(x, 0, 100);
      let cur = [], px = 0, py = 0;
      for (const c of p.commands) {
        if (c.type === 'M') { if (cur.length > 2) polys.push(cur); cur = [[c.x, -c.y]]; px = c.x; py = c.y; }
        else if (c.type === 'L') { cur.push([c.x, -c.y]); px = c.x; py = c.y; }
        else if (c.type === 'Q') { for (let i = 1; i <= 8; i++) { const t = i / 8, u = 1 - t; cur.push([u * u * px + 2 * u * t * c.x1 + t * t * c.x, -(u * u * py + 2 * u * t * c.y1 + t * t * c.y)]); } px = c.x; py = c.y; }
        else if (c.type === 'C') { for (let i = 1; i <= 8; i++) { const t = i / 8, u = 1 - t; cur.push([u * u * u * px + 3 * u * u * t * c.x1 + 3 * u * t * t * c.x2 + t * t * t * c.x, -(u * u * u * py + 3 * u * u * t * c.y1 + 3 * u * t * t * c.y2 + t * t * t * c.y)]); } px = c.x; py = c.y; }
        else if (c.type === 'Z') { if (cur.length > 2) polys.push(cur); cur = []; }
      }
      if (cur.length > 2) polys.push(cur);
      x += g.advanceWidth * 100 / font.unitsPerEm + sperren * 100;
    }
    return polys.length ? new C(polys, 'NonZero') : null;
  }
  const versalhoehe = font => { const g = font.charToGlyph('H'), b = g.getBoundingBox(); return (b.y2 - b.y1) * 100 / font.unitsPerEm; };

  function baue(U, K, fonts) {
    const warnungen = [];
    let form = U.form;
    const zusatz = [];   // { m: Manifold, fach }
    const schnitte = []; // { id, fach } – Schnittflächen bekommen die Farbe des Untergrunds
    // Name
    if (U.name) {
      const N = U.name;
      const cut = Manifold.extrude(N.fuss.offset(0.06, 'Round', 2, 12), 10).translate([0, 0, N.zUnten + 0.003]).asOriginal();
      schnitte.push({ id: cut.originalID(), fach: N.untergrund || U.gussFach });
      form = form.subtract(cut);
      const s = String(K.name || '').trim();
      if (s) {
        let t = textPolys(fonts.name, s, K.schrift === 'hand' ? 0 : (K.sperren ?? 0.22));
        if (t) {
          const k0 = (N.oben - N.grund) / versalhoehe(fonts.name) * (+K.namensGroesse || 100) / 100;
          let b = t.bounds(); let k = k0;
          const platz = (N.platz[1] - N.platz[0]) - (N.oben - N.grund) * 1.2;
          if ((b.max[0] - b.min[0]) * k > platz) { k = platz / (b.max[0] - b.min[0]); warnungen.push('Langer Name – die Schrift wurde kleiner gemacht, damit sie auf die Krempe passt.'); }
          t = t.scale([k, k]); b = t.bounds();
          const mitteU = N.mitteU;
          const grundNeu = N.grund + ((N.oben - N.grund) - (N.oben - N.grund) * k / k0) / 2;
          t = t.translate([mitteU - (b.min[0] + b.max[0]) / 2, grundNeu]).rotate(N.winkel).translate(N.mitte);
          t = t.offset(+K.schriftStaerke || 0.1, 'Round', 2, 12);
          zusatz.push({ m: Manifold.extrude(t, N.zOben - N.zUnten).translate([0, 0, N.zUnten]), fach: N.fach });
        }
      }
    } else warnungen.push('In der Vorlage wurde kein Name gefunden – der Name bleibt wie in der Vorlage.');
    // Jahr
    const jahrText = String(K.jahr || '').trim();
    let J = U.jahr;
    if (J) { const cut = Manifold.extrude(J.fuss.offset(0.06, 'Round', 2, 12), 10).translate([0, 0, U.zTeig + 0.003]).asOriginal(); schnitte.push({ id: cut.originalID(), fach: U.teigFach }); form = form.subtract(cut); }
    if (jahrText) {
      const ziel = J || { mitte: [0, U.box.ymin + (U.box.ymax - U.box.ymin) * 0.25], hoehe: 7, breite: 26, fach: U.gussFach };
      let t = textPolys(fonts.zahlen, jahrText, 0.02);
      if (t) {
        let b = t.bounds();
        const k = Math.min(ziel.hoehe / (b.max[1] - b.min[1]), (ziel.breite * 1.15) / (b.max[0] - b.min[0]));
        t = t.scale([k, k]); b = t.bounds();
        t = t.translate([ziel.mitte[0] - (b.min[0] + b.max[0]) / 2, ziel.mitte[1] - (b.min[1] + b.max[1]) / 2]).offset(+K.schriftStaerke || 0.1, 'Round', 2, 12);
        zusatz.push({ m: Manifold.extrude(t, U.zDeko - U.zTeig).translate([0, 0, U.zTeig]), fach: ziel.fach });
      }
    }
    // zusammensetzen: neue Teile bekommen eigene Nummern, damit die Farbe zugeordnet werden kann
    const ids = zusatz.map(z => { const m = z.m.asOriginal(); z.m = m; return m.originalID(); });
    let gesamt = form;
    for (const z of zusatz) gesamt = gesamt.subtract(z.m);
    gesamt = Manifold.union([gesamt, ...zusatz.map(z => z.m)]);
    const mesh = gesamt.getMesh();
    const n = mesh.numTri, faecher = new Uint8Array(n);
    const runs = mesh.runIndex, orig = mesh.runOriginalID;
    for (let r = 0; r < orig.length; r++) {
      const von = runs[r] / 3, bis = runs[r + 1] / 3;
      const zi = ids.indexOf(orig[r]), sc = schnitte.find(x => x.id === orig[r]);
      for (let i = von; i < bis; i++) faecher[i] = zi >= 0 ? zusatz[zi].fach : sc ? sc.fach : (codeZuFach(U.roh.P[mesh.faceID[i]]) || U.roh.fach);
    }
    const np = mesh.numProp, vp = mesh.vertProperties, nv = vp.length / np;
    const pos = new Float32Array(nv * 3);
    for (let i = 0; i < nv; i++) { pos[i * 3] = vp[i * np]; pos[i * 3 + 1] = vp[i * np + 1]; pos[i * 3 + 2] = vp[i * np + 2]; }
    // Druckbett: Unterseite auf z = 0, Mitte auf 0/0
    let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9, z0 = 1e9, z1 = -1e9;
    for (let i = 0; i < nv; i++) { x0 = Math.min(x0, pos[i * 3]); x1 = Math.max(x1, pos[i * 3]); y0 = Math.min(y0, pos[i * 3 + 1]); y1 = Math.max(y1, pos[i * 3 + 1]); z0 = Math.min(z0, pos[i * 3 + 2]); z1 = Math.max(z1, pos[i * 3 + 2]); }
    for (let i = 0; i < nv; i++) { pos[i * 3] -= (x0 + x1) / 2; pos[i * 3 + 1] -= (y0 + y1) / 2; pos[i * 3 + 2] -= z0; }
    return { pos, idx: new Uint32Array(mesh.triVerts), faecher, breite: x1 - x0, hoehe: y1 - y0, dicke: z1 - z0, warnungen };
  }

  return { lies, untersuche, baue, codeZuFach, fachZuCode };
}

// Bemalte 3MF schreiben (ein Teil je Anhänger, Farben als Bambu-Bemalung wie im Original),
// objekte = [{ name, x, y, pos, idx, faecher }], einstellungen = project_settings.config der Vorlage (Farben, Filamente)
export function bemalt3mf(objekte, zipSync, strToU8, einstellungen, mitte = [175, 160], titel = 'Backwerk') {
  const f = v => +v.toFixed(4);
  const esc = s => String(s).replace(/[<>&"]/g, c => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' }[c]));
  const code = n => !n || n === 1 ? '4' : n === 2 ? '8' : (((n - 3) << 4) | 0xC).toString(16).toUpperCase().padStart(2, '0');
  const uuid = (a, b) => `${a.toString(16).padStart(8, '0')}-61cb-4c03-9d28-${b.toString(16).padStart(12, '0')}`;
  const files = {};
  let top = '', build = '', cfg = '', plate = '', rels = '';
  objekte.forEach((ob, n) => {
    const pfad = `/3D/Objects/object_${n + 1}.model`, sub = n + 1, oid = 1000 + n;
    const vs = [], tr = [];
    for (let i = 0; i < ob.pos.length; i += 3) vs.push(`<vertex x="${f(ob.pos[i])}" y="${f(ob.pos[i + 1])}" z="${f(ob.pos[i + 2])}"/>`);
    for (let i = 0; i < ob.idx.length; i += 3) tr.push(`<triangle v1="${ob.idx[i]}" v2="${ob.idx[i + 1]}" v3="${ob.idx[i + 2]}" paint_color="${code(ob.faecher[i / 3])}"/>`);
    files[pfad.slice(1)] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n <metadata name="BambuStudio:3mfVersion">1</metadata>\n <resources>\n  <object id="${sub}" p:UUID="${uuid(0x10000 + sub, sub)}" type="model">\n   <mesh>\n    <vertices>\n${vs.join('\n')}\n    </vertices>\n    <triangles>\n${tr.join('\n')}\n    </triangles>\n   </mesh>\n  </object>\n </resources>\n <build/>\n</model>\n`);
    rels += ` <Relationship Target="${pfad}" Id="rel-${n + 1}" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n`;
    top += `  <object id="${oid}" p:UUID="${uuid(n + 1, oid)}" type="model">\n   <components>\n    <component p:path="${pfad}" objectid="${sub}" p:UUID="${uuid(0x20000 + sub, sub)}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n   </components>\n  </object>\n`;
    build += `  <item objectid="${oid}" p:UUID="${uuid(0x30000 + n, oid)}" transform="1 0 0 0 1 0 0 0 1 ${f(mitte[0] + ob.x)} ${f(mitte[1] + ob.y)} 0" printable="1"/>\n`;
    cfg += `  <object id="${oid}">\n    <metadata key="name" value="${esc(ob.name)}"/>\n    <metadata key="extruder" value="1"/>\n    <part id="${sub}" subtype="normal_part">\n      <metadata key="name" value="${esc(ob.name)}"/>\n      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n      <metadata key="extruder" value="1"/>\n      <mesh_stat face_count="${ob.idx.length / 3}" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n    </part>\n  </object>\n`;
    plate += `    <model_instance>\n      <metadata key="object_id" value="${oid}"/>\n      <metadata key="instance_id" value="0"/>\n      <metadata key="identify_id" value="${100 + n}"/>\n    </model_instance>\n`;
  });
  const datum = new Date().toISOString().slice(0, 10);
  files['3D/3dmodel.model'] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="de-DE" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n <metadata name="Application">BambuStudio-02.04.00.70</metadata>\n <metadata name="BambuStudio:3mfVersion">1</metadata>\n <metadata name="CreationDate">${datum}</metadata>\n <metadata name="Title">${esc(titel)}</metadata>\n <resources>\n${top} </resources>\n <build p:UUID="2c7c17d8-22b5-4d84-8835-1976022ea369">\n${build} </build>\n</model>\n`);
  files['3D/_rels/3dmodel.model.rels'] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n${rels}</Relationships>\n`);
  files['Metadata/model_settings.config'] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<config>\n${cfg}  <plate>\n    <metadata key="plater_id" value="1"/>\n    <metadata key="plater_name" value="${esc(titel)}"/>\n    <metadata key="locked" value="false"/>\n${plate}  </plate>\n  <assemble>\n  </assemble>\n</config>\n`);
  if (einstellungen) files['Metadata/project_settings.config'] = einstellungen;
  files['[Content_Types].xml'] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n <Default Extension="png" ContentType="image/png"/>\n <Default Extension="config" ContentType="text/xml"/>\n</Types>`);
  files['_rels/.rels'] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n</Relationships>`);
  return zipSync(files, { level: 6 });
}
