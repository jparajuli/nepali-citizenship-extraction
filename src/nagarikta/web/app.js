"use strict";
const $ = s => document.querySelector(s);
const form = $("#form");
let mode = "photo", result = null;

const SAMPLE = `नेपाल सरकार
जिल्ला प्रशासन कार्यालय, ललितपुर
नागरिकताको प्रमाणपत्र
ना.प्र.नं.: २७-०१-७५-०४५२१
नाम थर: सीता कुमारी श्रेष्ठ
लिङ्ग: महिला
जन्म स्थान: जिल्ला ललितपुर, ललितपुर महानगरपालिका, वडा नं. ५
स्थायी बासस्थान: जिल्ला ललितपुर, गोदावरी नगरपालिका, वडा नं. ३
जन्म मिति: साल २०५५ महिना ०४ गते १२
बाबुको नाम थर: राम बहादुर श्रेष्ठ
आमाको नाम थर: गीता श्रेष्ठ
जारी मिति: २०७५/०६/१८`;

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

function say(text, error) {
  $("#msg").textContent = text;
  $("#msg").className = error ? "error" : "";
}

function show(key, v) {
  if (v == null) return "";
  if (typeof v !== "object") return String(v);
  if (v.bs) return `${v.bs} BS (${v.ad} AD)`;
  if (v.district) {
    const town = v.municipality && (v.municipality.en || v.municipality.ne || v.municipality);
    return [v.district.en, typeof town === "string" ? town : null, v.ward != null ? `Ward ${v.ward}` : null].filter(Boolean).join(", ");
  }
  return v.en;
}

function render(r) {
  const entries = Object.entries(r.fields).sort((a, b) => b[1].review - a[1].review);
  const pics = $("#pictures");
  pics.replaceChildren();
  const holders = {};
  for (const [side, src] of Object.entries(r.images || {})) {
    const box = el("div", "pic"), img = el("img");
    img.src = src;
    img.alt = `Certificate, ${side}`;
    box.append(img);
    pics.append(box);
    holders[side] = { box, img };
  }
  const point = f => {
    pics.querySelectorAll("i").forEach(i => i.remove());
    const h = f.box && holders[f.side];
    if (!h || !h.img.naturalWidth) return;
    const [l, t, rt, b] = f.box, w = h.img.naturalWidth / 100, hh = h.img.naturalHeight / 100, m = el("i");
    Object.assign(m.style, { left: `${l / w - .5}%`, top: `${t / hh - .5}%`, width: `${(rt - l) / w + 1}%`, height: `${(b - t) / hh + 1}%` });
    h.box.append(m);
  };

  const count = () => {
    const left = entries.filter(([, f]) => f.review && !f.checked).length;
    $("#summary").textContent = left ? `${left} of ${entries.length} fields need a look` : "Nothing left to review";
  };
  $("#fields").replaceChildren(...entries.map(([key, f]) => {
    const li = el("li"), mid = el("div"), side = el("div");
    const id = `f-${key}`, name = el("label", "name", f.label);
    name.htmlFor = id;
    const input = el("input");
    input.id = id;
    input.value = show(key, f.value);
    input.placeholder = "Not found";
    input.readOnly = !!r.masked;
    const original = input.value;
    input.addEventListener("focus", () => point(f));
    input.addEventListener("input", () => {
      if (input.value === original) delete f.corrected; else f.corrected = input.value;
    });
    mid.append(input);
    if (f.text) {
      const read = el("div", "read", `Read as: ${f.text}`);
      if (/[\u0900-\u097f]/.test(f.text)) read.lang = "ne";
      mid.append(read);
    }
    if (f.latin) mid.append(el("div", "read", `Back of certificate: ${f.latin}`));
    for (const w of f.reasons) mid.append(el("div", "why", w));
    side.append(el("div", `state ${f.review ? "warn" : "ok"}`, f.review ? "Review" : "Looks right"));
    if (f.box) side.append(el("div", "read", `${Math.round(f.confidence * 100)}% sure`));
    if (f.review) {
      const tick = el("label", "tick"), c = el("input");
      c.type = "checkbox";
      c.addEventListener("change", () => { f.checked = c.checked; count(); });
      tick.append(c, "Checked");
      side.append(tick);
    }
    li.append(name, mid, side);
    return li;
  }));
  const word = { ok: "Passed", info: "Note", warn: "Look", fail: "Failed" };
  $("#checks").replaceChildren(...r.checks.map(c => {
    const li = el("li");
    li.append(el("strong", c.status, word[c.status] + ": "), c.message);
    return li;
  }));
  count();
  $("#result").hidden = false;
  $("#summary").focus();
}

document.querySelectorAll("[data-mode]").forEach(b => b.addEventListener("click", () => {
  mode = b.dataset.mode;
  document.querySelectorAll("[data-mode]").forEach(x => x.setAttribute("aria-pressed", x === b));
  $("#photo").hidden = mode !== "photo";
  $("#text").hidden = mode !== "text";
  say("");
}));
$("#sample").addEventListener("click", () => { form.front_text.value = SAMPLE; });

form.addEventListener("submit", async e => {
  e.preventDefault();
  const data = new FormData();
  for (const k of mode === "photo" ? ["front", "back"] : ["front_text", "back_text"]) {
    const v = mode === "photo" ? form[k].files[0] : form[k].value.trim();
    if (v) data.append(k, v);
  }
  if (![...data.keys()].length) return say(mode === "photo" ? "Choose a photo first." : "Paste the certificate text first.", true);
  data.append("mask", form.mask.value);
  data.append("images", "true");
  $("#go").disabled = true;
  $("#result").hidden = true;
  say("Reading…");
  try {
    const res = await fetch("api/extract", { method: "POST", body: data });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "The certificate could not be read.");
    result = body;
    say("");
    render(body);
  } catch (err) {
    say(err instanceof TypeError ? "The local service is not answering. Is it still running?" : err.message, true);
  } finally {
    $("#go").disabled = false;
  }
});

$("#save").addEventListener("click", () => {
  const { images, ...data } = result;
  const a = el("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  a.download = "certificate.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
});
