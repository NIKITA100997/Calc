"""
Модуль сводного расчета потребности в материалах и комплектующих (Снабжение / Производство).
Агрегирует металлопрокат, фурнитуру, остекление, уплотнители, минплиту и порошковую краску
по выбранному списку заказов и формирует структурированную заявку для снабжения в формате XLSX.
"""
import os
import json
import copy
from datetime import datetime
from typing import List, Dict, Any, Optional

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

import database as db
import calculator as calc
import pasport_generator as pg

try:
    # Единый источник значений (наряд / карточка заказа / ведомость)
    from backend.services import naryad_values
except Exception:  # прямой запуск модуля без пакета backend
    naryad_values = None


def _naryad_values(params):
    """Значения позиции из единого источника; при ошибке — пусто (ведомость строится)."""
    if naryad_values is None:
        return {}
    try:
        return naryad_values.build_naryad_values(params)
    except Exception:
        return {}

def _is_framuga(params):
    """Фрамуга как отдельное изделие — фурнитуры и петель у неё нет."""
    if not params:
        return False
    if str(params.get("door_type") or "").lower() == "framuga":
        return True
    if str(params.get("pp_class") or "").lower() == "framuga":
        return True
    return str(params.get("pp_variant") or "").lower().startswith("framuga_")


# Справочник наименований замков
LOCK_NAMES = {
    "standart": "Замок противопожарный базовый под ручку на планке",
    "avers": "Замок врезной противопожарный Avers",
    "crit": "Замок врезной противопожарный Crit (усиленный)",
    "nemef": "Замок противопожарный Nemef (Германия)",
    "iseo": "Замок противопожарный Iseo (Италия)",
    "second_lock": "Второй замок на створку (сувальдный)",
}

# Справочник ручек
HANDLE_NAMES = {
    "black_planka": "Ручка на планке чёрная (базовая с огнестойким сердечником)",
    "stainless_planka": "Ручка на планке нержавеющая сталь",
    "stainless_split": "Ручка раздельная на розетке (нержавеющая)",
    "antipanic_in": "Система «Антипаника» врезная со штангой",
    "antipanic_nakl": "Система «Антипаника» накладная со штангой",
    "skoba": "Ручка-скоба офисная стальная",
}

# Справочник доводчиков
CLOSER_NAMES = {
    "prep": "Пластина усиления в полотне под доводчик",
    "apecs": "Доводчик дверной Apecs DC-20.4",
    "nora_m": "Доводчик дверной Нора-М гидравлический",
    "dorma": "Доводчик дверной Dorma TS-68",
    "geze": "Доводчик дверной Geze TS-2000",
}

# Справочник рамок остекления
FRAME_NAMES = {
    "simple_no_zinc": "Плоская рамка без цинка",
    "simple_zinc": "Плоская рамка оцинкованная",
    "volume_no_zinc": "Объёмная рамка без цинка",
    "volume_zinc": "Объёмная рамка оцинкованная",
    "round_no_zinc": "Круглая рамка без цинка",
    "round_zinc": "Круглая рамка оцинкованная",
    "stainless": "Рамка из нержавеющей стали",
}


def aggregate_materials_for_orders(order_ids: List[int]) -> Dict[str, Any]:
    """
    Рассчитывает суммарную потребность в материалах для переданных ID заказов.
    """
    if not order_ids:
        return {}

    orders_info = []
    total_doors = 0

    # Словари агрегации
    # metal: { '1.2_xk': { 'thickness': 1.2, 'type': 'х/к 08пс', 'sheets': {2.2: 12.5, 2.5: 8.0}, 'total_kg': 540.0 } }
    metal_agg: Dict[str, Dict[str, Any]] = {}
    
    # hardware: { 'lock_standart': { 'category': 'Замки', 'name': '...', 'qty': 10, 'unit': 'шт' } }
    hardware_agg: Dict[str, Dict[str, Any]] = {}
    
    # seals: { 'thermo': meters, 'rubber': meters }
    seals_agg: Dict[str, Dict[str, Any]] = {
        "thermo": {"name": "Лента терморасширяющаяся противопожарная (10х2 мм / 15х2 мм)", "meters": 0.0, "unit": "п.м."},
        "rubber_d": {"name": "Уплотнитель резиновый трубчатый D-профиль (контур коробки)", "meters": 0.0, "unit": "п.м."},
        "rubber_d_leaf": {"name": "Уплотнитель резиновый D-профиль (второй контур притвора)", "meters": 0.0, "unit": "п.м."},
    }
    
    # insulation: { 'dpm': { 'kg': 0, 'm3': 0 }, 'dtm': { 'kg': 0, 'm3': 0 } }
    insulation_agg: Dict[str, Dict[str, Any]] = {
        "dpm": {"name": "Плита минераловатная базальтовая ДПМ (110-130 кг/м³)", "kg": 0.0, "m3": 0.0},
        "dtm": {"name": "Плита минераловатная ДТМ (125 кг/м³)", "kg": 0.0, "m3": 0.0},
        "glue": {"name": "Клей полиуретановый для минплиты", "kg": 0.0, "unit": "кг"},
    }
    
    # paint: { 'RAL 7035_шагрень': { 'ral': '7035', 'surface': 'шагрень', 'area_m2': 0, 'paint_kg': 0 } }
    paint_agg: Dict[str, Dict[str, Any]] = {}
    
    # glazing: list of { 'w': 300, 'h': 600, 'formula': 'EIW60', 'frame': '...', 'qty': 2 }
    glazing_list: List[Dict[str, Any]] = []

    # Детальные строки позиций для вкладки 2
    detailed_items: List[Dict[str, Any]] = []

    for oid in order_ids:
        order = db.get_order(oid)
        if not order:
            continue

        items = db.get_order_items(oid)
        order_doors_count = sum(it.get("quantity") or 1 for it in items)
        total_doors += order_doors_count

        orders_info.append({
            "id": order["id"],
            "title": order["title"],
            "client_name": order.get("client_name") or "Не указан",
            "invoice_num": order.get("invoice_num") or "—",
            "contract_num": order.get("contract_num") or "—",
            "launch_date": order.get("launch_date") or "—",
            "ready_date": order.get("ready_date") or "—",
            "doors_count": order_doors_count,
        })

        for it in items:
            qty = int(it.get("quantity") or 1)
            raw_params = it.get("params_json")
            if isinstance(raw_params, str):
                try:
                    params = json.loads(raw_params)
                except Exception:
                    params = {}
            elif isinstance(raw_params, dict):
                params = raw_params
            else:
                params = it.get("params") or {}

            # Базовые габариты двери
            width = float(params.get("width") or it.get("width") or 900)
            height = float(params.get("height") or it.get("height") or 2100)
            panels = int(params.get("panels") or it.get("panels") or 1)

            # Расчёт калькулятора себестоимости и спецификации
            try:
                calc_res = calc.calculate_cost(copy.deepcopy(params))
            except Exception:
                calc_res = {}

            door_desc = it.get("door_description") or pg.get_door_designation(params, include_dims=True)

            # -------------------------------------------------------------
            # 1. МЕТАЛЛОПРОКАТ
            # -------------------------------------------------------------
            box_t = float(params.get("box_metal_thickness") or params.get("metal_thickness") or 1.2)
            leaf_t = float(params.get("leaf_metal_thickness") or params.get("metal_thickness") or 1.2)
            is_galv = bool(params.get("galvanized_steel", False))
            mat_type_label = "Оцинкованная сталь" if is_galv else "Сталь х/к 08пс"

            item_metal_kg = float(calc_res.get("metal_kg", 0)) * qty
            # Раскладка листов из калькулятора
            with_nalichnik = params.get("with_nalichnik", True)
            leaf_depth = params.get("leaf_depth") or 63
            # Ширина рабочей створки — как в калькуляторе и наряде (working_leaf_width,
            # решение пользователя 2026-12-15); active_leaf_width — запасной вариант.
            active_leaf_w = params.get("active_leaf_width") or 900
            working_leaf_w = params.get("working_leaf_width") or None
            door_type = params.get("door_type", "ei60")
            is_framuga = _is_framuga(params)

            metal_spec = None
            # Люк (ЛПМ EI60 / ЛТМ) — листы по таблице люков, а не по дверной ПП-60.
            if calc.is_luke_product(params):
                _luke_sheets = calc.get_luke_metal_sheets(width, height)
                if _luke_sheets is not None:
                    metal_spec = {2.2: _luke_sheets}
            if metal_spec is None and door_type in ("ei60", "eis60"):
                if working_leaf_w:
                    metal_spec = calc.get_pp60_metal_spec(panels, width, height, with_nalichnik, leaf_depth, working_leaf_w)
                if metal_spec is None:
                    metal_spec = calc.get_pp60_metal_spec(panels, width, height, with_nalichnik, leaf_depth, active_leaf_w)

            # Ключ группировки по металлу
            metal_key = f"{leaf_t}_{'galv' if is_galv else 'xk'}"
            if metal_key not in metal_agg:
                metal_agg[metal_key] = {
                    "thickness": leaf_t,
                    "type": mat_type_label,
                    "sheets": {},
                    "total_kg": 0.0,
                }
            metal_agg[metal_key]["total_kg"] += item_metal_kg

            if metal_spec:
                for length_m, count in metal_spec.items():
                    lm_float = float(length_m)
                    metal_agg[metal_key]["sheets"].setdefault(lm_float, 0.0)
                    metal_agg[metal_key]["sheets"][lm_float] += count * qty
            else:
                # Если спецификации нет, базовый расчёт листов 2.2м
                est_sheets = calc.get_metal_sheets(panels, width, height) * qty
                metal_agg[metal_key]["sheets"].setdefault(2.2, 0.0)
                metal_agg[metal_key]["sheets"][2.2] += est_sheets

            # -------------------------------------------------------------
            # 2. ФУРНИТУРА
            # -------------------------------------------------------------
            # Значения позиции — из единого источника (тот же расчёт, что и в
            # бумажном наряде и в карточке заказа): названия фурнитуры из
            # справочников калькулятора, петли по формуле.
            _vals = _naryad_values(params)
            _hw = _vals.get("hardware") or {}

            lock_name = handle_name = "—"
            closer_code = None
            if not is_framuga:
                # Замок
                lock_code = params.get("lock") or "doorlock_pp"
                lock_name = _hw.get("lock") or f"Замок {lock_code}"
                hardware_agg.setdefault(f"lock_{lock_code}", {
                    "category": "Замки",
                    "name": lock_name,
                    "code": lock_code,
                    "qty": 0,
                    "unit": "шт.",
                })
                hardware_agg[f"lock_{lock_code}"]["qty"] += qty

                if params.get("second_lock"):
                    hardware_agg.setdefault("lock_second", {
                        "category": "Замки",
                        "name": LOCK_NAMES["second_lock"],
                        "code": "second_lock",
                        "qty": 0,
                        "unit": "шт.",
                    })
                    hardware_agg["lock_second"]["qty"] += qty

                # Ручка
                handle_code = params.get("handle") or "doorlock_black"
                handle_name = _hw.get("handle") or f"Ручка {handle_code}"
                hardware_agg.setdefault(f"handle_{handle_code}", {
                    "category": "Ручки и антипаника",
                    "name": handle_name,
                    "code": handle_code,
                    "qty": 0,
                    "unit": "компл.",
                })
                hardware_agg[f"handle_{handle_code}"]["qty"] += qty

                # Доводчик
                closer_code = params.get("closer")
                if closer_code and closer_code != "none":
                    closer_name = _hw.get("closer") or CLOSER_NAMES.get(closer_code, f"Доводчик {closer_code}")
                    hardware_agg.setdefault(f"closer_{closer_code}", {
                        "category": "Доводчики",
                        "name": closer_name,
                        "code": closer_code,
                        "qty": 0,
                        "unit": "шт.",
                    })
                    hardware_agg[f"closer_{closer_code}"]["qty"] += qty

                # Цилиндровый механизм (личинка)
                cyl_type = params.get("cylinder") or "kl_kl_40_40"
                cyl_name = _hw.get("cylinder") or ("Цилиндр ключ-вертушка 35х35 латунь" if cyl_type == "key_turn" else "Цилиндр ключ-ключ 35х35 латунь")
                hardware_agg.setdefault(f"cyl_{cyl_type}", {
                    "category": "Цилиндры и личинки",
                    "name": cyl_name,
                    "code": cyl_type,
                    "qty": 0,
                    "unit": "шт.",
                })
                hardware_agg[f"cyl_{cyl_type}"]["qty"] += qty

                # Петли — как в наряде: 1-створка по формуле калькулятора,
                # 2-створка — 3 + 3 (рабочая и дополнительная створка).
                hinges_per_door = 6 if panels == 2 else calc.get_hinges_1p_count(width, height)
                hardware_agg.setdefault("hinge_ball", {
                    "category": "Петли",
                    "name": "Петля каплевидная приварная с упорным подшипником 140 мм",
                    "code": "hinge_140",
                    "qty": 0,
                    "unit": "шт.",
                })
                hardware_agg["hinge_ball"]["qty"] += hinges_per_door * qty


            # Заклёпки — как в наряде: у маляра и у сборщика, на каждую дверь
            _rivets = _vals.get("rivets") or {}
            for _rkey, _rname in (("painter", "Заклёпка вытяжная (маляр)"),
                                 ("assembler", "Заклёпка вытяжная (сборщик)")):
                _rqty = int(_rivets.get(_rkey) or 0)
                if _rqty:
                    hardware_agg.setdefault(f"zaklepki_{_rkey}", {
                        "category": "Заклёпки",
                        "name": _rname,
                        "code": f"zaklepki_{_rkey}",
                        "qty": 0,
                        "unit": "шт.",
                    })
                    hardware_agg[f"zaklepki_{_rkey}"]["qty"] += _rqty * qty

            # Упаковка — как в наряде (строка 63): стандарт / негабарит / стретч-плёнка
            _pack = _vals.get("packaging") or "стандарт"
            hardware_agg.setdefault(f"packaging_{_pack}", {
                "category": "Упаковка",
                "name": f"Упаковка: {_pack}",
                "code": _pack,
                "qty": 0,
                "unit": "дв.",
            })
            hardware_agg[f"packaging_{_pack}"]["qty"] += qty

            # Шпингалеты торцевые (для двупольных дверей)
            if panels == 2 and not is_framuga:
                hardware_agg.setdefault("shpingalet_passive", {
                    "category": "Фурнитура 2-польных дверей",
                    "name": "Шпингалет торцевой врезной для пассивной створки (верх+низ)",
                    "code": "shpingalet",
                    "qty": 0,
                    "unit": "компл. (2 шт.)",
                })
                hardware_agg["shpingalet_passive"]["qty"] += qty

            # -------------------------------------------------------------
            # 3. УПЛОТНИТЕЛИ И ПОГОНАЖ
            # -------------------------------------------------------------
            # Периметр коробки (в метрах) с нахлестом +5%
            door_perimeter_m = (2 * (width + height) / 1000.0) * 1.05
            seals_agg["thermo"]["meters"] += door_perimeter_m * qty
            seals_agg["rubber_d"]["meters"] += door_perimeter_m * qty

            # Второй контур уплотнения
            if params.get("second_rubber_contour") or params.get("seals_count") == 2:
                seals_agg["rubber_d_leaf"]["meters"] += door_perimeter_m * qty

            # -------------------------------------------------------------
            # 4. ТЕПЛОИЗОЛЯЦИЯ / МИНПЛИТА
            # -------------------------------------------------------------
            minplita_kg = float(calc_res.get("minplita_kg", 0)) * qty
            # Объём минплиты — из расчёта калькулятора (0,06 × В × Ш), чтобы
            # ведомость не расходилась с себестоимостью. Старая формула — только
            # если калькулятор не вернул объём (расчёт не выполнился).
            _mp_m3 = calc_res.get("minplita_m3")
            if _mp_m3 is None:
                leaf_h = height - 50
                leaf_w = width - 60
                _mp_m3 = (leaf_w / 1000.0) * (leaf_h / 1000.0) * 0.053
            vol_m3 = float(_mp_m3) * qty

            minplita_type = params.get("minplita_type") or ("dtm" if door_type == "tech_insulated" else "dpm")
            if minplita_type == "dtm":
                insulation_agg["dtm"]["kg"] += minplita_kg
                insulation_agg["dtm"]["m3"] += vol_m3
            else:
                insulation_agg["dpm"]["kg"] += minplita_kg
                insulation_agg["dpm"]["m3"] += vol_m3

            # Клей полиуретановый — расход из калькулятора (0,5 кг на створку)
            _glue_kg = calc_res.get("glue_kg")
            if _glue_kg is None:
                _glue_kg = 0.174 * panels
            insulation_agg["glue"]["kg"] += float(_glue_kg) * qty

            # -------------------------------------------------------------
            # 5. ПОРОШКОВАЯ КРАСКА
            # -------------------------------------------------------------
            paint_type = str(params.get("paint_type") or params.get("surface") or "шагрень").strip().lower()
            ral = str(params.get("color_ral") or params.get("ral") or "7035").strip().upper()
            if not ral.startswith("RAL"):
                ral = f"RAL {ral}"

            # Краска — те же зоны и килограммы, что посчитал калькулятор
            # (1 кг/м² по площади проёма, короб и полотно отдельно при разных
            # цветах). Раньше ведомость считала сама: площадь × 2,2 × 0,16 кг/м²
            # и расходилась с себестоимостью в разы.
            zones = calc_res.get("paint_zones") or []
            if zones:
                for z in zones:
                    z_ral = str(z.get("ral") or params.get("color_ral") or params.get("ral") or "7035").strip().upper()
                    if not z_ral.startswith("RAL"):
                        z_ral = f"RAL {z_ral}"
                    paint_key = f"{z_ral}_{paint_type}"
                    if paint_key not in paint_agg:
                        paint_agg[paint_key] = {
                            "ral": z_ral,
                            "surface": paint_type,
                            "area_m2": 0.0,
                            "paint_kg": 0.0,
                        }
                    paint_agg[paint_key]["area_m2"] += float(z.get("area_m2") or 0) * qty
                    paint_agg[paint_key]["paint_kg"] += float(z.get("kg") or 0) * qty
            else:
                # Расчёт не выполнился — прежняя оценка, чтобы ведомость не была пустой
                ral = str(params.get("color_ral") or params.get("ral") or "7035").strip().upper()
                if not ral.startswith("RAL"):
                    ral = f"RAL {ral}"
                paint_area_door = float(calc_res.get("area_m2") or ((width * height) / 1000000.0)) * 2.2 * qty
                paint_key = f"{ral}_{paint_type}"
                if paint_key not in paint_agg:
                    paint_agg[paint_key] = {
                        "ral": ral,
                        "surface": paint_type,
                        "area_m2": 0.0,
                        "paint_kg": 0.0,
                    }
                paint_agg[paint_key]["area_m2"] += paint_area_door
                paint_agg[paint_key]["paint_kg"] += paint_area_door * 0.16

            # -------------------------------------------------------------
            # 6. ОСТЕКЛЕНИЕ
            # -------------------------------------------------------------
            # Габариты — заказные (видимый размер + 30 мм), как считает калькулятор;
            # рамка — из params['frame'] / params['frame2'] (калькулятор читает их же);
            # вторая створка раньше в ведомость не попадала вовсе.
            for _g_type, _g_w, _g_h, _info, _frame_key in (
                (params.get("glazing_type"), params.get("glass_width"), params.get("glass_height"),
                 calc_res.get("glass_order_info"), "frame"),
                (params.get("glazing2_type"), params.get("glass2_width"), params.get("glass2_height"),
                 calc_res.get("glass2_order_info"), "frame2"),
            ):
                if not _g_type or _g_type == "none":
                    continue
                if _info:
                    gw = _info.get("order_w") or _g_w or 300
                    gh = _info.get("order_h") or _g_h or 600
                else:
                    gw = _g_w or 300
                    gh = _g_h or 600
                frame_code = params.get(_frame_key) or "none"
                frame_name = "Без рамки" if frame_code in ("none", "", None) else FRAME_NAMES.get(frame_code, frame_code)
                # Формула и тип стекла — из справочников калькулятора. Раньше при
                # отсутствии glass_formula подставлялось «Огнестойкое СПО» даже для
                # технических дверей с обычным стеклом.
                _g_formula = calc.GLAZING_FORMULAS.get(_g_type, "")
                _g_name = calc.GLAZING_LABELS.get(_g_type, _g_type)
                formula = params.get("glass_formula") or (f"{_g_formula} — {_g_name}" if _g_formula else _g_name)

                glazing_list.append({
                    "order_id": oid,
                    "order_title": order["title"],
                    "door_desc": door_desc,
                    "glass_width": int(gw),
                    "glass_height": int(gh),
                    "formula": formula,
                    "frame": frame_name,
                    "qty": qty,
                })

            detailed_items.append({
                "order_id": oid,
                "order_title": order["title"],
                "door_desc": door_desc,
                "client_marking": it.get("client_marking") or "",
                "width": int(width),
                "height": int(height),
                "panels": panels,
                "quantity": qty,
                "leaf_t": leaf_t,
                "box_t": box_t,
                "lock": "—" if is_framuga else lock_name,
                "handle": "—" if is_framuga else handle_name,
                "closer": (_hw.get("closer") or CLOSER_NAMES.get(closer_code, "—")) if closer_code else "—",
                "hinges": "—" if is_framuga else ((_vals.get("hinges") or {}).get("text") or ""),
                "rivets": f"{(_vals.get('rivets') or {}).get('painter', 0)}/{(_vals.get('rivets') or {}).get('assembler', 0)}",
                "packaging": _pack,
                "minplita": (f"{(_vals.get('minplita') or {}).get('height')} мм / {(_vals.get('minplita') or {}).get('density')} кг/м³"
                             if (_vals.get("minplita") or {}).get("density") else "—"),
                "ral": ral,
                "metal_kg": round(item_metal_kg, 1),
            })

    # Формируем итоговые KPI
    total_metal_kg = sum(m["total_kg"] for m in metal_agg.values())
    total_paint_kg = sum(p["paint_kg"] for p in paint_agg.values())
    total_paint_area = sum(p["area_m2"] for p in paint_agg.values())
    total_minplita_kg = insulation_agg["dpm"]["kg"] + insulation_agg["dtm"]["kg"]
    total_minplita_m3 = insulation_agg["dpm"]["m3"] + insulation_agg["dtm"]["m3"]

    return {
        "kpi": {
            "total_orders": len(orders_info),
            "total_doors": total_doors,
            "total_metal_kg": round(total_metal_kg, 1),
            "total_metal_tons": round(total_metal_kg / 1000.0, 3),
            "total_glass_count": sum(g["qty"] for g in glazing_list),
            "total_paint_kg": round(total_paint_kg, 1),
            "total_paint_area_m2": round(total_paint_area, 1),
            "total_minplita_kg": round(total_minplita_kg, 1),
            "total_minplita_m3": round(total_minplita_m3, 2),
        },
        "orders": orders_info,
        "metal": metal_agg,
        "hardware": list(hardware_agg.values()),
        "seals": seals_agg,
        "insulation": insulation_agg,
        "paint": list(paint_agg.values()),
        "glazing": glazing_list,
        "detailed_items": detailed_items,
    }


def generate_materials_summary_excel(summary_data: Dict[str, Any]) -> str:
    """
    Создаёт оформленный отчёт в формате XLSX для снабженца/закупщика.
    Возвращает абсолютный путь к сгенерированному файлу.
    """
    wb = openpyxl.Workbook()
    # Удаляем дефолтный пустой лист
    wb.remove(wb.active)

    # Цветовая палитра оформления (стандарт ERP / БДК)
    HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")  # Тёмно-синий
    SECTION_FILL = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid") # Светло-голубой
    ZEBRA_FILL = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")   # Светло-серый
    TOTAL_FILL = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")   # Тёплый жёлтый
    
    FONT_TITLE = Font(name="Calibri", size=16, bold=True, color="1F4E78")
    FONT_SUBTITLE = Font(name="Calibri", size=11, italic=True, color="595959")
    FONT_HEADER = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    FONT_SECTION = Font(name="Calibri", size=11, bold=True, color="1F4E78")
    FONT_REGULAR = Font(name="Calibri", size=11)
    FONT_BOLD = Font(name="Calibri", size=11, bold=True)

    BORDER_THIN = Border(
        left=Side(style="thin", color="D9D9D9"),
        right=Side(style="thin", color="D9D9D9"),
        top=Side(style="thin", color="D9D9D9"),
        bottom=Side(style="thin", color="D9D9D9"),
    )
    BORDER_HEADER = Border(
        left=Side(style="thin", color="FFFFFF"),
        right=Side(style="thin", color="FFFFFF"),
        top=Side(style="medium", color="1F4E78"),
        bottom=Side(style="medium", color="1F4E78"),
    )
    BORDER_TOTAL = Border(
        top=Side(style="thin", color="000000"),
        bottom=Side(style="double", color="000000"),
    )

    ALIGN_CENTER = Alignment(horizontal="center", vertical="center")
    ALIGN_LEFT = Alignment(horizontal="left", vertical="center")
    ALIGN_RIGHT = Alignment(horizontal="right", vertical="center")

    kpi = summary_data.get("kpi", {})

    # =========================================================================
    # ЛИСТ 1: СВОДНАЯ ВЕДОМОСТЬ МАТЕРИАЛОВ
    # =========================================================================
    ws1 = wb.create_sheet(title="Сводная ведомость")
    ws1.views.sheetView[0].showGridLines = True

    # Шапка документа
    ws1["A1"] = "СВОДНАЯ ВЕДОМОСТЬ ПОТРЕБНОСТИ В МАТЕРИАЛАХ И КОМПЛЕКТУЮЩИХ"
    ws1["A1"].font = FONT_TITLE
    
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    ws1["A2"] = f"Сформировано: {now_str} | Всего заказов: {kpi.get('total_orders', 0)} | Общее количество дверей: {kpi.get('total_doors', 0)} шт."
    ws1["A2"].font = FONT_SUBTITLE

    row = 4

    # --- 1. МЕТАЛЛОПРОКАТ ---
    ws1.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
    ws1.cell(row=row, column=1, value="1. ЛИСТОВОЙ МЕТАЛЛОПРОКАТ").font = FONT_SECTION
    ws1.cell(row=row, column=1).fill = SECTION_FILL
    row += 1

    headers_metal = ["Марка / Тип стали", "Толщина, мм", "Длина листа, м", "Количество листов, шт.", "Ширина листа, м", "Общий вес, кг"]
    for col_idx, h in enumerate(headers_metal, 1):
        c = ws1.cell(row=row, column=col_idx, value=h)
        c.font = FONT_HEADER
        c.fill = HEADER_FILL
        c.alignment = ALIGN_CENTER
        c.border = BORDER_HEADER
    row += 1

    metal_start_row = row
    for m_key, m_val in summary_data.get("metal", {}).items():
        th = m_val.get("thickness", 1.2)
        m_type = m_val.get("type", "Сталь х/к 08пс")
        sheets = m_val.get("sheets", {})
        total_kg = m_val.get("total_kg", 0)

        for lm, cnt in sorted(sheets.items()):
            ws1.cell(row=row, column=1, value=m_type).alignment = ALIGN_LEFT
            ws1.cell(row=row, column=2, value=th).alignment = ALIGN_CENTER
            ws1.cell(row=row, column=3, value=lm).alignment = ALIGN_CENTER
            c_cnt = ws1.cell(row=row, column=4, value=round(cnt, 2))
            c_cnt.alignment = ALIGN_RIGHT
            c_cnt.number_format = "#,##0.00"
            ws1.cell(row=row, column=5, value=1.25).alignment = ALIGN_CENTER
            
            # Вес по данной длине листа: count * length * 1.25 * (th/1000) * 7850
            part_weight = cnt * lm * 1.25 * (th / 1000.0) * 7850.0
            c_wt = ws1.cell(row=row, column=6, value=round(part_weight, 1))
            c_wt.alignment = ALIGN_RIGHT
            c_wt.number_format = "#,##0.0"

            for c_idx in range(1, 7):
                ws1.cell(row=row, column=c_idx).border = BORDER_THIN
            row += 1

    # Итого по металлу
    ws1.cell(row=row, column=1, value="ИТОГО МЕТАЛЛ:").font = FONT_BOLD
    ws1.cell(row=row, column=1).alignment = ALIGN_LEFT
    ws1.cell(row=row, column=4, value=f"=SUM(D{metal_start_row}:D{row-1})").font = FONT_BOLD
    ws1.cell(row=row, column=4).number_format = "#,##0.00"
    ws1.cell(row=row, column=4).alignment = ALIGN_RIGHT
    ws1.cell(row=row, column=6, value=f"=SUM(F{metal_start_row}:F{row-1})").font = FONT_BOLD
    ws1.cell(row=row, column=6).number_format = "#,##0.0"
    ws1.cell(row=row, column=6).alignment = ALIGN_RIGHT
    for c_idx in range(1, 7):
        ws1.cell(row=row, column=c_idx).fill = TOTAL_FILL
        ws1.cell(row=row, column=c_idx).border = BORDER_TOTAL
    row += 2

    # --- 2. ЗАМКИ, РУЧКИ И ФУРНИТУРА ---
    ws1.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
    ws1.cell(row=row, column=1, value="2. ЗАМКИ, РУЧКИ, ДОВОДЧИКИ И ФУРНИТУРА").font = FONT_SECTION
    ws1.cell(row=row, column=1).fill = SECTION_FILL
    row += 1

    headers_hw = ["Категория фурнитуры", "Наименование комплектующего", "Артикул / Код", "Количество", "Ед. изм."]
    for col_idx, h in enumerate(headers_hw, 1):
        c = ws1.cell(row=row, column=col_idx, value=h)
        c.font = FONT_HEADER
        c.fill = HEADER_FILL
        c.alignment = ALIGN_CENTER
        c.border = BORDER_HEADER
    row += 1

    for idx, hw in enumerate(summary_data.get("hardware", [])):
        ws1.cell(row=row, column=1, value=hw.get("category")).alignment = ALIGN_LEFT
        ws1.cell(row=row, column=2, value=hw.get("name")).alignment = ALIGN_LEFT
        ws1.cell(row=row, column=3, value=hw.get("code")).alignment = ALIGN_CENTER
        c_q = ws1.cell(row=row, column=4, value=hw.get("qty"))
        c_q.alignment = ALIGN_RIGHT
        c_q.number_format = "#,##0"
        ws1.cell(row=row, column=5, value=hw.get("unit")).alignment = ALIGN_CENTER

        fill = ZEBRA_FILL if idx % 2 == 1 else None
        for c_idx in range(1, 6):
            cell = ws1.cell(row=row, column=c_idx)
            cell.border = BORDER_THIN
            if fill:
                cell.fill = fill
        row += 1
    row += 1

    # --- 3. ОСТЕКЛЕНИЕ И ПРОТИВОПОЖАРНЫЕ СТЕКЛОПАКЕТЫ ---
    glazing = summary_data.get("glazing", [])
    if glazing:
        ws1.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
        ws1.cell(row=row, column=1, value="3. ПРОТИВОПОЖАРНОЕ ОСТЕКЛЕНИЕ И РАМКИ").font = FONT_SECTION
        ws1.cell(row=row, column=1).fill = SECTION_FILL
        row += 1

        headers_gl = ["Заказ", "Габариты (Ш х В), мм", "Площадь 1 шт, м²", "Формула / Тип стекла", "Рамка под стекло", "Кол-во, шт."]
        for col_idx, h in enumerate(headers_gl, 1):
            c = ws1.cell(row=row, column=col_idx, value=h)
            c.font = FONT_HEADER
            c.fill = HEADER_FILL
            c.alignment = ALIGN_CENTER
            c.border = BORDER_HEADER
        row += 1

        for g in glazing:
            gw = g.get("glass_width", 300)
            gh = g.get("glass_height", 600)
            g_area = (gw * gh) / 1000000.0

            ws1.cell(row=row, column=1, value=g.get("order_title")).alignment = ALIGN_LEFT
            ws1.cell(row=row, column=2, value=f"{gw} х {gh}").alignment = ALIGN_CENTER
            c_ar = ws1.cell(row=row, column=3, value=round(g_area, 3))
            c_ar.alignment = ALIGN_RIGHT
            c_ar.number_format = "0.000"
            ws1.cell(row=row, column=4, value=g.get("formula")).alignment = ALIGN_LEFT
            ws1.cell(row=row, column=5, value=g.get("frame")).alignment = ALIGN_LEFT
            c_gq = ws1.cell(row=row, column=6, value=g.get("qty"))
            c_gq.alignment = ALIGN_RIGHT
            c_gq.number_format = "#,##0"

            for c_idx in range(1, 7):
                ws1.cell(row=row, column=c_idx).border = BORDER_THIN
            row += 1
        row += 1

    # --- 4. УПЛОТНИТЕЛИ И ТЕПЛОИЗОЛЯЦИЯ ---
    ws1.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
    ws1.cell(row=row, column=1, value="4. УПЛОТНИТЕЛИ, ПОГОНАЖ И ТЕПЛОИЗОЛЯЦИЯ").font = FONT_SECTION
    ws1.cell(row=row, column=1).fill = SECTION_FILL
    row += 1

    headers_mat = ["Материал", "Назначение", "Объём / Количество", "Ед. изм."]
    for col_idx, h in enumerate(headers_mat, 1):
        c = ws1.cell(row=row, column=col_idx, value=h)
        c.font = FONT_HEADER
        c.fill = HEADER_FILL
        c.alignment = ALIGN_CENTER
        c.border = BORDER_HEADER
    row += 1

    seals = summary_data.get("seals", {})
    insul = summary_data.get("insulation", {})

    items_poly = [
        (seals["thermo"]["name"], "Огнестойкая термоизоляция притвора", round(seals["thermo"]["meters"], 1), "п.м."),
        (seals["rubber_d"]["name"], "Шумоизоляция и защита от сквозняков (коробка)", round(seals["rubber_d"]["meters"], 1), "п.м."),
        (seals["rubber_d_leaf"]["name"], "Второй контур притвора полотна", round(seals["rubber_d_leaf"]["meters"], 1), "п.м."),
        (insul["dpm"]["name"], "Заполнение полотна противопожарных дверей", round(insul["dpm"]["m3"], 2), "м³"),
        (f"{insul['dpm']['name']} (вес)", "Весовая потребность минплиты ДПМ", round(insul["dpm"]["kg"], 1), "кг"),
        (insul["dtm"]["name"], "Заполнение технических/утепленных дверей", round(insul["dtm"]["m3"], 2), "м³"),
        (insul["glue"]["name"], "Склеивание полотен и минплиты", round(insul["glue"]["kg"], 1), "кг"),
    ]

    for p_name, p_desc, p_val, p_unit in items_poly:
        if p_val <= 0:
            continue
        ws1.cell(row=row, column=1, value=p_name).alignment = ALIGN_LEFT
        ws1.cell(row=row, column=2, value=p_desc).alignment = ALIGN_LEFT
        c_v = ws1.cell(row=row, column=3, value=p_val)
        c_v.alignment = ALIGN_RIGHT
        c_v.number_format = "#,##0.00" if isinstance(p_val, float) else "#,##0"
        ws1.cell(row=row, column=4, value=p_unit).alignment = ALIGN_CENTER

        for c_idx in range(1, 5):
            ws1.cell(row=row, column=c_idx).border = BORDER_THIN
        row += 1
    row += 1

    # --- 5. ПОРОШКОВАЯ КРАСКА ПО RAL ---
    paint_list = summary_data.get("paint", [])
    if paint_list:
        ws1.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
        ws1.cell(row=row, column=1, value="5. ПОРОШКОВАЯ КРАСКА").font = FONT_SECTION
        ws1.cell(row=row, column=1).fill = SECTION_FILL
        row += 1

        headers_paint = ["Цвет по каталогу RAL", "Фактура поверхности", "Площадь окраски, м²", "Расход краски, кг", "Норма расхода"]
        for col_idx, h in enumerate(headers_paint, 1):
            c = ws1.cell(row=row, column=col_idx, value=h)
            c.font = FONT_HEADER
            c.fill = HEADER_FILL
            c.alignment = ALIGN_CENTER
            c.border = BORDER_HEADER
        row += 1

        for p in paint_list:
            ws1.cell(row=row, column=1, value=p.get("ral")).alignment = ALIGN_CENTER
            ws1.cell(row=row, column=2, value=p.get("surface")).alignment = ALIGN_LEFT
            c_pa = ws1.cell(row=row, column=3, value=round(p.get("area_m2", 0), 1))
            c_pa.alignment = ALIGN_RIGHT
            c_pa.number_format = "#,##0.0"
            c_pw = ws1.cell(row=row, column=4, value=round(p.get("paint_kg", 0), 1))
            c_pw.alignment = ALIGN_RIGHT
            c_pw.number_format = "#,##0.0"
            ws1.cell(row=row, column=5, value=f"~{calc.PAINT_KG_PER_M2:g} кг/м²").alignment = ALIGN_CENTER

            for c_idx in range(1, 6):
                ws1.cell(row=row, column=c_idx).border = BORDER_THIN
            row += 1

    # Автоподбор ширины колонок Листа 1
    for col in ws1.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val_str = str(cell.value or "")
            if len(val_str) > max_len and not cell.coordinate in ("A1", "A2"):
                max_len = len(val_str)
        ws1.column_dimensions[col_letter].width = max(max_len + 3, 14)

    # =========================================================================
    # ЛИСТ 2: ДЕТАЛИЗАЦИЯ ПОЗИЦИЙ ПО ЗАКАЗАМ
    # =========================================================================
    ws2 = wb.create_sheet(title="Позиции по заказам")
    ws2.views.sheetView[0].showGridLines = True

    ws2["A1"] = "ДЕТАЛЬНАЯ ВЕДОМОСТЬ ИЗДЕЛИЙ ПО ВЫБРАННЫМ ЗАКАЗАМ"
    ws2["A1"].font = FONT_TITLE

    headers_det = [
        "№ Заказа", "Наименование заказа", "Маркировка", "Обозначение изделия",
        "Габариты (Ш х В), мм", "Створок", "Кол-во", "Металл (полотно/короб)",
        "Замок", "Ручка", "Доводчик", "Цвет RAL", "Вес металла, кг",
        "Петли", "Заклёпки (маляр/сборщик)", "Упаковка", "Минплата (высота/плотность)"
    ]
    det_row = 3
    for col_idx, h in enumerate(headers_det, 1):
        c = ws2.cell(row=det_row, column=col_idx, value=h)
        c.font = FONT_HEADER
        c.fill = HEADER_FILL
        c.alignment = ALIGN_CENTER
        c.border = BORDER_HEADER
    det_row += 1

    for idx, item in enumerate(summary_data.get("detailed_items", [])):
        ws2.cell(row=det_row, column=1, value=item.get("order_id")).alignment = ALIGN_CENTER
        ws2.cell(row=det_row, column=2, value=item.get("order_title")).alignment = ALIGN_LEFT
        ws2.cell(row=det_row, column=3, value=item.get("client_marking")).alignment = ALIGN_LEFT
        ws2.cell(row=det_row, column=4, value=item.get("door_desc")).alignment = ALIGN_LEFT
        ws2.cell(row=det_row, column=5, value=f"{item.get('width')} х {item.get('height')}").alignment = ALIGN_CENTER
        ws2.cell(row=det_row, column=6, value=item.get("panels")).alignment = ALIGN_CENTER
        c_q = ws2.cell(row=det_row, column=7, value=item.get("quantity"))
        c_q.alignment = ALIGN_RIGHT
        c_q.number_format = "#,##0"
        ws2.cell(row=det_row, column=8, value=f"{item.get('leaf_t')} / {item.get('box_t')} мм").alignment = ALIGN_CENTER
        ws2.cell(row=det_row, column=9, value=item.get("lock")).alignment = ALIGN_LEFT
        ws2.cell(row=det_row, column=10, value=item.get("handle")).alignment = ALIGN_LEFT
        ws2.cell(row=det_row, column=11, value=item.get("closer")).alignment = ALIGN_LEFT
        ws2.cell(row=det_row, column=12, value=item.get("ral")).alignment = ALIGN_CENTER
        c_m = ws2.cell(row=det_row, column=13, value=item.get("metal_kg"))
        c_m.alignment = ALIGN_RIGHT
        c_m.number_format = "#,##0.0"
        ws2.cell(row=det_row, column=14, value=item.get("hinges")).alignment = ALIGN_LEFT
        ws2.cell(row=det_row, column=15, value=item.get("rivets")).alignment = ALIGN_CENTER
        ws2.cell(row=det_row, column=16, value=item.get("packaging")).alignment = ALIGN_LEFT
        ws2.cell(row=det_row, column=17, value=item.get("minplita")).alignment = ALIGN_LEFT

        fill = ZEBRA_FILL if idx % 2 == 1 else None
        for c_idx in range(1, 18):
            cell = ws2.cell(row=det_row, column=c_idx)
            cell.border = BORDER_THIN
            if fill:
                cell.fill = fill
        det_row += 1

    # Автоподбор ширины колонок Листа 2
    for col in ws2.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val_str = str(cell.value or "")
            if len(val_str) > max_len and not cell.coordinate == "A1":
                max_len = len(val_str)
        ws2.column_dimensions[col_letter].width = max(max_len + 3, 12)

    # Сохраняем файл в exports/materials
    export_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "exports",
        "materials"
    )
    os.makedirs(export_dir, exist_ok=True)
    filename = f"Сводная_ведомость_материалов_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    filepath = os.path.join(export_dir, filename)
    wb.save(filepath)

    return filepath
