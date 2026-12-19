"""Scene composer: builds the reel's pictures from a plan (HTML scene templates, dark or light theme),
steps the animation frame by frame in a headless browser and encodes a silent MP4 with FFmpeg.
The voiceover is added afterwards by the premade-clip mode, so timing comes from the plan's scene slots.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from PIL import Image

from .planner import Plan
from .render import find_ffmpeg

HERE = Path(__file__).resolve().parent / "stage"
LOGO = Path(__file__).resolve().parent.parent / "assets" / "logo_default.png"
THEMES = ("dark", "light")

LABELS = {
    "english": {"chips": ["Tables", "Orders", "Menu", "Billing"], "free": "Free", "occ": "Occupied", "waiter": "WAITER",
                "kitchen": "KITCHEN", "cats": ["Starters", "Mains", "Drinks"], "paid": "PAID", "top": "TOP DISHES",
                "foot": "Everything on one platform"},
    "hindi": {"chips": ["टेबल", "ऑर्डर", "मेन्यू", "बिलिंग"], "free": "खाली", "occ": "भरी हुई", "waiter": "वेटर",
              "kitchen": "किचन", "cats": ["स्टार्टर", "मेन कोर्स", "ड्रिंक्स"], "paid": "भुगतान हुआ", "top": "टॉप डिशेज़",
              "foot": "सब कुछ एक ही प्लेटफॉर्म पर"},
}
LABELS["hinglish"] = LABELS["hindi"]


def classify(scene, index: int, count: int, has_shots: bool) -> str:
    t = scene.title.lower()
    if re.search(r"screenshot|actual|software showcase|real software", t) and has_shots:
        return "showcase"
    if re.search(r"hook|attention", t) or index == 0:
        return "hook"
    if re.search(r"brand|cta|call to action|reveal|contact", t) or index == count - 1:
        return "brand"
    if re.search(r"benefit", t):
        return "benefits"
    if re.search(r"solution|introduc", t):
        return "solution"
    if re.search(r"feature", t):
        return "features"
    return "text"


def _logo_for(theme: str, out: Path, src: str | None = None) -> str:
    """A logo with white lettering (the default one) is recoloured to charcoal on the light theme."""
    im = Image.open(src if src and Path(src).exists() else LOGO).convert("RGBA")
    if theme == "light":
        px = im.load()
        for y in range(im.height):
            for x in range(im.width):
                r, g, b, a = px[x, y]
                if a and min(r, g, b) > 190 and max(r, g, b) - min(r, g, b) < 40:     # near-white, unsaturated
                    px[x, y] = (30, 22, 18, a)
    im.save(out)
    return out.name


STOP = {"management", "dashboard", "actual", "operations", "report", "reports", "and", "the"}


def estimate_cues(items: list[str], narration: str, at: float, dur: float, start: float, end: float,
                  lead: float = 0.25) -> list[float]:
    """Absolute time at which each item (feature, screenshot, benefit) should appear: when the narrator reaches the
    word that names it. Position in the spoken line is estimated from character position (speech is roughly even).
    Items the narrator does not name are spread between their neighbours."""
    text, n = narration.lower(), max(1, len(narration))
    found, last = [], -1
    for it in items:
        stems = [w[:4] for w in re.findall(r"[a-z\u0900-\u097f]+", it.lower()) if len(w) >= 4 and w not in STOP]
        hits = [text.find(sm, last + 1) for sm in stems]
        hits = [h for h in hits if h >= 0]
        if hits:
            last = min(hits)
            found.append(last / n)
        else:
            found.append(None)
    k = len(items)
    fr = list(found)
    if fr and fr[0] is None:
        fr[0] = 0.0
    i = 0
    while i < k:                                   # fill gaps by interpolation
        if fr[i] is None:
            j = i
            while j < k and fr[j] is None:
                j += 1
            lo = fr[i - 1]
            hi = fr[j] if j < k else 1.0
            for m in range(i, j):
                fr[m] = lo + (hi - lo) * (m - i + 1) / (j - i + 1)
            i = j
        else:
            i += 1
    times = [max(start, at + f * dur - lead) for f in fr]
    if times:
        times[0] = start
    gap, top = 0.9, end - 0.6                      # keep items readable and inside the scene
    for m in range(1, k):
        times[m] = max(times[m], times[m - 1] + gap)
    if k > 1 and times[-1] > top:                  # not enough room: spread evenly instead
        times = [start + (end - start) * m / k for m in range(k)]
    return [round(x, 3) for x in times]


def detail_focus(im: Image.Image, cols: int = 3, rows: int = 4) -> list[float]:
    """Where a slow push-in should aim: the busiest part of the screenshot (most edges), pulled toward the
    upper-middle where interfaces keep their headings. Returns [x, y] in 0..1. Display only; pixels are untouched."""
    import numpy as np
    g = np.asarray(im.convert("L").resize((300, max(60, int(300 * im.height / im.width)))), dtype=float)
    gy, gx = np.abs(np.diff(g, axis=0))[:, :-1], np.abs(np.diff(g, axis=1))[:-1, :]
    mag = gx + gy
    h, w = mag.shape
    best, pos = -1.0, [0.5, 0.35]
    for r in range(rows):
        for c in range(cols):
            cell = mag[r * h // rows:(r + 1) * h // rows, c * w // cols:(c + 1) * w // cols]
            cx, cy = (c + .5) / cols, (r + .5) / rows
            score = cell.mean() * (1 - .25 * abs(cx - .5)) * (1 - .35 * max(0, cy - .45))
            score += 1e-3 * (1 - abs(cx - .5) - abs(cy - .35))      # tie-break toward the upper middle
            if score > best:
                best, pos = score, [round(cx, 3), round(cy, 3)]
    return pos


def build_data(plan: Plan, images: list[str], theme: str, work: Path, hook_image: str | None = None,
               cues: dict | None = None, kit=None) -> dict:
    work = Path(work)
    (work / "assets").mkdir(parents=True, exist_ok=True)
    shots = []
    for i, src in enumerate(images):
        dst = work / "assets" / f"shot_{i + 1}.png"
        im = Image.open(src).convert("RGB")
        im.save(dst)                                                    # original pixels, no resizing or redrawing
        title = plan.screenshots[i]["title"] if i < len(plan.screenshots) else f"Screen {i + 1}"
        shots.append({"src": f"assets/{dst.name}", "title": title, "aspect": im.width / im.height,
                      "focus": detail_focus(im)})
    logo = "assets/" + _logo_for(theme, work / "assets" / "logo.png", kit.logo if kit else None)
    if kit:
        kit.copy_fonts(work)
    hook = None
    if hook_image:
        shutil.copy(hook_image, work / "assets" / "hook.jpg")
        hook = "assets/hook.jpg"
    scenes = []
    for i, s in enumerate(plan.scenes):
        kind = classify(s, i, len(plan.scenes), bool(shots))
        scenes.append({"kind": kind, "title": s.title, "start": s.start, "end": s.end, "onscreen": s.onscreen,
                       "shots": shots if kind == "showcase" else [], "cues": (cues or {}).get(i)})
    return {"theme": theme, "brand": (kit.company if kit and kit.company else (plan.brand or "Your Company")), "logo": logo,
            "hookImage": hook, "kitCss": kit.stage_css() if kit else "", "rgb": kit.rgb_csv() if kit else "250,116,22",
            "labels": LABELS.get(plan.language, LABELS["english"]), "scenes": scenes,
            "total": plan.duration or (scenes[-1]["end"] if scenes else 0)}


def write_stage(data: dict, work: Path) -> Path:
    html = (HERE / "stage.html").read_text(encoding="utf-8").replace(
        "/*DATA*/", "window.DATA=" + json.dumps(data, ensure_ascii=False) + ";")
    out = Path(work) / "stage.html"
    out.write_text(html, encoding="utf-8")
    return out


def _playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError("Scene rendering needs one small package. Run:  pip install playwright   "
                           "(it uses the Chrome or Edge already on your computer, no browser download needed)") from None
    return sync_playwright


def _launch(pw):
    """Playwright's own Chromium if present, else the Chrome or Edge already installed on the computer."""
    errs = []
    for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
        try:
            return pw.chromium.launch(**kw, args=["--force-device-scale-factor=1", "--hide-scrollbars"])
        except Exception as e:  # noqa: BLE001
            errs.append(str(e).splitlines()[0])
    raise RuntimeError("No browser found for rendering scenes. Install Google Chrome, or run: "
                       "python -m playwright install chromium   (" + "; ".join(errs) + ")")


def render_stills(plan: Plan, images: list[str], theme: str, work: Path, times: list[float], hook_image=None,
                  cues: dict | None = None, kit=None) -> list[Path]:
    sync_playwright = _playwright()
    work = Path(work).resolve()
    page_path = write_stage(build_data(plan, images, theme, work, hook_image, cues, kit), work)
    outs = []
    with sync_playwright() as pw:
        br = _launch(pw)
        pg = br.new_page(viewport={"width": 1080, "height": 1920})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(page_path.as_uri())
        pg.wait_for_timeout(500)
        pg.evaluate("document.fonts.ready.then(()=>true)")
        for t in times:
            pg.evaluate(f"setTime({t})")
            o = work / f"still_{theme}_{t:05.1f}.png"
            pg.screenshot(path=str(o))
            outs.append(o)
        br.close()
    if errs:
        raise RuntimeError("Scene page error: " + errs[0])
    return outs


def render_range(page_path: str, fps: int, a: int, b: int, out: str, progress=None) -> None:
    """Render frames a..b-1 of the stage page into one H.264 file (frames are piped straight into FFmpeg)."""
    sync_playwright = _playwright()
    ff = subprocess.Popen([find_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-f", "image2pipe", "-framerate",
                           str(fps), "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                           "-pix_fmt", "yuv420p", "-r", str(fps), "-g", str(fps), str(out)],
                          stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    with sync_playwright() as pw:
        br = _launch(pw)
        pg = br.new_page(viewport={"width": 1080, "height": 1920})
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(Path(page_path).as_uri())
        pg.wait_for_timeout(500)
        pg.evaluate("document.fonts.ready.then(()=>true)")
        for i in range(a, b):
            pg.evaluate(f"setTime({i / fps})")
            ff.stdin.write(pg.screenshot(type="jpeg", quality=92))
            if errs:
                break
            if progress and (i - a) % 30 == 0:
                progress(i - a)
        br.close()
    ff.stdin.close()
    err = ff.stderr.read().decode(errors="replace")
    ff.wait()
    if errs:
        raise RuntimeError("Scene page error: " + errs[0])
    if ff.returncode:
        raise RuntimeError("FFmpeg failed while encoding the scenes:\n" + err[-800:])


def default_workers() -> int:
    import os
    return max(1, min(4, (os.cpu_count() or 4) // 4))


def render_video(plan: Plan, images: list[str], theme: str, work: Path, out: Path, fps: int = 30, hook_image=None,
                 log=print, workers: int | None = None, cues: dict | None = None, kit=None) -> Path:
    """Silent MP4 of the whole plan. The frames are split between several browser processes to save time,
    then joined without re-encoding."""
    import sys
    import threading
    import time

    work = Path(work).resolve()
    data = build_data(plan, images, theme, work, hook_image, cues, kit)
    page_path = write_stage(data, work)
    n = int(round(data["total"] * fps))
    out = Path(out).resolve()
    workers = max(1, min(workers or default_workers(), n))
    step = -(-n // workers)
    ranges = [(k * step, min(n, (k + 1) * step)) for k in range(workers) if k * step < n]
    parts = [work / f"part_{theme}_{k}.mp4" for k in range(len(ranges))]
    done = [0] * len(ranges)
    t0 = time.time()
    last = [0]

    def report():
        d = sum(done)
        if d - last[0] >= max(30, n // 12) or d >= n:
            last[0] = d
            el = time.time() - t0
            eta = el * (n - d) / d if d else 0
            log(f"  scenes ({theme}): {d}/{n} frames, about {int(eta // 60)} min {int(eta % 60)} s left "
                f"({len(ranges)} workers)")

    procs, threads, errors = [], [], []
    root = Path(__file__).resolve().parent.parent
    for k, (a, b) in enumerate(ranges):
        p = subprocess.Popen([sys.executable, "-m", "reelstudio.composer", str(page_path), str(fps), str(a), str(b),
                              str(parts[k])], cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        procs.append(p)

        def pump(k=k, p=p):
            for line in p.stdout:
                if line.startswith("F "):
                    done[k] = int(line[2:]) + 1
                    report()
            err = p.stderr.read()
            if p.wait():
                errors.append(err.strip().splitlines()[-1] if err.strip() else "worker failed")
        t = threading.Thread(target=pump, daemon=True)
        t.start()
        threads.append(t)
    for t in threads:
        t.join()
    if errors:
        raise RuntimeError("Scene rendering failed: " + errors[0])
    lst = work / f"parts_{theme}.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    r = subprocess.run([find_ffmpeg(), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i",
                        str(lst), "-c", "copy", "-movflags", "+faststart", str(out)], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("Could not join the scene parts:\n" + r.stderr[-600:])
    return out


if __name__ == "__main__":      # worker: python -m reelstudio.composer PAGE FPS START END OUT
    import sys
    _page, _fps, _a, _b, _out = sys.argv[1:6]
    try:
        render_range(_page, int(_fps), int(_a), int(_b), _out,
                     progress=lambda i: print(f"F {i}", flush=True))
        print(f"F {int(_b) - int(_a) - 1}", flush=True)
    except Exception as e:  # noqa: BLE001
        sys.exit(str(e))
