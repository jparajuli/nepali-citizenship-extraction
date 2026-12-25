// Reads {today, cases: [{front, back, others, conf, mask}]} on stdin, prints the browser rules' results.
import { readFileSync } from "node:fs";
import { createRules, maskResult, pageFromText } from "../browser/rules.js";

const data = new URL("../src/nagarikta/data/", import.meta.url);
const rules = createRules(JSON.parse(readFileSync(new URL("places.json", data))), readFileSync(new URL("bs_months.csv", data), "utf8"),
  JSON.parse(readFileSync(new URL("former_units.json", data))));
const { today, cases } = JSON.parse(readFileSync(0, "utf8"));
const page = (text, conf) => {
  const p = pageFromText(text);
  if (conf) { let i = 0; for (const line of p.lines) for (const w of line) w.conf = conf[i++ % conf.length]; }
  return p;
};
console.log(JSON.stringify(cases.map(c => {
  const front = page(c.front, c.conf);
  front.others = c.others.map((t, i) => page(t, c.conf && [...c.conf.slice(i + 1), ...c.conf.slice(0, i + 1)]));
  const r = rules.process(front, page(c.back, c.conf), today);
  return c.mask ? maskResult(r, c.mask) : r;
})));
