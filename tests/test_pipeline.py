import json
from datetime import date

import pytest

from nagarikta.extract import page_from_text
from nagarikta.mask import mask_result
from nagarikta.pipeline import process_pages, process_text

TODAY = date(2026, 12, 24)


def run(front, back=""):
    return process_text(front, back, today=TODAY)


def status(r, check):
    return {c["id"]: c["status"] for c in r["checks"]}.get(check)


def test_sample(front):
    r = run(front)
    f = r["fields"]
    assert f["certificate_number"]["value"] == "27-01-75-04521"
    assert f["sex"]["value"] == "Female"
    assert f["date_of_birth"]["value"] == {"bs": "2055-04-12", "ad": "1998-07-28"}
    assert f["issue_date"]["value"]["bs"] == "2075-06-18"
    a = f["permanent_address"]["value"]
    assert (a["district"]["en"], a["municipality"]["en"], a["ward"]) == ("Lalitpur", "Godawari Municipality", 3)
    assert f["birth_place"]["value"]["ward"] == 5
    assert f["issuing_office"]["value"]["en"] == "Lalitpur"
    assert not r["needs_review"], r["checks"]


def test_both_sides_agree(front, back):
    r = run(front, back)
    assert status(r, "sides_date_of_birth") == "ok"
    assert status(r, "sides_certificate_number") == "ok"
    assert r["fields"]["full_name"]["latin"] == "SITA KUMARI SHRESTHA"
    assert not r["needs_review"]


def test_back_only(back):
    r = run("", back)
    assert r["fields"]["full_name"]["value"] == "SITA KUMARI SHRESTHA"
    assert r["fields"]["date_of_birth"]["value"] == {"bs": "2055-04-12", "ad": "1998-07-28"}
    assert r["needs_review"]  # parents and issue details are only on the front


def test_sides_disagree(front, back):
    r = run(front, back.replace("Day: 28", "Day: 27"))
    assert status(r, "sides_date_of_birth") == "fail"
    assert r["fields"]["date_of_birth"]["review"]


@pytest.mark.parametrize("old, new, check, expected", [
    ("कार्यालय, ललितपुर", "कार्यालय, कास्की", "office_district", "warn"),
    ("गते १२", "गते ३३", "date_of_birth_valid", "fail"),
    ("महिना ०४", "महिना १३", "date_of_birth_valid", "fail"),
    ("साल २०५५", "साल २०६५", "age_at_issue", "fail"),
    ("साल २०५५", "साल २०८०", "age_at_issue", "fail"),
    ("२०७५/०६/१८", "२०९०/०६/१८", "issue_date_valid", "fail"),
    ("२७-०१-७५-०४५२१", "१२३४", "certificate_number_format", "warn"),
    ("२७-०१-७५-०४५२१", "२७-०१-७१-०४५२१", "certificate_number_year", "warn"),
    ("गोदावरी नगरपालिका", "पोखरा महानगरपालिका", "permanent_address_municipality", "warn"),
    ("गोदावरी नगरपालिका", "लुभु गा.वि.स.", "permanent_address_municipality", "ok"),  # a village until 2073 BS
    ("गोदावरी नगरपालिका", "लुमु गा.वि.स.", "permanent_address_municipality", "warn"),
    ("गोदावरी नगरपालिका", "कखगघ गा.वि.स.", "permanent_address_municipality", "warn"),
    ("जिल्ला ललितपुर, गोदावरी नगरपालिका", "जिल्ला नवलपरासी, सुनवल गा.वि.स.", "permanent_address_district", "warn"),
    ("जिल्ला ललितपुर, गोदावरी", "जिल्ला क्षत्रझ, गोदावरी", "permanent_address_district", "fail"),
    ("सीता कुमारी", "सीता १२ कुमारी", "full_name_text", "warn"),
])
def test_checks(front, old, new, check, expected):
    assert old in front
    r = run(front.replace(old, new))
    assert status(r, check) == expected
    assert r["needs_review"] == (expected not in ("info", "ok"))


def test_turning_sixteen_uses_the_day_not_the_year(front):
    r = run(front.replace("साल २०५५ महिना ०४ गते १२", "साल २०५९ महिना ०६ गते १९"))
    assert status(r, "age_at_issue") == "fail"  # one day short
    r = run(front.replace("साल २०५५ महिना ०४ गते १२", "साल २०५९ महिना ०६ गते १८"))
    assert status(r, "age_at_issue") == "ok"


def test_missing_field(front):
    r = run(front.replace("आमाको नाम थर: गीता श्रेष्ठ\n", ""))
    assert r["fields"]["mother_name"]["value"] is None
    assert r["fields"]["mother_name"]["review"]
    assert r["needs_review"]


@pytest.mark.parametrize("junk", ["", "\n\n", "hello", "नाम थर:", "::::", "जन्म मिति: साल", "०" * 5000])
def test_junk_never_crashes(junk):
    assert run(junk)["needs_review"]


@pytest.mark.parametrize("level, hidden, kept", [
    ("ids", ["04521", "०४५२१", "2055", "२०५५", "1998", "27-01"], ["सीता"]),
    ("full", ["04521", "०४५२१", "2055", "२०५५", "1998", "सीता", "SITA", "राम", "गीता", "गोदावरी", "Godawari"], ["Lalitpur"]),
])
def test_mask_leaks_nothing(front, back, level, hidden, kept):
    # A failing check must not repeat the value either.
    r = run(front.replace("गते १२", "गते ३३"), back)
    out = json.dumps(mask_result(r, level), ensure_ascii=False)
    for h in hidden:
        assert h not in out, h
    for k in kept:
        assert k in out
    assert "सीता" in json.dumps(r, ensure_ascii=False)  # original untouched


def test_mask_unknown_level(front):
    with pytest.raises(ValueError):
        mask_result(run(front), "some")


def test_guessed_digits_are_flagged(front):
    r = run(front.replace("वडा नं. ३", "वडा नं. ट"))
    assert r["fields"]["permanent_address"]["value"]["ward"] == 8
    assert r["fields"]["permanent_address"]["review"]


def test_two_readings_must_agree(front):
    from nagarikta.extract import page_from_text
    from nagarikta.pipeline import process_pages
    page = page_from_text(front)
    page.others = [page_from_text(front.replace("वडा नं. ३", "वडा नं. ९"))]
    r = process_pages(page, today=TODAY)
    assert r["fields"]["permanent_address"]["review"]
    assert not r["fields"]["birth_place"]["review"]


def test_a_failed_check_says_what_is_wrong(front):
    r = run(front.replace("कार्यालय, ललितपुर", "कार्यालय, कास्की").replace("साल २०५५", "साल २०६५"))
    assert any("different districts" in m for m in r["fields"]["issuing_office"]["reasons"])
    assert any("under 16" in m for m in r["fields"]["date_of_birth"]["reasons"])


def test_a_surname_is_not_the_sex_label():
    f = process_text("नाम थर : हरि खालिङ्ग लिङ्ग : पुरुष", today=TODAY)["fields"]
    assert f["full_name"]["value"] == "हरि खालिङ्ग"
    assert f["sex"]["value"] == "Male"


def test_kind_stands_before_the_name_on_its_own_line():
    v = process_text("जन्मस्थान : जिल्ला : ललितपुर\nम.न.पा. : ललितपुर | aT नं. १४", today=TODAY)["fields"]["birth_place"]["value"]
    assert (v["municipality"]["en"], v["ward"]) == ("Lalitpur Metropolitan City", 14)


@pytest.mark.parametrize("text, number", [
    ("११-०१-०६५-०१२३४", "11-01-065-01234"),
    ("११-०१ ०६५-०१२३४", "11-01-065-01234"),
    ("११-०१-०६५-०१२३४ । नेपाल", "11-01-065-01234"),
    ("११-०१-०६५-०१२३४ ५", "11-01-065-012345"),  # perhaps a sixth digit: kept, and flagged
])
def test_number_forms(text, number):
    f = process_text(f"ना.प्र.नं. : {text}", today=TODAY)["fields"]["certificate_number"]
    assert f["value"] == number
    assert f["review"] == (len(number) != 15)


def test_a_shorter_name_never_wins_quietly():
    page = page_from_text("नाम थर : सीता श्रेष्ठ")
    page.others = [page_from_text("नाम थर : सीता"), page_from_text("नाम थर : सीता")]
    for p in [page, *page.others]:
        for w in (w for line in p.lines for w in line):
            w.conf = 0.95
    f = process_pages(page, None, TODAY)["fields"]["full_name"]
    assert f["value"] == "सीता श्रेष्ठ" and f["review"]


def test_likely_misread_surname_is_flagged():
    assert process_text("नाम थर : सीता गुरुड", today=TODAY)["fields"]["full_name"]["review"]
