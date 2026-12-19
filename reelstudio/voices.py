"""Voice registry: which voices exist, male/female filter, cached previews, engine factory.

The dashboard will use exactly these functions: list_voices(gender=...), preview(voice_id), make_tts(voice_id).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from .tts import IndusTTS, MockTTS, trim_silence

DEFAULT_VOICES_FILE = Path(__file__).resolve().parent.parent / "voices.json"

PREVIEW_LINES = {
    "english": "Meet our latest project, built to make your work simple and fast.",
    "hindi": "मिलिए हमारे नए प्रोजेक्ट से, जिसे आपके काम को आसान और तेज़ बनाने के लिए बनाया गया है।",
    "hinglish": "मिलिए हमारे latest project से, जिसे आपके काम को आसान और तेज़ बनाने के लिए बनाया गया है।",
    "hinglish_hindi": "मिलिए हमारे नए project से, जिसे आपके काम को आसान बनाने के लिए बनाया गया है।",
}


@dataclass
class Voice:
    id: str
    label: str
    engine: str
    gender: str = "unknown"
    verified: bool = False
    speaker: str = ""


def list_voices(gender: str | None = None, path: Path | str = DEFAULT_VOICES_FILE) -> list[Voice]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    voices = [Voice(**{k: v for k, v in d.items() if k in Voice.__dataclass_fields__}) for d in data["voices"]]
    if gender in ("male", "female"):
        voices = [v for v in voices if v.gender == gender]
    return voices


def default_voice_id(path: Path | str = DEFAULT_VOICES_FILE) -> str:
    """The voice used when none is chosen. Set with "default" in voices.json."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    ids = [v["id"] for v in data["voices"]]
    d = data.get("default")
    return d if d in ids else ids[0]


def get_voice(voice_id: str, path: Path | str = DEFAULT_VOICES_FILE) -> Voice:
    for v in list_voices(path=path):
        if v.id == voice_id:
            return v
    ids = ", ".join(v.id for v in list_voices(path=path))
    raise KeyError(f"Unknown voice '{voice_id}'. Available: {ids}")


# ---------------------------------------------------------------- Parler engine (GPU if available)
_PARLER = {}   # one loaded model shared by all Parler voices, so switching voice does not reload


class ParlerTTS:
    """Indic Parler-TTS. The speaker is chosen by name inside the description prompt."""

    def __init__(self, speaker: str, voice_id: str, model_name: str = "ai4bharat/indic-parler-tts"):
        self.speaker, self.name, self.model_name = speaker, voice_id, model_name

    def _load(self):
        if "model" not in _PARLER:
            import torch
            from parler_tts import ParlerTTSForConditionalGeneration
            from transformers import AutoTokenizer

            cuda = torch.cuda.is_available()
            dev, dt = ("cuda:0", torch.bfloat16) if cuda else ("cpu", torch.float32)
            model = ParlerTTSForConditionalGeneration.from_pretrained(self.model_name, torch_dtype=dt)
            model = model.to(device=dev, dtype=dt)        # force EVERY sub-model into the same dtype
            _PARLER.update(
                torch=torch, device=dev, dtype=dt, on=dev, model=model,
                tok=AutoTokenizer.from_pretrained(self.model_name),
                dtok=AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path),
            )
        m = _PARLER
        if m["on"] != m["device"]:                         # it was parked in RAM to free the GPU: bring it back
            m["model"].to(m["device"])
            m["on"] = m["device"]
        return m

    def synth(self, text: str, out_path: Path, language: str = "hinglish") -> float:
        import contextlib

        m = self._load()
        desc = (f"{self.speaker}'s voice is clear, confident and professional, with a moderate pace and natural "
                "intonation, recorded very close with almost no background noise.")
        d = m["dtok"](desc, return_tensors="pt").to(m["device"])
        p = m["tok"](text, return_tensors="pt").to(m["device"])
        # Safety net: on the GPU, autocast makes any float32/bfloat16 mix inside the model agree.
        amp = (m["torch"].autocast(device_type="cuda", dtype=m["dtype"]) if m["device"].startswith("cuda")
               else contextlib.nullcontext())
        with m["torch"].no_grad(), amp:
            gen = m["model"].generate(input_ids=d.input_ids, attention_mask=d.attention_mask,
                                      prompt_input_ids=p.input_ids, prompt_attention_mask=p.attention_mask)
        audio = gen.float().cpu().numpy().squeeze()
        sf.write(str(out_path), audio, m["model"].config.sampling_rate)
        return trim_silence(Path(out_path))


def unload_parler() -> None:
    """Free GPU memory for another model. The voice model is parked in RAM, not deleted, so the next
    voice request does not reload it from disk (reloading is slow and was the source of a dtype error)."""
    m = _PARLER
    if "model" in m and m["on"] != "cpu":
        m["model"].to("cpu")
        m["on"] = "cpu"
        if m["torch"].cuda.is_available():
            m["torch"].cuda.empty_cache()


# ---------------------------------------------------------------- factory + preview
def make_tts(voice_id: str, indus_dir: str = "indus-pocket-tts", path: Path | str = DEFAULT_VOICES_FILE):
    if voice_id == "mock":
        return MockTTS()
    v = get_voice(voice_id, path)
    if v.engine == "indus":
        return IndusTTS(indus_dir)
    if v.engine == "parler":
        return ParlerTTS(v.speaker, v.id)
    raise ValueError(f"Voice '{voice_id}' has unknown engine '{v.engine}'")


def preview(tts, language: str, cache_dir: Path | str = "voice_previews", text: str | None = None) -> Path:
    """Short sample of a voice. Generated once, then served from the cache instantly."""
    cache = Path(cache_dir).resolve()
    cache.mkdir(parents=True, exist_ok=True)
    line = text or PREVIEW_LINES[language]
    h = hashlib.sha1(f"{tts.name}|{language}|{line}".encode("utf-8")).hexdigest()[:8]
    out = cache / f"{tts.name}_{language}_{h}.wav"
    if not out.exists():
        tts.synth(line, out, language)
    return out
