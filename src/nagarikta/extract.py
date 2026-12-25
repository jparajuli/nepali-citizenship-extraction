"""Find labels, then take the text between them as values.

OCR damages labels as well as values, so labels are matched approximately. Anything that merely
looks like the holder's label (the officer's, spouse's or a parent's line) must never be returned as
the holder's: a missing field gets reviewed, a wrong one may not.
"""

import re
from dataclasses import dataclass, field, replace

from rapidfuzz import fuzz

from .digits import repair, to_latin
from .text import fold


@dataclass
class Word:
    text: str
    conf: float | None = None  # 0-1, None when the input was text
    box: tuple[int, int, int, int] | None = None  # left, top, right, bottom


@dataclass
class Page:
    lines: list[list[Word]] = field(default_factory=list)
    others: "list[Page]" = field(default_factory=list)  # more readings of the same photo
    heading: "Page | None" = None  # the red heading, read by itself

    @property
    def text(self):
        return "\n".join(" ".join(w.text for w in line) for line in self.lines)


@dataclass
class Raw:
    text: str
    conf: float | None
    label_score: float
    box: tuple[int, int, int, int] | None = None
    digit_conf: float | None = None  # the least certain word with a digit in it
    cut: bool = False  # unclear words after the value were left out
    agrees: bool | None = None  # did another reading say the same? None: there was none


def page_from_text(text: str) -> Page:
    return Page([[Word(w) for w in line.split()] for line in text.splitlines() if line.strip()])


# key -> labels. Keys starting with "_" are recognised only so they are not mistaken for others.
_LABELS = {
    "_header": ["नेपाल सरकार", "श्री ५ को सरकार", "गृह मन्त्रालय", "नागरिकताको प्रमाणपत्र",
                "नेपाली नागरिकताको प्रमाणपत्र", "Government of Nepal", "Ministry of Home Affairs",
                "Nepali Citizenship Certificate"],
    "issuing_office": ["जिल्ला प्रशासन कार्यालय", "इलाका प्रशासन कार्यालय", "जारी गर्ने कार्यालय"],
    "certificate_number": ["ना.प्र.नं.", "ना.प्र.न.", "नागरिकता प्रमाणपत्र नं.", "नागरिकता नं.", "प्रमाणपत्र नं."],
    "full_name": ["नाम थर", "नाम, थर", "पूरा नाम थर", "पूरा नाम"],
    "sex": ["लिङ्ग", "लिंग"],
    "birth_place": ["जन्म स्थान"],
    "permanent_address": ["स्थायी बासस्थान", "स्थायी ठेगाना"],
    "date_of_birth": ["जन्म मिति"],
    "father_name": ["बाबुको नाम थर", "बाबुको नाम", "पिताको नाम थर", "पिताको नाम"],
    "mother_name": ["आमाको नाम थर", "आमाको नाम", "माताको नाम थर"],
    "issue_date": ["जारी मिति", "जारी गरेको मिति"],
    "_spouse": ["पतिको नाम थर", "पत्नीको नाम थर", "पति/पत्नीको नाम थर", "पति/पत्नीको नाम"],
    "_relative_address": ["ठेगाना"],
    "_nationality": ["नागरिकता"],
    "_type": ["नागरिकताको किसिम", "नागरिकताको प्रकार"],
    "_officer": ["नागरिकता जारी गर्ने अधिकारीको", "जारी गर्ने अधिकारीको नाम थर", "प्रमाणपत्र जारी गर्ने अधिकारी",
                 "अधिकारीको नाम थर", "अधिकारीको"],
    "_rank": ["दर्जा", "दस्तखत"],
    "issuing_office_en": ["District Administration Office", "Area Administration Office", "Issuing Office"],
    "certificate_number_en": ["Citizenship Certificate No", "Citizenship No", "Certificate No"],
    "full_name_en": ["Full Name"],
    "sex_en": ["Sex", "Gender"],
    "birth_place_en": ["Birth Place", "Place of Birth"],
    "permanent_address_en": ["Permanent Address"],
    "date_of_birth_en": ["Date of Birth (AD)", "Date of Birth"],
    "father_name_en": ["Father's Name"],
    "mother_name_en": ["Mother's Name"],
    "issue_date_en": ["Date of Issue", "Issue Date"],
    "_spouse_en": ["Spouse's Name", "Husband's Name", "Wife's Name"],
    "_officer_en": ["Issuing Officer", "Officer's Name"],
}
_FORMS = [(key, fold(lab), len(lab.split())) for key, labs in _LABELS.items() for lab in labs]
# Surnames that differ from a label by a letter or two: अधिकारीको ("the officer's") and दर्जा ("rank").
_SURNAMES = [fold("अधिकारी"), fold("दर्जी")]
_RELATIVES = {"father_name", "mother_name", "_spouse", "father_name_en", "mother_name_en", "_spouse_en"}
_OFFICER = {"_officer", "_officer_en"}
_KEEPS_CONTEXT = {"_relative_address", "_nationality", "_type", "_rank"}
_MULTILINE = {"birth_place", "permanent_address", "date_of_birth", "issue_date"}
_MAX_LINES = 3
_NUMERIC = {"certificate_number", "date_of_birth", "issue_date"}
_NAMES = {"full_name", "father_name", "mother_name"}
_ONE_PHRASE = {"certificate_number", "full_name", "sex", "father_name", "mother_name"}


@dataclass
class _Anchor:
    key: str
    line: int
    start: int
    end: int
    score: float


def _split_colons(lines):
    out = []
    for line in lines:
        words = []
        for w in line:
            # A visarga at the end of a word is nearly always a misread colon here.
            text = re.sub(r"ः$", ":", w.text)
            for part in re.findall(r"[^:：]*[:：]+|[^:：]+", text):
                words.append(Word(part, w.conf, w.box))
        out.append(words)
    return out


def _cutoff(form):
    if form.isascii():
        return 88
    return 78 if len(form) >= 8 else 80


def _is_surname(folded, start, label_score):
    """A surname follows a given name. At the start of a line, or after गर्ने, it is the label."""
    return (start > 0 and bool(folded[start - 1]) and fuzz.ratio(folded[start - 1], fold("गर्ने")) < 70
            and max(fuzz.ratio(folded[start], s) for s in _SURNAMES) >= max(label_score, 80))


def _anchors(lines):
    found = []
    for li, line in enumerate(lines):
        folded = [fold(w.text) for w in line]
        for start in range(len(line)):
            if not folded[start]:
                continue
            joined = ""
            for end in range(start, min(start + 7, len(line))):
                joined += folded[end]
                if len(joined) > 40:
                    break
                for key, form, _ in _FORMS:
                    # A short label must fit closely: the surname खालिङ्ग is not लिङ्ग.
                    if abs(len(form) - len(joined)) > (4 if len(form) >= 8 else 1):
                        continue
                    score = fuzz.ratio(joined, form)
                    if score >= _cutoff(form):
                        if key in ("_officer", "_rank") and _is_surname(folded, start, score):
                            continue
                        # Plain "citizenship" also nearly fits longer labels.
                        weight = score * len(form) * (1.25 if score == 100 and key == "_nationality" else 1)
                        found.append((weight, _Anchor(key, li, start, end + 1, score / 100)))
                if line[end].text.endswith((":", "：")):
                    break  # a label never runs past its colon
    found.sort(key=lambda x: (-x[0], x[1].end - x[1].start))
    taken, out = set(), []
    for _, a in found:
        cells = {(a.line, i) for i in range(a.start, a.end)}
        if not cells & taken:
            taken |= cells
            out.append(a)
    return sorted(out, key=lambda a: (a.line, a.start))


def _clean(words):
    text = " ".join(w.text for w in words)
    return re.sub(r"\s+", " ", text).strip(" \t:：.,;|।-–—_'\"“”‘’")


def _value(lines, a, nxt):
    """Words after the anchor, up to the next anchor."""
    multi = a.key.removesuffix("_en") in _MULTILINE
    end_line, end_col = (nxt.line, nxt.start) if nxt else (len(lines), 0)
    rows = []
    for li in range(a.line, min(a.line + _MAX_LINES, len(lines))):
        if li > end_line or (li == end_line and end_col == 0):
            break
        row = lines[li][a.end if li == a.line else 0: end_col if li == end_line else None]
        if _clean(row):
            rows.append(row)
            if not multi:
                break
    return [w for row in rows for w in row]


def _touching(line, start):
    """The words just before a label. A mark further off, such as part of a picture, is not among them."""
    out = []
    for i in range(start - 1, -1, -1):
        a, b = line[i].box, line[i + 1].box
        if a and b and b[0] - a[2] > 1.5 * (b[3] - b[1]):
            break
        out.append(line[i])
    return out


def _one_phrase(words):
    """Drop unclear marks that follow after a wide gap, and a piece of the label left in front of a colon."""
    for i, w in enumerate(words[:-1]):
        if w.text.endswith((":", "：")) and i < 2 and len(fold(w.text)) <= 3:
            return _one_phrase(words[i + 1:])
    for i in range(1, len(words)):
        a, b = words[i - 1].box, words[i].box
        if a and b and b[0] - a[2] > 2.5 * (a[3] - a[1]) and max(w.conf or 0 for w in words[i:]) < 0.7:
            return words[:i]
    return words


def _box(words):
    boxes = [w.box for w in words if w.box]
    if not boxes:
        return None
    ls, ts, rs, bs = zip(*boxes)
    return min(ls), min(ts), max(rs), max(bs)


def _conf(words):
    confs = [w.conf for w in words if w.conf is not None and fold(w.text)]
    if not confs:
        return None
    # One badly read word makes the whole field wrong, so the weakest word counts for half.
    return round((sum(confs) / len(confs) + min(confs)) / 2, 3)


def _same_text(key, text):
    return 0, fold(to_latin(text))


def extract(page: Page, meaning=_same_text, parts=None) -> dict[str, Raw]:
    """`meaning(key, text)` gives how complete a reading is and what it amounts to.

    Readings that amount to the same agree. A complete one is preferred, but not trusted, over others.
    `parts(key, text)` cuts a date or an address into parts that are then voted on one by one.
    """
    out = _extract(page)
    if page.others:
        out = _vote([out] + [_extract(p) for p in page.others], meaning, parts)
    if page.heading and "issuing_office" not in out:
        found = _extract(page.heading)
        out.update({k: found[k] for k in ("issuing_office",) if k in found})
    return out


def _vote(readings, meaning, parts=None):
    out = {}
    for key in dict.fromkeys(k for r in readings for k in r):
        said = {}
        for r in readings:
            if key in r:
                said.setdefault(meaning(key, r[key].text), []).append(r[key])
        texts = [fold(r[key].text) for r in readings if key in r]

        def alike(group):
            """How close a reading is to all of them: a mistake made once is far from the rest."""
            return int(max(sum(fuzz.ratio(fold(r.text), t) for t in texts) for r in group) + 0.5)
        # The most complete, then most votes, then the most like the others, then the most certain.
        weight = lambda r: round((r.conf or 0) * r.label_score, 6)  # noqa: E731
        _, group = max(said.items(), key=lambda s: (s[0][0], len(s[1]), alike(s[1]), max(map(weight, s[1]))))
        best, agrees = max(group, key=weight), len(group) > 1
        if key.removesuffix("_en") in _NUMERIC:
            # A wrong digit looks as good as a right one: two readings are too few if a careful one differs.
            agrees = agrees and (len(group) > 2 or all(r[key] in group for r in readings[1:] if key in r))
        if key.removesuffix("_en") in _NAMES:
            # Readings lose words far more often than they invent them.
            longer = [r[key] for r in readings if key in r and (r[key].conf or 0) > 0.6
                      and r[key].text.startswith(best.text + " ")
                      and (key.endswith("_en") or not re.search(r"[A-Za-z]", r[key].text))]
            if longer:
                best, agrees = max(longer, key=lambda r: len(r.text)), False
        if parts and not agrees:
            best = _by_parts(best, [r[key] for r in readings if key in r], lambda text: parts(key, text))
        out[key] = replace(best, agrees=agrees,
                           cut=any(r[key].cut for r in readings if key in r))
    return out


def _by_parts(best, raws, parts):
    """Join the best reading of each part: the one most readings give, or the one most like the others.

    The result is no reading that was made as a whole, so it still counts as one that others differ from.
    """
    cut = [p for p in (parts(r.text) for r in raws) if p]
    if len(cut) < 2:
        return best
    chosen = []
    for said in zip(*cut):
        said = [s for s in said if s]
        if not said:
            return best
        chosen.append(max(said, key=lambda s: (said.count(s), sum(fuzz.ratio(fold(s), fold(t)) for t in said))))
    return replace(best, text=" ".join(chosen))


def _extract(page: Page) -> dict[str, Raw]:
    lines = _split_colons(page.lines)
    anchors = _anchors(lines)
    out, context = {}, None
    for i, a in enumerate(anchors):
        nxt = anchors[i + 1] if i + 1 < len(anchors) else None
        base = a.key.removesuffix("_en")
        skip = False
        if base == "full_name":
            before = anchors[i - 1] if i and anchors[i - 1].line == a.line else None
            loose = "" if before else "".join(fold(w.text) for w in _touching(lines[a.line], a.start))
            # "????? नाम थर" is somebody's name, but not knowably the holder's.
            skip = context == "officer" or len(loose) >= 2
        elif base == "certificate_number":
            skip = context == "relative"
        if a.key in _RELATIVES:
            context = "relative"
        elif a.key in _OFFICER:
            context = "officer"
        elif a.key not in _KEEPS_CONTEXT and not skip:
            context = None
        if skip or a.key.startswith("_") or a.key in out:
            continue
        words, cut = _value(lines, a, nxt), False
        if base in _ONE_PHRASE:
            every, words = words, _one_phrase(words)
            cut = bool(re.search(r"[\u0904-\u0939]", " ".join(w.text for w in every[every.index(words[-1]) + 1:]))) if words else False
        text = _clean(words)
        if text:
            out[a.key] = Raw(text, _conf(words), a.score, _box(words), min(
                (w.conf for w in words if w.conf is not None and re.search(r"\d", w.text)), default=None), cut)
    if "certificate_number" not in out:
        found = _loose_number(lines, anchors)
        if found:
            out["certificate_number"] = found
    return out


def _loose_number(lines, anchors):
    """Old forms print the number's label in red, away from the number, which stands alone above the name."""
    name = next((a.line for a in anchors if a.key == "full_name"), None)
    if not name:
        return None
    for line in lines[:name]:
        for w in line:
            if re.fullmatch(r"\d{5,8}(?:/\d{0,4})?", repair(w.text.strip("।|.,:-"))[0]):
                return Raw(_clean([w]), w.conf, 0.75, w.box, w.conf)  # the low label score gets it reviewed
    return None
