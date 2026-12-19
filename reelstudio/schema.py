"""Project file format. Everything the app does reads and writes this JSON."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

MOTIONS = ["zoom_in", "pan_right", "zoom_out", "pan_left", "drift_up"]


@dataclass
class Shot:
    id: int
    role: str
    image_idx: int
    narration: str
    motion: str = "zoom_in"
    audio_path: str = ""
    audio_hash: str = ""
    audio_dur: float = 0.0
    speed: float = 1.0
    hold: float = 0.0
    start: float = 0.0
    dur: float = 0.0


@dataclass
class Project:
    card: dict
    language: str
    images: list[str]
    voice: str = ""
    shots: list[Shot] = field(default_factory=list)
    layout: str = "auto"
    end_card_dur: float = 3.0
    total: float = 0.0
    warnings: list[str] = field(default_factory=list)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def load(path: str | Path) -> "Project":
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        d["shots"] = [Shot(**s) for s in d["shots"]]
        return Project(**d)
