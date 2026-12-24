"""Local HTTP API and review page. Nothing is stored and nothing in a request is logged."""

import base64
import threading
from importlib.resources import files
from typing import Annotated

import cv2
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.formparsers import MultiPartParser

from .mask import LEVELS, mask_result
from .ocr import ImageError, OcrUnavailable, Tesseract
from .pipeline import process_images, process_text

MAX_BODY = 32 * 1024 * 1024
MAX_TEXT = 20_000
# Keep uploads in memory: above this size Starlette would write them to a temporary file.
MultiPartParser.spool_max_size = MAX_BODY + 1

_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "img-src 'self' data:; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class _Guard:
    """Size limit before the body is read, and headers on every response."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []),
                                      *((k.lower().encode(), v.encode()) for k, v in _HEADERS.items())]
            await send(message)

        if scope["method"] == "POST":
            length = dict(scope["headers"]).get(b"content-length", b"")
            if not length.isdigit():
                return await JSONResponse({"detail": "Content-Length is required."}, 411)(scope, receive, send_with_headers)
            if int(length) > MAX_BODY:
                return await JSONResponse({"detail": "The upload is larger than 32 MB."}, 413)(scope, receive, send_with_headers)
        await self.app(scope, receive, send_with_headers)


def create_app(engine=None) -> FastAPI:
    app = FastAPI(title="Nagarikta", description=__doc__, docs_url=None, redoc_url=None)
    app.add_middleware(_Guard)
    engine = engine or Tesseract()
    slots = threading.BoundedSemaphore(2)  # OCR is CPU-bound; queue rather than thrash

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/extract")
    def extract(
        front: Annotated[UploadFile | None, File()] = None,
        back: Annotated[UploadFile | None, File()] = None,
        front_text: Annotated[str, Form(max_length=MAX_TEXT)] = "",
        back_text: Annotated[str, Form(max_length=MAX_TEXT)] = "",
        mask: Annotated[str, Form()] = "",
        images: Annotated[bool, Form()] = False,
    ):
        """Photos (front, back) or OCR text (front_text, back_text). mask: ids or full."""
        if mask and mask not in LEVELS:
            raise HTTPException(422, "mask must be ids or full")
        photos = {k: f.file.read() for k, f in (("front", front), ("back", back)) if f}
        photos = {k: v for k, v in photos.items() if v}
        cleaned = {}
        if photos:
            try:
                with slots:
                    result, cleaned = process_images(photos.get("front"), photos.get("back"), engine)
            except ImageError as e:
                raise HTTPException(422, str(e)) from None
            except OcrUnavailable as e:
                raise HTTPException(503, str(e)) from None
        elif front_text.strip() or back_text.strip():
            result = process_text(front_text, back_text)
        else:
            raise HTTPException(422, "Send a photo or the text of a certificate.")
        if mask:
            return mask_result(result, mask)  # a photo would undo the masking, so none is returned
        if images:
            result["images"] = {side: _data_url(img) for side, img in cleaned.items()}
        return result

    app.mount("/", StaticFiles(directory=str(files(__package__).joinpath("web")), html=True))
    return app


def _data_url(img):
    _, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return "data:image/jpeg;base64," + base64.b64encode(jpg.tobytes()).decode()
