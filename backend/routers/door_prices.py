"""
FastAPI Router: Управление ценами на двери, материалы и фурнитуру
- Просмотр и редактирование названий и цен позиций по всем 12 разделам
- Добавление новых позиций в любой раздел с автогенерацией ключа/ID
- Удаление и восстановление позиций в разделах
- Персистентное хранение переопределений в door_price_overrides.json
- Синхронизация с таблицами base_prices и label_overrides в SQLite
- Мгновенное применение к расчётам calculator.py и схемам калькулятора ПП
"""

import json
import os
import re
import sys
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import database as db
import calculator as calc
from backend.auth import get_fire_company_user, get_optional_user

router = APIRouter(prefix="/api/door-prices", tags=["door-prices"])

DOOR_PRICES_OVERRIDE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "door_price_overrides.json"
)

# --- Транслитерация для автогенерации латинских ключей ---
_TRANSLIT_DICT = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e', 'ё': 'yo',
    'ж': 'zh', 'з': 'z', 'и': 'i', 'й': 'y', 'к': 'k', 'л': 'l', 'м': 'm',
    'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'у': 'u',
    'ф': 'f', 'х': 'kh', 'ц': 'ts', 'ч': 'ch', 'ш': 'sh', 'щ': 'sch',
    'ъ': '', 'ы': 'y', 'ь': '', 'э': 'e', 'ю': 'yu', 'я': 'ya',
}


def slugify_key(text: str) -> str:
    """Преобразует произвольное русское/английское название в безопасный латинский ID."""
    res = []
    for ch in text.lower():
        if ch in _TRANSLIT_DICT:
            res.append(_TRANSLIT_DICT[ch])
        elif ch.isalnum() or ch == '_':
            res.append(ch)
        elif ch.isspace() or ch in '-/.':
            res.append('_')
    slug = re.sub(r'_+', '_', ''.join(res)).strip('_')
    return slug or 'item'


# --- Базовые списки позиций по 12 разделам (заводские значения) ---
CATEGORY_METADATA = [
    {"id": "raw_materials", "title": "🧱 Себестоимость сырья и материалов (ЦЕНЫ 26.10.2026)"},
    {"id": "base_constructions", "title": "🚪 Базовые конструкции дверей (Прайс-лист)"},
    {"id": "extra_solutions", "title": "⚡ Дополнительные решения (множественный выбор)"},
    {"id": "locks", "title": "🔐 Замки и цилиндры"},
    {"id": "handles", "title": "🚪 Ручки и антипаника"},
    {"id": "closers", "title": "🔩 Доводчики и фурнитура доп."},
    {"id": "glazing_pp", "title": "🪟 Остекление противопожарное"},
    {"id": "glazing_tech", "title": "🪟 Остекление техническое"},
    {"id": "frames", "title": "🔲 Рамки под стекло"},
    {"id": "bumpers_thresholds", "title": "🛡️ Пороги, петли, отбойники"},
    {"id": "framugi_grilles", "title": "📐 Фрамуги, решетки и люки"},
    {"id": "dobory", "title": "📏 Доборы металлические"},
]

DEFAULT_ITEMS_BY_CATEGORY: Dict[str, List[Dict[str, Any]]] = {
    "raw_materials": [
        {"key": "metal_price", "name": "Металл х/к 08пс (1.0 - 2.0 мм)", "price": 71.0, "unit": "₽/кг", "desc": "71 000 руб/т (себестоимость сырья)"},
        {"key": "metal_galvanized_price", "name": "Металл оцинкованный (1.0 - 2.0 мм)", "price": 87.0, "unit": "₽/кг", "desc": "87 000 руб/т (себестоимость сырья)"},
        {"key": "minplita_price", "name": "Минплита базальтовая 125 плотность", "price": 10000.0, "unit": "₽/м³", "desc": "10 000 руб/м³ (ДПМ полотно)"},
        {"key": "minplita_150_price", "name": "Минплита базальтовая 150 плотность", "price": 11000.0, "unit": "₽/м³", "desc": "11 000 руб/м³ (повышенная огнестойкость)"},
        {"key": "hardware_base_kit", "name": "Базовый комплект фурнитуры (замок+ручка+цилиндр)", "price": 540.0, "unit": "₽/компл", "desc": "Замок 230р + ручка 210р + цилиндр 100р = 540р"},
        {"key": "paint_price", "name": "Порошковая краска RAL 7035", "price": 420.0, "unit": "₽/кг", "desc": "4.2 евро/кг по курсу ЦБ"},
        {"key": "glue_price", "name": "Полиуретановый клей Макромер", "price": 195.0, "unit": "₽/изд", "desc": "390 руб/кг (0.5 кг на створку)"},
        {"key": "labor_default", "name": "Базовые трудозатраты цеха", "price": 1700.0, "unit": "₽/изд", "desc": "Сдельная оплата сборки и сварки"},
        {"key": "overhead", "name": "Накладные расходы цеха", "price": 1000.0, "unit": "₽/изд", "desc": "Аренда, энергетика, ОХР"},
        {"key": "eur_rate", "name": "Курс евро (для валютных позиций)", "price": 100.0, "unit": "₽/€", "desc": "Для антипаники Doorlock и импортных замков"},
    ],
    "base_constructions": [
        {"key": "tech_single", "name": "Техническая 1-листовая (1-польная до 900х2130)", "price": 10900.0, "unit": "₽/изд", "desc": "Металл 1.2 мм, полотно 63 мм", "min_w": 600, "max_w": 900, "min_h": 1400, "max_h": 2130, "max_glass_pct": 80.0},
        {"key": "tech_double", "name": "Техническая 1-листовая (2-польная до 1300х2130)", "price": 14800.0, "unit": "₽/изд", "desc": "Металл 1.2 мм, полотно 63 мм", "min_w": 900, "max_w": 1300, "min_h": 1400, "max_h": 2130, "max_glass_pct": 80.0},
        {"key": "tech_nonstand_m2", "name": "Техническая 1-листовая нестандарт", "price": 5500.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр", "min_w": 500, "max_w": 2400, "min_h": 1000, "max_h": 2500, "max_glass_pct": 80.0},
        {"key": "tech_1p_std", "name": "Техническая утепленная 1п. (до 900х2130)", "price": 14400.0, "unit": "₽/изд", "desc": "Стандарт ДТМ-01", "min_w": 600, "max_w": 900, "min_h": 1400, "max_h": 2130, "max_glass_pct": 80.0},
        {"key": "tech_1p_m2", "name": "Техническая утепленная 1п. нестандарт", "price": 7600.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр", "min_w": 500, "max_w": 1300, "min_h": 1000, "max_h": 2500, "max_glass_pct": 80.0},
        {"key": "tech_2p_std", "name": "Техническая утепленная 2п. (до 1400х2130)", "price": 22600.0, "unit": "₽/изд", "desc": "Стандарт ДТМ-02", "min_w": 900, "max_w": 1400, "min_h": 1400, "max_h": 2130, "max_glass_pct": 80.0},
        {"key": "tech_2p_m2", "name": "Техническая утепленная 2п. нестандарт", "price": 7700.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр", "min_w": 1000, "max_w": 2500, "min_h": 1000, "max_h": 2500, "max_glass_pct": 80.0},
        {"key": "ei60_1p_std", "name": "Противопожарная EI-60 1п. (до 900х2130)", "price": 14700.0, "unit": "₽/изд", "desc": "Стандарт ДПМ-01", "min_w": 600, "max_w": 900, "min_h": 1400, "max_h": 2130, "max_glass_pct": 25.0},
        {"key": "ei60_1p_m2", "name": "Противопожарная EI-60 1п. нестандарт", "price": 7700.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр", "min_w": 500, "max_w": 1300, "min_h": 1000, "max_h": 2500, "max_glass_pct": 25.0},
        {"key": "ei60_2p_std", "name": "Противопожарная EI-60 2п. (до 1400х2130)", "price": 23100.0, "unit": "₽/изд", "desc": "Стандарт ДПМ-02", "min_w": 900, "max_w": 1400, "min_h": 1400, "max_h": 2130, "max_glass_pct": 25.0},
        {"key": "ei60_2p_m2", "name": "Противопожарная EI-60 2п. нестандарт", "price": 7800.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр", "min_w": 1000, "max_w": 2500, "min_h": 1000, "max_h": 2500, "max_glass_pct": 25.0},
        {"key": "eis60_1p_std", "name": "Дымогазонепроницаемая EIS-60 1п. (до 900х2130)", "price": 14850.0, "unit": "₽/изд", "desc": "Стандарт ДПМ-01 EIS", "min_w": 600, "max_w": 900, "min_h": 1400, "max_h": 2130, "max_glass_pct": 25.0},
        {"key": "eis60_1p_m2", "name": "Дымогазонепроницаемая EIS-60 1п. нестандарт", "price": 7750.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр", "min_w": 500, "max_w": 1300, "min_h": 1000, "max_h": 2500, "max_glass_pct": 25.0},
        {"key": "eis60_2p_std", "name": "Дымогазонепроницаемая EIS-60 2п. (до 1400х2130)", "price": 23250.0, "unit": "₽/изд", "desc": "Стандарт ДПМ-02 EIS", "min_w": 900, "max_w": 1400, "min_h": 1400, "max_h": 2130, "max_glass_pct": 25.0},
        {"key": "eis60_2p_m2", "name": "Дымогазонепроницаемая EIS-60 2п. нестандарт", "price": 7850.0, "unit": "₽/м²", "desc": "Прайс за 1 кв. метр", "min_w": 1000, "max_w": 2500, "min_h": 1000, "max_h": 2500, "max_glass_pct": 25.0},
        {"key": "eiws60_1p_std", "name": "ДПМ EIWS-60 1п. (до 900×2130)", "price": 14850.0, "unit": "₽/изд", "desc": "До указания отдельной цены применяется действующий расчёт EIS-60"},
        {"key": "eiws60_1p_m2", "name": "ДПМ EIWS-60 1п. нестандарт", "price": 7750.0, "unit": "₽/м²", "desc": "До указания отдельной цены применяется действующий расчёт EIS-60"},
        {"key": "eiws60_2p_std", "name": "ДПМ EIWS-60 2п. (до 1300×2130)", "price": 23250.0, "unit": "₽/изд", "desc": "До указания отдельной цены применяется действующий расчёт EIS-60"},
        {"key": "eiws60_2p_m2", "name": "ДПМ EIWS-60 2п. нестандарт", "price": 7850.0, "unit": "₽/м²", "desc": "До указания отдельной цены применяется действующий расчёт EIS-60"},
    ],
    "extra_solutions": [
        {"key": "prep_antipanic", "name": "Подготовка под систему антипаника", "price": 1000.0, "unit": "₽/изд", "desc": "Закладные под систему антипаника"},
        {"key": "prep_domofon", "name": "Подготовка под домофон / электромагн. замок", "price": 1000.0, "unit": "₽/изд", "desc": "Канал и усиление под электромагнитный замок"},
        {"key": "prep_skud", "name": "Подготовка под СКУД, под кабель-канал", "price": 1000.0, "unit": "₽/изд", "desc": "Канал под проводку для системы контроля доступа"},
        {"key": "prep_recessed_closer", "name": "Подготовка под врезной доводчик", "price": 1500.0, "unit": "₽/изд", "desc": "Фрезеровка и усиление короба и полотна"},
        {"key": "prep_closer", "name": "Подготовка под доводчик", "price": 500.0, "unit": "₽/изд", "desc": "Подготовка в коробе и полотне под доводчик"},
        {"key": "prep_gerkon", "name": "Подготовка под герконы", "price": 600.0, "unit": "₽/изд", "desc": "Отверстия и посадочные места под герконовые датчики"},
        {"key": "prep_coordinator", "name": "Координатор закрывания створок", "price": 3000.0, "unit": "₽/изд", "desc": "Координатор закрывания для двухстворчатых дверей"},
        {"key": "disassemblable_box", "name": "Разборная коробка (болтовое соединение)", "price": 3000.0, "unit": "₽/изд", "desc": "Разборный профиль на болтовых узлах"},
        {"key": "padlock_ears", "name": "Уши под навесной замок", "price": 200.0, "unit": "₽/изд", "desc": "Приварные проушины под замок"},
        {"key": "grounding_bolt", "name": "Болт под заземление", "price": 200.0, "unit": "₽/изд", "desc": "Медный/омедненный болт заземления"},
        {"key": "extended_box_1p", "name": "Расширенная коробка (1-польная)", "price": 500.0, "unit": "₽/изд", "desc": "Расширенный короб для однопольной двери"},
        {"key": "extended_box_2p", "name": "Расширенная коробка (2-польная)", "price": 1000.0, "unit": "₽/изд", "desc": "Расширенный короб для двупольной двери"},
        {"key": "extra_seal_contour", "name": "Дополнительный контур уплотнения", "price": 0.0, "unit": "₽/изд", "desc": "Входит в базовую комплектацию завода (0 ₽)"},
        {"key": "oversize_packaging", "name": "Упаковка негабаритных конструкций", "price": 500.0, "unit": "₽/изд", "desc": "Усиленная упаковка конструкций"},
        {"key": "stretch_wrap_1p", "name": "Обертывание полотна в стретч-пленку (1-пол.)", "price": 200.0, "unit": "₽/изд", "desc": "Защитная упаковка полотна в стретч"},
        {"key": "stretch_wrap_2p", "name": "Обертывание полотна в стретч-пленку (2-пол.)", "price": 400.0, "unit": "₽/изд", "desc": "Защитная упаковка полотна в стретч (2п)"},
    ],
    "locks": [
        {"key": "doorlock_pp", "name": "Doorlock п/п (базовый замок)", "price": 0.0, "unit": "₽/шт", "desc": "Входит в базовую комплектацию"},
        {"key": "apex_1900zn", "name": "Апекс 1900ZN п/п под раздельную ручку", "price": 700.0, "unit": "₽/шт", "desc": "Противопожарный под раздельную ручку"},
        {"key": "doorlock_1769c", "name": "Doorlock 1769C под раздельную ручку", "price": 700.0, "unit": "₽/шт", "desc": "Doorlock 1769C или аналоги"},
        {"key": "apex_30r", "name": "Замок Апекс 30-R под ручку-скобу", "price": 700.0, "unit": "₽/шт", "desc": "Под нажимную скобу"},
        {"key": "mettem_zkp2", "name": "Замок кодовый Меттэм ЖКП2", "price": 2000.0, "unit": "₽/шт", "desc": "Механический кодовый замок"},
        {"key": "antipanik", "name": "Замок антипаника", "price": 2500.0, "unit": "₽/шт", "desc": "Специальный замок под систему антипаники"},
        {"key": "mettem_zv4", "name": "Замок Меттэм ЗВ4 713.0.0", "price": 2200.0, "unit": "₽/шт", "desc": "Врезной сувальдный замок"},
        {"key": "kl_kl_40_40", "name": "Цилиндр 40/40 кл/кл", "price": 0.0, "unit": "₽/шт", "desc": "Входит в стандарт"},
        {"key": "kl_vert_40_40", "name": "Цилиндр 40/40 ключ/вертушка", "price": 300.0, "unit": "₽/шт", "desc": "Цилиндр с вертушкой (300 ₽)"},
        {"key": "kl_kl_45_45", "name": "Цилиндр 45/45 кл/кл", "price": 500.0, "unit": "₽/шт", "desc": "Нестандартный симметричный цилиндр"},
        {"key": "kl_none", "name": "Без цилиндра", "price": -100.0, "unit": "₽/шт", "desc": "Вычет из базовой комплектации"},
    ],
    "handles": [
        {"key": "doorlock_black", "name": "Doorlock черная на планке (базовая)", "price": 0.0, "unit": "₽/шт", "desc": "Входит в стандарт"},
        {"key": "fire_gray_chrome", "name": "Ручка пожарная (серая, хром)", "price": 600.0, "unit": "₽/шт", "desc": "Ручка на планке серая/хром"},
        {"key": "separate_black", "name": "Ручка раздельная чёрная на круглой накладке", "price": 800.0, "unit": "₽/шт", "desc": "Раздельная ручка"},
        {"key": "separate_chrome", "name": "Ручка раздельная хром", "price": 800.0, "unit": "₽/шт", "desc": "Хромированная раздельная"},
        {"key": "doorlock_chrome_no_cyl", "name": "Ручка пожарная без отверстия под цилиндр", "price": 800.0, "unit": "₽/шт", "desc": "Глухая накладка"},
        {"key": "skoba_200", "name": "Ручка-скоба хром 200 мм", "price": 1500.0, "unit": "₽/шт", "desc": "Ручка-скоба хром"},
        {"key": "skoba_300", "name": "Ручка-скоба хром 300 мм", "price": 1800.0, "unit": "₽/шт", "desc": "Ручка-скоба хром"},
        {"key": "skoba_800", "name": "Ручка-скоба хром 800 мм", "price": 5000.0, "unit": "₽/шт", "desc": "Ручка-скоба хром"},
        {"key": "skoba_1000", "name": "Ручка-скоба хром 1000 мм", "price": 6000.0, "unit": "₽/шт", "desc": "Ручка-скоба хром"},
        {"key": "antipanik_doorlock_1leaf", "name": "Штанга антипаника Doorlock (1 створка)", "price": 13000.0, "unit": "₽/шт", "desc": "130 евро по курсу"},
        {"key": "antipanik_doorlock_2leaf", "name": "Штанга антипаника Doorlock (2 створки)", "price": 30000.0, "unit": "₽/шт", "desc": "300 евро по курсу"},
        {"key": "antipanik_rod_1leaf", "name": "Штанга антипаника отеч. на 1 створку", "price": 8000.0, "unit": "₽/шт", "desc": "Отечественная антипаника"},
        {"key": "antipanik_rod_2leaf", "name": "Штанга антипаника отеч. на обе створки", "price": 12000.0, "unit": "₽/шт", "desc": "Отечественная на 2 створки"},
        {"key": "falling_handle", "name": "Ручка падающая", "price": 300.0, "unit": "₽/шт", "desc": "Падающая ручка"},
    ],
    "closers": [
        {"key": "prep", "name": "Подготовка под доводчик", "price": 500.0, "unit": "₽/изд", "desc": "Подготовка в коробе и полотне под доводчик"},
        {"key": "standard", "name": "Доводчик дверной навесной", "price": 2500.0, "unit": "₽/шт", "desc": "Стандартный навесной доводчик"},
        {"key": "recessed", "name": "Доводчик врезной", "price": 4500.0, "unit": "₽/шт", "desc": "Скрытый врезной доводчик"},
        {"key": "coordinator_fuaro", "name": "Координатор Fuaro Dc-1002 inox", "price": 3200.0, "unit": "₽/шт", "desc": "Координатор закрывания для 2-створчатых дверей"},
        {"key": "auto_shpingalet", "name": "Торцевые автоматические шпингалеты (2шт)", "price": 6500.0, "unit": "₽/компл", "desc": "Комплект автошпингалетов"},
        {"key": "hidden_hinge", "name": "Скрытая петля (только для ДТМ)", "price": 3500.0, "unit": "₽/шт", "desc": "Скрытая петля за 1 шт", "door_types": ["dtm", "dtm_single"]},
    ],
    "glazing_pp": [
        {"key": "pp_small_300x400", "name": "Малое до 300х400 мм (цена за шт.)", "price": 3500.0, "unit": "₽/шт", "desc": "Диапазон: макс. до 400×300 / 300×400, мин. 150×150 мм. Фиксированная цена за шт."},
        {"key": "pp_small_600x400", "name": "Малое до 600х400 мм (цена за шт.)", "price": 5000.0, "unit": "₽/шт", "desc": "Диапазон: макс. до 600×400 / 400×600, мин. 150×150 мм. Фиксированная цена за шт."},
        {"key": "pp_round_d400", "name": "Круглое до D-400 мм", "price": 7000.0, "unit": "₽/шт", "desc": "Круглый стеклопакет"},
        {"key": "pp_sm3_24", "name": "Стеклопакет СМ3 24 мм (4М1-16-4М1)", "price": 13600.0, "unit": "₽/м²", "desc": "Противопожарный по площади"},
        {"key": "pp_sm3_26", "name": "Стеклопакет СМ3 26 мм (5М1-16-5М1) EI60", "price": 15000.0, "unit": "₽/м²", "desc": "Противопожарный EI60"},
        {"key": "pp_sm4_26", "name": "Стеклопакет СМ4 24-26 мм (4зак-16-4зак)", "price": 16600.0, "unit": "₽/м²", "desc": "С закаленным стеклом"},
        {"key": "pp_sm4_26_ei60", "name": "Стеклопакет СМ4 закал. EI60 (5зак-16-5зак)", "price": 18000.0, "unit": "₽/м²", "desc": "Огнестойкий закаленный EI60"},
    ],
    "glazing_tech": [
        {"key": "tech_small_300x400", "name": "Тех. пакет до 300х400 мм (цена за шт.)", "price": 3000.0, "unit": "₽/шт", "desc": "Диапазон: макс. до 400×300 / 300×400, мин. 150×150 мм. Фиксированная цена за шт."},
        {"key": "tech_small_600x400", "name": "Тех. пакет до 600х400 мм (цена за шт.)", "price": 3500.0, "unit": "₽/шт", "desc": "Диапазон: макс. до 600×400 / 400×600, мин. 150×150 мм. Фиксированная цена за шт."},
        {"key": "tech_nonstand_24", "name": "Тех. стеклопакет нестандарт 24 мм", "price": 4500.0, "unit": "₽/м²", "desc": "Не закаленное стекло"},
        {"key": "tech_zak_24", "name": "Закаленный стеклопакет 24 мм", "price": 7400.0, "unit": "₽/м²", "desc": "Закаленное стекло"},
        {"key": "tech_tripleks_24_33", "name": "Триплекс 24 мм (3х3х12х3х3)", "price": 8500.0, "unit": "₽/м²", "desc": "Ударопрочный триплекс"},
        {"key": "tech_tripleks_24_44", "name": "Триплекс 24 мм (4х4х8х4х4)", "price": 10200.0, "unit": "₽/м²", "desc": "Ударопрочный триплекс"},
        {"key": "tech_tripleks_32", "name": "Триплекс стеклопакет 32 мм", "price": 16600.0, "unit": "₽/м²", "desc": "Усиленный многослойный триплекс"},
    ],
    "frames": [
        {"key": "simple_no_zinc", "name": "Рамка простая без цинка", "price": 1500.0, "unit": "₽/шт"},
        {"key": "simple_zinc", "name": "Рамка простая оцинкованная", "price": 2200.0, "unit": "₽/шт"},
        {"key": "volume_no_zinc", "name": "Рамка объемная без цинка", "price": 1500.0, "unit": "₽/шт"},
        {"key": "volume_zinc", "name": "Рамка объемная оцинкованная", "price": 2200.0, "unit": "₽/шт"},
        {"key": "round_no_zinc", "name": "Рамка круглая без цинка", "price": 3200.0, "unit": "₽/шт"},
        {"key": "round_zinc", "name": "Рамка круглая оцинкованная", "price": 5200.0, "unit": "₽/шт"},
        {"key": "glass_no_zinc", "name": "Отбойник на стекло без рамки без цинка", "price": 1200.0, "unit": "₽/шт"},
        {"key": "glass_zinc", "name": "Отбойник на стекло без рамки оцинкованный", "price": 2000.0, "unit": "₽/шт"},
        {"key": "stainless", "name": "Рамка из нержавеющей стали", "price": 5000.0, "unit": "₽/шт"},
    ],
    "bumpers_thresholds": [
        {"key": "auto_1leaf", "name": "Выпадающий порог на 1 створку рабочую", "price": 2500.0, "unit": "₽/шт"},
        {"key": "auto_2leaf", "name": "Выпадающий порог на доп. створку", "price": 3500.0, "unit": "₽/шт"},
        {"key": "auto_gate", "name": "Выпадающий порог на ворота (на обе створки)", "price": 6000.0, "unit": "₽/шт"},
        {"key": "prep_1p", "name": "Подготовка под выпадающий порог 1-пол.", "price": 800.0, "unit": "₽/шт"},
        {"key": "prep_2p", "name": "Подготовка под выпадающий порог 2-пол.", "price": 1500.0, "unit": "₽/шт"},
        {"key": "stainless_threshold_1p", "name": "Накладка на порог из нерж. стали (1-пол.)", "price": 1100.0, "unit": "₽/шт"},
        {"key": "stainless_threshold_2p", "name": "Накладка на порог из нерж. стали (2-пол.)", "price": 2600.0, "unit": "₽/шт"},
        {"key": "inner_opening_1p", "name": "Внутреннее открывание (1-польная)", "price": 300.0, "unit": "₽/шт"},
        {"key": "inner_opening_2p", "name": "Внутреннее открывание (2-польная)", "price": 500.0, "unit": "₽/шт"},
        {"key": "extra_hinge", "name": "Дополнительная петля дверная", "price": 400.0, "unit": "₽/шт"},
        {"key": "bumper_1side", "name": "Отбойник из нерж. ст на 1 сторону h≤300мм", "price": 1500.0, "unit": "₽/шт"},
        {"key": "bumper_2side", "name": "Отбойник из нерж. ст с 2 сторон h≤300мм", "price": 3000.0, "unit": "₽/шт"},
        {"key": "bumper_2leaf", "name": "Отбойник нерж. на 2 створки h≤300мм", "price": 3000.0, "unit": "₽/шт"},
        {"key": "bumper_2leaf_2side", "name": "Отбойник нерж. на 2 створки с 2 сторон", "price": 6000.0, "unit": "₽/шт"},
        {"key": "bumper_glass_border", "name": "Обрамление нерж. сталью стеклопакета", "price": 5000.0, "unit": "₽/шт"},
    ],
    "framugi_grilles": [
        {"key": "dtm_leaf_blind", "name": "Глухая нерабочая створка к двупольной ДТМ", "price": 2000.0, "unit": "₽/шт"},
        {"key": "deaf_up_to_06", "name": "Фрамуга глухая до 0.6 м² (за изделие)", "price": 7100.0, "unit": "₽/шт", "min_w": 300, "max_w": 3000, "min_h": 200, "max_h": 1500, "max_glass_pct": 0.0},
        {"key": "deaf_nonstand", "name": "Фрамуга глухая съёмная нестандарт", "price": 7100.0, "unit": "₽/м²", "min_w": 300, "max_w": 3000, "min_h": 200, "max_h": 1500, "max_glass_pct": 0.0},
        {"key": "with_glass", "name": "Фрамуга съёмная со стеклом (+ стекло)", "price": 7100.0, "unit": "₽/м²", "min_w": 300, "max_w": 3000, "min_h": 200, "max_h": 1500, "max_glass_pct": 85.0},
        {"key": "with_vent", "name": "Фрамуга с вентиляционной решёткой", "price": 15500.0, "unit": "₽/м²", "min_w": 300, "max_w": 3000, "min_h": 200, "max_h": 1500, "max_glass_pct": 0.0},
        {"key": "vent_standart", "name": "Вент. решётка стандарт (200х600, 300х600)", "price": 2000.0, "unit": "₽/шт"},
        {"key": "vent_nonstand", "name": "Вент. решётка нестандартный размер", "price": 8100.0, "unit": "₽/м²"},
        {"key": "luke_in_leaf", "name": "Лючок в полотне / окно раздаточное", "price": 6100.0, "unit": "₽/шт"},
    ],
    "dobory": [
        {"key": "1p_no_zinc", "name": "Доборы металл 1-створка без цинка (до 2400)", "price": 25.0, "unit": "₽/мм"},
        {"key": "1p_zinc", "name": "Доборы металл 1-створка оцинковка (до 2400)", "price": 45.0, "unit": "₽/мм"},
        {"key": "2p_no_zinc", "name": "Доборы металл 2-створка без цинка (до 2400)", "price": 30.0, "unit": "₽/мм"},
        {"key": "2p_zinc", "name": "Доборы металл 2-створка оцинковка (до 2400)", "price": 55.0, "unit": "₽/мм"},
        {"key": "nonstand_1p", "name": "Доборы нестандарт 1-польная (до 2430)", "price": 35.0, "unit": "₽/мм"},
        {"key": "nonstand_2p", "name": "Доборы нестандарт 2-польная (до 2430)", "price": 45.0, "unit": "₽/мм"},
        {"key": "nonstand_zinc", "name": "Доборы нестандарт оцинковка", "price": 60.0, "unit": "₽/мм"},
    ],
}


def load_door_price_overrides() -> Dict[str, Any]:
    """Читает файл переопределений цен, названий и структуры."""
    if not os.path.exists(DOOR_PRICES_OVERRIDE_PATH):
        return {}
    try:
        with open(DOOR_PRICES_OVERRIDE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_door_price_overrides(overrides: Dict[str, Any]):
    """Записывает переопределения цен в JSON-файл."""
    with open(DOOR_PRICES_OVERRIDE_PATH, "w", encoding="utf-8") as f:
        json.dump(overrides, f, ensure_ascii=False, indent=2)


def apply_overrides_to_calculator():
    """Синхронизирует активные переопределения цен, названий и добавленные позиции с рантаймом calculator.py."""
    ovr = load_door_price_overrides()
    calc.EIWS60_PRICE_OVERRIDES = {
        key: float(value) for key, value in ovr.get("base_constructions", {}).items()
        if key in {"eiws60_1p_std", "eiws60_1p_m2", "eiws60_2p_std", "eiws60_2p_m2"}
    }

    # Справочники удалённых ключей
    deleted_map = ovr.get("deleted", {})
    names_map = ovr.get("names", {})
    added_map = ovr.get("added", {})

    # 1. Замки и цилиндры
    del_locks = set(deleted_map.get("locks", []))
    for k in del_locks:
        calc.LOCKS.pop(k, None)
        calc.LOCK_LABELS.pop(k, None)
        calc.CYLINDERS.pop(k, None)
        calc.CYLINDER_LABELS.pop(k, None)

    for item in added_map.get("locks", []):
        k = item["key"]
        if k in del_locks:
            continue
        p = float(item.get("price", 0))
        n = item.get("name", k)
        if k.startswith("kl_") or "цилиндр" in n.lower():
            calc.CYLINDERS[k] = p
            calc.CYLINDER_LABELS[k] = n
        else:
            calc.LOCKS[k] = p
            calc.LOCK_LABELS[k] = n

    for k, v in ovr.get("locks", {}).items():
        if k in del_locks:
            continue
        if k in calc.LOCKS:
            calc.LOCKS[k] = float(v)
        if k in calc.CYLINDERS:
            calc.CYLINDERS[k] = float(v)

    for k, n in names_map.get("locks", {}).items():
        if k in calc.LOCK_LABELS:
            calc.LOCK_LABELS[k] = n
        if k in calc.CYLINDER_LABELS:
            calc.CYLINDER_LABELS[k] = n
        if k in calc.CYLINDER_LABELS:
            calc.CYLINDER_LABELS[k] = n

    # 2. Ручки
    del_handles = set(deleted_map.get("handles", []))
    for k in del_handles:
        calc.HANDLES.pop(k, None)
        calc.HANDLE_LABELS.pop(k, None)

    for item in added_map.get("handles", []):
        k = item["key"]
        if k in del_handles:
            continue
        calc.HANDLES[k] = float(item.get("price", 0))
        calc.HANDLE_LABELS[k] = item.get("name", k)

    for k, v in ovr.get("handles", {}).items():
        if k in del_handles:
            continue
        if k in calc.HANDLES:
            calc.HANDLES[k] = float(v)

    for k, n in names_map.get("handles", {}).items():
        if k in calc.HANDLE_LABELS:
            calc.HANDLE_LABELS[k] = n

    # 3. Доводчики
    del_closers = set(deleted_map.get("closers", []))
    for k in del_closers:
        calc.CLOSERS.pop(k, None)
        calc.CLOSER_LABELS.pop(k, None)

    for item in added_map.get("closers", []):
        k = item["key"]
        if k in del_closers:
            continue
        calc.CLOSERS[k] = float(item.get("price", 0))
        calc.CLOSER_LABELS[k] = item.get("name", k)

    for k, v in ovr.get("closers", {}).items():
        if k in del_closers:
            continue
        if k in calc.CLOSERS:
            calc.CLOSERS[k] = float(v)

    for k, n in names_map.get("closers", {}).items():
        if k in calc.CLOSER_LABELS:
            calc.CLOSER_LABELS[k] = n

    # 4. Дополнительные решения (множественный выбор)
    del_extras = set(deleted_map.get("extra_solutions", []))
    for k in del_extras:
        calc.EXTRA_SOLUTIONS.pop(k, None)
    if ("extended_box_1p" in del_extras and "extended_box_2p" in del_extras) or "extended_box" in del_extras:
        calc.EXTRA_SOLUTIONS.pop("extended_box", None)
    if ("stretch_wrap_1p" in del_extras and "stretch_wrap_2p" in del_extras) or "stretch_wrap" in del_extras:
        calc.EXTRA_SOLUTIONS.pop("stretch_wrap", None)

    for item in added_map.get("extra_solutions", []):
        k = item["key"]
        if k in del_extras:
            continue
        calc.EXTRA_SOLUTIONS[k] = {
            "name": item.get("name", k),
            "price_1p": float(item.get("price", 0)),
            "price_2p": float(item.get("price_2p") or item.get("price", 0)),
            "unit": item.get("unit", "₽/изд"),
            "desc": item.get("desc", ""),
        }

    for k, v in ovr.get("extra_solutions", {}).items():
        if k in del_extras:
            continue
        if k == "extended_box_1p" and "extended_box" in calc.EXTRA_SOLUTIONS:
            calc.EXTRA_SOLUTIONS["extended_box"]["price_1p"] = float(v)
        elif k == "extended_box_2p" and "extended_box" in calc.EXTRA_SOLUTIONS:
            calc.EXTRA_SOLUTIONS["extended_box"]["price_2p"] = float(v)
        elif k == "stretch_wrap_1p" and "stretch_wrap" in calc.EXTRA_SOLUTIONS:
            calc.EXTRA_SOLUTIONS["stretch_wrap"]["price_1p"] = float(v)
        elif k == "stretch_wrap_2p" and "stretch_wrap" in calc.EXTRA_SOLUTIONS:
            calc.EXTRA_SOLUTIONS["stretch_wrap"]["price_2p"] = float(v)
        elif k in calc.EXTRA_SOLUTIONS:
            calc.EXTRA_SOLUTIONS[k]["price_1p"] = float(v)
            if not calc.EXTRA_SOLUTIONS[k].get("price_2p"):
                calc.EXTRA_SOLUTIONS[k]["price_2p"] = float(v)

    for k, n in names_map.get("extra_solutions", {}).items():
        if k in calc.EXTRA_SOLUTIONS:
            calc.EXTRA_SOLUTIONS[k]["name"] = n

    # 5. Остекление ПП
    del_glaz_pp = set(deleted_map.get("glazing_pp", []))
    for k in del_glaz_pp:
        calc.GLAZING_PP.pop(k, None)

    for item in added_map.get("glazing_pp", []):
        k = item["key"]
        if k in del_glaz_pp:
            continue
        calc.GLAZING_PP[k] = float(item.get("price", 0))

    for k, v in ovr.get("glazing_pp", {}).items():
        if k in del_glaz_pp:
            continue
        if k in calc.GLAZING_PP:
            calc.GLAZING_PP[k] = float(v)

    # 6. Остекление Техническое
    del_glaz_tech = set(deleted_map.get("glazing_tech", []))
    for k in del_glaz_tech:
        calc.GLAZING_TECH.pop(k, None)

    for item in added_map.get("glazing_tech", []):
        k = item["key"]
        if k in del_glaz_tech:
            continue
        calc.GLAZING_TECH[k] = float(item.get("price", 0))

    for k, v in ovr.get("glazing_tech", {}).items():
        if k in del_glaz_tech:
            continue
        if k in calc.GLAZING_TECH:
            calc.GLAZING_TECH[k] = float(v)

    # 7. Рамки
    del_frames = set(deleted_map.get("frames", []))
    for k in del_frames:
        calc.FRAMES.pop(k, None)

    for item in added_map.get("frames", []):
        k = item["key"]
        if k in del_frames:
            continue
        calc.FRAMES[k] = float(item.get("price", 0))

    for k, v in ovr.get("frames", {}).items():
        if k in del_frames:
            continue
        if k in calc.FRAMES:
            calc.FRAMES[k] = float(v)

    # 8. Фрамуги и решетки
    del_framugi = set(deleted_map.get("framugi_grilles", []))
    for k in del_framugi:
        calc.FRAMUGI.pop(k, None)
        calc.GRILLES_LUKES.pop(k, None)

    for k, v in ovr.get("framugi_grilles", {}).items():
        if k in del_framugi:
            continue
        if k in calc.FRAMUGI:
            calc.FRAMUGI[k] = float(v)
        elif k in calc.GRILLES_LUKES:
            calc.GRILLES_LUKES[k] = float(v)

    for item in added_map.get("framugi_grilles", []):
        if item["key"] not in del_framugi:
            calc.FRAMUGI[item["key"]] = float(item.get("price", 0))

    # 8.5 Пороги, петли, отбойники
    _BUMPER_KEY_MAP = {
        "bumper_1side": "1side_h300",
        "bumper_2side": "2side_h300",
        "bumper_2leaf": "2leaf_h300",
        "bumper_2leaf_2side": "2leaf_2side_h300",
        "bumper_glass_border": "glass_border_stainless",
    }
    del_bt = set(deleted_map.get("bumpers_thresholds", []))
    for k in del_bt:
        calc.THRESHOLDS.pop(k, None)
        calc.THRESHOLD_LABELS.pop(k, None)
        bk = _BUMPER_KEY_MAP.get(k, k)
        calc.BUMPERS.pop(bk, None)

    for item in added_map.get("bumpers_thresholds", []):
        k = item["key"]
        if k in del_bt:
            continue
        p = float(item.get("price", 0))
        n = item.get("name", k)
        if k.startswith("bumper_") or "отбойник" in n.lower() or "обрамление" in n.lower():
            calc.BUMPERS[_BUMPER_KEY_MAP.get(k, k)] = p
        elif k != "extra_hinge" and not k.startswith("inner_opening") and not k.startswith("stainless_threshold"):
            calc.THRESHOLDS[k] = p
            calc.THRESHOLD_LABELS[k] = n

    for k, v in ovr.get("bumpers_thresholds", {}).items():
        if k in del_bt:
            continue
        p = float(v)
        if k in _BUMPER_KEY_MAP:
            calc.BUMPERS[_BUMPER_KEY_MAP[k]] = p
        elif k in calc.BUMPERS:
            calc.BUMPERS[k] = p
        elif k in calc.THRESHOLDS:
            calc.THRESHOLDS[k] = p
        elif k == "extra_hinge":
            calc.EXTRA_HINGE = p

    for k, n in names_map.get("bumpers_thresholds", {}).items():
        if k in calc.THRESHOLD_LABELS:
            calc.THRESHOLD_LABELS[k] = n

    # 9. Доборы
    for k, v in ovr.get("dobory", {}).items():
        if k in calc.DOBOARY:
            calc.DOBOARY[k] = float(v)

    for item in added_map.get("dobory", []):
        calc.DOBOARY[item["key"]] = float(item.get("price", 0))

    # 10. Старые кастомные элементы (для обратной совместимости)
    for custom in ovr.get("custom_items", []):
        cat = custom.get("category")
        k = custom.get("key")
        p = float(custom.get("price", 0))
        n = custom.get("name", k)
        if cat == "locks" and k:
            calc.LOCKS[k] = p
            calc.LOCK_LABELS[k] = n
        elif cat == "handles" and k:
            calc.HANDLES[k] = p
            calc.HANDLE_LABELS[k] = n
        elif cat == "closers" and k:
            calc.CLOSERS[k] = p
            calc.CLOSER_LABELS[k] = n
        elif cat == "extra_solutions" and k:
            calc.EXTRA_SOLUTIONS[k] = {
                "name": n,
                "price_1p": p,
                "price_2p": p,
                "unit": custom.get("unit", "₽/изд"),
                "desc": custom.get("description", ""),
            }


# Первичная инициализация при импорте роутера
apply_overrides_to_calculator()


# --- Pydantic модели и проверки прав ---

DOOR_TYPE_CHOICES = [
    {"key": "dpm_ei60", "label": "ДПМ EI-60"},
    {"key": "dpm_eis60", "label": "ДПМ EIS-60"},
    {"key": "dpm_eiws60", "label": "ДПМ EIWS-60"},
    {"key": "dtm", "label": "ДТМ (утепл.)"},
    {"key": "dtm_single", "label": "ДТМ (1-лист)"},
    {"key": "lpm_ei60", "label": "ЛПМ (люк п/п)"},
    {"key": "ltm", "label": "ЛТМ (люк техн.)"},
    {"key": "framuga", "label": "Фрамуга"},
]

LEAF_TYPE_CHOICES = [
    {"key": "1p", "label": "1"},
    {"key": "2p", "label": "2"},
]

# Категории, к которым логически применимы фильтры по типам дверей и польности (фурнитура, решения, опции).
# Базовые конструкции и себестоимость сырья исключены, так как сырье универсально, а базовая конструкция сама определяет модель.
APPLICABLE_CATEGORIES = {
    "locks", "handles", "closers", "extra_solutions",
    "bumpers_thresholds", "frames", "glazing_pp", "glazing_tech",
    "framugi_grilles", "dobory",
}

DOOR_TYPE_DEFAULT_MAP: Dict[str, List[str]] = {
    "closers:hidden_hinge": ["dtm", "dtm_single"],
    "extra_solutions:hidden_hinge": ["dtm", "dtm_single"],
}

LEAF_TYPE_DEFAULT_MAP: Dict[str, List[str]] = {
    "handles:antipanik_doorlock_1leaf": ["1p"],
    "handles:antipanik_doorlock_2leaf": ["2p"],
    "handles:antipanik_rod_1leaf": ["1p"],
    "handles:antipanik_rod_2leaf": ["2p"],
    "closers:coordinator_fuaro": ["2p"],
    "closers:auto_shpingalet": ["2p"],
    "bumpers_thresholds:bumper_1leaf": ["1p"],
    "bumpers_thresholds:bumper_2leaf": ["2p"],
    "bumpers_thresholds:stainless_threshold_1p": ["1p"],
    "bumpers_thresholds:stainless_threshold_2p": ["2p"],
    "extra_solutions:extended_box_1p": ["1p"],
    "extra_solutions:extended_box_2p": ["2p"],
    "extra_solutions:stretch_wrap_1p": ["1p"],
    "extra_solutions:stretch_wrap_2p": ["2p"],
}


def get_item_door_types(category: str, key: str, ovr: dict) -> List[str]:
    """Возвращает привязку позиции к типам дверей с учётом переопределений и базовых настроек."""
    if category not in APPLICABLE_CATEGORIES:
        return []
    dt_map = ovr.get("item_door_types", {})
    if f"{category}:{key}" in dt_map:
        return dt_map[f"{category}:{key}"]
    return DOOR_TYPE_DEFAULT_MAP.get(f"{category}:{key}", [])


def get_item_leaf_types(category: str, key: str, ovr: dict) -> List[str]:
    """Возвращает привязку позиции к польности (1-польные / 2-польные) с учётом переопределений и базовых настроек."""
    if category not in APPLICABLE_CATEGORIES:
        return []
    lt_map = ovr.get("item_leaf_types", {})
    if f"{category}:{key}" in lt_map:
        return lt_map[f"{category}:{key}"]
    return LEAF_TYPE_DEFAULT_MAP.get(f"{category}:{key}", [])


def get_item_limits(category: str, key: str, ovr: dict, base_item: Optional[dict] = None) -> dict:
    """Возвращает предельные габариты и макс. процент остекления для позиции (Вариант В)."""
    base = base_item or {}
    lim_map = ovr.get("item_limits", {})
    overridden = lim_map.get(f"{category}:{key}") or lim_map.get(key) or {}
    return {
        "min_w": overridden.get("min_w") if overridden.get("min_w") is not None else base.get("min_w"),
        "max_w": overridden.get("max_w") if overridden.get("max_w") is not None else base.get("max_w"),
        "min_h": overridden.get("min_h") if overridden.get("min_h") is not None else base.get("min_h"),
        "max_h": overridden.get("max_h") if overridden.get("max_h") is not None else base.get("max_h"),
        "max_glass_pct": overridden.get("max_glass_pct") if overridden.get("max_glass_pct") is not None else base.get("max_glass_pct"),
    }


def get_effective_dimension_limits() -> Dict[str, Dict[str, Any]]:
    """Возвращает актуальную карту лимитов габаритов для калькулятора."""
    ovr = load_door_price_overrides()
    res = {}
    for cat_id in ["base_constructions", "framugi_grilles"]:
        for it in DEFAULT_ITEMS_BY_CATEGORY.get(cat_id, []):
            k = it["key"]
            lims = get_item_limits(cat_id, k, ovr, it)
            if any(v is not None for v in lims.values()):
                res[k] = lims
    return res


def check_price_edit_permission(user: Optional[dict]):
    """Проверка прав на редактирование прайса (платформ-админ, директор, начальник отдела продаж, админ)."""
    if not user:
        return True
    role = user.get("company_role") or user.get("role")
    if user.get("platform_admin") or role in ("admin", "director", "head_sales"):
        return True
    perms = user.get("permissions") or {}
    if (user.get("company_permissions") or {}).get("prices.edit") or perms.get("edit_prices") or perms.get("prices.edit") or perms.get("settings.edit"):
        return True
    raise HTTPException(status_code=403, detail="Недостаточно прав: редактировать прайс может начальник отдела продаж или администратор")


class UpdatePricesIn(BaseModel):
    category: str
    prices: Optional[Dict[str, float]] = None
    names: Optional[Dict[str, str]] = None
    limits: Optional[Dict[str, Dict[str, Any]]] = None


class UpdateItemLimitsIn(BaseModel):
    category: str
    key: str
    min_w: Optional[int] = None
    max_w: Optional[int] = None
    min_h: Optional[int] = None
    max_h: Optional[int] = None
    max_glass_pct: Optional[float] = None


class UpdateDoorTypesIn(BaseModel):
    category: str
    key: str
    door_types: List[str]


class UpdateLeafTypesIn(BaseModel):
    category: str
    key: str
    leaf_types: List[str]


class AddDoorItemIn(BaseModel):
    category: str
    name: str
    price: float
    key: Optional[str] = None
    price_2p: Optional[float] = None
    unit: Optional[str] = "₽/шт"
    desc: Optional[str] = ""
    door_types: Optional[List[str]] = None
    leaf_types: Optional[List[str]] = None
    is_cylinder: bool = False


class EditDoorItemIn(BaseModel):
    category: str
    key: str
    name: str
    price: float
    price_2p: Optional[float] = None
    unit: Optional[str] = None
    desc: Optional[str] = None
    door_types: Optional[List[str]] = None
    leaf_types: Optional[List[str]] = None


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
    Возвращает каталог всех 12 категорий с учетом пользовательских переименований,
    измененных цен, добавленных новых позиций, фильтрации типов дверей и исключения удаленных.
    """
    ovr = load_door_price_overrides()
    deleted_map = ovr.get("deleted", {})
    names_map = ovr.get("names", {})
    added_map = ovr.get("added", {})
    dt_map = ovr.get("item_door_types", {})

    result_categories = []

    for meta in CATEGORY_METADATA:
        cat_id = meta["id"]
        cat_title = meta["title"]

        base_items = [dict(it) for it in DEFAULT_ITEMS_BY_CATEGORY.get(cat_id, [])]
        del_set = set(deleted_map.get(cat_id, []))

        # 1. Применяем изменения к базовым позициям
        items = []
        is_app = cat_id in APPLICABLE_CATEGORIES
        for it in base_items:
            k = it["key"]
            if k in del_set:
                continue

            it["is_applicable"] = is_app
            if is_app:
                it["door_types"] = get_item_door_types(cat_id, k, ovr)
                it["leaf_types"] = get_item_leaf_types(cat_id, k, ovr)
            else:
                it["door_types"] = []
                it["leaf_types"] = []

            # Предельные габариты и остекление (Вариант В)
            it.update(get_item_limits(cat_id, k, ovr, it))

            # Проверяем переименование
            if cat_id in names_map and k in names_map[cat_id]:
                it["name"] = names_map[cat_id][k]
                it["name_overridden"] = True

            # Проверяем изменение цены
            if cat_id in ovr and isinstance(ovr[cat_id], dict) and k in ovr[cat_id]:
                it["price"] = float(ovr[cat_id][k])
                it["overridden"] = True
            elif "prices" in ovr and cat_id in ovr["prices"] and k in ovr["prices"][cat_id]:
                it["price"] = float(ovr["prices"][cat_id][k])
                it["overridden"] = True

            items.append(it)

        # 2. Добавляем новые пользовательские позиции в эту категорию
        for added_it in added_map.get(cat_id, []):
            k = added_it["key"]
            if k in del_set:
                continue
            item_copy = dict(added_it)
            item_copy["is_custom"] = True
            item_copy["is_applicable"] = is_app

            if is_app:
                item_copy["door_types"] = get_item_door_types(cat_id, k, ovr)
                item_copy["leaf_types"] = get_item_leaf_types(cat_id, k, ovr)
            else:
                item_copy["door_types"] = []
                item_copy["leaf_types"] = []

            # Предельные габариты и остекление (Вариант В)
            item_copy.update(get_item_limits(cat_id, k, ovr, added_it))

            if cat_id in names_map and k in names_map[cat_id]:
                item_copy["name"] = names_map[cat_id][k]
                item_copy["name_overridden"] = True

            if cat_id in ovr and isinstance(ovr[cat_id], dict) and k in ovr[cat_id]:
                item_copy["price"] = float(ovr[cat_id][k])
                item_copy["overridden"] = True
            elif "prices" in ovr and cat_id in ovr["prices"] and k in ovr["prices"][cat_id]:
                item_copy["price"] = float(ovr["prices"][cat_id][k])
                item_copy["overridden"] = True

            items.append(item_copy)

        result_categories.append({
            "id": cat_id,
            "title": cat_title,
            "is_applicable": is_app,
            "items": items,
        })

    return {
        "categories": result_categories,
        "custom_items": ovr.get("custom_items", []),
        "door_types": DOOR_TYPE_CHOICES,
        "leaf_types": LEAF_TYPE_CHOICES,
        "applicable_categories": list(APPLICABLE_CATEGORIES),
    }


@router.post("")
def update_door_prices(data: UpdatePricesIn, user: dict = Depends(get_optional_user)):
    """
    Массово сохраняет изменённые цены, названия и лимиты габаритов в выбранном разделе.
    Синхронизирует с JSON, таблицами base_prices/label_overrides и рантаймом калькулятора.
    """
    check_price_edit_permission(user)
    ovr = load_door_price_overrides()
    user_id = user["id"] if user else 1

    # Обновление цен
    if data.prices:
        cat_prices = ovr.setdefault(data.category, {})
        for k, v in data.prices.items():
            cat_prices[k] = float(v)

            # Сохранение в SQLite base_prices
            db_key = k
            if data.category == "extra_solutions":
                db_key = f"extra::{k}"
            elif data.category == "locks":
                db_key = f"cylinder::{k}" if k.startswith("kl_") or k in calc.CYLINDERS else f"lock::{k}"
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

    # Обновление названий
    if data.names:
        names_map = ovr.setdefault("names", {})
        cat_names = names_map.setdefault(data.category, {})
        for k, name in data.names.items():
            clean_name = name.strip()
            if clean_name:
                cat_names[k] = clean_name
                # Сохраняем переименование в label_overrides в SQLite
                try:
                    db.set_label_override(data.category, k, clean_name, user_id=user_id, company_code='fire_doors')
                except Exception:
                    pass

    # Обновление предельных габаритов и остекления (Вариант В)
    if data.limits:
        lim_map = ovr.setdefault("item_limits", {})
        for k, v in data.limits.items():
            if isinstance(v, dict):
                ck = f"{data.category}:{k}"
                cur = lim_map.get(ck, {})
                lim_map[ck] = {
                    "min_w": int(v["min_w"]) if v.get("min_w") is not None else cur.get("min_w"),
                    "max_w": int(v["max_w"]) if v.get("max_w") is not None else cur.get("max_w"),
                    "min_h": int(v["min_h"]) if v.get("min_h") is not None else cur.get("min_h"),
                    "max_h": int(v["max_h"]) if v.get("max_h") is not None else cur.get("max_h"),
                    "max_glass_pct": float(v["max_glass_pct"]) if v.get("max_glass_pct") is not None else cur.get("max_glass_pct"),
                }

    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    return {
        "ok": True,
        "category": data.category,
        "updated_prices_count": len(data.prices or {}),
        "updated_names_count": len(data.names or {}),
        "updated_limits_count": len(data.limits or {}),
    }


@router.post("/item-limits")
def update_item_limits(data: UpdateItemLimitsIn, user: dict = Depends(get_optional_user)):
    """Сохраняет предельные габариты и макс. процент остекления для конкретной позиции."""
    check_price_edit_permission(user)
    ovr = load_door_price_overrides()
    lim_map = ovr.setdefault("item_limits", {})
    ck = f"{data.category}:{data.key}"
    lim_map[ck] = {
        "min_w": data.min_w,
        "max_w": data.max_w,
        "min_h": data.min_h,
        "max_h": data.max_h,
        "max_glass_pct": data.max_glass_pct,
    }
    save_door_price_overrides(ovr)
    return {"ok": True, "key": ck, "limits": lim_map[ck]}


@router.post("/item")
def add_door_item(data: AddDoorItemIn, user: dict = Depends(get_fire_company_user)):
    """
    Добавляет новую позицию в указанный раздел.
    Если ключ не указан, автоматически генерирует уникальный латинский ключ из названия.
    """
    check_price_edit_permission(user)
    ovr = load_door_price_overrides()
    added_map = ovr.setdefault("added", {})
    cat_added = added_map.setdefault(data.category, [])
    del_set = set(ovr.get("deleted", {}).get(data.category, []))

    # Формируем и проверяем ключ
    clean_name = data.name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Название позиции не может быть пустым")

    if data.key and data.key.strip():
        base_key = slugify_key(data.key.strip())
    else:
        base_key = slugify_key(clean_name)

    if data.category == "locks" and (data.is_cylinder or "цилиндр" in clean_name.casefold()) and not base_key.startswith("kl_"):
        base_key = f"kl_{base_key}"

    # Обеспечиваем уникальность ключа в пределах категории
    key = base_key
    counter = 1
    existing_keys = {it["key"] for it in DEFAULT_ITEMS_BY_CATEGORY.get(data.category, [])}
    existing_keys.update(it["key"] for it in cat_added)

    while key in existing_keys:
        key = f"{base_key}_{counter}"
        counter += 1

    new_item = {
        "key": key,
        "name": clean_name,
        "price": float(data.price),
        "price_2p": float(data.price_2p or data.price),
        "unit": data.unit or "₽/шт",
        "desc": (data.desc or "").strip(),
        "is_custom": True,
        "door_types": data.door_types or [],
        "leaf_types": data.leaf_types or [],
    }

    # Если позиция ранее была в deleted, убираем её оттуда
    if key in del_set:
        ovr["deleted"][data.category].remove(key)

    cat_added.append(new_item)

    # Обновляем цены и фильтрацию типов дверей / польности
    ovr.setdefault(data.category, {})[key] = float(data.price)
    if data.door_types is not None:
        ovr.setdefault("item_door_types", {})[f"{data.category}:{key}"] = data.door_types
    if data.leaf_types is not None:
        ovr.setdefault("item_leaf_types", {})[f"{data.category}:{key}"] = data.leaf_types

    # Сохраняем в SQLite
    user_id = user["id"] if user else 1
    db_key = key
    if data.category == "extra_solutions":
        db_key = f"extra::{key}"
    elif data.category == "locks":
        db_key = f"cylinder::{key}" if key.startswith("kl_") else f"lock::{key}"
    elif data.category == "handles":
        db_key = f"handle::{key}"
    elif data.category == "closers":
        db_key = f"closer::{key}"

    try:
        db.update_base_price(db_key, float(data.price), user_id)
        db.set_label_override(data.category, key, clean_name, user_id=user_id, company_code='fire_doors')
    except Exception:
        pass

    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    return {"ok": True, "category": data.category, "item": new_item}


@router.put("/item")
def edit_door_item(data: EditDoorItemIn, user: dict = Depends(get_optional_user)):
    """
    Редактирует отдельную позицию: обновляет название, цену, единицу измерения, описание и типы дверей.
    """
    check_price_edit_permission(user)
    ovr = load_door_price_overrides()
    user_id = user["id"] if user else 1

    clean_name = data.name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Название позиции не может быть пустым")

    # Обновляем название
    names_map = ovr.setdefault("names", {})
    names_map.setdefault(data.category, {})[data.key] = clean_name

    # Обновляем цену
    ovr.setdefault(data.category, {})[data.key] = float(data.price)

    # Обновляем типы дверей, если переданы
    if data.door_types is not None:
        ovr.setdefault("item_door_types", {})[f"{data.category}:{data.key}"] = data.door_types

    # Обновляем польность, если передана
    if data.leaf_types is not None:
        ovr.setdefault("item_leaf_types", {})[f"{data.category}:{data.key}"] = data.leaf_types

    # Если позиция была добавлена как custom в added, обновляем и её
    added_list = ovr.get("added", {}).get(data.category, [])
    for it in added_list:
        if it["key"] == data.key:
            it["name"] = clean_name
            it["price"] = float(data.price)
            if data.price_2p is not None:
                it["price_2p"] = float(data.price_2p)
            if data.unit:
                it["unit"] = data.unit
            if data.desc is not None:
                it["desc"] = data.desc
            if data.door_types is not None:
                it["door_types"] = data.door_types
            if data.leaf_types is not None:
                it["leaf_types"] = data.leaf_types
            break

    # Сохраняем в SQLite
    db_key = data.key
    if data.category == "extra_solutions":
        db_key = f"extra::{data.key}"
    elif data.category == "locks":
        db_key = f"cylinder::{data.key}" if data.key.startswith("kl_") or data.key in calc.CYLINDERS else f"lock::{data.key}"
    elif data.category == "handles":
        db_key = f"handle::{data.key}"
    elif data.category == "closers":
        db_key = f"closer::{data.key}"

    try:
        db.update_base_price(db_key, float(data.price), user_id)
        db.set_label_override(data.category, data.key, clean_name, user_id=user_id, company_code='fire_doors')
    except Exception:
        pass

    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    return {"ok": True, "key": data.key, "name": clean_name, "price": data.price}


@router.post("/item-door-types")
def update_item_door_types(data: UpdateDoorTypesIn, user: dict = Depends(get_optional_user)):
    """
    Быстрое обновление типов дверей, к которым применим данный пункт прайса.
    """
    check_price_edit_permission(user)
    ovr = load_door_price_overrides()
    dt_map = ovr.setdefault("item_door_types", {})
    dt_map[f"{data.category}:{data.key}"] = data.door_types

    # Обновляем и в added_list если позиция пользовательская
    added_list = ovr.get("added", {}).get(data.category, [])
    for it in added_list:
        if it["key"] == data.key:
            it["door_types"] = data.door_types
            break

    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    return {"ok": True, "category": data.category, "key": data.key, "door_types": data.door_types}


@router.post("/item-leaf-types")
def update_item_leaf_types(data: UpdateLeafTypesIn, user: dict = Depends(get_optional_user)):
    """
    Быстрое обновление применимости пункта прайса по польности (1-польные / 2-польные).
    """
    check_price_edit_permission(user)
    ovr = load_door_price_overrides()
    lt_map = ovr.setdefault("item_leaf_types", {})
    lt_map[f"{data.category}:{data.key}"] = data.leaf_types

    # Обновляем и в added_list если позиция пользовательская
    added_list = ovr.get("added", {}).get(data.category, [])
    for it in added_list:
        if it["key"] == data.key:
            it["leaf_types"] = data.leaf_types
            break

    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    return {"ok": True, "category": data.category, "key": data.key, "leaf_types": data.leaf_types}


@router.delete("/item/{category}/{key}")
def delete_door_item(category: str, key: str, user: dict = Depends(get_optional_user)):
    """
    Удаляет позицию из раздела. Если это добавленная пользователем позиция — удаляет из added.
    Если базовая позиция — вносит в deleted, скрывая из каталога и калькулятора.
    """
    check_price_edit_permission(user)
    ovr = load_door_price_overrides()

    # 1. Если позиция в added_map — удаляем её
    added_list = ovr.get("added", {}).get(category, [])
    filtered_added = [it for it in added_list if it["key"] != key]
    was_custom = len(filtered_added) < len(added_list)

    if was_custom:
        ovr.setdefault("added", {})[category] = filtered_added
    else:
        # 2. Если позиция базовая — помещаем в deleted
        del_map = ovr.setdefault("deleted", {})
        cat_del = del_map.setdefault(category, [])
        if key not in cat_del:
            cat_del.append(key)

    # Удаляем из цен и названий переопределений
    if category in ovr and key in ovr[category]:
        del ovr[category][key]
    if "names" in ovr and category in ovr["names"] and key in ovr["names"][category]:
        del ovr["names"][category][key]

    # Сразу удаляем из рантайм-словарей калькулятора
    if category == "locks":
        calc.LOCKS.pop(key, None)
        calc.LOCK_LABELS.pop(key, None)
        calc.CYLINDERS.pop(key, None)
        calc.CYLINDER_LABELS.pop(key, None)
    elif category == "handles":
        calc.HANDLES.pop(key, None)
        calc.HANDLE_LABELS.pop(key, None)
    elif category == "closers":
        calc.CLOSERS.pop(key, None)
        calc.CLOSER_LABELS.pop(key, None)
    elif category == "extra_solutions":
        calc.EXTRA_SOLUTIONS.pop(key, None)
    elif category in ("glazing_pp", "glazing_tech"):
        calc.GLAZING_PP.pop(key, None)
        calc.GLAZING_TECH.pop(key, None)
    elif category == "frames":
        calc.FRAMES.pop(key, None)

    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    return {"ok": True, "category": category, "deleted_key": key}


class MoveItemIn(BaseModel):
    from_category: str
    to_category: str
    key: str


@router.post("/move-item")
def move_door_item(data: MoveItemIn, user: dict = Depends(get_optional_user)):
    """Переносит позицию прайса из одной категории в другую с сохранением цены, названия и применимости."""
    check_price_edit_permission(user)
    valid_cats = {c["id"] for c in CATEGORY_METADATA}
    if data.from_category not in valid_cats or data.to_category not in valid_cats:
        raise HTTPException(status_code=400, detail="Указана неизвестная категория прайса")
    if data.from_category == data.to_category:
        raise HTTPException(status_code=400, detail="Выберите другую категорию для переноса")

    ovr = load_door_price_overrides()
    catalog = get_all_door_prices()
    src_cat = next((c for c in catalog.get("categories", []) if c["id"] == data.from_category), None)
    src_item = next((it for it in (src_cat["items"] if src_cat else []) if it["key"] == data.key), None)
    if not src_item:
        raise HTTPException(status_code=404, detail="Позиция не найдена в исходной категории")

    # 1. Удаляем из исходной категории
    added_src = ovr.get("added", {}).get(data.from_category, [])
    filtered_src = [it for it in added_src if it["key"] != data.key]
    if len(filtered_src) < len(added_src):
        ovr.setdefault("added", {})[data.from_category] = filtered_src
    else:
        del_map = ovr.setdefault("deleted", {})
        cat_del = del_map.setdefault(data.from_category, [])
        if data.key not in cat_del:
            cat_del.append(data.key)

    if data.from_category in ovr and isinstance(ovr[data.from_category], dict):
        ovr[data.from_category].pop(data.key, None)
    if "names" in ovr and data.from_category in ovr["names"]:
        ovr["names"][data.from_category].pop(data.key, None)
    if "item_door_types" in ovr:
        ovr["item_door_types"].pop(f"{data.from_category}:{data.key}", None)
    if "item_leaf_types" in ovr:
        ovr["item_leaf_types"].pop(f"{data.from_category}:{data.key}", None)

    # 2. Добавляем в целевую категорию
    dst_cat = next((c for c in catalog.get("categories", []) if c["id"] == data.to_category), None)
    dst_existing_keys = {it["key"] for it in (dst_cat["items"] if dst_cat else [])}
    dst_base_keys = {it["key"] for it in DEFAULT_ITEMS_BY_CATEGORY.get(data.to_category, [])}
    dst_deleted = ovr.get("deleted", {}).get(data.to_category, [])

    new_key = data.key
    if new_key in dst_base_keys and new_key in dst_deleted:
        # Восстанавливаем базовую позицию в целевой категории с актуальными данными
        dst_deleted.remove(new_key)
        ovr.setdefault(data.to_category, {})[new_key] = float(src_item.get("price") or 0)
        ovr.setdefault("names", {}).setdefault(data.to_category, {})[new_key] = src_item.get("name", new_key)
    else:
        if new_key in dst_existing_keys:
            idx = 2
            while f"{data.key}_{idx}" in dst_existing_keys:
                idx += 1
            new_key = f"{data.key}_{idx}"
        new_entry = {
            "key": new_key,
            "name": src_item.get("name", new_key),
            "price": float(src_item.get("price") or 0),
            "unit": src_item.get("unit") or "₽/шт",
            "desc": src_item.get("desc") or "",
        }
        if src_item.get("price_2p") is not None:
            new_entry["price_2p"] = float(src_item["price_2p"])
        if src_item.get("door_types"):
            new_entry["door_types"] = list(src_item["door_types"])
        if src_item.get("leaf_types"):
            new_entry["leaf_types"] = list(src_item["leaf_types"])
        ovr.setdefault("added", {}).setdefault(data.to_category, []).append(new_entry)

    if data.to_category in APPLICABLE_CATEGORIES:
        if src_item.get("door_types"):
            ovr.setdefault("item_door_types", {})[f"{data.to_category}:{new_key}"] = list(src_item["door_types"])
        if src_item.get("leaf_types"):
            ovr.setdefault("item_leaf_types", {})[f"{data.to_category}:{new_key}"] = list(src_item["leaf_types"])

    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()

    return {
        "ok": True,
        "from_category": data.from_category,
        "to_category": data.to_category,
        "key": new_key,
    }


@router.post("/item/{category}/{key}/restore")
def restore_door_item(category: str, key: str, user: dict = Depends(get_optional_user)):
    """
    Восстанавливает удаленную базовую позицию раздела.
    """
    check_price_edit_permission(user)
    ovr = load_door_price_overrides()
    del_map = ovr.get("deleted", {})
    if category in del_map and key in del_map[category]:
        del_map[category].remove(key)

        # Восстанавливаем в рантайм-словарях калькулятора из заводских значений
        base_item = next((it for it in DEFAULT_ITEMS_BY_CATEGORY.get(category, []) if it["key"] == key), None)
        if base_item:
            p = float(base_item["price"])
            n = base_item["name"]
            if category == "locks":
                if key.startswith("kl_"):
                    calc.CYLINDERS[key] = p
                    calc.CYLINDER_LABELS[key] = n
                else:
                    calc.LOCKS[key] = p
                    calc.LOCK_LABELS[key] = n
            elif category == "handles":
                calc.HANDLES[key] = p
                calc.HANDLE_LABELS[key] = n
            elif category == "closers":
                calc.CLOSERS[key] = p
                calc.CLOSER_LABELS[key] = n
            elif category == "extra_solutions":
                calc.EXTRA_SOLUTIONS[key] = {
                    "name": n,
                    "price_1p": p,
                    "price_2p": float(base_item.get("price_2p") or p),
                    "unit": base_item.get("unit", "₽/изд"),
                    "desc": base_item.get("desc", ""),
                }
            elif category == "glazing_pp":
                calc.GLAZING_PP[key] = p
            elif category == "glazing_tech":
                calc.GLAZING_TECH[key] = p
            elif category == "frames":
                calc.FRAMES[key] = p

        save_door_price_overrides(ovr)
        apply_overrides_to_calculator()
        return {"ok": True, "restored_key": key}

    raise HTTPException(status_code=404, detail="Позиция не найдена в списке удалённых")


# --- Совместимость со старыми эндпоинтами custom-item ---

@router.post("/custom-item")
def add_custom_door_item(item: AddCustomItemIn, user: dict = Depends(get_optional_user)):
    """Обратная совместимость со старым эндпоинтом добавления опции."""
    return add_door_item(
        AddDoorItemIn(
            category=item.category,
            name=item.name,
            price=item.price,
            key=item.key,
            unit=item.unit,
            desc=item.description,
        ),
        user=user
    )


@router.delete("/custom-item/{key}")
def delete_custom_door_item(key: str):
    """Обратная совместимость со старым эндпоинтом удаления опции."""
    ovr = load_door_price_overrides()
    for cat in CATEGORY_METADATA:
        cat_id = cat["id"]
        # Ищем в added
        added = ovr.get("added", {}).get(cat_id, [])
        if any(it["key"] == key for it in added):
            return delete_door_item(cat_id, key)

    custom_list = ovr.get("custom_items", [])
    filtered = [it for it in custom_list if it["key"] != key]
    ovr["custom_items"] = filtered
    save_door_price_overrides(ovr)
    apply_overrides_to_calculator()
    return {"ok": True, "deleted_key": key}


@router.post("/reset")
def reset_door_prices():
    """Сбрасывает все переопределения цен, названий и добавленных опций к заводским значениям."""
    if os.path.exists(DOOR_PRICES_OVERRIDE_PATH):
        try:
            os.remove(DOOR_PRICES_OVERRIDE_PATH)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Ошибка сброса: {e}")

    import importlib
    importlib.reload(calc)

    return {"ok": True, "message": "Цены и структура сброшены к заводским значениям"}
