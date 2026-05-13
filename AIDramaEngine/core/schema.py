from dataclasses import dataclass, field
from typing import List

VALID_ENGINE_MODES = {"drama", "manga"}


def normalize_engine_mode(mode: str | None, default: str = "drama") -> str:
    normalized = (mode or default).strip().lower()
    if normalized not in VALID_ENGINE_MODES:
        raise ValueError(f"Invalid engine mode: {mode}. Expected one of: drama, manga.")
    return normalized


@dataclass
class Shot:
    id: int
    visual_prompt: str
    dialogue: str
    emotion_tag: str
    duration_sec: float
    mode: str = "drama"
    has_characters: List[str] = field(default_factory=list)
    shot_type: str = "standard"
    beat: str = "standard"
    camera_movement: str = ""
    lighting: str = ""
    composition: str = ""
    character_action: str = ""
    location: str = ""
    character_goal: str = ""
    conflict: str = ""
    causal_link: str = ""
    negative_prompt: str = ""
    manga_panel_layout: str = ""
    speech_bubble_text: str = ""
    sfx: str = "none"
    transition: str = "fade"
    motion_effect: str = "slow_zoom_in"


@dataclass
class Script:
    title: str
    shots: List[Shot] = field(default_factory=list)
