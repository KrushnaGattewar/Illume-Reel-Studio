"""Master prompt + screenshots -> reel (dark and/or light theme).

  python make_prompt_reel.py --prompt samples\master_prompt_example.txt --images "shots\*.png" --theme both --voice parler_rani
"""
import argparse
import glob
import sys
from pathlib import Path

from reelstudio.brandkit import load_kit
from reelstudio.llm import MockLLM, OllamaLLM
from reelstudio.planner import parse, summary
from reelstudio.promptreel import make_prompt_reel
from reelstudio.tts import MockTTS
from reelstudio.voices import default_voice_id, make_tts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--images", required=True, help="glob of screenshots, in the order of the prompt's Screenshot 1..N")
    ap.add_argument("--theme", choices=["dark", "light", "both"], default="both")
    ap.add_argument("--language", choices=["english", "hindi", "hinglish"], help="overrides the prompt's language")
    ap.add_argument("--voice")
    ap.add_argument("--music")
    ap.add_argument("--hook-image", help="optional photo for scene 1 (a restaurant photo you own)")
    ap.add_argument("--work", default="work_prompt")
    ap.add_argument("--out-dir", default="out")
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--brandkit", default="", help="brand kit name (folder in brandkits/) or path")
    ap.add_argument("--no-effects", action="store_true", help="no sound effects")
    ap.add_argument("--indus-dir", default="indus-pocket-tts")
    a = ap.parse_args()
    plan = parse(Path(a.prompt).read_text(encoding="utf-8"))
    if a.language:
        plan.language = a.language
    images = sorted(glob.glob(a.images))
    if not images:
        sys.exit("ERROR: no images match --images")
    print(summary(plan))
    voice = a.voice or default_voice_id()
    llm = MockLLM() if a.mock else OllamaLLM()
    tts = MockTTS() if a.mock else make_tts(voice, a.indus_dir)
    themes = ["dark", "light"] if a.theme == "both" else [a.theme]
    outs = make_prompt_reel(plan, images, themes, llm, tts, voice, Path(a.work), Path(a.out_dir), a.music,
                            "duck", a.hook_image, effects=not a.no_effects,
                          kit=load_kit(a.brandkit) if a.brandkit else None)
    print("\nDone:\n  " + "\n  ".join(str(o) for o in outs))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        sys.exit(f"ERROR: {e}")
