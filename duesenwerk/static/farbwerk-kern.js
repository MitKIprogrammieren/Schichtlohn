// Farbwerk-Kern: Farben rechnen, Dreiecke einfärben, Bambu-Bemalung kodieren, 3MF packen.
// Ohne Browser-Abhängigkeiten, damit der Selbsttest ihn mit Node prüfen kann.

// ---------- Farben ----------
export function srgbZuLinear(c) { return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); }
export function linearZuSrgb(c) { c = Math.max(0, Math.min(1, c)); return c <= 0.0031308 ? c * 12.92 : 1.055 * Math.pow(c, 1 / 2.4) - 0.055; }

export function linearZuOklab(r, g, b) {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
          1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
          0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s];
}

export function oklabZuLinear(L, a, b) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3;
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
          -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
          -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s];
}

export function hexZuOklab(hex) {
  const h = String(hex || "#888888").replace("#", "");
  const n = parseInt(h.length === 3 ? h.split("").map(x => x + x).join("") : h.slice(0, 6), 16) || 0;
  return linearZuOklab(srgbZuLinear(((n >> 16) & 255) / 255), srgbZuLinear(((n >> 8) & 255) / 255), srgbZuLinear((n & 255) / 255));
}

export function oklabZuHex(lab) {
  const lin = oklabZuLinear(lab[0], lab[1], lab[2]);
  return "#" + lin.map(c => Math.round(linearZuSrgb(c) * 255).toString(16).padStart(2, "0")).join("").toUpperCase();
}

export function abstand(a, b) { const x = a[0] - b[0], y = a[1] - b[1], z = a[2] - b[2]; return x * x + y * y + z * z; }

export function naechste(lab, zentren) {
  let best = 0, bd = Infinity;
  for (let i = 0; i < zentren.length; i++) { const d = abstand(lab, zentren[i]); if (d < bd) { bd = d; best = i; } }
  return best;
}

// ---------- k-Means (gewichtet, mit festen Farben) ----------
// proben: Float32Array (n*3, OKLab), gewichte: Float32Array (n), fest: Array der Länge k mit OKLab oder null
export function kMeans(proben, gewichte, k, fest = [], durchlaeufe = 20, zufall = Math.random) {
  const n = gewichte.length;
  if (!n) return Array.from({ length: k }, (_, i) => fest[i] || [0.5, 0, 0]);
  const z = [];
  for (let i = 0; i < k; i++) if (fest[i]) z[i] = fest[i].slice();
  const nimm = j => [proben[j * 3], proben[j * 3 + 1], proben[j * 3 + 2]];
  const dmin = new Float64Array(n).fill(Infinity);
  const neu = c => { for (let j = 0; j < n; j++) { const d = abstand(nimm(j), c); if (d < dmin[j]) dmin[j] = d; } };
  z.forEach(c => c && neu(c));
  // k-means++: erste freie Mitte nach Gewicht, die weiteren nach Abstand·Gewicht
  for (let i = 0; i < k; i++) {
    if (z[i]) continue;
    let summe = 0;
    const leer = !z.some(Boolean);
    for (let j = 0; j < n; j++) summe += gewichte[j] * (leer ? 1 : dmin[j]);
    let r = zufall() * summe, w = n - 1;
    for (let j = 0; j < n; j++) { r -= gewichte[j] * (leer ? 1 : dmin[j]); if (r <= 0) { w = j; break; } }
    z[i] = nimm(w);
    neu(z[i]);
  }
  const zu = new Uint8Array(n);
  for (let it = 0; it < durchlaeufe; it++) {
    const sum = Array.from({ length: k }, () => [0, 0, 0, 0]);
    for (let j = 0; j < n; j++) {
      const p = nimm(j), i = naechste(p, z), w = gewichte[j];
      zu[j] = i;
      sum[i][0] += p[0] * w; sum[i][1] += p[1] * w; sum[i][2] += p[2] * w; sum[i][3] += w;
    }
    let bewegt = 0;
    for (let i = 0; i < k; i++) {
      if (fest[i] || !sum[i][3]) continue;
      const m = [sum[i][0] / sum[i][3], sum[i][1] / sum[i][3], sum[i][2] / sum[i][3]];
      bewegt = Math.max(bewegt, abstand(m, z[i]));
      z[i] = m;
    }
    if (bewegt < 1e-8) break;
  }
  return z;
}

// Jeder Mitte eine eigene Lagerfarbe zuordnen (gierig nach kleinstem Abstand, keine doppelt).
export function lagerZuordnen(zentren, lager, fest = []) {
  const aus = new Array(zentren.length).fill(-1), vergeben = new Set();
  fest.forEach((f, i) => { if (f != null && f >= 0) { aus[i] = f; vergeben.add(f); } });
  const paare = [];
  zentren.forEach((z, i) => { if (aus[i] < 0) lager.forEach((l, j) => paare.push([abstand(z, l), i, j])); });
  paare.sort((a, b) => a[0] - b[0]);
  for (const [, i, j] of paare) {
    if (aus[i] >= 0 || vergeben.has(j)) continue;
    aus[i] = j; vergeben.add(j);
  }
  return aus;
}

// ---------- Dreiecke einfärben ----------
// Ein Baum ist entweder eine Zahl (Fach 0..7) oder ein Array aus vier Kindern.
// Kinder nach Bambu/Prusa (geteilt an allen drei Seiten, m01 = Mitte zwischen Ecke 0 und 1):
//   0: (v0, m01, m20)  1: (m01, v1, m12)  2: (m12, v2, m20)  3: (m01, m12, m20)
const MITTEN = [[2 / 3, 1 / 6, 1 / 6], [1 / 6, 2 / 3, 1 / 6], [1 / 6, 1 / 6, 2 / 3], [1 / 3, 1 / 3, 1 / 3]];

export function kinderEcken(e) {
  const m = (p, q) => [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2, (p[2] + q[2]) / 2];
  const [v0, v1, v2] = e, m01 = m(v0, v1), m12 = m(v1, v2), m20 = m(v2, v0);
  return [[v0, m01, m20], [m01, v1, m12], [m12, v2, m20], [m01, m12, m20]];
}

const ECKEN0 = [[1, 0, 0], [0, 1, 0], [0, 0, 1]];
function punkt(e, w) {
  return [e[0][0] * w[0] + e[1][0] * w[1] + e[2][0] * w[2], e[0][1] * w[0] + e[1][1] * w[1] + e[2][1] * w[2],
          e[0][2] * w[0] + e[1][2] * w[1] + e[2][2] * w[2]];
}

// probe(t, [a,b,c]) liefert OKLab an der Stelle mit Schwerpunktkoordinaten a,b,c im Dreieck t
export function dreieckFaerben(t, probe, zentren, modus = "mehrheit", tiefe = 0, ecken = ECKEN0) {
  const labs = MITTEN.map(w => probe(t, punkt(ecken, w)));
  const faecher = labs.map(l => naechste(l, zentren));
  const gleich = faecher.every(f => f === faecher[0]);
  if (tiefe > 0 && !gleich) return kinderEcken(ecken).map(k => dreieckFaerben(t, probe, zentren, modus, tiefe - 1, k));
  if (modus === "mittel") {
    const m = [0, 0, 0];
    labs.forEach(l => { m[0] += l[0] / 4; m[1] += l[1] / 4; m[2] += l[2] / 4; });
    return naechste(m, zentren);
  }
  const z = new Array(zentren.length).fill(0);
  faecher.forEach((f, i) => { z[f] += i === 3 ? 1.01 : 1; }); // Gleichstand: Schwerpunkt gewinnt
  return z.indexOf(Math.max(...z));
}

export function zusammenfassen(b) {
  if (typeof b === "number") return b;
  const k = b.map(zusammenfassen);
  return k.every(x => typeof x === "number" && x === k[0]) ? k[0] : k;
}

// alle Blätter mit ihren Ecken (Schwerpunktkoordinaten im Grunddreieck)
export function blaetter(b, rueck, ecken = ECKEN0) {
  if (typeof b === "number") return rueck(b, ecken);
  const k = kinderEcken(ecken);
  for (let i = 0; i < 4; i++) blaetter(b[i], rueck, k[i]);
}

export function zaehleBlaetter(b) { return typeof b === "number" ? 1 : b.reduce((s, x) => s + zaehleBlaetter(x), 0); }

// Baum mit Fach alt → neu (nur Blätter mit diesem Fach), Pinsel: neuer Wert überall
export function fachErsetzen(b, alt, neu) {
  if (typeof b === "number") return b === alt ? neu : b;
  return zusammenfassen(b.map(x => fachErsetzen(x, alt, neu)));
}
export function enthaelt(b, f) { return typeof b === "number" ? b === f : b.some(x => enthaelt(x, f)); }

// ---------- Bambu-Bemalung (paint_color) ----------
// Bits wie TriangleSelector::serialize: je Knoten 2 Bits geteilte Seiten; geteilt → 2 Bits Sonderseite und
// Kinder rückwärts; Blatt → Zustand (0–2 in 2 Bits, sonst 0b11 und Zustand−3 in 4er-Gruppen).
// Zustand 0 = Standard des Objekts, 1..n = Filament n. Hex-Zeichen von hinten nach vorn.
export function bambuCode(b) {
  const bits = [];
  const gehe = x => {
    if (typeof x === "number") {
      bits.push(0, 0);
      let n = x + 1;
      if (n >= 3) {
        bits.push(1, 1);
        n -= 3;
        while (n >= 15) { bits.push(1, 1, 1, 1); n -= 15; }
        bits.push(n & 1, (n >> 1) & 1, (n >> 2) & 1, (n >> 3) & 1);
      } else bits.push(n & 1, (n >> 1) & 1);
      return;
    }
    bits.push(1, 1, 0, 0);
    for (let i = 3; i >= 0; i--) gehe(x[i]);
  };
  gehe(b);
  while (bits.length % 4) bits.push(0);
  let s = "";
  for (let i = bits.length - 4; i >= 0; i -= 4) s += (bits[i] | bits[i + 1] << 1 | bits[i + 2] << 2 | bits[i + 3] << 3).toString(16).toUpperCase();
  return s;
}

// Gegenstück (für den Selbsttest und zum Wiedereinlesen)
export function bambuLesen(s) {
  const bits = [];
  for (let i = s.length - 1; i >= 0; i--) { const v = parseInt(s[i], 16); bits.push(v & 1, (v >> 1) & 1, (v >> 2) & 1, (v >> 3) & 1); }
  let p = 0;
  const lies = () => {
    const seiten = bits[p] | bits[p + 1] << 1; p += 2;
    if (seiten) {
      p += 2;
      const k = [];
      for (let i = seiten; i >= 0; i--) k[i] = lies();
      return k;
    }
    let n = bits[p] | bits[p + 1] << 1; p += 2;
    if (n === 3) {
      let x;
      do { x = bits[p] | bits[p + 1] << 1 | bits[p + 2] << 2 | bits[p + 3] << 3; p += 4; n += x; } while (x === 15);
    }
    return n - 1;
  };
  return lies();
}

// ---------- 3MF ----------
const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
function crc32(d) { let c = 0xFFFFFFFF; for (let i = 0; i < d.length; i++) c = CRC[(c ^ d[i]) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; }

// ZIP ohne Kompression (3MF-Leser kommen damit klar, Bambu Studio auch)
export function zip(dateien) {
  const enc = new TextEncoder(), teile = [], zentral = [];
  let pos = 0;
  for (const [name, inhalt] of dateien) {
    const n = enc.encode(name), d = typeof inhalt === "string" ? enc.encode(inhalt) : inhalt, c = crc32(d);
    const k = new DataView(new ArrayBuffer(30));
    k.setUint32(0, 0x04034b50, true); k.setUint16(4, 20, true); k.setUint16(6, 0x0800, true); k.setUint16(8, 0, true);
    k.setUint32(14, c, true); k.setUint32(18, d.length, true); k.setUint32(22, d.length, true); k.setUint16(26, n.length, true);
    teile.push(new Uint8Array(k.buffer), n, d);
    const z = new DataView(new ArrayBuffer(46));
    z.setUint32(0, 0x02014b50, true); z.setUint16(4, 20, true); z.setUint16(6, 20, true); z.setUint16(8, 0x0800, true);
    z.setUint32(16, c, true); z.setUint32(20, d.length, true); z.setUint32(24, d.length, true); z.setUint16(28, n.length, true);
    z.setUint32(42, pos, true);
    zentral.push(new Uint8Array(z.buffer), n);
    pos += 30 + n.length + d.length;
  }
  const groesse = zentral.reduce((s, x) => s + x.length, 0);
  const e = new DataView(new ArrayBuffer(22));
  e.setUint32(0, 0x06054b50, true); e.setUint16(8, dateien.length, true); e.setUint16(10, dateien.length, true);
  e.setUint32(12, groesse, true); e.setUint32(16, pos, true);
  const alles = [...teile, ...zentral, new Uint8Array(e.buffer)];
  const out = new Uint8Array(alles.reduce((s, x) => s + x.length, 0));
  let o = 0;
  for (const x of alles) { out.set(x, o); o += x.length; }
  return out;
}

const xml = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

// pos: Float32Array (mm, Z oben), idx: Uint32Array, baeume: Array je Dreieck, filamente: [{hex, name}]
export function modell3mf({ pos, idx, baeume, filamente = [], name = "Farbwerk", einzeln = false }) {
  const beschr = filamente.map((f, i) => `Filament ${i + 1}: ${f.hex} ${f.name || ""}`.trim()).join("; ");
  const kopf = `<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021" xmlns:slic3rpe="http://schemas.slic3r.org/3mf/2017/06">
 <metadata name="Application">BambuStudio-02.04.00.70</metadata>
 <metadata name="BambuStudio:3mfVersion">1</metadata>
 <metadata name="Title">${xml(name)}</metadata>
 <metadata name="Designer">Farbwerk</metadata>
 <metadata name="Description">${xml(beschr)}</metadata>
 <resources>
`;
  const f6 = x => (Math.round(x * 1e5) / 1e5).toString();
  const objekte = [];
  const objekt = (id, tris) => {
    const benutzt = new Map(), v = [], t = [];
    for (const i of tris) {
      const ix = [idx[i * 3], idx[i * 3 + 1], idx[i * 3 + 2]].map(k => {
        if (!benutzt.has(k)) { benutzt.set(k, benutzt.size); v.push(`     <vertex x="${f6(pos[k * 3])}" y="${f6(pos[k * 3 + 1])}" z="${f6(pos[k * 3 + 2])}"/>`); }
        return benutzt.get(k);
      });
      const code = einzeln ? "" : bambuCode(baeume[i]);
      t.push(`     <triangle v1="${ix[0]}" v2="${ix[1]}" v3="${ix[2]}"${code ? ` paint_color="${code}"` : ""}/>`);
    }
    objekte.push({ id, text: `  <object id="${id}" type="model">\n   <mesh>\n    <vertices>\n${v.join("\n")}\n    </vertices>\n    <triangles>\n${t.join("\n")}\n    </triangles>\n   </mesh>\n  </object>` });
  };
  const n = idx.length / 3;
  if (einzeln) {
    // ein Objekt je Fach (Ausweg für Slicer ohne Bemalung) – Dreiecke nach überwiegendem Fach
    const gruppen = new Map();
    for (let i = 0; i < n; i++) {
      const z = new Map();
      blaetter(baeume[i], (f, e) => { const a = flaeche2(e); z.set(f, (z.get(f) || 0) + a); });
      let f = 0, m = -1;
      z.forEach((a, k) => { if (a > m) { m = a; f = k; } });
      if (!gruppen.has(f)) gruppen.set(f, []);
      gruppen.get(f).push(i);
    }
    let id = 1;
    [...gruppen.keys()].sort((a, b) => a - b).forEach(f => objekt(id++, gruppen.get(f)));
  } else objekt(1, Array.from({ length: n }, (_, i) => i));
  const modell = kopf + objekte.map(o => o.text).join("\n") + "\n </resources>\n <build>\n" +
    objekte.map(o => `  <item objectid="${o.id}" printable="1"/>`).join("\n") + "\n </build>\n</model>\n";
  return zip([
    ["[Content_Types].xml", `<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/><Default Extension="txt" ContentType="text/plain"/></Types>\n`],
    ["_rels/.rels", `<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>\n`],
    ["3D/3dmodel.model", modell],
    ["Metadata/farbwerk.txt", "Farbwerk – Filamente je Fach\n" + filamente.map((f, i) => `${i + 1}: ${f.hex} ${f.name || ""}`).join("\n") + "\n"],
  ]);
}

// doppelte Fläche in Schwerpunktkoordinaten (nur zum Vergleichen)
function flaeche2(e) {
  const a = [e[1][0] - e[0][0], e[1][1] - e[0][1]], b = [e[2][0] - e[0][0], e[2][1] - e[0][1]];
  return Math.abs(a[0] * b[1] - a[1] * b[0]);
}
