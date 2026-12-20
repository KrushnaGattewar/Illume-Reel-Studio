# Illume Reel Studio: Features and Models

*What the studio does, and which AI models and tools power it. For the full technical detail, see `02_Technical_Deep_Dive.md`.*

## 1. What it is

Illume Reel Studio is a local tool for Windows that makes promotional **9:16 Instagram reels** (1080×1920, 30 fps) for any company or project. It was developed and tested on one laptop (ASUS ROG Strix G16: i7-13650HX, RTX 4050 6 GB, 16 GB RAM). There is no project library: the content of a reel is temporary, while brand kits and configuration are kept, so it can be used for different organizations. The main work happens on your own computer; Google's Gemini is an optional extra that stays off unless you switch it on.

You open it in your browser (`http://127.0.0.1:7860`) through `run_app.bat` or a desktop shortcut.

## 2. Three ways to make a reel

| Mode | You give it | You get |
|---|---|---|
| **Reel from screenshots** | A project card (company, project, what it does, features, result, call to action) + screenshots | A 30–45 s narrated reel. Each screenshot is shown while its own line is spoken. Captions, background music, end card. |
| **Reel from a master prompt** | A long written brief (scenes, timings, on-screen text, voiceover, rules) + screenshots | A fully animated reel, in dark and/or light look, with voiceover, sound effects and your real screenshots in device frames. |
| **Add voiceover to my clip** | A silent (or music-only) video you already have | The same video with a voiceover that follows the text shown on screen. The video is not re-timed. |

## 3. Features

**Script and voice**
- Script written for you in **Hinglish, Hindi-heavy Hinglish, Hindi or English**, using only the facts you give. Invented numbers are rejected automatically.
- Male and female voices, with a filter and a preview button. Rani is the default (confirmed female).
- **Hear** any single line before rendering the whole reel.
- Edit any line, regenerate a single line, or choose which screenshot goes with which line.
- The script is fitted to the target length (30–45 s): lines are shortened first, then speech sped up by at most 8 %, otherwise you get a warning.

**Picture and sound**
- Screenshots are shown in phone or laptop frames, with their original pixels (nothing is redrawn).
- A slow zoom into the busiest part of each screenshot.
- Dark and light animated looks of the same reel.
- Animated scenes timed to the voice: a feature card appears when the narrator says it.
- Soft sound effects (whoosh, pop, ding, impact) and an orange light sweep at scene changes.
- Background music that lowers automatically while the voice speaks, and a consistent loudness (−14 LUFS).
- Captions for premade clips (Auto, On or Off). Auto adds them only if the clip shows no text.
- End card with your logo, your contact line (for example an email) and a call to action such as "comment below".

**Privacy**
- A blur tool finds emails, phone numbers, long numbers and any words you list, and blurs them. You can paint over anything it missed.
- Nothing is sent to Gemini unless you tick the box. Only **blurred, approved** images can ever be sent.

**Gemini helper (optional, free tier)**
- Reads a free-form master prompt; describes blurred screenshots; reads on-screen text of a clip (from blurred, approved frames); polishes and shortens script lines.
- If Gemini is busy, out of quota or offline, the studio uses the local model instead.
- A **Gemini connection** check and a usage counter are on the page.

**Everyday use**
- One-page dashboard with a side panel for language, voice and style.
- **System check** that says what is missing and how to fix it.
- Desktop shortcut and a setup guide for a new computer.
- **Brand kit:** colours, fonts, logo, contact line, music and sound-effect volume saved per organization.

## 4. Models and tools: what each one is used for

| Purpose | Model / tool | Where it runs | Notes |
|---|---|---|---|
| Writing and shortening the script | **Qwen3.5-4B** through **Ollama** | Your computer | Default. Thinking is switched off for speed. |
| Script polish, reading free-form prompts, describing screenshots, reading clip text | **Google Gemini** (a Flash model, picked from what your account offers; yours showed `gemini-3.8-flash`) | Google's cloud | Optional. Free tier. Off unless used. |
| Voices (Hinglish / Hindi / English) | **Indic Parler-TTS** (`ai4bharat/indic-parler-tts`): voices Rani, Divya, Rohit, Aman | Your GPU (bf16) | One model shared by all four voices. |
| Voice (Hindi / Hinglish, CPU) | **Indus Pocket TTS** (Inaya voice, int8) | Your CPU | Loaded once and kept loaded. |
| Finding sensitive text in screenshots | **RapidOCR** (offline OCR) | Your computer | Used by the blur tool. |
| Animated scenes | **Chromium / Chrome / Edge** driven by **Playwright** | Your computer | Draws each frame of the animated scenes. |
| Video and audio assembly | **FFmpeg** (H.264 video, AAC audio, libass captions, loudness) | Your computer | |
| Dashboard | **Gradio 5** | Your computer, in the browser | |

## 5. How a reel comes together (short version)

1. You add content and choose a voice.
2. The script is written (Qwen locally, or Gemini if you chose it) and checked for invented numbers.
3. The voice is generated for every line; the exact length of each line is measured.
4. The timeline is built from those lengths, so the picture follows the voice.
5. FFmpeg (and, for animated reels, the headless browser) renders the video, mixes voice, music and effects, sets the loudness and writes an MP4.

## 6. Known limits

- The zoom aims at the busiest area of a screenshot, not at the exact spot the narrator mentions.
- Gemini's free tier may use content to improve Google's products and may be human-reviewed, so only blurred images are sent, and only after you approve them.
- The studio needs FFmpeg, Ollama with the script model, and a browser installed. The System check page tells you if any is missing.
