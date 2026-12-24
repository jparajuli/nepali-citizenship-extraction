# Citizenship extraction implementation plan

**Goal:** a certificate photo or OCR text in, checked JSON out, entirely on one machine.
**Spec:** `../specs/2026-12-24-citizenship-extraction-design.md`
**Tech:** Python 3.11+, Tesseract 5, OpenCV, RapidFuzz, FastAPI, pytest.

## Review focus
- Officer's or spouse's name must never be returned as the holder's name.
- Impossible dates (32nd/33rd day, month 13, future) are flagged, not converted or crashed on.
- Masked output must not leak the value through raw text or check messages.
- Blank, sideways, huge or non-image uploads give a clear message.
- Undivided Nawalparasi/Rukum and VDC-era addresses are not treated as errors.

## Tasks (each: failing test, code, passing test)
- [x] 1. `digits.py`, `bs.py`: `to_latin(s)`, `BSDate(y,m,d).to_ad()`, `from_ad(date)`.
- [x] 2. `gazetteer.py`: `match_district(text)`, `match_municipality(text, district)`.
- [x] 3. `extract.py`: `extract(page) -> dict[str, Raw]` from fuzzy label anchors.
- [x] 4. `pipeline.py`, `validate.py`: normalised `Result` with checks and review flags.
- [x] 5. `mask.py`: `mask_result(result, level)` with levels `ids` and `full`.
- [x] 6. `ocr.py`: image clean-up, rotation, Tesseract through pipes (nothing written to disk).
- [x] 7. `cli.py`, `api.py`, `web/index.html`.
- [x] 8. `tools/synth.py`, `tools/evaluate.py`: synthetic certificates and measured accuracy.
- [x] 9. Dockerfile, CI, README.
