import pytest

FRONT = """नेपाल सरकार
गृह मन्त्रालय
जिल्ला प्रशासन कार्यालय, ललितपुर
नागरिकताको प्रमाणपत्र
ना.प्र.नं.: २७-०१-७५-०४५२१
नाम थर: सीता कुमारी श्रेष्ठ
लिङ्ग: महिला
जन्म स्थान: जिल्ला ललितपुर, ललितपुर महानगरपालिका, वडा नं. ५
स्थायी बासस्थान: जिल्ला ललितपुर, गोदावरी नगरपालिका, वडा नं. ३
जन्म मिति: साल २०५५ महिना ०४ गते १२
बाबुको नाम थर: राम बहादुर श्रेष्ठ
आमाको नाम थर: गीता श्रेष्ठ
जारी मिति: २०७५/०६/१८"""

BACK = """Government of Nepal
Citizenship Certificate No.: 27-01-75-04521
Full Name: SITA KUMARI SHRESTHA
Sex: Female
Date of Birth (AD): Year: 1998 Month: JUL Day: 28
Birth Place: District: Lalitpur, Lalitpur Metropolitan City, Ward No.: 5
Permanent Address: District: Lalitpur, Godawari Municipality, Ward No.: 3"""


@pytest.fixture
def front():
    return FRONT


@pytest.fixture
def back():
    return BACK
