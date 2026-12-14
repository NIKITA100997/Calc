"""Сопоставление этикеток сборочного комплекта с позициями заказа.

Нужно для статуса печати и упаковки по каждой строке заказа. Ключ сопоставления —
название, маркировка, размер со стороной и цвет этикетки; он же используется проверкой
комплекта перед автопереводом заказа в «Готов».
"""

from __future__ import annotations

import json
import re
from collections import Counter

import label_generator as lg


def packing_key(fields: dict) -> tuple:
    def normalize(value) -> str:
        return " ".join(str(value or "").casefold().split())

    size_and_side = normalize(fields.get("dims_and_side", ""))
    size_and_side = re.sub(r"(?<=\d)\s*(?:x|х|×)\s*(?=\d)", "х", size_and_side)
    size_and_side = re.sub(r"(?<=\d)\s(?=\d)", "", size_and_side)
    return (
        normalize(fields.get("door_title", "")),
        normalize(fields.get("client_marking", "")),
        size_and_side,
        normalize(fields.get("color", "")),
    )


def order_item_fields(item) -> dict | None:
    """Поля этикетки, которые получились бы из позиции заказа; None — позиция не читается."""
    try:
        params = json.loads(item["params_json"])
        if not isinstance(params, dict):
            return None
        return lg.format_label_fields(
            {**params, "width": item["width"], "height": item["height"], "panels": item["panels"]},
            client_marking=item["client_marking"] or "",
            door_description=item["door_description"],
        )
    except (TypeError, ValueError):
        return None


def verify_packing(order_items, labels_fields) -> bool:
    """Комплект совпадает с заказом один в один; только тогда заказ сам уходит в «Готов»."""
    expected = {}
    for item in order_items:
        fields = order_item_fields(item)
        if fields is None:
            return False
        key = packing_key(fields)
        # Одна и та же этикетка должна указывать на одну позицию заказа.
        if key in expected or not all(key[index] for index in (0, 2, 3)):
            return False
        expected[key] = item["quantity"]
    return expected == Counter(packing_key(label) for label in labels_fields)


def resolve_order_item_ids(order_items, labels_fields) -> list:
    """id позиции заказа для каждой этикетки; None — совпадения нет.

    Позиции с одинаковыми названием, размером и цветом получают этикетки по порядку.
    """
    by_key: dict[tuple, list] = {}
    for item in order_items:
        fields = order_item_fields(item)
        if fields is None:
            continue
        key = packing_key(fields)
        if not all(key[index] for index in (0, 2, 3)):
            continue
        by_key.setdefault(key, []).append(item["id"])

    resolved = []
    for label in labels_fields:
        candidates = by_key.get(packing_key(label))
        if not candidates:
            resolved.append(None)
        elif len(candidates) == 1:
            resolved.append(candidates[0])
        else:
            resolved.append(candidates.pop(0))
    return resolved


def item_packing_progress(order_items, linked: dict, legacy_rows: list, user_names: dict) -> dict:
    """Статус по позициям: привязанные этикетки плюс старые комплекты без привязки."""
    result = {item_id: dict(entry) for item_id, entry in (linked or {}).items()}
    if not legacy_rows:
        return result

    resolved = resolve_order_item_ids(order_items, [row["fields"] for row in legacy_rows])
    for row, item_id in zip(legacy_rows, resolved):
        if item_id is None:
            continue
        entry = result.setdefault(item_id, {
            "total_doors": 0,
            "printed_doors": 0,
            "packed_doors": 0,
            "last_printed_at": None,
            "last_printed_by_name": None,
            "last_packed_at": None,
            "last_packed_by_name": None,
        })
        entry["total_doors"] += 1
        if row["printed_count"]:
            entry["printed_doors"] += 1
        if row["packed_at"]:
            entry["packed_doors"] += 1
        printed_at = row["last_printed_at"]
        if printed_at and (entry["last_printed_at"] is None or printed_at > entry["last_printed_at"]):
            entry["last_printed_at"] = printed_at
            entry["last_printed_by_name"] = user_names.get(row["last_printed_by"])
        packed_at = row["packed_at"]
        if packed_at and (entry["last_packed_at"] is None or packed_at > entry["last_packed_at"]):
            entry["last_packed_at"] = packed_at
            entry["last_packed_by_name"] = user_names.get(row["packed_by"])
    return result
