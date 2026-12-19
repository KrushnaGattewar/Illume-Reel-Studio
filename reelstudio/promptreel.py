"""Master prompt + screenshots -> finished reel(s). The voice is made FIRST so the scenes can follow it: each feature,
screenshot or benefit appears when the narrator reaches the word that names it. Then the scenes are rendered
(dark and/or light) and the voiceover is mixed on top."""
from __future__ import annotations

from pathlib import Path

from .sfx import build_track, events_for
from .clipmode import ClipProject, Section, fit_clip, probe, render_clip
from .composer import THEMES, classify, estimate_cues, render_video
from .config import Brand, Settings
from .planner import Plan


def _items_for(kind: str, scene, plan: Plan, n_images: int) -> list[str]:
    if kind == "showcase":
        return [plan.screenshots[i]["title"] if i < len(plan.screenshots) else f"Screen {i + 1}" for i in range(n_images)]
    if kind in ("features", "benefits"):
        return list(scene.onscreen)
    return []


def make_prompt_reel(plan: Plan, images: list[str], themes: list[str], llm, tts, voice_id: str, work: Path,
                     out_dir: Path, music: str | None = None, music_mode: str = "remove", hook_image: str | None = None,
                     log=print, effects: bool = True, kit=None) -> list[Path]:
    work, out_dir = Path(work), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for t in themes:
        if t not in THEMES:
            raise RuntimeError(f"Unknown theme '{t}'. Use dark, light or both.")
    if not plan.scenes:
        raise RuntimeError("The plan has no scenes.")
    s = Settings(language=plan.language)
    if kit:
        kit.apply_settings(s)
        if kit.music and not music and Path(kit.music).exists():
            music, music_mode = kit.music, "duck"
    cp = ClipProject(video="", duration=plan.duration or plan.scenes[-1].end, language=plan.language, voice=voice_id,
                     brief=plan.brand,
                     sections=[Section(i + 1, sc.start, sc.end, " ".join(sc.onscreen), sc.voiceover)
                               for i, sc in enumerate(plan.scenes)])
    # 1) voice first (shared by every theme)
    if hasattr(llm, "unload"):
        llm.unload()
    log("Making the voiceover...")
    fit_clip(cp, s, llm, tts, work / "voice" / "audio", log)
    for w in cp.warnings:
        log(f"  WARNING: {w}")
        plan.warnings.append(w)
    # 2) when does each item appear? (when the narrator reaches its word)
    cues, kinds = {}, []
    for i, (sc, sec) in enumerate(zip(plan.scenes, cp.sections)):
        kind = classify(sc, i, len(plan.scenes), bool(images))
        items = _items_for(kind, sc, plan, len(images))
        kinds.append(kind)
        if len(items) > 1 and sec.audio_dur:
            cues[i] = estimate_cues(items, sec.narration, sec.at, sec.audio_dur / sec.speed, sc.start, sc.end)
    results = []
    for theme in themes:
        w = work / theme
        silent = w / "silent.mp4"
        log(f"Rendering scenes ({theme} theme)...")
        render_video(plan, images, theme, w, silent, plan.fps, hook_image, log, cues=cues, kit=kit)
        cp.video = str(silent)
        cp.duration = probe(str(silent))["duration"]
        out = out_dir / f"reel_{theme}.mp4"
        sfx = build_track(events_for(plan, kinds, cues), cp.duration, str(w / "sfx.wav"),
                         kit.sfx_volume if kit else 1.0) if (effects and (kit is None or kit.sfx)) else None
        render_clip(cp, s, kit.brand() if kit else Brand(), work / "voice" / f"render_{theme}", out, music_mode if music else "remove", music,
                    False, 0, log, sfx)
        results.append(out)
        log(f"Done: {out}")
    cp.save(work / "voice" / "clip_project.json")
    return results
