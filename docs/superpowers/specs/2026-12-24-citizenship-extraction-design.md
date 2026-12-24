# Nepali citizenship certificate extraction: design

**Why.** KYC, telecom, land-revenue and social-security desks retype नागरिकताको प्रमाणपत्र by hand
from phone photos. This turns a certificate into checked, structured data and tells a person exactly
which fields to look at. It backs the citizenship project on the MounTech Solution site.

**Goals**
- Input: photos of the front and/or back, or OCR text.
- Fields: certificate number, full name, sex, place of birth, permanent address (district,
  municipality, ward), date of birth, father's and mother's names, issuing office, issue date.
- Every field: text as read, normalised value, confidence, review flag and reasons.
- Normalise Nepali digits, BS dates (ISO form plus exact AD date) and district/municipality names.
- Cross-check fields; flag, never silently correct or reject.
- Fully on-premise; optional masking before data leaves the KYC team.

**Non-goals (now).** Reliable handwriting recognition; authenticity or forgery detection; lookup in
government registers; storing results.

**Anti-goals.** Real certificates in the repository. Any outbound call. A confident wrong answer.

**Constraints.** Python 3.11+. Tesseract 5 with `nep` and `eng`. No personal data in logs or on disk.

**Approaches**
1. *Python engine + API + local review page* (chosen): OCR and handwriting models live in Python, so
   the reader can be replaced later without touching extraction.
2. *Everything in the browser*: easiest to host, hard to extend to handwriting.
3. *Cloud OCR*: stronger on handwriting, but breaks the on-premise promise.

**Decisions**
- OCR sits behind a small interface (`OcrEngine.read(image) -> Page`) so a handwriting model can be
  added.
- Labels are found by fuzzy match, because OCR damages labels as well as values.
- BS dates use a published month-length table, not an average-month estimate.
- Nawalparasi and Rukum were split in 2017 (2074 BS); older certificates carry the undivided name,
  which is accepted and flagged as ambiguous. Old VDC names are accepted as "not a current unit".
- Office district differing from permanent district is a *review* flag, not an error: people move,
  and copies can be issued elsewhere.
- The meaning of the district code inside the certificate number was not confirmed from an official
  source, so no check depends on it.
- Accuracy is measured on synthetic certificates only and reported as such.
