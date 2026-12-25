// The rules of src/nagarikta (text, digits, bs, gazetteer, extract, pipeline, mask) for the browser.
// Python is the reference. tests/test_browser_rules.py runs both on the same input and compares
// everything, so change the Python first and then this file.

// ---- text and digits

const SAME = { "ी": "ि", "ू": "ु", "ँ": "ं", "ब": "व", "श": "स", "ष": "स", "ॉ": "ा", "़": "", "\u200c": "", "\u200d": "" };
export const fold = s => s.normalize("NFC").replace(/[ीूँबशषॉ़\u200c\u200d]/g, c => SAME[c]).toLowerCase()
  .replace(/[^\p{L}\p{N}\u0900-\u0963]/gu, "");
const toDevanagari = s => s.replace(/\d/g, c => String.fromCharCode(0x966 + +c));
export const toLatin = s => s.replace(/[०-९]/g, c => c.charCodeAt(0) - 0x966);

const LOOKALIKE = { "ट": "8", "र": "2", O: "0", o: "0", l: "1", I: "1", "|": "1" };
export function repair(s) {
  const latin = toLatin(s);
  const out = latin.replace(/[^\s/\-–—.,:।]+/g, t =>
    /^[0-9टरOolI|]+$/.test(t) ? t.replace(/[^0-9]/g, c => LOOKALIKE[c]) : t);
  return [out, out !== latin];
}

const round = x => Number(x.toFixed(3)); // rounds the exact value, as Python does

// Same measure as rapidfuzz.fuzz.ratio: 2 * longest common subsequence / total length.
export function ratio(a, b) {
  if (!a.length && !b.length) return 100;
  let row = new Uint16Array(b.length + 1);
  for (let i = 0; i < a.length; i++) {
    let diagonal = 0;
    for (let j = 0; j < b.length; j++) {
      const up = row[j + 1];
      row[j + 1] = a[i] === b[j] ? diagonal + 1 : Math.max(up, row[j]);
      diagonal = up;
    }
  }
  return 200 * row[b.length] / (a.length + b.length);
}

// ---- labels (extract.py)

const LABELS = {
  _header: ["नेपाल सरकार", "श्री ५ को सरकार", "गृह मन्त्रालय", "नागरिकताको प्रमाणपत्र", "नेपाली नागरिकताको प्रमाणपत्र",
    "Government of Nepal", "Ministry of Home Affairs", "Nepali Citizenship Certificate"],
  issuing_office: ["जिल्ला प्रशासन कार्यालय", "इलाका प्रशासन कार्यालय", "जारी गर्ने कार्यालय"],
  certificate_number: ["ना.प्र.नं.", "ना.प्र.न.", "नागरिकता प्रमाणपत्र नं.", "नागरिकता नं.", "प्रमाणपत्र नं."],
  full_name: ["नाम थर", "नाम, थर", "पूरा नाम थर", "पूरा नाम"],
  sex: ["लिङ्ग", "लिंग"],
  birth_place: ["जन्म स्थान"],
  permanent_address: ["स्थायी बासस्थान", "स्थायी ठेगाना"],
  date_of_birth: ["जन्म मिति"],
  father_name: ["बाबुको नाम थर", "बाबुको नाम", "पिताको नाम थर", "पिताको नाम"],
  mother_name: ["आमाको नाम थर", "आमाको नाम", "माताको नाम थर"],
  issue_date: ["जारी मिति", "जारी गरेको मिति"],
  _spouse: ["पतिको नाम थर", "पत्नीको नाम थर", "पति/पत्नीको नाम थर", "पति/पत्नीको नाम"],
  _relative_address: ["ठेगाना"],
  _nationality: ["नागरिकता"],
  _type: ["नागरिकताको किसिम", "नागरिकताको प्रकार"],
  _officer: ["नागरिकता जारी गर्ने अधिकारीको", "जारी गर्ने अधिकारीको नाम थर", "प्रमाणपत्र जारी गर्ने अधिकारी",
    "अधिकारीको नाम थर", "अधिकारीको"],
  _rank: ["दर्जा", "दस्तखत"],
  issuing_office_en: ["District Administration Office", "Area Administration Office", "Issuing Office"],
  certificate_number_en: ["Citizenship Certificate No", "Citizenship No", "Certificate No"],
  full_name_en: ["Full Name"],
  sex_en: ["Sex", "Gender"],
  birth_place_en: ["Birth Place", "Place of Birth"],
  permanent_address_en: ["Permanent Address"],
  date_of_birth_en: ["Date of Birth (AD)", "Date of Birth"],
  father_name_en: ["Father's Name"],
  mother_name_en: ["Mother's Name"],
  issue_date_en: ["Date of Issue", "Issue Date"],
  _spouse_en: ["Spouse's Name", "Husband's Name", "Wife's Name"],
  _officer_en: ["Issuing Officer", "Officer's Name"],
};
const FORMS = Object.entries(LABELS).flatMap(([key, labels]) => labels.map(l => [key, fold(l)]));
// Surnames that differ from a label by a letter or two.
const SURNAMES = [fold("अधिकारी"), fold("दर्जी")];
const isSurname = (folded, start, labelScore) => start > 0 && !!folded[start - 1] && ratio(folded[start - 1], fold("गर्ने")) < 70
  && Math.max(...SURNAMES.map(s => ratio(folded[start], s))) >= Math.max(labelScore, 80);
const cutoff = f => /^[\x00-\x7f]*$/.test(f) ? 88 : f.length >= 8 ? 78 : 80;
const base = key => key.replace(/_en$/, "");
const RELATIVES = new Set(["father_name", "mother_name", "_spouse"]);
const KEEPS_CONTEXT = new Set(["_relative_address", "_nationality", "_type", "_rank"]);
const MULTILINE = new Set(["birth_place", "permanent_address", "date_of_birth", "issue_date"]);
const MAX_LINES = 3;
const NUMERIC = new Set(["certificate_number", "date_of_birth", "issue_date"]);
const NAMES = new Set(["full_name", "father_name", "mother_name"]);
const ONE_PHRASE = new Set(["certificate_number", "full_name", "sex", "father_name", "mother_name"]);

// A page is {lines: [[{text, conf, box}]], others?: [page], heading?: page}
export const pageFromText = text => ({
  lines: text.split(/\r\n|\r|\n/).filter(l => l.trim())
    .map(l => l.trim().split(/\s+/).map(w => ({ text: w, conf: null, box: null }))),
});

const splitColons = lines => lines.map(line => line.flatMap(w =>
  (w.text.replace(/ः$/, ":").match(/[^:：]*[:：]+|[^:：]+/g) || []).map(text => ({ ...w, text }))));

function findAnchors(lines) {
  const found = [];
  lines.forEach((line, li) => {
    const folded = line.map(w => fold(w.text));
    for (let start = 0; start < line.length; start++) {
      if (!folded[start]) continue;
      let joined = "";
      for (let end = start; end < Math.min(start + 7, line.length); end++) {
        joined += folded[end];
        if (joined.length > 40) break;
        for (const [key, form] of FORMS) {
          // A short label must fit closely: the surname खालिङ्ग is not लिङ्ग.
          if (Math.abs(form.length - joined.length) > (form.length >= 8 ? 4 : 1)) continue;
          const score = ratio(joined, form);
          if (score >= cutoff(form) && !((key === "_officer" || key === "_rank") && isSurname(folded, start, score))) found.push({ weight: score * form.length * (score === 100 && key === "_nationality" ? 1.25 : 1), key, line: li, start, end: end + 1, score: score / 100 });
        }
        if (/[:：]$/.test(line[end].text)) break;
      }
    }
  });
  found.sort((a, b) => b.weight - a.weight || (a.end - a.start) - (b.end - b.start));
  const taken = new Set(), out = [];
  for (const a of found) {
    const cells = [];
    for (let i = a.start; i < a.end; i++) cells.push(`${a.line}:${i}`);
    if (cells.some(c => taken.has(c))) continue;
    cells.forEach(c => taken.add(c));
    out.push(a);
  }
  return out.sort((a, b) => a.line - b.line || a.start - b.start);
}

const EDGE = " \t:：.,;|।\\-–—_'\"“”‘’";
const clean = words => words.map(w => w.text).join(" ").replace(/\s+/g, " ")
  .replace(new RegExp(`^[${EDGE}]+|[${EDGE}]+$`, "g"), "");

function valueWords(lines, a, next) {
  const multi = MULTILINE.has(base(a.key));
  const endLine = next ? next.line : lines.length, endCol = next ? next.start : 0;
  const rows = [];
  for (let li = a.line; li < Math.min(a.line + MAX_LINES, lines.length); li++) {
    if (li > endLine || (li === endLine && endCol === 0)) break;
    const row = lines[li].slice(li === a.line ? a.end : 0, li === endLine ? endCol : undefined);
    if (clean(row)) {
      rows.push(row);
      if (!multi) break;
    }
  }
  return rows.flat();
}

// The words just before a label. A mark further off, such as part of a picture, is not among them.
function touching(line, start) {
  const out = [];
  for (let i = start - 1; i >= 0; i--) {
    const a = line[i].box, b = line[i + 1].box;
    if (a && b && b[0] - a[2] > 1.5 * (b[3] - b[1])) break;
    out.push(line[i]);
  }
  return out;
}

// Drops unclear marks that follow after a wide gap, and a piece of the label left in front of a colon.
function onePhrase(words) {
  for (let i = 0; i < Math.min(2, words.length - 1); i++)
    if (/[:：]$/.test(words[i].text) && fold(words[i].text).length <= 3) return onePhrase(words.slice(i + 1));
  for (let i = 1; i < words.length; i++) {
    const a = words[i - 1].box, b = words[i].box;
    if (a && b && b[0] - a[2] > 2.5 * (a[3] - a[1]) && Math.max(...words.slice(i).map(w => w.conf || 0)) < 0.7) return words.slice(0, i);
  }
  return words;
}

function boxOf(words) {
  const b = words.map(w => w.box).filter(Boolean);
  return b.length ? [Math.min(...b.map(x => x[0])), Math.min(...b.map(x => x[1])), Math.max(...b.map(x => x[2])), Math.max(...b.map(x => x[3]))] : null;
}

// Compensated, like Python's sum(): a plain loop can tip a tie the other way.
function sum(list) {
  let total = 0, lost = 0;
  for (const x of list) {
    const t = total + x;
    lost += Math.abs(total) >= Math.abs(x) ? total - t + x : x - t + total;
    total = t;
  }
  return total + lost;
}

function confOf(words) {
  const c = words.filter(w => w.conf != null && fold(w.text)).map(w => w.conf);
  return c.length ? round((sum(c) / c.length + Math.min(...c)) / 2) : null;
}

function extractOnce(page) {
  const lines = splitColons(page.lines), anchors = findAnchors(lines), out = {};
  let context = null;
  anchors.forEach((a, i) => {
    const kind = base(a.key);
    let skip = false;
    if (kind === "full_name") {
      const before = i && anchors[i - 1].line === a.line;
      const loose = before ? "" : touching(lines[a.line], a.start).map(w => fold(w.text)).join("");
      skip = context === "officer" || loose.length >= 2;
    } else if (kind === "certificate_number") skip = context === "relative";
    if (RELATIVES.has(kind)) context = "relative";
    else if (kind === "_officer") context = "officer";
    else if (!KEEPS_CONTEXT.has(a.key) && !skip) context = null;
    if (skip || a.key.startsWith("_") || a.key in out) return;
    let words = valueWords(lines, a, anchors[i + 1]), cut = false;
    if (ONE_PHRASE.has(kind) && words.length) {
      const every = words;
      words = onePhrase(words);
      cut = /[\u0904-\u0939]/.test(every.slice(every.indexOf(words[words.length - 1]) + 1).map(w => w.text).join(" "));
    }
    const text = clean(words);
    if (!text) return;
    const digits = words.filter(w => w.conf != null && /\p{Nd}/u.test(w.text)).map(w => w.conf);
    out[a.key] = { text, conf: confOf(words), labelScore: a.score, box: boxOf(words), digitConf: digits.length ? Math.min(...digits) : null, cut, agrees: null };
  });
  if (!out.certificate_number) {
    const found = looseNumber(lines, anchors);
    if (found) out.certificate_number = found;
  }
  return out;
}

// Old forms print the number's label in red, away from the number, which stands alone above the name.
function looseNumber(lines, anchors) {
  const name = anchors.find(a => a.key === "full_name")?.line;
  for (const line of lines.slice(0, name || 0)) for (const w of line)
    if (/^\d{5,8}(?:\/\d{0,4})?$/.test(repair(w.text.replace(/^[।|.,:\-]+|[।|.,:\-]+$/g, ""))[0]))
      return { text: clean([w]), conf: w.conf ?? null, labelScore: 0.75, box: w.box ?? null, digitConf: w.conf ?? null, cut: false, agrees: null }; // the low label score gets it reviewed
  return null;
}

const sameText = (key, text) => [0, fold(toLatin(text))];

/** meaning(key, text) gives how complete a reading is and what it amounts to. Readings that amount to the same agree.
 *  parts(key, text) cuts a date or an address into parts that are then voted on one by one. */
export function extract(page, meaning = sameText, parts = null) {
  let out = extractOnce(page);
  if (page.others?.length) out = vote([out, ...page.others.map(extractOnce)], meaning, parts);
  if (page.heading && !out.issuing_office) {
    const found = extractOnce(page.heading);
    if (found.issuing_office) out.issuing_office = found.issuing_office;
  }
  return out;
}

// Joins the best reading of each part: the one most readings give, or the one most like the others.
function byParts(best, raws, parts) {
  const cut = raws.map(r => parts(r.text)).filter(Boolean), chosen = [];
  if (cut.length < 2) return best;
  for (let i = 0; i < cut[0].length; i++) {
    const said = cut.map(c => c[i]).filter(Boolean);
    if (!said.length) return best;
    let top = null;
    for (const s of said) {
      const n = said.filter(t => t === s).length, near = sum(said.map(t => ratio(fold(s), fold(t))));
      if (!top || n > top[1] || (n === top[1] && near > top[2])) top = [s, n, near];
    }
    chosen.push(top[0]);
  }
  return { ...best, text: chosen.join(" ") };
}

function vote(readings, meaning, parts) {
  const out = {}, weight = r => Number(((r.conf || 0) * r.labelScore).toFixed(6));
  const heaviest = list => list.reduce((a, b) => weight(b) > weight(a) ? b : a);
  for (const key of new Set(readings.flatMap(r => Object.keys(r)))) {
    const said = new Map(), all = readings.map(r => r[key]).filter(Boolean);
    for (const r of all) {
      const [complete, what] = meaning(key, r.text), id = `${complete}|${what}`;
      if (!said.has(id)) said.set(id, { complete, list: [] });
      said.get(id).list.push(r);
    }
    const texts = all.map(r => fold(r.text));
    // How close a reading is to all of them: a mistake made once is far from the rest.
    const alike = list => Math.floor(Math.max(...list.map(r => sum(texts.map(t => ratio(fold(r.text), t))))) + 0.5);
    // The most complete, then most votes, then the most like the others, then the most certain.
    const group = [...said.values()].reduce((a, b) => {
      const d = b.complete - a.complete || b.list.length - a.list.length || alike(b.list) - alike(a.list) || weight(heaviest(b.list)) - weight(heaviest(a.list));
      return d > 0 ? b : a;
    }).list;
    let best = heaviest(group), agrees = group.length > 1;
    // A wrong digit looks as good as a right one: two readings are too few if a careful one differs.
    if (NUMERIC.has(base(key))) agrees &&= group.length > 2 || readings.slice(1).every(r => !r[key] || group.includes(r[key]));
    if (NAMES.has(base(key))) { // readings lose words far more often than they invent them
      const longer = all.filter(r => (r.conf || 0) > 0.6 && r.text.startsWith(best.text + " ") && (key.endsWith("_en") || !/[A-Za-z]/.test(r.text)));
      if (longer.length) [best, agrees] = [longer.reduce((a, b) => [...b.text].length > [...a.text].length ? b : a), false];
    }
    if (parts && !agrees) best = byParts(best, all, text => parts(key, text));
    out[key] = { ...best, agrees, cut: all.some(r => r.cut) };
  }
  return out;
}

// ---- masking (mask.py)

const HIDDEN = "•••";
export function maskResult(result, level) {
  if (level !== "ids" && level !== "full") throw new Error("Mask level must be one of: ids, full");
  const out = structuredClone(result), names = ["full_name", "father_name", "mother_name"], places = ["birth_place", "permanent_address"];
  for (const key of ["certificate_number", "date_of_birth", ...(level === "full" ? [...names, ...places] : [])]) {
    const f = out.fields[key];
    if (f.text) f.text = HIDDEN;
    if (f.value == null) continue;
    if (key === "certificate_number") {
      const digits = f.value.replace(/[^0-9]/g, "").length;
      let left = digits - (digits >= 8 ? 4 : 0);
      f.value = f.value.replace(/[0-9]/g, c => left-- > 0 ? "•" : c);
    } else if (key === "date_of_birth") f.value = { bs: "••••-••-••", ad: "••••-••-••" };
    else if (names.includes(key)) {
      f.value = HIDDEN;
      if ("latin" in f) f.latin = HIDDEN;
    } else f.value.municipality = f.value.ward = HIDDEN;
  }
  out.masked = level;
  return out;
}

// ---- everything that needs the calendar and place names

export const FIELDS = {
  certificate_number: "Certificate number", full_name: "Full name", sex: "Sex", birth_place: "Place of birth",
  permanent_address: "Permanent address", date_of_birth: "Date of birth", father_name: "Father's name",
  mother_name: "Mother's name", issuing_office: "Issuing office", issue_date: "Issue date",
};
const REVIEW_BELOW = 0.80, DIGITS_BELOW = 0.90, MIN_AGE = 16, MAX_AGE = 120, DAY = 86400000;
const SEX = [["महिला", "Female"], ["स्त्री", "Female"], ["पुरुष", "Male"], ["पुरूष", "Male"], ["अन्य", "Other"],
  ["female", "Female"], ["male", "Male"], ["other", "Other"]];
const BS_MONTHS = [["बैशाख", "वैशाख"], ["जेठ", "ज्येष्ठ"], ["असार", "आषाढ"], ["साउन", "श्रावण"], ["भदौ", "भाद्र"], ["असोज", "आश्विन"],
  ["कात्तिक", "कार्तिक"], ["मंसिर", "मार्ग"], ["पुस", "पौष"], ["माघ"], ["फागुन", "फाल्गुण"], ["चैत", "चैत्र"]]
  .flatMap((names, i) => names.map(n => [fold(n), i + 1]));
const AD_MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(" ");
const SPLIT = {
  Nawalparasi: ["नवलपरासी", ["Nawalparasi East", "Nawalparasi West"]],
  Rukum: ["रुकुम", ["Rukum East", "Rukum West"]],
};
const ALIASES = {
  Kathmandu: ["काठमाण्डौ", "काठमाण्डु", "काठमाडौ"], Kavrepalanchok: ["काभ्रे", "काभ्रेपलाञ्चोक", "Kavre"],
  Chitwan: ["Chitawan", "चितवन"], Dhanusa: ["Dhanusha"], Sindhupalchok: ["Sindhupalchowk", "सिन्धुपाल्चोक"],
  Makwanpur: ["Makawanpur"], Tanahu: ["Tanahun", "तनहु"], Tehrathum: ["Terhathum", "तेर्हथुम"],
  Sankhuwasabha: ["संखुवासभा"], Kapilvastu: ["Kapilbastu"], Ilam: ["ईलाम"],
};
const NOT_DEV = "(?<![\\u0900-\\u097f])", END_DEV = "(?![\\u0900-\\u097f])\\.?";
const KINDS = [["उ\\s*\\.?\\s*म\\s*\\.?\\s*न\\s*\\.?\\s*पा", "उपमहानगरपालिका"], ["म\\s*\\.?\\s*न\\s*\\.?\\s*पा", "महानगरपालिका"],
  ["न\\s*\\.\\s*पा", "नगरपालिका"], ["गा\\s*\\.\\s*पा", "गाउँपालिका"]].map(([p, full]) => [new RegExp(NOT_DEV + p + END_DEV, "g"), full]);
const SUFFIXES = [/\s*(उपमहानगरपालिका|महानगरपालिका|नगरपालिका|गाउँपालिका)\s*$/,
  /\s*(Sub-Metropolitan City|Metropolitan City|Rural Municipality|Municipality)\s*$/i];
const WARD_TAIL = /(?:(?:[वघबड]डा|वार्ड|Ward)\s*(?:नं|नँ|न|No)?|(?<!\S)(?:नं|नँ)(?![\u0900-\u097f]))[\s.:,।\-]*(\S+)\s*$/i;
const WARD = /(?:(?:[वघबड]डा|वार्ड|Ward)\s*(?:नं|नँ|न|No)?|(?<!\S)(?:नं|नँ)(?![\u0900-\u097f]))[\s.:,।\-]*(\d{1,2})(?!\d)/i;
const KIND_LINE = /(?<![\u0900-\u097f])(?:उ\s*\.?\s*)?(?:म\s*\.?\s*)?(?:न|गा)\s*\.?\s*पा(?![\u0900-\u097f])[\s.:]*/;
const ENDS_NG = /(?:गुरु|तामा|खालि)ड(?![\u0900-\u097f])/;
const STARTS_JNY = /(?<![\u0900-\u097f])जान(?:[ेुी]|(?![\u0900-\u097f]))/; // ज्ञानेन्द्र, ज्ञानु, ज्ञानी, ज्ञान
const USUAL_NUMBER = /^\d{2}-\d{2}-\d{2,3}-\d{5}$/;
const OLD_KINDS = /(?<!\S)\S{0,3}[\s.]*वि[सव\s.\/,;:?'\-]{0,9}उ[मनेि्\s.,:;?'\-]{0,10}[पम]ा[\s.:,'"]*/;
const OLD_DATE = /^[^\u0900-\u097f\w]*(\S*?\d\S*?)\s*[सपञ]ा[लत][^\u0900-\u097f\w]*(.*?)[^\u0900-\u097f\w]*[मस][हि]ि?ह?[नच]ा[^\u0900-\u097f\w]*(.*?)$/;
// One key for a place name in Nepali or English letters. See romanise.py.
export const CONSONANTS = Object.fromEntries([..."कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह"].map((c, i) => [c, "k kh g gh ng ch ch j jh n t th d dh n t th d dh n p f v v m y r l v s s s h".split(" ")[i]]));
export const VOWELS = { "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
  "\u093e": "a", "\u093f": "i", "\u0940": "i", "\u0941": "u", "\u0942": "u", "\u0943": "ri", "\u0947": "e", "\u0948": "ai", "\u094b": "o", "\u094c": "au",
  "\u0902": "n", "\u0901": "n", "\u0903": "", "\u094d": "", "\u093c": "" };
export const ENGLISH = [[/chh/g, "ch"], [/sh/g, "s"], [/ph/g, "f"], [/bh/g, "v"], [/b/g, "v"], [/wo(?=[rt])/g, "v"], [/w/g, "v"], [/x/g, "ks"],
  [/z/g, "j"], [/ee/g, "i"], [/oo/g, "u"], [/ou/g, "au"], [/m(?=[vpf])/g, "n"]];
export function sound(name) {
  let out = [...name].map(c => CONSONANTS[c] || (VOWELS[c] ?? c)).join("").toLowerCase().replace(/[^a-z]/g, "");
  for (const [spelling, one] of ENGLISH) out = out.replace(spelling, one);
  return out.replace(/(?<=.)a/g, "").replace(/y/g, "i").replace(/(.)\1+/g, "$1");
}
const VDC = /गा\s*\.?\s*वि\s*\.?\s*स(?![\u0900-\u097f])\.?|गाउँ\s*विकास\s*समिति|(?<![A-Za-z])V\.?\s*D\.?\s*C(?![A-Za-z])\.?/i;
const VDC_ALL = new RegExp(VDC.source, "gi");
const FORM_KINDS = /(?:[\u0900-\u097f]{1,3}\s*\.\s*){1,4}(?:\s*\/\s*(?:[\u0900-\u097f]{1,3}\s*\.\s*){1,4})*:/g;

function expandKind(text) {
  for (const [rx, full] of KINDS) {
    const out = text.replace(rx, full);
    if (out !== text) return out;
  }
  return text;
}
function splitKind(text) {
  for (const rx of SUFFIXES) {
    const m = rx.exec(text);
    if (m) return [text.slice(0, m.index).trim(), m[1]];
  }
  return [text.trim(), ""];
}
function best(key, forms, cut, margin) {
  const scored = new Map();
  for (const [form, m] of forms) {
    const s = form === key ? 100 : Math.min(99, ratio(key, form));
    if (s > (scored.get(m.en)?.s ?? 0)) scored.set(m.en, { s, m });
  }
  const ranked = [...scored.values()].sort((a, b) => b.s - a.s);
  if (!ranked.length || ranked[0].s < cut) return null;
  if (ranked[0].s < 100 && ranked.length > 1 && ranked[0].s - ranked[1].s < margin) return null;
  return { ...ranked[0].m, score: round(ranked[0].s / 100) };
}

/** places: data/places.json, calendar: text of data/bs_months.csv. Returns {process(front, back, today)}. */
export function createRules(places, calendar, formerUnits) {
  const months = new Map(calendar.trim().split(/\r?\n/).slice(1).map(r => r.split(",").map(Number)).map(r => [r[0], r.slice(1, 13)]));
  const firstYear = Math.min(...months.keys()), epoch = Date.UTC(1918, 3, 13);
  const districts = places.map(d => ({ ...d, en: d.en === "Chitawan" ? "Chitwan" : d.en }));
  const byName = new Map(districts.map(d => [d.en, d]));
  const districtForms = districts.flatMap(d => [d.ne, d.en, ...(ALIASES[d.en] || [])].map(n => [fold(n), { en: d.en, ne: d.ne, ambiguous: false }]))
    .concat(Object.entries(SPLIT).flatMap(([en, [ne]]) => [ne, en].map(n => [fold(n), { en, ne, ambiguous: true }])));

  const matchDistrict = text => {
    const key = fold(text);
    return key.length >= 2 ? best(key, districtForms, 78, 6) : null;
  };
  const formerForms = new Map(Object.entries(formerUnits).map(([d, names]) => [d, names.map(n => [sound(n), { en: n, ne: "" }])]));
  const undivided = Object.fromEntries(Object.entries(SPLIT).flatMap(([whole, [, parts]]) => parts.map(p => [p, whole])));
  // A village or town from before 2073 BS. The list has English names only, and is not complete.
  const matchFormer = (text, district) => {
    const key = sound(text);
    return key.length >= 2 ? best(key, formerForms.get(undivided[district] || district) || [], 78, 8) : null;
  };
  function matchMunicipality(text, district) {
    const units = (SPLIT[district] ? SPLIT[district][1] : [district]).flatMap(n => byName.get(n)?.municipalities || []);
    text = expandKind(text);
    const [bare, kind] = splitKind(text);
    if (fold(bare).length < 2) return null;
    const names = units.flatMap(u => [[u.ne, u], [u.en, u]]);
    if (kind) {
      const exact = names.find(([n]) => fold(n) === fold(text));
      if (exact) return { en: exact[1].en, ne: exact[1].ne, score: 1 };
    }
    return best(fold(bare), names.map(([n, u]) => [fold(splitKind(n)[0]), { en: u.en, ne: u.ne }]), 78, 6);
  }

  const pad = (n, w = 2) => String(n).padStart(w, "0");
  function bsToAd([y, m, d]) {
    const len = months.get(y);
    if (!len || m < 1 || m > 12 || d < 1 || d > len[m - 1]) return null;
    let days = d - 1;
    for (let i = firstYear; i < y; i++) days += months.get(i).reduce((a, b) => a + b, 0);
    for (let i = 0; i < m - 1; i++) days += len[i];
    return epoch + days * DAY;
  }
  function adToBs(t) {
    let left = Math.round((t - epoch) / DAY);
    if (left < 0) return null;
    for (const [y, len] of months) for (let m = 0; m < 12; m++) {
      if (left < len[m]) return [y, m + 1, left + 1];
      left -= len[m];
    }
    return null;
  }
  const numbers = t => (toLatin(t).match(/(?<!\d)\d{1,4}(?!\d)/g) || []).map(Number);
  function parseBs(text) {
    const nums = numbers(text), i = nums.findIndex(n => n >= 1000);
    if (i < 0) return null;
    const rest = nums.slice(i + 1);
    if (rest.length >= 2) return [nums[i], rest[0], rest[1]];
    if (rest.length === 1) for (const word of text.match(/[\u0900-\u0963\u0970-\u097f]+/g) || []) {
      let hit = null;
      for (const [name, m] of BS_MONTHS) {
        const s = ratio(fold(word), name);
        if (s >= 80 && (!hit || s > hit[0])) hit = [s, m];
      }
      if (hit) return [nums[i], hit[1], rest[0]];
    }
    return null;
  }
  function parseAd(text) {
    const nums = numbers(text), year = nums.find(n => n >= 1000);
    if (year === undefined) return null;
    const rest = nums.filter(n => n < 1000);
    for (const word of text.match(/[A-Za-z]{3,}/g) || []) {
      const m = AD_MONTHS.indexOf(word.slice(0, 3).toUpperCase()) + 1;
      if (m && rest.length) return [year, m, rest[0]];
    }
    return rest.length >= 2 ? [year, rest[0], rest[1]] : null;
  }

  const newChecks = () => {
    const items = [];
    return { items, add: (id, ok, message, fields, bad = "fail") => items.push({ id, status: ok ? "ok" : bad, message: Array.isArray(message) ? message[ok ? 0 : 1] : message, fields }) };
  };

  // Puts back a dash that was not read, if the others stand where they should.
  function dashes(n) {
    const d = n.replace(/-/g, "");
    if (!n.includes("-") || !/^\d{11,12}$/.test(d)) return null;
    const year = d.length - 9, whole = [d.slice(0, 2), d.slice(2, 4), d.slice(4, 4 + year), d.slice(4 + year)].join("-");
    const marks = s => [...s].flatMap((c, i) => c === "-" ? [s.slice(0, i).replace(/-/g, "").length] : []);
    return marks(n).every(m => marks(whole).includes(m)) ? whole : null;
  }
  function meaning(key, text) {
    const kind = base(key), quiet = newChecks();
    let value = null, complete = 1;
    if (kind === "birth_place" || kind === "permanent_address") {
      const [v] = readAddress(text, kind, quiet);
      if (v) {
        value = [v.district.en, v.municipality?.en || v.municipality?.ne || null, v.ward].join("|");
        complete = 1 + (v.municipality?.en ? 1 : 0) + (v.ward !== null ? 1 : 0);
      }
    } else if (kind === "certificate_number") {
      value = readNumber(text);
      complete = USUAL_NUMBER.test(value || "") ? 1 : 0;
    } else if (kind === "date_of_birth" || kind === "issue_date") {
      value = (key !== kind ? parseAd(text) : parseBs(repair(text)[0]))?.join("-");
    } else if (kind === "sex") value = readSex(text);
    // Latin letters in a Nepali detail come from reading marks as English.
    const junk = key === kind && kind !== "certificate_number" && /[A-Za-z]/.test(text) ? 1 : 0;
    return value ? [complete - junk, value] : [-junk, fold(toLatin(NAMES.has(kind) ? text.replace(/[,.!]/g, " ") : text)).trim()];
  }

  // The parts of a date written "२०३५ साल ०३ महिना ०७ गते", or of an address on an old form. See _parts() in pipeline.py.
  function partsOf(key, text) {
    if (key === "date_of_birth") {
      const m = OLD_DATE.exec(toLatin(text));
      if (!m) return null;
      return [[4, 1970, 2100, " साल"], [2, 1, 12, " महिना"], [2, 1, 32, " गते"]].map(([size, low, high, word], i) => {
        const n = new RegExp(`^\\d{${size}}(?!\\d)`).exec(repair(m[i + 1].split(/\s*ग?त/)[0])[0]);
        return n && +n[0] >= low && +n[0] <= high ? toDevanagari(n[0]) + word : null;
      });
    }
    if (key === "birth_place" || key === "permanent_address") {
      const kinds = OLD_KINDS.exec(text), rest = kinds ? text.slice(kinds.index + kinds[0].length) : "";
      const [value] = readAddress(text, key, newChecks()), ward = WARD.exec(toLatin(rest));
      const name = rest.split(/(?<!\S)[वघबड][डट]ा/)[0].replace(/[^\u0900-\u0963\u0970-\u097f\s]/g, " ").split(/\s+/).filter(Boolean).join(" ");
      return [value && "जिल्ला : " + value.district.ne, name ? "गा.वि.स./उ.म.न.पा. " + name : null, ward ? "वडा " + toDevanagari(ward[1]) : null];
    }
    return null;
  }

  // Where the readings of a surname differ, prefers the spelling that two relatives share. The field is still flagged.
  function familyName(raws) {
    const last = [...NAMES].filter(k => raws[k]).map(k => [k, raws[k].raw.text.split(/\s+/).pop()]);
    for (const [key, word] of last) {
      const { raw, side } = raws[key], others = last.filter(([k]) => k !== key).map(([, w]) => w);
      if (raw.agrees === false && others.length === 2 && fold(others[0]) === fold(others[1]) && fold(others[0]) !== fold(word)
        && ratio(fold(word), fold(others[0])) >= 70) raws[key] = { raw: { ...raw, text: raw.text.slice(0, -word.length) + others[0] }, side };
    }
  }

  function readNumber(text) {
    text = repair(text)[0];
    // Stray marks after a complete number are left out.
    text = /^[\s!:|।]*(\d{2}\s*-\s*\d{2}\s*-\s*\d{2,3}\s*-\s*\d{5})(?=\s+[^\d\s]|\s*$)/.exec(text)?.[1] ?? text;
    if (!/\d/.test(text)) return null;
    const n = text.replace(/\s+/g, "").replace(/[–—/.]/g, "-").replace(/-+/g, "-").replace(/^[-!:|।]+|[-!:|।]+$/g, "").slice(0, 40);
    return dashes(n) || n;
  }
  function readSex(text) {
    for (const word of text.split(/[\s/,]+/)) for (const [n, v] of SEX) if (fold(word) === fold(n)) return v;
    let top = [0, null];
    for (const [n, v] of SEX.slice(0, 5)) {
      const s = ratio(fold(text), fold(n));
      if (s > top[0] || (s === top[0] && top[1] !== null && v > top[1])) top = [s, v];
    }
    return top[0] >= 75 ? top[1] : null;
  }
  function findDistrict(text) {
    const words = text.split(/[\s,:/().]+/).filter(Boolean);
    let top = null;
    for (const n of [2, 1]) for (let i = 0; i + n <= words.length; i++) {
      const m = matchDistrict(words.slice(i, i + n).join(" "));
      if (m && (!top || m.score > top.score)) top = m;
    }
    return top;
  }

  function readAddress(text, key, checks) {
    let latin = toLatin(text);
    const tailWard = WARD_TAIL.exec(latin);
    if (tailWard) latin = latin.slice(0, tailWard.index + tailWard[0].trimEnd().length - tailWard[1].length) + repair(tailWard[1])[0];
    const ward = WARD.exec(latin), wardNo = ward ? +ward[1] : null;
    const head = ward ? latin.slice(0, ward.index) : latin;
    const label = /(?:जिल्ला|District)[\s:.,;'"\-]*/i.exec(head);
    const tail = label ? head.slice(label.index + label[0].length) : head;
    const tokens = [...tail.matchAll(/[^\s,:]+/g)].map(t => [t[0], t.index + t[0].length]);
    let district = null, rest = head, used = 0;
    for (const n of [2, 1]) if (tokens.length >= n) {
      const hit = matchDistrict(tokens.slice(0, n).map(t => t[0]).join(" "));
      // "नवलपरासी" alone is ambiguous, so its second word counts even if read less well.
      if (hit && (!district || (district.ambiguous && !hit.ambiguous) || (hit.ambiguous === district.ambiguous && hit.score > district.score))) [district, used] = [hit, n];
    }
    if (district) rest = tail.slice(tokens[used - 1][1]);
    else if (label && tokens.length) rest = tail.slice(tokens[0][1]);
    checks.add(`${key}_district`, !!district && !district.ambiguous, district?.ambiguous
      ? "District is ambiguous: it was split in 2074 BS" : ["District is one of the 77 official districts", "District is not one of the 77 official districts"], [key], district ? "warn" : "fail");
    const oldForm = OLD_KINDS.exec(rest);
    if (oldForm) rest = rest.slice(oldForm.index + oldForm[0].length);
    let local = rest.replace(FORM_KINDS, " ").replace(/\s+/g, " ").replace(/^[ ,.:\-/।|'"“”‘’]+|[ ,.:\-/।|'"“”‘’]+$/g, "");
    const vdc = VDC.test(local);
    let unit = null;
    if (local && district && !vdc) {
      unit = matchMunicipality(local, district.en);
      const kind = unit ? null : KIND_LINE.exec(rest);
      if (kind) { // the name stands on its own line after its kind, perhaps with marks of a stamp around it
        const words = rest.slice(kind.index + kind[0].length).split(/\s+/).filter(Boolean);
        for (let n = 1; n < Math.min(5, words.length + 1); n++) {
          const hit = matchMunicipality(words.slice(0, n).join(" "), district.en);
          if (hit && (!unit || hit.score > unit.score)) [unit, local] = [hit, words.slice(0, n).join(" ")];
        }
      }
    }
    let former = null;
    if (local && district && (vdc || oldForm)) {
      former = matchFormer(local.replace(VDC_ALL, " ").replace(/\s+/g, " ").replace(/^[ ,.:\-/]+|[ ,.:\-/]+$/g, ""), district.en);
      if (former && unit && unit.score > former.score) former = null;
      else if (former) unit = null;
    }
    if (vdc || (oldForm && local && !unit)) checks.add(`${key}_municipality`, former?.score === 1, ["Village or town is in the list of units before 2073 BS",
      former ? `Village or town is close to ${former.en} in the list of units before 2073 BS, but not the same`
        : "Village or town is not in the list of units before 2073 BS, which is not complete"], [key], "warn");
    else checks.add(`${key}_municipality`, !!unit, ["Municipality belongs to the district", "Municipality is not in the current list for this district"], [key], "warn");
    checks.add(`${key}_ward`, wardNo !== null && wardNo >= 1 && wardNo <= 35, ["Ward number is between 1 and 35", "Ward number is missing or not between 1 and 35"], [key], "warn");
    if (!district) return [null, 0];
    const d = byName.get(district.en);
    return [{
      district: { en: district.en, ne: district.ne },
      province: d ? { en: d.province_en, ne: d.province_ne } : null,
      municipality: unit ? { en: unit.en, ne: unit.ne } : former ? { en: former.en, ne: expandKind(local), former: true } : local ? { en: null, ne: expandKind(local) } : null,
      ward: wardNo,
    }, district.score * (unit || former ? (unit || former).score : 1)];
  }

  function readDate(text, key, english, checks, today) {
    const name = FIELDS[key], parts = english ? parseAd(text) : parseBs(repair(text)[0]);
    if (!parts) {
      checks.add(`${key}_valid`, false, `${name} could not be read`, [key]);
      return null;
    }
    let t;
    if (english) {
      t = Date.UTC(parts[0], parts[1] - 1, parts[2]);
      const d = new Date(t);
      if (d.getUTCMonth() !== parts[1] - 1 || d.getUTCDate() !== parts[2]) t = null;
    } else t = bsToAd(parts);
    const bs = t === null ? null : adToBs(t);
    if (!bs) {
      checks.add(`${key}_valid`, false, `${name} does not exist in the calendar`, [key]);
      return null;
    }
    const ad = new Date(t).toISOString().slice(0, 10);
    checks.add(`${key}_valid`, ad <= today, [`${name} is a real date and not in the future`, `${name} is in the future`], [key]);
    return { bs: `${pad(bs[0], 4)}-${pad(bs[1])}-${pad(bs[2])}`, ad };
  }

  function readField(key, raws, checks, today) {
    const english = !(key in raws), found = raws[key] || raws[key + "_en"];
    const out = { label: FIELDS[key], text: null, value: null, confidence: 0, review: false, reasons: [], side: null, box: null };
    if (!found) return out;
    const { raw, side } = found;
    Object.assign(out, { text: raw.text, side, box: raw.box });
    let match = 1, numeric = "";
    if (key === "birth_place" || key === "permanent_address") numeric = WARD_TAIL.exec(raw.text)?.[1] ?? "";
    else if (["certificate_number", "date_of_birth", "issue_date"].includes(key)) numeric = raw.text;
    if (repair(numeric)[1]) checks.add(`${key}_digits`, false, "Some digits were unclear and were guessed from their shape", [key], "warn");

    if (key === "certificate_number") {
      out.value = readNumber(raw.text) || null;
      if (out.value) checks.add("certificate_number_format", USUAL_NUMBER.test(out.value),
        ["Number has a usual form, such as DD-DD-YY-NNNNN", "Number does not have a usual form, such as DD-DD-YY-NNNNN (older certificates may differ)"], [key], "warn");
      else checks.add("certificate_number_format", false, "No number could be read", [key]);
    } else if (key === "sex") {
      out.value = readSex(raw.text);
      checks.add("sex_known", out.value !== null, ["Sex is Female, Male or Other", "Sex could not be recognised"], [key]);
    } else if (key === "birth_place" || key === "permanent_address") {
      [out.value, match] = readAddress(raw.text, key, checks);
    } else if (key === "date_of_birth" || key === "issue_date") {
      out.value = readDate(raw.text, key, english, checks, today);
    } else if (key === "issuing_office") {
      const m = findDistrict(raw.text);
      if (m) [out.value, match] = [{ en: m.en, ne: m.ne }, m.score];
      checks.add("issuing_office_known", !!m, ["Issuing office names a known district", "Issuing office does not name a known district"], [key]);
    } else {
      out.value = raw.text.replace(/[,!]/g, " ").split(/\s+/).filter(Boolean).join(" "); // these are specks
      const letters = out.value.replace(/[\s.\-]/g, "");
      checks.add(`${key}_text`, (english ? /^[A-Za-z']+$/ : /^[\u0900-\u0963\u200c\u200d]+$/).test(letters) && letters.length > 1,
        ["Name contains only letters", "Name contains something other than letters"], [key], "warn");
      if (!english && STARTS_JNY.test(raw.text)) checks.add(`${key}_first_letter`, false, "A name beginning with ज्ञ may have been read as ज", [key], "warn");
      if (ENDS_NG.test(raw.text)) checks.add(`${key}_spelling`, false, "A surname ending in ङ may have been read as ड", [key], "warn");
    }
    if (key === "full_name" && !english && raws.full_name_en) out.latin = raws.full_name_en.raw.text;
    if (out.value === null) match = 0;
    out.confidence = round((raw.conf === null ? 1 : raw.conf) * raw.labelScore * match);
    return out;
  }

  const same = (a, b) => {
    if (a === null || b === null || typeof a !== "object" || typeof b !== "object") return a === b;
    return Object.keys(a).every(k => same(a[k], b[k]));
  };

  function crossChecks(fields, raws, checks, today) {
    const parts = f => f.value ? f.value.bs.split("-").map(Number) : null;
    const dob = parts(fields.date_of_birth), issued = parts(fields.issue_date);
    if (dob && issued) {
      const early = issued[1] < dob[1] || (issued[1] === dob[1] && issued[2] < dob[2]);
      const age = issued[0] - dob[0] - (early ? 1 : 0);
      checks.add("age_at_issue", age >= MIN_AGE && age <= MAX_AGE, [`Holder was at least ${MIN_AGE} when it was issued`, `Holder would have been under ${MIN_AGE} or over ${MAX_AGE} when it was issued`], ["date_of_birth", "issue_date"]);
    }
    const m = /^\d{2}-\d{2}-(\d{2,3})-\d{5}$/.exec(fields.certificate_number.value || "");
    if (m && issued) checks.add("certificate_number_year", +m[1] === issued[0] % 10 ** m[1].length,
      ["Year inside the number matches the issue date (copies may differ)", "Year inside the number differs from the issue date (copies may differ)"], ["certificate_number", "issue_date"], "warn");
    const office = fields.issuing_office.value, home = fields.permanent_address.value;
    if (office && home) {
      const a = office.en, b = home.district.en;
      checks.add("office_district", a.startsWith(b) || b.startsWith(a),
        ["Issuing office is in the permanent-address district (people move, and copies can be issued elsewhere)", "Issuing office and permanent address are in different districts (people move, and copies can be issued elsewhere)"],
        ["issuing_office", "permanent_address"], "warn");
    }
    const both = (key, read) => {
      if (raws[key] && raws[key + "_en"] && fields[key].value !== null)
        checks.add(`sides_${key}`, same(read(raws[key + "_en"].raw.text), fields[key].value), [`${FIELDS[key]} is the same on both sides`, `${FIELDS[key]} differs between the two sides`], [key]);
    };
    both("certificate_number", readNumber);
    both("sex", readSex);
    both("date_of_birth", t => readDate(t, "date_of_birth", true, newChecks(), today));
    for (const key of ["birth_place", "permanent_address"]) both(key, t => readAddress(t, key, newChecks())[0]);
  }

  /** front, back: pages or null. today: AD date as YYYY-MM-DD; default is today in Nepal. */
  function process(front, back, today = new Date(Date.now() + 345 * 60000).toISOString().slice(0, 10)) {
    const raws = {}, checks = newChecks(), fields = {};
    for (const [side, page] of [["front", front], ["back", back]])
      if (page) for (const [key, raw] of Object.entries(extract(page, meaning, partsOf))) raws[key] ??= { raw, side };
    familyName(raws);
    for (const key of Object.keys(FIELDS)) fields[key] = readField(key, raws, checks, today);
    crossChecks(fields, raws, checks, today);
    for (const [key, f] of Object.entries(fields)) {
      if (f.value === null && !f.text) f.reasons.push(key === "issue_date" && !back ? "Not found. Many certificates print it on the back" : "Not found");
      else {
        const { raw } = raws[key] || raws[key + "_en"];
        if (raw.agrees === false) f.reasons.push("Readings of the photo differ");
        else if (raw.cut && key !== "certificate_number") f.reasons.push("Part of the line could not be read");
        else if (f.confidence < REVIEW_BELOW) f.reasons.push("Low confidence");
        else if (raw.digitConf !== null && raw.digitConf < DIGITS_BELOW) f.reasons.push("Digits not clear enough");
      }
      for (const c of checks.items) if (c.fields.includes(key) && (c.status === "warn" || c.status === "fail")) f.reasons.push(c.message);
      f.review = f.reasons.length > 0;
    }
    return { fields, checks: checks.items, needs_review: Object.values(fields).some(f => f.review), masked: null };
  }
  return { process };
}
