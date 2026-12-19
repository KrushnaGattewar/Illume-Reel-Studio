"""Synthesised sound effects (no downloads, no licences): whoosh at scene changes, pop when an item appears,
ding for benefits, a soft impact for the brand reveal. Quiet by design; mixed under the voice."""
from __future__ import annotations

import numpy as np
import soundfile as sf

SR = 44100


def _env(n: int, a: float, d: float) -> np.ndarray:
    t = np.arange(n) / SR
    return np.minimum(t / max(a, 1e-4), 1.0) * np.exp(-t / d)


def whoosh(dur: float = 0.45) -> np.ndarray:
    n = int(SR * dur)
    rng = np.random.default_rng(7)
    x = rng.standard_normal(n)
    k = np.linspace(0.02, 0.35, n)                       # rising low-pass sweep
    y, prev = np.empty(n), 0.0
    for i in range(n):
        prev += k[i] * (x[i] - prev)
        y[i] = prev
    t = np.arange(n) / n
    return y * np.sin(np.pi * t) ** 2 * 2.2


def pop() -> np.ndarray:
    n = int(SR * 0.16)
    t = np.arange(n) / SR
    f = 900 + 500 * np.exp(-t * 40)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.002, 0.04)


def ding() -> np.ndarray:
    n = int(SR * 0.7)
    t = np.arange(n) / SR
    return (np.sin(2 * np.pi * 1320 * t) + 0.4 * np.sin(2 * np.pi * 1980 * t)) * _env(n, 0.003, 0.18) * 0.7


def impact() -> np.ndarray:
    n = int(SR * 0.8)
    t = np.arange(n) / SR
    f = 110 * np.exp(-t * 3) + 40
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.004, 0.25) * 1.1


KINDS = {"whoosh": (whoosh, 0.5), "pop": (pop, 0.45), "ding": (ding, 0.4), "impact": (impact, 0.6)}


def build_track(events: list[tuple[float, str]], total: float, path: str, volume: float = 1.0) -> str | None:
    """events: (seconds, kind). Writes a stereo wav of length `total`. Returns the path (None if no events)."""
    if not events:
        return None
    out = np.zeros(int(total * SR) + SR)
    cache: dict[str, np.ndarray] = {}
    for t, kind in events:
        if kind not in KINDS or t < 0:
            continue
        fn, gain = KINDS[kind]
        w = cache.setdefault(kind, fn()) * gain
        i = int(t * SR)
        out[i:i + len(w)] += w[:len(out) - i]
    out = np.clip(out[:int(total * SR)] * 0.5 * max(0.0, volume), -1, 1)
    sf.write(path, np.stack([out, out], 1), SR, subtype="PCM_16")
    return path


def events_for(plan, kinds: list[str], cues: dict[int, list[float]]) -> list[tuple[float, str]]:
    ev: list[tuple[float, str]] = []
    for i, sc in enumerate(plan.scenes):
        if i > 0:
            ev.append((max(0.0, sc.start - 0.12), "whoosh"))
        elif True:
            ev.append((0.05, "impact"))
        k = kinds[i]
        for t in cues.get(i, []):
            ev.append((t, "ding" if k == "benefits" else "pop"))
        if i == len(plan.scenes) - 1:
            ev.append((sc.start + 0.2, "impact"))
    return ev
