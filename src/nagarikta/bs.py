"""Bikram Sambat dates.

BS month lengths follow no formula; they are published year by year. The table in
data/bs_months.csv covers 1975-2100 BS. Years still in the future are projections.
"""

import csv
import re
from dataclasses import dataclass
from datetime import date, timedelta
from importlib.resources import files

from rapidfuzz import fuzz, process

from .digits import to_latin
from .text import fold

_EPOCH = date(1918, 4, 13)  # 1 Baisakh 1975 BS


def _load():
    raw = files(__package__).joinpath("data/bs_months.csv").read_text(encoding="utf-8")
    rows = list(csv.reader(raw.splitlines()))[1:]
    return {int(r[0]): tuple(int(x) for x in r[1:13]) for r in rows}


MONTHS = _load()
FIRST_YEAR, LAST_YEAR = min(MONTHS), max(MONTHS)

_BS_MONTHS = {
    1: ["बैशाख", "वैशाख"], 2: ["जेठ", "ज्येष्ठ"], 3: ["असार", "आषाढ"], 4: ["साउन", "श्रावण"],
    5: ["भदौ", "भाद्र"], 6: ["असोज", "आश्विन"], 7: ["कात्तिक", "कार्तिक"], 8: ["मंसिर", "मार्ग"],
    9: ["पुस", "पौष"], 10: ["माघ"], 11: ["फागुन", "फाल्गुण"], 12: ["चैत", "चैत्र"],
}
_BS_MONTH_FOLDED = {fold(n): m for m, names in _BS_MONTHS.items() for n in names}
_AD_MONTHS = {m: i for i, m in enumerate(
    "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}


@dataclass(frozen=True, order=True)
class BSDate:
    year: int
    month: int
    day: int

    def __post_init__(self):
        if self.year not in MONTHS:
            raise ValueError(f"BS year must be between {FIRST_YEAR} and {LAST_YEAR}")
        if not 1 <= self.month <= 12:
            raise ValueError("BS month must be between 1 and 12")
        if not 1 <= self.day <= MONTHS[self.year][self.month - 1]:
            raise ValueError("That BS month does not have this day")

    def __str__(self):
        return f"{self.year:04d}-{self.month:02d}-{self.day:02d}"

    def to_ad(self) -> date:
        days = sum(sum(MONTHS[y]) for y in range(FIRST_YEAR, self.year))
        days += sum(MONTHS[self.year][: self.month - 1]) + self.day - 1
        return _EPOCH + timedelta(days=days)


def from_ad(d: date) -> BSDate:
    left = (d - _EPOCH).days
    if left < 0:
        raise ValueError("Date is before the calendar table starts")
    for y in range(FIRST_YEAR, LAST_YEAR + 1):
        for m, length in enumerate(MONTHS[y], 1):
            if left < length:
                return BSDate(y, m, left + 1)
            left -= length
    raise ValueError("Date is after the calendar table ends")


def _numbers(text):
    return [int(n) for n in re.findall(r"(?<!\d)\d{1,4}(?!\d)", to_latin(text))]


def parse_bs(text: str) -> tuple[int, int, int] | None:
    """Read year, month, day as written. The result may be an impossible date."""
    nums = _numbers(text)
    year = next((i for i, n in enumerate(nums) if n >= 1000), None)
    if year is None:
        return None
    rest = nums[year + 1:]
    if len(rest) >= 2:
        return nums[year], rest[0], rest[1]
    if len(rest) == 1:
        for word in re.findall(r"[\u0900-\u0963\u0970-\u097f]+", text):
            hit = process.extractOne(fold(word), _BS_MONTH_FOLDED.keys(), scorer=fuzz.ratio, score_cutoff=80)
            if hit:
                return nums[year], _BS_MONTH_FOLDED[hit[0]], rest[0]
    return None


def parse_ad(text: str) -> tuple[int, int, int] | None:
    nums = _numbers(text)
    year = next((n for n in nums if n >= 1000), None)
    if year is None:
        return None
    rest = [n for n in nums if n < 1000]
    for word in re.findall(r"[A-Za-z]{3,}", text):
        month = _AD_MONTHS.get(word[:3].upper())
        # "Month" itself starts with MON, which is not a month, so it is skipped naturally.
        if month and rest:
            return year, month, rest[0]
    if len(rest) >= 2:
        return year, rest[0], rest[1]
    return None
