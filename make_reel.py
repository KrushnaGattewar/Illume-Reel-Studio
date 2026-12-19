r"""Command line: screenshots + project card -> 9:16 reel.

Examples
  python make_reel.py --images shots\*.png --card card.json --language hinglish --out reel.mp4
  python make_reel.py --images shots\*.png --card card.json --stage script      (write script, stop for editing)
  python make_reel.py --project work\project.json --out reel.mp4               (render after you edited the script)
  python make_reel.py --images shots\*.png --card card.json --mock --out test.mp4   (no AI models, for testing)
"""
import argparse
import glob
import json
import sys
from pathlib import Path

from reelstudio.config import Brand, LANG_RULES, Settings
from reelstudio.llm import MockLLM, OllamaLLM
from reelstudio.pipeline import build_project, finish_reel
from reelstudio.schema import Project
from reelstudio.tts import MockTTS
from reelstudio.voices import default_voice_id, get_voice, list_voices, make_tts, preview


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--describe", nargs="*", help="one description per screenshot, in order (binds one line to each screenshot)")
    ap.add_argument("--images", nargs="*", default=[], help="screenshot files (globs allowed)")
    ap.add_argument("--card", help="project card JSON")
    ap.add_argument("--project", help="existing project.json (resume / render an edited script)")
    ap.add_argument("--language", default="hinglish", choices=list(LANG_RULES))
    ap.add_argument("--target", type=float, default=40, help="target seconds (30-45)")
    ap.add_argument("--shots", type=int, default=7)
    ap.add_argument("--layout", default="auto", choices=["auto", "blur_fit", "cover"])
    ap.add_argument("--music", help="background music file")
    ap.add_argument("--logo", help="logo PNG for the end card")
    ap.add_argument("--contact", default=None, help="contact line on the end card (default: none)")
    ap.add_argument("--stage", default="all", choices=["all", "script"])
    ap.add_argument("--work", default="work")
    ap.add_argument("--out", default="reel.mp4")
    ap.add_argument("--mock", action="store_true", help="use stand-in LLM and TTS (testing)")
    ap.add_argument("--mock-verbose", action="store_true", help="mock script with over-long lines")
    ap.add_argument("--voice", help="voice id (see --list-voices). Default: the one set in voices.json")
    ap.add_argument("--gender", choices=["male", "female"], help="with --list-voices: show only this gender")
    ap.add_argument("--list-voices", action="store_true", help="show available voices and exit")
    ap.add_argument("--preview", metavar="VOICE_ID", help="make a short sample of a voice and exit")
    ap.add_argument("--indus-dir", default="indus-pocket-tts")
    ap.add_argument("--ollama-model", default="qwen3.5:4b")
    ap.add_argument("--font", help="caption font name (default: Nirmala UI on Windows)")
    a = ap.parse_args()

    if a.list_voices:
        print(f"{'id':<14} {'label':<18} {'gender':<8} verified")
        dv = default_voice_id()
        for v in list_voices(a.gender):
            tag = "  <- default" if v.id == dv else ""
            print(f"{v.id:<14} {v.label:<18} {v.gender:<8} {'yes' if v.verified else 'no (check by ear)'}{tag}")
        return
    if a.preview:
        out = preview(make_tts(a.preview, a.indus_dir), a.language, "voice_previews")
        print(f"Preview saved: {out}\nOpen it in a media player.")
        return

    if a.voice and not a.mock:
        get_voice(a.voice)                 # fail fast on a typo, before the slow script step

    s = Settings(language=a.language, target_seconds=a.target, n_shots=a.shots, lead=0.15)
    if a.font:
        s.caption_font = a.font
    brand = Brand()
    if a.logo:
        brand.logo_path = a.logo
    if a.contact is not None:
        brand.contact = a.contact
    llm = MockLLM(a.mock_verbose) if a.mock else OllamaLLM(a.ollama_model)
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)

    if a.project:
        p = Project.load(a.project)
        s.language = p.language
    else:
        images = [f for pat in a.images for f in sorted(glob.glob(pat))] or []
        if not images or not a.card:
            sys.exit("Give --images and --card (or --project).")
        card = json.loads(Path(a.card).read_text(encoding="utf-8"))
        p = build_project(card, images, s, llm, a.layout, descriptions=a.describe)
        p.voice = a.voice or default_voice_id()
        p.save(work / "project.json")
        print(f"Script saved to {work / 'project.json'}")
        for sh in p.shots:
            print(f"  [{sh.id}] {sh.role}: {sh.narration}")
        if a.stage == "script":
            print("Edit the 'narration' fields, then run with --project to render.")
            return

    voice_id = a.voice or p.voice or default_voice_id()      # command line > saved in project > default
    p.voice = voice_id
    tts = MockTTS() if a.mock else make_tts(voice_id, a.indus_dir)
    print(f"Voice: {'mock' if a.mock else voice_id}")
    finish_reel(p, s, brand, llm, tts, work, Path(a.out), a.music)
    print(f"\nDone: {a.out}  ({p.total:.1f}s)")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, KeyError, FileNotFoundError) as e:
        sys.exit(f"\nERROR: {e}")
