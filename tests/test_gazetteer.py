import pytest

from nagarikta.gazetteer import DISTRICTS, match_district, match_municipality


def test_complete():
    assert len(DISTRICTS) == 77
    assert sum(len(d.municipalities) for d in DISTRICTS) == 753


def test_every_official_name_matches_itself():
    for d in DISTRICTS:
        assert match_district(d.ne).en == d.en
        assert match_district(d.en).en == d.en


@pytest.mark.parametrize("text, en", [
    ("काठमाण्डौ", "Kathmandu"), ("काठमाडौँ", "Kathmandu"), ("काभ्रे", "Kavrepalanchok"),
    ("ललीतपुर", "Lalitpur"), ("Chitawan", "Chitwan"), ("सिन्धुपाल्चोक", "Sindhupalchok"),
    ("ललितपूर", "Lalitpur"),
])
def test_variants(text, en):
    assert match_district(text).en == en


def test_split_district_is_ambiguous():
    m = match_district("नवलपरासी")
    assert m.ambiguous and m.en == "Nawalparasi"
    assert match_district("रुकुम").ambiguous


@pytest.mark.parametrize("text", ["", "क", "अबकड", "Berlin"])
def test_unknown(text):
    assert match_district(text) is None


@pytest.mark.parametrize("text", ["गोदावरी नगरपालिका", "गोदावरी न.पा.", "गोदावरी", "Godawari Municipality"])
def test_municipality(text):
    assert match_municipality(text, "Lalitpur").en == "Godawari Municipality"


def test_municipality_must_belong_to_district():
    assert match_municipality("पोखरा महानगरपालिका", "Lalitpur") is None


@pytest.mark.parametrize("text, district, en", [
    ("पोखरा म.न.पा.", "Kaski", "Pokhara Metropolitan City"),
    ("धरान उ.म.न.पा.", "Sunsari", "Dharan Sub-Metropolitan City"),
    ("गोदावरी न.पा.", "Lalitpur", "Godawari Municipality"),
    ("कोन्ज्योसोम गा.पा.", "Lalitpur", "Konjyosom Rural Municipality"),
])
def test_abbreviated_kinds_are_exact(text, district, en):
    m = match_municipality(text, district)
    assert m.en == en and m.score == 1
