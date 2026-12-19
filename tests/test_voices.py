"""Voice registry tests (no models needed). Run:  python tests/test_voices.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from reelstudio.tts import MockTTS
from reelstudio.voices import ParlerTTS, default_voice_id, get_voice, list_voices, make_tts, preview


def test_registry_has_both_genders():
    assert {"male", "female"} <= {v.gender for v in list_voices()}


def test_default_voice_is_rani_and_valid():
    assert default_voice_id() == "parler_rani"
    assert default_voice_id() in {v.id for v in list_voices()}


def test_gender_filter():
    assert all(v.gender == "female" for v in list_voices("female"))
    assert all(v.gender == "male" for v in list_voices("male"))
    assert len(list_voices()) > len(list_voices("male"))


def test_unknown_voice_gives_clear_error():
    try:
        get_voice("nope")
    except KeyError as e:
        assert "Available" in str(e)
    else:
        raise AssertionError("expected KeyError")


def test_factory_is_lazy_and_names_are_distinct():
    a, b = make_tts("parler_rohit"), make_tts("parler_divya")      # must not load a model
    assert isinstance(a, ParlerTTS) and a.name != b.name           # audio cache keys differ per voice
    assert make_tts("mock").name == "mock"


def test_preview_is_cached():
    with tempfile.TemporaryDirectory() as d:
        tts = MockTTS()
        p1 = preview(tts, "hinglish", d)
        m1 = p1.stat().st_mtime_ns
        p2 = preview(tts, "hinglish", d)
        assert p1 == p2 and p2.stat().st_mtime_ns == m1            # second call did not regenerate
        assert preview(tts, "english", d) != p1                    # different language, different file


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
