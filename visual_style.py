"""Compatibility imports; implementations live in :mod:`backend.visual_style`."""

from backend.visual_style import (
    VisualStyle,
    select_visual_style,
    select_visual_variants,
    style_for_prompt,
)

__all__ = ["VisualStyle", "select_visual_style", "select_visual_variants", "style_for_prompt"]
