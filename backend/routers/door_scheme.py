"""
Роуты интерактивного редактора схемы полотна (Фаза 0.5, см. план в памяти
проекта) — тонкая обёртка НАД уже существующим и проверенным
door_scheme.compute_layout/door_scheme.py (та же раскладка и клэмпинг, что
использует render_scheme для итоговой картинки в наряде — один источник
правды, см. docstring door_scheme._build_scheme) и database.py
(door_scheme_offsets). Бизнес-логика раскладки здесь не дублируется.
"""
import os
import sys
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database as db
import door_scheme as ds

from backend.auth import get_current_user, get_optional_user

router = APIRouter(prefix="/api/door-scheme", tags=["door-scheme"])


class LayoutIn(BaseModel):
    params: dict
    context: str


@router.post("/layout")
def get_layout(body: LayoutIn, user: Optional[dict] = Depends(get_optional_user)):
    """Раскладка схемы полотна в px (блоки/диапазоны коррекции) для текущих
    параметров двери + уже сохранённых офсетов этой двери (context —
    произвольный ключ вида 'kp_item:42', передаёт вызывающая сторона)."""
    offsets = db.get_door_scheme_offsets(body.context)
    layout = ds.compute_layout(body.params, offsets=offsets)
    return layout


class OffsetsIn(BaseModel):
    context: str
    offsets: dict


@router.get("/offsets")
def get_offsets(context: str, user: Optional[dict] = Depends(get_optional_user)):
    return db.get_door_scheme_offsets(context)


@router.put("/offsets")
def set_offsets(body: OffsetsIn, user: Optional[dict] = Depends(get_optional_user)):
    user_id = user["id"] if user else None
    db.set_door_scheme_offsets(body.context, body.offsets, user_id)
    return {"ok": True}


@router.get("/door-items")
def list_available_door_items(user: Optional[dict] = Depends(get_optional_user)):
    """Возвращает список дверей из заказов для выбора в интерактивном редакторе схемы."""
    import json
    with db.get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT oi.id, oi.order_id, oi.item_number, oi.door_description, oi.width, oi.height,
                   oi.params_json, o.title as order_title, o.client_name
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.id
            WHERE oi.company_code = 'fire_doors' AND o.company_code = 'fire_doors'
            ORDER BY oi.id DESC
            LIMIT 50
        """)
        rows = cursor.fetchall()

    res = []
    for r in rows:
        try:
            params = json.loads(r["params_json"] or "{}")
        except Exception:
            params = {}
        has_glazing = params.get("glazing_type") and params.get("glazing_type") != "none"
        has_vent = bool(params.get("vent_grille") or params.get("vent_grilles"))
        has_framuga = bool(params.get("framuga"))
        res.append({
            "item_id": r["id"],
            "order_id": r["order_id"],
            "item_number": r["item_number"],
            "door_description": r["door_description"] or f"Дверь {r['width']}х{r['height']}",
            "order_title": r["order_title"] or f"Заказ #{r['order_id']}",
            "client_name": r["client_name"] or "",
            "width": r["width"],
            "height": r["height"],
            "params": params,
            "has_elements": bool(has_glazing or has_vent or has_framuga),
            "has_glazing": bool(has_glazing),
            "has_vent": bool(has_vent),
            "has_framuga": bool(has_framuga),
        })
    return {"items": res}

