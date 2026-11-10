"""
Роутер интеграции с CRM Bitrix24.
Позволяет:
- Проверять подключение и настраивать вебхук
- Просматривать список сделок и воронок
- Затягивать новые сделки из стадии «Просчёт» (создание локальных заказов)
- Отправлять сформированное КП (.xlsx) и сумму заказа в таймлайн сделки Bitrix24
- Привязывать заказ к сделке вручную
"""
import base64
import io
import json
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

import database as db
import bitrix_sync
from backend.auth import get_optional_user
import backend.routers.orders as orders_router

router = APIRouter(prefix="/api/bitrix", tags=["bitrix"])


class BitrixSettingsIn(BaseModel):
    webhook_url: Optional[str] = None
    stage_id_proschet: Optional[str] = None
    notify_user_id: Optional[str] = None


class LinkDealIn(BaseModel):
    deal_id: str


@router.get("/settings")
def get_bitrix_settings():
    return {
        "webhook_url": db.get_integration_setting("bitrix_webhook_url") or "",
        "stage_id_proschet": db.get_integration_setting("bitrix_stage_id_proschet") or "",
        "notify_user_id": db.get_integration_setting("bitrix_notify_user_id") or "",
        "last_sync_at": db.get_integration_setting("bitrix_last_sync_at") or "",
    }


@router.post("/settings")
def save_bitrix_settings(data: BitrixSettingsIn, user: dict = Depends(get_optional_user)):
    user_id = user["id"] if user else 1
    if data.webhook_url is not None:
        db.set_integration_setting("bitrix_webhook_url", data.webhook_url.strip(), user_id)
    if data.stage_id_proschet is not None:
        db.set_integration_setting("bitrix_stage_id_proschet", data.stage_id_proschet.strip(), user_id)
    if data.notify_user_id is not None:
        db.set_integration_setting("bitrix_notify_user_id", data.notify_user_id.strip(), user_id)
    return {"ok": True, "message": "Настройки Bitrix24 успешно сохранены"}


@router.post("/test-connection")
def test_bitrix_connection():
    try:
        profile = bitrix_sync.test_connection()
        return {"ok": True, "profile": profile}
    except bitrix_sync.BitrixSyncError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка соединения: {e}")


@router.get("/recent-deals")
def get_recent_deals(limit: int = Query(15, ge=1, le=50)):
    try:
        deals = bitrix_sync.fetch_recent_deals(limit=limit)
        return {"ok": True, "deals": deals}
    except bitrix_sync.BitrixSyncError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/sync")
def sync_orders_from_bitrix(user: dict = Depends(get_optional_user)):
    user_id = user["id"] if user else 1
    try:
        res = bitrix_sync.force_sync_now(user_id=user_id)
        return {"ok": True, "result": res}
    except bitrix_sync.BitrixSyncError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/orders/{order_id}/link")
def link_order_to_deal(order_id: int, data: LinkDealIn, user: dict = Depends(get_optional_user)):
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    deal_id = data.deal_id.strip()
    with db.get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE orders SET bitrix_deal_id = ? WHERE id = ? AND company_code = 'fire_doors'",
            (deal_id, order_id),
        )
        conn.commit()
    return {"ok": True, "order_id": order_id, "bitrix_deal_id": deal_id}


@router.post("/orders/{order_id}/push")
def push_order_kp_to_bitrix(order_id: int, user: dict = Depends(get_optional_user)):
    order = db.get_order(order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    deal_id = order.get("bitrix_deal_id")
    if not deal_id:
        raise HTTPException(status_code=400, detail="Заказ не привязан к сделке Bitrix24")

    # Получаем позиции заказа
    raw_items = db.get_order_items(order_id)
    if not raw_items:
        raise HTTPException(status_code=400, detail="В заказе нет позиций для отправки КП")

    items = []
    total_amount = 0.0
    for it in raw_items:
        it_dict = dict(it)
        try:
            it_dict["params"] = json.loads(it_dict.get("params_json") or "{}")
        except Exception:
            it_dict["params"] = {}
        items.append(it_dict)
        qty = it.get("quantity", 1)
        price = it.get("unit_price", 0)
        total_amount += float(it.get("total_price") or (qty * price))

    # Обновляем сумму в Bitrix (OPPORTUNITY)
    try:
        bitrix_sync._call("crm.deal.update", {
            "id": deal_id,
            "fields": {"OPPORTUNITY": total_amount}
        })
    except bitrix_sync.BitrixSyncError as e:
        raise HTTPException(status_code=400, detail=f"Ошибка обновления суммы в сделке Bitrix: {e}")

    # Генерируем свежее КП Excel
    try:
        wb = orders_router._build_order_kp_workbook(order, items)
        orders_router._record_order_kp_snapshot(order, items)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        file_bytes = buf.getvalue()
        b64_content = base64.b64encode(file_bytes).decode("ascii")

        inv_num = order.get("invoice_num") or f"З-{order['id']}"
        filename = f"КП_Заказ_{inv_num}.xlsx"

        comment = f"📄 Сформировано коммерческое предложение на сумму {total_amount:,.2f} ₽ ({len(items)} поз.). Файл КП прикреплен к сделке."
        bitrix_sync._call("crm.timeline.comment.add", {
            "fields": {
                "ENTITY_ID": deal_id,
                "ENTITY_TYPE": "deal",
                "COMMENT": comment,
                "FILES": [[filename, b64_content]]
            }
        })
        return {
            "ok": True,
            "deal_id": deal_id,
            "total_amount": total_amount,
            "filename": filename,
            "message": f"Сумма {total_amount:,.2f} ₽ и файл {filename} успешно отправлены в сделку Bitrix24 #{deal_id}"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка отправки файла в Bitrix: {e}")
