from __future__ import annotations

import math
import os
import random
from collections.abc import Callable
from colorsys import hsv_to_rgb, rgb_to_hsv
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from subprocess import CalledProcessError, PIPE, Popen, run
from tempfile import TemporaryDirectory
from textwrap import wrap
from uuid import uuid4

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .audio_analysis import AudioAnalysis
from .fragment_selection import AudioFragment, select_fragment
from .lyrics import LyricWord
from .visual_style import MELODIC, VisualStyle, select_visual_style, style_for_prompt


WIDTH, HEIGHT = 540, 960
OUTPUT_WIDTH, OUTPUT_HEIGHT = 1080, 1920
FPS = 24
VIDEO_SECONDS = 12
SAMPLE_RATE = 44_100

LIGHT_COLORS = {
    "background": (246, 232, 250),
    "background_glow": (255, 224, 242),
    "accent": (130, 102, 221),
    "accent_light": (235, 222, 250),
    "pink": (228, 105, 165),
    "ink": (43, 35, 57),
    "muted": (154, 140, 164),
    "white": (255, 255, 255),
    "outline": (233, 223, 239),
    "notification": (255, 250, 255),
}
DARK_COLORS = {
    "background": (33, 17, 56),
    "background_glow": (93, 46, 109),
    "accent": (252, 150, 203),
    "accent_light": (112, 67, 133),
    "pink": (255, 122, 184),
    "ink": (250, 236, 255),
    "muted": (204, 179, 216),
    "white": (50, 37, 73),
    "outline": (104, 78, 123),
    "notification": (67, 46, 89),
}

SCENES = (
    ("INTRO", "SOUND STUDY", "lock"),
    ("PULSE", "RHYTHM FOUND", "heart"),
    ("FLOW", "MOVE WITH SOUND", "message"),
    ("MOTION", "BUILD THE ENERGY", "code"),
    ("OUTRO", "A MOMENT IN SOUND", "dream"),
)

STORY_ARCS = (
    (
        ("ПРОЧУВСТВУЙ РИТМ", "ЗВУК НАБИРАЕТ СИЛУ"),
        ("БЛИЖЕ К БИТУ", "КАЖДЫЙ УДАР ВАЖЕН"),
        ("ВОЛНА ДВИЖЕНИЯ", "СЛЕДУЙ ЗА МУЗЫКОЙ"),
        ("ВЫШЕ ГРОМКОСТЬ", "ПОЙМАЙ ЭТОТ МОМЕНТ"),
        ("РИТМ ОСТАЁТСЯ", "ЗВУК ВНУТРИ ТЕБЯ"),
    ),
    (
        ("НОЧНОЙ ПОТОК", "ГОРОД ДЫШИТ В ТАКТ"),
        ("НЕОНОВЫЙ СЛЕД", "ЦВЕТА ПЛЫВУТ МИМО"),
        ("СКОРОСТЬ РАСТЁТ", "БИТ ВЕДЁТ ВПЕРЁД"),
        ("ПОЙМАЙ ИМПУЛЬС", "НЕ ОТПУСКАЙ ВОЛНУ"),
        ("ПОСЛЕ ЗАКАТА", "МУЗЫКА НЕ СПИТ"),
    ),
    (
        ("МЯГКИЙ РАССВЕТ", "ТИШИНА МЕЖДУ НОТ"),
        ("ЛИНИИ ТАЮТ", "СВЕТ ТЕЧЁТ МЕДЛЕННО"),
        ("ЛЁГКОЕ ДЫХАНИЕ", "ВРЕМЯ ЗАМЕДЛЯЕТСЯ"),
        ("ЦВЕТНОЙ ТУМАН", "МЕЛОДИЯ НЕСЁТ"),
        ("НОВЫЙ ДЕНЬ", "ЗВУК СТАНОВИТСЯ СВЕТОМ"),
    ),
    (
        ("БЕЗ ЛИШНИХ СЛОВ", "ТОЛЬКО ЧИСТЫЙ БИТ"),
        ("ЗАПУСК СИГНАЛА", "ЧАСТОТА ПОЙМАНА"),
        ("ЭНЕРГИЯ РАСТЁТ", "ВОЛНА ИДЁТ ВВЕРХ"),
        ("НОВЫЙ ИМПУЛЬС", "МАКСИМУМ ДВИЖЕНИЯ"),
        ("ЗВУК ВЫШЕ", "ДВИЖЕНИЕ ОСТАЁТСЯ"),
    ),
)


@dataclass(frozen=True)
class VideoResult:
    path: Path
    duration_seconds: float
    start_seconds: float
    end_seconds: float
    is_original_reference: bool = False
    title: str = "Твоя история"
    story_id: int = 0
    style_name: str = MELODIC.name


def _find_font(bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            Path("C:/Windows/Fonts/arialbd.ttf"),
            Path("C:/Windows/Fonts/segoeuib.ttf"),
        ]
        if bold
        else [Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/segoeui.ttf")]
    )
    for candidate in candidates:
        if candidate.exists():
            return ImageFont.truetype(str(candidate), 20)
    return ImageFont.load_default()


FONT = _find_font()
BOLD_FONT = _find_font(bold=True)
RESIZED_FONTS: dict[tuple[bool, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}


def _text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    value: str,
    color: tuple[int, int, int],
    size: int = 18,
    bold: bool = False,
    anchor: str | None = None,
) -> None:
    font = BOLD_FONT if bold else FONT
    if isinstance(font, ImageFont.FreeTypeFont):
        font = RESIZED_FONTS.setdefault((bold, size), ImageFont.truetype(font.path, size))
    draw.text(xy, value, fill=color, font=font, anchor=anchor)


def _heart_points(center: tuple[float, float], size: float) -> list[tuple[int, int]]:
    cx, cy = center
    points = []
    for step in range(121):
        angle = math.tau * step / 120
        x = 16 * math.sin(angle) ** 3
        y = 13 * math.cos(angle) - 5 * math.cos(2 * angle) - 2 * math.cos(3 * angle) - math.cos(4 * angle)
        points.append((round(cx + x * size / 32), round(cy - y * size / 32)))
    return points


def _draw_heart(
    draw: ImageDraw.ImageDraw,
    center: tuple[float, float],
    size: float,
    color: tuple[int, int, int],
    beat: float,
) -> None:
    pulse = 1 + 0.045 * max(0, beat)
    draw.polygon(_heart_points(center, size * pulse), fill=color)


def _rounded(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    color: tuple[int, int, int],
    radius: int = 22,
    outline: tuple[int, int, int] | None = None,
    width: int = 1,
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=color, outline=outline, width=width)


@lru_cache(maxsize=32)
def _palette(hue_shift: float, dark: bool) -> dict[str, tuple[int, int, int]]:
    base = DARK_COLORS if dark else LIGHT_COLORS
    palette = dict(base)
    for key in ("background", "background_glow", "accent", "accent_light", "pink", "outline", "notification"):
        hue, saturation, value = rgb_to_hsv(*(channel / 255 for channel in base[key]))
        shifted = hsv_to_rgb((hue + hue_shift) % 1, saturation, value)
        palette[key] = tuple(round(channel * 255) for channel in shifted)
    return palette


@lru_cache(maxsize=32)
def _background(top: tuple[int, int, int], glow: tuple[int, int, int]) -> Image.Image:
    x_gradient = np.arange(WIDTH, dtype=np.float32)[None, :, None] / WIDTH
    y_gradient = np.arange(HEIGHT, dtype=np.float32)[:, None, None] / HEIGHT
    gradient = 0.58 * x_gradient + 0.42 * y_gradient
    color_a = np.array(top, dtype=np.float32).reshape(1, 1, 3)
    color_b = np.array(glow, dtype=np.float32).reshape(1, 1, 3)
    return Image.fromarray((color_a * (1 - gradient) + color_b * gradient).astype(np.uint8))


def _draw_lock(
    draw: ImageDraw.ImageDraw, center_x: int, center_y: int, color: tuple[int, int, int],
    locked: bool, scale: float = 1, *, cutout: tuple[int, int, int],
) -> None:
    radius = int(18 * scale)
    x1, y1 = int(center_x - radius), int(center_y - radius // 2)
    x2, y2 = int(center_x + radius), int(center_y + radius)
    draw.rounded_rectangle((int(center_x - 17 * scale), int(center_y - 29 * scale), int(center_x + 17 * scale), int(center_y + 5 * scale)), radius=int(16 * scale), outline=color, width=max(3, int(5 * scale)))
    if not locked:
        draw.rectangle((int(center_x + 7 * scale), int(center_y - 27 * scale), int(center_x + 19 * scale), int(center_y - 5 * scale)), fill=cutout)
    draw.rounded_rectangle((x1, int(y1 + 16 * scale), x2, int(y2 + 19 * scale)), radius=int(6 * scale), fill=color)
    draw.ellipse((int(center_x - 2 * scale), int(center_y - 1 * scale), int(center_x + 2 * scale), int(center_y + 5 * scale)), fill=(255, 255, 255))
    draw.rounded_rectangle((int(center_x - 1.5 * scale), int(center_y + 3 * scale), int(center_x + 1.5 * scale), int(center_y + 10 * scale)), radius=2, fill=(255, 255, 255))


def _draw_status_bar(draw: ImageDraw.ImageDraw, c: dict[str, tuple[int, int, int]], second: float) -> None:
    _text(draw, (32, 29), "9:41", c["ink"], 16, True)
    # Minimal phone status icons are part of the frame artwork.
    for index, height in enumerate((8, 11, 14, 17)):
        x = WIDTH - 98 + index * 6
        draw.rounded_rectangle((x, 36 - height, x + 3, 36), radius=2, fill=c["ink"])
    draw.arc((WIDTH - 61, 20, WIDTH - 38, 40), 200, 340, fill=c["ink"], width=2)
    draw.arc((WIDTH - 56, 23, WIDTH - 43, 38), 200, 340, fill=c["ink"], width=2)
    draw.ellipse((WIDTH - 52, 33, WIDTH - 47, 38), fill=c["ink"])
    draw.rounded_rectangle((WIDTH - 30, 22, WIDTH - 8, 35), radius=4, outline=c["ink"], width=2)
    draw.rectangle((WIDTH - 7, 26, WIDTH - 4, 31), fill=c["ink"])
    _rounded(draw, (32, 63, 151, 94), c["accent_light"], 18)
    _text(draw, (44, 71), "♥  LOVE OS", c["accent"], 12, True)
    _text(draw, (WIDTH - 32, 71), f"{min(5, int(second / (VIDEO_SECONDS / 5)) + 1):02d} / 05", c["muted"], 13, anchor="ra")
    progress = max(0.1, min(5, (second / VIDEO_SECONDS) * 5 + 0.1))
    for index in range(5):
        left, right = 32 + index * 101, 112 + index * 101
        fill = c["pink"] if index < progress else c["outline"]
        draw.rounded_rectangle((left, 108, right, 113), radius=2, fill=fill)


def _draw_header(draw: ImageDraw.ImageDraw, c: dict[str, tuple[int, int, int]], scene_index: int, beat: float, story: tuple[tuple[str, str], ...]) -> None:
    _, _, kind = SCENES[scene_index]
    title, subtitle = story[scene_index]
    _rounded(draw, (36, 150, 504, 267), c["white"], 26, c["outline"])
    _rounded(draw, (51, 166, 112, 230), c["accent_light"], 19)
    if kind == "heart":
        _draw_heart(draw, (81, 197), 30, c["pink"], beat)
    elif kind == "message":
        draw.rounded_rectangle((65, 182, 98, 207), radius=9, fill=c["accent"])
        draw.polygon([(76, 205), (73, 215), (86, 206)], fill=c["accent"])
        _text(draw, (82, 184), "•••", c["white"], 10, True, "ma")
    else:
        _draw_lock(draw, 82, 189, c["accent"], kind == "lock", 0.76, cutout=c["accent_light"])
    _text(draw, (131, 177), title, c["muted"], 12, True)
    _text(draw, (131, 203), subtitle, c["ink"], 22, True)
    _rounded(draw, (456, 169, 490, 194), c["accent_light"], 13)
    _text(draw, (473, 173), f"0{scene_index + 1}", c["accent"], 12, True, "ma")


def _draw_notification(
    draw: ImageDraw.ImageDraw,
    c: dict[str, tuple[int, int, int]],
    scene_index: int,
    second: float,
    lyric_message: tuple[str, float] | None = None,
) -> None:
    if lyric_message is not None:
        message, message_start = lyric_message
        elapsed = max(0.0, second - message_start)
        x1 = -388 + int(424 * min(1.0, elapsed / 0.28))
        _rounded(draw, (x1, 684, x1 + 414, 749), c["notification"], 19, c["outline"])
        badge = c["pink"] if scene_index in (1, 3) else c["accent"]
        draw.ellipse((x1 + 14, 696, x1 + 36, 718), fill=badge)
        _text(draw, (x1 + 25, 707), "♫", c["white"], 12, True, "mm")
        _text(draw, (x1 + 45, 691), "НОВОЕ СООБЩЕНИЕ ИЗ ТРЕКА", c["muted"], 9, True)
        lines = wrap(message, width=43, max_lines=2) or [message]
        _text(draw, (x1 + 45, 709), "\n".join(lines), c["ink"], 13, True)
        return
    if second < 2.2 or second > 11.6:
        return
    alpha = min(1.0, (second - 2.2) / 0.3, (11.6 - second) / 0.3)
    if alpha <= 0:
        return
    x1 = -118 + int(138 * min(1, (second - 2.2) / 0.35))
    _rounded(draw, (x1, 691, x1 + 230, 741), c["notification"], 18, c["outline"])
    badge = c["pink"] if scene_index == 3 else c["accent"]
    draw.ellipse((x1 + 14, 708, x1 + 26, 720), fill=badge)
    labels = ["ПОДСКАЗКА", "НОВОЕ СООБЩЕНИЕ", "СЕРДЦЕ В СЕТИ", "ЗАЩИТА СЕРДЦА", "СОН СОХРАНЁН"]
    _text(draw, (x1 + 35, 701), labels[scene_index], c["ink"], 10, True)
    _text(draw, (x1 + 35, 719), "КЛЮЧ  ♥  ЛЮБОВЬ", c["muted"], 9)


def _draw_lock_scene(draw: ImageDraw.ImageDraw, c: dict[str, tuple[int, int, int]], second: float, beat: float) -> None:
    _rounded(draw, (73, 294, 467, 834), c["white"], 32, c["outline"])
    _text(draw, (105, 326), "ЭКРАН БЛОКИРОВКИ", c["muted"], 12, True)
    _text(draw, (436, 327), "● ЗАЩИЩЕНО", c["muted"], 9, anchor="ra")
    draw.ellipse((220, 372, 320, 472), fill=c["accent_light"])
    _draw_lock(draw, 270, 426, c["accent"], locked=second < 1.1, scale=1.35, cutout=c["white"])
    _text(draw, (270, 492), "Введите код", c["ink"], 20, True, "ma")
    entered = min(4, max(0, int((second - 0.45) * 1.4)))
    for index in range(4):
        fill = c["accent"] if index < entered else c["outline"]
        draw.ellipse((227 + 32 * index, 521, 241 + 32 * index, 535), fill=fill)
    for index, label in enumerate("123456789"):
        row, column = divmod(index, 3)
        cx, cy = 196 + column * 74, 595 + row * 60
        selected = index == int(second * 2) % 10
        key_background = c["accent_light"] if selected else tuple(min(255, channel + 3) for channel in c["white"])
        _rounded(draw, (cx - 23, cy - 22, cx + 23, cy + 22), key_background, 23)
        _text(draw, (cx, cy - 1), label, c["ink"], 18, False, "mm")
    _text(draw, (270, 792), "FACE ID НЕДОСТУПЕН", c["muted"], 10, False, "ma")


def _draw_heart_scene(draw: ImageDraw.ImageDraw, c: dict[str, tuple[int, int, int]], beat: float, second: float, story: tuple[tuple[str, str], ...]) -> None:
    _rounded(draw, (53, 296, 487, 836), c["white"], 30, c["outline"])
    _text(draw, (87, 332), "УВЕДОМЛЕНИЕ", c["muted"], 12, True)
    _rounded(draw, (389, 317, 462, 346), c["accent_light"], 16)
    _text(draw, (425, 324), "♡  NEW", c["pink"], 11, True, "ma")
    _rounded(draw, (84, 380, 456, 644), c["accent_light"], 26, c["outline"])
    _text(draw, (105, 405), "ПОДСКАЗКА № 1", c["muted"], 12, True)
    _text(draw, (425, 405), "+", c["muted"], 24, False, "ma")
    center_y = 500 + math.sin(second * 2.3) * 4
    _draw_heart(draw, (270, center_y), 102, c["pink"], beat)
    _draw_lock(draw, 270, int(center_y + 7), (255, 255, 255), False, 0.68, cutout=c["pink"])
    _text(draw, (270, 587), story[1][1], c["pink"], 22, True, "ma")
    _rounded(draw, (83, 670, 452, 737), c["accent_light"], 18)
    _text(draw, (105, 687), "ИСКАТЬ ПАРОЛЬ", c["muted"], 10, True)
    _text(draw, (105, 706), "Какой пароль?", c["ink"], 18, True)
    _rounded(draw, (319, 661, 464, 711), c["notification"], 18, c["outline"])
    _text(draw, (338, 674), "♥  ПОДСКАЗКА НАЙДЕНА", c["accent"], 9, True)
    _text(draw, (338, 691), "КЛЮЧ  ♥  ЛЮБОВЬ", c["muted"], 8)
    _text(draw, (270, 786), "НАЙДЕНО: ♥   •   НУЖЕН ОТВЕТ", c["muted"], 10, False, "ma")


def _draw_message_scene(
    draw: ImageDraw.ImageDraw,
    c: dict[str, tuple[int, int, int]],
    second: float,
    beat: float,
    story: tuple[tuple[str, str], ...],
    lyric_message: tuple[str, float] | None = None,
) -> None:
    _rounded(draw, (75, 299, 465, 837), c["white"], 30, c["outline"])
    draw.ellipse((104, 327, 151, 374), fill=c["accent_light"])
    _draw_heart(draw, (128, 350), 23, c["pink"], beat)
    _text(draw, (165, 328), "Твоё сердце", c["ink"], 14, True)
    _text(draw, (165, 351), "в сети • печатает...", c["muted"], 10)
    _text(draw, (430, 337), "•••", c["muted"], 16, True, "ma")
    _rounded(draw, (112, 411, 384, 482), c["accent_light"], 20)
    message = lyric_message[0] if lyric_message else story[2][0]
    lines = wrap(message, width=25, max_lines=2) or [message]
    _text(draw, (135, 426 if len(lines) > 1 else 434), "\n".join(lines), c["ink"], 14 if lyric_message else 16, True)
    _text(draw, (116, 491), "05:17", c["muted"], 9)
    if second > 7.1:
        _rounded(draw, (202, 517, 428, 568), c["accent"], 19)
        answer = "ЛЮБОВЬ"[: min(6, max(1, int((second - 7.1) * 4)))]
        _text(draw, (222, 536), answer, (255, 255, 255), 15, True)
        _rounded(draw, (96, 775, 445, 809), c["accent_light"], 15)
        _text(draw, (270, 786), "↗  ОТПРАВЛЕНО С ЛЮБОВЬЮ", c["accent"], 10, True, "ma")
    else:
        _rounded(draw, (96, 758, 445, 810), c["accent_light"], 17)
        _text(draw, (117, 775), "iMessage", c["muted"], 11)
        draw.ellipse((405, 766, 436, 797), fill=c["accent"])
        _text(draw, (420, 770), "↑", (255, 255, 255), 17, True, "ma")


def _draw_code_scene(draw: ImageDraw.ImageDraw, c: dict[str, tuple[int, int, int]], second: float, beat: float, code: str, caption: str) -> None:
    _rounded(draw, (64, 294, 476, 841), c["white"], 32, c["outline"])
    _text(draw, (98, 322), "ПАРОЛЬ ОТ СЕРДЦА", c["muted"], 12, True)
    _text(draw, (434, 322), "♥ 01", c["pink"], 11, True, "ra")
    draw.ellipse((188, 367, 352, 531), outline=c["outline"], width=2)
    _draw_heart(draw, (270, 450), 120, c["pink"], beat)
    _draw_lock(draw, 270, 451, (255, 255, 255), False, 0.78, cutout=c["accent"])
    _text(draw, (270, 556), "Введите пароль", c["ink"], 18, True, "ma")
    entered = min(6, max(0, int((second - 10.3) * 7)))
    for index in range(6):
        x1 = 98 + index * 56
        chosen = index < entered
        fill = c["pink"] if chosen else c["accent_light"]
        _rounded(draw, (x1, 579, x1 + 49, 633), fill, 13)
        symbol = code[index] if chosen else "•"
        _text(draw, (x1 + 24, 589), symbol, (255, 255, 255) if chosen else c["muted"], 21, True, "ma")
    is_correct = entered == 6
    button_color = c["pink"] if is_correct else c["accent"]
    _rounded(draw, (96, 680, 444, 740), button_color, 18)
    button_text = "ПАРОЛЬ ПРИНЯТ  ✓" if is_correct else f"ВВЕДЕНО {entered} ИЗ 6"
    _text(draw, (270, 698), button_text, (255, 255, 255), 13, True, "ma")
    _rounded(draw, (300, 653, 447, 704), c["notification"], 16, c["outline"])
    _text(draw, (315, 665), "♙  ЗАЩИТА СЕРДЦА", c["ink"], 9, True)
    _text(draw, (315, 682), "ПРОВЕРКА КОДА...", c["muted"], 8)
    _text(draw, (270, 769), caption, c["muted"], 12, False, "ma")


def _draw_dream_scene(draw: ImageDraw.ImageDraw, c: dict[str, tuple[int, int, int]], second: float, beat: float, story: tuple[tuple[str, str], ...]) -> None:
    _rounded(draw, (82, 292, 458, 842), c["white"], 34, c["outline"])
    _text(draw, (120, 326), "РЕЖИМ СНА", c["muted"], 12, True)
    _text(draw, (425, 326), "03:33 Ⅱ", c["muted"], 11, anchor="ra")
    sky = c["background_glow"]
    for y, wave_height in ((459, 20), (502, 17), (547, 22), (592, 17)):
        points = []
        for x in range(91, 450, 8):
            wave = math.sin((x / 74) + second * 1.5) * wave_height
            points.append((x, round(y + wave)))
        points.extend([(449, y + 38), (91, y + 38)])
        draw.polygon(points, fill=sky)
    _draw_heart(draw, (270, 524), 118, c["pink"], beat)
    generator = random.Random(34)
    for _ in range(12):
        x = generator.randint(105, 435)
        y = generator.randint(431, 675)
        draw.ellipse((x, y, x + 2, y + 2), fill=c["muted"])
    _rounded(draw, (101, 727, 438, 784), c["accent_light"], 19)
    _text(draw, (270, 737), story[4][0], c["pink"], 18, True, "ma")
    _text(draw, (270, 763), story[4][1], c["muted"], 10, True, "ma")
    _rounded(draw, (129, 795, 410, 827), c["accent_light"], 16)
    _text(draw, (270, 802), "СОН СОХРАНЁН  ♡", c["accent"], 10, True, "ma")


def _draw_player(draw: ImageDraw.ImageDraw, c: dict[str, tuple[int, int, int]], second: float, level: float, bpm: float | None, dark: bool) -> None:
    top, bottom = 851, 942
    _rounded(draw, (31, top, 509, bottom), c["white"], 22, c["outline"])
    _rounded(draw, (44, top + 12, 96, top + 65), c["pink"] if dark else c["accent_light"], 15)
    _draw_heart(draw, (70, top + 38), 29, c["white"], level)
    _text(draw, (108, top + 17), "НАША ИСТОРИЯ", c["ink"], 14, True)
    _text(draw, (108, top + 43), f"{bpm:.0f} BPM · LOVE OS" if bpm else "сейчас играет", c["muted"], 9)
    for index in range(23):
        x = 275 + index * 8
        phase = second * max(2.5, (bpm or 110) / 12) + index * 0.83
        height = 8 + int((0.26 + 0.74 * abs(math.sin(phase))) * (27 + 10 * level))
        color = c["pink"] if dark else c["accent"]
        draw.rounded_rectangle((x, top + 40 - height // 2, x + 4, top + 40 + height // 2), radius=2, fill=color)
    draw.rounded_rectangle((460, top + 30, 466, top + 52), radius=2, fill=c["accent"])
    draw.rounded_rectangle((473, top + 30, 479, top + 52), radius=2, fill=c["accent"])
    progress = second / VIDEO_SECONDS
    _rounded(draw, (32, 952, 508, 957), c["outline"], 3)
    _rounded(draw, (32, 952, int(32 + 476 * progress), 957), c["pink"] if dark else c["accent"], 3)


def _draw_poster_direction(
    draw: ImageDraw.ImageDraw,
    c: dict[str, tuple[int, int, int]],
    second: float,
    beat: float,
    scene_index: int,
    story: tuple[tuple[str, str], ...],
) -> None:
    title, subtitle = story[scene_index]
    center = (270, 420)
    pulse = 1 + 0.18 * beat
    radius = int(125 * pulse)
    draw.ellipse((center[0]-radius, center[1]-radius, center[0]+radius, center[1]+radius),
                 outline=c["accent"], width=2)
    for ray in range(24):
        angle = math.tau * ray / 24 + second * 0.12
        inner = radius + 12
        outer = inner + 18 + int(22 * abs(math.sin(second * 2 + ray)))
        draw.line((center[0] + math.cos(angle)*inner, center[1] + math.sin(angle)*inner,
                   center[0] + math.cos(angle)*outer, center[1] + math.sin(angle)*outer),
                  fill=c["pink"] if ray % 3 == 0 else c["accent_light"], width=3)
    draw.ellipse((center[0]-72, center[1]-72, center[0]+72, center[1]+72), fill=c["pink"])
    draw.ellipse((center[0]-38, center[1]-38, center[0]+38, center[1]+38), fill=c["accent"])
    draw.ellipse((center[0]-13, center[1]-13, center[0]+13, center[1]+13), fill=c["background"])
    draw.rectangle((0, 0, WIDTH, 80), fill=c["background"])
    _text(draw, (32, 28), f"SOUND STUDY   /   {scene_index+1:02d}", c["muted"], 12, True)
    _text(draw, (32, 650), title, c["ink"], 27, True)
    _text(draw, (32, 694), subtitle, c["accent"], 18, True)
    for index in range(38):
        x = 32 + index * 12
        height = 8 + int((0.2 + 0.8*abs(math.sin(second*4 + index*.61))) * (16 + beat*22))
        draw.rounded_rectangle((x, 795-height/2, x+5, 795+height/2), radius=2, fill=c["pink"] if index % 4 == 0 else c["accent"])
    _rounded(draw, (32, 875, 508, 879), c["outline"], 2)
    _rounded(draw, (32, 875, 32 + int(476 * (second / VIDEO_SECONDS)), 879), c["pink"], 2)


def _draw_dream_direction(
    draw: ImageDraw.ImageDraw,
    c: dict[str, tuple[int, int, int]],
    second: float,
    beat: float,
    scene_index: int,
    story: tuple[tuple[str, str], ...],
) -> None:
    title, subtitle = story[scene_index]
    # Flowing translucent ribbons replace the phone UI with a full-frame dream.
    for layer, base_y in enumerate((290, 380, 485, 600)):
        points = []
        for x in range(-20, WIDTH + 30, 8):
            y = base_y + math.sin(x / (70 + layer*8) + second * (0.55 + layer*.06)) * (24 + beat*13)
            y += math.sin(x / 43 - second*.4) * 9
            points.append((x, int(y)))
        points += [(WIDTH + 20, base_y + 75), (-20, base_y + 75)]
        draw.polygon(points, fill=c["accent_light"] if layer % 2 == 0 else c["background_glow"])
    draw.ellipse((172, 238, 368, 434), fill=c["accent_light"], outline=c["outline"], width=2)
    draw.ellipse((218, 282, 322, 386), fill=c["pink"])
    draw.ellipse((245, 309, 295, 359), fill=c["accent"])
    rng = random.Random(42)
    for index in range(30):
        x = rng.randrange(WIDTH)
        y = rng.randrange(HEIGHT)
        radius = 2 + int(2 * abs(math.sin(second + index)))
        draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=c["white"] if index % 2 else c["accent"])
    _text(draw, (270, 680), title, c["ink"], 27, True, "ma")
    _text(draw, (270, 724), subtitle, c["accent"], 18, True, "ma")
    _text(draw, (270, 808), "✦    SOUND / LIGHT / MOTION    ✦", c["muted"], 12, True, "ma")


def _draw_collage_direction(
    draw: ImageDraw.ImageDraw,
    c: dict[str, tuple[int, int, int]],
    second: float,
    beat: float,
    scene_index: int,
    story: tuple[tuple[str, str], ...],
) -> None:
    title, subtitle = story[scene_index]
    draw.polygon([(0, 0), (WIDTH, 0), (WIDTH, 230), (0, 390)], fill=c["background_glow"])
    draw.polygon([(0, 665), (WIDTH, 500), (WIDTH, HEIGHT), (0, HEIGHT)], fill=c["accent_light"])
    # Offset paper layers and tape make this feel like a handmade scrapbook.
    _rounded(draw, (48, 194, 492, 716), c["outline"], 4)
    _rounded(draw, (38, 182, 482, 704), c["white"], 4, c["muted"], 2)
    draw.rectangle((218, 164, 330, 190), fill=c["pink"])
    draw.ellipse((150, 282, 390, 522), fill=c["accent_light"], outline=c["accent"], width=3)
    draw.ellipse((204, 336, 336, 468), fill=c["pink"])
    draw.ellipse((240, 372, 300, 432), fill=c["accent"])
    _text(draw, (270, 570), title, c["ink"], 24, True, "ma")
    _text(draw, (270, 610), subtitle, c["accent"], 16, True, "ma")
    rng = random.Random(310)
    for index in range(8):
        x, y = rng.randrange(32, 450), rng.randrange(745, 910)
        draw.polygon([(x, y), (x+7, y+14), (x, y+28), (x-7, y+14)], fill=c["pink"] if index % 2 else c["accent"])
    for index in range(34):
        x = 32 + index*14
        height = 5 + int(30*abs(math.sin(second*3.1 + index*.56))*(.4 + beat))
        draw.line((x, 936-height, x, 936), fill=c["accent"], width=4)


def _draw_pixel_direction(
    draw: ImageDraw.ImageDraw,
    c: dict[str, tuple[int, int, int]],
    second: float,
    beat: float,
    scene_index: int,
    story: tuple[tuple[str, str], ...],
) -> None:
    title, subtitle = story[scene_index]
    tile = 24
    for x in range(0, WIDTH, tile):
        draw.line((x, 0, x, HEIGHT), fill=c["outline"], width=1)
    for y in range(0, HEIGHT, tile):
        draw.line((0, y, WIDTH, y), fill=c["outline"], width=1)
    heart = (
        "..####....####..",
        ".######..######.",
        "################",
        "################",
        ".##############.",
        "..############..",
        "...##########...",
        "....########....",
        ".....######.....",
        "......####......",
        ".......##.......",
    )
    block = 20 + int(6 * beat)
    start_x = (WIDTH - len(heart[0])*block)//2
    start_y = 292 + int(math.sin(second*2)*5)
    for row, line in enumerate(heart):
        for col, value in enumerate(line):
            if value == "#":
                draw.rectangle((start_x+col*block, start_y+row*block,
                                start_x+(col+1)*block-2, start_y+(row+1)*block-2), fill=c["pink"])
    _text(draw, (WIDTH//2, 610), title, c["ink"], 24, True, "ma")
    _text(draw, (WIDTH//2, 653), subtitle, c["accent"], 16, True, "ma")
    _rounded(draw, (58, 748, 482, 821), c["white"], 2, c["accent"], 2)
    _text(draw, (WIDTH//2, 762), "SOUND IN MOTION", c["pink"], 15, True, "ma")
    for index in range(24):
        x = 93 + index*15
        height = 5 + int(20*abs(math.sin(second*4 + index*.72))*(.45 + beat))
        draw.rectangle((x, 804-height, x+7, 804), fill=c["accent"])
    _text(draw, (WIDTH//2, 884), "A MOMENT IN SOUND", c["muted"], 13, True, "ma")


def _draw_kinetic_direction(
    draw: ImageDraw.ImageDraw,
    c: dict[str, tuple[int, int, int]],
    second: float,
    beat: float,
    scene_index: int,
    story: tuple[tuple[str, str], ...],
) -> None:
    """Full-frame music edit built from bold type, graphic shapes and motion."""
    title, subtitle = story[scene_index]
    phase = second * 3.2
    # Large moving graphic shapes give the text a lively editorial backdrop.
    for index in range(5):
        y = 175 + index * 155 + int(math.sin(phase + index) * (22 + beat * 25))
        x = int((second * (68 + index * 19) + index * 143) % (WIDTH + 220)) - 110
        radius = 68 + index * 13 + int(beat * 24)
        draw.ellipse((x-radius, y-radius, x+radius, y+radius),
                     outline=c["accent_light"] if index % 2 else c["accent"], width=3 + index % 2)
    draw.polygon(((0, 0), (WIDTH, 0), (WIDTH, 100 + int(beat*26)), (0, 215)), fill=c["background_glow"])
    draw.polygon(((0, 700), (WIDTH, 570), (WIDTH, HEIGHT), (0, HEIGHT)), fill=c["accent_light"])
    _text(draw, (34, 68), f"{scene_index+1:02d} / 05     SOUND IN MOTION", c["muted"], 12, True)
    _text(draw, (WIDTH // 2, 440 + int(math.sin(phase)*12)), title, c["ink"], 34 + int(beat*4), True, "ma")
    _text(draw, (WIDTH // 2, 494), subtitle, c["accent"], 17, True, "ma")
    for index in range(31):
        x = 26 + index * 16
        height = 8 + int((13 + 19 * beat) * abs(math.sin(second * (4 + beat) + index * .71)))
        draw.rounded_rectangle((x, 823-height, x+6, 823+height), radius=3,
                               fill=c["pink"] if index % 5 == 0 else c["accent"])
    draw.rectangle((0, 0, WIDTH, 9), fill=c["pink"])


def _draw_chat_direction(
    draw: ImageDraw.ImageDraw,
    c: dict[str, tuple[int, int, int]],
    second: float,
    beat: float,
    scene_index: int,
    story: tuple[tuple[str, str], ...],
) -> None:
    """A lyric conversation made of floating message cards, without a phone frame."""
    title, subtitle = story[scene_index]
    drift = int(math.sin(second * 2.4) * 12)
    draw.ellipse((355, 115, 620, 380), fill=c["background_glow"])
    draw.ellipse((-110, 630, 190, 930), fill=c["accent_light"])
    _text(draw, (38, 100), "A CONVERSATION IN SOUND", c["muted"], 13, True)
    _rounded(draw, (42, 202+drift, 430, 326+drift), c["white"], 28, c["outline"], 2)
    draw.polygon(((70, 307+drift), (91, 307+drift), (70, 333+drift)), fill=c["white"])
    _text(draw, (70, 226+drift), title, c["ink"], 26, True)
    _text(draw, (72, 272+drift), "♪    " + subtitle, c["accent"], 15, True)
    _rounded(draw, (125, 382-drift, 498, 486-drift), c["accent_light"], 26)
    draw.polygon(((466, 466-drift), (487, 466-drift), (487, 493-drift)), fill=c["accent_light"])
    _text(draw, (154, 402-drift), "THE BEAT REPLIES", c["muted"], 12, True)
    for index in range(24):
        x = 168 + index * 12
        height = 7 + int((9 + beat*24) * abs(math.sin(second*4.2 + index*.61)))
        draw.rounded_rectangle((x, 462-height, x+5, 462+height), radius=2,
                               fill=c["pink"] if index % 4 == 0 else c["accent"])
    _rounded(draw, (42, 558, 335, 620), c["white"], 22)
    _text(draw, (66, 579), "…", c["accent"], 23, True)
    for dot in range(3):
        y = 588 + int(3 * math.sin(second*5 + dot))
        draw.ellipse((244+dot*17, y, 252+dot*17, y+8), fill=c["muted"])


def _draw_dancing_figure(
    draw: ImageDraw.ImageDraw,
    x: int,
    ground: int,
    second: float,
    phase: float,
    color: tuple[int, int, int],
    accent: tuple[int, int, int],
) -> None:
    bob = int(math.sin(second*4 + phase) * 10)
    head_y = ground - 206 + bob
    shoulder_y = ground - 160 + bob
    hip_y = ground - 75 + bob
    draw.ellipse((x-30, head_y-30, x+30, head_y+30), fill=accent)
    # Hair, eyes and a simple outlined torso make the figures read as characters.
    draw.arc((x-32, head_y-34, x+32, head_y+20), 180, 350, fill=color, width=9)
    circle_ink = (39, 31, 54)
    draw.ellipse((x-12, head_y-1, x-7, head_y+4), fill=circle_ink)
    draw.ellipse((x+7, head_y-1, x+12, head_y+4), fill=circle_ink)
    draw.line((x, head_y+29, x, hip_y), fill=color, width=18)
    arm_a = math.sin(second*3.4 + phase) * 0.8 - 1.0
    arm_b = math.sin(second*3.4 + phase + 1.7) * 0.8 - 0.4
    for direction, angle in ((-1, arm_a), (1, arm_b)):
        elbow = (x + direction*int(48*math.cos(angle)), shoulder_y + int(48*math.sin(angle)))
        hand = (elbow[0] + direction*int(47*math.cos(angle-0.8)), elbow[1] + int(47*math.sin(angle-0.8)))
        draw.line((x, shoulder_y, *elbow, *hand), fill=color, width=13, joint="curve")
        draw.ellipse((hand[0]-7, hand[1]-7, hand[0]+7, hand[1]+7), fill=accent)
    skirt = ((x-24, hip_y), (x+24, hip_y), (x+43, ground-18+bob), (x-42, ground-18+bob))
    draw.polygon(skirt, fill=accent)
    stride = int(math.sin(second*4 + phase + math.pi/2)*23)
    draw.line((x-13, ground-20+bob, x-22+stride, ground+29+bob), fill=color, width=13)
    draw.line((x+13, ground-20+bob, x+22-stride, ground+29+bob), fill=color, width=13)


def _draw_characters_direction(
    draw: ImageDraw.ImageDraw,
    c: dict[str, tuple[int, int, int]],
    second: float,
    beat: float,
    scene_index: int,
    story: tuple[tuple[str, str], ...],
) -> None:
    """Draw two dancing characters whose poses move with the rhythm."""
    title, subtitle = story[scene_index]
    draw.ellipse((48, 184, 492, 630), fill=c["background_glow"])
    for index in range(9):
        x = 72 + index*52
        height = 8 + int((12 + beat*35)*abs(math.sin(second*4 + index*.8)))
        draw.rounded_rectangle((x, 804-height, x+7, 804+height), radius=3,
                               fill=c["accent_light"] if index % 2 else c["pink"])
    _draw_dancing_figure(draw, 177, 736, second, 0.0, c["accent"], c["pink"])
    _draw_dancing_figure(draw, 362, 736, second, 2.0, c["ink"], c["accent_light"])
    _text(draw, (270, 94), f"{scene_index+1:02d}   /   MOVE WITH THE MUSIC", c["muted"], 12, True, "ma")
    _text(draw, (270, 864), title, c["ink"], 25, True, "ma")
    _text(draw, (270, 900), subtitle, c["accent"], 15, True, "ma")


def _apply_camera_motion(
    frame: Image.Image,
    second: float,
    level: float,
    style: VisualStyle,
    progress: float,
) -> Image.Image:
    """Add a gentle animated camera push with a stronger beat response."""
    section_seconds = VIDEO_SECONDS / len(SCENES)
    story_second = progress * VIDEO_SECONDS
    section_phase = (story_second % section_seconds) / section_seconds
    entry_push = max(0.0, 1.0 - section_phase / 0.32)
    phase = second * (1.7 + style.motion_speed * 0.48) + (style.seed % 997) / 997
    zoom = 1.0 + 0.018 * (0.5 + 0.5 * math.sin(phase)) + 0.045 * level + 0.028 * entry_push
    zoom = min(1.11, zoom)
    pan_x = math.sin(phase * 0.61) * (3 + 5 * level)
    pan_y = math.cos(phase * 0.43) * (4 + 7 * entry_push)
    x_offset = (WIDTH - WIDTH / zoom) / 2 + pan_x
    y_offset = (HEIGHT - HEIGHT / zoom) / 2 + pan_y
    return frame.transform(
        (WIDTH, HEIGHT),
        Image.Transform.AFFINE,
        (1 / zoom, 0, x_offset, 0, 1 / zoom, y_offset),
        resample=Image.Resampling.BICUBIC,
    )


def _lyric_message_at(
    words: tuple[LyricWord, ...], second: float
) -> tuple[str, float] | None:
    """Return the active, word-timed lyric phrase for kinetic typography."""
    if not words:
        return None
    current_index = None
    for index, word in enumerate(words):
        if word.start_seconds <= second + 0.035:
            current_index = index
        else:
            break
    if current_index is None or second - words[current_index].end_seconds > 0.7:
        return None

    # Group nearby words into readable editorial phrases.
    groups: list[tuple[int, int]] = []
    group_start = 0
    for index in range(1, len(words)):
        previous = words[index - 1]
        pause = words[index].start_seconds - previous.end_seconds
        punctuation = previous.text.rstrip().endswith((".", "!", "?", ",", ";", ":"))
        if index - group_start >= 5 or pause > 0.62 or punctuation:
            groups.append((group_start, index))
            group_start = index
    groups.append((group_start, len(words)))

    for start, end in groups:
        if start <= current_index < end:
            visible = [word.text.strip() for word in words[start:end] if word.start_seconds <= second + 0.035]
            return (" ".join(text for text in visible if text), words[start].start_seconds)
    return None


def _draw_lyric_artwork(
    frame: Image.Image,
    lyric: tuple[str, float] | None,
    style: VisualStyle,
    second: float,
    c: dict[str, tuple[int, int, int]],
    scene_index: int,
) -> None:
    """Set timed lyrics as expressive scene typography, never as subtitles."""
    if not lyric:
        return
    text, phrase_start = lyric
    if not text:
        return
    draw = ImageDraw.Draw(frame)
    age = max(0.0, second - phrase_start)
    scale = 1.0 + 0.035 * math.sin(age * 8 + style.seed % 13)
    wobble = math.sin(second * 2.7 + style.seed % 17) * 8
    if style.layout == "collage":
        x, y = 270, 680 + wobble
        _rounded(draw, (42, int(y-54), 498, int(y+50)), c["white"], 17, c["outline"], 2)
        _text(draw, (x, y-18), text, c["ink"], int(25*scale), True, "ma")
    elif style.layout == "poster":
        x, y = 42, 734 + wobble
        _text(draw, (x+2, y+3), text, c["background"], int(32*scale), True)
        _text(draw, (x, y), text, c["ink"], int(32*scale), True)
    elif style.layout == "pixel":
        _text(draw, (270, 720+wobble), text.upper(), c["pink"], int(24*scale), True, "ma")
    elif style.layout == "dreamscape":
        _text(draw, (270, 690+wobble), text, c["white"], int(29*scale), True, "ma")
    elif style.layout == "chat":
        y = 704 + wobble
        width = min(WIDTH - 76, max(240, len(text) * 17 + 52))
        x0 = 38 if int(phrase_start*2) % 2 == 0 else WIDTH - width - 38
        _rounded(draw, (x0, int(y-37), x0+width, int(y+43)), c["white"], 23, c["outline"], 2)
        tail_x = x0+28 if x0 < WIDTH//2 else x0+width-28
        draw.polygon(((tail_x-11, int(y+31)), (tail_x+11, int(y+31)), (tail_x, int(y+54))), fill=c["white"])
        _text(draw, (x0+22, y-15), text, c["ink"], int(24*scale), True)
    elif style.layout == "characters":
        _text(draw, (270, 660+wobble), text, c["white"], int(27*scale), True, "ma")
    else:
        y = 680 + wobble
        # A compact highlight follows the lyric phrase like an editorial cut.
        font = ImageFont.truetype(BOLD_FONT.path, 28) if isinstance(BOLD_FONT, ImageFont.FreeTypeFont) else BOLD_FONT
        bounds = draw.textbbox((0, 0), text, font=font, anchor="mm")
        width = min(WIDTH-48, max(180, bounds[2]-bounds[0]+38))
        x0 = (WIDTH-width)//2
        _rounded(draw, (x0, int(y-31), x0+width, int(y+32)), c["background_glow"], 14, c["pink"], 2)
        _text(draw, (270, y-17), text, c["ink"], int(25*scale), True, "ma")


def _style_for_lyric_mood(style: VisualStyle, lyrics: tuple[LyricWord, ...]) -> VisualStyle:
    """Use clear lyric cues to nudge the color and motion toward the song's mood."""
    text = " ".join(word.text.casefold() for word in lyrics)
    moods = (
        (("люб", "love", "сердц", "нежн", "скуч", "kiss", "kiss"), 0.92, 0.96),
        (("ноч", "луна", "night", "dark", "тень", "один", "потер"), 0.68, 0.88),
        (("танц", "party", "dance", "огонь", "взрыв", "бежим", "свобод"), 0.08, 1.16),
        (("солнц", "лето", "море", "свет", "радост", "sun", "smile"), 0.14, 1.04),
        (("сон", "мечт", "dream", "тихо", "дыши", "облак", "звезд"), 0.56, 0.82),
    )
    for words, hue, motion in moods:
        if any(word in text for word in words):
            return replace(
                style,
                hue_shift=(style.hue_shift * 0.62 + hue * 0.38) % 1.0,
                motion_speed=style.motion_speed * motion,
            )
    return style


def render_frame(
    second: float,
    level: float,
    bpm: float | None,
    story: tuple[tuple[str, str], ...] = STORY_ARCS[0],
    code: str = "ЛЮБОВЬ",
    *,
    style: VisualStyle = MELODIC,
    duration: float = VIDEO_SECONDS,
    lyrics: tuple[LyricWord, ...] = (),
    _scene_override: int | None = None,
    _transitions: bool = True,
) -> Image.Image:
    progress = second / duration
    story_second = progress * VIDEO_SECONDS
    dark = progress >= style.dark_after
    c = _palette(style.hue_shift, dark)
    frame = _background(c["background"], c["background_glow"]).copy()
    draw = ImageDraw.Draw(frame)
    scene_index = _scene_override if _scene_override is not None else min(4, int(progress * 5))
    pulse = min(1.0, max(0.0, (level * style.pulse_gain - 0.28) / 0.72))
    lyric_message = _lyric_message_at(lyrics, second)
    if style.layout != "mobile":
        renderer = {
            "poster": _draw_poster_direction,
            "dreamscape": _draw_dream_direction,
            "collage": _draw_collage_direction,
            "pixel": _draw_pixel_direction,
            "kinetic": _draw_kinetic_direction,
            "chat": _draw_chat_direction,
            "characters": _draw_characters_direction,
        }[style.layout]
        renderer(draw, c, second, pulse, scene_index, story)
    else:
        scene_time = story_second - (scene_index / 5) * VIDEO_SECONDS
        motion = second * style.motion_speed
        generator = random.Random(style.seed)
        for index in range(18):
            x = (generator.randrange(WIDTH) + int(motion * (7 + index % 4))) % WIDTH
            y = 128 + (generator.randrange(720) + int(motion * 13)) % 720
            radius = 3 + round(pulse * 5)
            if style.pattern == "orb":
                draw.ellipse((x - radius, y - radius, x + radius, y + radius), outline=c["outline"], width=2)
            elif style.pattern == "streak":
                draw.line((x - radius * 2, y + radius, x + radius * 2, y - radius), fill=c["accent_light"], width=2)
            else:
                draw.polygon(((x, y - radius), (x + radius, y), (x, y + radius), (x - radius, y)), fill=c["accent_light"])
        _draw_status_bar(draw, c, story_second)
        _draw_header(draw, c, scene_index, pulse, story)
        if scene_index == 0:
            _draw_lock_scene(draw, c, scene_time, pulse)
        elif scene_index == 1:
            _draw_heart_scene(draw, c, pulse, story_second, story)
        elif scene_index == 2:
            _draw_message_scene(draw, c, scene_time, pulse, story, lyric_message)
        elif scene_index == 3:
            _draw_code_scene(draw, c, story_second, pulse, code, f"{code.capitalize()} — то, что нужно")
        else:
            _draw_dream_scene(draw, c, story_second, pulse, story)
        _draw_player(draw, c, story_second, pulse, bpm, dark)
    frame = _apply_camera_motion(frame, second, pulse, style, progress)
    if style.layout != "mobile":
        _draw_lyric_artwork(frame, lyric_message, style, second, c, scene_index)
    # Reveal every new scene with a short diagonal wipe from the previous one.
    section_seconds = duration / 5
    transition_seconds = min(0.42, section_seconds * 0.18)
    section_position = second % section_seconds
    if _transitions and scene_index > 0 and section_position < transition_seconds:
        previous = render_frame(
            second,
            level,
            bpm,
            story,
            code,
            style=style,
            duration=duration,
            lyrics=lyrics,
            _scene_override=scene_index - 1,
            _transitions=False,
        )
        reveal = min(1.0, max(0.0, section_position / transition_seconds))
        direction = -1 if (style.seed + scene_index) % 2 else 1
        edge = int(reveal * (WIDTH + 90))
        mask = Image.new("L", (WIDTH, HEIGHT), 0)
        mask_draw = ImageDraw.Draw(mask)
        if direction > 0:
            mask_draw.polygon(((edge - 45, 0), (WIDTH, 0), (WIDTH, HEIGHT), (edge + 45, HEIGHT)), fill=255)
        else:
            reverse_edge = WIDTH - edge
            mask_draw.polygon(((0, 0), (reverse_edge + 45, 0), (reverse_edge - 45, HEIGHT), (0, HEIGHT)), fill=255)
        frame = Image.composite(frame, previous, mask)
    return frame


def _ffmpeg_path() -> Path:
    configured = os.environ.get("AI_MUSIC_ANIMATOR_FFMPEG")
    if configured and Path(configured).is_file():
        return Path(configured)
    root = Path(__file__).resolve().parents[1]
    paths = (
        root / ".tools/ffmpeg-8.1.1-essentials_build/bin/ffmpeg.exe",
        root / ".tools/ffmpeg-8.1.1-essentials_build/bin/ffmpeg",
    )
    for path in paths:
        if path.is_file():
            return path
    raise FileNotFoundError("FFmpeg не установлен рядом с проектом.")


def _beat_strength(analysis: AudioAnalysis, second: float, reference: float) -> float:
    location = int(second * analysis.sample_rate)
    window = int(analysis.sample_rate * 0.12)
    start = max(0, location - window // 2)
    section = analysis.samples[start : start + window]
    if section.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(section.astype(np.float64) ** 2)))
    return float(np.clip(rms / (reference * 2.7 + 1e-8), 0.0, 1.0))


def create_video(
    analysis: AudioAnalysis,
    output_path: Path,
    *,
    fragment: AudioFragment | None = None,
    visual_style: VisualStyle | None = None,
    prompt: str = "",
    lyrics: tuple[LyricWord, ...] = (),
    on_progress: Callable[[int], None] | None = None,
) -> VideoResult:
    try:
        ffmpeg = _ffmpeg_path()
    except FileNotFoundError as error:
        raise RuntimeError("FFmpeg ещё не установлен. Перезапусти приложение или повтори шаг установки.") from error

    fragment = fragment or select_fragment(analysis, VIDEO_SECONDS)
    start, end = fragment.start_seconds, fragment.end_seconds
    excerpt_seconds = end - start
    excerpt = fragment.samples_from(analysis)
    if prompt.strip():
        style = style_for_prompt(analysis, fragment, prompt, variation=uuid4().hex)
    else:
        style = visual_style or select_visual_style(analysis, fragment, variation=uuid4().hex)
    style = _style_for_lyric_mood(style, lyrics)
    story_id = style.seed % len(STORY_ARCS)
    story = STORY_ARCS[story_id]
    audio = np.clip(excerpt * 0.97, -1.0, 1.0)
    audio = np.column_stack((audio, audio)).astype(np.float32)
    video_duration = min(len(audio) / analysis.sample_rate, excerpt_seconds)
    if video_duration <= 0:
        raise RuntimeError("В треке не удалось найти подходящий фрагмент.")
    reference = float(np.sqrt(np.mean(np.square(excerpt, dtype=np.float64))))
    beats = np.asarray([beat for beat in analysis.beat_times if start <= beat < end])

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with TemporaryDirectory(prefix="ai_music_animator_") as temporary_directory:
            temporary = Path(temporary_directory)
            input_audio = temporary / "track.wav"
            rendered_video = temporary / "visual.mp4"
            final_temporary = temporary / "final.mp4"
            import soundfile as sf

            sf.write(input_audio, audio, analysis.sample_rate, subtype="PCM_16")
            frame_count = math.ceil(video_duration * FPS)
            with rendered_video.open("wb") as video_output:
                process = Popen(
                    [
                        str(ffmpeg),
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-y",
                        "-f",
                        "rawvideo",
                        "-pix_fmt",
                        "rgb24",
                        "-s:v",
                        f"{WIDTH}x{HEIGHT}",
                        "-r",
                        str(FPS),
                        "-i",
                        "pipe:0",
                        "-an",
                        "-vf",
                        f"scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:flags=lanczos",
                        "-c:v",
                        "libx264",
                        "-preset",
                        "ultrafast",
                        "-crf",
                        "21",
                        "-pix_fmt",
                        "yuv420p",
                        "-threads",
                        "2",
                        "-f",
                        "mp4",
                        "-movflags",
                        "+faststart",
                        str(rendered_video),
                    ],
                    stdin=PIPE,
                    stderr=PIPE,
                )
                for frame_index in range(frame_count):
                    position = min(video_duration, frame_index / FPS)
                    if position >= video_duration:
                        break
                    source_position = start + position
                    strength = _beat_strength(analysis, source_position, reference)
                    beat_index = int(np.searchsorted(beats, source_position, side="right")) - 1
                    if beat_index >= 0:
                        strength = max(strength, math.exp(-(source_position - beats[beat_index]) * 12))
                    frame = render_frame(
                        position,
                        strength,
                        analysis.tempo_bpm,
                        story,
                        style=style,
                        duration=video_duration,
                        lyrics=lyrics,
                    )
                    try:
                        process.stdin.write(frame.tobytes())
                    except (BrokenPipeError, OSError) as error:
                        stderr = process.stderr.read()
                        return_code = process.wait()
                        details = stderr.decode("utf-8", errors="replace").strip()
                        if not details:
                            details = f"процесс завершился с кодом {return_code}; {error}"
                        raise RuntimeError(
                            f"FFmpeg остановился во время создания видео: "
                            f"{details[-700:]}"
                        ) from error
                    if on_progress and (frame_index % 20 == 19 or frame_index + 1 == frame_count):
                        on_progress(round((frame_index + 1) / frame_count * 95))
                process.stdin.close()
                stderr = process.stderr.read()
                return_code = process.wait()
                if return_code:
                    raise CalledProcessError(return_code, "ffmpeg", stderr=stderr)

            run(
                [
                    str(ffmpeg),
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(rendered_video),
                    "-i",
                    str(input_audio),
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-t",
                    f"{video_duration:.5f}",
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    "-af",
                    "afade=t=in:st=0:d=0.25,afade=t=out:st=" + f"{max(0, video_duration - 0.35):.3f}" + ":d=0.35",
                    "-movflags",
                    "+faststart",
                    str(final_temporary),
                ],
                check=True,
                capture_output=True,
            )
            output_path.write_bytes(final_temporary.read_bytes())
    except (OSError, ValueError, CalledProcessError) as error:
        details = getattr(error, "stderr", b"")
        if isinstance(details, bytes):
            details = details.decode("utf-8", errors="replace")
        reason = str(details).strip() or str(error)
        raise RuntimeError(f"Не удалось создать видео. {reason[-900:]}") from error

    return VideoResult(
        output_path, video_duration, start, end,
        title=story[0][0], story_id=story_id, style_name=style.name,
    )
