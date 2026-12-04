"""
Роуты генерации термоэтикеток 100x80 мм для принтера Godex G500:
- Предпросмотр этикетки (PNG dataUrl) с возможностью ручного редактирования всех полей
- Скачивание PDF / PNG для конкретной двери или позиции с маркировкой клиента
- Пакетное скачивание всех этикеток партии/заказа (многостраничный PDF)
"""

import base64
import json
import os
import sys
from typing import Any, Dict, List, Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import database as db
import label_generator as lg
from backend.auth import get_optional_user
from backend.services.specification_labels import parse_specification, preview_specification

router = APIRouter(prefix="/api/labels", tags=["labels"])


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


class ScanPrintIn(BaseModel):
    scan_code: str
    allow_duplicate: bool = False
    orientation: Optional[str] = None


class ItemPrintIn(BaseModel):
    allow_duplicate: bool = True
    orientation: Optional[str] = None


@router.post("/batches")
def create_assembly_label_batch(data: CreateLabelBatchIn, user: dict = Depends(get_optional_user)):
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
    invoice_num = (labels[0].get("order_num") or "Спецификация").strip()
    user_id = user["id"] if user else 1
    batch_id = db.create_label_batch(
        invoice_num=invoice_num,
        labels_fields=labels,
        orientation=data.orientation or "horizontal",
        source_filename=data.source_filename or "",
        user_id=user_id,
    )
    batch = db.get_label_batch_detail(batch_id)
    return {"ok": True, "batch_id": batch_id, "batch": batch}


@router.get("/batches")
def list_assembly_label_batches(limit: int = Query(50, ge=1, le=200)):
    """Список сохранённых сборочных спецификаций для печати этикеток."""
    return db.get_label_batches(limit=limit)


@router.get("/batches/{batch_id}")
def get_assembly_label_batch(batch_id: int):
    """Детализация сборочной партии и всех её дверей."""
    batch = db.get_label_batch_detail(batch_id)
    if not batch:
        raise HTTPException(status_code=404, detail="Партия этикеток не найдена")
    return batch


@router.delete("/batches/{batch_id}")
def delete_assembly_label_batch(batch_id: int):
    """Удаляет сборочную партию этикеток."""
    if not db.delete_label_batch(batch_id):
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


def _render_batch_item_response(item: dict, orientation: str, already_printed: bool = False):
    png_bytes = lg.generate_single_label_png(item["fields"], orientation=orientation, dpi=300)
    b64 = base64.b64encode(png_bytes).decode("ascii")
    batch = db.get_label_batch_detail(item["batch_id"])
    return {
        "ok": True,
        "already_printed": already_printed,
        "item": item,
        "batch": batch,
        "image_data_url": f"data:image/png;base64,{b64}",
    }


@router.post("/batches/scan-print")
def scan_and_print_label(data: ScanPrintIn, user: dict = Depends(get_optional_user)):
    """Поиск двери по QR-коду (LBL-<batch>-<seq>) и подготовка 1 этикетки к мгновенной печати."""
    item = db.get_label_batch_item_by_scan(data.scan_code)
    if not item:
        raise HTTPException(status_code=404, detail=f"Код «{data.scan_code}» не найден в базе этикеток")
    orientation = data.orientation or item.get("orientation") or "horizontal"
    if item["printed_count"] >= 1 and not data.allow_duplicate:
        return {
            "ok": False,
            "already_printed": True,
            "item": item,
            "image_data_url": None,
        }
    user_id = user["id"] if user else 1
    updated_item = db.mark_label_batch_item_printed(item["id"], user_id=user_id)
    return _render_batch_item_response(updated_item, orientation=orientation, already_printed=False)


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
    user_id = user["id"] if user else 1
    updated_item = db.mark_label_batch_item_printed(item_id, user_id=user_id)
    return _render_batch_item_response(updated_item, orientation=orientation, already_printed=False)
