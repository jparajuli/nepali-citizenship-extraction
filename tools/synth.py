"""Synthetic citizenship certificates with known answers. Everybody in them is invented.

    python tools/synth.py out/ --count 5
"""

import argparse
import json
import math
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont

from nagarikta.bs import MONTHS, BSDate
from nagarikta.gazetteer import DISTRICTS, split_kind

FEMALE = [("सीता", "SITA"), ("गीता", "GITA"), ("सरिता", "SARITA"), ("अनिता", "ANITA"), ("सुनिता", "SUNITA"),
          ("लक्ष्मी", "LAXMI"), ("पार्वती", "PARBATI"), ("निर्मला", "NIRMALA"), ("प्रतिमा", "PRATIMA"), ("रोजिना", "ROJINA")]
MALE = [("राम", "RAM"), ("हरि", "HARI"), ("कृष्ण", "KRISHNA"), ("सुरेश", "SURESH"), ("दिपक", "DIPAK"),
        ("राजेन्द्र", "RAJENDRA"), ("प्रकाश", "PRAKASH"), ("ज्ञानेन्द्र", "GYANENDRA"), ("विष्णु", "BISHNU"), ("मोहम्मद", "MOHAMMAD")]
MID = {"Female": ("कुमारी", "KUMARI"), "Male": ("बहादुर", "BAHADUR")}
SURNAME = [("श्रेष्ठ", "SHRESTHA"), ("थापा", "THAPA"), ("गुरुङ", "GURUNG"), ("तामाङ", "TAMANG"), ("शर्मा", "SHARMA"),
           ("यादव", "YADAV"), ("राई", "RAI"), ("चौधरी", "CHAUDHARY"), ("पौडेल", "POUDEL"), ("अन्सारी", "ANSARI"),
           ("अधिकारी", "ADHIKARI"), ("दर्जी", "DARJI")]
MONTH = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
FONTS = {
    "sans": "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
    "serif": "/usr/share/fonts/truetype/noto/NotoSerifDevanagari-Regular.ttf",
    "lohit": "/usr/share/fonts/truetype/lohit-nepali/Lohit-Nepali.ttf",
    "sahadeva": "/usr/share/fonts/truetype/Sahadeva/sahadeva.ttf",
}
LATIN = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
INK, FORM = (30, 30, 70), (70, 60, 60)


def dev(n, width=0):
    return str(n).zfill(width).translate(str.maketrans("0123456789", "०१२३४५६७८९"))


def person(rng):
    def bs(lo, hi):
        y, m = rng.randint(lo, hi), rng.randint(1, 12)
        return BSDate(y, m, rng.randint(1, MONTHS[y][m - 1]))

    def name(sex, surname):
        first = rng.choice(FEMALE if sex == "Female" else MALE)
        return tuple(" ".join(p[i] for p in (first, MID[sex], surname)) for i in (0, 1))

    sex, surname = rng.choice(["Female", "Male"]), rng.choice(SURNAME)
    dob = bs(2030, 2060)
    issued = bs(dob.year + 17, dob.year + 22)
    home = rng.choice(DISTRICTS)
    born = home if rng.random() < .6 else rng.choice(DISTRICTS)
    return {
        "certificate_number": f"{rng.randint(1, 75):02d}-{rng.randint(1, 3):02d}-{issued.year % 100:02d}-{rng.randint(1, 99999):05d}",
        "full_name": name(sex, surname), "sex": sex,
        "birth_place": (born, rng.choice(born.municipalities), rng.randint(1, 14)),
        "permanent_address": (home, rng.choice(home.municipalities), rng.randint(1, 14)),
        "date_of_birth": dob, "father_name": name("Male", surname), "mother_name": name("Female", surname),
        "issuing_office": home, "issue_date": issued,
    }


def truth(p):
    place = lambda v: {"district": v[0].en, "municipality": v[1].en, "ward": v[2]}
    return {**p, "full_name": p["full_name"][0], "father_name": p["father_name"][0], "mother_name": p["mother_name"][0],
            "birth_place": place(p["birth_place"]), "permanent_address": place(p["permanent_address"]),
            "issuing_office": p["issuing_office"].en,
            "date_of_birth": str(p["date_of_birth"]), "issue_date": str(p["issue_date"])}


def _card(rows, font_path, size=(1500, 1000), line=66, top=60):
    img = Image.new("RGB", size, (238, 240, 226))
    d = ImageDraw.Draw(img)
    for y in range(0, size[1], 14):  # faint security pattern
        d.line([(0, y), (size[0], y + 40)], fill=(229, 234, 219))
    d.rectangle([18, 18, size[0] - 18, size[1] - 18], outline=(120, 90, 90), width=3)
    y = top
    for row in rows:
        for x, text, kind in row:
            pt = 40 if kind == "head" else 34
            path = LATIN if text.isascii() else font_path
            f = ImageFont.truetype(path, pt - (4 if text.isascii() else 0))
            if x is None:
                x = (size[0] - d.textlength(text, font=f)) / 2
            d.text((x, y), text, font=f, fill=INK if kind == "value" else FORM)
        y += line
    return img


def front(p, font="sans"):
    def place(v):
        return f"जिल्ला {v[0].ne}, {v[1].ne}, वडा नं. {dev(v[2])}"
    b, i = p["date_of_birth"], p["issue_date"]
    L, V = 70, 430
    rows = [
        [(None, "नेपाल सरकार", "head")],
        [(None, f"जिल्ला प्रशासन कार्यालय, {p['issuing_office'].ne}", "head")],
        [(None, "नागरिकताको प्रमाणपत्र", "head")],
        [(L, "ना.प्र.नं.:", "form"), (V, dev(p["certificate_number"]), "value")],
        [(L, "नाम थर:", "form"), (V, p["full_name"][0], "value"),
         (1080, "लिङ्ग:", "form"), (1220, "महिला" if p["sex"] == "Female" else "पुरुष", "value")],
        [(L, "जन्म स्थान:", "form"), (V, place(p["birth_place"]), "value")],
        [(L, "स्थायी बासस्थान:", "form"), (V, place(p["permanent_address"]), "value")],
        [(L, "जन्म मिति:", "form"), (V, f"साल {dev(b.year)} महिना {dev(b.month, 2)} गते {dev(b.day, 2)}", "value")],
        [(L, "बाबुको नाम थर:", "form"), (V, p["father_name"][0], "value")],
        [(L, "आमाको नाम थर:", "form"), (V, p["mother_name"][0], "value")],
        [(L, "जारी मिति:", "form"), (V, f"{dev(i.year)}/{dev(i.month, 2)}/{dev(i.day, 2)}", "value")],
    ]
    return _card(rows, FONTS[font], line=80)


KIND = {"उपमहानगरपालिका": "उ.म.न.पा.", "महानगरपालिका": "म.न.पा.", "नगरपालिका": "न.पा.", "गाउँपालिका": "गा.पा."}
RED, STAMP = (232, 62, 48), (104, 84, 176)


def _ink(img, xy, text, path, size, fill, gap=0):
    """Text multiplied onto the paper, as ink is, so overlapping inks both show."""
    layer = Image.new("RGB", img.size, "white")
    d, f = ImageDraw.Draw(layer), ImageFont.truetype(path, size)
    x = xy[0]
    for word in text.split(" "):
        face = ImageFont.truetype(LATIN, size - 6) if word.isalpha() and word.isascii() else f
        d.text((x, xy[1]), word, font=face, fill=fill)
        x += d.textlength(word + " ", font=face) + gap
    return ImageChops.multiply(img, layer)


def _emblem(size, colour, rng):
    """A ragged round seal, roughly like the printed one."""
    e = Image.new("RGB", (size, size), "white")
    d, c = ImageDraw.Draw(e), size / 2
    for n in range(90):
        a = n / 90 * 6.283
        r = c * rng.uniform(.8, .97)
        d.line([(c + c * .62 * math.cos(a), c + c * .62 * math.sin(a)), (c + r * math.cos(a), c + r * math.sin(a))], fill=colour, width=3)
    d.ellipse([c * .4, c * .4, c * 1.6, c * 1.6], outline=colour, width=3)
    d.line([(c * .5, c * 1.2), (c * .8, c * .75), (c, c), (c * 1.25, c * .7), (c * 1.5, c * 1.2)], fill=colour, width=3)
    return e


def front_layered(p, font="sans", rng=None):
    """Modelled on certificates of the 2060s BS: security text, red heading overprinted by the black
    title, office stamp over the details, portrait and a red signature. No issue date on this side."""
    rng = rng or random.Random(0)
    path, W, H = FONTS[font], 1500, 1040
    img = Image.new("RGB", (W, H), (247, 238, 226))
    d, small = ImageDraw.Draw(img), ImageFont.truetype(FONTS["sans"], 19)
    for n, y in enumerate(range(4, H, 26)):
        d.text((-60 * (n % 5), y), "नेपाली नागरिकताको प्रमाण-पत्र " * 9, font=small, fill=(244, 226, 128))
    big = FONTS["sans"].replace("Regular", "Bold")
    for y, text in ((95, "नेपाल  सरकार"), (150, "गृह  मन्त्रालय")):
        img = _ink(img, (720, y), text, big, 38, RED)
    img = _ink(img, (470, 205), f"जिल्ला  प्रशासन  कार्यालय,  {p['issuing_office'].ne}", big, 44, RED)
    seal = Image.new("RGB", (W, H), "white")
    seal.paste(_emblem(170, RED, rng), (170, 120))
    sx, sy = rng.randint(840, 1080), rng.randint(20, 80)
    seal.paste(_emblem(210, STAMP, rng), (sx, sy))
    img = ImageChops.multiply(img, seal)
    stamp = Image.new("RGB", (W, H), "white")
    for n, text in enumerate(["नेपाल सरकार", "गृह मन्त्रालय", "जिल्ला प्रशासन कार्यालय", p["issuing_office"].ne]):
        stamp = _ink(stamp, (sx + 40 - 14 * len(text) // 3, sy + 225 + 56 * n), text, big, 32, STAMP)
    img = ImageChops.multiply(img, stamp.rotate(rng.uniform(-7, 7), center=(sx + 100, sy + 300), fillcolor="white"))

    d = ImageDraw.Draw(img)
    d.rectangle([85, 355, 430, 820], outline=INK, width=4, fill=(236, 230, 220))
    shade = np.linspace(95, 165, 370)[:, None] + np.random.default_rng(rng.randint(0, 9999)).normal(0, 8, (370, 285))
    img.paste(Image.fromarray(shade.clip(0, 255).astype(np.uint8)).convert("RGB"), (115, 390))
    d.ellipse([190, 420, 330, 590], fill=(188, 186, 184))
    d.pieslice([180, 405, 340, 560], 180, 360, fill=(28, 28, 30))
    d.pieslice([135, 600, 385, 920], 180, 360, fill=(225, 225, 225))
    d.polygon([(245, 640), (275, 640), (290, 758), (232, 758)], fill=(25, 25, 30))

    def text(x, y, s):
        nonlocal img
        img = _ink(img, (x, y), s, path, 32, (38, 34, 36), gap=rng.choice([0, 4]))

    def place(y, label, v):
        name, kind = split_kind(v[1].ne)
        text(500, y, f"{label} : जिल्ला : {v[0].ne}")
        text(665, y + 47, f"{KIND.get(kind, kind)} : {name}")
        text(1195, y + 47, f"वडा नं. {dev(v[2])}")
        return y + 94

    def relative(y, label, name, v):
        unit, kind = split_kind(v[1].ne)
        text(500, y, f"{label} नाम थर : {name}")
        text(1100, y, "नागरिकता : नेपाली")
        text(500, y + 47, f"ठेगाना : {unit} {KIND.get(kind, kind)} - {dev(v[2])}, {v[0].ne}")
        return y + 94

    text(600, 218, "नेपाली नागरिकताको प्रमाणपत्र ।")
    text(85, 262, f"ना.प्र.नं : {dev(p['certificate_number'])}")
    text(500, 305, f"नाम, थर : {p['full_name'][0]}")
    text(1195, 305, f"लिङ्ग : {'महिला' if p['sex'] == 'Female' else 'पुरुष'}")
    y = place(352, "जन्मस्थान", p["birth_place"])
    y = place(y, "स्थायी बासस्थान", p["permanent_address"])
    b = p["date_of_birth"]
    text(500, y, f"जन्ममिति : साल : {dev(b.year)}  महिना : {dev(b.month, 2)}  गते : {dev(b.day, 2)}")
    y = relative(y + 47, "बाबुको", p["father_name"][0], p["permanent_address"])
    y = relative(y, "आमाको", p["mother_name"][0], p["permanent_address"])
    text(500, y, "पति/पत्नीको नाम थर : x x x")
    text(500, y + 47, "ठेगाना : x x x")

    scribble = Image.new("RGB", (W, H), "white")
    pts = [(290 + n * 13 + rng.randint(-14, 14), 730 - n * 12 + rng.randint(-45, 45)) for n in range(26)]
    ImageDraw.Draw(scribble).line(pts, fill=(222, 45, 60), width=4, joint="curve")
    return ImageChops.multiply(img, scribble)


VILLAGES = {  # with the English name in the list of former units; None: missing there
    "Kathmandu": [("रामकोट", "Ramkot"), ("मातातीर्थ", "Matatirtha"), ("सतुंगल", "Satungal"), ("थानकोट", "Thankot"),
                  ("सीतापाइला", "Sitapaila"), ("धापासी", "Dhapasi"), ("जोरपाटी", "Jorpati"), ("दहचोक", None)],
    "Lalitpur": [("ठेचो", "Thecho"), ("लुभु", "Lubhu"), ("चापागाउँ", "Chapagaun"), ("इमाडोल", "Imadol"), ("हरिसिद्धि", "Harisiddhi"),
                 ("खोकना", "Khokana"), ("सुनाकोठी", "Sunakothi"), ("लेले", "Lele"), ("झरुवारासी", "Jharuwarasi")],
    "Nuwakot": [("थानसिङ", "Thansing"), ("रात्माटे", "Ratmate"), ("बेलकोट", "Belkot"), ("मदनपुर", "Madanpur"), ("तारुका", "Taruka")],
}


def make_older(p, rng):
    """Turn a person's details into those of an older certificate: villages, and a plain number."""
    for key in ("birth_place", "permanent_address"):
        district = rng.choice(sorted(VILLAGES))
        ne, en = rng.choice(VILLAGES[district])
        p[key] = (next(d for d in DISTRICTS if d.en == district), SimpleNamespace(ne=ne, en=en or ne), p[key][2] % 9 + 1)
    p["issuing_office"] = p["permanent_address"][0]
    p["certificate_number"] = str(rng.randint(10000, 999999))


def front_typed(p, font="sans", rng=None):
    """Modelled on an older, worn form: printed labels, answers typed higher up on dotted lines, faded ink."""
    rng = rng or random.Random(0)
    path, W, H = FONTS[font], 1500, 980
    img = Image.new("RGB", (W, H), (226, 226, 222))
    d, small = ImageDraw.Draw(img), ImageFont.truetype(FONTS["sans"], 17)
    for n, y in enumerate(range(4, H, 24)):
        d.text((-60 * (n % 5), y), "नेपाली नागरिकताको प्रमाण-पत्र " * 10, font=small, fill=(222, 218, 178))
    big = FONTS["sans"].replace("Regular", "Bold")
    for x, y, text in ((670, 20, "नेपाल  सरकार"), (690, 78, "गृह  मन्त्रालय"),
                       (410, 138, f"जिल्ला  प्रशासन  कार्यालय,  {p['issuing_office'].ne}"), (12, 325, "ना.प्र.नं.")):
        img = _ink(img, (x, y), text, big, 38, RED)
    stamp = Image.new("RGB", (W, H), "white")
    for n, text in enumerate(["जिल्ला प्रशासन", p["issuing_office"].ne]):
        stamp = _ink(stamp, (400, 420 + 330 * n), text, big, 34, (196, 170, 206))
    img = ImageChops.multiply(img, stamp.rotate(rng.uniform(-9, 9), center=(500, 600), fillcolor="white"))
    d = ImageDraw.Draw(img)
    d.rectangle([25, 490, 395, 910], fill=(150, 150, 156))
    d.ellipse([130, 590, 290, 800], fill=(196, 196, 198))
    label, typed, pen = (108, 104, 106), (88, 86, 88), 34
    face = ImageFont.truetype(path, pen)

    def row(y, *cells):
        """Cells of (label's place, label, answer's place, answer, where the dots end)."""
        nonlocal img
        for x, name, ax, answer, end in cells:
            img = _ink(img, (x, y), name, path, pen, label)
            dots = ImageDraw.Draw(img)
            for dx in range(int(x + face.getlength(name)) + 12, end, 9):
                dots.ellipse([dx, y + 40, dx + 3, y + 43], fill=label)
            if answer:
                img = _ink(img, (ax + rng.randint(-8, 8), y - rng.randint(8, 18)), answer, path, pen + 1, typed)

    img = _ink(img, (500, 212), "नेपाली  नागरिकताको  प्रमाणपत्र", path, 36, label)
    img = _ink(img, (245, 250), dev(p["certificate_number"]), path, 36, typed)
    row(296, (415, "नाम, थर :", 640, p["full_name"][0], 1160), (1170, "लिङ्ग", 1285, "महिला" if p["sex"] == "Female" else "पुरुष", 1390))
    y = 356
    for name, key in (("जन्मस्थान  जिल्ला :", "birth_place"), ("स्थायी  वासस्थान  :  जिल्ला  :", "permanent_address")):
        v = p[key]
        row(y, (415, name, 960 if key != "birth_place" else 780, v[0].ne, 1390))
        row(y + 60, (415, "गा.वि.स./उ.म.न.पा.", 830, v[1].ne, 1170), (1185, "वडा", 1310, dev(v[2]), 1390))
        y += 120
    b = p["date_of_birth"]
    row(y, (415, "जन्ममिति  :", 720, dev(b.year), 830), (836, "साल", 985, dev(b.month, 2), 1110), (1120, "महिना", 1270, dev(b.day, 2), 1320), (1326, "गते", 0, "", 0))
    home = p["permanent_address"]
    for who, key in (("बाबुको", "father_name"), ("आमाको", "mother_name")):
        row(y + 60, (415, f"{who}  नाम  थर  :", 780, p[key][0], 1390))
        row(y + 120, (415, "ठेगाना  :", 580, f"{home[1].ne}-{dev(home[2])}, {home[0].ne}", 930), (950, "नागरिकता", 1165, "नेपाली", 1390))
        y += 120
    scribble = Image.new("RGB", (W, H), "white")
    pts = [(330 + n * 11 + rng.randint(-14, 14), 830 - n * 9 + rng.randint(-40, 40)) for n in range(26)]
    ImageDraw.Draw(scribble).line(pts, fill=(222, 70, 85), width=4, joint="curve")
    return ImageChops.multiply(img, scribble)


def back(p):
    ad = p["date_of_birth"].to_ad()
    place = lambda v: f"District: {v[0].en}, {v[1].en}, Ward No.: {v[2]}"
    L = 60
    rows = [[(None, "Government of Nepal", "head")]] + [[(L, a, "form"), (x, b, "value")] for a, x, b in [
        ("Citizenship Certificate No.:", 560, p["certificate_number"]),
        ("Full Name:", 280, p["full_name"][1]),
        ("Sex:", 160, p["sex"]),
        ("Date of Birth (AD):", 420, f"Year: {ad.year} Month: {MONTH[ad.month - 1]} Day: {ad.day:02d}"),
        ("Birth Place:", 290, place(p["birth_place"])),
        ("Permanent Address:", 420, place(p["permanent_address"])),
    ]]
    return _card(rows, FONTS["sans"], size=(1500, 760), line=90)


def photograph(img, rng, turn=0):
    """A phone photo: on a table, at an angle, uneven light, slight blur, noise, JPEG."""
    a = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    h, w = a.shape[:2]
    W, H = int(w * 1.3), int(h * 1.4)
    j = lambda v: rng.uniform(-v, v)
    ox, oy = (W - w) / 2, (H - h) / 2
    dst = np.float32([[ox + j(45), oy + j(45)], [ox + w + j(45), oy + j(45)],
                      [ox + w + j(45), oy + h + j(45)], [ox + j(45), oy + h + j(45)]])
    M = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), dst)
    table = np.full((H, W, 3), [rng.randint(45, 110) for _ in range(3)], np.uint8)
    out = cv2.warpPerspective(a, M, (W, H), dst=table, borderMode=cv2.BORDER_TRANSPARENT, flags=cv2.INTER_AREA).astype(np.float32)
    gx, gy = np.meshgrid(np.linspace(-1, 1, W), np.linspace(-1, 1, H))
    angle = rng.uniform(0, 6.28)
    out *= (0.82 + 0.2 * (np.cos(angle) * gx + np.sin(angle) * gy))[..., None]
    out += np.random.default_rng(rng.randint(0, 2**31)).normal(0, rng.uniform(3, 8), out.shape)
    out = cv2.GaussianBlur(np.clip(out, 0, 255).astype(np.uint8), (0, 0), rng.uniform(.6, 1.2))
    out = np.rot90(out, turn).copy()
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(60, 88)])
    return buf.tobytes()


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("folder", type=Path)
    a.add_argument("--count", type=int, default=3)
    a.add_argument("--seed", type=int, default=1)
    o = a.parse_args(argv)
    o.folder.mkdir(parents=True, exist_ok=True)
    rng = random.Random(o.seed)
    for n in range(1, o.count + 1):
        p = person(rng)
        (o.folder / f"{n}-front.jpg").write_bytes(photograph(front(p, rng.choice(list(FONTS))), rng))
        (o.folder / f"{n}-back.jpg").write_bytes(photograph(back(p), rng))
        (o.folder / f"{n}.json").write_text(json.dumps(truth(p), ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
