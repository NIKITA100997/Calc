from urllib.parse import quote
"""
Роуты управления заказами (Orders) и позициями (Positions):
- Создание и редактирование заказов
- Добавление позиций дверей из калькулятора
- Согласование КП и установка производственных дат (запуск, готовность, отгрузка, шильды)
- Пакетная генерация всех документов (Сводное КП, Наряды на каждую дверь, Паспорта Word) в 1 ZIP-кликом
"""
import copy
import io
import json
import os
import sys
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel
import openpyxl
from openpyxl.styles import Alignment

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database as db
import calculator as calc
import naryad_generator as ng
import pasport_generator as pg
import label_generator as lg
from backend.auth import get_current_user, get_optional_user
from backend.services import materials_summary as ms

router = APIRouter(prefix="/api/orders", tags=["orders"])

KP_TEMPLATE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "Шаблоны",
    "КП шаблон новый.xlsx",
)
KP_SHEET_NAME = "КП"


class OrderCreateIn(BaseModel):
    title: str
    client_name: Optional[str] = None
    client_id: Optional[int] = None
    notes: Optional[str] = ""


class OrderUpdateIn(BaseModel):
    title: Optional[str] = None
    client_name: Optional[str] = None
    notes: Optional[str] = None
    stage: Optional[str] = None
    launch_date: Optional[str] = None
    ready_date: Optional[str] = None
    ship_date: Optional[str] = None
    invoice_num: Optional[str] = None
    starting_shield_num: Optional[str] = None
    contract_num: Optional[str] = None


class AddItemIn(BaseModel):
    params: Dict[str, Any]
    quantity: Optional[int] = 1
    unit_price: Optional[float] = None
    notes: Optional[str] = ""
    door_description: Optional[str] = None
    client_marking: Optional[str] = ""


class UpdateItemIn(BaseModel):
    params: Optional[Dict[str, Any]] = None
    quantity: Optional[int] = None
    unit_price: Optional[float] = None
    notes: Optional[str] = None
    door_description: Optional[str] = None
    client_marking: Optional[str] = None


class ItemTitleUpdate(BaseModel):
    item_id: int
    door_description: Optional[str] = None
    client_marking: Optional[str] = ""


class BatchItemTitlesIn(BaseModel):
    items: List[ItemTitleUpdate]


class ApproveOrderIn(BaseModel):
    launch_date: str
    ready_date: str
    ship_date: str
    invoice_num: str
    starting_shield_num: str
    contract_num: Optional[str] = None

class OrdersMaterialsIn(BaseModel):
    order_ids: List[int]


@router.post("/materials-summary")
def get_orders_materials_summary(data: OrdersMaterialsIn, current_user: dict = Depends(get_current_user)):
    """Рассчитывает суммарную потребность в материалах для выбранных заказов."""
    if not data.order_ids:
        raise HTTPException(status_code=400, detail="Выберите хотя бы один заказ")
    return ms.aggregate_materials_for_orders(data.order_ids)


@router.post("/materials-summary/export-xlsx")
def export_orders_materials_excel(data: OrdersMaterialsIn, current_user: dict = Depends(get_current_user)):
    """Генерирует и скачивает сводную ведомость потребности в материалах (XLSX)."""
    if not data.order_ids:
        raise HTTPException(status_code=400, detail="Выберите хотя бы один заказ")
    summary = ms.aggregate_materials_for_orders(data.order_ids)
    filepath = ms.generate_materials_summary_excel(summary)
    filename = os.path.basename(filepath)
    return FileResponse(
        filepath,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=filename,
    )


@router.get("")
def list_orders(stage: Optional[str] = None):
    """Список всех заказов со сводной информацией по позициям и суммам."""
    orders = db.get_orders(stage=stage)
    return {"orders": orders}


@router.post("")
def create_order(data: OrderCreateIn):
    """Создаёт новый заказ в статусе черновика ('new')."""
    client_id = data.client_id
    c_name = (data.client_name or "").trim() if hasattr(data.client_name, "trim") else (data.client_name or "").strip()

    if not client_id and c_name:
        # Ищем или создаём клиента
        existing = db.get_clients(search=c_name)
        if existing and existing[0].get("name", "").lower() == c_name.lower():
            client_id = existing[0]["id"]
        else:
            client_id = db.create_client(name=c_name)
    elif not client_id:
        existing = db.get_clients()
        client_id = existing[0]["id"] if existing else db.create_client(name="Розничный покупатель")

    order_id = db.create_order(
        client_id=client_id,
        title=data.title.strip() if data.title else f"Заказ от {datetime.now().strftime('%d.%m.%Y')}",
        notes=data.notes or "",
        user_id=None,
    )
    if c_name:
        db.update_order(order_id, client_name=c_name)

    return {"ok": True, "order_id": order_id}


@router.get("/{order_id}")
def get_order_details(order_id: int):
    """Возвращает карточку заказа, список всех дверей (позиций) и историю стадий."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    raw_items = db.get_order_items(order_id)
    items = []
    for it in raw_items:
        it_dict = dict(it)
        try:
            it_dict["params"] = json.loads(it_dict.get("params_json") or "{}")
        except Exception:
            it_dict["params"] = {}
        items.append(it_dict)

    history = db.get_order_stage_history(order_id)
    return {
        "order": order,
        "items": items,
        "history": history,
    }


@router.put("/{order_id}")
def update_order(order_id: int, data: OrderUpdateIn):
    """Обновляет метаданные заказа или статус."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    fields = {k: v for k, v in data.dict().items() if v is not None}
    if not fields:
        return {"ok": True}

    if "stage" in fields and fields["stage"] != order["stage"]:
        db.set_order_stage(order_id, fields["stage"])

    db.update_order(order_id, **fields)
    return {"ok": True}


@router.delete("/{order_id}")
def delete_order(order_id: int):
    """Удаляет заказ и все связанные позиции."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    db.delete_order(order_id)
    return {"ok": True}


@router.post("/{order_id}/items")
def add_door_to_order(order_id: int, data: AddItemIn):
    """Добавляет позицию двери из калькулятора в заказ."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    params = copy.deepcopy(data.params)
    # Производим расчет себестоимости и рекомендуемой цены
    try:
        res = calc.calculate_cost(params)
        total_cost = res.get("total_cost", 0)
        calc_selling = res.get("selling_price", 0)
    except Exception:
        total_cost = 0
        calc_selling = 0

    unit_price = data.unit_price if data.unit_price is not None else calc_selling
    panels = params.get("panels", 1)
    door_desc = pg.get_door_designation(params, include_dims=True)
    if panels == 2 and params.get("working_leaf_width"):
        door_desc += f" (раб. {params.get('working_leaf_width')})"

    item_id = db.add_order_item(order_id, {
        "door_description": data.door_description.strip() if data.door_description else door_desc,
        "client_marking": data.client_marking.strip() if data.client_marking else "",
        "width": params.get("width", 900),
        "height": params.get("height", 2100),
        "panels": panels,
        "quantity": data.quantity or 1,
        "total_cost": total_cost,
        "selling_price": unit_price,
        "notes": data.notes or "",
        "params": params,
    })

    return {"ok": True, "item_id": item_id}


@router.get("/{order_id}/items/{item_id}")
def get_order_item(order_id: int, item_id: int):
    """Возвращает данные конкретной позиции заказа для загрузки в калькулятор."""
    with db.get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM order_items WHERE id = ? AND order_id = ?", (item_id, order_id))
        row = cursor.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Позиция не найдена")
    it = dict(row)
    try:
        it["params"] = json.loads(it.get("params_json") or "{}")
    except Exception:
        it["params"] = {}
    return {"item": it}


@router.put("/{order_id}/items/{item_id}")
def update_door_item(order_id: int, item_id: int, data: UpdateItemIn):
    """Обновляет параметры двери, пересчитывает стоимость, обновляет количество, цену или маркировку."""
    item_data = {}
    if data.quantity is not None:
        item_data["quantity"] = data.quantity
    if data.unit_price is not None:
        item_data["unit_price"] = data.unit_price
    if data.notes is not None:
        item_data["notes"] = data.notes
    if data.door_description is not None:
        item_data["door_description"] = data.door_description
    if data.client_marking is not None:
        item_data["client_marking"] = data.client_marking

    if data.params is not None:
        params = copy.deepcopy(data.params)
        try:
            res = calc.calculate_cost(params)
            total_cost = res.get("total_cost", 0)
            calc_selling = res.get("selling_price", 0)
        except Exception:
            total_cost = 0
            calc_selling = 0

        item_data["params"] = params
        item_data["unit_cost"] = total_cost
        if data.unit_price is None:
            item_data["unit_price"] = calc_selling

        panels = params.get("panels", 1)
        item_data["width"] = params.get("width", 900)
        item_data["height"] = params.get("height", 2100)
        item_data["panels"] = panels

        if not data.door_description:
            door_desc = pg.get_door_designation(params, include_dims=True)
            if panels == 2 and params.get("working_leaf_width"):
                door_desc += f" (раб. {params.get('working_leaf_width')})"
            item_data["door_description"] = door_desc

    ok = db.update_order_item(item_id, item_data)
    if not ok:
        raise HTTPException(status_code=404, detail="Позиция не найдена")
    return {"ok": True}


@router.put("/{order_id}/items-titles")
def batch_update_order_items_titles(order_id: int, data: BatchItemTitlesIn):
    """Обновляет наименования и маркировки клиента для всех позиций заказа перед формированием КП."""
    for it in data.items:
        fields = {}
        if it.door_description is not None:
            fields["door_description"] = it.door_description.strip()
        if it.client_marking is not None:
            fields["client_marking"] = it.client_marking.strip()
        if fields:
            db.update_order_item(it.item_id, fields)
    return {"ok": True}


@router.delete("/{order_id}/items/{item_id}")
def delete_door_item(order_id: int, item_id: int):
    """Удаляет позицию из заказа."""
    ok = db.delete_order_item(item_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Позиция не найдена")
    return {"ok": True}


@router.post("/{order_id}/approve")
def approve_order(order_id: int, data: ApproveOrderIn):
    """
    Утверждает заказ клиентом и запускает в производство:
    - Сохраняет даты (запуск, готовность, отгрузка)
    - Сохраняет номер счёта и начальный номер шильды
    - Переводит статус в 'in_production'
    """
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    db.update_order(
        order_id,
        launch_date=data.launch_date,
        ready_date=data.ready_date,
        ship_date=data.ship_date,
        invoice_num=data.invoice_num,
        starting_shield_num=data.starting_shield_num,
        contract_num=data.contract_num or "",
        stage="in_production",
    )
    db.set_order_stage(order_id, "in_production")
    return {"ok": True}


def _build_order_kp_workbook(order: dict, items: list) -> openpyxl.Workbook:
    """Генерирует заполненную книгу Excel КП со всеми позициями заказа."""
    wb = openpyxl.load_workbook(KP_TEMPLATE_PATH, data_only=False)
    ws = wb[KP_SHEET_NAME] if KP_SHEET_NAME in wb.sheetnames else wb.active

    # Заполняем реквизиты шапки
    c_name = order.get("client_name") or order.get("client_display_name") or "Покупатель"
    inv_num = order.get("invoice_num") or f"З-{order['id']}"
    now_str = datetime.now().strftime("%d.%m.%Y")

    contract_info = f" (Договор: {order['contract_num']})" if order.get("contract_num") else ""
    ws["B7"] = f"№ {inv_num}{contract_info} от {now_str} г."
    ws["D9"] = c_name
    ws["D10"] = order.get("notes") or "Поставка противопожарных и металлических конструкций"

    # Проверяем: есть ли хотя бы у одной позиции пометка / маркировка клиента
    has_client_marking = any(bool((it.get("client_marking") or "").strip()) for it in items)

    if has_client_marking:
        ws.insert_cols(4)
        ws.column_dimensions['D'].width = 24
        ref_cell = ws['C11']
        header_cell = ws['D11']
        header_cell.value = "Маркировка / пометка\nклиента"
        header_cell.font = copy.copy(ref_cell.font)
        header_cell.fill = copy.copy(ref_cell.fill)
        header_cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        header_cell.border = copy.copy(ref_cell.border)
        ws.merge_cells('D11:D14')

    # Заполняем позиции (начиная со строки 15)
    start_row = 15
    for idx, it in enumerate(items):
        row = start_row + idx
        door_params = it.get("params") or {}
        qty = it.get("quantity", 1)
        price = it.get("unit_price", 0)
        sp = round(price)
        total_p = sp * qty

        panels = door_params.get("panels", it.get("panels", 1))
        cls_name = pg.get_door_designation(door_params, include_dims=True)
        box_t = door_params.get("box_metal_thickness") or door_params.get("metal_thickness", 1.2)
        leaf_t = door_params.get("leaf_metal_thickness") or door_params.get("metal_thickness", 1.2)

        our_title = it.get("door_description") or cls_name
        client_mark = (it.get("client_marking") or "").strip()

        # Наличник
        if door_params.get("with_nalichnik"):
            w_z = door_params.get("nalichnik_width_zamkovaya", 60)
            w_v = door_params.get("nalichnik_width_verhniy", 60)
            w_p = door_params.get("nalichnik_width_petlevaya", 60)
            nal_str = f"{w_z}/{w_v}/{w_p}"
            if door_params.get("has_nizhnik"):
                nal_str += f"/{door_params.get('nalichnik_width_nizhniy', 60)}"
            if door_params.get("nalichnik_zinc"):
                nal_str += " (оцинк.)"
        else:
            nal_str = "Без наличника"

        threshold_val = calc.THRESHOLD_LABELS.get(door_params.get("threshold"), "Стандартный")
        color_val = f"RAL {door_params.get('color_ral', '7035')}"

        has_glazing = door_params.get("glazing_type") and door_params.get("glazing_type") != "none"
        if has_glazing:
            glass_dim = f"{door_params.get('glass_width', 300)}×{door_params.get('glass_height', 500)}"
            glass_desc = str(door_params.get("glazing_type"))
        else:
            glass_dim = "Глухая"
            glass_desc = "—"

        lock_name = calc.LOCK_LABELS.get(door_params.get("lock"), str(door_params.get("lock", "Apecs 1900")))
        handle_name = calc.HANDLE_LABELS.get(door_params.get("handle"), str(door_params.get("handle", "Apecs H")))
        cyl_name = calc.CYLINDER_LABELS.get(door_params.get("cylinder"), str(door_params.get("cylinder", "к/к 40*40")))
        furn_str = f"{lock_name}, {handle_name}, {cyl_name}"
        closer_str = calc.CLOSER_LABELS.get(door_params.get("closer"), "Без доводчика")

        # Примечания
        notes_arr = []
        if door_params.get("vent_grilles", 0) > 0:
            notes_arr.append(f"Вент. решётка {door_params.get('vent_width_mm', 300)}×{door_params.get('vent_height_mm', 150)}")
        if it.get("notes"):
            notes_arr.append(it["notes"])
        notes_str = "; ".join(notes_arr) if notes_arr else "—"

        if has_client_marking:
            ws[f"B{row}"] = idx + 1
            ws[f"C{row}"] = our_title
            ws[f"D{row}"] = client_mark
            ws[f"E{row}"] = f"{box_t}/{leaf_t}"
            ws[f"F{row}"] = door_params.get("height", it.get("height", 2100))
            ws[f"G{row}"] = door_params.get("width", it.get("width", 900))
            ws[f"H{row}"] = door_params.get("working_leaf_width", "") if panels == 2 else ""
            ws[f"I{row}"] = "ДА" if door_params.get("opening") == "outer" else ""
            ws[f"J{row}"] = "ДА" if door_params.get("opening") == "inner" else ""
            ws[f"K{row}"] = "Правая" if door_params.get("opening_side") == "right" else "Левая"
            ws[f"M{row}"] = nal_str
            ws[f"N{row}"] = threshold_val
            ws[f"O{row}"] = color_val
            ws[f"P{row}"] = glass_dim
            ws[f"R{row}"] = glass_desc
            ws[f"S{row}"] = furn_str
            ws[f"T{row}"] = closer_str
            ws[f"U{row}"] = notes_str
            ws[f"V{row}"] = qty
            ws[f"W{row}"] = sp
            ws[f"X{row}"] = total_p
        else:
            ws[f"B{row}"] = idx + 1
            ws[f"C{row}"] = our_title
            ws[f"D{row}"] = f"{box_t}/{leaf_t}"
            ws[f"E{row}"] = door_params.get("height", it.get("height", 2100))
            ws[f"F{row}"] = door_params.get("width", it.get("width", 900))
            ws[f"G{row}"] = door_params.get("working_leaf_width", "") if panels == 2 else ""
            ws[f"H{row}"] = "ДА" if door_params.get("opening") == "outer" else ""
            ws[f"I{row}"] = "ДА" if door_params.get("opening") == "inner" else ""
            ws[f"J{row}"] = "Правая" if door_params.get("opening_side") == "right" else "Левая"
            ws[f"L{row}"] = nal_str
            ws[f"M{row}"] = threshold_val
            ws[f"N{row}"] = color_val
            ws[f"O{row}"] = glass_dim
            ws[f"Q{row}"] = glass_desc
            ws[f"R{row}"] = furn_str
            ws[f"S{row}"] = closer_str
            ws[f"T{row}"] = notes_str
            ws[f"U{row}"] = qty
            ws[f"V{row}"] = sp
            ws[f"W{row}"] = total_p

    # Очищаем неиспользованные шаблонные строки между последней позицией и строкой 26
    max_col_letter = "X" if has_client_marking else "W"
    col_letters = [openpyxl.utils.get_column_letter(c) for c in range(2, openpyxl.utils.column_index_from_string(max_col_letter) + 1)]
    for empty_r in range(start_row + len(items), 27):
        for col_letter in col_letters:
            cell = ws[f"{col_letter}{empty_r}"]
            if type(cell).__name__ != 'MergedCell':
                cell.value = None

    # Итог
    total_doors = sum(it.get("quantity", 1) for it in items)
    total_sum = sum(round(it.get("unit_price", 0)) * it.get("quantity", 1) for it in items)
    if has_client_marking:
        ws["V27"] = total_doors
        ws["X27"] = total_sum
    else:
        ws["U27"] = total_doors
        ws["W27"] = total_sum

    return wb


@router.get("/{order_id}/kp-excel")
def download_order_kp_excel(order_id: int):
    """Скачивает сводное коммерческое предложение (КП) в Excel на все позиции заказа."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    raw_items = db.get_order_items(order_id)
    items = []
    for it in raw_items:
        it_dict = dict(it)
        try:
            it_dict["params"] = json.loads(it_dict.get("params_json") or "{}")
        except Exception:
            it_dict["params"] = {}
        items.append(it_dict)

    wb = _build_order_kp_workbook(order, items)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    filename = f"КП_Заказ_{order.get('invoice_num') or order['id']}.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"}
    )


@router.get("/{order_id}/package-zip")
def download_order_documents_package(order_id: int):
    """
    Генерирует и скачивает единым ZIP-архивом полный комплект документов на заказ:
    - Сводное КП (Excel)
    - Папка 'Наряды/' с нарядом по эталону на каждую дверь партии (с серийными шильдами и датами)
    - Папка 'Паспорта/' с паспортом Word (.docx) на каждую дверь
    """
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    raw_items = db.get_order_items(order_id)
    if not raw_items:
        raise HTTPException(status_code=400, detail="В заказе нет ни одной позиции дверей")

    items = []
    for it in raw_items:
        it_dict = dict(it)
        try:
            it_dict["params"] = json.loads(it_dict.get("params_json") or "{}")
        except Exception:
            it_dict["params"] = {}
        items.append(it_dict)

    total_doors = sum(it.get("quantity", 1) for it in items)
    inv_num = order.get("invoice_num") or f"З-{order['id']}"
    ship_date_str = order.get("ship_date") or datetime.now().strftime("%d.%m.%Y")

    # Вычисляем начальный номер шильды
    start_shield_raw = (order.get("starting_shield_num") or "0001").strip()
    try:
        start_shield_num = int(start_shield_raw)
        has_numeric_shield = True
    except ValueError:
        has_numeric_shield = False

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zip_file:
        # 1. Сводное КП
        wb_kp = _build_order_kp_workbook(order, items)
        kp_buf = io.BytesIO()
        wb_kp.save(kp_buf)
        kp_filename = f"КП_{inv_num}.xlsx"
        zip_file.writestr(kp_filename, kp_buf.getvalue())

        # 2. Наряды и Паспорта на каждую единицу двери
        door_counter = 0
        for pos_idx, it in enumerate(items, 1):
            qty = it.get("quantity", 1)
            params = it.get("params") or {}

            for q in range(1, qty + 1):
                door_counter += 1
                if has_numeric_shield:
                    curr_shield = f"{start_shield_num + door_counter - 1:04d}"
                else:
                    curr_shield = f"{start_shield_raw}_{door_counter}"

                # Генерация наряда в Excel
                naryad_payload = {
                    "params": params,
                    "invoice": inv_num,
                    "ship_date": ship_date_str,
                    "order_qty": f"{door_counter}/{total_doors}",
                    "item_qty": f"{q}/{qty}",
                    "shilda_num": curr_shield,
                    "notes": it.get("notes") or order.get("notes") or "",
                    "editable": {
                        "door_type_text": it.get("door_description") or pg.get_door_designation(params, include_dims=False),
                    },
                }
                try:
                    naryad_file_path = ng.generate_naryad_excel(naryad_payload)
                    if os.path.exists(naryad_file_path):
                        with open(naryad_file_path, "rb") as nf:
                            zip_file.writestr(
                                f"Наряды/Наряд_Поз{pos_idx}_Дверь{door_counter}_Шильда_{curr_shield}.xlsx",
                                nf.read()
                            )
                except Exception as e:
                    print(f"Ошибка формирования наряда для двери {door_counter}: {e}")

                # Генерация паспорта в Word (.docx)
                try:
                    pas_date = datetime.now()
                    if ship_date_str:
                        try:
                            pas_date = datetime.strptime(ship_date_str, "%d.%m.%Y")
                        except Exception:
                            pass
                    pasport_file_path = pg.generate_pasport_word({
                        "params": params,
                        "factory_number": curr_shield,
                        "manufacture_date": pas_date,
                        "packaging_date": pas_date,
                    })
                    if os.path.exists(pasport_file_path):
                        with open(pasport_file_path, "rb") as pf:
                            zip_file.writestr(
                                f"Паспорта/Паспорт_Поз{pos_idx}_Дверь{door_counter}_Шильда_{curr_shield}.docx",
                                pf.read()
                            )
                except Exception as e:
                    print(f"Ошибка формирования паспорта для двери {door_counter}: {e}")

                # Генерация термоэтикетки для принтера Godex G500 (100x40 мм)
                try:
                    label_fields = lg.format_label_fields(
                        params,
                        order_num=inv_num,
                        door_num=curr_shield,
                    )
                    label_pdf_bytes = lg.generate_single_label_pdf(label_fields, orientation="horizontal")
                    zip_file.writestr(
                        f"Этикетки_100x40/Этикетка_Поз{pos_idx}_Дверь{door_counter}_Шильда_{curr_shield}.pdf",
                        label_pdf_bytes
                    )
                except Exception as e:
                    print(f"Ошибка формирования этикетки для двери {door_counter}: {e}")

    zip_buf.seek(0)
    zip_filename = f"Пакет_документов_Заказ_{inv_num}.zip"
    return Response(
        content=zip_buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(zip_filename)}"}
    )

@router.get("/{order_id}/items/{item_id}/naryad-excel")
def download_item_naryad_excel(order_id: int, item_id: int, door_index: int = Query(1, ge=1)):
    """Скачивает Excel-наряд для конкретной двери позиции заказа."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    raw_items = db.get_order_items(order_id)
    target_item = None
    prev_qty = 0
    total_doors = sum(it.get("quantity", 1) for it in raw_items)

    for it in raw_items:
        if it["id"] == item_id:
            target_item = dict(it)
            break
        prev_qty += it.get("quantity", 1)

    if not target_item:
        raise HTTPException(status_code=404, detail="Позиция не найдена")

    try:
        params = json.loads(target_item.get("params_json") or "{}")
    except Exception:
        params = {}

    qty = target_item.get("quantity", 1)
    d_idx = min(door_index, qty)
    door_counter = prev_qty + d_idx

    inv_num = order.get("invoice_num") or f"З-{order['id']}"
    ship_date_str = order.get("ship_date") or datetime.now().strftime("%d.%m.%Y")
    start_shield_raw = (order.get("starting_shield_num") or "0001").strip()
    try:
        start_shield_num = int(start_shield_raw)
        curr_shield = f"{start_shield_num + door_counter - 1:04d}"
    except ValueError:
        curr_shield = f"{start_shield_raw}_{door_counter}"

    naryad_payload = {
        "params": params,
        "invoice": inv_num,
        "ship_date": ship_date_str,
        "order_qty": f"{door_counter}/{total_doors}",
        "item_qty": f"{d_idx}/{qty}",
        "shilda_num": curr_shield,
        "notes": target_item.get("notes") or order.get("notes") or "",
        "editable": {
            "door_type_text": target_item.get("door_description") or pg.get_door_designation(params, include_dims=False),
        },
    }

    file_path = ng.generate_naryad_excel(naryad_payload)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=500, detail="Ошибка генерации файла наряда")

    with open(file_path, "rb") as f:
        file_bytes = f.read()

    filename = f"Наряд_Заказ{order_id}_Поз{target_item.get('item_number', 1)}_Дверь{d_idx}_Шильда_{curr_shield}.xlsx"
    return Response(
        content=file_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"}
    )


@router.get("/{order_id}/items/{item_id}/pasport-word")
def download_item_pasport_word(order_id: int, item_id: int, door_index: int = Query(1, ge=1)):
    """Скачивает Word-паспорт для конкретной двери позиции заказа."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    raw_items = db.get_order_items(order_id)
    target_item = None
    prev_qty = 0

    for it in raw_items:
        if it["id"] == item_id:
            target_item = dict(it)
            break
        prev_qty += it.get("quantity", 1)

    if not target_item:
        raise HTTPException(status_code=404, detail="Позиция не найдена")

    try:
        params = json.loads(target_item.get("params_json") or "{}")
    except Exception:
        params = {}

    qty = target_item.get("quantity", 1)
    d_idx = min(door_index, qty)
    door_counter = prev_qty + d_idx

    ship_date_str = order.get("ship_date") or datetime.now().strftime("%d.%m.%Y")
    start_shield_raw = (order.get("starting_shield_num") or "0001").strip()
    try:
        start_shield_num = int(start_shield_raw)
        curr_shield = f"{start_shield_num + door_counter - 1:04d}"
    except ValueError:
        curr_shield = f"{start_shield_raw}_{door_counter}"

    pas_date = datetime.now()
    if ship_date_str:
        try:
            pas_date = datetime.strptime(ship_date_str, "%d.%m.%Y")
        except Exception:
            pass

    file_path = pg.generate_pasport_word({
        "params": params,
        "factory_number": curr_shield,
        "manufacture_date": pas_date,
        "packaging_date": pas_date,
    })
    if not os.path.exists(file_path):
        raise HTTPException(status_code=500, detail="Ошибка генерации паспорта")

    with open(file_path, "rb") as f:
        file_bytes = f.read()

    filename = f"Паспорт_Заказ{order_id}_Поз{target_item.get('item_number', 1)}_Дверь{d_idx}_Шильда_{curr_shield}.docx"
    return Response(
        content=file_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"}
    )

