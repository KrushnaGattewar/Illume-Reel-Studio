"""Run:  python tests/test_clipmode.py   (no models needed)"""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from reelstudio.clipmode import ClipProject, Section, fit_clip, schedule, word_budget_for, write_script
from reelstudio.config import Settings
from reelstudio.llm import MockLLM
from reelstudio.tts import MockTTS


def mk(secs):
    return ClipProject(video="x.mp4", duration=secs[-1][1], language="english",
                       sections=[Section(i + 1, a, b, t) for i, (a, b, t) in enumerate(secs)])


def test_budget_scales_with_slot():
    s = Settings()
    assert word_budget_for(Section(1, 0, 6), s) > word_budget_for(Section(1, 0, 3), s) >= 2


def test_missing_onscreen_is_an_error():
    cp = mk([(0, 4, ""), (4, 8, "a b c")])
    try:
        write_script(cp, Settings(), MockLLM())
    except RuntimeError as e:
        assert "1" in str(e)
        return
    raise AssertionError("expected error")


def test_voice_starts_inside_its_slot_and_in_order():
    cp = mk([(0, 5, "one two three four five six"), (5, 10, "seven eight nine ten"), (10, 15, "eleven twelve")])
    write_script(cp, Settings(), MockLLM())
    with tempfile.TemporaryDirectory() as d:
        fit_clip(cp, Settings(), MockLLM(), MockTTS(), Path(d))
    for x in cp.sections:
        assert x.start <= x.at < x.end
    assert all(a.at + a.audio_dur / a.speed <= b.at for a, b in zip(cp.sections, cp.sections[1:]))
    assert not cp.warnings


def test_too_long_line_is_shortened_or_warned():
    cp = mk([(0, 3, "x"), (3, 6, "y")])
    cp.sections[0].narration = " ".join(["word"] * 30)
    cp.sections[1].narration = "short line"
    with tempfile.TemporaryDirectory() as d:
        fit_clip(cp, Settings(), MockLLM(), MockTTS(), Path(d))
    a = cp.sections[0]
    assert a.at + a.audio_dur / a.speed <= a.end + 0.6 or cp.warnings


if __name__ == "__main__":
    n = 0
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); n += 1; print("ok", k)
    print(f"{n} passed")
