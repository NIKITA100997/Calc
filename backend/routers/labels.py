"""
Роуты генерации термоэтикеток 100x80 мм для принтера Godex G500:
- Предпросмотр этикетки (PNG dataUrl) с возможностью ручного редактирования всех полей
- Скачивание PDF / PNG для конкретной двери или позиции с маркировкой клиента
- Пакетное скачивание всех этикеток партии/заказа (многостраничный PDF)
"""

import base64
import hashlib
import json
import os
import re
import sys
from collections import Counter
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import database as db
import label_generator as lg
from backend.auth import get_fire_company_user, get_optional_user
from backend.routers.orders import validate_production_launch
from backend.services import assembly_godex
from backend.services.specification_labels import parse_specification, preview_specification

router = APIRouter(prefix="/api/labels", tags=["labels"])

LABEL_PNG_REVISION = "thermal-8dots-v1"


def _assembly_group(item: dict, items: list[dict]) -> list[dict]:
    number = item["door_num"].strip().casefold()
    same_number = [entry for entry in items if entry["door_num"].strip().casefold() == number]
    doors = [entry for entry in same_number if not lg.is_transom_label(entry["fields"])]
    if len(doors) != 1:
        return [item]
    return [doors[0], *(entry for entry in same_number if lg.is_transom_label(entry["fields"]))]


def _assembly_pages(group: list[dict]) -> list[dict]:
    first, *transoms = group
    return [first["fields"]] * (1 if lg.is_transom_label(first["fields"]) else 2) + [
        entry["fields"] for entry in transoms
    ]


def _label_revision(fields: dict | list[dict], orientation: str, format: str = "png") -> str:
    version = "vector-pdf-v3" if format == "pdf" else LABEL_PNG_REVISION
    content = json.dumps([version, orientation, fields], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _packing_key(fields: dict) -> tuple:
    def normalize(value: str) -> str:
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


def _verify_specification_for_packing(items, labels) -> bool:
    expected = Counter()
    for item in items:
        try:
            params = json.loads(item["params_json"])
            if not isinstance(params, dict):
                return False
            fields = lg.format_label_fields(
                {**params, "width": item["width"], "height": item["height"], "panels": item["panels"]},
                client_marking=item["client_marking"] or "", door_description=item["door_description"],
            )
        except (TypeError, ValueError):
            return False
        key = _packing_key(fields)
        # One label signature must resolve to one order position.
        if key in expected or not all(key[index] for index in (0, 2, 3)):
            return False
        expected[key] = item["quantity"]
    return expected == Counter(_packing_key(label) for label in labels)


class LabelPreviewIn(BaseModel):
    params: Optional[Dict[str, Any]] = None
    fields: Optional[Dict[str, str]] = None
    order_num: Optional[str] = "1"
    door_num: Optional[str] = "1"
    client_marking: Optional[str] = ""
    door_description: Optional[str] = ""
    orientation: Optional[str] = "vertical"  # 'vertical' (80x100) or 'horizontal' (100x80)


class SpecificationLabelIn(BaseModel):
    fields: Dict[str, str]


class SpecificationLabelsPdfIn(BaseModel):
    labels: List[SpecificationLabelIn]
    orientation: Literal["vertical", "horizontal"] = "horizontal"


@router.post("/specification/preview")
async def preview_specification_file(file: UploadFile = File(...)):
    """Предпросмотр структуры файла спецификации для ручного сопоставления колонок."""
    content = await file.read(15 * 1024 * 1024 + 1)
    try:
        result = preview_specification(content, file.filename or "")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()
    return result


@router.post("/specification/parse")
async def parse_specification_file(
    file: UploadFile = File(...),
    custom_columns: Optional[str] = Form(None),
    header_row: Optional[int] = Form(None),
    sheet_name: Optional[str] = Form(None),
    invoice_num: Optional[str] = Form(None),
):
    """Распознавание спецификации с поддержкой пользовательского маппинга колонок."""
    content = await file.read(15 * 1024 * 1024 + 1)
    parsed_columns = None
    if custom_columns:
        try:
            parsed_columns = json.loads(custom_columns)
        except Exception:
            parsed_columns = None

    try:
        result = parse_specification(
            content,
            file.filename or "",
            custom_columns=parsed_columns,
            header_row_override=header_row,
            sheet_name_override=sheet_name,
            custom_invoice=invoice_num,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()
    return result


@router.post("/specification/pdf")
def download_specification_labels(data: SpecificationLabelsPdfIn):
    """Create one print-ready PDF page per validated physical door label."""
    if not data.labels or len(data.labels) > 2000:
        raise HTTPException(status_code=422, detail="Пакет должен содержать от 1 до 2000 этикеток")
    allowed_fields = {
        "order_num", "door_num", "client_marking", "door_title", "dims_and_side",
        "color", "company", "email",
    }
    required = ("order_num", "door_title", "dims_and_side", "color", "company", "email")
    labels: list[dict[str, str]] = []
    seen_order_numbers: set[str] = set()
    for index, entry in enumerate(data.labels, start=1):
        fields = {key: str(value or "").strip() for key, value in entry.fields.items() if key in allowed_fields}
        for key in required:
            if not fields.get(key):
                raise HTTPException(status_code=422, detail=f"Этикетка {index}: заполните поле «{key}»")
        order_number = fields.get("door_num", "")
        if not order_number:
            raise HTTPException(status_code=422, detail=f"Этикетка {index}: укажите порядковый номер двери в заказе")
        if order_number in seen_order_numbers:
            raise HTTPException(status_code=422, detail=f"Порядковый номер {order_number} повторяется")
        seen_order_numbers.add(order_number)
        if any(len(value) > 240 for value in fields.values()):
            raise HTTPException(status_code=422, detail=f"Этикетка {index}: одно из текстовых полей слишком длинное")
        labels.append(fields)

    order_numbers = {label["order_num"] for label in labels}
    if len(order_numbers) != 1:
        raise HTTPException(status_code=422, detail="Номер счёта / заявки должен быть одинаковым на всех этикетках")

    pdf_bytes = lg.generate_batch_labels_pdf(labels, orientation=data.orientation)
    order_num = labels[0].get("order_num", "Спецификация")
    label_size = "100x80" if data.orientation == "horizontal" else "80x100"
    filename = f"Этикетки_{label_size}_Счёт_{order_num}_{len(labels)}шт.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"},
    )


@router.post("/preview")
def preview_label(data: LabelPreviewIn):
    """Возвращает PNG в виде dataUrl для интерактивного предпросмотра в браузере с учетом пользовательских правок."""
    if data.fields:
        fields = dict(data.fields)
    else:
        fields = lg.format_label_fields(
            data.params or {},
            order_num=data.order_num or "1",
            door_num=data.door_num or "1",
            client_marking=data.client_marking or "",
            door_description=data.door_description or "",
        )

    png_bytes = lg.generate_single_label_png(fields, orientation=data.orientation or "vertical")
    b64 = base64.b64encode(png_bytes).decode("ascii")
    return {
        "ok": True,
        "fields": fields,
        "image_data_url": f"data:image/png;base64,{b64}",
        "width_mm": 80 if data.orientation == "vertical" else 100,
        "height_mm": 100 if data.orientation == "vertical" else 80,
    }


@router.post("/download-pdf")
def download_label_pdf(data: LabelPreviewIn):
    """Скачивает PDF-файл этикетки 100x80 мм (или 80x100 мм) для печати на Godex G500."""
    if data.fields:
        fields = dict(data.fields)
    else:
        fields = lg.format_label_fields(
            data.params or {},
            order_num=data.order_num or "1",
            door_num=data.door_num or "1",
            client_marking=data.client_marking or "",
            door_description=data.door_description or "",
        )

    pdf_bytes = lg.generate_single_label_pdf(fields, orientation=data.orientation or "horizontal")
    filename = f"Этикетка_100x80_Заявка_{fields.get('order_num', '1')}_Дверь_{fields.get('door_num', '1')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"}
    )


@router.get("/order/{order_id}/batch-pdf")
def download_order_batch_labels_pdf(order_id: int, orientation: str = Query("horizontal")):
    """
    Генерирует единый многостраничный PDF-файл со всеми этикетками заказа.
    Каждая страница — отдельная этикетка 100x80 мм для принтера Godex G500 с маркировкой клиента из КП.
    """
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    raw_items = db.get_order_items(order_id)
    if not raw_items:
        raise HTTPException(status_code=400, detail="В заказе нет дверей")

    inv_num = order.get("invoice_num") or f"З-{order['id']}"
    start_shield_raw = (order.get("starting_shield_num") or "0001").strip()
    try:
        start_shield_num = int(start_shield_raw)
        has_numeric_shield = True
    except ValueError:
        has_numeric_shield = False

    labels_list = []
    door_counter = 0

    for it in raw_items:
        it_dict = dict(it)
        try:
            params = json.loads(it_dict.get("params_json") or "{}")
        except Exception:
            params = {}
        qty = it_dict.get("quantity", 1)
        client_mark = it_dict.get("client_marking") or ""
        door_desc = it_dict.get("door_description") or ""

        for _ in range(qty):
            door_counter += 1
            if has_numeric_shield:
                curr_shield = f"{start_shield_num + door_counter - 1:04d}"
            else:
                curr_shield = f"{start_shield_raw}_{door_counter}"

            fields = lg.format_label_fields(
                params,
                order_num=inv_num,
                door_num=curr_shield,
                client_marking=client_mark,
                door_description=door_desc,
            )
            labels_list.append(fields)

    pdf_bytes = lg.generate_batch_labels_pdf(labels_list, orientation=orientation)
    filename = f"Этикетки_100x80_Заказ_{inv_num}_{len(labels_list)}шт.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"}
    )


@router.get("/order/{order_id}/items/{item_id}/pdf")
def download_item_label_pdf(
    order_id: int,
    item_id: int,
    door_index: int = Query(1, ge=1),
    orientation: str = Query("horizontal"),
):
    """Скачивает этикетку конкретной двери в заказе с маркировкой клиента из КП."""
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

    inv_num = order.get("invoice_num") or f"З-{order['id']}"
    start_shield_raw = (order.get("starting_shield_num") or "0001").strip()
    try:
        start_shield_num = int(start_shield_raw)
        curr_shield = f"{start_shield_num + door_counter - 1:04d}"
    except ValueError:
        curr_shield = f"{start_shield_raw}_{door_counter}"

    fields = lg.format_label_fields(
        params,
        order_num=inv_num,
        door_num=curr_shield,
        client_marking=target_item.get("client_marking") or "",
        door_description=target_item.get("door_description") or "",
    )
    pdf_bytes = lg.generate_single_label_pdf(fields, orientation=orientation)
    filename = f"Этикетка_100x80_Заказ_{inv_num}_Поз{target_item.get('item_number', 1)}_Дверь{d_idx}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(filename)}"}
    )


# --- Сборочные партии этикеток (Вариант 1: QR-лист + сканер, Вариант 2: поштучная печать) ---

class CreateLabelBatchIn(SpecificationLabelsPdfIn):
    source_filename: Optional[str] = ""
    link_production_order: bool = False
    launch_date: Optional[str] = None
    ready_date: Optional[str] = None
    ship_date: Optional[str] = None
    starting_shield_num: Optional[str] = None
    new_order_client: Optional[str] = None
    selected_order_id: Optional[int] = None


def _production_items_from_labels(labels):
    groups = {}
    for label in labels:
        dims = label.get("dims_and_side", "")
        match = re.search(r"(?<!\d)(\d[\d\s]*?)\s*[xх×]\s*(\d[\d\s]*)", dims, re.IGNORECASE)
        if not match:
            raise ValueError(f'У двери № {label.get("door_num")} не распознаны ширина и высота.')
        width, height = [int("".join(value.split())) for value in match.groups()]
        title = label.get("door_title", "").strip()
        if not title or min(width, height) <= 0:
            raise ValueError(f'Проверьте наименование и размеры двери № {label.get("door_num")}.')
        marking = label.get("client_marking", "")
        color = label.get("color", "")
        key = (title, marking, dims, color)
        if key not in groups:
            panels = 2 if re.search(r"двупольн|(?:дпмо?|дтм)\s*[-–]?\s*2\b", title, re.I) else 1
            params = {"width": width, "height": height, "panels": panels, "specification_only": True,
                      "imported_dimensions": dims, "imported_color": color}
            if ral := re.search(r"\b\d{4}\b", color):
                params["color_ral"] = ral.group()
            if re.search(r"\bправая\b", dims, re.I):
                params["opening_side"] = "right"
            elif re.search(r"\bлевая\b", dims, re.I):
                params["opening_side"] = "left"
            groups[key] = {"title": title, "marking": marking, "width": width, "height": height,
                           "panels": panels, "quantity": 0, "params": params}
        groups[key]["quantity"] += 1
    return list(groups.values())


class ScanPrintIn(BaseModel):
    assembly: bool = False
    direct_print: bool = False
    print_format: Literal["png", "pdf"] = "png"
    scan_code: str
    expected_batch_id: Optional[int] = None
    allow_duplicate: bool = False
    orientation: Optional[str] = None


class ItemPrintIn(BaseModel):
    assembly: bool = False
    direct_print: bool = False
    print_format: Literal["png", "pdf"] = "png"
    allow_duplicate: bool = True
    orientation: Optional[str] = None


@router.post("/batches")
def create_assembly_label_batch(data: CreateLabelBatchIn, user: dict = Depends(get_fire_company_user)):
    """Сохраняет распознанную спецификацию для поштучной печати на сборке и генерации листа QR-кодов."""
    if not data.labels or len(data.labels) > 2000:
        raise HTTPException(status_code=422, detail="Пакет должен содержать от 1 до 2000 этикеток")
    allowed_fields = {
        "order_num", "door_num", "client_marking", "door_title", "dims_and_side",
        "color", "company", "email",
    }
    labels: list[dict[str, str]] = []
    for entry in data.labels:
        fields = {key: str(value or "").strip() for key, value in entry.fields.items() if key in allowed_fields}
        labels.append(fields)
    invoice_num = labels[0].get("order_num", "")
    if not invoice_num or any(label.get("order_num", "").casefold() != invoice_num.casefold() for label in labels):
        raise HTTPException(status_code=422, detail="Укажите один и тот же номер счёта для всех этикеток комплекта")
    if data.link_production_order:
        if not (user.get("platform_admin") or user["company_permissions"].get("orders.edit")):
            raise HTTPException(status_code=403, detail="Для привязки комплекта нужно право редактирования заказов")

    primary_numbers = [label.get("door_num", "").casefold() for label in labels if not lg.is_transom_label(label)]
    if "" in primary_numbers or len(set(primary_numbers)) != len(primary_numbers):
        raise HTTPException(status_code=422, detail="У каждой двери должен быть свой номер")
    if any(label.get("door_num", "").casefold() not in primary_numbers for label in labels if lg.is_transom_label(label)):
        raise HTTPException(status_code=422, detail="Для фрамуги укажите номер двери, к которой она относится")


    def validate_specification_launch(order, items):
        launch = (data.launch_date or "").strip() or order["launch_date"]
        ready = (data.ready_date or "").strip() or order["ready_date"]
        ship = (data.ship_date or "").strip() or order["ship_date"]
        validate_production_launch(
            order, items, invoice_num=invoice_num,
            launch_date=launch, ready_date=ready, ship_date=ship, user=user, require_dates=False,
        )
        shield = (data.starting_shield_num or "").strip() or order["starting_shield_num"]
        return launch, ready, ship, shield

    def create_specification_order():
        items = _production_items_from_labels(labels)
        empty_requisites = dict(stage="in_production", launch_date=None, ready_date=None,
                                ship_date=None, starting_shield_num=None)
        dates = validate_specification_launch(empty_requisites, items)
        return {"client_name": data.new_order_client.strip(), "items": items, "dates": dates}

    try:
        batch_id = db.create_label_batch(
            invoice_num=invoice_num,
            labels_fields=labels,
            orientation=data.orientation or "horizontal",
            source_filename=data.source_filename or "",
            user_id=user["id"],
            link_production_order=data.link_production_order,
            validate_launch=validate_specification_launch,
            verify_packing=_verify_specification_for_packing,
            create_specification_order=create_specification_order if (data.new_order_client or "").strip() else None,
            selected_order_id=data.selected_order_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if batch_id is None:
        raise HTTPException(status_code=409, detail=f"Комплект этикеток для счёта № {invoice_num} уже существует")
    batch = db.get_label_batch_detail(batch_id)
    return {"ok": True, "batch_id": batch_id, "batch": batch}


class AssignTransomIn(BaseModel):
    door_id: int


@router.patch("/batches/{batch_id}/items/{item_id}/transom-door")
def assign_transom_door(batch_id: int, item_id: int, data: AssignTransomIn, user: dict = Depends(get_fire_company_user)):
    if not (user.get("platform_admin") or user["company_permissions"].get("orders.edit")):
        raise HTTPException(status_code=403, detail="Нет права изменить привязку фрамуги")
    if not db.assign_transom_label(batch_id, item_id, data.door_id, lg.is_transom_label):
        raise HTTPException(status_code=409, detail="Выберите неупакованную дверь и фрамугу из одного комплекта")
    return {"batch": get_assembly_label_batch(batch_id)}


@router.post("/batches/{batch_id}/items/{item_id}/packed")
def confirm_packed(batch_id: int, item_id: int, assembly: bool = False, user: dict = Depends(get_fire_company_user)):
    if not (user.get("platform_admin") or user["company_permissions"].get("labels.assembly")):
        raise HTTPException(status_code=403, detail="Нет права подтверждать упаковку")
    related_ids = ()
    if assembly:
        item = db.get_label_batch_item_by_id(item_id)
        if not item or item["batch_id"] != batch_id:
            raise HTTPException(status_code=404, detail="Этикетка не найдена")
        detail = db.get_label_batch_detail(batch_id)
        related_ids = tuple(entry["id"] for entry in _assembly_group(item, detail["items"]) if entry["id"] != item_id)
    batch = db.confirm_label_item_packed(item_id, batch_id, user["id"], related_ids)
    if batch is None:
        raise HTTPException(status_code=409, detail="Сначала напечатайте этикетку для двери из этого комплекта")
    return {"batch": get_assembly_label_batch(batch_id) if assembly else batch}


@router.post("/batches/{batch_id}/items/{item_id}/offline-print")
def record_offline_print(batch_id: int, item_id: int, user: dict = Depends(get_fire_company_user)):
    if not (user.get("platform_admin") or user["company_permissions"].get("labels.assembly")):
        raise HTTPException(status_code=403, detail="Нет доступа к терминалу")
    item = db.get_label_batch_item_by_id(item_id)
    if not item or item["batch_id"] != batch_id:
        raise HTTPException(status_code=404, detail="Этикетка не найдена")
    if db.mark_label_batch_item_printed(item_id, user_id=user["id"], allow_duplicate=False) is None:
        current = db.get_label_batch_item_by_id(item_id)
        if not current or current["batch_id"] != batch_id:
            raise HTTPException(status_code=404, detail="Этикетка не найдена")
        if not current["printed_count"]:
            raise HTTPException(status_code=409, detail="Не удалось учесть печать этикетки")
        if not current["packed_at"] and db.confirm_label_item_packed(item_id, batch_id, user["id"]) is None:
            raise HTTPException(status_code=409, detail="Не удалось учесть упаковку этикетки")
    return {"ok": True}


@router.get("/batches")
def list_assembly_label_batches(limit: int = Query(50, ge=1, le=200)):
    """Список сохранённых сборочных спецификаций для печати этикеток."""
    return db.get_label_batches(limit=limit)


@router.get("/batches/offline-active")
def offline_active_batches(user: dict = Depends(get_fire_company_user)):
    if not (user.get("platform_admin") or user["company_permissions"].get("labels.assembly")):
        raise HTTPException(status_code=403, detail="Нет доступа к терминалу")
    return db.get_offline_label_batches()


@router.get("/batches/network-printer")
def network_printer(user: dict = Depends(get_fire_company_user)):
    address = _configured_network_printer()
    can_edit = bool(user.get("platform_admin") or user["company_permissions"].get("settings.edit"))
    return {"configured": address is not None, "can_edit": can_edit, "ip_address": (address or "") if can_edit else None}


class NetworkPrinterIn(BaseModel):
    ip_address: str


@router.put("/batches/network-printer")
def update_network_printer(data: NetworkPrinterIn, user: dict = Depends(get_fire_company_user)):
    if not (user.get("platform_admin") or user["company_permissions"].get("settings.edit")):
        raise HTTPException(status_code=403, detail="Нет права менять настройки принтера")
    value = data.ip_address.strip()
    address = assembly_godex.printer_address(value)
    if value and not address:
        raise HTTPException(status_code=422, detail="Введите IPv4-адрес принтера в локальной сети")
    db.set_integration_setting("assembly_godex_ip", address or "", user_id=user["id"])
    return {"configured": address is not None, "can_edit": True, "ip_address": address or ""}


def _configured_network_printer() -> str | None:
    return assembly_godex.configured_printer(db.get_integration_setting("assembly_godex_ip"))


@router.get("/batches/{batch_id}/items/{item_id}/png")
def offline_label_png(batch_id: int, item_id: int, revision: str, user: dict = Depends(get_fire_company_user)):
    return _offline_label_document(batch_id, item_id, revision, user, "png")


@router.get("/batches/{batch_id}/items/{item_id}/pdf")
def offline_label_pdf(batch_id: int, item_id: int, revision: str, user: dict = Depends(get_fire_company_user)):
    return _offline_label_document(batch_id, item_id, revision, user, "pdf")


def _offline_label_document(batch_id: int, item_id: int, revision: str, user: dict, format: str):
    if not (user.get("platform_admin") or user["company_permissions"].get("labels.assembly")):
        raise HTTPException(status_code=403, detail="Нет доступа к терминалу")
    item = db.get_label_batch_item_by_id(item_id)
    if not item or item["batch_id"] != batch_id:
        raise HTTPException(status_code=404, detail="Этикетка не найдена")
    if format == "pdf":
        batch = db.get_label_batch_detail(batch_id)
        pages = _assembly_pages(_assembly_group(item, batch["items"]))
        expected_revision = _label_revision(pages, item["orientation"], "pdf")
    else:
        pages = None
        expected_revision = _label_revision(item["fields"], item["orientation"])
    if revision != expected_revision:
        raise HTTPException(status_code=409, detail="Макет изменился. Комплект будет обновлён при следующей синхронизации.")
    content, media_type = _label_document(item, item["orientation"], format, pages)
    return Response(content, media_type=media_type, headers={"Cache-Control": "no-store"})


@router.get("/batches/{batch_id}")
def get_assembly_label_batch(batch_id: int):
    """Детализация сборочной партии и всех её дверей."""
    batch = db.get_label_batch_detail(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Партия этикеток не найдена")
    for item in batch["items"]:
        item["png_revision"] = _label_revision(item["fields"], batch["orientation"])
        group = _assembly_group(item, batch["items"])
        item["pdf_revision"] = _label_revision(_assembly_pages(group), batch["orientation"], "pdf")
        item["assembly_group_ids"] = [entry["id"] for entry in group]
        item["is_transom"] = lg.is_transom_label(item["fields"])
    return batch


@router.delete("/batches/{batch_id}")
def delete_assembly_label_batch(batch_id: int):
    """Удаляет сборочную партию этикеток."""
    try:
        deleted = db.delete_label_batch(batch_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Партия этикеток не найдена")
    return {"ok": True}


@router.get("/batches/{batch_id}/qr-sheet-pdf")
def download_batch_qr_sheet_pdf(
    batch_id: int,
    code_type: str = Query("qr", pattern="^(qr|barcode)$"),
):
    """Генерирует лист А4 PDF с QR-кодами (qr) или 1D-штрихкодами Code 128 (barcode) для прикрепления к наряду."""
    batch = db.get_label_batch_detail(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Партия этикеток не найдена")
    pdf_bytes = lg.generate_qr_sheet_pdf(batch["invoice_num"], batch["items"], code_type=code_type)
    prefix = "ШК_лист" if code_type == "barcode" else "QR_лист"
    filename = f"{prefix}_сборка_Счёт_{batch['invoice_num']}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=\"qr_sheet.pdf\"; filename*=UTF-8''{quote(filename)}"},
    )


def _label_document(item: dict, orientation: str, format: str, pages: list[dict] | None = None) -> tuple[bytes, str]:
    if format == "pdf":
        return lg.generate_vector_labels_pdf(pages or [item["fields"]], orientation), "application/pdf"
    return lg.generate_thermal_label_png(item["fields"], orientation), "image/png"


def _render_batch_item_response(item: dict, document: tuple[bytes, str], images: list[str] | None):
    content, media_type = document
    data_url = f"data:{media_type};base64,{base64.b64encode(content).decode('ascii')}"
    batch = get_assembly_label_batch(item["batch_id"])
    return {
        "ok": True,
        "already_printed": False,
        "item": item,
        "batch": batch,
        "image_data_url": data_url if media_type == "image/png" else None,
        "pdf_data_url": data_url if media_type == "application/pdf" else None,
        "image_data_urls": images,
    }


@router.post("/batches/scan-print")
def scan_and_print_label(data: ScanPrintIn, user: dict = Depends(get_optional_user)):
    """Поиск двери по QR-коду (LBL-<batch>-<seq>) и подготовка 1 этикетки к мгновенной печати."""
    item = db.get_label_batch_item_by_scan(data.scan_code)
    if not item:
        raise HTTPException(status_code=404, detail=f"Код «{data.scan_code}» не найден в базе этикеток")
    if data.expected_batch_id is not None and item["batch_id"] != data.expected_batch_id:
        raise HTTPException(status_code=409, detail="Код относится к другому счёту. Проверьте счёт и повторите сканирование.")
    orientation = data.orientation or item.get("orientation") or "horizontal"
    if item["printed_count"] >= 1 and not data.allow_duplicate:
        return {
            "ok": False,
            "already_printed": True,
            "item": item,
            "image_data_url": None,
        }
    return _print_item(item, orientation, data, user)


@router.post("/batches/items/{item_id}/print")
def print_single_batch_item(item_id: int, data: ItemPrintIn, user: dict = Depends(get_optional_user)):
    """Поштучная печать конкретной двери из таблицы (без сканера)."""
    item = db.get_label_batch_item_by_id(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Позиция этикетки не найдена")
    orientation = data.orientation or item.get("orientation") or "horizontal"
    if item["printed_count"] >= 1 and not data.allow_duplicate:
        return {
            "ok": False,
            "already_printed": True,
            "item": item,
            "image_data_url": None,
        }
    return _print_item(item, orientation, data, user)


def _print_item(item, orientation, data, user):
    group = [item]
    if data.assembly:
        batch = db.get_label_batch_detail(item["batch_id"])
        group = _assembly_group(item, batch["items"])
    primary = group[0]
    if data.assembly and lg.is_transom_label(primary["fields"]):
        raise HTTPException(status_code=409, detail="Укажите дверь для фрамуги в сохранённом комплекте этикеток")
    if primary["printed_count"] and not data.allow_duplicate:
        return _label_print_conflict(primary["id"])
    pages = _assembly_pages(group) if data.assembly else None
    if data.direct_print:
        return _send_assembly_print(primary, group, pages, orientation, data.allow_duplicate, user)
    document = _label_document(primary, orientation, data.print_format, pages)
    images = None
    if pages and data.print_format == "png":
        images = [
            "data:image/png;base64," + base64.b64encode(lg.generate_thermal_label_png(fields, orientation)).decode("ascii")
            for fields in pages
        ]
    updated_item = db.mark_label_batch_item_printed(
        primary["id"], user_id=user["id"] if user else 1, allow_duplicate=data.allow_duplicate,
        related_ids=tuple(entry["id"] for entry in group[1:]),
    )
    if updated_item is None:
        return _label_print_conflict(primary["id"])
    return _render_batch_item_response(updated_item, document, images)


def _send_assembly_print(primary, group, pages, orientation, allow_duplicate, user):
    access = db.get_user_company_access(user["id"], db.FIRE_COMPANY_CODE) if user else None
    if not pages or not user or not (
        user.get("platform_admin") or (access and access["permissions"].get("labels.assembly"))
    ):
        raise HTTPException(status_code=403, detail="Нет доступа к прямой печати из терминала")
    address = _configured_network_printer()
    if not address:
        raise HTTPException(status_code=503, detail="Сетевой GoDEX не настроен")
    if orientation not in {"horizontal", "vertical"}:
        raise HTTPException(status_code=422, detail="Неверная ориентация этикетки")
    job = assembly_godex.build_job(pages, orientation)
    try:
        item = db.mark_label_batch_item_printed(
            primary["id"], user_id=user["id"], allow_duplicate=allow_duplicate,
            related_ids=tuple(entry["id"] for entry in group[1:]),
            before_commit=lambda: assembly_godex.send_job(address, job),
        )
    except assembly_godex.PrinterError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    if item is None:
        return _label_print_conflict(primary["id"])
    return {"sent_directly": True, "item": item, "batch": get_assembly_label_batch(item["batch_id"])}


def _label_print_conflict(item_id: int):
    item = db.get_label_batch_item_by_id(item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Позиция этикетки не найдена")
    return {"ok": False, "already_printed": True, "item": item, "image_data_url": None}
