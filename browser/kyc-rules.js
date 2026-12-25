// Compares a KYC form with a citizenship certificate. A prototype for one invented form.
import { CONSONANTS, ENGLISH, VOWELS, fold, ratio, sound, toLatin } from "./rules.js";

/** The lines of our invented form. Another company's form needs its own list. */
export const FORM = [
  ["full_name", "Full name"], ["certificate_number", "Citizenship number"], ["date_of_birth", "Date of birth (BS)"],
  ["father_name", "Father's name"], ["mother_name", "Mother's name"], ["permanent_address", "Permanent address"],
  ["occupation", "Occupation"], ["income", "Source of income"], ["mobile", "Mobile number"],
];

/** page: {lines: [[{text, conf, box}]]}. Gives {key: {text, conf, box}}, text "" when the line is there but empty. */
export function readLines(page) {
  const out = {};
  for (const [key, label] of FORM) {
    const n = label.split(" ").length;
    let best = null;
    for (const line of page.lines) {
      const score = ratio(fold(line.slice(0, n).map(w => w.text).join("")), fold(label));
      if (score >= 85 && score > (best?.score ?? 0)) best = { score, words: line.slice(n) };
    }
    if (!best) continue;
    const words = best.words.filter(w => /[A-Za-z0-9]/.test(w.text)), box = f => i => f(...words.map(w => w.box[i]));
    const text = words.map(w => w.text).join(" ").replace(/^[\s:.,|_-]+|[\s:.,|_-]+$/g, "");
    out[key] = text ? { text, conf: Math.min(...words.map(w => w.conf)), box: [box(Math.min)(0), box(Math.min)(1), box(Math.max)(2), box(Math.max)(3)] }
      : { text: "", conf: null, box: null };
  }
  return out;
}

function latinKey(word) {
  let s = word.toLowerCase().replace(/[^a-z]/g, "");
  for (const [spelling, one] of ENGLISH) s = s.replace(spelling, one);
  return s.replace(/y/g, "i").replace(/(.)\1+/g, "$1");
}

// Nepali does not write the short a, and English may leave it out. The long one must be there: राम is not रमा.
function nepaliPattern(word) {
  const chars = [...word.replace(/ज्ञ/g, "ग्य").replace(/सिंह/g, "सिङ्घ").replace(/[़\u200c\u200d]/g, "")], out = [];
  chars.forEach((c, i) => {
    if (!CONSONANTS[c]) { if (VOWELS[c]) out.push(VOWELS[c]); return; }
    out.push(c === "य" ? "i" : c === "ब" || c === "भ" ? "v" : CONSONANTS[c]);
    // At the end only after a joined consonant, as in Krishna: कमल is not Kamala.
    if (i === chars.length - 1 ? chars[i - 1] === "\u094d" : !/[\u093e-\u094d]/.test(chars[i + 1])) out.push("a?");
  });
  return new RegExp(`^${out.join("").replace(/m(?=[vpf])/g, "n").replace(/([a-z]+?)\1/g, "$1").replace(/ng(?=[gk])/g, "n")}$`);
}

/** "same", "close" or "different" for a name in Nepali and one in English letters. */
export function compareNames(nepali, english) {
  const a = nepali.trim().split(/\s+/), b = english.trim().split(/\s+/);
  const fits = (x, y) => nepaliPattern(x).test(latinKey(y));
  if (a.length === b.length && a.every((w, i) => fits(w, b[i]))) return "same";
  return ratio(sound(nepali), sound(english)) >= 75 ? "close" : "different";
}

const digits = s => toLatin(s).replace(/\D/g, "");
const place = s => sound(s.replace(/\b(sub-?metropolitan city|metropolitan city|rural municipality|municipality)\b/gi, ""));

function compareAddress(home, text) {
  const parts = text.split(",").map(p => p.trim()), ward = digits(parts.at(-1) || "");
  const town = home.municipality?.en || home.municipality?.ne || "";
  if (sound(parts[0]) !== sound(home.district.en)) return "The district differs.";
  if (!town || parts.length < 3) return "The town or village could not be compared.";
  if (place(parts[1]) !== place(town)) return home.municipality.former
    ? `The town differs. ${town} is from before the changes of 2073 BS, so this may be a move or only a new name.` : "The town or village differs.";
  return Number(ward) === home.ward ? "" : "The ward number differs.";
}

/** form: from readLines, card: fields of the reader's result.
 *  Gives [{key, label, form, card, state: "ok" | "look", why}]. Only an agreement is "ok"; every doubt is "look". */
export function compare(form, card) {
  return FORM.map(([key, label]) => {
    const f = form[key], c = card[key], row = { key, label, form: f || null, card: c || null };
    const look = why => ({ ...row, state: "look", why }), ok = why => ({ ...row, state: "ok", why });
    if (!f) return look("This line was not found on the form.");
    if (!f.sure) return look("The form is not clear enough here.");
    if (!f.text) return look("Not filled in on the form.");
    if (!(key in card)) {
      if (key === "mobile" && !/^9\d{9}$/.test(digits(f.text))) return look("This does not look like a mobile number.");
      return ok("Filled in. The certificate does not show this.");
    }
    if (c.value === null) return look("Not found on the certificate.");
    let why = "";
    if (key.endsWith("_name")) {
      const same = compareNames(c.value, f.text);
      if (same !== "same") why = same === "close" ? "The names are close, but not the same." : "The names differ.";
    } else if (key === "certificate_number") why = digits(c.value) === digits(f.text) ? "" : "The numbers differ.";
    else if (key === "date_of_birth") why = digits(c.value.bs) === digits(f.text) ? "" : "The dates differ.";
    else why = compareAddress(c.value, f.text);
    if (why) return look(c.review ? `${why} The certificate is also hard to read here.` : why);
    return ok(c.review ? "Matches. The certificate is hard to read here, but the form says the same." : "Matches.");
  });
}

/** Two readings of one form. A line is sure when both say the same, or both find it empty. */
export function bothReadings([first, second]) {
  const a = readLines(first), b = readLines(second), same = s => s.toLowerCase().replace(/[^a-z0-9]/g, "");
  return Object.fromEntries(Object.entries(a).map(([key, f]) => [key, { ...f, sure: !!b[key] && same(f.text) === same(b[key].text) }]));
}
