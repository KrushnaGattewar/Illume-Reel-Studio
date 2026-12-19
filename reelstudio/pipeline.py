"""Orchestration: card + screenshots -> script -> voice -> fit -> render."""
from __future__ import annotations

import hashlib
from pathlib import Path

from .config import Brand, Settings, roles_for, roles_for_screens
from .fit import fit, word_budget
from .render import render_reel
from .schema import MOTIONS, Project, Shot


def build_project(card: dict, images: list[str], s: Settings, llm, layout: str = "auto", log=print,
                  descriptions: list[str] | None = None) -> Project:
    """With `descriptions` (one per screenshot) every screenshot gets its own line that talks about that screen, and
    the picture is bound to the line. Without them the old proportional assignment is used."""
    bound = bool(descriptions) and any(d.strip() for d in descriptions)
    if bound:
        if len(descriptions) != len(images):
            raise RuntimeError(f"{len(descriptions)} descriptions for {len(images)} screenshots: need one each.")
        roles = roles_for_screens(len(images))
        s.n_shots = len(roles)
        n = len(images)
        idx = [0] + list(range(n)) + [n - 1, n - 1]
        screens = [""] + [d.strip() for d in descriptions] + ["", ""]
    else:
        roles = roles_for(s.n_shots)
        idx = [min(len(images) - 1, i * len(images) // len(roles)) for i in range(len(roles))]
        screens = [""] * len(roles)
    _, per_shot = word_budget(s)
    log(f"Writing script ({s.language}, {len(roles)} shots, ~{per_shot} words each"
        f"{', one line per screenshot' if bound else ''})...")
    if bound:
        lines = llm.generate_bound_script(card, s.language,
                                          [{"role": r, "screen": sc} for r, sc in zip(roles, screens)], per_shot)
    else:
        lines = llm.generate_script(card, s.language, roles, per_shot)
    shots = []
    for i, (role, text) in enumerate(zip(roles, lines)):
        shots.append(Shot(id=i + 1, role=role, image_idx=idx[i], narration=text, motion=MOTIONS[i % len(MOTIONS)]))
    return Project(card=card, language=s.language, images=images, shots=shots, layout=layout,
                   end_card_dur=s.end_card)


def make_audio_ensurer(tts, work: Path, log=print):
    """Generates audio only for shots whose text changed (cache by text hash)."""
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)

    def ensure(p: Project) -> None:
        for sh in p.shots:
            h = hashlib.sha1(f"{tts.name}|{p.language}|{sh.narration}".encode("utf-8")).hexdigest()[:8]
            path = work / f"shot_{sh.id:02d}_{h}.wav"
            if sh.audio_hash == h and path.exists() and sh.audio_dur > 0:
                continue
            log(f"  voice: shot {sh.id} ({len(sh.narration.split())} words)")
            sh.audio_dur = tts.synth(sh.narration, path, p.language)
            sh.audio_path, sh.audio_hash = str(path), h
    return ensure


def finish_reel(p: Project, s: Settings, brand: Brand, llm, tts, work: Path, out: Path,
                music: str | None = None, log=print) -> Project:
    work = Path(work)
    if hasattr(llm, "unload"):
        llm.unload()                       # free the GPU before the voice model loads
    ensure = make_audio_ensurer(tts, work / "audio", log)
    from .voices import unload_parler
    fit(p, s, llm, ensure, log, free_gpu=unload_parler)
    p.save(work / "project.json")
    for w in p.warnings:
        log(f"  WARNING: {w}")
    log("Rendering video...")
    render_reel(p, s, brand, work / "render", out, music, log)
    p.save(work / "project.json")
    return p
