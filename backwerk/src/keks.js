// Backwerk – Geometrie der Lebkuchen-Anhänger (Manifold, läuft im Browser und in Node)
// Entwurfseinheiten: Figur ohne Mütze etwa 100 Einheiten hoch, y nach oben. Am Ende wird auf die
// gewünschte Höhe in mm skaliert. Der Teig liegt flach auf dem Druckbett (z = 0), alle Verzierungen
// sitzen oben drauf und sind eigene Teile je Farbe.

export const OPTIONEN = {
  schrift: { fett: 'Fett', rund: 'Rund', hand: 'Handschrift', serif: 'Klassische Serifen' },
  muetze: { weihnacht: 'Weihnachtsmütze', winter: 'Wintermütze', keine: 'Keine Mütze' },
  deko: { blume: 'Blume und Schleife', fliege: 'Fliege', schal: 'Kuscheliger Schal', herz: 'Zuckerherz', stechpalme: 'Stechpalmenzweig', schneeflocke: 'Schneeflocke', geschenk: 'Geschenk', nichts: 'Nur Zuckerguss' },
  gesicht: { laecheln: 'Süßes Lächeln', zwinkern: 'Zwinkern', froh: 'Fröhliche Augen', staunen: 'Staunen' },
  figur: { klassisch: 'Klassisch', mollig: 'Mollig' },
  richtung: { rechts: 'Rechts', links: 'Links' },
  guss: { wolken: 'Bauschige Wolken', muscheln: 'Spritz-Muscheln', perlen: 'Perlen', wellen: 'Wellenlinie', buendchen: 'Einfache Bündchen', keiner: 'Keiner' },
  gussOrt: { beide: 'Hände und Füße', haende: 'Nur Hände', fuesse: 'Nur Füße' },
  strick: { zopf: 'Zopfmuster', rippen: 'Feine Rippen', glatt: 'Glatt' },
  bommel: { flausch: 'Flauschiger Bommel', rund: 'Runder Bommel', keiner: 'Kein Bommel' },
  krempe: { gerollt: 'Gerollte Krempe', wellen: 'Gewellter Rand', flach: 'Flaches Band' },
  schalMuster: { streifen: 'Streifen', punkte: 'Punkte', flocke: 'Schneeflocke', uni: 'Uni' },
  knoepfe: { gummi: 'Gummidrops', flach: 'Flache Knöpfe', herzen: 'Zuckerherzen', keine: 'Keine Knöpfe' },
  palette: { vier: 'Vier Farben', fuenf: 'Fünf Farben', zwei: 'Zwei Farben', eine: 'Eine Farbe' },
  qualitaet: { hoch: 'Hoch', mittel: 'Mittel', entwurf: 'Entwurf' },
};

export const FARBEN = { teig: 'Teig', guss: 'Zuckerguss', rot: 'Bonbon', gruen: 'Blatt', tinte: 'Tinte' };

export const STANDARD = {
  name: 'Noel', jahr: '2026', schrift: 'fett', zahlenSchrift: 'fett',
  muetze: 'weihnacht', deko: 'blume', gesicht: 'laecheln', figur: 'mollig', richtung: 'rechts',
  guss: 'wolken', gussGroesse: 110, gussBreite: 2.2, gussOrt: 'beide',
  strick: 'zopf', bommel: 'flausch', krempe: 'gerollt',
  dekoGroesse: 100, schalMuster: 'streifen', knoepfe: 'gummi', baeckchen: true, glanz: true,
  hoehe: 110, dicke: 3.6, detail: 1.2, spritz: 1.6, oese: true, loch: 4,
  palette: 'vier', farben: { teig: '#B66C35', guss: '#FFF1DA', rot: '#BD263C', gruen: '#245B48', tinte: '#2A2324' },
  slots: { teig: 1, guss: 2, rot: 3, gruen: 4, tinte: 5 },
  namensGroesse: 100, schriftStaerke: 0.22, kante: 1.0, qualitaet: 'hoch',
};

export function makeKeks(wasm) {
  const { Manifold, CrossSection: C } = wasm;
  const leer = cs => !cs || cs.isEmpty() || cs.area() < 1e-4;
  let SEG = 64;

  // ---------- 2D-Bausteine (Entwurfseinheiten) ----------
  const kreis = (x, y, r) => C.circle(Math.max(r, 0.01), SEG).translate([x, y]);
  const ellipse = (x, y, rx, ry, dreh = 0) => C.circle(1, SEG).scale([rx, ry]).rotate(dreh).translate([x, y]);
  const kapsel = (a, b, r) => C.hull([kreis(a[0], a[1], r), kreis(b[0], b[1], r)]);
  const vereinige = l => { l = l.filter(c => !leer(c)); return l.length ? C.union(l) : null; };
  const poly = pts => new C([pts], 'NonZero');
  const eckig = (cx, cy, w, h, r = 0, dreh = 0) => {
    r = Math.min(r, w / 2 - 0.01, h / 2 - 0.01);
    let c = C.square([w - 2 * r, h - 2 * r], true);
    if (r > 0) c = c.offset(r, 'Round', 2, SEG);
    return c.rotate(dreh).translate([cx, cy]);
  };
  function linie(pts, w) {
    const r = w / 2, t = [];
    for (let i = 0; i < pts.length - 1; i++) t.push(kapsel(pts[i], pts[i + 1], r));
    if (pts.length === 1) t.push(kreis(pts[0][0], pts[0][1], r));
    return vereinige(t);
  }
  const bez = (p0, p1, p2, p3, n = 16) => Array.from({ length: n + 1 }, (_, i) => {
    const t = i / n, u = 1 - t;
    return [0, 1].map(k => u * u * u * p0[k] + 3 * u * u * t * p1[k] + 3 * u * t * t * p2[k] + t * t * t * p3[k]);
  });
  const bogen = (cx, cy, r, a0, a1, n = 20) => Array.from({ length: n + 1 }, (_, i) => {
    const a = (a0 + (a1 - a0) * i / n) * Math.PI / 180;
    return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  });
  const herz = (cx, cy, s, dreh = 0) => {
    const spitze = kreis(0, -0.95, 0.06);
    return C.union([C.hull([kreis(-0.48, 0.2, 0.52), spitze]), C.hull([kreis(0.48, 0.2, 0.52), spitze])]).scale([s, s]).rotate(dreh).translate([cx, cy]);
  };
  const blatt = (cx, cy, l, b, dreh) => { // Stechpalmenblatt mit Zacken
    const kern = ellipse(0, 0, l / 2, b / 2);
    const zacken = [];
    for (const sx of [-1, 1]) for (const k of [-0.55, 0, 0.55]) zacken.push(kreis(k * l / 2 + l * 0.12, sx * b * 0.62, b * 0.28));
    let c = kern.subtract(C.union(zacken)).add(ellipse(0, 0, l * 0.5, b * 0.18));
    return c.rotate(dreh).translate([cx, cy]);
  };
  const blattRund = (cx, cy, l, b, dreh) => { // spitzes Blatt (Linse) mit Länge l, Breite b
    const R = (l * l / 4 + b * b / 4) / b, d = R - b / 2;
    return C.intersection([kreis(0, -d, R), kreis(0, d, R)]).rotate(dreh).translate([cx, cy]);
  };
  function flocke(cx, cy, r, w) {
    const t = [];
    for (let i = 0; i < 6; i++) {
      const a = i * 60, rad = a * Math.PI / 180, ca = Math.cos(rad), sa = Math.sin(rad);
      t.push(linie([[0, 0], [r * ca, r * sa]], w));
      const m = [r * 0.6 * ca, r * 0.6 * sa];
      for (const d of [-40, 40]) { const b = (a + 180 + d) * Math.PI / 180; t.push(linie([m, [m[0] - r * 0.3 * Math.cos(b + Math.PI), m[1] - r * 0.3 * Math.sin(b + Math.PI)]], w * 0.85)); }
    }
    return vereinige(t).translate([cx, cy]);
  }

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
  function textCS(font, s, sperren = 0) {
    s = String(s || '').trim();
    if (!s || !font) return null;
    let polys;
    if (sperren) { polys = []; let x = 0; for (const ch of s) { const g = font.charToGlyph(ch); polys.push(...pfadZuPolys(g.getPath(x, 0, 100))); x += g.advanceWidth * 100 / font.unitsPerEm + sperren * 100; } }
    else polys = pfadZuPolys(font.getPath(s, 0, 0, 100));
    polys = polys.map(pl => pl.map(([x, y]) => [x, -y]));
    if (!polys.length) return null;
    return new C(polys, 'NonZero');
  }
  // Text in ein Feld (Mitte cx,cy; Breite w, Höhe h) einpassen; Höhe der Großbuchstaben füllt h
  function textFeld(font, s, cx, cy, w, h, dreh = 0, sperren = 0) {
    const t = textCS(font, s, sperren); if (!t) return null;
    const b = t.bounds(), tw = b.max[0] - b.min[0], th = b.max[1] - b.min[1];
    const k = Math.min(w / tw, h / th);
    return t.translate([-(b.min[0] + b.max[0]) / 2, -(b.min[1] + b.max[1]) / 2]).scale([k, k]).rotate(dreh).translate([cx, cy]);
  }

  // ---------- Figur ----------
  function figurMasse(K) {
    // Maße aus der Original-3MF (mm bei 110 mm Höhe, Mitte des Anhängers bei 0), in 2,5-mm-Schritten nachgemessen:
    // Kopf r 19 bei y 15, Arme waagerecht bis x ±41, Bauch ±19,5, Beine mit runden Füßen (r 11,6) bis ±28, Schritt bei y −38
    const m = K.figur === 'mollig', k = m ? 1 : 0.9;
    return {
      kopf: { c: [0, 15], r: 19 },
      rumpf: { c: [0, -12.5], rx: 19.5 * k, ry: 15 },
      arme: [-1, 1].map(s => ({ a: [s * 12, -5.5], ra: 8.5 * k, b: [s * 31.1, -3.75], r: 10 * k, s })),
      beine: [-1, 1].map(s => ({ a: [s * 9.6, -26], b: [s * 16.3, -46.5], ra: 9.8 * k, r: 11.6 * (m ? 1 : 0.94), s })),
    };
  }

  function muetze(K, F) {
    const dir = K.richtung === 'links' ? -1 : 1;
    const { c, r } = F.kopf, yb = c[1] + r * 0.78;          // Krempe sitzt oben auf dem Kopf (wie im Original)
    const kw = r * 2.05, kh = r * 0.48, kipp = -dir * 6.6;
    const teile = { koerper: null, krempe: null, bommel: null, oben: null, rillen: null, namensFeld: null };
    let krempe;
    if (K.krempe === 'wellen') {
      krempe = eckig(0, yb + kh * 0.1, kw, kh * 0.8, kh * 0.3);
      const z = []; const n = 9;
      for (let i = 0; i < n; i++) z.push(kreis(-kw / 2 + kw * (i + 0.5) / n, yb - kh * 0.28, kw / n * 0.62));
      krempe = krempe.add(C.union(z));
    } else if (K.krempe === 'flach') krempe = eckig(0, yb, kw, kh * 0.9, kh * 0.18);
    else krempe = eckig(0, yb, kw, kh, kh * 0.5);
    const dreh = c2 => c2 && c2.translate([0, -yb]).rotate(kipp).translate([0, yb]);
    krempe = dreh(krempe);
    const oberkante = yb + kh / 2;
    let koerper, bommelPos;
    if (K.muetze === 'winter') {
      koerper = C.intersection([ellipse(0, oberkante - 2, r * 1.12, r * 0.85), eckig(0, oberkante + r, r * 3, r * 2.1)]);
      koerper = koerper.add(eckig(0, oberkante - 1, r * 2.24, 3, 1));
      bommelPos = [-dir * r * 0.5, oberkante - 2 + r * 0.8];
      if (K.strick !== 'glatt') {
        const rl = [];
        for (let i = -2; i <= 2; i++) {
          const x = i * r * 0.42;
          if (K.strick === 'zopf') {
            const pts = []; for (let k = 0; k <= 24; k++) { const y = oberkante + k * r * 1.1 / 24; pts.push([x + Math.sin(k / 24 * Math.PI * 4) * r * 0.07, y]); }
            rl.push(linie(pts, r * 0.07));
          } else rl.push(linie([[x, oberkante], [x, oberkante + r * 1.2]], r * 0.05));
        }
        teile.rillen = vereinige(rl);
      }
    } else {
      // Umriss der Zipfelmütze aus dem Original (relativ zur Kopfmitte, r = 19): Spitze fällt zur Seite, darunter eine Kerbe
      const q = r / 19, P = ([x, y]) => [x * q, c[1] + (y - 15) * q];
      const pts = [[-17.5, 31.5], [-16.1, 34.8], [-13.6, 41.5], [-11, 45.6], [-7.5, 48.6], [-4.5, 50.1], [-0.5, 50.6], [3.5, 50.3], [7.2, 49.5], [10.5, 48.1], [13.0, 46.5],
        [15.4, 44.6], [17.2, 43.1], [18.8, 41.2], [19.7, 39.8], [20.4, 38.2], [18.9, 36.8], [16.8, 37.9], [14.7, 39.0], [12.5, 40.2], [10.5, 41.1], [9.6, 38.5], [9.7, 33.1]].map(P);
      koerper = poly(pts.map(([x, y]) => [x * dir, y]));
      bommelPos = [dir * 23.6 * r / 19, c[1] + (35.4 - 15) * r / 19];
    }
    koerper = dreh(koerper);
    const br = r * (K.muetze === 'winter' ? 0.34 : 0.32);
    let bommel = null;
    if (K.bommel === 'flausch') {
      const z = [kreis(0, 0, br * 0.78)];
      for (let i = 0; i < 9; i++) { const a = i * 40 * Math.PI / 180; z.push(kreis(Math.cos(a) * br * 0.72, Math.sin(a) * br * 0.72, br * 0.33)); }
      bommel = C.union(z).translate(bommelPos);
    } else if (K.bommel === 'rund') bommel = kreis(bommelPos[0], bommelPos[1], br);
    if (bommel) bommel = dreh(bommel);
    teile.koerper = koerper; teile.krempe = krempe; teile.bommel = bommel;
    teile.namensFeld = { cx: 0, cy: yb + (K.krempe === 'wellen' ? kh * 0.12 : 0), w: kw * 0.74, h: kh * 0.56, dreh: kipp };
    if (teile.rillen) teile.rillen = dreh(teile.rillen);
    return teile;
  }

  // ---------- Zuckerguss an Händen und Füßen ----------
  function gussMuster(K, mitte, quer, laenge, w) {
    // mitte: Punkt, quer: Einheitsvektor entlang der Linie, laenge: Linienlänge
    const n = [-quer[1], quer[0]], amp = w * 0.9;
    const P = (u, v) => [mitte[0] + quer[0] * u + n[0] * v, mitte[1] + quer[1] * u + n[1] * v];
    const halb = laenge / 2;
    switch (K.guss) {
      case 'wellen': { const pts = []; for (let i = 0; i <= 40; i++) { const u = -halb + laenge * i / 40; pts.push(P(u, Math.sin(i / 40 * Math.PI * 3) * amp)); } return linie(pts, w); }
      case 'wolken': { const t = [], rr = w * 1.5, k = Math.max(2, Math.round(laenge / (rr * 1.5)) + 1); for (let i = 0; i < k; i++) { const u = -halb + laenge * i / (k - 1); t.push(kreis(...P(u, (i % 2 ? 0.4 : -0.4) * rr * 0.3), rr)); } return vereinige(t); }
      case 'muscheln': { const t = [], k = 3, l = laenge / k; for (let i = 0; i < k; i++) { const u0 = -halb + l * i; t.push(C.hull([kreis(...P(u0 + l * 0.32, 0), w * 0.85), kreis(...P(u0 + l * 0.95, 0), w * 0.25)])); } return vereinige(t); }
      case 'perlen': { const t = [], k = 4; for (let i = 0; i < k; i++) { const u = -halb + laenge * (i + 0.5) / k; t.push(kreis(...P(u, 0), w * 0.75)); } return vereinige(t); }
      case 'buendchen': return linie([P(-halb, 0), P(halb, 0)], w);
      default: return null;
    }
  }

  // ---------- Deko auf der Brust ----------
  function brustDeko(K, F, w) {
    const y = K.deko === 'blume' ? 0 : F.kopf.c[1] - F.kopf.r - (K.deko === 'schal' ? 0 : 2.5), s = ({ fliege: 1.15, blume: 1.0 }[K.deko] ?? 1.25) * (+K.dekoGroesse || 100) / 100;
    const T = (c, farbe, ebene = 0, prio = 5) => c && { cs: c.scale([s, s]).translate([0, y]), farbe, ebene, prio };
    const out = [];
    const schleife = (by, farbe, gr = 1) => {
      const L = C.union([ellipse(-4.6 * gr, 0.6 * gr, 4.4 * gr, 2.9 * gr, 18), C.hull([kreis(-1.2 * gr, 0, 1.4 * gr), kreis(-6.5 * gr, 1.6 * gr, 1.6 * gr)])]);
      return C.union([L, L.mirror([1, 0]), kreis(0, 0, 1.9 * gr)]).translate([0, by]);
    };
    switch (K.deko) {
      case 'fliege': out.push(T(schleife(0, 'rot').add(vereinige([kapsel([-1, -1], [-3, -5], 1.2), kapsel([1, -1], [3, -5], 1.2)])), 'rot'), T(kreis(0, 0, 1.9), 'rot', 1, 6)); break;
      case 'blume': { // Weihnachtsstern mit Stechpalmenblättern und Schleife darunter (wie im Original)
        const m = [0, -6], bl = [];
        for (let i = 0; i < 5; i++) { const a = 90 + i * 72, rad = a * Math.PI / 180; bl.push(blattRund(m[0] + Math.cos(rad) * 4.2, m[1] + Math.sin(rad) * 4.2, 8.6, 4.4, a)); }
        out.push(T(vereinige([blatt(-10.8, -4.6, 12.5, 5.8, 160), blatt(10.8, -4.6, 12.5, 5.8, 20)]), 'gruen', 0, 4));
        out.push(T(vereinige(bl).add(kreis(m[0], m[1], 2.6)), 'rot', 0, 5));
        out.push(T(vereinige([kreis(0, m[1] + 1.1, 0.85), kreis(-1, m[1] - 0.6, 0.85), kreis(1, m[1] - 0.6, 0.85)]), 'guss', 1, 7));
        const sch = schleife(0, 'guss', 0.72).translate([0, -15.5]).add(vereinige([kapsel([-0.8, -16.5], [-2.8, -20.6], 1.15), kapsel([0.8, -16.5], [2.8, -20.6], 1.15)]));
        out.push(T(sch, 'guss', 0, 6));
        break;
      }
      case 'schal': {
        const band = poly([...bez([-17, 3], [-8, -2.5], [8, -2.5], [17, 3], 16), ...bez([17, -3.5], [8, -9], [-8, -9], [-17, -3.5], 16)]);
        const ende = eckig(13, -8.5, 6.5, 10, 1.6, 8);
        let schal = band.add(ende);
        out.push(T(schal, 'rot', 0, 5));
        let muster = null;
        if (K.schalMuster === 'streifen') muster = vereinige([-11.5, -8.5, -5.5].map(yy => eckig(13, yy, 9, 1.6, 0.4, 8))).intersect(ende.offset(-0.8, 'Round'));
        else if (K.schalMuster === 'punkte') muster = vereinige([[-10, -4], [-3, -5.5], [4, -5.5], [11, -4], [13, -7], [13, -11]].map(([a, b]) => kreis(a, b, 1.2)));
        else if (K.schalMuster === 'flocke') muster = flocke(13, -8.5, 2.4, 0.9);
        if (muster) out.push(T(muster, 'guss', 1, 6));
        break;
      }
      case 'herz': out.push(T(herz(0, -1, 7.5), 'rot'), T(herz(0, -0.6, 4.6).subtract(herz(0, -0.6, 3.2)), 'guss', 1, 6)); break;
      case 'stechpalme': {
        out.push(T(vereinige([blatt(-6, 0, 12, 5.4, 15), blatt(6, 0, 12, 5.4, 165), blatt(0, 5, 11, 5, 90)]), 'gruen', 0, 4));
        out.push(T(vereinige([kreis(-2.2, -1.8, 2.3), kreis(2.2, -1.8, 2.3), kreis(0, 1.4, 2.3)]), 'rot', 0, 6));
        break;
      }
      case 'schneeflocke': out.push(T(flocke(0, -2, 8.5, 1.6), 'guss')); break;
      case 'geschenk': {
        out.push(T(eckig(0, -3, 14, 12, 1.2), 'rot', 0, 5));
        out.push(T(vereinige([eckig(0, -3, 2.6, 12, 0.3), eckig(0, -3, 14, 2.6, 0.3)]), 'gruen', 1, 6));
        out.push(T(schleife(0, 'gruen', 0.45).translate([0, 4.2]), 'gruen', 0, 6));
        break;
      }
    }
    return out.filter(Boolean);
  }

  // ---------- Gesicht ----------
  function gesicht(K, F, w) {
    // Lage wie im Original: ovale Augen mit Glanzpunkt, Bäckchen außen, flaches Lächeln
    const { c, r } = F.kopf, out = [];
    const ey = c[1] + r * 0.12, ex = r * 0.32, erx = r * 0.095, ery = r * 0.125;
    const auge = x => ellipse(x, ey, erx, ery);
    const augeBogen = x => linie(bogen(x, ey - ery * 0.7, erx * 1.9, 25, 155, 12), Math.max(w * 0.9, erx * 1.1));
    const glanz = x => kreis(x + erx * 0.3, ey + ery * 0.4, erx * 0.42);
    let augen = [], glanzPunkte = [];
    if (K.gesicht === 'froh') augen = [augeBogen(-ex), augeBogen(ex)];
    else if (K.gesicht === 'zwinkern') { augen = [auge(-ex), augeBogen(ex)]; glanzPunkte = [glanz(-ex)]; }
    else { augen = [auge(-ex), auge(ex)]; glanzPunkte = [glanz(-ex), glanz(ex)]; }
    out.push({ cs: vereinige(augen), farbe: 'tinte', ebene: 0, prio: 8 });
    if (K.glanz && glanzPunkte.length) out.push({ cs: vereinige(glanzPunkte), farbe: 'guss', ebene: 1, prio: 9, hoehe: 0.4 });
    if (K.gesicht === 'staunen') out.push({ cs: ellipse(0, c[1] - r * 0.3, r * 0.13, r * 0.16).subtract(ellipse(0, c[1] - r * 0.3, r * 0.13 - w, r * 0.16 - w)), farbe: 'guss', ebene: 0, prio: 8 });
    else out.push({ cs: linie(bogen(0, c[1] - r * 0.04, r * 0.34, 210, 330, 20), w), farbe: 'guss', ebene: 0, prio: 8 });
    if (K.baeckchen) out.push({ cs: vereinige([ellipse(-r * 0.59, c[1] - r * 0.17, r * 0.13, r * 0.095), ellipse(r * 0.59, c[1] - r * 0.17, r * 0.13, r * 0.095)]), farbe: 'rot', ebene: 0, prio: 8 });
    return out;
  }

  // ---------- Bauen ----------
  function baue(Keks, fonts, vorschau = false) {
    const K = { ...STANDARD, ...Keks, farben: { ...STANDARD.farben, ...(Keks.farben || {}) }, slots: { ...STANDARD.slots, ...(Keks.slots || {}) } };
    SEG = vorschau ? 28 : ({ hoch: 64, mittel: 40, entwurf: 24 }[K.qualitaet] || 64);
    const STUFE = vorschau ? 0.5 : 0.2;   // Vorschau: gröbere Kantenrundung, Export: fein
    const F = figurMasse(K);
    const warnungen = [];

    // Umriss
    const rumpf = C.hull([ellipse(0, -2, 16 * (F.rumpf.rx / 19.5), 10), eckig(0, -23, F.rumpf.rx * 2, 14, 6)]);
    const roh = [kreis(...F.kopf.c, F.kopf.r), rumpf,
      ...F.arme.map(a => C.hull([kreis(...a.a, a.ra), kreis(...a.b, a.r)])), ...F.beine.map(b => C.hull([kreis(...b.a, b.ra), kreis(...b.b, b.r)]))];
    const M = K.muetze !== 'keine' ? muetze(K, F) : null;
    if (M) roh.push(M.koerper, M.krempe.offset(0.4, 'Round'), M.bommel);
    let umriss = vereinige(roh).offset(3, 'Round', 2, SEG).offset(-3, 'Round', 2, SEG);
    const b0 = umriss.bounds();
    const s = (+K.hoehe || 110) / (b0.max[1] - b0.min[1]);
    const mm = x => x / s;                       // mm → Einheiten
    const w = Math.max(mm(+K.spritz || 1.6), 0.1);

    // Verzierungen sammeln (Einheiten)
    const teile = [];
    const add = (cs, farbe, ebene = 0, prio = 5, hoehe, auf, dom) => { if (!leer(cs)) teile.push({ cs, farbe, ebene, prio, hoehe, auf, dom }); };
    if (M) {
      add(M.koerper.subtract(M.krempe), 'rot', 0, 3);
      var krempeH = (+K.detail || 1.2) + (K.krempe === 'gerollt' ? 0.4 : 0);
      add(M.krempe, 'guss', 0, 6, krempeH);
      if (M.bommel) add(M.bommel, 'guss', 0, 7, (+K.detail || 1.2) + 0.3);
      const nf = M.namensFeld;
      let name = textFeld(fonts.name, K.name, nf.cx, nf.cy, nf.w, nf.h * (+K.namensGroesse || 100) / 100, nf.dreh, K.schrift === 'hand' ? 0 : 0.22);
      if (name) { name = name.offset(mm(+K.schriftStaerke || 0.22), 'Round', 2, 16); add(name, 'gruen', 1, 9, 0.6, krempeH); }
    }
    // Gesicht
    for (const g of gesicht(K, F, w)) add(g.cs, g.farbe, g.ebene, g.prio, g.hoehe);
    // Brust
    for (const d of brustDeko(K, F, w)) add(d.cs, d.farbe, d.ebene, d.prio, d.hoehe);
    // Knöpfe und Jahr
    const mitJahr = !!String(K.jahr || '').trim();
    const knopfY = K.deko === 'blume' ? (mitJahr ? [] : [-22.7]) : K.deko === 'fliege' || K.deko === 'herz' ? [-18.5] : [-16, -20.5];
    const kr = 1.9;
    knopfY.forEach((y, i) => {
      if (K.knoepfe === 'flach') add(kreis(0, y, kr), 'guss', 0, 5);
      else if (K.knoepfe === 'gummi') add(C.hull([kreis(0, y - 0.4, kr), kreis(0, y + 0.6, kr * 0.7)]), ['guss', 'rot', 'gruen'][i % 3], 0, 5, (+K.detail || 1.2) + 0.4, undefined, true);
      else if (K.knoepfe === 'herzen') add(herz(0, y, 2.4), 'rot', 0, 5);
    });
    let jahrY = -27.5;
    if (!M && K.name) { // ohne Mütze steht der Name auf der Stirn
      const nk = textFeld(fonts.name, K.name, 0, F.kopf.c[1] + F.kopf.r * 0.56, F.kopf.r * 1.45, F.kopf.r * 0.36 * (+K.namensGroesse || 100) / 100);
      if (nk) add(nk.offset(mm(+K.schriftStaerke || 0.22), 'Round', 2, 16), 'gruen', 0, 7);
    }
    if (String(K.jahr || '').trim()) {
      const j = textFeld(fonts.zahlen, K.jahr, 0, jahrY, 27, 8);
      if (j) add(j.offset(mm(+K.schriftStaerke || 0.22), 'Round', 2, 16), 'guss', 0, 6);
    }
    // Zuckerguss an Händen und Füßen
    const gs = (+K.gussGroesse || 110) / 100, gw = Math.max(mm(+K.gussBreite || 2.2), 0.1);
    if (K.guss !== 'keiner') {
      const dom = K.guss === 'wolken';   // Tupfen werden gewölbt
      if (K.gussOrt !== 'fuesse') for (const a of F.arme) add(gussMuster(K, [a.b[0], a.b[1] + 0.2], [0, 1], 10 * gs / 1.1, gw), 'guss', 0, 4, dom ? (+K.detail || 1.2) + 0.6 : undefined, undefined, dom);
      if (K.gussOrt !== 'haende') for (const b of F.beine) add(gussMuster(K, [b.b[0] - b.s * 0.6, b.b[1] - 2], [1, 0], 14 * gs / 1.1, gw), 'guss', 0, 4, dom ? (+K.detail || 1.2) + 0.6 : undefined, undefined, dom);
    }

    // ---------- auf mm skalieren, Überlappungen auflösen ----------
    const kante = Math.max(0, Math.min(+K.kante || 0, (+K.dicke || 3.6) * 0.6));
    const umrissMM = umriss.scale([s, s]).simplify(0.01);
    const sicher = umrissMM.offset(-(kante + 0.35), 'Round', 2, SEG);
    const belegt = {};
    const geordnet = teile.map((t, i) => ({ ...t, i })).sort((a, b) => b.prio - a.prio || a.i - b.i);
    const fertig = [];
    for (const t of geordnet) {
      let cs = t.cs.scale([s, s]).intersect(sicher).simplify(0.015);
      if (belegt[t.ebene]) cs = cs.subtract(belegt[t.ebene]);
      if (leer(cs)) continue;
      belegt[t.ebene] = belegt[t.ebene] ? belegt[t.ebene].add(cs) : cs;
      fertig.push({ ...t, cs });
    }
    // Ebene 1 liegt auf Ebene 0: nur dort, wo darunter etwas ist
    const unten = belegt[0];

    // ---------- 3D ----------
    const T = +K.dicke || 3.6, D = +K.detail || 1.2;
    function rundPlatte(cs, z0, h, r, stufe = 0.2) {
      r = Math.min(r, h * 0.95);
      if (r < 0.05) return Manifold.extrude(cs, h).translate([0, 0, z0]);
      const n = Math.max(2, Math.ceil(r / stufe)), teileM = [Manifold.extrude(cs, h - r).translate([0, 0, z0])];
      for (let i = 0; i < n; i++) {
        const zm = (i + 0.5) / n * r, ein = r - Math.sqrt(Math.max(0, r * r - zm * zm));
        const c = ein > 0.001 ? cs.offset(-ein, 'Miter', 2) : cs;
        if (leer(c)) break;
        teileM.push(Manifold.extrude(c, r / n).translate([0, 0, z0 + h - r + i * r / n]));
      }
      return Manifold.union(teileM);
    }
    let teig = umrissMM;
    // Öse oben
    const top = (() => { let best = [0, -1e9]; for (const p of umrissMM.toPolygons()) for (const q of p) if (q[1] > best[1] + 1e-6 || (Math.abs(q[1] - best[1]) < 1e-6 && Math.abs(q[0]) < Math.abs(best[0]))) best = q; return best; })();
    const lochR = (+K.loch || 4) / 2, ringR = lochR + 2.2;
    let lochPos = null;
    if (K.oese) { lochPos = [top[0], top[1] + lochR + 0.6]; teig = teig.add(C.hull([kreis(lochPos[0], lochPos[1], ringR), kreis(top[0], top[1] - 3, ringR * 0.8)]).intersect(umrissMM.add(kreis(lochPos[0], lochPos[1], ringR + 1)))); }
    let teigM = rundPlatte(teig, 0, T, kante, STUFE);
    if (lochPos) teigM = teigM.subtract(Manifold.cylinder(T * 3, lochR, lochR, SEG).translate([lochPos[0], lochPos[1], -T]));
    // Rillen im Strickmuster
    const ergebnis = { teig: teigM };
    const nachFarbe = {};
    for (const t of fertig) {
      let cs = t.cs;
      if (t.ebene === 1) { cs = cs.intersect(unten || cs); if (leer(cs)) continue; }
      const h = t.hoehe || (t.ebene === 1 ? 0.5 : D);
      const z0 = t.ebene === 1 ? T + (t.auf || D) : T;
      const r = t.dom ? h * 0.9 : Math.min(t.ebene === 1 ? 0.25 : 0.45, h * 0.45);
      let m = vorschau && !t.dom ? Manifold.extrude(cs, h).translate([0, 0, z0]) : rundPlatte(cs, z0, h, r, vorschau ? 0.4 : 0.15);
      if (t.farbe === 'rot' && M && M.rillen && t.ebene === 0) m = m.subtract(Manifold.extrude(M.rillen.scale([s, s]), 0.6).translate([0, 0, T + h - 0.45]));
      (nachFarbe[t.farbe] ||= []).push(m);
    }
    for (const [f, l] of Object.entries(nachFarbe)) ergebnis[f] = Manifold.union(l);

    // Palette: Farben zusammenlegen
    const ziel = { teig: 'teig', guss: 'guss', rot: 'rot', gruen: 'gruen', tinte: 'tinte' };
    if (K.palette === 'vier') ziel.tinte = 'gruen';
    if (K.palette === 'zwei') { ziel.rot = ziel.gruen = ziel.tinte = 'guss'; }
    if (K.palette === 'eine') { ziel.guss = ziel.rot = ziel.gruen = ziel.tinte = 'teig'; }
    const farbTeile = {};
    for (const [f, m] of Object.entries(ergebnis)) (farbTeile[ziel[f]] ||= []).push(m);
    const teileOut = Object.entries(farbTeile).map(([f, l]) => ({ farbe: f, mesh: l.length > 1 ? Manifold.union(l) : l[0] }));
    // Mitte auf 0
    const bb = Manifold.union(teileOut.map(t => t.mesh)).boundingBox();
    const dx = -(bb.min[0] + bb.max[0]) / 2, dy = -(bb.min[1] + bb.max[1]) / 2;
    for (const t of teileOut) t.mesh = t.mesh.translate([dx, dy, 0]);
    if (String(K.name || '').length > 12) warnungen.push('Langer Name – die Schrift wird klein. Ab etwa 12 Zeichen lieber die Höhe vergrößern.');
    const breite = bb.max[0] - bb.min[0], hoehe = bb.max[1] - bb.min[1];
    return { teile: teileOut, breite, hoehe, dicke: bb.max[2], warnungen, K };
  }

  return { baue };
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

// Bambu-Studio-3MF: objekte = [{name, x, y, teile:[{name, mesh, extruder}]}], farben = Filamentfarben je Slot
export function bambu3mf(objekte, zipSync, strToU8, mitte = [175, 160], titel = 'Backwerk') {
  const f = v => +v.toFixed(4);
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
    cfg += `  <object id="${oid}">\n    <metadata key="name" value="${esc(ob.name)}"/>\n    <metadata key="extruder" value="${ob.teile[0]?.extruder || 1}"/>\n${parts}  </object>\n`;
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
