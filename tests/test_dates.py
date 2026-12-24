from datetime import date

import pytest

from nagarikta.bs import BSDate, from_ad, parse_ad, parse_bs
from nagarikta.digits import to_latin


def test_digits():
    assert to_latin("२७-०१-७५-०४५२१") == "27-01-75-04521"


@pytest.mark.parametrize("bs, ad", [
    ((2000, 1, 1), date(1943, 4, 14)),
    ((2055, 4, 12), date(1998, 7, 28)),
    ((2072, 1, 12), date(2015, 4, 25)),   # Gorkha earthquake
    ((2072, 6, 3), date(2015, 9, 20)),    # Constitution promulgated
    ((2082, 1, 1), date(2025, 4, 14)),
])
def test_known_dates(bs, ad):
    assert BSDate(*bs).to_ad() == ad
    assert from_ad(ad) == BSDate(*bs)


@pytest.mark.parametrize("bad", [(2055, 13, 1), (2055, 1, 32), (2055, 0, 1), (1800, 1, 1), (2055, 8, 30)])
def test_impossible_dates_raise(bad):
    with pytest.raises(ValueError):
        BSDate(*bad)


@pytest.mark.parametrize("text", [
    "साल २०५५ महिना ०४ गते १२", "२०५५/०४/१२", "2055-4-12", "२०५५ साल साउन १२ गते",
    "साल: २०५५ महिना: श्रावण गते: १२", "वि.सं. २०५५।०४।१२",
])
def test_parse_bs(text):
    assert parse_bs(text) == (2055, 4, 12)


def test_parse_ad():
    assert parse_ad("Year: 1998 Month: JUL Day: 28") == (1998, 7, 28)
    assert parse_ad("1998-07-28") == (1998, 7, 28)
    assert parse_ad("28 July 1998") == (1998, 7, 28)


def test_unreadable():
    assert parse_bs("साल महिना गते") is None


def test_repair_only_touches_numbers():
    from nagarikta.digits import repair
    assert repair("२ट-०३-५०-०४६८४") == ("28-03-50-04684", True)
    assert repair("साल २०५१ महिना ११ गते रट") == ("साल 2051 महिना 11 गते 28", True)
    assert repair("२०५५") == ("2055", False)
