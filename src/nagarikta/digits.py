"""Nepali digits."""

import re

_TO_LATIN = str.maketrans("०१२३४५६७८९", "0123456789")


def to_latin(s: str) -> str:
    return s.translate(_TO_LATIN)


def to_devanagari(s: str) -> str:
    return s.translate({ord(a): b for a, b in zip("0123456789", "०१२३४५६७८९")})


# Letters that OCR returns for Nepali and Latin digits.
_LOOKALIKE = {"ट": "8", "र": "2", "O": "0", "o": "0", "l": "1", "I": "1", "|": "1"}
_TOKEN = re.compile(r"[0-9" + "".join(map(re.escape, _LOOKALIKE)) + r"]+")


def repair(s: str) -> tuple[str, bool]:
    """Latin digits, with look-alike letters inside numbers replaced. Also says whether any were.

    Only for text that should be a number: a lone र is an ordinary word elsewhere.
    """
    out = re.sub(
        r"[^\s/\-–—.,:।]+",
        lambda m: "".join(_LOOKALIKE.get(c, c) for c in m.group()) if _TOKEN.fullmatch(m.group()) else m.group(),
        to_latin(s))
    return out, out != to_latin(s)
