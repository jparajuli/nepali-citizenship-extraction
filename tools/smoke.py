"""Post a large picture to a running service, using only what the service itself installs."""

import io
import json
import urllib.request

from PIL import Image

buf = io.BytesIO()
Image.new("L", (2000, 1500), 230).save(buf, "PNG", compress_level=0)
assert buf.tell() > 2_000_000  # large enough that a web framework would normally use a temporary file
body = (b'--x\r\nContent-Disposition: form-data; name="front"; filename="a.png"\r\n\r\n' + buf.getvalue() + b"\r\n--x--\r\n")
req = urllib.request.Request("http://127.0.0.1:8000/api/extract", body, {"Content-Type": "multipart/form-data; boundary=x"})
result = json.load(urllib.request.urlopen(req, timeout=100))
assert result["needs_review"] and result["engine"].startswith("tesseract"), result
print("ok")
