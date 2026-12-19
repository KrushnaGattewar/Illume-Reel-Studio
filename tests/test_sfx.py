import sys, tempfile, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import soundfile as sf
from reelstudio.sfx import build_track


def test_track():
    p = os.path.join(tempfile.mkdtemp(), "s.wav")
    assert build_track([(0.1, "whoosh"), (1.0, "pop"), (2.0, "ding"), (2.9, "impact")], 3.0, p) == p
    d, sr = sf.read(p)
    assert abs(len(d) / sr - 3.0) < 0.01 and abs(d).max() > 0.05 and abs(d).max() <= 1
    assert build_track([], 3, p) is None
