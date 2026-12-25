"""
Roadmap 28 O: a letter shown to the candidate as page images with a watermark, never as text or a PDF.

  page_count(html)           the letter's pages (the PDF is made once per letter text and kept in memory)
  page_png(html, i, mark)    page i as a PNG with `mark` (name, phone ending, time) drawn across it
"""
from __future__ import annotations

import hashlib
import io
import threading
from collections import OrderedDict

from PIL import Image, ImageDraw, ImageFont

SCALE = 1.6
_cache: OrderedDict = OrderedDict()
_lock = threading.Lock()
MAX_CACHED = 40


def _render(key: str, make) -> list[Image.Image]:
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(make())
    imgs = [doc[i].render(scale=SCALE).to_pil().convert("RGB") for i in range(len(doc))]
    doc.close()
    with _lock:
        _cache[key] = imgs
        while len(_cache) > MAX_CACHED:
            _cache.popitem(last=False)
    return imgs


def _pages(html: str) -> list[Image.Image]:
    from app.services import document_service
    return _render("h:" + hashlib.sha256(html.encode("utf-8")).hexdigest(), lambda: document_service.html_to_pdf(html))


def pdf_pages(pdf: bytes) -> list[Image.Image]:
    """28 R: the pages of a PDF (an uploaded agreement) as images."""
    return _render("p:" + hashlib.sha256(pdf).hexdigest(), lambda: pdf)


def page_count(html: str) -> int:
    return len(_pages(html))


_FONT_FILES: dict = {}


def _font_file(script: str) -> str | None:
    """A TrueType file for the script: Latin (reportlab's Vera, else DejaVu / Arial), Devanagari, Arabic."""
    if script in _FONT_FILES:
        return _FONT_FILES[script]
    import os
    found = None
    try:
        from app.services.payslip_pdf import FONT_DIR
        names = sorted(os.listdir(FONT_DIR))
    except Exception:  # noqa: BLE001
        FONT_DIR, names = "", []
    if script == "deva":
        found = next((os.path.join(FONT_DIR, f) for f in names if "devanagari" in f.lower() and "regular" in f.lower()), None)
    elif script == "arab":
        found = next((os.path.join(FONT_DIR, f) for f in names if "arabic" in f.lower() and "regular" in f.lower()), None)
    if found is None:
        try:
            import reportlab
            vera = os.path.join(os.path.dirname(reportlab.__file__), "fonts", "Vera.ttf")
            found = vera if os.path.exists(vera) else None
        except ImportError:
            found = None
    if found is None:
        for name in ("DejaVuSans.ttf", "arial.ttf", "Arial.ttf"):
            try:
                ImageFont.truetype(name, 10)
                found = name
                break
            except OSError:
                continue
    _FONT_FILES[script] = found
    return found


def _script(ch: str) -> str:
    o = ord(ch)
    if 0x0900 <= o <= 0x097F or 0xA8E0 <= o <= 0xA8FF:
        return "deva"
    if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0xFB50 <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF:
        return "arab"
    return "latn"


def _font(size: int, script: str = "latn"):
    f = _font_file(script) or _font_file("latn")
    try:
        return ImageFont.truetype(f, size) if f else ImageFont.load_default()
    except OSError:
        return ImageFont.load_default()


def _runs(text: str) -> list[tuple[str, str]]:
    """The text cut where the script changes (spaces and digits stay with the run they are in)."""
    out: list[list] = []
    for ch in text:
        sc = _script(ch)
        if out and (sc == out[-1][1] or (sc == "latn" and not ch.isalpha())):
            out[-1][0] += ch
        else:
            out.append([ch, sc])
    return [(t, sc) for t, sc in out]


def draw_text(d, xy, text: str, size: int, fill) -> None:
    """28 R: text in any of the three scripts (a name in Hindi, the rest in English) with the right font each."""
    x, y = xy
    for part, sc in _runs(text):
        f = _font(size, sc)
        d.text((x, y), part, font=f, fill=fill)
        x += f.getlength(part)


def text_width(text: str, size: int) -> float:
    return sum(_font(size, sc).getlength(part) for part, sc in _runs(text))


def watermark(img: Image.Image, mark: str) -> Image.Image:
    """`mark` repeated diagonally across the page (light) and once along the bottom (clear)."""
    base = img.convert("RGBA")
    w, h = base.size
    layer = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    size = max(18, w // 40)
    step_y = max(120, h // 9)
    text = f"{mark}    "
    for y in range(0, h * 2, step_y):
        draw_text(d, ((y // step_y) % 2 * 160, y), text * 3, size, (200, 30, 30, 46))
    layer = layer.rotate(30, resample=Image.BICUBIC, center=(w, h))
    layer = layer.crop((w // 2, h // 2, w // 2 + w, h // 2 + h))
    out = Image.alpha_composite(base, layer)
    d2 = ImageDraw.Draw(out)
    fs = max(14, w // 60)
    line = f"Confidential: for {mark}. Not for sharing."
    while fs > 9 and text_width(line, fs) > w - 24:   # 68: the whole line on a narrow picture
        fs -= 1
    d2.rectangle((0, h - fs * 2 - 8, w, h), fill=(255, 255, 255, 230))
    draw_text(d2, (12, h - fs * 2), line, fs, (150, 20, 20, 255))
    return out.convert("RGB")


def page_png(html: str, i: int, mark: str) -> bytes:
    pages = _pages(html)
    if not 0 <= i < len(pages):
        from fastapi import HTTPException
        raise HTTPException(404, "No such page")
    buf = io.BytesIO()
    watermark(pages[i], mark).save(buf, "PNG", optimize=True)
    return buf.getvalue()


def pdf_page_count(pdf: bytes) -> int:
    return len(pdf_pages(pdf))


def pdf_page_png(pdf: bytes, i: int, mark: str) -> bytes:
    """28 R: page i of a PDF as a PNG with the viewer's watermark."""
    pages = pdf_pages(pdf)
    if not 0 <= i < len(pages):
        from fastapi import HTTPException
        raise HTTPException(404, "No such page")
    buf = io.BytesIO()
    watermark(pages[i], mark).save(buf, "PNG", optimize=True)
    return buf.getvalue()
