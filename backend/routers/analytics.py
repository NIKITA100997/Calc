"""Руководительская аналитика по сохранённым заказам и позициям."""
from collections import Counter, defaultdict
from datetime import date, datetime
from io import BytesIO
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

import database as db
from backend.auth import get_fire_company_user

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def _parse_day(value: Optional[str], fallback: date) -> date:
    if not value:
        return fallback
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="Дата должна быть в формате ГГГГ-ММ-ДД")


def _manager(user: dict) -> dict:
    if not (user.get("company_permissions") or {}).get("analytics.view"):
        raise HTTPException(status_code=403, detail="Нет доступа к аналитике этой компании")
    return user


def build_summary(start: date, end: date, stage: Optional[str] = None) -> dict:
    """Агрегирует фактические записи заказов; не моделирует складские остатки."""
    orders = db.get_orders()
    selected = []
    for order in orders:
        try:
            created = datetime.fromisoformat(str(order.get("created_at") or "").replace("Z", "+00:00")).date()
        except (ValueError, TypeError):
            continue
        if start <= created <= end and (not stage or order.get("stage") == stage):
            selected.append((order, created))

    monthly = defaultdict(lambda: {"month": "", "orders": 0, "doors": 0, "revenue": 0.0})
    stages = Counter()
    categories = Counter()
    sizes = Counter()
    colors = Counter()
    paint_finishes = Counter()
    metal = Counter()
    glazing = Counter()
    glazing_sizes = Counter()
    hardware = Counter()
    hardware_names = {"lock": "Замок", "second_lock": "Второй замок", "handle": "Ручка", "closer": "Доводчик", "cylinder": "Цилиндр", "threshold": "Порог", "antipanic": "Антипаника", "ventilation_grille": "Вентиляционная решётка"}
    clients = defaultdict(lambda: {"client": "", "orders": 0, "doors": 0, "revenue": 0.0, "cost": 0.0, "cost_covered_doors": 0})
    revenue = cost = doors_total = positions_total = 0.0
    margin_items = 0

    for order, created in selected:
        order_id = order["id"]
        items = db.get_order_items(order_id)
        month_key = created.strftime("%Y-%m")
        month = monthly[month_key]
        month["month"] = month_key
        month["orders"] += 1
        stages[order.get("stage") or "unknown"] += 1
        client_name = order.get("client_display_name") or "Без клиента"
        client = clients[client_name]
        client["client"] = client_name
        client["orders"] += 1

        order_revenue = sum(float(i.get("total_price") or 0) for i in items)
        order_doors = sum(int(i.get("quantity") or 0) for i in items)
        month["doors"] += order_doors
        month["revenue"] += order_revenue
        client["doors"] += order_doors
        client["revenue"] += order_revenue
        revenue += order_revenue
        doors_total += order_doors
        positions_total += len(items)

        for item in items:
            try:
                params = json.loads(item.get("params_json") or "{}")
            except (TypeError, json.JSONDecodeError):
                params = {}
            qty = int(item.get("quantity") or 0)
            door_type = str(params.get("door_type") or params.get("pp_class") or "Не указан")
            lowered = door_type.lower()
            is_double = int(params.get("panels") or item.get("panels") or 1) == 2
            if "lpm" in lowered or "luke" in lowered:
                category = "ЛПМО" if params.get("glazing_type") not in (None, "", "none", "нет") else "ЛПМ"
            elif "tech" in lowered or "dtm" in lowered:
                category = "Технические двери"
            elif params.get("glazing_type") not in (None, "", "none", "нет"):
                category = "ДПМО-2" if is_double else "ДПМО-1"
            else:
                category = "ДПМ-2" if is_double else "ДПМ-1"
            categories[category] += qty
            sizes[f"{item.get('width') or params.get('width', '?')}×{item.get('height') or params.get('height', '?')} мм"] += qty

            ral = str(params.get("color_ral") or "").strip()
            if ral and ral.lower() not in ("none", "нет", "default"):
                colors[f"RAL {ral}"] += qty
            paint = str(params.get("paint_type") or "").strip()
            if paint and paint.lower() not in ("none", "нет", "default"):
                paint_label = {"shagren": "Шагрень", "gloss": "Глянец", "matte": "Матовая"}.get(paint.lower(), paint)
                paint_finishes[paint_label] += qty
            for key, label in (("box_metal_thickness", "Короб"), ("leaf_metal_thickness", "Полотно"), ("metal_thickness", "Металл")):
                thickness = params.get(key)
                if thickness not in (None, "", 0):
                    metal[f"{label}: {thickness} мм"] += qty
            glazing_kind = str(params.get("glazing_type") or "").strip()
            if glazing_kind and glazing_kind.lower() not in ("none", "нет"):
                glazing[glazing_kind] += qty
                glass_width, glass_height = params.get("glass_width"), params.get("glass_height")
                if glass_width and glass_height:
                    glazing_sizes[f"{glass_width}×{glass_height} мм (видимый размер)"] += qty

            for key in ("lock", "second_lock", "handle", "closer", "cylinder", "threshold", "antipanic", "ventilation_grille"):
                value = params.get(key)
                if value not in (None, "", False, "none", "нет", "0"):
                    hardware[f"{hardware_names[key]}: {value}"] += qty

            item_cost = float(item.get("unit_cost") or 0) * qty
            cost += item_cost
            client["cost"] += item_cost
            if item_cost > 0:
                margin_items += qty
                client["cost_covered_doors"] += qty

    monthly_rows = [monthly[k] for k in sorted(monthly)]
    client_rows = sorted(clients.values(), key=lambda x: x["revenue"], reverse=True)[:10]
    for client in client_rows:
        client["estimated_margin_percent"] = round((client["revenue"] - client["cost"]) / client["revenue"] * 100, 1) if client["revenue"] and client["doors"] and client["cost_covered_doors"] >= client["doors"] else None
    return {
        "period": {"start": start.isoformat(), "end": end.isoformat(), "stage": stage or "all"},
        "summary": {
            "orders": len(selected), "positions": int(positions_total), "doors": int(doors_total),
            "revenue": round(revenue, 2), "average_order": round(revenue / len(selected), 2) if selected else 0,
            "estimated_cost": round(cost, 2),
            "estimated_margin_percent": round((revenue - cost) / revenue * 100, 1) if revenue and doors_total and margin_items >= doors_total else None,
            "cost_coverage_percent": round(margin_items / doors_total * 100, 1) if doors_total else 0,
        },
        "monthly": monthly_rows,
        "stages": [{"stage": k, "orders": v} for k, v in stages.most_common()],
        "categories": [{"category": k, "doors": v} for k, v in categories.most_common()],
        "sizes": [{"size": k, "doors": v} for k, v in sizes.most_common(15)],
        "colors": [{"color": k, "doors": v} for k, v in colors.most_common()],
        "paint_finishes": [{"finish": k, "doors": v} for k, v in paint_finishes.most_common()],
        "metal": [{"thickness": k, "doors": v} for k, v in metal.most_common()],
        "glazing": [{"type": k, "doors": v} for k, v in glazing.most_common()],
        "glazing_sizes": [{"size": k, "doors": v} for k, v in glazing_sizes.most_common()],
        "hardware": [{"item": k, "doors": v} for k, v in hardware.most_common()],
        "clients": client_rows,
    }


@router.get("/summary")
def get_analytics_summary(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    stage: Optional[str] = Query(None),
    user: dict = Depends(get_fire_company_user),
):
    _manager(user)
    today = date.today()
    start = _parse_day(start_date, date(today.year, 1, 1))
    end = _parse_day(end_date, today)
    if start > end:
        raise HTTPException(status_code=400, detail="Начало периода позже его окончания")
    return build_summary(start, end, stage)


@router.get("/export-xlsx")
def export_analytics_xlsx(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    stage: Optional[str] = Query(None),
    user: dict = Depends(get_fire_company_user),
):
    _manager(user)
    today = date.today()
    start = _parse_day(start_date, date(today.year, 1, 1))
    end = _parse_day(end_date, today)
    if start > end:
        raise HTTPException(status_code=400, detail="Начало периода позже его окончания")
    report = build_summary(start, end, stage)
    wb = Workbook()
    ws = wb.active
    ws.title = "Сводка"
    ws.append(["Показатель", "Значение"])
    ws.append(["Период", f"{start:%d.%m.%Y} — {end:%d.%m.%Y}"])
    for key, label in (("orders", "Заказы"), ("positions", "Позиции"), ("doors", "Двери, шт"), ("revenue", "Выручка по позициям, ₽"), ("average_order", "Средний заказ, ₽"), ("estimated_cost", "Расчётная себестоимость, ₽"), ("estimated_margin_percent", "Расчётная маржа, %"), ("cost_coverage_percent", "Покрытие себестоимостью, %")):
        ws.append([label, report["summary"][key]])
    ws.append(["Фильтр статуса", stage or "Все этапы"])
    sheets = (("По месяцам", "monthly", ("month", "orders", "doors", "revenue")),
              ("Категории", "categories", ("category", "doors")),
              ("Размеры", "sizes", ("size", "doors")),
              ("Цвета", "colors", ("color", "doors")),
              ("Покрытие", "paint_finishes", ("finish", "doors")),
              ("Металл", "metal", ("thickness", "doors")),
              ("Остекление", "glazing", ("type", "doors")),
              ("Размеры стекла", "glazing_sizes", ("size", "doors")),
              ("Фурнитура", "hardware", ("item", "doors")),
              ("Клиенты", "clients", ("client", "orders", "doors", "revenue", "estimated_margin_percent")))
    for title, source, columns in sheets:
        sheet = wb.create_sheet(title)
        sheet.append(list(columns))
        for row in report[source]:
            sheet.append([row.get(col, 0) for col in columns])
    for sheet in wb.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F4E78")
            cell.alignment = Alignment(vertical="center")
        for column_cells in sheet.columns:
            width = min(48, max(12, max(len(str(c.value or "")) for c in column_cells) + 2))
            sheet.column_dimensions[column_cells[0].column_letter].width = width
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return StreamingResponse(output, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            headers={"Content-Disposition": "attachment; filename=calc_dev_analytics.xlsx"})
