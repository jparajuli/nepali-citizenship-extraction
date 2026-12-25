# Nepali citizenship certificate extraction

Reads a photo of a नागरिकताको प्रमाणपत्र and returns checked, structured data, with a clear list of
what a person should look at. A [MounTech Solution](https://mountech.com.np/) project for KYC,
telecom onboarding, land and revenue offices and social-security enrolment.

Everything runs on your own machine. There are no outside calls, nothing is stored, and photos are
never written to disk.

![Review page showing an invented certificate](docs/images/review.png)

## What it does

- **Reads** front (Nepali) and back (English): certificate number, full name, sex, place of birth,
  permanent address, date of birth, parents' names, issuing office and issue date.
- **Normalises** Nepali digits, BS dates with the exact AD date, and names of all 77 districts and
  753 local units.
- **Validates**: real calendar dates, age 16 or over at issue, municipality within district, issuing
  office against permanent address, year inside the number against issue date, front against back.
- **Flags** anything unclear. Each photo is read two to four times in different ways; if the readings differ, a
  person is asked. It never silently rejects or corrects.
- **Masks** identifiers on request: `ids` hides the number (except the last four digits) and date of
  birth; `full` also hides names and everything in an address below the district.

## Run it

With Docker:

```bash
docker build -t nagarikta .
```

```bash
docker run --rm --read-only -p 127.0.0.1:8000:8000 nagarikta
```

Or directly (Python 3.11+, Ubuntu or Debian):

```bash
sudo apt-get install tesseract-ocr tesseract-ocr-nep
```

```bash
pip install .
```

```bash
nagarikta serve
```

Then open <http://127.0.0.1:8000>. There is no login: keep it on one machine, or put it behind your
own sign-in and HTTPS before sharing it on a network.

Command line:

```bash
nagarikta read front.jpg --back back.jpg --mask ids
```

API:

```bash
curl -F front=@front.jpg -F back=@back.jpg -F mask=ids http://127.0.0.1:8000/api/extract
```

Each field comes back as:

```json
{
  "label": "Date of birth",
  "text": "साल २०५५ महिना ०४ गते १२",
  "value": {"bs": "2055-04-12", "ad": "1998-07-28"},
  "confidence": 0.95,
  "review": false,
  "reasons": [],
  "side": "front",
  "box": [780, 900, 1310, 950]
}
```

`needs_review` at the top level is true if any field needs a look.

## Accuracy

Measured on **synthetic** certificates photographed in simulation (angle, uneven light, blur, noise,
JPEG), front side only, using a set kept apart from the one used during development. **These are not
results on real certificates**, which have stamps, wear, handwriting and other layouts. Expect lower
accuracy until it has been measured on your own documents.

| Field | Fully correct | Wrong and not flagged | Right but flagged |
|---|--:|--:|--:|
| Certificate number | 87.0% | 0.0% | 32.0% |
| Full name | 100.0% | 0.0% | 3.0% |
| Sex | 100.0% | 0.0% | 0.0% |
| Place of birth | 99.0% | 0.0% | 3.0% |
| Permanent address | 99.0% | 0.0% | 8.0% |
| Date of birth | 97.0% | 0.0% | 17.0% |
| Father's name | 100.0% | 0.0% | 1.0% |
| Mother's name | 100.0% | 0.0% | 0.0% |
| Issuing office | 100.0% | 0.0% | 4.0% |
| Issue date | 98.0% | 0.0% | 15.0% |
| All fields | 98.0% | 0.0% | 8.3% |

100 certificates, 10 fields each.

Reproduce with `python tools/evaluate.py --count 100 --seed 9000`
(needs the fonts listed in `.github/workflows/ci.yml`).

### Certificates with stamps and security print

Certificates of the 2060s BS are printed in layers: yellow security text, a red heading, black details,
and a purple office stamp and red signature on top. The tool detects this, reads the black ink by itself, and
re-reads line by line.

Older forms are filled in by typewriter on dotted lines, often worn, with the answers higher than the labels and
the number away from its label. The tool adjusts to faded ink, removes the dotted lines, brings each row to one
height, and reads it with two different models. Villages and towns that existed before 2073 BS are looked up by sound in a list of
3,680 of them, which has English names only and lacks some. An exact match counts as confirmed; a close one gives the
listed name but is always flagged. The result then has `"former": true`, as these are not current units.

| Synthetic certificates | Count, seed | Fields right | Wrong and not flagged |
|---|---|---:|---:|
| `--layout layered` | 28, 9000 | 95.4% | 0.0% |
| `--layout typed` | 32, 8000 | 95.3% | 0.0% |

Before each layout was added, about half the fields were right. These figures include the issue date, which that
side does not carry and which is therefore always reported as not found. A number without the usual form
is always flagged. Real certificates vary more than these: expect more fields to need a look.

## Browser demo

`browser/` is a version that runs entirely inside a web page, used on the MounTech Solution site. The
photo is read on the visitor's device and is not uploaded. Try it locally:

```bash
python3 -m http.server 8200 --directory browser
```

Then open <http://localhost:8200>. It follows the same rules as the Python version, which a test
checks on about 600 certificates, but uses its own photo clean-up and a WebAssembly build of Tesseract. On
12 synthetic photos of each it got 96.7% (layered) and 95.0% (typed) of fields right. To repeat that, see `tools/evaluate_browser.mjs`.

## Customer file check (prototype)

`browser/kyc.js` compares a typed KYC form with a citizenship certificate, line by line, and shows both strips of
paper. It exists only in the browser version and only for one invented English form; another form needs its own list
of lines in `browser/kyc-rules.js`. Names are compared across Nepali and English letters. Only an agreement counts
as a match: anything close, unclear or missing goes to a person.

On 16 invented form photos, compared with correct certificate details, all 8 planted errors were flagged. So were 14 of
the 144 lines without need. This says nothing about real forms, and handwriting does not work.

## Limits

- **Handwriting is not reliable.** The OCR engine is made for print. Handwritten fields should be
  expected to fail or be flagged. A better reader can be added by implementing `OcrEngine` in
  `src/nagarikta/ocr.py`; it needs a model trained on real, consented, labelled samples.
- A digit can be misread the same way twice, for example ५ as ९ in some fonts. Including the back of
  the certificate catches this for the fields printed on both sides.
- It does not detect forgeries or check any government register.
- The district code inside the certificate number is not checked: no official list was found to check
  it against.
- Undivided Nawalparasi and Rukum are flagged as ambiguous. Old VDC names are kept as written.

## Develop

```bash
pip install -e ".[dev]" && pytest
```

`python tools/synth.py out/` makes invented certificates to try. **Never commit a real certificate**;
images are git-ignored for that reason.
