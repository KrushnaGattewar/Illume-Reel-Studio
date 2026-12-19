"""Run: python tests/test_composer.py   (no browser needed)"""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, ROOT.as_posix())
from reelstudio.composer import build_data, classify
from reelstudio.planner import parse_local
import tempfile

PLAN = parse_local((ROOT / "samples" / "master_prompt_example.txt").read_text(encoding="utf-8"))


def test_scene_kinds():
    kinds = [classify(s, i, len(PLAN.scenes), True) for i, s in enumerate(PLAN.scenes)]
    assert kinds == ["hook", "solution", "features", "showcase", "benefits", "brand"], kinds


def test_both_themes_build_and_light_logo_differs():
    imgs = sorted((ROOT / "samples").glob("*.png"))[:2]
    with tempfile.TemporaryDirectory() as d:
        a = build_data(PLAN, [str(i) for i in imgs], "dark", Path(d) / "a")
        b = build_data(PLAN, [str(i) for i in imgs], "light", Path(d) / "b")
        assert a["theme"] == "dark" and b["theme"] == "light"
        assert (Path(d) / "a/assets/logo.png").read_bytes() != (Path(d) / "b/assets/logo.png").read_bytes()
        assert len(a["scenes"][3]["shots"]) == 2 and a["scenes"][3]["shots"][0]["title"] == "Dining Table Management"


def test_cues_follow_the_spoken_words():
    from reelstudio.composer import estimate_cues
    n = "Manage tables, handle orders, organize your menu, generate bills and track your restaurant sales."
    c = estimate_cues(["Table Management", "Order Management", "Menu Management", "Billing & Invoices", "Sales Reports"],
                      n, 11.25, 8.6, 11, 21)
    assert c[0] == 11 and all(b - a >= 0.89 for a, b in zip(c, c[1:])) and c[-1] < 20.5
    assert c[4] > c[3] > c[2]           # sales is said last, so it appears last


def test_unnamed_items_are_spread_between_neighbours():
    from reelstudio.composer import estimate_cues
    c = estimate_cues(["Alpha Thing", "Zebra Zone", "Omega Piece"], "alpha then omega", 0, 6, 0, 8)
    assert c[0] < c[1] < c[2]


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); print("ok", k)
