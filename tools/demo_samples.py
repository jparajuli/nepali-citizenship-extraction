"""Make the four invented photos for the browser demo: python tools/demo_samples.py"""

import io
import random
from pathlib import Path
from types import SimpleNamespace

import synth
from PIL import Image, ImageDraw, ImageFont

from nagarikta.bs import BSDate
from nagarikta.gazetteer import BY_NAME

WORN_SEED = 4  # chosen because the reader gets a ward number wrong here, and flags it
OUT = Path(__file__).parent.parent / "browser" / "samples"


def place(district, unit, ward):
    d = BY_NAME[district]
    return d, next(m for m in d.municipalities if m.en.startswith(unit)), ward


BASE = {
    "certificate_number": "25-01-75-04521", "full_name": ("सीता कुमारी श्रेष्ठ", ""), "sex": "Female",
    "birth_place": place("Lalitpur", "Lalitpur", 5), "permanent_address": place("Lalitpur", "Godawari", 3),
    "date_of_birth": BSDate(2055, 4, 12), "father_name": ("राम बहादुर श्रेष्ठ", ""), "mother_name": ("गीता श्रेष्ठ", ""),
    "issuing_office": BY_NAME["Lalitpur"], "issue_date": BSDate(2075, 6, 18),
}
TILTED = {
    **BASE, "certificate_number": "46-02-70-31874", "full_name": ("हरि बहादुर गुरुङ", ""), "sex": "Male",
    "birth_place": place("Kaski", "Pokhara", 8), "permanent_address": place("Kaski", "Pokhara", 11),
    "date_of_birth": BSDate(2051, 9, 7), "father_name": ("कृष्ण बहादुर गुरुङ", ""), "mother_name": ("पार्वती गुरुङ", ""),
    "issuing_office": BY_NAME["Kaski"], "issue_date": BSDate(2070, 2, 24),
}
# Issued in another district, and the holder would have been 14.
MISMATCH = {
    **BASE, "certificate_number": "33-01-75-11862", "full_name": ("अनिता थापा", ""),
    "birth_place": place("Chitwan", "Bharatpur", 4), "permanent_address": place("Chitwan", "Bharatpur", 10),
    "date_of_birth": BSDate(2061, 3, 21), "father_name": ("सुरेश थापा", ""), "mother_name": ("निर्मला थापा", ""),
    "issuing_office": BY_NAME["Parsa"],
}
# An older typed form, from before municipalities replaced most villages.
WORN = {
    **BASE, "certificate_number": "48213", "full_name": ("विष्णु प्रसाद अधिकारी", ""), "sex": "Male",
    "birth_place": (BY_NAME["Lalitpur"], SimpleNamespace(ne="लेले", en="Lele"), 6),
    "permanent_address": (BY_NAME["Lalitpur"], SimpleNamespace(ne="ठेचो", en="Thecho"), 3),
    "date_of_birth": BSDate(2038, 8, 16), "father_name": ("गोविन्द प्रसाद अधिकारी", ""), "mother_name": ("लक्ष्मी अधिकारी", ""),
}


def card(p, front=synth.front):
    img = front(p, "sans")
    font = ImageFont.truetype(synth.LATIN, 22)
    ImageDraw.Draw(img).text((60, 50), "SAMPLE - INVENTED PERSON", font=font, fill=(170, 60, 60))
    return img


FORM_LABELS = ["Full name", "Citizenship number", "Date of birth (BS)", "Father's name", "Mother's name", "Permanent address",
               "Occupation", "Source of income", "Mobile number"]
# Differs from WORN in the day of birth and the town, and the occupation is empty.
FORM_DIFFERS = ["Bishnu Prasad Adhikari", "48213", "2038-08-19", "Govinda Prasad Adhikari", "Laxmi Adhikari",
                "Lalitpur, Godawari Municipality, Ward 12", "", "Salary", "9800000000"]
FORM_AGREES = ["Sita Kumari Shrestha", "25-01-75-04521", "2055-04-12", "Ram Bahadur Shrestha", "Gita Shrestha",
               "Lalitpur, Godawari Municipality, Ward 3", "Teacher", "Salary", "9800000001"]


def kyc_form(answers):
    """The typed form of an insurance company that does not exist."""
    img = Image.new("RGB", (1500, 1260), (252, 252, 250))
    d = ImageDraw.Draw(img)
    f = lambda n: ImageFont.truetype(synth.LATIN, n)  # noqa: E731
    d.text((70, 50), "Example Insurance Company", font=f(44), fill=(30, 60, 100))
    d.text((70, 112), "Know Your Customer form", font=f(32), fill=(60, 60, 60))
    d.text((980, 60), "SAMPLE - INVENTED", font=f(26), fill=(170, 60, 60))
    for n, (label, answer) in enumerate(zip(FORM_LABELS, answers)):
        y = 215 + n * 110
        d.text((70, y), label, font=f(32), fill=(70, 70, 70))
        d.text((540, y - 2), answer, font=f(34), fill=(20, 20, 40))
        d.line([(530, y + 58), (1430, y + 58)], fill=(150, 150, 150), width=2)
    return img


OUT.mkdir(parents=True, exist_ok=True)
clear = io.BytesIO()
card(BASE).save(clear, "JPEG", quality=92)
(OUT / "clear.jpg").write_bytes(clear.getvalue())
(OUT / "tilted.jpg").write_bytes(synth.photograph(card(TILTED), random.Random(12)))
(OUT / "mismatch.jpg").write_bytes(synth.photograph(card(MISMATCH), random.Random(4)))
(OUT / "worn.jpg").write_bytes(synth.photograph(card(WORN, synth.front_typed), random.Random(WORN_SEED)))
(OUT / "form-differs.jpg").write_bytes(synth.photograph(kyc_form(FORM_DIFFERS), random.Random(21)))
(OUT / "form-agrees.jpg").write_bytes(synth.photograph(kyc_form(FORM_AGREES), random.Random(22)))
for f in ("worn", "clear", "tilted", "mismatch", "form-differs", "form-agrees"):
    img = Image.open(OUT / f"{f}.jpg")
    img.thumbnail((320, 320))
    img.save(OUT / f"{f}-small.jpg", quality=80)
