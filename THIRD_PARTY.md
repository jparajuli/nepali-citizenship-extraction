# Third-party data

- `src/nagarikta/data/bs_months.csv`: BS month lengths from
  [nepali-datetime](https://github.com/arneec/nepali-datetime), MIT License. Compared with
  [bikram](https://pypi.org/project/bikram/) 2.1.4: identical for 2000-2081 BS and 2083-2086 BS.
  They differ for 2082, where this table gives Baisakh 31 days, and for 2087, still in the future.
- `src/nagarikta/data/places.json`: provinces, districts and local units from
  [py-nepali](https://github.com/opensource-nepal/py-nepali) 1.2.0, MIT License, with small spelling and
  spacing fixes.
- `src/nagarikta/data/former_units.json`: villages and towns from before 2073 BS, from
  [nepal-js](https://github.com/ramanic/Nepal.js) 1.1.3 by Raman Lamichhane, MIT License. Only names and districts are
  used. It keeps one district for a name that several districts share, so some villages are missing.

# Third-party code and models in `browser/`

- `vendor/`: [tesseract.js](https://github.com/naptha/tesseract.js) and tesseract.js-core 7.0.0, Apache License 2.0
  (see `vendor/LICENSE`).
- `data/*.traineddata.gz`: [Tesseract](https://github.com/tesseract-ocr/tessdata_fast) Nepali and English models, as
  packaged by Ubuntu, Apache License 2.0.
- `data/nep_std.traineddata.gz`, and `src/nagarikta/data/tessdata/nep_std.traineddata`: the Nepali model of
  [tessdata](https://github.com/tesseract-ocr/tessdata), Apache License 2.0. It gives a second opinion.
