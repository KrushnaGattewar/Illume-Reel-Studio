"""Run: python tests/test_planner.py"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from reelstudio.planner import Plan, parse, parse_local, to_clip_sections

TEXT = (ROOT / "samples" / "master_prompt_example.txt").read_text(encoding="utf-8")


def test_example_prompt():
    p = parse_local(TEXT)
    assert (p.duration, p.language, p.width, p.height, p.fps) == (45.0, "english", 1080, 1920, 30)
    assert [(s.start, s.end) for s in p.scenes] == [(0, 5), (5, 11), (11, 21), (21, 33), (33, 39), (39, 45)]
    assert p.scenes[0].voiceover.startswith("Running a restaurant is more than")
    assert "LET'S BUILD SOMETHING SMARTER." in p.scenes[5].onscreen and p.email in p.scenes[5].onscreen
    assert len(p.screenshots) == 5 and p.screenshots[3]["title"] == "Actual Tax Invoice"
    assert any("Never regenerate" in r for r in p.rules)


def test_rows_for_clip_mode():
    rows = to_clip_sections(parse_local(TEXT))
    assert len(rows) == 6 and rows[1][3].startswith("What if your entire")


def test_too_fast_voiceover_is_flagged():
    p = parse_local(TEXT)
    assert any("Scene 6" in w and "too fast" in w for w in p.warnings)


def test_freeform_needs_gemini_or_explains():
    try:
        parse("Make a nice reel about our software, 30 seconds.")
    except RuntimeError as e:
        assert "SCENE 1" in str(e)
    else:
        raise AssertionError

    class Stub:
        key = "k"
        def generate_json(self, prompt, **kw):
            return {"duration": 30, "language": "Hindi", "scenes": [
                {"id": 1, "title": "Hook", "start": 0, "end": 15, "onscreen": ["A"], "voiceover": "नमस्ते"},
                {"id": 2, "title": "CTA", "start": 15, "end": 30, "onscreen": ["B"], "voiceover": "धन्यवाद"}]}
    p = parse("Make a nice reel", Stub())
    assert p.language == "hindi" and len(p.scenes) == 2 and not p.warnings


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); print("ok", k)
