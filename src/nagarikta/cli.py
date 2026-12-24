"""Command line: nagarikta read | serve"""

import argparse
import json
import sys
from pathlib import Path

from .mask import LEVELS, mask_result
from .ocr import ImageError, OcrUnavailable
from .pipeline import process_images, process_text


def main(argv=None) -> int:
    a = argparse.ArgumentParser(prog="nagarikta", description="Read Nepali citizenship certificates on this machine.")
    sub = a.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("read", help="read a certificate and print JSON")
    r.add_argument("front", type=Path, nargs="?", help="photo, or a .txt file of OCR text")
    r.add_argument("--back", type=Path, help="other side, same kind of file")
    r.add_argument("--mask", choices=LEVELS)
    s = sub.add_parser("serve", help="start the review page and API")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    o = a.parse_args(argv)

    if o.cmd == "serve":
        import uvicorn

        from .api import create_app
        uvicorn.run(create_app(), host=o.host, port=o.port, access_log=False)
        return 0

    paths = [p for p in (o.front, o.back) if p]
    if not paths:
        r.error("give a front or --back file")
    text = [p.suffix.lower() == ".txt" for p in paths]
    if any(text) and not all(text):
        r.error("give two photos or two .txt files, not one of each")
    try:
        if all(text):
            result = process_text(*(p.read_text(encoding="utf-8") if p else "" for p in (o.front, o.back)))
        else:
            result, _ = process_images(*(p.read_bytes() if p else None for p in (o.front, o.back)))
    except (OSError, UnicodeDecodeError, ImageError, OcrUnavailable) as e:
        print(f"nagarikta: {e}", file=sys.stderr)
        return 1
    print(json.dumps(mask_result(result, o.mask) if o.mask else result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
