from urllib.parse import quote
"""
Роуты управления заказами (Orders) и позициями (Positions):
- Создание и редактирование заказов
- Добавление позиций дверей из калькулятора
- Согласование КП и установка производственных дат (запуск, готовность, отгрузка, шильды)
- Пакетная генерация всех документов (Сводное КП, Наряды на каждую дверь, Паспорта Word) в 1 ZIP-кликом
"""
import copy
import hashlib
import io
import json
import re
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
import door_scheme
import pasport_generator as pg
import label_generator as lg
from backend.auth import get_current_user, get_fire_company_user, get_optional_user
from backend.services import materials_summary as ms
from backend.services import packing_status
from backend.naryad_glazing import validate_glazing_position

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _naryad_scheme_image(params, item_id=None):
    """Схема полотна для наряда позиции заказа.

    Раньше заказные наряды собирались без scheme_image, поэтому схема полотна
    в них не попадала (в предпросмотре/редакторе наряда она есть). Смещения
    блоков берём те же, что сохраняет страница «Схема полотна» для позиции
    заказа (context order_item:<id>).

    Возвращает PIL.Image либо None, если построить не удалось: наряд без схемы
    лучше, чем ошибка 500 на весь заказ.
    """
    try:
        offsets = None
        if item_id:
            offsets = db.get_door_scheme_offsets(f"order_item:{item_id}") or None
        img, _ = door_scheme.render_scheme(params, offsets=offsets)
        return img
    except Exception as e:
        print("Не удалось построить схему полотна для наряда:", e)
        return None


def _naryad_number_range(start: int, qty: int) -> str:
    """Диапазон номеров нарядов по позиции заказа.

    Вторая цифра шапки наряда показывает номера нарядов всей строки позиции
    заказа: 1-3 для трёх дверей, 8 для одной двери.
    """
    start = int(start)
    qty = max(int(qty or 1), 1)
    end = start + qty - 1
    return str(start) if end <= start else f"{start}-{end}"


class NaryadPositionsIn(BaseModel):
    settings: Optional[Dict[str, Any]] = None
    settings_by_item_id: Optional[Dict[str, Dict[str, Any]]] = None

STAGE_TRANSITIONS = {
    "new": {"kp_sent", "cancelled"},
    "kp_sent": {"approved", "cancelled"},
    "approved": {"kp_sent", "in_production", "cancelled"},
    "in_production": {"ready", "cancelled"},
    "ready": {"shipped", "cancelled"},
    "shipped": set(),
    "cancelled": {"new"},
}

KP_TEMPLATE_BASE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "Шаблоны",
    "КП шаблон новый.xlsx",
)
KP_TEMPLATE_WITH_MARKING = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "Шаблоны",
    "КП шаблон с маркировкой.xlsx",
)
KP_TEMPLATE_PATH = KP_TEMPLATE_BASE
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
    markup_pct: Optional[float] = None
    markup_rub: Optional[float] = None
    notes: Optional[str] = ""
    door_description: Optional[str] = None
    client_marking: Optional[str] = ""


class UpdateItemIn(BaseModel):
    params: Optional[Dict[str, Any]] = None
    quantity: Optional[int] = None
    unit_price: Optional[float] = None
    base_unit_price: Optional[float] = None
    markup_pct: Optional[float] = None
    markup_rub: Optional[float] = None
    notes: Optional[str] = None
    door_description: Optional[str] = None
    client_marking: Optional[str] = None


class OrderPricingIn(BaseModel):
    markup_pct: Optional[float] = 0
    markup_rub: Optional[float] = 0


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


class AssigneeIn(BaseModel):
    assigned_to: Optional[int] = None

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
def list_orders(stage: Optional[str] = None, archived: bool = False):
    """Список всех заказов со сводной информацией по позициям и суммам."""
    orders = db.get_orders(stage=stage, archived=archived)
    return {"orders": orders}


@router.post("")
def create_order(data: OrderCreateIn, user: dict = Depends(get_current_user)):
    """Создаёт новый заказ в статусе черновика ('new')."""
    client_id = data.client_id
    c_name = (data.client_name or "").trim() if hasattr(data.client_name, "trim") else (data.client_name or "").strip()

    if client_id and not db.get_client(client_id):
        raise HTTPException(status_code=404, detail="Клиент не найден")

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
        user_id=user["id"] if user else None,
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
    current_hash = _order_kp_snapshot_hash(order, items)
    order["kp_is_stale"] = bool(order.get("kp_sent_hash") and order["kp_sent_hash"] != current_hash)
    order["kp_generation_stale"] = bool(order.get("kp_snapshot_hash") and order["kp_snapshot_hash"] != current_hash)
    order["kp_generated"] = bool(order.get("kp_snapshot_hash"))
    order["packing"] = db.get_order_packing_progress(order_id)

    # Статус печати и упаковки по каждой позиции: привязанные этикетки плюс старые
    # комплекты без привязки, которые сопоставляются по названию, размеру и цвету.
    legacy_labels = db.get_unlinked_label_items(order_id)
    packing_by_item = packing_status.item_packing_progress(
        raw_items,
        db.get_order_items_packing_progress(order_id),
        legacy_labels,
        db.get_user_names(
            row[key] for row in legacy_labels for key in ("last_printed_by", "packed_by")
        ),
    )
    for it_dict in items:
        it_dict["packing"] = packing_by_item.get(it_dict["id"])
    return {
        "order": order,
        "items": items,
        "history": history,
    }


@router.put("/{order_id}")
def update_order(order_id: int, data: OrderUpdateIn, user: dict = Depends(get_fire_company_user)):
    """Обновляет метаданные заказа или статус."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    fields = {k: v for k, v in data.dict().items() if v is not None}
    if not fields:
        return {"ok": True}

    stage_changed = "stage" in fields and fields["stage"] != order["stage"]
    if "stage" in fields and (stage_changed or fields["stage"] == "kp_sent"):
        target_stage = fields["stage"]
        role = user.get("company_role")
        if target_stage in ("new", "kp_sent", "approved", "in_production", "cancelled") and role not in ("manager", "admin", "director", "head_sales"):
            raise HTTPException(status_code=403, detail="Этот этап доступен менеджеру, администратору или руководителю")
        if target_stage in ("ready", "shipped") and role not in ("production", "admin", "director"):
            raise HTTPException(status_code=403, detail="Отметить готовность и отгрузку может производство или руководитель")
        if stage_changed and fields["stage"] not in STAGE_TRANSITIONS.get(order["stage"], set()):
            raise HTTPException(status_code=409, detail=f"Недопустимый переход: {order['stage']} → {fields['stage']}")
        if fields["stage"] in ("kp_sent", "approved"):
            current_items = db.get_order_items(order_id)
            for item in current_items:
                try:
                    item["params"] = json.loads(item.get("params_json") or "{}")
                except (TypeError, json.JSONDecodeError):
                    item["params"] = {}
            if not current_items:
                raise HTTPException(status_code=400, detail="Добавьте хотя бы одну позицию в заказ")
            current_hash = _order_kp_snapshot_hash(order, current_items)
            if not order.get("kp_snapshot_hash") or order["kp_snapshot_hash"] != current_hash:
                raise HTTPException(status_code=409, detail="Сформируйте актуальное КП перед передачей заказа на следующий этап")
            if fields["stage"] == "approved" and order.get("kp_sent_hash") != current_hash:
                raise HTTPException(status_code=409, detail="Отметьте отправку актуального КП клиенту перед подтверждением заказа")
            if fields["stage"] == "kp_sent":
                db.update_order(order_id, kp_sent_hash=current_hash)
        db.set_order_stage(order_id, fields["stage"], user_id=user["id"])

    db.update_order(order_id, **fields)
    return {"ok": True}


@router.put("/{order_id}/assignee")
def set_order_assignee(order_id: int, data: AssigneeIn, user: dict = Depends(get_fire_company_user)):
    if not db.get_order(order_id):
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if data.assigned_to is not None:
        if not db.get_user_by_id(data.assigned_to):
            raise HTTPException(status_code=404, detail="Пользователь не найден")
        if not db.get_user_company_access(data.assigned_to, db.FIRE_COMPANY_CODE):
            raise HTTPException(status_code=400, detail="Назначить заказ можно только сотруднику контура ПП")
    db.update_order(order_id, assigned_to=data.assigned_to)
    return {"ok": True, "assigned_to": data.assigned_to}


@router.delete("/{order_id}")
def delete_order(order_id: int):
    """Удаляет заказ и все связанные позиции."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    db.delete_order(order_id)
    return {"ok": True}


@router.post("/{order_id}/archive")
def archive_order(order_id: int, user: dict = Depends(get_fire_company_user)):
    if not db.get_order(order_id):
        raise HTTPException(status_code=404, detail="Заказ не найден")
    db.set_order_archived(order_id, True, user["id"])
    return {"ok": True, "archived": True}


@router.post("/{order_id}/restore")
def restore_order(order_id: int, user: dict = Depends(get_fire_company_user)):
    if not db.get_order(order_id):
        raise HTTPException(status_code=404, detail="Заказ не найден")
    db.set_order_archived(order_id, False, user["id"])
    return {"ok": True, "archived": False}


@router.post("/{order_id}/items")
def add_door_to_order(order_id: int, data: AddItemIn):
    """Добавляет позицию двери из калькулятора в заказ."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    params = copy.deepcopy(data.params)
    if params.get("calc_kind") in db.ENTRANCE_INTERIOR_CALC_KINDS:
        raise HTTPException(status_code=403, detail="Этот заказ принадлежит контуру противопожарных дверей")
    # Производим расчет себестоимости и рекомендуемой цены
    try:
        res = calc.calculate_cost(params)
        total_cost = res.get("total_cost", 0)
        calc_selling = res.get("selling_price", 0)
    except Exception:
        total_cost = 0
        calc_selling = 0

    # unit_price в запросе — цена ДО наценок (из расчёта или вписанная вручную);
    # наценка/скидка позиции и заказа применяется поверх неё.
    base_unit_price = data.unit_price if data.unit_price is not None else calc_selling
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
        "base_unit_price": base_unit_price,
        "markup_pct": data.markup_pct or 0,
        "markup_rub": data.markup_rub or 0,
        "notes": data.notes or "",
        "params": params,
    })

    return {"ok": True, "item_id": item_id}


@router.get("/{order_id}/items/{item_id}")
def get_order_item(order_id: int, item_id: int):
    """Возвращает данные конкретной позиции заказа для загрузки в калькулятор."""
    with db.get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT oi.* FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            WHERE oi.id = ? AND oi.order_id = ?
              AND oi.company_code = 'fire_doors' AND o.company_code = 'fire_doors'
        ''', (item_id, order_id))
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
        item_data["base_unit_price"] = data.unit_price
    if data.base_unit_price is not None:
        item_data["base_unit_price"] = data.base_unit_price
    if data.markup_pct is not None:
        item_data["markup_pct"] = data.markup_pct
    if data.markup_rub is not None:
        item_data["markup_rub"] = data.markup_rub
    if data.notes is not None:
        item_data["notes"] = data.notes
    if data.door_description is not None:
        item_data["door_description"] = data.door_description
    if data.client_marking is not None:
        item_data["client_marking"] = data.client_marking

    if data.params is not None:
        params = copy.deepcopy(data.params)
        if params.get("calc_kind") in db.ENTRANCE_INTERIOR_CALC_KINDS:
            raise HTTPException(status_code=403, detail="Этот заказ принадлежит контуру противопожарных дверей")
        try:
            res = calc.calculate_cost(params)
            total_cost = res.get("total_cost", 0)
            calc_selling = res.get("selling_price", 0)
        except Exception:
            total_cost = 0
            calc_selling = 0

        item_data["params"] = params
        item_data["unit_cost"] = total_cost
        if data.unit_price is None and data.base_unit_price is None:
            item_data["base_unit_price"] = calc_selling

        panels = params.get("panels", 1)
        item_data["width"] = params.get("width", 900)
        item_data["height"] = params.get("height", 2100)
        item_data["panels"] = panels

        if not data.door_description:
            door_desc = pg.get_door_designation(params, include_dims=True)
            if panels == 2 and params.get("working_leaf_width"):
                door_desc += f" (раб. {params.get('working_leaf_width')})"
            item_data["door_description"] = door_desc

    ok = db.update_order_item(item_id, item_data, order_id=order_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Позиция не найдена")
    return {"ok": True}


@router.put("/{order_id}/pricing")
def update_order_pricing(order_id: int, data: OrderPricingIn, user: dict = Depends(get_current_user)):
    """Наценка/скидка по заказу в целом: процент и рубли на весь заказ.

    Пересчитывает цены всех дверей заказа — наценка/скидка распределяется
    пропорционально сумме позиции (цена × количество) поверх индивидуальных
    наценок. Хранится в заказе, поэтому применяется и к новым дверям.
    """
    if not db.get_order(order_id):
        raise HTTPException(status_code=404, detail="Заказ не найден")
    db.set_order_pricing(order_id, markup_pct=data.markup_pct or 0, markup_rub=data.markup_rub or 0)
    return {"ok": True}


@router.put("/{order_id}/items-titles")
def batch_update_order_items_titles(order_id: int, data: BatchItemTitlesIn):
    """Обновляет наименования и маркировки клиента для всех позиций заказа перед формированием КП."""
    if not db.get_order(order_id):
        raise HTTPException(status_code=404, detail="Заказ не найден")
    allowed_item_ids = {item["id"] for item in db.get_order_items(order_id)}
    if any(item.item_id not in allowed_item_ids for item in data.items):
        raise HTTPException(status_code=404, detail="Одна или несколько позиций не найдены в этом заказе")
    for it in data.items:
        fields = {}
        if it.door_description is not None:
            fields["door_description"] = it.door_description.strip()
        if it.client_marking is not None:
            fields["client_marking"] = it.client_marking.strip()
        if fields:
            db.update_order_item(it.item_id, fields, order_id=order_id)
    return {"ok": True}


@router.delete("/{order_id}/items/{item_id}")
def delete_door_item(order_id: int, item_id: int):
    """Удаляет позицию из заказа."""
    ok = db.delete_order_item(item_id, order_id=order_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Позиция не найдена")
    return {"ok": True}


def validate_production_launch(order, items, *, invoice_num, launch_date, ready_date, ship_date, user, require_dates=True):
    if user.get("company_role") not in ("manager", "admin", "director", "head_sales"):
        raise HTTPException(status_code=403, detail="Передать заказ в производство может менеджер или руководитель")

    if not items:
        raise HTTPException(status_code=400, detail="Добавьте хотя бы одну позицию перед передачей заказа в производство")
    if order.get("stage") not in ("approved", "in_production", "ready", "shipped"):
        raise HTTPException(status_code=409, detail="Сначала отправьте актуальное КП и подтвердите согласование заказа")
    if order.get("stage") == "approved":
        approved_items = [dict(item) for item in items]
        for item in approved_items:
            try:
                item["params"] = json.loads(item.get("params_json") or "{}")
            except (TypeError, json.JSONDecodeError):
                item["params"] = {}
        current_hash = _order_kp_snapshot_hash(order, approved_items)
        if not order.get("kp_snapshot_hash") or order["kp_snapshot_hash"] != current_hash or order.get("kp_sent_hash") != current_hash:
            raise HTTPException(status_code=409, detail="После изменения заказа сформируйте актуальное КП и повторно подтвердите согласование")
    if not (invoice_num or "").strip():
        raise HTTPException(status_code=400, detail="Укажите номер счёта")
    raw_dates = [launch_date, ready_date, ship_date]
    if require_dates and any(not (value or "").strip() for value in raw_dates):
        raise HTTPException(status_code=400, detail="Укажите даты запуска, готовности и отгрузки")

    def parse_order_date(value: str):
        for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(value.strip(), fmt).date()
            except ValueError:
                pass
        raise HTTPException(status_code=400, detail="Проверьте формат дат: используйте ДД.ММ.ГГГГ")

    launch, ready, ship = [parse_order_date(value) if (value or "").strip() else None for value in raw_dates]
    if launch and ready and launch > ready:
        raise HTTPException(status_code=400, detail="Дата готовности должна быть не раньше даты запуска")
    if ready and ship and ready > ship:
        raise HTTPException(status_code=400, detail="Дата отгрузки должна быть не раньше даты готовности")
    if launch and ship and launch > ship:
        raise HTTPException(status_code=400, detail="Дата отгрузки должна быть не раньше даты запуска")


@router.post("/{order_id}/approve")
def approve_order(order_id: int, data: ApproveOrderIn, user: dict = Depends(get_fire_company_user)):
    """Запускает согласованный заказ и сохраняет производственные реквизиты."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    validate_production_launch(
        order, db.get_order_items(order_id), invoice_num=data.invoice_num,
        launch_date=data.launch_date, ready_date=data.ready_date, ship_date=data.ship_date, user=user,
    )
    next_stage = order.get("stage") if order.get("stage") in ("ready", "shipped") else "in_production"
    db.update_order(
        order_id,
        launch_date=data.launch_date,
        ready_date=data.ready_date,
        ship_date=data.ship_date,
        invoice_num=data.invoice_num,
        starting_shield_num=data.starting_shield_num,
        contract_num=data.contract_num or "",
        stage=next_stage,
    )
    if next_stage != order.get("stage"):
        db.set_order_stage(order_id, next_stage, user_id=user["id"])
    return {"ok": True}


def _build_order_kp_workbook(order: dict, items: list) -> openpyxl.Workbook:
    """
    Генерирует заполненную книгу Excel КП со всеми позициями заказа.
    Выбирает подходящий шаблон:
      - 'КП шаблон с маркировкой.xlsx' (23 колонки), если хотя бы у одной позиции есть маркировка клиента.
      - 'КП шаблон новый.xlsx' (22 колонки), если маркировок нет (базовый компактный вид).
    """
    has_client_marking = any(bool((it.get("client_marking") or "").strip()) for it in items)
    template_path = KP_TEMPLATE_WITH_MARKING if has_client_marking else KP_TEMPLATE_BASE

    wb = openpyxl.load_workbook(template_path, data_only=False)
    ws = wb[KP_SHEET_NAME] if KP_SHEET_NAME in wb.sheetnames else wb.active

    # Заполняем реквизиты шапки (строки 2-8)
    c_name = order.get("client_name") or order.get("client_display_name") or "Покупатель"
    inv_num = order.get("invoice_num") or f"З-{order['id']}"
    now_str = datetime.now().strftime("%d.%m.%Y")
    contract_info = f" (Договор: {order['contract_num']})" if order.get("contract_num") else ""

    # B2: Заголовок КП
    ws["B2"] = f"Коммерческое предложение № {inv_num}{contract_info} от {now_str} г."

    # B6: Покупатель
    ws["B6"] = f"Покупатель: {c_name}"

    # B7: Примечание к заказу (если есть)
    if order.get("notes"):
        ws["B7"] = f"Основание / Примечание: {order['notes']}"

    start_row = 15
    items_count = len(items)

    # Если позиций больше 12 (встроенный лимит шаблона), добавляем строки перед ИТОГО (строка 27)
    if items_count > 12:
        extra = items_count - 12
        ws.insert_rows(27, amount=extra)
        side_cols = ("K", "L") if has_client_marking else ("J", "K")
        max_c = 23 if has_client_marking else 22
        for i in range(extra):
            r = 27 + i
            for c in range(2, max_c + 1):
                cl = openpyxl.utils.get_column_letter(c)
                src_cell = ws[f"{cl}26"]
                dst_cell = ws[f"{cl}{r}"]
                dst_cell.font = copy.copy(src_cell.font)
                dst_cell.fill = copy.copy(src_cell.fill)
                dst_cell.border = copy.copy(src_cell.border)
                dst_cell.alignment = copy.copy(src_cell.alignment)
                dst_cell.number_format = src_cell.number_format
            ws.merge_cells(f"{side_cols[0]}{r}:{side_cols[1]}{r}")
        total_row = 27 + extra
    else:
        total_row = 27

    # Заполняем позиции
    for idx, it in enumerate(items):
        row = start_row + idx
        door_params = it.get("params") or {}
        qty = it.get("quantity", 1)
        sp = round(it.get("unit_price", 0))

        panels = door_params.get("panels", it.get("panels", 1))
        cls_name = pg.get_door_designation(door_params, include_dims=False)
        box_t = float(door_params.get("box_metal_thickness") or door_params.get("metal_thickness", 1.2))
        leaf_t = float(door_params.get("leaf_metal_thickness") or door_params.get("metal_thickness", 1.2))
        mt_str = f"{box_t:.1f}/{leaf_t:.1f}".replace(".", ",")

        raw_desc = (it.get("door_description") or "").strip()
        # Убираем габаритные размеры из названия, так как они вынесены в отдельные столбцы
        clean_desc = re.sub(r'[-\s]?\d{3,4}\s*[xх✕×]\s*\d{3,4}(?:\s*\(.*?\))?$', '', raw_desc).strip()
        our_title = clean_desc or cls_name
        client_mark = (it.get("client_marking") or "").strip()

        # Наличник
        if door_params.get("with_nalichnik"):
            w_z = door_params.get("nalichnik_width_zamkovaya", 60)
            w_v = door_params.get("nalichnik_width_verhniy", 60)
            w_p = door_params.get("nalichnik_width_petlevaya", 60)
            nal_str = f"Сверху {w_v} Правый {w_z} Левый {w_p}"
            if door_params.get("has_nizhnik"):
                nal_str += f" Низ {door_params.get('nalichnik_width_nizhniy', 60)}"
            if door_params.get("nalichnik_zinc"):
                nal_str += " (оцинк.)"
        else:
            nal_str = "Без наличника"

        threshold_val = calc.THRESHOLD_LABELS.get(door_params.get("threshold"), "стандартный").lower()
        color_val = f"RAL {door_params.get('color_ral', '7035')}"

        glazing_type = door_params.get("glazing_type", "none")
        if glazing_type and glazing_type != "none":
            gw = door_params.get("glass_width", 300)
            gh = door_params.get("glass_height", 500)
            glass_dim1 = f"{gw}×{gh}"
            glass_desc = str(glazing_type)
        else:
            glass_dim1 = None
            glass_desc = None

        glazing2_type = door_params.get("glazing2_type", "none") if panels == 2 else "none"
        if glazing2_type and glazing2_type != "none":
            g2w = door_params.get("glass2_width", 300)
            g2h = door_params.get("glass2_height", 500)
            glass_dim2 = f"{g2w}×{g2h}"
        else:
            glass_dim2 = None

        lock_name = calc.LOCK_LABELS.get(door_params.get("lock"), str(door_params.get("lock", "Apecs 1900")))
        handle_name = calc.HANDLE_LABELS.get(door_params.get("handle"), str(door_params.get("handle", "Apecs H")))
        cyl_name = calc.CYLINDER_LABELS.get(door_params.get("cylinder"), str(door_params.get("cylinder", "к/к 40*40")))
        furn_str = f"{lock_name}, {handle_name}, {cyl_name}"

        closer = door_params.get("closer", "none")
        closer_str = "нет" if closer == "none" else calc.CLOSER_LABELS.get(closer, "навесной").lower()

        # Примечания
        notes_arr = []
        if door_params.get("vent_grilles", 0) > 0:
            notes_arr.append(f"Вент. решётка {door_params.get('vent_width_mm', 300)}×{door_params.get('vent_height_mm', 150)}")
        if it.get("notes"):
            notes_arr.append(it["notes"])
        notes_str = "; ".join(notes_arr) if notes_arr else "монтажные уши в комплекте"

        h_val = door_params.get("height", it.get("height", 2100))
        w_val = door_params.get("width", it.get("width", 900))
        w_leaf = door_params.get("working_leaf_width", "") if panels == 2 else None
        pos_outer = "ДА" if door_params.get("opening") == "outer" else None
        pos_inner = "ДА" if door_params.get("opening") == "inner" else None
        side_val = "правая" if door_params.get("opening_side") == "right" else "левая"

        if has_client_marking:
            ws[f"B{row}"] = idx + 1
            ws[f"C{row}"] = our_title
            ws[f"D{row}"] = client_mark
            ws[f"E{row}"] = mt_str
            ws[f"F{row}"] = h_val
            ws[f"G{row}"] = w_val
            ws[f"H{row}"] = w_leaf
            ws[f"I{row}"] = pos_outer
            ws[f"J{row}"] = pos_inner
            ws[f"K{row}"] = side_val
            ws[f"M{row}"] = nal_str
            ws[f"N{row}"] = threshold_val
            ws[f"O{row}"] = color_val
            ws[f"P{row}"] = glass_dim1
            ws[f"Q{row}"] = glass_dim2
            ws[f"R{row}"] = furn_str
            ws[f"S{row}"] = closer_str
            ws[f"T{row}"] = notes_str
            ws[f"U{row}"] = qty
            ws[f"V{row}"] = sp
            ws[f"W{row}"] = f"=U{row}*V{row}"
        else:
            ws[f"B{row}"] = idx + 1
            ws[f"C{row}"] = our_title
            ws[f"D{row}"] = mt_str
            ws[f"E{row}"] = h_val
            ws[f"F{row}"] = w_val
            ws[f"G{row}"] = w_leaf
            ws[f"H{row}"] = pos_outer
            ws[f"I{row}"] = pos_inner
            ws[f"J{row}"] = side_val
            ws[f"L{row}"] = nal_str
            ws[f"M{row}"] = threshold_val
            ws[f"N{row}"] = color_val
            ws[f"O{row}"] = glass_dim1
            ws[f"P{row}"] = glass_dim2
            ws[f"Q{row}"] = furn_str
            ws[f"R{row}"] = closer_str
            ws[f"S{row}"] = notes_str
            ws[f"T{row}"] = qty
            ws[f"U{row}"] = sp
            ws[f"V{row}"] = f"=T{row}*U{row}"

    # Очищаем неиспользованные встроенные шаблонные строки (от 15 + items_count до total_row - 1)
    max_c = 23 if has_client_marking else 22
    for empty_r in range(start_row + items_count, total_row):
        for c in range(2, max_c + 1):
            cl = openpyxl.utils.get_column_letter(c)
            cell = ws[f"{cl}{empty_r}"]
            if type(cell).__name__ != "MergedCell":
                cell.value = None

    # Формулы ИТОГО в total_row
    last_r = max(start_row + items_count - 1, start_row)
    if has_client_marking:
        ws[f"U{total_row}"] = f"=SUM(U15:U{last_r})"
        ws[f"W{total_row}"] = f"=SUM(W15:W{last_r})"
    else:
        ws[f"T{total_row}"] = f"=SUM(T15:T{last_r})"
        ws[f"V{total_row}"] = f"=SUM(V15:V{last_r})"

    return wb


def _order_kp_snapshot_hash(order: dict, items: list) -> str:
    """Хэш значимых для КП полей, чтобы показывать менеджеру устаревший документ."""
    snapshot = {
        "client": order.get("client_name") or order.get("client_display_name"),
        "title": order.get("title"), "notes": order.get("notes"),
        "invoice_num": order.get("invoice_num"), "contract_num": order.get("contract_num"),
        "items": [{k: item.get(k) for k in ("item_number", "door_description", "client_marking", "width", "height", "panels", "quantity", "unit_price", "total_price", "params")}
                  for item in items],
    }
    raw = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _record_order_kp_snapshot(order: dict, items: list) -> None:
    db.update_order(order["id"], kp_snapshot_hash=_order_kp_snapshot_hash(order, items), kp_generated_at=datetime.now().isoformat(timespec="seconds"))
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
    _record_order_kp_snapshot(order, items)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)

    filename = f"КП_Заказ_{order.get('invoice_num') or order['id']}.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"}
    )


@router.api_route("/{order_id}/package-zip", methods=["GET", "POST"])
def download_order_documents_package(order_id: int, payload: Optional[NaryadPositionsIn] = None):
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
        if payload and payload.settings_by_item_id:
            it_dict["params"].update(payload.settings_by_item_id.get(str(it_dict.get("id")), {}))
        try:
            validate_glazing_position(it_dict["params"])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Позиция {it_dict.get('item_number', '?')}: {exc}")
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
        _record_order_kp_snapshot(order, items)
        kp_buf = io.BytesIO()
        wb_kp.save(kp_buf)
        kp_filename = f"КП_{inv_num}.xlsx"
        zip_file.writestr(kp_filename, kp_buf.getvalue())

        # 2. Наряды и Паспорта на каждую единицу двери
        door_counter = 0
        for pos_idx, it in enumerate(items, 1):
            qty = it.get("quantity", 1)
            params = it.get("params") or {}
            scheme_img = _naryad_scheme_image(params, it.get("id"))
            # Номера нарядов этой позиции (сквозные по заказу) — диапазон 1-3.
            pos_range = _naryad_number_range(door_counter + 1, qty)

            for q in range(1, qty + 1):
                door_counter += 1
                if has_numeric_shield:
                    curr_shield = f"{start_shield_num + door_counter - 1:04d}"
                else:
                    curr_shield = f"{start_shield_raw}_{door_counter}"

                # Генерация наряда в Excel
                naryad_payload = {
                    "params": params,
                    "scheme_image": scheme_img,
                    "invoice": inv_num,
                    "ship_date": ship_date_str,
                    "order_qty": f"{door_counter}/{total_doors}",
                    # Вторая цифра шапки (НО наряда) — диапазон номеров нарядов
                    # этой позиции по заказу: 1-3, 4-7, 8, 9-10.
                    "h3_door_number": pos_range,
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


@router.api_route("/{order_id}/naryads-zip", methods=["GET", "POST"])
def download_order_naryads_zip(order_id: int, payload: Optional[NaryadPositionsIn] = None):
    """Скачивает ZIP-архив со всеми нарядами на производство заказа."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    raw_items = db.get_order_items(order_id)
    if not raw_items:
        raise HTTPException(status_code=400, detail="В заказе нет позиций")

    items = []
    for it in raw_items:
        it_dict = dict(it)
        try:
            it_dict["params"] = json.loads(it_dict.get("params_json") or "{}")
        except Exception:
            it_dict["params"] = {}
        if payload and payload.settings_by_item_id:
            settings = payload.settings_by_item_id.get(str(it_dict.get("id")), {})
            it_dict["params"].update(settings)
        try:
            validate_glazing_position(it_dict["params"])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Позиция {it_dict.get('item_number', '?')}: {exc}")
        items.append(it_dict)

    total_doors = sum(it.get("quantity", 1) for it in items)
    inv_num = order.get("invoice_num") or f"З-{order['id']}"
    ship_date_str = order.get("ship_date") or datetime.now().strftime("%d.%m.%Y")
    start_shield_raw = (order.get("starting_shield_num") or "0001").strip()
    try:
        start_shield_num = int(start_shield_raw)
        has_num = True
    except ValueError:
        has_num = False

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        door_counter = 0
        for pos_idx, it in enumerate(items, 1):
            qty = it.get("quantity", 1)
            params = it.get("params") or {}
            scheme_img = _naryad_scheme_image(params, it.get("id"))
            # Номера нарядов этой позиции (сквозные по заказу) — диапазон 1-3.
            pos_range = _naryad_number_range(door_counter + 1, qty)
            for q in range(1, qty + 1):
                door_counter += 1
                curr_shield = f"{start_shield_num + door_counter - 1:04d}" if has_num else f"{start_shield_raw}_{door_counter}"
                naryad_payload = {
                    "params": params,
                    "scheme_image": scheme_img,
                    "invoice": inv_num,
                    "ship_date": ship_date_str,
                    "order_qty": f"{door_counter}/{total_doors}",
                    # Вторая цифра шапки (НО наряда) — диапазон номеров нарядов
                    # этой позиции по заказу: 1-3, 4-7, 8, 9-10.
                    "h3_door_number": pos_range,
                    "item_qty": f"{q}/{qty}",
                    "shilda_num": curr_shield,
                    "notes": it.get("notes") or order.get("notes") or "",
                    "editable": {
                        "door_type_text": it.get("door_description") or pg.get_door_designation(params, include_dims=False),
                    },
                }
                try:
                    path = ng.generate_naryad_excel(naryad_payload)
                    if os.path.exists(path):
                        with open(path, "rb") as f:
                            zf.writestr(f"Наряд_Поз{pos_idx}_Дверь{door_counter}_Шильда_{curr_shield}.xlsx", f.read())
                except Exception as e:
                    print(f"Ошибка формирования наряда {door_counter}: {e}")

    zip_buf.seek(0)
    zip_name = f"Наряды_Заказ_{inv_num}.zip"
    return Response(
        content=zip_buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(zip_name)}"}
    )


@router.get("/{order_id}/pasports-zip")
def download_order_pasports_zip(order_id: int):
    """Скачивает ZIP-архив со всеми паспортами качества (.docx) заказа."""
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    raw_items = db.get_order_items(order_id)
    if not raw_items:
        raise HTTPException(status_code=400, detail="В заказе нет позиций")

    items = []
    for it in raw_items:
        it_dict = dict(it)
        try:
            it_dict["params"] = json.loads(it_dict.get("params_json") or "{}")
        except Exception:
            it_dict["params"] = {}
        items.append(it_dict)

    inv_num = order.get("invoice_num") or f"З-{order['id']}"
    ship_date_str = order.get("ship_date") or datetime.now().strftime("%d.%m.%Y")
    pas_date = datetime.now()
    if ship_date_str:
        try:
            pas_date = datetime.strptime(ship_date_str, "%d.%m.%Y")
        except Exception:
            pass

    start_shield_raw = (order.get("starting_shield_num") or "0001").strip()
    try:
        start_shield_num = int(start_shield_raw)
        has_num = True
    except ValueError:
        has_num = False

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        door_counter = 0
        for pos_idx, it in enumerate(items, 1):
            qty = it.get("quantity", 1)
            params = it.get("params") or {}
            for q in range(1, qty + 1):
                door_counter += 1
                curr_shield = f"{start_shield_num + door_counter - 1:04d}" if has_num else f"{start_shield_raw}_{door_counter}"
                try:
                    path = pg.generate_pasport_word({
                        "params": params,
                        "factory_number": curr_shield,
                        "manufacture_date": pas_date,
                        "packaging_date": pas_date,
                    })
                    if os.path.exists(path):
                        with open(path, "rb") as f:
                            zf.writestr(f"Паспорт_Поз{pos_idx}_Дверь{door_counter}_Шильда_{curr_shield}.docx", f.read())
                except Exception as e:
                    print(f"Ошибка формирования паспорта {door_counter}: {e}")

    zip_buf.seek(0)
    zip_name = f"Паспорта_Заказ_{inv_num}.zip"
    return Response(
        content=zip_buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(zip_name)}"}
    )

@router.api_route("/{order_id}/items/{item_id}/naryad-excel", methods=["GET", "POST"])
def download_item_naryad_excel(order_id: int, item_id: int, door_index: int = Query(1, ge=1), payload: Optional[NaryadPositionsIn] = None):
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
    if payload and payload.settings:
        params.update(payload.settings)
    # Зеркалирование остекления второй створки — как в naryad.py (иначе наряд
    # из заказа показывал бы доп. створку не так, как предпросмотр/расчёт).
    calc.mirror_second_leaf_glazing(params)
    try:
        validate_glazing_position(params)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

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

    scheme_img = _naryad_scheme_image(params, target_item.get("id"))

    naryad_payload = {
        "params": params,
        "scheme_image": scheme_img,
        "invoice": inv_num,
        "ship_date": ship_date_str,
        "order_qty": f"{door_counter}/{total_doors}",
        # Вторая цифра шапки (НО наряда) — диапазон номеров нарядов этой позиции.
        "h3_door_number": _naryad_number_range(prev_qty + 1, qty),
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

