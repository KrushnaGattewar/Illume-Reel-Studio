# Contributing

Thanks for helping improve Illume Reel Studio. Bug reports, ideas, documentation fixes and code are all welcome.

## Quick start for development

```powershell
git clone <your fork>
cd illume-reel-studio
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q tests
python app.py --mock      # runs the whole dashboard with stand-in AI, no models needed
```

`--mock` lets you work on the interface, the scene templates and the pipeline without downloading any model.
Real voices and the script model are only needed for testing audio quality and wording.

## Ground rules

- **Keep it local-first.** Features must work without internet. Anything that talks to a cloud service has to be optional,
  off by default, and fall back to the local path.
- **Privacy.** Never send unblurred screenshots anywhere. Do not log or commit user content, API keys or tokens.
- **Truthful scripts.** The script may only use facts from the user's input; keep the "invented numbers" check working.
- **Original pixels.** Screenshots are shown as they are; zoom and framing are display transforms only.
- **Windows first.** The main target is Windows 10/11; avoid assumptions about paths, quoting or FFmpeg builds.
- **Tests.** Add or update a test for behaviour you change. Run `python -m pytest -q tests` before opening a pull request.
- **No models or private files in the repo.** Do not add model weights, fonts you do not own, client screenshots or keys.

## Pull requests

1. Open an issue first for anything large, so we can agree on the approach.
2. Make a branch, keep the change focused, and describe what you tested (and on what machine).
3. Fill in the pull request template.

## Reporting bugs

Use the bug report form. The **System check** panel (or `check_system.bat`) output and the progress text from the
dashboard help a lot. Never paste an API key.

## Code of conduct

Be kind and constructive. See `CODE_OF_CONDUCT.md`.
