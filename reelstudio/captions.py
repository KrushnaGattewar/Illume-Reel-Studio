"""ASS subtitles: chunked captions that follow the narration, plus the end-card text."""
from __future__ import annotations

import math

from .config import Brand, DEFAULT_CTA, Settings
from .schema import Project


def _t(sec: float) -> str:
    sec = max(0.0, sec)
    h, m, s = int(sec // 3600), int(sec % 3600 // 60), sec % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _bgr(hex_color: str) -> str:
    c = hex_color.lstrip("#")
    return f"&H00{c[4:6]}{c[2:4]}{c[0:2]}".upper()


def chunk_words(text: str, per_chunk: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    n = max(1, math.ceil(len(words) / per_chunk))
    size = math.ceil(len(words) / n)
    chunks = [" ".join(words[i:i + size]) for i in range(0, len(words), size)]
    return [c.rstrip(".,।;:") for c in chunks]


def build_ass(p: Project, s: Settings, brand: Brand) -> str:
    W, H = s.width, s.height
    hdr = (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
        "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,"
        "MarginV,Encoding\n"
        f"Style: Cap,{s.caption_font},{s.caption_size},{_bgr(s.caption_color)},&H000000FF,&H00000000,&H78000000,-1,0,0,0,100,100,0,0,1,6,2,2,80,80,{s.caption_margin_v},1\n"
        f"Style: Brand,{s.caption_font},104,{_bgr(brand.text)},&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,60,60,0,1\n"
        f"Style: Cta,{s.caption_font},68,{_bgr(brand.accent)},&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,80,80,0,1\n"
        f"Style: Sub,{s.caption_font},46,&H00DDDDDD,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,80,80,0,1\n\n"
        "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
    )
    ev = []
    for sh in p.shots:
        chunks = chunk_words(sh.narration, s.caption_words_per_chunk)
        if not chunks:
            continue
        narr = sh.audio_dur / sh.speed
        weights = [max(1, len(c)) for c in chunks]
        tot = sum(weights)
        t0 = sh.start + s.lead
        for c, w in zip(chunks, weights):
            d = narr * w / tot
            text = r"{\fad(70,70)\fscx92\fscy92\t(0,140,\fscx100\fscy100)}" + c
            ev.append(f"Dialogue: 0,{_t(t0)},{_t(t0 + d)},Cap,,0,0,0,,{text}")
            t0 += d

    end_start = sum(sh.dur for sh in p.shots)
    end_stop = end_start + p.end_card_dur
    cx = W // 2
    has_logo = bool(brand.logo_path)
    name_y = int(H * (0.62 if has_logo else 0.42))     # the logo already carries the company name
    if not has_logo:
        ev.append(f"Dialogue: 1,{_t(end_start)},{_t(end_stop)},Brand,,0,0,0,,{{\\an5\\pos({cx},{name_y})\\fad(250,0)}}{brand.company}")
    cta = p.card.get("cta") or DEFAULT_CTA[p.language].format(company=brand.company)
    ev.append(f"Dialogue: 1,{_t(end_start + 0.3)},{_t(end_stop)},Cta,,0,0,0,,{{\\an5\\pos({cx},{name_y + (40 if has_logo else 170)})\\fad(250,0)}}{cta}")
    if brand.contact:
        ev.append(f"Dialogue: 1,{_t(end_start + 0.5)},{_t(end_stop)},Sub,,0,0,0,,{{\\an5\\pos({cx},{name_y + (160 if has_logo else 290)})\\fad(250,0)}}{brand.contact}")
    return hdr + "\n".join(ev) + "\n"


def stage_fonts(s, workdir):
    import shutil
    from pathlib import Path
    files=[f for f in (s.font_files or []) if Path(f).exists()]
    if not files:
        return ''
    d=Path(workdir)/'fonts'; d.mkdir(parents=True, exist_ok=True)
    for f in files:
        shutil.copy(f, d/Path(f).name)
    return ':fontsdir=fonts'
