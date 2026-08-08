"""Baked badge support: embed the signed VC-JWT inside a PNG so a single image file is
self-verifying. Per the Open Badges baking convention the credential lives in an iTXt
chunk keyed 'openbadgecredential'.
"""
import io

from PIL import Image
from PIL.PngImagePlugin import PngInfo

ITXT_KEYWORD = 'openbadgecredential'


def bake_png(png_bytes: bytes, signed_jwt: str) -> bytes:
    """Return a PNG identical to the input plus an iTXt chunk carrying the VC-JWT."""
    image = Image.open(io.BytesIO(png_bytes))
    meta = PngInfo()
    meta.add_itxt(ITXT_KEYWORD, signed_jwt)
    out = io.BytesIO()
    image.save(out, format='PNG', pnginfo=meta)
    return out.getvalue()


def extract_png(png_bytes: bytes):
    """Return the embedded VC-JWT, or None if the PNG carries no baked credential."""
    image = Image.open(io.BytesIO(png_bytes))
    text = getattr(image, 'text', {}) or {}
    return text.get(ITXT_KEYWORD)
