// The demo: <div data-citizenship-demo></div> plus demo.css and this module.
// Nothing large is loaded until a visitor picks a sample or a photo.

const here = f => new URL(f, import.meta.url).href;
const SAMPLES = [["clear", "Clear scan"], ["tilted", "Tilted phone photo"], ["mismatch", "Details that don’t match"]];

function el(tag, props = {}, ...children) {
  const { dataset, ...rest } = props, e = Object.assign(document.createElement(tag), rest);
  Object.assign(e.dataset, dataset);
  e.append(...children);
  return e;
}

function show(v) {
  if (v === null) return "Not found";
  if (typeof v !== "object") return String(v);
  if (v.bs) return `${v.bs} BS (${v.ad} AD)`;
  if (!v.district) return v.en;
  const town = typeof v.municipality === "string" ? v.municipality : v.municipality?.en || v.municipality?.ne;
  return [v.district.en, town, v.ward !== null && `Ward ${v.ward}`].filter(Boolean).join(", ");
}

function mount(root) {
  root.classList.add("nc");
  const status = el("p", { className: "nc-status", role: "status" });
  const pictures = el("div"), out = el("div", { hidden: true });
  const summary = el("strong"), list = el("ul", { className: "nc-list" });
  const mask = el("input", { type: "checkbox" });
  const samples = SAMPLES.map(([id, name]) => el("button", { type: "button", dataset: { id } },
    el("img", { src: here(`samples/${id}-small.jpg`), alt: "", loading: "lazy" }), name));
  const inputs = ["front", "back"].map(side => el("input", { type: "file", accept: "image/*", dataset: { side } }));
  out.append(el("div", { className: "nc-bar" }, summary, el("label", {}, mask, "Mask personal details")), list);
  root.replaceChildren(
    el("p", { className: "nc-title" }, "Try it: pick an invented certificate"),
    el("div", { className: "nc-samples" }, ...samples),
    el("div", { className: "nc-own" }, el("label", {}, "Or your own photo, front", inputs[0]), el("label", {}, "Back (optional)", inputs[1])),
    el("p", { className: "nc-note" }, "Photos are read inside your browser and never leave this device. The first run downloads the reader (about 4 MB). Made for printed certificates, not handwriting."),
    status, pictures, out);

  let last = null, run = 0;
  const say = (text, bad) => { status.textContent = text; status.className = bad ? "nc-status bad" : "nc-status"; };
  const picture = canvas => {
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label", "The certificate, straightened and cleaned");
    return el("div", { className: "nc-pic" }, canvas);
  };

  function render() {
    const { result, maskResult } = last, r = mask.checked ? maskResult(result, "full") : result;
    const entries = Object.entries(r.fields), look = entries.filter(([, f]) => f.review).length;
    summary.textContent = look ? `${look} of ${entries.length} fields need a person to look` : `All ${entries.length} fields look right`;
    pictures.hidden = mask.checked;
    pictures.querySelectorAll("i").forEach(i => i.remove());
    list.replaceChildren(...entries.map(([, f]) => {
      const body = el("div", {}, show(f.value));
      if (f.text) body.append(el("div", { className: "nc-read" }, `Read as: ${f.text}`));
      if (f.review) for (const why of f.reasons) body.append(el("div", { className: "nc-why" }, why));
      else body.append(el("div", { className: "nc-ok" }, "Looks right"));
      const li = el("li", {}, el("b", {}, f.label), body), canvas = last.pictures[f.side];
      if (canvas && f.box) {
        const [l, t, x, b] = f.box, box = el("i", { className: f.review ? "look" : "" }), w = canvas.width / 100, h = canvas.height / 100;
        Object.assign(box.style, { left: `${l / w - .4}%`, top: `${t / h - .4}%`, width: `${(x - l) / w + .8}%`, height: `${(b - t) / h + .8}%` });
        canvas.parentNode.append(box);
        li.addEventListener("pointerenter", () => box.classList.add("on"));
        li.addEventListener("pointerleave", () => box.classList.remove("on"));
      }
      return li;
    }));
    out.hidden = false;
  }

  async function start(photos) {
    const mine = ++run, busy = on => [...samples, ...inputs].forEach(e => { e.disabled = on; });
    busy(true);
    out.hidden = true;
    pictures.hidden = false;
    pictures.replaceChildren();
    say("Getting the reader ready…");
    try {
      const reader = await import("./reader.js");
      await reader.load();
      const { result, pictures: done } = await reader.read(await photos(), (step, canvas) => {
        if (mine !== run) return;
        say(step + "…");
        if (canvas) pictures.replaceChildren(picture(canvas));
      });
      last = { result, pictures: done, maskResult: reader.maskResult };
      pictures.replaceChildren(...Object.values(done).map(picture));
      say(Object.values(result.fields).every(f => f.value === null) ? "No certificate details were found. Try a sharper photo taken straight from above." : "");
      render();
    } catch (e) {
      say(e?.forVisitors ? e.message : "The demo could not run in this browser. Try a recent version of Chrome, Edge, Firefox or Safari.", true);
    } finally {
      busy(false);
    }
  }

  const press = id => samples.forEach(b => b.setAttribute("aria-pressed", b.dataset.id === id));
  press(null);
  samples.forEach(b => b.addEventListener("click", () => {
    press(b.dataset.id);
    inputs.forEach(i => { i.value = ""; });
    start(async () => ({ front: await (await fetch(here(`samples/${b.dataset.id}.jpg`))).blob() }));
  }));
  inputs.forEach(i => i.addEventListener("change", () => {
    const chosen = Object.fromEntries(inputs.filter(x => x.files[0]).map(x => [x.dataset.side, x.files[0]]));
    if (!Object.keys(chosen).length) return;
    press(null);
    start(async () => chosen);
  }));
  mask.addEventListener("change", render);
}

document.querySelectorAll("[data-citizenship-demo]").forEach(mount);
