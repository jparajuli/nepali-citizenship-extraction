"""Text folding: remove differences that OCR and everyday spelling get wrong."""

import re
import unicodedata

_SAME = str.maketrans({
    "ी": "ि", "ू": "ु", "ँ": "ं", "ब": "व", "श": "स", "ष": "स", "ॉ": "ा", "़": None,
    "\u200c": None, "\u200d": None,
})


def fold(s: str) -> str:
    s = unicodedata.normalize("NFC", s).translate(_SAME).lower()
    return re.sub(r"[^\w\u0900-\u0963]|_", "", s)
