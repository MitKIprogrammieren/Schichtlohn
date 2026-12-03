// Formwerk · Tiefziehen – Geometrie-Kern (läuft im Browser und zum Testen in Node)
// Ansicht-Koordinaten: x nach rechts, y nach oben, Sichtseite der Schale oben (z = t).
// Druck-Koordinaten: um die Y-Achse um 180° gedreht – die Sichtseite liegt auf dem Druckbett.

export const VORGABEN = {
  form: 'stern', groesse: 80, rand: 4, dicke: 0.6, muster: 'gitter', gitterWeite: 4, gitterSteg: 1.2,
  woelbung: 10, kissen: 90, oese: true, oeseD: 3, textHoehe: 0, abstand: 6, dickerText: 0,
  boden: 3, formRand: 6, spiel: 0.3,
};

// ---------- Hilfen ----------
const kreisPkt = (cx, cy, r, n = 64, a0 = 0) => Array.from({ length: n }, (_, i) => { const a = a0 + i / n * Math.PI * 2; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; });
const flaeche = (ring) => { let a = 0; for (let i = 0; i < ring.length; i++) { const p = ring[i], q = ring[(i + 1) % ring.length]; a += p[0] * q[1] - q[0] * p[1]; } return a / 2; };
const ccw = (ring) => flaeche(ring) < 0 ? ring.slice().reverse() : ring;

// ---------- Fertige Formen (Rohmaße ~100, werden auf die Größe skaliert) ----------
export const FORMEN = {
  stern: { name: 'Stern', gruppe: 'Weihnachten' },
  kugel: { name: 'Kugel', gruppe: 'Weihnachten' },
  glocke: { name: 'Glocke', gruppe: 'Weihnachten' },
  baum: { name: 'Baum', gruppe: 'Weihnachten' },
  schneemann: { name: 'Schneemann', gruppe: 'Weihnachten' },
  lebkuchen: { name: 'Lebkuchen', gruppe: 'Weihnachten' },
  engel: { name: 'Engel', gruppe: 'Weihnachten' },
  faeustling: { name: 'Fäustling', gruppe: 'Weihnachten' },
  herz: { name: 'Herz', gruppe: 'Allgemein' },
  kreis: { name: 'Kreis', gruppe: 'Allgemein' },
  oval: { name: 'Oval', gruppe: 'Allgemein' },
  schild: { name: 'Wappen', gruppe: 'Allgemein' },
  ei: { name: 'Osterei', gruppe: 'Allgemein' },
  wolke: { name: 'Wolke', gruppe: 'Allgemein' },
};

function rohForm(M, id) {
  const CS = M.CrossSection;
  const C = (x, y, r) => new CS([kreisPkt(x, y, r, 72)]);
  const P = (pts) => new CS([ccw(pts)]);
  const kapsel = (x1, y1, x2, y2, r) => CS.hull([C(x1, y1, r), C(x2, y2, r)]);
  const rund = (cs, r) => cs.offset(-r, 'Round', 2, 48).offset(r, 'Round', 2, 48).offset(r, 'Round', 2, 48).offset(-r, 'Round', 2, 48);
  switch (id) {
    case 'stern': {
      const pts = []; for (let i = 0; i < 10; i++) { const r = i % 2 ? 21 : 50, a = Math.PI / 2 + i * Math.PI / 5; pts.push([r * Math.cos(a), r * Math.sin(a)]); }
      return rund(P(pts), 3.5);
    }
    case 'kugel': return CS.union([C(0, 0, 45), P([[-9, 40], [9, 40], [9, 52], [-9, 52]])]);
    case 'glocke': {
      const h = [[0, 50], [10, 48], [16, 40], [19, 25], [21, 8], [26, -10], [36, -24], [44, -32], [44, -38]];
      const pts = [...h, ...h.slice().reverse().map(([x, y]) => [-x, y])];
      return rund(CS.union([P(pts), C(0, -40, 9)]), 3);
    }
    case 'baum': {
      const st = (y0, w, h) => P([[-w, y0], [w, y0], [0, y0 + h]]);
      return rund(CS.union([st(-30, 44, 40), st(-8, 35, 36), st(14, 25, 36), P([[-8, -46], [8, -46], [8, -28], [-8, -28]])]), 3);
    }
    case 'schneemann': return rund(CS.union([C(0, -24, 28), C(0, 16, 20), C(0, 44, 13), P([[-17, 52], [17, 52], [17, 55], [-17, 55]]), P([[-11, 55], [11, 55], [11, 70], [-11, 70]])]), 2);
    case 'lebkuchen': return rund(CS.union([C(0, 34, 15), kapsel(0, 18, 0, -10, 18), kapsel(-10, 8, -36, 18, 8), kapsel(10, 8, 36, 18, 8), kapsel(-9, -16, -22, -46, 9), kapsel(9, -16, 22, -46, 9)]), 3);
    case 'engel': {
      const fl = (s) => CS.hull([C(s * 12, 10, 6), C(s * 44, 30, 10), C(s * 38, 0, 8), C(s * 20, -8, 6)]);
      return rund(CS.union([C(0, 34, 11), P([[-8, 22], [8, 22], [26, -44], [-26, -44]]), fl(1), fl(-1)]), 3);
    }
    case 'faeustling': return rund(CS.union([kapsel(4, 12, 4, -12, 26), kapsel(-20, 4, -34, 26, 10), P([[-22, -26], [30, -26], [30, -48], [-22, -48]])]), 4);
    case 'herz': {
      const pts = []; for (let i = 0; i < 160; i++) { const t = i / 160 * Math.PI * 2; pts.push([16 * Math.sin(t) ** 3 * 3, (13 * Math.cos(t) - 5 * Math.cos(2 * t) - 2 * Math.cos(3 * t) - Math.cos(4 * t)) * 3]); }
      return rund(P(pts), 2);
    }
    case 'kreis': return C(0, 0, 50);
    case 'oval': return new CS([kreisPkt(0, 0, 1, 96).map(([x, y]) => [x * 36, y * 50])]);
    case 'schild': return rund(P([[-42, 45], [42, 45], [42, 0], [30, -25], [0, -50], [-30, -25], [-42, 0]]), 5);
    case 'ei': return new CS([kreisPkt(0, 0, 1, 120).map(([x, y]) => [x * 36 * (1 - 0.18 * y), y * 48])]);
    case 'wolke': return rund(CS.union([C(-26, -6, 20), C(0, 8, 26), C(26, -4, 20), C(-8, -14, 18), C(12, -14, 18)]), 3);
  }
  return C(0, 0, 50);
}

// Eigene Kontur (Polygone aus SVG/Bild) oder fertige Form, auf die Größe skaliert und zentriert
export function umriss(M, p, eigene) {
  let cs = eigene && eigene.length ? new M.CrossSection(eigene.map(ccw), 'EvenOdd') : rohForm(M, p.form);
  const b = cs.bounds();
  const w = b.max[0] - b.min[0], h = b.max[1] - b.min[1];
  const s = p.groesse / Math.max(w, h);
  return cs.translate([-(b.min[0] + b.max[0]) / 2, -(b.min[1] + b.max[1]) / 2]).scale(s);
}

// ---------- Text ----------
function glyphRinge(font, text, em) {
  const ringe = []; let cur = []; let x = 0, y = 0;
  const auf = (px, py) => cur.push([px, -py]);
  const schritte = (d) => Math.max(4, Math.min(16, Math.ceil(d / (em * 0.03))));
  for (const c of font.getPath(text, 0, 0, em).commands) {
    if (c.type === 'M') { if (cur.length > 2) ringe.push(cur); cur = []; auf(c.x, c.y); }
    else if (c.type === 'L') auf(c.x, c.y);
    else if (c.type === 'Q') { const n = schritte(Math.hypot(c.x - x, c.y - y)); for (let i = 1; i <= n; i++) { const t = i / n, u = 1 - t; auf(u * u * x + 2 * u * t * c.x1 + t * t * c.x, u * u * y + 2 * u * t * c.y1 + t * t * c.y); } }
    else if (c.type === 'C') { const n = schritte(Math.hypot(c.x - x, c.y - y)); for (let i = 1; i <= n; i++) { const t = i / n, u = 1 - t; auf(u ** 3 * x + 3 * u * u * t * c.x1 + 3 * u * t * t * c.x2 + t ** 3 * c.x, u ** 3 * y + 3 * u * u * t * c.y1 + 3 * u * t * t * c.y2 + t ** 3 * c.y); } }
    else if (c.type === 'Z') { if (cur.length > 2) ringe.push(cur); cur = []; }
    if (c.x !== undefined) { x = c.x; y = c.y; }
  }
  if (cur.length > 2) ringe.push(cur);
  return ringe;
}

// Textzeilen als CrossSection, Mitte (0,0), Höhe der Großbuchstaben = 1 Einheit
function textForm(M, font, text, abstandProzent) {
  const zeilen = String(text || '').split('\n').map(s => s.trim()).filter(Boolean);
  if (!zeilen.length) return null;
  const em = 100;
  const capH = (font.tables.os2 && font.tables.os2.sCapHeight) ? font.tables.os2.sCapHeight / font.unitsPerEm * em : em * 0.7;
  const teile = [];
  zeilen.forEach((z, zi) => {
    // Buchstabenabstand: jeden Buchstaben einzeln setzen
    let x = 0; const ringe = [];
    const zeichen = [...z];
    zeichen.forEach((ch, i) => {
      const g = glyphRinge(font, ch, em).map(r => r.map(([a, b]) => [a + x, b]));
      ringe.push(...g);
      const adv = font.getAdvanceWidth(ch, em) + (i < zeichen.length - 1 ? font.getKerningValue(font.charToGlyph(ch), font.charToGlyph(zeichen[i + 1])) / font.unitsPerEm * em : 0);
      x += adv + abstandProzent / 100 * em;
    });
    if (!ringe.length) return;
    let cs = new M.CrossSection(ringe, 'NonZero');
    const b = cs.bounds();
    teile.push(cs.translate([-(b.min[0] + b.max[0]) / 2, -zi * em * 1.25]));
  });
  if (!teile.length) return null;
  let cs = M.CrossSection.union(teile);
  const b = cs.bounds();
  return { cs: cs.translate([0, -(b.min[1] + b.max[1]) / 2]).scale(1 / capH), zeilen: zeilen.length };
}

// ---------- Abstandsfeld für die Wölbung ----------
// Liefert h(x,y) ∈ [0,1] (Kissenprofil) über dem Innenbereich, 0 außerhalb
export function kissenFeld(polys, kissenProzent, g = 0.5) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const seg = [];
  for (const r of polys) for (let i = 0; i < r.length; i++) {
    const a = r[i], b = r[(i + 1) % r.length];
    seg.push(a[0], a[1], b[0], b[1]);
    x0 = Math.min(x0, a[0]); y0 = Math.min(y0, a[1]); x1 = Math.max(x1, a[0]); y1 = Math.max(y1, a[1]);
  }
  x0 -= g; y0 -= g; x1 += g; y1 += g;
  const nx = Math.ceil((x1 - x0) / g) + 1, ny = Math.ceil((y1 - y0) / g) + 1;
  const d = new Float32Array(nx * ny);
  const ns = seg.length / 4;
  let dmax = 0;
  for (let j = 0; j < ny; j++) {
    const py = y0 + j * g;
    for (let i = 0; i < nx; i++) {
      const px = x0 + i * g;
      let best = Infinity, inside = false;
      for (let k = 0; k < ns; k++) {
        const ax = seg[4 * k], ay = seg[4 * k + 1], bx = seg[4 * k + 2], by = seg[4 * k + 3];
        if ((ay > py) !== (by > py) && px < (bx - ax) * (py - ay) / (by - ay) + ax) inside = !inside;
        const ex = bx - ax, ey = by - ay;
        let t = ((px - ax) * ex + (py - ay) * ey) / (ex * ex + ey * ey || 1);
        t = t < 0 ? 0 : t > 1 ? 1 : t;
        const dx = px - ax - t * ex, dy = py - ay - t * ey;
        const q = dx * dx + dy * dy;
        if (q < best) best = q;
      }
      const v = inside ? Math.sqrt(best) : 0;
      d[j * nx + i] = v;
      if (v > dmax) dmax = v;
    }
  }
  const D = Math.max(0.5, dmax * Math.max(0.1, kissenProzent / 100));
  const prof = new Float32Array(nx * ny);
  for (let k = 0; k < d.length; k++) { const u = Math.min(d[k] / D, 1); prof[k] = d[k] > 0 ? Math.sqrt(Math.max(0, 1 - (1 - u) * (1 - u))) : 0; }
  const h = (x, y) => {
    const fx = (x - x0) / g, fy = (y - y0) / g;
    if (fx < 0 || fy < 0 || fx > nx - 1 || fy > ny - 1) return 0;
    const i = Math.min(nx - 2, Math.floor(fx)), j = Math.min(ny - 2, Math.floor(fy));
    const u = fx - i, v = fy - j;
    const a = prof[j * nx + i], b = prof[j * nx + i + 1], c = prof[(j + 1) * nx + i], e = prof[(j + 1) * nx + i + 1];
    return (a * (1 - u) + b * u) * (1 - v) + (c * (1 - u) + e * u) * v;
  };
  return { h, x0, y0, nx, ny, g, prof, d, dmax };
}

// Kuppel als geschlossener Körper: unten z = -1, oben z = hoehe·Profil, auf den Innenbereich beschnitten
function kuppel(M, innen, feld, hoehe) {
  const { x0, y0, nx, ny, g, prof } = feld;
  const nv = nx * ny;
  const vp = new Float32Array((2 * nv + 1) * 3);
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const k = j * nx + i;
    vp[3 * k] = x0 + i * g; vp[3 * k + 1] = y0 + j * g; vp[3 * k + 2] = hoehe * prof[k];
    vp[3 * (nv + k)] = x0 + i * g; vp[3 * (nv + k) + 1] = y0 + j * g; vp[3 * (nv + k) + 2] = -1;
  }
  const mitte = 2 * nv;
  vp[3 * mitte] = x0 + (nx - 1) * g / 2; vp[3 * mitte + 1] = y0 + (ny - 1) * g / 2; vp[3 * mitte + 2] = -1;
  const tri = [];
  for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
    const a = j * nx + i, b = a + 1, c = a + nx, d = c + 1;
    tri.push(a, b, d, a, d, c);
  }
  // Rand des Gitters gegen den Uhrzeigersinn (von oben gesehen)
  const randIdx = [];
  for (let i = 0; i < nx - 1; i++) randIdx.push(i);
  for (let j = 0; j < ny - 1; j++) randIdx.push(j * nx + nx - 1);
  for (let i = nx - 1; i > 0; i--) randIdx.push((ny - 1) * nx + i);
  for (let j = ny - 1; j > 0; j--) randIdx.push(j * nx);
  for (let q = 0; q < randIdx.length; q++) {
    const a = randIdx[q], b = randIdx[(q + 1) % randIdx.length];
    tri.push(a, nv + a, nv + b, a, nv + b, b); // Seitenwand (nach außen)
    tri.push(mitte, nv + b, nv + a); // Boden (nach unten)
  }
  const mesh = new M.Mesh({ numProp: 3, vertProperties: vp, triVerts: new Uint32Array(tri) });
  const roh = M.Manifold.ofMesh(mesh);
  const prisma = innen.extrude(hoehe + 2).translate([0, 0, -1]);
  const k = roh.intersect(prisma);
  roh.delete(); prisma.delete();
  return k;
}

// ---------- Alles bauen ----------
// font: opentype-Schrift; vorne/hinten: { text } – hinten = null, wenn keine Rückseite
export function bauen(M, p, font, namen, opt = {}) {
  const P = { ...VORGABEN, ...p };
  const S0 = umriss(M, P, opt.eigene);
  const t = P.dicke;
  // Aufhänger oben
  let S = S0, loch = null, oeseZ = null;
  const b0 = S0.bounds();
  if (P.oese) {
    const ro = P.oeseD / 2 + Math.max(1.6, P.rand * 0.5);
    // Öse mittig über der Form; Verbindung zum höchsten Punkt der Form an dieser Stelle
    const topX = (b0.min[0] + b0.max[0]) / 2;
    let topY = -Infinity;
    for (const r of S0.toPolygons()) for (let i = 0; i < r.length; i++) {
      const a = r[i], b = r[(i + 1) % r.length];
      if ((a[0] - topX) * (b[0] - topX) <= 0 && a[0] !== b[0]) topY = Math.max(topY, a[1] + (b[1] - a[1]) * (topX - a[0]) / (b[0] - a[0]));
    }
    if (!isFinite(topY)) topY = b0.max[1];
    const cy = b0.max[1] + ro * 0.55;
    oeseZ = [topX, cy];
    const tab = M.CrossSection.hull([new M.CrossSection([kreisPkt(topX, cy, ro, 48)]), new M.CrossSection([kreisPkt(topX, topY - ro, ro * 0.9, 32)])]);
    S = M.CrossSection.union([S0, tab]);
    loch = new M.CrossSection([kreisPkt(topX, cy, P.oeseD / 2, 40)]);
  }
  const innen = S0.offset(-P.rand, 'Round', 2, 48);
  if (innen.isEmpty()) throw new Error('Der Rand ist zu breit für diese Größe.');
  const randCS = loch ? S.subtract(innen).subtract(loch) : S.subtract(innen);
  // Gitter
  let gitter = null;
  if (P.muster === 'gitter') {
    const b = S.bounds(), L = Math.hypot(b.max[0] - b.min[0], b.max[1] - b.min[1]) + 10;
    const streifen = [];
    for (let s = -L / 2; s <= L / 2; s += P.gitterWeite) streifen.push([[s - P.gitterSteg / 2, -L / 2], [s + P.gitterSteg / 2, -L / 2], [s + P.gitterSteg / 2, L / 2], [s - P.gitterSteg / 2, L / 2]]);
    const st = new M.CrossSection(streifen);
    gitter = M.CrossSection.union([st.rotate(45), st.rotate(-45)]);
  }
  const ib = innen.bounds();
  const breiteInnen = ib.max[0] - ib.min[0], hoeheInnen = ib.max[1] - ib.min[1];
  const mitteX = (ib.min[0] + ib.max[0]) / 2, mitteY = (ib.min[1] + ib.max[1]) / 2;
  const randInnen = innen.offset(-0.8, 'Round');
  // Text dort, wo die Fläche am breitesten ist (in Höhe des dicksten Punktes)
  const feld = kissenFeld(innen.toPolygons(), P.kissen);
  let textX = mitteX, textY = mitteY;
  { let best = -1; for (let k = 0; k < feld.prof.length; k++) if (feld.d[k] > best) { best = feld.d[k]; textX = feld.x0 + (k % feld.nx) * feld.g; textY = feld.y0 + Math.floor(k / feld.nx) * feld.g; } }
  if (Math.abs(textX - mitteX) < breiteInnen * 0.15) textX = mitteX;
  const schale = (text) => {
    let T = null;
    const tf = font && text ? textForm(M, font, text, P.abstand) : null;
    if (tf) {
      const tb = tf.cs.bounds();
      const tw = tb.max[0] - tb.min[0], th = tb.max[1] - tb.min[1];
      let s = P.textHoehe > 0 ? P.textHoehe : Math.min(hoeheInnen * 0.28, 18);
      s = Math.min(s, breiteInnen * 0.9 / tw, hoeheInnen * 0.8 / th);
      const setzen = (s) => { let x = tf.cs.scale(s).translate([textX, textY]); if (P.dickerText > 0) x = x.offset(P.dickerText, 'Round'); return x; };
      // automatisch kleiner, bis der Text ganz in die Fläche passt (eigene Höhe: nur kürzen, was übersteht)
      T = setzen(s);
      if (!(P.textHoehe > 0)) {
        for (let k = 0; k < 14 && s > 3; k++) {
          const weg = T.subtract(randInnen).area();
          if (weg < T.area() * 0.004) break;
          s *= 0.9; T = setzen(s);
        }
      }
      T = T.intersect(randInnen);
      if (T.isEmpty()) T = null;
    }
    let F = innen;
    if (gitter) F = T ? M.CrossSection.union([innen.intersect(gitter), T.offset(1.0, 'Round').intersect(innen)]) : innen.intersect(gitter);
    if (T) F = F.subtract(T);
    return {
      rand: randCS.extrude(t),
      flaeche: F.isEmpty() ? null : F.extrude(t),
      text: T ? T.extrude(t) : null,
    };
  };
  const vorne = namen.map(n => ({ name: n, ...schale(n) }));
  const hinten = opt.hinten ? (opt.hintenNamen || namen).map(n => ({ name: n, ...schale(n) })) : [];
  // Pressformen in Druck-Koordinaten (Umriss gespiegelt: Sichtseite liegt in der Mulde)
  const formen = (spiegeln) => {
    const sp = (cs) => spiegeln ? cs.mirror([1, 0]) : cs;
    const Sd = sp(S), Id = sp(innen);
    const fp = Sd.offset(P.formRand, 'Round', 2, 48);
    const H = P.woelbung, Zt = P.boden + t + H;
    const fM = kissenFeld(Id.toPolygons(), P.kissen);
    const kM = kuppel(M, Id, fM, H);
    // Matrize (unten): Tasche für den flachen Rand + Mulde
    const block = fp.extrude(Zt);
    const tasche = Sd.offset(P.spiel, 'Round').extrude(t + 1).translate([0, 0, Zt - t]);
    const mulde = kM.mirror([0, 0, 1]).translate([0, 0, Zt - t]);
    const matrize = block.subtract(tasche).subtract(mulde);
    // Stempel (oben, Kuppel nach oben gedruckt): Platte + Kuppel um die Wandstärke kleiner
    const Is = Id.offset(-t, 'Round');
    const fS = kissenFeld(Is.toPolygons(), P.kissen);
    const kS = kuppel(M, Is, fS, H);
    const stempel = M.Manifold.union([fp.extrude(P.boden), kS.translate([0, 0, P.boden])]);
    return { matrize, stempel, hoehe: Zt };
  };
  const symmetrisch = (() => { const a = S.mirror([1, 0]); const x = S.subtract(a).area() + a.subtract(S).area(); return x < S.area() * 0.002; })();
  const pressformen = [];
  if (opt.formen !== false) {
    pressformen.push({ name: opt.hinten && !symmetrisch ? 'Vorderseite' : '', ...formen(true) });
    if (opt.hinten && !symmetrisch) pressformen.push({ name: 'Rückseite', ...formen(false) });
  }
  const sb = S.bounds();
  return {
    vorne, hinten, pressformen, feld, symmetrisch,
    masse: [sb.max[0] - sb.min[0], sb.max[1] - sb.min[1], t + P.woelbung], oese: oeseZ,
    umrissPolys: S.toPolygons(),
  };
}

// Schale „geformt“: z += Wölbung · Profil (Ansicht-Koordinaten, Sichtseite oben)
export function formen(m, feld, hoehe) {
  if (!m) return null;
  const r = m.refineToLength(1.2);
  return r.warp((v) => { v[2] += hoehe * feld.h(v[0], v[1]); });
}

// Manifold → { pos: Float32Array (nicht indiziert, Dreiecke) }
export function dreiecke(m) {
  const mesh = m.getMesh();
  const np = mesh.numProp, vp = mesh.vertProperties, tv = mesh.triVerts;
  const out = new Float32Array(tv.length * 3);
  for (let i = 0; i < tv.length; i++) { const k = tv[i] * np; out[3 * i] = vp[k]; out[3 * i + 1] = vp[k + 1]; out[3 * i + 2] = vp[k + 2]; }
  return out;
}
