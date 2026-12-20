# Changelog

## 0.1.0

First public version.

- Three modes: reel from screenshots, reel from a master prompt (animated scenes, dark and light looks), voiceover for an
  existing clip.
- Local script writing (Qwen3.5-4B via Ollama) with optional Gemini help and automatic fallback.
- Indic Parler-TTS (GPU) and Indus Pocket TTS (CPU) voices, per-line preview.
- Script fitting to 30-45 seconds, synced picture and voice, captions, music ducking, loudness normalisation.
- Privacy: local OCR blur, painter, approval before anything is sent to Gemini. This applies to screenshots and to clip frames (clip frames are blurred and shown first; the plain frames are never sent).
- Brand kit: colours, fonts, logo, contact line, music and sound-effect volume.
- Sound effects and light-sweep transitions, slow zoom on screenshots.
- One-page dashboard, system check, setup guide, 37 tests.
