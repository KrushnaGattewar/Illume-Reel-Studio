"""Brand kit: one place for an organization's look and sound (colours, fonts, logo, music, effects, defaults).

A kit is a folder  brandkits/<name>/brand.json  plus the files it uses (logo, fonts, music). The built-in kit is the
default look (orange accent), so nothing changes until another kit is chosen. Kits are kept per organization; no project is ever saved.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

KITS_DIR = Path("brandkits")
FIELDS = ("name", "company", "contact", "cta", "accent", "dark_bg", "light_bg", "font_heading", "font_body",
          "font_files", "caption_font", "caption_size", "caption_color", "logo", "music", "music_volume",
          "sfx", "sfx_volume", "voice", "language")


def norm_hex(c: str, default: str = "#000000") -> str:
    """Any colour the page may hand over ('#abc', '#aabbcc', 'rgb(1,2,3)', 'rgba(1, 2, 3, 0.5)') -> '#RRGGBB'."""
    c = (c or "").strip()
    m = re.match(r"rgba?\(\s*([\d.]+)\s*[, ]\s*([\d.]+)\s*[, ]\s*([\d.]+)", c, re.I)
    if m:
        return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(float(v))))) for v in m.groups())
    h = c.lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{3}", h):
        h = "".join(ch * 2 for ch in h)
    if re.fullmatch(r"[0-9a-fA-F]{6}", h):
        return "#" + h.upper()
    return default


def _rgb(h: str) -> tuple[int, int, int]:
    h = norm_hex(h).lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return 0, 0, 0


def _hex(c) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in c)


def mix(a: str, b: str, t: float) -> str:
    """t=0 -> a, t=1 -> b."""
    ca, cb = _rgb(a), _rgb(b)
    return _hex([ca[i] * (1 - t) + cb[i] * t for i in range(3)])


def font_family(path: str) -> str:
    """The family name stored inside a font file (what CSS and the caption engine need)."""
    try:
        from PIL import ImageFont
        return ImageFont.truetype(str(path), 40).getname()[0]
    except Exception:  # noqa: BLE001
        return Path(path).stem


@dataclass
class BrandKit:
    name: str = "Default (built-in)"
    company: str = "Your Company"
    contact: str = ""
    cta: str = ""                       # empty = the standard call to action
    accent: str = "#FA7416"
    dark_bg: str = "#190E0A"
    light_bg: str = "#FFF0E2"
    font_heading: str = ""              # family name; empty = first font file, else the default font
    font_body: str = ""
    font_files: list = field(default_factory=list)   # .ttf / .otf files
    caption_font: str = ""              # empty = heading font, else the system default
    caption_size: int = 70
    caption_color: str = "#FFFFFF"
    logo: str = ""                      # empty = the default logo
    music: str = ""
    music_volume: float = 0.30
    sfx: bool = True
    sfx_volume: float = 1.0
    voice: str = ""
    language: str = ""
    folder: str = ""                    # where the kit was loaded from (not saved)

    def __post_init__(self):
        self.accent = norm_hex(self.accent, "#FA7416")
        self.dark_bg = norm_hex(self.dark_bg, "#190E0A")
        self.light_bg = norm_hex(self.light_bg, "#FFF0E2")
        self.caption_color = norm_hex(self.caption_color, "#FFFFFF")

    # ------------------------------------------------------------ derived
    def families(self) -> list[str]:
        return [font_family(f) for f in self.font_files if Path(f).exists()]

    def heading(self) -> str:
        fam = self.families()
        return self.font_heading or (fam[0] if fam else "")

    def body(self) -> str:
        fam = self.families()
        return self.font_body or (fam[-1] if fam else "") or self.heading()

    def accent2(self) -> str:
        return mix(self.accent, "#FFFFFF", 0.32)

    def rgb_csv(self) -> str:
        return ",".join(str(v) for v in _rgb(self.accent))

    # ------------------------------------------------------------ applying it
    def apply_settings(self, s) -> None:
        """Caption font / size / colour onto a Settings object (fonts folder is the kit's)."""
        s.caption_size = int(self.caption_size)
        s.caption_color = self.caption_color
        fam = self.caption_font or self.heading()
        if fam:
            s.caption_font = fam
        s.font_files = [str(Path(f).resolve()) for f in self.font_files if Path(f).exists()]
        s.music_volume = float(self.music_volume)

    def brand(self, company: str = ""):
        from .config import Brand
        b = Brand(company=company or self.company)
        b.primary, b.accent, b.contact = self.dark_bg, self.accent, self.contact
        if self.logo and Path(self.logo).exists():
            b.logo_path = self.logo
        return b

    def stage_css(self) -> str:
        """CSS that re-colours and re-fonts the animated scenes for this kit (empty-safe)."""
        a, a2, d, l = self.accent, self.accent2(), self.dark_bg, self.light_bg
        ar = self.rgb_csv()
        light_acc = mix(a, "#000000", 0.12)
        css = [f":root{{--accent:{a};--accent2:{a2}}}",
               f"body.dark{{--bg1:{mix(d, '#000000', .35)};--bg2:{d};--surf:{mix(d, '#FFFFFF', .05)};"
               f"--surf2:{mix(d, '#FFFFFF', .10)};--line:rgba({ar},.38);--glow:rgba({ar},.30)}}",
               f"body.light{{--bg1:{mix(l, '#FFFFFF', .6)};--bg2:{l};--surf2:{mix(l, '#FFFFFF', .5)};"
               f"--accent:{light_acc};--line:rgba({ar},.45);--glow:rgba({ar},.18)}}"]
        for i, f in enumerate(self.font_files):
            if Path(f).exists():
                css.append(f'@font-face{{font-family:"{font_family(f)}";src:url("assets/fonts/{i}{Path(f).suffix.lower()}");'
                           "font-weight:100 900}")
        fb = ',"Inter","Segoe UI","Nirmala UI","Noto Sans Devanagari","FreeSans",sans-serif'
        if self.body():
            css.append(f'html,body{{font-family:"{self.body()}"{fb}}}')
        if self.heading():
            css.append(f'.h1,.h2,.tag,.pill,.chip{{font-family:"{self.heading()}"{fb}}}')
        return "\n".join(css)

    def copy_fonts(self, work: Path) -> None:
        d = Path(work) / "assets" / "fonts"
        d.mkdir(parents=True, exist_ok=True)
        for i, f in enumerate(self.font_files):
            if Path(f).exists():
                shutil.copy(f, d / f"{i}{Path(f).suffix.lower()}")

    # ------------------------------------------------------------ files
    def to_json(self) -> dict:
        return {k: getattr(self, k) for k in FIELDS}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "kit").lower()).strip("-") or "kit"


def list_kits(root: Path | str = KITS_DIR) -> list[str]:
    root = Path(root)
    return sorted(p.parent.name for p in root.glob("*/brand.json")) if root.exists() else []


def load_kit(name_or_path: str | None, root: Path | str = KITS_DIR) -> BrandKit:
    """A kit name (folder in brandkits/), a path to a kit folder or brand.json, or empty/'built-in' for the default kit."""
    if not name_or_path or str(name_or_path).lower().startswith(("default (built-in)", "built-in")):
        return BrandKit()
    p = Path(name_or_path)
    f = p if p.suffix == ".json" else (p / "brand.json" if p.is_dir() else Path(root) / name_or_path / "brand.json")
    if not f.exists():
        raise FileNotFoundError(f"Brand kit not found: {name_or_path}")
    data = json.loads(f.read_text(encoding="utf-8"))
    base = f.parent
    kit = BrandKit(**{k: v for k, v in data.items() if k in FIELDS})
    kit.folder = str(base)

    def res(x):
        return str((base / x).resolve()) if x and not Path(x).is_absolute() else x
    kit.logo, kit.music = res(kit.logo), res(kit.music)
    kit.font_files = [res(x) for x in kit.font_files]
    return kit


def save_kit(kit: BrandKit, root: Path | str = KITS_DIR) -> Path:
    """Copies the kit's files into brandkits/<name>/ and writes brand.json (paths relative to that folder)."""
    d = Path(root) / slug(kit.name)
    d.mkdir(parents=True, exist_ok=True)
    out = kit.to_json()

    def put(src: str, sub: str = "") -> str:
        if not src or not Path(src).exists():
            return ""
        dst = d / sub / Path(src).name if sub else d / Path(src).name
        dst.parent.mkdir(parents=True, exist_ok=True)
        if Path(src).resolve() != dst.resolve():
            shutil.copy(src, dst)
        return str(dst.relative_to(d)).replace("\\", "/")
    out["logo"] = put(kit.logo)
    out["music"] = put(kit.music)
    out["font_files"] = [r for r in (put(f, "fonts") for f in kit.font_files) if r]
    (d / "brand.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    return d
