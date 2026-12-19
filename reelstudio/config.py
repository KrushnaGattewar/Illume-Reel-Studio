"""Settings, brand and language definitions."""
from __future__ import annotations

import platform
from dataclasses import dataclass, field


def default_caption_font() -> str:
    # Nirmala UI ships with Windows and covers both Devanagari and Latin.
    return "Nirmala UI" if platform.system() == "Windows" else "FreeSans"


@dataclass
class Settings:
    language: str = "hinglish"          # english | hindi | hinglish | hinglish_hindi
    target_seconds: float = 40.0
    min_seconds: float = 30.0
    max_seconds: float = 45.0
    words_per_sec: float = 2.5          # measured 2.1-3.2 with Indus Pocket TTS
    n_shots: int = 7
    fps: int = 30
    width: int = 1080
    height: int = 1920
    lead: float = 0.25                  # silence before narration inside a shot
    gap: float = 0.45                   # breathing room after narration
    min_shot: float = 2.5
    end_card: float = 3.0
    xfade: float = 0.25
    max_speedup: float = 1.08           # never speed speech up more than 8 %
    caption_font: str = field(default_factory=default_caption_font)
    caption_size: int = 70
    caption_color: str = "#FFFFFF"
    caption_margin_v: int = 380         # keeps captions above Instagram's UI
    caption_words_per_chunk: int = 4
    music_volume: float = 0.30
    duck_threshold: float = 0.012       # lower = music ducks more readily under quiet speech
    duck_ratio: float = 14.0
    duck_release_ms: int = 450
    fonts_dir: str | None = None
    font_files: list = field(default_factory=list)    # brand-kit fonts for the caption engine


@dataclass
class Brand:
    company: str = "Your Company"
    primary: str = "#190E0A"            # background of end card (dark brown-black)
    accent: str = "#FA7416"
    text: str = "#FFFFFF"
    logo_path: str | None = str(__import__("pathlib").Path(__file__).resolve().parent.parent / "assets" / "logo_default.png")
    contact: str = ""


# Language rules injected into the LLM prompt.
LANG_RULES = {
    "english": (
        "Language: clear, natural, professional Indian-English. Short spoken sentences.\n"
        'Example: "Is managing your business getting harder? Make daily operations simple and fast."'
    ),
    "hindi": (
        "Language: शुद्ध, सरल, बोलचाल की हिंदी in Devanagari script only. Use Hindi words, not English ones,\n"
        "wherever a common Hindi word exists. Write unavoidable tech terms in Devanagari too (डैशबोर्ड, ऐप).\n"
        'No Roman letters except the company name.\n'
        'Example: "क्या आपका कारोबार संभालना मुश्किल हो रहा है? अब रोज़ का काम बनाइए आसान और तेज़।"'
    ),
    "hinglish": (
        "Language: natural Hinglish. Write Hindi words in Devanagari and English/tech words in Roman letters,\n"
        'like: "क्या आपका business management मुश्किल हो रहा है?"'
    ),
    "hinglish_hindi": (
        "Language: Hindi-heavy Hinglish. Write in Devanagari with Hindi words wherever a common Hindi word\n"
        "exists. Keep English (Roman letters) ONLY for tech terms people really say in English, such as\n"
        '"dashboard", "app", "software", "report", "website". About 80% Hindi words, 20% English.\n'
        'Example: "क्या आपके कारोबार का हिसाब-किताब संभालना मुश्किल हो रहा है? अब पाइए सारी जानकारी एक ही dashboard पर।"'
    ),
}

DEFAULT_CTA = {
    "english": "Contact us today, or comment below.",
    "hindi": "आज ही संपर्क करें या नीचे कमेंट करें।",
    "hinglish": "आज ही contact करें या नीचे comment करें।",
    "hinglish_hindi": "आज ही संपर्क करें या नीचे comment करें।",
}


def roles_for(n: int) -> list[str]:
    if n < 5:
        raise ValueError("A reel needs at least 5 shots")
    return ["hook", "problem", "project"] + ["feature"] * (n - 5) + ["benefit", "cta"]


def roles_for_screens(n_screens: int) -> list[str]:
    """One line per screenshot: hook, then each screenshot in order (first one introduces the project), benefit, cta."""
    return ["hook", "project"] + ["feature"] * (n_screens - 1) + ["benefit", "cta"]
