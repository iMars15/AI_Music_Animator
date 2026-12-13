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
    seed: int = 0


SOFT = VisualStyle("Мягкое свечение", -0.17, "orb", 0.55, 0.75, 0.74)
MELODIC = VisualStyle("Лиловые искры", 0.0, "spark", 1.0, 1.0, 0.68)
ENERGETIC = VisualStyle("Неоновый пульс", 0.21, "streak", 2.2, 1.5, 0.38)


def select_visual_style(analysis: AudioAnalysis, fragment: AudioFragment) -> VisualStyle:
    samples = fragment.samples_from(analysis)
    duration = max(1.0, fragment.end_seconds - fragment.start_seconds)
    beats = sum(fragment.start_seconds <= beat < fragment.end_seconds for beat in analysis.beat_times)
    attacks = sum(fragment.start_seconds <= onset < fragment.end_seconds for onset in analysis.onset_times)
    density = beats / duration

    if attacks / duration >= 2.35 or density >= 2.1 or (density >= 1.5 and (analysis.tempo_bpm or 0) >= 135):
        style = ENERGETIC
    elif density < 0.9:
        style = SOFT
    else:
        style = MELODIC

    signature = np.clip(samples * 32767, -32768, 32767).astype("<i2")
    seed = int.from_bytes(blake2b(signature.tobytes(), digest_size=8).digest(), "little")
    hue_variation = ((seed % 101) - 50) / 1250
    return replace(style, hue_shift=style.hue_shift + hue_variation, seed=seed)
