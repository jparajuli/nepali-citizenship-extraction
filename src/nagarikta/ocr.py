"""Photo -> words. Nothing is written to disk: Tesseract is fed and read through pipes."""

import io
import os
import subprocess
from typing import Protocol

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from .extract import Page, Word, extract

MAX_PIXELS = 60_000_000
_LONG_SIDE = 2200
_SECOND_SIDE = 1700
_BORDER = 20
_TIMEOUT = 15  # seconds; a readable certificate takes about one


class ImageError(ValueError):
    """The upload cannot be used; the message is safe to show."""


class OcrUnavailable(RuntimeError):
    """The OCR program or its language data is missing or failed."""


class OcrEngine(Protocol):
    """Implement this to plug in another reader, for example a handwriting model."""

    name: str

    def read(self, image: np.ndarray) -> Page: ...

    def reread(self, image: np.ndarray, first: Page) -> Page | None:
        """A second reading, as independent of the first as possible, or None."""


def load_image(data: bytes) -> np.ndarray:
    """Bytes -> upright grayscale array."""
    try:
        img = Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP", "TIFF"])
        if img.width * img.height > MAX_PIXELS:
            raise ImageError("The image is too large. Use one below 60 megapixels.")
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
            img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img.convert("RGBA"))
        gray = np.array(img.convert("L"))
    except ImageError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise ImageError("This is not a readable JPEG, PNG, WebP or TIFF image.") from e
    if min(gray.shape) < 200:
        raise ImageError("The image is too small to read. Use one at least 200 pixels on each side.")
    return gray


def _find_card(gray):
    """Four corners of the certificate if it stands out from the table, else None."""
    scale = 800 / max(gray.shape)
    small = cv2.GaussianBlur(cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA), (7, 7), 0)
    _, mask = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    hull = cv2.convexHull(max(contours, key=cv2.contourArea))
    area = cv2.contourArea(hull) / small.size
    if not 0.25 < area < 0.97:
        return None
    for eps in (0.02, 0.03, 0.05):
        quad = cv2.approxPolyDP(hull, eps * cv2.arcLength(hull, True), True)
        if len(quad) == 4:
            return _order(quad.reshape(4, 2).astype(np.float32) / scale)
    return None


def _order(pts):
    s, d = pts.sum(1), np.diff(pts, axis=1).ravel()
    return np.float32([pts[s.argmin()], pts[d.argmin()], pts[s.argmax()], pts[d.argmax()]])


def clean(gray: np.ndarray, long_side: int = _LONG_SIDE) -> np.ndarray:
    """Straighten the card, scale it and even out the light."""
    quad = _find_card(gray)
    if quad is not None:
        w = int(max(np.linalg.norm(quad[1] - quad[0]), np.linalg.norm(quad[2] - quad[3])))
        h = int(max(np.linalg.norm(quad[3] - quad[0]), np.linalg.norm(quad[2] - quad[1])))
        M = cv2.getPerspectiveTransform(quad, np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
        gray = cv2.warpPerspective(gray, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    scale = long_side / max(gray.shape)
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    light = cv2.medianBlur(cv2.dilate(gray, np.ones((15, 15), np.uint8)), 51)
    flat = cv2.divide(gray, light, scale=255)
    return cv2.copyMakeBorder(flat, *[_BORDER] * 4, cv2.BORDER_CONSTANT, value=255)


class Tesseract:
    def __init__(self, lang="nep+eng", psm=6, command=None):
        self.lang, self.psm = lang, psm
        self.command = command or os.environ.get("NAGARIKTA_TESSERACT", "tesseract")
        self.name = f"tesseract ({lang})"

    def read(self, image):
        return self._run(image, self.lang)

    def reread(self, image, first):
        english = [k.endswith("_en") for k in extract(first)]
        return self._run(image, "eng" if sum(english) * 2 > len(english) else "nep")

    def _run(self, image, lang):
        ok, png = cv2.imencode(".png", image)
        cmd = [self.command, "stdin", "stdout", "-l", lang, "--psm", str(self.psm), "--dpi", "300", "tsv"]
        try:
            run = subprocess.run(cmd, input=png.tobytes(), capture_output=True, timeout=_TIMEOUT,
                                 env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        except FileNotFoundError as e:
            raise OcrUnavailable("Tesseract is not installed.") from e
        except subprocess.TimeoutExpired as e:
            raise ImageError("This photo has too much noise or background detail to read. Take a closer, sharper one.") from e
        if run.returncode:
            raise OcrUnavailable(f"Tesseract failed. Check that the language data for {lang} is installed.")
        return _page_from_tsv(run.stdout.decode("utf-8", "replace"))


def _page_from_tsv(tsv):
    lines = {}
    for row in tsv.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        l, t, w, h = map(int, c[6:10])
        lines.setdefault(tuple(c[1:5]), []).append(
            Word(c[11].strip(), max(0.0, float(c[10])) / 100, (l, t, l + w, t + h)))
    return Page(list(lines.values()))


def _quality(page):
    """How much was read, weighted by certainty: compares rotations of one photo."""
    return sum(w.conf * len(w.text) for line in page.lines for w in line if w.conf > 0.5 and len(w.text) > 1)


def read_photo(data: bytes, engine: OcrEngine) -> tuple[Page, np.ndarray]:
    """Returns the words and the cleaned image that their boxes refer to."""
    gray = load_image(data)
    best = None
    for turns in (0, 2, 1, 3):
        image = clean(np.rot90(gray, turns).copy())
        page = engine.read(image)
        # Labels found tell us whether the photo is upright.
        score = (len(extract(page)), _quality(page))
        if best is None or score > best[0]:
            best = (score, page, image, turns)
        if score[0] >= 4:
            break
    _, page, image, turns = best
    small = clean(np.rot90(gray, turns).copy(), _SECOND_SIDE)
    page.second = engine.reread(small, page)
    if page.second:
        _rescale(page.second, (image.shape[1] - 2 * _BORDER) / (small.shape[1] - 2 * _BORDER))
    return page, image


def _rescale(page, ratio):
    for line in page.lines:
        for w in line:
            w.box = tuple(round((v - _BORDER) * ratio + _BORDER) for v in w.box)
