"""Illume Reel Studio dashboard.   Run:  python app.py        (add --mock to test without AI models)

One page, three steps: (1) pick what to make and add the content, (2) choose voice and style in the side panel,
(3) write / check the script and create the reel. Three ways to start: screenshots, a master prompt, or your own clip.
"""
import argparse
import os
import queue
import shutil
import threading
import time
from pathlib import Path

import gradio as gr

from reelstudio.clipmode import ClipProject, Section, frame_at, probe, propose_sections, run_clip, sample_frames, write_script as clip_write_script
from reelstudio.brandkit import BrandKit, list_kits, load_kit, save_kit
from reelstudio.config import Brand, Settings
from reelstudio import blur as blurtool
from reelstudio import planner
from reelstudio.promptreel import make_prompt_reel
from reelstudio.gemini import GeminiClient, GeminiError, describe_screenshots, jpeg_bytes, read_clip_text, usage_text
from reelstudio.llm import MockLLM, OllamaLLM
from reelstudio.pipeline import build_project, finish_reel
from reelstudio.tts import MockTTS
from reelstudio.voices import default_voice_id, list_voices, make_tts, preview, unload_parler

MAX_SHOTS = 10
MODES = ["Reel from screenshots", "Reel from a master prompt", "Add voiceover to my clip"]
LANGS = {"Hinglish": "hinglish", "Hindi": "hindi", "English": "english", "Hindi-heavy Hinglish": "hinglish_hindi"}
MOCK = bool(os.environ.get("REEL_MOCK"))
INDUS_DIR = os.environ.get("INDUS_DIR", "indus-pocket-tts")


GEM = {"on": False, "fx": True}
KIT = {"k": BrandKit()}


def get_llm():
    if MOCK:
        return MockLLM()
    local = OllamaLLM()
    if GEM["on"]:
        from reelstudio.gemini import GeminiClient
        from reelstudio.llm import GeminiLLM, HybridLLM
        c = GeminiClient(usage_path="work/gemini_usage.json")
        if c.key:
            return HybridLLM(GeminiLLM(c), local)
    return local


_TTS = {}


def get_tts(voice_id):
    if MOCK:
        return MockTTS()
    if voice_id not in _TTS:                 # keep each voice loaded: later previews and reels start at once
        _TTS[voice_id] = make_tts(voice_id, INDUS_DIR)
    return _TTS[voice_id]


def _paths(files):
    out = []
    for f in files or []:
        if f is None:                        # an empty upload box gives None, not a file
            continue
        out.append(f if isinstance(f, str) else getattr(f, "name", str(f)))
    return out


# ------------------------------------------------------------------ voices
def voice_choices(gender):
    g = None if gender == "All" else gender.lower()
    vs = list_voices(g)
    return [(f"{v.label}  ({v.gender}{'' if v.verified else ', not verified'})", v.id) for v in vs]


def on_gender(gender):
    choices = voice_choices(gender)
    ids = [c[1] for c in choices]
    d = default_voice_id()
    return gr.update(choices=choices, value=d if d in ids else (ids[0] if ids else None))


def on_preview(voice_id, language_label):
    if not voice_id:
        raise gr.Error("Pick a voice first.")
    try:
        return str(preview(get_tts(voice_id), LANGS[language_label], "voice_previews"))
    except Exception as e:  # noqa: BLE001
        raise gr.Error(f"Could not make the preview: {e}")


def hear_line(text, voice_id, language_label):
    """Speak one line with the chosen voice so it can be checked before the whole reel is rendered."""
    import hashlib
    text = (text or "").strip()
    if not text:
        raise gr.Error("This line is empty.")
    if not voice_id:
        raise gr.Error("Pick a voice first.")
    out = Path("voice_previews")
    out.mkdir(exist_ok=True)
    path = out / f"line_{hashlib.md5((voice_id + language_label + text).encode()).hexdigest()[:10]}.wav"
    try:
        if not path.exists():
            get_tts(voice_id).synth(text, path, LANGS[language_label])
    except Exception as e:  # noqa: BLE001
        raise gr.Error(f"Could not speak this line: {e}")
    return str(path)


def hear_row(rows, n, voice_id, language_label, col):
    """Speak row n of a scene table (col = index of the voiceover column)."""
    try:
        r = rows.values.tolist() if hasattr(rows, "values") else list(rows or [])
        return hear_line(str(r[int(n) - 1][col]), voice_id, language_label)
    except (IndexError, TypeError, ValueError):
        raise gr.Error("There is no such row.")


# ------------------------------------------------------------------ script
def _blur_ok(bl, images):
    """The blurred copies belong to the screenshots that are currently uploaded."""
    return bool(bl) and bl.get("src") == _paths(images)


def blur_run(images, words, bl):
    imgs = _paths(images)
    if not imgs:
        raise gr.Error("Upload the screenshots first.")
    hide = [w.strip() for w in (words or "").replace(",", "\n").splitlines() if w.strip()]
    work = Path("work") / time.strftime("blur_%Y%m%d_%H%M%S")
    try:
        outs, reasons = blurtool.blur_all(imgs, work, hide)
    except RuntimeError as e:
        raise gr.Error(str(e))
    rep = "\n".join(f"Screenshot {i + 1}: " + (", ".join(r) if r else "nothing found") for i, r in enumerate(reasons))
    rep += "\n\nLook at every picture. If something private is still visible, paint over it below."
    gal = [(o, f"Screenshot {i + 1}") for i, o in enumerate(outs)]
    return {"src": imgs, "blurred": outs}, gal, rep, False


def paint_load(bl, n):
    if not bl:
        raise gr.Error("Press 'Blur sensitive info' first.")
    return bl["blurred"][int(n) - 1]


def paint_apply(bl, n, editor):
    from PIL import Image, ImageChops

    if not bl:
        raise gr.Error("Press 'Blur sensitive info' first.")
    if not editor or editor.get("background") is None or editor.get("composite") is None:
        raise gr.Error("Load a screenshot into the painter and paint over the private parts first.")
    bg, comp = editor["background"].convert("RGB"), editor["composite"].convert("RGB")
    mask = ImageChops.difference(bg, comp).convert("L").point(lambda v: 255 if v > 12 else 0)
    if not mask.getbbox():
        raise gr.Error("Nothing was painted.")
    path = bl["blurred"][int(n) - 1]
    blurtool.paint_blur(path, mask)
    gal = [(o, f"Screenshot {i + 1}") for i, o in enumerate(bl["blurred"])]
    return gal, f"Screenshot {n}: painted area blurred.", False


def describe_with_gemini(images, approve, project, what, bl):
    if not _blur_ok(bl, images):
        raise gr.Error("Blur first: press 'Blur sensitive info' and check the previews. Only blurred copies are sent.")
    if not approve:
        raise gr.Error("Tick the box to confirm you checked the blurred previews and want to send them to Gemini.")
    try:
        d = describe_screenshots(_gem(), bl["blurred"], {"project_name": project, "what_it_does": what})
    except GeminiError as e:
        raise gr.Error(f"Gemini could not be used ({e.kind}): {e} Type the descriptions yourself, or press the button again in a minute.")
    return "\n".join(x.replace("\n", " ") for x in d)


def write_script(language_label, voice_id, target, nshots, company, project, what, features, result, cta,
                 images, logo, contact, music, descs="", use_blur=True, bl=None):
    imgs = _paths(images)
    if use_blur and bl:
        if not _blur_ok(bl, images):
            raise gr.Error("The screenshots changed after blurring. Press 'Blur sensitive info' again.")
        imgs = list(bl["blurred"])                 # the reel uses the blurred copies too
    feats = [f.strip() for f in (features or "").splitlines() if f.strip()]
    if not imgs:
        raise gr.Error("Upload at least one screenshot.")
    if not (project or "").strip() or not feats:
        raise gr.Error("Fill in the project name and at least one key feature (one per line).")
    if not voice_id:
        raise gr.Error("Pick a voice.")
    card = {"company": (company or "Your Company").strip(), "project_name": project.strip(),
            "what_it_does": (what or "").strip(), "key_features": feats,
            "result": (result or "").strip(), "cta": (cta or "").strip()}
    s = Settings(language=LANGS[language_label], target_seconds=float(target), n_shots=int(nshots), lead=0.15)
    kit = KIT["k"]
    kit.apply_settings(s)
    if kit.cta and not card["cta"]:
        card["cta"] = kit.cta
    dlist = [x.strip() for x in (descs or "").splitlines()]
    while dlist and not dlist[-1]:
        dlist.pop()
    if any(dlist):
        if len(dlist) != len(imgs):
            raise gr.Error(f"You gave {len(dlist)} description lines for {len(imgs)} screenshots. Write one line per "
                           "screenshot, in the same order (or clear the box to skip).")
        if len(imgs) > MAX_SHOTS - 3:
            raise gr.Error(f"With one line per screenshot, use at most {MAX_SHOTS - 3} screenshots.")
    else:
        dlist = None
    brand = kit.brand(card["company"])
    if _paths([logo]):
        brand.logo_path = _paths([logo])[0]
    brand.contact = (contact or "").strip()
    if not MOCK:
        unload_parler()                      # keep the GPU free for the script model
    try:
        p = build_project(card, imgs, s, get_llm(), log=lambda *_: None, descriptions=dlist)
    except RuntimeError as e:
        raise gr.Error(str(e))
    p.voice = voice_id
    work = Path("work") / time.strftime("ui_%Y%m%d_%H%M%S")
    work.mkdir(parents=True, exist_ok=True)
    p.save(work / "project.json")
    state = {"p": p, "s": s, "brand": brand, "work": str(work), "music": (_paths([music]) or [None])[0]}

    rows, texts, picks = [], [], []
    for i in range(MAX_SHOTS):
        if i < len(p.shots):
            sh = p.shots[i]
            rows.append(gr.update(visible=True))
            nice = {"cta": "Call to action"}.get(sh.role, sh.role.replace("_", " ").title())
            texts.append(gr.update(value=sh.narration, label=f"{i + 1}. {nice}"))
            picks.append(gr.update(choices=list(range(1, len(imgs) + 1)), value=sh.image_idx + 1))
        else:
            rows.append(gr.update(visible=False))
            texts.append(gr.update(value=""))
            picks.append(gr.update())
    status = (f"Script ready: {len(p.shots)} lines, {s.language}, voice {voice_id}. "
              "Edit any line, then press Create reel.")
    return [state, status] + rows + texts + picks


def regen_line(state, i, current):
    if not state:
        raise gr.Error("Write the script first.")
    p = state["p"]
    sh = p.shots[i]
    prev = (current or sh.narration).strip()
    try:
        return get_llm().rewrite_line(p.card, p.language, sh.role, prev, max(5, len(prev.split())))
    except RuntimeError as e:
        raise gr.Error(str(e))


# ------------------------------------------------------------------ render
def render(state, *vals):
    if not state:
        raise gr.Error("Write the script first.")
    texts, picks = vals[:MAX_SHOTS], vals[MAX_SHOTS:]
    p, s, brand = state["p"], state["s"], state["brand"]
    for i, sh in enumerate(p.shots):
        t = (texts[i] or "").strip()
        if not t:
            raise gr.Error(f"Line {i + 1} is empty.")
        sh.narration = t
        sh.image_idx = min(len(p.images) - 1, max(0, int(picks[i] or 1) - 1))
    out = Path(state["work"]) / "reel.mp4"
    q, result = queue.Queue(), {}

    def job():
        try:
            finish_reel(p, s, brand, get_llm(), get_tts(p.voice), Path(state["work"]), out,
                        state["music"], log=lambda m: q.put(str(m)))
            result["ok"] = True
        except Exception as e:  # noqa: BLE001
            result["err"] = str(e)
        finally:
            q.put(None)

    threading.Thread(target=job, daemon=True).start()
    log = ["Starting..."]
    keep = [gr.update() for _ in range(MAX_SHOTS)]
    while True:
        try:
            m = q.get(timeout=0.6)
        except queue.Empty:
            yield ["\n".join(log[-14:]), None, None] + keep
            continue
        if m is None:
            break
        log.append(m)
        yield ["\n".join(log[-14:]), None, None] + keep
    if "err" in result:
        raise gr.Error(result["err"])
    shown = [gr.update(value=sh.narration) if i < len(p.shots) else gr.update() for i, sh in enumerate(p.shots)]
    shown += [gr.update() for _ in range(MAX_SHOTS - len(shown))]
    warn = "".join(f"\nWARNING: {w}" for w in p.warnings)
    yield [f"Done: {p.total:.1f} s reel, voice {p.voice}.{warn}\nSaved to {out}", str(out), str(out)] + shown


# ------------------------------------------------------------------ premade clip (Mode B)
def _clip_project(info, table, language_label, voice_id):
    """Build a ClipProject from the editable table (Start, End, On-screen text, Narration)."""
    secs = []
    for i, row in enumerate(table or []):
        try:
            a, b = float(row[0]), float(row[1])
        except (TypeError, ValueError):
            raise gr.Error(f"Row {i + 1}: Start and End must be numbers (seconds).")
        if b - a < 1.5:
            raise gr.Error(f"Row {i + 1}: a section must be at least 1.5 s long.")
        secs.append(Section(len(secs) + 1, a, b, str(row[2] or "").strip(), str(row[3] or "").strip()))
    if not secs:
        raise gr.Error("There are no sections.")
    for x, y in zip(secs, secs[1:]):
        if y.start < x.end - 0.01:
            raise gr.Error(f"Sections {x.id} and {y.id} overlap.")
    return ClipProject(video=info["video"], duration=info["duration"], language=LANGS[language_label],
                       voice=voice_id or default_voice_id(), brief=info.get("brief", ""), sections=secs)


def clip_analyse(video, plan_rows=None):
    path = (_paths([video]) or [None])[0]
    if not path:
        raise gr.Error("Upload a clip first.")
    try:
        info = probe(path)
        work = Path("work") / time.strftime("clip_%Y%m%d_%H%M%S")
        work.mkdir(parents=True, exist_ok=True)
        secs = propose_sections(sample_frames(path, work / "frames"), info["duration"])
    except RuntimeError as e:
        raise gr.Error(str(e))
    st = {"video": path, "duration": info["duration"], "has_audio": info["has_audio"], "work": str(work)}
    table = [[x.start, x.end, "", ""] for x in secs]
    if plan_rows:                                     # sections come from the master prompt, not from picture changes
        table = [[r[0], min(float(r[1]), info["duration"]), r[2], r[3]] for r in plan_rows]
        msg = (f"Clip {info['duration']:.1f} s. Using the {len(table)} scenes from your master prompt "
               "(on-screen text and voiceover already filled in). Check them, then press Add voiceover.")
        return st, table, msg
    msg = (f"Clip {info['duration']:.1f} s, {info['width']}x{info['height']}, "
           f"{'has an audio track' if info['has_audio'] else 'no audio track'}. {len(secs)} sections proposed from the "
           "picture changes. Fix the times if needed, then type what is shown on screen in each row.")
    return st, table, msg


def clip_script(st, table, language_label, voice_id):
    if not st:
        raise gr.Error("Analyse the clip first.")
    cp = _clip_project(st, table, language_label, voice_id)
    for x in cp.sections:
        x.narration = ""
    if not MOCK:
        unload_parler()
    try:
        clip_write_script(cp, Settings(language=cp.language), get_llm())
    except RuntimeError as e:
        raise gr.Error(str(e))
    return [[x.start, x.end, x.onscreen, x.narration] for x in cp.sections], "Script written. Edit any Narration cell, then render."


def clip_render(st, table, language_label, voice_id, music_mode, music, captions, margin):
    if not st:
        raise gr.Error("Analyse the clip first.")
    cp = _clip_project(st, table, language_label, voice_id)
    if any(not x.narration for x in cp.sections):
        raise gr.Error("Every section needs a Narration line. Press 'Write script' (or type the lines).")
    mode = {"Keep original audio, lower it under the voice": "duck", "Keep original audio unchanged": "keep",
            "Remove original audio": "remove", "Replace with my music file": "replace"}[music_mode]
    mpath = (_paths([music]) or [None])[0]
    out = Path(st["work"]) / "clip_voiceover.mp4"
    q, result = queue.Queue(), {}

    def job():
        try:
            kit = KIT["k"]
            ks = Settings(language=cp.language)
            kit.apply_settings(ks)
            run_clip(cp, ks, kit.brand(), get_llm(), get_tts(cp.voice), Path(st["work"]), out,
                     mode, mpath, str(captions).lower(), int(margin), log=lambda m: q.put(str(m)))
            result["ok"] = True
        except Exception as e:  # noqa: BLE001
            result["err"] = str(e)
        finally:
            q.put(None)

    threading.Thread(target=job, daemon=True).start()
    log = ["Starting..."]
    while True:
        try:
            m = q.get(timeout=0.6)
        except queue.Empty:
            yield "\n".join(log[-14:]), None, None, gr.update()
            continue
        if m is None:
            break
        log.append(m)
        yield "\n".join(log[-14:]), None, None, gr.update()
    if "err" in result:
        raise gr.Error(result["err"])
    warn = "".join(f"\nWARNING: {w}" for w in cp.warnings)
    table2 = [[x.start, x.end, x.onscreen, x.narration] for x in cp.sections]
    yield f"Done: voiceover added, voice {cp.voice}.{warn}\nSaved to {out}", str(out), str(out), table2


# ------------------------------------------------------------------ Gemini helper (optional, off unless used)
def _gem():
    return GeminiClient(usage_path="work/gemini_usage.json")


def gem_status(req_limit, tok_limit):
    c = _gem()
    key = (f"A key is set in the GEMINI_API_KEY environment variable (ends ...{c.key[-4:]}). It is only used when you switch Gemini on."
           if c.key else "No key found (GEMINI_API_KEY is not set). Gemini is optional.")
    return key, usage_text(c, int(req_limit or 0), int(tok_limit or 0))


def gem_check(real, req_limit, tok_limit):
    c = _gem()
    r = c.check(real_request=bool(real))
    head = ("CONNECTED. " if r["ok"] else "NOT CONNECTED. ") + r["message"]
    key, usage = gem_status(req_limit, tok_limit)
    return key, head, usage


def _clip_key(table):
    """Identifies the section times the blurred frames were made for."""
    return [[round(float(r[0]), 2), round(float(r[1]), 2)] for r in (table or [])]


def clip_blur_frames(st, table, words):
    """Take one frame per section, blur sensitive text on this computer, and show the result. Only these blurred
    frames can be sent to Gemini; the plain frames never leave the computer."""
    if not st:
        raise gr.Error("Analyse the clip first.")
    if not table:
        raise gr.Error("There are no sections yet.")
    hide = [w.strip() for w in (words or "").replace(",", "\n").splitlines() if w.strip()]
    work = Path(st["work"]) / "send"
    shutil.rmtree(work, ignore_errors=True)
    raw = []
    try:
        for i, row in enumerate(table, 1):
            a, b = float(row[0]), float(row[1])
            t = min(a + 0.75 * (b - a), max(0.0, st["duration"] - 0.1))
            raw.append(str(frame_at(st["video"], t, work / "raw" / f"s_{i:02d}.png")))
        outs, reasons = blurtool.blur_all(raw, work / "blurred", hide)
    except RuntimeError as e:
        raise gr.Error(str(e))
    for p in raw:                                    # the plain frames are not needed any more
        Path(p).unlink(missing_ok=True)
    rep = "\n".join(f"Section {i + 1}: " + (", ".join(r) if r else "nothing found") for i, r in enumerate(reasons))
    rep += ("\n\nThe blur finds emails, phone numbers, long numbers and the words you listed. It does not hide faces, "
            "logos or pictures. Look at every frame, and do not approve if anything private is visible.")
    gal = [(o, f"Section {i + 1}  ({float(table[i][0]):.1f}-{float(table[i][1]):.1f}s)") for i, o in enumerate(outs)]
    st = dict(st, blurred={"key": _clip_key(table), "files": outs})
    return st, gal, rep, False


def clip_read_gemini(st, table, approve):
    if not st:
        raise gr.Error("Analyse the clip first.")
    bl = st.get("blurred")
    if not bl or bl["key"] != _clip_key(table):
        raise gr.Error("Blur first: press 'Blur and show the frames', then check them. Only blurred frames are sent.")
    if not approve:
        raise gr.Error("Tick the box to confirm you checked the blurred frames and want to send them to Gemini.")
    secs = [(i + 1, float(r[0]), float(r[1])) for i, r in enumerate(table or [])]
    try:
        res = read_clip_text(_gem(), [], secs, ready=[Path(f) for f in bl["files"]])
    except GeminiError as e:
        raise gr.Error(f"Gemini could not be used ({e.kind}): {e} You can type the on-screen text yourself.")
    new = [[r[0], r[1], res["sections"].get(i + 1, r[2]) or r[2], r[3]] for i, r in enumerate(table)]
    st = dict(st, brief=res["brief"])
    if res["has_captions"]:
        msg, cap = "Gemini read the text. This clip already seems to have captions, so Captions was set to Off.", "Off"
    else:
        msg, cap = "Gemini read the on-screen text. Check each row, fix mistakes, then write the script.", gr.update()
    return st, new, msg, cap


# ------------------------------------------------------------------ master prompt
LANG_LABEL = {"english": "English", "hindi": "Hindi", "hinglish": "Hinglish"}


def prompt_load_file(f):
    path = (_paths([f]) or [None])[0]
    return Path(path).read_text(encoding="utf-8", errors="replace") if path else ""


def prompt_read(text):
    if not (text or "").strip():
        raise gr.Error("Paste or upload your master prompt first.")
    try:
        plan = planner.parse(text, _gem())
    except (RuntimeError, GeminiError) as e:
        raise gr.Error(str(e))
    rows = [[s.id, s.start, s.end, planner.join_onscreen(s.onscreen), s.voiceover] for s in plan.scenes]
    shots = "\n".join(f"{x['title']}: {x['desc']}" for x in plan.screenshots)
    return plan.to_json(), planner.summary(plan), rows, LANG_LABEL.get(plan.language, "English"), shots


def prompt_to_clip(rows, plan_json):
    import json
    if not rows:
        raise gr.Error("Read the prompt first.")
    out = []
    for r in rows:
        try:
            out.append([float(r[1]), float(r[2]), str(r[3] or ""), str(r[4] or "").strip()])
        except (TypeError, ValueError):
            raise gr.Error("Start and End must be numbers.")
    return out, out, "Scenes sent. Now upload your clip below and press Analyse clip: the scenes will be filled in.", MODES[2]


def prompt_make(plan_json, rows, theme, language_label, voice_id, images, bl, hook=None):
    """Master prompt plan + screenshots -> finished reel(s) in the chosen theme(s)."""
    import json
    if not plan_json or not rows:
        raise gr.Error("Press 'Read the prompt' first.")
    imgs = _paths(images)
    if not imgs:
        raise gr.Error("Upload the screenshots first (they are used in the screenshot scene).")
    if bl:
        if not _blur_ok(bl, images):
            raise gr.Error("The screenshots changed after blurring. Press 'Blur sensitive info' again.")
        imgs = list(bl["blurred"])
    plan = planner.Plan.from_dict(json.loads(plan_json))
    for sc, r in zip(plan.scenes, rows):
        try:
            sc.start, sc.end = float(r[1]), float(r[2])
        except (TypeError, ValueError):
            raise gr.Error("Start and End must be numbers.")
        sc.voiceover = str(r[4] or "").strip()
        sc.onscreen = planner.split_onscreen(str(r[3] or ""), sc.onscreen)
    plan.language = LANGS[language_label]
    plan.duration = plan.scenes[-1].end
    themes = ["dark", "light"] if theme == "Both" else [theme.lower()]
    work = Path("work") / time.strftime("prompt_%Y%m%d_%H%M%S")
    q, result = queue.Queue(), {}

    def job():
        try:
            if not MOCK:
                unload_parler()
            result["outs"] = make_prompt_reel(plan, imgs, themes, get_llm(), get_tts(voice_id), voice_id, work / "w",
                                              work / "out", None, "remove", (hook if isinstance(hook, str) else getattr(hook, "name", None)),
                                              log=lambda m: q.put(str(m)),
                                              effects=GEM["fx"], kit=KIT["k"])
        except Exception as e:  # noqa: BLE001
            result["err"] = str(e)
        finally:
            q.put(None)

    threading.Thread(target=job, daemon=True).start()
    log = ["Starting... (each theme takes a few minutes)"]
    while True:
        try:
            m = q.get(timeout=0.8)
        except queue.Empty:
            yield "\n".join(log[-12:]), None, None, []
            continue
        if m is None:
            break
        log.append(m)
        yield "\n".join(log[-12:]), None, None, []
    if "err" in result:
        raise gr.Error(result["err"])
    outs = {o.stem.split("_")[1]: str(o) for o in result["outs"]}
    warn = "".join(f"\nWARNING: {w}" for w in plan.warnings)
    yield "Done." + warn, outs.get("dark"), outs.get("light"), list(outs.values())


# ------------------------------------------------------------------ layout
CSS = '\n:root{--ink:#14182B;--muted:#667085;--line:#E6E8F0;--bg:#F4F5FA;--card:#fff;--or:#FA7416;--or2:#FF9A4D}\n.gradio-container{background:var(--bg)!important;max-width:1280px!important;margin:auto!important;font-family:Inter,"Segoe UI",system-ui,sans-serif!important}\nfooter{display:none!important}\n#hero{background:linear-gradient(120deg,#12162B 0%,#1E2347 60%,#2A1F3A 100%);color:#fff;border-radius:18px;padding:26px 32px;margin:8px 0 18px;position:relative;overflow:hidden}\n#hero:after{content:"";position:absolute;right:-60px;top:-80px;width:300px;height:300px;border-radius:50%;background:radial-gradient(circle,rgba(250,116,22,.55),rgba(250,116,22,0) 70%)}\n#hero h1,#hero h1 *{color:#fff!important}\n#hero h1 b{color:#FF9A4D!important}\n#hero h1{margin:0;font-size:28px;font-weight:800;letter-spacing:-.01em}\n#hero h1 b{color:var(--or2)}\n#hero p{margin:6px 0 0;color:#B9BEDA;font-size:15px}\n#hero .badge{display:inline-block;margin-top:10px;background:#FA7416;color:#fff;border-radius:99px;padding:3px 12px;font-size:12px;font-weight:700}\n#steps{display:flex;gap:10px;margin:0 0 14px;flex-wrap:wrap}\n#steps .st{display:flex;align-items:center;gap:10px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 16px;font-weight:600;font-size:14px;color:var(--ink)}\n#steps .st i{font-style:normal;width:26px;height:26px;border-radius:50%;background:var(--or);color:#fff;display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:800}\n#steps .st span{color:var(--muted);font-weight:500}\n#modes{background:transparent!important;border:none!important;padding:0!important}\n#modes .wrap{display:grid!important;grid-template-columns:repeat(3,1fr);gap:12px}\n#modes label{background:var(--card)!important;border:2px solid var(--line)!important;border-radius:14px!important;padding:16px 18px!important;font-weight:700!important;font-size:15px!important;cursor:pointer;transition:.15s;justify-content:flex-start}\n#modes label:hover{border-color:var(--or2)!important}\n#modes label.selected,#modes label:has(input:checked){border-color:var(--or)!important;background:#FFF4EA!important;box-shadow:0 4px 14px rgba(250,116,22,.18)}\n#modes input[type=radio]{accent-color:var(--or)}\n.card{background:var(--card)!important;border:1px solid var(--line)!important;border-radius:16px!important;padding:20px 22px!important;box-shadow:0 2px 10px rgba(20,24,43,.04)}\n.side{position:sticky;top:12px}\n.sec{display:flex;align-items:center;gap:10px;margin:0 0 4px}\n.sec .n{width:28px;height:28px;border-radius:50%;background:var(--or);color:#fff;font-weight:800;display:flex;align-items:center;justify-content:center;font-size:14px}\n.sec h3{margin:0;font-size:18px;font-weight:800;color:var(--ink)}\n.hint{color:var(--muted);font-size:13.5px;margin:0 0 10px}\nbutton.primary,.gr-button-primary{background:linear-gradient(135deg,var(--or),#F0560B)!important;border:none!important;color:#fff!important;font-weight:700!important;border-radius:12px!important;padding:12px 22px!important;box-shadow:0 6px 16px rgba(250,116,22,.28)}\nbutton.primary:hover{filter:brightness(1.06)}\nbutton.secondary{border-radius:10px!important;font-weight:600!important}\n.go button{font-size:16px!important;padding:14px 26px!important}\ntextarea,input[type=text],input[type=number]{border-radius:10px!important}\n.block.padded{border-radius:12px}\n.progress-box textarea{font-family:ui-monospace,Consolas,monospace!important;font-size:12.5px!important;background:#0F1226!important;color:#D7DBF5!important}\n#modes,#modes .wrap,#modes fieldset{background:transparent!important}\n#modes label,#modes label span,#modes label *{color:#14182B!important;opacity:1!important}\n.card label,.card label span,.card .prose,.card p,.card h1,.card h2,.card h3,.card span.svelte-1gfkn6j{color:#14182B}\n.card .hint,.card .hint *{color:#667085!important}\n.card textarea,.card input[type=text],.card input[type=number],.card select{color:#14182B!important;background:#F4F5FA!important}\n.card ::placeholder{color:#98A2B3!important}\n.card .wrap-inner,.card .secondary-wrap,.card ul.options li{color:#14182B!important}\n.card button.secondary{background:#EEF0F6!important;color:#14182B!important;border:1px solid #E1E4EE!important}\n.card .label-wrap,.card .label-wrap span,.card .accordion *{color:#14182B!important}\n.card .block,.card .form,.card fieldset{background:transparent!important;border-color:#E6E8F0!important}\n.card table,.card th,.card td{color:#14182B!important}\n#steps .st,#steps .st *{color:#14182B}\n#steps .st span{color:#667085!important}\n@media(max-width:900px){#modes .wrap{grid-template-columns:1fr}.side{position:static}}\n'


def sec(n, title, hint=""):
    return gr.HTML(f'<div class="sec"><span class="n">{n}</span><h3>{title}</h3></div>' + (f'<p class="hint">{hint}</p>' if hint else ""))


def build_ui():
    d = default_voice_id()
    theme = gr.themes.Base(primary_hue=gr.themes.colors.orange, neutral_hue=gr.themes.colors.slate,
                           font=(gr.themes.Font("Inter"), gr.themes.Font("Segoe UI"), gr.themes.Font("system-ui"), gr.themes.Font("sans-serif")), radius_size=gr.themes.sizes.radius_md)
    with gr.Blocks(title="Illume Reel Studio", css=CSS, theme=theme,
                   js="() => { document.body.classList.remove('dark'); document.documentElement.classList.remove('dark'); }") as demo:
        gr.HTML('<div id="hero"><h1>Illume <b>Reel Studio</b></h1>'
                '<p>Turn screenshots, a master prompt or a clip you already have into a polished, narrated Instagram reel. '
                'Everything runs on this computer.</p>'
                + ('<span class="badge">TEST MODE: stand-in AI, not real output</span>' if MOCK else "") + '</div>')
        gr.HTML('<div id="steps"><div class="st"><i>1</i>Add your content <span>left</span></div>'
                '<div class="st"><i>2</i>Pick voice and style <span>right panel</span></div>'
                '<div class="st"><i>3</i>Check the script and create <span>bottom</span></div></div>')
        state, bl_state, cstate, plan_rows, pjson = gr.State(None), gr.State(None), gr.State(None), gr.State(None), gr.State("")
        mode = gr.Radio(MODES, value=MODES[0], label="What do you want to make?", elem_id="modes", show_label=False)

        with gr.Row(equal_height=False):
            # ---------------------------------------------------------------- main column
            with gr.Column(scale=7):
                # ---- A: project card
                with gr.Column(elem_classes="card") as gA_top:
                    sec(1, "Project details", "The script may use <b>only</b> what you write here.")
                    with gr.Row():
                        company = gr.Textbox(label="Company", value="Your Company")
                        project = gr.Textbox(label="Project name", placeholder="Restaurant Order Manager")
                    what = gr.Textbox(label="What it does (one sentence)", lines=2)
                    features = gr.Textbox(label="Key features (one per line, 2-4)", lines=4)
                    with gr.Row():
                        result = gr.Textbox(label="Verified result (optional)")
                        cta = gr.Textbox(label="Call to action (optional)", placeholder="Contact us today")
                # ---- P: master prompt
                with gr.Column(elem_classes="card", visible=False) as gP_top:
                    sec(1, "Master prompt", "Paste it (or load a .txt file). The app turns it into scenes you can edit.")
                    pfile = gr.File(label="Load from a .txt file (optional)", file_types=[".txt", ".md"], height=130)
                    ptext = gr.Textbox(label="Master prompt", lines=10)
                    pread = gr.Button("Read the prompt", variant="primary")
                    psummary = gr.Textbox(label="What I understood (check the warnings)", lines=4, interactive=False)
                    ptable = gr.Dataframe(headers=["Scene", "Start (s)", "End (s)", "On-screen text", "Voiceover"],
                                          datatype=["number", "number", "number", "str", "str"], col_count=(5, "fixed"),
                                          interactive=True, type="array", wrap=True, label="Scenes (edit freely)",
                                          column_widths=["9%", "9%", "9%", "36%", "37%"])
                    with gr.Row():
                        phn = gr.Number(label="Scene #", value=1, precision=0, scale=1)
                        phb = gr.Button("Hear this scene's voiceover", scale=2, size="sm")
                        pha = gr.Audio(show_label=False, type="filepath", autoplay=True, scale=3)
                    with gr.Row():
                        psend = gr.Button("Use these scenes for a clip I already have", size="sm")
                        pmsg = gr.Textbox(show_label=False, interactive=False, container=False, scale=3)
                # ---- C: own clip
                with gr.Column(elem_classes="card", visible=False) as gC:
                    sec(1, "Your clip", "Add a synced voiceover to a clip you already have. The video is not re-timed.")
                    clip_file = gr.File(label="Clip (MP4 / MOV)", file_types=["video"], height=110)
                    an_btn = gr.Button("Analyse clip", variant="primary")
                    cstatus = gr.Textbox(label="Status", interactive=False)
                    ctable = gr.Dataframe(headers=["Start (s)", "End (s)", "On-screen text", "Narration"],
                                          datatype=["number", "number", "str", "str"], col_count=(4, "fixed"),
                                          row_count=(1, "dynamic"), interactive=True, type="array", wrap=True,
                                          label="Sections (edit freely; add or delete rows)")
                    with gr.Accordion("Optional: let Gemini read the on-screen text (sends blurred frames to Google)", open=False):
                        gr.Markdown("Free-tier content may be used by Google. Frames are **blurred on this computer first**; "
                                    "only the blurred copies you see below can be sent. The blur hides emails, phone numbers, "
                                    "long numbers and any words you list, but **not faces, logos or pictures**, so check every frame.")
                        chide = gr.Textbox(label="Words to hide (optional, one per line: client names...)", lines=2)
                        show_btn = gr.Button("Blur and show the frames", size="sm")
                        cbl_report = gr.Textbox(label="What was blurred", lines=3, interactive=False)
                        gallery = gr.Gallery(label="Blurred frames (one per section): this is exactly what would be sent", columns=6, height=200)
                        approve = gr.Checkbox(label="I checked the blurred frames and approve sending them to Gemini", value=False)
                        gread_btn = gr.Button("Read on-screen text with Gemini", size="sm")
                    with gr.Row():
                        chn = gr.Number(label="Section #", value=1, precision=0, scale=1)
                        chb = gr.Button("Hear this section's narration", scale=2, size="sm")
                        cha = gr.Audio(show_label=False, type="filepath", autoplay=True, scale=3)
                    cs_btn = gr.Button("Write script from on-screen text")
                    with gr.Column(elem_classes="go"):
                        cr_btn = gr.Button("Add voiceover", variant="primary")
                    cprog = gr.Textbox(label="Progress", lines=6, interactive=False, elem_classes="progress-box")
                    cvideo = gr.Video(label="Result")
                    cdl = gr.File(label="Download MP4")
                # ---- A + P: screenshots (one place for both)
                with gr.Column(elem_classes="card") as gShots:
                    sec(1, "Screenshots", "Add them once. They are used by the screenshot reel and the master-prompt reel.")
                    images = gr.File(label="Screenshots (PNG / JPG)", file_count="multiple", file_types=["image"])
                    descs = gr.Textbox(label="What each screenshot shows (optional: one line per screenshot, same order)",
                                       lines=3, placeholder="Orders screen with live status\nInventory alerts list")
                    with gr.Accordion("Privacy: blur sensitive info (recommended)", open=False):
                        gr.Markdown("Blurring runs on this computer. Look at the blurred previews; only blurred copies can ever be sent to Gemini.")
                        hide = gr.Textbox(label="Words to hide, such as client names (one per line or comma separated)", lines=2)
                        blur_btn = gr.Button("Blur sensitive info (emails, phones, long numbers, listed words)", size="sm")
                        bl_report = gr.Textbox(label="What was blurred", lines=3, interactive=False)
                        bl_gallery = gr.Gallery(label="Blurred preview - check every picture", columns=4, height=220)
                        with gr.Accordion("Paint over anything it missed", open=False):
                            pnum = gr.Number(label="Screenshot #", value=1, precision=0)
                            pload = gr.Button("Load this screenshot into the painter", size="sm")
                            editor = gr.ImageEditor(type="pil", label="Paint over private parts with the brush",
                                                    brush=gr.Brush(default_size=40, colors=["#ff0000"], color_mode="fixed"),
                                                    transforms=(), sources=())
                            papply = gr.Button("Blur the painted parts", size="sm")
                        use_blur = gr.Checkbox(label="Use the blurred screenshots in the final reel too", value=True)
                        sapprove = gr.Checkbox(label="I checked the blurred previews and approve sending them to Gemini", value=False)
                        sdesc_btn = gr.Button("Describe blurred screenshots with Gemini", size="sm")
                # ---- A: script + render
                with gr.Column(elem_classes="card") as gA_bot:
                    sec(3, "Script and reel", "Press Write script, edit any line, then create the reel.")
                    with gr.Column(elem_classes="go"):
                        write_btn = gr.Button("Write script", variant="primary")
                    status1 = gr.Textbox(show_label=False, interactive=False, container=False)
                    rows, boxes, picks, hears = [], [], [], []
                    for i in range(MAX_SHOTS):
                        with gr.Row(visible=False) as row:
                            box = gr.Textbox(label=f"{i + 1}.", lines=2, scale=6)
                            pick = gr.Dropdown([1], value=1, label="Screenshot #", scale=1)
                            rb = gr.Button("Regenerate", scale=1, size="sm")
                            hb = gr.Button("Hear", scale=1, size="sm")
                        rb.click(lambda st, t, i=i: regen_line(st, i, t), [state, box], box)
                        hears.append(hb)
                        rows.append(row); boxes.append(box); picks.append(pick)
                    line_audio = gr.Audio(label="Line preview (press Hear next to a line)", type="filepath", autoplay=True)
                    with gr.Column(elem_classes="go"):
                        render_btn = gr.Button("Create reel", variant="primary")
                    status2 = gr.Textbox(label="Progress", lines=6, interactive=False, elem_classes="progress-box")
                    video = gr.Video(label="Your reel")
                    dl = gr.File(label="Download MP4")
                # ---- P: create
                with gr.Column(elem_classes="card", visible=False) as gP_bot:
                    sec(3, "Create the reel", "Dark and light are two looks of the same reel. Uses your screenshots, voice and scenes.")
                    hook_img = gr.File(label="Optional: a photo for the opening scene (stays on this computer)", file_types=["image"], height=100)
                    with gr.Column(elem_classes="go"):
                        pmake = gr.Button("Create reel", variant="primary")
                    pprog = gr.Textbox(label="Progress", lines=6, interactive=False, elem_classes="progress-box")
                    with gr.Row():
                        pvdark = gr.Video(label="Dark reel")
                        pvlight = gr.Video(label="Light reel")
                    pfiles = gr.File(label="Download", file_count="multiple")

            # ---------------------------------------------------------------- side panel
            with gr.Column(scale=4, elem_classes="side"):
                with gr.Column(elem_classes="card"):
                    sec(2, "Voice and style")
                    language = gr.Radio(list(LANGS), value="Hinglish", label="Language")
                    gender = gr.Radio(["All", "Female", "Male"], value="All", label="Voice")
                    ch = voice_choices("All")
                    voice = gr.Dropdown(ch, value=d if d in [c[1] for c in ch] else None, label="Voice", show_label=False)
                    prev_btn = gr.Button("Preview voice", size="sm")
                    prev_audio = gr.Audio(label="Preview", type="filepath", show_label=False)
                    ptheme = gr.Radio(["Dark", "Light", "Both"], value="Both", label="Look", visible=False)
                    fx_on = gr.Checkbox(label="Sound effects and light-sweep transitions", value=True, visible=False)
                    use_gem = gr.Checkbox(label="Let Gemini polish the script (text only, falls back to local)", value=False)
                    with gr.Column(visible=True) as sA:
                        target = gr.Slider(30, 45, value=40, step=1, label="Length (seconds)")
                        nshots = gr.Slider(5, MAX_SHOTS, value=7, step=1, label="Number of lines")
                    with gr.Accordion("Brand kit (colours, fonts, logo, sound)", open=False) as sBrand:
                        gr.Markdown("A kit keeps one organization's look together. Pick one, or set the fields and save a new kit.")
                        with gr.Row():
                            kit_pick = gr.Dropdown(["Default (built-in)"] + list_kits(), value="Default (built-in)", label="Kit", scale=3)
                            kit_load = gr.Button("Load", size="sm", scale=1)
                        kit_name = gr.Textbox(label="Kit name (to save)", value="Default (built-in)")
                        kit_company = gr.Textbox(label="Company name shown in the reel", value=Brand().company)
                        with gr.Row():
                            accent = gr.ColorPicker(label="Accent colour", value="#FA7416")
                            dark_bg = gr.ColorPicker(label="Dark background", value="#190E0A")
                            light_bg = gr.ColorPicker(label="Light background", value="#FFF0E2")
                        font_files = gr.File(label="Font files (.ttf / .otf, optional)", file_count="multiple",
                                             file_types=[".ttf", ".otf"], height=90)
                        with gr.Row():
                            font_heading = gr.Textbox(label="Heading font name (empty = first font file)")
                            font_body = gr.Textbox(label="Body font name (empty = last font file)")
                        with gr.Row():
                            caption_size = gr.Slider(40, 110, value=70, step=2, label="Caption size")
                            caption_color = gr.ColorPicker(label="Caption colour", value="#FFFFFF")
                        logo = gr.File(label="Logo (empty = default logo)", file_types=["image"], height=90)
                        contact = gr.Textbox(label="Contact line on end card", value=Brand().contact)
                        kit_cta = gr.Textbox(label="Call to action (empty = standard)")
                        music = gr.File(label="Background music (MP3 / WAV)", file_types=["audio"], height=90)
                        music_volume = gr.Slider(0.05, 0.8, value=0.30, step=0.05, label="Music volume")
                        sfx_volume = gr.Slider(0.0, 1.5, value=1.0, step=0.1, label="Sound-effects volume")
                        with gr.Row():
                            kit_save = gr.Button("Save kit", size="sm")
                            kit_msg = gr.Textbox(show_label=False, interactive=False, container=False, scale=3)
                    with gr.Column(visible=False) as sC:
                        cmode = gr.Radio(["Keep original audio, lower it under the voice", "Keep original audio unchanged",
                                          "Remove original audio", "Replace with my music file"],
                                         value="Keep original audio, lower it under the voice", label="Original music")
                        cmusic = gr.File(label="Music file (only for 'Replace')", file_types=["audio"], height=90)
                        ccap = gr.Radio(["Auto", "On", "Off"], value="Auto", label="Captions (Auto = only if the clip shows no text)")
                        cmargin = gr.Slider(0, 900, value=0, step=10, label="Caption height from bottom (px, 0 = auto)")
                with gr.Column(elem_classes="card"):
                    with gr.Accordion("System check", open=False):
                        gr.Markdown("Checks FFmpeg, Ollama, the scene-rendering browser, voices and the optional Gemini key.")
                        chk_btn = gr.Button("Run check", size="sm")
                        chk_out = gr.HTML()
                    with gr.Accordion("Gemini connection (optional)", open=False):
                        gr.Markdown("Gemini is never used unless you switch it on. Key: set the `GEMINI_API_KEY` environment variable.")
                        gkey = gr.Textbox(label="Key", interactive=False)
                        with gr.Row():
                            gcheck = gr.Button("Check (free)", size="sm")
                            greal = gr.Button("Test request", size="sm")
                        gmsg = gr.Textbox(label="Status", interactive=False, lines=2)
                        rlim = gr.Number(label="Daily request limit (0 = unknown)", value=0, precision=0)
                        tlim = gr.Number(label="Daily token limit (0 = unknown)", value=0, precision=0)
                        gusage = gr.Textbox(label="Usage counted by this app", interactive=False, lines=4)
                        grefresh = gr.Button("Refresh usage", size="sm")

        # ---------------------------------------------------------------- show only what the chosen mode needs
        def on_mode(m):
            a, p, c = m == MODES[0], m == MODES[1], m == MODES[2]
            u = gr.update
            return [u(visible=a), u(visible=p), u(visible=c), u(visible=a or p), u(visible=a), u(visible=a), u(visible=p),
                    u(visible=a), u(visible=True), u(visible=p), u(visible=p), u(visible=c), u(visible=not c)]

        mode.change(on_mode, mode, [gA_top, gP_top, gC, gShots, descs, gA_bot, gP_bot, sA, sBrand, ptheme, fx_on, sC, use_gem])

        def run_doctor():
            from reelstudio.doctor import report_html, run_checks
            return report_html(run_checks())

        chk_btn.click(run_doctor, None, chk_out)
        kit_inputs = [kit_name, kit_company, accent, dark_bg, light_bg, font_files, font_heading, font_body,
                      caption_size, caption_color, logo, contact, kit_cta, music, music_volume, fx_on, sfx_volume,
                      voice, language]

        def kit_build(name, comp, acc, dbg, lbg, ffiles, fh, fb, csz, ccol, lg, ct, cta_t, mus, mvol, sfx, svol, v, lang):
            return BrandKit(name=(name or "My kit").strip(), company=(comp or "").strip() or "Your Company",
                            contact=(ct or "").strip(), cta=(cta_t or "").strip(), accent=acc or "#FA7416",
                            dark_bg=dbg or "#190E0A", light_bg=lbg or "#FFF0E2", font_heading=(fh or "").strip(),
                            font_body=(fb or "").strip(), font_files=_paths(ffiles), caption_size=int(csz or 70),
                            caption_color=ccol or "#FFFFFF", logo=(_paths([lg]) or [""])[0],
                            music=(_paths([mus]) or [""])[0], music_volume=float(mvol or 0.3), sfx=bool(sfx),
                            sfx_volume=float(svol if svol is not None else 1.0), voice=v or "",
                            language=lang or "")

        def kit_update(*vals):
            KIT["k"] = kit_build(*vals)

        for c in kit_inputs[:-2]:
            c.change(kit_update, kit_inputs, None)

        def kit_do_load(pick):
            try:
                k = load_kit(pick)
            except Exception as e:  # noqa: BLE001
                raise gr.Error(str(e))
            KIT["k"] = k
            lang_label = next((n for n, v in LANGS.items() if v == k.language), None)
            u = gr.update
            return [k.name, k.company, k.accent, k.dark_bg, k.light_bg, k.font_files or None, k.font_heading,
                    k.font_body, k.caption_size, k.caption_color, k.logo or None, k.contact, k.cta,
                    k.music or None, k.music_volume, k.sfx, k.sfx_volume,
                    u(value=k.voice) if k.voice else u(), u(value=lang_label) if lang_label else u(),
                    k.company, f"Loaded kit: {k.name}"]

        def kit_do_save(*vals):
            k = kit_build(*vals)
            if k.name.lower().startswith("default (built-in)"):
                raise gr.Error("Give the kit its own name first (the built-in kit cannot be overwritten).")
            save_kit(k)
            KIT["k"] = k
            names = ["Default (built-in)"] + list_kits()
            return gr.update(choices=names, value=next((n for n in names if n.lower().replace(" ", "-") == k.name.lower().replace(" ", "-")), names[0])), f"Saved kit '{k.name}' in the brandkits folder."

        kit_load.click(kit_do_load, kit_pick, kit_inputs + [company, kit_msg])
        kit_save.click(kit_do_save, kit_inputs, [kit_pick, kit_msg])

        fx_on.change(lambda v: GEM.update(fx=bool(v)), fx_on, None)
        use_gem.change(lambda v: GEM.update(on=bool(v)), use_gem, None)
        gcheck.click(lambda a, b: gem_check(False, a, b), [rlim, tlim], [gkey, gmsg, gusage])
        greal.click(lambda a, b: gem_check(True, a, b), [rlim, tlim], [gkey, gmsg, gusage])
        grefresh.click(gem_status, [rlim, tlim], [gkey, gusage])
        demo.load(gem_status, [rlim, tlim], [gkey, gusage])
        show_btn.click(clip_blur_frames, [cstate, ctable, chide], [cstate, gallery, cbl_report, approve])
        gread_btn.click(clip_read_gemini, [cstate, ctable, approve], [cstate, ctable, cstatus, ccap])
        blur_btn.click(blur_run, [images, hide, bl_state], [bl_state, bl_gallery, bl_report, sapprove])
        pload.click(paint_load, [bl_state, pnum], editor)
        papply.click(paint_apply, [bl_state, pnum, editor], [bl_gallery, bl_report, sapprove])
        sdesc_btn.click(describe_with_gemini, [images, sapprove, project, what, bl_state], descs)
        gender.change(on_gender, gender, voice)
        prev_btn.click(on_preview, [voice, language], prev_audio)
        for hb, bx in zip(hears, boxes):
            hb.click(hear_line, [bx, voice, language], line_audio)
        phb.click(lambda r, n, v, l: hear_row(r, n, v, l, 4), [ptable, phn, voice, language], pha)
        chb.click(lambda r, n, v, l: hear_row(r, n, v, l, 3), [ctable, chn, voice, language], cha)
        write_btn.click(write_script,
                        [language, voice, target, nshots, company, project, what, features, result, cta,
                         images, logo, contact, music, descs, use_blur, bl_state],
                        [state, status1] + rows + boxes + picks)
        an_btn.click(clip_analyse, [clip_file, plan_rows], [cstate, ctable, cstatus])
        pmake.click(prompt_make, [pjson, ptable, ptheme, language, voice, images, bl_state, hook_img], [pprog, pvdark, pvlight, pfiles])
        pfile.change(prompt_load_file, pfile, ptext)
        pread.click(prompt_read, ptext, [pjson, psummary, ptable, language, descs])
        psend.click(prompt_to_clip, [ptable, pjson], [plan_rows, ctable, pmsg, mode])
        cs_btn.click(clip_script, [cstate, ctable, language, voice], [ctable, cstatus])
        cr_btn.click(clip_render, [cstate, ctable, language, voice, cmode, cmusic, ccap, cmargin],
                     [cprog, cvideo, cdl, ctable])
        render_btn.click(render, [state] + boxes + picks, [status2, video, dl] + boxes)
    return demo


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="stand-in AI models (testing)")
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    if a.mock:
        os.environ["REEL_MOCK"] = "1"
        MOCK = True
    import socket
    import warnings
    warnings.filterwarnings("ignore", category=DeprecationWarning)

    def _free(port: int) -> bool:
        with socket.socket() as sk:
            return sk.connect_ex(("127.0.0.1", port)) != 0

    port = next((x for x in range(a.port, a.port + 20) if _free(x)), a.port)
    if port != a.port:
        print(f"Port {a.port} is already in use (Illume Reel Studio may already be open in another window). "
              f"Using port {port} instead.")
    build_ui().queue().launch(server_name="127.0.0.1", server_port=port, inbrowser=not a.no_browser)
