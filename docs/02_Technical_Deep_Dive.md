# Illume Reel Studio: Technical Deep Dive

*Everything about how the studio is built: models, how each is used, files, algorithms, settings, constraints and history. Companion to `01_Features_and_Models.md`.*

---

## 1. Purpose and design principles

- **Local first.** Script, voice, blur, scene rendering and video assembly run on the user's laptop (ASUS ROG Strix G16, i7-13650HX, RTX 4050 6 GB, 16 GB RAM, Windows). Project root is the folder with `app.py`, the package is `reelstudio/`, the virtual environment is `.venv`.
- **Gemini is optional.** Free tier, small token budget, off unless used, always falls back to the local model.
- **Privacy.** Gemini only ever receives blurred, user-approved images, or text. Blur runs first and locally. The user approves before anything is sent. Keys are set in the `GEMINI_API_KEY` environment variable and never pasted into chat or the UI.
- **Projects are temporary; configuration persists.** There is no project library (it was deliberately left out because the studio is used for different organizations), so the content of a reel (screenshots, script, plan) is never stored as a project. Temporary work folders and voice previews are scratch files. What does persist: brand kits (`brandkits/<slug>/brand.json` plus copied fonts and logo), downloaded models, environment settings such as `GEMINI_API_KEY`, and a local Gemini usage counter (a count only, no content).
- **Truthful scripts.** The script may use only what the project card or prompt contains. Numbers that do not appear in the source are rejected.
- **Original pixels.** Screenshots are never redrawn or resized destructively. Zoom and framing are display transforms only.

## 2. Technology stack

| Layer | Technology |
|---|---|
| Language | Python 3.11+ |
| UI | Gradio `>=5,<6` with `huggingface-hub>=0.34,<1.0` (Gradio 6 needs hub ≥1.16, but the Parler code via transformers 4.x needs <1.0, so both are pinned together) |
| Local LLM | Ollama serving `qwen3.5:4b` |
| Cloud LLM (optional) | Google Gemini REST API (`generativelanguage.googleapis.com/v1beta`) |
| TTS | Indic Parler-TTS (GPU), Indus Pocket TTS (CPU) |
| OCR | `rapidocr-onnxruntime` (offline) |
| Scene rendering | Playwright driving Chromium, falling back to installed Chrome, then Edge |
| Media | FFmpeg and ffprobe (H.264, AAC, libass, sidechaincompress, loudnorm) |
| Imaging / audio | Pillow, NumPy, soundfile |
| HTTP | requests |
| GPU | PyTorch cu128 |
| Tests | pytest (37 tests) |

## 3. Models: how each one is used

### 3.1 Qwen3.5-4B via Ollama (default script writer)
- Endpoint `http://localhost:11434/api/chat` and `/api/generate`.
- Settings: `think: false`, `format: "json"`, `stream: false`, `keep_alive: "2m"`, `num_ctx: 4096`.
- Temperatures: 0.6 default; 0.9 when rewriting one line (needs variety); 0.3 when shortening (needs fidelity).
- `unload()` sends `keep_alive: 0` to free VRAM before the GPU voice is loaded.
- Every answer is JSON and is validated: the number of lines must match, word limits must hold, and `invented_numbers(text, source)` must find nothing. Invalid answers are retried with feedback. A last resort for shortening is truncating words.
- Class `OllamaLLM` (in `llm.py`) has five methods used throughout the studio: `generate_script`, `generate_bound_script`, `generate_clip_script`, `rewrite_line`, `shorten_line`.
- `MockLLM` has the same methods and is used by `--mock` and the tests.

### 3.2 Google Gemini (optional helper)
- Client `GeminiClient` in `gemini.py`, REST only (no SDK).
- **Model choice.** The client lists the models available to the user's own key and picks the newest stable Flash model, excluding names containing `preview`, `exp`, `image`, `tts`, `audio`, `live`, `thinking`, `latest`. On this account that is `gemini-3.8-flash`. `GEMINI_MODEL` pins a specific one.
- **Resilience.** Retry on HTTP 503 and timeouts, then fallback models. Timeouts count as "busy", not "network". Thinking is disabled (`thinkingBudget: 0`) because only extraction is needed; if a model rejects that setting, the client retries without it.
- **Token economy.** Images are downscaled JPEGs (512 px for clip frames, 640 px for screenshot descriptions, quality 70). One compact request per task. Local usage counter in `work/gemini_usage.json` (the API reports no remaining quota); the user may enter daily limits to see "remaining".
- **Errors.** `GeminiError(kind)` with kinds `nokey`, `auth`, `quota`, `network`, `busy`, `model`, `other`.
- **Uses (all opt-in):**
  1. Read a free-form master prompt into a scene plan (text only).
  2. Describe blurred screenshots in caption style, one line per screenshot (images, only after approval).
  3. Read the on-screen text of a premade clip from one frame per section. Each frame is taken at 720 px (`frame_at`), blurred locally with the same OCR blur as screenshots, shown to the user, and sent only after approval; the plain frames are deleted after blurring. The approval is tied to the section times, so changing the sections requires blurring again.
  4. Write, shorten and rewrite script lines via `GeminiLLM` (text only, compact prompts, retry once with feedback).
- **Hybrid wrapper.** `HybridLLM(GeminiLLM, OllamaLLM)` tries Gemini first. After a hard failure (`nokey`, `auth`, `quota`, `network`, `busy`, `model`) it stops using Gemini for the rest of that run and uses the local model. A dashboard checkbox ("Let Gemini polish the script") switches it on through `get_llm()`.

### 3.3 Indic Parler-TTS (GPU voices)
- Model `ai4bharat/indic-parler-tts` (gated on Hugging Face; the user's account accepted access).
- Voices (in `voices.json`): **Rani** (female, verified, default `parler_rani`), **Divya** (female), **Rohit** (male), **Aman** (male). The speaker is chosen by name inside the description prompt: "*<Speaker>'s voice is clear, confident and professional, with a moderate pace and natural intonation, recorded very close with almost no background noise.*"
- Precision: bf16 on CUDA, fp32 on CPU, with autocast as a safety net.
- **One shared model.** All Parler voices share one loaded model (`_PARLER`). When the GPU is needed (for example by Ollama), it is parked in RAM (`unload_parler()`) and moved back on demand.
- Output is written at the model's sampling rate, then silence is trimmed (`trim_silence`: threshold 0.008, keep 0.06 s) so timing is tight.

### 3.4 Indus Pocket TTS (CPU voice)
- Folder `indus-pocket-tts/` next to `app.py`; Hindi/Hinglish, bundled "Inaya" voice, 24 kHz, int8 weights.
- `speak.py` provides `load(int8, threads)`, `synthesize(model, voice, text, out)` and its own number/date normaliser (amounts and dates are spoken as Hindi words, identifiers digit by digit).
- `IndusTTS` imports `speak.py` by path (module name `indus_speak`), calls `load()` once and reuses the model for every line. Threads: half the cores, clamped to 2–6. If importing or synthesis fails it falls back to running `speak.py` once per line.
- `get_tts()` in `app.py` caches each voice so previews and reels do not reload it.

### 3.5 RapidOCR (blur tool)
- Offline OCR returns text lines with boxes. `classify()` flags emails, phone numbers, long digit runs, and any words the user lists. `pixelate_region()` pixelates each box with padding. Manual painting is supported through a Gradio image editor (`paint_blur`).

## 4. Pipelines

### 4.1 Mode A: reel from screenshots (`pipeline.py`, `render.py`, `make_reel.py`)
1. **Project card** → `build_project()` creates a `Project` (`schema.py`): shots with role, narration, image, motion.
2. **Roles.** `roles_for_screens(n)` gives `hook, project, feature × (n−1), benefit, cta`: one line per screenshot, so each picture is bound to its own line. (An earlier design with fixed roles caused sync problems, which this fixed.)
3. **Screenshot descriptions** (optional, from the user or Gemini) are passed to `generate_bound_script`, which writes each line about its own screen.
4. **Word budget** (`fit.word_budget`): total speech seconds = target − (shots × (lead + gap) + end card); words = seconds × 2.5 words/s; per-shot words = total / n_shots (min 5).
5. **TTS** for each line; real durations measured.
6. **Fit engine** (`fit.py`): timeline = per shot `max(min_shot, lead + narration/speed + gap + hold)`, plus end card. Too long → shorten lines (LLM) → shrink gaps → speed up (max 8 %). Too short → hold shots longer → longer end card → warn.
7. **Canvas** per screenshot (`layouts.make_canvas`), **end card** image (logo, contact line, CTA).
8. **Captions** (`captions.py`): ASS subtitles, 4 words per chunk, size 70, bottom margin 380 px (clear of Instagram UI).
9. **Render** (`render.py`): each shot becomes a clip with FFmpeg `zoompan` over a 2× upscale (H.264 veryfast CRF 17), cross-faded (0.25 s), narration placed per shot, music added and ducked, final encode H.264 medium CRF 19, yuv420p, AAC stereo 192 kbps, loudness −14 LUFS.

### 4.2 Mode B: premade clip + voiceover (`clipmode.py`, `make_clip.py`)
- The video is never re-timed. Each **section** is a fixed slot `[start, end]`. Narration is written from that slot's on-screen text, sized to the slot, and starts at `slot start + 0.25 s`.
- **Analyse**: ffprobe, then frames sampled at 1 fps (320 px wide); section boundaries proposed from frame-to-frame differences (`propose_sections`, minimum 2 s). Sections can be edited, added or deleted, or loaded from JSON or from a master prompt.
- **Script**: `generate_clip_script(onscreen, budgets, language, brief)`; budgets come from slot length. Email addresses are not read aloud ("contact us / comment below").
- **Fit** (`fit_clip`): same ideas as Mode A (shorten → speed ≤ 8 % → warn).
- **Original audio**: keep and duck under the voice, keep unchanged, remove, or replace with a music file. Ducking uses `sidechaincompress` (threshold 0.012, ratio 14, attack 20 ms, release 450 ms).
- **Captions**: Auto / On / Off. Auto means on only if no section has on-screen text. Caption height is placed in a calm area of the frames (`calm_caption_margin`, 260–900 px) unless set manually.
- **Render**: filter graph inline in `-filter_complex` (the user's newer FFmpeg lacks `-filter_complex_script`) → `mix.wav` → `mix.m4a` (stereo AAC 160 kbps) → copy-mux with the video (`-c:v copy` when there are no captions). Steps are time-limited (mix 120 s, encode 60 s, attach 180 s) with one single-thread retry; the last command is saved to `last_ffmpeg_command.txt`.
- **Optional sound effects** track is mixed in at volume 0.5 before loudness normalisation.

### 4.3 Master-prompt reel (`planner.py`, `promptreel.py`, `composer.py`, `stage/stage.html`)
1. **Plan reading** (`planner.parse`): a local regex parser handles structured prompts (scenes, times, on-screen text, voiceover, brand, rules, contact). A free-form prompt can go to Gemini (text only). `validate()` warns, for example "Scene 6: 17 words in 6 s is too fast".
2. **Scenes table** (editable): scene, start, end, on-screen text, voiceover. On-screen text joins/splits lines safely (`join_onscreen`/`split_onscreen`, so an email keeps no trailing period).
3. **Voice first.** `make_prompt_reel` calls `fit_clip` first (voice generated and fitted to the scene slots), then computes **cues** (`estimate_cues`): for scenes with lists (features, screenshots, benefits), each item's appearance time is estimated from the word position where the narrator names it.
4. **Scene kinds** (`composer.classify`): `hook`, `solution`, `features`, `showcase`, `benefits`, `brand`, `text`.
5. **Stage** (`stage.html`): HTML/CSS/JS templates, dark and light themes. A function `setTime(t)` positions everything for time `t`, so any frame can be drawn on demand. Scene crossfade 0.35 s; item windows via `win(s, n, d)`.
6. **Frame rendering** (`composer.render_video`): headless Chromium (Playwright; bundled Chromium → Chrome → Edge) screenshots frames at 1080×1920, piped to FFmpeg. Rendering is **parallel** with worker subprocesses (`default_workers = min(4, cpu // 4)`), with an ETA in the progress box. Output is a silent MP4.
7. **Audio mix**: `render_clip` mixes the voice (and optional sound effects, optional music) onto the silent video, no captions (the scenes carry their own text).
8. **Looks**: Dark, Light or Both; each produces its own MP4.
9. **Screenshots in scenes**: placed in phone or laptop frames; slow push-in (up to 22 %) toward a focus point chosen by `detail_focus()` (grid of edge energy, tie-break toward the upper middle); optional photo behind the opening scene.
10. **Effects**: orange light streak across each scene boundary (canvas), particles, animated cards.

### 4.4 Sound effects (`sfx.py`)
Synthesised with NumPy (no downloaded files, no licences), 44.1 kHz: `whoosh` (low-passed noise sweep, 0.45 s) at each scene change; `pop` (falling-pitch sine) when an item appears; `ding` (1320 + 1980 Hz) for benefits; `impact` (descending sine) at the start and on the end card. Gains 0.4–0.6, track scaled 0.5 and mixed under the voice. `events_for()` builds the event list from the plan and cues; `build_track()` writes a stereo WAV.

## 5. User interface (`app.py`)

One page, no tabs, light theme forced (so dark-mode browsers do not wash out text); custom CSS in an orange accent `#FA7416` and dark navy.
- **Top:** hero, 3-step guide, three mode cards.
- **Left column (content):** Project details (Mode A) / Master prompt + scenes table + "Hear scene" + "use for my clip" (prompt mode) / Your clip + sections table + Gemini frame reading + "Hear section" (clip mode); a shared **Screenshots** card (uploads, optional descriptions, Privacy accordion: hide words, blur, preview, painter, approvals, Gemini describe); the **Script and reel** or **Create** card with progress log and videos.
- **Right column (voice and style):** language, voice (All/Female/Male + dropdown + preview), look (dark/light/both), sound effects, Gemini polish, length, number of lines, brand/audio accordion, clip options, **System check**, **Gemini connection**.
- Visibility per mode is controlled by `on_mode()`. Long jobs run in worker threads and stream progress through a queue.
- On launch the app picks the next free port if 7860 is busy (a stale copy of the app is the usual cause).

### 5.1 Brand kit (`brandkit.py`)
A `BrandKit` holds company name, contact line, call to action, accent / dark / light colours, font files and names,
caption size and colour, logo, music and its volume, sound-effects flag and volume, and default voice and language.
Kits are folders `brandkits/<name>/brand.json` with their logo, fonts and music; the built-in kit is the default look.
Colours from the page (`#abc`, `rgb()`, `rgba()`) are normalised to `#RRGGBB`. `stage_css()` re-colours and re-fonts the
animated scenes (CSS variables plus `@font-face`); `apply_settings()` sets caption font, size and colour; font files are
copied next to the caption file and referenced by a relative `fontsdir` (drive letters and colons break FFmpeg filter strings
on Windows).

## 6. File map

```
<project folder>
├─ app.py                 Gradio dashboard (all handlers and layout)
├─ make_reel.py           CLI: Mode A (also --describe)
├─ make_clip.py           CLI: Mode B (--analyse, --stage script, --mock, ...)
├─ make_prompt_reel.py    CLI: master prompt reel (--theme dark|light|both, --no-effects)
├─ run_app.bat · check_system.bat · make_shortcut.bat
├─ requirements.txt · README.md · SETUP.md · voices.json
├─ indus-pocket-tts\      Indus model and speak.py (separate download)
├─ assets\logo_default.png
├─ samples\               fake screenshots, card.json, music.wav, example prompt and sections
├─ tests\                 37 tests
└─ reelstudio\
   ├─ config.py           Settings, Brand, LANG_RULES, DEFAULT_CTA, roles
   ├─ schema.py           Project / Shot data classes
   ├─ llm.py              OllamaLLM, GeminiLLM, HybridLLM, MockLLM, invented_numbers
   ├─ gemini.py           GeminiClient, usage counter, describe, read clip text
   ├─ tts.py · voices.py  IndusTTS, ParlerTTS, MockTTS, voice registry, previews
   ├─ fit.py              word budget, timeline, fit engine
   ├─ pipeline.py         build_project, finish_reel (Mode A)
   ├─ layouts.py          screenshot canvases, end card
   ├─ captions.py         ASS subtitle builder
   ├─ render.py           FFmpeg render for Mode A, find_ffmpeg
   ├─ clipmode.py         Mode B and the shared voice/mix engine
   ├─ planner.py          master prompt → scenes
   ├─ promptreel.py       master-prompt reel orchestration
   ├─ composer.py         scene data, frame rendering, parallel workers, detail_focus
   ├─ stage\stage.html    animated scene templates (dark/light)
   ├─ sfx.py              synthesised sound effects
   ├─ brandkit.py         brand kits (colours, fonts, logo, music, effects)
   ├─ blur.py             OCR blur tool
   └─ doctor.py           system check
```

## 7. Key settings (defaults)

| Setting | Value |
|---|---|
| Canvas / frame rate | 1080×1920 / 30 fps |
| Target length | 30–45 s (default 40 s) |
| Lines | 5–10 (default 7) |
| Speaking rate used for budgets | 2.5 words/s (measured 2.1–3.2 with Indus) |
| Lead / gap / min shot / end card | 0.25 s / 0.45 s / 2.5 s / 3.0 s |
| Cross-fade (Mode A) / (scenes) | 0.25 s / 0.35 s |
| Max speed-up | 8 % |
| Captions | size 70, 4 words per chunk, bottom margin 380 px |
| Music volume / ducking | 0.30 / threshold 0.012, ratio 14, release 450 ms |
| Loudness | −14 LUFS, true peak −1.5 dB, LRA 11 |
| Video encode | H.264, CRF 17 (clips) / 19 (final), yuv420p |
| Audio encode | AAC stereo, 192 kbps (Mode A) / 160 kbps (Mode B), 44.1 kHz |
| Contact line | empty by default; set it in the Brand kit or per reel |

## 8. Environment constraints and lessons learned

- **FFmpeg build.** The user's FFmpeg is newer and lacks `-filter_complex_script`, so filter graphs are passed inline. Its native AAC encoder **hangs on mono audio at 192 kbps**. Audio is therefore always stereo (`-ac 2`) at 160 kbps (Mode B) or 192 kbps with stereo (Mode A), and the audio steps are split and time-limited so a stall is reported with the last command saved.
- **Playback.** VS Code's preview cannot play AAC; use VLC or a browser.
- **Hugging Face hub pin.** `huggingface-hub>=0.34,<1.0` goes with Gradio 5.
- **GPU memory.** Qwen (Ollama) and Parler share a 6 GB GPU; Qwen is unloaded before Parler loads, and Parler is parked in RAM afterward.
- **Gemini free tier.** Content may be used by Google and human-reviewed, hence blur-first and approval gates. Quota is not returned by the API, hence the local counter.
- **Scene rendering speed.** Rendering frames in a browser is the slowest step; solved by parallel workers and an ETA.
- **Test machine.** Development sandbox has 2 cores, so speed measured there understates the user's laptop.

## 9. Testing

`pytest` runs 37 tests: fit engine, voices registry, clip mode, Gemini client (stubbed), bound script, planner, composer, sound effects, brand kits, clip-mode privacy (only blurred, approved frames are sent). A `--mock` mode (MockLLM, MockTTS) lets the whole dashboard and all CLIs run without any model, which was used for end-to-end browser tests with Playwright.

## 10. Problem history (and fixes)

| Problem | Cause | Fix |
|---|---|---|
| Voice not synced to screenshots | Fixed roles, not one line per screenshot | `roles_for_screens`; picture bound to its line |
| Gemini returned descriptions, not captions | Prompt asked for descriptions | Descriptions feed the script writer, which writes the captions |
| 503 "high demand" / ReadTimeout | Busy model, slow responses | Retries, fallback models, thinking off, smaller images |
| "Unrecognized option filter_complex_script" | Newer FFmpeg | Inline `-filter_complex` |
| Reel stuck >10 min at audio encode | Mono AAC at 192 kbps hangs in the user's FFmpeg | Stereo output, 160 kbps, split time-limited steps |
| Master-prompt animations out of step with speech | Equal-interval animations | Voice first, then cues from word positions |
| Module name clash `composer` | Folder and file same name | Folder renamed `stage` |
| Faint text in dark-mode browsers | Gradio dark theme | Force light theme and explicit colours |
| "Cannot find empty port 7860" | Old copy still running | Close it; app also picks a free port now |
| Slow Indus voice | Model loaded for every line | Loaded once and cached |

## 11. Changelog

See `CHANGELOG.md`.

## 12. Possible future work

Choice of looks beyond orange; animated end card; alternate opening hooks (big question, bold number); zoom aimed at the exact screenshot region the narration names (needs region information from the description).
