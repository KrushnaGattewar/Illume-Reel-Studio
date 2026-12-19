"""Text-to-speech adapters. Swap engines by implementing `synth(text, out_path, language)`."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf


def trim_silence(path: Path, threshold: float = 0.008, keep: float = 0.06) -> float:
    """Trim leading/trailing silence in place so timing is tight. Returns duration in seconds."""
    data, sr = sf.read(str(path), always_2d=False)
    mono = data if data.ndim == 1 else data.mean(axis=1)
    idx = np.where(np.abs(mono) > threshold)[0]
    if len(idx):
        a = max(0, idx[0] - int(keep * sr))
        b = min(len(data), idx[-1] + int(keep * sr))
        data = data[a:b]
        sf.write(str(path), data, sr)
    return len(data) / sr


class IndusTTS:
    """Indus Pocket TTS (CPU, int8). The model is loaded ONCE in this process through speak.py's own
    load()/synthesize() and reused for every line. If that fails (missing package etc.) it falls back to
    running speak.py once per line, which is slower (about 6 s of loading each time)."""

    name = "indus"

    def __init__(self, tts_dir: str = "indus-pocket-tts", int8: bool = True, threads: int | None = None):
        import os
        self.dir = Path(tts_dir)
        self.int8 = int8
        self.threads = threads or max(2, min(6, (os.cpu_count() or 4) // 2))
        self._speak = None
        self._model = None
        self._voice = None
        self._fallback = False
        if not (self.dir / "speak.py").exists():
            raise FileNotFoundError(f"speak.py not found in {self.dir}. Download the model first.")

    def _ensure(self) -> None:
        if self._model is not None or self._fallback:
            return
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("indus_speak", str(self.dir / "speak.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            self._model, self._voice = mod.load(int8=self.int8, threads=self.threads)
            self._speak = mod
        except Exception as e:  # noqa: BLE001
            print(f"  Indus: could not keep the model loaded ({type(e).__name__}: {e}); using one process per line.")
            self._fallback = True

    def unload(self) -> None:
        self._model = self._voice = self._speak = None
        import gc
        gc.collect()

    def synth(self, text: str, out_path: Path, language: str = "hinglish") -> float:
        self._ensure()
        if not self._fallback:
            try:
                self._speak.synthesize(self._model, self._voice, text, str(out_path))
                if Path(out_path).exists():
                    return trim_silence(Path(out_path))
            except Exception as e:  # noqa: BLE001
                print(f"  Indus in-process synthesis failed ({type(e).__name__}); using one process per line.")
                self._fallback = True
        cmd = [sys.executable, str(self.dir / "speak.py"), text, str(out_path)]
        if self.int8:
            cmd.append("--int8")
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0 or not Path(out_path).exists():
            raise RuntimeError("TTS failed:\n" + r.stderr[-800:])
        return trim_silence(Path(out_path))


class MockTTS:
    """Speech-like tone bursts at ~2.6 words/second. For tests only."""

    name = "mock"

    def synth(self, text: str, out_path: Path, language: str = "hinglish") -> float:
        sr = 24000
        words = max(1, len(text.split()))
        dur = max(0.8, words / 2.6)
        t = np.arange(int(dur * sr)) / sr
        syll = 0.5 + 0.5 * np.sin(2 * np.pi * 4.5 * t)           # ~4.5 syllables/s
        sig = 0.35 * syll * np.sin(2 * np.pi * 190 * t) + 0.15 * syll * np.sin(2 * np.pi * 380 * t)
        pad = np.zeros(int(0.15 * sr))
        sf.write(str(out_path), np.concatenate([pad, sig, pad]), sr)
        return trim_silence(Path(out_path), threshold=0.01)
