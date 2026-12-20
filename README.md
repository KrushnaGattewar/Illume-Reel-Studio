# Illume Reel Studio

A local studio that turns screenshots, a master prompt, or a clip you already have into a polished, narrated
**9:16 Instagram reel** (1080×1920, 30 fps) with voiceover in **Hinglish, Hindi or English**.
Script, voice, blur, scene rendering and video assembly all run on your own computer. Google Gemini is an optional
helper that is off unless you switch it on.

> **What is kept and what is not.** Project content is temporary: there is no project library, and your screenshots,
> scripts and settings for a reel are not stored as a project. What does persist on your computer is your
> *configuration*: saved **brand kits** (colours, fonts, logo, contact line, music, voice; one per company), the
> downloaded models, and a small local Gemini usage counter. One installation can therefore serve different companies:
> pick a brand kit, make a reel, and nothing about that project is carried into the next one.

MIT licence · Windows-first

![Illume Reel Studio dashboard](docs/images/studio.png)

**Sample reel:** [Watch an example (Google Drive)](https://drive.google.com/file/d/18tizyqZP_eAuWs_G9gQRqar9qSaq1Gca/view?usp=sharing)

---

## What it can do

| Mode | You give it | You get |
|---|---|---|
| **Reel from screenshots** | A project card + screenshots | A 30–45 s reel; each screenshot is shown while its own line is spoken; captions, music, end card |
| **Reel from a master prompt** | A written brief (scenes, on-screen text, voiceover) + screenshots | A fully animated reel in a dark and/or light look, with voiceover, sound effects and your real screenshots in device frames |
| **Add voiceover to my clip** | A video you already have | The same video with a voiceover that follows the text shown on screen (the video is not re-timed) |

Also: male/female voices with preview, **Hear any line** before rendering, edit or regenerate any line, music that
lowers under the voice, loudness set for Instagram (−14 LUFS), blur tool for private information, a system check,
and optional Gemini help for scripts.

## The dashboard

One page, three steps: **1** pick what to make and add content, **2** choose voice and style in the right panel,
**3** check the script and create.

---

## Models and tools

| Purpose | What is used | Runs |
|---|---|---|
| Script writing | Qwen3.5-4B through [Ollama](https://ollama.com) | Your computer |
| Script polish, free-form prompts, describing blurred screenshots (optional) | Google Gemini (Flash model from your own key) | Google cloud, opt-in |
| Voices | Indic Parler-TTS (`ai4bharat/indic-parler-tts`: Rani, Divya, Rohit, Aman) | Your GPU |
| Voice (CPU) | Indus Pocket TTS (Inaya voice) | Your CPU |
| Blur tool | RapidOCR (offline) | Your computer |
| Animated scenes | Playwright + Chrome, Edge or Chromium | Your computer |
| Video / audio | FFmpeg | Your computer |
| Dashboard | Gradio 5 | Browser, local |

The models belong to their authors and have their own licences. They are **not** included in this repository;
download them yourself and follow their terms (the Parler model is gated on Hugging Face and needs you to accept it).

---

## System requirements

The studio was developed and tested on **one machine**: ASUS ROG Strix G16, Intel i7-13650HX, NVIDIA RTX 4050
(6 GB), 16 GB RAM, Windows 11. The numbers below are based on that machine and on the size of the models; the
"minimum" row has **not** been tested on real hardware.

| | Minimum (works, slower) | Recommended (tested) |
|---|---|---|
| **OS** | Windows 10/11, 64-bit | Windows 11, 64-bit |
| **CPU** | 4 cores / 8 threads, ~2020 or newer | 8+ cores (i7 / Ryzen 7 class) |
| **RAM** | 8 GB (close other apps) | 16 GB or more |
| **GPU** | None (use the CPU voice, Indus) | NVIDIA with 6 GB+ VRAM (for the Parler voices) |
| **Disk** | ~15 GB free (SSD) | 30 GB free on an SSD |
| **Internet** | Needed for installing; optional later (Gemini only) | Same |
| **Browser** | Google Chrome or Edge installed | Google Chrome |

Notes:
- **No GPU:** use the Indus voice and expect the script step to be slower, because the script model then runs on the
  CPU. Rendering the animated scenes is also CPU-heavy, so allow longer per reel.
- **6 GB GPU:** the script model and the Parler voice share the GPU. The studio unloads one before loading the other.
- **More CPU cores** mainly speed up animated scene rendering (it renders frames in parallel).
- The first run downloads models (several GB), so plan for time and data.

---

## Installation (Windows)

Follow **[SETUP.md](SETUP.md)**, a step-by-step guide for people new to this kind of project. It covers installing
Python, FFmpeg, Chrome and Ollama; creating the environment; a first test run with stand-in AI; installing the voices
(including how to accept the Hugging Face model licence and log in); the optional Gemini key; and troubleshooting.

Short version, once the programs from SETUP.md Part 2 are installed:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
ollama pull qwen3.5:4b
python app.py --mock        # test run, no models needed
```

## Running

```powershell
run_app.bat            # or: python app.py
```

Opens at `http://127.0.0.1:7860` (the next free port is used if it is busy). Start Ollama first (llama icon in the
system tray). `python app.py --mock` runs with stand-in AI to test the screens without any model.

## Brand kit

Right panel, **Brand kit**: one place for an organization's look and sound. A kit holds the company name, accent and
background colours (dark and light), font files and font names, caption size and colour, logo, contact line, call to
action, background music and volume, and sound-effects volume. Pick a kit and press **Load**, or fill in the fields and
press **Save kit**; it is stored in `brandkits/<name>/` together with its logo, fonts and music. The built-in kit is a
neutral default look. The kit applies to all three modes (end card and captions, animated scenes, music and effects).
From the terminal: `python make_prompt_reel.py ... --brandkit acme-co`. Only fonts you are licensed to use should be added.

## Using the dashboard

1. **Pick what to make** with the three cards at the top.
2. **Add content** on the left: the project card or master prompt, and your screenshots (uploaded once for both
   screenshot-based modes).
3. **Privacy (recommended):** open "Privacy", press *Blur sensitive info*, check every preview, paint over anything
   missed. Only blurred copies can ever be sent to Gemini. The same blur-and-check step exists for clip frames.
4. **Pick language and voice** in the right panel. Press *Preview voice*.
5. Press **Write script** (screenshot mode) or **Read the prompt** (prompt mode). Edit any line, press **Hear** to
   listen, **Regenerate** to rewrite one line.
6. Press **Create reel**. Progress shows below; play and download the MP4.

## Command line

```powershell
python make_reel.py --images "shots\*.png" --card card.json --language hinglish --out reel.mp4
python make_clip.py --video clip.mp4 --sections samples\promo_sections.json --voice parler_rani --out clip_vo.mp4
python make_prompt_reel.py --prompt samples\master_prompt_example.txt --images "shots\*.png" --theme both
```

Add `--mock` to any of them to test without AI models. `make_prompt_reel.py --no-effects` turns the sound effects off.

Project card (`card.json`): `company`, `project_name`, `what_it_does`, `key_features` (2–4), `result`, `cta`.
The script may use **only** what is on the card; numbers that are not on it are rejected.

## Privacy and Gemini

- Gemini is **never used** unless you tick a box or press a Gemini button.
- Free-tier Gemini content may be used by Google and reviewed by people, so the studio sends **only text, or
  blurred pictures that you have looked at and approved** (screenshots, and one frame per section of a clip),
  downscaled to save tokens. Plain frames are never sent.
- **The blur is automatic text detection, not a guarantee.** It hides emails, phone numbers, long numbers and words
  you list, but not faces, logos or pictures, and OCR can miss text. Check every blurred picture and do not approve
  if anything private is still visible.
- If Gemini is busy, out of quota or offline, the studio falls back to the local model automatically.
- The app counts its own Gemini use (the API does not report remaining quota).

## Troubleshooting

| Problem | Fix |
|---|---|
| "Cannot find empty port 7860" | An old copy is still running. Close it (or use the new window it opened). |
| Ollama / script errors | Open the Ollama app; run `ollama pull qwen3.5:4b`; run `check_system.bat`. |
| FFmpeg not found | `winget install Gyan.FFmpeg`, then reopen the terminal. |
| No browser for scenes | Install Google Chrome, or `python -m playwright install chromium`. |
| Video has no sound in VS Code preview | VS Code cannot play AAC; open the MP4 in VLC or a browser. |
| Audio step stalls | Update to the latest files; audio is always stereo to avoid a known FFmpeg AAC issue. |
| Faint text in the page | Update to the latest `app.py` (forces the light theme). |

## Project layout

```
app.py                  dashboard            make_reel.py / make_clip.py / make_prompt_reel.py   command line
run_app.bat  check_system.bat  make_shortcut.bat   SETUP.md   voices.json   requirements.txt
reelstudio/             the package: llm, gemini, tts, voices, fit, pipeline, clipmode, planner,
                        promptreel, composer (+ stage/stage.html scenes), sfx, blur, doctor, render
samples/  tests/  assets/  docs/
```

Full technical documentation: `docs/02_Technical_Deep_Dive.md`. Features and models overview:
`docs/01_Features_and_Models.md`.

## Tests

```powershell
python -m pytest -q tests
```

## Known limits

- The slow zoom on screenshots aims at the busiest area, not at the exact spot the narrator names.
- Voice quality, Hinglish wording and caption fonts should be checked by ear and eye on your machine.
- The studio does not generate footage; it uses your screenshots and clips.

## Contributing

Bug reports, ideas and pull requests are welcome. Read `CONTRIBUTING.md` first; `python app.py --mock` runs the whole
dashboard without any model, which makes development easy. Please follow `CODE_OF_CONDUCT.md`, and report security
problems privately (see `SECURITY.md`).

## Licence

The code in this repository is released under the **MIT licence** (`LICENSE`). The models and programs it uses are **not**
included and have their own licences: see `THIRD_PARTY_NOTICES.md`.

Change log: `CHANGELOG.md`.
