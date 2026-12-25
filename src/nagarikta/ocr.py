"""Photo -> words. Nothing is written to disk: Tesseract is fed and read through pipes."""

import io
import os
import subprocess
from pathlib import Path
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
_MODELS = Path(__file__).parent / "data" / "tessdata"
_INK = 190
_FRESH = 85  # ink no lighter than this is not worn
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
        # On a worn certificate even the darkest ink is gray: measure it, and move the levels with it.
        inked = light[light < hi]
        worn = min(max(float(np.percentile(inked, 5)) - _FRESH, 0), 50) if inked.size else 0
        lo, hi, core = lo + worn, hi + 0.4 * worn, core + 1.3 * worn
        out = (np.clip((light - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8)
        out[_faint(light, hi, core, (colour > 30) & (top < 225))] = 255
        out = _drop_dotted_lines(_drop_pictures(out))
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


def _drop_dotted_lines(gray):
    """Blank the rows of dots that a form is filled in on. A few dots, as in "न.पा.", are kept."""
    h = gray.shape[0]
    n, labels, stats, middles = cv2.connectedComponentsWithStats((gray < 200).astype(np.uint8), connectivity=8)
    small = [i for i in range(1, n) if max(stats[i][2], stats[i][3]) <= 0.009 * h]
    small.sort(key=lambda i: middles[i][0])
    runs = []  # each is a list of dots, left to right
    for i in small:
        x, y = middles[i]
        best = None
        for run in runs:
            px, py = middles[run[-1]]
            if 0 < x - px < 0.025 * h and abs(y - py) < 0.004 * h and (best is None or px > middles[best[-1]][0]):
                best = run
        if best:
            best.append(i)
        else:
            runs.append([i])
    dots = np.zeros(n, np.uint8)
    dots[[i for run in runs if len(run) >= 5 for i in run]] = 1
    if not dots.any():
        return gray
    out = gray.copy()
    out[cv2.dilate(dots[labels], np.ones((5, 5), np.uint8)) > 0] = 255
    return out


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

    def reread(self, image, first, other=False):
        """other: with another model, whose mistakes are not the same ones."""
        english = [k.endswith("_en") for k in extract(first)]
        if sum(english) * 2 > len(english):
            return self._run(image, "eng")
        return self._run(image, "nep_std", _MODELS) if other else self._run(image, "nep")

    def _run(self, image, lang, folder=None):
        ok, png = cv2.imencode(".png", image)
        cmd = [self.command, "stdin", "stdout", "-l", lang, "--psm", str(self.psm), "--dpi", "300",
               "-c", "tessedit_create_tsv=1", *(["--tessdata-dir", str(folder)] if folder else [])]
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

    def again(source, lines, others):
        """More readings, line by line, or of the whole picture if no lines were found."""
        laid, places = lay_out(source, lines)
        for other in others:
            if laid is None:
                extra = engine.reread(source, page, other)
            else:  # worn letters have ragged edges
                extra = engine.reread(cv2.GaussianBlur(laid, (0, 0), 1.2) if other else laid, page, other)
                extra = extra and put_back(extra, places)
            if extra:
                yield extra

    if view == "all":
        small = ink(straighten(upright, _SECOND_SIDE), view)
        second = engine.reread(small, page)
        if second:
            page.others.append(_rescale(second, (image.shape[1] - 2 * _BORDER) / (small.shape[1] - 2 * _BORDER)))
    else:
        page.others += again(image, page, (True, False))
    if page.others and view != "all" and any(not r.agrees for r in extract(page).values()):
        # One more reading, of a softer and smaller picture, helps to decide between two that differ.
        small = ink(straighten(upright, _SECOND_SIDE), "soft")
        ratio = (image.shape[1] - 2 * _BORDER) / (small.shape[1] - 2 * _BORDER)
        page.others += [_rescale(p, ratio) for p in again(small, _rescale(page, 1 / ratio), (True,))]
    if best[0][0] and "issuing_office" not in extract(page):
        heading = ink(cards[turns], "red")
        page.heading = engine.reread(heading, page)
    return page, image


def lay_out(image, page):
    """Cut each line at its wide gaps and give every piece a row of its own.

    The parts of a line often sit at different heights: printed ones a little, typed answers a lot. Letters
    also hang into the next line. Tesseract then drops words. Returns the new image and where each row
    came from.
    """
    dark = (image < _INK).astype(np.uint8)
    lines = [[w.box for w in line if len(w.text) > 1 and w.conf > 0.3] for line in page.lines]
    boxes = [b for line in lines for b in line]
    if not boxes:
        return None, []
    tall = float(np.median([b[3] - b[1] for b in boxes]))
    heights = _line_heights(lines, tall)
    _part_lines(dark, heights, tall)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    x, y, w, h, area = stats.T.astype(float)
    cx, cy = x + w / 2, y + h / 2
    # Not frames, underlines, pictures or specks.
    usable = (area >= 6) & (h <= 2.2 * tall) & ~((h > 1.2 * tall) & (w < 0.25 * tall)) & ~((w > 2.5 * tall) & (h < 0.4 * tall))
    usable[0] = False
    letters = np.flatnonzero(usable & (h >= 0.5 * tall))
    line_of = np.full(n, -1)
    strays = _strays([stats[i][:4] for i in sorted(letters, key=lambda i: x[i])
                      if np.abs(heights(cx[i]) - cy[i]).min() >= 0.9 * tall], tall)
    if strays:
        heights = _line_heights(lines + strays, tall)
    for i in letters:
        away = np.abs(heights(cx[i]) - cy[i])
        if away.min() < 0.9 * tall:
            line_of[i] = int(away.argmin())
    letters = letters[line_of[letters] >= 0]
    if not len(letters):
        return None, []
    for i in np.flatnonzero(usable & (h < 0.5 * tall)):
        # A vowel sign or dot belongs to the letters it stands by.
        dx = np.maximum(np.maximum(x[letters] - x[i] - w[i], x[i] - x[letters] - w[letters]), 0)
        dy = np.maximum(np.maximum(y[letters] - y[i] - h[i], y[i] - y[letters] - h[letters]), 0)
        # Between two lines, it more often hangs from the upper one.
        away = np.hypot(dx, 1.5 * dy) + 0.12 * tall * (cy[letters] > cy[i])
        if away.min() < 0.9 * tall:
            line_of[i] = line_of[letters[away.argmin()]]
    cuts = []
    for li in range(len(heights(0))):
        ids = sorted(np.flatnonzero(line_of == li), key=lambda i: x[i])
        piece, right = [], 0
        for i in [*ids, None]:
            if piece and (i is None or x[i] - right > 1.6 * tall):
                if h[piece].max() >= 0.5 * tall:
                    cuts.append((li, piece))
                piece, right = [], 0
            if i is not None:
                piece.append(i)
                right = max(right, x[i] + w[i])
    gap, rows = round(0.7 * tall), []
    for li, ids in cuts:
        x0, y0 = int(x[ids].min()), int(y[ids].min())
        x1, y1 = int((x + w)[ids].max()), int((y + h)[ids].max())
        place = labels[y0:y1, x0:x1]
        down = _level(ids, x, y, w, h, labels, tall)
        room = max(down.values())
        row = np.full((y1 - y0 + room, x1 - x0), 255, np.uint8)
        for d in set(down.values()):
            keep = np.isin(place, [i for i in ids if down[i] == d]).astype(np.uint8)
            keep = cv2.dilate(keep, np.ones((5, 5), np.uint8)) > 0
            part = row[d:d + y1 - y0]
            part[keep] = np.minimum(part, image[y0:y1, x0:x1])[keep]
        rows.append((li, x0, y0, row))
    if not rows:
        return None, []
    out = np.full((sum(r.shape[0] + gap for *_, r in rows) + gap, max(r.shape[1] for *_, r in rows) + 2 * gap), 255, np.uint8)
    places, top = [], gap
    for li, x0, y0, row in rows:
        out[top:top + row.shape[0], gap:gap + row.shape[1]] = row
        places.append((top - gap / 2, top + row.shape[0] + gap / 2, li, x0 - gap, y0 - top))
        top += row.shape[0] + gap
    return out, places


def _strays(marks, tall):
    """Rows of four or more letters that belong to no line, such as a number typed between two of them."""
    runs = []
    for x, y, w, h in marks:
        box = (int(x), int(y), int(x + w), int(y + h))
        if h > 1.4 * tall:
            continue
        for run in runs:
            a = run[-1]
            if box[0] - a[2] < 0.6 * tall and abs(box[1] + box[3] - a[1] - a[3]) < 0.5 * tall:
                run.append(box)
                break
        else:
            runs.append([box])
    return [run for run in runs if len(run) > 3]


def _line_heights(lines, tall):
    """A function: place across the page -> the height of the middle of every line there."""
    usual = [[((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in line if 0.6 * tall < b[3] - b[1] < 1.4 * tall]
             or [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in line] for line in lines if line]
    slopes = [(b[1] - a[1]) / (b[0] - a[0]) for line in usual for a, b in zip(line, line[1:]) if b[0] - a[0] > 2 * tall]
    slope = float(np.clip(np.median(slopes), -0.03, 0.03)) if len(slopes) > 4 else 0.0
    found = sorted((float(np.median([y - slope * x for x, y in line])), len(line)) for line in usual)
    merged = []
    for y, n in found:  # typed answers and their labels may have been read as two lines
        if merged and y - merged[-1][0] < 0.8 * tall:
            y0, n0 = merged[-1]
            merged[-1] = (y0 * n0 + y * n) / (n0 + n), n0 + n
        else:
            merged.append((y, n))
    base = np.array([y for y, _ in merged])
    return lambda x: base + slope * x


def _bar(own, tall):
    """Rows of a mark that hold the line Nepali letters hang from: long and unbroken."""
    ink = own.sum(1)
    strong = np.flatnonzero(ink > 0.6 * own.shape[1])
    if own.shape[1] < 0.5 * tall or not len(strong):
        return []
    return [int(g[len(g) // 2]) for g in np.split(strong, np.flatnonzero(np.diff(strong) > 0.6 * tall) + 1)]


def _part_lines(dark, heights, tall):
    """Cut marks that join two lines, where they are thinnest between the two."""
    n, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    for i in range(1, n):
        x, y, w, h, _ = stats[i]
        if not 1.3 * tall < h < 4.5 * tall or w < 0.3 * tall:
            continue
        own = labels[y:y + h, x:x + w] == i
        ink = own.sum(1)
        bars = _bar(own, tall)
        if len(bars) > 1:  # two words with a line above their letters
            spans = [(a + 0.5 * tall, b - 0.05 * tall) for a, b in zip(bars, bars[1:])]
        else:
            inside = [m - y for m in heights(x + w / 2) if y + 0.15 * tall < m < y + h - 0.15 * tall]
            spans = [(a + 0.35 * tall, b - 0.35 * tall) for a, b in zip(inside, inside[1:])]
        for a, b in spans:
            a, b = round(a), max(round(b), round(a) + 1)
            if a >= h:
                continue
            row = a + int(np.argmin(ink[a:b]))
            dark[y + row, x:x + w][own[row]] = 0


def _level(ids, x, y, w, h, labels, tall):
    """How far down to move each mark, so that the words of a row stand at one height."""
    words, right = [], None
    for i in ids:
        if right is None or x[i] - right > 0.3 * tall:
            words.append([])
            right = 0
        words[-1].append(i)
        right = max(right, x[i] + w[i])
    tops = []
    for word in words:
        found = []
        for i in word:
            if h[i] < 0.5 * tall:
                continue
            x0, y0 = int(x[i]), int(y[i])
            bars = _bar(labels[y0:y0 + int(h[i]), x0:x0 + int(w[i])] == i, tall)
            found.append(y0 + (bars[0] if bars else 0))  # digits have no such line, but reach up to it
        tops.append(float(np.median(found)) if found else None)
    known = [t for t in tops if t is not None]
    low = max(known) if known else 0
    down, last = {}, known[0] if known else 0
    for word, top in zip(words, tops):
        last = last if top is None else top
        for i in word:
            down[i] = int(low - last) if low - last > 0.2 * tall else 0
    return down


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
