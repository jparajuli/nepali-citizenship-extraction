"""One key for a place name in Nepali or English letters, to compare names across the two scripts."""

import re

_CONSONANTS = dict(zip(
    "कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह",
    "k kh g gh ng ch ch j jh n t th d dh n t th d dh n p f v v m y r l v s s s h".split()))
_VOWELS = {"अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
           "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
           "ं": "n", "ँ": "n", "ः": "", "्": "", "़": ""}
# Spellings that English lists use for one Nepali sound.
_ENGLISH = [("chh", "ch"), ("sh", "s"), ("ph", "f"), ("bh", "v"), ("b", "v"), ("wo(?=[rt])", "v"), ("w", "v"), ("x", "ks"),
            ("z", "j"), ("ee", "i"), ("oo", "u"), ("ou", "au"), ("m(?=[vpf])", "n")]


def sound(name: str) -> str:
    """The same key for "मातातीर्थ" and "Matatirtha". The letter a is left out: Nepali often does not write it."""
    out = "".join(_CONSONANTS.get(c) or _VOWELS.get(c, c) for c in name).lower()
    out = re.sub(r"[^a-z]", "", out)
    for spelling, one in _ENGLISH:
        out = re.sub(spelling, one, out)
    out = re.sub(r"(?<=.)a", "", out).replace("y", "i")
    return re.sub(r"(.)\1+", r"\1", out)
