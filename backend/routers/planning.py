"""
Роутер планирования и календарного графика производства противопожарных дверей.
Интегрирован с очередью заказов в статусе 'in_production'.
"""
import io
import json
from datetime import datetime, timedelta
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

import database as db
from auth import get_current_user

router = APIRouter(prefix="/api/planning", tags=["planning"])


class ScheduleBatchRequest(BaseModel):
    order_id: int
    order_item_id: int
    schedule_date: str  # YYYY-MM-DD
    quantity: int
    notes: Optional[str] = ""


class UpdateBatchRequest(BaseModel):
    quantity: int
    notes: Optional[str] = None


class SetCapacityRequest(BaseModel):
    date: str  # YYYY-MM-DD
    capacity: int
    notes: Optional[str] = ""


@router.get("/unassigned")
def get_unassigned_items(user: dict = Depends(get_current_user)):
    """Получить список всех позиций заказов в производстве с остатками нераспределённых дверей."""
    items = db.get_unassigned_production_items()
    return {"ok": True, "items": items}


@router.get("/schedule")
def get_schedule(
    start_date: str = Query(..., description="Начальная дата (YYYY-MM-DD)"),
    end_date: str = Query(..., description="Конечная дата (YYYY-MM-DD)"),
    user: dict = Depends(get_current_user),
):
    """Получить график производства и лимиты мощности на выбранный период."""
    schedule = db.get_production_schedule_range(start_date, end_date)
    capacities = db.get_daily_capacities(start_date, end_date)
    return {
        "ok": True,
        "schedule": schedule,
        "capacities": capacities,
        "default_capacity": 45,
    }


@router.post("/schedule")
def schedule_item(data: ScheduleBatchRequest, user: dict = Depends(get_current_user)):
    """Запланировать партию дверей на определённую дату."""
    if data.quantity <= 0:
        raise HTTPException(status_code=400, detail="Количество дверей должно быть больше нуля")

    # Проверяем остаток в позиции
    unassigned = db.get_unassigned_production_items()
    target_item = next((it for it in unassigned if it["order_item_id"] == data.order_item_id), None)
    if not target_item:
        raise HTTPException(status_code=404, detail="Позиция заказа не найдена или уже не в производстве")

    if data.quantity > target_item["remaining_quantity"]:
        raise HTTPException(
            status_code=400,
            detail=f"Нельзя распределить {data.quantity} шт. Доступный нераспределённый остаток: {target_item['remaining_quantity']} шт."
        )

    new_id = db.add_production_schedule_batch(
        order_id=data.order_id,
        order_item_id=data.order_item_id,
        schedule_date=data.schedule_date,
        quantity=data.quantity,
        notes=data.notes or "",
        user_id=user.get("id"),
    )

    return {"ok": True, "schedule_id": new_id, "allocated_quantity": data.quantity}


@router.put("/schedule/{schedule_id}")
def update_schedule_item(schedule_id: int, data: UpdateBatchRequest, user: dict = Depends(get_current_user)):
    """Изменить количество или комментарий в запланированной строчке."""
    if data.quantity <= 0:
        raise HTTPException(status_code=400, detail="Количество должно быть больше нуля")

    db.update_production_schedule_batch(schedule_id, data.quantity, data.notes)
    return {"ok": True}


@router.delete("/schedule/{schedule_id}")
def delete_schedule_item(schedule_id: int, user: dict = Depends(get_current_user)):
    """Удалить позицию из графика (двери вернутся в пул нераспределённых)."""
    db.delete_production_schedule_batch(schedule_id)
    return {"ok": True}


@router.post("/capacity")
def set_capacity(data: SetCapacityRequest, user: dict = Depends(get_current_user)):
    """Установить индивидуальную производительность на конкретный день."""
    if data.capacity < 0:
        raise HTTPException(status_code=400, detail="Производительность не может быть отрицательной")
    db.set_daily_capacity(data.date, data.capacity, data.notes or "")
    return {"ok": True}


@router.get("/export-excel")
def export_excel_schedule(
    start_date: str = Query(..., description="Начальная дата (YYYY-MM-DD)"),
    end_date: str = Query(..., description="Конечная дата (YYYY-MM-DD)"),
    user: dict = Depends(get_current_user),
):
    """Экспорт производственного графика в Excel-формат, аналогичный Планировщик.xlsx."""
    schedule = db.get_production_schedule_range(start_date, end_date)
    capacities = db.get_daily_capacities(start_date, end_date)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"План {start_date} - {end_date}"

    # Стили
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    day_header_fill = PatternFill(start_color="3B82F6", end_color="3B82F6", fill_type="solid")
    day_header_font = Font(name="Calibri", size=12, bold=True, color="FFFFFF")
    total_fill = PatternFill(start_color="FEF08A", end_color="FEF08A", fill_type="solid")
    bold_font = Font(name="Calibri", size=10, bold=True)
    regular_font = Font(name="Calibri", size=10)
    center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    # Группируем график по датам
    schedule_by_date = {}
    for item in schedule:
        d = item["schedule_date"]
        schedule_by_date.setdefault(d, []).append(item)

    # Формируем список рабочих дней в диапазоне
    start_dt = datetime.strptime(start_date, "%Y-%m-%d").date()
    end_dt = datetime.strptime(end_date, "%Y-%m-%d").date()
    curr_dt = start_dt
    dates = []
    while curr_dt <= end_dt:
        if curr_dt.weekday() < 5:  # Пн - Пт
            dates.append(curr_dt.strftime("%Y-%m-%d"))
        curr_dt += timedelta(days=1)

    # Если дней больше 5, разбиваем по неделям (по 5 дней в строке)
    weeks = [dates[i:i + 5] for i in range(0, len(dates), 5)]
    current_row = 2

    day_names = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]

    for week_idx, week_dates in enumerate(weeks):
        # Строка заголовков дней (например: 05.10.2026 Понедельник)
        col_offset = 1
        for d_str in week_dates:
            dt = datetime.strptime(d_str, "%Y-%m-%d")
            day_text = f"{dt.strftime('%d.%m.%Y')} {day_names[dt.weekday()]}"
            ws.merge_cells(start_row=current_row, start_column=col_offset, end_row=current_row, end_column=col_offset + 6)
            cell = ws.cell(current_row, col_offset, day_text)
            cell.fill = day_header_fill
            cell.font = day_header_font
            cell.alignment = center_align
            col_offset += 8

        current_row += 1

        # Строка подзаголовков колонок
        col_headers = ["Клиент", "Всего дверей", "№ счёта", "Кол-во/день", "RAL", "Стекло", "Комментарий"]
        col_offset = 1
        for _ in week_dates:
            for i, h in enumerate(col_headers):
                cell = ws.cell(current_row, col_offset + i, h)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = center_align
            col_offset += 8

        current_row += 1

        # Определяем максимальное количество строчек среди дней недели (минимум 6 строк)
        max_items = max([len(schedule_by_date.get(d_str, [])) for d_str in week_dates] + [6])

        # Заполняем строчки с заказами
        for row_i in range(max_items):
            col_offset = 1
            for d_str in week_dates:
                day_items = schedule_by_date.get(d_str, [])
                if row_i < len(day_items):
                    item = day_items[row_i]
                    glass_str = "Ст" if item.get("has_glazing") else "глухая"
                    row_vals = [
                        item.get("client_name", ""),
                        item.get("item_total_quantity", 0),
                        item.get("invoice_num") or f"Заказ #{item.get('order_id')}",
                        item.get("quantity", 0),
                        item.get("color_ral", ""),
                        glass_str,
                        item.get("notes", ""),
                    ]
                else:
                    row_vals = ["", "", "", "", "", "", ""]

                for c_idx, val in enumerate(row_vals):
                    cell = ws.cell(current_row, col_offset + c_idx, val)
                    cell.font = regular_font
                    cell.border = thin_border
                    cell.alignment = center_align if c_idx in (1, 2, 3, 4, 5) else left_align

                col_offset += 8
            current_row += 1

        # Строка ИТОГО
        col_offset = 1
        for d_str in week_dates:
            day_items = schedule_by_date.get(d_str, [])
            day_sum = sum(int(it.get("quantity", 0)) for it in day_items)
            cap = capacities.get(d_str, {}).get("capacity", 45)

            cell_lbl = ws.cell(current_row, col_offset, "ИТОГО:")
            cell_lbl.font = bold_font
            cell_lbl.fill = total_fill
            cell_lbl.alignment = Alignment(horizontal="right", vertical="center")

            cell_sum = ws.cell(current_row, col_offset + 3, f"{day_sum} / {cap}")
            cell_sum.font = bold_font
            cell_sum.fill = total_fill
            cell_sum.alignment = center_align

            for c_idx in [1, 2, 4, 5, 6]:
                c = ws.cell(current_row, col_offset + c_idx, "")
                c.fill = total_fill

            col_offset += 8

        current_row += 3  # Отступ перед следующей неделей

    # Автоподбор ширины колонок
    for c in range(1, ws.max_column + 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(c)].width = 13

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    filename = f"plan_{start_date}_{end_date}.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.get("/shop-monitor")
def get_shop_monitor_data(user: dict = Depends(get_current_user)):
    """Возвращает сгруппированные заказы и позиции для цехового терминала/монитора."""
    with db.get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT o.id, o.title, o.stage, o.invoice_num, o.contract_num,
                   o.launch_date, o.ready_date, o.ship_date, o.starting_shield_num,
                   COALESCE(NULLIF(o.client_name, ''), c.name, 'Без клиента') as client_name,
                   b.total_doors AS packing_total,
                   (SELECT COUNT(*) FROM label_batch_items i
                    WHERE i.batch_id = b.id AND i.packed_at IS NOT NULL) AS packed_doors
            FROM orders o
            LEFT JOIN clients c ON o.client_id = c.id AND c.company_code = 'fire_doors'
            LEFT JOIN label_batches b ON b.order_id = o.id AND b.company_code = o.company_code
            WHERE o.company_code = 'fire_doors'
              AND o.archived_at IS NULL
              AND o.stage IN ('approved', 'in_production', 'ready')
            ORDER BY 
              CASE o.stage 
                WHEN 'in_production' THEN 1 
                WHEN 'approved' THEN 2 
                WHEN 'ready' THEN 3 
                ELSE 4 
              END,
              COALESCE(o.ready_date, '9999-99-99') ASC,
              o.id DESC
        ''')
        orders = [dict(r) for r in cursor.fetchall()]

        if not orders:
            return {"ok": True, "orders": []}

        order_ids = [o["id"] for o in orders]
        placeholders = ",".join("?" * len(order_ids))
        cursor.execute(f'''
            SELECT oi.id, oi.order_id, oi.item_number, oi.door_description,
                   oi.client_marking, oi.width, oi.height, oi.panels, oi.quantity,
                   oi.params_json
            FROM order_items oi
            WHERE oi.order_id IN ({placeholders})
              AND oi.company_code = 'fire_doors'
            ORDER BY oi.order_id, oi.item_number ASC
        ''', order_ids)

        items_by_order = {}
        for r in cursor.fetchall():
            row_dict = dict(r)
            try:
                row_dict["params"] = json.loads(row_dict.get("params_json") or "{}")
            except Exception:
                row_dict["params"] = {}
            row_dict.pop("params_json", None)
            items_by_order.setdefault(row_dict["order_id"], []).append(row_dict)

        for o in orders:
            o["items"] = items_by_order.get(o["id"], [])
            o["total_doors"] = sum(it.get("quantity", 0) for it in o["items"])

        return {"ok": True, "orders": orders}

