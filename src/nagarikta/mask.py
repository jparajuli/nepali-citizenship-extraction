"""Mask identifiers before a result leaves the KYC team.

ids:  certificate number (last four digits stay) and date of birth.
full: ids, plus every name and everything in an address below the district.
"""

import copy


LEVELS = ("ids", "full")
HIDDEN = "•••"
_IDS = ("certificate_number", "date_of_birth")
_NAMES = ("full_name", "father_name", "mother_name")
_PLACES = ("birth_place", "permanent_address")


def _number(n):
    keep = 4 if sum(c.isdigit() for c in n) >= 8 else 0
    left = sum(c.isdigit() for c in n) - keep
    out = []
    for c in n:
        if c.isdigit() and left > 0:
            c, left = "•", left - 1
        out.append(c)
    return "".join(out)


def mask_result(result: dict, level: str) -> dict:
    if level not in LEVELS:
        raise ValueError(f"Mask level must be one of: {', '.join(LEVELS)}")
    out = copy.deepcopy(result)
    f = out["fields"]
    for key in _IDS + (_NAMES + _PLACES if level == "full" else ()):
        v = f[key]
        if v["text"]:
            v["text"] = HIDDEN
        if v["value"] is None:
            continue
        if key == "certificate_number":
            v["value"] = _number(v["value"])
        elif key == "date_of_birth":
            v["value"] = {"bs": "••••-••-••", "ad": "••••-••-••"}
        elif key in _NAMES:
            v["value"] = HIDDEN
            if "latin" in v:
                v["latin"] = HIDDEN
        else:
            v["value"]["municipality"] = v["value"]["ward"] = HIDDEN
    out["masked"] = level
    return out
