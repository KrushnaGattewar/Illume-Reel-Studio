"""System check: is everything the studio needs present? Each check returns (ok, name, detail/fix)."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _ffmpeg():
    from .render import find_ffmpeg
    try:
        return True, find_ffmpeg()
    except Exception:  # noqa: BLE001
        return False, "Not found. Install it with:  winget install Gyan.FFmpeg   then reopen the terminal."


def _ollama():
    import requests
    try:
        r = requests.get("http://localhost:11434/api/tags", timeout=3)
        names = [m.get("name", "") for m in r.json().get("models", [])]
    except Exception:  # noqa: BLE001
        return False, "Ollama is not running. Open the Ollama app (llama icon in the system tray)."
    if not any(n.startswith("qwen3.5") for n in names):
        return False, "Ollama is running but the script model is missing. Run:  ollama pull qwen3.5:4b"
    return True, "running, script model present"


def _browser():
    try:
        from .composer import _launch, _playwright
        with _playwright()() as pw:
            br = _launch(pw)
            br.close()
        return True, "ready"
    except Exception as e:  # noqa: BLE001
        return False, "No browser for scene rendering. Install Google Chrome, or run: python -m playwright install chromium"


def _indus():
    d = Path("indus-pocket-tts")
    return (d / "speak.py").exists(), ("found" if (d / "speak.py").exists() else "Folder indus-pocket-tts with speak.py not found next to app.py (Hinglish/Hindi voice).")


def _parler():
    try:
        import torch
        gpu = torch.cuda.is_available()
    except Exception:  # noqa: BLE001
        return False, "PyTorch is not installed."
    return gpu, ("GPU ready" if gpu else "No NVIDIA GPU found for the Rani voice; Indus (CPU) still works.")


def _gemini():
    ok = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"))
    return ok, ("a key is set in your Windows environment variable GEMINI_API_KEY. It is only used if you switch Gemini on."
                if ok else "No key set. That is fine: Gemini is optional (see SETUP.md, Part 7).")


def _ocr():
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True, "installed"
    except Exception:  # noqa: BLE001
        return False, "Missing (blur tool). Run: pip install rapidocr-onnxruntime"


CHECKS = [("FFmpeg (video)", _ffmpeg, True), ("Ollama + script model", _ollama, True),
          ("Browser for animated scenes", _browser, True), ("Indus voice (Hindi/Hinglish)", _indus, False),
          ("Rani voice (GPU)", _parler, False), ("Blur tool (OCR)", _ocr, False), ("Gemini key", _gemini, False)]


def run_checks(skip: tuple[str, ...] = ()) -> list[tuple[str, bool, str, bool]]:
    out = []
    for name, fn, required in CHECKS:
        if name in skip:
            continue
        try:
            ok, msg = fn()
        except Exception as e:  # noqa: BLE001
            ok, msg = False, f"check failed: {e}"
        out.append((name, ok, msg, required))
    return out


def report_html(results) -> str:
    rows = []
    for name, ok, msg, required in results:
        icon = "✅" if ok else ("❌" if required else "⚠️")
        rows.append(f"<tr><td style='padding:6px 10px'>{icon}</td><td style='padding:6px 10px;font-weight:600'>{name}</td>"
                    f"<td style='padding:6px 10px'>{msg}</td></tr>")
    bad = [r for r in results if not r[1] and r[3]]
    head = ("<p style='font-weight:700;color:#067647'>Everything required is ready.</p>" if not bad else
            f"<p style='font-weight:700;color:#B42318'>{len(bad)} required item(s) need attention before making a reel.</p>")
    return head + "<table style='border-collapse:collapse;width:100%;color:#14182B'>" + "".join(rows) + "</table>"


def main() -> None:
    for name, ok, msg, req in run_checks():
        print(("OK   " if ok else ("FAIL " if req else "warn ")), name, "-", msg)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    main()
