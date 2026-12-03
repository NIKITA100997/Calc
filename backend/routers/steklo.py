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


# --- Алгоритмы 2D-раскладки для интерактивной визуализации ---

def _pack_panes_on_sheets(panes: List[Dict[str, Any]], sheet_w: int = 3210, sheet_h: int = 2250, kerf: int = 5) -> List[Dict[str, Any]]:
    """2D shelf-раскладка прямоугольных стекол на стандартных листах 3210х2250 мм."""
    # Разворачиваем с учётом количества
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

    # Сортируем: сначала крупные по максимальной стороне
    sorted_items = sorted(expanded, key=lambda p: (max(p['w'], p['h']), p['w'] * p['h']), reverse=True)
    sheets = []

    for item in sorted_items:
        placed = False
        iw, ih = item['w'], item['h']

        for sheet in sheets:
            for w, h in ((iw, ih), (ih, iw)):
                if w > sheet_w or h > sheet_h:
                    continue
                for shelf in sheet['shelves']:
                    if shelf['current_x'] + w + kerf <= sheet_w and h <= shelf['height']:
                        sheet['placements'].append({
                            'x': shelf['current_x'],
                            'y': shelf['y'],
                            'w': w,
                            'h': h,
                            'rotated': (w != iw),
                            'label': item.get('label', ''),
                            'mark': item.get('mark', ''),
                            'poz': item.get('poz', ''),
                        })
                        shelf['current_x'] += w + kerf
                        sheet['used_area'] += w * h / 1e6
                        placed = True
                        break
                if placed:
                    break

                if not placed and sheet['used_y'] + h + kerf <= sheet_h and w <= sheet_w:
                    sheet['shelves'].append({
                        'y': sheet['used_y'],
                        'height': h,
                        'current_x': w + kerf,
                    })
                    sheet['placements'].append({
                        'x': 0,
                        'y': sheet['used_y'],
                        'w': w,
                        'h': h,
                        'rotated': (w != iw),
                        'label': item.get('label', ''),
                        'mark': item.get('mark', ''),
                        'poz': item.get('poz', ''),
                    })
                    sheet['used_y'] += h + kerf
                    sheet['used_area'] += w * h / 1e6
                    placed = True
                    break
            if placed:
                break

        if not placed:
            w, h = iw, ih
            if w > sheet_w and h <= sheet_w and w <= sheet_h:
                w, h = h, w
            new_sheet = {
                'sheet_index': len(sheets) + 1,
                'sheet_w': sheet_w,
                'sheet_h': sheet_h,
                'total_area': round((sheet_w * sheet_h) / 1e6, 3),
                'used_area': w * h / 1e6,
                'used_y': h + kerf,
                'shelves': [{'y': 0, 'height': h, 'current_x': w + kerf}],
                'placements': [{
                    'x': 0,
                    'y': 0,
                    'w': w,
                    'h': h,
                    'rotated': (w != iw),
                    'label': item.get('label', ''),
                    'mark': item.get('mark', ''),
                    'poz': item.get('poz', ''),
                }]
            }
            sheets.append(new_sheet)

    for s in sheets:
        s['used_area'] = round(s['used_area'], 3)
        s['waste_area'] = round(max(0.0, s['total_area'] - s['used_area']), 3)
        s['efficiency_pct'] = round((s['used_area'] / s['total_area']) * 100, 1)
        s.pop('shelves', None)
        s.pop('used_y', None)

    return sheets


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


class SaveSettingsIn(BaseModel):
    overrides: Dict[str, Any]


# --- Роуты API ---

@router.get("/catalog")
def get_catalog():
    """Возвращает справочные данные для конструктора стеклопакетов."""
    return {
        "packet_types": sog.PACKET_TYPES,
        "fire_glasses": sog.FIRE_GLASSES,
        "fire_spacers": sog.FIRE_SPACERS,
        "simple_glass_groups": sog.SIMPLE_GLASS_GROUPS,
        "simple_glasses": sog.SIMPLE_GLASSES,
        "simple_spacers": sog.SIMPLE_SPACERS,
        "temper_kinds": sog.TEMPER_KINDS,
        "temper_labels": sog.TEMPER_LABELS,
        "temper_price_options": sog.TEMPER_PRICE_OPTIONS,
        "triplex_film_types": sog.TRIPLEX_FILM_TYPES,
        "triplex_film_default": sog.TRIPLEX_FILM_TYPE_DEFAULT,
        "glass_sheet_mm": sog.GLASS_SHEET_MM,
        "triplex_table_mm": sog.TRIPLEX_TABLE_MM,
        "triplex_roll_mm": sog.TRIPLEX_FILM_ROLL_MM,
        "facet_eligible_glasses": list(sog.FACET_ELIGIBLE_GLASSES),
        "fire_gels": sog.FIRE_GELS,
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
    
    panes_for_cutting = []
    panes_for_triplex = []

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

        # Подготовка стёкол для раскроя
        glasses = r.get("glasses") or []
        for g_idx, g in enumerate(glasses):
            panes_for_cutting.append({
                "w": w,
                "h": h,
                "qty": qty,
                "mark": g,
                "label": f"Поз.{r.get('poz', idx+1)}: {g}",
                "poz": r.get("poz", idx+1),
            })
            if g in sog.TRIPLEX_GLASSES or r.get("packet_type") == sog.TRIPLEX_ONLY_TYPE:
                panes_for_triplex.append({
                    "w": w,
                    "h": h,
                    "qty": qty,
                    "mark": g,
                    "label": f"Поз.{r.get('poz', idx+1)} ({w}x{h})",
                    "poz": r.get("poz", idx+1),
                })

    # Раскладка на листы 3210x2250 мм
    sheets_packing = _pack_panes_on_sheets(panes_for_cutting, sheet_w=3210, sheet_h=2250)

    # Раскладка в печь триплекса 2200x3700 мм
    triplex_batches = _pack_triplex_tables(panes_for_triplex, table_w=2200, table_h=3700) if panes_for_triplex else []

    # Расход рулона пленки
    total_film_m = 0.0
    total_film_sqm = 0.0
    for p in panes_for_triplex:
        run_m, sqm = sog._triplex_film_run_m(p["qty"], p["w"], p["h"])
        total_film_m += run_m
        total_film_sqm += sqm

    return {
        "rows": computed_rows,
        "cost_total": round(cost_total, 2),
        "price_total": round(price_total, 2),
        "total_area_m2": round(total_area_m2, 3),
        "total_qty": sum(r.get("qty", 1) for r in computed_rows),
        "sheets_packing": sheets_packing,
        "triplex_batches": triplex_batches,
        "film_summary": {
            "roll_width_mm": sog.TRIPLEX_FILM_ROLL_MM,
            "total_run_m": round(total_film_m, 2),
            "total_sqm": round(total_film_sqm, 2),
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


@router.post("/orders")
def create_sales_order(data: CreateSalesOrderIn, user: dict = Depends(get_optional_user)):
    """Создание заказа стеклопакетов от продажника (попадает в очередь со статусом 'new')."""
    user_id = user["id"] if user else 1
    order_id = db.create_steklo_sales_order(
        order_no=data.order_no,
        items=data.items,
        note=data.note or "",
        user_id=user_id,
    )
    return {"ok": True, "id": order_id, "order_no": data.order_no, "items_count": len(data.items)}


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
    """Возвращает категории каталога себестоимости и текущие переопределения."""
    catalog = sog.cost_price_catalog()
    overrides = sog.load_price_overrides()
    return {
        "catalog": catalog,
        "overrides": overrides,
    }


@router.post("/settings")
def save_steklo_settings(data: SaveSettingsIn):
    """Сохраняет переопределения цен и нормативов в steklo_price_overrides.json."""
    try:
        sog.save_price_overrides(data.overrides)
        return {"ok": True, "saved_keys": len(data.overrides)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Не удалось сохранить настройки: {e}")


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
            rows=raw_rows,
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
                "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{filename_encoded}"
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
            "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{filename_encoded}"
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
                "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{filename_encoded}"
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
                "Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{filename_encoded}"
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка генерации проверки формул: {e}")

