// Photo clean-up, as in src/nagarikta/ocr.py: find the certificate, straighten it, even out the light.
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

// Separable running extreme (max or min) or mean over a square window.
function sweep(src, w, h, r, kind) {
  const line = (get, set, n) => {
    if (kind === "mean") {
      let sum = 0;
      for (let i = -r; i <= r; i++) sum += get(Math.min(n - 1, Math.max(0, i)));
      for (let i = 0; i < n; i++) {
        set(i, sum / (2 * r + 1));
        sum += get(Math.min(n - 1, i + r + 1)) - get(Math.max(0, i - r));
      }
      return;
    }
    const better = kind === "max" ? (a, b) => a >= b : (a, b) => a <= b, queue = new Int32Array(n);
    let head = 0, tail = 0;
    for (let i = 0; i < n + r; i++) {
      if (i < n) {
        while (tail > head && better(get(i), get(queue[tail - 1]))) tail--;
        queue[tail++] = i;
      }
      if (i >= r) {
        while (queue[head] < i - 2 * r) head++;
        set(i - r, get(queue[head]));
      }
    }
  };
  const mid = new Float32Array(w * h), out = new Float32Array(w * h);
  for (let y = 0; y < h; y++) line(i => src[y * w + i], (i, v) => { mid[y * w + i] = v; }, w);
  for (let x = 0; x < w; x++) line(i => mid[i * w + x], (i, v) => { out[i * w + x] = v; }, h);
  return out;
}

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

// Projective map from the unit square to four corners.
function squareTo([p0, p1, p2, p3]) {
  const dx = p0[0] - p1[0] + p2[0] - p3[0], dy = p0[1] - p1[1] + p2[1] - p3[1];
  const ax = p1[0] - p2[0], ay = p1[1] - p2[1], bx = p3[0] - p2[0], by = p3[1] - p2[1], det = ax * by - bx * ay;
  const g = (dx * by - bx * dy) / det, k = (ax * dy - dx * ay) / det;
  const a = p1[0] - p0[0] + g * p1[0], b = p3[0] - p0[0] + k * p3[0], d = p1[1] - p0[1] + g * p1[1], e = p3[1] - p0[1] + k * p3[1];
  return (u, v) => {
    const z = g * u + k * v + 1;
    return [(a * u + b * v + p0[0]) / z, (d * u + e * v + p0[1]) / z];
  };
}

const cubic = t => {
  t = Math.abs(t);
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

/** gray: {data, w, h}. Returns a cleaned gray image whose longer side is longSide, plus a border. */
export function clean(gray, turns, longSide) {
  let g = rotate(gray, turns);
  const quad = findCard(g) || [[0, 0], [g.w, 0], [g.w, g.h], [0, g.h]];
  const w = Math.max(dist(quad[0], quad[1]), dist(quad[3], quad[2])), h = Math.max(dist(quad[0], quad[3]), dist(quad[1], quad[2]));
  const scale = longSide / Math.max(w, h), W = Math.round(w * scale), H = Math.round(h * scale);
  let at = quad;
  if (scale < 0.75) { // average first, or fine strokes vanish between samples
    const small = shrink(g.data, g.w, g.h, scale);
    at = quad.map(p => [p[0] * small.w / g.w, p[1] * small.h / g.h]);
    g = small;
  }
  const map = squareTo(at), flat = new Float32Array(W * H), px = (x, y) => g.data[Math.min(g.h - 1, Math.max(0, y)) * g.w + Math.min(g.w - 1, Math.max(0, x))];
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const [u, v] = map((x + .5) / W, (y + .5) / H), fx = u - .5, fy = v - .5, ix = Math.floor(fx), iy = Math.floor(fy);
    const a = cubic(fx - ix + 1), b = cubic(fx - ix), c = cubic(ix + 1 - fx), d = cubic(ix + 2 - fx);
    let sum = 0;
    for (let j = -1; j < 3; j++) sum += cubic(fy - iy - j) * (a * px(ix - 1, iy + j) + b * px(ix, iy + j) + c * px(ix + 1, iy + j) + d * px(ix + 2, iy + j));
    flat[y * W + x] = Math.min(255, Math.max(0, sum));
  }
  // The paper's own brightness: the lightest value nearby, smoothed.
  let light = sweep(flat, W, H, 7, "max");
  light = sweep(sweep(light, W, H, 14, "mean"), W, H, 14, "mean");
  const OW = W + 2 * BORDER, OH = H + 2 * BORDER, out = new Uint8ClampedArray(OW * OH).fill(255);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++)
    out[(y + BORDER) * OW + x + BORDER] = 255 * flat[y * W + x] / Math.max(1, light[y * W + x]);
  return { data: out, w: OW, h: OH };
}

if (typeof WorkerGlobalScope !== "undefined" && self instanceof WorkerGlobalScope) {
  let gray = null;
  self.onmessage = ({ data: m }) => {
    try {
      if (m.gray) gray = m.gray;
      const out = clean(gray, m.turns, m.longSide);
      self.postMessage({ id: m.id, out }, [out.data.buffer]);
    } catch (e) {
      self.postMessage({ id: m.id, error: String(e) });
    }
  };
}
