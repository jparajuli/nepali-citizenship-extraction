import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import synth  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs node")


def js(expression, data):
    code = (f'import * as k from "{(ROOT / "browser/kyc-rules.js").as_uri()}";'
            f'let s="";for await(const c of process.stdin)s+=c;const d=JSON.parse(s);console.log(JSON.stringify({expression}))')
    r = subprocess.run(["node", "--input-type=module", "-e", code], input=json.dumps(data), capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def names(pairs):
    return js("d.map(([a,b])=>k.compareNames(a,b))", pairs)


SAME = [("विष्णु प्रसाद अधिकारी", "Bishnu Prasad Adhikari"), ("विष्णु प्रसाद अधिकारी", "VISHNU PRASAD ADHIKARI"),
        ("लक्ष्मी देवकोटा", "Laxmi Devkota"), ("ज्ञानेन्द्र सिंह", "Gyanendra Singh"), ("कृष्ण भट्टराई", "Krishna Bhattarai"),
        ("सरस्वती लिम्बू", "Saraswati Limbu"), ("चन्द्र पौडेल", "Chandra Poudel"), ("दर्शन विश्वकर्मा", "Darshan Bishwakarma")]
OTHER = [("राम थापा", "Ramaa Thapa Magar"), ("रमा थापा", "Ram Thapa"), ("सीता राई", "Sit Rai"), ("सीता कुमारी श्रेष्ठ", "Sita Shrestha"),
         ("हरि गुरुङ", "Hira Gurung"), ("गीता थापा", "Gita Thapa Magar"), ("राम बहादुर थापा", "Ram Prasad Thapa"), ("कमल राई", "Kamala Rai")]


def test_same_names():
    assert [p for p, r in zip(SAME, names(SAME)) if r != "same"] == []


def test_other_names_are_never_the_same():
    assert [p for p, r in zip(OTHER, names(OTHER)) if r == "same"] == []


def test_surnames_of_the_generator():
    s = synth.SURNAME
    pairs = [(a[0], b[1]) for a in s for b in s]
    got = names(pairs)
    assert [p for p, r in zip(pairs, got) if (r == "same") != (dict(s)[p[0]] == p[1])] == []


CARD = {
    "full_name": {"value": "विष्णु प्रसाद अधिकारी"}, "certificate_number": {"value": "48213", "review": True},
    "date_of_birth": {"value": {"bs": "2038-08-16", "ad": "1981-12-01"}}, "father_name": {"value": "गोविन्द प्रसाद अधिकारी"},
    "mother_name": {"value": None}, "permanent_address": {"value": {
        "district": {"en": "Lalitpur"}, "municipality": {"en": "Thecho", "ne": "ठेचो", "former": True}, "ward": 3}},
}
FORM = {"full_name": "Bishnu Prasad Adhikari", "certificate_number": "48213", "date_of_birth": "2038-08-16", "father_name": "Govinda Prasad Adhikari",
        "mother_name": "Laxmi Adhikari", "permanent_address": "Lalitpur, Thecho, Ward 3", "occupation": "Teacher", "income": "Salary", "mobile": "9800000000"}


def states(unsure=(), **change):
    form = {k: {"text": v, "sure": k not in unsure} for k, v in {**FORM, **change}.items() if v is not None}
    return {r["key"] for r in js("k.compare(d.form,d.card)", {"form": form, "card": CARD}) if r["state"] == "look"}


@pytest.mark.parametrize("change, key", [
    ({}, None), ({"date_of_birth": "2038-08-19"}, "date_of_birth"), ({"certificate_number": "48218"}, "certificate_number"),
    ({"permanent_address": "Lalitpur, Thecho, Ward 13"}, "permanent_address"), ({"permanent_address": "Lalitpur, Godawari Municipality, Ward 3"}, "permanent_address"),
    ({"permanent_address": "Kaski, Thecho, Ward 3"}, "permanent_address"), ({"permanent_address": "Lalitpur"}, "permanent_address"),
    ({"occupation": ""}, "occupation"), ({"income": None}, "income"), ({"mobile": "98000"}, "mobile"), ({"unsure": ("full_name",)}, "full_name")])
def test_every_doubt_is_shown(change, key):
    assert states(**change) == {"mother_name"} | ({key} if key else set())
