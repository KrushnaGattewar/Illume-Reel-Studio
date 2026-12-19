"""Fit-engine and helper tests. Run:  python tests/test_fit.py   (no AI models needed)"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelstudio.captions import chunk_words
from reelstudio.config import Settings
from reelstudio.fit import fit, word_budget
from reelstudio.llm import MockLLM, invented_numbers
from reelstudio.pipeline import build_project, make_audio_ensurer
from reelstudio.tts import MockTTS

CARD = {"company": "Example Co", "project_name": "Order Manager",
        "key_features": ["Live order tracking", "Inventory alerts"], "result": "", "cta": ""}


def run(language="hinglish", verbose=False, **kw):
    s = Settings(language=language, **kw)
    llm = MockLLM(verbose)
    p = build_project(CARD, ["a.png", "b.png", "c.png"], s, llm, log=lambda *_: None)
    with tempfile.TemporaryDirectory() as d:
        fit(p, s, llm, make_audio_ensurer(MockTTS(), Path(d), lambda *_: None), lambda *_: None)
    return p, s


def test_normal_script_lands_in_window():
    for lang in ("english", "hindi", "hinglish", "hinglish_hindi"):
        p, s = run(lang)
        assert s.min_seconds <= p.total <= s.max_seconds, (lang, p.total)
        assert not p.warnings, p.warnings


def test_too_long_script_is_shortened():
    p, s = run(verbose=True)
    assert p.total <= s.max_seconds, p.total
    assert all(sh.speed <= s.max_speedup for sh in p.shots)


def test_too_short_script_is_padded():
    p, s = run(n_shots=5)
    assert p.total >= s.min_seconds or p.warnings, (p.total, p.warnings)


def test_timeline_has_no_overlap_and_is_contiguous():
    p, s = run()
    for a, b in zip(p.shots, p.shots[1:]):
        assert abs(a.start + a.dur - b.start) < 1e-6
    assert abs(p.shots[-1].start + p.shots[-1].dur + p.end_card_dur - p.total) < 1e-6
    for sh in p.shots:  # narration must fit inside its own shot
        assert s.lead + sh.audio_dur / sh.speed <= sh.dur + 1e-6


def test_speedup_is_capped():
    # 7 shots x 2.5 s minimum + 3 s end card = 20.5 s, so a 14 s limit is impossible
    p, s = run(verbose=True, target_seconds=12, max_seconds=14, min_seconds=10)
    assert all(sh.speed <= s.max_speedup + 1e-9 for sh in p.shots)
    assert p.total > s.max_seconds and p.warnings  # impossible target -> must warn, not cheat


def test_word_budget_scales_with_target():
    a, _ = word_budget(Settings(target_seconds=30))
    b, _ = word_budget(Settings(target_seconds=45))
    assert b > a


def test_invented_numbers_detected():
    assert invented_numbers("हमने 500 clients को serve किया", CARD) == ["500"]
    assert invented_numbers("Live order tracking", CARD) == []


def test_chunking_balanced():
    assert chunk_words("one two three four five six seven", 4) == ["one two three four", "five six seven"]
    assert chunk_words("क्या आपका business हर दिन मुश्किल होता जा रहा है?", 4)[-1].endswith("है?")


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("PASS", name)
            except AssertionError as e:
                fails += 1
                print("FAIL", name, e)
    sys.exit(1 if fails else 0)
