// Reads a certificate photo entirely in this browser. Loads its parts only when first used.

import { createRules, extract, maskResult } from "./rules.js";
import Tesseract from "./vendor/tesseract.esm.min.js";

const here = f => new URL(f, import.meta.url).href;
const LONG = 2200, SECOND = 1700, BORDER = 20, LIMIT = 45000;

/** An error whose message is meant for the visitor. */
class ReadError extends Error { forVisitors = true; }

let rules, cleaner, calls = 0;
const engines = {};
const waiting = new Map();

function engine(lang) {
  return engines[lang] ??= Tesseract.createWorker(lang.split("+"), 1, {
    workerPath: here("vendor/worker.min.js"), corePath: here("vendor/tesseract-core-simd-lstm.wasm.js"),
    langPath: here("data").replace(/\/$/, ""), gzip: true, workerBlobURL: false, cacheMethod: "none", errorHandler() {},
  }).then(async w => {
    await w.setParameters({ tessedit_pageseg_mode: "6", user_defined_dpi: "300" });
    return w;
  }).catch(e => { delete engines[lang]; throw e; });
}

function loadRules() {
  return rules ??= Promise.all([fetch(here("data/places.json")), fetch(here("data/bs_months.csv")), fetch(here("data/former_units.json"))])
    .then(async ([p, c, f]) => {
      if (!p.ok || !c.ok || !f.ok) throw new Error("rules");
      return createRules(await p.json(), await c.text(), await f.json());
    }).catch(e => { rules = undefined; throw e; });
}

export async function load() {
  try {
    await Promise.all([loadRules(), engine("nep+eng"), engine("nep")]);
  } catch {
    throw new ReadError("The reader could not be loaded. Check your connection, or try a recent browser.");
  }
}

async function toPlanes(blob) {
  let bitmap;
  try {
    bitmap = await createImageBitmap(blob);
  } catch {
    throw new ReadError("This picture cannot be opened. Use a JPEG or PNG photo.");
  }
  if (Math.min(bitmap.width, bitmap.height) < 200) throw new ReadError("This picture is too small to read.");
  const scale = Math.min(1, 3000 / Math.max(bitmap.width, bitmap.height));
  const c = document.createElement("canvas");
  c.width = Math.round(bitmap.width * scale);
  c.height = Math.round(bitmap.height * scale);
  const ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.imageSmoothingQuality = "high";
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.drawImage(bitmap, 0, 0, c.width, c.height);
  bitmap.close();
  const rgba = ctx.getImageData(0, 0, c.width, c.height).data;
  const planes = [0, 1, 2].map(p => {
    const data = new Uint8ClampedArray(c.width * c.height);
    for (let i = 0; i < data.length; i++) data[i] = rgba[4 * i + p];
    return data;
  });
  return { planes, w: c.width, h: c.height };
}

function clean(message) {
  if (!cleaner) {
    cleaner = new Worker(here("image.js"), { type: "module" });
    const settle = (id, f) => { const w = waiting.get(id); waiting.delete(id); if (w) f(w); };
    cleaner.onmessage = ({ data: m }) => settle(m.id, w => m.error ? w.no(new Error(m.error)) : w.yes(m.out));
    cleaner.onerror = e => { cleaner = null; [...waiting.keys()].forEach(id => settle(id, w => w.no(e))); };
  }
  return new Promise((yes, no) => {
    waiting.set(++calls, { yes, no });
    cleaner.postMessage({ ...message, id: calls });
  });
}

function toCanvas({ data, w, h }) {
  const c = document.createElement("canvas");
  [c.width, c.height] = [w, h];
  const img = new ImageData(w, h);
  for (let i = 0; i < data.length; i++) {
    img.data[4 * i] = img.data[4 * i + 1] = img.data[4 * i + 2] = data[i];
    img.data[4 * i + 3] = 255;
  }
  c.getContext("2d").putImageData(img, 0, 0);
  return c;
}

function pageFromTsv(tsv) {
  const lines = new Map();
  for (const row of tsv.split("\n")) {
    const c = row.split("\t");
    if (c.length < 12 || c[0] !== "5" || !c[11].trim()) continue;
    const [l, t, w, h] = c.slice(6, 10).map(Number), key = c.slice(1, 5).join();
    if (!lines.has(key)) lines.set(key, []);
    lines.get(key).push({ text: c[11].trim(), conf: Math.max(0, +c[10]) / 100, box: [l, t, l + w, t + h] });
  }
  return { lines: [...lines.values()] };
}

async function ocr(canvas, lang) {
  const worker = await engine(lang);
  let timer;
  const late = new Promise((_, no) => {
    timer = setTimeout(() => {
      delete engines[lang];
      worker.terminate();
      no(new ReadError("This photo has too much noise or background detail to read. Take a closer, sharper one."));
    }, LIMIT);
  });
  try {
    const { data } = await Promise.race([worker.recognize(canvas, {}, { tsv: true, text: false }), late]);
    return pageFromTsv(data.tsv || "");
  } finally {
    clearTimeout(timer);
  }
}

const quality = page => page.lines.flat().reduce((s, w) => s + (w.conf > .5 && w.text.length > 1 ? w.conf * w.text.length : 0), 0);

const resize = (page, ratio) => ({
  lines: page.lines.map(l => l.map(w => ({ ...w, box: w.box.map(v => Math.round((v - BORDER) * ratio + BORDER)) }))),
});

// Words read from a laid-out picture, back in their lines and positions.
function putBack(page, places) {
  const lines = new Map();
  for (const w of page.lines.flat()) {
    const cy = (w.box[1] + w.box[3]) / 2, at = places.find(p => p[0] <= cy && cy < p[1]);
    if (!at) continue;
    const [, , li, dx, dy] = at;
    if (!lines.has(li)) lines.set(li, []);
    lines.get(li).push({ ...w, box: [w.box[0] + dx, w.box[1] + dy, w.box[2] + dx, w.box[3] + dy] });
  }
  return { lines: [...lines.keys()].sort((a, b) => a - b).map(k => lines.get(k).sort((a, b) => a.box[0] - b.box[0])) };
}

async function readPhoto(blob, onStep) {
  onStep("Straightening the photo");
  const layered = await clean({ photo: await toPlanes(blob), ask: "overprinted" });
  const views = layered ? ["black", "all"] : ["all", "black"];
  let best = null;
  search: for (const view of views) for (const turns of [0, 2, 1, 3]) {
    const canvas = toCanvas(await clean({ turns, longSide: LONG, view }));
    onStep(turns ? "Trying the photo another way up" : "Reading the text", best ? null : canvas);
    const page = await ocr(canvas, "nep+eng"), found = Object.keys(extract(page)), score = [found.length, quality(page)];
    if (!best || score[0] > best.score[0] || (score[0] === best.score[0] && score[1] > best.score[1])) best = { score, page, canvas, turns, view, found };
    if (found.length >= 4) break search;
  }
  const { page, canvas, turns, view } = best;
  onStep("Reading it again to double-check", canvas);
  const lang = best.found.filter(k => k.endsWith("_en")).length * 2 > best.found.length ? "eng" : "nep";
  const words = p => p.lines.map(l => l.filter(w => [...w.text].length > 1 && w.conf > 0.3).map(w => w.box));
  // other: with another model, whose mistakes are not the same ones, and softer edges, as worn letters are ragged.
  const lineByLine = async (how, lines, other) => {
    const model = other && lang === "nep" ? "nep_std" : lang;
    const laid = await clean({ turns, ...how, lines: words(lines), soften: other });
    return laid ? putBack(await ocr(toCanvas(laid), model), laid.places) : ocr(toCanvas(await clean({ turns, ...how })), model);
  };
  // Both sizes of picture have the same border, which does not grow with them.
  const ratio = LONG / SECOND;
  if (view === "all") page.others = [resize(await ocr(toCanvas(await clean({ turns, longSide: SECOND, view })), lang), ratio)];
  else {
    page.others = await Promise.all([true, false].map(other => lineByLine({ longSide: LONG, view }, page, other))); // each model has its own worker
    // One more reading, of a softer and smaller picture, helps to decide between two that differ.
    if (Object.values(extract(page)).some(r => !r.agrees)) page.others.push(resize(await lineByLine({ longSide: SECOND, view: "soft" }, resize(page, 1 / ratio), true), ratio));
  }
  if (best.score[0] && !extract(page).issuing_office) page.heading = await ocr(toCanvas(await clean({ turns, longSide: LONG, view: "red" })), lang);
  return best;
}

let queue = Promise.resolve();
/** photos: {front?, back?} blobs. Returns {result, pictures: {front?, back?} canvases}. */
export function read(photos, onStep = () => {}) {
  const run = queue.then(async () => {
    const pages = {}, pictures = {};
    const r = await loadRules();
    for (const side of ["front", "back"]) if (photos[side]) {
      const best = await readPhoto(photos[side], onStep);
      [pages[side], pictures[side]] = [best.page, best.canvas];
    }
    return { result: r.process(pages.front || null, pages.back || null), pictures };
  });
  queue = run.catch(() => {});
  return run;
}

/** Words on a typed form in English letters, read twice. Returns {pages: [page, page], picture}. */
export function readWords(blob, onStep = () => {}) {
  const run = queue.then(async () => {
    onStep("Straightening the form");
    await clean({ photo: await toPlanes(blob), ask: "overprinted" });
    const picture = toCanvas(await clean({ turns: 0, longSide: LONG, view: "all" }));
    onStep("Reading the form", picture);
    const first = await ocr(picture, "eng");
    const second = await ocr(toCanvas(await clean({ turns: 0, longSide: SECOND, view: "all" })), "eng");
    return { pages: [first, second], picture };
  });
  queue = run.catch(() => {});
  return run;
}
export { maskResult };
