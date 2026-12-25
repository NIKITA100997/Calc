"""
Роуты калькулятора противопожарных (ПП) дверей —
FastAPI-бэкенд для пошагового мастера расчета (Wizard).
Использует калькулятор calculator.py без модификации логики расчёта,
гарантируя 100% совместимость со Streamlit-версией.
"""
import copy
import json
import os
import sys
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database as db
import calculator as calc
import pasport_generator as pg
from spec_generator import generate_door_spec_excel
from backend.auth import get_current_user, get_fire_company_user, get_optional_user

router = APIRouter(prefix="/api/calc/pp", tags=["calculator_pp"])

PP_CLASSES = {
    "dpm_ei60": {
        "door_type": "ei60",
        "label": "ДПМ EI60",
        "desc": "Полнотелая противопожарная дверь, предел огнестойкости EI 60",
        "badge": "EI60",
        "icon": "fire",
    },
    "dpm_eis60": {
        "door_type": "eis60",
        "label": "ДПМ EIS60",
        "desc": "Противопожарная дымогазонепроницаемая дверь, EI 60 + дымозащита",
        "badge": "EIS60",
        "icon": "smoke",
    },
    "dpm_eiws60": {
        "door_type": "eis60",
        "label": "ДПМ EIWS60",
        "desc": "EI 60 + защита от теплового излучения",
        "badge": "EIWS60",
        "icon": "heat",
    },
    "dtm": {
        "door_type": "tech_insulated",
        "label": "ДТМ (утеплённая)",
        "desc": "Техническая металлическая утеплённая дверь, минплита",
        "badge": "ДТМ",
        "icon": "shield",
    },
    "dtm_single": {
        "door_type": "tech_single",
        "label": "ДТМ однолистовая",
        "desc": "Техническая без полости под утеплитель",
        "badge": "1-лист",
        "icon": "file",
    },
    "ltm": {
        "door_type": "tech_insulated",
        "label": "ЛТМ (люк техн.)",
        "desc": "Технический люк (расчёт по нормам ДТМ)",
        "badge": "ЛТМ",
        "icon": "appstore",
    },
    "lpm_ei60": {
        "door_type": "ei60",
        "label": "ЛПМ EI60 (люк)",
        "desc": "Противопожарный люк (расчёт по нормам EI60)",
        "badge": "ЛПМ",
        "icon": "fire",
    },
    "framuga": {
        "door_type": "framuga",
        "label": "Фрамуга",
        "desc": "Отдельная металлическая фрамуга (глухая, со стеклом или с вентрешёткой)",
        "badge": "Фрамуга",
        "icon": "border",
    },
}

PP_VARIANTS = {
    "single": {
        "panels": 1,
        "has_glazing": False,
        "label": "Однопольная глухая",
        "desc": "Стандартное глухое металлическое полотно",
        "for_class": "door",
    },
    "double": {
        "panels": 2,
        "has_glazing": False,
        "label": "Двупольная глухая",
        "desc": "Рабочая и притворная (вторая) глухие створки",
        "for_class": "door",
    },
    "single_glazed": {
        "panels": 1,
        "has_glazing": True,
        "label": "Однопольная с остеклением",
        "desc": "Полотно с противопожарным стеклопакетом",
        "for_class": "door",
    },
    "double_glazed": {
        "panels": 2,
        "has_glazing": True,
        "label": "Двупольная с остеклением",
        "desc": "Двупольная дверь с остеклением рабочей и/или доп. створки",
        "for_class": "door",
    },
    "framuga_deaf": {
        "panels": 1,
        "has_glazing": False,
        "label": "Глухая фрамуга",
        "desc": "Металлическая глухая фрамуга с заполнением минплитой",
        "for_class": "framuga",
    },
    "framuga_glazed": {
        "panels": 1,
        "has_glazing": True,
        "label": "Фрамуга со стеклом",
        "desc": "Фрамуга со стеклопакетом (рамка входит в стоимость)",
        "for_class": "framuga",
    },
    "framuga_vent": {
        "panels": 1,
        "has_glazing": False,
        "label": "Фрамуга с вент. решёткой",
        "desc": "Фрамуга со встроенной вентиляционной решёткой",
        "for_class": "framuga",
    },
}

# Подписи рамок для UI мастера — из единого справочника calc.FRAME_LABELS
# (значения совпадают с прежними; новая позиция в calc.FRAMES попадает сюда сама).
_PP_FRAME_LABELS = {k: calc.FRAME_LABELS.get(k, k) for k in calc.FRAMES}

# Подписи остекления для UI мастера: название — из calc.GLAZING_LABELS (единый
# источник), цена — из calc.GLAZING_PP/GLAZING_TECH. Прежние «витринные»
# уточнения (диапазон размеров) сохранены для существующих позиций; новая
# позиция в калькуляторе попадает в список автоматически, без правок здесь.
_PP_GLAZING_LABEL_NOTES = {
    'pp_small_300x400': 'диап. от 150×150',
    'pp_small_600x400': 'диап. от 150×150',
    'tech_small_300x400': 'диап. от 150×150',
    'tech_small_600x400': 'диап. от 150×150',
}


def _pp_glazing_ui_label(key, price):
    if key == 'none':
        return '❌ Без остекления'
    name = calc.GLAZING_LABELS.get(key, key)
    unit = 'шт' if key in calc.GLAZING_FIXED_SIZE else 'м²'
    price_txt = f"{float(price or 0):,.0f}".replace(',', ' ')
    note = _PP_GLAZING_LABEL_NOTES.get(key)
    extra = f", {note}" if note else ""
    return f"{name} ({price_txt} ₽/{unit}{extra})"


_PP_GLAZING_LABELS = {
    k: _pp_glazing_ui_label(k, v)
    for k, v in {**calc.GLAZING_PP, **calc.GLAZING_TECH}.items()
}

BASE_ITEMS = [
    {"key": "usilenie_dovodchik", "label": "Усиление под доводчик (в полотне)"},
    {"key": "uteplitel", "label": "Утеплитель полотна (негорючая минплита)"},
    {"key": "uteplenie_korobki", "label": "Утепление коробки минеральной ватой"},
    {"key": "montaj_ushi", "label": "Монтажные пластины (уши)", "field": "montaj_ushi_size_mm", "field_label": "Размер, мм", "default": 150},
    {"key": "zaglushki_anker", "label": "Заглушки анкерные / анкерные отверстия", "field": "zaglushki_anker_qty", "field_label": "Кол-во, шт", "default": 6},
    {"key": "protivosjem", "label": "Противосъёмные ригели", "field": "protivosjem_diameter_mm", "field_label": "Диаметр, мм", "default": 14},
    {"key": "otvetnaya_planka", "label": "Ответная планка из нержавеющей стали"},
    {"key": "kontur_polotno", "label": "Контур уплотнения полотна", "field": "kontur_polotno_profile", "field_label": "Профиль", "default": "D-12×10"},
    {"key": "kontur_korobka", "label": "Контур уплотнения коробки", "field": "kontur_korobka_profile", "field_label": "Профиль", "default": "D-9×8"},
    {"key": "zaklepki", "label": "Вытяжные заклёпки", "field_painter": "zaklepki_painter_qty", "field_assembler": "zaklepki_assembler_qty"},
]

DEFAULT_PP_PARAMS = {
    "pp_class": "dpm_ei60",
    "pp_variant": "single",
    "door_type": "ei60",
    "panels": 1,
    "width": 900,
    "height": 2100,
    "working_leaf_width": 900,
    "active_leaf_width": 900,
    "opening": "outer",
    "opening_side": "right",
    "metal_thickness": 1.2,
    "box_metal_thickness": 1.2,
    "leaf_metal_thickness": 1.2,
    "metal_surcharge": 0,
    "leaf_depth": 63,
    "minplita_type": "dpm",
    "galvanized_steel": False,
    "extra_hinges": 0,
    # Покрытие (краска)
    "paint_type": "shagren",
    "color_ral": "7035",
    "custom_paint_price": 0,
    "paint_surcharge_pct": 0.0,
    "diff_colors": False,
    "box_ral": "7035",
    "box_area_m2": 0.0,
    "leaf_ral": "7035",
    # Наличники и доборы
    "with_nalichnik": True,
    "has_nizhnik": False,
    "nalichnik_zinc": False,
    "nalichnik_zinc_price": 800,
    "nalichnik_width_zamkovaya": 60,
    "nalichnik_width_verhniy": 60,
    "nalichnik_width_petlevaya": 60,
    "nalichnik_width_nizhniy": 60,
    "dobor_mm": 0,
    "dobor_zinc": False,
    "dobor_nonstand": False,
    # Порог
    "threshold": "standard",
    "stainless_threshold": False,
    # Фурнитура
    "lock": "apex_1900zn",
    "lock_custom_name": "",
    "lock_custom_price": 0,
    "handle": "separate_chrome",
    "handle_custom_name": "",
    "handle_custom_price": 0,
    "cylinder": "kl_kl_40_40",
    "closer": "none",
    "closer_custom_name": "",
    "closer_custom_price": None,
    "closer_on_both": False,
    "closer2": "none",
    "closer2_custom_name": "",
    "closer2_custom_price": None,
    "additional_lock": False,
    "additional_lock_name": "",
    "additional_lock_price": 0,
    "bumper": "none",
    # Остекление
    "glazing_type": "none",
    "glass_width": 300,
    "glass_height": 500,
    "frame": "volume_no_zinc",
    "has_extra_frame": False,
    "extra_frame": "none",
    "glass_anchor": "center",
    "frame_position": "petlevaya",
    # Вторая створка
    "_g2_same": True,
    "glazing2_type": "none",
    "glass2_width": 300,
    "glass2_height": 500,
    "frame2": "volume_no_zinc",
    "has_extra_frame2": False,
    "extra_frame2": "none",
    "glass2_anchor": "center",
    "frame2_position": "petlevaya",
    # Фрамуга
    "framuga_type": "none",
    "framuga_width_mm": 900,
    "framuga_height_mm": 300,
    "framuga_glass_price": 0,
    # Вент. решетки и лючки
    "vent_grilles": 0,
    "vent_grille_type": "standard",
    "vent_width_mm": 300,
    "vent_height_mm": 150,
    "vent_pos_bottom_mm": 150,
    "vent_anchor": "center",
    "leaf_lukes": 0,
    "luke_width_mm": 200,
    "luke_height_mm": 200,
    # База изделия
    "base_items": {item["key"]: True for item in BASE_ITEMS},
    "montaj_ushi_size_mm": 150,
    "zaglushki_anker_qty": 6,
    "protivosjem_diameter_mm": 14,
    "kontur_polotno_profile": "D-12×10",
    "kontur_korobka_profile": "D-9×8",
    "zaklepki_painter_qty": 8,
    "zaklepki_assembler_qty": 2,
    # Дополнительные решения (множественный выбор)
    "extra_solutions": [],
    "extra_solutions_qty": {},
    "custom_extras": [],
    # Экономика
    "use_pricelist_base": True,
    "margin_percent": 15.0,
    "extra_markup_percent": 0.0,
    "price_rounding_step": 50,
}


@router.get("/schema")
def get_pp_schema(user: dict = Depends(get_fire_company_user)):
    """Возвращает справочники и структуру параметров калькулятора ПП дверей."""
    try:
        from backend.routers.door_prices import (
            load_door_price_overrides, DOOR_TYPE_CHOICES, LEAF_TYPE_CHOICES,
            get_item_door_types, get_item_leaf_types, get_effective_dimension_limits,
            get_all_door_prices,
        )
        ovr = load_door_price_overrides()
        dimension_limits = get_effective_dimension_limits()
        price_catalog = get_all_door_prices()
        cats = {c["id"]: c["items"] for c in price_catalog.get("categories", [])}
    except Exception:
        ovr = {}
        DOOR_TYPE_CHOICES = []
        LEAF_TYPE_CHOICES = []
        get_item_door_types = lambda c, k, o: []
        get_item_leaf_types = lambda c, k, o: []
        dimension_limits = {}
        cats = {}

    def _fmt_price_label(name: str, price: float, unit: str = "₽") -> str:
        if price:
            p_str = f"{int(round(price)):,}".replace(",", " ").replace("-", "−")
            u_str = unit or "₽"
            if u_str in ("₽/шт", "₽/изд", "₽/компл"):
                u_str = "₽"
            return f"{name} ({p_str} {u_str})"
        return name

    def _to_opt(it: Dict[str, Any], override_key: Optional[str] = None) -> Dict[str, Any]:
        p = float(it.get("price") or 0)
        u = it.get("unit") or "₽"
        return {
            "key": override_key or it["key"],
            "label": _fmt_price_label(it.get("name") or it["key"], p, u),
            "price": p,
            "unit": u,
            "door_types": it.get("door_types") or [],
            "leaf_types": it.get("leaf_types") or [],
        }

    # Замки и цилиндры из актуального прайса
    lock_items = cats.get("locks", [])
    if lock_items:
        locks_opts = [
            _to_opt(it)
            for it in lock_items
            if not (it["key"].startswith("kl_") or "цилиндр" in (it.get("name") or "").lower())
        ]
        cylinders_opts = [
            _to_opt(it)
            for it in lock_items
            if it["key"].startswith("kl_") or "цилиндр" in (it.get("name") or "").lower()
        ]
    else:
        locks_opts = [
            {
                "key": k,
                "label": v,
                "price": float(calc.LOCKS.get(k, 0) or 0),
                "door_types": get_item_door_types("locks", k, ovr),
                "leaf_types": get_item_leaf_types("locks", k, ovr),
            }
            for k, v in calc.LOCK_LABELS.items()
        ]
        cylinders_opts = [
            {
                "key": k,
                "label": v,
                "price": float(calc.CYLINDERS.get(k, 0) or 0),
                "door_types": get_item_door_types("locks", k, ovr),
                "leaf_types": get_item_leaf_types("locks", k, ovr),
            }
            for k, v in calc.CYLINDER_LABELS.items()
        ]
    locks_opts.append({"key": "own_entry", "label": "✏️ Свой замок (вписать вручную)", "price": 0, "door_types": [], "leaf_types": []})

    # Ручки
    handle_items = cats.get("handles", [])
    if handle_items:
        handles_opts = [_to_opt(it) for it in handle_items]
    else:
        handles_opts = [
            {
                "key": k,
                "label": v,
                "price": float(calc.HANDLES.get(k, 0) or 0),
                "door_types": get_item_door_types("handles", k, ovr),
                "leaf_types": get_item_leaf_types("handles", k, ovr),
            }
            for k, v in calc.HANDLE_LABELS.items()
        ]
    handles_opts.append({"key": "own_entry", "label": "✏️ Своя ручка (вписать вручную)", "price": 0, "door_types": [], "leaf_types": []})

    # Доводчики
    closer_items = cats.get("closers", [])
    closers_opts = [{"key": "none", "label": "❌ Нет доводчика", "price": 0, "door_types": [], "leaf_types": []}]
    if closer_items:
        closers_opts.extend(_to_opt(it) for it in closer_items)
    else:
        closers_opts.extend(
            {
                "key": k,
                "label": v,
                "price": float(calc.CLOSERS.get(k, 0) or 0),
                "door_types": get_item_door_types("closers", k, ovr),
                "leaf_types": get_item_leaf_types("closers", k, ovr),
            }
            for k, v in calc.CLOSER_LABELS.items() if k != "none"
        )
    closers_opts.append({"key": "own_entry", "label": "✏️ Свой доводчик (вписать вручную)", "price": 0, "door_types": [], "leaf_types": []})

    # Остекление ПП и Тех
    glazing_pp_opts = [_to_opt(it) for it in cats.get("glazing_pp", [])] or [
        {"key": k, "label": _PP_GLAZING_LABELS.get(k, f"{k} ({v} ₽)"), "price": float(v or 0), "door_types": [], "leaf_types": []}
        for k, v in calc.GLAZING_PP.items() if k != "none"
    ]
    glazing_tech_opts = [_to_opt(it) for it in cats.get("glazing_tech", [])] or [
        {"key": k, "label": _PP_GLAZING_LABELS.get(k, f"{k} ({v} ₽)"), "price": float(v or 0), "door_types": [], "leaf_types": []}
        for k, v in calc.GLAZING_TECH.items() if k != "none"
    ]

    # Рамки под стекло
    frames_opts = [_to_opt(it) for it in cats.get("frames", [])] or [
        {"key": k, "label": _PP_FRAME_LABELS.get(k, k), "price": float(calc.FRAMES.get(k, 0) or 0), "door_types": [], "leaf_types": []}
        for k in calc.FRAMES.keys() if k != "none"
    ]
    included_frame_price = float(calc.FRAMES.get("volume_no_zinc", 0) or 0)
    for frame in frames_opts:
        frame["included"] = frame.get("key") == "volume_no_zinc"
        frame["surcharge"] = max(0, float(calc.FRAMES.get(frame.get("key"), frame.get("price", 0)) or 0) - included_frame_price)

    # Фрамуги из прайса
    framuga_items = [
        it for it in cats.get("framugi_grilles", [])
        if it["key"] in ("deaf_up_to_06", "deaf_nonstand", "with_glass", "with_vent")
        or "фрамуг" in (it.get("name") or "").lower()
    ]
    framugas_opts = [{"key": "none", "label": "❌ Нет фрамуги", "price": 0, "door_types": [], "leaf_types": []}]
    if framuga_items:
        framugas_opts.extend(_to_opt(it) for it in framuga_items)
    else:
        framugas_opts.extend([
            {"key": "deaf_up_to_06", "label": "Глухая до 0.6м² (7 100 ₽)", "price": 7100, "door_types": [], "leaf_types": []},
            {"key": "deaf_nonstand", "label": "Глухая нестандарт (7 100 ₽/м²)", "price": 7100, "door_types": [], "leaf_types": []},
            {"key": "with_glass", "label": "Со стеклом (7 100 ₽/м² + стекло)", "price": 7100, "door_types": [], "leaf_types": []},
            {"key": "with_vent", "label": "С вент. решёткой (15 500 ₽/м²)", "price": 15500, "door_types": [], "leaf_types": []},
        ])

    # Отбойники и пороги из прайса
    _BUMPER_KEY_MAP = {
        "bumper_1side": "1side_h300",
        "bumper_2side": "2side_h300",
        "bumper_2leaf": "2leaf_h300",
        "bumper_2leaf_2side": "2leaf_2side_h300",
        "bumper_glass_border": "glass_border_stainless",
    }
    bt_items = cats.get("bumpers_thresholds", [])
    bumpers_opts = [{"key": "none", "label": "❌ Без отбойников", "price": 0, "door_types": [], "leaf_types": []}]
    bumper_items = [
        it for it in bt_items
        if it["key"].startswith("bumper_") or "отбойник" in (it.get("name") or "").lower() or "обрамление" in (it.get("name") or "").lower()
    ]
    if bumper_items:
        for it in bumper_items:
            bumpers_opts.append(_to_opt(it, override_key=_BUMPER_KEY_MAP.get(it["key"], it["key"])))
    else:
        bumpers_opts.extend([
            {"key": "1side_h300", "label": "С одной стороны Н-300 мм", "price": 1500, "door_types": [], "leaf_types": []},
            {"key": "2side_h300", "label": "С двух сторон Н-300 мм", "price": 3000, "door_types": [], "leaf_types": []},
            {"key": "glass_border_stainless", "label": "Обрамление стеклопакета нерж. (5 000 ₽)", "price": 5000, "door_types": [], "leaf_types": []},
        ])

    # Пороги: базовые бесплатные + платные из прайса
    bt_by_key = {it["key"]: it for it in bt_items}
    base_threshold_keys = ["standard", "low_14mm", "transport_strip", "no_threshold"]
    def _build_thresholds(keys_list):
        res = []
        seen = set()
        for k in keys_list:
            seen.add(k)
            if k in bt_by_key:
                res.append(_to_opt(bt_by_key[k]))
            elif k in calc.THRESHOLD_LABELS:
                p = float(calc.THRESHOLDS.get(k, 0) or 0)
                res.append({
                    "key": k,
                    "label": _fmt_price_label(calc.THRESHOLD_LABELS[k], p),
                    "price": p,
                    "door_types": get_item_door_types("bumpers_thresholds", k, ovr),
                    "leaf_types": get_item_leaf_types("bumpers_thresholds", k, ovr),
                })
        # Добавляем пользовательские пороги из прайса
        for it in bt_items:
            k = it["key"]
            if k in seen:
                continue
            nl = (it.get("name") or "").lower()
            if k.startswith("auto_") or k.startswith("prep_") or ("порог" in nl and "нерж" not in nl):
                # Не путаем 1п/2п если фильтр по польности
                if keys_list is not None:
                    is_1p_list = "auto_1leaf" in keys_list
                    if is_1p_list and ("2-пол" in nl or "2 ств" in nl or "2leaf" in k or "2p" in k or "gate" in k):
                        continue
                    if not is_1p_list and ("1-пол" in nl or "1 ств" in nl or "1leaf" in k or "1p" in k):
                        continue
                res.append(_to_opt(it))
                seen.add(k)
        return res

    thresholds_all = _build_thresholds(list(calc.THRESHOLD_LABELS.keys()))
    thresholds_1p = _build_thresholds(calc.threshold_options_for('dpm_ei60', 1))
    thresholds_2p = _build_thresholds(calc.threshold_options_for('dpm_ei60', 2))

    del_extras = set((ovr.get("deleted") or {}).get("extra_solutions", []))
    extra_solutions_opts = []
    for k, v in calc.EXTRA_SOLUTIONS.items():
        dt = get_item_door_types("extra_solutions", k, ovr)
        lt = get_item_leaf_types("extra_solutions", k, ovr)
        if k in ("extended_box", "stretch_wrap"):
            k1, k2 = f"{k}_1p", f"{k}_2p"
            d1, d2 = k1 in del_extras, k2 in del_extras
            if d1 and d2:
                continue
            if d1 and not d2:
                lt = ["2p"]
            elif d2 and not d1:
                lt = ["1p"]
            if not dt:
                dt = get_item_door_types("extra_solutions", k1, ovr) or get_item_door_types("extra_solutions", k2, ovr)
        extra_solutions_opts.append({
            "key": k,
            "name": v["name"],
            "price_1p": v["price_1p"],
            "price_2p": v["price_2p"],
            "unit": v["unit"],
            "desc": v.get("desc", ""),
            "door_types": dt,
            "leaf_types": lt,
        })

    return {
        "can_calculate": bool(user.get("company_permissions", {}).get("calculator.pp.calculate")),
        "can_edit_orders": bool(user.get("company_permissions", {}).get("orders.edit")),
        "can_export_documents": bool(user.get("company_permissions", {}).get("documents.export")),
        "classes": PP_CLASSES,
        "variants": PP_VARIANTS,
        "door_type_choices": DOOR_TYPE_CHOICES,
        "leaf_type_choices": LEAF_TYPE_CHOICES,
        "paint_types": [{"key": k, "label": v} for k, v in calc.PAINT_TYPE_LABELS.items()],
        "metal_thickness_options": calc.METAL_THICKNESS_OPTIONS,
        "locks": locks_opts,
        "handles": handles_opts,
        "closers": closers_opts,
        "thresholds": thresholds_all,
        "thresholds_1p": thresholds_1p,
        "thresholds_2p": thresholds_2p,
        "cylinders": cylinders_opts,
        "glazing_pp": glazing_pp_opts,
        "glazing_tech": glazing_tech_opts,
        "frames": frames_opts,
        "framugas": framugas_opts,
        # Варианты стекла фрамуги по семейству (ставки ₽/м² из прайс-листа) —
        # см. calculator.FRAMUGA_GLASS_PP_TYPES / FRAMUGA_GLASS_TECH_TYPES.
        "framuga_glass_options": {
            "pp": [{"key": k, "label": lbl, "price": p} for k, lbl, p in calc.FRAMUGA_GLASS_PP_TYPES],
            "tech": [{"key": k, "label": lbl, "price": p} for k, lbl, p in calc.FRAMUGA_GLASS_TECH_TYPES],
        },
        "bumpers": bumpers_opts,
        "extra_solutions": extra_solutions_opts,
        "anchors": [
            {"key": "center", "label": "По центру"},
            {"key": "top", "label": "Вверху"},
            {"key": "bottom", "label": "Внизу"},
            {"key": "lock_side", "label": "Со стороны замка"},
            {"key": "hinge_side", "label": "Со стороны петель"},
        ],
        "frame_positions": [
            {"key": "pritvornaya", "label": "Притворная"},
            {"key": "petlevaya", "label": "Петлевая"},
        ],
        "base_items": BASE_ITEMS,
        "dimension_limits": dimension_limits,
        "default_params": DEFAULT_PP_PARAMS,
    }


class CalculateIn(BaseModel):
    params: Dict[str, Any]


@router.post("/calculate")
def calculate_pp_door(data: CalculateIn):
    """
    Вычисляет полную себестоимость, статьи затрат и рекомендуемую розничную цену.
    Вызывает calculator.calculate_cost без модификации логики.
    """
    params = copy.deepcopy(data.params)

    # Приводим параметры класса/варианта к каноническим типам движка
    cls_key = params.get("pp_class", "dpm_ei60")
    if cls_key in PP_CLASSES:
        params["door_type"] = PP_CLASSES[cls_key]["door_type"]

    var_key = params.get("pp_variant", "single")
    if var_key in PP_VARIANTS:
        params["panels"] = PP_VARIANTS[var_key]["panels"]
        if not PP_VARIANTS[var_key]["has_glazing"]:
            params["glazing_type"] = "none"
            params["glazing2_type"] = "none"
            params["glass_width"] = 0
            params["glass_height"] = 0
            params["glass2_width"] = 0
            params["glass2_height"] = 0

    if cls_key == "framuga":
        params["panels"] = 1
        params["lock"] = "none"
        params["handle"] = "none"
        params["closer"] = "none"
        params["cylinder"] = "none"
        params["threshold"] = "none"
        params["hinges_count"] = 0
        params["protivosjem_qty"] = 0
        params["edge_bolt_qty"] = 0
        # Для фрамуги нет отдельной толщины короба, доборов и нержавеющего порога
        params["box_metal_thickness"] = params.get("leaf_metal_thickness", 1.2)
        params["dobor_mm"] = 0
        params["stainless_threshold"] = False
        # Исключаем из базы наряда 7 элементов, которых физически нет во фрамуге
        base_items = dict(params.get("base_items") or {})
        for ex_k in [
            "usilenie_dovodchik", "uteplenie_korobki", "zaglushki_anker",
            "otvetnaya_planka", "kontur_korobka", "protivosjem", "zaklepki"
        ]:
            base_items[ex_k] = False
        params["base_items"] = base_items

        if var_key == "framuga_glazed":
            params["framuga_type"] = "with_glass"
        elif var_key == "framuga_vent":
            params["framuga_type"] = "with_vent"
        else:
            params["framuga_type"] = "deaf_up_to_06"

    # Нормализуем margin_percent (если 15% пришло как 15, переводим в 0.15)
    margin = params.get("margin_percent", 15)
    if margin is not None and margin > 1.0:
        params["margin_percent"] = margin / 100.0

    # Нормализуем extra_markup_percent (если 5% пришло как 5, переводим в 0.05)
    extra_markup = params.get("extra_markup_percent", 0)
    if extra_markup is not None and extra_markup > 1.0:
        params["extra_markup_percent"] = extra_markup / 100.0

    try:
        result = calc.calculate_cost(params)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Ошибка расчёта себестоимости: {str(e)}")

    articles = result.get("articles", {})

    # Сводные расходы по статьям затрат (себестоимость)
    metal_cost = articles.get("Металл", {}).get("sum", 0)
    insulation_cost = articles.get("Минплита", {}).get("sum", 0)
    hardware_cost = articles.get("Фурнитура", {}).get("sum", 0)
    painting_cost = sum(v.get("sum", 0) for k, v in articles.items() if "Краска" in k or "покрытие" in k)
    labor_cost = articles.get("Трудозатраты", {}).get("sum", 0)
    consumables_cost = articles.get("Расходники (база)", {}).get("sum", 0)
    overhead_cost = result.get("overhead_applied", 0)
    # Прибыль = цена клиенту (с наценками/скидками по конструкции и стеклопакету) − себестоимость.
    profit = round(result.get("selling_price", 0) - result.get("total_cost", 0))

    result["metal_cost"] = metal_cost
    result["insulation_cost"] = insulation_cost
    result["hardware_cost"] = hardware_cost
    result["painting_cost"] = painting_cost
    result["labor_cost"] = labor_cost
    result["consumables_cost"] = consumables_cost
    result["overhead_cost"] = overhead_cost
    result["profit"] = profit

    # Список всех статей затрат для таблицы расходов
    articles_list = []
    tot = result.get("total_cost", 0)
    for name, data_item in articles.items():
        s = data_item.get("sum", 0)
        u = data_item.get("unit", "")
        if s > 0 or u:
            pct = round(s / tot * 100, 1) if tot > 0 else 0.0
            articles_list.append({
                "key": name,
                "name": name,
                "sum": s,
                "pct": f"{pct}%",
                "unit": u,
            })
    result["articles_list"] = articles_list

    import pasport_generator as pg
    designation = pg.get_door_designation(params, include_dims=True)
    designation_base = pg.get_door_designation(params, include_dims=False)
    result["designation"] = designation
    result["designation_base"] = designation_base

    return {
        "success": True,
        "params": params,
        "result": result,
        "designation": designation,
        "designation_base": designation_base,
    }


@router.post("/export-excel")
def export_pp_excel(data: CalculateIn):
    """Генерирует Excel-файл спецификации двери (как в Streamlit app.py:3031-3040)."""
    params = copy.deepcopy(data.params)
    cls_key = params.get("pp_class", "dpm_ei60")
    if cls_key in PP_CLASSES:
        params["door_type"] = PP_CLASSES[cls_key]["door_type"]
    var_key = params.get("pp_variant", "single")
    if var_key in PP_VARIANTS:
        params["panels"] = PP_VARIANTS[var_key]["panels"]
        if not PP_VARIANTS[var_key]["has_glazing"]:
            params["glazing_type"] = "none"
            params["glazing2_type"] = "none"
            params["glass_width"] = 0
            params["glass_height"] = 0
            params["glass2_width"] = 0
            params["glass2_height"] = 0

    if cls_key == "framuga":
        params["panels"] = 1
        params["lock"] = "none"
        params["handle"] = "none"
        params["closer"] = "none"
        params["cylinder"] = "none"
        params["threshold"] = "none"
        params["hinges_count"] = 0
        params["protivosjem_qty"] = 0
        params["edge_bolt_qty"] = 0
        params["box_metal_thickness"] = params.get("leaf_metal_thickness", 1.2)
        params["dobor_mm"] = 0
        params["stainless_threshold"] = False
        base_items = dict(params.get("base_items") or {})
        for ex_k in [
            "usilenie_dovodchik", "uteplenie_korobki", "zaglushki_anker",
            "otvetnaya_planka", "kontur_korobka", "protivosjem", "zaklepki"
        ]:
            base_items[ex_k] = False
        params["base_items"] = base_items

        if var_key == "framuga_glazed":
            params["framuga_type"] = "with_glass"
        elif var_key == "framuga_vent":
            params["framuga_type"] = "with_vent"
        else:
            params["framuga_type"] = "deaf_up_to_06"

    margin = params.get("margin_percent", 15)
    if margin is not None and margin > 1.0:
        params["margin_percent"] = margin / 100.0
    extra_markup = params.get("extra_markup_percent", 0)
    if extra_markup is not None and extra_markup > 1.0:
        params["extra_markup_percent"] = extra_markup / 100.0

    result = calc.calculate_cost(params)
    size_label = f"{params.get('height', 0)}×{params.get('width', 0)} мм"
    # Вид двери в спецификации: техническая — не «Противопожарная» (решение
    # пользователя 2026-12-15).
    if pg.is_technical_product(params):
        kind_label = "Техническая"
    elif str(params.get("door_type", "")).lower() == "framuga":
        kind_label = "Фрамуга"
    else:
        kind_label = "Противопожарная"
    excel_buf = generate_door_spec_excel(params, result, kind_label, size_label=size_label)
    excel_bytes = excel_buf.getvalue()

    filename = f"dver_pp_{params.get('width', 0)}x{params.get('height', 0)}.xlsx"
    return Response(
        content=excel_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


class SaveCalculationIn(BaseModel):
    params: Dict[str, Any]
    notes: Optional[str] = ""


@router.post("/save")
def save_pp_calculation(data: SaveCalculationIn, user: Optional[dict] = Depends(get_optional_user)):
    """Сохраняет расчет в общую таблицу calculations (та же, что в Streamlit)."""
    params = copy.deepcopy(data.params)
    res = calc.calculate_cost(params)

    user_id = user["id"] if user else 1

    calc_id = db.save_calculation(user_id, {
        "door_type": params.get("door_type", "ei60"),
        "door_subtype": params.get("pp_class", "dpm_ei60"),
        "width": params.get("width", 900),
        "height": params.get("height", 2100),
        "panels": params.get("panels", 1),
        "opening_type": params.get("opening", "outer"),
        "opening_side": params.get("opening_side", "right"),
        "metal_thickness": params.get("metal_thickness", 1.2),
        "metal_sheets": res.get("metal_sheets", 0),
        "metal_weight": res.get("metal_weight", 0),
        "metal_cost": res.get("metal_cost", 0),
        "insulation_type": params.get("minplita_type", "dpm"),
        "insulation_cost": res.get("insulation_cost", 0),
        "hardware_cost": res.get("hardware_cost", 0),
        "painting_cost": res.get("painting_cost", 0),
        "labor_cost": res.get("labor_cost", 0),
        "overhead_cost": res.get("overhead_cost", 0),
        "total_cost": res.get("total_cost", 0),
        "margin_percent": params.get("margin_percent", 30),
        "selling_price": res.get("selling_price", 0),
        "profit": res.get("profit", 0),
        "notes": data.notes or "",
        "params_json": json.dumps(params, ensure_ascii=False),
    })

    return {"ok": True, "calculation_id": calc_id, "selling_price": res.get("selling_price", 0)}

