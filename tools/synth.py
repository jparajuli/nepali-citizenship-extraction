"""Synthetic citizenship certificates with known answers. Everybody in them is invented.

    python tools/synth.py out/ --count 5
"""

import argparse
import json
import random
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from nagarikta.bs import MONTHS, BSDate
from nagarikta.gazetteer import DISTRICTS

FEMALE = [("सीता", "SITA"), ("गीता", "GITA"), ("सरिता", "SARITA"), ("अनिता", "ANITA"), ("सुनिता", "SUNITA"),
          ("लक्ष्मी", "LAXMI"), ("पार्वती", "PARBATI"), ("निर्मला", "NIRMALA"), ("प्रतिमा", "PRATIMA"), ("रोजिना", "ROJINA")]
MALE = [("राम", "RAM"), ("हरि", "HARI"), ("कृष्ण", "KRISHNA"), ("सुरेश", "SURESH"), ("दिपक", "DIPAK"),
        ("राजेन्द्र", "RAJENDRA"), ("प्रकाश", "PRAKASH"), ("ज्ञानेन्द्र", "GYANENDRA"), ("विष्णु", "BISHNU"), ("मोहम्मद", "MOHAMMAD")]
MID = {"Female": ("कुमारी", "KUMARI"), "Male": ("बहादुर", "BAHADUR")}
SURNAME = [("श्रेष्ठ", "SHRESTHA"), ("थापा", "THAPA"), ("गुरुङ", "GURUNG"), ("तामाङ", "TAMANG"), ("शर्मा", "SHARMA"),
           ("यादव", "YADAV"), ("राई", "RAI"), ("चौधरी", "CHAUDHARY"), ("पौडेल", "POUDEL"), ("अन्सारी", "ANSARI")]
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
