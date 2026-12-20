"""Clip mode must only ever send blurred, approved frames to Gemini."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image

from reelstudio import gemini as g


class Spy:
    """Stands in for the Gemini client and records exactly which pictures it was given."""
    def __init__(self):
        self.images = None

    def generate_json(self, prompt, images=None, **kw):
        self.images = images
        return {"sections": [{"id": 1, "onscreen": "a"}, {"id": 2, "onscreen": "b"}], "has_captions": False, "brief": "x"}


def _png(path, colour):
    Image.new("RGB", (200, 300), colour).save(path)
    return path


def test_read_clip_text_sends_only_the_ready_pictures(tmp_path):
    plain = [_png(tmp_path / f"f_{i:03d}.png", (255, 0, 0)) for i in range(1, 6)]
    ready = [_png(tmp_path / "b1.png", (0, 255, 0)), _png(tmp_path / "b2.png", (0, 0, 255))]
    spy = Spy()
    out = g.read_clip_text(spy, plain, [(1, 0.0, 2.0), (2, 2.0, 4.0)], ready=ready)
    assert out["sections"] == {1: "a", 2: "b"}
    assert spy.images == [g.jpeg_bytes(p) for p in ready]            # the plain red frames were not sent
    with pytest.raises(ValueError):
        g.read_clip_text(spy, plain, [(1, 0.0, 2.0)], ready=ready)   # wrong number of pictures


def test_app_refuses_unblurred_or_unapproved(tmp_path):
    gr = pytest.importorskip("gradio")
    import app
    table = [[0.0, 2.0, "", ""], [2.0, 4.0, "", ""]]
    st = {"video": "x.mp4", "duration": 4.0, "work": str(tmp_path)}
    with pytest.raises(gr.Error, match="Blur first"):
        app.clip_read_gemini(st, table, True)                        # never blurred
    st["blurred"] = {"key": app._clip_key(table), "files": []}
    with pytest.raises(gr.Error, match="Tick the box"):
        app.clip_read_gemini(st, table, False)                       # blurred but not approved
    changed = [[0.0, 3.0, "", ""], [3.0, 4.0, "", ""]]
    with pytest.raises(gr.Error, match="Blur first"):
        app.clip_read_gemini(st, changed, True)                      # sections changed after blurring
