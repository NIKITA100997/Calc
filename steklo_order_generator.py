"""
Заказ стеклопакетов (внутренний, НГ-Групп → БДК): конструктор стеклопакета +
«Отчёт по заполнениям» (образец «Примеры ПП/IMG_0431.JPG»).

Конструктор: сначала тип пакета — «Противопожарный» или «Простой». Затем стеклопакет
собирается блоками (стекло — рамка — стекло — …), камеры добавляются кнопкой.
Наборы стёкол и дистанционных рамок зависят от типа (см. константы ниже).
Итог — формула вида «4М1-16-4М1», суммарная толщина, признак «нестандарт».

Документ генерируется с нуля через openpyxl (без шаблона), в БД documents не
логируется (CHECK-constraint на doc_type, ср. materials_report_generator.py).
"""

import io
import json
import math
import os
import re
from datetime import datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
from openpyxl.utils import get_column_letter

OUTPUT_DIR = "steklo_output"

# --- Каталог конструктора ----------------------------------------------------
PACKET_TYPES = ["Противопожарный", "Простой", "Триплекс (отдельно)", "Стекло (отдельно)"]
TRIPLEX_ONLY_TYPE = "Триплекс (отдельно)"
GLASS_ONLY_TYPE = "Стекло (отдельно)"

# Противопожарный: стекло только 4М1/5М1, дистанция только 14/16.
FIRE_GLASSES = ["4М1", "5М1"]
FIRE_SPACERS = ["14", "16"]

# Простой: обычные / с покрытием / триплекс; дистанция алюминиевая 6..18 и ПВХ 10/16.
SIMPLE_GLASS_GROUPS = {
    "Обычные": ["4М1", "5М1", "6мм закалённое"],
    "С покрытием": ["4 comfort gray", "6 comfort gray"],
    "Зеркало": ["Зеркало 4мм"],
    "Триплекс": ["3.1.3", "4.1.4", "4.1.4-зерк"],
}
SIMPLE_GLASSES = [g for lst in SIMPLE_GLASS_GROUPS.values() for g in lst]
SIMPLE_SPACERS_ALU = ["6", "8", "9", "10", "12", "14", "16", "18", "20", "22", "24"]
SIMPLE_SPACERS_PVC = ["10", "16"]

# значение спейсера храним с маркером типа: "16" (алюм / противопож.) либо "16пвх".
SIMPLE_SPACERS = [f"{s} алюм" for s in SIMPLE_SPACERS_ALU] + [f"{s} ПВХ" for s in SIMPLE_SPACERS_PVC]

_GLASS_TOKEN = {
    "4М1": "4М1", "5М1": "5М1",
    "6мм закалённое": "6мм закалённое",
    "4 comfort gray": "4cg", "6 comfort gray": "6cg",
    "Зеркало 4мм": "4зерк",
    "3.1.3": "3.1.3", "4.1.4": "4.1.4", "4.1.4-зерк": "4.1.4-зерк",
}
_GLASS_MM = {
    "4М1": 4, "5М1": 5, "4 comfort gray": 4, "6 comfort gray": 6,
    "6мм закалённое": 6,
    "Зеркало 4мм": 4,
    "3.1.3": 7, "4.1.4": 9, "4.1.4-зерк": 9,
}
# нестандартные заполнения (в колонку «Нестанд.» → X)
_NONSTD_GLASSES = {"4 comfort gray", "6 comfort gray", "Зеркало 4мм",
                   "3.1.3", "4.1.4", "4.1.4-зерк", "6мм закалённое"}
# Готовый лист поставляется уже закалённым, поэтому для него нельзя выбирать
# отдельную услугу закалки и начислять её повторно.
PRETEMPERED_GLASSES = {"6мм закалённое"}


def glass_options(packet_type):
    if packet_type == "Противопожарный":
        return get_fire_glasses()
    groups = get_simple_glass_groups()
    simple_all = get_simple_glasses()
    if packet_type == TRIPLEX_ONLY_TYPE:
        return list(groups.get("Триплекс", []))   # только 3.1.3 / 4.1.4 + пользовательский триплекс
    if packet_type == GLASS_ONLY_TYPE:
        # Листовые стёкла в нарезку (без триплекса)
        tri = set(groups.get("Триплекс", []))
        return [g for g in simple_all if g not in tri]
    return simple_all


def spacer_options(packet_type):
    if packet_type == "Противопожарный":
        return get_fire_spacers()
    if packet_type in (TRIPLEX_ONLY_TYPE, GLASS_ONLY_TYPE):
        return []                                       # рамки нет — это не стеклопакет
    return get_simple_spacers()


# Два вида закалки — решение пользователя 2026-09-14 (разные поставщики/цены:
# обычная закалка и «энергозакалка» — закалка стекла с энергосберегающим
# покрытием, ощутимо дороже). '' — не закалено. Раньше tempers[i] было просто
# bool — старые сохранённые заказы/JSON-бэкапы/отчёты хранят True/False;
# temper_kind() нормализует ОБА формата, так что старые данные продолжают
# читаться (True трактуется как обычная закалка — единственный вид, который
# тогда существовал).
TEMPER_KINDS = ["", "regular", "energy"]
TEMPER_LABELS = {"": "Нет", "regular": "Закалка (обычная)", "energy": "Энергозакалка"}
_TEMPER_SUFFIX = {"regular": "зак", "energy": "энергозак"}

# Известные цены поставщиков закалки, ₽/м² (данные пользователя 2026-09-14) —
# решение пользователя 2026-09-17: «подставь варианты цен, они известны,
# просто выбираем из списка, и отдельный вариант — указать вручную». Список
# отсортирован по возрастанию цены (без явного предпочтения по поставщику —
# нейтральный порядок); используется UI-конструктором (app.py) для
# выпадающего списка вместо/вместе со свободным вводом. Цены МЕНЯЮТСЯ — если
# известные варианты устарели, их правят прямо здесь.
TEMPER_PRICE_OPTIONS = {
    "regular": [
        ("Тамбов, самовывоз", 1116.0),
        ("Деловые, самовывоз", 1250.0),
        ("Тамбов, с доставкой", 1425.0),   # обновлено 2026-09-18 (было 1366.0)
    ],
    "energy": [
        ("Деловые, самовывоз", 1825.0),
        ("Тамбов, самовывоз", 1954.0),
        ("Тамбов, с доставкой", 2505.0),   # обновлено 2026-09-18 (было 2204.0)
    ],
}
TEMPER_PRICE_MANUAL_LABEL = "✏️ Указать вручную"


def temper_kind(t):
    """Нормализует tempers[i] (новый формат — '' | 'regular' | 'energy', старый —
    bool True/False до 2026-09-14) к одному из TEMPER_KINDS."""
    if t is True:
        return "regular"
    return t if t in TEMPER_KINDS else ""


def _glass_token(g, temper="", facet=False):
    t = get_glass_token_map().get(g, g)
    kind = temper_kind(temper)
    has_facet = bool(facet and is_facet_eligible(g))

    suffixes = []
    if kind:
        suffixes.append(_TEMPER_SUFFIX[kind])
    if has_facet:
        suffixes.append("фацет")

    if not suffixes:
        return t

    # триплекс X.Y.Z + закалка -> X.(зак).Y.Z(зак) (метка на обоих внешних стёклах)
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", t)
    if m:
        a, b, c = m.groups()
        # Сборный триплекс (не готовый 3.1.3, купленный уже ламинированным) —
        # физически ДВА отдельных листа, каждый закаливается по отдельности ДО
        # склейки плёнкой (см. _panes_to_cut). Решение пользователя 2026-09-15
        # (реальная практика): энергозакалка триплекса — энергосберегающее
        # покрытие только на ОДНОМ листе, второй лист — просто обычная закалка,
        # а не тоже энерго. Формула теперь так и помечает: разные теги на двух
        # числах. Для обычной закалки триплекса оба листа обычные — тег
        # одинаковый, как и раньше (см. cost_breakdown — там для обеих сторон
        # добавлена цена ×2, здесь в формуле разницы не видно, т.к. вид один).
        if kind == "energy" and g in TRIPLEX_GLASSES and g not in READY_TRIPLEX:
            extra = ", фацет" if has_facet else ""
            return f"{a}.({_TEMPER_SUFFIX['energy']}{extra}).{b}.{c}({_TEMPER_SUFFIX['regular']}{extra})"
        tag = ", ".join(suffixes)
        return f"{a}.({tag}).{b}.{c}({tag})"
    tag = ", ".join(suffixes)
    return f"{t}({tag})"


def _spacer_token(s):
    s = (s or "").strip()
    if s.endswith(" ПВХ"):
        return s[:-4].strip() + "пвх"
    if s.endswith(" алюм"):
        return s[:-5].strip()
    return s


def _spacer_mm(s):
    m = re.match(r"\d+", (s or "").strip())
    return int(m.group()) if m else 0


def _normalize_edges(packet_type, glasses, edges=None):
    """Кромка обязательна для ППЖ; для остальных типов выбирается по каждому стеклу."""
    n = len(glasses or [])
    if packet_type == "Противопожарный":
        return [True] * n
    if edges is None:
        return [False] * n
    return [bool(e) for e in (list(edges) + [False] * n)[:n]]


def build_filling(packet_type, glasses, spacers, tempers=None, facets=None, gel_type=None, edges=None):
    """glasses — список марок (>=2); spacers — список рамок (len = len(glasses)-1);
    tempers — список '' | 'regular' | 'energy' на каждое стекло (в формуле
    «(зак)»/«(энергозак)»; для триплекса метка ставится на обоих внешних
    стёклах); также принимает старый формат bool (True = 'regular').
    facets — список bool (True = фацет на стекло).
    edges — список bool (True = кромка на стекло; для ППЖ всегда True).
    gel_type — марка противопожарного геля ('refra01' | 'dvr' | custom) для ППЖ.
    Возвращает {'formula', 'thickness_mm', 'nonstd'(bool), 'packet_type', 'facets', 'edges', 'gel_type'}."""
    pretempered = get_pretempered_glasses()
    glass_mm = get_glass_mm_map()
    nonstd_set = get_nonstd_glasses()
    tempers = [temper_kind(t) for t in (list(tempers or []) + [""] * len(glasses))[:len(glasses)]]
    tempers = ["" if g in pretempered else t for g, t in zip(glasses, tempers)]
    facets = [(bool(f) and is_facet_eligible(g)) for f, g in zip(
        (list(facets or []) + [False] * len(glasses))[:len(glasses)],
        glasses
    )]
    edges_norm = _normalize_edges(packet_type, glasses, edges)
    edges_norm = _normalize_edges(packet_type, glasses, edges)
    parts = []
    for i, g in enumerate(glasses):
        parts.append(_glass_token(g, tempers[i], facets[i]))
        if i < len(spacers):
            parts.append(_spacer_token(spacers[i]))
    formula = "-".join(parts)

    thickness = sum(glass_mm.get(g, 4) for g in glasses) + sum(_spacer_mm(s) for s in spacers)
    nonstd = (packet_type == "Противопожарный"
              or any(g in nonstd_set for g in glasses)
              or any(tempers)
              or any(facets))
    return {"formula": formula, "thickness_mm": thickness,
            "nonstd": bool(nonstd), "packet_type": packet_type,
            "glasses": list(glasses), "spacers": list(spacers),
            "tempers": tempers, "facets": facets, "edges": edges_norm,
            "gel_type": normalize_fire_gel(gel_type) if packet_type == "Противопожарный" else None}


# --- Себестоимость: покомпонентный расчёт по фактическому размеру -----------
# Цены и нормы — из данных пользователя (2026-09). Всё считается на ФАКТИЧЕСКИЙ
# размер позиции: стекло/плёнка/гель/пост.расходы — от площади; рамка — от длины
# рамки; скотч триплекса — от периметра стекла; полисульфид/бутил/сито — по
# геометрии паза/рамки; уголок/прокладка — поштучно. Итог — ₽ на 1 изделие
# (+ справочно ₽/м²). Без НДС и наценки.
#
# Периметр стеклопакета  P_pkt  = 2·(Ш+В)                     [мм]
# Периметр рамки         P_frm  = 2·((Ш−10)+(В−10)) = P_pkt−40 [мм]

# Цена стекла, ₽/м² (за один лист). Нет цены → в расчёте помечается.
GLASS_PRICE_M2 = {
    "4М1": 395.0,             # бесцветное 4 мм 3210×2250
    "5М1": 850.0,             # лист «Стекло EIW60» (сырое)
    "6мм закалённое": 3206.0, # готовое закалённое стекло, цена пользователя ₽/м²
    "4 comfort gray": 1220.0, # Термолюкс Комфорт Грей 20, 4 мм
    "6 comfort gray": 1550.0, # Термолюкс Комфорт Грей 20, 6 мм
    "Зеркало 4мм": 780.0,     # добавлено 2026-09-23, цена пользователя
    "3.1.3": 1295.0,          # готовый триплекс Lamicon cristal 6.38 (Gomel)
    "4.1.4": 2 * 395.0,       # собирается: 2× стекло 4 мм (+ плёнка/скотч отдельно)
    "4.1.4-зерк": 395.0 + 780.0,  # собирается: 1× стекло 4 мм + 1× зеркало 4 мм (решение
                                  # пользователя 2026-09-23 — один из двух листов заменён
                                  # на зеркало; см. TRIPLEX_COMPOSITION/_triplex_panes)
}

# Цена дистанционной рамки, ₽/пог.м. Ключ — ширина, мм.
FRAME_PRICE_BY_WIDTH = {10: 40.0}          # ПВХ Warmex PRO 9.5 мм RAL9005
FIRE_FRAME_PRICE = {14: 70.0, 16: 75.0}    # лента гибкая ППЖ Truspacer Gray
# нет цены: алюм/ПВХ ширины кроме 10; ПП-рамки кроме 14/16

# --- материалы триплекса (на каждый триплексный лист, кроме «готового») ------
TRIPLEX_GLASSES = {"3.1.3", "4.1.4", "4.1.4-зерк"}
READY_TRIPLEX = {"3.1.3"}                    # уже ламинирован — плёнку/скотч/печь не добавляем
# Сборный триплекс "4.1.4" — не отдельная марка стекла, а обозначение сборки:
# 2 листа этой базовой марки + плёнка (см. GLASS_PRICE_M2["4.1.4"] = 2× цена
# base-марки). Используется в раскрое/заказе (compute_cutting_list/
# compute_temper_list) — резать/заказывать нужно именно эту марку, "4.1.4" как
# таковой на складе/у поставщика не существует. Решение пользователя
# 2026-09-19.
TRIPLEX_4_1_4_BASE_GLASS = "4М1"
# "4.1.4-зерк" — тот же сборный триплекс, но ОДИН из двух листов заменён на
# зеркало 4мм (решение пользователя 2026-09-23: «при просчёте триплекса
# нужно добавить возможность заменить стекло на зеркало 4мм (одно из двух)»).
# TRIPLEX_COMPOSITION — какие РЕАЛЬНЫЕ 2 марки стекла составляют сборный
# триплекс данной марки (для раскроя/заказа/закалки — там важно знать, что
# именно резать/заказывать, не саму сборочную марку); _triplex_panes(g) —
# точка доступа с фолбэком на «обычный» 4.1.4 (2× базовая марка) для любых
# будущих/незарегистрированных сборных марок. Для стоимости самого стекла
# менять ничего не пришлось — GLASS_PRICE_M2["4.1.4-зерк"] уже даёт верную
# сумму (база + зеркало) через тот же общий механизм цены по марке, которым
# уже считался обычный "4.1.4" (2× база).
TRIPLEX_COMPOSITION = {
    "4.1.4": (TRIPLEX_4_1_4_BASE_GLASS, TRIPLEX_4_1_4_BASE_GLASS),
    "4.1.4-зерк": (TRIPLEX_4_1_4_BASE_GLASS, "Зеркало 4мм"),
}


def _triplex_panes(g):
    """2 реальные марки стекла, из которых физически собран сборный триплекс
    марки g (см. TRIPLEX_COMPOSITION) — фолбэк на 2× базовую марку для
    незарегистрированных сборных марок."""
    return TRIPLEX_COMPOSITION.get(g, (TRIPLEX_4_1_4_BASE_GLASS, TRIPLEX_4_1_4_BASE_GLASS))
# Два вида плёнки триплекса — решение пользователя 2026-09-19: раньше была
# зашита ровно одна (Evolam Light 0.76, прозрачная), добавлена вторая
# (сатин/матовая, 0.38мм, дороже и с более широким рулоном — другая раскладка
# на резке, см. TRIPLEX_FILM_TYPES[..]['roll_mm'] в _triplex_film_run_m).
# Толщина плёнки (0.76 / 0.38мм) нигде в формулах не участвует — как и раньше
# у Evolam, толщина плёнки не учитывается в общей толщине пакета
# (build_filling), только площадь/раскладка на резке.
TRIPLEX_FILM_TYPES = {
    "standard": {"label": "Прозрачная Evolam Light 0.76", "price": 370.0, "roll_mm": 1800},
    "satin": {"label": "Сатин/матовая 0.38мм", "price": 410.0, "roll_mm": 2100},
    # Добавлено 2026-09-23 (данные пользователя): ролик 2100мм × 120м — длина
    # ролика нигде в формулах не участвует (как и у остальных двух видов) —
    # расход считается по факту нужного метража с отходом на резку, не по
    # тому, сколько метров в одном ролике на складе; сама длина здесь для
    # справки на будущее (сколько закупать).
    "clear38": {"label": "Прозрачная 0.38мм", "price": 210.0, "roll_mm": 2100},
}
TRIPLEX_FILM_TYPE_DEFAULT = "standard"
# Группировка плёнок по ВНЕШНЕМУ ВИДУ (для КП, решение пользователя
# 2026-10-06: «на триплексе в кп нужно отмечать тип плёнки — 4.1.4
# матовая/глянцевая») — satin визуально матовая, standard/clear38 визуально
# глянцевые (прозрачные), разница между ними только в толщине/цене, не во
# внешнем виде. Также решение пользователя: «0,76 плёнка [=standard]
# используется в закалке [закалённого триплекса], в обычном [не закалённом]
# триплексе может быть выбран как доп. опция» — т.е. ЗАКАЛЁННЫЙ сборный
# триплекс всегда клеится глянцевой 0.76мм плёнкой (выбор недоступен,
# принудительно TRIPLEX_FILM_TYPE_DEFAULT='standard'), а НЕзакалённый —
# свободный выбор любой из трёх плёнок. См. is_assembled_triplex/app.py
# (конструктор скрывает селектор плёнки и показывает это пояснение, когда
# на триплексном стекле выбрана закалка) и build_kp_items (подпись в КП).
TRIPLEX_FILM_LOOK = {"satin": "матовая", "standard": "глянцевая", "clear38": "глянцевая"}
TRIPLEX_FILM_PRICE = 370.0                   # ₽/м²  Evolam Light 0.76 (в рулоне 1800 мм) — legacy-алиас
TRIPLEX_FILM_ROLL_MM = 1800                  # ширина рулона плёнки → расход в пог.м, отход в счёт — legacy-алиас
TRIPLEX_FILM_CUT_MM = 20                     # припуск на резку — вдоль рулона, к длине каждой полосы
TRIPLEX_TAPE_PRICE = round(300.0 / 66.0, 4)  # ₽/пог.м  скотч 60 мкр (рулон 66 м / 300 ₽); расход = периметр стекла

ELEKTRO_TARIFF = 10.0                        # ₽/кВт·ч (общий тариф)

# --- печь запекания триплекса (партионный расчёт ФОТ + электро) -------------
TRIPLEX_TABLE_MM = (2200, 3700)              # один стол печи
TRIPLEX_TABLES = 2                           # столов в одной закладке
TRIPLEX_ZAKLADKI_PER_SHIFT = 3              # закладок за смену
TRIPLEX_ZP_SHIFT = 8000.0                   # ₽/смену
TRIPLEX_KWT_PER_ZAKLADKA = 45.0             # кВт·ч на одну закладку

# --- раскрой стекла (партионный: по числу израсходованных листов) ----------
GLASS_SHEET_MM = (3210, 2250)               # лист стекла
CUT_ZP_DAY = 4000.0                         # ₽/день
CUT_SHEETS_PER_DAY = 80                     # листов/день
CUT_KWT_H = 12.0                            # кВт станка раскроя
CUT_WORK_H = 8.0                            # рабочих часов

# --- кромкооблицовка (линейно по периметру каждого стекла) ----------------
EDGE_M_PER_MIN = 3.0                        # м/мин
EDGE_ZP_SHIFT = 4000.0                      # ₽/смену
EDGE_KWT_H = 25.0                           # кВт станка кромки
EDGE_WORK_H = 8.0                           # рабочих часов

# --- фацет стекла (линейно по периметру выбранных стёкол: 6 comfort gray, 5М1) ---
FACET_PROD_DAY_M = 80.0                     # пог.м в день
FACET_ZP_DAY = 8000.0                       # ₽/день (1000 ₽/час при 8 ч)
FACET_WORK_H = 8.0                          # рабочих часов
FACET_KWT_H = 15.0                          # кВт станка фацета в час
FACET_ELIGIBLE_GLASSES = {"5М1", "6 comfort gray"}


def is_facet_eligible(g: str) -> bool:
    """Проверяет, разрешён ли фацет для данной марки стекла.
    Разрешён для 6 comfort gray / 5М1 и пользовательских стёкол с флагом facet_eligible.
    """
    if not g:
        return False
    if g in get_facet_eligible_glasses():
        return True
    s = str(g).strip().lower().replace("grey", "gray")
    if s in ("5m1", "5м1"):
        return True
    return s in ("6 comfort gray", "6cg")

# --- ФОТ участка сборки: з/п ÷ производительность → ₽/м² --------------------
SIMPLE_ZP_SHIFT = 8000.0     # ₽/смену (простой стеклопакет)
SIMPLE_PROD_1CAM_M2 = 60.0   # м²/смену для 1-камерного; каждая доп. камера — вдвое меньше
FIRE_ZP_DAY = 8000.0        # ₽/день (ППЖ)
FIRE_PROD_DAY_M2 = 15.0     # м²/день (ППЖ)
GEL_FACTOR = 1.25           # гель ППЖ: кг = площадь_м² · дистанция_мм · 1.25

FIRE_GELS = {
    "refra01": {
        "id": "refra01",
        "label": "Гель Рефра-01",
        "full_name": "Гель Рефра-01 (фотоотверждаемая композиция), кг",
        "price": 195.0,
        "factor": GEL_FACTOR,
    },
    "dvr": {
        "id": "dvr",
        "label": "Гель ДВР",
        "full_name": "Гель ДВР, кг",
        "price": 158.0,
        "factor": GEL_FACTOR,
    },
}
FIRE_GEL_DEFAULT = "refra01"


def normalize_fire_gel(val):
    """Нормализует марку противопожарного геля к ключу get_fire_gels()."""
    if not val:
        return FIRE_GEL_DEFAULT
    all_gels = get_fire_gels()
    raw = str(val).strip()
    if raw in all_gels:
        return raw
    s = raw.lower()
    for code, meta in all_gels.items():
        if s == code.lower() or s == (meta.get("label") or "").lower():
            return code
    if "двр" in s or "dvr" in s:
        return "dvr"
    return FIRE_GEL_DEFAULT


def _panes_to_cut(g):
    """Сколько листов стекла режется на одну позицию формулы: готовый триплекс
    (3.1.3) — 1 (уже ламинирован поставщиком, но раскраивается из стандартного
    листа до нужного размера так же, как обычное стекло; добавлено 2026-09-14 —
    раньше раскрой для него не считался вообще), сборный триплекс (4.1.4) —
    2 стекла (кроятся ДО ламинации), остальное — 1."""
    if g in TRIPLEX_GLASSES and g not in READY_TRIPLEX:
        return 2
    return 1


def _glass_per_sheet(w_mm, h_mm):
    """Сколько заготовок w×h выкраивается из листа стекла GLASS_SHEET_MM."""
    sw, sh = GLASS_SHEET_MM

    def _n(a, b):
        if a <= 0 or b <= 0 or a > sw or b > sh:
            return 0
        return int(sw // a) * int(sh // b)

    return max(_n(w_mm, h_mm), _n(h_mm, w_mm))

# --- уголок под рамку: цена зависит от ширины дистанции, 4 шт на 1 рамку -----
CORNER_PRICE_BY_WIDTH = {
    6: 0.4,
    8: 0.5,
    9: 0.55,
    10: 0.55,
    12: 0.65,
    14: 0.75,
    16: 0.8,
    18: 0.95,
    20: 1.0,
    22: 1.05,
    24: 1.15,
}
CORNER_PER_SPACER = 4

# --- сито молекулярное МУЛТИМОЛ: расход зависит от ширины дистанции ----------
# г сита на 1 см периметра РАМКИ = (масса секции с ситом − масса рамки) / длина.
# Данные пользователя (лист «Сито») — реально взвешенные ширины:
SIEVE_G_PER_CM = {
    6:  (14 - 6) / 40.0,      # ≈0.200
    10: (27 - 13) / 43.0,     # ≈0.326
    12: (220 - 58) / 311.0,   # ≈0.521
    16: (56 - 19) / 57.5,     # ≈0.643
    22: (39 - 19) / 26.0,     # ≈0.769
}
# Недостающие ширины (8/9/14/18/20/24 мм — используются в SIMPLE_SPACERS_ALU,
# но не были взвешены) — добавлены 2026-09-23 по запросу пользователя «выяви
# закономерность и добавь цены на недостающие дистанции». Закономерность:
# расход растёт с шириной дистанции (внутренний канал алюминиевого профиля
# шире → больше сита), но ОДНА прямая через все 5 известных точек ложится с
# погрешностью до ~15% (линейная регрессия проверена отдельно — особенно
# сильно промахивается у 12мм, похоже на разброс одного конкретного замера:
# там секция 311мм против 26-57.5мм у остальных). Поэтому вместо общей
# регрессии — КУСОЧНО-ЛИНЕЙНАЯ интерполяция МЕЖДУ соседними реально
# взвешенными точками (точнее локально, дальние точки друг на друга не
# влияют); 24мм — за пределами диапазона замеров (выше 22), линейная
# экстраполяция по наклону последнего отрезка 16→22. Это ОЦЕНКА, не замер —
# если для конкретной ширины точность критична, лучше взвесить реальную
# секцию и поправить число (либо здесь, либо в самом справочнике цен —
# ключ cons::sieve_g_per_cm::{ширина}, там оно и так редактируемое).
SIEVE_G_PER_CM.update({
    8:  round(SIEVE_G_PER_CM[6] + (8 - 6) / (10 - 6)
              * (SIEVE_G_PER_CM[10] - SIEVE_G_PER_CM[6]), 4),
    9:  round(SIEVE_G_PER_CM[6] + (9 - 6) / (10 - 6)
              * (SIEVE_G_PER_CM[10] - SIEVE_G_PER_CM[6]), 4),
    14: round(SIEVE_G_PER_CM[12] + (14 - 12) / (16 - 12)
              * (SIEVE_G_PER_CM[16] - SIEVE_G_PER_CM[12]), 4),
    18: round(SIEVE_G_PER_CM[16] + (18 - 16) / (22 - 16)
              * (SIEVE_G_PER_CM[22] - SIEVE_G_PER_CM[16]), 4),
    20: round(SIEVE_G_PER_CM[16] + (20 - 16) / (22 - 16)
              * (SIEVE_G_PER_CM[22] - SIEVE_G_PER_CM[16]), 4),
    24: round(SIEVE_G_PER_CM[22] + (24 - 22)
              * (SIEVE_G_PER_CM[22] - SIEVE_G_PER_CM[16]) / (22 - 16), 4),
})
SIEVE_PRICE = 90.0                           # ₽/кг

# --- бутиловый герметик RT-135: масса по периметру рамки --------------------
# 26 г на рамку 450×1540 (периметр 3980 мм) → г на 1 мм периметра рамки:
BUTYL_G_PER_MM = round(26.0 / (2 * ((460 - 10) + (1550 - 10))), 6)   # 26/3980 ≈ 0.006533
BUTYL_PRICE = 945.0                          # ₽/кг

# --- полисульфидный герметик Katplast 400: объём в паз, на каждую камеру -----
# л = P_pkt_мм · (дистанция_мм + 0.5) · 5 / 1e6
POLYSULFIDE_PRICE = 632.0                    # ₽/л
POLYSULFIDE_BEAD_MM = 5.0

# расходники простого стеклопакета (basis обрабатывается в cost_breakdown):
#   corner       — CORNER_PER_SPACER × число рамок, цена по CORNER_PRICE_BY_WIDTH
#   polysulfide  — по формуле паза, на каждую рамку
#   butyl        — P_frm × BUTYL_G_PER_MM, на каждую рамку
#   sieve        — P_frm(см) × SIEVE_G_PER_CM[ширина], на каждую рамку
#   unit         — rate штук на изделие
# расходники ТОЛЬКО простого стеклопакета (basis обрабатывается в cost_breakdown)
_SIMPLE_CONSUMABLES = [
    ("Уголок под рамку, шт", CORNER_PER_SPACER, "шт", None, "corner"),
    ("Герметик полисульфидный Katplast 400 (А+B), л", 0.0, "л", POLYSULFIDE_PRICE, "polysulfide"),
    ("Герметик бутиловый RT-135 (чёрный), кг", 0.0, "кг", BUTYL_PRICE, "butyl"),
    ("Сито молекулярное МУЛТИМОЛ (1.0-2.0 мм), кг", 0.0, "кг", SIEVE_PRICE, "sieve"),
    ("Прокладка пенопробковая Регал 18×18×3+1 (ЕВА), шт", 6, "шт", 0.35, "unit"),
]

COST_MODELS = {
    "Противопожарный": dict(
        aux_rate=0.02,
        consumables=[
            # basis "gel_refra" / "gel_dvr": кг = площадь · дистанция_мм · GEL_FACTOR
            ("Гель Рефра-01 (фотоотверждаемая композиция), кг", GEL_FACTOR, "кг", 195.0, "gel_refra"),
            ("Гель ДВР, кг", GEL_FACTOR, "кг", 158.0, "gel_dvr"),
        ],
    ),
    "Однокамерный": dict(aux_rate=0.05, consumables=_SIMPLE_CONSUMABLES),
    "Двухкамерный": dict(aux_rate=0.05, consumables=_SIMPLE_CONSUMABLES),
    # Триплекс отдельно (не стеклопакет): только стекло + плёнка/скотч + закалка +
    # кромка + раскрой + печь. Нет рамки/герметиков/сита/ФОТ сборки стеклопакета.
    "Триплекс": dict(aux_rate=0.05, consumables=[]),
    # Стекло отдельно (не стеклопакет, не триплекс): только стекло + закалка (если выбрана) +
    # кромка + раскрой. Нет рамки/герметиков/сита/ФОТ сборки стеклопакета/печи триплекса.
    "Стекло": dict(aux_rate=0.05, consumables=[]),
}


def _ceil_rub(x):
    """Округление статьи затрат до рубля в БОЛЬШУЮ сторону (копейки → вверх)."""
    if x is None:
        return None
    return int(math.ceil(round(float(x), 2) - 1e-9))


def _triplex_film_run_m(n_sheets, w_mm, h_mm, roll_mm=TRIPLEX_FILM_ROLL_MM,
                        cut_mm=TRIPLEX_FILM_CUT_MM):
    """Пог. метры плёнки шириной roll_mm на n одинаковых листов w×h. Лист кладём
    поперёк рулона той стороной, что даёт меньший расход длины; припуск cut_mm на
    резку — только вдоль рулона (к длине каждой полосы). Отход по ширине в счёт.
    Возвращает (пог.м, м²_с_отходом)."""
    best = None
    for across, along in ((w_mm, h_mm), (h_mm, w_mm)):
        if across <= 0 or across > roll_mm:
            continue
        n_across = int(roll_mm // across)
        if n_across < 1:
            continue
        # припуск на резку — только вдоль рулона (к длине каждой полосы)
        run_mm = math.ceil(n_sheets / n_across) * (along + cut_mm)
        best = run_mm if best is None else min(best, run_mm)
    if best is None:                       # лист шире рулона в обеих ориентациях
        best = n_sheets * min(w_mm, h_mm)
    run_m = best / 1000.0
    return run_m, run_m * (roll_mm / 1000.0)


def _triplex_pech_capacity(w_mm, h_mm):
    """Сколько листов w×h влезает в одну закладку печи (все столы)."""
    tw, th = TRIPLEX_TABLE_MM

    def _n(a, b):
        if a <= 0 or b <= 0 or a > tw or b > th:
            return 0
        return int(tw // a) * int(th // b)

    return max(_n(w_mm, h_mm), _n(h_mm, w_mm)) * TRIPLEX_TABLES

# --- Пользовательские цены (правятся в приложении, живьём, без перезапуска) ---
# JSON {ключ: число}; ключ — из cost_price_catalog(): "glass::4М1",
# "frame::Алюминиевая 8", "cons::Однокамерный::Сито молекулярное, кг",
# "norm::Двухкамерный::fot" и т.п. Пусто/нет ключа → берётся значение из кода.
PRICE_OVERRIDE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "steklo_price_overrides.json")
_ovr_cache = {"mtime": None, "data": {}}


def load_price_overrides():
    """Читает JSON пользовательских цен; перечитывает только при изменении файла."""
    try:
        mtime = os.stat(PRICE_OVERRIDE_PATH).st_mtime
    except OSError:
        _ovr_cache["mtime"], _ovr_cache["data"] = None, {}
        return {}
    if _ovr_cache["mtime"] != mtime:
        try:
            with open(PRICE_OVERRIDE_PATH, encoding="utf-8") as f:
                loaded = json.load(f)
            _ovr_cache["data"] = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            _ovr_cache["data"] = {}
        _ovr_cache["mtime"] = mtime
    return _ovr_cache["data"]


def save_price_overrides(mapping):
    """mapping: {ключ: число|""}. Пустые/нечисловые значения выбрасываются."""
    clean = {}
    for k, v in (mapping or {}).items():
        try:
            if v is None or v == "":
                continue
            clean[k] = round(float(v), 4)
        except (TypeError, ValueError):
            continue
    with open(PRICE_OVERRIDE_PATH, "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2, sort_keys=True)
    _ovr_cache["mtime"] = None   # заставить перечитать при следующем обращении
    return PRICE_OVERRIDE_PATH


# --- Пользовательский расширяемый каталог (стёкла, рамки, плёнки, гели) ----
CATALOG_CUSTOM_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "steklo_catalog_custom.json")
_custom_cat_cache = {"mtime": None, "data": None}
_EMPTY_CUSTOM_CATALOG = {"glasses": [], "frames": [], "films": [], "gels": []}


def _empty_custom_catalog():
    return {"glasses": [], "frames": [], "films": [], "gels": []}


def load_custom_catalog():
    """Читает steklo_catalog_custom.json с кешированием по mtime."""
    try:
        mtime = os.stat(CATALOG_CUSTOM_PATH).st_mtime
    except OSError:
        _custom_cat_cache["mtime"], _custom_cat_cache["data"] = None, _empty_custom_catalog()
        return _empty_custom_catalog()
    if _custom_cat_cache["mtime"] != mtime or _custom_cat_cache["data"] is None:
        try:
            with open(CATALOG_CUSTOM_PATH, encoding="utf-8") as f:
                loaded = json.load(f)
            if not isinstance(loaded, dict):
                loaded = _empty_custom_catalog()
        except (OSError, ValueError):
            loaded = _empty_custom_catalog()
        data = _empty_custom_catalog()
        for k in data:
            if isinstance(loaded.get(k), list):
                data[k] = loaded[k]
        _custom_cat_cache["data"] = data
        _custom_cat_cache["mtime"] = mtime
    return _custom_cat_cache["data"]


def save_custom_catalog(data):
    """Сохраняет пользовательский каталог в steklo_catalog_custom.json."""
    clean = _empty_custom_catalog()
    for k in clean:
        if isinstance((data or {}).get(k), list):
            clean[k] = data[k]
    with open(CATALOG_CUSTOM_PATH, "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
    _custom_cat_cache["mtime"] = None
    _custom_cat_cache["data"] = None
    return CATALOG_CUSTOM_PATH


def add_custom_catalog_item(kind, item):
    """Добавляет или обновляет позицию в пользовательском каталоге ('glasses'|'frames'|'films'|'gels')."""
    cat = load_custom_catalog()
    if kind not in cat:
        raise ValueError(f"Неизвестный тип каталога: {kind}")
    if kind == "glasses":
        name = str(item.get("name") or "").strip()
        if not name:
            raise ValueError("Укажите название стекла")
        entry = {
            "id": name,
            "name": name,
            "group": str(item.get("group") or "Обычные").strip() or "Обычные",
            "thickness_mm": int(item.get("thickness_mm") or 4),
            "token": str(item.get("token") or name).strip() or name,
            "price_m2": float(item["price_m2"]) if item.get("price_m2") not in (None, "") else None,
            "nonstd": bool(item.get("nonstd", True)),
            "pretempered": bool(item.get("pretempered", False)),
            "facet_eligible": bool(item.get("facet_eligible", False)),
            "in_fire": bool(item.get("in_fire", False)),
            "in_simple": bool(item.get("in_simple", True)),
        }
        cat["glasses"] = [x for x in cat["glasses"] if x.get("name") != name] + [entry]
    elif kind == "frames":
        material = str(item.get("material") or "алюм").strip()
        if material not in ("алюм", "ПВХ", "спец."):
            raise ValueError("Материал рамки должен быть: алюм, ПВХ или спец.")
        width_mm = int(item.get("width_mm") or 0)
        if width_mm <= 0:
            raise ValueError("Ширина рамки должна быть больше 0")
        fid = f"{material}::{width_mm}"
        entry = {
            "id": fid,
            "material": material,
            "width_mm": width_mm,
            "price_m": float(item["price_m"]) if item.get("price_m") not in (None, "") else None,
        }
        cat["frames"] = [x for x in cat["frames"] if x.get("id") != fid] + [entry]
    elif kind == "films":
        code = str(item.get("code") or "").strip()
        label = str(item.get("label") or "").strip()
        if not code:
            code = re.sub(r"[^a-zA-Z0-9_]+", "_", label).strip("_").lower() or f"film_{len(cat['films'])+1}"
        if not label:
            raise ValueError("Укажите название плёнки")
        entry = {
            "id": code,
            "code": code,
            "label": label,
            "price": float(item.get("price") or 0),
            "roll_mm": int(item.get("roll_mm") or 1800),
            "look": "матовая" if item.get("look") == "матовая" else "глянцевая",
        }
        cat["films"] = [x for x in cat["films"] if x.get("code") != code] + [entry]
    elif kind == "gels":
        code = str(item.get("code") or "").strip()
        label = str(item.get("label") or "").strip()
        if not code:
            code = re.sub(r"[^a-zA-Z0-9_]+", "_", label).strip("_").lower() or f"gel_{len(cat['gels'])+1}"
        if not label:
            raise ValueError("Укажите название геля")
        entry = {
            "id": code,
            "code": code,
            "label": label,
            "full_name": str(item.get("full_name") or f"{label}, кг").strip(),
            "price": float(item.get("price") or 0),
            "factor": float(item.get("factor") or GEL_FACTOR),
        }
        cat["gels"] = [x for x in cat["gels"] if x.get("code") != code] + [entry]
    save_custom_catalog(cat)
    return entry


def delete_custom_catalog_item(kind, item_id):
    """Удаляет позицию из пользовательского каталога."""
    cat = load_custom_catalog()
    if kind not in cat:
        raise ValueError(f"Неизвестный тип каталога: {kind}")
    before = len(cat[kind])
    cat[kind] = [x for x in cat[kind] if x.get("id") != item_id and x.get("name") != item_id and x.get("code") != item_id]
    save_custom_catalog(cat)
    return len(cat[kind]) < before


def get_simple_glass_groups():
    groups = {k: list(v) for k, v in SIMPLE_GLASS_GROUPS.items()}
    for g in load_custom_catalog()["glasses"]:
        if not g.get("in_simple", True):
            continue
        grp = g.get("group") or "Обычные"
        lst = groups.setdefault(grp, [])
        if g["name"] not in lst:
            lst.append(g["name"])
    return groups


def get_simple_glasses():
    return [x for lst in get_simple_glass_groups().values() for x in lst]


def get_fire_glasses():
    res = list(FIRE_GLASSES)
    for g in load_custom_catalog()["glasses"]:
        if g.get("in_fire") and g["name"] not in res:
            res.append(g["name"])
    return res


def get_fire_spacers():
    res = list(FIRE_SPACERS)
    for f in load_custom_catalog()["frames"]:
        if f.get("material") == "спец.":
            ws = str(f["width_mm"])
            if ws not in res:
                res.append(ws)
    return sorted(res, key=lambda x: int(x))


def get_simple_spacers_alu():
    res = list(SIMPLE_SPACERS_ALU)
    for f in load_custom_catalog()["frames"]:
        if f.get("material") == "алюм":
            ws = str(f["width_mm"])
            if ws not in res:
                res.append(ws)
    return sorted(res, key=lambda x: int(x))


def get_simple_spacers_pvc():
    res = list(SIMPLE_SPACERS_PVC)
    for f in load_custom_catalog()["frames"]:
        if f.get("material") == "ПВХ":
            ws = str(f["width_mm"])
            if ws not in res:
                res.append(ws)
    return sorted(res, key=lambda x: int(x))


def get_simple_spacers():
    return [f"{s} алюм" for s in get_simple_spacers_alu()] + [f"{s} ПВХ" for s in get_simple_spacers_pvc()]


def get_glass_price_map():
    res = dict(GLASS_PRICE_M2)
    for g in load_custom_catalog()["glasses"]:
        if g.get("price_m2") is not None:
            res[g["name"]] = float(g["price_m2"])
    return res


def get_glass_mm_map():
    res = dict(_GLASS_MM)
    for g in load_custom_catalog()["glasses"]:
        if g.get("thickness_mm"):
            res[g["name"]] = int(g["thickness_mm"])
    return res


def get_glass_token_map():
    res = dict(_GLASS_TOKEN)
    for g in load_custom_catalog()["glasses"]:
        res[g["name"]] = g.get("token") or g["name"]
    return res


def get_nonstd_glasses():
    res = set(_NONSTD_GLASSES)
    for g in load_custom_catalog()["glasses"]:
        if g.get("nonstd"):
            res.add(g["name"])
    return res


def get_pretempered_glasses():
    res = set(PRETEMPERED_GLASSES)
    for g in load_custom_catalog()["glasses"]:
        if g.get("pretempered"):
            res.add(g["name"])
    return res


def get_facet_eligible_glasses():
    res = set(FACET_ELIGIBLE_GLASSES)
    for g in load_custom_catalog()["glasses"]:
        if g.get("facet_eligible"):
            res.add(g["name"])
    return res


def get_frame_price_by_width():
    res = dict(FRAME_PRICE_BY_WIDTH)
    for f in load_custom_catalog()["frames"]:
        if f.get("material") in ("алюм", "ПВХ") and f.get("price_m") is not None:
            res[int(f["width_mm"])] = float(f["price_m"])
    return res


def get_fire_frame_price():
    res = dict(FIRE_FRAME_PRICE)
    for f in load_custom_catalog()["frames"]:
        if f.get("material") == "спец." and f.get("price_m") is not None:
            res[int(f["width_mm"])] = float(f["price_m"])
    return res


def get_triplex_film_types():
    res = {k: dict(v) for k, v in TRIPLEX_FILM_TYPES.items()}
    for fl in load_custom_catalog()["films"]:
        code = fl.get("code")
        if code:
            res[code] = {
                "label": fl.get("label") or code,
                "price": float(fl.get("price") or 0),
                "roll_mm": int(fl.get("roll_mm") or 1800),
            }
    return res


def get_triplex_film_look_map():
    res = dict(TRIPLEX_FILM_LOOK)
    for fl in load_custom_catalog()["films"]:
        if fl.get("code"):
            res[fl["code"]] = fl.get("look") or "глянцевая"
    return res


def get_fire_gels():
    res = {k: dict(v) for k, v in FIRE_GELS.items()}
    for gl in load_custom_catalog()["gels"]:
        code = gl.get("code")
        if code:
            res[code] = {
                "id": code,
                "label": gl.get("label") or code,
                "full_name": gl.get("full_name") or f"{gl.get('label') or code}, кг",
                "price": float(gl.get("price") or 0),
                "factor": float(gl.get("factor") or GEL_FACTOR),
            }
    return res


def _ovr(key, default):
    """Значение пользовательской цены по ключу или default (может быть None)."""
    v = load_price_overrides().get(key)
    if v is None or v == "":
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def temper_default_price(kind):
    """Цена закалки по умолчанию из справочника (cons::temper_regular_m2 /
    cons::temper_energy_m2) — используется UI-конструктором (app.py) как
    стартовое значение для РУЧНОГО ввода цены на конкретный лист (см.
    cost_breakdown/temper_prices); None, если в справочнике ничего не задано."""
    kind = temper_kind(kind)
    return _ovr(f"cons::temper_{kind}_m2", None) if kind else None


def is_assembled_triplex(g):
    """Сборный триплекс (4.1.4, собирается из 2 листов + плёнка в этом же
    приложении) — в отличие от готового 3.1.3 (куплен уже ламинированным у
    поставщика). Публичный хелпер — используется и здесь (cost_breakdown), и
    в app.py (конструктор: нужно ли показывать второе поле ручной цены
    закалки на «второй, неявный» лист триплекса)."""
    return g in TRIPLEX_GLASSES and g not in READY_TRIPLEX


_FRAME_LABEL = {"спец.": "Противопожарная", "алюм": "Алюминиевая", "ПВХ": "ПВХ"}


def _frame_key(contour, width_mm):
    return f"frame::{_FRAME_LABEL.get(contour, contour)} {width_mm}"


def _frame_contour(packet_type, spacer):
    if packet_type == "Противопожарный":
        return "спец."
    return "ПВХ" if (spacer or "").strip().endswith("ПВХ") else "алюм"


def _frame_len_m(width_mm, height_mm, n_spacers):
    """Пог.м одной дистанционной рамки для фактического размера (по образцу файла:
    периметр + 100 мм для 1-камерного, + 50 мм для каждой рамки 2-камерного)."""
    add = 100 if n_spacers == 1 else 50
    return (width_mm * 2 + height_mm * 2 + add) / 1000.0


def _cost_model_key(packet_type, spacers, glasses=None):
    if packet_type == TRIPLEX_ONLY_TYPE:
        return "Триплекс" if len(glasses or []) == 1 else None
    if packet_type == GLASS_ONLY_TYPE:
        return "Стекло" if len(glasses or []) == 1 else None
    n = len(spacers or [])
    if packet_type == "Противопожарный":
        return "Противопожарный" if n == 1 else None
    if n == 1:
        return "Однокамерный"
    if n >= 2:
        # Материальные нормы простого стеклопакета применяются к каждой
        # дистанционной рамке отдельно; ФОТ ниже дополнительно учитывает
        # число камер (производительность уменьшается вдвое на каждую).
        # Поэтому нормы двухкамерного пакета служат базой для всех 2+ камер.
        return "Двухкамерный"
    return None


def cost_breakdown(packet_type, glasses, spacers, width_mm=1000, height_mm=1000,
                   tempers=None, temper_prices=None, temper_prices2=None, qty=1,
                   film_types=None, facets=None, gel_type=None, edges=None):
    """Покомпонентная себестоимость для ФАКТИЧЕСКОГО размера.
    tempers — список '' | 'regular' | 'energy' «вид закалки» на каждый лист
    (отдельная статья; также принимает старый bool). temper_prices —
    параллельный список float|None: РУЧНАЯ цена закалки ₽/м² для конкретного
    листа — решение пользователя 2026-09-14: цены поставщиков закалки часто
    меняются, менеджер производства вписывает актуальную цену прямо в
    конструктор на каждый заказ, а не правит общий справочник; None → берётся
    цена по умолчанию из справочника (cons::temper_regular_m2 /
    cons::temper_energy_m2). temper_prices2 — ТА ЖЕ логика, но для «второго,
    неявного» листа сборного триплекса при энергозакалке (обычная закалка
    второго листа — см. решение 2026-09-15 в блоке ниже); раньше у второго
    листа не было способа задать цену вручную вообще, он всегда брал
    справочник (решение пользователя 2026-09-17: «почему цены на закалку не
    подставляются» — потому что справочник пуст, а поля для второго листа не
    было; добавлено).
    facets — параллельный список bool: признак наличия фацета на стекле (доступен
    только для 6 comfort gray / 6 comfort grey и 5М1 / 5м1).
    qty — число изделий в позиции: нужно для партионных статей триплекса
    (плёнка в пог.м с отходом + ФОТ/электро печи по числу закладок).
    film_types — список ключей TRIPLEX_FILM_TYPES ('standard'|'satin'|…), по
    одному на каждый лист сборного триплекса (индексы параллельны glasses);
    None/пусто/неизвестный ключ → TRIPLEX_FILM_TYPE_DEFAULT. Решение
    пользователя 2026-09-18: добавлена вторая плёнка (сатин/матовая, другая
    ширина рулона) — расход плёнки считается ОТДЕЛЬНО по каждому виду
    (нельзя раскраивать разные плёнки одним рулоном), а печь (ФОТ/электро)
    считается ОБЩИМ числом закладок по всем триплекс-листам независимо от
    плёнки — печь не знает/не различает, какая плёнка внутри.
    Возвращает dict: model_key, area_m2, lines [{name, qty, unit, price, sum,
    priced, formula, subst}], aux, fot, batch_extra, zakladki,
    unit_cost / row_cost / cost_m2 (None, если нет какой-то цены) + *_known,
    missing [формулировки]."""
    glasses = list(glasses or [])
    spacers = list(spacers or [])
    pretempered = get_pretempered_glasses()
    all_film_types = get_triplex_film_types()
    tempers = [temper_kind(t) for t in (list(tempers or []) + [""] * len(glasses))[:len(glasses)]]
    tempers = ["" if g in pretempered else t for g, t in zip(glasses, tempers)]
    facets = [(bool(f) and is_facet_eligible(g)) for f, g in zip(
        (list(facets or []) + [False] * len(glasses))[:len(glasses)],
        glasses
    )]
    edges_norm = _normalize_edges(packet_type, glasses, edges)
    temper_prices = (list(temper_prices or []) + [None] * len(glasses))[:len(glasses)]
    temper_prices2 = (list(temper_prices2 or []) + [None] * len(glasses))[:len(glasses)]
    film_types = (list(film_types or []) + [TRIPLEX_FILM_TYPE_DEFAULT] * len(glasses))[:len(glasses)]
    film_types = [ft if ft in all_film_types else TRIPLEX_FILM_TYPE_DEFAULT for ft in film_types]
    width_mm = int(width_mm or 0) or 1000
    height_mm = int(height_mm or 0) or 1000
    qty = max(int(qty or 1), 1)
    area = max((width_mm / 1000.0) * (height_mm / 1000.0), 1e-6)
    out = {"model_key": None, "width_mm": width_mm, "height_mm": height_mm,
           "area_m2": round(area, 3), "qty": qty, "lines": [], "aux": 0.0, "fot": 0.0,
           "batch_extra": 0.0, "zakladki": 0,
           "unit_cost": None, "unit_cost_known": 0.0, "row_cost": None, "row_cost_known": 0.0,
           "cost_m2": None, "cost_m2_known": 0.0, "missing": []}
    _triplex_only = packet_type == TRIPLEX_ONLY_TYPE
    _glass_only = packet_type == GLASS_ONLY_TYPE
    _no_spacers = _triplex_only or _glass_only
    if not glasses or (not spacers and not _no_spacers):
        out["missing"].append("нет состава (стекло/рамка) — пересоберите позицию в конструкторе")
        return out
    mkey = _cost_model_key(packet_type, spacers, glasses)
    if mkey is None:
        out["missing"].append(
            "триплекс отдельно — ровно одно стекло (3.1.3 или 4.1.4)"
            if _triplex_only else
            "стекло отдельно — ровно одно стекло (напр. 4М1, 5М1)"
            if _glass_only else
            "нет норматива: противопожарный стеклопакет только однокамерный"
            if packet_type == "Противопожарный"
            else f"нет норматива для {len(spacers)}-камерного стеклопакета")
        return out
    out["model_key"] = mkey
    m = COST_MODELS[mkey]
    lines = out["lines"]
    n_sp = len(spacers)
    frame_len_one = _frame_len_m(width_mm, height_mm, n_sp)
    spacer_w = [_spacer_mm(s) for s in spacers]
    pkt_perim_mm = 2.0 * (width_mm + height_mm)                       # периметр стеклопакета
    frm_perim_mm = 2.0 * (max(width_mm - 10, 0) + max(height_mm - 10, 0))  # периметр рамки
    frm_perim_cm = frm_perim_mm / 10.0

    def _g(x):
        return f"{x:g}"

    def _add(name, qty, unit, price, priced=None, indent=False, formula="", subst="",
             key=None, label=None, per_unit=True):
        pr = (price is not None) if priced is None else priced
        lines.append({"name": ("· " + name) if indent else name,
                      "qty": (round(qty, 4) if qty is not None else None), "unit": unit,
                      "price": price,
                      "sum": (_ceil_rub(price * qty) if pr and price is not None else None),
                      "priced": pr, "formula": formula, "subst": subst,
                      "key": key, "label": label or name, "per_unit": per_unit})

    _S = f"{area:.4f} м²"                                    # площадь
    _P = f"2·({_g(width_mm)}+{_g(height_mm)})={_g(pkt_perim_mm)} мм"   # периметр пакета
    _Pf = f"2·(({_g(width_mm)}−10)+({_g(height_mm)}−10))={_g(frm_perim_mm)} мм"  # периметр рамки
    _add_mm = 100 if n_sp == 1 else 50

    # стекло — по площади, на каждый лист; сборный триплекс + плёнка/скотч; закалка
    for i, g in enumerate(glasses):
        kind = tempers[i]
        # Закалённое стекло (любое — не только в триплексе) — ЗАКАЗНОЕ: приходит
        # от поставщика уже нарезанным и закалённым, цена закалки УЖЕ включает
        # стоимость самого стекла (решение пользователя 2026-09-19 — было:
        # считали и «Стекло», и «закалку» отдельно, двойной счёт). Поэтому
        # строка «Стекло {g}» добавляется ТОЛЬКО когда лист НЕ закалён (тогда
        # он реально режется из своего листа и стоит отдельно от закалки).
        if not kind:
            p = _ovr(f"glass::{g}", get_glass_price_map().get(g))
            _add(f"Стекло {g}", area, "м²", p, formula="площадь × цена",
                 subst=f"{_S} × {_g(p) if p is not None else '—'} ₽/м²",
                 key=f"glass::{g}", label=f"Стекло {g}")
            if p is None:
                out["missing"].append(f"цена стекла «{g}»")
        if g in TRIPLEX_GLASSES and g not in READY_TRIPLEX:
            # плёнка триплекса — партионно (в пог.м с отходом), см. блок ниже.
            # Лента/плёнка нужна в любом случае — тримплекс клеится (ламинируется)
            # у нас сами, независимо от того, закалены ли листы до этого.
            tp = _ovr("cons::triplex_tape", TRIPLEX_TAPE_PRICE)
            _add(f"скотч триплекса 60 мкр [{g}]", pkt_perim_mm / 1000.0, "пог.м", tp, indent=True,
                 formula="периметр пакета × цена (рулон 66 м / 300 ₽ = 4.5455 ₽/пог.м)",
                 subst=f"{_P} = {pkt_perim_mm / 1000.0:.3f} пог.м × {_g(tp)}",
                 key=f"triplex_tape::{g}", label=f"Скотч триплекса 60 мкр [{g}]")
        if kind:
            manual_price = temper_prices[i]
            manual_price2 = temper_prices2[i]
            is_assembled_triplex = g in TRIPLEX_GLASSES and g not in READY_TRIPLEX
            if is_assembled_triplex:
                # Сборный триплекс — 2 физических листа, каждый закаливается
                # отдельно ДО склейки плёнкой (см. _panes_to_cut). Решение
                # пользователя 2026-09-15 (реальная практика): энергозакалка —
                # только ОДИН лист энергосберегающий, второй — просто обычная
                # закалка (не оба по цене энерго); обычная закалка — оба листа
                # закаливаются по обычной цене (площадь × цена × 2, показано
                # двумя строками для наглядности вместо одной ×2). Ручная цена
                # ПЕРВОГО листа — temper_prices[i] (вида, который выбрал
                # менеджер), ВТОРОГО (неявного) листа — temper_prices2[i].
                # Раньше у второго листа не было способа задать цену вручную
                # вообще, он всегда брал только справочник — тот пуст по
                # умолчанию (решение 2026-09-14: цены вписывают вручную, а не
                # правят общий справочник), из-за чего вторая строка всегда
                # была «нет цены» (вопрос пользователя 2026-09-17: «почему
                # цены на закалку не подставляются»). Если temper_prices2[i]
                # тоже не задана — берётся справочник cons::temper_regular_m2,
                # как и раньше.
                panes = [("energy", manual_price), ("regular", manual_price2)] if kind == "energy" \
                    else [("regular", manual_price), ("regular", manual_price2)]
                for pane_i, (pane_kind, manual) in enumerate(panes, start=1):
                    if manual is not None:
                        tpp, price_note = manual, " — цена вписана вручную"
                    else:
                        tpp, price_note = _ovr(f"cons::temper_{pane_kind}_m2", None), ""
                    pane_label = "обычная" if pane_kind == "regular" else "энергосберегающая"
                    _add(f"закалка стекла [{g}] ({pane_label}, лист {pane_i}/2){price_note}",
                         area, "м²", tpp, indent=True,
                         formula="площадь × цена закалки",
                         subst=f"{_S} × {_g(tpp) if tpp is not None else 'нет цены'}",
                         key=f"temper::{g}::{pane_kind}", label=f"Закалка стекла [{g}] ({pane_label})")
                    if tpp is None:
                        out["missing"].append(
                            f"цена закалки стекла «{g}» ({pane_label}, лист {pane_i}/2)")
            else:
                kind_label = "обычная" if kind == "regular" else "энергосберегающая"
                if manual_price is not None:
                    tp2 = manual_price
                    price_note = " — цена вписана вручную"
                else:
                    tp2 = _ovr(f"cons::temper_{kind}_m2", None)
                    price_note = ""
                _add(f"закалка стекла [{g}] ({kind_label}){price_note}", area, "м²", tp2, indent=True,
                     formula="площадь × цена закалки",
                     subst=f"{_S} × {_g(tp2) if tp2 is not None else 'нет цены'}",
                     key=f"temper::{g}::{kind}", label=f"Закалка стекла [{g}] ({kind_label})")
                if tp2 is None:
                    out["missing"].append(f"цена закалки стекла «{g}» ({kind_label})")

    # рамка — по длине рамки, на каждую дистанцию
    frame_len_total = 0.0
    for s, w in zip(spacers, spacer_w):
        contour = _frame_contour(packet_type, s)
        base = (get_fire_frame_price() if packet_type == "Противопожарный"
                else get_frame_price_by_width()).get(w)
        p = _ovr(_frame_key(contour, w), base)
        frame_len_total += frame_len_one
        _add(f"Рамка {w} мм ({contour})", frame_len_one, "пог.м", p,
             formula=f"(2·Ш + 2·В + {_add_mm}) / 1000 × цена",
             subst=f"(2·{_g(width_mm)}+2·{_g(height_mm)}+{_add_mm})/1000 = "
                   f"{frame_len_one:.3f} пог.м × {_g(p) if p is not None else '—'}",
             key=f"frame::{contour}::{w}", label=f"Рамка {w} мм ({contour})")
        if p is None:
            out["missing"].append(f"цена рамки {w} мм ({contour})")

    # расходники — по своему basis
    active_gel = normalize_fire_gel(gel_type)
    for name, rate, unit, base_price, basis in m["consumables"]:
        if basis in ("gel", "gel_refra"):
            if active_gel != "refra01":
                continue
            basis = "gel"
        elif basis == "gel_dvr":
            if active_gel != "dvr":
                continue
            basis = "gel"
        price = _ovr(f"cons::{mkey}::{name}", base_price)
        note = None
        formula = subst = ""

        if basis == "area":
            cqty = rate * area
            formula = f"{_g(round(rate, 4))} {unit}/м² × площадь × цена"
            subst = f"{_g(round(rate, 4))} × {_S} × {_g(price)} ₽/{unit}"
        elif basis == "gel":
            # кг = площадь · дистанция_мм · GEL_FACTOR (ППЖ — одна камера)
            gw = spacer_w[0] if spacer_w else 0
            cqty = area * gw * rate
            formula = "площадь × дистанция(мм) × 1.25 × цена"
            subst = f"{_S} × {_g(gw)} мм × {_g(rate)} = {cqty:.3f} кг × {_g(price)} ₽/кг"
        elif basis == "unit":
            cqty = rate
            formula = f"{_g(rate)} {unit} на изделие × цена"
            subst = f"{_g(rate)} × {_g(price)} ₽/{unit}"
        elif basis == "polysulfide":
            # объём в паз на каждую камеру: P_pkt·(дист+0.5)·5 / 1e6
            parts = []
            cqty = 0.0
            for w in spacer_w:
                qi = pkt_perim_mm * (w + 0.5) * POLYSULFIDE_BEAD_MM / 1_000_000.0
                cqty += qi
                parts.append(f"{_g(pkt_perim_mm)}·({w}+0.5)·5/1e6={qi:.4f}")
            formula = "Σ камер: Pпакета·(дистанция+0.5)·5 / 1 000 000 × цена"
            subst = "  +  ".join(parts) + f"  ⇒  {cqty:.4f} л × {_g(price)} ₽/л"
        elif basis == "butyl":
            rpm = _ovr("cons::butyl_g_per_mm", BUTYL_G_PER_MM)
            cqty = n_sp * frm_perim_mm * rpm / 1000.0
            formula = "число камер · Pрамки(мм) · норма(г/мм) / 1000 × цена"
            subst = (f"{n_sp}·{_g(frm_perim_mm)}·{_g(round(rpm, 6))}/1000 = "
                     f"{cqty:.4f} кг × {_g(price)} ₽/кг   [норма 26 г / рамку 3980 мм]")
        elif basis == "sieve":
            cqty, unknown, parts = 0.0, [], []
            for w in spacer_w:
                rpc = _ovr(f"cons::sieve_g_per_cm::{w}", SIEVE_G_PER_CM.get(w))
                if rpc is None:
                    unknown.append(w)
                    parts.append(f"дист.{w}: норма не задана")
                else:
                    qi = frm_perim_cm * rpc / 1000.0
                    cqty += qi
                    parts.append(f"{frm_perim_cm:.1f}см·{rpc:.4f}г/см/1000={qi:.4f}")
            formula = "Σ камер: Pрамки(см) · норма(ширина, г/см) / 1000 × цена"
            subst = "  +  ".join(parts) + (
                f"  ⇒  {cqty:.4f} кг × {_g(price)} ₽/кг" if not unknown else "")
            if unknown:
                note = ("норматив сита для дистанции "
                        + ", ".join(f"{x} мм" for x in sorted(set(unknown))))
        elif basis == "corner":
            cqty = CORNER_PER_SPACER * n_sp
            csum, miss_w = 0.0, []
            for w in spacer_w:
                cp = _ovr(f"cons::corner::{w}", CORNER_PRICE_BY_WIDTH.get(w))
                if cp is None:
                    miss_w.append(w)
                else:
                    csum += CORNER_PER_SPACER * cp
            if spacer_w:
                widths_str = "/".join(str(w) for w in spacer_w)
                name = f"Уголок под рамку {widths_str} мм, шт"
            formula = f"{CORNER_PER_SPACER} шт/рамку · {n_sp} рамк × цена(ширина)"
            if miss_w:
                note = ("цена уголка для дистанции "
                        + ", ".join(f"{x} мм" for x in sorted(set(miss_w))))
                subst = f"{cqty} шт, цена для дист. {', '.join(str(x) for x in miss_w)} не задана"
            else:
                price = round(csum / cqty, 4) if cqty else None
                subst = f"{CORNER_PER_SPACER}·{n_sp} = {cqty} шт × {_g(price)} ₽/шт"
        else:
            cqty = rate

        if note:
            _add(name, cqty, unit, price, priced=False, formula=formula, subst=subst,
                 key=f"cons::{mkey}::{name}", label=f"{name} [{mkey}]")
            out["missing"].append(f"{note} ({mkey})")
        else:
            _add(name, cqty, unit, price, formula=formula, subst=subst,
                 key=f"cons::{mkey}::{name}", label=f"{name} [{mkey}]")
            if price is None:
                out["missing"].append(f"цена «{name}» ({mkey})")

    if packet_type == "Противопожарный" and active_gel not in ("refra01", "dvr"):
        gel_meta = get_fire_gels().get(active_gel)
        if gel_meta:
            gw = spacer_w[0] if spacer_w else 0
            g_rate = float(gel_meta.get("factor") or GEL_FACTOR)
            g_price = _ovr(f"cons::{mkey}::{gel_meta['full_name']}", gel_meta.get("price"))
            g_qty = area * gw * g_rate
            _add(gel_meta["full_name"], g_qty, "кг", g_price,
                 formula=f"площадь × дистанция(мм) × {_g(g_rate)} × цена",
                 subst=f"{_S} × {_g(gw)} мм × {_g(g_rate)} = {g_qty:.3f} кг × {_g(g_price)} ₽/кг",
                 key=f"cons::{mkey}::{gel_meta['full_name']}",
                 label=f"{gel_meta['full_name']} [{mkey}]")
            if g_price is None:
                out["missing"].append(f"цена «{gel_meta['full_name']}» ({mkey})")

    # --- вспомогательные материалы (% от материалов) ---
    aux_rate = _ovr(f"norm::{mkey}::aux_pct", m["aux_rate"] * 100.0) / 100.0
    materials = sum(l["sum"] for l in lines if l["priced"])
    aux = _ceil_rub(aux_rate * materials)
    lines.append({"name": f"Вспомогательные материалы ({aux_rate * 100:g}%)",
                  "qty": None, "unit": "", "price": None, "sum": aux, "priced": True,
                  "formula": f"{aux_rate * 100:g}% × Σ материалов",
                  "subst": f"{aux_rate * 100:g}% × {materials:.2f} = {aux}",
                  "key": f"aux_pct::{mkey}", "label": f"Вспомогательные материалы [{mkey}]",
                  "per_unit": True})

    # --- ФОТ участка сборки: з/п ÷ производительность → ₽/м² × площадь ---
    # (для отдельного стекла и триплекса участка сборки стеклопакета нет)
    fot = 0
    if mkey not in ("Триплекс", "Стекло"):
        if mkey == "Противопожарный":
            zp = _ovr("norm::ППЖ::zp_day", FIRE_ZP_DAY)
            prod = _ovr("norm::ППЖ::prod_day_m2", FIRE_PROD_DAY_M2)
            fot_m2 = (zp / prod) if prod else 0.0
            fot_formula = "з/п в день ÷ производительность (м²/день) × площадь"
            fot_subst = f"{_g(zp)} ÷ {_g(prod)} = {fot_m2:.2f} ₽/м² × {_S}"
        else:
            zp = _ovr("norm::Простой::zp_shift", SIMPLE_ZP_SHIFT)
            prod1 = _ovr("norm::Простой::prod_1cam_m2", SIMPLE_PROD_1CAM_M2)
            prod = prod1 / (2 ** (n_sp - 1))            # каждая доп. камера — вдвое меньше
            fot_m2 = (zp / prod) if prod else 0.0
            fot_formula = f"з/п за смену ÷ производительность ({n_sp}-кам, {_g(round(prod, 2))} м²/смену) × площадь"
            fot_subst = (f"{_g(zp)} ÷ {_g(round(prod, 2))} = {fot_m2:.2f} ₽/м² × {_S}"
                         f"   [1-кам {_g(prod1)} м²/смену, каждая доп. камера ×½]")
        fot = _ceil_rub(fot_m2 * area)
        lines.append({"name": f"ФОТ участка сборки ({fot_m2:.2f} ₽/м²)",
                      "qty": round(area, 3), "unit": "м²", "price": round(fot_m2, 2),
                      "sum": fot, "priced": True, "formula": fot_formula, "subst": fot_subst,
                      "key": f"fot_assembly::{mkey}", "label": f"ФОТ участка сборки [{mkey}]",
                      "per_unit": True})

    tariff = _ovr("norm::elektro_tariff", ELEKTRO_TARIFF)

    # --- кромкооблицовка: по периметру выбранных стёкол (на ППЖ обязательна на все стёкла), ₽/пог.м ---
    edge_panes = sum(1 for e in edges_norm if e)
    if edge_panes > 0:
        e_mmin = _ovr("norm::Кромка::m_per_min", EDGE_M_PER_MIN)
        e_zp = _ovr("norm::Кромка::zp_shift", EDGE_ZP_SHIFT)
        e_wh = _ovr("norm::Кромка::work_h", EDGE_WORK_H)
        e_kwt = _ovr("norm::Кромка::kwt_h", EDGE_KWT_H)
        e_cap_m = e_mmin * 60.0 * e_wh
        e_rate = ((e_zp + e_kwt * e_wh * tariff) / e_cap_m) if e_cap_m else 0.0
        krom_m = edge_panes * pkt_perim_mm / 1000.0
        lines.append({
            "name": f"Кромкооблицовка ({e_rate:.2f} ₽/пог.м)",
            "qty": round(krom_m, 3), "unit": "пог.м", "price": round(e_rate, 4),
            "sum": _ceil_rub(e_rate * krom_m), "priced": True,
            "formula": "число стёкол с кромкой · периметр стекла × (з/п смены + кВт·ч·часы·тариф) ÷ (м/мин·60·часы)",
            "subst": (f"{edge_panes} стек. · {_g(pkt_perim_mm)}/1000 = {krom_m:.2f} пог.м  ×  "
                      f"[({_g(e_zp)}+{_g(e_kwt)}·{_g(e_wh)}·{_g(tariff)}) ÷ ({_g(e_mmin)}·60·{_g(e_wh)})"
                      f" = {e_rate:.3f}]"),
            "key": "krom", "label": "Кромкооблицовка", "per_unit": True})

    # --- фацет стекла: по периметру каждого стекла с фацетом (только 6 comfort gray и 5М1), ₽/пог.м ---
    facet_panes = sum(1 for f in facets if f)
    if facet_panes > 0:
        f_mday = _ovr("norm::Фацет::m_day", FACET_PROD_DAY_M)
        f_zp = _ovr("norm::Фацет::zp_day", FACET_ZP_DAY)
        f_wh = _ovr("norm::Фацет::work_h", FACET_WORK_H)
        f_kwt = _ovr("norm::Фацет::kwt_h", FACET_KWT_H)
        f_rate = ((f_zp + f_kwt * f_wh * tariff) / f_mday) if f_mday else 0.0
        facet_m = facet_panes * pkt_perim_mm / 1000.0
        facet_cost = _ceil_rub(f_rate * facet_m)
        lines.append({
            "name": f"Фацет стекла ({f_rate:.2f} ₽/пог.м)",
            "qty": round(facet_m, 3), "unit": "пог.м", "price": round(f_rate, 4),
            "sum": facet_cost, "priced": True,
            "formula": "число стёкол с фацетом · периметр стекла × (з/п день + кВт·ч·часы·тариф) ÷ пог.м/день",
            "subst": (f"{facet_panes} стек. · {_g(pkt_perim_mm)}/1000 = {facet_m:.2f} пог.м  ×  "
                      f"[({_g(f_zp)}+{_g(f_kwt)}·{_g(f_wh)}·{_g(tariff)}) ÷ {_g(f_mday)}"
                      f" = {f_rate:.3f}]"),
            "key": "facet", "label": "Фацет стекла", "per_unit": True})

    piece_materials = sum(l["sum"] for l in lines if l["priced"])   # ₽ на 1 изделие
    piece_all_priced = all(l["priced"] for l in lines)

    batch_extra = 0.0
    zak = 0

    # --- раскрой стекла: по числу израсходованных листов 3210×2250 ---
    # Закалённые листы (выбрана услуга или готовая марка из
    # PRETEMPERED_GLASSES) приходят от поставщика нарезанными: не включаем их
    # в счётчик собственного раскроя.
    panes = sum(
        _panes_to_cut(g) for i, g in enumerate(glasses)
        if not tempers[i] and g not in PRETEMPERED_GLASSES
    ) * qty
    if panes:
        gps = _glass_per_sheet(width_mm, height_mm)
        sheets = math.ceil(panes / gps) if gps else panes
        c_zp = _ovr("norm::Раскрой::zp_day", CUT_ZP_DAY)
        c_per = _ovr("norm::Раскрой::sheets_per_day", CUT_SHEETS_PER_DAY)
        c_kwt = _ovr("norm::Раскрой::kwt_h", CUT_KWT_H)
        c_wh = _ovr("norm::Раскрой::work_h", CUT_WORK_H)
        cut_per_sheet = ((c_zp + c_kwt * c_wh * tariff) / c_per) if c_per else 0.0
        raskroy_cost = _ceil_rub(sheets * cut_per_sheet)
        batch_extra += raskroy_cost
        gps_note = (f"из листа {GLASS_SHEET_MM[0]}×{GLASS_SHEET_MM[1]} — {gps} шт"
                    if gps else "заготовка крупнее листа")
        lines.append({
            "name": f"Раскрой стекла [{sheets} лист(ов) {GLASS_SHEET_MM[0]}×{GLASS_SHEET_MM[1]}]",
            "qty": sheets, "unit": "лист", "price": round(cut_per_sheet, 2),
            "sum": raskroy_cost, "priced": True,
            "formula": "⌈заготовок ÷ шт из листа⌉ · (з/п день + кВт·ч·часы·тариф) ÷ листов/день",
            "subst": (f"{panes} заготов. ({gps_note}) ⇒ {sheets} лист · "
                      f"[({_g(c_zp)}+{_g(c_kwt)}·{_g(c_wh)}·{_g(tariff)})÷{_g(c_per)}"
                      f" = {cut_per_sheet:.2f}]"),
            "key": "cut_sheets", "label": f"Раскрой стекла (лист {GLASS_SHEET_MM[0]}×{GLASS_SHEET_MM[1]})",
            "per_unit": False})

    # --- триплекс: плёнка (пог.м с отходом, отдельно по видам плёнки) + ---
    # --- ФОТ/электро печи по общему числу закладок (печь не различает плёнку) ---
    tri_idx = [i for i, g in enumerate(glasses) if g in TRIPLEX_GLASSES and g not in READY_TRIPLEX]
    if tri_idx:
        # группировка по виду плёнки — разные плёнки клеятся отдельно, у них
        # разная ширина рулона, поэтому раскрой (и, соответственно, статья
        # затрат) считается отдельно на каждый вид, а не суммарно одним расчётом
        by_type = {}
        for i in tri_idx:
            by_type[film_types[i]] = by_type.get(film_types[i], 0) + 1
        for ft, n_pieces in by_type.items():
            meta = all_film_types[ft]
            L_ft = n_pieces * qty
            film_price = _ovr(f"cons::triplex_film::{ft}", meta["price"])
            roll_mm = meta["roll_mm"]
            film_cut = _ovr("cons::triplex_film_cut_mm", TRIPLEX_FILM_CUT_MM)
            run_m, film_m2 = _triplex_film_run_m(L_ft, width_mm, height_mm, roll_mm=roll_mm, cut_mm=film_cut)
            film_cost = _ceil_rub(film_m2 * film_price)
            batch_extra += film_cost
            lines.append({
                "name": f"Плёнка триплекса {meta['label']} [партия {L_ft} шт]",
                "qty": round(film_m2, 3), "unit": "м²", "price": film_price, "sum": film_cost,
                "priced": True,
                "formula": (f"раскрой на рулоне {roll_mm} мм "
                            f"(+{_g(film_cut)} мм/полосу вдоль рулона на резку): пог.м × ширина рулона × цена"),
                "subst": (f"{L_ft} шт {width_mm}×{height_mm} ⇒ {run_m:.2f} пог.м × "
                          f"{roll_mm / 1000:g} = {film_m2:.2f} м² × {_g(film_price)}"),
                "key": f"triplex_film::{ft}", "label": f"Плёнка триплекса {meta['label']}",
                "per_unit": False})

        L = len(tri_idx) * qty
        cap = _triplex_pech_capacity(width_mm, height_mm)
        zak = math.ceil(L / cap) if cap else L
        zp_sh = _ovr("norm::Триплекс::zp_shift", TRIPLEX_ZP_SHIFT)
        z_per = _ovr("norm::Триплекс::zakladki_per_shift", TRIPLEX_ZAKLADKI_PER_SHIFT)
        kwt = _ovr("norm::Триплекс::kwt_per_zakladka", TRIPLEX_KWT_PER_ZAKLADKA)
        tar = tariff
        pech_zp = _ceil_rub(zak * zp_sh / z_per) if z_per else 0
        pech_el = _ceil_rub(zak * kwt * tar)
        batch_extra = batch_extra + pech_zp + pech_el
        cap_note = (f"вмещает {cap} шт/закладку" if cap
                    else "лист крупнее стола печи — 1 закладка на лист")
        lines.append({
            "name": f"ФОТ печи триплекса [{zak} закл.]", "qty": None, "unit": "", "price": None,
            "sum": pech_zp, "priced": True,
            "formula": "закладки · (з/п за смену ÷ закладок в смену)",
            "subst": f"L={L}, {cap_note} ⇒ ⌈{L}/{cap or 1}⌉={zak} закл. · ({_g(zp_sh)}÷{_g(z_per)}) = {pech_zp}",
            "key": "triplex_furnace_fot", "label": "ФОТ печи триплекса", "per_unit": False})
        lines.append({
            "name": f"Электроэнергия печи триплекса [{zak} закл.]", "qty": None, "unit": "",
            "price": None, "sum": pech_el, "priced": True,
            "formula": "закладки · кВт·ч на закладку · тариф",
            "subst": f"{zak} · {_g(kwt)} кВт·ч · {_g(tar)} ₽ = {pech_el}",
            "key": "triplex_furnace_electro", "label": "Электроэнергия печи триплекса", "per_unit": False})

    row_cost_known = int(piece_materials * qty + batch_extra)   # статьи уже в целых ₽
    unit_cost_known = round(row_cost_known / qty, 2) if qty else 0.0
    cost_m2_known = round(row_cost_known / (area * qty), 2) if (area and qty) else 0.0

    out["aux"] = aux
    out["fot"] = fot
    out["batch_extra"] = round(batch_extra, 2)
    out["zakladki"] = zak
    out["materials_known"] = round(piece_materials, 2)
    out["pkt_perim_mm"] = pkt_perim_mm
    out["frm_perim_mm"] = frm_perim_mm
    out["unit_cost_known"] = unit_cost_known
    out["row_cost_known"] = row_cost_known
    out["cost_m2_known"] = cost_m2_known
    _batch_txt = (f" + {out['batch_extra']} (партия: раскрой"
                  + (" + плёнка + печь" if tri_idx else "") + ")"
                  if batch_extra else "")
    out["itogo_subst"] = (f"{piece_materials:.2f} ₽/изд. × {qty} шт{_batch_txt} = {row_cost_known}"
                          if qty > 1 or batch_extra
                          else f"{piece_materials:.2f} (материалы + вспом + ФОТ + кромка)")
    if piece_all_priced:
        out["unit_cost"] = unit_cost_known
        out["row_cost"] = row_cost_known
        out["cost_m2"] = cost_m2_known
    return out


def cost_price_catalog():
    """Полный перечень составных элементов себестоимости (все марки стекла, все
    ширины рамок, расходники, нормативы участка) с ТЕКУЩИМ значением (код + правки
    пользователя) и пользовательскими позициями из steklo_catalog_custom.json."""
    simple_groups = get_simple_glass_groups()
    simple_glasses = get_simple_glasses()
    fire_glasses = get_fire_glasses()
    fire_spacers = get_fire_spacers()
    alu_spacers = get_simple_spacers_alu()
    pvc_spacers = get_simple_spacers_pvc()
    glass_prices = get_glass_price_map()
    frame_prices = get_frame_price_by_width()
    fire_frame_prices = get_fire_frame_price()
    film_types = get_triplex_film_types()
    all_gels = get_fire_gels()
    custom_cat = load_custom_catalog()
    custom_glass_names = {g.get("name") for g in custom_cat["glasses"]}
    custom_frame_ids = {f.get("id") for f in custom_cat["frames"]}
    custom_film_codes = {fl.get("code") for fl in custom_cat["films"]}
    custom_gel_codes = {gl.get("code") for gl in custom_cat["gels"]}
    overrides = load_price_overrides()

    _grp = {g: name for name, lst in simple_groups.items() for g in lst}

    def _row(key, elem, unit, default, note="", custom_kind=None, custom_id=None):
        val = _ovr(key, default) if key else default
        if key and val is None:
            note = (note + ", " if note else "") + "❗ впишите цену"
        r = {"key": key, "Элемент": elem, "Ед.": unit,
             "Значение": val, "Примечание": note,
             "default_value": default,
             "is_overridden": bool(key and key in overrides)}
        if custom_kind and custom_id:
            r["custom"] = True
            r["custom_kind"] = custom_kind
            r["custom_id"] = custom_id
        return r

    glass_rows = [
        _row(f"glass::{g}", g, "₽/м²", glass_prices.get(g), _grp.get(g, ""),
             custom_kind=("glasses" if g in custom_glass_names else None),
             custom_id=(g if g in custom_glass_names else None))
        for g in list(fire_glasses) + [x for x in simple_glasses if x not in fire_glasses]
    ]

    frame_rows = []
    for w in fire_spacers:
        wi = int(w)
        fid = f"спец.::{wi}"
        frame_rows.append(_row(_frame_key("спец.", wi), f"Противопожарная {wi} мм",
                               "₽/пог.м", fire_frame_prices.get(wi),
                               custom_kind=("frames" if fid in custom_frame_ids else None),
                               custom_id=(fid if fid in custom_frame_ids else None)))
    for w in alu_spacers:
        wi = int(w)
        fid = f"алюм::{wi}"
        frame_rows.append(_row(_frame_key("алюм", wi), f"Алюминиевая {wi} мм",
                               "₽/пог.м", frame_prices.get(wi),
                               custom_kind=("frames" if fid in custom_frame_ids else None),
                               custom_id=(fid if fid in custom_frame_ids else None)))
    for w in pvc_spacers:
        wi = int(w)
        fid = f"ПВХ::{wi}"
        frame_rows.append(_row(_frame_key("ПВХ", wi), f"ПВХ {wi} мм",
                               "₽/пог.м", frame_prices.get(wi),
                               custom_kind=("frames" if fid in custom_frame_ids else None),
                               custom_id=(fid if fid in custom_frame_ids else None)))

    _basis_note = {
        "area": "× площадь", "unit": "шт на изделие",
        "gel": "площадь × дистанция(мм) × 1.25",
        "gel_refra": "площадь × дистанция(мм) × 1.25",
        "gel_dvr": "площадь × дистанция(мм) × 1.25",
        "polysulfide": "по формуле паза, на каждую камеру",
        "butyl": "по периметру рамки, на каждую камеру",
        "sieve": "по периметру рамки × норма ширины (см. п.6)",
        "corner": "см. п.6 — цена по ширине рамки",
    }
    cons_rows = []
    for mkey, m in COST_MODELS.items():
        for name, rate, unit, price, basis in m["consumables"]:
            if basis == "corner":
                continue   # цена по ширине — в п.6
            cons_rows.append(_row(
                f"cons::{mkey}::{name}", f"{name}  [{mkey}]", f"₽/{unit}", price,
                _basis_note.get(basis, basis)))
    for code, gl in all_gels.items():
        if code in custom_gel_codes:
            cons_rows.append(_row(
                f"cons::Противопожарный::{gl['full_name']}",
                f"{gl['full_name']}  [Противопожарный]", "₽/кг", gl["price"],
                f"площадь × дистанция(мм) × {gl['factor']}",
                custom_kind="gels", custom_id=code))

    # 5. Триплекс, закалка, печь
    _widths = sorted({int(x) for x in
                      list(alu_spacers) + list(pvc_spacers)} | set(SIEVE_G_PER_CM))
    triplex_rows = [
        _row(f"cons::triplex_film::{ft}", f"Плёнка триплекса · {meta['label']}", "₽/м²",
             meta["price"], f"рулон {meta['roll_mm']} мм; расход в пог.м, отход в счёт",
             custom_kind=("films" if ft in custom_film_codes else None),
             custom_id=(ft if ft in custom_film_codes else None))
        for ft, meta in film_types.items()
    ] + [
        _row("cons::triplex_film_cut_mm", "Плёнка триплекса · припуск на резку", "мм/полосу",
             TRIPLEX_FILM_CUT_MM, "добавляется к длине полосы вдоль рулона; общий для всех видов плёнки"),
        _row("cons::triplex_tape", "Скотч триплекса 60 мкр (рулон 66 м / 300 ₽)", "₽/пог.м",
             TRIPLEX_TAPE_PRICE, "× периметр стекла"),
        _row("cons::temper_regular_m2", "Закалка стекла (обычная)", "₽/м²", None,
             "× площадь, на каждый закалённый лист. Справочный дефолт — в самом "
             "заказе цену обычно вписывают вручную (цены поставщиков часто меняются): "
             "Тамбов самовывоз 1116₽/м² / с доставкой 1425₽/м² (обновлено 2026-09-18); "
             "Деловые самовывоз 1250₽/м²"),
        _row("cons::temper_energy_m2", "Закалка стекла (энергосберегающая)", "₽/м²", None,
             "× площадь, на каждый лист с энергосберегающим покрытием. Справочный "
             "дефолт — обычно вписывают вручную: Тамбов самовывоз 1954₽/м² / с "
             "доставкой 2505₽/м² (обновлено 2026-09-18); Деловые самовывоз 1825₽/м²"),
        _row("norm::Триплекс::zp_shift", "Печь триплекса · з/п за смену", "₽/смену",
             TRIPLEX_ZP_SHIFT),
        _row("norm::Триплекс::zakladki_per_shift", "Печь триплекса · закладок в смену", "закл.",
             TRIPLEX_ZAKLADKI_PER_SHIFT),
        _row("norm::Триплекс::kwt_per_zakladka", "Печь триплекса · кВт·ч на закладку", "кВт·ч",
             TRIPLEX_KWT_PER_ZAKLADKA),
        _row("", "Стол печи", "мм", None,
             f"{TRIPLEX_TABLE_MM[0]}×{TRIPLEX_TABLE_MM[1]}, {TRIPLEX_TABLES} стола в закладке"),
    ]

    # 6. Расход по ширине дистанции
    width_rows = []
    for wi in _widths:
        width_rows.append(_row(f"cons::corner::{wi}", f"Уголок под рамку {wi} мм", "₽/шт",
                               CORNER_PRICE_BY_WIDTH.get(wi), "4 шт на 1 рамку"))
    for wi in _widths:
        width_rows.append(_row(f"cons::sieve_g_per_cm::{wi}",
                               f"Сито: норма на дистанцию {wi} мм", "г/см рамки",
                               (round(SIEVE_G_PER_CM[wi], 4) if wi in SIEVE_G_PER_CM else None),
                               "г сита на 1 см периметра рамки"))
    width_rows.append(_row("cons::butyl_g_per_mm", "Бутил: норма расхода", "г/мм рамки",
                           round(BUTYL_G_PER_MM, 6), "г бутила на 1 мм периметра рамки"))

    # 4. ФОТ участка сборки (з/п ÷ производительность → ₽/м²)
    norm_rows = [
        _row("norm::Простой::zp_shift", "Простой · з/п за смену", "₽/смену", SIMPLE_ZP_SHIFT),
        _row("norm::Простой::prod_1cam_m2", "Простой · производительность 1-камерного",
             "м²/смену", SIMPLE_PROD_1CAM_M2, "каждая доп. камера — вдвое меньше"),
        _row("norm::Однокамерный::aux_pct", "Простой 1-кам · вспом. материалы", "%",
             COST_MODELS["Однокамерный"]["aux_rate"] * 100),
        _row("norm::Двухкамерный::aux_pct", "Простой · вспом. материалы (2+ камеры)", "%",
             COST_MODELS["Двухкамерный"]["aux_rate"] * 100),
        _row("norm::ППЖ::zp_day", "ППЖ · з/п в день", "₽/день", FIRE_ZP_DAY),
        _row("norm::ППЖ::prod_day_m2", "ППЖ · производительность", "м²/день", FIRE_PROD_DAY_M2),
        _row("norm::Противопожарный::aux_pct", "ППЖ · вспом. материалы", "%",
             COST_MODELS["Противопожарный"]["aux_rate"] * 100),
    ]
    _zps = _ovr("norm::Простой::zp_shift", SIMPLE_ZP_SHIFT)
    _p1 = _ovr("norm::Простой::prod_1cam_m2", SIMPLE_PROD_1CAM_M2)
    norm_rows.append(_row("", "Простой 1-кам · ФОТ (расчёт)", "₽/м²",
                          round(_zps / _p1, 2) if _p1 else None, "= з/п за смену ÷ 60"))
    norm_rows.append(_row("", "Простой 2-кам · ФОТ (база для 2+ камер)", "₽/м²",
                          round(_zps / (_p1 / 2), 2) if _p1 else None, "= з/п за смену ÷ 30"))
    _zpd = _ovr("norm::ППЖ::zp_day", FIRE_ZP_DAY)
    _pd = _ovr("norm::ППЖ::prod_day_m2", FIRE_PROD_DAY_M2)
    norm_rows.append(_row("", "ППЖ · ФОТ (расчёт)", "₽/м²",
                          round(_zpd / _pd, 2) if _pd else None, "= з/п в день ÷ производительность"))

    # 7. Станки: раскрой стекла, кромкооблицовка, тариф
    _tar = _ovr("norm::elektro_tariff", ELEKTRO_TARIFF)
    _cw = _ovr("norm::Раскрой::work_h", CUT_WORK_H)
    _ck = _ovr("norm::Раскрой::kwt_h", CUT_KWT_H)
    _cz = _ovr("norm::Раскрой::zp_day", CUT_ZP_DAY)
    _cp = _ovr("norm::Раскрой::sheets_per_day", CUT_SHEETS_PER_DAY)
    _ew = _ovr("norm::Кромка::work_h", EDGE_WORK_H)
    _ek = _ovr("norm::Кромка::kwt_h", EDGE_KWT_H)
    _ez = _ovr("norm::Кромка::zp_shift", EDGE_ZP_SHIFT)
    _em = _ovr("norm::Кромка::m_per_min", EDGE_M_PER_MIN)
    machine_rows = [
        _row("norm::elektro_tariff", "Тариф электроэнергии", "₽/кВт·ч", ELEKTRO_TARIFF,
             "общий для печи / раскроя / кромки"),
        _row("", f"— Раскрой стекла (лист {GLASS_SHEET_MM[0]}×{GLASS_SHEET_MM[1]}) —", "", None),
        _row("norm::Раскрой::zp_day", "Раскрой · з/п в день", "₽/день", CUT_ZP_DAY),
        _row("norm::Раскрой::sheets_per_day", "Раскрой · листов в день", "лист/день",
             CUT_SHEETS_PER_DAY),
        _row("norm::Раскрой::kwt_h", "Раскрой · мощность станка", "кВт", CUT_KWT_H),
        _row("norm::Раскрой::work_h", "Раскрой · рабочих часов", "ч", CUT_WORK_H),
        _row("", "Раскрой · стоимость 1 листа (расчёт)", "₽/лист",
             round((_cz + _ck * _cw * _tar) / _cp, 2) if _cp else None,
             "= (з/п + кВт·ч·часы·тариф) ÷ листов в день"),
        _row("", "— Кромкооблицовка —", "", None),
        _row("norm::Кромка::zp_shift", "Кромка · з/п за смену", "₽/смену", EDGE_ZP_SHIFT),
        _row("norm::Кромка::m_per_min", "Кромка · производительность", "м/мин", EDGE_M_PER_MIN),
        _row("norm::Кромка::kwt_h", "Кромка · мощность станка", "кВт", EDGE_KWT_H),
        _row("norm::Кромка::work_h", "Кромка · рабочих часов", "ч", EDGE_WORK_H),
        _row("", "Кромка · стоимость 1 пог.м (расчёт)", "₽/пог.м",
             round((_ez + _ek * _ew * _tar) / (_em * 60 * _ew), 2) if _em and _ew else None,
             "= (з/п + кВт·ч·часы·тариф) ÷ (м/мин·60·часы); наносится по периметру каждого стекла"),
        _row("", "— Фацет стекла (только 6 comfort gray и 5М1) —", "", None),
        _row("norm::Фацет::zp_day", "Фацет · з/п в день (1000 ₽/ч при 8ч)", "₽/день", FACET_ZP_DAY),
        _row("norm::Фацет::m_day", "Фацет · производительность в день", "пог.м/день", FACET_PROD_DAY_M),
        _row("norm::Фацет::kwt_h", "Фацет · мощность станка", "кВт", FACET_KWT_H),
        _row("norm::Фацет::work_h", "Фацет · рабочих часов", "ч", FACET_WORK_H),
        _row("", "Фацет · стоимость 1 пог.м (расчёт)", "₽/пог.м",
             round((_ovr("norm::Фацет::zp_day", FACET_ZP_DAY) + _ovr("norm::Фацет::kwt_h", FACET_KWT_H) * _ovr("norm::Фацет::work_h", FACET_WORK_H) * _tar) / _ovr("norm::Фацет::m_day", FACET_PROD_DAY_M), 2) if _ovr("norm::Фацет::m_day", FACET_PROD_DAY_M) else None,
             "= (з/п день + кВт·ч·часы·тариф) ÷ пог.м в день; наносится по периметру стекла"),
    ]

    return [
        {"title": "1. Стекло (цена за лист, ₽/м²)", "rows": glass_rows},
        {"title": "2. Дистанционная рамка (₽/пог.м)", "rows": frame_rows},
        {"title": "3. Расходные материалы (цена за единицу; расход — по формуле)",
         "rows": cons_rows},
        {"title": "4. ФОТ участка сборки", "rows": norm_rows},
        {"title": "5. Триплекс, закалка, печь", "rows": triplex_rows},
        {"title": "6. Расход по ширине дистанции (уголок / сито / бутил)",
         "rows": width_rows},
        {"title": "7. Станки: раскрой стекла, кромкооблицовка, фацет", "rows": machine_rows},
    ]


def generate_cost_price_template_excel(output_filename=None):
    """Шаблон «Справочник цен» — все элементы с колонкой «Значение» (заполнено где
    известно, жёлтым где нет). Можно править и в приложении (кнопка «Сохранить
    цены») — тогда файл не нужен."""
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    if output_filename is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"Справочник_цен_себестоимость_{ts}.xlsx"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    wb = Workbook()
    ws = wb.active
    ws.title = "Цены"
    ws.column_dimensions["A"].width = 46
    for col, wd in {"B": 12, "C": 16, "D": 40}.items():
        ws.column_dimensions[col].width = wd

    ws["A1"] = "СПРАВОЧНИК ЦЕН ДЛЯ СЕБЕСТОИМОСТИ СТЕКЛОПАКЕТОВ"
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = ("Впишите значения в колонку «Значение» (жёлтые ячейки — пусто). "
                "Проще править прямо в приложении: блок «Справочник цен» → «Сохранить цены».")
    ws["A2"].font = Font(size=10, italic=True)

    r = 4
    for sec in cost_price_catalog():
        ws.cell(row=r, column=1, value=sec["title"]).font = Font(bold=True, size=11)
        r += 1
        for ci, cname in enumerate(["Элемент", "Ед.", "Значение", "Примечание"], start=1):
            c = ws.cell(row=r, column=ci, value=cname)
            c.font = Font(bold=True, size=10)
            c.border = _BORDER
            c.alignment = Alignment(horizontal="center", wrap_text=True)
        r += 1
        for row in sec["rows"]:
            for ci, val in enumerate(
                    [row["Элемент"], row["Ед."], row["Значение"], row["Примечание"]], start=1):
                c = ws.cell(row=r, column=ci, value=("" if val is None else val))
                c.border = _BORDER
                c.font = Font(size=10)
                if isinstance(val, (int, float)):
                    c.number_format = "#,##0.####"
            if row["key"] and row["Значение"] is None:
                ws.cell(row=r, column=3).fill = PatternFill("solid", fgColor="FFF2CC")
            r += 1
        r += 1

    wb.save(output_path)
    return output_path


# --- Отчёт по заполнениям ---------------------------------------------------
COLUMNS = ["№ поз", "№ заказа", "Заполнение", "Нестанд.", "Высота", "Ширина",
           "Площадь", "Кол-во", "Сумм.площ.", "Себест., ₽/м²", "Себест., ₽/изд.",
           "Себест., ₽", "Наценка, %", "Цена с наценкой, ₽"]
_COL = {name: i + 1 for i, name in enumerate(COLUMNS)}   # 1-based номера колонок

_thin = Side(style="thin")
_BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)


def _num(v, default=0):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def orders_header_text(items, fallback="—"):
    """«Заказ № X» / «Заказы № X, Y, Z» по фактическим order_no в items (raw_rows
    или compute_rows()-строках) — решение пользователя 2026-09-21: «нужны
    номера заказов во всех отчётах/ведомостях», а раньше в объединённой
    «Ведомости материалов» заголовок брал ОДНО текущее значение поля «№
    заказа», даже если фактически объединено НЕСКОЛЬКО разных заказов
    (импортом из очереди продажников/повторным добавлением старых) — заголовок
    вводил в заблуждение. fallback — если ни у одной позиции нет order_no
    (например, старый raw_rows-JSON без этого поля)."""
    distinct = sorted({(it.get("order_no") or "").strip() for it in (items or [])
                       if (it.get("order_no") or "").strip()})
    if not distinct:
        return f"Заказ № {fallback}"
    if len(distinct) == 1:
        return f"Заказ № {distinct[0]}"
    return f"Заказы № {', '.join(distinct)}"


def orders_note_text(items):
    """«Комментарий к заказу: …» по уникальным note в items (compute_rows()-строках
    или raw_rows с полем note) — решение пользователя 2026-10-16: «добавить в
    отчёт по заполнениям в шапку комментарий, который оставляют при создании
    заказа». Несколько разных заказов с разными комментариями — каждый со своим
    номером заказа (если он есть). Возвращает '' если ни у одной позиции нет
    note (ничего не добавлять в шапку)."""
    seen = []
    for it in (items or []):
        note = (it.get("note") or "").strip()
        if not note:
            continue
        order_no = (it.get("order_no") or "").strip()
        label = f"№ {order_no}: «{note}»" if order_no else f"«{note}»"
        if label not in seen:
            seen.append(label)
    if not seen:
        return ""
    return "Комментарий к заказу: " + "; ".join(seen)


def compute_rows(raw_rows, nonstd_by_filling=None):
    """raw_rows — [{filling, height_mm, width_mm, qty, packet_type?, glasses?, spacers?}]
    в порядке ввода. Пропускает строки без формулы / с высотой|шириной|кол-вом <= 0.
    № поз назначается автоматически (1..N).
        area      = round(h/1000 * w/1000, 3)          # 3 знака — решение пользователя
        sum_area  = round(h/1000 * w/1000 * qty, 3)    # 2026-09-23, 2 знака не хватало
        nonstd    = 'X' | ''
        cost_m2   = себестоимость ₽/м² (cost_breakdown) или None, если нет цены
        cost_sum  = round(cost_m2 * НЕокр.площадь * qty, 2) или None
        cost_note = '' если полная, иначе перечень недостающих цен
        cost_bd   = полная расшифровка (cost_breakdown)
        packet_type = входной packet_type позиции («Триплекс (отдельно)» и
                      т.п.) — эхом из raw_row, добавлено 2026-09-24 (нужен
                      build_kp_items, чтобы отличить триплекс от стеклопакета
                      в названии позиции КП)
        glasses, film_types = входные списки — эхом из raw_row, добавлено
                      2026-10-06 (нужны build_kp_items, чтобы отметить вид
                      плёнки триплекса — матовая/глянцевая — в названии
                      позиции КП)
        note        = комментарий, оставленный продажником при создании
                      заказа (steklo_sales_orders.note) — эхом из raw_row,
                      добавлено 2026-10-16 (нужен для шапки «Отчёта по
                      заполнениям», решение пользователя: «добавить в
                      заголовок отчёта комментарий, который оставляют при
                      создании заказа»)
    Возвращает (rows, by_filling)."""
    nonstd_by_filling = nonstd_by_filling or {}
    rows, by_filling = [], {}
    for r in raw_rows or []:
        filling = (r.get("filling") or "").strip()
        h, w = _num(r.get("height_mm")), _num(r.get("width_mm"))
        qty = _num(r.get("qty"), 0)
        if not filling or h <= 0 or w <= 0 or qty <= 0:
            continue
        raw_area = (h / 1000.0) * (w / 1000.0)
        sum_area = round(raw_area * qty, 3)
        ptype = r.get("packet_type") or ""
        bd = cost_breakdown(ptype, r.get("glasses"), r.get("spacers"),
                            width_mm=w, height_mm=h, tempers=r.get("tempers"),
                            temper_prices=r.get("temper_prices"),
                            temper_prices2=r.get("temper_prices2"),
                            film_types=r.get("film_types"), qty=qty,
                            facets=r.get("facets"),
                            gel_type=r.get("gel_type"),
                            edges=r.get("edges"))
        unit_cost = bd["unit_cost"]
        cost_m2 = bd["cost_m2"]
        cost_sum = bd["row_cost"]          # уже с учётом qty и партии триплекса
        cost_note = "; ".join(bd["missing"]) if bd["missing"] else ""
        try:
            markup_pct = max(float(r.get("markup_pct") or 0), 0.0)
        except (TypeError, ValueError):
            markup_pct = 0.0
        base_for_markup = cost_sum if cost_sum is not None else bd["row_cost_known"]
        price_with_markup = _ceil_rub(base_for_markup * (1 + markup_pct / 100.0))
        rows.append({
            "poz": len(rows) + 1,
            "filling": filling, "nonstd": "X" if nonstd_by_filling.get(filling) else "",
            "height_mm": h, "width_mm": w, "area": round(raw_area, 3),
            "qty": qty, "sum_area": sum_area,
            "cost_m2": cost_m2, "cost_unit": unit_cost, "cost_sum": cost_sum,
            "cost_note": cost_note, "cost_m2_known": bd["cost_m2_known"],
            "cost_unit_known": bd["unit_cost_known"], "cost_bd": bd,
            "markup_pct": markup_pct, "price_with_markup": price_with_markup,
            "order_no": (r.get("order_no") or "").strip(), "packet_type": ptype,
            "glasses": list(r.get("glasses") or []),
            "spacers": list(r.get("spacers") or []),
            "tempers": list(r.get("tempers") or []),
            "facets": list(r.get("facets") or []),
            "film_types": list(r.get("film_types") or []),
            "gel_type": normalize_fire_gel(r.get("gel_type")) if ptype == "Противопожарный" else None,
            "note": (r.get("note") or "").strip(),
        })
        by_filling[filling] = round(by_filling.get(filling, 0.0) + sum_area, 3)
    return rows, by_filling


def compute_combined_batch_savings(raw_rows):
    """Оценка «раскрой стекла» + «печь триплекса» + «стекло (материал)», если
    ВЕСЬ текущий список позиций производится ОДНОЙ ПАРТИЕЙ — решение
    пользователя 2026-09-23: «заказ один и будет делаться вместе», прислал
    заказ из 18 позиций, почти все с кол-вом 1-3 — сейчас (см. cost_breakdown)
    раскрой/печь считаются НА КАЖДУЮ ПОЗИЦИЮ ОТДЕЛЬНО, округляя до целого
    листа/закладки даже для позиции с кол-вом 1, хотя физически при
    совместном производстве разные по размеру детали режутся/закладываются в
    печь ВМЕСТЕ. Решение пользователя 2026-10-06: САМО СТЕКЛО (материал,
    «Стекло {марка}» в cost_breakdown) тоже сейчас считается «чистой
    квадратурой» (area × цена/м², без округления до листа) — при заказе
    партией стекло ТОЖЕ покупается целыми листами 3210×2250, поэтому расход
    материала должен округляться до листа ТАК ЖЕ, как раскрой (используется
    тот же sheets_needed на марку — одни и те же физические листы режутся и
    на раскрой, и дают материал).

    Метод — ПЛОЩАДНАЯ ОЦЕНКА (не настоящая раскладка/nesting конкретных
    прямоугольников): совокупная площадь ВСЕХ заготовок нужной марки стекла
    (по маркам отдельно — и для раскроя, и для материала, т.к. разные марки
    не режут из одного листа) или ВСЕХ несобранных триплекс-юнитов (для печи
    — марка неважна, печи всё равно, что клеить) делится на площадь листа/
    стола печи — это ТЕОРЕТИЧЕСКИЙ МИНИМУМ количества листов/закладок при
    идеальной раскладке. Реальная раскладка разных размеров вместе так
    эффективно не сработает (100% использования площади не бывает), НО это
    гораздо ближе к реальности, чем текущий метод «1 позиция = минимум 1 свой
    лист/закладка целиком» — та же по духу простая аппроксимация, что уже
    используется в _glass_per_sheet/_triplex_pech_capacity (сеточная
    раскладка ОДНОГО размера — тоже не настоящий nesting, там просто одна и
    та же деталь).

    Готовое закалённое стекло не попадает в собственный раскрой и закупку
    целыми листами: оно приходит уже нарезанным от поставщика. Для обычной/
    энергозакалки стоимость заказного листа остаётся внутри цены закалки;
    для марки из PRETEMPERED_GLASSES материал по-прежнему считается по
    фактической площади и цене glass::, без повторной покупки листа.
    Цена марки — через _ovr(), с учётом пользовательских правок справочника
    цен (та же цена, что видит построчный расчёт — иначе партионная оценка
    разошлась бы с обычной при изменении цены в справочнике).

    Плёнка триплекса НЕ пересчитывается (совместная раскладка ленты сильнее
    зависит от точной ширины каждой детали относительно ширины рулона —
    площадная оценка была бы менее надёжной именно там) — остаётся как есть,
    по каждой позиции отдельно, и в «combined»/«savings» не входит.

    Помимо ОРДЕРНОГО итога — считает и «allocation»: долю каждой позиции
    (по № поз) в совместном раскрое/печи/материале, ПРОПОРЦИОНАЛЬНО её
    вкладу в совокупную площадь (для раскроя и материала — в площадь ЭТОЙ
    МАРКИ, для печи — в общую площадь всех триплекс-юнитов). Решение
    пользователя 2026-09-23: «нужно, чтобы после пересчёта себес единицы
    менялся» — этого не хватало в первой версии (там была только сводка по
    заказу целиком); `apply_combined_batch()` ниже использует `allocation`,
    чтобы ЗАМЕНИТЬ построчную стоимость раскроя+печи+стекла на её долю от
    партии — другого объективного способа разнести экономию НЕТ (доля по
    площади — самый прямой критерий: кто больше нагрузил лист/печь, тот
    больше и экономит), но это всё равно ПЕРЕРАСПРЕДЕЛЕНИЕ, не «настоящая»
    себестоимость конкретной детали — если позиции потом производятся НЕ
    вместе (заказ расформировали), эти цифры перестают быть верными.

    Возвращает dict: positions, per_row (сумма раскроя+печи+материала, как
    считается сейчас), combined (по совместной раскладке, + zakladki/by_mark
    для прозрачности — по каждой марке area_m2/sheets/raskroy_cost/
    material_cost), savings (per_row.total - combined.total, может быть 0,
    НИКОГДА не отрицательно — совместная раскладка не может быть дороже
    построчной), allocation ({poz: {"raskroy", "furnace", "material"}})."""
    sheet_area_m2 = (GLASS_SHEET_MM[0] / 1000.0) * (GLASS_SHEET_MM[1] / 1000.0)
    table_area_m2 = (TRIPLEX_TABLE_MM[0] / 1000.0) * (TRIPLEX_TABLE_MM[1] / 1000.0) * TRIPLEX_TABLES

    c_zp = _ovr("norm::Раскрой::zp_day", CUT_ZP_DAY)
    c_per = _ovr("norm::Раскрой::sheets_per_day", CUT_SHEETS_PER_DAY)
    c_kwt = _ovr("norm::Раскрой::kwt_h", CUT_KWT_H)
    c_wh = _ovr("norm::Раскрой::work_h", CUT_WORK_H)
    tariff = _ovr("norm::elektro_tariff", ELEKTRO_TARIFF)
    cut_per_sheet = ((c_zp + c_kwt * c_wh * tariff) / c_per) if c_per else 0.0

    zp_sh = _ovr("norm::Триплекс::zp_shift", TRIPLEX_ZP_SHIFT)
    z_per = _ovr("norm::Триплекс::zakladki_per_shift", TRIPLEX_ZAKLADKI_PER_SHIFT)
    kwt_z = _ovr("norm::Триплекс::kwt_per_zakladka", TRIPLEX_KWT_PER_ZAKLADKA)

    n_positions = 0
    per_row_raskroy = 0
    per_row_furnace = 0
    per_row_material = 0.0
    area_by_mark = {}
    triplex_area_total = 0.0
    per_position = []   # [{poz, area_by_mark: {марка: площадь_этой_позиции}, triplex_area}]

    poz = 0
    for r in raw_rows or []:
        filling = (r.get("filling") or "").strip()
        h, w = _num(r.get("height_mm")), _num(r.get("width_mm"))
        qty = _num(r.get("qty"), 0)
        if not filling or h <= 0 or w <= 0 or qty <= 0:
            continue
        poz += 1
        n_positions += 1
        glasses = list(r.get("glasses") or [])
        tempers = [
            "" if g in PRETEMPERED_GLASSES else temper_kind(t)
            for g, t in zip(
                glasses,
                (list(r.get("tempers") or []) + [""] * len(glasses))[:len(glasses)],
            )
        ]
        area_m2 = (w / 1000.0) * (h / 1000.0)
        row_area_by_mark = {}

        def _mark_price(mark):
            return _ovr(f"glass::{mark}", get_glass_price_map().get(mark))

        panes_this_row = 0
        for i, g in enumerate(glasses):
            if tempers[i]:
                continue   # закалённое — заказное, свой раскрой/материал не берём (см. cost_breakdown)
            if g in PRETEMPERED_GLASSES:
                # Готовое 6 мм закалённое покупается у поставщика по площади:
                # сохраняем его цену как материал, но не считаем своим листом
                # и не прибавляем к объёму собственного раскроя.
                contrib = qty * area_m2
                area_by_mark[g] = area_by_mark.get(g, 0.0) + contrib
                row_area_by_mark[g] = row_area_by_mark.get(g, 0.0) + contrib
                per_row_material += contrib * (_mark_price(g) or 0)
                continue
            if g in TRIPLEX_GLASSES and g not in READY_TRIPLEX:
                # сборный триплекс — раскрой/материал считаем ПО РЕАЛЬНЫМ 2
                # маркам (см. TRIPLEX_COMPOSITION/_triplex_panes), не как
                # «g ×2» — для зеркальной замены это ДВЕ разные марки с
                # разными листами и разной ценой.
                for pane_mark in _triplex_panes(g):
                    panes_this_row += 1
                    contrib = qty * area_m2
                    area_by_mark[pane_mark] = area_by_mark.get(pane_mark, 0.0) + contrib
                    row_area_by_mark[pane_mark] = row_area_by_mark.get(pane_mark, 0.0) + contrib
                    per_row_material += contrib * (_mark_price(pane_mark) or 0)
                continue
            n_panes = _panes_to_cut(g)
            panes_this_row += n_panes
            contrib = n_panes * qty * area_m2
            area_by_mark[g] = area_by_mark.get(g, 0.0) + contrib
            row_area_by_mark[g] = row_area_by_mark.get(g, 0.0) + contrib
            per_row_material += contrib * (_mark_price(g) or 0)
        if panes_this_row:
            gps = _glass_per_sheet(w, h)
            sheets_row = math.ceil(panes_this_row * qty / gps) if gps else panes_this_row * qty
            per_row_raskroy += _ceil_rub(sheets_row * cut_per_sheet) or 0

        row_triplex_area = 0.0
        tri_idx = [i for i, g in enumerate(glasses) if g in TRIPLEX_GLASSES and g not in READY_TRIPLEX]
        if tri_idx:
            L = len(tri_idx) * qty
            row_triplex_area = L * area_m2
            triplex_area_total += row_triplex_area
            cap = _triplex_pech_capacity(w, h)
            zak_row = math.ceil(L / cap) if cap else L
            pech_zp = (_ceil_rub(zak_row * zp_sh / z_per) or 0) if z_per else 0
            pech_el = _ceil_rub(zak_row * kwt_z * tariff) or 0
            per_row_furnace += pech_zp + pech_el

        per_position.append({"poz": poz, "area_by_mark": row_area_by_mark,
                             "triplex_area": row_triplex_area})

    per_row_material = _ceil_rub(per_row_material) or 0

    by_mark = {}
    combined_raskroy = 0
    combined_material = 0
    for mark, area in area_by_mark.items():
        price = _ovr(f"glass::{mark}", get_glass_price_map().get(mark))
        if mark in PRETEMPERED_GLASSES:
            # Поставщик уже режет и закаливает этот материал; округляем только
            # сумму за фактическую площадь, без целых исходных листов/раскроя.
            sheets = 0
            raskroy_cost = 0
            material_cost = _ceil_rub(area * price) if price is not None else 0
        else:
            sheets = math.ceil(area / sheet_area_m2) if sheet_area_m2 else 0
            raskroy_cost = _ceil_rub(sheets * cut_per_sheet) or 0
            # Вариант А: стоимость самого стекла (материала) считается по полезной площади
            # изделий (чистая квадратура), так как деловой остаток целых листов остаётся на складе
            # производства для следующих заказов, а не списывается в себестоимость одного заказа.
            # Целые листы используются только для расчёта технологического раскроя.
            material_cost = _ceil_rub(area * price) if price is not None else 0
        by_mark[mark] = {"area_m2": round(area, 3), "sheets": sheets,
                         "raskroy_cost": raskroy_cost, "material_cost": material_cost,
                         "price": price}
        combined_raskroy += raskroy_cost
        combined_material += material_cost

    combined_zakladki = math.ceil(triplex_area_total / table_area_m2) if table_area_m2 else 0
    combined_furnace = ((_ceil_rub(combined_zakladki * zp_sh / z_per) or 0) if z_per else 0) \
                       + (_ceil_rub(combined_zakladki * kwt_z * tariff) or 0)

    raw_allocation = {}
    for p in per_position:
        alloc_raskroy = 0.0
        alloc_material = 0.0
        for mark, contrib in p["area_by_mark"].items():
            total_mark_area = area_by_mark.get(mark) or 0.0
            if total_mark_area:
                share = contrib / total_mark_area
                alloc_raskroy += by_mark[mark]["raskroy_cost"] * share
                alloc_material += by_mark[mark]["material_cost"] * share
        alloc_furnace = (combined_furnace * (p["triplex_area"] / triplex_area_total)
                         if triplex_area_total else 0.0)
        raw_allocation[p["poz"]] = {"raskroy": alloc_raskroy, "furnace": alloc_furnace,
                                    "material": alloc_material}

    # Разносим целые рубли методом наибольших остатков. Округление вверх по
    # каждой позиции отдельно могло суммарно превысить стоимость общей партии.
    def _distribute_rubles(total, key):
        target = max(int(round(total or 0)), 0)
        exact = {poz: max(float(parts.get(key) or 0), 0.0)
                 for poz, parts in raw_allocation.items()}
        result = {poz: math.floor(value) for poz, value in exact.items()}
        remainder = target - sum(result.values())
        ranked = sorted(exact, key=lambda poz: (exact[poz] - result[poz], -poz), reverse=True)
        for poz in ranked[:max(remainder, 0)]:
            result[poz] += 1
        return result

    cut_allocations = _distribute_rubles(combined_raskroy, "raskroy")
    furnace_allocations = _distribute_rubles(combined_furnace, "furnace")
    allocation = {
        poz: {
            "raskroy": cut_allocations.get(poz, 0),
            "furnace": furnace_allocations.get(poz, 0),
            "material": parts["material"],
        }
        for poz, parts in raw_allocation.items()
    }

    per_row_total = per_row_raskroy + per_row_furnace + per_row_material
    combined_total = combined_raskroy + combined_furnace + combined_material
    return {
        "positions": n_positions,
        "per_row": {"raskroy": per_row_raskroy, "furnace": per_row_furnace,
                    "material": per_row_material, "total": per_row_total},
        "combined": {"raskroy": combined_raskroy, "furnace": combined_furnace,
                     "material": combined_material, "total": combined_total,
                     "zakladki": combined_zakladki, "by_mark": by_mark,
                     "triplex_area_m2": round(triplex_area_total, 3)},
        # Вариант А: объединяются только раскрой и печь (комбинированный батч всегда
        # дешевле или равен построчному). Стоимость стекла остаётся по полезной площади.
        "savings": max(0, per_row_total - combined_total),
        "allocation": allocation,
    }


def apply_combined_batch(rows, batch_result):
    """Возвращает НОВЫЙ список rows (копии словарей compute_rows) — по каждой
    позиции себестоимость (cost_sum/cost_unit/cost_m2/price_with_markup)
    пересчитана с ЗАМЕНОЙ построчной стоимости раскроя и печи триплекса
    на её долю от совместной партии (см. compute_combined_batch_savings.allocation)
    — Вариант А: объединяются только технологические операции (раскрой и печь),
    а стекло всегда остаётся по полезной площади (чистая квадратура), так как
    деловой остаток листов остаётся на производстве для других заказов.
    Раскрой/печь ищутся в cost_bd['lines'] ПО КЛЮЧУ ('cut_sheets',
    'triplex_furnace_fot'/'_electro'). cost_bd сам НЕ переписывается (детальная
    построчная расшифровка внизу страницы/в «Проверке формул» намеренно
    остаётся построчной — это инструмент сверки формул) — только сводные поля строки.
    Позиции без аллокации (не найдены в batch_result) или без cost_sum
    возвращаются БЕЗ изменений."""
    alloc = (batch_result or {}).get("allocation") or {}
    new_rows = []
    for d in rows:
        a = alloc.get(d.get("poz"))
        if a is None or d.get("cost_sum") is None:
            new_rows.append(d)
            continue
        lines = (d.get("cost_bd") or {}).get("lines") or []
        old_raskroy = sum(l["sum"] or 0 for l in lines if l.get("key") == "cut_sheets")
        old_furnace = sum(l["sum"] or 0 for l in lines
                          if l.get("key") in ("triplex_furnace_fot", "triplex_furnace_electro"))
        new_raskroy = int(a.get("raskroy", 0) or 0)
        new_furnace = int(a.get("furnace", 0) or 0)
        delta = (new_raskroy + new_furnace) - (old_raskroy + old_furnace)
        new_cost_sum = max(0, d["cost_sum"] + delta)
        qty = d.get("qty") or 1
        area_m2 = (d.get("height_mm", 0) / 1000.0) * (d.get("width_mm", 0) / 1000.0)
        new_cost_unit = round(new_cost_sum / qty, 2) if qty else 0.0
        new_cost_m2 = round(new_cost_sum / (area_m2 * qty), 2) if (area_m2 and qty) else new_cost_sum
        markup_pct = d.get("markup_pct") or 0
        new_price = _ceil_rub(new_cost_sum * (1 + markup_pct / 100.0))
        d2 = dict(d, cost_sum=new_cost_sum, cost_unit=new_cost_unit, cost_m2=new_cost_m2,
                 price_with_markup=new_price, batch_adjusted=True, batch_delta=delta)
        new_rows.append(d2)
    return new_rows


def _classify_and_normalize_summary_line(ln):
    """Определяет категорию строки ('material' | 'work'), нормализованный ключ и чистое название
    без лишних тегов [Однокамерный]/[Двухкамерный] для одинаковых материалов."""
    key = ln.get("key") or ""
    label = ln.get("label") or ln.get("name") or ""

    # Работы и услуги
    if (
        key.startswith("fot_assembly::")
        or key == "cut_sheets"
        or key in ("krom", "facet")
        or key.startswith("temper::")
        or key in ("triplex_furnace_fot", "triplex_furnace_electro")
    ):
        clean_label = label
        if key.startswith("fot_assembly::"):
            mkey = key.split("::", 1)[1]
            clean_label = f"Сборка ({mkey}) — ФОТ"
        elif key.startswith("temper::"):
            clean_label = label.replace("Закалка стекла", "Закалка")
        return "work", key, clean_label

    # Материалы: объединяем одинаковые расходники и вспомогательные материалы
    # независимо от 1-кам / 2-кам / ППЖ
    if key.startswith("cons::"):
        parts = key.split("::", 2)
        if len(parts) == 3 and parts[1] in COST_MODELS:
            raw_name = parts[2]
            return "material", f"mat::cons::{raw_name}", raw_name
    if key.startswith("aux_pct::"):
        return "material", "mat::aux_pct", "Вспомогательные материалы"

    return "material", key, label


def compute_materials_and_works_summary(computed_rows):
    """Сводная ведомость с разделением на Материалы (закупка/склад) и Работы/услуги,
    без дублирования одинаковых расходников по признаку [Однокамерный]/[Двухкамерный].
    Возвращает (materials, works, meta)."""
    mat_totals = {}
    work_totals = {}
    positions = 0
    total_sum_known = 0.0
    mat_sum_known = 0.0
    work_sum_known = 0.0
    all_priced = True

    for r in computed_rows or []:
        bd = r.get("cost_bd") or {}
        lines = bd.get("lines") or []
        if not lines:
            continue
        positions += 1
        row_qty = max(int(r.get("qty") or bd.get("qty") or 1), 1)
        order_no = (r.get("order_no") or "").strip() or "—"
        if bd.get("row_cost") is None:
            all_priced = False
        for ln in lines:
            raw_key = ln.get("key")
            if not raw_key:
                continue
            kind, norm_key, norm_label = _classify_and_normalize_summary_line(ln)
            bucket = work_totals if kind == "work" else mat_totals
            mult = row_qty if ln.get("per_unit", True) else 1
            t = bucket.setdefault(norm_key, {
                "key": norm_key,
                "kind": kind,
                "label": norm_label,
                "unit": ln.get("unit") or "",
                "qty": 0.0,
                "has_qty": False,
                "sum": 0.0,
                "priced_full": True,
                "orders": set(),
            })
            t["orders"].add(order_no)
            if ln.get("qty") is not None:
                t["qty"] += ln["qty"] * mult
                t["has_qty"] = True
            if ln.get("priced") and ln.get("sum") is not None:
                line_sum = ln["sum"] * mult
                t["sum"] += line_sum
                total_sum_known += line_sum
                if kind == "work":
                    work_sum_known += line_sum
                else:
                    mat_sum_known += line_sum
            else:
                t["priced_full"] = False

    def _finalize(bucket):
        items = sorted(bucket.values(), key=lambda t: t["label"])
        for t in items:
            t["qty"] = round(t["qty"], 3) if t["has_qty"] else None
            t["sum"] = round(t["sum"], 2)
            del t["has_qty"]
            t["orders"] = ", ".join(sorted(t["orders"]))
        return items

    materials = _finalize(mat_totals)
    works = _finalize(work_totals)
    meta = {
        "positions": positions,
        "total_sum_known": round(total_sum_known, 2),
        "materials_sum_known": round(mat_sum_known, 2),
        "works_sum_known": round(work_sum_known, 2),
        "all_priced": all_priced,
    }
    return materials, works, meta


def compute_materials_summary(computed_rows):
    """Обратная совместимость: возвращает (materials + works, meta)."""
    materials, works, meta = compute_materials_and_works_summary(computed_rows)
    return materials + works, meta


def compute_cutting_list(raw_rows):
    """Раскроечный лист — какой марки стекло, КАКОГО РАЗМЕРА и сколько листов
    нужно вырезать САМИМ либо ЗАКАЗАТЬ уже нарезанным и закалённым — решение
    пользователя 2026-09-17/19: «нужны не просто квадратные метры, но и
    размеры стёкл» + «закалённое стекло — заказное, вычитается материал и его
    резка». raw_rows — ИСХОДНЫЕ позиции (те же, что передаются в
    compute_rows: filling/height_mm/width_mm/qty/glasses/tempers/...) —
    размеры и список стёкол есть только там, не в агрегированных
    cost_bd['lines'] (те уже свёрнуты до суммарных ₽/м²).

    origin в каждой строке — 'Наше' (лист режем сами из своего материала) или
    'Заказное (закалённое)' (приходит от поставщика уже нарезанным и
    закалённым — свой лист/резку под него не покупаем).

    Марка для сборного триплекса (4.1.4/4.1.4-зерк, не готовый 3.1.3) — ВСЕГДА
    её РЕАЛЬНЫЕ 2 физические марки (см. TRIPLEX_COMPOSITION/_triplex_panes —
    для обычного «4.1.4» это база ×2, TRIPLEX_4_1_4_BASE_GLASS = "4М1"; для
    «4.1.4-зерк» — база + «Зеркало 4мм», решение пользователя 2026-09-23):
    «4.1.4»/«4.1.4-зерк» — обозначения СБОРКИ, не самостоятельный товар,
    который можно резать/заказать как таковой — каждая из 2 реальных марок
    попадает СВОЕЙ строкой (кол-во каждой — как на 1 лист на изделие, не ×2 —
    именно поэтому 2 марки дают 2 отдельные строки вместо одной с qty×2).
    Готовый 3.1.3 в эту замену НЕ попадает, он не листовой материал, а готовое
    изделие поставщика. Отдельно, сколько ГОТОВЫХ ТРИПЛЕКСОВ нужно собрать из
    этого стекла — см. compute_triplex_assembly_list.

    Возвращает список {glass, height_mm, width_mm, origin, qty, area_m2, orders},
    отсортированный по origin/марке/высоте/ширине. orders — строка с
    перечисленными № заказов, из которых сложилась эта строка (решение
    пользователя 2026-09-21: «нужны номера заказов во всех отчётах/ведомостях»
    — эта функция объединяет позиции из НЕСКОЛЬКИХ заказов в одну строку по
    марке/размеру/источнику ради экономной закупки листами, поэтому qty НЕ
    разбивается по заказам — вместо этого orders даёт трассировку, какие
    заказы стоят за строкой)."""
    totals = {}
    for r in raw_rows or []:
        h = int(r.get("height_mm") or 0)
        w = int(r.get("width_mm") or 0)
        qty = int(r.get("qty") or 0)
        if h <= 0 or w <= 0 or qty <= 0:
            continue
        order_no = (r.get("order_no") or "").strip() or "—"
        glasses = list(r.get("glasses") or [])
        tempers = [
            "" if g in PRETEMPERED_GLASSES else temper_kind(t)
            for g, t in zip(
                glasses,
                (list(r.get("tempers") or []) + [""] * len(glasses))[:len(glasses)],
            )
        ]
        for g, kind in zip(glasses, tempers):
            origin = "Заказное (закалённое)" if kind or g in PRETEMPERED_GLASSES else "Наше"
            if g in TRIPLEX_GLASSES and g not in READY_TRIPLEX:
                # сборный триплекс — 2 РЕАЛЬНЫЕ марки (обычно одна и та же
                # база ×2, но при замене одного листа на зеркало — две разные,
                # см. TRIPLEX_COMPOSITION/_triplex_panes) — каждая своей
                # строкой, а не одной маркой ×2.
                for pane_mark in _triplex_panes(g):
                    key = (pane_mark, h, w, origin)
                    t = totals.setdefault(key, {"glass": pane_mark, "height_mm": h, "width_mm": w,
                                                "origin": origin, "qty": 0, "orders": set()})
                    t["qty"] += qty
                    t["orders"].add(order_no)
                continue
            material_mark = g
            panes = _panes_to_cut(g)
            key = (material_mark, h, w, origin)
            t = totals.setdefault(key, {"glass": material_mark, "height_mm": h, "width_mm": w,
                                        "origin": origin, "qty": 0, "orders": set()})
            t["qty"] += panes * qty
            t["orders"].add(order_no)
    rows = sorted(totals.values(), key=lambda t: (t["origin"], t["glass"], t["height_mm"], t["width_mm"]))
    for t in rows:
        t["area_m2"] = round(t["height_mm"] / 1000 * t["width_mm"] / 1000 * t["qty"], 3)
        t["orders"] = ", ".join(sorted(t["orders"]))
    return rows


def compute_triplex_assembly_list(raw_rows):
    """Сколько ГОТОВЫХ триплексов (сборок 2 листов + плёнка) нужно склеить —
    отдельно от того, откуда взялось стекло (своё или заказное закалённое,
    см. compute_cutting_list) — решение пользователя 2026-09-19: нужна строка-
    трассировка «вот из этого стекла получится вот столько таких триплексов»,
    т.к. само стекло теперь может уйти в общий счётчик марки (напр. «4М1»),
    а без этой строки не видно, что из него ещё нужно СОБРАТЬ. Ламинация
    (склейка плёнкой) происходит у нас в любом случае, закалены листы или
    нет — качество/вид закалки на неё не влияет.

    Только сборный триплекс (4.1.4) — готовый 3.1.3 не собирается, это не
    сборка, а готовое изделие поставщика, сюда не попадает.

    Возвращает список {glass, height_mm, width_mm, qty, orders} (orders — см.
    compute_cutting_list), отсортированный по марке/высоте/ширине."""
    totals = {}
    for r in raw_rows or []:
        h = int(r.get("height_mm") or 0)
        w = int(r.get("width_mm") or 0)
        qty = int(r.get("qty") or 0)
        if h <= 0 or w <= 0 or qty <= 0:
            continue
        order_no = (r.get("order_no") or "").strip() or "—"
        for g in (r.get("glasses") or []):
            if g in TRIPLEX_GLASSES and g not in READY_TRIPLEX:
                key = (g, h, w)
                t = totals.setdefault(key, {"glass": g, "height_mm": h, "width_mm": w, "qty": 0,
                                            "orders": set()})
                t["qty"] += qty
                t["orders"].add(order_no)
    rows = sorted(totals.values(), key=lambda t: (t["glass"], t["height_mm"], t["width_mm"]))
    for t in rows:
        t["orders"] = ", ".join(sorted(t["orders"]))
    return rows


def compute_temper_list(raw_rows):
    """Отдельный список на закалку — какой марки стекло, какого размера,
    сколько штук и КАКОЙ ВИД закалки (обычная/энергозакалка) нужен — решение
    пользователя 2026-09-17 («и отдельно список на закалку»). raw_rows — как
    для compute_cutting_list (нужны исходные glasses/tempers по позиции, их
    уже нет в агрегированных cost_bd['lines']).

    Марка — как и в compute_cutting_list: для сборного триплекса (4.1.4/
    4.1.4-зерк) — её РЕАЛЬНЫЕ 2 физические марки (см. TRIPLEX_COMPOSITION/
    _triplex_panes), т.к. заказывают на закалку именно их, не несуществующую
    марку-обозначение сборки (решение 2026-09-19, дополнено 2026-09-23 для
    зеркальной замены — тогда 2 реальные марки РАЗНЫЕ, каждая своей строкой).

    Для сборного триплекса с энергозакалкой — на каждое изделие 1-й
    (реальный) лист энергозакалки + 2-й лист обычной закалки (решение
    2026-09-15, см. cost_breakdown); с обычной закалкой — оба листа обычной.
    Для простого стекла/готового триплекса (3.1.3) — как выбрано, 1 лист на
    изделие.

    Возвращает список {glass, height_mm, width_mm, kind, kind_label, qty,
    area_m2, orders} (orders — см. compute_cutting_list), отсортированный по
    виду/марке/размеру."""
    totals = {}
    for r in raw_rows or []:
        h = int(r.get("height_mm") or 0)
        w = int(r.get("width_mm") or 0)
        qty = int(r.get("qty") or 0)
        if h <= 0 or w <= 0 or qty <= 0:
            continue
        order_no = (r.get("order_no") or "").strip() or "—"
        glasses = list(r.get("glasses") or [])
        tempers = [temper_kind(t) for t in (list(r.get("tempers") or []) + [""] * len(glasses))][:len(glasses)]
        for g, kind in zip(glasses, tempers):
            if not kind:
                continue
            is_assembled_triplex = g in TRIPLEX_GLASSES and g not in READY_TRIPLEX
            if is_assembled_triplex:
                m1, m2 = _triplex_panes(g)
                pane_defs = [("energy", m1), ("regular", m2)] if kind == "energy" \
                    else [("regular", m1), ("regular", m2)]
            else:
                pane_defs = [(kind, g)]
            for pane_kind, pane_mark in pane_defs:
                key = (pane_mark, h, w, pane_kind)
                t = totals.setdefault(key, {
                    "glass": pane_mark, "height_mm": h, "width_mm": w, "kind": pane_kind,
                    "kind_label": "Энергозакалка" if pane_kind == "energy" else "Обычная закалка",
                    "qty": 0, "orders": set()})
                t["qty"] += qty
                t["orders"].add(order_no)
    rows = sorted(totals.values(), key=lambda t: (t["kind"], t["glass"], t["height_mm"], t["width_mm"]))
    for t in rows:
        t["area_m2"] = round(t["height_mm"] / 1000 * t["width_mm"] / 1000 * t["qty"], 3)
        t["orders"] = ", ".join(sorted(t["orders"]))
    return rows


def _write_materials_and_works_sheet(wb, computed_rows, hdr_text, sheet_title="Материалы и работы", ws=None):
    """Записывает лист ведомости с чётким разделением на Материалы и Работы."""
    materials, works, meta = compute_materials_and_works_summary(computed_rows)
    if ws is None:
        ws = wb.create_sheet(sheet_title)
    else:
        ws.title = sheet_title
    _configure_a4_work_order_sheet(ws)

    ws["A1"] = "ВЕДОМОСТЬ МАТЕРИАЛОВ И РАБОТ"
    ws["A1"].font = Font(bold=True, size=15, color="1F4E78")
    ws.row_dimensions[1].height = 24
    ws["A2"] = hdr_text
    ws["A2"].font = Font(bold=True, size=11)
    ws.row_dimensions[2].height = 18
    ws["A3"] = f"Позиций: {meta['positions']}  |  Сформировано: {datetime.now().strftime('%d.%m.%Y %H:%M')}  |  Без НДС и наценки"
    ws["A3"].font = Font(size=9, italic=True, color="555555")

    hdr_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    mat_sec_fill = PatternFill(start_color="E2EFDA", end_color="E2EFDA", fill_type="solid")
    wrk_sec_fill = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid")
    zebra_fill = PatternFill(start_color="F7F9FC", end_color="F7F9FC", fill_type="solid")
    sub_fill = PatternFill(start_color="EDF2F8", end_color="EDF2F8", fill_type="solid")

    def _write_section(start_row, section_title, sec_fill, items, subtotal_label):
        ws.merge_cells(f"A{start_row}:E{start_row}")
        sc = ws.cell(row=start_row, column=1, value=section_title)
        sc.font = Font(bold=True, size=12, color="1F2937")
        for ci in range(1, 6):
            cell = ws.cell(row=start_row, column=ci)
            cell.fill = sec_fill
            cell.border = _BORDER
        ws.row_dimensions[start_row].height = 24

        h_row = start_row + 1
        ws.row_dimensions[h_row].height = 24
        for ci, title in enumerate(["Наименование", "Кол-во", "Ед.", "Сумма, ₽", "Заказы"], start=1):
            c = ws.cell(row=h_row, column=ci, value=title)
            c.font = Font(bold=True, size=10, color="FFFFFF")
            c.fill = hdr_fill
            c.border = _BORDER
            c.alignment = Alignment(horizontal="center", vertical="center")

        r = h_row + 1
        sec_sum = 0.0
        if not items:
            ws.cell(row=r, column=1, value="Нет позиций").font = Font(italic=True, size=10)
            for ci in range(1, 6):
                ws.cell(row=r, column=ci).border = _BORDER
            r += 1
        else:
            for idx, t in enumerate(items):
                ws.row_dimensions[r].height = 20
                vals = [
                    t["label"] + ("" if t["priced_full"] else " ⚠️ неполная цена"),
                    (round(t["qty"], 2) if t["qty"] is not None else "—"),
                    t["unit"],
                    round(t["sum"]),
                    t["orders"],
                ]
                for ci, v in enumerate(vals, start=1):
                    cell = ws.cell(row=r, column=ci, value=v)
                    cell.border = _BORDER
                    cell.font = Font(size=10)
                    if idx % 2 == 1:
                        cell.fill = zebra_fill
                    if ci == 2 and isinstance(v, (int, float)):
                        cell.number_format = "#,##0.###"
                        cell.alignment = Alignment(horizontal="right", vertical="center")
                    elif ci == 2:
                        cell.alignment = Alignment(horizontal="center", vertical="center")
                    elif ci == 3:
                        cell.alignment = Alignment(horizontal="center", vertical="center")
                    elif ci == 4:
                        cell.number_format = "#,##0"
                        cell.alignment = Alignment(horizontal="right", vertical="center")
                    else:
                        cell.alignment = Alignment(horizontal="left", vertical="center")
                sec_sum += t["sum"]
                r += 1

        ws.row_dimensions[r].height = 22
        for ci in range(1, 6):
            c = ws.cell(row=r, column=ci)
            c.fill = sub_fill
            c.border = _BORDER
        ws.cell(row=r, column=1, value=subtotal_label).font = Font(bold=True, size=10)
        scell = ws.cell(row=r, column=4, value=round(sec_sum))
        scell.font = Font(bold=True, size=11)
        scell.number_format = "#,##0"
        scell.alignment = Alignment(horizontal="right", vertical="center")
        return r + 2, sec_sum

    next_r, mat_sum = _write_section(5, "1. МАТЕРИАЛЫ (для закупки и склада)", mat_sec_fill, materials, "ИТОГО МАТЕРИАЛЫ, ₽")
    next_r, wrk_sum = _write_section(next_r, "2. РАБОТЫ И УСЛУГИ (производство и подряд)", wrk_sec_fill, works, "ИТОГО РАБОТЫ, ₽")

    ws.row_dimensions[next_r].height = 26
    tot_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    for ci in range(1, 6):
        c = ws.cell(row=next_r, column=ci)
        c.fill = tot_fill
        c.border = _BORDER
    ws.cell(row=next_r, column=1, value="ОБЩИЙ ИТОГ (МАТЕРИАЛЫ + РАБОТЫ), ₽" + ("" if meta["all_priced"] else " (по известным ценам)")).font = Font(bold=True, size=11)
    tc = ws.cell(row=next_r, column=4, value=round(mat_sum + wrk_sum))
    tc.font = Font(bold=True, size=12, color="1F4E78")
    tc.number_format = "#,##0"
    tc.alignment = Alignment(horizontal="right", vertical="center")

    for col, wd in zip("ABCDE", [48, 14, 10, 16, 26]):
        ws.column_dimensions[col].width = wd


def _write_cutting_and_temper_sheet(wb, raw_rows, hdr_text, sheet_title="Раскрой и закалка"):
    """Записывает компактный и читаемый лист с раскроем стекла, сборкой триплекса и закалкой."""
    cutting = compute_cutting_list(raw_rows)
    assembly = compute_triplex_assembly_list(raw_rows)
    temper = compute_temper_list(raw_rows)

    ws = wb.create_sheet(sheet_title)
    _configure_a4_work_order_sheet(ws)
    ws["A1"] = "РАСКРОЙ СТЕКЛА, СБОРКА ТРИПЛЕКСА И ЗАКАЛКА"
    ws["A1"].font = Font(bold=True, size=15, color="1F4E78")
    ws.row_dimensions[1].height = 24
    ws["A2"] = hdr_text
    ws["A2"].font = Font(bold=True, size=11)
    ws.row_dimensions[2].height = 18

    hdr_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    sec_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")

    # 1. Раскрой
    r = 4
    ws.merge_cells(f"A{r}:G{r}")
    ws.cell(row=r, column=1, value="1. РАСКРОЙ СТЕКЛА ПО МАРКАМ И РАЗМЕРАМ").font = Font(bold=True, size=11)
    for ci in range(1, 8):
        ws.cell(row=r, column=ci).fill = sec_fill
        ws.cell(row=r, column=ci).border = _BORDER
    r += 1
    for ci, title in enumerate(["Источник", "Марка стекла", "Высота, мм", "Ширина, мм", "Кол-во, шт", "Площадь, м²", "Заказы"], start=1):
        c = ws.cell(row=r, column=ci, value=title)
        c.font = Font(bold=True, size=10, color="FFFFFF")
        c.fill = hdr_fill
        c.border = _BORDER
        c.alignment = Alignment(horizontal="center", vertical="center")
    r += 1
    tot_p, tot_a = 0, 0.0
    if not cutting:
        ws.cell(row=r, column=1, value="Нет позиций").font = Font(italic=True, size=10)
        r += 1
    else:
        for t in cutting:
            vals = [t["origin"], t["glass"], t["height_mm"], t["width_mm"], t["qty"], t["area_m2"], t["orders"]]
            for ci, v in enumerate(vals, start=1):
                c = ws.cell(row=r, column=ci, value=v)
                c.border = _BORDER
                c.font = Font(size=10)
                if ci in (3, 4, 5):
                    c.alignment = Alignment(horizontal="center")
                elif ci == 6:
                    c.number_format = "0.000"
                    c.alignment = Alignment(horizontal="right")
            tot_p += t["qty"]
            tot_a += t["area_m2"]
            r += 1
        ws.cell(row=r, column=1, value="ИТОГО").font = Font(bold=True, size=10)
        ws.cell(row=r, column=5, value=tot_p).font = Font(bold=True, size=10)
        ws.cell(row=r, column=5).alignment = Alignment(horizontal="center")
        ca = ws.cell(row=r, column=6, value=round(tot_a, 3))
        ca.font = Font(bold=True, size=10)
        ca.number_format = "0.000"
        r += 1
    r += 1

    # 2. Сборка триплекса (если есть)
    if assembly:
        ws.merge_cells(f"A{r}:E{r}")
        ws.cell(row=r, column=1, value="2. СБОРКА ТРИПЛЕКСА").font = Font(bold=True, size=11)
        for ci in range(1, 6):
            ws.cell(row=r, column=ci).fill = sec_fill
            ws.cell(row=r, column=ci).border = _BORDER
        r += 1
        for ci, title in enumerate(["Марка (сборка)", "Высота, мм", "Ширина, мм", "Кол-во изделий, шт", "Заказы"], start=1):
            c = ws.cell(row=r, column=ci, value=title)
            c.font = Font(bold=True, size=10, color="FFFFFF")
            c.fill = hdr_fill
            c.border = _BORDER
            c.alignment = Alignment(horizontal="center", vertical="center")
        r += 1
        for a in assembly:
            vals = [a["glass"], a["height_mm"], a["width_mm"], a["qty"], a["orders"]]
            for ci, v in enumerate(vals, start=1):
                c = ws.cell(row=r, column=ci, value=v)
                c.border = _BORDER
                c.font = Font(size=10)
                if ci in (2, 3, 4):
                    c.alignment = Alignment(horizontal="center")
            r += 1
        r += 1

    # 3. Закалка (если есть)
    if temper:
        ws.merge_cells(f"A{r}:G{r}")
        ws.cell(row=r, column=1, value="3. СПИСОК НА ЗАКАЛКУ").font = Font(bold=True, size=11)
        for ci in range(1, 8):
            ws.cell(row=r, column=ci).fill = sec_fill
            ws.cell(row=r, column=ci).border = _BORDER
        r += 1
        for ci, title in enumerate(["Вид закалки", "Марка стекла", "Высота, мм", "Ширина, мм", "Кол-во, шт", "Площадь, м²", "Заказы"], start=1):
            c = ws.cell(row=r, column=ci, value=title)
            c.font = Font(bold=True, size=10, color="FFFFFF")
            c.fill = hdr_fill
            c.border = _BORDER
            c.alignment = Alignment(horizontal="center", vertical="center")
        r += 1
        tp_cnt, tp_area = 0, 0.0
        for t in temper:
            vals = [t["kind_label"], t["glass"], t["height_mm"], t["width_mm"], t["qty"], t["area_m2"], t["orders"]]
            for ci, v in enumerate(vals, start=1):
                c = ws.cell(row=r, column=ci, value=v)
                c.border = _BORDER
                c.font = Font(size=10)
                if ci in (3, 4, 5):
                    c.alignment = Alignment(horizontal="center")
                elif ci == 6:
                    c.number_format = "0.000"
                    c.alignment = Alignment(horizontal="right")
            tp_cnt += t["qty"]
            tp_area += t["area_m2"]
            r += 1
        ws.cell(row=r, column=1, value="ИТОГО").font = Font(bold=True, size=10)
        ws.cell(row=r, column=5, value=tp_cnt).font = Font(bold=True, size=10)
        ws.cell(row=r, column=5).alignment = Alignment(horizontal="center")
        ca = ws.cell(row=r, column=6, value=round(tp_area, 3))
        ca.font = Font(bold=True, size=10)
        ca.number_format = "0.000"

    for col, wd in zip("ABCDEFG", [24, 18, 13, 13, 18, 14, 26]):
        ws.column_dimensions[col].width = wd


def generate_materials_summary_excel(computed_rows, raw_rows, orders_label=None, output_filename=None):
    """Ведомость материалов и работ (раздельно Материалы / Работы + лист раскроя и закалки)."""
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    if output_filename is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"Ведомость_материалов_{ts}.xlsx"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    _hdr = orders_header_text(computed_rows) + (f"  ·  {orders_label}" if orders_label else "")
    wb = Workbook()
    _write_materials_and_works_sheet(wb, computed_rows, _hdr, sheet_title="Материалы и работы", ws=wb.active)
    _write_cutting_and_temper_sheet(wb, raw_rows, _hdr, sheet_title="Раскрой и закалка")
    wb.save(output_path)
    return output_path


def compute_cutting_work_order(raw_rows):
    """Наряд на нарезку: только стёкла собственного раскроя ('Наше').
    Припуск +1 мм к В и Ш добавляется ТОЛЬКО при наличии обработки (кромка или фацет)."""
    pretempered = get_pretempered_glasses()
    totals = {}
    for r in raw_rows or []:
        h = int(r.get("height_mm") or 0)
        w = int(r.get("width_mm") or 0)
        qty = int(r.get("qty") or 0)
        if h <= 0 or w <= 0 or qty <= 0:
            continue
        order_no = (r.get("order_no") or "").strip() or "—"
        ptype = r.get("packet_type") or "Простой"
        glasses = list(r.get("glasses") or [])
        tempers = [
            "" if g in pretempered else temper_kind(t)
            for g, t in zip(
                glasses,
                (list(r.get("tempers") or []) + [""] * len(glasses))[:len(glasses)],
            )
        ]
        facets = [
            (bool(f) and is_facet_eligible(g))
            for f, g in zip(
                (list(r.get("facets") or []) + [False] * len(glasses))[:len(glasses)],
                glasses,
            )
        ]
        edges = _normalize_edges(ptype, glasses, r.get("edges"))
        for g, kind, has_facet, has_edge in zip(glasses, tempers, facets, edges):
            if kind or g in pretempered:
                continue  # заказное закалённое стекло у нас не режется
            allowance = 1 if (has_edge or has_facet) else 0
            panes_marks = _triplex_panes(g) if (g in TRIPLEX_GLASSES and g not in READY_TRIPLEX) else (g,)
            for pane_mark in panes_marks:
                key = (pane_mark, h, w, allowance)
                t = totals.setdefault(key, {
                    "glass": pane_mark,
                    "base_height_mm": h,
                    "base_width_mm": w,
                    "allowance_mm": allowance,
                    "cut_height_mm": h + allowance,
                    "cut_width_mm": w + allowance,
                    "qty": 0,
                    "orders": set(),
                })
                t["qty"] += qty
                t["orders"].add(order_no)
    rows = sorted(totals.values(), key=lambda x: (x["glass"], x["cut_height_mm"], x["cut_width_mm"], -x["allowance_mm"]))
    for t in rows:
        t["area_m2"] = round((t["cut_height_mm"] / 1000.0) * (t["cut_width_mm"] / 1000.0) * t["qty"], 3)
        t["orders"] = ", ".join(sorted(t["orders"]))
    return rows


def compute_edge_facet_work_order(raw_rows):
    """Наряд на фацет и кромку: учитывает обязательную кромку на ППЖ и выбранные кромку/фацет на простых."""
    pretempered = get_pretempered_glasses()
    totals = {}
    for r in raw_rows or []:
        h = int(r.get("height_mm") or 0)
        w = int(r.get("width_mm") or 0)
        qty = int(r.get("qty") or 0)
        if h <= 0 or w <= 0 or qty <= 0:
            continue
        order_no = (r.get("order_no") or "").strip() or "—"
        ptype = r.get("packet_type") or "Простой"
        glasses = list(r.get("glasses") or [])
        facets = [
            (bool(f) and is_facet_eligible(g))
            for f, g in zip(
                (list(r.get("facets") or []) + [False] * len(glasses))[:len(glasses)],
                glasses,
            )
        ]
        edges = _normalize_edges(ptype, glasses, r.get("edges"))
        for g, has_facet, has_edge in zip(glasses, facets, edges):
            procs = []
            if has_facet:
                procs.append("Фацет")
            if has_edge:
                procs.append("Кромка")
            if not procs:
                continue
            panes_marks = _triplex_panes(g) if (g in TRIPLEX_GLASSES and g not in READY_TRIPLEX) else (g,)
            for proc in procs:
                for pane_mark in panes_marks:
                    key = (proc, pane_mark, h, w)
                    t = totals.setdefault(key, {
                        "process": proc,
                        "glass": pane_mark,
                        "height_mm": h,
                        "width_mm": w,
                        "qty": 0,
                        "orders": set(),
                    })
                    t["qty"] += qty
                    t["orders"].add(order_no)
    proc_order = {"Фацет": 0, "Кромка": 1}
    rows = sorted(totals.values(), key=lambda x: (proc_order.get(x["process"], 9), x["glass"], x["height_mm"], x["width_mm"]))
    for t in rows:
        t["perim_m"] = round(2.0 * (t["height_mm"] + t["width_mm"]) / 1000.0 * t["qty"], 2)
        t["orders"] = ", ".join(sorted(t["orders"]))
    return rows


def _configure_a4_work_order_sheet(ws):
    """Настраивает лист Excel для крупной печати на листе А4 (альбомная, по ширине в 1 страницу)."""
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = 0.25
    ws.page_margins.right = 0.25
    ws.page_margins.top = 0.35
    ws.page_margins.bottom = 0.35
    ws.page_margins.header = 0.15
    ws.page_margins.footer = 0.15


def generate_work_orders_excel(raw_rows, orders_label=None, output_filename=None):
    """Единый файл производственных нарядов (3 листа, формат печати А4, крупный шрифт):
    1) Наряд на сборку (характеристики и кол-во)
    2) Наряд на нарезку (стёкла собственного раскроя; +1 мм только при кромке/фацете)
    3) Фацет и кромка (вид обработки, кол-во и размеры по стёклам)
    """
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    if output_filename is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"Наряды_в_производство_{ts}.xlsx"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    computed_rows, _ = compute_rows(raw_rows)
    _hdr = orders_header_text(computed_rows) + (f"  ·  {orders_label}" if orders_label else "")
    _ts_str = datetime.now().strftime("%d.%m.%Y %H:%M")

    wb = Workbook()

    # --- Лист 1: Наряд на сборку ---
    ws1 = wb.active
    ws1.title = "Наряд на сборку"
    _configure_a4_work_order_sheet(ws1)
    ws1["A1"] = "НАРЯД ДЛЯ СБОРЩИКОВ (ОБЩИЙ СПИСОК)"
    ws1["A1"].font = Font(bold=True, size=20)
    ws1.row_dimensions[1].height = 30
    ws1["A2"] = _hdr
    ws1["A2"].font = Font(bold=True, size=14)
    ws1.row_dimensions[2].height = 22
    ws1["A3"] = f"Позиций: {len(computed_rows)}  |  Сформировано: {_ts_str}"
    ws1["A3"].font = Font(size=12, italic=True, color="444444")
    ws1.row_dimensions[3].height = 20

    h1_row = 5
    h1_cols = ["№ поз", "№ заказа", "Тип изделия", "Формула / характеристики",
               "Толщ., мм", "Высота, мм", "Ширина, мм", "Кол-во, шт",
               "Площадь, м²", "Нестанд.", "Примечание"]
    ws1.row_dimensions[h1_row].height = 38
    for ci, title in enumerate(h1_cols, start=1):
        c = ws1.cell(row=h1_row, column=ci, value=title)
        c.font = Font(bold=True, size=13)
        c.fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
        c.border = _BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    film_types_map = get_triplex_film_types()
    gels_map = get_fire_gels()
    r1 = h1_row + 1
    tot_qty1, tot_area1 = 0, 0.0
    for d in computed_rows:
        pt = d.get("packet_type") or "Простой"
        specs = []
        if pt == "Противопожарный":
            gel_key = normalize_fire_gel(d.get("gel_type"))
            gel_lbl = (gels_map.get(gel_key) or {}).get("label")
            if gel_lbl:
                specs.append(gel_lbl)
        glasses = d.get("glasses") or []
        fts = d.get("film_types") or []
        for idx_g, g in enumerate(glasses):
            if g in TRIPLEX_GLASSES and g not in READY_TRIPLEX:
                ft = fts[idx_g] if idx_g < len(fts) else TRIPLEX_FILM_TYPE_DEFAULT
                fl_lbl = (film_types_map.get(ft) or {}).get("label")
                if fl_lbl and fl_lbl not in specs:
                    specs.append(f"плёнка: {fl_lbl}")
        if d.get("note"):
            specs.append(str(d["note"]))
        note_str = "; ".join(specs)

        qty_i = int(d.get("qty") or 0)
        sum_area = round(float(d.get("sum_area") or 0), 3)
        tot_qty1 += qty_i
        tot_area1 += sum_area

        vals = [
            d.get("poz"),
            d.get("order_no") or "—",
            pt,
            d.get("filling") or "",
            d.get("thickness_mm") or "",
            int(d.get("height_mm") or 0),
            int(d.get("width_mm") or 0),
            qty_i,
            sum_area,
            "X" if d.get("nonstd") else "",
            note_str,
        ]
        formula_len = len(str(vals[3]))
        note_len = len(note_str)
        ws1.row_dimensions[r1].height = max(32, 22 * max(1, (formula_len // 32) + 1, (note_len // 26) + 1))
        for ci, v in enumerate(vals, start=1):
            cell = ws1.cell(row=r1, column=ci, value=v)
            cell.border = _BORDER
            cell.font = Font(size=(15 if ci in (4, 6, 7, 8) else 14), bold=(ci in (4, 6, 7, 8)))
            if ci in (1, 2, 5, 6, 7, 8, 10):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif ci == 9:
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        r1 += 1

    ws1.row_dimensions[r1].height = 34
    ws1.cell(row=r1, column=1, value="ИТОГО").font = Font(bold=True, size=15)
    c_q1 = ws1.cell(row=r1, column=8, value=tot_qty1)
    c_q1.font = Font(bold=True, size=16)
    c_q1.alignment = Alignment(horizontal="center", vertical="center")
    c_a1 = ws1.cell(row=r1, column=9, value=round(tot_area1, 3))
    c_a1.font = Font(bold=True, size=15)
    c_a1.alignment = Alignment(horizontal="right", vertical="center")
    for col, wd in zip("ABCDEFGHIJK", [9, 15, 22, 42, 12, 14, 14, 14, 16, 11, 34]):
        ws1.column_dimensions[col].width = wd

    # --- Лист 2: Наряд на нарезку (+1 мм только при кромке/фацете) ---
    cutting_rows = compute_cutting_work_order(raw_rows)
    ws2 = wb.create_sheet("Наряд на нарезку")
    _configure_a4_work_order_sheet(ws2)
    ws2["A1"] = "НАРЯД НА НАРЕЗКУ СТЕКЛА"
    ws2["A1"].font = Font(bold=True, size=20)
    ws2.row_dimensions[1].height = 30
    ws2["A2"] = _hdr
    ws2["A2"].font = Font(bold=True, size=14)
    ws2.row_dimensions[2].height = 22
    ws2["A3"] = ("Только стёкла собственного раскроя. Припуск +1 мм по В и Ш добавлен только при наличии кромки или фацета.")
    ws2["A3"].font = Font(size=12, italic=True, color="444444")
    ws2.row_dimensions[3].height = 20

    h2_row = 5
    h2_cols = ["Марка стекла", "Чистый размер В×Ш, мм", "Припуск",
               "Высота резки, мм", "Ширина резки, мм", "Кол-во стёкол, шт", "Площадь резки, м²", "Заказы"]
    ws2.row_dimensions[h2_row].height = 38
    for ci, title in enumerate(h2_cols, start=1):
        c = ws2.cell(row=h2_row, column=ci, value=title)
        c.font = Font(bold=True, size=13)
        c.fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
        c.border = _BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    r2 = h2_row + 1
    tot_qty2, tot_area2 = 0, 0.0
    if not cutting_rows:
        ws2.cell(row=r2, column=1, value="Нет стёкол для собственной нарезки").font = Font(italic=True, size=14)
        ws2.row_dimensions[r2].height = 30
        r2 += 1
    else:
        for t in cutting_rows:
            ws2.row_dimensions[r2].height = 32
            vals = [
                t["glass"],
                f"{t['base_height_mm']}×{t['base_width_mm']}",
                ("+1 мм" if t["allowance_mm"] else "без прип."),
                t["cut_height_mm"],
                t["cut_width_mm"],
                t["qty"],
                t["area_m2"],
                t["orders"],
            ]
            for ci, v in enumerate(vals, start=1):
                cell = ws2.cell(row=r2, column=ci, value=v)
                cell.border = _BORDER
                cell.font = Font(size=(16 if ci in (1, 4, 5, 6) else 14), bold=(ci in (1, 4, 5, 6)))
                if ci in (2, 3, 4, 5, 6):
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif ci == 7:
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            tot_qty2 += t["qty"]
            tot_area2 += t["area_m2"]
            r2 += 1
        ws2.row_dimensions[r2].height = 34
        ws2.cell(row=r2, column=1, value="ИТОГО").font = Font(bold=True, size=15)
        c_q2 = ws2.cell(row=r2, column=6, value=tot_qty2)
        c_q2.font = Font(bold=True, size=16)
        c_q2.alignment = Alignment(horizontal="center", vertical="center")
        c_a2 = ws2.cell(row=r2, column=7, value=round(tot_area2, 3))
        c_a2.font = Font(bold=True, size=15)
        c_a2.alignment = Alignment(horizontal="right", vertical="center")
    for col, wd in zip("ABCDEFGH", [24, 24, 14, 20, 20, 20, 20, 26]):
        ws2.column_dimensions[col].width = wd

    # --- Лист 3: Фацет и кромка ---
    edge_rows = compute_edge_facet_work_order(raw_rows)
    ws3 = wb.create_sheet("Фацет и кромка")
    _configure_a4_work_order_sheet(ws3)
    ws3["A1"] = "НАРЯД НА ФАЦЕТ И КРОМКУ"
    ws3["A1"].font = Font(bold=True, size=20)
    ws3.row_dimensions[1].height = 30
    ws3["A2"] = _hdr
    ws3["A2"].font = Font(bold=True, size=14)
    ws3.row_dimensions[2].height = 22
    ws3["A3"] = ("Указание вида обработки (Фацет / Кромка), марки стекла, размеров и количества стёкол.")
    ws3["A3"].font = Font(size=12, italic=True, color="444444")
    ws3.row_dimensions[3].height = 20

    h3_row = 5
    h3_cols = ["Вид обработки", "Марка стекла", "Высота, мм", "Ширина, мм",
               "Кол-во стёкол, шт", "Периметр, пог.м", "Заказы"]
    ws3.row_dimensions[h3_row].height = 38
    for ci, title in enumerate(h3_cols, start=1):
        c = ws3.cell(row=h3_row, column=ci, value=title)
        c.font = Font(bold=True, size=13)
        c.fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
        c.border = _BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    r3 = h3_row + 1
    tot_qty3, tot_perim3 = 0, 0.0
    if not edge_rows:
        ws3.cell(row=r3, column=1, value="Нет стёкол для обработки").font = Font(italic=True, size=14)
        ws3.row_dimensions[r3].height = 30
        r3 += 1
    else:
        for t in edge_rows:
            ws3.row_dimensions[r3].height = 32
            vals = [
                t["process"],
                t["glass"],
                t["height_mm"],
                t["width_mm"],
                t["qty"],
                t["perim_m"],
                t["orders"],
            ]
            for ci, v in enumerate(vals, start=1):
                cell = ws3.cell(row=r3, column=ci, value=v)
                cell.border = _BORDER
                cell.font = Font(size=(16 if ci in (1, 2, 3, 4, 5) else 14), bold=(ci in (1, 3, 4, 5)))
                if ci in (3, 4, 5):
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                elif ci == 6:
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            tot_qty3 += t["qty"]
            tot_perim3 += t["perim_m"]
            r3 += 1
        ws3.row_dimensions[r3].height = 34
        ws3.cell(row=r3, column=1, value="ИТОГО").font = Font(bold=True, size=15)
        c_q3 = ws3.cell(row=r3, column=5, value=tot_qty3)
        c_q3.font = Font(bold=True, size=16)
        c_q3.alignment = Alignment(horizontal="center", vertical="center")
        c_p3 = ws3.cell(row=r3, column=6, value=round(tot_perim3, 2))
        c_p3.font = Font(bold=True, size=15)
        c_p3.alignment = Alignment(horizontal="right", vertical="center")
    for col, wd in zip("ABCDEFG", [20, 24, 16, 16, 20, 20, 26]):
        ws3.column_dimensions[col].width = wd

    wb.save(output_path)
    return output_path


def generate_steklo_report_excel(order_no, raw_rows, nonstd_by_filling=None, output_filename=None,
                                 combined_batch=False):
    """«Отчёт по заполнениям» → путь к .xlsx. combined_batch=True — себестоимость
    раскроя+печи в каждой строке заменена на её долю от совместной партии
    заказа целиком (см. compute_combined_batch_savings/apply_combined_batch,
    решение пользователя 2026-09-23) — чтобы выгруженный файл совпадал с тем,
    что видно на экране при включённом переключателе «Заказ делается одной
    партией»."""
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    if output_filename is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe = "".join(c for c in str(order_no) if c.isalnum() or c in "-_") or "без-номера"
        output_filename = f"Отчёт_по_заполнениям_{safe}_{ts}.xlsx"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    rows, by_filling = compute_rows(raw_rows, nonstd_by_filling)
    if combined_batch:
        rows = apply_combined_batch(rows, compute_combined_batch_savings(raw_rows))

    wb = Workbook()
    ws = wb.active
    ws.title = "Отчёт по заполнениям"
    _configure_a4_work_order_sheet(ws)
    ncols = len(COLUMNS)

    ws.merge_cells(f"A1:{get_column_letter(ncols)}1")
    ws["A1"] = "ОТЧЁТ ПО ЗАПОЛНЕНИЯМ И СЕБЕСТОИМОСТИ"
    ws["A1"].font = Font(bold=True, size=15, color="1F4E78")
    ws["A1"].alignment = Alignment(horizontal="center")
    ws.row_dimensions[1].height = 24
    ws["A2"] = orders_header_text(rows, fallback=order_no)
    ws["A2"].font = Font(bold=True, size=11)
    hr = 3
    note_text = orders_note_text(rows)
    if note_text:
        ws.merge_cells(f"A{hr}:{get_column_letter(ncols)}{hr}")
        ws[f"A{hr}"] = note_text
        ws[f"A{hr}"].font = Font(italic=True, size=10)
        hr += 1
    if combined_batch:
        ws.merge_cells(f"A{hr}:{get_column_letter(ncols)}{hr}")
        ws[f"A{hr}"] = ("📦 Себестоимость раскроя стекла и печи триплекса ниже — ПАРТИЕЙ (заказ "
                    "целиком, площадная оценка), не по каждой позиции отдельно. Лист "
                    "«Калькуляция себестоимости» — по-прежнему базовый расчёт по каждой "
                    "позиции (для сверки формул), с ним эта таблица теперь не совпадает "
                    "по статьям «Раскрой стекла»/«Печь триплекса».")
        ws[f"A{hr}"].font = Font(italic=True, size=9, color="1155CC")
        hr += 1
    hr += 1

    hdr_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    ws.row_dimensions[hr].height = 28
    for col, title in enumerate(COLUMNS, start=1):
        c = ws.cell(row=hr, column=col, value=title)
        c.font = Font(bold=True, size=10, color="FFFFFF")
        c.fill = hdr_fill
        c.border = _BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    _area_c, _sum_c = _COL["Площадь"], _COL["Сумм.площ."]
    _cm2_c, _cunit_c, _csum_c = _COL["Себест., ₽/м²"], _COL["Себест., ₽/изд."], _COL["Себест., ₽"]
    _mkp_c, _price_c = _COL["Наценка, %"], _COL["Цена с наценкой, ₽"]
    _money = {_cm2_c, _cunit_c, _csum_c, _price_c}
    _center = {_COL["№ поз"], _COL["№ заказа"], _COL["Нестанд."], _COL["Высота"], _COL["Ширина"],
               _COL["Кол-во"], _mkp_c}
    r = hr + 1
    cost_total = 0.0
    price_total = 0.0
    have_all_cost = True
    for d in rows:
        c_m2 = d.get("cost_m2")
        c_unit = d.get("cost_unit")
        c_sum = d.get("cost_sum")
        known = d.get("cost_m2_known") or 0.0
        unit_known = d.get("cost_unit_known") or 0.0
        mkp = d.get("markup_pct") or 0
        pwm = d.get("price_with_markup")
        if c_sum is None:
            have_all_cost = False
            m2_cell = f"~{known:.0f} (неполн.)" if known else "нет данных"
            unit_cell = f"~{unit_known:.0f} (неполн.)" if unit_known else "нет данных"
            sum_cell = "см. «Калькуляция себестоимости»"
            price_cell = f"~{pwm}" if pwm else "—"
        else:
            cost_total += c_sum
            if pwm:
                price_total += pwm
            m2_cell, unit_cell, sum_cell, price_cell = c_m2, c_unit, c_sum, (pwm if pwm else c_sum)
        filling_cell = d["filling"]
        if d.get("packet_type") == "Противопожарный":
            filling_cell += " (противопожарный)"
        vals = [d["poz"], d.get("order_no") or "—", filling_cell, d["nonstd"], d["height_mm"],
                d["width_mm"], d["area"], d["qty"], d["sum_area"],
                m2_cell, unit_cell, sum_cell, (f"{mkp:g}" if mkp else "—"), price_cell]
        for col, v in enumerate(vals, start=1):
            c = ws.cell(row=r, column=col, value=v)
            c.border = _BORDER
            c.font = Font(size=10)
            if col in (_area_c, _sum_c):
                c.number_format = "0.000"
            if col in (_cm2_c, _cunit_c) and isinstance(v, (int, float)):
                c.number_format = "#,##0.00"
            elif col in _money and isinstance(v, (int, float)):
                c.number_format = "#,##0"
            if col in _center:
                c.alignment = Alignment(horizontal="center")
        r += 1

    r += 1
    ws.cell(row=r, column=1, value=f"Итого — {orders_header_text(rows, fallback=order_no)}"
            ).font = Font(bold=True, size=10)
    r += 1
    for filling, total in by_filling.items():
        ws.cell(row=r, column=1, value=f"Итого по {filling}").font = Font(bold=True, size=10)
        for col in range(1, ncols + 1):
            ws.cell(row=r, column=col).border = _BORDER
        tc = ws.cell(row=r, column=_sum_c, value=round(total, 3))
        tc.font = Font(bold=True, size=10)
        tc.number_format = "0.000"
        r += 1

    # себестоимость по заказу
    r += 1
    label = ("Себестоимость по заказу, ₽"
             if have_all_cost else
             "Себестоимость по полностью просчитанным позициям, ₽")
    ws.cell(row=r, column=1, value=label).font = Font(bold=True, size=10)
    mc = ws.cell(row=r, column=_csum_c, value=int(round(cost_total)))
    mc.font = Font(bold=True, size=10)
    mc.number_format = "#,##0"
    # цена с наценкой по заказу
    r += 1
    ws.cell(row=r, column=1, value="Цена с наценкой по заказу, ₽").font = Font(bold=True, size=10)
    pc = ws.cell(row=r, column=_price_c, value=int(round(price_total)))
    pc.font = Font(bold=True, size=10)
    pc.number_format = "#,##0"

    # чего не хватает по позициям без полной себестоимости
    missing = [d for d in rows if d.get("cost_m2") is None]
    if missing:
        r += 2
        ws.cell(row=r, column=1,
                value="Неполная себестоимость — нет цены на:").font = Font(bold=True, size=10)
        for d in missing:
            r += 1
            ws.cell(row=r, column=1,
                    value=f"поз. {d['poz']}  {d['filling']}: "
                          f"{d.get('cost_note') or 'нет данных'}").font = Font(size=10)

    for col, wd in {"№ поз": 7, "Заполнение": 34, "Нестанд.": 10, "Высота": 9, "Ширина": 9,
                    "Площадь": 10, "Кол-во": 8, "Сумм.площ.": 11,
                    "Себест., ₽/м²": 16, "Себест., ₽/изд.": 16, "Себест., ₽": 22,
                    "Наценка, %": 11, "Цена с наценкой, ₽": 20}.items():
        ws.column_dimensions[get_column_letter(_COL[col])].width = wd

    _hdr_text = orders_header_text(rows, fallback=order_no)
    _write_materials_and_works_sheet(wb, rows, _hdr_text, sheet_title="Материалы и работы")
    _write_cutting_and_temper_sheet(wb, raw_rows, _hdr_text, sheet_title="Раскрой и закалка")
    _write_cost_sheet(wb, rows)
    _write_raw_data_sheet(wb, raw_rows)
    wb.save(output_path)
    return output_path


RAW_DATA_SHEET_NAME = "_raw_data"


def _write_raw_data_sheet(wb, raw_rows):
    """Скрытый лист с точной копией raw_rows (по одной позиции = одна строка,
    JSON в колонке B) — «страховка от потери заказа» уровня самого отчёта
    (решение пользователя 2026-09-23: «чтобы я заново его не забивал»). При
    повторном импорте ЭТОГО ЖЕ файла через import_report_xlsx() позиции
    восстанавливаются ТОЧНО — без разбора человекочитаемого листа
    «Калькуляция себестоимости» (тот разбор — только резервный путь для
    файлов, сформированных ДО этого изменения, см. import_report_xlsx)."""
    ws = wb.create_sheet(RAW_DATA_SHEET_NAME)
    ws["A1"], ws["B1"] = "poz", "raw_json"
    poz = 0
    for r in raw_rows or []:
        # ТА ЖЕ фильтрация невалидных строк, что в compute_rows() — иначе, если
        # raw_rows содержит пропущенные там строки (пустая формула/нулевые
        # габариты), нумерация «№ поз» здесь разъедется с видимым листом 1.
        filling = (r.get("filling") or "").strip()
        h, w = _num(r.get("height_mm")), _num(r.get("width_mm"))
        qty = _num(r.get("qty"), 0)
        if not filling or h <= 0 or w <= 0 or qty <= 0:
            continue
        poz += 1
        ws.cell(row=poz + 1, column=1, value=poz)
        ws.cell(row=poz + 1, column=2, value=json.dumps(r, ensure_ascii=False, default=str))
    ws.sheet_state = "hidden"


def _write_cost_sheet(wb, rows):
    """Лист «Калькуляция себестоимости»: по одному блоку на каждую позицию
    (заполнение + размер + партия) — подробный расчёт расхода материалов и стоимости
    как НА 1 ИЗДЕЛИЕ, так и НА ВСЮ ПАРТИЮ (решение 2026-11-24: понятный расход и
    прозрачное сведение сумм по колонкам)."""
    ws = wb.create_sheet("Калькуляция себестоимости")
    widths = {"A": 44, "B": 8, "C": 14, "D": 15, "E": 17, "F": 18, "G": 18}
    for col, wd in widths.items():
        ws.column_dimensions[col].width = wd
    ws["A1"] = "Калькуляция себестоимости: подробный расчёт на 1 шт. и на партию (без НДС)"
    ws["A1"].font = Font(bold=True, size=12)

    r = 3
    for d in rows:
        bd = d.get("cost_bd") or {}
        mk = bd.get("model_key")
        _q = d.get("qty") or 1
        _area = bd.get("area_m2", 0)
        _tot_area = _area * _q
        title = (f"Позиция №{d.get('poz', '—')}: {d['filling']}   —   {d['width_mm']}×{d['height_mm']} мм "
                 f"({_area:.3f} м²)   —   {mk or 'тип не определён'}  ·  Партия: {_q} шт. ({_tot_area:.3f} м²)")
        ws.cell(row=r, column=1, value=title).font = Font(bold=True, size=11)
        r += 1
        if not bd.get("lines"):
            ws.cell(row=r, column=1,
                    value=("; ".join(bd.get("missing") or []) or "нет данных")).font = Font(
                        size=10, italic=True)
            r += 2
            continue

        headers = ["Статья затрат", "Ед.", "Цена/тариф, ₽", "Расход на 1 шт.",
                   "Сумма на 1 шт., ₽", f"Расход на партию ({_q} шт.)", "Сумма на партию, ₽"]
        for h_i, h_title in enumerate(headers, start=1):
            c = ws.cell(row=r, column=h_i, value=h_title)
            c.font = Font(bold=True, size=10)
            c.border = _BORDER
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        r += 1

        for ln in bd["lines"]:
            pu = ln.get("per_unit", True)
            qv = ln.get("qty")
            sv = ln.get("sum")
            if pu:
                qu = qv
                su = sv
                qb = round(qv * _q, 3) if qv is not None else None
                sb = round(sv * _q, 2) if sv is not None else None
            else:
                qb = qv
                sb = sv
                qu = round(qv / _q, 4) if qv is not None and _q else None
                su = round(sv / _q, 2) if sv is not None and _q else None

            ws.cell(row=r, column=1, value=ln["name"]).border = _BORDER
            ws.cell(row=r, column=2, value=ln["unit"]).border = _BORDER
            ws.cell(row=r, column=2).alignment = Alignment(horizontal="center")

            pv = ws.cell(row=r, column=3,
                         value=(ln["price"] if ln["price"] is not None
                                else ("нет цены" if not ln["priced"] else "")))
            pv.border = _BORDER
            if isinstance(pv.value, (int, float)):
                pv.number_format = "#,##0.00"
            else:
                pv.alignment = Alignment(horizontal="center")
                if not ln["priced"]:
                    pv.font = Font(size=10, bold=True, color="B00000")

            # Расход на 1 шт
            c_qu = ws.cell(row=r, column=4, value=(qu if qu is not None else ""))
            c_qu.border = _BORDER
            if isinstance(qu, (int, float)):
                c_qu.number_format = "0.000" if isinstance(qu, float) else "#,##0"
                c_qu.alignment = Alignment(horizontal="right")
            else:
                c_qu.alignment = Alignment(horizontal="center")

            # Сумма на 1 шт
            c_su = ws.cell(row=r, column=5, value=(su if su is not None else "—"))
            c_su.border = _BORDER
            if isinstance(su, (int, float)):
                c_su.number_format = "#,##0.00"
                c_su.alignment = Alignment(horizontal="right")
            else:
                c_su.alignment = Alignment(horizontal="center")

            # Расход на партию
            c_qb = ws.cell(row=r, column=6, value=(qb if qb is not None else ""))
            c_qb.border = _BORDER
            if isinstance(qb, (int, float)):
                c_qb.number_format = "0.000" if isinstance(qb, float) else "#,##0"
                c_qb.alignment = Alignment(horizontal="right")
            else:
                c_qb.alignment = Alignment(horizontal="center")

            # Сумма на партию
            c_sb = ws.cell(row=r, column=7, value=(sb if sb is not None else "—"))
            c_sb.border = _BORDER
            if isinstance(sb, (int, float)):
                c_sb.number_format = "#,##0.00"
                c_sb.alignment = Alignment(horizontal="right")
            else:
                c_sb.alignment = Alignment(horizontal="center")

            r += 1

        # Строка ИТОГО
        tc = ws.cell(row=r, column=1, value=f"ИТОГО себестоимость ({_q} шт.), ₽")
        tc.font = Font(bold=True, size=10)
        tc.border = _BORDER
        for col in (2, 3, 4, 6):
            ws.cell(row=r, column=col).border = _BORDER

        _uc = bd.get("unit_cost") if bd.get("unit_cost") is not None else bd.get("unit_cost_known", 0)
        _rc = bd.get("row_cost") if bd.get("row_cost") is not None else bd.get("row_cost_known", 0)
        _m2 = bd.get("cost_m2") or bd.get("cost_m2_known", 0)

        # Итог на 1 шт
        iv_u = ws.cell(row=r, column=5, value=_uc)
        iv_u.font = Font(bold=True, size=10)
        iv_u.border = _BORDER
        if isinstance(_uc, (int, float)):
            iv_u.number_format = "#,##0.00"

        # Итог на партию
        iv_b = ws.cell(row=r, column=7, value=_rc)
        iv_b.font = Font(bold=True, size=10)
        iv_b.border = _BORDER
        if isinstance(_rc, (int, float)):
            iv_b.number_format = "#,##0.00"

        r += 1
        ws.cell(row=r, column=1,
                value=f"В пересчёте: {_uc:,.2f} ₽/изд.  ·  {_m2:,.2f} ₽/м²  "
                      f"(себестоимость партии {_q} шт. = {_rc:,.0f} ₽)").font = Font(
                    size=9, italic=True)
        r += 1
        if bd.get("missing"):
            ws.cell(row=r, column=1,
                    value="⚠️ нет цены на: " + "; ".join(bd["missing"])).font = Font(
                        size=9, italic=True, color="B00000")
            r += 1
        r += 1


_CHECK_SAMPLES = [
    ("Противопожарный", ["5М1", "5М1"], ["16"], [False, False], [None, None], [None, None], 1000, 1000, 1),
    ("Простой", ["4М1", "4М1"], ["10 ПВХ"], [False, False], [None, None], [None, None], 1000, 1000, 1),
    ("Простой", ["4М1", "4М1"], ["10 ПВХ"], [False, False], [None, None], [None, None], 500, 400, 1),
    ("Простой", ["4 comfort gray", "4М1", "4М1"], ["10 ПВХ", "10 ПВХ"], [False] * 3, [None] * 3, [None] * 3,
     1200, 900, 1),
    ("Простой", ["4.1.4", "4М1"], ["10 ПВХ"], [True, False], [None, None], [None, None],
     1750, 750, 14),   # пример: 14 шт → 2 закладки
    ("Простой", ["4.1.4", "4М1"], ["10 ПВХ"], [False, False], [None, None], [None, None],
     1400, 1000, 1),  # пример: отход плёнки 400 мм
    (TRIPLEX_ONLY_TYPE, ["4.1.4"], [], [False], [None], [None], 1200, 700, 6),   # триплекс отдельно (без стеклопакета)
    (TRIPLEX_ONLY_TYPE, ["3.1.3"], [], [False], [None], [None], 1000, 800, 4),   # готовый триплекс отдельно
    ("Простой", ["4М1", "4М1"], ["10 ПВХ"], ["energy", "regular"], [1825.0, None], [None, None],
     1000, 1000, 1),  # пример: энергозакалка с ручной ценой + обычная закалка по справочнику
    ("Простой", ["4.1.4", "4М1"], ["10 ПВХ"], ["energy", ""], [1825.0, None], [1116.0, None],
     1000, 1000, 1),  # пример: сборный триплекс, обе цены закалки вписаны вручную (лист 1 и лист 2)
]



def generate_cost_check_excel(raw_rows=None, order_no="—", output_filename=None):
    """Проверочная выгрузка себестоимости: по каждой позиции — построчно
    статья / формула / подстановка чисел / кол-во / цена / сумма и итог с
    формулой. raw_rows — как для compute_rows (filling, packet_type, glasses,
    spacers, tempers, width_mm/height_mm, qty); None → встроенный набор примеров."""
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    if output_filename is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"Себестоимость_проверка_формул_{ts}.xlsx"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    if raw_rows:
        items = []
        for r in raw_rows:
            gl = list(r.get("glasses") or [])
            items.append((r.get("packet_type") or "Простой", gl,
                          list(r.get("spacers") or []),
                          list(r.get("tempers") or [""] * len(gl)),
                          list(r.get("temper_prices") or [None] * len(gl)),
                          list(r.get("temper_prices2") or [None] * len(gl)),
                          int(r.get("width_mm") or 1000), int(r.get("height_mm") or 1000),
                          int(r.get("qty") or 1),
                          list(r.get("film_types") or [TRIPLEX_FILM_TYPE_DEFAULT] * len(gl)),
                          (r.get("order_no") or "").strip(),
                          list(r.get("facets") or [False] * len(gl)),
                          r.get("edges")))
    else:
        items = [t + ([TRIPLEX_FILM_TYPE_DEFAULT] * len(t[1]), "", [False] * len(t[1]), None) for t in _CHECK_SAMPLES]

    wb = Workbook()
    ws = wb.active
    ws.title = "Проверка формул"
    for col, wd in {"A": 40, "B": 44, "C": 60, "D": 11, "E": 11, "F": 12}.items():
        ws.column_dimensions[col].width = wd

    ws["A1"] = f"Себестоимость — проверка формул расчёта. {orders_header_text(raw_rows or [], fallback=order_no)}"
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = ("Периметр пакета Pп = 2·(Ш+В);  периметр рамки Pр = 2·((Ш−10)+(В−10)).  "
               "Все суммы — ₽ на 1 изделие, без НДС и наценки.")
    ws["A2"].font = Font(size=9, italic=True)

    r = 4
    for pt, gl, sp, tp, tpz, tpz2, w, h, q, ftl, item_order_no, fct, edg in items:
        bd = cost_breakdown(pt, gl, sp, w, h, tempers=tp, temper_prices=tpz, temper_prices2=tpz2,
                            qty=q, film_types=ftl, facets=fct, edges=edg)
        title = (f"{'-'.join(gl)}  |  дистанции {', '.join(sp) or '—'}  |  {w}×{h} мм  "
                 f"({bd.get('area_m2', 0):.3f} м²)  ×{q} шт  |  "
                 f"{bd.get('model_key') or '— тип не определён'}"
                 + (f"  |  № заказа {item_order_no}" if item_order_no else ""))
        ws.cell(row=r, column=1, value=title).font = Font(bold=True, size=11)
        r += 1
        if not bd.get("lines"):
            ws.cell(row=r, column=1,
                    value="; ".join(bd.get("missing") or []) or "нет данных").font = Font(
                        size=10, italic=True, color="B00000")
            r += 2
            continue
        for ci, cname in enumerate(["Статья", "Формула", "Подстановка чисел",
                                    "Кол-во", "Цена, ₽", "Сумма, ₽"], start=1):
            c = ws.cell(row=r, column=ci, value=cname)
            c.font = Font(bold=True, size=10)
            c.border = _BORDER
            c.alignment = Alignment(horizontal="center", wrap_text=True)
        r += 1
        for ln in bd["lines"]:
            vals = [ln["name"], ln.get("formula", ""), ln.get("subst", ""),
                    (ln["qty"] if ln["qty"] is not None else ""),
                    (ln["price"] if isinstance(ln["price"], (int, float)) else
                     ("нет цены" if not ln["priced"] else "")),
                    (ln["sum"] if ln["sum"] is not None else "—")]
            for ci, v in enumerate(vals, start=1):
                c = ws.cell(row=r, column=ci, value=v)
                c.border = _BORDER
                c.font = Font(size=9)
                c.alignment = Alignment(wrap_text=True, vertical="top")
                if ci in (5, 6) and isinstance(v, (int, float)):
                    c.number_format = "#,##0.00"
                if ci == 5 and v == "нет цены":
                    c.font = Font(size=9, bold=True, color="B00000")
            r += 1
        # итог
        _q = bd.get("qty", 1)
        c = ws.cell(row=r, column=1,
                    value=(f"ИТОГО на позицию ({_q} шт), ₽" if _q > 1 or bd.get("batch_extra")
                           else "ИТОГО на 1 изделие, ₽"))
        c.font = Font(bold=True, size=10)
        c.border = _BORDER
        ws.cell(row=r, column=2, value="Σ материалов×кол-во + партия триплекса").font = Font(size=9)
        ws.cell(row=r, column=3, value=bd.get("itogo_subst", "")).font = Font(size=9)
        for ci in (2, 3, 4, 5):
            ws.cell(row=r, column=ci).border = _BORDER
        iv = ws.cell(row=r, column=6,
                     value=(bd["row_cost"] if bd.get("row_cost") is not None
                            else f"неполно: ~{bd.get('row_cost_known', 0):.2f}"))
        iv.font = Font(bold=True, size=10)
        iv.border = _BORDER
        if isinstance(iv.value, (int, float)):
            iv.number_format = "#,##0.00"
        r += 1
        m2 = bd.get("cost_m2") or bd.get("cost_m2_known", 0)
        uc = bd.get("unit_cost") if bd.get("unit_cost") is not None else bd.get("unit_cost_known", 0)
        ws.cell(row=r, column=1, value="на 1 изделие / на м²").font = Font(size=9, italic=True)
        ws.cell(row=r, column=3,
                value=f"{bd.get('row_cost_known', 0):.2f} ÷ {_q} шт = {uc:.2f} ₽/изд.  ·  "
                      f"÷ {bd.get('area_m2', 0):.3f} м² = {m2:.2f} ₽/м²"
                ).font = Font(size=9, italic=True)
        mc = ws.cell(row=r, column=6, value=round(uc, 2))
        mc.font = Font(size=9, italic=True)
        mc.number_format = "#,##0.00"
        r += 1
        if bd.get("missing"):
            ws.cell(row=r, column=1, value="нет цены на: " + "; ".join(bd["missing"])).font = Font(
                size=9, italic=True, color="B00000")
            r += 1
        r += 1

    wb.save(output_path)
    return output_path


def build_kp_items(rows):
    """rows — результат compute_rows() (себестоимость/наценка уже посчитаны).
    Строит позиции в формате, ожидаемом bdk_kp_generator.generate_bdk_kp_excel
    (kp_data['items'], calc_kind='steklo') — решение пользователя 2026-09-23:
    КП на стеклопакеты формируется ПО ФОРМЕ БДК — тем же генератором, что уже
    используется для входных/межкомнатных/ПП (см. bdk_kp_generator.py,
    _position_block: там для kind='steklo' себестоимость НЕ расшифровывается
    построчно, как и у 'pp' в смешанном КП — только одна строка на позицию,
    цена уже с наценкой).

    Позиция считается «неполной», если cost_sum is None (не для ВСЕХ
    составляющих есть цена — cost_breakdown это уже пометил в missing) —
    price_with_markup у compute_rows в этом случае всё равно НЕ None (там
    подставляется частичная row_cost_known как база), но это заведомо
    ЗАНИЖЕННАЯ цена, которую нельзя молча показать клиенту в КП. Такие позиции
    ПРОПУСКАЮТСЯ, их номера возвращаются вторым элементом — вызывающий UI-код
    должен предупредить пользователя, а не тихо потерять позицию.

    Позиции несут ещё и width_mm/height_mm/area_m2 (площадь 1 шт., та же
    точность в 3 знака, что у compute_rows — см. решение пользователя
    2026-09-23 «три знака в площади») — bdk_kp_generator раскладывает их по
    ОТДЕЛЬНЫМ колонкам таблицы (решение пользователя 2026-09-23: «нужно чтобы
    в кп отображалось отдельными столбцами — название, ширина, высота, кол-во,
    площадь 1 шт, площадь по строке, цена»), не встраивает в текст названия.

    Название позиции — «Триплекс {формула}» для отдельного триплекса
    (packet_type == TRIPLEX_ONLY_TYPE) и «Стеклопакет {формула}» для
    остальных (решение пользователя 2026-09-24: «если это триплекс, то и
    название триплекс писать, не стеклопакет»); никаких дополнительных
    пометок (⚠️ нестанд. и т.п.) в названии больше нет — та же просьба
    («в названии не писать нестандарт и другие пометки») — клиенту эта
    внутренняя маркировка не нужна, а габариты/кол-во и так в своих
    колонках. Для СБОРНОГО триплекса (не готового 3.1.3, тому плёнка не
    нужна — уже ламинирован поставщиком) к названию добавляется вид плёнки
    «матовая»/«глянцевая» (см. TRIPLEX_FILM_LOOK) — решение пользователя
    2026-10-06.

    Возвращает (items, missing_positions)."""
    items, missing_positions = [], []
    for r in rows:
        qty = r.get("qty") or 1
        if r.get("cost_sum") is None:
            missing_positions.append(r.get("poz"))
            continue
        price_total = r.get("price_with_markup") or 0
        unit_price = round(price_total / qty, 2) if qty else price_total
        is_triplex_pos = r.get("packet_type") == TRIPLEX_ONLY_TYPE
        is_glass_pos = r.get("packet_type") == GLASS_ONLY_TYPE
        kind_word = "Стекло" if is_glass_pos else ("Триплекс" if is_triplex_pos else "Стеклопакет")
        name = f"{kind_word} {r['filling']}"
        if is_triplex_pos:
            glasses = r.get("glasses") or []
            if glasses and is_assembled_triplex(glasses[0]):
                film_types = r.get("film_types") or []
                ft = film_types[0] if film_types else TRIPLEX_FILM_TYPE_DEFAULT
                look = get_triplex_film_look_map().get(ft)
                if look:
                    name += f" {look}"
        items.append({
            "calc_kind": "steklo", "custom_name": name,
            "quantity": qty, "selling_price": unit_price, "articles": {},
            "width_mm": r["width_mm"], "height_mm": r["height_mm"], "area_m2": r.get("area"),
        })
    return items, missing_positions


SALES_ORDER_JSON_FORMAT = "steklo_sales_order_v1"


def export_sales_order_json(order_no, items, note=None, author_name=None, output_filename=None):
    """Заказ стеклопакетов от продажника (см. app.py/steklo_sales_order_page) →
    .json — «страховка от потери заказа», решение пользователя 2026-09-14:
    файл прикладывается к комментарию/элементу в Bitrix24 (см.
    bitrix_sync.push_steklo_sales_order_to_spa), так что даже если запись в
    очереди `steklo_sales_orders` в БД потеряется/испортится — производство
    может скачать этот файл из Bitrix24 и восстановить заказ через
    import_sales_order_json + загрузку на странице «Калькулятор стеклопакета».
    JSON, а не Excel — потому что позиции содержат вложенные списки
    (glasses/spacers/tempers), которые нужно восстановить ТОЧНО как были для
    повторного счёта, а не только текстовую формулу «для человека» (та уже
    есть в самом заказе как filling)."""
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    if output_filename is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe = "".join(c for c in str(order_no) if c.isalnum() or c in "-_") or "без-номера"
        output_filename = f"Заказ_стеклопакетов_{safe}_{ts}.json"
    output_path = os.path.join(OUTPUT_DIR, output_filename)
    payload = {
        "format": SALES_ORDER_JSON_FORMAT,
        "order_no": order_no or "",
        "note": note or "",
        "author_name": author_name or "",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "items": [{
            "filling": it.get("filling", ""), "nonstd": bool(it.get("nonstd", False)),
            "height_mm": int(it.get("height_mm", 0)), "width_mm": int(it.get("width_mm", 0)),
            "qty": int(it.get("qty", 0)), "packet_type": it.get("packet_type"),
            "glasses": list(it.get("glasses") or []), "spacers": list(it.get("spacers") or []),
            "tempers": list(it.get("tempers") or []),
            "temper_prices": list(it.get("temper_prices") or []),
            "temper_prices2": list(it.get("temper_prices2") or []),
            "film_types": list(it.get("film_types") or []),
            "gel_type": it.get("gel_type"),
        } for it in items],
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return output_path


def import_sales_order_json(file_bytes_or_path):
    """Обратная к export_sales_order_json — читает файл (путь ИЛИ bytes, для
    st.file_uploader) и возвращает (order_no, note, items) для восстановления
    заказа в «Калькуляторе стеклопакета» (steklo_report_rows), если запись из
    очереди steklo_sales_orders потерялась. Бросает ValueError на неверный
    формат/повреждённый файл — вызывающий UI-код должен показать текст
    пользователю."""
    try:
        if isinstance(file_bytes_or_path, (bytes, bytearray)):
            payload = json.loads(file_bytes_or_path.decode("utf-8"))
        else:
            with open(file_bytes_or_path, "r", encoding="utf-8") as f:
                payload = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
        raise ValueError(f"Не удалось прочитать файл заказа: {e}")
    if not isinstance(payload, dict) or payload.get("format") != SALES_ORDER_JSON_FORMAT:
        raise ValueError("Это не файл заказа стеклопакетов (неверный формат).")
    items = payload.get("items") or []
    if not items:
        raise ValueError("В файле нет ни одной позиции заказа.")
    for it in items:
        if not it.get("filling") or it.get("height_mm", 0) <= 0 or it.get("width_mm", 0) <= 0 \
                or it.get("qty", 0) <= 0:
            raise ValueError("В файле есть позиция с пустой формулой или нулевыми габаритами/кол-вом.")
    return payload.get("order_no", ""), payload.get("note", ""), items


# --- Импорт уже сформированного «Отчёта по заполнениям» обратно в калькулятор
# --- решение пользователя 2026-09-23: «можешь сделать, чтобы я заново его не
# забивал» (прислал уже готовый .xlsx). Два пути восстановления:
#   1) Файл содержит скрытый лист RAW_DATA_SHEET_NAME (сформирован ПОСЛЕ
#      появления _write_raw_data_sheet выше) — точное восстановление из JSON,
#      без всякого угадывания.
#   2) Файл СТАРЫЙ (лист отсутствует, как у файла, с которым пришёл запрос) —
#      резервный разбор человекочитаемого листа «Калькуляция себестоимости»:
#      его строки статей строятся ФИКСИРОВАННЫМИ f-строками в cost_breakdown()
#      (см. блок «стекло/рамка/закалка/плёнка» там), поэтому распознаваемы
#      регулярками; марка стекла в «Стекло {g}»/«закалка стекла [{g}]…» —
#      буквально ключ GLASS_PRICE_M2, никаких сокращений/угадывания.
_COST_BLOCK_HEADER_RE = re.compile(
    r"^(?P<filling>.+?)\s*—\s*(?P<width>\d+)×(?P<height>\d+) мм, [\d.]+ м²\s*—\s*(?P<model>.+)$")
_GLASS_LINE_RE = re.compile(r"^Стекло (?P<mark>.+)$")
_FRAME_LINE_RE = re.compile(r"^Рамка (?P<width>\d+) мм \((?P<type>.+?)\)$")
_TEMPER_LINE_RE = re.compile(
    r"^закалка стекла \[(?P<mark>.+?)\]\s*\((?P<kind_label>[^,)]+)"
    r"(?:,\s*лист\s*(?P<pane>\d)/2)?\)(?P<manual> — цена вписана вручную)?$")
_FILM_LINE_RE = re.compile(r"^Плёнка триплекса (?P<label>.+?) \[партия \d+ шт\]$")
_KIND_LABEL_REV = {"обычная": "regular", "энергосберегающая": "energy"}
_MODEL_TO_PACKET_TYPE = {"Триплекс": TRIPLEX_ONLY_TYPE, "Стекло": GLASS_ONLY_TYPE,
                         "Противопожарный": "Противопожарный",
                         "Однокамерный": "Простой", "Двухкамерный": "Простой"}


def _parse_cost_sheet(ws):
    """Разбор листа «Калькуляция себестоимости» обратно в структуру заполнения
    (fallback-путь import_report_xlsx для файлов БЕЗ скрытого листа
    RAW_DATA_SHEET_NAME). Возвращает {(filling, width, height): {packet_type,
    glasses, spacers, tempers, temper_prices, temper_prices2, film_types}} —
    лист сам дедуплицирует блоки по этому ключу (см. _write_cost_sheet, seen),
    то же сопоставление используется для раскладки обратно на строки листа 1."""
    _film_label_rev = {meta["label"]: key for key, meta in get_triplex_film_types().items()}
    result = {}
    rows = [row[0] for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=1)]
    i = 0
    while i < len(rows):
        m = _COST_BLOCK_HEADER_RE.match(str(rows[i].value or ""))
        if not m:
            i += 1
            continue
        filling = m.group("filling").strip()
        width, height = int(m.group("width")), int(m.group("height"))
        packet_type = _MODEL_TO_PACKET_TYPE.get(m.group("model").strip(), "Простой")
        i += 1
        glass_entries, frame_entries, film_labels = [], [], []
        while i < len(rows) and not _COST_BLOCK_HEADER_RE.match(str(rows[i].value or "")):
            v = str(rows[i].value or "")
            tm = _TEMPER_LINE_RE.match(v)
            gm = _GLASS_LINE_RE.match(v) if not tm else None
            fm = _FRAME_LINE_RE.match(v)
            flm = _FILM_LINE_RE.match(v)
            if tm:
                price_cell = ws.cell(row=rows[i].row, column=4).value
                manual = price_cell if (tm.group("manual") and isinstance(price_cell, (int, float))) else None
                glass_entries.append({
                    "mark": tm.group("mark"), "kind": _KIND_LABEL_REV.get(tm.group("kind_label").strip(), ""),
                    "manual": manual, "pane": tm.group("pane")})
            elif gm:
                glass_entries.append({"mark": gm.group("mark").strip(), "kind": "",
                                      "manual": None, "pane": None})
            elif fm:
                frame_entries.append((int(fm.group("width")), fm.group("type").strip()))
            elif flm:
                film_labels.append(flm.group("label").strip())
            i += 1

        # закалённый СБОРНЫЙ триплекс даёт 2 строки (лист 1/2 + лист 2/2) на
        # один физический лист — схлопываем обратно в одну позицию glasses[].
        glasses, tempers, temper_prices, temper_prices2 = [], [], [], []
        j = 0
        while j < len(glass_entries):
            e = glass_entries[j]
            if e["pane"] == "1" and j + 1 < len(glass_entries) and glass_entries[j + 1]["pane"] == "2":
                e2 = glass_entries[j + 1]
                glasses.append(e["mark"]); tempers.append(e["kind"] or "regular")
                temper_prices.append(e["manual"]); temper_prices2.append(e2["manual"])
                j += 2
            else:
                glasses.append(e["mark"]); tempers.append(e["kind"])
                temper_prices.append(e["manual"]); temper_prices2.append(None)
                j += 1

        spacers = []
        for w, typ in frame_entries:
            if typ == "спец.":
                spacers.append(str(w))
            elif typ == "ПВХ":
                spacers.append(f"{w} ПВХ")
            else:
                spacers.append(f"{w} алюм")

        film_queue = [_film_label_rev.get(lbl, TRIPLEX_FILM_TYPE_DEFAULT) for lbl in film_labels]
        film_types, fq_i = [], 0
        for g in glasses:
            if g in TRIPLEX_GLASSES and g not in READY_TRIPLEX:
                film_types.append(film_queue[fq_i] if fq_i < len(film_queue) else TRIPLEX_FILM_TYPE_DEFAULT)
                fq_i += 1
            else:
                film_types.append(TRIPLEX_FILM_TYPE_DEFAULT)

        result[(filling, width, height)] = {
            "packet_type": packet_type, "glasses": glasses, "spacers": spacers,
            "tempers": tempers, "temper_prices": temper_prices,
            "temper_prices2": temper_prices2, "film_types": film_types}
    return result


def import_report_xlsx(file_bytes_or_path):
    """Восстанавливает позиции из уже сформированного «Отчёта по заполнениям»
    (.xlsx) — решение пользователя 2026-09-23: «чтобы я заново его не
    забивал». См. комментарий перед _COST_BLOCK_HEADER_RE выше про оба пути.
    Числа (высота/ширина/кол-во/наценка/№заказа/заполнение) ВСЕГДА берутся из
    листа 1 «Отчёт по заполнениям» — это то, что реально видно человеку в
    файле, а не то, что могло быть в JSON на момент добавления позиции.

    Возвращает (raw_rows, unresolved_positions) — raw_rows готовы для
    добавления в steklo_report_rows; unresolved_positions — номера позиций
    (poz), для которых состав (стекло/рамка) восстановить НЕ удалось (файл
    старый И блок в «Калькуляции» не нашёлся/пуст) — такие позиции всё равно
    возвращаются с верными габаритами/кол-вом, но без glasses/spacers — их
    нужно дособрать в конструкторе вручную. Бросает ValueError, если это
    вообще не файл «Отчёт по заполнениям» стеклопакетов."""
    try:
        if isinstance(file_bytes_or_path, (bytes, bytearray)):
            wb = load_workbook(io.BytesIO(file_bytes_or_path), data_only=True)
        else:
            wb = load_workbook(file_bytes_or_path, data_only=True)
    except Exception as e:
        raise ValueError(f"Не удалось прочитать файл отчёта: {e}")

    if "Отчёт по заполнениям" not in wb.sheetnames:
        raise ValueError("Это не файл «Отчёт по заполнениям» стеклопакетов (нет нужного листа).")
    ws1 = wb["Отчёт по заполнениям"]

    header_row = None
    for row in ws1.iter_rows(min_row=1, max_row=10):
        if row[0].value == "№ поз" and len(row) > 1 and row[1].value == "№ заказа":
            header_row = row[0].row
            break
    if header_row is None:
        raise ValueError("Не найдена строка заголовков таблицы в листе «Отчёт по заполнениям» "
                          "(возможно, файл повреждён или это отчёт из другой/старой версии).")

    base_rows = []
    r = header_row + 1
    while True:
        poz_val = ws1.cell(row=r, column=_COL["№ поз"]).value
        if not isinstance(poz_val, (int, float)):
            break
        order_no = ws1.cell(row=r, column=_COL["№ заказа"]).value
        mkp_raw = ws1.cell(row=r, column=_COL["Наценка, %"]).value
        try:
            markup_pct = float(mkp_raw)
        except (TypeError, ValueError):
            markup_pct = 0.0
        base_rows.append({
            "poz": int(poz_val),
            "order_no": "" if order_no in (None, "—") else str(order_no),
            "filling": str(ws1.cell(row=r, column=_COL["Заполнение"]).value or ""),
            "nonstd": bool(str(ws1.cell(row=r, column=_COL["Нестанд."]).value or "").strip()),
            "height_mm": int(ws1.cell(row=r, column=_COL["Высота"]).value or 0),
            "width_mm": int(ws1.cell(row=r, column=_COL["Ширина"]).value or 0),
            "qty": int(ws1.cell(row=r, column=_COL["Кол-во"]).value or 0),
            "markup_pct": markup_pct,
        })
        r += 1

    if RAW_DATA_SHEET_NAME in wb.sheetnames:
        ws_raw = wb[RAW_DATA_SHEET_NAME]
        by_poz = {}
        for row in ws_raw.iter_rows(min_row=2, max_row=ws_raw.max_row, max_col=2):
            poz_v, json_v = row[0].value, row[1].value
            if poz_v is None or not json_v:
                continue
            try:
                by_poz[int(poz_v)] = json.loads(json_v)
            except (ValueError, json.JSONDecodeError):
                continue
        raw_rows, unresolved = [], []
        for br in base_rows:
            data = by_poz.get(br["poz"])
            if data is None:
                unresolved.append(br["poz"])
                raw_rows.append({**br, "glasses": [], "spacers": [], "tempers": [], "packet_type": ""})
                continue
            merged = dict(data)
            merged.update({k: br[k] for k in
                           ("height_mm", "width_mm", "qty", "markup_pct", "order_no", "filling")})
            raw_rows.append(merged)
        return raw_rows, unresolved

    structures = _parse_cost_sheet(wb["Калькуляция себестоимости"]) \
        if "Калькуляция себестоимости" in wb.sheetnames else {}
    raw_rows, unresolved = [], []
    for br in base_rows:
        st_ = structures.get((br["filling"], br["width_mm"], br["height_mm"]))
        if st_ is None:
            unresolved.append(br["poz"])
            raw_rows.append({**br, "glasses": [], "spacers": [], "tempers": [], "packet_type": ""})
        else:
            raw_rows.append({**br, **st_})
    return raw_rows, unresolved


if __name__ == "__main__":
    for pt, gl, sp in [
        ("Противопожарный", ["5М1", "5М1"], ["16"]),
        ("Простой", ["4М1", "4М1"], ["16 алюм"]),
        ("Простой", ["4 comfort gray", "4М1", "4М1"], ["10 ПВХ", "10 ПВХ"]),
        ("Простой", ["6 comfort gray", "4М1"], ["8 алюм"]),
    ]:
        b = build_filling(pt, gl, sp)
        for dims in [(1000, 1000), (400, 300)]:
            bd = cost_breakdown(pt, gl, sp, *dims)
            print(f"{b['formula']:26} {dims[0]}x{dims[1]}  {bd['model_key']:14} "
                  f"unit={bd['unit_cost']}  ₽/м²={bd['cost_m2'] or bd['cost_m2_known']}  "
                  f"missing={bd['missing']}")
    demo = [dict(filling=build_filling("Простой", ["4М1", "4М1"], ["16 алюм"])["formula"],
                 packet_type="Простой", glasses=["4М1", "4М1"], spacers=["16 алюм"],
                 height_mm=1145, width_mm=527, qty=1)]
    print("path:", generate_steklo_report_excel("002490-3167", demo))
