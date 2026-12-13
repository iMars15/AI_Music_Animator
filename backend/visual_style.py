from dataclasses import dataclass, replace
from hashlib import blake2b
from random import Random

import numpy as np

from .audio_analysis import AudioAnalysis
from .fragment_selection import AudioFragment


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


SOFT = VisualStyle("Мягкое свечение", -0.17, "orb", 0.75, 0.75, 0.74, "dreamscape")
PAPER = VisualStyle("Бумажный коллаж", -0.04, "spark", 1.0, 0.82, 0.76, "collage")
DREAM = VisualStyle("Сон на рассвете", 0.08, "orb", 0.88, 0.7, 0.82, "dreamscape")
MELODIC = VisualStyle("Кинетическая типографика", 0.0, "spark", 1.25, 1.0, 0.68, "kinetic")
CINEMATIC = VisualStyle("Кинематографичный постер", 0.12, "streak", 1.35, 1.08, 0.55, "poster")
RETRO = VisualStyle("Ретро-аркада", -0.31, "pixel", 1.35, 1.25, 0.42, "pixel")
ENERGETIC = VisualStyle("Неоновый пульс", 0.21, "streak", 2.2, 1.5, 0.38, "kinetic")
CYBER = VisualStyle("Киберпанк", 0.43, "streak", 1.9, 1.4, 0.3, "poster")
GLASS = VisualStyle("Стеклянная романтика", -0.1, "orb", 0.92, 0.9, 0.66, "dreamscape")
CHAT = VisualStyle("Лирическая переписка", 0.93, "spark", 1.05, 0.92, 0.62, "chat")
CHARACTERS = VisualStyle("Рисованные персонажи", 0.32, "orb", 1.3, 1.15, 0.5, "characters")
ALL_STYLES = (SOFT, PAPER, DREAM, MELODIC, CINEMATIC, RETRO, ENERGETIC, CYBER, GLASS, CHAT, CHARACTERS)
EDIT_STYLES = tuple(style for style in ALL_STYLES if style.layout != "mobile")


def select_visual_style(
    analysis: AudioAnalysis, fragment: AudioFragment, *, variation: str = ""
) -> VisualStyle:
    samples = fragment.samples_from(analysis)
    duration = max(1.0, fragment.end_seconds - fragment.start_seconds)
    beats = sum(fragment.start_seconds <= beat < fragment.end_seconds for beat in analysis.beat_times)
    attacks = sum(fragment.start_seconds <= onset < fragment.end_seconds for onset in analysis.onset_times)
    density = beats / duration

    if attacks / duration >= 2.35 or density >= 2.1 or (density >= 1.5 and (analysis.tempo_bpm or 0) >= 135):
        candidates = (ENERGETIC, CYBER, RETRO, CINEMATIC)
    elif density < 0.9:
        candidates = (SOFT, PAPER, DREAM, GLASS)
    else:
        candidates = (MELODIC, CINEMATIC, GLASS, PAPER)

    signature = np.clip(samples * 32767, -32768, 32767).astype("<i2")
    seed_bytes = signature.tobytes() + variation.encode("utf-8")
    seed = int.from_bytes(blake2b(seed_bytes, digest_size=8).digest(), "little")
    style = candidates[seed % len(candidates)]
    hue_variation = ((seed % 101) - 50) / 1250
    return replace(style, hue_shift=style.hue_shift + hue_variation, seed=seed)


def select_visual_variants(
    analysis: AudioAnalysis,
    fragment: AudioFragment,
    count: int = 3,
    *,
    variation: str = "",
) -> tuple[VisualStyle, ...]:
    """Return unique styles for this render and vary them between renders."""
    if count < 1:
        return ()
    base = select_visual_style(analysis, fragment, variation=variation)
    duration = max(1.0, fragment.end_seconds - fragment.start_seconds)
    beats = sum(fragment.start_seconds <= beat < fragment.end_seconds for beat in analysis.beat_times)
    attacks = sum(fragment.start_seconds <= onset < fragment.end_seconds for onset in analysis.onset_times)
    density = beats / duration
    if attacks / duration >= 2.35 or density >= 2.1 or (density >= 1.5 and (analysis.tempo_bpm or 0) >= 135):
        candidates = (ENERGETIC, CYBER, RETRO, CINEMATIC)
    elif density < 0.9:
        candidates = (SOFT, PAPER, DREAM, GLASS)
    else:
        candidates = (MELODIC, CINEMATIC, GLASS, PAPER)
    # Always include the two requested narrative forms, then fill the set
    # with four music-matched styles using different visual languages.
    preferred = list(candidates)
    remainder = [style for style in EDIT_STYLES if style not in candidates]
    chooser = Random(base.seed)
    chooser.shuffle(preferred)
    chooser.shuffle(remainder)
    if count >= 3:
        mandatory = [CHAT, CHARACTERS, PAPER]
    elif count == 2:
        mandatory = [CHAT, CHARACTERS]
    else:
        mandatory = [chooser.choice((CHAT, CHARACTERS))]
    pool = mandatory + preferred + remainder
    result: list[VisualStyle] = []
    used_layouts: set[str] = set()
    for template in pool:
        if template.layout in used_layouts:
            continue
        used_layouts.add(template.layout)
        index = len(result)
        cycle = index // max(1, len(EDIT_STYLES))
        seed = (base.seed + index + 1) & ((1 << 64) - 1)
        hue_variation = ((seed >> 9) % 121 - 60) / 1000 + cycle * 0.037
        result.append(
            replace(
                template,
                hue_shift=(template.hue_shift + hue_variation) % 1.0,
                motion_speed=template.motion_speed * (1 + cycle * 0.08),
                seed=seed,
            )
        )
        if len(result) >= count:
            break
    chooser.shuffle(result)
    return tuple(result)


def style_for_prompt(
    analysis: AudioAnalysis,
    fragment: AudioFragment,
    prompt: str,
    *,
    variation: str = "",
) -> VisualStyle:
    """Apply local visual cues from a free-form prompt to a music-matched style."""
    style = select_visual_style(
        analysis, fragment, variation=f"{prompt.casefold()}:{variation}"
    )
    text = prompt.casefold()
    if any(word in text for word in ("pixel", "8-bit", "8 bit", "пиксел", "аркад")):
        style = replace(RETRO, hue_shift=style.hue_shift, seed=style.seed, name="Промт · пиксельная графика")
    elif any(word in text for word in ("коллаж", "collage", "бумаг", "скрапбук")):
        style = replace(PAPER, hue_shift=style.hue_shift, seed=style.seed, name="Промт · бумажный коллаж")
    elif any(word in text for word in ("космос", "звезд", "dream", "сон", "акварел", "облака", "мечт")):
        style = replace(DREAM, hue_shift=style.hue_shift, seed=style.seed, name="Промт · сновидческая анимация")
    elif any(word in text for word in ("постер", "кино", "cinema", "киберпанк", "cyberpunk", "неон")):
        style = replace(CINEMATIC, hue_shift=style.hue_shift, seed=style.seed, name="Промт · кинематографичный постер")
    elif any(word in text for word in ("переписк", "сообщен", "чат", "chat", "message")):
        style = replace(CHAT, hue_shift=style.hue_shift, seed=style.seed, name="Промт · лирическая переписка")
    elif any(word in text for word in ("человеч", "люд", "персонаж", "танцор", "people", "character")):
        style = replace(CHARACTERS, hue_shift=style.hue_shift, seed=style.seed, name="Промт · рисованные персонажи")
    elif any(word in text for word in ("типограф", "текст", "слова", "кинет", "type", "lyrics")):
        style = replace(MELODIC, hue_shift=style.hue_shift, seed=style.seed, name="Промт · кинетическая типографика")

    color_cues = (
        (("син", "голуб", "blue", "cyan", "бирюз"), 0.56),
        (("зелён", "зелен", "green", "изумруд"), 0.34),
        (("жёлт", "желт", "gold", "золот", "sunny"), 0.16),
        (("красн", "алый", "red", "бордов"), 0.98),
        (("розов", "pink", "пудров"), 0.91),
        (("фиолет", "лилов", "purple", "violet"), 0.76),
    )
    for words, hue in color_cues:
        if any(word in text for word in words):
            style = replace(style, hue_shift=hue)
            break
    if any(word in text for word in ("тёмн", "темн", "dark", "ноч", "midnight")):
        style = replace(style, dark_after=0.0)
    return style
