"""Run: python tests/test_bound.py  - one line per screenshot, picture bound to its line."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from reelstudio.config import Settings
from reelstudio.llm import MockLLM
from reelstudio.pipeline import build_project

CARD = {"company": "X", "project_name": "P", "key_features": ["a", "b", "c"]}


def test_each_screenshot_gets_its_line_in_order():
    p = build_project(CARD, ["1.png", "2.png", "3.png", "4.png"], Settings(), MockLLM(), log=lambda *_: None,
                      descriptions=["orders", "stock", "bill", "report"])
    assert [s.role for s in p.shots] == ["hook", "project", "feature", "feature", "feature", "benefit", "cta"]
    assert [s.image_idx for s in p.shots][1:5] == [0, 1, 2, 3]       # screenshots shown in upload order
    assert p.shots[-1].image_idx == 3


def test_wrong_description_count_is_rejected():
    try:
        build_project(CARD, ["1.png", "2.png"], Settings(), MockLLM(), log=lambda *_: None, descriptions=["only one"])
    except RuntimeError:
        return
    raise AssertionError("expected error")


def test_no_descriptions_keeps_old_behaviour():
    p = build_project(CARD, ["1.png", "2.png"], Settings(n_shots=7), MockLLM(), log=lambda *_: None)
    assert len(p.shots) == 7


if __name__ == "__main__":
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); print("ok", k)
