"""Still-image canvases: blurred-background fit for landscape screenshots, cover for phone screens, end card."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps


def _load_rgb(path: str) -> Image.Image:
    im = ImageOps.exif_transpose(Image.open(path))
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im)
    return im.convert("RGB")


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def make_canvas(src: str, out: Path, W: int, H: int, mode: str = "auto") -> str:
    im = _load_rgb(src)
    aspect = im.width / im.height
    if mode == "auto":
        mode = "cover" if aspect < 0.62 else "blur_fit"
    if mode == "cover":
        ImageOps.fit(im, (W, H), Image.LANCZOS, centering=(0.5, 0.3)).save(out)
        return mode

    bg = ImageOps.fit(im, (W, H), Image.LANCZOS)
    bg = bg.filter(ImageFilter.GaussianBlur(45))
    bg = ImageEnhance.Brightness(bg).enhance(0.5)

    margin = 64
    box_w, box_h = W - 2 * margin, int(H * 0.62)
    scale = min(box_w / im.width, box_h / im.height)
    fw, fh = max(1, int(im.width * scale)), max(1, int(im.height * scale))
    fg = im.resize((fw, fh), Image.LANCZOS)

    radius = 28
    mask = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, fw - 1, fh - 1), radius, fill=255)
    x, y = (W - fw) // 2, int(H * 0.44 - fh / 2)

    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((x, y + 18, x + fw, y + fh + 18), radius, fill=(0, 0, 0, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(26))
    bg = Image.alpha_composite(bg.convert("RGBA"), shadow).convert("RGB")
    bg.paste(fg, (x, y), mask)
    bg.save(out)
    return mode


def end_card_image(out: Path, W: int, H: int, primary: str, accent: str, logo_path: str | None) -> None:
    """Gradient background (+ logo). Text is drawn later with libass so Devanagari shapes correctly."""
    top, bot = _hex(primary), _hex(accent)
    grad = Image.new("RGB", (1, H))
    for yy in range(H):
        t = (yy / (H - 1)) ** 1.6 * 0.55
        grad.putpixel((0, yy), tuple(int(top[i] * (1 - t) + bot[i] * t) for i in range(3)))
    img = grad.resize((W, H))
    if logo_path and Path(logo_path).exists():
        logo = Image.open(logo_path).convert("RGBA")
        lw = int(W * 0.46)
        logo = logo.resize((lw, int(logo.height * lw / logo.width)), Image.LANCZOS)
        img = img.convert("RGBA")
        img.alpha_composite(logo, ((W - lw) // 2, int(H * 0.20)))
        img = img.convert("RGB")
    img.save(out)
