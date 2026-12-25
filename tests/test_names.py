import pytest
from names import GIVEN, SURNAMES

from nagarikta.extract import extract, page_from_text


def read(text):
    return {k: r.text for k, r in extract(page_from_text(text)).items()}


@pytest.mark.parametrize("surname", SURNAMES)
def test_surname_is_kept(surname):
    t = read(f"नाम थर: विष्णु प्रसाद {surname} लिङ्ग: पुरुष\nजन्म स्थान: जिल्ला ललितपुर\n"
             f"बाबुको नाम थर: गोविन्द {surname}\nठेगाना: ललितपुर\nआमाको नाम थर : लक्ष्मी {surname}")
    assert (t.get("full_name"), t.get("sex"), t.get("father_name"), t.get("mother_name")) == (
        f"विष्णु प्रसाद {surname}", "पुरुष", f"गोविन्द {surname}", f"लक्ष्मी {surname}")


@pytest.mark.parametrize("given", GIVEN)
def test_given_name_is_kept(given):
    t = read(f"नाम थर: {given} थापा\nबाबुको नाम थर: {given} बहादुर थापा")
    assert t == {"full_name": f"{given} थापा", "father_name": f"{given} बहादुर थापा"}


@pytest.mark.parametrize("text", [
    "नागरिकता जारी गर्ने अधिकारीको नाम थर: कृष्ण अधिकारी", "जारी गर्ने अधिकारी\nनाम थर: कृष्ण अधिकारी",
    "अधिकारी\nनाम थर: कृष्ण दर्जी", "प्रमाणपत्र जारी गर्न अधिकारिको नाम थर : कृष्ण अधिकारी दर्जा : शाखा अधिकृत"])
def test_officer_named_adhikari_is_not_the_holder(text):
    assert "full_name" not in read(text)


@pytest.mark.parametrize("damaged", ["अधिकारि", "अधीकारी", "अधिकरी"])
def test_damaged_surname_is_kept(damaged):
    assert read(f"नाम थर: विष्णु {damaged} लिङ्ग: पुरुष") == {"full_name": f"विष्णु {damaged}", "sex": "पुरुष"}
