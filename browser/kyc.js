// The customer file check: <div data-kyc-demo></div> plus demo.css, kyc.css and this module. A prototype.
import { el, show } from "./demo.js";

const here = f => new URL(f, import.meta.url).href;
const FILES = [["form-differs", "worn", "File with things to check"], ["form-agrees", "clear", "File where everything agrees"]];

/** The strip of a picture where a value was read. */
function strip(picture, box, name) {
  const [l, t, r, b] = box, pad = 14, x = Math.max(0, l - pad), y = Math.max(0, t - pad);
  const c = el("canvas", { width: Math.min(picture.width - x, r - l + 2 * pad), height: Math.min(picture.height - y, b - t + 2 * pad) });
  c.getContext("2d").drawImage(picture, -x, -y);
  c.setAttribute("role", "img");
  c.setAttribute("aria-label", name);
  return c;
}

function mount(root) {
  root.classList.add("nc");
  const status = el("p", { className: "nc-status", role: "status" }), out = el("div", { hidden: true });
  const summary = el("strong", { tabIndex: -1 }), list = el("ul", { className: "nk-list" }), ask = el("p", { className: "nk-ask", hidden: true });
  const files = FILES.map(([form, card, name]) => el("button", { type: "button", dataset: { file: form } },
    el("span", { className: "nk-pair" }, ...[form, card].map(f => el("img", { src: here(`samples/${f}-small.jpg`), alt: "", loading: "lazy" }))), name));
  out.append(el("div", { className: "nc-bar" }, summary), list, ask);
  root.replaceChildren(el("p", { className: "nc-title" }, "Pick an invented customer file"), el("div", { className: "nc-samples" }, ...files), status, out);

  let rows = [], pictures = {}, answers = {};
  const say = (text, bad) => { status.textContent = text; status.className = bad ? "nc-status bad" : "nc-status"; };

  function count() {
    const open = rows.filter(r => r.state === "look" && !answers[r.key]).length, asked = rows.filter(r => answers[r.key] === "ask");
    summary.textContent = open ? `${open} of ${rows.length} lines need a person to look` : rows.some(r => r.state === "look") ? "No lines left to check" : `Nothing to check in ${rows.length} lines`;
    ask.hidden = !asked.length;
    ask.textContent = `Ask the customer about: ${asked.map(r => r.label.toLowerCase().replace("(bs)", "(BS)")).join(", ")}.`;
  }

  function side(name, text, box, picture) {
    const d = el("div", {}, el("span", { className: "nc-read" }, name), el("div", {}, text || "Empty"));
    if (box) d.append(strip(picture, box, `${name}: the strip of paper`));
    return d;
  }

  function line(r) {
    const answer = answers[r.key], look = r.state === "look" && !answer;
    const li = el("li", { className: look ? "look" : "" }, el("b", {}, r.label));
    const sides = el("div", { className: "nk-sides" }, side("Form", r.form?.text, r.form?.box, pictures.form));
    if (r.card) sides.append(side("Certificate", show(r.card.value), r.card.box, pictures.card));
    li.append(sides, el("div", { className: look ? "nc-why" : "nc-ok" }, answer === "ask" ? "To ask the customer" : answer ? "Accepted by you" : r.why));
    if (look) li.append(el("div", { className: "nc-fix" }, ...[["ask", "Ask the customer"], ["fine", "Accept"]].map(([what, name]) => {
      const b = el("button", { type: "button", className: what === "fine" ? "nk-plain" : "" }, name);
      b.setAttribute("aria-label", `${name}: ${r.label}`);
      b.addEventListener("click", () => {
        answers[r.key] = what;
        li.replaceWith(line(r));
        count();
        (list.querySelector(".nc-fix button") || summary).focus();
      });
      return b;
    })));
    return li;
  }

  async function start(form, card) {
    files.forEach(b => { b.disabled = true; b.setAttribute("aria-pressed", b.dataset.file === form); });
    out.hidden = true;
    say("Getting the reader ready…");
    try {
      const [reader, rules] = await Promise.all([import("./reader.js"), import("./kyc-rules.js")]);
      await reader.load();
      const photo = async f => (await fetch(here(`samples/${f}.jpg`))).blob();
      const words = await reader.readWords(await photo(form), s => say(`${s}…`));
      const { result, pictures: done } = await reader.read({ front: await photo(card) }, s => say(`Certificate: ${s.toLowerCase()}…`));
      pictures = { form: words.picture, card: done.front };
      rows = rules.compare(rules.bothReadings(words.pages), result.fields).sort((a, b) => (a.state === "ok") - (b.state === "ok"));
      answers = {};
      list.replaceChildren(...rows.map(line));
      count();
      out.hidden = false;
      say("");
    } catch (e) {
      say(e?.forVisitors ? e.message : "The demo could not run in this browser. Try a recent version of Chrome, Edge, Firefox or Safari.", true);
    } finally {
      files.forEach(b => { b.disabled = false; });
    }
  }
  FILES.forEach(([form, card], i) => files[i].addEventListener("click", () => start(form, card)));
}

document.querySelectorAll("[data-kyc-demo]").forEach(mount);
