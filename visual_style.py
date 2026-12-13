from dataclasses import dataclass, replace
from hashlib import blake2b

import numpy as np

from audio_analysis import AudioAnalysis
from fragment_selection import AudioFragment


@dataclass(frozen=True)
class VisualStyle:
    name: str
    hue_shift: float
    pattern: str
    motion_speed: float
    pulse_gain: float
    dark_after: float
    layout: str = "mobile"
    seed: int = 0


SOFT = VisualStyle("Мягкое свечение", -0.17, "orb", 0.55, 0.75, 0.74)
PAPER = VisualStyle("Бумажный коллаж", -0.04, "spark", 0.72, 0.82, 0.76, "collage")
DREAM = VisualStyle("Сон на рассвете", 0.08, "orb", 0.66, 0.7, 0.82, "dreamscape")
MELODIC = VisualStyle("Лиловые искры", 0.0, "spark", 1.0, 1.0, 0.68)
CINEMATIC = VisualStyle("Кинематографичный постер", 0.12, "streak", 1.1, 1.08, 0.55, "poster")
RETRO = VisualStyle("Ретро-аркада", -0.31, "pixel", 1.35, 1.25, 0.42, "pixel")
ENERGETIC = VisualStyle("Неоновый пульс", 0.21, "streak", 2.2, 1.5, 0.38)
CYBER = VisualStyle("Киберпанк", 0.43, "streak", 1.9, 1.4, 0.3, "poster")
GLASS = VisualStyle("Стеклянная романтика", -0.1, "orb", 0.92, 0.9, 0.66, "dreamscape")


def select_visual_style(
    analysis: AudioAnalysis, fragment: AudioFragment, *, variation: str = ""
) -> VisualStyle:
    samples = fragment.samples_from(analysis)
    duration = max(1.0, fragment.end_seconds - fragment.start_seconds)
    beats = sum(fragment.start_seconds <= beat < fragment.end_seconds for beat in analysis.beat_times)
    attacks = sum(fragment.start_seconds <= onset < fragment.end_seconds for onset in analysis.onset_times)
    density = beats / duration

    if attacks / duration >= 2.35 or density >= 2.1 or (density >= 1.5 and (analysis.tempo_bpm or 0) >= 135):
        candidates = (ENERGETIC, CYBER, RETRO)
    elif density < 0.9:
        candidates = (SOFT, PAPER, DREAM)
    else:
        candidates = (MELODIC, CINEMATIC, GLASS)

    signature = np.clip(samples * 32767, -32768, 32767).astype("<i2")
    seed_bytes = signature.tobytes() + variation.encode("utf-8")
    seed = int.from_bytes(blake2b(seed_bytes, digest_size=8).digest(), "little")
    style = candidates[seed % len(candidates)]
    hue_variation = ((seed % 101) - 50) / 1250
    return replace(style, hue_shift=style.hue_shift + hue_variation, seed=seed)
