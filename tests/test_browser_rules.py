"""The browser demo must follow the same rules: both versions run on the same input and must agree."""

import json
import random
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from nagarikta.extract import page_from_text
from nagarikta.gazetteer import split_kind
from nagarikta.mask import mask_result
from nagarikta.pipeline import process_pages

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "tools"))
import synth  # noqa: E402

TODAY = date(2026, 12, 24)
NOISE = list("ािीुूेोंःँ्कटरनमब०१५८९०18Ol|.:-/, ")


def certificate(p, rng):
    def ne(v):
        kind = rng.choice([v[1].ne, v[1].ne.replace("महानगरपालिका", "म.न.पा.").replace("नगरपालिका", "न.पा.").replace("गाउँपालिका", "गा.पा."), "लुभु गा.वि.स."])
        return f"जिल्ला {v[0].ne}, {kind}, वडा नं. {synth.dev(v[2])}"

    b, i, ad = p["date_of_birth"], p["issue_date"], p["date_of_birth"].to_ad()
    def layered(v):
        kind = {"उपमहानगरपालिका": "उ.म.न.पा.", "महानगरपालिका": "म.न.पा.", "नगरपालिका": "न.पा."}
        name, k = split_kind(v[1].ne)
        return f"जिल्ला : {v[0].ne}\n{kind.get(k, 'गा.पा.')} : {name} {rng.choice(['', '| ।', 'aT'])} {rng.choice(['वडा', 'घडा', ''])} नं. {synth.dev(v[2])}"

    if rng.random() < .4:
        ne = layered
    front = "\n".join([
        "नेपाल सरकार", f"जिल्ला प्रशासन कार्यालय, {rng.choice([p['issuing_office'].ne, 'नवलपरासी', 'काठमाण्डौ'])}", "नागरिकताको प्रमाणपत्र",
        f"ना.प्र.नं.: {synth.dev(p['certificate_number'])}",
        f"नाम थर: {p['full_name'][0]} लिङ्ग: {'महिला' if p['sex'] == 'Female' else 'पुरुष'}",
        f"जन्म स्थान: {ne(p['birth_place'])}", f"स्थायी बासस्थान: {ne(p['permanent_address'])}",
        f"जन्म मिति: साल {synth.dev(b.year)} महिना {synth.dev(b.month, 2)} गते {synth.dev(b.day, 2)}",
        f"बाबुको नाम थर: {p['father_name'][0]} {rng.choice(['', 'नागरिकता : नेपाली'])}", f"ठेगाना: काठमाडौं ना.प्र.नं.: ११-०१-४०-००००१",
        f"आमाको नाम थर: {p['mother_name'][0]}",
        f"जारी मिति: {synth.dev(i.year)}/{synth.dev(i.month, 2)}/{synth.dev(i.day, 2)}",
        "नागरिकता जारी गर्ने अधिकारीको नाम थर: कृष्ण अधिकारी"])
    en = lambda v: f"District: {v[0].en}, {v[1].en}, Ward No.: {v[2]}"  # noqa: E731
    back = "\n".join([
        f"Citizenship Certificate No.: {p['certificate_number']}", f"Full Name: {p['full_name'][1]}", f"Sex: {p['sex']}",
        f"Date of Birth (AD): Year: {ad.year} Month: {synth.MONTH[ad.month - 1]} Day: {ad.day}",
        f"Birth Place: {en(p['birth_place'])}", f"Permanent Address: {en(p['permanent_address'])}"])
    return front, back


def older(p, rng):
    """An old form: a plain number without its label, villages, and the date's words after its numbers."""
    synth.make_older(p, rng)
    d = synth.dev
    place = lambda v: f"जिल्ला : {v[0].ne}\nगा.वि.स./उ.म.न.पा. {v[1].ne} वडा {d(v[2])}"  # noqa: E731
    b = p["date_of_birth"]
    return "\n".join([
        f"{d(p['certificate_number'])}{rng.choice(['', '/३', ' ।'])} नेपाली नागरिकताको प्रमाणपत्र",
        f"नाम, थर : {p['full_name'][0]} लिङ्ग {'महिला' if p['sex'] == 'Female' else 'पुरुष'}",
        f"जन्मस्थान {place(p['birth_place'])}", f"स्थायी वासस्थान : {place(p['permanent_address'])}",
        f"जन्ममिति : {d(b.year)} साल {d(b.month, 2)} महिना {d(b.day, 2)} गते",
        f"बाबुको नाम थर : {p['father_name'][0]}", f"आमाको नाम थर : {p['mother_name'][0]}"])


def damage(text, rng, rate):
    out = []
    for c in text:
        r = rng.random()
        if r < rate / 3:
            continue
        out.append(rng.choice(NOISE) if r < 2 * rate / 3 and c != "\n" else c)
        if r > 1 - rate / 3:
            out.append(rng.choice(NOISE))
    return "".join(out)


def cases():
    rng = random.Random(5)
    out = []
    for n in range(400):
        front, back = certificate(synth.person(rng), rng)
        rate = [0, 0.01, 0.03, 0.08][n % 4]
        out.append({"front": damage(front, rng, rate), "back": damage(back, rng, rate) if n % 3 else "",
                    "others": [damage(front, rng, 0.01) for _ in range(n % 4 % 3)],
                    "conf": [round(rng.uniform(.6, 1), 2) for _ in range(7)] if n % 5 else None,
                    "mask": [None, None, None, "ids", "full"][n % 5]})
    for n in range(200):
        front, rate = older(synth.person(rng), rng), [0.01, 0.03, 0.08][n % 3]
        out.append({"front": damage(front, rng, rate), "back": "", "others": [damage(front, rng, rate) for _ in range(n % 4)],
                    "conf": [round(rng.uniform(.6, 1), 2) for _ in range(7)], "mask": None})
    for s in ("", "hello", "नाम थर:", "::::", "०" * 5000, "जन्म मिति: साल", "नाम थर:\nसीता श्रेष्ठ\nलिङ्ग:\nमहिला",
              "स्थायी बासस्थान: जिल्ला: ललितपुर\nन.पा./गा.पा.: गोदावरी वडा नं.: ३", "जन्म मिति: २०५५ साल साउन १२ गते"):
        out.append({"front": s, "back": "", "others": [], "conf": None, "mask": None})
    return out


def in_python(c):
    def page(text, conf):
        p = page_from_text(text)
        for i, w in enumerate(w for line in p.lines for w in line):
            w.conf = conf[i % len(conf)] if conf else None
        return p
    front = page(c["front"], c["conf"])
    front.others = [page(t, c["conf"] and c["conf"][i + 1:] + c["conf"][:i + 1]) for i, t in enumerate(c["others"])]
    r = process_pages(front, page(c["back"], c["conf"]), TODAY)
    return mask_result(r, c["mask"]) if c["mask"] else r


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_browser_rules_match_python():
    cs = cases()
    run = subprocess.run(["node", str(HERE / "run_rules.mjs")], input=json.dumps({"today": TODAY.isoformat(), "cases": cs}),
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    different = []
    for c, js in zip(cs, json.loads(run.stdout), strict=True):
        py = json.loads(json.dumps(in_python(c)))
        for f in py["fields"]:  # the last decimal may round differently
            assert js["fields"][f]["confidence"] == pytest.approx(py["fields"][f]["confidence"], abs=0.0011)
            js["fields"][f]["confidence"] = py["fields"][f]["confidence"]
        if js != py:
            different.append(next((k, py["fields"][k], js["fields"][k]) for k in py["fields"] if py["fields"][k] != js["fields"][k])
                             if js["fields"] != py["fields"] else (py["checks"], js["checks"]))
    assert not different, f"{len(different)} of {len(cs)} differ, first: {different[0]}"


def test_browser_data_is_the_same():
    for name in ("places.json", "bs_months.csv", "former_units.json"):
        root = HERE.parent
        assert (root / "browser/data" / name).read_bytes() == (root / "src/nagarikta/data" / name).read_bytes()
