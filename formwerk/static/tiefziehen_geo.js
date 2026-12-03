// Formwerk · Tiefziehen – Geometrie-Kern (läuft im Web Worker und zum Testen in Node)
//
// Aufbau wie beim „Ultimate Thermoform Maker“:
// - Jede Hälfte wird mit der Sichtseite nach OBEN gedruckt: Platte (massiv, das Gitter macht der Slicer),
//   ringsum eine Randwand, Design-Teile erhaben auf der Platte.
// - Zum Formen kommt die warme Platte mit der Sichtseite nach unten in die Unterform (Randwand in der Nut),
//   die Oberform drückt die Mitte hinein → die Sichtseite wölbt sich nach außen.
// - Zwei Hälften werden Rücken an Rücken zusammengesetzt (Schraube & Mutter, Clips oder Magnete).
// Koordinaten: Ansicht = Druck (x rechts, y oben, z aus der Platte heraus). Die Rückseite hat eigene
// Ansicht-Koordinaten (von hinten gesehen); zusammengesetzt wird sie um die Y-Achse um 180° gedreht.

export const VORGABEN = {
  form: { art: 'fertig', id: 'stern', groesse: 90, getrennt: false, breite: 90, hoehe: 90, einpassen: true, randUmDesign: 4, ecken: 0 },
  verschluss: { art: 'schraube', schraubeL: 5.5, schraubeD: 9, steigung: 2, kappe: 'oese', mutterSpiel: 0.2, clipSpiel: 0.15, seitenClips: false, magnetD: 6, magnetH: 2, magnetN: 4 },
  platte: { muster: 'gyroid', dichte: 25, dicke: 0.8, designDicke: 0.8, designGitter: false, designDichte: 50, randBreite: 1.8, randHoehe: 4 },
  wand: { tiefe: 16, rundung: 16, form: 'klassisch', steil: 55, sanft: 0 },
  formen: { an: true, eigene: true, angleichen: true, wand: 6, boden: 1.1, sockel: 3, plattenSpiel: 0.1, randSpiel: 0.2, fase: 1 },
};

export const MUSTER = {
  gyroid: { name: 'Gyroid', slicer: 'gyroid' },
  waben: { name: 'Waben', slicer: 'honeycomb' },
  raster: { name: 'Raster', slicer: 'grid' },
  dreiecke: { name: 'Dreiecke', slicer: 'triangles' },
  kubisch: { name: 'Kubisch', slicer: 'cubic' },
  waben3d: { name: '3D-Waben', slicer: '3dhoneycomb' },
  massiv: { name: 'Massiv', slicer: null },
};

export const KAPPEN = { oese: 'Öse', stern: 'Stern', herz: 'Herz', krone: 'Krone', hasenohren: 'Hasenohren', geweih: 'Geweih', hexenhut: 'Hexenhut' };

export const FORMEN = {
  kugel: { name: 'Kugel', gruppe: 'Weihnachten' }, glocke: { name: 'Glocke', gruppe: 'Weihnachten' },
  baum: { name: 'Baum', gruppe: 'Weihnachten' }, stern: { name: 'Stern', gruppe: 'Weihnachten' },
  schneemann: { name: 'Schneemann', gruppe: 'Weihnachten' }, lebkuchen: { name: 'Lebkuchen', gruppe: 'Weihnachten' },
  engel: { name: 'Engel', gruppe: 'Weihnachten' }, faeustling: { name: 'Fäustling', gruppe: 'Weihnachten' },
  geschenk: { name: 'Geschenk', gruppe: 'Weihnachten' }, tropfen: { name: 'Tropfen', gruppe: 'Weihnachten' },
  herz: { name: 'Herz', gruppe: 'Feste' }, ei: { name: 'Osterei', gruppe: 'Feste' }, kuerbis: { name: 'Kürbis', gruppe: 'Feste' },
  geist: { name: 'Geist', gruppe: 'Feste' }, ballon: { name: 'Ballon', gruppe: 'Feste' }, babyflasche: { name: 'Babyflasche', gruppe: 'Feste' },
  sprechblase: { name: 'Sprechblase', gruppe: 'Feste' }, totenkopf: { name: 'Totenkopf', gruppe: 'Feste' }, bonbon: { name: 'Süßigkeit', gruppe: 'Feste' },
  hase: { name: 'Hase', gruppe: 'Tiere' }, katze: { name: 'Katze', gruppe: 'Tiere' }, baer: { name: 'Teddy', gruppe: 'Tiere' },
  kueken: { name: 'Küken', gruppe: 'Tiere' }, fisch: { name: 'Fisch', gruppe: 'Tiere' },
  kreis: { name: 'Kreis', gruppe: 'Einfache Formen' }, oval: { name: 'Oval', gruppe: 'Einfache Formen' },
  quadrat: { name: 'Quadrat', gruppe: 'Einfache Formen' }, rechteck: { name: 'Rechteck', gruppe: 'Einfache Formen' },
  sechseck: { name: 'Sechseck', gruppe: 'Einfache Formen' }, raute: { name: 'Raute', gruppe: 'Einfache Formen' },
  wappen: { name: 'Wappen', gruppe: 'Einfache Formen' }, wolke: { name: 'Wolke', gruppe: 'Einfache Formen' },
};

// ---------- Hilfen ----------
const kreisPkt = (cx, cy, r, n = 64, a0 = 0) => Array.from({ length: n }, (_, i) => { const a = a0 + i / n * Math.PI * 2; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; });
const flaeche = (ring) => { let a = 0; for (let i = 0; i < ring.length; i++) { const p = ring[i], q = ring[(i + 1) % ring.length]; a += p[0] * q[1] - q[0] * p[1]; } return a / 2; };
const ccw = (ring) => flaeche(ring) < 0 ? ring.slice().reverse() : ring;
const clamp = (v, a, b) => v < a ? a : v > b ? b : v;

function werkzeug(M) {
  const CS = M.CrossSection;
  const C = (x, y, r, n = 72) => new CS([kreisPkt(x, y, r, n)]);
  const E = (x, y, rx, ry, n = 96) => new CS([kreisPkt(0, 0, 1, n).map(([a, b]) => [x + a * rx, y + b * ry])]);
  const P = (pts) => new CS([ccw(pts)]);
  const R = (x0, y0, x1, y1) => P([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]);
  const kapsel = (x1, y1, x2, y2, r) => CS.hull([C(x1, y1, r, 40), C(x2, y2, r, 40)]);
  const rund = (cs, r) => r > 0 ? cs.offset(-r, 'Round', 2, 40).offset(r, 'Round', 2, 40).offset(r, 'Round', 2, 40).offset(-r, 'Round', 2, 40) : cs;
  const U = (...a) => CS.union(a);
  // dicker Linienzug (für Geweih u. ä.)
  const strich = (pts, w) => CS.union(pts.slice(1).map((p, i) => kapsel(pts[i][0], pts[i][1], p[0], p[1], w / 2)));
  return { CS, C, E, P, R, kapsel, rund, U, strich };
}

// ---------- Fertige Formen (Rohmaße ~100, werden auf die Größe skaliert) ----------
function rohForm(M, id) {
  const { C, E, P, R, kapsel, rund, U } = werkzeug(M);
  switch (id) {
    case 'stern': {
      const pts = []; for (let i = 0; i < 10; i++) { const r = i % 2 ? 21 : 50, a = Math.PI / 2 + i * Math.PI / 5; pts.push([r * Math.cos(a), r * Math.sin(a)]); }
      return rund(P(pts), 3.5);
    }
    case 'kugel': return U(C(0, 0, 45), R(-9, 40, 9, 52));
    case 'glocke': {
      const h = [[0, 50], [10, 48], [16, 40], [19, 25], [21, 8], [26, -10], [36, -24], [44, -32], [44, -38]];
      return rund(U(P([...h, ...h.slice().reverse().map(([x, y]) => [-x, y])]), C(0, -40, 9)), 3);
    }
    case 'baum': {
      const st = (y0, w, h) => P([[-w, y0], [w, y0], [0, y0 + h]]);
      return rund(U(st(-30, 44, 40), st(-8, 35, 36), st(14, 25, 36), R(-8, -46, 8, -28)), 3);
    }
    case 'schneemann': return rund(U(C(0, -24, 30), C(0, 16, 21), C(0, 44, 14), R(-17, 52, 17, 55), R(-11, 55, 11, 70)), 2);
    case 'lebkuchen': return rund(U(C(0, 34, 15), kapsel(0, 18, 0, -10, 18), kapsel(-10, 8, -36, 18, 8), kapsel(10, 8, 36, 18, 8), kapsel(-9, -16, -22, -46, 9), kapsel(9, -16, 22, -46, 9)), 3);
    case 'engel': {
      const fl = (s) => M.CrossSection.hull([C(s * 12, 10, 6), C(s * 44, 30, 10), C(s * 38, 0, 8), C(s * 20, -8, 6)]);
      return rund(U(C(0, 34, 11), P([[-8, 22], [8, 22], [26, -44], [-26, -44]]), fl(1), fl(-1)), 3);
    }
    case 'faeustling': return rund(U(kapsel(4, 12, 4, -12, 26), kapsel(-20, 4, -34, 26, 10), R(-22, -26, 30, -48)), 4);
    case 'geschenk': return rund(U(R(-38, -44, 38, 24), E(-14, 34, 15, 10), E(14, 34, 15, 10), C(0, 30, 6)), 3);
    case 'tropfen': return M.CrossSection.hull([C(0, -14, 36), C(0, 50, 1.5, 16)]).offset(-1.5, 'Round').offset(1.5, 'Round');
    case 'herz': {
      const pts = []; for (let i = 0; i < 160; i++) { const t = i / 160 * Math.PI * 2; pts.push([16 * Math.sin(t) ** 3 * 3, (13 * Math.cos(t) - 5 * Math.cos(2 * t) - 2 * Math.cos(3 * t) - Math.cos(4 * t)) * 3]); }
      return rund(P(pts), 2);
    }
    case 'ei': return new M.CrossSection([kreisPkt(0, 0, 1, 120).map(([x, y]) => [x * 36 * (1 - 0.18 * y), y * 48])]);
    case 'kuerbis': return rund(U(E(-20, -4, 24, 36), E(20, -4, 24, 36), E(0, -2, 26, 40), R(-5, 30, 6, 48)), 3);
    case 'geist': {
      let g = U(C(0, 12, 34), R(-34, -36, 34, 12));
      for (const x of [-22.7, 0, 22.7]) g = g.subtract(C(x, -42, 11.3));
      return rund(g, 2.5);
    }
    case 'ballon': return rund(U(E(0, 8, 34, 42), P([[-7, -40], [7, -40], [0, -32]]), R(-5, -46, 5, -40)), 2);
    case 'babyflasche': return rund(U(R(-24, -46, 24, 16), R(-17, 16, 17, 24), R(-12, 24, 12, 28), kapsel(0, 30, 0, 44, 9)), 4);
    case 'sprechblase': return rund(U(E(0, 6, 48, 34), P([[-30, -16], [-12, -22], [-36, -42]])), 3);
    case 'totenkopf': return rund(U(C(0, 10, 38), R(-22, -44, 22, -14)), 4);
    case 'bonbon': return rund(P([[-42, 40], [42, 40], [0, -50]]), 9);
    case 'hase': return rund(U(C(0, -18, 31), kapsel(-12, 4, -17, 46, 9.5), kapsel(12, 4, 17, 46, 9.5)), 2);
    case 'katze': return rund(U(C(0, -6, 37), P([[-36, 6], [-30, 46], [-6, 26]]), P([[36, 6], [30, 46], [6, 26]])), 3);
    case 'baer': return rund(U(C(0, -6, 35), C(-28, 26, 13), C(28, 26, 13)), 2);
    case 'kueken': return rund(U(C(0, -6, 40), P([[-4, 32], [0, 46], [6, 34], [12, 44], [12, 30]]), P([[38, 4], [50, 0], [38, -6]])), 2);
    case 'fisch': return rund(U(E(-6, 0, 38, 25), P([[22, 0], [48, 22], [48, -22]])), 3);
    case 'kreis': return C(0, 0, 50);
    case 'oval': return E(0, 0, 36, 50);
    case 'quadrat': return rund(R(-45, -45, 45, 45), 8);
    case 'rechteck': return rund(R(-50, -32, 50, 32), 6);
    case 'sechseck': return rund(new M.CrossSection([kreisPkt(0, 0, 50, 6, Math.PI / 2)]), 4);
    case 'raute': return rund(P([[0, 50], [38, 0], [0, -50], [-38, 0]]), 4);
    case 'wappen': return rund(P([[-42, 45], [42, 45], [42, 0], [30, -25], [0, -50], [-30, -25], [-42, 0]]), 5);
    case 'wolke': return rund(U(C(-26, -6, 20), C(0, 8, 26), C(26, -4, 20), C(-8, -14, 18), C(12, -14, 18)), 3);
  }
  return C(0, 0, 50);
}

// ---------- Deko-Kappen auf der Mutter (Silhouette, Breite ~12 mm, Fuß bei y = 0) ----------
function kappenForm(M, id) {
  const { C, P, R, kapsel, rund, U, strich } = werkzeug(M);
  const loch = (x, y, r = 1.15) => C(x, y, r, 28);
  switch (id) {
    case 'oese': return U(C(0, 6.2, 4.2), R(-2.6, -0.5, 2.6, 3)).subtract(loch(0, 6.2, 2.2));
    case 'stern': {
      const pts = []; for (let i = 0; i < 10; i++) { const r = i % 2 ? 2.9 : 6.6, a = Math.PI / 2 + i * Math.PI / 5; pts.push([r * Math.cos(a), 6.2 + r * Math.sin(a)]); }
      return rund(U(P(pts), R(-2.4, -0.5, 2.4, 2.5)), 0.5).subtract(loch(0, 6.2));
    }
    case 'herz': {
      const pts = []; for (let i = 0; i < 80; i++) { const t = i / 80 * Math.PI * 2; pts.push([16 * Math.sin(t) ** 3 * 0.38, 6 + (13 * Math.cos(t) - 5 * Math.cos(2 * t) - 2 * Math.cos(3 * t) - Math.cos(4 * t)) * 0.38]); }
      return U(P(pts), R(-2.4, -0.5, 2.4, 2.5)).subtract(loch(0, 6.6));
    }
    case 'krone': return U(P([[-6.5, 0], [6.5, 0], [6.5, 3], [7, 8], [3.5, 4.5], [0, 9], [-3.5, 4.5], [-7, 8], [-6.5, 3]]), C(-7, 8.4, 1.2, 20), C(0, 9.5, 1.3, 20), C(7, 8.4, 1.2, 20), R(-6.5, -0.5, 6.5, 0.5)).subtract(loch(0, 4.6, 1.1));
    case 'hasenohren': return U(R(-5.5, -0.5, 5.5, 3.6), kapsel(-2.6, 3, -3.8, 11.5, 1.9), kapsel(2.6, 3, 3.8, 11.5, 1.9)).subtract(loch(0, 2.2, 0.9));
    case 'geweih': return U(R(-3.8, -0.5, 3.8, 3.4),
      strich([[-1.6, 2.6], [-4.5, 7], [-7, 11]], 1.5), strich([[-4.5, 7], [-2.5, 10.5]], 1.3), strich([[-5.8, 9], [-8.5, 8.5]], 1.2),
      strich([[1.6, 2.6], [4.5, 7], [7, 11]], 1.5), strich([[4.5, 7], [2.5, 10.5]], 1.3), strich([[5.8, 9], [8.5, 8.5]], 1.2)).subtract(loch(0, 2.1, 0.85));
    case 'hexenhut': return rund(U(R(-7.5, -0.5, 7.5, 1.6), P([[-4.6, 1.4], [4.6, 1.4], [2.5, 8], [5.5, 11.5], [0.5, 9.5]])), 0.4).subtract(loch(0.3, 5, 1.0));
  }
  return kappenForm(M, 'oese');
}

// ---------- SVG-Pfad (Icons, 24×24) → Ringe ----------
export function svgPfadRinge(d, schritt = 0.35) {
  const toks = d.match(/[a-zA-Z]|-?(?:\d*\.\d+|\d+\.?)(?:e[-+]?\d+)?/g) || [];
  let i = 0, cmd = '', x = 0, y = 0, sx = 0, sy = 0, lcx = 0, lcy = 0, lqx = 0, lqy = 0, prev = '';
  const ringe = []; let cur = [];
  const num = () => parseFloat(toks[i++]);
  const zu = () => { if (cur.length > 2) ringe.push(cur); cur = []; };
  const n = (len) => Math.max(2, Math.min(24, Math.ceil(len / schritt)));
  const kubisch = (x1, y1, x2, y2, x3, y3) => { const k = n(Math.hypot(x3 - x, y3 - y) + Math.hypot(x1 - x, y1 - y)); for (let s = 1; s <= k; s++) { const t = s / k, u = 1 - t; cur.push([u ** 3 * x + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3, u ** 3 * y + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3]); } };
  const quad = (x1, y1, x2, y2) => { const k = n(Math.hypot(x2 - x, y2 - y) + Math.hypot(x1 - x, y1 - y)); for (let s = 1; s <= k; s++) { const t = s / k, u = 1 - t; cur.push([u * u * x + 2 * u * t * x1 + t * t * x2, u * u * y + 2 * u * t * y1 + t * t * y2]); } };
  const bogen = (rx, ry, rot, gross, swp, x2, y2) => {
    if (rx === 0 || ry === 0) { cur.push([x2, y2]); return; }
    const phi = rot * Math.PI / 180, cp = Math.cos(phi), sp = Math.sin(phi);
    const dx = (x - x2) / 2, dy = (y - y2) / 2;
    const x1p = cp * dx + sp * dy, y1p = -sp * dx + cp * dy;
    rx = Math.abs(rx); ry = Math.abs(ry);
    const lam = x1p * x1p / (rx * rx) + y1p * y1p / (ry * ry);
    if (lam > 1) { rx *= Math.sqrt(lam); ry *= Math.sqrt(lam); }
    let f = Math.sqrt(Math.max(0, (rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p) / (rx * rx * y1p * y1p + ry * ry * x1p * x1p)));
    if (gross === swp) f = -f;
    const cxp = f * rx * y1p / ry, cyp = -f * ry * x1p / rx;
    const cx = cp * cxp - sp * cyp + (x + x2) / 2, cy = sp * cxp + cp * cyp + (y + y2) / 2;
    const ang = (ux, uy, vx, vy) => Math.atan2(ux * vy - uy * vx, ux * vx + uy * vy);
    const t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry);
    let dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry);
    if (!swp && dt > 0) dt -= 2 * Math.PI; else if (swp && dt < 0) dt += 2 * Math.PI;
    const k = n(Math.abs(dt) * Math.max(rx, ry));
    for (let s = 1; s <= k; s++) { const t = t1 + dt * s / k; cur.push([cx + rx * Math.cos(t) * cp - ry * Math.sin(t) * sp, cy + rx * Math.cos(t) * sp + ry * Math.sin(t) * cp]); }
  };
  while (i < toks.length) {
    if (/[a-zA-Z]/.test(toks[i])) cmd = toks[i++];
    const rel = cmd === cmd.toLowerCase(), c = cmd.toUpperCase();
    const ox = rel ? x : 0, oy = rel ? y : 0;
    if (c === 'Z') { zu(); x = sx; y = sy; prev = 'Z'; continue; }
    if (i >= toks.length) break;
    switch (c) {
      case 'M': { zu(); x = num() + ox; y = num() + oy; sx = x; sy = y; cur.push([x, y]); cmd = rel ? 'l' : 'L'; break; }
      case 'L': { x = num() + ox; y = num() + oy; cur.push([x, y]); break; }
      case 'H': { x = num() + ox; cur.push([x, y]); break; }
      case 'V': { y = num() + oy; cur.push([x, y]); break; }
      case 'C': { const x1 = num() + ox, y1 = num() + oy, x2 = num() + ox, y2 = num() + oy, x3 = num() + ox, y3 = num() + oy; kubisch(x1, y1, x2, y2, x3, y3); lcx = x2; lcy = y2; x = x3; y = y3; break; }
      case 'S': { const x1 = /[CS]/.test(prev) ? 2 * x - lcx : x, y1 = /[CS]/.test(prev) ? 2 * y - lcy : y; const x2 = num() + ox, y2 = num() + oy, x3 = num() + ox, y3 = num() + oy; kubisch(x1, y1, x2, y2, x3, y3); lcx = x2; lcy = y2; x = x3; y = y3; break; }
      case 'Q': { const x1 = num() + ox, y1 = num() + oy, x2 = num() + ox, y2 = num() + oy; quad(x1, y1, x2, y2); lqx = x1; lqy = y1; x = x2; y = y2; break; }
      case 'T': { const x1 = /[QT]/.test(prev) ? 2 * x - lqx : x, y1 = /[QT]/.test(prev) ? 2 * y - lqy : y; const x2 = num() + ox, y2 = num() + oy; quad(x1, y1, x2, y2); lqx = x1; lqy = y1; x = x2; y = y2; break; }
      case 'A': { const rx = num(), ry = num(), rot = num(), g = num(), s = num(), x2 = num() + ox, y2 = num() + oy; bogen(rx, ry, rot, !!g, !!s, x2, y2); x = x2; y = y2; break; }
      default: i++;
    }
    prev = c;
  }
  zu();
  return ringe;
}

// ---------- Text ----------
function glyphRinge(font, text, em, x0) {
  const ringe = []; let cur = []; let x = 0, y = 0;
  const auf = (px, py) => cur.push([px + x0, -py]);
  const schritte = (d) => Math.max(3, Math.min(14, Math.ceil(d / (em * 0.035))));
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

// Textzeilen als CrossSection, Mitte (0,0), Höhe der Großbuchstaben = 1
function textForm(M, font, text, abstandProzent) {
  const zeilen = String(text || '').split('\n').map(s => s.trim()).filter(Boolean);
  if (!zeilen.length || !font) return null;
  const em = 100;
  const capH = (font.tables.os2 && font.tables.os2.sCapHeight) ? font.tables.os2.sCapHeight / font.unitsPerEm * em : em * 0.7;
  const teile = [];
  zeilen.forEach((z, zi) => {
    let x = 0; const ringe = [];
    const zeichen = [...z];
    zeichen.forEach((ch, i) => {
      ringe.push(...glyphRinge(font, ch, em, x));
      let adv = font.getAdvanceWidth(ch, em);
      if (i < zeichen.length - 1) { try { adv += font.getKerningValue(font.charToGlyph(ch), font.charToGlyph(zeichen[i + 1])) / font.unitsPerEm * em; } catch { } }
      x += adv + abstandProzent / 100 * em;
    });
    if (!ringe.length) return;
    const cs = new M.CrossSection(ringe, 'NonZero');
    const b = cs.bounds();
    teile.push(cs.translate([-(b.min[0] + b.max[0]) / 2, -zi * em * 1.22]));
  });
  if (!teile.length) return null;
  const cs = M.CrossSection.union(teile);
  const b = cs.bounds();
  return cs.translate([0, -(b.min[1] + b.max[1]) / 2]).scale(1 / capH);
}

// Ein Design-Element als CrossSection in mm (Ansicht-Koordinaten der jeweiligen Seite)
export function elementForm(M, el, fonts, icons) {
  const g = (el.groesse ?? 100) / 100;
  let cs = null;
  if (el.typ === 'text') {
    const t = textForm(M, fonts[el.schrift] || fonts.standard, el.text, el.abstand ?? 0);
    if (t) cs = t.scale(11 * g);
  } else if (el.typ === 'icon') {
    const d = el.pfad || (icons && icons[el.icon]);
    if (d) {
      const r = svgPfadRinge(d).map(r => r.map(([x, y]) => [x - 12, 12 - y]));
      if (r.length) cs = new M.CrossSection(r, 'NonZero').scale(22 / 24 * g);
    }
  } else if (el.typ === 'bild' && el.ringe && el.ringe.length) {
    let b = new M.CrossSection(el.ringe, 'EvenOdd');
    const bb = b.bounds(); const w = Math.max(bb.max[0] - bb.min[0], bb.max[1] - bb.min[1]) || 1;
    cs = b.translate([-(bb.min[0] + bb.max[0]) / 2, -(bb.min[1] + bb.max[1]) / 2]).scale(30 / w * g);
  }
  if (!cs || cs.isEmpty()) return null;
  if (el.fett) cs = cs.offset(0.25 * g, 'Round');
  if (el.dicker > 0) cs = cs.offset(el.dicker, 'Round');
  if (el.dreh) cs = cs.rotate(-el.dreh);
  return cs.translate([el.x || 0, el.y || 0]);
}

// ---------- Wölbung: Abstandsfeld + Wandprofil ----------
export function profil(w) {
  const n = 1 + (w.steil ?? 55) / 100 * 4;
  const k = clamp((w.sanft ?? 0) / 100, 0, 1);
  return (u) => {
    u = clamp(u, 0, 1);
    let p;
    if (w.form === 'kugelig') p = Math.sqrt(Math.max(0, 1 - (1 - u) ** 2)) ** (2 - (w.steil ?? 55) / 100 * 1.5);
    else if (w.form === 'schraeg') p = u;
    else if (w.form === 'kissen') p = 0.5 - 0.5 * Math.cos(Math.PI * u);
    else p = 1 - (1 - u) ** n;
    if (k > 0) { const s = u * u * (3 - 2 * u); p = p * (1 - k) + s * k; }
    return p;
  };
}

export function abstandsFeld(polys, breite, prof, g = 0.5) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const seg = [];
  for (const r of polys) for (let i = 0; i < r.length; i++) {
    const a = r[i], b = r[(i + 1) % r.length];
    seg.push(a[0], a[1], b[0], b[1]);
    x0 = Math.min(x0, a[0]); y0 = Math.min(y0, a[1]); x1 = Math.max(x1, a[0]); y1 = Math.max(y1, a[1]);
  }
  if (!seg.length) return { h: () => 0, x0: 0, y0: 0, nx: 2, ny: 2, g, prof: new Float32Array(4), d: new Float32Array(4), dmax: 0 };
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
  const W = Math.max(0.5, Math.min(breite, dmax));
  const pr = new Float32Array(nx * ny);
  for (let k = 0; k < d.length; k++) pr[k] = d[k] > 0 ? prof(d[k] / W) : 0;
  const h = (x, y) => {
    const fx = (x - x0) / g, fy = (y - y0) / g;
    if (fx < 0 || fy < 0 || fx > nx - 1 || fy > ny - 1) return 0;
    const i = Math.min(nx - 2, Math.floor(fx)), j = Math.min(ny - 2, Math.floor(fy));
    const u = fx - i, v = fy - j;
    const a = pr[j * nx + i], b = pr[j * nx + i + 1], c = pr[(j + 1) * nx + i], e = pr[(j + 1) * nx + i + 1];
    return (a * (1 - u) + b * u) * (1 - v) + (c * (1 - u) + e * u) * v;
  };
  return { h, x0, y0, nx, ny, g, prof: pr, d, dmax };
}

// Prisma mit Fase an der Außenkante unten und/oder oben (feine Stufen von 0,1 mm – druckt wie eine glatte Schräge)
function faseKoerper(M, cs, hoehe, fase, unten = true, oben = true) {
  const c = Math.max(0, Math.min(fase || 0, (unten && oben) ? hoehe / 2 - 0.05 : hoehe - 0.3));
  if (c < 0.05) return cs.extrude(hoehe);
  const n = Math.max(2, Math.round(c / 0.1)), teile = [];
  const z0 = unten ? c : 0, z1 = oben ? hoehe - c : hoehe;
  teile.push(cs.extrude(z1 - z0).translate([0, 0, z0]));
  for (let i = 0; i < n; i++) {
    const h = c / n, einzug = c - (i + 0.5) * c / n;
    const ring = cs.offset(-einzug, 'Round', 2, 40);
    if (ring.isEmpty()) continue;
    if (unten) teile.push(ring.extrude(h + 0.001).translate([0, 0, i * h]));
    if (oben) teile.push(ring.extrude(h + 0.001).translate([0, 0, hoehe - (i + 1) * h]));
  }
  return M.Manifold.union(teile);
}

// Exakter Abstand zur Kontur (positiv innen), mit Raster-Beschleunigung der Kanten
function abstandsFunktion(polys) {
  const seg = [];
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const r of polys) for (let i = 0; i < r.length; i++) {
    const a = r[i], b = r[(i + 1) % r.length];
    seg.push([a[0], a[1], b[0], b[1]]);
    x0 = Math.min(x0, a[0]); y0 = Math.min(y0, a[1]); x1 = Math.max(x1, a[0]); y1 = Math.max(y1, a[1]);
  }
  return (px, py) => {
    let best = Infinity, inside = false;
    for (let k = 0; k < seg.length; k++) {
      const [ax, ay, bx, by] = seg[k];
      if ((ay > py) !== (by > py) && px < (bx - ax) * (py - ay) / (by - ay) + ax) inside = !inside;
      const ex = bx - ax, ey = by - ay;
      let t = ((px - ax) * ex + (py - ay) * ey) / (ex * ex + ey * ey || 1);
      t = t < 0 ? 0 : t > 1 ? 1 : t;
      const dx = px - ax - t * ex, dy = py - ay - t * ey;
      const q = dx * dx + dy * dy;
      if (q < best) best = q;
    }
    return inside ? Math.sqrt(best) : 0;
  };
}

// Kuppel als geschlossener Körper: unten z = -1, oben z = hoehe·Profil(Abstand/breite).
// Die Grundfläche ist die echte Kontur (nicht ein Raster) – dadurch bleibt die Kante sauber.
function kuppel(M, bereich, hoehe, breite, prof, kante = 0.6) {
  const polys = bereich.toPolygons();
  const dist = abstandsFunktion(polys);
  let dmax = 0;
  { const b = bereich.bounds(); for (let y = b.min[1]; y <= b.max[1]; y += 1) for (let x = b.min[0]; x <= b.max[0]; x += 1) dmax = Math.max(dmax, dist(x, y)); }
  const W = Math.max(0.5, Math.min(breite, dmax));
  const roh = bereich.extrude(1).translate([0, 0, -1]).refineToLength(kante);
  const k = roh.warp((v) => { if (v[2] > -0.5) v[2] = hoehe * prof(dist(v[0], v[1]) / W); });
  roh.delete();
  return k;
}

// ---------- Gitter (nur für die Vorschau – gedruckt wird es vom Slicer) ----------
function gitterMuster(M, art, dichte, box) {
  const w = 0.45, d = clamp(dichte / 100, 0.05, 0.9);
  const [x0, y0, x1, y1] = box;
  const L = Math.hypot(x1 - x0, y1 - y0) + 8, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const linien = (abst, winkel) => {
    const st = [];
    for (let s = -L / 2; s <= L / 2; s += abst) st.push([[s - w / 2, -L / 2], [s + w / 2, -L / 2], [s + w / 2, L / 2], [s - w / 2, L / 2]]);
    return new M.CrossSection(st).rotate(winkel).translate([cx, cy]);
  };
  const welle = (abst, winkel, amp) => {
    const st = [];
    for (let s = -L / 2; s <= L / 2; s += abst) {
      const a = [], b = [];
      for (let t = -L / 2; t <= L / 2; t += 0.6) { const off = s + amp * Math.sin(t / abst * Math.PI); a.push([off - w / 2, t]); b.push([off + w / 2, t]); }
      st.push([...a, ...b.reverse()]);
    }
    return new M.CrossSection(st, 'NonZero').rotate(winkel).translate([cx, cy]);
  };
  switch (art) {
    case 'raster': { const a = 2 * w / d; return M.CrossSection.union([linien(a, 45), linien(a, -45)]); }
    case 'dreiecke': { const a = 3 * w / d; return M.CrossSection.union([linien(a, 0), linien(a, 60), linien(a, -60)]); }
    case 'kubisch': { const a = 3 * w / d; return M.CrossSection.union([linien(a, 30), linien(a, 90), linien(a, -30)]); }
    case 'waben': case 'waben3d': {
      const r = clamp(2.2 * w / d, 1.2, 12), hx = r * Math.sqrt(3), zellen = [];
      for (let yy = -L / 2, z = 0; yy <= L / 2; yy += r * 1.5, z++)
        for (let xx = -L / 2 + (z % 2) * hx / 2; xx <= L / 2; xx += hx) zellen.push(kreisPkt(cx + xx, cy + yy, r - w / 2 * 1.15, 6, Math.PI / 6));
      const voll = new M.CrossSection([[[cx - L / 2, cy - L / 2], [cx + L / 2, cy - L / 2], [cx + L / 2, cy + L / 2], [cx - L / 2, cy + L / 2]]]);
      const g = voll.subtract(new M.CrossSection(zellen, 'NonZero'));
      return art === 'waben3d' ? g.rotate(15) : g;
    }
    default: { const a = 2 * w / d; return M.CrossSection.union([welle(a, 0, a * 0.35), welle(a, 90, a * 0.35)]); }
  }
}

// ---------- Gewinde ----------
// 2D-Profil: Radius schwankt dreieckig über eine Umdrehung → mit Verdrehung extrudiert ergibt das ein V-Gewinde
function gewindeProfil(M, rAussen, tiefe, extra = 0) {
  const n = 96, pts = [];
  for (let i = 0; i < n; i++) {
    const a = i / n * Math.PI * 2;
    const t = i / n, tri = t < 0.5 ? t * 2 : 2 - t * 2;
    const r = rAussen - tiefe + tiefe * (0.15 + 0.85 * tri) + extra;
    pts.push([r * Math.cos(a), r * Math.sin(a)]);
  }
  return new M.CrossSection([pts]);
}
function gewindeStab(M, rAussen, steigung, laenge, extra = 0) {
  const tiefe = Math.min(1.1, steigung * 0.55);
  const prof = gewindeProfil(M, rAussen, tiefe, extra);
  const wdg = laenge / steigung;
  return prof.extrude(laenge, Math.max(8, Math.ceil(wdg * 32)), -360 * wdg);
}

// ---------- Ringe einer Form auf eine Größe bringen ----------
function aufGroesse(cs, f) {
  const b = cs.bounds();
  const w = b.max[0] - b.min[0], h = b.max[1] - b.min[1];
  let sx, sy;
  if (f.getrennt) { sx = f.breite / w; sy = f.hoehe / h; }
  else sx = sy = f.groesse / Math.max(w, h);
  return cs.translate([-(b.min[0] + b.max[0]) / 2, -(b.min[1] + b.max[1]) / 2]).scale([sx, sy]);
}

// Höchster/tiefster Punkt der Kontur auf der senkrechten Linie x
function konturY(cs, x, oben) {
  let best = oben ? -Infinity : Infinity;
  for (const r of cs.toPolygons()) for (let i = 0; i < r.length; i++) {
    const a = r[i], b = r[(i + 1) % r.length];
    if ((a[0] - x) * (b[0] - x) <= 0 && a[0] !== b[0]) {
      const y = a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]);
      best = oben ? Math.max(best, y) : Math.min(best, y);
    }
  }
  return best;
}
function konturX(cs, y, rechts) {
  let best = rechts ? -Infinity : Infinity;
  for (const r of cs.toPolygons()) for (let i = 0; i < r.length; i++) {
    const a = r[i], b = r[(i + 1) % r.length];
    if ((a[1] - y) * (b[1] - y) <= 0 && a[1] !== b[1]) {
      const x = a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]);
      best = rechts ? Math.max(best, x) : Math.min(best, x);
    }
  }
  return best;
}
// Punkte gleichmäßig entlang einer Kontur (größter Ring), Start oben
function konturPunkte(cs, n, startVersatz) {
  const ringe = cs.toPolygons().sort((a, b) => Math.abs(flaeche(b)) - Math.abs(flaeche(a)));
  const r = ringe[0]; if (!r) return [];
  const len = []; let L = 0;
  for (let i = 0; i < r.length; i++) { const a = r[i], b = r[(i + 1) % r.length]; len.push(L); L += Math.hypot(b[0] - a[0], b[1] - a[1]); }
  // Start: höchster Punkt
  let s0 = 0, ymax = -Infinity; r.forEach((p, i) => { if (p[1] > ymax) { ymax = p[1]; s0 = len[i]; } });
  const pkt = (s) => {
    s = ((s % L) + L) % L;
    for (let i = 0; i < r.length; i++) {
      const a = r[i], b = r[(i + 1) % r.length], l = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (s <= len[i] + l) { const t = l ? (s - len[i]) / l : 0; return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]; }
    }
    return r[0];
  };
  return Array.from({ length: n }, (_, i) => pkt(s0 + L * (startVersatz + i) / n));
}

// ======================================================================
// Alles bauen
// S: Zustand (siehe VORGABEN, dazu vorne/hinten = Elementlisten), fonts: { name: opentype-Font }, icons: { name: Pfad }
// opt: { namen: [..] (Viele Namen → Text des ersten Text-Elements vorne), vorschau: true (Gitter zeigen, nur 1 Name),
//        formen: bool, geformt: bool, eigeneForm: Ringe }
// ======================================================================
export function bauen(M, S, fonts, icons, opt = {}) {
  const F = { ...VORGABEN.form, ...S.form }, V = { ...VORGABEN.verschluss, ...S.verschluss };
  const PL = { ...VORGABEN.platte, ...S.platte }, W = { ...VORGABEN.wand, ...S.wand }, FO = { ...VORGABEN.formen, ...S.formen };
  const { C, R, U } = werkzeug(M);
  const pd = PL.dicke, rb = PL.randBreite, rh = Math.max(PL.randHoehe, pd + 0.4), dd = PL.designDicke;
  const warnungen = [];
  const vorneEl = (S.vorne || []).filter(e => e && e.typ);
  const hintenEl = (S.hinten || []).filter(e => e && e.typ);
  const namen = opt.namen && opt.namen.length ? opt.namen : [null];
  const nameIdx = vorneEl.findIndex(e => e.typ === 'text');
  const elementeFuer = (liste, name) => liste.map((e, i) => (name !== null && liste === vorneEl && i === nameIdx) ? { ...e, text: name } : e);

  // ---------- Umriss ----------
  let O, designVersatz = [0, 0];
  if (F.art === 'datei' && opt.eigeneForm && opt.eigeneForm.length) O = aufGroesse(new M.CrossSection(opt.eigeneForm.map(ccw), 'EvenOdd'), F);
  else if (F.art === 'design') {
    const formen = elementeFuer(vorneEl, namen[0]).map(e => elementForm(M, e, fonts, icons)).filter(Boolean);
    if (!formen.length) throw new Error('Für „Um das Design herum“ zuerst Text, Icon oder Bild hinzufügen.');
    O = M.CrossSection.union(formen).offset(F.randUmDesign + rb, 'Round', 2, 40);
    const aussenRinge = (cs) => cs.toPolygons().filter(r => flaeche(r) > 0);
    O = new M.CrossSection(aussenRinge(O)); // Löcher schließen
    // getrennte Inseln verbinden (erst weich überbrücken, sonst Hülle)
    if (aussenRinge(O).length > 1) O = new M.CrossSection(aussenRinge(O.offset(8, 'Round', 2, 40).offset(-8, 'Round', 2, 40)));
    if (aussenRinge(O).length > 1) O = O.hull();
    const b = O.bounds(); designVersatz = [-(b.min[0] + b.max[0]) / 2, -(b.min[1] + b.max[1]) / 2]; O = O.translate(designVersatz);
  } else O = aufGroesse(rohForm(M, F.id), F);
  if (F.ecken > 0) O = O.offset(-F.ecken, 'Round', 2, 40).offset(F.ecken, 'Round', 2, 40).offset(F.ecken, 'Round', 2, 40).offset(-F.ecken, 'Round', 2, 40);
  // fast symmetrisch → angleichen, damit ein Formenpaar reicht
  const spiegel = O.mirror([1, 0]);
  const abw = (O.subtract(spiegel).area() + spiegel.subtract(O).area()) / O.area();
  let symmetrisch = abw < 0.002;
  if (!symmetrisch && FO.angleichen && abw < 0.04) { O = M.CrossSection.union([O, spiegel]); symmetrisch = true; }
  if (O.isEmpty()) throw new Error('Die Form ist leer.');

  const innen = O.offset(-rb, 'Round', 2, 40);
  if (innen.isEmpty()) throw new Error('Der Rand ist zu breit für diese Größe.');
  const ob = O.bounds();
  const cx = (ob.min[0] + ob.max[0]) / 2;
  const topY = konturY(O, cx, true), botY = konturY(O, cx, false);

  // ---------- Verschluss-Merkmale (Vorderseite, Ansicht-Koordinaten) ----------
  const zungen = [];   // flache Zungen für Clips (Plattendicke), mit Fenster in der Randwand
  let hals = null, schraubeVoll = null, oese = null, oeseLoch = null;
  const magnete = [];
  if (V.art === 'schraube') {
    const D = V.schraubeD, r = D / 2;
    hals = R(cx - r - rb, topY - 3, cx + r + rb, topY + 0.8);
    const y0 = topY - 1;
    const stab = gewindeStab(M, r, V.steigung, V.schraubeL + 0.8 + 1);
    schraubeVoll = stab.rotate([-90, 0, 0]).translate([cx, y0, 0]);
  } else {
    const ro = 3.6;
    const cy = topY + ro * 0.55;
    oese = M.CrossSection.hull([C(cx, cy, ro, 40), C(cx, topY - ro, ro * 0.9, 32)]);
    oeseLoch = C(cx, cy, 1.6, 28);
  }
  const zunge = (x, y, nx, ny) => {
    // Zunge zeigt in Richtung (nx, ny) nach außen
    const w = 5, l = 3.2, ang = Math.atan2(ny, nx) * 180 / Math.PI;
    return R(-1.2 - rb, -w / 2, l, w / 2).rotate(ang).translate([x, y]);
  };
  if (V.art === 'clips' || (V.art === 'schraube')) {
    zungen.push({ cs: zunge(cx, botY, 0, -1), x: cx, y: botY, nx: 0, ny: -1 });
    if (V.art === 'clips' || V.seitenClips) {
      const my = (ob.min[1] + ob.max[1]) / 2;
      const lx = konturX(O, my, false), rx = konturX(O, my, true);
      zungen.push({ cs: zunge(lx, my, -1, 0), x: lx, y: my, nx: -1, ny: 0 });
      zungen.push({ cs: zunge(rx, my, 1, 0), x: rx, y: my, nx: 1, ny: 0 });
    }
  }
  if (V.art === 'magnete') {
    const rB = V.magnetD / 2 + 1.2;
    const bahn = O.offset(-(rb + rB - 0.6), 'Round');
    for (const [x, y] of konturPunkte(bahn, clamp(Math.round(V.magnetN), 2, 8), 0.5)) magnete.push({ x, y, r: rB });
  }

  // Merkmale spiegeln (Rückseite)
  const sp = (cs) => cs ? cs.mirror([1, 0]) : null;

  // ---------- eine Hälfte bauen ----------
  const haelfte = (seite, elemente) => {
    elemente = elemente || [];
    const hinten = seite === 'hinten';
    const Oh = hinten ? O.mirror([1, 0]) : O;
    const innenH = hinten ? innen.mirror([1, 0]) : innen;
    const halsH = hinten ? sp(hals) : hals;
    const oeseH = hinten ? sp(oese) : oese, lochH = hinten ? sp(oeseLoch) : oeseLoch;
    const zungenH = zungen.map(z => hinten ? sp(z.cs) : z.cs);
    const magH = magnete.map(m => ({ ...m, x: hinten ? -m.x : m.x }));
    const O2 = halsH ? M.CrossSection.union([Oh, halsH]) : Oh;
    // Fenster in der Randwand an den Zungen
    const fenster = zungenH.length ? M.CrossSection.union(zungenH) : null;
    let randRing = O2.subtract(O2.offset(-rb, 'Round', 2, 40));
    if (fenster) randRing = randRing.subtract(fenster);
    const halb = O2.offset(-rb / 2, 'Round', 2, 40);
    let randAussen = randRing.subtract(halb), randInnen = randRing.intersect(halb);
    let platteCS = O2.subtract(randRing);
    if (fenster) platteCS = M.CrossSection.union([platteCS, fenster]);
    if (lochH) { platteCS = platteCS.subtract(lochH); }
    // Magnet-Sockel
    let sockelCS = null, taschen = null;
    if (magH.length) {
      sockelCS = M.CrossSection.union(magH.map(m => C(m.x, m.y, m.r, 40)));
      taschen = M.CrossSection.union(magH.map(m => C(m.x, m.y, V.magnetD / 2 + 0.15, 40)));
    }
    // Wölbungsbereich (ohne Sockel)
    // Lippe zwischen Nut und Mulde: hier liegt die Platte in der Unterform auf (wie im Original ~2 mm)
    let wBereich = innenH.offset(-(FO.randSpiel + 1.8), 'Round', 2, 40);
    if (wBereich.isEmpty()) wBereich = innenH.offset(-0.4, 'Round');
    if (sockelCS) wBereich = wBereich.subtract(sockelCS.offset(1.2, 'Round'));
    const prof = profil(W);
    const feld = abstandsFeld(wBereich.toPolygons(), W.rundung, prof);

    const teile = [];
    // Platte
    let platte = platteCS.extrude(pd);
    if (opt.vorschau && PL.muster !== 'massiv') {
      const bb = platteCS.bounds();
      const muster = gitterMuster(M, PL.muster, PL.dichte, [bb.min[0], bb.min[1], bb.max[0], bb.max[1]]);
      const wandRing = platteCS.subtract(platteCS.offset(-1.2, 'Round'));
      platte = M.CrossSection.union([platteCS.intersect(muster), wandRing]).extrude(pd);
    }
    teile.push({ name: 'Platte', rolle: 'platte', m: platte });
    // Rand (innere Hälfte wahlweise in Plattenfarbe)
    let aussen = randAussen.extrude(rh), innenW = randInnen.extrude(rh);
    if (oeseH) aussen = M.Manifold.union([aussen, oeseH.subtract(O2.offset(-rb)).subtract(lochH).extrude(Math.max(1.2, pd))]);
    if (sockelCS) {
      const sk = sockelCS.extrude(rh).subtract(taschen.extrude(V.magnetH + 0.2).translate([0, 0, -0.01]));
      innenW = M.Manifold.union([innenW, sk]);
      platte = platte.subtract(taschen.extrude(V.magnetH + 0.2).translate([0, 0, -0.01]));
      teile[0].m = platte;
    }
    if (schraubeVoll) {
      const D = V.schraubeD;
      const box = (zmin, zmax) => M.Manifold.cube([D * 4, (V.schraubeL + 6) * 2, zmax - zmin]).translate([cx - D * 2, topY - 6, zmin]);
      let h = hinten ? schraubeVoll.intersect(box(-D, 0)).rotate([0, 180, 0]) : schraubeVoll.intersect(box(0, D));
      aussen = M.Manifold.union([aussen, h]);
    }
    teile.push({ name: 'Rand außen', rolle: 'rand', m: aussen });
    teile.push({ name: 'Rand innen', rolle: 'randInnen', m: innenW });
    // Design-Elemente (erhaben auf der Platte)
    let frei = O2.offset(-rb - 0.3, 'Round');
    if (magH.length) frei = frei.subtract(M.CrossSection.union(magH.map(m => C(m.x, m.y, m.r + 0.4, 40))));
    // Bezugspunkt der Elemente: der Punkt mit dem meisten Platz in der Fläche (bei Sternen die Mitte)
    let px = seite === 'vorne' ? designVersatz[0] : 0, py = seite === 'vorne' ? designVersatz[1] : 0;
    if (F.einpassen && F.art !== 'design') {
      const pf = abstandsFeld(innenH.toPolygons(), 1, () => 1, 1.0);
      let best = -1;
      for (let k = 0; k < pf.d.length; k++) {
        const x = pf.x0 + (k % pf.nx) * pf.g, y = pf.y0 + Math.floor(k / pf.nx) * pf.g;
        const v = pf.d[k] - 0.02 * Math.hypot(x, y);
        if (v > best) { best = v; px = x; py = y; }
      }
      if (Math.hypot(px, py) <= 1.5) px = py = 0;
    }
    const setzen = (e, s) => ({ ...e, x: px + (e.x || 0) * s, y: py + (e.y || 0) * s, groesse: (e.groesse ?? 100) * s, dicker: (e.dicker || 0) * s });
    const orig = elemente;
    elemente = orig.map(e => setzen(e, 1));
    let roh = elemente.map(e => elementForm(M, e, fonts, icons));
    // Design automatisch einpassen: alles gemeinsam verkleinern, bis es in die Fläche passt
    let massstab = 1;
    if (F.einpassen && F.art !== 'design' && roh.some(Boolean)) {
      const ziel = innenH.offset(-0.8, 'Round');
      const passt = (liste) => { const u = M.CrossSection.union(liste.filter(Boolean)); const a = u.area(); return a <= 0 || u.subtract(ziel).area() < a * 0.004; };
      for (let k = 0; k < 18 && !passt(roh); k++) {
        massstab *= 0.92;
        elemente = orig.map(e => setzen(e, massstab));
        roh = elemente.map(e => elementForm(M, e, fonts, icons));
      }
    }
    const formen = roh.map(f => f ? f.intersect(frei) : null);
    for (let i = 0; i < elemente.length; i++) {
      let f = formen[i]; if (!f || f.isEmpty()) continue;
      for (let j = i + 1; j < formen.length; j++) if (formen[j] && (elemente[j].hoehe || 0) === (elemente[i].hoehe || 0)) f = f.subtract(formen[j]);
      if (f.isEmpty()) continue;
      const e = elemente[i], z0 = pd + (e.hoehe || 0);
      let fm = f;
      if (opt.vorschau && (e.aussehen === 'gitter' || (PL.designGitter && e.aussehen !== 'massiv'))) {
        const bb = f.bounds();
        const muster = gitterMuster(M, PL.muster === 'massiv' ? 'raster' : PL.muster, PL.designDichte, [bb.min[0], bb.min[1], bb.max[0], bb.max[1]]);
        fm = M.CrossSection.union([f.intersect(muster), f.subtract(f.offset(-0.9, 'Round'))]);
      }
      teile.push({ name: elementName(e), rolle: 'design', el: i, fil: e.fil, gitter: e.aussehen === 'gitter' || (PL.designGitter && e.aussehen !== 'massiv'), m: fm.extrude(dd).translate([0, 0, z0]) });
    }
    return { seite, teile, feld, O2, wBereich, platteCS, randRing, sockelCS, halsH, oeseH, massstab };
  };

  const vorne = namen.map(n => ({ name: n, ...haelfte('vorne', elementeFuer(vorneEl, n)) }));
  const hintenEine = haelfte('hinten', hintenEl);
  const hintenH = namen.map(n => ({ name: n, ...hintenEine }));

  // ---------- Mutter, Kappe, Clips ----------
  const extras = [];
  if (V.art === 'schraube') {
    const D = V.schraubeD, r = D / 2, L = V.schraubeL;
    const hoeheM = L + 1.6;
    const sechs = new M.CrossSection([kreisPkt(0, 0, (D + 3) / Math.sqrt(3), 6, 0)]);
    let mutter = sechs.extrude(hoeheM);
    const innenG = gewindeStab(M, r, V.steigung, L + 0.4, V.mutterSpiel).translate([0, 0, -0.01]);
    const fase = M.Manifold.cylinder(0.6, r + V.mutterSpiel + 0.5, r + V.mutterSpiel - 0.1, 48).translate([0, 0, -0.01]);
    mutter = mutter.subtract(innenG).subtract(fase);
    const kappe = kappenForm(M, V.kappe).extrude(3, 1, 0, [1, 1], true).rotate([90, 0, 0]).translate([0, 0, hoeheM - 0.6]);
    extras.push({ name: 'Mutter', rolle: 'mutter', m: mutter });
    extras.push({ name: 'Kappe ' + (KAPPEN[V.kappe] || ''), rolle: 'kappe', m: kappe });
  }
  if (zungen.length) {
    const gz = 2 * pd + 2 * V.clipSpiel, li = 3.2 + 0.4, wand = 1.1, b = 4.4;
    const aussen = R(-gz / 2 - wand, 0, gz / 2 + wand, li + wand);
    const schlitz = R(-gz / 2, wand, gz / 2, li + wand + 1);
    const nase = U(R(-gz / 2 - 0.01, li + wand - 0.5, -gz / 2 + 0.35, li + wand), R(gz / 2 - 0.35, li + wand - 0.5, gz / 2 + 0.01, li + wand));
    const clipCS = M.CrossSection.union([aussen.subtract(schlitz), nase]);
    zungen.forEach((z, i) => extras.push({ name: 'Clip ' + (i + 1), rolle: 'clip', m: clipCS.extrude(b), zunge: z }));
  }

  // ---------- Pressformen ----------
  const pressformen = [];
  if (opt.formen) {
    const paar = (h, titel) => {
      // Druck-Koordinaten der Unterform: Umriss gespiegelt (Sichtseite liegt nach unten)
      const m = (cs) => cs.mirror([1, 0]);
      const T = W.tiefe;
      const Zt = FO.boden + T + pd + FO.plattenSpiel;
      const lipZ = Zt - pd - FO.plattenSpiel;
      const huelle = M.CrossSection.union([h.O2, ...(h.oeseH ? [h.oeseH] : []), ...zungen.map((z, i) => h.seite === 'hinten' ? z.cs.mirror([1, 0]) : z.cs)]);
      const Fu = m(huelle).offset(FO.randSpiel + FO.wand, 'Round', 2, 40);
      let unter = faseKoerper(M, Fu, Zt, FO.fase, true, true);
      const tasche = m(huelle).offset(FO.plattenSpiel, 'Round').extrude(pd + FO.plattenSpiel + 2).translate([0, 0, lipZ]);
      let nutCS = h.randRing; if (h.sockelCS) nutCS = M.CrossSection.union([nutCS, h.sockelCS]);
      const nut = m(nutCS).offset(FO.randSpiel, 'Round').extrude(rh + FO.randSpiel + 2).translate([0, 0, Zt - rh - FO.randSpiel]);
            const mulde = kuppel(M, m(h.wBereich), T, W.rundung, profil(W)).mirror([0, 0, 1]).translate([0, 0, lipZ]);
      unter = unter.subtract(tasche).subtract(nut).subtract(mulde);
      // Kanal für die halbe Schraube und Design-Teile am Rand
      if (h.halsH) {
        const D = V.schraubeD;
        const kanal = m(R(cx - D / 2 - 0.6, topY - 2, cx + D / 2 + 0.6, topY + V.schraubeL + 3)).extrude(D / 2 + 1.2).translate([0, 0, Zt - D / 2 - 0.6]);
        unter = unter.subtract(h.seite === 'hinten' ? kanal.mirror([1, 0, 0]) : kanal);
      }
      // Oberform: wird zum Pressen umgedreht → im Druck nicht gespiegelt
      const innenS = h.wBereich.offset(-pd, 'Round');
            const Fo = huelle.offset(FO.randSpiel + FO.wand, 'Round', 2, 40);
      const ober = M.Manifold.union([faseKoerper(M, Fo, FO.sockel, Math.min(FO.fase, FO.sockel - 0.6), true, false), kuppel(M, innenS, Math.max(1, T - pd - dd * 0.5), Math.max(1, W.rundung - pd), profil(W)).translate([0, 0, FO.sockel])]);
      pressformen.push({ name: 'Unterform' + titel, rolle: 'formen', m: unter });
      pressformen.push({ name: 'Oberform' + titel, rolle: 'formen', m: ober });
    };
    const zwei = FO.eigene && !symmetrisch;
    paar(vorne[0], zwei ? ' vorne' : '');
    if (zwei) paar(hintenH[0], ' hinten');
  }

  if (PL.muster !== 'massiv' && pd < 0.6) warnungen.push('Platte sehr dünn – das Gitter hält evtl. nicht');
  if (W.tiefe > Math.min(ob.max[0] - ob.min[0], ob.max[1] - ob.min[1]) * 0.28) warnungen.push('tiefe Wölbung – langsam und gleichmäßig erwärmen');
  const randD = rh;
  return {
    vorne, hinten: hintenH, extras, pressformen, symmetrisch, warnungen,
    masse: [ob.max[0] - ob.min[0], (V.art === 'schraube' ? topY + V.schraubeL + 1 : ob.max[1]) - ob.min[1], 2 * (W.tiefe + pd + dd) + 0 * randD],
    umriss: O.toPolygons(), cx, topY, botY,
  };
}

export function elementName(e) {
  if (e.typ === 'text') return 'Text ' + String(e.text || '').split('\n')[0].slice(0, 20);
  if (e.typ === 'icon') return 'Icon ' + (e.icon || '');
  return 'Bild';
}

// Teil „geformt“: z += Tiefe · Profil (nur innerhalb des Wölbungsbereichs)
export function formen(m, feld, tiefe) {
  if (!m) return null;
  const r = m.refineToLength(1.4);
  return r.warp((v) => { v[2] += tiefe * feld.h(v[0], v[1]); });
}

// Manifold → Float32Array (Dreiecke, nicht indiziert)
export function dreiecke(m) {
  const mesh = m.getMesh();
  const np = mesh.numProp, vp = mesh.vertProperties, tv = mesh.triVerts;
  const out = new Float32Array(tv.length * 3);
  for (let i = 0; i < tv.length; i++) { const k = tv[i] * np; out[3 * i] = vp[k]; out[3 * i + 1] = vp[k + 1]; out[3 * i + 2] = vp[k + 2]; }
  return out;
}

// Umriss einer fertigen Form für die Auswahl-Kacheln
export function formUmriss(M, id, groesse = 30) {
  return aufGroesse(rohForm(M, id), { groesse, getrennt: false }).toPolygons();
}
export function kappenUmriss(M, id) { return kappenForm(M, id).toPolygons(); }
