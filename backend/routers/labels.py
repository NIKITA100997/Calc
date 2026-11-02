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
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import database as db
import label_generator as lg

router = APIRouter(prefix="/api/labels", tags=["labels"])


class LabelPreviewIn(BaseModel):
    params: Optional[Dict[str, Any]] = None
    fields: Optional[Dict[str, str]] = None
    order_num: Optional[str] = "1"
    door_num: Optional[str] = "1"
    client_marking: Optional[str] = ""
    door_description: Optional[str] = ""
    orientation: Optional[str] = "vertical"  # 'vertical' (80x100) or 'horizontal' (100x80)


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
