"""Mode B: a premade clip + a voiceover that follows the text on screen, section by section.

The video is never re-timed. Each section is a fixed slot [start, end]; the narration for it is written from the
on-screen text of that slot, sized to the slot, and placed so it starts just after the slot starts.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from .captions import _bgr, _t, chunk_words, stage_fonts
from .config import Brand, Settings
from .render import _ffmpeg, find_ffmpeg


# ---------------------------------------------------------------- data
@dataclass
class Section:
    id: int
    start: float
    end: float
    onscreen: str = ""
    narration: str = ""
    audio_path: str = ""
    audio_hash: str = ""
    audio_dur: float = 0.0
    speed: float = 1.0
    at: float = 0.0            # scheduled start of the narration, in clip time


@dataclass
class ClipProject:
    video: str
    duration: float
    language: str = "hindi"
    voice: str = ""
    brief: str = ""
    sections: list[Section] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def save(self, path) -> None:
        Path(path).write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def load(path) -> "ClipProject":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        secs = [Section(**x) for x in d.pop("sections")]
        return ClipProject(sections=secs, **d)


# ---------------------------------------------------------------- probe, frames, section proposal
def _ffprobe() -> str:
    ff = Path(find_ffmpeg())
    cand = ff.with_name("ffprobe.exe" if ff.suffix == ".exe" else "ffprobe")
    return str(cand) if cand.exists() else "ffprobe"


def probe(video: str) -> dict:
    r = subprocess.run([_ffprobe(), "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
                        "-of", "json", str(video)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("Cannot read the video: " + r.stderr[-300:])
    d = json.loads(r.stdout)
    types = [s.get("codec_type") for s in d["streams"]]
    v = next(s for s in d["streams"] if s.get("codec_type") == "video")
    return {"duration": float(d["format"]["duration"]), "has_audio": "audio" in types,
            "width": v["width"], "height": v["height"]}


def sample_frames(video: str, out_dir: Path, fps: float = 1.0, width: int = 320) -> list[Path]:
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("f_*.png"):
        old.unlink()
    _ffmpeg(["-i", str(Path(video).resolve()), "-vf", f"fps={fps},scale={width}:-2", str(out_dir / "f_%03d.png")],
            out_dir)
    return sorted(out_dir.glob("f_*.png"))


def frame_at(video: str, t: float, out_png: Path, width: int = 720) -> Path:
    """One still frame at time `t` (seconds), larger than the 320 px analysis frames so that text can be read by the
    local blur tool. Used for the frames that may be sent to Gemini, after they have been blurred."""
    out_png = Path(out_png).resolve()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    _ffmpeg(["-ss", f"{max(0.0, t):.2f}", "-i", str(Path(video).resolve()), "-frames:v", "1",
             "-vf", f"scale={width}:-2", str(out_png)], out_png.parent)
    if not out_png.exists():
        raise RuntimeError("Could not take a picture from the clip at that time.")
    return out_png


def propose_sections(frames: list[Path], duration: float, fps: float = 1.0, min_len: float = 2.0,
                     max_sections: int = 12) -> list[Section]:
    """Boundaries where the picture changes most between sampled frames. Always editable by the user."""
    from PIL import Image

    small = [np.asarray(Image.open(f).convert("L").resize((48, 80)), dtype=np.float32) for f in frames]
    diffs = [(i / fps, float(np.abs(small[i] - small[i - 1]).mean())) for i in range(1, len(small))]
    cuts: list[float] = []
    for t, _ in sorted(diffs, key=lambda x: -x[1]):
        if len(cuts) >= max_sections - 1:
            break
        if t < min_len or duration - t < min_len or any(abs(t - c) < min_len for c in cuts):
            continue
        if _ > 2.0:                                   # ignore tiny changes
            cuts.append(t)
    if not cuts:                                      # a calm clip: equal parts of about 4 s
        n = max(2, round(duration / 4))
        cuts = [duration * k / n for k in range(1, n)]
    edges = [0.0] + sorted(cuts) + [duration]
    return [Section(i + 1, round(a, 2), round(b, 2)) for i, (a, b) in enumerate(zip(edges, edges[1:]))]


def load_sections_file(path, video: str) -> ClipProject:
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    info = probe(video)
    secs = [Section(i + 1, float(x["start"]), float(x["end"]), x.get("onscreen", ""), x.get("narration", ""))
            for i, x in enumerate(d["sections"])]
    return ClipProject(video=str(video), duration=info["duration"], language=d.get("language", "hindi"),
                       brief=d.get("brief", ""), sections=secs)


# ---------------------------------------------------------------- script
def word_budget_for(sec: Section, s: Settings) -> int:
    return max(2, int((sec.end - sec.start - s.lead - 0.25) * s.words_per_sec))


def write_script(cp: ClipProject, s: Settings, llm) -> None:
    missing = [x.id for x in cp.sections if not x.onscreen.strip()]
    if missing:
        raise RuntimeError(f"Sections {missing} have no on-screen text. Type what is shown on screen in each "
                           "section (or let the Gemini helper read it), then write the script.")
    budgets = [word_budget_for(x, s) for x in cp.sections]
    lines = llm.generate_clip_script([x.onscreen for x in cp.sections], budgets, cp.language, cp.brief)
    for x, t in zip(cp.sections, lines):
        x.narration = t


# ---------------------------------------------------------------- audio + fit
def ensure_audio(cp: ClipProject, tts, work: Path, log=print) -> None:
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    for x in cp.sections:
        if not x.narration.strip():
            x.audio_dur, x.audio_path = 0.0, ""
            continue
        h = hashlib.sha1(f"{tts.name}|{cp.language}|{x.narration}".encode("utf-8")).hexdigest()[:8]
        path = work / f"sec_{x.id:02d}_{h}.wav"
        if x.audio_hash == h and path.exists() and x.audio_dur > 0:
            continue
        log(f"  voice: section {x.id} ({len(x.narration.split())} words)")
        x.audio_dur = tts.synth(x.narration, path, cp.language)
        x.audio_path, x.audio_hash = str(path), h


def schedule(cp: ClipProject, s: Settings, tail: float = 0.15, min_gap: float = 0.12) -> float:
    """Place each narration at slot start + lead, pushed later only if the previous one is still talking.
    Returns the largest overrun past a section's end."""
    worst, prev_end = 0.0, 0.0
    for x in cp.sections:
        if not x.audio_dur:
            continue
        x.at = max(x.start + s.lead, prev_end + min_gap)
        prev_end = x.at + x.audio_dur / x.speed
        worst = max(worst, prev_end - (x.end - tail))
    return worst


def fit_clip(cp: ClipProject, s: Settings, llm, tts, work: Path, log=print) -> None:
    cp.warnings.clear()
    for x in cp.sections:
        x.speed = 1.0
    ensure_audio(cp, tts, work, log)
    onscreen = {"on_screen_text": " ".join(x.onscreen for x in cp.sections), "brief": cp.brief}
    for rnd in range(1, 4):                                      # 1) shorten any line that cannot fit its slot
        changed = False
        for x in cp.sections:
            room = x.end - x.start - s.lead - 0.15
            if x.audio_dur > room * s.max_speedup:
                words = len(x.narration.split())
                target = max(2, int(words * room / x.audio_dur) - (0 if rnd == 1 else 1))
                if target < words:
                    log(f"  fit: section {x.id} too long ({x.audio_dur:.1f}s for {room:.1f}s), {words}->{target} words")
                    if not changed:
                        try:
                            from .voices import unload_parler
                            unload_parler()     # park the voice model so the script model can use the GPU
                        except Exception:  # noqa: BLE001
                            pass
                    x.narration = llm.shorten_line(x.narration, target, cp.language, onscreen)
                    changed = True
        if not changed:
            break
        if hasattr(llm, "unload"):
            llm.unload()
        ensure_audio(cp, tts, work, log)
    for x in cp.sections:                                        # 2) small speed-up where it still overflows
        room = x.end - x.start - s.lead - 0.15
        if x.audio_dur > room:
            x.speed = round(min(s.max_speedup, x.audio_dur / room), 3)
    worst = schedule(cp, s)
    for x in cp.sections:                                        # 3) warn, never cheat
        if x.audio_dur and x.at + x.audio_dur / x.speed > x.end + 0.6:
            cp.warnings.append(f"Section {x.id}: voice runs {x.at + x.audio_dur / x.speed - x.end:.1f}s past "
                               "its slot. Shorten that line.")
    last = max((x.at + x.audio_dur / x.speed for x in cp.sections if x.audio_dur), default=0)
    if last > cp.duration:
        cp.warnings.append("The last line ends after the video does. Shorten it.")


# ---------------------------------------------------------------- captions (optional)
def calm_caption_margin(frames: list[Path], height: int = 1920, prefer: int = 380) -> int:
    """MarginV (px from the bottom) of the calmest horizontal band, so burned-in captions land where the clip
    has the least going on. Phone UI covers the very bottom, so margins under 260 px are not tried."""
    from PIL import Image

    if not frames:
        return prefer
    grads = []
    for f in frames:
        a = np.asarray(Image.open(f).convert("L"), dtype=np.float32)
        h = a.shape[0]
        g = np.abs(np.diff(a, axis=0))                    # row-to-row detail: text and graphics score high
        grads.append(np.pad(g.mean(axis=1), (0, 1)) if g.shape[0] < h else g.mean(axis=1))
    rowscore = np.mean(grads, axis=0)                     # per row, averaged over the clip
    h, band = len(rowscore), 0.11                         # caption block is about 11 % of the height
    best, best_sc = prefer, 1e9
    for m in range(260, 901, 40):
        bottom, top = h * (1 - m / height), h * (1 - (m + band * height) / height)
        sc = float(rowscore[max(0, int(top)):max(1, int(bottom))].mean()) + abs(m - prefer) / 900 * 0.5
        if sc < best_sc:
            best, best_sc = m, sc
    return best


def resolve_captions(mode, cp: "ClipProject") -> bool:
    """mode: 'on' | 'off' | 'auto' (or a bool). Auto: add captions when no section has any on-screen text,
    because then the clip shows nothing the viewer can read along with."""
    if mode in (True, "on"):
        return True
    if mode in (False, "off", None):
        return False
    return not any(x.onscreen.strip() for x in cp.sections)


def build_clip_ass(cp: ClipProject, s: Settings, brand: Brand, width: int, height: int, margin_v: int) -> str:
    hdr = ("[Script Info]\nScriptType: v4.00+\n" f"PlayResX: {width}\nPlayResY: {height}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n"
           "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
           "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
           f"Style: Cap,{s.caption_font},{s.caption_size},{_bgr(s.caption_color)},&H000000FF,&H00000000,&H78000000,-1,0,0,0,100,100,0,0,1,6,2,2,80,80,{margin_v},1\n\n"
           "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    ev = []
    for x in cp.sections:
        chunks = chunk_words(x.narration, s.caption_words_per_chunk)
        if not chunks or not x.audio_dur:
            continue
        weights = [max(1, len(c)) for c in chunks]
        tot, t0, narr = sum(weights), x.at, x.audio_dur / x.speed
        for c, w in zip(chunks, weights):
            d = narr * w / tot
            ev.append(f"Dialogue: 0,{_t(t0)},{_t(t0 + d)},Cap,,0,0,0,,{{\\fad(70,70)}}{c}")
            t0 += d
    return hdr + "\n".join(ev) + "\n"


# ---------------------------------------------------------------- render
def render_clip(cp: ClipProject, s: Settings, brand: Brand, work: Path, out: Path, music_mode: str = "duck",
                music: str | None = None, captions: bool = False, caption_margin_v: int = 380, log=print, sfx: str | None = None) -> None:
    """music_mode: keep | duck | remove | replace (replace uses `music`, ducked under the voice)."""
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    out = Path(out).resolve()
    info = probe(cp.video)
    video = str(Path(cp.video).resolve())
    voiced = [x for x in cp.sections if x.audio_dur and x.audio_path]
    if not voiced:
        raise RuntimeError("No narration to add.")
    args = ["-i", video]
    for x in voiced:
        args += ["-i", x.audio_path]
    mi = None
    if music_mode == "replace":
        if not music:
            raise RuntimeError("Choose a music file to replace the original music.")
        args += ["-stream_loop", "-1", "-i", str(Path(music).resolve())]
        mi = len(voiced) + 1
    total = cp.duration
    si = None
    if sfx:
        args += ["-i", str(Path(sfx).resolve())]
        si = len(voiced) + 1 + (1 if mi is not None else 0)
    f, labels = [], []
    for k, x in enumerate(voiced, start=1):
        ms = int(round(x.at * 1000))
        tempo = f"atempo={x.speed}," if abs(x.speed - 1) > 1e-3 else ""
        f.append(f"[{k}:a]aresample=44100,{tempo}adelay={ms}|{ms}[n{k}]")
        labels.append(f"[n{k}]")
    mixed = "".join(labels) + f"amix=inputs={len(labels)}:normalize=0:duration=longest,apad=whole_dur={total:.3f}"
    bed = None
    if music_mode in ("keep", "duck") and info["has_audio"]:
        bed = f"0:a:0"
    elif music_mode == "replace":
        bed = f"{mi}:a"
    if bed:
        f.append(mixed + ",asplit=2[narr][nsc]")
        vol = 1.0 if music_mode != "replace" else s.music_volume
        f.append(f"[{bed}]aresample=44100,volume={vol},apad=whole_dur={total:.3f},atrim=0:{total:.3f}[bed]")
        if music_mode == "keep":
            f.append("[bed][narr]amix=inputs=2:normalize=0:duration=longest[mix]")
        else:
            f.append(f"[bed][nsc]sidechaincompress=threshold={s.duck_threshold}:ratio={s.duck_ratio}:attack=20:"
                     f"release={s.duck_release_ms}[duck]")
            f.append("[duck][narr]amix=inputs=2:normalize=0:duration=longest[mix]")
    else:                                   # no music bed: the voice alone (no split, nothing left unconnected)
        f.append(mixed + "[mix]")
    if si is not None:
        f.append(f"[{si}:a]aresample=44100,volume=0.5,apad=whole_dur={total:.3f},atrim=0:{total:.3f}[fx]")
        f.append("[mix][fx]amix=inputs=2:normalize=0:duration=first[mix2]")
        f.append(f"[mix2]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100,atrim=0:{total:.3f}[aout]")
    else:
        f.append(f"[mix]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100,atrim=0:{total:.3f}[aout]")
    graph = ";".join(f)            # passed inline: newer FFmpeg removed -filter_complex_script

    vargs = ["-c:v", "copy"]
    if captions:
        ass = work / "captions.ass"
        ass.write_text(build_clip_ass(cp, s, brand, info["width"], info["height"], caption_margin_v), encoding="utf-8")
        fdir = stage_fonts(s, work)
        vargs = ["-vf", f"ass=captions.ass{fdir}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                 "-pix_fmt", "yuv420p"]
    # Two small steps instead of one big command: (1) build the audio track, (2) attach it to the picture.
    # Each step has a time limit, so a stuck FFmpeg gives an error that says which step, instead of waiting forever.
    mix = work / "mix.wav"
    log("Mixing the voice and music into one audio track...")
    run_ffmpeg_limited([*args, "-filter_complex", graph, "-map", "[aout]", "-vn", "-ac", "2", "-c:a", "pcm_s16le",
                        "-t", f"{total:.3f}", str(mix)], work, 120, "audio mix")
    m4a = work / "mix.m4a"
    run_ffmpeg_limited(["-i", str(mix), "-ac", "2", "-c:a", "aac", "-b:a", "160k", str(m4a)], work, 60, "audio encode")
    log("Attaching the audio to the video" + (" and burning captions" if captions else " (video copied, not re-encoded)") + "...")
    # both streams are only copied here (no encoder runs inside the muxing command)
    mux = ["-i", video, "-i", str(m4a), "-map", "0:v:0", "-map", "1:a:0", *vargs, "-c:a", "copy",
           "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)]
    run_ffmpeg_limited(mux, work, 180, "video attach")


def run_ffmpeg_limited(args: list[str], cwd: Path, limit: int, what: str) -> None:
    """Run FFmpeg with a time limit. If it stalls, try once more with single-threaded settings (some FFmpeg builds
    spin forever in their multi-threaded code); if that stalls too, stop with a clear message."""
    import subprocess
    for attempt, single in enumerate((False, True)):
        a = list(args)
        extra = ["-filter_threads", "1", "-filter_complex_threads", "1"] if single else []
        if single:
            a = ["-threads", "1", *a[:-1], "-threads", "1", a[-1]]
        cmd = [find_ffmpeg(), "-y", "-nostdin", "-hide_banner", "-loglevel", "error", *extra, *a]
        (Path(cwd) / "last_ffmpeg_command.txt").write_text(" ".join(f'"{c}"' if " " in c else c for c in cmd), encoding="utf-8")
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, stdin=subprocess.DEVNULL, timeout=limit)
        except subprocess.TimeoutExpired:
            continue
        if r.returncode:
            raise RuntimeError(f"FFmpeg failed in the '{what}' step:\n" + r.stderr[-1500:])
        return
    raise RuntimeError(f"FFmpeg stalled in the '{what}' step (stopped after {limit} s, twice). The exact command is saved "
                       f"in {Path(cwd) / 'last_ffmpeg_command.txt'}. Please send it with the first line of "
                       "'ffmpeg -version'.")


def run_clip(cp: ClipProject, s: Settings, brand: Brand, llm, tts, work: Path, out: Path, music_mode="duck",
             music=None, captions="auto", caption_margin_v=0, log=print) -> ClipProject:
    work = Path(work)
    captions = resolve_captions(captions, cp)
    if captions and not caption_margin_v:
        fr = sorted((work / "frames").glob("f_*.png")) or sample_frames(cp.video, work / "frames")
        caption_margin_v = calm_caption_margin(fr)
        log(f"Captions: placed {caption_margin_v}px from the bottom (calmest area of the clip)")
    elif captions:
        log("Captions: on")
    if hasattr(llm, "unload"):
        llm.unload()
    fit_clip(cp, s, llm, tts, work / "audio", log)
    cp.save(work / "clip_project.json")
    for w in cp.warnings:
        log(f"  WARNING: {w}")
    render_clip(cp, s, brand, work / "render", out, music_mode, music, captions, caption_margin_v, log)
    return cp
