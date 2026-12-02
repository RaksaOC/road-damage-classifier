// The tour's own copy of the app's square features (backend/ml/features_v2.py): the same groups, sizes and
// order, with simpler maths where the exact version needs a library (edge pixels: a gradient threshold
// instead of Canny; HOG: hard binning). Enough to show live, honest numbers for the tour's square.

// in the app's column order (features_v2.GROUPS: hog40b1o9, simple64, lbp_all3, lab30 + hsv20, pos)
export const GROUPS = [
  { n: "Shape", count: 36 },
  { n: "Measurements", count: 5 },
  { n: "Texture", count: 54 },
  { n: "Colour", count: 50 },
  { n: "Position", count: 3 },
] as const;
export const TOTAL = GROUPS.reduce((a, g) => a + g.count, 0); // 148

const DARK_BELOW = 0.12; // "darker" = at least 0.12 below the photo's average brightness
const LAB_RANGE: [number, number][] = [[-50, 50], [-20, 20], [-20, 20]];
const SV_RANGE: [number, number][] = [[-0.3, 0.3], [-0.4, 0.4]];

const luma = (r: number, g: number, b: number) => (0.299 * r + 0.587 * g + 0.114 * b) / 255;

function lab(r: number, g: number, b: number): [number, number, number] {
  const lin = (c: number) => ((c /= 255) <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
  const R = lin(r), G = lin(g), B = lin(b);
  const f = (t: number) => (t > 216 / 24389 ? Math.cbrt(t) : (24389 / 27 * t + 16) / 116);
  const x = f((0.4124 * R + 0.3576 * G + 0.1805 * B) / 0.95047), y = f(0.2126 * R + 0.7152 * G + 0.0722 * B), z = f((0.0193 * R + 0.1192 * G + 0.9505 * B) / 1.08883);
  return [116 * y - 16, 500 * (x - y), 200 * (y - z)];
}

function sv(r: number, g: number, b: number): [number, number] {
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
  return [mx === 0 ? 0 : (mx - mn) / mx, mx / 255];
}

/** The photo-level reference: average brightness, Lab and saturation/value of the whole frame, and its RGB. */
export function photoStats(img: ImageData) {
  const d = img.data, n = d.length / 4, L = [0, 0, 0], S = [0, 0], rgb = [0, 0, 0];
  let bright = 0;
  for (let i = 0; i < d.length; i += 4) {
    const [r, g, b] = [d[i], d[i + 1], d[i + 2]];
    bright += luma(r, g, b); rgb[0] += r; rgb[1] += g; rgb[2] += b;
    lab(r, g, b).forEach((v, j) => (L[j] += v)); sv(r, g, b).forEach((v, j) => (S[j] += v));
  }
  return { bright: bright / n, lab: L.map((v) => v / n), sv: S.map((v) => v / n), rgb: rgb.map((v) => Math.round(v / n)) };
}
export type PhotoStats = ReturnType<typeof photoStats>;

/** Mean, std and an 8-bin histogram of each channel, as the square minus the photo's average. */
function channelStats(cols: number[][], ref: number[], ranges: [number, number][]) {
  const n = cols[0].length, means: number[] = [], stds: number[] = [], hists: number[] = [];
  cols.forEach((c, j) => {
    const d = c.map((v) => v - ref[j]), m = d.reduce((a, v) => a + v, 0) / n;
    means.push(m); stds.push(Math.sqrt(d.reduce((a, v) => a + (v - m) ** 2, 0) / n));
    const [lo, hi] = ranges[j], h = new Array(8).fill(0);
    for (const v of d) h[Math.min(7, Math.floor(((Math.min(hi, Math.max(lo, v)) - lo) / (hi - lo)) * 8))]++;
    hists.push(...h.map((x) => x / n));
  });
  return [...means, ...stds, ...hists];
}

/** Colour: 30 Lab + 20 saturation/value numbers, measured against the photo so its lighting cancels. */
function colourPart(sq: ImageData, ref: PhotoStats) {
  const d = sq.data, L: number[][] = [[], [], []], S: number[][] = [[], []];
  for (let i = 0; i < d.length; i += 4) {
    lab(d[i], d[i + 1], d[i + 2]).forEach((v, j) => L[j].push(v));
    sv(d[i], d[i + 1], d[i + 2]).forEach((v, j) => S[j].push(v));
  }
  return [...channelStats(L, ref.lab, LAB_RANGE), ...channelStats(S, ref.sv, SV_RANGE)];
}

/** Shape: edge directions in 2 x 2 cells of 40 px, 9 direction bins each (HOG), per cell normalised. */
function hogPart(g: Float32Array, n: number) {
  const cell = n / 2, cells: number[][] = [[], [], [], []].map(() => new Array(9).fill(0));
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const gx = x > 0 && x < n - 1 ? g[y * n + x + 1] - g[y * n + x - 1] : 0;
    const gy = y > 0 && y < n - 1 ? g[(y + 1) * n + x] - g[(y - 1) * n + x] : 0;
    const ang = ((Math.atan2(gy, gx) * 180) / Math.PI + 180) % 180;
    cells[Math.floor(y / cell) * 2 + Math.floor(x / cell)][Math.min(8, Math.floor(ang / 20))] += Math.hypot(gx, gy);
  }
  const norm = (v: number[]) => { const s = Math.sqrt(v.reduce((a, x) => a + x * x, 0) + 1e-10); return v.map((x) => x / s); };
  const out = cells.map((c) => norm(norm(c).map((x) => Math.min(x, 0.2)))); // L2-Hys
  // the drawing uses the amounts before the clip: after it, a busy square has every direction at the same 0.2
  return { values: out.flat(), cells };
}

/** Texture: uniform local binary patterns at 3 sizes (8 points r 1, 16 r 2, 24 r 3), share of pixels per pattern. */
function lbpPart(g: Float32Array, n: number) {
  const at = (x: number, y: number) => {
    const x0 = Math.floor(x), y0 = Math.floor(y), fx = x - x0, fy = y - y0;
    const px = (xx: number, yy: number) => (xx < 0 || yy < 0 || xx >= n || yy >= n ? 0 : Math.floor(g[yy * n + xx] * 255));
    return px(x0, y0) * (1 - fx) * (1 - fy) + px(x0 + 1, y0) * fx * (1 - fy) + px(x0, y0 + 1) * (1 - fx) * fy + px(x0 + 1, y0 + 1) * fx * fy;
  };
  const out: number[] = [];
  for (const [P, R] of [[8, 1], [16, 2], [24, 3]]) {
    const h = new Array(P + 2).fill(0), bits = new Array(P);
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const c = Math.floor(g[y * n + x] * 255);
      for (let p = 0; p < P; p++) { const a = (2 * Math.PI * p) / P; bits[p] = at(x + R * Math.cos(a), y - R * Math.sin(a)) >= c ? 1 : 0; }
      let jumps = 0, ones = 0;
      for (let p = 0; p < P; p++) { ones += bits[p]; jumps += bits[p] !== bits[(p + 1) % P] ? 1 : 0; }
      h[jumps <= 2 ? ones : P + 1]++;
    }
    out.push(...h.map((v) => v / (n * n)));
  }
  return out;
}

/** The 5 simple measures on the 64 x 64 grayscale square: darker than the photo, edge pixels, left-right and
 *  up-down change, contrast. */
function measures(g: Float32Array, n: number, photoBright: number) {
  let dark = 0, edges = 0, ax = 0, ay = 0, sum = 0;
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const v = g[y * n + x]; sum += v; if (v < photoBright - DARK_BELOW) dark++;
    const gx = x === 0 ? g[y * n + 1] - v : x === n - 1 ? v - g[y * n + x - 1] : (g[y * n + x + 1] - g[y * n + x - 1]) / 2;
    const gy = y === 0 ? g[n + x] - v : y === n - 1 ? v - g[(y - 1) * n + x] : (g[(y + 1) * n + x] - g[(y - 1) * n + x]) / 2;
    ax += Math.abs(gx); ay += Math.abs(gy); if (Math.hypot(gx, gy) > 0.06) edges++;
  }
  const N = n * n, mean = sum / N;
  let vr = 0; for (let i = 0; i < N; i++) vr += (g[i] - mean) ** 2;
  const t = ax + ay;
  return [dark / N, edges / N, t > 0 ? ax / t : 0.5, t > 0 ? ay / t : 0.5, Math.sqrt(vr / N)];
}

const grayOf = (img: ImageData) => { const d = img.data, g = new Float32Array(d.length / 4); for (let i = 0; i < g.length; i++) g[i] = luma(d[i * 4], d[i * 4 + 1], d[i * 4 + 2]); return g; };

/** All 148 numbers of one square, group by group, in the app's column order. */
export function squareFeatures(sq: ImageData, sq64: ImageData, ref: PhotoStats, col: number, row: number) {
  const g80 = grayOf(sq), hog = hogPart(g80, sq.width), m = measures(grayOf(sq64), sq64.width, ref.bright);
  const groups = [hog.values, m, lbpPart(g80, sq.width), colourPart(sq, ref), [row, col, Math.abs(col - 3.5)]];
  let r = 0, g = 0, b = 0; for (let i = 0; i < sq.data.length; i += 4) (r += sq.data[i]), (g += sq.data[i + 1]), (b += sq.data[i + 2]);
  const k = sq.data.length / 4;
  return { groups, hogCells: hog.cells, measures: m, rgb: [r, g, b].map((v) => Math.round(v / k)) };
}
