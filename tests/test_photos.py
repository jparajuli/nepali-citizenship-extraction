"""End to end with real OCR on generated photos."""

import io
import json
import random
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from nagarikta import ocr
from nagarikta.api import MAX_BODY, create_app
from nagarikta.cli import main

sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
import synth  # noqa: E402

needs_ocr = pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract is not installed")
client = TestClient(create_app())


@pytest.fixture(scope="module")
def person():
    return synth.person(random.Random(7))


def photo(person, turn=0):
    return synth.photograph(synth.front(person, "sans"), random.Random(7), turn)


@needs_ocr
@pytest.mark.parametrize("turn", [0, 1, 2])
def test_photo(person, turn):
    r = client.post("/api/extract", files={"front": ("a.jpg", photo(person, turn))}, data={"images": "true"}).json()
    f, t = r["fields"], synth.truth(person)
    assert f["full_name"]["value"] == t["full_name"]
    assert f["certificate_number"]["value"] == t["certificate_number"]
    assert f["date_of_birth"]["value"]["bs"] == t["date_of_birth"]
    assert f["full_name"]["box"]
    assert r["images"]["front"].startswith("data:image/jpeg")


@needs_ocr
def test_layered_certificate():
    """Security print, a red heading, a purple stamp and a signature over the details, as on real ones."""
    rng = random.Random(7)
    p = synth.person(rng)
    f = client.post("/api/extract", files={"front": ("a.jpg", synth.photograph(synth.front_layered(p, "sans", rng), rng, 0))}).json()["fields"]
    t = synth.truth(p)
    assert f["full_name"]["value"] == t["full_name"]
    assert f["mother_name"]["value"] == t["mother_name"]
    assert f["date_of_birth"]["value"]["bs"] == t["date_of_birth"]
    assert f["permanent_address"]["value"]["municipality"]["en"] == p["permanent_address"][1].en
    assert f["issuing_office"]["value"]["en"] == p["issuing_office"].en
    assert "on the back" in f["issue_date"]["reasons"][0]


@needs_ocr
def test_older_typed_certificate():
    """Worn ink, dotted lines, answers typed above them, and a number that stands between two lines."""
    rng = random.Random(7500)
    p = synth.person(rng)
    synth.make_older(p, rng)
    f = client.post("/api/extract", files={"front": ("a.jpg", synth.photograph(synth.front_typed(p, "sans", rng), rng, 0))}).json()["fields"]
    t = synth.truth(p)
    assert f["certificate_number"]["value"] == p["certificate_number"]
    assert f["certificate_number"]["review"]
    assert f["full_name"]["value"] == t["full_name"]
    assert f["father_name"]["value"] == t["father_name"]
    assert f["date_of_birth"]["value"]["bs"] == t["date_of_birth"]
    home = f["permanent_address"]["value"]
    assert (home["district"]["en"], home["municipality"]["en"], home["ward"]) == tuple(t["permanent_address"].values())
    assert home["municipality"]["former"]


@needs_ocr
def test_masked_photo_returns_no_picture(person):
    r = client.post("/api/extract", files={"front": ("a.jpg", photo(person))}, data={"images": "true", "mask": "full"})
    assert "images" not in r.json()
    assert synth.truth(person)["full_name"] not in r.text


@needs_ocr
def test_blank_photo_finds_nothing():
    buf = io.BytesIO()
    Image.new("L", (900, 600), 230).save(buf, "PNG")
    r = client.post("/api/extract", files={"front": ("a.png", buf.getvalue())}).json()
    assert r["needs_review"] and all(f["value"] is None for f in r["fields"].values())


def test_text(front, back):
    r = client.post("/api/extract", data={"front_text": front, "back_text": back})
    assert r.status_code == 200 and not r.json()["needs_review"]
    assert r.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in r.headers["content-security-policy"]


@pytest.mark.parametrize("kw", [
    {"data": {"mask": "ids"}}, {"data": {"front_text": "x", "mask": "nope"}},
    {"files": {"front": ("a.jpg", b"not an image")}}, {"files": {"front": ("a.jpg", b"")}},
    {"data": {"front_text": "x" * 20_001}},
])
def test_bad_requests(kw):
    assert client.post("/api/extract", **kw).status_code == 422


def test_tiny_image():
    buf = io.BytesIO()
    Image.new("L", (50, 50)).save(buf, "PNG")
    assert "too small" in client.post("/api/extract", files={"front": ("a.png", buf.getvalue())}).json()["detail"]


def test_upload_limit():
    r = client.post("/api/extract", content=b"", headers={"content-length": str(MAX_BODY + 1)})
    assert r.status_code == 413


def test_missing_ocr_program():
    app = TestClient(create_app(ocr.Tesseract(command="/nonexistent")))
    buf = io.BytesIO()
    Image.new("L", (400, 400)).save(buf, "PNG")
    r = app.post("/api/extract", files={"front": ("a.png", buf.getvalue())})
    assert r.status_code == 503 and "not installed" in r.json()["detail"]


def test_cli(tmp_path, front, capsys):
    f = tmp_path / "a.txt"
    f.write_text(front, encoding="utf-8")
    assert main(["read", str(f), "--mask", "ids"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["fields"]["certificate_number"]["value"] == "••-••-••-•4521"
    assert main(["read", str(tmp_path / "missing.txt")]) == 1


def test_page_has_no_outside_links():
    for name in ("", "app.js", "style.css"):
        body = client.get("/" + name)
        assert body.status_code == 200
        assert "http://" not in body.text and "https://" not in body.text


def test_endless_reading_is_stopped(tmp_path, monkeypatch):
    slow = tmp_path / "slow"
    slow.write_text("#!/bin/sh\nexec sleep 30\n")
    slow.chmod(0o755)
    monkeypatch.setattr(ocr, "_TIMEOUT", 0.3)
    app = TestClient(create_app(ocr.Tesseract(command=str(slow))))
    buf = io.BytesIO()
    Image.new("L", (400, 400)).save(buf, "PNG")
    r = app.post("/api/extract", files={"front": ("a.png", buf.getvalue())})
    assert r.status_code == 422 and "too much noise" in r.json()["detail"]
