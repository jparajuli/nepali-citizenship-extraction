// Reads exported photos with the browser demo in Chromium. Needs Playwright.
//
//   python tools/evaluate.py --count 100 --seed 1000 --export out/bench
//   python -m http.server 8200 --directory browser &
//   node tools/evaluate_browser.mjs out/bench http://127.0.0.1:8200/bench.html
//   python tools/evaluate.py --count 100 --seed 1000 --browser out/bench
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";

const { chromium } = createRequire(import.meta.url)("playwright");
const [folder, url, tabs = "3"] = process.argv.slice(2);
const todo = readdirSync(folder).filter(f => f.endsWith(".jpg")).sort(), times = [];
await Promise.all(Array.from({ length: +tabs }, async () => {
  const browser = await chromium.launch(), page = await browser.newPage();
  await page.goto(url);
  await page.waitForFunction("window.ready");
  for (let f; (f = todo.shift());) {
    const { result, ms } = await page.evaluate(x => window.readBase64(x), readFileSync(join(folder, f)).toString("base64"));
    times.push(ms);
    writeFileSync(join(folder, f.replace(".jpg", ".json")), JSON.stringify(result));
  }
  await browser.close();
}));
times.sort((a, b) => a - b);
console.log(`${times.length} photos, median ${(times[times.length >> 1] / 1000).toFixed(1)} s with ${tabs} tabs busy`);
