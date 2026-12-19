"""Fit engine: make narration + timeline land inside the target reel length.

Order of fixes when the reel is too long:  shorten lines (LLM) -> smaller gaps -> speed up (max 8 %).
When too short:  hold shots longer -> longer end card -> warn the user.
"""
from __future__ import annotations

from .config import Settings
from .schema import Project


def word_budget(s: Settings) -> tuple[int, int]:
    """Total words for the whole reel and words per shot."""
    overhead = s.n_shots * (s.lead + s.gap) + s.end_card
    speech_seconds = max(10.0, s.target_seconds - overhead)
    total = int(speech_seconds * s.words_per_sec)
    return total, max(5, round(total / s.n_shots))


def compute_timeline(p: Project, s: Settings, gap: float | None = None) -> float:
    gap = s.gap if gap is None else gap
    t = 0.0
    for sh in p.shots:
        narr = sh.audio_dur / sh.speed
        sh.start = t
        sh.dur = max(s.min_shot, s.lead + narr + gap + sh.hold)
        t += sh.dur
    p.total = t + p.end_card_dur
    return p.total


def fit(p: Project, s: Settings, llm, ensure_audio, log=print, free_gpu=None) -> None:
    """`ensure_audio(p)` (re)generates TTS for any shot whose text changed."""
    p.warnings.clear()
    for sh in p.shots:
        sh.speed, sh.hold = 1.0, 0.0
    p.end_card_dur = s.end_card
    ensure_audio(p)
    total = compute_timeline(p, s)
    log(f"  fit: first pass {total:.1f}s (target {s.min_seconds:.0f}-{s.max_seconds:.0f}s)")

    # 1) too long -> shorten the longest lines
    for rnd in range(1, 4):
        if total <= s.max_seconds:
            break
        speech = sum(sh.audio_dur for sh in p.shots)
        over = total - s.target_seconds
        ratio = max(0.55, (speech - over) / speech)
        log(f"  fit: round {rnd}, too long by {total - s.target_seconds:.1f}s, shortening lines to {ratio:.0%}")
        if free_gpu:
            free_gpu()                      # park the voice model so the script model can use the GPU
        for sh in p.shots:
            words = len(sh.narration.split())
            max_words = max(5, int(words * ratio))
            if words > max_words:
                log(f"  fit: shortening shot {sh.id} ({words} -> {max_words} words)...")
                sh.narration = llm.shorten_line(sh.narration, max_words, p.language, p.card)
        if hasattr(llm, "unload"):
            llm.unload()                    # give the GPU back to the voice model
        ensure_audio(p)
        total = compute_timeline(p, s)

    # 2) still long -> tighter gaps, then a little speed-up
    if total > s.max_seconds:
        total = compute_timeline(p, s, gap=0.25)
        log(f"  fit: tighter gaps -> {total:.1f}s")
    if total > s.max_seconds:
        speech = sum(sh.audio_dur / sh.speed for sh in p.shots)
        need = min(s.max_speedup, speech / max(1.0, speech - (total - s.max_seconds)))
        for sh in p.shots:
            sh.speed = round(need, 3)
        total = compute_timeline(p, s, gap=0.25)
        log(f"  fit: speed x{need:.2f} -> {total:.1f}s")
    if total > s.max_seconds:
        p.warnings.append(f"Reel is {total:.1f}s, over the {s.max_seconds:.0f}s limit. Shorten the script by hand.")

    # 3) too short -> hold shots, then longer end card
    if total < s.min_seconds:
        deficit = s.min_seconds + 1.0 - total
        per_shot = min(0.8, deficit / len(p.shots))
        for sh in p.shots:
            sh.hold = per_shot
        total = compute_timeline(p, s)
        if total < s.min_seconds:
            p.end_card_dur = min(6.0, p.end_card_dur + (s.min_seconds + 0.5 - total))
            total = compute_timeline(p, s)
        log(f"  fit: padded short reel -> {total:.1f}s")
        if total < s.min_seconds:
            p.warnings.append(f"Reel is only {total:.1f}s. Add more detail to the project card or more screenshots.")

    log(f"  fit: final {p.total:.1f}s")
