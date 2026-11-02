"""
FastAPI Router: Управление ценами на двери и фурнитуру
- Просмотр и редактирование базовых цен дверей (ПП, EIS, технические)
- Редактирование надбавок за остекление (GLAZING_PP, GLAZING_TECH, FRAMES)
- Редактирование фурнитуры (замки, ручки, доводчики)
- Добавление новых пользовательских позиций и опций
- Персистентное хранение переопределений в door_price_overrides.json + синхронизация с base_prices в БД
"""

import json
import os
import sys
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import database as db
import calculator as calc
from backend.auth import get_current_user, get_optional_user

router = APIRouter(prefix="/api/door-prices", tags=["door-prices"])

DOOR_PRICES_OVERRIDE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "door_price_overrides.json"
)


def load_door_price_overrides() -> Dict[str, Any]:
    """Читает файл переопределения цен на двери."""
    if not os.path.exists(DOOR_PRICES_OVERRIDE_PATH):
        return {}
    try:
        with open(DOOR_PRICES_OVERRIDE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_door_price_overrides(overrides: Dict[str, Any]):
    """Записывает переопределения цен на двери в JSON-файл."""
    with open(DOOR_PRICES_OVERRIDE_PATH, "w", encoding="utf-8") as f:
        json.dump(overrides, f, ensure_ascii=False, indent=2)


def apply_overrides_to_calculator():
    """Применяет активные переопределения цен к объектам модуля calculator.py в памяти."""
    ovr = load_door_price_overrides()
    
    # Фурнитура: замки
    for k, v in ovr.get("locks", {}).items():
        if k in calc.LOCKS:
            calc.LOCKS[k] = float(v)
            
    # Ручки
    for k, v in ovr.get("handles", {}).items():
        if k in calc.HANDLES:
            calc.HANDLES[k] = float(v)
            
    # Доводчики
    for k, v in ovr.get("closers", {}).items():
        if k in calc.CLOSERS:
            calc.CLOSERS[k] = float(v)
            
    # Остекление ПП
    for k, v in ovr.get("glazing_pp", {}).items():
        if k in calc.GLAZING_PP:
            calc.GLAZING_PP[k] = float(v)
            
    # Остекление Тех
    for k, v in ovr.get("glazing_tech", {}).items():
        if k in calc.GLAZING_TECH:
            calc.GLAZING_TECH[k] = float(v)
            
    # Рамки под стекло
    for k, v in ovr.get("frames", {}).items():
        if k in calc.FRAMES:
            calc.FRAMES[k] = float(v)

    # Кастомная фурнитура
    for custom in ovr.get("custom_items", []):
        cat = custom.get("category")
        key = custom.get("key")
        price = float(custom.get("price", 0))
        if cat == "locks" and key:
            calc.LOCKS[key] = price
        elif cat == "handles" and key:
            calc.HANDLES[key] = price
        elif cat == "closers" and key:
            calc.CLOSERS[key] = price
        elif cat == "glazing_pp" and key:
            calc.GLAZING_PP[key] = price


# Первичная инициализация при загрузке роутера
apply_overrides_to_calculator()


# --- Pydantic модели ---

class UpdatePricesIn(BaseModel):
    category: str
    prices: Dict[str, float]


class AddCustomItemIn(BaseModel):
    category: str
    key: str
    name: str
    price: float
    unit: Optional[str] = "₽/шт"
    description: Optional[str] = ""


# --- API Эндпоинты ---

@router.get("")
def get_all_door_prices():
    """
    Возвращает сгруппированный каталог всех цен на двери:
    - Базовые конструкции (технические, EI60, EIS60)
    - Остекление (GLAZING_PP, GLAZING_TECH)
    - Рамки под стекло (FRAMES)
    - Замки (LOCKS)
    - Ручки (HANDLES)
    - Доводчики (CLOSERS)
    - Дополнительные элементы и кастомные позиции
    """
    ovr = load_door_price_overrides()

    # 1. Базовые конструкции
    base_constructions = [
        {"key": "tech_single", "name": "Техническая 1-листовая (1-польная)", "price": calc.PRICE_TABLES["tech_single"]["any"], "unit": "₽/изд"},
        {"key": "tech_double", "name": "Техническая 1-листовая (2-польная)", "price": calc.PRICE_TABLES["tech_double"]["any"], "unit": "₽/изд"},
        {"key": "tech_1p_std", "name": "Техническая утепленная 1п. (стандарт до 900х2130)", "price": 14400.0, "unit": "₽/изд"},
        {"key": "tech_1p_m2", "name": "Техническая утепленная 1п. нестандарт", "price": 7600.0, "unit": "₽/м²"},
        {"key": "tech_2p_std", "name": "Техническая утепленная 2п. (стандарт до 1300х2130)", "price": 22150.0, "unit": "₽/изд"},
        {"key": "tech_2p_m2", "name": "Техническая утепленная 2п. нестандарт", "price": 7700.0, "unit": "₽/м²"},
        {"key": "ei60_1p_std", "name": "Противопожарная EI-60 1п. (стандарт до 900х2130)", "price": 14700.0, "unit": "₽/изд"},
        {"key": "ei60_1p_m2", "name": "Противопожарная EI-60 1п. нестандарт", "price": 7700.0, "unit": "₽/м²"},
        {"key": "ei60_2p_std", "name": "Противопожарная EI-60 2п. (стандарт до 1300х2130)", "price": 22650.0, "unit": "₽/изд"},
        {"key": "ei60_2p_m2", "name": "Противопожарная EI-60 2п. нестандарт", "price": 7800.0, "unit": "₽/м²"},
        {"key": "eis60_1p_std", "name": "Дымогазонепроницаемая EIS-60 1п. (до 900х2130)", "price": 14850.0, "unit": "₽/изд"},
        {"key": "eis60_1p_m2", "name": "Дымогазонепроницаемая EIS-60 1п. нестандарт", "price": 7750.0, "unit": "₽/м²"},
        {"key": "eis60_2p_std", "name": "Дымогазонепроницаемая EIS-60 2п. (до 1300х2130)", "price": 22850.0, "unit": "₽/изд"},
        {"key": "eis60_2p_m2", "name": "Дымогазонепроницаемая EIS-60 2п. нестандарт", "price": 7850.0, "unit": "₽/м²"},
    ]
    # Накладываем оверрайды на базу если есть
    for item in base_constructions:
        if item["key"] in ovr.get("base_constructions", {}):
            item["price"] = float(ovr["base_constructions"][item["key"]])
            item["overridden"] = True

    # 2. Остекление ПП
    glazing_pp_items = [
        {"key": "pp_small_300x400", "name": "Малое 300х400 мм", "price": calc.GLAZING_PP.get("pp_small_300x400", 3500), "unit": "₽/шт", "desc": "Фиксированный размер"},
        {"key": "pp_small_600x400", "name": "Малое 600х400 мм", "price": calc.GLAZING_PP.get("pp_small_600x400", 5000), "unit": "₽/шт", "desc": "Фиксированный размер"},
        {"key": "pp_round_d400", "name": "Круглое d400 мм", "price": calc.GLAZING_PP.get("pp_round_d400", 7000), "unit": "₽/шт", "desc": "Круглый стеклопакет"},
        {"key": "pp_sm3_24", "name": "Стеклопакет 24 мм (4М1-16-4М1)", "price": calc.GLAZING_PP.get("pp_sm3_24", 13600), "unit": "₽/м²", "desc": "Противопожарный по площади"},
        {"key": "pp_sm3_26", "name": "Стеклопакет 26 мм (5М1-16-5М1)", "price": calc.GLAZING_PP.get("pp_sm3_26", 15000), "unit": "₽/м²", "desc": "Противопожарный по площади"},
        {"key": "pp_sm4_26", "name": "Стеклопакет 26 мм зак (4М1зак-16-4М1зак)", "price": calc.GLAZING_PP.get("pp_sm4_26", 16600), "unit": "₽/м²", "desc": "С закалкой"},
        {"key": "pp_sm4_26_ei60", "name": "Стеклопакет EI60 26 мм (5М1зак-16-5М1зак)", "price": calc.GLAZING_PP.get("pp_sm4_26_ei60", 18000), "unit": "₽/м²", "desc": "Огнестойкий EI60"},
    ]
    for it in glazing_pp_items:
        if it["key"] in ovr.get("glazing_pp", {}):
            it["price"] = float(ovr["glazing_pp"][it["key"]])
            it["overridden"] = True

    # 3. Рамки под остекление
    frames_items = [
        {"key": "simple_no_zinc", "name": "Плоская рамка без цинка", "price": calc.FRAMES.get("simple_no_zinc", 1500), "unit": "₽/шт"},
        {"key": "simple_zinc", "name": "Плоская рамка оцинкованная", "price": calc.FRAMES.get("simple_zinc", 2200), "unit": "₽/шт"},
        {"key": "volume_no_zinc", "name": "Объемная рамка без цинка", "price": calc.FRAMES.get("volume_no_zinc", 1500), "unit": "₽/шт"},
        {"key": "volume_zinc", "name": "Объемная рамка оцинкованная", "price": calc.FRAMES.get("volume_zinc", 2200), "unit": "₽/шт"},
        {"key": "round_no_zinc", "name": "Круглая рамка без цинка", "price": calc.FRAMES.get("round_no_zinc", 3200), "unit": "₽/шт"},
        {"key": "round_zinc", "name": "Круглая рамка оцинкованная", "price": calc.FRAMES.get("round_zinc", 5200), "unit": "₽/шт"},
        {"key": "stainless", "name": "Рамка из нержавеющей стали", "price": calc.FRAMES.get("stainless", 5000), "unit": "₽/шт"},
    ]
    for it in frames_items:
        if it["key"] in ovr.get("frames", {}):
            it["price"] = float(ovr["frames"][it["key"]])
            it["overridden"] = True

    # 4. Замки
    locks_items = [
        {"key": "standart", "name": "Базовый противопожарный замок (входит в стандарт)", "price": calc.LOCKS.get("standart", 0), "unit": "₽/шт"},
        {"key": "avers", "name": "Замок Avers", "price": calc.LOCKS.get("avers", 1200), "unit": "₽/шт"},
        {"key": "crit", "name": "Замок Crit", "price": calc.LOCKS.get("crit", 2200), "unit": "₽/шт"},
        {"key": "nemef", "name": "Замок Nemef (Германия)", "price": calc.LOCKS.get("nemef", 3000), "unit": "₽/шт"},
        {"key": "iseo", "name": "Замок Iseo (Италия)", "price": calc.LOCKS.get("iseo", 4500), "unit": "₽/шт"},
        {"key": "second_lock", "name": "Второй замок на створку", "price": calc.LOCKS.get("second_lock", 1500), "unit": "₽/шт"},
    ]
    for it in locks_items:
        if it["key"] in ovr.get("locks", {}):
            it["price"] = float(ovr["locks"][it["key"]])
            it["overridden"] = True

    # 5. Ручки
    handles_items = [
        {"key": "black_planka", "name": "Черная ручка на планке (базовая)", "price": calc.HANDLES.get("black_planka", 0), "unit": "₽/шт"},
        {"key": "stainless_planka", "name": "Нержавеющая ручка на планке", "price": calc.HANDLES.get("stainless_planka", 1500), "unit": "₽/шт"},
        {"key": "stainless_split", "name": "Раздельная нержавеющая ручка", "price": calc.HANDLES.get("stainless_split", 1200), "unit": "₽/шт"},
        {"key": "antipanic_in", "name": "Антипаника врезная (ручка-штанга)", "price": calc.HANDLES.get("antipanic_in", 6500), "unit": "₽/шт"},
        {"key": "antipanic_nakl", "name": "Антипаника накладная", "price": calc.HANDLES.get("antipanic_nakl", 5500), "unit": "₽/шт"},
        {"key": "skoba", "name": "Ручка-скоба", "price": calc.HANDLES.get("skoba", 2000), "unit": "₽/шт"},
    ]
    for it in handles_items:
        if it["key"] in ovr.get("handles", {}):
            it["price"] = float(ovr["handles"][it["key"]])
            it["overridden"] = True

    # 6. Доводчики
    closers_items = [
        {"key": "prep", "name": "Подготовка под доводчик (пластина в полотне)", "price": calc.CLOSERS.get("prep", 300), "unit": "₽/шт"},
        {"key": "apecs", "name": "Доводчик Apecs DC-20.4", "price": calc.CLOSERS.get("apecs", 2500), "unit": "₽/шт"},
        {"key": "nora_m", "name": "Доводчик Нора-М", "price": calc.CLOSERS.get("nora_m", 3200), "unit": "₽/шт"},
        {"key": "dorma", "name": "Доводчик Dorma TS-68", "price": calc.CLOSERS.get("dorma", 6000), "unit": "₽/шт"},
        {"key": "geze", "name": "Доводчик Geze TS-2000", "price": calc.CLOSERS.get("geze", 6500), "unit": "₽/шт"},
    ]
    for it in closers_items:
        if it["key"] in ovr.get("closers", {}):
            it["price"] = float(ovr["closers"][it["key"]])
            it["overridden"] = True

    # 7. Пользовательские добавленные позиции
    custom_items = ovr.get("custom_items", [])

    return {
        "categories": [
            {"id": "base_constructions", "title": "🚪 Базовые конструкции дверей", "items": base_constructions},
            {"id": "glazing_pp", "title": "🪟 Остекление противопожарное", "items": glazing_pp_items},
            {"id": "frames", "title": "🔲 Рамки под стекло", "items": frames_items},
            {"id": "locks", "title": "🔐 Замки и цилиндры", "items": locks_items},
            {"id": "handles", "title": "🚪 Ручки и антипаника", "items": handles_items},
            {"id": "closers", "title": "🔩 Доводчики", "items": closers_items},
        ],
        "custom_items": custom_items,
    }


@router.post("")
def update_door_prices(data: UpdatePricesIn, user: dict = Depends(get_optional_user)):
    """Обновляет цены для указанной категории (сохраняет в JSON и применяет в рантайм)."""
    ovr = load_door_price_overrides()
    ovr.setdefault(data.category, {})
    
    for k, v in data.prices.items():
        ovr[data.category][k] = float(v)

    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    # Логируем в историю базы данных если таблица доступна
    user_id = user["id"] if user else 1
    for k, v in data.prices.items():
        try:
            db.update_base_price(f"door_{data.category}_{k}", float(v), user_id)
        except Exception:
            pass

    return {"ok": True, "category": data.category, "updated_count": len(data.prices)}


@router.post("/custom-item")
def add_custom_door_item(item: AddCustomItemIn, user: dict = Depends(get_optional_user)):
    """Добавляет новую позицию фурнитуры или дополнительную опцию в каталог."""
    ovr = load_door_price_overrides()
    custom_list = ovr.setdefault("custom_items", [])

    # Проверяем уникальность ключа
    clean_key = item.key.strip().lower().replace(" ", "_")
    for existing in custom_list:
        if existing["key"] == clean_key and existing["category"] == item.category:
            raise HTTPException(status_code=400, detail="Позиция с таким ключом уже существует в этой категории")

    new_item = {
        "category": item.category,
        "key": clean_key,
        "name": item.name.strip(),
        "price": float(item.price),
        "unit": item.unit or "₽/шт",
        "description": item.description or "",
        "created_at": str(os.path.getmtime(DOOR_PRICES_OVERRIDE_PATH)) if os.path.exists(DOOR_PRICES_OVERRIDE_PATH) else "",
    }
    custom_list.append(new_item)

    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    # Синхронизация с custom_hardware в SQLite
    user_id = user["id"] if user else 1
    try:
        db.add_custom_hardware(new_item["name"], new_item["category"], new_item["price"], "RUB", new_item["description"], user_id)
    except Exception:
        pass

    return {"ok": True, "item": new_item}


@router.delete("/custom-item/{key}")
def delete_custom_door_item(key: str):
    """Удаляет добавленную пользовательскую позицию."""
    ovr = load_door_price_overrides()
    custom_list = ovr.get("custom_items", [])
    filtered = [it for it in custom_list if it["key"] != key]
    
    if len(filtered) == len(custom_list):
        raise HTTPException(status_code=404, detail="Пользовательская позиция не найдена")

    ovr["custom_items"] = filtered
    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    return {"ok": True, "deleted_key": key}


@router.post("/reset")
def reset_door_prices():
    """Сбрасывает все переопределения цен к заводским значениям из кода."""
    if os.path.exists(DOOR_PRICES_OVERRIDE_PATH):
        try:
            os.remove(DOOR_PRICES_OVERRIDE_PATH)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Ошибка сброса: {e}")

    # Восстанавливаем дефолтные значения calculator.py
    import importlib
    importlib.reload(calc)

    return {"ok": True, "message": "Цены сброшены к исходным значениям"}

