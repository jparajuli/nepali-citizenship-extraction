"""Raw text -> normalised fields -> checks -> result."""

import re
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from rapidfuzz import fuzz

from .bs import BSDate, from_ad, parse_ad, parse_bs
from .digits import repair, to_devanagari, to_latin
from .extract import Page, Raw, extract, page_from_text
from .gazetteer import BY_NAME, expand_kind, match_district, match_former, match_municipality
from .text import fold

REVIEW_BELOW = 0.80
DIGITS_BELOW = 0.90  # nothing else catches a wrong but plausible digit
MIN_AGE = 16   # citizenship by descent is issued from 16
MAX_AGE = 120

FIELDS = {
    "certificate_number": "Certificate number",
    "full_name": "Full name",
    "sex": "Sex",
    "birth_place": "Place of birth",
    "permanent_address": "Permanent address",
    "date_of_birth": "Date of birth",
    "father_name": "Father's name",
    "mother_name": "Mother's name",
    "issuing_office": "Issuing office",
    "issue_date": "Issue date",
}
_SEX = {"महिला": "Female", "स्त्री": "Female", "पुरुष": "Male", "पुरूष": "Male", "अन्य": "Other",
        "female": "Female", "male": "Male", "other": "Other"}
_NEPAL = timezone(timedelta(hours=5, minutes=45))


def process_text(front: str = "", back: str = "", today: date | None = None) -> dict:
    return process_pages(page_from_text(front), page_from_text(back), today)


def process_pages(front: Page | None, back: Page | None = None, today: date | None = None) -> dict:
    today = today or datetime.now(_NEPAL).date()
    raws: dict[str, tuple[Raw, str]] = {}
    for side, page in (("front", front), ("back", back)):
        for key, raw in extract(page, _meaning, _parts).items() if page else ():
            raws.setdefault(key, (raw, side))
    _family_name(raws)
    checks = _Checks()
    fields = {key: _field(key, raws, checks, today) for key in FIELDS}
    _cross_checks(fields, raws, checks, today)

    for key, f in fields.items():
        if f["value"] is None and not f["text"]:
            f["reasons"].append("Not found. Many certificates print it on the back"
                                if key == "issue_date" and not back else "Not found")
        else:
            raw = (raws.get(key) or raws.get(key + "_en"))[0]
            if raw.agrees is False:
                f["reasons"].append("Readings of the photo differ")
            elif raw.cut and key != "certificate_number":
                f["reasons"].append("Part of the line could not be read")
            elif f["confidence"] < REVIEW_BELOW:
                f["reasons"].append("Low confidence")
            elif raw.digit_conf is not None and raw.digit_conf < DIGITS_BELOW:
                f["reasons"].append("Digits not clear enough")
        f["reasons"] += [c["message"] for c in checks.items if key in c["fields"] and c["status"] in ("warn", "fail")]
        f["review"] = bool(f["reasons"])
    return {
        "fields": fields,
        "checks": checks.items,
        "needs_review": any(f["review"] for f in fields.values()),
        "masked": None,
    }


class _Checks:
    """Messages never repeat a value, so a masked result can keep them.

    A message is one text, or a pair: what it says when the check passes, and when it does not.
    """

    def __init__(self):
        self.items = []

    def add(self, id, ok, message, *fields, bad="fail"):
        status = "ok" if ok else bad
        if isinstance(message, tuple):
            message = message[0 if ok else 1]
        self.items.append({"id": id, "status": status, "message": message, "fields": list(fields)})


def _field(key, raws, checks, today):
    raw, side = raws.get(key) or raws.get(key + "_en") or (None, None)
    english = key not in raws
    out = {"label": FIELDS[key], "text": raw.text if raw else None, "value": None, "confidence": 0.0,
           "review": False, "reasons": [], "side": side, "box": raw.box if raw else None}
    if not raw:
        return out
    match = 1.0
    numeric = raw.text
    if key in ("birth_place", "permanent_address"):
        tail = _WARD_TAIL.search(raw.text)
        numeric = tail.group(1) if tail else ""
    elif key not in ("certificate_number", "date_of_birth", "issue_date"):
        numeric = ""
    if repair(numeric)[1]:
        checks.add(f"{key}_digits", False, "Some digits were unclear and were guessed from their shape", key, bad="warn")
    if key == "certificate_number":
        out["value"] = _number(raw.text)
        if out["value"]:
            _number_format(out["value"], checks)
        else:
            checks.add("certificate_number_format", False, "No number could be read", key)
    elif key == "sex":
        out["value"] = _sex(raw.text)
        checks.add("sex_known", out["value"] is not None, ("Sex is Female, Male or Other", "Sex could not be recognised"), key)
    elif key in ("birth_place", "permanent_address"):
        out["value"], match = _address(raw.text, key, checks)
    elif key in ("date_of_birth", "issue_date"):
        out["value"] = _date(raw.text, key, english, checks, today)
    elif key == "issuing_office":
        m = _find_district(raw.text)
        out["value"], match = ({"en": m.en, "ne": m.ne}, m.score) if m else (None, 0.0)
        checks.add("issuing_office_known", m is not None, ("Issuing office names a known district", "Issuing office does not name a known district"), key)
    else:
        out["value"] = " ".join(re.sub(r"[,!]", " ", raw.text).split())  # these are specks
        letters = re.sub(r"[\s.\-]", "", out["value"])
        ok = bool(re.fullmatch(r"[A-Za-z']+" if english else r"[\u0900-\u0963\u200c\u200d]+", letters)) and len(letters) > 1
        checks.add(f"{key}_text", ok, ("Name contains only letters", "Name contains something other than letters"), key, bad="warn")
        if not english and re.search(_STARTS_JNY, raw.text):
            checks.add(f"{key}_first_letter", False, "A name beginning with ज्ञ may have been read as ज", key, bad="warn")
        if re.search(_ENDS_NG, raw.text):
            checks.add(f"{key}_spelling", False, "A surname ending in ङ may have been read as ड", key, bad="warn")
    if key == "full_name" and not english and "full_name_en" in raws:
        out["latin"] = raws["full_name_en"][0].text
    if out["value"] is None:
        match = 0.0
    out["confidence"] = round((1.0 if raw.conf is None else raw.conf) * raw.label_score * match, 3)
    return out


_ENDS_NG = r"(?:गुरु|तामा|खालि)ड(?![\u0900-\u097f])"
_STARTS_JNY = r"(?<![\u0900-\u097f])जान(?:[ेुी]|(?![\u0900-\u097f]))"  # ज्ञानेन्द्र, ज्ञानु, ज्ञानी, ज्ञान
_USUAL_NUMBER = re.compile(r"\d{2}-\d{2}-\d{2,3}-\d{5}")


# The words between the numbers of a date may be misread themselves.
_OLD_DATE = re.compile(r"^[^\u0900-\u097f\w]*(\S*?\d\S*?)\s*[सपञ]ा[लत][^\u0900-\u097f\w]*(.*?)[^\u0900-\u097f\w]*[मस][हि]ि?ह?[नच]ा[^\u0900-\u097f\w]*(.*?)$")


def _parts(key, text):
    """The parts of a date written "२०३५ साल ०३ महिना ०७ गते", or of an address on an old form.

    A part that cannot be right is None. Returns None if the text is neither.
    """
    if key == "date_of_birth":
        m = _OLD_DATE.search(to_latin(text))
        if not m:
            return None
        found = []
        for part, size, low, high in zip(m.groups(), (4, 2, 2), (1970, 1, 1), (2100, 12, 32)):
            number = re.match(rf"\d{{{size}}}(?!\d)", repair(re.split(r"\s*(?:ग?त)", part)[0])[0])
            good = number and low <= int(number.group()) <= high
            found.append(to_devanagari(number.group()) + (" साल" if size == 4 else "") if good else None)
        return [found[0], found[1] and found[1] + " महिना", found[2] and found[2] + " गते"]
    if key in ("birth_place", "permanent_address"):
        kinds = _OLD_KINDS.search(text)
        rest = text[kinds.end():] if kinds else ""
        value = _address(text, key, _Checks())[0]
        ward = _WARD.search(to_latin(rest))
        name = re.sub(r"[^\u0900-\u0963\u0970-\u097f\s]", " ", re.split(r"(?<!\S)[वघबड][डट]ा", rest)[0]).split()
        return ["जिल्ला : " + value["district"]["ne"] if value else None,
                "गा.वि.स./उ.म.न.पा. " + " ".join(name) if name else None,
                "वडा " + to_devanagari(ward.group(1)) if ward else None]
    return None


def _family_name(raws):
    """Where the readings of a surname differ, prefer the spelling that two relatives share.

    The field is still flagged: this only makes the suggestion a better one.
    """
    last = {k: raws[k][0].text.split()[-1] for k in _NAME_KEYS if k in raws}
    for key, word in last.items():
        raw, side = raws[key]
        others = [w for k, w in last.items() if k != key]
        if (raw.agrees is False and len(others) == 2 and fold(others[0]) == fold(others[1]) != fold(word)
                and fuzz.ratio(fold(word), fold(others[0])) >= 70):
            raws[key] = replace(raw, text=raw.text[: -len(word)] + others[0]), side


_NAME_KEYS = ("full_name", "father_name", "mother_name")


def _meaning(key, text):
    """How complete a reading is and what it amounts to, for comparing readings of one photo."""
    base = key.removesuffix("_en")
    value, complete = None, 1
    if base in ("birth_place", "permanent_address"):
        value = _address(text, base, _Checks())[0]
        if value:
            unit = value["municipality"] or {}
            value = value["district"]["en"], unit.get("en") or unit.get("ne"), value["ward"]
            complete = 1 + bool(unit.get("en")) + (value[2] is not None)
    elif base == "certificate_number":
        value = _number(text)
        complete = int(bool(_USUAL_NUMBER.fullmatch(value or "")))
    elif base in ("date_of_birth", "issue_date"):
        value = parse_ad(text) if key != base else parse_bs(repair(text)[0])
    elif base == "sex":
        value = _sex(text)
    # Latin letters in a Nepali detail come from reading marks as English.
    junk = key == base and base != "certificate_number" and bool(re.search(r"[A-Za-z]", text))
    if not value:
        return -junk, fold(to_latin(re.sub(r"[,.!]", " ", text) if base in _NAME_KEYS else text)).strip()
    return complete - junk, str(value)


def _number(text):
    text = repair(text)[0]
    whole = re.match(r"[\s!:|।]*(\d{2}\s*-\s*\d{2}\s*-\s*\d{2,3}\s*-\s*\d{5})(?=\s+[^\d\s]|\s*$)", text)
    if whole:
        text = whole.group(1)  # stray marks after a complete number
    if not re.search(r"\d", text):
        return None
    # Anything unreadable stays in, so the format check sees it.
    n = re.sub(r"[–—/.]", "-", re.sub(r"\s+", "", text))
    n = re.sub(r"-+", "-", n).strip("-!:|।")[:40]
    return _dashes(n) or n


def _dashes(n):
    """Put back a dash that was not read, if the others stand where they should."""
    digits = n.replace("-", "")
    if "-" not in n or not re.fullmatch(r"\d{11,12}", digits):
        return None
    year = len(digits) - 9
    whole = "-".join((digits[:2], digits[2:4], digits[4:4 + year], digits[4 + year:]))
    marks = lambda s: {len(s[:i].replace("-", "")) for i, c in enumerate(s) if c == "-"}  # noqa: E731
    return whole if marks(n) <= marks(whole) else None


def _number_format(n, checks):
    checks.add("certificate_number_format", bool(_USUAL_NUMBER.fullmatch(n)),
               ("Number has a usual form, such as DD-DD-YY-NNNNN", "Number does not have a usual form, such as DD-DD-YY-NNNNN (older certificates may differ)"), "certificate_number", bad="warn")


def _sex(text):
    for word in re.split(r"[\s/,]+", text):
        for name, value in _SEX.items():
            if fold(word) == fold(name):
                return value
    best = max(((fuzz.ratio(fold(text), fold(n)), v) for n, v in _SEX.items() if not n.isascii()), default=(0, None))
    return best[1] if best[0] >= 75 else None


def _find_district(text):
    """The best district named anywhere in a short text."""
    words = [w for w in re.split(r"[\s,:/().]+", text) if w]
    best = None
    for n in (2, 1):
        for i in range(len(words) - n + 1):
            m = match_district(" ".join(words[i:i + n]))
            if m and (best is None or m.score > best.score):
                best = m
    return best


_WARD_TAIL = re.compile(r"(?:(?:[वघबड]डा|वार्ड|Ward)\s*(?:नं|नँ|न|No)?|(?<!\S)(?:नं|नँ)(?![\u0900-\u097f]))[\s.:,।\-]*(\S+)\s*$", re.I)
_WARD = re.compile(r"(?:(?:[वघबड]डा|वार्ड|Ward)\s*(?:नं|नँ|न|No)?|(?<!\S)(?:नं|नँ)(?![\u0900-\u097f]))[\s.:,।\-]*(\d{1,2})(?!\d)", re.I)
_VDC = re.compile(r"गा\s*\.?\s*वि\s*\.?\s*स(?![\u0900-\u097f])\.?|गाउँ\s*विकास\s*समिति|(?<![A-Za-z])V\.?\s*D\.?\s*C(?![A-Za-z])\.?", re.I)
# Forms from before 2073 BS print both choices: "गा.वि.स./उ.म.न.पा."
_OLD_KINDS = re.compile(r"(?<!\S)\S{0,3}[\s.]*वि[सव\s./,;:?'\-]{0,9}उ[मनेि्\s.,:;?'\-]{0,10}[पम]ा[\s.:,'\"]*")
_KIND_LINE = re.compile(r"(?<![\u0900-\u097f])(?:उ\s*\.?\s*)?(?:म\s*\.?\s*)?(?:न|गा)\s*\.?\s*पा(?![\u0900-\u097f])[\s.:]*")
_FORM_KINDS = re.compile(r"(?:[\u0900-\u097f]{1,3}\s*\.\s*){1,4}(?:\s*/\s*(?:[\u0900-\u097f]{1,3}\s*\.\s*){1,4})*:")


def _address(text, key, checks):
    latin = to_latin(text)
    tail = _WARD_TAIL.search(latin)
    if tail:
        latin = latin[: tail.start(1)] + repair(tail.group(1))[0]
    ward = _WARD.search(latin)
    ward_no = int(ward.group(1)) if ward else None
    head = latin[: ward.start()] if ward else latin

    district, rest = None, head
    m = re.search(r"(?:जिल्ला|District)[\s:.,;'\"\-]*", head, re.I)
    tail = head[m.end():] if m else head
    tokens = [(t.group(), t.end()) for t in re.finditer(r"[^\s,:]+", tail)]
    # Prefer two words ("नवलपरासी पूर्व"); without a district label, only the first words may be one.
    options = []
    for n in (2, 1):
        if len(tokens) >= n:
            hit = match_district(" ".join(t for t, _ in tokens[:n]))
            if hit:
                options.append((hit.score, n, hit))
    if options:
        # "नवलपरासी" alone is ambiguous, so its second word counts even if read less well.
        _, n, district = max(options, key=lambda o: (not o[2].ambiguous, o[0], o[1]))
        rest = tail[tokens[n - 1][1]:]
    elif m and tokens:
        rest = tail[tokens[0][1]:]
    checks.add(f"{key}_district", district is not None and not district.ambiguous,
               "District is ambiguous: it was split in 2074 BS" if district and district.ambiguous
               else ("District is one of the 77 official districts", "District is not one of the 77 official districts"),
               key, bad="warn" if district else "fail")

    # Printed forms list the kinds before the name: "न.पा./गा.पा.: गोदावरी"
    old_form = _OLD_KINDS.search(rest)
    if old_form:
        rest = rest[old_form.end():]
    local = re.sub(r"\s+", " ", _FORM_KINDS.sub(" ", rest)).strip(" ,.:-/।|'\"“”‘’")
    unit = None
    vdc = bool(_VDC.search(local))
    if local and district and not vdc:
        unit = match_municipality(local, district.en)
        kind = None if unit else _KIND_LINE.search(rest)
        if kind:
            # The name stands on its own line after its kind, perhaps with marks of a stamp around it.
            words = rest[kind.end():].split()
            hits = [(match_municipality(" ".join(words[:n]), district.en), n) for n in range(1, min(5, len(words) + 1))]
            unit, n = max((h for h in hits if h[0]), key=lambda h: h[0].score, default=(None, 0))
            if unit:
                local = " ".join(words[:n])
    former = None
    if local and district and (vdc or old_form):
        former = match_former(re.sub(r"\s+", " ", _VDC.sub(" ", local)).strip(" ,.:-/"), district.en)
        if former and unit and unit.score > former.score:
            former = None
        elif former:
            unit = None
    if vdc or (old_form and local and not unit):
        exact = former is not None and former.score == 1
        checks.add(f"{key}_municipality", exact, (
            "Village or town is in the list of units before 2073 BS",
            f"Village or town is close to {former.en} in the list of units before 2073 BS, but not the same" if former
            else "Village or town is not in the list of units before 2073 BS, which is not complete"), key, bad="warn")
    else:
        checks.add(f"{key}_municipality", unit is not None, ("Municipality belongs to the district", "Municipality is not in the current list for this district"), key, bad="warn")
    checks.add(f"{key}_ward", ward_no is not None and 1 <= ward_no <= 35, ("Ward number is between 1 and 35", "Ward number is missing or not between 1 and 35"), key, bad="warn")

    value = None
    if district:
        d = BY_NAME.get(district.en)
        value = {
            "district": {"en": district.en, "ne": district.ne},
            "province": {"en": d.province_en, "ne": d.province_ne} if d else None,
            "municipality": {"en": unit.en, "ne": unit.ne} if unit
            else {"en": former.en, "ne": expand_kind(local), "former": True} if former else ({"en": None, "ne": expand_kind(local)} if local else None),
            "ward": ward_no,
        }
    match = (district.score if district else 0) * ((unit or former).score if unit or former else 1)
    return value, match


def _date(text, key, english, checks, today):
    name = FIELDS[key]
    parts = parse_ad(text) if english else parse_bs(repair(text)[0])
    if parts is None:
        checks.add(f"{key}_valid", False, f"{name} could not be read", key)
        return None
    try:
        ad = date(*parts) if english else BSDate(*parts).to_ad()
        bs = from_ad(ad)
    except ValueError:
        checks.add(f"{key}_valid", False, f"{name} does not exist in the calendar", key)
        return None
    checks.add(f"{key}_valid", ad <= today, (f"{name} is a real date and not in the future", f"{name} is in the future"), key)
    return {"bs": str(bs), "ad": ad.isoformat()}


def _bs(f):
    return BSDate(*map(int, f["value"]["bs"].split("-"))) if f["value"] else None


def _cross_checks(fields, raws, checks, today):
    dob, issued = _bs(fields["date_of_birth"]), _bs(fields["issue_date"])
    if dob and issued:
        age = issued.year - dob.year - ((issued.month, issued.day) < (dob.month, dob.day))
        checks.add("age_at_issue", MIN_AGE <= age <= MAX_AGE, (f"Holder was at least {MIN_AGE} when it was issued", f"Holder would have been under {MIN_AGE} or over {MAX_AGE} when it was issued"),
                   "date_of_birth", "issue_date")

    number = fields["certificate_number"]["value"]
    m = re.fullmatch(r"\d{2}-\d{2}-(\d{2,3})-\d{5}", number or "")
    if m and issued:
        checks.add("certificate_number_year", int(m.group(1)) == issued.year % 10 ** len(m.group(1)),
                   ("Year inside the number matches the issue date (copies may differ)", "Year inside the number differs from the issue date (copies may differ)"),
                   "certificate_number", "issue_date", bad="warn")

    office, home = fields["issuing_office"]["value"], fields["permanent_address"]["value"]
    if office and home:
        a, b = office["en"], home["district"]["en"]
        checks.add("office_district", a.startswith(b) or b.startswith(a),
                   ("Issuing office is in the permanent-address district (people move, and copies can be issued elsewhere)", "Issuing office and permanent address are in different districts (people move, and copies can be issued elsewhere)"),
                   "issuing_office", "permanent_address", bad="warn")

    # Two printed sides of the same certificate must say the same thing.
    def both(key, read_en):
        if key in raws and key + "_en" in raws and fields[key]["value"] is not None:
            other = read_en(raws[key + "_en"][0].text)
            checks.add(f"sides_{key}", other == fields[key]["value"], (f"{FIELDS[key]} is the same on both sides", f"{FIELDS[key]} differs between the two sides"), key)

    def ad_value(text):
        return _date(text, "date_of_birth", True, _Checks(), today)

    both("certificate_number", _number)
    both("sex", _sex)
    both("date_of_birth", ad_value)
    for key in ("birth_place", "permanent_address"):
        both(key, lambda text, key=key: _address(text, key, _Checks())[0])


def process_images(front: bytes | None, back: bytes | None = None, engine=None, today: date | None = None):
    """Returns (result, {side: cleaned image})."""
    from .ocr import Tesseract, read_photo

    engine = engine or Tesseract()
    pages, images = {}, {}
    for side, data in (("front", front), ("back", back)):
        if data:
            pages[side], images[side] = read_photo(data, engine)
    result = process_pages(pages.get("front"), pages.get("back"), today)
    result["engine"] = engine.name
    return result, images
