"""
FastAPI Router: Калькулятор и Заказ стеклопакетов
Объединяет:
- Заказ стеклопакетов от продажников (очередь в БД `steklo_sales_orders`)
- Автоматическое извлечение остекления из подтверждённых заказов дверей (+30 мм техзазор)
- Калькулятор стеклопакетов для производства с покомпонентной себестоимостью (steklo_order_generator.py)
- Интерактивную 2D-раскладку по площадям (лист стекла 3210x2250, стол печи триплекса 2200x3700, рулон пленки 1800 мм)
- Управление справочником цен себестоимости и нормативов (steklo_price_overrides.json)
- Экспорт Excel документов («Отчёт по заполнениям», «Ведомость материалов», «Проверка формул»)
"""

import copy
import io
import json
import math
import os
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import database as db
import steklo_order_generator as sog
import bdk_kp_generator
import bitrix_sync
from backend.auth import get_current_user, get_optional_user

router = APIRouter(prefix="/api/steklo", tags=["steklo"])

# Таблица сопоставления типов остекления дверей с формулами стеклопакетов
DOOR_GLAZING_MAP = {
    'pp_sm3_24': {
        'packet_type': 'Противопожарный',
        'glasses': ['4М1', '4М1'],
        'spacers': ['16'],
        'tempers': ['', ''],
        'formula': '4М1-16-4М1',
        'desc': 'Противопожарный 24 мм (4М1-16-4М1)',
    },
    'pp_sm3_26': {
        'packet_type': 'Противопожарный',
        'glasses': ['5М1', '5М1'],
        'spacers': ['16'],
        'tempers': ['', ''],
        'formula': '5М1-16-5М1',
        'desc': 'Противопожарный 26 мм (5М1-16-5М1)',
    },
    'pp_sm4_26': {
        'packet_type': 'Противопожарный',
        'glasses': ['4М1', '4М1'],
        'spacers': ['16'],
        'tempers': ['regular', 'regular'],
        'formula': '4М1(зак)-16-4М1(зак)',
        'desc': 'Противопожарный 26 мм с закалкой (4М1зак-16-4М1зак)',
    },
    'pp_sm4_26_ei60': {
        'packet_type': 'Противопожарный',
        'glasses': ['5М1', '5М1'],
        'spacers': ['16'],
        'tempers': ['regular', 'regular'],
        'formula': '5М1(зак)-16-5М1(зак)',
        'desc': 'Противопожарный EI60 26 мм с закалкой (5М1зак-16-5М1зак)',
    },
    'pp_small_300x400': {
        'packet_type': 'Противопожарный',
        'glasses': ['4М1', '4М1'],
        'spacers': ['16'],
        'tempers': ['', ''],
        'formula': '4М1-16-4М1',
        'fixed_w': 300,
        'fixed_h': 400,
        'desc': 'Противопожарный 300х400 (4М1-16-4М1)',
    },
    'pp_small_600x400': {
        'packet_type': 'Противопожарный',
        'glasses': ['4М1', '4М1'],
        'spacers': ['16'],
        'tempers': ['', ''],
        'formula': '4М1-16-4М1',
        'fixed_w': 600,
        'fixed_h': 400,
        'desc': 'Противопожарный 600х400 (4М1-16-4М1)',
    },
    'pp_round_d400': {
        'packet_type': 'Противопожарный',
        'glasses': ['4М1', '4М1'],
        'spacers': ['16'],
        'tempers': ['', ''],
        'formula': '4М1-16-4М1',
        'fixed_w': 400,
        'fixed_h': 400,
        'desc': 'Противопожарный круглый d400',
    },
    'tech_small_300x400': {
        'packet_type': 'Простой',
        'glasses': ['4М1', '4М1'],
        'spacers': ['16 алюм'],
        'tempers': ['', ''],
        'formula': '4М1-16-4М1',
        'fixed_w': 300,
        'fixed_h': 400,
        'desc': 'Технический 300х400 (4М1-16-4М1)',
    },
    'tech_small_600x400': {
        'packet_type': 'Простой',
        'glasses': ['4М1', '4М1'],
        'spacers': ['16 алюм'],
        'tempers': ['', ''],
        'formula': '4М1-16-4М1',
        'fixed_w': 600,
        'fixed_h': 400,
        'desc': 'Технический 600х400 (4М1-16-4М1)',
    },
    'tech_nonstand_24': {
        'packet_type': 'Простой',
        'glasses': ['4М1', '4М1'],
        'spacers': ['16 алюм'],
        'tempers': ['', ''],
        'formula': '4М1-16-4М1',
        'desc': 'Технический 24 мм (4М1-16-4М1)',
    },
    'tech_zak_24': {
        'packet_type': 'Простой',
        'glasses': ['4М1', '4М1'],
        'spacers': ['16 алюм'],
        'tempers': ['regular', 'regular'],
        'formula': '4М1(зак)-16-4М1(зак)',
        'desc': 'Технический закалённый 24 мм',
    },
    'tech_tripleks_24_33': {
        'packet_type': 'Простой',
        'glasses': ['3.1.3', '3.1.3'],
        'spacers': ['12 алюм'],
        'tempers': ['', ''],
        'formula': '3.1.3-12-3.1.3',
        'desc': 'Технический с триплексом 24 мм (3.1.3-12-3.1.3)',
    },
    'tech_tripleks_24_44': {
        'packet_type': 'Простой',
        'glasses': ['4.1.4', '4.1.4'],
        'spacers': ['8 алюм'],
        'tempers': ['', ''],
        'formula': '4.1.4-8-4.1.4',
        'desc': 'Технический с триплексом 24 мм (4.1.4-8-4.1.4)',
    },
    'tech_tripleks_32': {
        'packet_type': 'Триплекс (отдельно)',
        'glasses': ['4.1.4'],
        'spacers': [],
        'tempers': [''],
        'formula': '4.1.4',
        'desc': 'Триплекс 32 мм',
    },
}

# Формулы стеклопакетов — единый источник calc.GLAZING_FORMULAS (калькулятор);
# здесь остаётся только раскладка (стёкла/дистанции/закалка) для заказа стекла.
import calculator as _calc

for _gk, _gcfg in DOOR_GLAZING_MAP.items():
    if _gk in _calc.GLAZING_FORMULAS:
        _gcfg['formula'] = _calc.GLAZING_FORMULAS[_gk]


# --- Алгоритмы 2D-раскладки для интерактивной визуализации ---

def _pack_panes_on_sheets_strategy(
    expanded: List[Dict[str, Any]],
    sheet_w: int,
    sheet_h: int,
    kerf: int,
    sort_key,
) -> List[Dict[str, Any]]:
    """2D MaxRects (Best Short Side Fit) с поворотом 90°."""
    sorted_items = sorted(expanded, key=sort_key, reverse=True)
    sheets: List[Dict[str, Any]] = []

    def _split_free_rects(free_rects, px, py, pw, ph):
        used_w = pw + kerf
        used_h = ph + kerf
        next_rects = []
        for rx, ry, rw, rh in free_rects:
            # Нет пересечения с занятым прямоугольником (включая рез)
            if px >= rx + rw or px + used_w <= rx or py >= ry + rh or py + used_h <= ry:
                next_rects.append((rx, ry, rw, rh))
                continue
            if px > rx:
                next_rects.append((rx, ry, px - rx, rh))
            if px + used_w < rx + rw:
                next_rects.append((px + used_w, ry, (rx + rw) - (px + used_w), rh))
            if py > ry:
                next_rects.append((rx, ry, rw, py - ry))
            if py + used_h < ry + rh:
                next_rects.append((rx, py + used_h, rw, (ry + rh) - (py + used_h)))

        # Удаляем прямоугольники, полностью вложенные в другие
        pruned = []
        for i, a in enumerate(next_rects):
            if a[2] <= 0 or a[3] <= 0:
                continue
            contained = False
            for j, b in enumerate(next_rects):
                if i != j and a[0] >= b[0] and a[1] >= b[1] and a[0] + a[2] <= b[0] + b[2] and a[1] + a[3] <= b[1] + b[3]:
                    contained = True
                    break
            if not contained:
                pruned.append(a)
        return pruned

    def _find_best_on_sheet(free_rects, iw, ih):
        best = None
        for rx, ry, rw, rh in free_rects:
            for w, h in ((iw, ih), (ih, iw)):
                if w <= rw and h <= rh:
                    leftover_h = rw - w
                    leftover_v = rh - h
                    short_side = min(leftover_h, leftover_v)
                    long_side = max(leftover_h, leftover_v)
                    score = (short_side, long_side, ry, rx)
                    if best is None or score < best[0]:
                        best = (score, rx, ry, w, h)
        return best

    for item in sorted_items:
        iw, ih = item["w"], item["h"]
        placed = False

        # Пытаемся уложить в уже открытые листы (Best Fit)
        best_global = None
        for s_idx, sheet in enumerate(sheets):
            cand = _find_best_on_sheet(sheet["free_rects"], iw, ih)
            if cand is not None:
                score, px, py, w, h = cand
                # Приоритет более раннему листу, но с хорошим заполнением
                if best_global is None or (s_idx, score) < (best_global[0], best_global[1]):
                    best_global = (s_idx, score, px, py, w, h)

        if best_global is not None:
            s_idx, _, px, py, w, h = best_global
            sheet = sheets[s_idx]
            sheet["placements"].append({
                "x": px,
                "y": py,
                "w": w,
                "h": h,
                "rotated": (w != iw),
                "label": item.get("label", ""),
                "mark": item.get("mark", ""),
                "poz": item.get("poz", ""),
            })
            sheet["used_area"] += w * h / 1e6
            sheet["free_rects"] = _split_free_rects(sheet["free_rects"], px, py, w, h)
            placed = True

        if not placed:
            # Открываем новый лист — выбираем ориентацию, оставляющую более крупный остаток
            w, h = iw, ih
            if (w > sheet_w or h > sheet_h) and ih <= sheet_w and iw <= sheet_h:
                w, h = ih, iw
            elif ih <= sheet_w and iw <= sheet_h and iw <= sheet_w and ih <= sheet_h:
                # Предпочитаем класть длинной стороной вдоль длинной стороны листа (3210),
                # если это уменьшает высоту полосы и оставляет более широкий остаток
                if ih > iw and ih <= sheet_w and iw <= sheet_h:
                    w, h = ih, iw
            new_free = _split_free_rects([(0, 0, sheet_w, sheet_h)], 0, 0, w, h)
            sheets.append({
                "sheet_index": len(sheets) + 1,
                "sheet_w": sheet_w,
                "sheet_h": sheet_h,
                "total_area": round((sheet_w * sheet_h) / 1e6, 3),
                "used_area": w * h / 1e6,
                "free_rects": new_free,
                "placements": [{
                    "x": 0,
                    "y": 0,
                    "w": w,
                    "h": h,
                    "rotated": (w != iw),
                    "label": item.get("label", ""),
                    "mark": item.get("mark", ""),
                    "poz": item.get("poz", ""),
                }],
            })

    for s in sheets:
        s["used_area"] = round(s["used_area"], 3)
        s["waste_area"] = round(max(0.0, s["total_area"] - s["used_area"]), 3)
        s["efficiency_pct"] = round((s["used_area"] / s["total_area"]) * 100, 1) if s["total_area"] else 0.0
        s.pop("free_rects", None)

    return sheets


def _pack_panes_on_sheets(panes: List[Dict[str, Any]], sheet_w: int = 3210, sheet_h: int = 2250, kerf: int = 5) -> List[Dict[str, Any]]:
    """2D MaxRects-раскладка с перебором стратегий сортировки — выбирает минимум листов и максимум КИМ."""
    expanded = []
    for p in panes:
        qty = int(p.get("qty", 1) or 1)
        for _ in range(qty):
            expanded.append({
                "w": int(p.get("w") or p.get("width_mm") or 300),
                "h": int(p.get("h") or p.get("height_mm") or 400),
                "label": p.get("label", ""),
                "mark": p.get("mark", ""),
                "poz": p.get("poz", ""),
            })
    if not expanded:
        return []

    strategies = [
        lambda p: (p["w"] * p["h"], max(p["w"], p["h"])),
        lambda p: (max(p["w"], p["h"]), p["w"] * p["h"]),
        lambda p: (min(p["w"], p["h"]), max(p["w"], p["h"])),
        lambda p: (p["w"] + p["h"], p["w"] * p["h"]),
    ]

    best_sheets = None
    best_rank = None
    for sk in strategies:
        cand = _pack_panes_on_sheets_strategy(expanded, sheet_w, sheet_h, kerf, sk)
        last_used = cand[-1]["used_area"] if cand else 0.0
        rank = (len(cand), last_used)  # меньше листов; при равенстве — меньше занято на последнем (плотнее первые)
        if best_rank is None or rank < best_rank:
            best_rank = rank
            best_sheets = cand
    return best_sheets or []


def _pack_triplex_tables(triplex_items: List[Dict[str, Any]], table_w: int = 2200, table_h: int = 3700) -> List[Dict[str, Any]]:
    """Раскладка заготовок триплекса на столы печи (2 стола в одной закладке)."""
    # Раскладываем по столам с помощью общего sheet-packing
    table_sheets = _pack_panes_on_sheets(triplex_items, sheet_w=table_w, sheet_h=table_h, kerf=15)
    batches = []
    
    # Каждые 2 стола образуют одну закладку (batch)
    for i in range(0, len(table_sheets), 2):
        t1 = table_sheets[i]
        t2 = table_sheets[i+1] if i + 1 < len(table_sheets) else None
        
        batch = {
            "batch_index": len(batches) + 1,
            "table_w": table_w,
            "table_h": table_h,
            "table_1": t1["placements"],
            "table_1_efficiency": t1["efficiency_pct"],
            "table_2": t2["placements"] if t2 else [],
            "table_2_efficiency": t2["efficiency_pct"] if t2 else 0.0,
            "total_items": len(t1["placements"]) + (len(t2["placements"]) if t2 else 0),
        }
        batches.append(batch)
        
    return batches


# --- Модели данных API ---

class BuildFillingIn(BaseModel):
    packet_type: str
    glasses: List[str]
    spacers: List[str]
    tempers: Optional[List[str]] = None
    facets: Optional[List[bool]] = None
    edges: Optional[List[bool]] = None
    gel_type: Optional[str] = "refra01"


class StekloRowItem(BaseModel):
    poz: Optional[int] = None
    order_no: Optional[str] = ""
    filling: str
    width_mm: int
    height_mm: int
    qty: int = 1
    packet_type: Optional[str] = "Противопожарный"
    glasses: Optional[List[str]] = None
    spacers: Optional[List[str]] = None
    tempers: Optional[List[str]] = None
    facets: Optional[List[bool]] = None
    edges: Optional[List[bool]] = None
    temper_prices: Optional[List[Optional[float]]] = None
    temper_prices2: Optional[List[Optional[float]]] = None
    film_types: Optional[List[str]] = None
    gel_type: Optional[str] = "refra01"
    nonstd: Optional[bool] = False
    markup_pct: Optional[float] = 0.0
    note: Optional[str] = ""
    door_id: Optional[int] = None
    position_number: Optional[int] = None


class CalculateRequest(BaseModel):
    rows: List[StekloRowItem]
    markup_pct: Optional[float] = 0.0
    combined_batch: bool = False


class CreateSalesOrderIn(BaseModel):
    order_no: str
    items: List[Dict[str, Any]]
    note: Optional[str] = ""


class MergeBatchIn(BaseModel):
    order_ids: List[int]
    batch_name: str


class UpdateProdStatusIn(BaseModel):
    prod_status: str
    notify_bitrix: bool = True


class BatchProdStatusIn(BaseModel):
    order_ids: List[int]
    prod_status: str
    notify_bitrix: bool = True


class SaveSettingsIn(BaseModel):
    overrides: Dict[str, Any]


class CustomCatalogItemIn(BaseModel):
    item: Dict[str, Any]


class KpExportRequest(CalculateRequest):
    kp_number: Optional[str] = None
    customer_name: Optional[str] = ""
    contact_person: Optional[str] = ""
    manager: Optional[str] = ""
    notes: Optional[str] = ""


# --- Роуты API ---

@router.get("/catalog")
def get_catalog():
    """Возвращает справочные данные для конструктора стеклопакетов."""
    return {
        "packet_types": sog.PACKET_TYPES,
        "fire_glasses": sog.get_fire_glasses(),
        "fire_spacers": sog.get_fire_spacers(),
        "simple_glass_groups": sog.get_simple_glass_groups(),
        "simple_glasses": sog.get_simple_glasses(),
        "simple_spacers": sog.get_simple_spacers(),
        "temper_kinds": sog.TEMPER_KINDS,
        "temper_labels": sog.TEMPER_LABELS,
        "temper_price_options": sog.TEMPER_PRICE_OPTIONS,
        "triplex_film_types": sog.get_triplex_film_types(),
        "triplex_film_default": sog.TRIPLEX_FILM_TYPE_DEFAULT,
        "glass_sheet_mm": sog.GLASS_SHEET_MM,
        "triplex_table_mm": sog.TRIPLEX_TABLE_MM,
        "triplex_roll_mm": sog.TRIPLEX_FILM_ROLL_MM,
        "facet_eligible_glasses": list(sog.get_facet_eligible_glasses()),
        "fire_gels": sog.get_fire_gels(),
        "fire_gel_default": sog.FIRE_GEL_DEFAULT,
    }


@router.post("/build-filling")
def build_filling_route(data: BuildFillingIn):
    """Строит формулу стеклопакета, толщину и признак нестандарта."""
    res = sog.build_filling(
        data.packet_type,
        data.glasses,
        data.spacers,
        tempers=data.tempers,
        facets=data.facets,
        gel_type=data.gel_type,
        edges=data.edges,
    )
    return res


@router.post("/calculate")
def calculate_steklo(req: CalculateRequest):
    """
    Полный покомпонентный расчёт себестоимости партии стеклопакетов:
    - Себестоимость позиций и статьи затрат (cost_breakdown)
    - Агрегированные материалы
    - Раскрой стекла на стандартные листы (3210х2250)
    - Раскладка триплекса в печь (2200х3700)
    - Расход рулона пленки
    """
    raw_rows = [r.dict() for r in req.rows]
    if not raw_rows:
        return {
            "rows": [],
            "cost_total": 0.0,
            "price_total": 0.0,
            "total_area_m2": 0.0,
            "sheets_packing": [],
            "triplex_batches": [],
            "film_summary": {},
            "missing": [],
            "batch_summary": None,
        }

    # Рассчитываем позиции через sog.compute_rows
    for r in raw_rows:
        if req.markup_pct is not None and not r.get("markup_pct"):
            r["markup_pct"] = req.markup_pct

    try:
        computed_rows, by_filling = sog.compute_rows(raw_rows)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Ошибка расчёта стеклопакетов: {e}")

    batch_summary = None
    if req.combined_batch and len(computed_rows) > 1:
        before = round(sum(
            row.get("cost_sum") or 0
            for row in computed_rows
            if row.get("cost_unit") is not None
        ), 2)
        batch_result = sog.compute_combined_batch_savings(raw_rows)
        computed_rows = sog.apply_combined_batch(computed_rows, batch_result)
        after = round(sum(
            row.get("cost_sum") or 0
            for row in computed_rows
            if row.get("cost_unit") is not None
        ), 2)
        batch_summary = {
            "positions": batch_result.get("positions", len(computed_rows)),
            "cost_before": before,
            "cost_after": after,
            "savings": round(before - after, 2),
        }

    cost_total = 0.0
    price_total = 0.0
    total_area_m2 = 0.0
    missing = []
    
    panes_by_mark: Dict[str, List[Dict[str, Any]]] = {}
    panes_for_triplex = []
    pretempered = sog.get_pretempered_glasses()
    film_types_map = sog.get_triplex_film_types()
    film_usage_by_type: Dict[str, Dict[str, Any]] = {}

    for idx, r in enumerate(computed_rows):
        w = r.get("width_mm", 0)
        h = r.get("height_mm", 0)
        qty = r.get("qty", 1)
        area = (w / 1000.0) * (h / 1000.0) * qty
        total_area_m2 += area

        bd = r.get("cost_bd") or {}
        unit_cost = r.get("cost_unit")
        pwm = r.get("price_with_markup")
        unit_price = round(pwm / qty) if (pwm is not None and qty and unit_cost is not None) else None
        r["cost_price"] = unit_price

        if unit_cost is not None:
            row_cost = r.get("cost_sum")
            cost_total += row_cost if row_cost is not None else unit_cost * qty
        else:
            missing.append({
                "poz": r.get("poz", idx + 1),
                "filling": r.get("filling", ""),
                "cost_note": bd.get("missing_note") or "нет цены на отдельные составляющие",
            })

        if pwm is not None and unit_cost is not None:
            price_total += pwm

        # Подготовка стёкол для общего раскроя по партии (сгруппировано по марке стекла,
        # только стёкла собственного раскроя — без заказных закалённых)
        glasses = r.get("glasses") or []
        tempers = (list(r.get("tempers") or []) + [""] * len(glasses))[:len(glasses)]
        fts = (list(r.get("film_types") or []) + [sog.TRIPLEX_FILM_TYPE_DEFAULT] * len(glasses))[:len(glasses)]
        poz_num = r.get("poz", idx + 1)
        order_tag = (r.get("order_no") or "").strip()
        poz_prefix = f"№{order_tag} " if order_tag else ""

        for g_idx, g in enumerate(glasses):
            kind = "" if g in pretempered else sog.temper_kind(tempers[g_idx])
            is_outsourced = bool(kind or g in pretempered)
            if not is_outsourced:
                if g in sog.TRIPLEX_GLASSES and g not in sog.READY_TRIPLEX:
                    for pane_mark in sog._triplex_panes(g):
                        panes_by_mark.setdefault(pane_mark, []).append({
                            "w": w,
                            "h": h,
                            "qty": qty,
                            "mark": pane_mark,
                            "label": f"{poz_prefix}Поз.{poz_num}: {pane_mark} ({g})",
                            "poz": poz_num,
                        })
                else:
                    panes_by_mark.setdefault(g, []).append({
                        "w": w,
                        "h": h,
                        "qty": qty,
                        "mark": g,
                        "label": f"{poz_prefix}Поз.{poz_num}: {g}",
                        "poz": poz_num,
                    })

            if g in sog.TRIPLEX_GLASSES and g not in sog.READY_TRIPLEX:
                panes_for_triplex.append({
                    "w": w,
                    "h": h,
                    "qty": qty,
                    "mark": g,
                    "label": f"{poz_prefix}Поз.{poz_num} ({w}x{h})",
                    "poz": poz_num,
                })
                ft = fts[g_idx] if fts[g_idx] in film_types_map else sog.TRIPLEX_FILM_TYPE_DEFAULT
                fmeta = film_types_map[ft]
                run_m, sqm = sog._triplex_film_run_m(qty, w, h, roll_mm=fmeta["roll_mm"])
                fu = film_usage_by_type.setdefault(ft, {
                    "code": ft,
                    "label": fmeta["label"],
                    "roll_width_mm": fmeta["roll_mm"],
                    "total_run_m": 0.0,
                    "total_sqm": 0.0,
                })
                fu["total_run_m"] += run_m
                fu["total_sqm"] += sqm

    # Общий по партии 2D-раскрой на листы 3210x2250 мм отдельно по каждой марке стекла
    sheets_packing = []
    by_mark_summary = []
    sheet_w_std, sheet_h_std = sog.GLASS_SHEET_MM
    for mark in sorted(panes_by_mark.keys()):
        mark_panes = panes_by_mark[mark]
        mark_sheets = _pack_panes_on_sheets(mark_panes, sheet_w=sheet_w_std, sheet_h=sheet_h_std)
        mark_used = round(sum(s["used_area"] for s in mark_sheets), 3)
        mark_total = round(sum(s["total_area"] for s in mark_sheets), 3)
        mark_panes_cnt = sum(int(p.get("qty", 1) or 1) for p in mark_panes)
        by_mark_summary.append({
            "mark": mark,
            "sheets": len(mark_sheets),
            "panes": mark_panes_cnt,
            "used_area": mark_used,
            "total_area": mark_total,
            "efficiency_pct": round(mark_used / mark_total * 100, 1) if mark_total else 0.0,
        })
        for m_idx, s in enumerate(mark_sheets):
            s["mark"] = mark
            s["mark_sheet_index"] = m_idx + 1
            s["mark_sheets_total"] = len(mark_sheets)
            s["sheet_index"] = len(sheets_packing) + 1
            sheets_packing.append(s)

    total_used_pack = round(sum(s["used_area"] for s in sheets_packing), 3)
    total_area_pack = round(sum(s["total_area"] for s in sheets_packing), 3)
    packing_summary = {
        "total_sheets": len(sheets_packing),
        "total_panes": sum(m["panes"] for m in by_mark_summary),
        "total_used_area": total_used_pack,
        "total_sheet_area": total_area_pack,
        "total_waste_area": round(max(total_area_pack - total_used_pack, 0), 3),
        "overall_efficiency_pct": round(total_used_pack / total_area_pack * 100, 1) if total_area_pack else 0.0,
        "by_mark": by_mark_summary,
    }

    # Раскладка в печь триплекса 2200x3700 мм
    triplex_batches = _pack_triplex_tables(panes_for_triplex, table_w=2200, table_h=3700) if panes_for_triplex else []

    total_film_m = sum(v["total_run_m"] for v in film_usage_by_type.values())
    total_film_sqm = sum(v["total_sqm"] for v in film_usage_by_type.values())
    for v in film_usage_by_type.values():
        v["total_run_m"] = round(v["total_run_m"], 2)
        v["total_sqm"] = round(v["total_sqm"], 2)

    return {
        "rows": computed_rows,
        "cost_total": round(cost_total, 2),
        "price_total": round(price_total, 2),
        "total_area_m2": round(total_area_m2, 3),
        "total_qty": sum(r.get("qty", 1) for r in computed_rows),
        "sheets_packing": sheets_packing,
        "packing_summary": packing_summary,
        "triplex_batches": triplex_batches,
        "film_summary": {
            "roll_width_mm": sog.TRIPLEX_FILM_ROLL_MM,
            "total_run_m": round(total_film_m, 2),
            "total_sqm": round(total_film_sqm, 2),
            "by_type": list(film_usage_by_type.values()),
        },
        "missing": missing,
        "batch_summary": batch_summary,
    }


# --- Очередь заказов (Продажи -> Производство) ---

@router.get("/orders/pending")
def list_pending_orders():
    """Список заказов стеклопакетов от продажников, ожидающих импорта в производство."""
    return db.get_pending_steklo_sales_orders()


@router.get("/orders/history")
def list_history_orders(limit: int = 50):
    """История всех заказов стеклопакетов."""
    return db.get_recent_steklo_sales_orders(limit=limit)


PROD_STATUS_LABELS = {
    "queued": "В очереди",
    "in_calc": "В расчёте",
    "cutting": "Нарезка / обработка",
    "assembly": "Сборка",
    "ready": "Готов к отгрузке",
    "shipped": "Отгружен",
}


@router.get("/bitrix-status")
def get_steklo_bitrix_status():
    """Проверяет настройки и соединение с Bitrix24 для модуля стеклопакетов."""
    wh = db.get_integration_setting("bitrix_webhook_url") or ""
    uid = db.get_integration_setting("bitrix_notify_user_id") or ""
    spa = db.get_integration_setting("bitrix_steklo_spa_entity_type_id") or ""
    out = {
        "webhook_configured": bool(wh),
        "notify_user_id": uid,
        "steklo_spa_entity_type_id": spa,
        "connected": False,
        "user_name": None,
        "error": None,
    }
    if not wh:
        out["error"] = "Не задан вебхук Bitrix24"
        return out
    try:
        profile = bitrix_sync.test_connection()
        out["connected"] = True
        full = f"{profile.get('NAME', '')} {profile.get('LAST_NAME', '')}".strip()
        out["user_name"] = full or profile.get("ID")
    except Exception as e:
        out["error"] = str(e)
    return out


@router.post("/orders")
def create_sales_order(data: CreateSalesOrderIn, user: dict = Depends(get_optional_user)):
    """Создание заказа стеклопакетов от продажника (попадает в очередь со статусом 'new' и уходит в Bitrix24)."""
    user_id = user["id"] if user else 1
    author_name = (user or {}).get("full_name") or (user or {}).get("username") or ""
    order_id = db.create_steklo_sales_order(
        order_no=data.order_no,
        items=data.items,
        note=data.note or "",
        user_id=user_id,
    )

    bitrix_info = {"notified": False, "spa_item_id": None, "error": None}
    try:
        wh = db.get_integration_setting("bitrix_webhook_url") or ""
        if wh:
            total_area = sum(
                (float(it.get("width_mm") or 0) / 1000.0)
                * (float(it.get("height_mm") or 0) / 1000.0)
                * int(it.get("qty") or 1)
                for it in (data.items or [])
            )
            try:
                bitrix_sync.notify_new_steklo_sales_order(
                    order_no=data.order_no,
                    items_count=len(data.items),
                    area_total_m2=round(total_area, 3),
                    author_name=author_name,
                )
                bitrix_info["notified"] = True
            except Exception as e:
                bitrix_info["error"] = str(e)

            try:
                json_path = sog.export_sales_order_json(
                    order_no=data.order_no,
                    items=data.items,
                    note=data.note or "",
                    author_name=author_name,
                )
                spa_res = bitrix_sync.push_steklo_sales_order_to_spa(
                    order_no=data.order_no,
                    items=data.items,
                    note=data.note or "",
                    author_name=author_name,
                    file_path=json_path,
                )
                if spa_res and spa_res.get("item_id"):
                    db.set_steklo_sales_order_bitrix_id(order_id, spa_res["item_id"])
                    bitrix_info["spa_item_id"] = str(spa_res["item_id"])
            except Exception as e:
                bitrix_info["error"] = (bitrix_info["error"] + "; " if bitrix_info["error"] else "") + str(e)
    except Exception as e:
        bitrix_info["error"] = str(e)

    return {
        "ok": True,
        "id": order_id,
        "order_no": data.order_no,
        "items_count": len(data.items),
        "bitrix": bitrix_info,
    }


@router.patch("/orders/{order_id}/prod-status")
def update_order_prod_status(order_id: int, data: UpdateProdStatusIn, user: dict = Depends(get_optional_user)):
    """Обновляет производственный статус запуска заказа и при наличии связи уведомляет Bitrix24."""
    if data.prod_status not in db.STEKLO_PROD_STATUSES:
        raise HTTPException(status_code=400, detail=f"Неизвестный статус: {data.prod_status}")
    order = db.get_steklo_sales_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    user_id = user["id"] if user else 1
    author_name = (user or {}).get("full_name") or (user or {}).get("username") or ""
    db.update_steklo_sales_order_prod_status(order_id, data.prod_status, user_id)

    bitrix_res = None
    if data.notify_bitrix and (db.get_integration_setting("bitrix_webhook_url") or ""):
        try:
            bitrix_res = bitrix_sync.notify_steklo_prod_status(
                order_no=order.get("order_no"),
                prod_status_label=PROD_STATUS_LABELS.get(data.prod_status, data.prod_status),
                spa_item_id=order.get("bitrix_spa_item_id"),
                author_name=author_name,
                prod_status_code=data.prod_status,
            )
        except Exception as e:
            bitrix_res = {"errors": [str(e)]}

    return {"ok": True, "id": order_id, "prod_status": data.prod_status, "bitrix": bitrix_res}


@router.post("/orders/batch-prod-status")
def batch_update_order_prod_status(data: BatchProdStatusIn, user: dict = Depends(get_optional_user)):
    """Массово обновляет производственный статус запуска для выбранных заказов."""
    if data.prod_status not in db.STEKLO_PROD_STATUSES:
        raise HTTPException(status_code=400, detail=f"Неизвестный статус: {data.prod_status}")
    if not data.order_ids:
        raise HTTPException(status_code=400, detail="Не выбраны заказы")
    user_id = user["id"] if user else 1
    author_name = (user or {}).get("full_name") or (user or {}).get("username") or ""
    updated = 0
    for oid in data.order_ids:
        order = db.get_steklo_sales_order(oid)
        if not order:
            continue
        if db.update_steklo_sales_order_prod_status(oid, data.prod_status, user_id):
            updated += 1
            if data.notify_bitrix and (db.get_integration_setting("bitrix_webhook_url") or ""):
                try:
                    bitrix_sync.notify_steklo_prod_status(
                        order_no=order.get("order_no"),
                        prod_status_label=PROD_STATUS_LABELS.get(data.prod_status, data.prod_status),
                        spa_item_id=order.get("bitrix_spa_item_id"),
                        author_name=author_name,
                        prod_status_code=data.prod_status,
                    )
                except Exception:
                    pass
    return {"ok": True, "updated": updated, "prod_status": data.prod_status}


@router.post("/orders/sync-bitrix")
def sync_steklo_orders_bitrix(user: dict = Depends(get_optional_user)):
    """Подтягивает актуальные стадии карточек смарт-процесса Bitrix24 (SPA 1038) в статусы запусков."""
    user_id = user["id"] if user else 1
    try:
        return bitrix_sync.sync_steklo_statuses_from_bitrix(user_id=user_id)
    except bitrix_sync.BitrixSyncError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка синхронизации с Bitrix24: {e}")


@router.post("/orders/{order_id}/import")
def mark_order_imported(order_id: int, user: dict = Depends(get_optional_user)):
    """Отмечает заказ как переданный/импортированный в производство."""
    user_id = user["id"] if user else 1
    db.mark_steklo_sales_order_imported(order_id, user_id)
    return {"ok": True, "id": order_id}


@router.post("/orders/merge-batch")
def merge_sales_orders_batch(data: MergeBatchIn, user: dict = Depends(get_optional_user)):
    """Объединяет несколько заказов стеклопакетов в единую сводную производственную партию."""
    user_id = user["id"] if user else 1
    if not data.order_ids:
        raise HTTPException(status_code=400, detail="Не выбраны заказы для объединения")

    orders = db.get_recent_steklo_sales_orders(limit=200)
    selected_orders = [o for o in orders if o.get("id") in data.order_ids]

    if not selected_orders:
        raise HTTPException(status_code=404, detail="Выбранные заказы не найдены")

    merged_items = []
    poz_counter = 1
    for ord in selected_orders:
        o_no = ord.get("order_no") or f"Заказ-{ord.get('id')}"
        items = ord.get("items") or []
        for it in items:
            item_copy = dict(it)
            item_copy["poz"] = poz_counter
            item_copy["order_no"] = o_no
            item_copy["batch_name"] = data.batch_name
            merged_items.append(item_copy)
            poz_counter += 1

        db.mark_steklo_sales_order_imported(ord["id"], user_id)

    return {
        "ok": True,
        "batch_name": data.batch_name,
        "orders_count": len(selected_orders),
        "items_count": len(merged_items),
        "items": merged_items,
    }


# --- Интеграция с подтверждённым заказом дверей ---

@router.get("/extract-from-door-order/{order_id}")
def extract_glazing_from_door_order(order_id: int):
    """
    Извлекает все позиции с остеклением из подтверждённого заказа дверей:
    - Учитывает рабочую и дополнительную (2-ю) створку
    - Автоматически рассчитывает производственный габарит под заказ (+30 мм техзазор):
      Ш_заказа = Ш_видимая + 30, В_заказа = В_видимая + 30
    - Сопоставляет тип остекления (pp_sm3_24, pp_sm4_26_ei60, tech_*) с формулой
    """
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    door_items = db.get_order_items(order_id)
    extracted_rows = []
    poz_counter = 1

    order_title = order.get("invoice_num") or order.get("title") or f"Заказ-{order_id}"
    customer_title = order.get("client_name") or order.get("client_display_name") or order.get("customer_name") or ""

    for door in door_items:
        params = door.get("params") or {}
        if not params and door.get("params_json"):
            try:
                params = json.loads(door.get("params_json"))
            except Exception:
                params = {}
        elif isinstance(params, str):
            try:
                params = json.loads(params)
            except Exception:
                params = {}

        door_pos = door.get("item_number") or door.get("position_number", 1)
        door_title = door.get("door_description") or f"Позиция {door_pos}"
        door_qty = int(door.get("quantity", 1) or 1)

        # 1. Основная створка
        g1_type = params.get("glazing_type")
        if g1_type and str(g1_type).lower() not in ("none", "null", "false", "0", ""):
            cfg = DOOR_GLAZING_MAP.get(g1_type, {
                'packet_type': 'Противопожарный',
                'glasses': ['5М1', '5М1'],
                'spacers': ['16'],
                'tempers': ['', ''],
                'formula': '5М1-16-5М1',
                'desc': 'Стеклопакет',
            })

            # Видимые размеры
            vw = int(cfg.get('fixed_w') or params.get("glass_width") or 300)
            vh = int(cfg.get('fixed_h') or params.get("glass_height") or 400)
            
            # Технологический зазор +30 мм для заказа стекла
            order_w = vw + 30
            order_h = vh + 30
            g_qty = int(params.get("glazing_qty", 1) or 1)
            total_qty = door_qty * g_qty

            extracted_rows.append({
                "poz": poz_counter,
                "order_no": order_title,
                "door_id": door.get("id"),
                "position_number": door_pos,
                "filling": cfg.get("formula", "4М1-16-4М1"),
                "width_mm": order_w,
                "height_mm": order_h,
                "visible_width_mm": vw,
                "visible_height_mm": vh,
                "qty": total_qty,
                "packet_type": cfg.get("packet_type", "Противопожарный"),
                "glasses": list(cfg.get("glasses") or ['4М1', '4М1']),
                "spacers": list(cfg.get("spacers") or ['16']),
                "tempers": list(cfg.get("tempers") or ['', '']),
                "note": f"Дверь №{door_pos} ({door_title}) · Раб. створка (видимый {vw}×{vh})",
            })
            poz_counter += 1

        # 2. Дополнительная створка (двупольная дверь)
        g2_type = params.get("glazing2_type")
        if g2_type and str(g2_type).lower() not in ("none", "null", "false", "0", ""):
            cfg2 = DOOR_GLAZING_MAP.get(g2_type, {
                'packet_type': 'Противопожарный',
                'glasses': ['5М1', '5М1'],
                'spacers': ['16'],
                'tempers': ['', ''],
                'formula': '5М1-16-5М1',
                'desc': 'Стеклопакет доп. створки',
            })

            vw2 = int(cfg2.get('fixed_w') or params.get("glass2_width") or 300)
            vh2 = int(cfg2.get('fixed_h') or params.get("glass2_height") or 400)
            order_w2 = vw2 + 30
            order_h2 = vh2 + 30
            g2_qty = int(params.get("glazing2_qty", 1) or 1)
            total_qty2 = door_qty * g2_qty

            extracted_rows.append({
                "poz": poz_counter,
                "order_no": order_title,
                "door_id": door.get("id"),
                "position_number": door_pos,
                "filling": cfg2.get("formula", "4М1-16-4М1"),
                "width_mm": order_w2,
                "height_mm": order_h2,
                "visible_width_mm": vw2,
                "visible_height_mm": vh2,
                "qty": total_qty2,
                "packet_type": cfg2.get("packet_type", "Противопожарный"),
                "glasses": list(cfg2.get("glasses") or ['4М1', '4М1']),
                "spacers": list(cfg2.get("spacers") or ['16']),
                "tempers": list(cfg2.get("tempers") or ['', '']),
                "note": f"Дверь №{door_pos} ({door_title}) · Доп. створка (видимый {vw2}×{vh2})",
            })
            poz_counter += 1

    return {
        "order_id": order_id,
        "order_number": order_title,
        "customer_name": customer_title,
        "items": extracted_rows,
        "total_extracted": len(extracted_rows),
    }


# --- Справочник цен и нормативов стеклопакетов ---

@router.get("/settings")
def get_steklo_settings():
    """Возвращает категории каталога себестоимости, текущие переопределения и пользовательские позиции."""
    catalog = sog.cost_price_catalog()
    overrides = sog.load_price_overrides()
    custom_catalog = sog.load_custom_catalog()
    return {
        "catalog": catalog,
        "overrides": overrides,
        "custom_catalog": custom_catalog,
    }


@router.post("/settings")
def save_steklo_settings(data: SaveSettingsIn):
    """Сохраняет переопределения цен и нормативов в steklo_price_overrides.json."""
    try:
        sog.save_price_overrides(data.overrides)
        return {"ok": True, "saved_keys": len(data.overrides)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Не удалось сохранить настройки: {e}")


@router.post("/settings/custom/{kind}")
def add_custom_steklo_item(kind: str, data: CustomCatalogItemIn):
    """Добавляет или обновляет пользовательское стекло, рамку, плёнку или гель."""
    try:
        entry = sog.add_custom_catalog_item(kind, data.item)
        return {
            "ok": True,
            "item": entry,
            "catalog": sog.cost_price_catalog(),
            "custom_catalog": sog.load_custom_catalog(),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Не удалось добавить позицию: {e}")


@router.delete("/settings/custom/{kind}/{item_id:path}")
def delete_custom_steklo_item(kind: str, item_id: str):
    """Удаляет пользовательскую позицию из каталога."""
    try:
        deleted = sog.delete_custom_catalog_item(kind, item_id)
        return {
            "ok": True,
            "deleted": deleted,
            "catalog": sog.cost_price_catalog(),
            "custom_catalog": sog.load_custom_catalog(),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Не удалось удалить позицию: {e}")


# --- Генерация Excel документов ---

@router.post("/export/report-xlsx")
def export_report_xlsx(req: CalculateRequest, user: dict = Depends(get_optional_user)):
    """Генерирует 'Отчёт по заполнениям' (.xlsx) по образцу IMG_0431.JPG и логирует в историю."""
    raw_rows = [r.dict() for r in req.rows]
    if not raw_rows:
        raise HTTPException(status_code=400, detail="Список позиций пуст")

    order_no = raw_rows[0].get("order_no") or "Заказ"
    nonstd_by_filling = {r["filling"]: bool(r.get("nonstd")) for r in raw_rows}
    for r in raw_rows:
        if req.markup_pct is not None and not r.get("markup_pct"):
            r["markup_pct"] = req.markup_pct

    try:
        file_path = sog.generate_steklo_report_excel(
            order_no=order_no,
            raw_rows=raw_rows,
            nonstd_by_filling=nonstd_by_filling,
            combined_batch=req.combined_batch and len(raw_rows) > 1,
        )
        
        # Логируем документ в историю SQLite
        user_id = user["id"] if user else 1
        db.log_document(None, None, "steklo_report", file_path, user_id)

        with open(file_path, "rb") as f:
            content = f.read()

        filename = f"Отчёт_по_заполнениям_{order_no}.xlsx"
        filename_encoded = quote(filename)

        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f"attachment; filename=\"steklo_report.xlsx\"; filename*=UTF-8''{filename_encoded}"
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка генерации отчёта: {e}")


@router.get("/reports/history")
def get_reports_history():
    """Возвращает историю всех ранее сформированных отчётов по заполнениям стеклопакетов."""
    docs = db.get_documents_by_type("steklo_report")
    result = []
    for d in docs:
        fp = d.get("file_path") or ""
        exists = os.path.exists(fp)
        filename = os.path.basename(fp)
        result.append({
            "id": d.get("id"),
            "filename": filename,
            "created_at": d.get("created_at"),
            "created_by_name": d.get("created_by_name") or "Пользователь",
            "exists": exists,
        })
    return result


@router.get("/reports/{doc_id}/download")
def download_past_report(doc_id: int):
    """Скачивание ранее сформированного Excel-отчёта по ID документа."""
    docs = db.get_documents_by_type("steklo_report")
    target = next((d for d in docs if d.get("id") == doc_id), None)
    if not target or not target.get("file_path") or not os.path.exists(target["file_path"]):
        raise HTTPException(status_code=404, detail="Файл отчёта не найден на диске")
    with open(target["file_path"], "rb") as f:
        content = f.read()
    filename = os.path.basename(target["file_path"])
    filename_encoded = quote(filename)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename=\"report.xlsx\"; filename*=UTF-8''{filename_encoded}"
        },
    )


@router.post("/reports/{doc_id}/restore")
def restore_past_report(doc_id: int):
    """Восстанавливает позиции стеклопакетов из ранее сформированного файла отчёта."""
    docs = db.get_documents_by_type("steklo_report")
    target = next((d for d in docs if d.get("id") == doc_id), None)
    if not target or not target.get("file_path") or not os.path.exists(target["file_path"]):
        raise HTTPException(status_code=404, detail="Файл отчёта не найден")
    with open(target["file_path"], "rb") as f:
        bytes_data = f.read()
    try:
        items, unresolved = sog.import_report_xlsx(bytes_data)
        return {
            "ok": True,
            "filename": os.path.basename(target["file_path"]),
            "items": items,
            "unresolved": unresolved,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Не удалось разобрать отчёт: {e}")


@router.get("/orders/archive")
def get_orders_archive(query: Optional[str] = None, limit: int = 100):
    """Возвращает архив заказов продажников (как в очереди, так и уже переданных в производство)."""
    if query and query.strip():
        return db.search_steklo_sales_orders(query.strip(), limit=limit)
    return db.get_recent_steklo_sales_orders(limit=limit)


@router.post("/export/materials-xlsx")
def export_materials_xlsx(req: CalculateRequest):
    """Генерирует 'Ведомость материалов и раскроя' (.xlsx)."""
    raw_rows = [r.dict() for r in req.rows]
    if not raw_rows:
        raise HTTPException(status_code=400, detail="Список позиций пуст")

    try:
        for r in raw_rows:
            if req.markup_pct is not None and not r.get("markup_pct"):
                r["markup_pct"] = req.markup_pct
        computed_rows, by_filling = sog.compute_rows(raw_rows)
        file_path = sog.generate_materials_summary_excel(computed_rows, raw_rows)
        with open(file_path, "rb") as f:
            content = f.read()

        order_no = raw_rows[0].get("order_no") or "Партия"
        filename = f"Ведомость_материалов_{order_no}.xlsx"
        filename_encoded = quote(filename)

        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f"attachment; filename=\"materials.xlsx\"; filename*=UTF-8''{filename_encoded}"
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка генерации ведомости материалов: {e}")


@router.post("/export/cost-check-xlsx")
def export_cost_check_xlsx(req: CalculateRequest):
    """Генерирует файл 'Себестоимость — проверка формул' (.xlsx)."""
    raw_rows = [r.dict() for r in req.rows]
    if not raw_rows:
        raise HTTPException(status_code=400, detail="Список позиций пуст")

    try:
        order_no = raw_rows[0].get("order_no") or "Заказ"
        file_path = sog.generate_cost_check_excel(raw_rows, order_no=order_no)
        with open(file_path, "rb") as f:
            content = f.read()

        filename = f"Проверка_себестоимости_{order_no}.xlsx"
        filename_encoded = quote(filename)

        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f"attachment; filename=\"cost_check.xlsx\"; filename*=UTF-8''{filename_encoded}"
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка генерации проверки формул: {e}")


@router.post("/export/work-orders-xlsx")
def export_work_orders_xlsx(req: CalculateRequest):
    """Генерирует единый файл нарядов (3 листа: Наряд на сборку, Наряд на нарезку +1мм, Фацет и кромка)."""
    raw_rows = [r.dict() for r in req.rows]
    if not raw_rows:
        raise HTTPException(status_code=400, detail="Список позиций пуст")

    try:
        for r in raw_rows:
            if req.markup_pct is not None and not r.get("markup_pct"):
                r["markup_pct"] = req.markup_pct
        file_path = sog.generate_work_orders_excel(raw_rows)
        with open(file_path, "rb") as f:
            content = f.read()

        order_no = raw_rows[0].get("order_no") or "Партия"
        filename = f"Наряды_в_производство_{order_no}.xlsx"
        filename_encoded = quote(filename)

        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f"attachment; filename=\"work_orders.xlsx\"; filename*=UTF-8''{filename_encoded}"
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка генерации нарядов: {e}")


@router.post("/export/kp-xlsx")
def export_kp_xlsx(req: KpExportRequest, user: dict = Depends(get_optional_user)):
    """Генерирует Коммерческое предложение (КП БДК) по позициям стеклопакетов."""
    raw_rows = [r.dict() for r in req.rows]
    if not raw_rows:
        raise HTTPException(status_code=400, detail="Список позиций пуст")

    try:
        for r in raw_rows:
            if req.markup_pct is not None and not r.get("markup_pct"):
                r["markup_pct"] = req.markup_pct
        computed_rows, _ = sog.compute_rows(raw_rows)
        if req.combined_batch and len(raw_rows) > 1:
            computed_rows = sog.apply_combined_batch(computed_rows, sog.compute_combined_batch_savings(raw_rows))

        kp_items, missing_kp = sog.build_kp_items(computed_rows)
        if not kp_items:
            raise HTTPException(status_code=400, detail="Нет позиций для формирования КП")

        order_no = (raw_rows[0].get("order_no") or "").strip() or "001"
        kp_no = (req.kp_number or "").strip() or order_no
        notes_parts = []
        if req.notes:
            notes_parts.append(req.notes.strip())
        if missing_kp:
            notes_parts.append("Без полной цены: " + "; ".join(missing_kp))

        mgr_name = (req.manager or (user or {}).get("full_name") or "").strip()
        kp_data = {
            "kp_number": kp_no,
            "kp_date": datetime.now(),
            "customer_name": (req.customer_name or "").strip(),
            "contact_person": (req.contact_person or "").strip(),
            "manager": {"full_name": mgr_name} if mgr_name else {},
            "notes": "\n".join(notes_parts),
            "items": kp_items,
        }
        file_path = bdk_kp_generator.generate_bdk_kp_excel(kp_data)
        with open(file_path, "rb") as f:
            content = f.read()

        filename = f"КП_стеклопакеты_{kp_no}.xlsx"
        filename_encoded = quote(filename)

        return Response(
            content=content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f"attachment; filename=\"kp_steklo.xlsx\"; filename*=UTF-8''{filename_encoded}"
            },
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка генерации КП: {e}")

