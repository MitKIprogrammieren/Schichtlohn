// Lichtwerk – Geometrie der Projektionslampen (Manifold, läuft im Browser und in Node)
// Koordinaten: x nach rechts, y nach oben (Vorderansicht), z zum Betrachter. Vorderseite bei z = tiefe,
// Rückwand bei z = 0. Die KAPPLAKE (Ø 35 mm, 10 mm hoch, Diffusor ab) sitzt in einem Klemmring.

export const KAPPLAKE = { d: 35, h: 10 };

export const FORMEN = {
  rechteck: 'Rechteck', haus: 'Haus', pfeil_l: 'Pfeil links', pfeil_r: 'Pfeil rechts', doppelpfeil: 'Doppelpfeil',
  sechseck: 'Sechseck', sprechblase: 'Sprechblase', wolke: 'Wolke',
};

export const ZIELE = {
  auto: 'Automatisch', decke: 'Decke', wand_hinten: 'Wand dahinter', wand_links: 'Wand links', wand_rechts: 'Wand rechts', senkrecht: 'Gerade raus',
};

export const MOTIVE = {
  stern: 'Stern', sterne: 'Sterne', stern6: 'Stern 6-zackig', herz: 'Herz', herzen: 'Herzen', mond: 'Mond', sonne: 'Sonne',
  wolke: 'Wolke', blitz: 'Blitz', krone: 'Krone', pfote: 'Pfote', mondsterne: 'Mond mit Sternen',
};

export function makeLampe(wasm) {
  const { Manifold, CrossSection: C } = wasm;
  const istLeer = cs => !cs || cs.isEmpty() || cs.area() < 1e-6;

  // ---------- kleine Vektorrechnung ----------
  const v = (x, y, z) => [x, y, z];
  const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const mul = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const norm = a => { const l = Math.hypot(...a) || 1; return mul(a, 1 / l); };

  // ---------- Formen ----------
  function form(L) {
    const W = +L.breite, H = +L.hoehe;
    let pts, feld, lp, curved = null, kantenNamen = null;
    const R = (a, b, c, d) => [a, b, c, d];
    switch (L.form) {
      case 'haus': {
        const win = Math.min(60, Math.max(15, +L.dach || 35)) * Math.PI / 180;
        let rh = Math.tan(win) * W / 2;
        rh = Math.min(rh, H * 0.6);
        const hb = H - rh;
        pts = [[-W / 2, 0], [W / 2, 0], [W / 2, hb], [0, H], [-W / 2, hb]];
        feld = R(-W / 2, 0, W / 2, hb); lp = [0, Math.max(KAPPLAKE.d / 2 + 6, hb * 0.5)];
        kantenNamen = ['Unten', 'Rechts', 'Dach rechts', 'Dach links', 'Links'];
        break;
      }
      case 'pfeil_r': case 'pfeil_l': {
        const k = Math.min(H * 0.5, W * 0.35);
        pts = [[-W / 2, 0], [W / 2 - k, 0], [W / 2, H / 2], [W / 2 - k, H], [-W / 2, H]];
        feld = R(-W / 2, 0, W / 2 - k * 0.35, H); lp = [-k * 0.3, H / 2];
        kantenNamen = ['Unten', 'Spitze unten', 'Spitze oben', 'Oben', 'Hinten'];
        if (L.form === 'pfeil_l') {
          pts = pts.map(([x, y]) => [-x, y]).reverse();
          feld = R(-feld[2], feld[1], -feld[0], feld[3]); lp = [-lp[0], lp[1]];
          kantenNamen = ['Oben', 'Spitze oben', 'Spitze unten', 'Unten', 'Hinten'];
        }
        break;
      }
      case 'doppelpfeil': {
        const k = Math.min(H * 0.5, W * 0.25);
        pts = [[-W / 2 + k, 0], [W / 2 - k, 0], [W / 2, H / 2], [W / 2 - k, H], [-W / 2 + k, H], [-W / 2, H / 2]];
        feld = R(-W / 2 + k * 0.35, 0, W / 2 - k * 0.35, H); lp = [0, H / 2];
        kantenNamen = ['Unten', 'Spitze rechts unten', 'Spitze rechts oben', 'Oben', 'Spitze links oben', 'Spitze links unten'];
        break;
      }
      case 'sechseck': {
        pts = []; for (let i = 0; i < 6; i++) { const a = i * Math.PI / 3; pts.push([Math.cos(a) * W / 2, H / 2 + Math.sin(a) * H / 2]); }
        feld = R(-W / 4, 0, W / 4, H); lp = [0, H / 2];
        kantenNamen = ['Schräge rechts oben', 'Oben', 'Schräge links oben', 'Schräge links unten', 'Unten', 'Schräge rechts unten'];
        break;
      }
      case 'sprechblase': {
        const hs = Math.min(H * 0.22, 22);
        pts = [[-W / 2, hs], [-W * 0.22, hs], [-W * 0.34, 0], [-W * 0.06, hs], [W / 2, hs], [W / 2, H], [-W / 2, H]];
        feld = R(-W / 2, hs, W / 2, H); lp = [0, hs + (H - hs) / 2];
        kantenNamen = ['Unten links', 'Zipfel', 'Zipfel innen', 'Unten', 'Rechts', 'Oben', 'Links'];
        break;
      }
      case 'wolke': {
        const rb = H * 0.22;
        let cs = C.union([
          C.square([W - 2 * rb, H * 0.45 - 2 * rb], true).offset(rb, 'Round', 2, 48).translate([0, H * 0.225]),
          C.circle(H * 0.3, 64).translate([-W * 0.25, H * 0.42]),
          C.circle(H * 0.4, 64).translate([W * 0.02, H * 0.58]),
          C.circle(H * 0.28, 64).translate([W * 0.28, H * 0.42]),
        ]);
        const b = cs.bounds();
        cs = cs.translate([-(b.min[0] + b.max[0]) / 2, -b.min[1]]).scale([W / (b.max[0] - b.min[0]), H / (b.max[1] - b.min[1])]);
        curved = cs;
        pts = [[-W / 2 + rb, 0], [W / 2 - rb, 0]]; // nur die gerade Unterkante ist eine Projektionsfläche
        feld = R(-W * 0.32, H * 0.12, W * 0.32, H * 0.8); lp = [0, H * 0.4];
        kantenNamen = ['Unten'];
        break;
      }
      default: {
        pts = [[-W / 2, 0], [W / 2, 0], [W / 2, H], [-W / 2, H]];
        feld = R(-W / 2, 0, W / 2, H); lp = [0, H / 2];
        kantenNamen = ['Unten', 'Rechts', 'Oben', 'Links'];
      }
    }
    if (L.lampeY !== undefined && L.lampeY !== '' && !isNaN(+L.lampeY)) lp = [lp[0], +L.lampeY];
    return { pts, feld, lp, curved, kantenNamen };
  }

  function umriss(L, f) {
    const r = Math.max(0, +L.ecken || 0);
    let cs = f.curved || new C([f.pts], 'NonZero');
    if (r > 0.05 && !f.curved) cs = cs.offset(-r, 'Round', 2, 48).offset(r, 'Round', 2, 48);
    return cs;
  }

  // Projektionsflächen = gerade Kanten des Umrisses
  function flaechen(L) {
    const f = form(L), out = [], gesehen = {};
    const n = f.curved ? 1 : f.pts.length;
    for (let i = 0; i < n; i++) {
      const A = f.pts[i], B = f.pts[(i + 1) % f.pts.length];
      const len = Math.hypot(B[0] - A[0], B[1] - A[1]);
      if (len < 18) continue;
      const nx = (B[1] - A[1]) / len, ny = -(B[0] - A[0]) / len;
      let name = (f.kantenNamen && f.kantenNamen[i]) || `Fläche ${i + 1}`;
      if (gesehen[name]) name += ' ' + (++gesehen[name]); else gesehen[name] = 1;
      out.push({ key: name, name, A, B, len, n: [nx, ny] });
    }
    return out;
  }

  // ---------- Motive (Grundgröße ca. 100 mm) ----------
  function sternCS(r1, r2, z = 5, dreh = 90) {
    const p = []; for (let i = 0; i < 2 * z; i++) { const a = (dreh + i * 180 / z) * Math.PI / 180, r = i % 2 ? r2 : r1; p.push([Math.cos(a) * r, Math.sin(a) * r]); }
    return new C([p], 'NonZero');
  }
  function herzCS(s = 3) {
    const p = []; for (let i = 0; i < 96; i++) { const t = i / 96 * 2 * Math.PI; p.push([16 * Math.sin(t) ** 3 * s, (13 * Math.cos(t) - 5 * Math.cos(2 * t) - 2 * Math.cos(3 * t) - Math.cos(4 * t)) * s]); }
    return new C([p], 'NonZero');
  }
  const kreis = (r, x = 0, y = 0) => C.circle(r, 64).translate([x, y]);
  const MOTIV_CS = {
    stern: () => sternCS(50, 21),
    stern6: () => sternCS(50, 27, 6),
    sterne: () => C.union([sternCS(40, 17).translate([-22, 10]), sternCS(22, 9).translate([30, 28]), sternCS(16, 7).translate([28, -26])]),
    herz: () => herzCS(3),
    herzen: () => C.union([herzCS(2.4).translate([-18, 0]), herzCS(1.5).translate([30, 22]), herzCS(1.1).translate([30, -22])]),
    mond: () => kreis(50).subtract(kreis(44, 26, 14)),
    mondsterne: () => C.union([kreis(42).subtract(kreis(37, 22, 12)), sternCS(16, 7).translate([44, 34]), sternCS(10, 4.5).translate([58, -4]), sternCS(8, 3.5).translate([30, 60])]),
    sonne: () => {
      const s = [kreis(26)];
      for (let i = 0; i < 12; i++) { const a = i * Math.PI / 6, b = 0.13; s.push(new C([[[Math.cos(a - b) * 32, Math.sin(a - b) * 32], [Math.cos(a) * 50, Math.sin(a) * 50], [Math.cos(a + b) * 32, Math.sin(a + b) * 32]]], 'NonZero')); }
      return C.union(s);
    },
    wolke: () => C.union([C.square([80, 24], true).offset(12, 'Round', 2, 48).translate([0, -6]), kreis(22, -18, 10), kreis(28, 12, 16)]),
    blitz: () => new C([[[10, 50], [-24, 2], [-2, 2], [-14, -50], [26, 8], [4, 8], [22, 50]]], 'NonZero'),
    krone: () => C.union([new C([[[-45, -25], [45, -25], [50, 30], [25, 5], [0, 40], [-25, 5], [-50, 30]]], 'NonZero'), kreis(6, -50, 34), kreis(6, 0, 44), kreis(6, 50, 34)]),
    pfote: () => {
      const e = []; for (let i = 0; i < 64; i++) { const t = i / 64 * 2 * Math.PI; e.push([Math.cos(t) * 26, -14 + Math.sin(t) * 21]); }
      return C.union([new C([e], 'NonZero'), kreis(11, -30, 18), kreis(12, -11, 36), kreis(12, 11, 36), kreis(11, 30, 18)]);
    },
  };

  // ---------- Text ----------
  function pfadZuPolys(path) {
    const polys = []; let cur = [], px = 0, py = 0; const N = 8;
    for (const c of path.commands) {
      if (c.type === 'M') { if (cur.length > 2) polys.push(cur); cur = [[c.x, c.y]]; px = c.x; py = c.y; }
      else if (c.type === 'L') { cur.push([c.x, c.y]); px = c.x; py = c.y; }
      else if (c.type === 'Q') { for (let i = 1; i <= N; i++) { const t = i / N, u = 1 - t; cur.push([u * u * px + 2 * u * t * c.x1 + t * t * c.x, u * u * py + 2 * u * t * c.y1 + t * t * c.y]); } px = c.x; py = c.y; }
      else if (c.type === 'C') { for (let i = 1; i <= N; i++) { const t = i / N, u = 1 - t; cur.push([u * u * u * px + 3 * u * u * t * c.x1 + 3 * u * t * t * c.x2 + t * t * t * c.x, u * u * u * py + 3 * u * u * t * c.y1 + 3 * u * t * t * c.y2 + t * t * t * c.y]); } px = c.x; py = c.y; }
      else if (c.type === 'Z') { if (cur.length > 2) polys.push(cur); cur = []; }
    }
    if (cur.length > 2) polys.push(cur);
    return polys;
  }
  function textCS(font, s, abstand = 0) {
    s = String(s || '').trim();
    if (!s || !font) return null;
    const zeilen = s.split(/\s*\|\s*|\n/).filter(Boolean);
    const em = 100, teile = [];
    zeilen.forEach((z, i) => {
      let polys;
      if (abstand) {
        polys = []; let x = 0;
        for (const ch of z) { const g = font.charToGlyph(ch); polys.push(...pfadZuPolys(g.getPath(x, 0, em))); x += g.advanceWidth * em / font.unitsPerEm + abstand * em / 100; }
      } else polys = pfadZuPolys(font.getPath(z, 0, 0, em));
      polys = polys.map(pl => pl.map(([x, y]) => [x, -y - i * em * 1.15]));
      if (!polys.length) return;
      let cs = new C(polys, 'NonZero');
      const b = cs.bounds();
      teile.push(cs.translate([-(b.min[0] + b.max[0]) / 2, 0]));
    });
    return teile.length ? C.union(teile) : null;
  }

  // Inhalt einer Fläche → CrossSection, zentriert, Grundgröße beliebig
  function inhaltCS(inh, fonts, svgs) {
    if (!inh || !inh.typ || inh.typ === 'leer') return null;
    let cs = null;
    if (inh.typ === 'text') cs = textCS(fonts[inh.schrift] || fonts._standard, inh.text, +inh.abstand || 0);
    else if (inh.typ === 'motiv' && MOTIV_CS[inh.motiv]) cs = MOTIV_CS[inh.motiv]();
    else if (inh.typ === 'svg' && svgs && svgs[inh.svg]) cs = new C(svgs[inh.svg], 'EvenOdd');
    else if (inh.typ === 'textmotiv') {
      const t = textCS(fonts[inh.schrift] || fonts._standard, inh.text, +inh.abstand || 0);
      const m = MOTIV_CS[inh.motiv] ? MOTIV_CS[inh.motiv]() : null;
      if (t && m) {
        const bt = t.bounds(), bm = m.bounds();
        const h = bt.max[1] - bt.min[1], hm = bm.max[1] - bm.min[1];
        const ms = m.scale([h * 1.1 / hm, h * 1.1 / hm]); const bms = ms.bounds();
        const lt = bt.max[0] - bt.min[0], lm = bms.max[0] - bms.min[0], gap = h * 0.25;
        cs = C.union([t.translate([-(lm + gap) / 2, 0]), ms.translate([(lt + gap) / 2 - (bms.min[0] + bms.max[0]) / 2, (bt.min[1] + bt.max[1]) / 2 - (bms.min[1] + bms.max[1]) / 2])]);
      } else cs = t || m;
    }
    if (istLeer(cs)) return null;
    if (inh.drehen) cs = cs.rotate(+inh.drehen);
    const b = cs.bounds();
    return cs.translate([-(b.min[0] + b.max[0]) / 2, -(b.min[1] + b.max[1]) / 2]);
  }

  // Schablonenstege: Inseln (z. B. im O, A, B) bekommen einen Steg nach oben, damit sie nicht herausfallen
  function schablone(cs, steg) {
    const polys = cs.toPolygons();
    const b = cs.bounds(), stege = [];
    const flaeche = p => { let a = 0; for (let i = 0; i < p.length; i++) { const [x1, y1] = p[i], [x2, y2] = p[(i + 1) % p.length]; a += x1 * y2 - x2 * y1; } return a / 2; };
    for (const p of polys) {
      if (flaeche(p) >= 0) continue; // nur Löcher (im Uhrzeigersinn)
      let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
      for (const [x, y] of p) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
      const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
      stege.push(C.square([steg, b.max[1] - cy + steg * 2]).translate([cx - steg / 2, cy]));
    }
    return stege.length ? cs.subtract(C.union(stege)) : cs;
  }

  // ---------- Ziele ----------
  function zielFrame(ziel, n3, Lp, L, E) {
    let m, d;
    const wand = L.montage === 'wand';
    if (ziel === 'decke') { m = v(0, 1, 0); d = +E.abstandDecke || 1000; }
    else if (ziel === 'wand_links') { m = v(-1, 0, 0); d = +E.abstandSeite || 800; }
    else if (ziel === 'wand_rechts') { m = v(1, 0, 0); d = +E.abstandSeite || 800; }
    else if (ziel === 'wand_hinten') { m = v(0, 0, -1); d = wand ? Lp[2] + 2 : (+E.abstandHinten || 300); }
    else { m = n3; d = +E.abstandGerade || 500; }
    let right, up;
    if (Math.abs(m[1]) > 0.5) {
      right = norm(sub(v(1, 0, 0), mul(m, m[0])));
      // Decke: Buchstaben-Oberkante zeigt zum Betrachter (+z), Boden: vom Betrachter weg
      up = norm(cross(right, m)); if ((m[1] > 0) !== (up[2] > 0)) up = mul(up, -1);
    } else {
      up = norm(sub(v(0, 1, 0), mul(m, m[1])));
      right = norm(cross(m, up));
    }
    return { m, d, right, up };
  }
  function autoZiel(n3, L) {
    if (L.montage === 'wand') return 'wand_hinten';
    if (n3[1] > 0.3) return 'decke';
    if (n3[0] < -0.7) return 'wand_links';
    if (n3[0] > 0.7) return 'wand_rechts';
    return null; // Unterseite: steht auf dem Tisch
  }

  // ---------- Hauptfunktion ----------
  function baue(L, E, fonts, svgs) {
    E = E || {};
    const warn = [];
    const f = form(L);
    const D = Math.max(25, +L.tiefe || 45);
    const tw = Math.max(1.2, +E.wand || 1.6), tf = Math.max(1.2, +E.front || 2.0);
    const spiel = +E.spiel || 0.25;
    const wandMontage = L.montage === 'wand';
    const aussen = umriss(L, f);
    const innen = aussen.offset(-tw, 'Round', 2, 48);
    const r = Math.max(0, +L.ecken || 0);

    // Lampenpunkt (LED, Diffusor abgenommen)
    const ringH = 8, ringW = 1.6, ri = KAPPLAKE.d / 2 + spiel;
    const Lp = wandMontage ? v(f.lp[0], f.lp[1], D - tf - 9) : v(f.lp[0], f.lp[1], 9);
    const lampeRaum = C.circle(ri + ringW, 64).translate(f.lp);
    if (!istLeer(lampeRaum.subtract(innen))) warn.push('Die Lampe passt nicht ganz hinein – Form größer machen oder Lampenhöhe ändern.');

    let gehaeuse = Manifold.extrude(aussen, D).subtract(Manifold.extrude(innen, D - tf));
    const licht = [], schnitte = [], projektionen = [];
    const fuell = L.fuellung !== 'offen';

    // --- Vorderseite ---
    let fcs = inhaltCS(L.front, fonts, svgs);
    if (fcs) {
      const rand = Math.max(+E.rand || 6, r + 3);
      let [x0, y0, x1, y1] = f.feld;
      x0 += rand; y0 += rand; x1 -= rand; y1 -= rand;
      if (wandMontage) { // Mitte ist innen von der Lampe belegt → Inhalt darüber oder darunter
        const oben = y1 - (f.lp[1] + ri + 6), unten = (f.lp[1] - ri - 6) - y0;
        if (Math.max(oben, unten) > 12) { if (oben >= unten) y0 = f.lp[1] + ri + 6; else y1 = f.lp[1] - ri - 6; }
      }
      const b = fcs.bounds(), w = b.max[0] - b.min[0], h = b.max[1] - b.min[1];
      const groesse = Math.min(1, (+L.front.groesse || 100) / 100);
      const s = Math.min((x1 - x0) / w, (y1 - y0) / h) * groesse;
      if (s > 0) {
        fcs = fcs.scale([s, s]).translate([(x0 + x1) / 2, (y0 + y1) / 2]).intersect(innen.offset(-1, 'Round'));
        if (!istLeer(fcs)) {
          const k = Manifold.extrude(fcs, tf).translate([0, 0, D - tf]);
          gehaeuse = gehaeuse.subtract(k);
          licht.push(k);
        }
      } else warn.push('Vorderseite: zu wenig Platz für den Inhalt.');
    }

    // --- Projektionsflächen ---
    const z0 = 8, z1 = D - tf - 3;
    for (const fl of flaechen(L)) {
      const cfg = (L.flaechen || {})[fl.key];
      if (!cfg) continue;
      const ics = inhaltCS(cfg, fonts, svgs);
      if (!ics) continue;
      const n3 = v(fl.n[0], fl.n[1], 0);
      const ziel = !cfg.ziel || cfg.ziel === 'auto' ? autoZiel(n3, L) : cfg.ziel;
      if (!ziel) { warn.push(`${fl.name}: Die Lampe steht auf dieser Fläche – bitte ein Ziel wählen oder Wandmontage nehmen.`); continue; }
      const Z = zielFrame(ziel, n3, Lp, L, E);
      let right = Z.right; if (cfg.spiegeln) right = mul(right, -1);
      const up = Z.up;
      // nutzbares Rechteck auf der Wand (außen)
      const rand = r + (+E.rand || 6);
      let s0 = rand, s1 = fl.len - rand, za = z0, zb = z1;
      if (Z.m[2] < -0.5) zb = Math.min(zb, Lp[2] - 4);
      if (Z.m[2] > 0.5) za = Math.max(za, Lp[2] + 4);
      // nur dort schneiden, wo die LED noch kräftig hinleuchtet (Abstrahlwinkel)
      { const kk = Math.tan((90 - Math.min(85, Math.max(30, +E.lichtWinkel || 80))) * Math.PI / 180);
        const rho = Math.max(...[s0, s1].map(s => Math.hypot(fl.A[0] + (fl.B[0] - fl.A[0]) / fl.len * s - Lp[0], fl.A[1] + (fl.B[1] - fl.A[1]) / fl.len * s - Lp[1])));
        if (wandMontage) zb = Math.min(zb, Lp[2] - rho * kk); else za = Math.max(za, Lp[2] + rho * kk); }
      if (s1 - s0 < 8 || zb - za < 8) { warn.push(`${fl.name}: Fläche zu klein für dieses Ziel.`); continue; }
      const tan = [(fl.B[0] - fl.A[0]) / fl.len, (fl.B[1] - fl.A[1]) / fl.len];
      const wandPunkt = (s, z) => v(fl.A[0] + tan[0] * s, fl.A[1] + tan[1] * s, z);
      const F = add(Lp, mul(Z.m, Z.d));
      const proj = P => { const dir = sub(P, Lp), dm = dot(dir, Z.m); if (dm <= 1e-6) return null; const X = add(Lp, mul(dir, Z.d / dm)), q = sub(X, F); return [dot(q, right), dot(q, up)]; };
      const ecken = [[s0, za], [s1, za], [s1, zb], [s0, zb]].map(([s, z]) => proj(wandPunkt(s, z)));
      const mitteP = wandPunkt((s0 + s1) / 2, (za + zb) / 2), c = proj(mitteP);
      if (ecken.some(e => !e) || !c) { warn.push(`${fl.name}: Fläche zeigt nicht zum Ziel „${ZIELE[ziel]}“.`); continue; }
      // größtes Rechteck des Inhalts im (konvexen) Viereck um c
      const ib = ics.bounds(), cw = ib.max[0] - ib.min[0], ch = ib.max[1] - ib.min[1];
      let fl2 = 0; for (let i = 0; i < 4; i++) { const a = ecken[i], b2 = ecken[(i + 1) % 4]; fl2 += a[0] * b2[1] - b2[0] * a[1]; }
      const sg = Math.sign(fl2) || 1;
      const drin = p => ecken.every((a, i) => { const b2 = ecken[(i + 1) % 4]; return sg * ((b2[0] - a[0]) * (p[1] - a[1]) - (b2[1] - a[1]) * (p[0] - a[0])) >= 0; });
      let lo = 0, hi = 1e4 / Math.max(cw, ch);
      for (let it = 0; it < 50; it++) { const s = (lo + hi) / 2, hw = s * cw / 2, hh = s * ch / 2; if ([[-hw, -hh], [hw, -hh], [hw, hh], [-hw, hh]].every(([x, y]) => drin([c[0] + x, c[1] + y]))) lo = s; else hi = s; }
      const groesse = Math.min(1, (+cfg.groesse || 100) / 100);
      const sk = lo * groesse;
      if (sk <= 0) { warn.push(`${fl.name}: kein Platz.`); continue; }
      let pcs = ics.scale([sk, sk]);
      const verh = Z.d / Math.max(1, dot(sub(mitteP, Lp), Z.m)); // Vergrößerung Wand → Ziel
      if (!fuell || cfg.schablone) pcs = schablone(pcs, Math.max(0.9, +E.steg || 1.0) * verh);
      pcs = pcs.translate(c);
      projektionen.push({ name: fl.name, F, right, up, m: Z.m, polys: pcs.toPolygons(), lampe: Lp });
      // Lichtkegel: Inhalt auf der Zielebene, Strahlen laufen zur LED zusammen
      let e1 = right, e2 = up, ics2 = pcs;
      if (dot(cross(e1, e2), Z.m) > 0) { e2 = mul(up, -1); ics2 = pcs.mirror([0, 1]); }
      const e3 = cross(e1, e2);
      const kegel = Manifold.extrude(ics2, Z.d - 2, 0, 0, [2 / Z.d, 2 / Z.d])
        .transform([e1[0], e1[1], e1[2], 0, e2[0], e2[1], e2[2], 0, e3[0], e3[1], e3[2], 0, F[0], F[1], F[2], 1]);
      const nA = [fl.n[0], fl.n[1]];
      const streifen = new C([[
        [fl.A[0] - nA[0] * (tw + 0.6), fl.A[1] - nA[1] * (tw + 0.6)], [fl.B[0] - nA[0] * (tw + 0.6), fl.B[1] - nA[1] * (tw + 0.6)],
        [fl.B[0] + nA[0] * 2, fl.B[1] + nA[1] * 2], [fl.A[0] + nA[0] * 2, fl.A[1] + nA[1] * 2]]], 'NonZero');
      const schnitt = kegel.intersect(Manifold.extrude(streifen, D + 2).translate([0, 0, -1])).intersect(Manifold.extrude(aussen, D - tf));
      if (schnitt.isEmpty()) { warn.push(`${fl.name}: Schnitt leer.`); continue; }
      schnitte.push(schnitt);
    }
    if (schnitte.length) {
      const alle = Manifold.union(schnitte);
      const wandTeil = alle.intersect(gehaeuse);
      gehaeuse = gehaeuse.subtract(alle);
      if (fuell) licht.push(wandTeil);
    }

    // --- Lampenring ---
    const ringCS = C.circle(ri + ringW, 96).subtract(C.circle(ri, 96)).subtract(C.square([8, ri + ringW + 2], false).translate([-4, -(ri + ringW + 1)]));
    const nasen = Manifold.union([0, 120, 240].map(a => Manifold.extrude(C.circle(0.7, 16).translate([ri, 0]), 1.6).rotate([0, 0, a + 30])));
    const ring = (z, nachVorn) => {
      let m = Manifold.extrude(ringCS, ringH).add(nasen.translate([0, 0, nachVorn ? ringH - 1.6 : 0]));
      return m.translate([f.lp[0], f.lp[1], z]);
    };

    // --- Rückwand ---
    const tb = 2.0;
    let rueck = Manifold.extrude(aussen, tb).translate([0, 0, -tb]);
    const steck = innen.offset(-spiel, 'Round', 2, 48);
    rueck = rueck.add(Manifold.extrude(steck.subtract(steck.offset(-1.6, 'Round', 2, 48)), 5));
    // Kabelschlitz unten mittig
    const bb = aussen.bounds();
    const kx = f.lp[0];
    rueck = rueck.subtract(Manifold.cube([6, 8, 20]).translate([kx - 3, bb.min[1] - 2, -tb - 5]));
    if (wandMontage) {
      gehaeuse = gehaeuse.add(ring(D - tf - ringH, false).intersect(Manifold.extrude(innen, D)));
      // zwei Schraublöcher mit Senkung von innen
      const dx = Math.min(30, (bb.max[0] - bb.min[0]) / 2 - tw - 10);
      for (const sx of [-1, 1]) {
        const p = [f.lp[0] + sx * dx, f.lp[1]];
        const loch = Manifold.cylinder(tb + 2, 2.2, 2.2, 32).translate([p[0], p[1], -tb - 1]).add(Manifold.cylinder(2.3, 2.2, 4.4, 32).translate([p[0], p[1], -2.3 + 0.01]));
        rueck = rueck.subtract(loch);
      }
    } else {
      rueck = rueck.add(ring(0, true));
      // Kabel von der Lampe nach unten durch die Rückwand
      rueck = rueck.subtract(Manifold.cube([5, Math.max(1, f.lp[1] - bb.min[1] + 2), tb + 2]).translate([kx - 2.5, bb.min[1] - 2, -tb - 1]));
    }

    const lichtM = licht.length ? Manifold.union(licht) : null;
    return { gehaeuse, licht: lichtM && !lichtM.isEmpty() ? lichtM : null, rueck, projektionen, warnungen: warn, lampe: Lp, tiefe: D, form: f, aussen };
  }

  return { baue, flaechen, form, autoZiel };
}

// ---------- Export ----------
export function meshDaten(m) {
  const mesh = m.getMesh();
  const np = mesh.numProp, vp = mesh.vertProperties, n = vp.length / np;
  const pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) { pos[i * 3] = vp[i * np]; pos[i * 3 + 1] = vp[i * np + 1]; pos[i * 3 + 2] = vp[i * np + 2]; }
  return { pos, idx: new Uint32Array(mesh.triVerts) };
}

export function stl(teile) {
  let tris = 0; for (const t of teile) tris += t.idx.length / 3;
  const buf = new ArrayBuffer(84 + tris * 50), dv = new DataView(buf);
  let o = 84; dv.setUint32(80, tris, true);
  for (const { pos, idx } of teile) for (let i = 0; i < idx.length; i += 3) {
    o += 12;
    for (let k = 0; k < 3; k++) { const j = idx[i + k] * 3; dv.setFloat32(o, pos[j], true); dv.setFloat32(o + 4, pos[j + 1], true); dv.setFloat32(o + 8, pos[j + 2], true); o += 12; }
    o += 2;
  }
  return new Uint8Array(buf);
}

// Bambu-Studio-3MF: objekte = [{name, x, y, teile:[{name, mesh, extruder}]}]
export function bambu3mf(objekte, zipSync, strToU8, mitte = [175, 160], titel = 'Lichtwerk') {
  const f = v => +v.toFixed(5);
  const esc = s => String(s).replace(/[<>&"]/g, c => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' }[c]));
  const uuid = (a, b) => `${a.toString(16).padStart(8, '0')}-61cb-4c03-9d28-${b.toString(16).padStart(12, '0')}`;
  const files = {};
  let sub = 1, top = '', build = '', cfg = '', plate = '', rels = '';
  const datum = new Date().toISOString().slice(0, 10);
  objekte.forEach((ob, n) => {
    const pfad = `/3D/Objects/object_${n + 1}.model`;
    let res = '', comps = '', parts = '';
    for (const t of ob.teile) {
      const { pos, idx } = t.mesh;
      const vs = [], tr = [];
      for (let i = 0; i < pos.length; i += 3) vs.push(`<vertex x="${f(pos[i])}" y="${f(pos[i + 1])}" z="${f(pos[i + 2])}"/>`);
      for (let i = 0; i < idx.length; i += 3) tr.push(`<triangle v1="${idx[i]}" v2="${idx[i + 1]}" v3="${idx[i + 2]}"/>`);
      res += `  <object id="${sub}" p:UUID="${uuid(0x10000 + sub, sub)}" type="model">\n   <mesh>\n    <vertices>\n${vs.join('\n')}\n    </vertices>\n    <triangles>\n${tr.join('\n')}\n    </triangles>\n   </mesh>\n  </object>\n`;
      comps += `    <component p:path="${pfad}" objectid="${sub}" p:UUID="${uuid(0x20000 + sub, sub)}" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n`;
      parts += `    <part id="${sub}" subtype="normal_part">\n      <metadata key="name" value="${esc(t.name)}"/>\n      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n      <metadata key="extruder" value="${t.extruder}"/>\n      <mesh_stat face_count="${idx.length / 3}" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n    </part>\n`;
      sub++;
    }
    files[pfad.slice(1)] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n <metadata name="BambuStudio:3mfVersion">1</metadata>\n <resources>\n${res} </resources>\n <build/>\n</model>\n`);
    rels += ` <Relationship Target="${pfad}" Id="rel-${n + 1}" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n`;
    const oid = 10000 + n;
    top += `  <object id="${oid}" p:UUID="${uuid(n + 1, oid)}" type="model">\n   <components>\n${comps}   </components>\n  </object>\n`;
    build += `  <item objectid="${oid}" p:UUID="${uuid(0x30000 + n, oid)}" transform="1 0 0 0 1 0 0 0 1 ${f(mitte[0] + ob.x)} ${f(mitte[1] + ob.y)} 0" printable="1"/>\n`;
    cfg += `  <object id="${oid}">\n    <metadata key="name" value="${esc(ob.name)}"/>\n    <metadata key="extruder" value="1"/>\n${parts}  </object>\n`;
    plate += `    <model_instance>\n      <metadata key="object_id" value="${oid}"/>\n      <metadata key="instance_id" value="0"/>\n      <metadata key="identify_id" value="${100 + n}"/>\n    </model_instance>\n`;
  });
  files['3D/3dmodel.model'] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="de-DE" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">
 <metadata name="Application">BambuStudio-02.04.00.70</metadata>
 <metadata name="BambuStudio:3mfVersion">1</metadata>
 <metadata name="CreationDate">${datum}</metadata>
 <metadata name="ModificationDate">${datum}</metadata>
 <metadata name="Title">${esc(titel)}</metadata>
 <resources>
${top} </resources>
 <build p:UUID="2c7c17d8-22b5-4d84-8835-1976022ea369">
${build} </build>
</model>
`);
  files['3D/_rels/3dmodel.model.rels'] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n${rels}</Relationships>\n`);
  files['Metadata/model_settings.config'] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<config>\n${cfg}  <plate>\n    <metadata key="plater_id" value="1"/>\n    <metadata key="plater_name" value="${esc(titel)}"/>\n    <metadata key="locked" value="false"/>\n${plate}  </plate>\n  <assemble>\n  </assemble>\n</config>\n`);
  files['[Content_Types].xml'] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n <Default Extension="png" ContentType="image/png"/>\n <Default Extension="config" ContentType="text/xml"/>\n</Types>`);
  files['_rels/.rels'] = strToU8(`<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n</Relationships>`);
  return zipSync(files, { level: 6 });
}
