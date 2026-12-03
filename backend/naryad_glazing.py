"""Validation helpers for glazing positions requested at work-order time."""

from typing import Any, Dict


def has_glazing(params: Dict[str, Any]) -> bool:
    return any(params.get(key) not in (None, "", "none") for key in ("glazing_type", "glazing2_type"))


def validate_glazing_position(params: Dict[str, Any]) -> None:
    panes = (
        ("glazing_type", "glass_position_mode", "glass_pos_bottom_mm", "основного стекла"),
        ("glazing2_type", "glass2_position_mode", "glass2_pos_bottom_mm", "стекла второй створки"),
    )
    for glazing_key, mode_key, mm_key, label in panes:
        if params.get(glazing_key) in (None, "", "none"):
            continue
        mode = params.get(mode_key)
        if mode == "standard":
            continue
        if mode != "custom":
            raise ValueError(f"Выберите положение {label}: стандарт или расстояние от пола.")
        value = params.get(mm_key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 2500:
            raise ValueError(f"Укажите расстояние от пола для {label} от 0 до 2500 мм.")
