"""FFmpeg rendering: Ken Burns clips -> crossfades -> burned captions, narration + ducked music -> MP4."""
from __future__ import annotations

import functools
import glob
import os
import shutil
import subprocess
from pathlib import Path

from .captions import build_ass, stage_fonts
from .config import Brand, Settings
from .layouts import end_card_image, make_canvas
from .schema import Project


@functools.lru_cache(maxsize=1)
def find_ffmpeg() -> str:
    """PATH first, then the places winget installs FFmpeg (so a stale terminal PATH does not matter)."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    local = os.environ.get("LOCALAPPDATA")
    if local:
        winget = os.path.join(local, "Microsoft", "WinGet")
        link = os.path.join(winget, "Links", "ffmpeg.exe")
        if os.path.exists(link):
            return link
        hits = glob.glob(os.path.join(winget, "Packages", "Gyan.FFmpeg*", "**", "bin", "ffmpeg.exe"),
                         recursive=True)
        if hits:
            return hits[0]
    raise RuntimeError("FFmpeg was not found. Install it with `winget install Gyan.FFmpeg`, then close and "
                       "reopen the terminal (or VS Code) and try again.")


def _ffmpeg(args: list[str], cwd: Path) -> None:
    r = subprocess.run([find_ffmpeg(), "-y", "-nostdin", "-hide_banner", "-loglevel", "error", *args],
                       capture_output=True, text=True, cwd=cwd, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise RuntimeError("FFmpeg failed:\n" + r.stderr[-2000:])


def _zoompan(motion: str, n: int) -> str:
    """Expressions use `on` (output frame number) so motion is linear and smooth."""
    p = f"on/{max(1, n)}"
    z = {
        "zoom_in":   (f"1+0.12*{p}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
        "zoom_out":  (f"1.12-0.12*{p}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),
        "pan_right": ("1.12", f"(iw-iw/zoom)*{p}", "ih/2-(ih/zoom/2)"),
        "pan_left":  ("1.12", f"(iw-iw/zoom)*(1-{p})", "ih/2-(ih/zoom/2)"),
        "drift_up":  ("1.10", "iw/2-(iw/zoom/2)", f"(ih-ih/zoom)*(1-{p})"),
    }[motion]
    return f"z='{z[0]}':x='{z[1]}':y='{z[2]}'"


def render_reel(p: Project, s: Settings, brand: Brand, work: Path, out_path: Path,
                music: str | None = None, log=print) -> Path:
    work = Path(work).resolve()          # ffmpeg runs inside `work`, so every other path must be absolute
    work.mkdir(parents=True, exist_ok=True)
    out_path = Path(out_path).resolve()
    music = str(Path(music).resolve()) if music else None
    W, H, fps, ov = s.width, s.height, s.fps, s.xfade

    # 1) canvases (one per image) + end card
    canvases = []
    for i, src in enumerate(p.images):
        out = work / f"canvas_{i}.png"
        mode = make_canvas(src, out, W, H, p.layout)
        canvases.append(out)
        log(f"  canvas {i}: {Path(src).name} ({mode})")
    end_png = work / "endcard.png"
    end_card_image(end_png, W, H, brand.primary, brand.accent, brand.logo_path)

    # 2) one clip per shot (+ overlap so crossfades keep the timeline), then the end card
    clips: list[Path] = []
    for k, sh in enumerate(p.shots):
        dur = sh.dur + ov                       # every shot is followed by another clip (end card last)
        n = round(dur * fps)
        clip = work / f"clip_{k:02d}.mp4"
        vf = (f"scale={W * 2}:{H * 2}:flags=lanczos,zoompan={_zoompan(sh.motion, n)}:d={n}:s={W}x{H}:fps={fps},"
              "format=yuv420p")
        _ffmpeg(["-i", str(canvases[sh.image_idx]), "-vf", vf, "-frames:v", str(n),
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-r", str(fps), str(clip)], work)
        clips.append(clip)
    end_clip = work / "clip_end.mp4"
    _ffmpeg(["-loop", "1", "-framerate", str(fps), "-t", f"{p.end_card_dur + ov:.3f}", "-i", str(end_png),
             "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-r", str(fps),
             str(end_clip)], work)
    clips.append(end_clip)
    log(f"  rendered {len(clips)} clips")

    # 3) captions
    (work / "captions.ass").write_text(build_ass(p, s, brand), encoding="utf-8")

    # 4) final graph
    inputs: list[str] = []
    for c in clips:
        inputs += ["-i", str(c)]
    n_clips = len(clips)
    fc = [f"[{i}:v]settb=AVTB,fps={fps},format=yuv420p[c{i}]" for i in range(n_clips)]
    starts = [sh.start for sh in p.shots] + [sum(sh.dur for sh in p.shots)]
    prev = "c0"
    for i in range(1, n_clips):
        out = f"x{i}"
        fc.append(f"[{prev}][c{i}]xfade=transition=fade:duration={ov}:offset={starts[i] - ov:.3f}[{out}]")
        prev = out
    fontsdir = stage_fonts(s, work)
    fc.append(f"[{prev}]ass=captions.ass{fontsdir}[vout]")

    total = p.total
    nar_labels = []
    idx = n_clips
    for sh in p.shots:
        inputs += ["-i", str(Path(sh.audio_path).resolve())]
        ms = int((sh.start + s.lead) * 1000)
        tempo = f",atempo={sh.speed}" if abs(sh.speed - 1.0) > 1e-3 else ""
        fc.append(f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo{tempo},adelay={ms}|{ms}[n{idx}]")
        nar_labels.append(f"[n{idx}]")
        idx += 1
    fc.append("".join(nar_labels) + f"amix=inputs={len(nar_labels)}:duration=longest:normalize=0[nar]")

    if music:
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        # sidechaincompress ends with its SHORTEST input, so pad narration to the full reel length first
        fc.append(f"[nar]apad=whole_dur={total:.3f}[nar_p];[nar_p]asplit=2[nar_a][nar_b]")
        fc.append(f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={s.music_volume},"
                  f"atrim=0:{total:.3f},afade=t=in:d=1,afade=t=out:st={max(0, total - 1.5):.3f}:d=1.5[mus]")
        fc.append(f"[mus][nar_a]sidechaincompress=threshold={s.duck_threshold}:ratio={s.duck_ratio}:"
                  f"attack=10:release={s.duck_release_ms}[duck]")
        fc.append("[duck][nar_b]amix=inputs=2:duration=longest:normalize=0[mix]")
        last = "mix"
    else:
        last = "nar"
    fc.append(f"[{last}]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100,apad=whole_dur={total:.3f},atrim=0:{total:.3f}[aout]")

    _ffmpeg([*inputs, "-filter_complex", ";".join(fc), "-map", "[vout]", "-map", "[aout]", "-t", f"{total:.3f}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(fps),
             "-ac", "2", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(Path(out_path).resolve())], work)
    shutil.copy(work / "captions.ass", Path(out_path).with_suffix(".ass"))
    return Path(out_path)
