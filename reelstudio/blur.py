"""Local blur tool: hides sensitive text in screenshots BEFORE anything is sent anywhere.

Detection is automatic (OCR on this computer, no internet): emails, phone numbers, long digit strings, and any
words the person lists (client names...). Whole text lines are pixelated, which cannot be undone. Anything the
detector misses can be painted over by hand. Install the OCR once:  pip install rapidocr-onnxruntime
"""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?:\+?\d[\d\s\-().]{6,}\d)")
_OCR = {}


def _ocr():
    if "o" not in _OCR:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError:
            raise RuntimeError("The blur tool needs a small OCR package. Run:  pip install rapidocr-onnxruntime") from None
        _OCR["o"] = RapidOCR()
    return _OCR["o"]


def ocr_lines(path: str) -> list[tuple[str, tuple[int, int, int, int]]]:
    res, _ = _ocr()(str(path))
    out = []
    for box, text, _conf in res or []:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        out.append((str(text), (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))))
    return out


def classify(text: str, hide_words: list[str]) -> str | None:
    """Why a text line should be hidden, or None."""
    low = text.lower()
    if EMAIL.search(text):
        return "email"
    for m in PHONE.finditer(text):
        if sum(c.isdigit() for c in m.group()) >= 8:
            return "phone / long number"
    if re.search(r"\d{9,}", text):
        return "long number"
    for w in hide_words:
        if w and w.lower() in low:
            return f"listed word '{w}'"
    return None


def pixelate_region(im: Image.Image, box: tuple[int, int, int, int], pad: int = 8) -> None:
    x0, y0, x1, y1 = box
    x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
    x1, y1 = min(im.width, x1 + pad), min(im.height, y1 + pad)
    if x1 <= x0 or y1 <= y0:
        return
    reg = im.crop((x0, y0, x1, y1))
    small = reg.resize((max(1, (x1 - x0) // 14), max(1, (y1 - y0) // 14)), Image.BILINEAR)
    reg = small.resize(reg.size, Image.NEAREST).filter(ImageFilter.GaussianBlur(3))
    im.paste(reg, (x0, y0))


def blur_image(src: str, out: Path, hide_words: list[str]) -> list[str]:
    """Blur sensitive lines of one screenshot. Returns a list of reasons (one per blurred line)."""
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    reasons = []
    for text, box in ocr_lines(src):
        why = classify(text, hide_words)
        if why:
            pixelate_region(im, box)
            reasons.append(why)
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out)
    return reasons


def blur_all(paths: list[str], out_dir: Path, hide_words: list[str]) -> tuple[list[str], list[list[str]]]:
    out_dir = Path(out_dir).resolve()
    outs, reasons = [], []
    for i, p in enumerate(paths, 1):
        o = out_dir / f"blur_{i:02d}.png"
        reasons.append(blur_image(p, o, hide_words))
        outs.append(str(o))
    return outs, reasons


def paint_blur(path: str, mask: Image.Image, out: str | None = None) -> str:
    """Pixelate everywhere the (nonzero) mask is set, in place unless `out` is given. Used by the hand-painting tool."""
    im = Image.open(path).convert("RGB")
    m = mask.convert("L").resize(im.size).point(lambda v: 255 if v > 10 else 0)
    box = m.getbbox()
    if not box:
        return str(path)
    small = im.resize((max(1, im.width // 14), max(1, im.height // 14)), Image.BILINEAR)
    pix = small.resize(im.size, Image.NEAREST).filter(ImageFilter.GaussianBlur(3))
    im.paste(pix, mask=m.filter(ImageFilter.MaxFilter(9)))      # grow the painted area a little
    im.save(out or path)
    return str(out or path)
