"""Master prompt -> a plan the person can check and edit.

A master prompt describes the whole reel: specs, scenes with time slots, on-screen text, voiceover, screenshots,
brand, rules. `parse_local` reads the structured layout without any AI. `parse_with_gemini` handles free-form
prompts (text only is sent, never images). The plan is plain JSON; `to_clip_sections` turns it into the sections
the premade-clip mode already knows how to voice.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

QUOTE = r'["“]([^"”]+)["”]'
LANGS = {"english": "english", "hindi": "hindi", "hinglish": "hinglish"}


@dataclass
class Scene:
    id: int
    title: str
    start: float
    end: float
    onscreen: list[str] = field(default_factory=list)
    voiceover: str = ""
    visual: str = ""


@dataclass
class Plan:
    duration: float = 0.0
    language: str = "english"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    brand: str = ""
    email: str = ""
    scenes: list[Scene] = field(default_factory=list)
    screenshots: list[dict] = field(default_factory=list)       # [{"n":1,"title":..., "desc":...}]
    rules: list[str] = field(default_factory=list)
    music_notes: list[str] = field(default_factory=list)
    voice_notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    @staticmethod
    def from_dict(d: dict) -> "Plan":
        sc = [Scene(**{k: v for k, v in x.items() if k in Scene.__dataclass_fields__}) for x in d.get("scenes", [])]
        d = {k: v for k, v in d.items() if k in Plan.__dataclass_fields__ and k != "scenes"}
        return Plan(scenes=sc, **d)


# ---------------------------------------------------------------- local parser (no AI)
def _bullets_after(text: str, heading: str) -> list[str]:
    m = re.search(heading + r"[^\n]*\n((?:\s*-\s*.+\n?|\s*\n)+)", text, re.I)
    return [b.strip("- ").strip() for b in (m.group(1).splitlines() if m else []) if b.strip().startswith("-")]


def parse_local(text: str) -> Plan:
    p = Plan()
    if m := re.search(r"Duration:\s*(\d+(?:\.\d+)?)", text, re.I):
        p.duration = float(m.group(1))
    if m := re.search(r"Language:\s*([A-Za-z]+)", text, re.I):
        p.language = LANGS.get(m.group(1).lower(), "english")
    if m := re.search(r"(\d{3,4})\s*[×x]\s*(\d{3,4})", text):
        p.width, p.height = int(m.group(1)), int(m.group(2))
    if m := re.search(r"Frame rate:\s*(\d+)", text, re.I):
        p.fps = int(m.group(1))
    if m := re.search(r"^Brand:\s*(.+)$", text, re.M):
        p.brand = m.group(1).strip().title()
    if m := re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text):
        p.email = m.group(0)
    p.rules = [r for r in _bullets_after(text, r"CRITICAL SCREENSHOT RULES")]
    p.music_notes = _bullets_after(text, r"Background music:")
    p.voice_notes = _bullets_after(text, r"Voice characteristics:")

    # screenshots: "Screenshot 1:\nDining Table Management — show table cards..."
    for m in re.finditer(r"Screenshot\s+(\d+):\s*\n\s*(.+?)\s+[—-]\s+(.+)", text):
        p.screenshots.append({"n": int(m.group(1)), "title": m.group(2).strip(), "desc": m.group(3).strip().rstrip(".")})

    # scenes
    heads = list(re.finditer(r"^SCENE\s+(\d+)\s*[—–-]\s*(.+?)\s*\((\d+(?:\.\d+)?)\s*[–-]\s*(\d+(?:\.\d+)?)\s*SEC\)", text, re.M))
    for i, h in enumerate(heads):
        end_pos = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        block = text[h.end():end_pos]
        block = re.split(r"\n\s*\d\.\s+[A-Z][A-Z &]+\n|\nFINAL CREATIVE", block)[0]      # stop at the next numbered section
        sc = Scene(int(h.group(1)), h.group(2).strip().title(), float(h.group(3)), float(h.group(4)))
        vo = re.search(r"Voiceover:\s*\n?(.*?)(?:\n\s*\n(?=[A-Z][^\n]*:)|\Z)", block, re.S)
        if vo:
            sc.voiceover = " ".join(re.findall(QUOTE, vo.group(1), re.S)).strip()
        pre = block[:vo.start()] if vo else block
        for m in re.finditer(QUOTE + r"|CONTACT:\s*\n\s*(\S+@\S+)", pre):      # quoted text and the contact email, in order
            t = (m.group(1) or m.group(2) or "").strip()
            if t and t not in sc.onscreen:
                sc.onscreen.append(t)
        sc.onscreen += [f.title() for f in re.findall(r"Feature\s+\d+:\s*\n\s*([A-Z][A-Z &]+)\s*\n", pre)]
        if re.search(r"ACTUAL SOFTWARE|SCREENSHOT", h.group(2), re.I):
            sc.onscreen += [x["title"] for x in p.screenshots]
        vis = re.search(r"Visual:\s*\n(.*?)(?:\n\s*\n[A-Z][\w -]*:|\Z)", pre, re.S)
        sc.visual = " ".join(vis.group(1).split()) if vis else ""
        p.scenes.append(sc)
    validate(p)
    return p


# ---------------------------------------------------------------- Gemini (free-form prompts; text only)
PLAN_PROMPT = (
    "Read this master prompt for a promotional video and extract a plan. Use ONLY what is written; do not invent "
    "scenes, text or voiceover. If a scene has no voiceover written, leave voiceover empty. Return JSON: "
    '{"duration":45,"language":"english|hindi|hinglish","brand":"","email":"","scenes":[{"id":1,"title":"","start":0,'
    '"end":5,"onscreen":["text shown"],"voiceover":"","visual":"one sentence"}],'
    '"screenshots":[{"n":1,"title":"","desc":""}],"rules":[""],"music_notes":[""],"voice_notes":[""]}\n\nPROMPT:\n'
)


def parse_with_gemini(client, text: str) -> Plan:
    d = client.generate_json(PLAN_PROMPT + text, purpose="read master prompt")
    p = Plan.from_dict(d)
    p.language = LANGS.get(str(p.language).lower(), "english")
    validate(p)
    return p


def parse(text: str, client=None) -> Plan:
    """Structured prompts are read locally. Free-form ones need Gemini (if given); otherwise a clear message."""
    p = parse_local(text)
    if len(p.scenes) >= 2:
        return p
    if client is not None and getattr(client, "key", ""):
        return parse_with_gemini(client, text)
    raise RuntimeError("I could not find scenes in this prompt. Use headings like 'SCENE 1 — NAME (0–5 SEC)' with "
                       "'On-screen text:' and 'Voiceover:' lines (see samples/master_prompt_example.txt), or connect "
                       "Gemini so free-form prompts can be read.")


# ---------------------------------------------------------------- checks + conversion
def validate(p: Plan, words_per_sec: float = 2.5) -> None:
    p.warnings = []
    if not p.scenes:
        p.warnings.append("No scenes found.")
        return
    prev = 0.0
    for s in p.scenes:
        if s.end <= s.start:
            p.warnings.append(f"Scene {s.id}: end must be after start.")
        if s.start < prev - 0.01:
            p.warnings.append(f"Scene {s.id} overlaps the one before it.")
        elif s.start > prev + 0.01:
            p.warnings.append(f"Gap of {s.start - prev:.1f}s before scene {s.id}.")
        prev = max(prev, s.end)
        words = len(s.voiceover.split())
        room = s.end - s.start - 0.4
        if words and words / max(room, 0.5) > words_per_sec * 1.1:
            p.warnings.append(f"Scene {s.id}: {words} words in {s.end - s.start:.0f}s is too fast "
                              f"(about {int(room * words_per_sec)} fit). The voice line may be shortened.")
        if not s.voiceover and s.id != 0:
            p.warnings.append(f"Scene {s.id} has no voiceover line (it will be silent unless you add one).")
    if p.duration and abs(prev - p.duration) > 0.5:
        p.warnings.append(f"Scenes end at {prev:.0f}s but the prompt says {p.duration:.0f}s.")


def join_onscreen(items: list[str]) -> str:
    """Items as one editable string: each ends with . ? or ! (emails are left alone)."""
    return " ".join(t if ("@" in t or t[-1:] in ".?!") else t + "." for t in items)


def split_onscreen(text: str, original: list[str]) -> list[str]:
    """Inverse of join_onscreen. Untouched text gives back the original items exactly."""
    if text.strip() == join_onscreen(original):
        return list(original)
    parts = [x.strip() for x in re.split(r"(?<=[.?!])\s+", text.strip()) if x.strip()]
    return [x[:-1] if (x.endswith(".") and "@" in x) else x for x in parts] or list(original)


def to_clip_sections(p: Plan) -> list[list]:
    """Rows [start, end, on-screen text, narration] for the premade-clip mode (voiceover taken from the prompt)."""
    return [[s.start, s.end, join_onscreen(s.onscreen), s.voiceover] for s in p.scenes]


def summary(p: Plan) -> str:
    lines = [f"{p.brand or 'Brand ?'}: {p.duration:.0f}s, {p.width}x{p.height}, {p.fps} fps, language {p.language}"
             + (f", contact {p.email}" if p.email else ""),
             f"{len(p.scenes)} scenes, {len(p.screenshots)} screenshots described"]
    if p.rules:
        lines.append("Rules kept: " + "; ".join(p.rules[:3]) + ("..." if len(p.rules) > 3 else ""))
    lines += ["WARNING: " + w for w in p.warnings]
    return "\n".join(lines)
