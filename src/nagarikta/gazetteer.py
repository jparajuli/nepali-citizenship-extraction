"""Official district and municipality names, matched tolerantly."""

import json
import re
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

from rapidfuzz import fuzz

from .romanise import sound
from .text import fold


@dataclass(frozen=True)
class Place:
    en: str
    ne: str


@dataclass(frozen=True)
class District(Place):
    province_en: str
    province_ne: str
    municipalities: tuple[Place, ...]


@dataclass(frozen=True)
class Match:
    en: str
    ne: str
    score: float  # 0-1; 1 is an exact (folded) match
    ambiguous: bool = False


def _load():
    raw = files(__package__).joinpath("data/places.json").read_text(encoding="utf-8")
    fix = {"Chitawan": "Chitwan"}
    return tuple(
        District(fix.get(d["en"], d["en"]), d["ne"], d["province_en"], d["province_ne"],
                 tuple(Place(m["en"], m["ne"]) for m in d["municipalities"]))
        for d in json.loads(raw))


DISTRICTS = _load()
BY_NAME = {d.en: d for d in DISTRICTS}

# Undivided before 2074 BS. Older certificates still carry these names.
SPLIT = {
    "Nawalparasi": ("नवलपरासी", ("Nawalparasi East", "Nawalparasi West")),
    "Rukum": ("रुकुम", ("Rukum East", "Rukum West")),
}
_ALIASES = {
    "Kathmandu": ["काठमाण्डौ", "काठमाण्डु", "काठमाडौ"], "Kavrepalanchok": ["काभ्रे", "काभ्रेपलाञ्चोक", "Kavre"],
    "Chitwan": ["Chitawan", "चितवन"], "Dhanusa": ["Dhanusha"], "Sindhupalchok": ["Sindhupalchowk", "सिन्धुपाल्चोक"],
    "Makwanpur": ["Makawanpur"], "Tanahu": ["Tanahun", "तनहु"], "Tehrathum": ["Terhathum", "तेर्हथुम"],
    "Sankhuwasabha": ["संखुवासभा"], "Kapilvastu": ["Kapilbastu"], "Ilam": ["ईलाम"],
}


def _district_forms():
    for d in DISTRICTS:
        for name in [d.ne, d.en, *_ALIASES.get(d.en, [])]:
            yield fold(name), Match(d.en, d.ne, 1.0)
    for en, (ne, _) in SPLIT.items():
        for name in (ne, en):
            yield fold(name), Match(en, ne, 1.0, ambiguous=True)


_FORMS = tuple(_district_forms())


def _best(key, forms, cutoff, margin):
    scored = {}
    for form, m in forms:
        s = 100.0 if form == key else min(99.0, fuzz.ratio(key, form))
        if s > scored.get(m.en, (0, None))[0]:
            scored[m.en] = (s, m)
    ranked = sorted(scored.values(), key=lambda x: -x[0])
    if not ranked or ranked[0][0] < cutoff:
        return None
    # A near-tie between two different places is not a match.
    if ranked[0][0] < 100 and len(ranked) > 1 and ranked[0][0] - ranked[1][0] < margin:
        return None
    s, m = ranked[0]
    return Match(m.en, m.ne, round(s / 100, 3), m.ambiguous)


@cache
def match_district(text: str) -> Match | None:
    key = fold(text)
    return _best(key, _FORMS, 78, 6) if len(key) >= 2 else None


_KINDS = [
    # abbreviation, longest first so that म.न.पा. is not read as न.पा.
    (r"उ\s*\.?\s*म\s*\.?\s*न\s*\.?\s*पा(?![\u0900-\u097f])\.?", "उपमहानगरपालिका"),
    (r"म\s*\.?\s*न\s*\.?\s*पा(?![\u0900-\u097f])\.?", "महानगरपालिका"),
    (r"न\s*\.\s*पा(?![\u0900-\u097f])\.?", "नगरपालिका"),
    (r"गा\s*\.\s*पा(?![\u0900-\u097f])\.?", "गाउँपालिका"),
]
_SUFFIX_NE = re.compile(r"\s*(उपमहानगरपालिका|महानगरपालिका|नगरपालिका|गाउँपालिका)\s*$")
_SUFFIX_EN = re.compile(r"\s*(Sub-Metropolitan City|Metropolitan City|Rural Municipality|Municipality)\s*$", re.I)


def expand_kind(text: str) -> str:
    for pattern, full in _KINDS:
        text, n = re.subn(r"(?<![\u0900-\u097f])" + pattern, full, text)
        if n:
            break
    return text


def split_kind(text: str) -> tuple[str, str]:
    """'गोदावरी नगरपालिका' -> ('गोदावरी', 'नगरपालिका')"""
    for rx in (_SUFFIX_NE, _SUFFIX_EN):
        m = rx.search(text)
        if m:
            return text[: m.start()].strip(), m.group(1)
    return text.strip(), ""


def _load_former():
    names = json.loads(files(__package__).joinpath("data/former_units.json").read_text(encoding="utf-8"))
    return {d: tuple((sound(n), Match(n, "", 1.0)) for n in units) for d, units in names.items()}


_FORMER = _load_former()
_UNDIVIDED = {part: whole for whole, (_, parts) in SPLIT.items() for part in parts}


@cache
def match_former(text: str, district: str) -> Match | None:
    """A village or town from before 2073 BS. The list has English names only, and is not complete."""
    key = sound(text)
    return _best(key, _FORMER.get(_UNDIVIDED.get(district, district), ()), 78, 8) if len(key) >= 2 else None


@cache
def match_municipality(text: str, district: str) -> Match | None:
    names = SPLIT[district][1] if district in SPLIT else (district,)
    units = [m for n in names if n in BY_NAME for m in BY_NAME[n].municipalities]
    text = expand_kind(text)
    bare, kind = split_kind(text)
    if len(fold(bare)) < 2:
        return None
    full, short = [], []
    for u in units:
        for name in (u.ne, u.en):
            full.append((fold(name), Match(u.en, u.ne, 1.0)))
            short.append((fold(split_kind(name)[0]), Match(u.en, u.ne, 1.0)))
    # The bare name must match: a shared "नगरपालिका" would otherwise carry a wrong name over the line.
    if kind:
        exact = next((m for f, m in full if f == fold(text)), None)
        if exact:
            return exact
    return _best(fold(bare), short, 78, 6)
