# Third-party software and models

This project's own code is MIT licensed (see `LICENSE`). It **uses** the software and models below but does **not**
include or redistribute them. Each one has its own licence and terms, which apply when you download and use it.
Licences are listed as a convenience and can change: always read the terms at the source before relying on them.

## Models (downloaded by you)

| Component | Used for | Licence / terms |
|---|---|---|
| Qwen3.5-4B (through Ollama) | Local script writing | Apache-2.0 per its Hugging Face model card (checked December 2026) |
| Indic Parler-TTS (`ai4bharat/indic-parler-tts`) | GPU voices | Check the licence and gating terms on its Hugging Face page before use or redistribution |
| Indus Pocket TTS ([`Indus-Labs/indus-pocket-tts`](https://huggingface.co/Indus-Labs/indus-pocket-tts)) | CPU voice (Inaya) | Weights: CC-BY-4.0 (attribution required), a derivative of [kyutai/pocket-tts](https://huggingface.co/kyutai/pocket-tts); its scripts: MIT; runtime [kyutai-labs/pocket-tts](https://github.com/kyutai-labs/pocket-tts): MIT. It inherits Kyutai's prohibited-use terms (no impersonation, fraud or deceptive calls). Per its model card, checked December 2026. Its files are not part of this repository |
| Google Gemini (optional) | Script help, screenshot descriptions | Google's API terms; the free tier may use content to improve Google products, so the studio sends only text or blurred, approved images |

### Attribution

The optional Indus voice is the work of Indus Labs, finetuned from Kyutai's Pocket TTS, and is licensed CC-BY-4.0. If you
publish audio made with it, credit them as the licence requires.

## Programs you install separately

FFmpeg (licence depends on the build you install), Ollama, Google Chrome / Microsoft Edge / Chromium.

## Python packages (installed with pip)

Gradio, Pillow, NumPy, SoundFile, requests, Playwright, RapidOCR (`rapidocr-onnxruntime`), Hugging Face Hub, PyTorch,
Transformers and Parler-TTS (for the GPU voices). Most use permissive licences such as Apache-2.0, BSD or MIT; see each
package's page on PyPI for the exact terms.

## Assets

`assets/logo_default.png` is a placeholder drawn for this project. The sample screenshots in `samples/` are generated
fake interfaces. Fonts are **not** included; if you add your own fonts to a brand kit, make sure you have the right to use
them.