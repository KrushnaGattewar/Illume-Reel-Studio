"""Mode B: add a synced voiceover to a premade clip.

  python make_clip.py --video clip.mp4 --analyse sections.json        # propose sections (fill in "onscreen" text)
  python make_clip.py --video clip.mp4 --sections sections.json --voice parler_rani --out clip_vo.mp4
"""
import argparse
import sys
import time
from pathlib import Path

from reelstudio.clipmode import (ClipProject, Section, load_sections_file, probe, propose_sections, run_clip, sample_frames,
                                 write_script)
from reelstudio.config import Brand, Settings
from reelstudio.llm import MockLLM, OllamaLLM
from reelstudio.tts import MockTTS
from reelstudio.voices import default_voice_id, make_tts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--video")
    ap.add_argument("--project", help="saved clip_project.json (skips analysis and script)")
    ap.add_argument("--sections", help="sections JSON: start, end, onscreen text per section")
    ap.add_argument("--prompt", help="master prompt .txt: scenes, timings, on-screen text and voiceover are read from it")
    ap.add_argument("--analyse", metavar="OUT.json", help="propose sections from the picture and write them here")
    ap.add_argument("--language", choices=["english", "hindi", "hinglish", "hinglish_hindi"])
    ap.add_argument("--voice")
    ap.add_argument("--music-mode", choices=["keep", "duck", "remove", "replace"], default="duck")
    ap.add_argument("--music")
    ap.add_argument("--captions", choices=["auto", "on", "off"], default="auto",
                    help="auto = add captions only when the clip shows no text of its own")
    ap.add_argument("--caption-margin", type=int, default=0, help="px from bottom; 0 = pick the calmest area")
    ap.add_argument("--stage", choices=["script"], help="write the script to the project file and stop")
    ap.add_argument("--work", default="work_clip")
    ap.add_argument("--out", default="clip_vo.mp4")
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--indus-dir", default="indus-pocket-tts")
    a = ap.parse_args()
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)

    if a.analyse:
        if not a.video:
            sys.exit("ERROR: --video is required")
        info = probe(a.video)
        frames = sample_frames(a.video, work / "frames")
        secs = propose_sections(frames, info["duration"])
        import json
        Path(a.analyse).write_text(json.dumps({"language": "hindi", "brief": "", "sections": [
            {"start": x.start, "end": x.end, "onscreen": ""} for x in secs]}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{len(secs)} sections written to {a.analyse}. Type the on-screen text of each, then run with --sections.")
        return

    llm = MockLLM() if a.mock else OllamaLLM()
    if a.project:
        cp = ClipProject.load(a.project)
    elif a.prompt:
        if not a.video:
            sys.exit("ERROR: --prompt needs --video (the silent clip to add the voiceover to)")
        from reelstudio.planner import parse, summary, to_clip_sections
        plan = parse(Path(a.prompt).read_text(encoding="utf-8"))
        print(summary(plan))
        info = probe(a.video)
        cp = ClipProject(video=a.video, duration=info["duration"], language=plan.language, brief=plan.brand,
                         sections=[Section(i + 1, r[0], min(r[1], info["duration"]), r[2], r[3])
                                   for i, r in enumerate(to_clip_sections(plan))])
    else:
        if not (a.video and a.sections):
            sys.exit("ERROR: give --video and --sections (or --prompt, or --project)")
        cp = load_sections_file(a.sections, a.video)
    if a.language:
        cp.language = a.language
    cp.voice = a.voice or cp.voice or default_voice_id()
    s = Settings(language=cp.language)
    if not any(x.narration.strip() for x in cp.sections):
        print("Writing script from the on-screen text...")
        write_script(cp, s, llm)
    if a.stage == "script":
        cp.save(work / "clip_project.json")
        print(f"Script saved to {work / 'clip_project.json'}. Edit 'narration', then run with --project.")
        return
    tts = MockTTS() if a.mock else make_tts(cp.voice, a.indus_dir)
    run_clip(cp, s, Brand(), llm, tts, work, Path(a.out), a.music_mode, a.music, a.captions, a.caption_margin)
    print(f"\nDone: {a.out}  (voice {cp.voice}, {cp.duration:.1f}s)")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        sys.exit(f"ERROR: {e}")
