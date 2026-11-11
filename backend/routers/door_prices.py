"""
FastAPI Router: Управление ценами на двери, материалы и фурнитуру
- Просмотр и редактирование базовых цен дверей (ПП, EIS, технические)
- Редактирование сырья и материалов (металл, оцинковка, минплита, клей, краска, фурнитура)
- Редактирование блока «Дополнительные решения» (из прайса Лист1)
- Редактирование надбавок за остекление (GLAZING_PP, GLAZING_TECH, FRAMES)
- Редактирование фурнитуры (замки, цилиндры, ручки, доводчики, петли)
- Редактирование фрамуг, решеток, отбойников, порогов и доборов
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

    # Дополнительные решения
    for k, v in ovr.get("extra_solutions", {}).items():
        if k in calc.EXTRA_SOLUTIONS:
            calc.EXTRA_SOLUTIONS[k]["price_1p"] = float(v)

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

    # Фрамуги и решетки
    for k, v in ovr.get("framugi_grilles", {}).items():
        if k in calc.FRAMUGI:
            calc.FRAMUGI[k] = float(v)
        elif k in calc.GRILLES_LUKES:
            calc.GRILLES_LUKES[k] = float(v)

    # Доборы
    for k, v in ovr.get("dobory", {}).items():
        if k in calc.DOBOARY:
            calc.DOBOARY[k] = float(v)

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
    Возвращает сгруппированный каталог всех цен предприятия ООО «НГ-Групп»:
    1. Себестоимость сырья и материалов (ЦЕНЫ 26.10.2026)
    2. Базовые конструкции дверей (Прайс-лист)
    3. Дополнительные решения (множественный выбор)
    4. Замки и цилиндры
    5. Ручки и антипаника
    6. Доводчики и фурнитура доп.
    7. Остекление противопожарное
    8. Остекление техническое
    9. Рамки под стекло
    10. Пороги, петли, отбойники
    11. Фрамуги, решетки и люки
    12. Доборы металлические
    """
    ovr = load_door_price_overrides()

    # 1. Сырьё и материалы (себестоимость ЦЕНЫ 26.10.2026)
    raw_materials = [
        {"key": "metal_price", "name": "Металл х/к 08пс (1.0 - 2.0 мм)", "price": calc.get_metal_price(), "unit": "₽/кг", "desc": "71 000 руб/т (себестоимость сырья)"},
        {"key": "metal_galvanized_price", "name": "Металл оцинкованный (1.0 - 2.0 мм)", "price": calc.get_metal_galvanized_price(), "unit": "₽/кг", "desc": "87 000 руб/т (себестоимость сырья)"},
        {"key": "minplita_price", "name": "Минплита базальтовая 125 плотность", "price": calc.get_minplita_price(), "unit": "₽/м³", "desc": "10 000 руб/м³ (ДПМ полотно)"},
        {"key": "minplita_150_price", "name": "Минплита базальтовая 150 плотность", "price": calc.get_minplita_150_price(), "unit": "₽/м³", "desc": "11 000 руб/м³ (повышенная огнестойкость)"},
        {"key": "hardware_base_kit", "name": "Базовый комплект фурнитуры (замок+ручка+цилиндр)", "price": calc.get_hardware_base_kit(), "unit": "₽/компл", "desc": "Замок 230р + ручка 210р + цилиндр 100р = 540р"},
        {"key": "paint_price", "name": "Порошковая краска RAL 7035", "price": calc.get_paint_price(), "unit": "₽/кг", "desc": "4.2 евро/кг по курсу ЦБ"},
        {"key": "glue_price", "name": "Полиуретановый клей Макромер", "price": calc.get_glue_price(), "unit": "₽/кг", "desc": "390 руб/кг (0.5 кг на створку)"},
        {"key": "labor_default", "name": "Базовые трудозатраты цеха", "price": calc.get_default_labor(), "unit": "₽/изд", "desc": "Сдельная оплата сборки и сварки"},
        {"key": "overhead", "name": "Накладные расходы цеха", "price": calc.get_overhead(), "unit": "₽/изд", "desc": "Аренда, энергетика, ОХР"},
        {"key": "eur_rate", "name": "Курс евро (для валютных позиций)", "price": calc.get_eur_rate(), "unit": "₽/€", "desc": "Для антипаники Doorlock и импортных замков"},
    ]
    for it in raw_materials:
        if it["key"] in ovr.get("raw_materials", {}):
            it["price"] = float(ovr["raw_materials"][it["key"]])
            it["overridden"] = True

    # 2. Базовые конструкции (отпускной прайс Sheet1)
    base_constructions = [
        {"key": "tech_single", "name": "Техническая 1-листовая (1-польная до 900х2130)", "price": calc.PRICE_TABLES["tech_single"]["any"], "unit": "₽/изд", "desc": "Металл 1.2 мм, полотно 63 мм"},
        {"key": "tech_double", "name": "Техническая 1-листовая (2-польная до 1300х2130)", "price": calc.PRICE_TABLES["tech_double"]["any"], "unit": "₽/изд", "desc": "Металл 1.2 мм, полотно 63 мм"},
        {"key": "tech_nonstand_m2", "name": "Техническая 1-листовая нестандарт", "price": 5500.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр"},
        {"key": "tech_1p_std", "name": "Техническая утепленная 1п. (до 900х2130)", "price": 14400.0, "unit": "₽/изд", "desc": "Стандарт ДТМ-01"},
        {"key": "tech_1p_m2", "name": "Техническая утепленная 1п. нестандарт", "price": 7600.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр"},
        {"key": "tech_2p_std", "name": "Техническая утепленная 2п. (до 1400х2130)", "price": 22600.0, "unit": "₽/изд", "desc": "Стандарт ДТМ-02"},
        {"key": "tech_2p_m2", "name": "Техническая утепленная 2п. нестандарт", "price": 7700.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр"},
        {"key": "ei60_1p_std", "name": "Противопожарная EI-60 1п. (до 900х2130)", "price": 14700.0, "unit": "₽/изд", "desc": "Стандарт ДПМ-01"},
        {"key": "ei60_1p_m2", "name": "Противопожарная EI-60 1п. нестандарт", "price": 7700.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр"},
        {"key": "ei60_2p_std", "name": "Противопожарная EI-60 2п. (до 1400х2130)", "price": 23100.0, "unit": "₽/изд", "desc": "Стандарт ДПМ-02"},
        {"key": "ei60_2p_m2", "name": "Противопожарная EI-60 2п. нестандарт", "price": 7800.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр"},
        {"key": "eis60_1p_std", "name": "Дымогазонепроницаемая EIS-60 1п. (до 900х2130)", "price": 14850.0, "unit": "₽/изд", "desc": "Стандарт ДПМ-01 EIS"},
        {"key": "eis60_1p_m2", "name": "Дымогазонепроницаемая EIS-60 1п. нестандарт", "price": 7750.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр"},
        {"key": "eis60_2p_std", "name": "Дымогазонепроницаемая EIS-60 2п. (до 1400х2130)", "price": 23250.0, "unit": "₽/изд", "desc": "Стандарт ДПМ-02 EIS"},
        {"key": "eis60_2p_m2", "name": "Дымогазонепроницаемая EIS-60 2п. нестандарт", "price": 7850.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр"},
    ]
    for it in base_constructions:
        if it["key"] in ovr.get("base_constructions", {}):
            it["price"] = float(ovr["base_constructions"][it["key"]])
            it["overridden"] = True

    # 3. Дополнительные решения (из прайса Лист1 строки 38-48)
    extra_solutions_items = [
        {"key": "prep_antipanic", "name": "Подготовка под систему антипаника", "price": calc.get_extra_solution_price("prep_antipanic"), "unit": "₽/изд", "desc": "Закладные под систему антипаника"},
        {"key": "prep_domofon", "name": "Подготовка под домофон / электромагн. замок", "price": calc.get_extra_solution_price("prep_domofon"), "unit": "₽/изд", "desc": "Канал и усиление под электромагнитный замок"},
        {"key": "prep_skud", "name": "Подготовка под СКУД, под кабель-канал", "price": calc.get_extra_solution_price("prep_skud"), "unit": "₽/изд", "desc": "Канал под проводку для системы контроля доступа"},
        {"key": "prep_recessed_closer", "name": "Подготовка под врезной доводчик", "price": calc.get_extra_solution_price("prep_recessed_closer"), "unit": "₽/изд", "desc": "Фрезеровка и усиление короба и полотна"},
        {"key": "disassemblable_box", "name": "Разборная коробка (болтовое соединение)", "price": calc.get_extra_solution_price("disassemblable_box"), "unit": "₽/изд", "desc": "Разборный профиль на болтовых узлах"},
        {"key": "padlock_ears", "name": "Уши под навесной замок", "price": calc.get_extra_solution_price("padlock_ears"), "unit": "₽/изд", "desc": "Приварные проушины под замок"},
        {"key": "grounding_bolt", "name": "Болт под заземление", "price": calc.get_extra_solution_price("grounding_bolt"), "unit": "₽/изд", "desc": "Медный/омедненный болт заземления"},
        {"key": "extended_box_1p", "name": "Расширенная коробка (1-польная)", "price": calc.get_extra_solution_price("extended_box", 1), "unit": "₽/изд", "desc": "Расширенный короб для однопольной двери"},
        {"key": "extended_box_2p", "name": "Расширенная коробка (2-польная)", "price": calc.get_extra_solution_price("extended_box", 2), "unit": "₽/изд", "desc": "Расширенный короб для двупольной двери"},
        {"key": "extra_seal_contour", "name": "Дополнительный контур уплотнения", "price": calc.get_extra_solution_price("extra_seal_contour"), "unit": "₽/изд", "desc": "Входит в базовую комплектацию завода (0 ₽)"},
        {"key": "oversize_packaging", "name": "Упаковка негабаритных конструкций", "price": calc.get_extra_solution_price("oversize_packaging"), "unit": "₽/изд", "desc": "Усиленная упаковка конструкций"},
        {"key": "stretch_wrap_1p", "name": "Обертывание полотна в стретч-пленку (1-пол.)", "price": calc.get_extra_solution_price("stretch_wrap", 1), "unit": "₽/изд", "desc": "Защитная упаковка полотна в стретч"},
        {"key": "stretch_wrap_2p", "name": "Обертывание полотна в стретч-пленку (2-пол.)", "price": calc.get_extra_solution_price("stretch_wrap", 2), "unit": "₽/изд", "desc": "Защитная упаковка полотна в стретч (2п)"},
    ]
    for it in extra_solutions_items:
        if it["key"] in ovr.get("extra_solutions", {}):
            it["price"] = float(ovr["extra_solutions"][it["key"]])
            it["overridden"] = True

    # 4. Замки и цилиндры
    locks_items = [
        {"key": "doorlock_pp", "name": "Doorlock п/п (базовый замок)", "price": calc.lock_price("doorlock_pp"), "unit": "₽/шт", "desc": "Входит в базовую комплектацию"},
        {"key": "apex_1900zn", "name": "Апекс 1900ZN п/п под раздельную ручку", "price": calc.lock_price("apex_1900zn"), "unit": "₽/шт", "desc": "Противопожарный под раздельную ручку"},
        {"key": "doorlock_1769c", "name": "Doorlock 1769C под раздельную ручку", "price": calc.lock_price("doorlock_1769c"), "unit": "₽/шт", "desc": "Doorlock 1769C или аналоги"},
        {"key": "apex_30r", "name": "Замок Апекс 30-R под ручку-скобу", "price": calc.lock_price("apex_30r"), "unit": "₽/шт", "desc": "Под нажимную скобу"},
        {"key": "mettem_zkp2", "name": "Замок кодовый Меттэм ЖКП2", "price": calc.lock_price("mettem_zkp2"), "unit": "₽/шт", "desc": "Механический кодовый замок"},
        {"key": "antipanik", "name": "Замок антипаника", "price": calc.lock_price("antipanik"), "unit": "₽/шт", "desc": "Специальный замок под систему антипаники"},
        {"key": "mettem_zv4", "name": "Замок Меттэм ЗВ4 713.0.0", "price": calc.lock_price("mettem_zv4"), "unit": "₽/шт", "desc": "Врезной сувальдный замок"},
        {"key": "kl_kl_40_40", "name": "Цилиндр 40/40 кл/кл", "price": calc.cylinder_price("kl_kl_40_40"), "unit": "₽/шт", "desc": "Входит в стандарт"},
        {"key": "kl_vert_40_40", "name": "Цилиндр 40/40 ключ/вертушка", "price": calc.cylinder_price("kl_vert_40_40"), "unit": "₽/шт", "desc": "Цилиндр с вертушкой (300 ₽)"},
        {"key": "kl_kl_45_45", "name": "Цилиндр 45/45 кл/кл", "price": calc.cylinder_price("kl_kl_45_45"), "unit": "₽/шт", "desc": "Нестандартный симметричный цилиндр"},
    ]
    for it in locks_items:
        if it["key"] in ovr.get("locks", {}):
            it["price"] = float(ovr["locks"][it["key"]])
            it["overridden"] = True

    # 5. Ручки и антипаника
    handles_items = [
        {"key": "doorlock_black", "name": "Doorlock черная на планке (базовая)", "price": calc.handle_price("doorlock_black"), "unit": "₽/шт", "desc": "Входит в стандарт"},
        {"key": "fire_gray_chrome", "name": "Ручка пожарная (серая, хром)", "price": calc.handle_price("fire_gray_chrome"), "unit": "₽/шт", "desc": "Ручка на планке серая/хром"},
        {"key": "separate_black", "name": "Ручка раздельная чёрная на круглой накладке", "price": calc.handle_price("separate_black"), "unit": "₽/шт", "desc": "Раздельная ручка"},
        {"key": "separate_chrome", "name": "Ручка раздельная хром", "price": calc.handle_price("separate_chrome"), "unit": "₽/шт", "desc": "Хромированная раздельная"},
        {"key": "doorlock_chrome_no_cyl", "name": "Ручка пожарная без отверстия под цилиндр", "price": calc.handle_price("doorlock_chrome_no_cyl"), "unit": "₽/шт", "desc": "Глухая накладка"},
        {"key": "skoba_200", "name": "Ручка-скоба хром 200 мм", "price": calc.handle_price("skoba_200"), "unit": "₽/шт", "desc": "Ручка-скоба хром"},
        {"key": "skoba_300", "name": "Ручка-скоба хром 300 мм", "price": calc.handle_price("skoba_300"), "unit": "₽/шт", "desc": "Ручка-скоба хром"},
        {"key": "skoba_800", "name": "Ручка-скоба хром 800 мм", "price": calc.handle_price("skoba_800"), "unit": "₽/шт", "desc": "Ручка-скоба хром"},
        {"key": "skoba_1000", "name": "Ручка-скоба хром 1000 мм", "price": calc.handle_price("skoba_1000"), "unit": "₽/шт", "desc": "Ручка-скоба хром"},
        {"key": "antipanik_doorlock_1leaf", "name": "Штанга антипаника Doorlock (1 створка)", "price": calc.handle_price("antipanik_doorlock_1leaf"), "unit": "₽/шт", "desc": "130 евро по курсу"},
        {"key": "antipanik_doorlock_2leaf", "name": "Штанга антипаника Doorlock (2 створки)", "price": calc.handle_price("antipanik_doorlock_2leaf"), "unit": "₽/шт", "desc": "300 евро по курсу"},
        {"key": "antipanik_rod_1leaf", "name": "Штанга антипаника отеч. на 1 створку", "price": calc.handle_price("antipanik_rod_1leaf"), "unit": "₽/шт", "desc": "Отечественная антипаника"},
        {"key": "antipanik_rod_2leaf", "name": "Штанга антипаника отеч. на обе створки", "price": calc.handle_price("antipanik_rod_2leaf"), "unit": "₽/шт", "desc": "Отечественная на 2 створки"},
        {"key": "falling_handle", "name": "Ручка падающая", "price": calc.handle_price("falling_handle"), "unit": "₽/шт", "desc": "Падающая ручка"},
    ]
    for it in handles_items:
        if it["key"] in ovr.get("handles", {}):
            it["price"] = float(ovr["handles"][it["key"]])
            it["overridden"] = True

    # 6. Доводчики и фурнитура доп.
    closers_items = [
        {"key": "standard", "name": "Доводчик дверной навесной", "price": calc.closer_price("standard"), "unit": "₽/шт", "desc": "Стандартный навесной доводчик"},
        {"key": "recessed", "name": "Доводчик врезной", "price": calc.closer_price("recessed"), "unit": "₽/шт", "desc": "Скрытый врезной доводчик"},
        {"key": "coordinator_fuaro", "name": "Координатор Fuaro Dc-1002 inox", "price": calc.closer_price("coordinator_fuaro"), "unit": "₽/шт", "desc": "Координатор закрывания для 2-створчатых дверей"},
        {"key": "auto_shpingalet", "name": "Торцевые автоматические шпингалеты (2шт)", "price": calc.closer_price("auto_shpingalet"), "unit": "₽/компл", "desc": "Комплект автошпингалетов"},
        {"key": "hidden_hinge", "name": "Скрытая петля (только для ДТМ)", "price": calc.closer_price("hidden_hinge"), "unit": "₽/шт", "desc": "Скрытая петля за 1 шт"},
    ]
    for it in closers_items:
        if it["key"] in ovr.get("closers", {}):
            it["price"] = float(ovr["closers"][it["key"]])
            it["overridden"] = True

    # 7. Остекление ПП
    glazing_pp_items = [
        {"key": "pp_small_300x400", "name": "Малое 300х400 мм (до 0.25 м²)", "price": calc.GLAZING_PP.get("pp_small_300x400", 3500), "unit": "₽/шт", "desc": "Фиксированный типоразмер"},
        {"key": "pp_small_600x400", "name": "Малое 600х400 мм (до 0.25 м²)", "price": calc.GLAZING_PP.get("pp_small_600x400", 5000), "unit": "₽/шт", "desc": "Фиксированный типоразмер"},
        {"key": "pp_round_d400", "name": "Круглое до D-400 мм", "price": calc.GLAZING_PP.get("pp_round_d400", 7000), "unit": "₽/шт", "desc": "Круглый стеклопакет"},
        {"key": "pp_sm3_24", "name": "Стеклопакет СМ3 24 мм (4М1-16-4М1)", "price": calc.GLAZING_PP.get("pp_sm3_24", 13600), "unit": "₽/м²", "desc": "Противопожарный по площади"},
        {"key": "pp_sm3_26", "name": "Стеклопакет СМ3 26 мм (5М1-16-5М1) EI60", "price": calc.GLAZING_PP.get("pp_sm3_26", 15000), "unit": "₽/м²", "desc": "Противопожарный EI60"},
        {"key": "pp_sm4_26", "name": "Стеклопакет СМ4 24-26 мм (4зак-16-4зак)", "price": calc.GLAZING_PP.get("pp_sm4_26", 16600), "unit": "₽/м²", "desc": "С закаленным стеклом"},
        {"key": "pp_sm4_26_ei60", "name": "Стеклопакет СМ4 закал. EI60 (5зак-16-5зак)", "price": calc.GLAZING_PP.get("pp_sm4_26_ei60", 18000), "unit": "₽/м²", "desc": "Огнестойкий закаленный EI60"},
    ]
    for it in glazing_pp_items:
        if it["key"] in ovr.get("glazing_pp", {}):
            it["price"] = float(ovr["glazing_pp"][it["key"]])
            it["overridden"] = True

    # 8. Остекление Техническое
    glazing_tech_items = [
        {"key": "tech_small_300x400", "name": "Тех. пакет до 0.25 м² (300х400, 24 мм)", "price": calc.GLAZING_TECH.get("tech_small_300x400", 3000), "unit": "₽/шт", "desc": "Малый техпакет"},
        {"key": "tech_small_600x400", "name": "Тех. пакет до 0.25 м² (600х400, 24 мм)", "price": calc.GLAZING_TECH.get("tech_small_600x400", 3500), "unit": "₽/шт", "desc": "Малый техпакет"},
        {"key": "tech_nonstand_24", "name": "Тех. стеклопакет нестандарт 24 мм", "price": calc.GLAZING_TECH.get("tech_nonstand_24", 4500), "unit": "₽/м²", "desc": "Не закаленное стекло"},
        {"key": "tech_zak_24", "name": "Закаленный стеклопакет 24 мм", "price": calc.GLAZING_TECH.get("tech_zak_24", 7400), "unit": "₽/м²", "desc": "Закаленное стекло"},
        {"key": "tech_tripleks_24_33", "name": "Триплекс 24 мм (3х3х12х3х3)", "price": calc.GLAZING_TECH.get("tech_tripleks_24_33", 8500), "unit": "₽/м²", "desc": "Ударопрочный триплекс"},
        {"key": "tech_tripleks_24_44", "name": "Триплекс 24 мм (4х4х8х4х4)", "price": calc.GLAZING_TECH.get("tech_tripleks_24_44", 10200), "unit": "₽/м²", "desc": "Ударопрочный триплекс"},
        {"key": "tech_tripleks_32", "name": "Триплекс стеклопакет 32 мм", "price": calc.GLAZING_TECH.get("tech_tripleks_32", 16600), "unit": "₽/м²", "desc": "Усиленный многослойный триплекс"},
    ]
    for it in glazing_tech_items:
        if it["key"] in ovr.get("glazing_tech", {}):
            it["price"] = float(ovr["glazing_tech"][it["key"]])
            it["overridden"] = True

    # 9. Рамки под стекло
    frames_items = [
        {"key": "simple_no_zinc", "name": "Рамка простая без цинка", "price": calc.FRAMES.get("simple_no_zinc", 1500), "unit": "₽/шт"},
        {"key": "simple_zinc", "name": "Рамка простая оцинкованная", "price": calc.FRAMES.get("simple_zinc", 2200), "unit": "₽/шт"},
        {"key": "volume_no_zinc", "name": "Рамка объемная без цинка", "price": calc.FRAMES.get("volume_no_zinc", 1500), "unit": "₽/шт"},
        {"key": "volume_zinc", "name": "Рамка объемная оцинкованная", "price": calc.FRAMES.get("volume_zinc", 2200), "unit": "₽/шт"},
        {"key": "round_no_zinc", "name": "Рамка круглая без цинка", "price": calc.FRAMES.get("round_no_zinc", 3200), "unit": "₽/шт"},
        {"key": "round_zinc", "name": "Рамка круглая оцинкованная", "price": calc.FRAMES.get("round_zinc", 5200), "unit": "₽/шт"},
        {"key": "glass_no_zinc", "name": "Отбойник на стекло без рамки без цинка", "price": calc.FRAMES.get("glass_no_zinc", 1200), "unit": "₽/шт"},
        {"key": "glass_zinc", "name": "Отбойник на стекло без рамки оцинкованный", "price": calc.FRAMES.get("glass_zinc", 2000), "unit": "₽/шт"},
        {"key": "stainless", "name": "Рамка из нержавеющей стали", "price": calc.FRAMES.get("stainless", 5000), "unit": "₽/шт"},
    ]
    for it in frames_items:
        if it["key"] in ovr.get("frames", {}):
            it["price"] = float(ovr["frames"][it["key"]])
            it["overridden"] = True

    # 10. Пороги, петли, отбойники
    bumpers_thresholds = [
        {"key": "auto_1leaf", "name": "Выпадающий порог на 1 створку рабочую", "price": calc.threshold_price("auto_1leaf"), "unit": "₽/шт"},
        {"key": "auto_2leaf", "name": "Выпадающий порог на доп. створку", "price": calc.threshold_price("auto_2leaf"), "unit": "₽/шт"},
        {"key": "auto_gate", "name": "Выпадающий порог на ворота (на обе створки)", "price": calc.threshold_price("auto_gate"), "unit": "₽/шт"},
        {"key": "prep_1p", "name": "Подготовка под выпадающий порог 1-пол.", "price": calc.threshold_price("prep_1p"), "unit": "₽/шт"},
        {"key": "prep_2p", "name": "Подготовка под выпадающий порог 2-пол.", "price": calc.threshold_price("prep_2p"), "unit": "₽/шт"},
        {"key": "stainless_threshold_1p", "name": "Накладка на порог из нерж. стали (1-пол.)", "price": calc.BOX_EXTRAS.get("stainless_threshold_1p", 1100), "unit": "₽/шт"},
        {"key": "stainless_threshold_2p", "name": "Накладка на порог из нерж. стали (2-пол.)", "price": calc.BOX_EXTRAS.get("stainless_threshold_2p", 2600), "unit": "₽/шт"},
        {"key": "inner_opening_1p", "name": "Внутреннее открывание (1-польная)", "price": calc.INNER_OPENING.get("1p", 300), "unit": "₽/шт"},
        {"key": "inner_opening_2p", "name": "Внутреннее открывание (2-польная)", "price": calc.INNER_OPENING.get("2p", 500), "unit": "₽/шт"},
        {"key": "extra_hinge", "name": "Дополнительная петля дверная", "price": calc.EXTRA_HINGE, "unit": "₽/шт"},
        {"key": "bumper_1side", "name": "Отбойник из нерж. ст на 1 сторону h≤300мм", "price": calc.BUMPERS.get("1side_h300", 1500), "unit": "₽/шт"},
        {"key": "bumper_2side", "name": "Отбойник из нерж. ст с 2 сторон h≤300мм", "price": calc.BUMPERS.get("2side_h300", 3000), "unit": "₽/шт"},
        {"key": "bumper_2leaf", "name": "Отбойник нерж. на 2 створки h≤300мм", "price": calc.BUMPERS.get("2leaf_h300", 3000), "unit": "₽/шт"},
        {"key": "bumper_2leaf_2side", "name": "Отбойник нерж. на 2 створки с 2 сторон", "price": calc.BUMPERS.get("2leaf_2side_h300", 6000), "unit": "₽/шт"},
        {"key": "bumper_glass_border", "name": "Обрамление нерж. сталью стеклопакета", "price": calc.BUMPERS.get("glass_border_stainless", 5000), "unit": "₽/шт"},
    ]
    for it in bumpers_thresholds:
        if it["key"] in ovr.get("bumpers_thresholds", {}):
            it["price"] = float(ovr["bumpers_thresholds"][it["key"]])
            it["overridden"] = True

    # 11. Фрамуги, решетки и люки
    framugi_grilles = [
        {"key": "dtm_leaf_blind", "name": "Глухая нерабочая створка к двупольной ДТМ", "price": calc.FRAMUGI.get("dtm_leaf_blind", 2000), "unit": "₽/шт"},
        {"key": "deaf_up_to_06", "name": "Фрамуга глухая до 0.6 м² (за изделие)", "price": calc.FRAMUGI.get("deaf_up_to_06", 7100), "unit": "₽/шт"},
        {"key": "deaf_nonstand", "name": "Фрамуга глухая съёмная нестандарт", "price": calc.FRAMUGI.get("deaf_nonstand", 7100), "unit": "₽/м²"},
        {"key": "with_glass", "name": "Фрамуга съёмная со стеклом (+ стекло)", "price": calc.FRAMUGI.get("with_glass", 7100), "unit": "₽/м²"},
        {"key": "with_vent", "name": "Фрамуга с вентиляционной решёткой", "price": calc.FRAMUGI.get("with_vent", 15500), "unit": "₽/м²"},
        {"key": "vent_standart", "name": "Вент. решётка стандарт (200х600, 300х600)", "price": calc.GRILLES_LUKES.get("vent_standart", 2000), "unit": "₽/шт"},
        {"key": "vent_nonstand", "name": "Вент. решётка нестандартный размер", "price": calc.GRILLES_LUKES.get("vent_nonstand", 8100), "unit": "₽/м²"},
        {"key": "luke_in_leaf", "name": "Лючок в полотне / окно раздаточное", "price": calc.GRILLES_LUKES.get("luke_in_leaf", 6100), "unit": "₽/шт"},
    ]
    for it in framugi_grilles:
        if it["key"] in ovr.get("framugi_grilles", {}):
            it["price"] = float(ovr["framugi_grilles"][it["key"]])
            it["overridden"] = True

    # 12. Доборы металлические
    dobory_items = [
        {"key": "1p_no_zinc", "name": "Доборы металл 1-створка без цинка (до 2400)", "price": calc.DOBOARY.get("1p_no_zinc", 25), "unit": "₽/мм"},
        {"key": "1p_zinc", "name": "Доборы металл 1-створка оцинковка (до 2400)", "price": calc.DOBOARY.get("1p_zinc", 45), "unit": "₽/мм"},
        {"key": "2p_no_zinc", "name": "Доборы металл 2-створка без цинка (до 2400)", "price": calc.DOBOARY.get("2p_no_zinc", 30), "unit": "₽/мм"},
        {"key": "2p_zinc", "name": "Доборы металл 2-створка оцинковка (до 2400)", "price": calc.DOBOARY.get("2p_zinc", 55), "unit": "₽/мм"},
        {"key": "nonstand_1p", "name": "Доборы нестандарт 1-польная (до 2430)", "price": calc.DOBOARY.get("nonstand_1p", 35), "unit": "₽/мм"},
        {"key": "nonstand_2p", "name": "Доборы нестандарт 2-польная (до 2430)", "price": calc.DOBOARY.get("nonstand_2p", 45), "unit": "₽/мм"},
        {"key": "nonstand_zinc", "name": "Доборы нестандарт оцинковка", "price": calc.DOBOARY.get("nonstand_zinc", 60), "unit": "₽/мм"},
    ]
    for it in dobory_items:
        if it["key"] in ovr.get("dobory", {}):
            it["price"] = float(ovr["dobory"][it["key"]])
            it["overridden"] = True

    custom_items = ovr.get("custom_items", [])

    return {
        "categories": [
            {"id": "raw_materials", "title": "🧱 Себестоимость сырья и материалов (ЦЕНЫ 26.10.2026)", "items": raw_materials},
            {"id": "base_constructions", "title": "🚪 Базовые конструкции дверей (Прайс-лист)", "items": base_constructions},
            {"id": "extra_solutions", "title": "⚡ Дополнительные решения (множественный выбор)", "items": extra_solutions_items},
            {"id": "locks", "title": "🔐 Замки и цилиндры", "items": locks_items},
            {"id": "handles", "title": "🚪 Ручки и антипаника", "items": handles_items},
            {"id": "closers", "title": "🔩 Доводчики и фурнитура доп.", "items": closers_items},
            {"id": "glazing_pp", "title": "🪟 Остекление противопожарное", "items": glazing_pp_items},
            {"id": "glazing_tech", "title": "🪟 Остекление техническое", "items": glazing_tech_items},
            {"id": "frames", "title": "🔲 Рамки под стекло", "items": frames_items},
            {"id": "bumpers_thresholds", "title": "🛡️ Пороги, петли, отбойники", "items": bumpers_thresholds},
            {"id": "framugi_grilles", "title": "📐 Фрамуги, решетки и люки", "items": framugi_grilles},
            {"id": "dobory", "title": "📏 Доборы металлические", "items": dobory_items},
        ],
        "custom_items": custom_items,
    }


@router.post("")
def update_door_prices(data: UpdatePricesIn, user: dict = Depends(get_optional_user)):
    """Обновляет цены для указанной категории (сохраняет в JSON и применяет в базу данных и рантайм)."""
    ovr = load_door_price_overrides()
    ovr.setdefault(data.category, {})
    
    for k, v in data.prices.items():
        ovr[data.category][k] = float(v)

    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    # Логируем и сохраняем в базу данных base_prices
    user_id = user["id"] if user else 1
    for k, v in data.prices.items():
        db_key = k
        if data.category == "raw_materials":
            db_key = k
        elif data.category == "extra_solutions":
            db_key = f"extra::{k}"
        elif data.category == "locks":
            db_key = f"cylinder::{k}" if k.startswith("kl_") or k == "no_cylinder" else f"lock::{k}"
        elif data.category == "handles":
            db_key = f"handle::{k}"
        elif data.category == "closers":
            db_key = f"closer::{k}"
        elif data.category == "bumpers_thresholds":
            db_key = f"threshold::{k}" if "auto" in k or "prep" in k else f"bumper::{k}"
        try:
            db.update_base_price(db_key, float(v), user_id)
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
