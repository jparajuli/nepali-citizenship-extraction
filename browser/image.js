// Photo clean-up, as in src/nagarikta/ocr.py: find the certificate, straighten it, even out the light,
// tell the layers of ink apart, and lay lines out one by one.
// Runs as a worker so the page stays responsive. Pixels in, pixels out; no canvas needed.

const BORDER = 20;

function shrink(src, w, h, factor) {
  // Area average, for whole and fractional factors.
  const W = Math.max(1, Math.round(w * factor)), H = Math.max(1, Math.round(h * factor));
  const out = new Uint8ClampedArray(W * H), sx = w / W, sy = h / H;
  for (let y = 0; y < H; y++) {
    const y0 = Math.floor(y * sy), y1 = Math.max(y0 + 1, Math.min(h, Math.ceil((y + 1) * sy)));
    for (let x = 0; x < W; x++) {
      const x0 = Math.floor(x * sx), x1 = Math.max(x0 + 1, Math.min(w, Math.ceil((x + 1) * sx)));
      let sum = 0;
      for (let j = y0; j < y1; j++) for (let i = x0; i < x1; i++) sum += src[j * w + i];
      out[y * W + x] = sum / ((y1 - y0) * (x1 - x0));
    }
  }
  return { data: out, w: W, h: H };
}

// Separable running extreme (max or min) or mean over a square window. Each pass turns the picture on
// its side, so both passes read along rows.
function pass(src, w, h, r, kind) {
  const out = new Float32Array(w * h), n = w, queue = new Int32Array(n), sign = kind === "min" ? -1 : 1, line = new Float32Array(n);
  for (let y = 0; y < h; y++) {
    const row = y * w;
    if (kind === "mean") {
      for (let i = 0; i < n; i++) line[i] = src[row + i];
      let sum = 0;
      for (let i = -r; i <= r; i++) sum += line[Math.min(n - 1, Math.max(0, i))];
      for (let i = 0; i < n; i++) {
        out[i * h + y] = sum / (2 * r + 1);
        sum += line[i + r + 1 < n ? i + r + 1 : n - 1] - line[i > r ? i - r : 0];
      }
      continue;
    }
    for (let i = 0; i < n; i++) line[i] = sign * src[row + i];
    let head = 0, tail = 0;
    for (let i = 0; i < n + r; i++) {
      if (i < n) {
        const v = line[i];
        while (tail > head && v >= line[queue[tail - 1]]) tail--;
        queue[tail++] = i;
      }
      if (i >= r) {
        while (queue[head] < i - 2 * r) head++;
        out[(i - r) * h + y] = sign * line[queue[head]];
      }
    }
  }
  return out;
}
const sweep = (src, w, h, r, kind) => pass(pass(src, w, h, r, kind), h, w, r, kind);

function otsu(data) {
  const hist = new Float64Array(256);
  for (const v of data) hist[Math.round(v)]++;
  let total = 0, below = 0, count = 0, top = -1, at = 0;
  for (let i = 0; i < 256; i++) total += i * hist[i];
  for (let i = 0; i < 256; i++) {
    count += hist[i];
    below += i * hist[i];
    if (!count || count === data.length) continue;
    const d = below / count - (total - below) / (data.length - count), v = count * (data.length - count) * d * d;
    if (v > top) [top, at] = [v, i];
  }
  return at;
}

function largestBlobEdge(mask, w, h) {
  // First and last pixel of each row of the largest connected area: enough for its convex hull.
  const seen = new Uint8Array(w * h), stack = new Int32Array(w * h);
  let best = 0, edge = null;
  for (let s = 0; s < w * h; s++) {
    if (!mask[s] || seen[s]) continue;
    let n = 1, area = 0;
    const lo = new Int32Array(h).fill(w), hi = new Int32Array(h).fill(-1);
    stack[0] = s;
    seen[s] = 1;
    while (n) {
      const p = stack[--n], x = p % w, y = (p - x) / w;
      area++;
      if (x < lo[y]) lo[y] = x;
      if (x > hi[y]) hi[y] = x;
      if (x > 0 && mask[p - 1] && !seen[p - 1]) seen[stack[n++] = p - 1] = 1;
      if (x < w - 1 && mask[p + 1] && !seen[p + 1]) seen[stack[n++] = p + 1] = 1;
      if (y > 0 && mask[p - w] && !seen[p - w]) seen[stack[n++] = p - w] = 1;
      if (y < h - 1 && mask[p + w] && !seen[p + w]) seen[stack[n++] = p + w] = 1;
    }
    if (area > best) [best, edge] = [area, [lo, hi]];
  }
  if (!edge) return [];
  const pts = [];
  for (let y = 0; y < h; y++) if (edge[1][y] >= 0) pts.push([edge[0][y], y], [edge[1][y], y]);
  return pts;
}

const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
function hull(pts) {
  pts = [...pts].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const half = list => {
    const out = [];
    for (const p of list) {
      while (out.length > 1 && cross(out[out.length - 2], out[out.length - 1], p) <= 0) out.pop();
      out.push(p);
    }
    out.pop();
    return out;
  };
  return [...half(pts), ...half([...pts].reverse())];
}
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

function simplify(poly, eps) {
  // Douglas-Peucker on a closed outline, started from its two most distant points.
  let ends = [0, 0], far = -1;
  poly.forEach((a, i) => poly.forEach((b, j) => { if (j > i && dist(a, b) > far) { far = dist(a, b); ends = [i, j]; } }));
  const run = pts => {
    const a = pts[0], b = pts[pts.length - 1], len = dist(a, b) || 1;
    let top = 0, at = 0;
    for (let i = 1; i < pts.length - 1; i++) {
      const d = Math.abs(cross(a, b, pts[i])) / len;
      if (d > top) [top, at] = [d, i];
    }
    return top > eps ? [...run(pts.slice(0, at + 1)).slice(0, -1), ...run(pts.slice(at))] : [a, b];
  };
  const [i, j] = ends;
  return [...run(poly.slice(i, j + 1)).slice(0, -1), ...run([...poly.slice(j), ...poly.slice(0, i + 1)]).slice(0, -1)];
}

function findCard({ data, w, h }) {
  const scale = Math.min(1, 800 / Math.max(w, h)), s = shrink(data, w, h, scale);
  let soft = sweep(s.data, s.w, s.h, 1, "mean");
  soft = sweep(soft, s.w, s.h, 1, "mean");
  const level = otsu(soft);
  let mask = Float32Array.from(soft, v => v > level ? 1 : 0);
  mask = sweep(sweep(mask, s.w, s.h, 12, "max"), s.w, s.h, 12, "min");
  const outline = hull(largestBlobEdge(mask, s.w, s.h));
  if (outline.length < 4) return null;
  let area = 0, around = 0;
  outline.forEach((p, i) => {
    const q = outline[(i + 1) % outline.length];
    area += p[0] * q[1] - q[0] * p[1];
    around += dist(p, q);
  });
  area = Math.abs(area) / 2 / (s.w * s.h);
  if (area <= 0.25 || area >= 0.97) return null;
  for (const eps of [0.02, 0.03, 0.05]) {
    const q = simplify(outline, eps * around);
    if (q.length !== 4) continue;
    const by = f => q.reduce((a, b) => f(b) < f(a) ? b : a);
    const corners = [by(p => p[0] + p[1]), by(p => p[1] - p[0]), by(p => -p[0] - p[1]), by(p => p[0] - p[1])];
    if (new Set(corners).size === 4) return corners.map(p => [p[0] * w / s.w, p[1] * h / s.h]);
  }
  return null;
}

// Projective map from the unit square to four corners: x = (a u + b v + c) / z, y = (d u + e v + f) / z,
// z = g u + k v + 1.
function squareTo([p0, p1, p2, p3]) {
  const dx = p0[0] - p1[0] + p2[0] - p3[0], dy = p0[1] - p1[1] + p2[1] - p3[1];
  const ax = p1[0] - p2[0], ay = p1[1] - p2[1], bx = p3[0] - p2[0], by = p3[1] - p2[1], det = ax * by - bx * ay;
  const g = (dx * by - bx * dy) / det, k = (ax * dy - dx * ay) / det;
  const a = p1[0] - p0[0] + g * p1[0], b = p3[0] - p0[0] + k * p3[0], d = p1[1] - p0[1] + g * p1[1], e = p3[1] - p0[1] + k * p3[1];
  return [a, b, p0[0], d, e, p0[1], g, k];
}

const cubic = t => {
  if (t < 0) t = -t;
  return t < 1 ? (1.25 * t - 2.25) * t * t + 1 : t < 2 ? ((-0.75 * t + 3.75) * t - 6) * t + 3 : 0;
};

function rotate({ data, w, h }, turns) {
  // Quarter turns, counter-clockwise like numpy.rot90.
  for (; turns > 0; turns--) {
    const out = new Uint8ClampedArray(w * h);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) out[(w - 1 - x) * h + y] = data[y * w + x];
    [data, w, h] = [out, h, w];
  }
  return { data, w, h };
}

const rgbToGray = ([r, g, b]) => r.map((v, i) => (v * 299 + g[i] * 587 + b[i] * 114) / 1000);

/** photo: {planes: [r, g, b], w, h}. Cuts out the card, scales it, and evens out the light in each colour. */
export function straighten(photo, turns, longSide, known = {}) {
  let planes = photo.planes.map(data => rotate({ data, w: photo.w, h: photo.h }, turns));
  let { w: gw, h: gh } = planes[0];
  const quad = known[turns] ??= findCard({ data: rgbToGray(planes.map(p => p.data)), w: gw, h: gh }) || [[0, 0], [gw, 0], [gw, gh], [0, gh]];
  const w = Math.max(dist(quad[0], quad[1]), dist(quad[3], quad[2])), h = Math.max(dist(quad[0], quad[3]), dist(quad[1], quad[2]));
  const scale = longSide / Math.max(w, h), W = Math.round(w * scale), H = Math.round(h * scale);
  let at = quad;
  if (scale < 0.75) { // average first, or fine strokes vanish between samples
    planes = planes.map(p => shrink(p.data, gw, gh, scale));
    at = quad.map(p => [p[0] * planes[0].w / gw, p[1] * planes[0].h / gh]);
    ({ w: gw, h: gh } = planes[0]);
  }
  const [a, b, c0, d0, e, f, g, k] = squareTo(at), flat = planes.map(() => new Float32Array(W * H));
  const wx = new Float64Array(4), wy = new Float64Array(4), cols = new Int32Array(4), rows = new Int32Array(4);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const u = (x + .5) / W, v = (y + .5) / H, z = g * u + k * v + 1;
    const fx = (a * u + b * v + c0) / z - .5, fy = (d0 * u + e * v + f) / z - .5, ix = Math.floor(fx), iy = Math.floor(fy);
    for (let i = 0; i < 4; i++) {
      wx[i] = cubic(fx - ix + 1 - i);
      wy[i] = cubic(fy - iy + 1 - i);
      cols[i] = Math.min(gw - 1, Math.max(0, ix - 1 + i));
      rows[i] = Math.min(gh - 1, Math.max(0, iy - 1 + i)) * gw;
    }
    for (let c = 0; c < 3; c++) {
      const d = planes[c].data;
      let sum = 0;
      for (let j = 0; j < 4; j++) {
        const row = rows[j];
        sum += wy[j] * (wx[0] * d[row + cols[0]] + wx[1] * d[row + cols[1]] + wx[2] * d[row + cols[2]] + wx[3] * d[row + cols[3]]);
      }
      flat[c][y * W + x] = Math.min(255, Math.max(0, sum));
    }
  }
  return {
    w: W, h: H, planes: flat.map(p => {
      // The paper's own brightness: the lightest value nearby, smoothed.
      let light = sweep(p, W, H, 7, "max");
      light = sweep(sweep(light, W, H, 14, "mean"), W, H, 14, "mean");
      const out = new Uint8ClampedArray(W * H);
      for (let i = 0; i < out.length; i++) out[i] = 255 * p[i] / Math.max(1, light[i]);
      return out;
    }),
  };
}

/** Is there red print or a purple stamp? Then the layers must be told apart by colour. */
export function overprinted({ planes: [r, g, b], w, h }) {
  let purple = 0, red = 0;
  for (let i = 0; i < w * h; i++) {
    if (b[i] - g[i] > 30 && Math.max(r[i], g[i], b[i]) < 225) purple++;
    if (r[i] - Math.max(g[i], b[i]) > 50) red++;
  }
  return purple / (w * h) > 0.004 || red / (w * h) > 0.008;
}

// Connected areas, corners included: a number for every pixel, and [x, y, w, h, area, middle x, middle y] for every number.
function areas(mask, w, h) {
  const labels = new Int32Array(w * h), stack = new Int32Array(w * h), stats = [null];
  for (let s = 0; s < w * h; s++) {
    if (!mask[s] || labels[s]) continue;
    const id = stats.length;
    let n = 1, area = 0, sx = 0, sy = 0, x0 = w, x1 = 0, y0 = h, y1 = 0;
    stack[0] = s;
    labels[s] = id;
    while (n) {
      const p = stack[--n], x = p % w, y = (p - x) / w;
      area++;
      sx += x;
      sy += y;
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
      for (let j = Math.max(0, y - 1); j <= Math.min(h - 1, y + 1); j++) for (let i = Math.max(0, x - 1); i <= Math.min(w - 1, x + 1); i++) {
        const q = j * w + i;
        if (mask[q] && !labels[q]) labels[stack[n++] = q] = id;
      }
    }
    stats.push([x0, y0, x1 - x0 + 1, y1 - y0 + 1, area, sx / area, sy / area]);
  }
  return { labels, stats };
}

// Blanks the portrait, its frame and other marks much taller than a line of text.
function dropPictures(gray, w, h) {
  const dark = sweep(sweep(gray.map(v => v < 160 ? 1 : 0), w, h, 2, "max"), w, h, 2, "min");
  const { labels, stats } = areas(dark, w, h), lines = new Set();
  let any = false;
  stats.forEach((s, id) => {
    if (!s || s[3] < 0.11 * h) return;
    const [x, y, bw, bh] = s;
    if (bw > 0.08 * w && bw < 0.45 * w && bh > 0.15 * h && bh < 0.75 * h) for (let j = y; j < y + bh; j++) gray.fill(255, j * w + x, j * w + x + bw);
    else { lines.add(id); any = true; } // a border line, or the frame of the whole card
  });
  if (!any) return;
  const near = sweep(Uint8Array.from(labels, id => lines.has(id) ? 1 : 0), w, h, 2, "max");
  for (let i = 0; i < gray.length; i++) if (near[i]) gray[i] = 255;
}

// Blanks the rows of dots that a form is filled in on. A few dots, as in "न.पा.", are kept.
function dropDottedLines(gray, w, h) {
  const { labels, stats } = areas(Uint8Array.from(gray, v => v < 200 ? 1 : 0), w, h), runs = [];
  const small = [];
  stats.forEach((s, id) => { if (s && Math.max(s[2], s[3]) <= 0.009 * h) small.push(id); });
  small.sort((a, b) => stats[a][5] - stats[b][5]);
  for (const id of small) {
    const [, , , , , x, y] = stats[id];
    let best = null;
    for (const run of runs) {
      const [, , , , , px, py] = stats[run[run.length - 1]];
      if (x > px && x - px < 0.025 * h && Math.abs(y - py) < 0.004 * h && (!best || px > stats[best[best.length - 1]][5])) best = run;
    }
    if (best) best.push(id);
    else runs.push([id]);
  }
  const dots = new Uint8Array(stats.length);
  for (const run of runs) if (run.length >= 5) for (const id of run) dots[id] = 1;
  if (!dots.includes(1)) return;
  const near = sweep(Uint8Array.from(labels, id => dots[id]), w, h, 2, "max");
  for (let i = 0; i < gray.length; i++) if (near[i]) gray[i] = 255;
}

const INK = 190, FRESH = 85; // ink no lighter than FRESH is not worn
const LEVELS = { black: [30, 190, 95], soft: [10, 215, 130] }; // full ink, no ink, darkest part of a real stroke
const COLOUR = 2;

// The value that a share of all values under a limit lie below. The values are whole numbers.
function lowest(values, limit, share) {
  const counts = new Uint32Array(Math.ceil(limit) + 1);
  let n = 0;
  for (const v of values) if (v < limit) { counts[v]++; n++; }
  const at = (n - 1) * share, value = k => { let v = 0, seen = counts[0]; while (seen <= k) seen += counts[++v]; return v; };
  if (!n) return 0;
  const low = value(Math.floor(at)), high = value(Math.min(n - 1, Math.floor(at) + 1));
  return low + (high - low) * (at - Math.floor(at));
}

/** One kind of ink as black on white: "black", "soft" (fainter strokes too), "red", or "all". See ink() in ocr.py. */
export function ink({ planes: [r, g, b], w, h }, view) {
  const n = w * h;
  let out = new Uint8ClampedArray(n);
  if (view === "all") out = Uint8ClampedArray.from(rgbToGray([Float32Array.from(r), g, b]));
  else if (view === "red") for (let i = 0; i < n; i++) out[i] = 255 - Math.min(255, Math.max(0, (r[i] - Math.max(g[i], b[i])) * 2.2));
  else {
    let [lo, hi, core] = LEVELS[view];
    const light = new Float32Array(n), ink = new Uint8Array(n), stamp = new Uint8Array(n);
    for (let i = 0; i < n; i++) {
      // Red and yellow are bright in one colour, so they are gone already. Purple is not: it has more
      // blue than green, and counts as lighter than it is.
      const top = Math.max(r[i], g[i], b[i]), colour = b[i] - g[i];
      light[i] = top + COLOUR * Math.max(0, colour - 15);
      stamp[i] = colour > 30 && top < 225 ? 1 : 0;
    }
    // On a worn certificate even the darkest ink is gray: measure it, and move the levels with it.
    const worn = Math.min(Math.max(lowest(light, hi, 0.05) - FRESH, 0), 50);
    [lo, hi, core] = [lo + worn, hi + 0.4 * worn, core + 1.3 * worn];
    for (let i = 0; i < n; i++) {
      out[i] = Math.floor(Math.min(1, Math.max(0, (light[i] - lo) / (hi - lo))) * 255);
      ink[i] = light[i] < hi ? 1 : 0;
    }
    // Marks beside a stamp that have no dark core are what is left of it without its colour.
    const { labels, stats } = areas(ink, w, h), real = new Uint8Array(stats.length), near = new Uint8Array(stats.length);
    const around = sweep(stamp, w, h, 4, "max");
    for (let i = 0; i < n; i++) {
      if (light[i] < core) real[labels[i]] = 1;
      if (around[i]) near[labels[i]] = 1;
    }
    for (let i = 0; i < n; i++) if (labels[i] && near[labels[i]] && !real[labels[i]]) out[i] = 255;
    dropPictures(out, w, h);
    dropDottedLines(out, w, h);
  }
  const W = w + 2 * BORDER, H = h + 2 * BORDER, framed = new Uint8ClampedArray(W * H).fill(255);
  for (let y = 0; y < h; y++) framed.set(out.subarray(y * w, (y + 1) * w), (y + BORDER) * W + BORDER);
  return { data: framed, w: W, h: H };
}

const median = list => {
  const s = [...list].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};

// A function: place across the page -> the height of the middle of every line there.
function lineHeights(lines, tall) {
  const middle = b => [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2], slopes = [];
  const usual = lines.filter(l => l.length).map(line => {
    // Two lines in one box, or a stray dot, say nothing about where a line is.
    const fit = line.filter(b => b[3] - b[1] > 0.6 * tall && b[3] - b[1] < 1.4 * tall);
    return (fit.length ? fit : line).map(middle);
  });
  for (const line of usual) for (let i = 1; i < line.length; i++) if (line[i][0] - line[i - 1][0] > 2 * tall)
    slopes.push((line[i][1] - line[i - 1][1]) / (line[i][0] - line[i - 1][0]));
  const slope = slopes.length > 4 ? Math.min(0.03, Math.max(-0.03, median(slopes))) : 0;
  const found = usual.map(line => [median(line.map(([x, y]) => y - slope * x)), line.length]).sort((p, q) => p[0] - q[0] || p[1] - q[1]);
  const merged = [];
  for (const [y, n] of found) { // typed answers and their labels may have been read as two lines
    const last = merged[merged.length - 1];
    if (last && y - last[0] < 0.8 * tall) merged[merged.length - 1] = [(last[0] * last[1] + y * n) / (last[1] + n), last[1] + n];
    else merged.push([y, n]);
  }
  return x => merged.map(([y]) => y + slope * x);
}

// Rows of a mark that hold the line Nepali letters hang from: long and unbroken. ink: dark pixels in each row.
function bars(ink, width, tall) {
  if (width < 0.5 * tall) return [];
  const groups = [];
  let last = -Infinity;
  ink.forEach((n, row) => {
    if (n <= 0.6 * width) return;
    if (row - last > 0.6 * tall) groups.push([]);
    groups[groups.length - 1].push(row);
    last = row;
  });
  return groups.map(g => g[g.length >> 1]);
}

function rowsOf(labels, w, id, [x, y, bw, bh]) {
  const ink = new Array(bh).fill(0);
  for (let j = 0; j < bh; j++) for (let i = x; i < x + bw; i++) if (labels[(y + j) * w + i] === id) ink[j]++;
  return ink;
}

// Cuts marks that join two lines, where they are thinnest between the two.
function partLines(dark, w, h, heights, tall) {
  const { labels, stats } = areas(dark, w, h);
  stats.forEach((s, id) => {
    if (!s) return;
    const [x, y, bw, bh] = s;
    if (bh <= 1.3 * tall || bh >= 4.5 * tall || bw < 0.3 * tall) return;
    const ink = rowsOf(labels, w, id, s), tops = bars(ink, bw, tall), spans = [];
    if (tops.length > 1) for (let k = 1; k < tops.length; k++) spans.push([tops[k - 1] + 0.5 * tall, tops[k] - 0.05 * tall]); // two words with a line above their letters
    else {
      const inside = heights(x + bw / 2).map(m => m - y).filter(m => m > 0.15 * tall && m < bh - 0.15 * tall);
      for (let k = 1; k < inside.length; k++) spans.push([inside[k - 1] + 0.35 * tall, inside[k] - 0.35 * tall]);
    }
    for (const [from, to] of spans) {
      const a = Math.round(from), b = Math.max(Math.round(to), a + 1);
      if (a >= bh) continue;
      let row = a;
      for (let j = a; j < Math.min(b, bh); j++) if (ink[j] < ink[row]) row = j;
      for (let i = x; i < x + bw; i++) if (labels[(y + row) * w + i] === id) dark[(y + row) * w + i] = 0;
    }
  });
}

// Rows of four or more letters that belong to no line, such as a number typed between two of them.
function strays(marks, tall) {
  const runs = [];
  for (const [x, y, w, h] of marks) {
    if (h > 1.4 * tall) continue;
    const box = [x, y, x + w, y + h];
    const run = runs.find(r => { const a = r[r.length - 1]; return box[0] - a[2] < 0.6 * tall && Math.abs(box[1] + box[3] - a[1] - a[3]) < 0.5 * tall; });
    if (run) run.push(box);
    else runs.push([box]);
  }
  return runs.filter(r => r.length > 3);
}

// How far down to move each mark, so that the words of a row stand at one height. Typed answers often sit higher.
function level(ids, stats, labels, w, tall) {
  const words = [], down = new Map();
  let right = -Infinity;
  for (const id of ids) {
    const [x, , bw] = stats[id];
    if (x - right > 0.3 * tall) { words.push([]); right = 0; }
    words[words.length - 1].push(id);
    right = Math.max(right, x + bw);
  }
  const tops = words.map(word => {
    // Digits have no line above them, but reach up to it.
    const found = word.filter(id => stats[id][3] >= 0.5 * tall).map(id => stats[id][1] + (bars(rowsOf(labels, w, id, stats[id]), stats[id][2], tall)[0] ?? 0));
    return found.length ? median(found) : null;
  });
  const known = tops.filter(t => t !== null), low = known.length ? Math.max(...known) : 0;
  let last = known[0] ?? 0;
  words.forEach((word, k) => {
    last = tops[k] ?? last;
    for (const id of word) down.set(id, low - last > 0.2 * tall ? Math.trunc(low - last) : 0);
  });
  return down;
}

/** Cuts each line at its wide gaps and gives every piece a row of its own. See lay_out() in ocr.py.
 *  lines: boxes of the words already found, line by line. Returns {data, w, h, places} or null. */
export function layOut({ data, w, h }, lines) {
  if (!lines.some(l => l.length)) return null;
  const tall = median(lines.flat().map(b => b[3] - b[1])), dark = Uint8Array.from(data, v => v < INK ? 1 : 0);
  let heights = lineHeights(lines, tall);
  partLines(dark, w, h, heights, tall);
  const { labels, stats } = areas(dark, w, h), usable = [];
  // Not frames, underlines, pictures or specks.
  stats.forEach((s, id) => {
    if (s && s[4] >= 6 && s[3] <= 2.2 * tall && !(s[3] > 1.2 * tall && s[2] < 0.25 * tall) && !(s[2] > 2.5 * tall && s[3] < 0.4 * tall)) usable.push(id);
  });
  const nearest = id => {
    const [x, y, bw, bh] = stats[id], away = heights(x + bw / 2).map(m => Math.abs(m - y - bh / 2)), least = Math.min(...away);
    return least < 0.9 * tall ? away.indexOf(least) : -1;
  };
  let letters = usable.filter(id => stats[id][3] >= 0.5 * tall);
  const loose = strays(letters.filter(id => nearest(id) < 0).sort((a, b) => stats[a][0] - stats[b][0]).map(id => stats[id]), tall);
  if (loose.length) heights = lineHeights([...lines, ...loose], tall);
  const lineOf = new Map(letters.map(id => [id, nearest(id)]));
  letters = letters.filter(id => lineOf.get(id) >= 0);
  if (!letters.length) return null;
  for (const id of usable) if (stats[id][3] < 0.5 * tall) {
    // A vowel sign or dot belongs to the letters it stands by. Between two lines, it more often hangs from the upper one.
    const [x, y, bw, bh] = stats[id];
    let least = 0.9 * tall, line = -1;
    for (const l of letters) {
      const [lx, ly, lw, lh] = stats[l], dx = Math.max(lx - x - bw, x - lx - lw, 0), dy = Math.max(ly - y - bh, y - ly - lh, 0);
      const away = Math.hypot(dx, 1.5 * dy) + (ly + lh / 2 > y + bh / 2 ? 0.12 * tall : 0);
      if (away < least) [least, line] = [away, lineOf.get(l)];
    }
    lineOf.set(id, line);
  }
  const parts = heights(0).map(() => []), cuts = [];
  for (const id of usable) if (lineOf.get(id) >= 0) parts[lineOf.get(id)].push(id);
  parts.forEach((ids, li) => {
    ids.sort((a, b) => stats[a][0] - stats[b][0]);
    const pieces = [];
    let right = -Infinity;
    for (const id of ids) {
      if (stats[id][0] - right > 1.6 * tall) { pieces.push([]); right = 0; }
      pieces[pieces.length - 1].push(id);
      right = Math.max(right, stats[id][0] + stats[id][2]);
    }
    for (const piece of pieces) if (piece.some(id => stats[id][3] >= 0.5 * tall)) {
      const s = piece.map(id => stats[id]), x0 = Math.min(...s.map(a => a[0])), y0 = Math.min(...s.map(a => a[1]));
      const cw = Math.max(...s.map(a => a[0] + a[2])) - x0, ch = Math.max(...s.map(a => a[1] + a[3])) - y0;
      const down = level(piece, stats, labels, w, tall);
      cuts.push({ li, x0, y0, cw, ch, down, tall: ch + Math.max(...down.values()) });
    }
  });
  if (!cuts.length) return null;
  const gap = Math.round(0.7 * tall), W = Math.max(...cuts.map(c => c.cw)) + 2 * gap, H = cuts.reduce((n, c) => n + c.tall + gap, gap);
  const out = new Uint8ClampedArray(W * H).fill(255), places = [];
  let y = gap;
  for (const { li, x0, y0, cw, ch, down, tall: room } of cuts) {
    for (const d of new Set(down.values())) {
      const own = new Uint8Array(cw * ch);
      for (let j = 0; j < ch; j++) for (let i = 0; i < cw; i++) own[j * cw + i] = down.get(labels[(y0 + j) * w + x0 + i]) === d ? 1 : 0;
      const keep = sweep(own, cw, ch, 2, "max");
      for (let j = 0; j < ch; j++) for (let i = 0; i < cw; i++) if (keep[j * cw + i]) {
        const at = (y + d + j) * W + gap + i;
        out[at] = Math.min(out[at], data[(y0 + j) * w + x0 + i]);
      }
    }
    places.push([y - gap / 2, y + room + gap / 2, li, x0 - gap, y0 - y]);
    y += room + gap;
  }
  return { data: out, w: W, h: H, places };
}

/** Rounds off the ragged edges of worn letters. */
export function soften({ data, w, h, ...rest }) {
  const k = Array.from({ length: 9 }, (_, i) => Math.exp(-((i - 4) ** 2) / (2 * 1.2 ** 2))), all = k.reduce((a, b) => a + b);
  const mirror = (i, n) => i < 0 ? -i : i >= n ? 2 * n - 2 - i : i;
  const across = new Float32Array(w * h), out = new Uint8ClampedArray(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    let s = 0;
    for (let i = 0; i < 9; i++) s += k[i] * data[y * w + mirror(x + i - 4, w)];
    across[y * w + x] = s / all;
  }
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    let s = 0;
    for (let i = 0; i < 9; i++) s += k[i] * across[mirror(y + i - 4, h) * w + x];
    out[y * w + x] = s / all;
  }
  return { ...rest, data: out, w, h };
}

if (typeof WorkerGlobalScope !== "undefined" && self instanceof WorkerGlobalScope) {
  let photo = null, cards = new Map(), last = null, corners = {};
  const card = (turns, side) => {
    const key = `${turns}/${side}`;
    if (!cards.has(key)) {
      if (cards.size > 1) cards.delete(cards.keys().next().value); // two at a time, to spare small devices
      cards.set(key, straighten(photo, turns, side, corners));
    }
    return cards.get(key);
  };
  self.onmessage = ({ data: m }) => {
    try {
      if (m.photo) [photo, cards, last, corners] = [m.photo, new Map(), null, {}];
      let out;
      if (m.ask === "overprinted") out = overprinted(straighten(photo, 0, 1000, corners));
      else {
        const key = `${m.turns}/${m.longSide}/${m.view}`;
        if (last?.key !== key) last = { key, ...ink(card(m.turns, m.longSide), m.view) };
        out = m.lines ? layOut(last, m.lines) : { data: last.data.slice(), w: last.w, h: last.h };
        if (out && m.soften) out = soften(out);
      }
      self.postMessage({ id: m.id, out }, out?.data ? [out.data.buffer] : []);
    } catch (e) {
      self.postMessage({ id: m.id, error: String(e) });
    }
  };
}
