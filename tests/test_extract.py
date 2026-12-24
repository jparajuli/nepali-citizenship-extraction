from nagarikta.extract import extract, page_from_text


def texts(s):
    return {k: r.text for k, r in extract(page_from_text(s)).items()}


def test_front(front):
    t = texts(front)
    assert t["certificate_number"] == "२७-०१-७५-०४५२१"
    assert t["full_name"] == "सीता कुमारी श्रेष्ठ"
    assert t["sex"] == "महिला"
    assert t["father_name"] == "राम बहादुर श्रेष्ठ"
    assert t["mother_name"] == "गीता श्रेष्ठ"
    assert t["issuing_office"] == "ललितपुर"
    assert t["issue_date"] == "२०७५/०६/१८"
    assert "गोदावरी" in t["permanent_address"] and "गोदावरी" not in t["birth_place"]


def test_back(back):
    t = texts(back)
    assert t["certificate_number_en"] == "27-01-75-04521"
    assert t["full_name_en"] == "SITA KUMARI SHRESTHA"
    assert t["sex_en"] == "Female"
    assert "1998" in t["date_of_birth_en"]


def test_damaged_labels():
    t = texts("नाम यर: सीता श्रेष्ठ\nलिङग: महिला\nबाबूको नाम थर: राम श्रेष्ठ")
    assert t == {"full_name": "सीता श्रेष्ठ", "sex": "महिला", "father_name": "राम श्रेष्ठ"}


def test_two_fields_on_one_line():
    t = texts("ना.प्र.नं.: १२-०१-७०-००१२३ नाम थर: हरि थापा लिङ्ग: पुरुष")
    assert t["full_name"] == "हरि थापा"
    assert t["sex"] == "पुरुष"


def test_officer_is_not_the_holder():
    t = texts("नागरिकता जारी गर्ने अधिकारीको नाम थर: कृष्ण अधिकारी\nजारी मिति: २०७५/०६/१८")
    assert "full_name" not in t
    t = texts("नागरिकता जारी गर्ने अधिकारीको\nनाम थर: कृष्ण अधिकारी")
    assert "full_name" not in t


def test_spouse_and_unreadable_relative_are_not_the_holder():
    assert "full_name" not in texts("पतिको नाम थर: हरि थापा")
    assert "full_name" not in texts("xxयको नाम थर: हरि थापा")


def test_relatives_certificate_number_is_not_the_holders():
    s = "बाबुको नाम थर: राम थापा\nठेगाना: ललितपुर ना.प्र.नं.: ११-०१-४०-००००१"
    assert "certificate_number" not in texts(s)


def test_address_over_two_lines():
    t = texts("स्थायी बासस्थान: जिल्ला: ललितपुर\nन.पा./गा.पा.: गोदावरी वडा नं.: ३\nजन्म मिति: २०५५/०४/१२")
    assert "गोदावरी" in t["permanent_address"] and "३" in t["permanent_address"]


def test_value_on_next_line():
    assert texts("नाम थर:\nसीता श्रेष्ठ\nलिङ्ग:\nमहिला") == {"full_name": "सीता श्रेष्ठ", "sex": "महिला"}
