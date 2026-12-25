"""Measure accuracy on synthetic certificates.

    python tools/evaluate.py --count 40 --seed 1000

A field counts as right only if its whole normalised value is right. "Slipped through" is the
number that matters most for KYC: wrong, and not flagged for review.
"""

import argparse
import json
import os
import random
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import synth
from nagarikta.pipeline import FIELDS, process_images


def value_of(key, f):
    v = f["value"]
    if v is None:
        return None
    if key in ("birth_place", "permanent_address"):
        return {"district": v["district"]["en"], "municipality": (lambda m: m.get("en") or m.get("ne"))(v["municipality"] or {}), "ward": v["ward"]}
    if key == "issuing_office":
        return v["en"]
    if key in ("date_of_birth", "issue_date"):
        return v["bs"]
    return re.sub(r"[\u200c\u200d]", "", v)


def make(job):
    seed, sides, turn, layout = job
    rng = random.Random(seed)
    p = synth.person(rng)
    font = rng.choice(list(synth.FONTS))
    if layout == "layered":
        # These carry a three-digit year in the number, and no issue date on the front.
        a, b, _, d = p["certificate_number"].split("-")
        p["certificate_number"] = f"{a}-{b}-{p['issue_date'].year % 1000:03d}-{d}"
    if layout == "typed":
        synth.make_older(p, rng)
    draw = {"layered": synth.front_layered, "typed": synth.front_typed}.get(layout)
    front = synth.photograph(draw(p, font, rng) if draw else synth.front(p, font), rng, turn)
    back = synth.photograph(synth.back(p), rng, turn) if sides == 2 else None
    t = synth.truth(p)
    if layout != "plain":
        t["issue_date"] = None
    return font, front, back, t


def compare(result, t):
    return [(k, value_of(k, result["fields"][k]), t[k], result["fields"][k]) for k in FIELDS]


def one(job):
    font, front, back, t = make(job)
    return font, compare(process_images(front, back)[0], t)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--count", type=int, default=40)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--sides", type=int, default=1, choices=(1, 2))
    a.add_argument("--turn", type=int, default=0, choices=range(4), help="quarter turns")
    a.add_argument("--layout", choices=("plain", "layered", "typed"), default="plain",
                   help="layered: like a real 2060s certificate; typed: an older form filled in on dotted lines")
    a.add_argument("--errors", action="store_true")
    a.add_argument("--export", type=Path, metavar="FOLDER", help="only write the fronts, for evaluate_browser.mjs")
    a.add_argument("--browser", type=Path, metavar="FOLDER", help="score the results evaluate_browser.mjs left there")
    o = a.parse_args()
    if o.export:
        o.export.mkdir(parents=True, exist_ok=True)
        for i in range(o.count):
            (o.export / f"{o.seed + i}.jpg").write_bytes(make((o.seed + i, 1, o.turn, o.layout))[1])
        return
    right, slipped, flagged_ok, fonts, font_n = Counter(), Counter(), Counter(), Counter(), Counter()
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        def scored(job):
            if not o.browser:
                return one(job)
            font, _, _, t = make((job[0], 1, o.turn, o.layout))
            return font, compare(json.loads((o.browser / f"{job[0]}.json").read_text(encoding="utf-8")), t)

        for font, rows in pool.map(scored, [(o.seed + i, o.sides, o.turn, o.layout) for i in range(o.count)]):
            for key, got, want, f in rows:
                ok = got == want
                right[key] += ok
                fonts[font] += ok
                font_n[font] += 1
                slipped[key] += not ok and not f["review"]
                flagged_ok[key] += ok and f["review"]
                if o.errors and not ok:
                    print(f"{'SLIPPED' if not f['review'] else 'flagged'} {font} {key}: want {want} got {got} text={f['text']} conf={f['confidence']}")
    n = o.count
    print(f"{n} synthetic certificates, {o.sides} side(s), {o.layout} layout, seed {o.seed}\n")
    print(f"{'Field':<22}{'Correct':>9}{'Slipped through':>18}{'Right but flagged':>20}")
    for k, label in FIELDS.items():
        print(f"{label:<22}{right[k] / n:>9.1%}{slipped[k] / n:>18.1%}{flagged_ok[k] / n:>20.1%}")
    t = n * len(FIELDS)
    print(f"{'All fields':<22}{sum(right.values()) / t:>9.1%}{sum(slipped.values()) / t:>18.1%}{sum(flagged_ok.values()) / t:>20.1%}")
    print("\nBy font: " + ", ".join(f"{f} {fonts[f] / font_n[f]:.1%}" for f in sorted(font_n)))


if __name__ == "__main__":
    sys.exit(main())
