"""Photo -> words. Nothing is written to disk: Tesseract is fed and read through pipes."""

import io
import os
import subprocess
from typing import Protocol

import cv2
import numpy as np
from dataclasses import replace

from PIL import Image, ImageOps, UnidentifiedImageError

from .extract import Page, Word, extract

MAX_PIXELS = 60_000_000
_LONG_SIDE = 2200
_SECOND_SIDE = 1700
_LEVELS = {"black": (30, 190, 95), "soft": (10, 215, 130)}  # full ink, no ink, darkest part of a real stroke
_COLOUR = 2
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
    """Bytes -> upright RGB array."""
    try:
        img = Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP", "TIFF"])
        if img.width * img.height > MAX_PIXELS:
            raise ImageError("The image is too large. Use one below 60 megapixels.")
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
            img = Image.alpha_composite(Image.new("RGBA", img.size, "white"), img.convert("RGBA"))
        rgb = np.array(img.convert("RGB"))
    except ImageError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise ImageError("This is not a readable JPEG, PNG, WebP or TIFF image.") from e
    if min(rgb.shape[:2]) < 200:
        raise ImageError("The image is too small to read. Use one at least 200 pixels on each side.")
    return rgb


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


def straighten(rgb: np.ndarray, long_side: int = _LONG_SIDE) -> np.ndarray:
    """Cut out the card, scale it and even out the light, channel by channel."""
    quad = _find_card(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if quad is not None:
        w = int(max(np.linalg.norm(quad[1] - quad[0]), np.linalg.norm(quad[2] - quad[3])))
        h = int(max(np.linalg.norm(quad[3] - quad[0]), np.linalg.norm(quad[2] - quad[1])))
        M = cv2.getPerspectiveTransform(quad, np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
        rgb = cv2.warpPerspective(rgb, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    scale = long_side / max(rgb.shape)
    rgb = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    light = cv2.medianBlur(cv2.dilate(rgb, np.ones((15, 15), np.uint8)), 51)
    return cv2.divide(rgb, light, scale=255)


def overprinted(card):
    """Is there red print or a purple stamp? Then the layers must be told apart by colour."""
    c = card.astype(np.int16)
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    purple = (b - g > 30) & (c.max(2) < 225)
    red = r - np.maximum(g, b) > 50
    return bool(purple.mean() > 0.004 or red.mean() > 0.008)


def ink(card: np.ndarray, view: str) -> np.ndarray:
    """One kind of ink as black on white.

    A certificate is printed in layers: yellow security text, red headings, black details, then a
    purple stamp and a red signature on top. In plain gray they merge into each other.

    black: only ink that is dark in every colour. soft: the same, keeping fainter strokes.
    red:   only red ink, for the heading. all: plain gray, for details written in blue or purple.
    """
    if view == "all":
        out = cv2.cvtColor(card, cv2.COLOR_RGB2GRAY)
    elif view == "red":
        c = card.astype(np.int16)
        out = (255 - np.clip((c[..., 0] - c[..., 1:].max(2)) * 2.2, 0, 255)).astype(np.uint8)
    else:
        lo, hi, core = _LEVELS[view]
        top = card.max(2).astype(np.float32)
        # Red and yellow are bright in one colour, so they are gone already. Purple is not: it has more
        # blue than green, and counts as lighter than it is.
        colour = card[..., 2].astype(np.float32) - card[..., 1]
        light = top + _COLOUR * np.clip(colour - 15, 0, None)
        out = (np.clip((light - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8)
        out[_faint(light, hi, core, (colour > 30) & (top < 225))] = 255
        out = _drop_pictures(out)
    return cv2.copyMakeBorder(out, *[_BORDER] * 4, cv2.BORDER_CONSTANT, value=255)


def _faint(light, edge, core, stamp):
    """Marks beside coloured ink that have no dark core: what is left of a stamp without its colour."""
    n, labels, _, _ = cv2.connectedComponentsWithStats((light < edge).astype(np.uint8), connectivity=8)
    real = np.zeros(n, bool)
    real[labels[light < core]] = True
    near = np.zeros(n, bool)
    near[labels[cv2.dilate(stamp.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0]] = True
    real |= ~near
    return ~real[labels]


def _drop_pictures(gray):
    """Blank the portrait, its frame and other marks much taller than a line of text."""
    h, w = gray.shape
    dark = cv2.morphologyEx((gray < 160).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    out = gray.copy()
    for i in range(1, n):
        x, y, bw, bh, _ = stats[i]
        if bh < 0.11 * h:
            continue
        if 0.08 * w < bw < 0.45 * w and 0.15 * h < bh < 0.75 * h:
            out[y:y + bh, x:x + bw] = 255
        else:  # a border line, or the frame of the whole card: remove only the line itself
            part = labels[y:y + bh, x:x + bw] == i
            out[y:y + bh, x:x + bw][cv2.dilate(part.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0] = 255
    return out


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
    rgb = load_image(data)
    best, cards = None, {}
    views = ("black", "all") if overprinted(straighten(rgb, 1000)) else ("all", "black")
    for view, turns in [(v, t) for v in views for t in (0, 2, 1, 3)]:
        if turns not in cards:
            cards[turns] = straighten(np.rot90(rgb, turns).copy())
        image = ink(cards[turns], view)
        page = engine.read(image)
        # Labels found tell us whether the photo is upright and which ink holds the details.
        score = (len(extract(page)), _quality(page))
        if best is None or score > best[0]:
            best = (score, page, image, turns, view)
        if score[0] >= 4:
            break
    _, page, image, turns, view = best
    upright = np.rot90(rgb, turns).copy()

    def again(source, lines):
        """Another reading, line by line, or of the whole picture if no lines were found."""
        laid, places = lay_out(source, lines)
        if laid is None:
            return engine.reread(source, page)
        extra = engine.reread(laid, page)
        return extra and put_back(extra, places)

    if view == "all":
        small = ink(straighten(upright, _SECOND_SIDE), view)
        second = engine.reread(small, page)
        second = second and _rescale(second, (image.shape[1] - 2 * _BORDER) / (small.shape[1] - 2 * _BORDER))
    else:
        second = again(image, page)
    if second:
        page.others.append(second)
    if second and view != "all" and any(not r.agrees for r in extract(page).values()):
        # A third reading, of a softer and smaller picture, decides between two that differ.
        small = ink(straighten(upright, _SECOND_SIDE), "soft")
        ratio = (image.shape[1] - 2 * _BORDER) / (small.shape[1] - 2 * _BORDER)
        third = again(small, _rescale(page, 1 / ratio))
        if third:
            page.others.append(_rescale(third, ratio))
    if best[0][0] and "issuing_office" not in extract(page):
        heading = ink(cards[turns], "red")
        page.heading = engine.reread(heading, page)
    return page, image


def lay_out(image, page):
    """Cut each line at its wide gaps and give every piece a row of its own.

    The parts of a printed line often sit at slightly different heights, and letters of one line hang
    into the next. Tesseract then drops words. Returns the new image and where each row came from.
    """
    dark = (image < 170).astype(np.uint8)
    lines = [[w.box for w in line if len(w.text) > 1 and w.conf > 0.3] for line in page.lines]
    lines = [boxes for boxes in lines if boxes]
    if not lines:
        return None, []
    tall = float(np.median([b[3] - b[1] for boxes in lines for b in boxes]))
    # Words of two lines in one box, or a stray dot, say nothing about where a line is.
    lines = [[b for b in boxes if 0.6 * tall < b[3] - b[1] < 1.4 * tall] or boxes for boxes in lines]
    _part_lines(dark, lines, tall)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    parts = [[] for _ in lines]
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < 6 or h > 2.2 * tall:
            continue
        cx, cy = x + w / 2, y + h / 2
        best = None
        for li, middle in enumerate(_heights(lines, cx)):
            away = abs(middle - cy)
            if away < 0.75 * tall and (best is None or away < best[0]):
                best = away, li
        if best:
            parts[best[1]].append(i)
    rows = []
    for li, ids in enumerate(parts):
        ids.sort(key=lambda i: stats[i][0])
        piece, right = [], 0
        for i in ids:
            if piece and stats[i][0] - right > 1.6 * tall:
                rows.append((li, piece))
                piece, right = [], 0
            piece.append(i)
            right = max(right, stats[i][0] + stats[i][2])
        if piece:
            rows.append((li, piece))
    cuts = []
    for li, ids in rows:
        s = stats[ids]
        x0, y0 = s[:, 0].min(), s[:, 1].min()
        x1, y1 = (s[:, 0] + s[:, 2]).max(), (s[:, 1] + s[:, 3]).max()
        if y1 - y0 < 0.4 * tall:
            continue
        keep = np.isin(labels[y0:y1, x0:x1], ids).astype(np.uint8)
        cut = np.where(cv2.dilate(keep, np.ones((5, 5), np.uint8)) > 0, image[y0:y1, x0:x1], 255).astype(np.uint8)
        cuts.append((li, int(x0), int(y0), cut))
    if not cuts:
        return None, []
    gap = round(0.7 * tall)
    out = np.full((sum(c.shape[0] + gap for *_, c in cuts) + gap, max(c.shape[1] for *_, c in cuts) + 2 * gap), 255, np.uint8)
    places, y = [], gap
    for li, x0, y0, cut in cuts:
        out[y:y + cut.shape[0], gap:gap + cut.shape[1]] = cut
        places.append((y - gap / 2, y + cut.shape[0] + gap / 2, li, x0 - gap, y0 - y))
        y += cut.shape[0] + gap
    return out, places


def _heights(lines, x):
    """The height of the middle of every line, near a given place across the page."""
    out = []
    for boxes in lines:
        b = min(boxes, key=lambda b: max(b[0] - x, x - b[2], 0))
        out.append((b[1] + b[3]) / 2)
    return out


def _part_lines(dark, lines, tall):
    """Cut marks that join two lines, where they are thinnest between the two."""
    n, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    for i in range(1, n):
        x, y, w, h, _ = stats[i]
        if not 1.3 * tall < h < 4.5 * tall or w < 0.3 * tall:
            continue
        inside = [m - y for m in sorted(_heights(lines, x + w / 2)) if y + 0.15 * tall < m < y + h - 0.15 * tall]
        own = labels[y:y + h, x:x + w] == i
        ink = own.sum(1)
        for upper, lower in zip(inside, inside[1:]):
            if lower - upper < 0.8 * tall:
                continue
            a, b = round(upper + 0.35 * tall), max(round(lower - 0.35 * tall), round(upper + 0.35 * tall) + 1)
            row = a + int(np.argmin(ink[a:b]))
            dark[y + row, x:x + w][own[row]] = 0


def put_back(page, places):
    """Words read from a laid-out image, back in their lines and positions."""
    lines = {}
    for w in (w for line in page.lines for w in line):
        cy = (w.box[1] + w.box[3]) / 2
        for top, bottom, li, dx, dy in places:
            if top <= cy < bottom:
                w.box = (w.box[0] + dx, w.box[1] + dy, w.box[2] + dx, w.box[3] + dy)
                lines.setdefault(li, []).append(w)
                break
    return Page([sorted(lines[li], key=lambda w: w.box[0]) for li in sorted(lines)])


def _rescale(page, ratio):
    return Page([[replace(w, box=tuple(round((v - _BORDER) * ratio + _BORDER) for v in w.box)) for w in line]
                 for line in page.lines])
