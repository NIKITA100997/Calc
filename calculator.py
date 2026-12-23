"""
Калькулятор себестоимости и цены противопожарных дверей
Версия 4.1 — финальная, все переменные инициализированы
"""

import math

# ============================================================================
# ФИЗИЧЕСКИЕ КОНСТАНТЫ
# ============================================================================
STEEL_DENSITY = 7850
SHEET_2200_WEIGHT_12 = 2.2 * 1.25 * 0.0012 * STEEL_DENSITY
SHEET_2500_WEIGHT_12 = 2.5 * 1.25 * 0.0012 * STEEL_DENSITY

# Плотность минплиты одинаковая для всех утеплённых дверей — 125 кг/м³, включая
# технические (решение пользователя 2026-12-15; раньше у технических было 90).
MINPLITA_DTM = 125
MINPLITA_DPM = 125
# Высота минплиты (мм) — как в бумажном наряде (строка 27 шаблона «Наряд заказ новый.xlsx»).
MINPLITA_HEIGHT_MM = 59
GLASS_TECH_GAP = 30
# толщина утеплителя и расход краски — сверены с "РАСЧЕТ - однопольная/двупольная дверь.xlsx"
MINPLITA_THICKNESS_M = 0.06
PAINT_KG_PER_M2 = 1.0

# Вес готового изделия (полотно+короб), ₽/м²... вернее кг/м² — площадь та же,
# что и у краски (width×height ПО КОРОБКЕ, один раз, без удвоения на 2
# стороны полотна — подтверждено пользователем 2026-08-04). Известны только 2
# точки (даны пользователем) — для остальных толщин металла вес не считаем
# До изменения алгоритма вес указывался только для этих двух контрольных
# толщин; расчёт для промежуточных толщин теперь интерполирует между ними.
# Не относится к 'tech_single' (однолистовая техническая — другая конструкция).
WEIGHT_KG_PER_M2 = {1.2: 23.84, 1.4: 28.0}
# Доступные толщины металла — сузили с "любое число 0.5-3.0мм" до этого
# фиксированного набора (решение пользователя 2026-08-04). 2026-10-21: убраны
# 0.8 и 1.8мм — в прайс-листе «НГ-ГРУПП» по ним вообще нет данных (ни цены, ни
# надбавки/скидки), остальные (1.0/1.2/1.4/1.5) прайсом покрыты (см.
# METAL_SURCHARGES — 1.0мм это СКИДКА, не надбавка).
METAL_THICKNESS_OPTIONS = [1.0, 1.2, 1.4, 1.5]

# Классы ПП-изделий пошагового мастера (app.py: PP_CLASSES) -> человекочитаемая
# метка для документов (КП/наряд/паспорт). Расчёт идёт по canonical door_type
# (ei60/eis60/tech_*), но в выгрузках хочется видеть реальный класс — ЛПМ EI60,
# а не просто "ПП EI-60". Генераторы берут метку по params['pp_class'], если он
# задан, иначе — своя старая логика по door_type.
# 2026-10-28 — решение пользователя: «изменить названия категорий и дверей в
# соответствии с сертификатами». По реальным документам (КП_образец.xlsx,
# наряд ДПМ1_EI60_2070_1070..., паспорт изделия) заводская маркировка несёт
# НОМЕР МОДЕЛИ по кол-ву полотен — «ДПМ1 EI60» (однопольная) / «ДПМ2 EI60»
# (двупольная), а не просто «ДПМ EI-60» без цифры. То же для ДТМ/ЛТМ/ЛПМ —
# общее правило маркировки металлических дверей по ГОСТ Р 53307 (1=однопольная,
# 2=двупольная). Для Гермодверь/Комплектующие цифровой номенклатуры нет —
# оставлены как было.
PP_CLASS_DOC_PREFIX = {
    'dpm_ei60': ('ДПМ', 'EI60'),
    'dpm_eis60': ('ДПМ', 'EIS60'),
    'dpm_eiws60': ('ДПМ', 'EIWS60'),
    'dtm': ('ДТМ', None),
    'dtm_single': ('ДТМ', None),
    'ltm': ('ЛТМ', None),
    'lpm_ei60': ('ЛПМ', 'EI60'),
}
PP_CLASS_DOC_LABELS_FALLBACK = {
    'germo': 'Гермодверь',
    'components': 'Комплектующие',
}


def pp_class_doc_label(pp_class_or_params, panels=1, has_glazing=False, opening='outer'):
    """
    Возвращает официальное условное обозначение двери по паспорту/ГОСТ:
    - ДПМ1-н-EI60, ДПМО2-н-EIS60, ЛПМ1-н-EI60 и т.д.
    Поддерживает как словарь параметров (params), так и старый вызов (pp_class, panels, ...).
    """
    from pasport_generator import get_door_designation as _gdd
    if isinstance(pp_class_or_params, dict):
        return _gdd(pp_class_or_params, include_dims=False)

    pp_class = pp_class_or_params
    if pp_class in PP_CLASS_DOC_LABELS_FALLBACK:
        return PP_CLASS_DOC_LABELS_FALLBACK[pp_class]

    door_type_map = {
        'dpm_ei60': 'ei60',
        'dpm_eis60': 'eis60',
        'dpm_eiws60': 'eiws60',
        'dtm': 'tech_insulated',
        'dtm_single': 'tech_single',
        'ltm': 'ltm',
        'lpm_ei60': 'lpm_ei60',
    }
    door_type = door_type_map.get(pp_class, pp_class or 'ei60')
    synthetic = {
        'door_type': door_type,
        'panels': panels,
        'glazing_type': 'pp_sm3_24' if has_glazing else 'none',
        'opening': opening,
    }
    return _gdd(synthetic, include_dims=False)


def get_door_designation(params, include_dims=True):
    """Возвращает полное или базовое условное обозначение изделия из паспорта."""
    from pasport_generator import get_door_designation as _gdd
    return _gdd(params, include_dims=include_dims)


# Совместимость со старым кодом/записями, который читал готовую строку по
# ключу без учёта кол-ва полотен (панели неизвестны) — отражает однопольный
# вариант (панели=1); новый код должен звать pp_class_doc_label(cls, panels).
PP_CLASS_DOC_LABELS = {k: pp_class_doc_label(k, 1) for k in PP_CLASS_DOC_PREFIX}
PP_CLASS_DOC_LABELS.update(PP_CLASS_DOC_LABELS_FALLBACK)

# ============================================================================
# БАЗОВЫЕ ЦЕНЫ — читаются из БД, с fallback на захардкоженные значения
# ============================================================================
def _get_price(key, default):
    try:
        import database as db
        value = db.get_base_price_value(key)
        return value if value is not None else default
    except Exception:
        return default

def get_metal_price(): return _get_price('metal_price', 71)
def get_metal_galvanized_price(): return _get_price('metal_galvanized_price', 87)
def get_minplita_price(): return _get_price('minplita_price', 10000)
def get_minplita_150_price(): return _get_price('minplita_150_price', 11000)
def get_paint_price(): return _get_price('paint_price', 420)
def get_glue_price(): return _get_price('glue_price', 390)
def get_hardware_base_kit(): return _get_price('hardware_base_kit', 540)
def get_overhead(): return _get_price('overhead', 2000)
def get_default_margin(): return _get_price('margin_default', 0.15)
def get_default_labor(): return _get_price('labor_default', 1449)
def get_eur_rate(): return _get_price('eur_rate', 100)
def get_usd_rate(): return _get_price('usd_rate', 90)
def get_additional_lock_price():
    p = _get_price('additional_lock_price', 2200)
    return float(p) if p and float(p) > 0 else 2200.0
def get_standalone_cylinder_price(): return _get_price('standalone_cylinder_price', 0)
def get_anti_vandal_frame_price(): return _get_price('anti_vandal_frame_price', 0)

# ============================================================================
# ТАБЛИЦЫ РАСХОДА МЕТАЛЛА
# ============================================================================
METAL_TABLE_1P = {
    (1700, 700): 1.9, (1900, 700): 2.0, (2130, 700): 2.2,
    (1700, 800): 2.1, (1900, 800): 2.1, (2130, 800): 2.3,
    (1700, 900): 2.2, (1900, 900): 2.2, (2130, 900): 2.4,
    (1700, 1000): 2.4, (1900, 1000): 2.4, (2130, 1000): 2.5,
    (1700, 1100): 2.5, (1900, 1100): 2.6, (2130, 1100): 2.7,
    (2430, 1100): 2.8, (2430, 1200): 3.0, (2800, 1270): 3.2,
}

METAL_TABLE_2P = {
    (2130, 1300): 2.8, (2130, 1500): 3.5, (2430, 1500): 3.7,
    (2430, 1650): 4.0, (2430, 1800): 4.3, (2430, 2000): 4.7,
}

# Подробные таблицы фактического расхода металла для ПП-60 (шаг 50мм, с разбивкой
# по наличнику/толщине полотна/однопольная-двупольная) — извлечены программно из
# "Примеры ПП/Теоретический расчет металла (2).xlsx". Используются ТОЛЬКО для
# ei60/eis60 (ПП-60); для технических дверей таких данных пока нет (файл-источник
# для них не заполнен), там остаётся старая грубая METAL_TABLE_1P/2P.
from metal_consumption_tables import PP60_METAL_TABLES
from luke_metal_tables import (LUKE_SHEET_LENGTH_M, LUKE_SHEET_WIDTH_M,
                               get_luke_metal_sheets)

# Классы изделий-люков (мастер ПП): металл считается по таблице люков
# («Теоретический расчет металла ЛЮКИ.xlsx»), а не по дверной таблице ПП-60.
LUKE_PP_CLASSES = ('lpm_ei60', 'ltm')


def is_luke_product(params):
    """Люк (ЛПМ EI60 / ЛТМ), однопольный — применима таблица люков."""
    if not params:
        return False
    if str(params.get('pp_class') or '').lower() not in LUKE_PP_CLASSES:
        return False
    return int(params.get('panels') or 1) == 1

PP60_VARIANT_NAMES = {
    (1, True, 63): 'ПП-60, однопольные 63 полотно с наличником',
    (1, False, 63): 'ПП-60, однопольные 63 полотно без наличника',
    (1, False, 53): 'ПП-60, однопольные 53 полотно без наличника',
    (2, True, 63, 900): 'ПП-60, двупольные 63 полотно с наличником рабочая 900',
    (2, True, 63, 1020): 'ПП-60, двупольные 63 полотно с наличником рабочая 1020',
    (2, False, 63, 1020): 'ПП-60, двупольные 63 полотно без наличника(1020)',
}


def get_pp60_metal_spec(panels, width, height, with_nalichnik=True, leaf_depth=63,
                         active_leaf_width=900):
    """Возвращает {длина_листа_м: кол-во_листов} по подробной таблице ПП-60.
    Для однопольных без наличника — единственный вариант толщины полотна 53мм;
    для двупольных — толщина полотна всегда 63мм (данных по 53мм двупольным нет),
    ширина рабочей створки (900/1020) значима только когда наличник есть."""
    if panels == 1:
        key = (1, with_nalichnik, leaf_depth if not with_nalichnik else 63)
    else:
        key = (2, with_nalichnik, 63, active_leaf_width if with_nalichnik else 1020)
    variant_name = PP60_VARIANT_NAMES.get(key)
    if variant_name is None:
        return None
    table = PP60_METAL_TABLES[variant_name]

    best = None
    best_sum = float('inf')
    for width_max, row in table.items():
        if width > width_max:
            continue
        for height_max, spec in row.items():
            if height > height_max:
                continue
            s = width_max + height_max
            if s < best_sum:
                best_sum = s
                best = spec
    return best

# ============================================================================
# ПРАЙС НГ-ГРУПП
# ============================================================================
EIWS60_PRICE_OVERRIDES = {}

PRICE_TABLES = {
    'tech_single': {'any': 10900},
    'tech_double': {'any': 14800},
    'tech_1p': [
        (800, 2130, 13950), (900, 2130, 14400), (990, 2130, 15000),
        (1050, 2130, 15600), (1100, 2130, 16050),
        (1170, 2430, 7600), (1270, 2800, 8400),
    ],
    'tech_2p': [
        (1300, 2130, 22600),
        (1500, 2430, 7700), (1650, 2430, 7900), (1800, 2430, 8200),
    ],
    'ei60_1p': [
        (800, 2130, 14250), (900, 2130, 14700), (990, 2130, 15300),
        (1050, 2130, 15900), (1100, 2130, 16350),
        (1170, 2130, 7700), (1250, 2130, 8400),
        (1170, 2430, 8200), (1270, 2800, 8500),
    ],
    'ei60_2p': [
        (1300, 2130, 23100),
        (1500, 2430, 7800), (1650, 2430, 8000),
        (1800, 2430, 8300), (2000, 2430, 9100),
    ],
    'eis60_1p': [
        (800, 2130, 14400), (900, 2130, 14850), (990, 2130, 15450),
        (1050, 2130, 16050), (1100, 2130, 16500),
        (1170, 2130, 7750), (1250, 2130, 8450),
        (1170, 2430, 8250), (1270, 2800, 8550),
    ],
    'eis60_2p': [
        (1300, 2130, 23250),
        (1500, 2430, 7850), (1650, 2430, 8050),
        (1800, 2430, 8350), (2000, 2430, 9150),
    ],
}

# ============================================================================
# ОЦИНКОВАННАЯ СТАЛЬ — столбец "Оцинковка" из "Прайс-Лист разработка с
# оцинковкой.xlsx" (2026-06-24, ООО "НГ-ГРУПП"). В отличие от PRICE_TABLES
# (ступенчатые цены по брекетам ширины/высоты), источник даёт ОДНУ ставку
# ₽/м² на всю категорию (тип двери + кол-во полотен) — без разбивки по
# размеру, действует на любую ширину/высоту внутри категории. Для tech_double
# ("Однолистовые двупольные") и нестандартных размеров ставка в прайсе не
# указана (пустая ячейка) — не гадаем, см. get_base_price(galvanized=True).
PRICE_TABLES_GALVANIZED_PER_M2 = {
    'tech_single': 7950,   # "Однолистовые однопольные"
    'tech_1p': 9950,       # тех. утеплённые однопольные (комплектация СТАНДАРТ)
    'tech_2p': 10550,      # тех. утеплённые двупольные (комплектация СТАНДАРТ-2)
    'ei60_1p': 10150,      # ППЖ однопольные (комплектация СТАНДАРТ ППЖ)
    'ei60_2p': 10750,      # ППЖ двупольные (комплектация СТАНДАРТ ППЖ-2)
    'eis60_1p': 10200,     # EIS однопольные (комплектация СТАНДАРТ EIS)
    'eis60_2p': 10800,     # EIS двупольные (комплектация СТАНДАРТ EIS-2)
}

# ============================================================================
# НАДБАВКИ/СКИДКИ ЗА МЕТАЛЛ (1.0/1.4/1.5 мм; 1.2мм — базовая толщина)
# ============================================================================
# 1.0мм в прайсе — СКИДКА («минус»), не надбавка: «одностворчатая дверь с 1
# стороны/2 сторон (минус) 250/500», «двустворчатая... 350/700». У расчёта
# только ОДНА толщина металла на всю дверь (нет отдельного параметра «металл
# с одной/двух сторон»), поэтому взята скидка «с 2 сторон» (тоньше оба листа
# полотна) как единственно применимая здесь — решение пользователя 2026-10-21
# («добавить скидку по прайсу»). Для 2p_wide (двупольная шире 1500мм) отдельной
# цифры в прайсе нет — взято то же значение, что и 2p (нет данных для другой).
METAL_SURCHARGES = {
    1.0: {'1p': -500, '2p': -700, '2p_wide': -700},
    1.2: {'1p': 0, '2p': 0, '2p_wide': 0},
    1.4: {'1p': 1500, '2p': 2000, '2p_wide': 3200},
    1.5: {'1p': 2000, '2p': 2500, '2p_wide': 3000},
}

# ============================================================================
# ДОП. ОПЦИИ
# ============================================================================
GLAZING_PP = {
    'none': 0,
    'pp_small_300x400': 3500,
    'pp_small_600x400': 5000,
    'pp_sm3_24': 13600,
    'pp_sm3_26': 15000,
    'pp_sm4_26': 16600,
    'pp_sm4_26_ei60': 18000,
    'pp_round_d400': 7000,
}

GLAZING_TECH = {
    'none': 0,
    'tech_small_300x400': 3000,
    'tech_small_600x400': 3500,
    'tech_nonstand_24': 4500,
    'tech_zak_24': 7400,
    'tech_tripleks_24_33': 8500,
    'tech_tripleks_24_44': 10200,
    'tech_tripleks_32': 16600,
}

# Макс. видимый размер (ширина_мм, высота_мм), зашитый в названии позиции —
# у этих типов цена фиксированная за шт и не зависит от площади, но на схеме
# нельзя показать больше, чем реально влезает в этот типоразмер.
GLAZING_FIXED_SIZE = {
    'pp_small_300x400': (300, 400),
    'pp_small_600x400': (600, 400),
    'pp_round_d400': (400, 400),  # диаметр
    'tech_small_300x400': (300, 400),
    'tech_small_600x400': (600, 400),
}

# Прямоугольные фиксированные позиции остекления (круглое D≤400 — другой формы
# и в порог не входит) — порог для правила «не дешевле фиксированной».
GLAZING_FIXED_RECT_KEYS = tuple(k for k in GLAZING_FIXED_SIZE if 'round' not in k)


def get_glazing_fixed_floor(g_type):
    """Крайняя (максимальная) фиксированная цена прямоугольного стекла того же
    семейства (ПП или тех), ₽/шт.

    Правило «не дешевле фиксированной»: стекло, которое считается за м², не
    может стоить дешевле самого большого фиксированного прямоугольного стекла
    своего семейства. Цены берутся из текущих справочников (их можно менять
    через настройки прайса). None — фиксированных позиций в семействе нет.
    """
    if not g_type or g_type == 'none':
        return None
    table = GLAZING_PP if g_type.startswith('pp_') else GLAZING_TECH
    prices = [table[k] for k in GLAZING_FIXED_RECT_KEYS if k in table]
    return max(prices) if prices else None


def get_framuga_glass_floor(door_type):
    """Порог цены стекла фрамуги над дверью, ₽/шт.

    Стекло фрамуги задаётся ручной ценой ₽/м², типа стекла у него нет, поэтому
    семейство берём по типу двери: противопожарные (ei60/eis60) — ПП,
    остальные — тех. None — фиксированных позиций в семействе нет.
    """
    g_type = 'pp_small_600x400' if door_type in ('ei60', 'eis60') else 'tech_small_600x400'
    return get_glazing_fixed_floor(g_type)

# Названия позиций остекления (без цен — цены в GLAZING_PP/GLAZING_TECH) и
# формулы стеклопакетов — единый источник для наряда/заказа стекла/КП.
# Раньше формулы дублировались: в наряде свой сокращённый список из 9 позиций
# (остальные писались «ф-ла: уточнить»), в steklo.py — полный из 14. Теперь
# обе стороны читают один словарь.
GLAZING_LABELS = {
    'none': 'Без остекления',
    'pp_small_300x400': 'ПП малое до 300×400',
    'pp_small_600x400': 'ПП малое до 600×400',
    'pp_sm3_24': 'ПП СМ3 24мм',
    'pp_sm3_26': 'ПП СМ3 26мм',
    'pp_sm4_26': 'ПП СМ4 закал. 26мм',
    'pp_sm4_26_ei60': 'ПП СМ4 закал. EI-60 26мм',
    'pp_round_d400': 'ПП круглое D≤400мм',
    'tech_small_300x400': 'Тех. малое до 300×400',
    'tech_small_600x400': 'Тех. малое до 600×400',
    'tech_nonstand_24': 'Тех. нестандарт 24мм',
    'tech_zak_24': 'Тех. закалённое 24мм',
    'tech_tripleks_24_33': 'Тех. триплекс 3/3/12/3/3',
    'tech_tripleks_24_44': 'Тех. триплекс 4/4/8/4/4',
    'tech_tripleks_32': 'Тех. триплекс 32мм',
}

GLAZING_FORMULAS = {
    'pp_sm3_24': '4М1-16-4М1',
    'pp_sm3_26': '5М1-16-5М1',
    'pp_sm4_26': '4М1(зак)-16-4М1(зак)',
    'pp_sm4_26_ei60': '5М1(зак)-16-5М1(зак)',
    'pp_small_300x400': '4М1-16-4М1',
    'pp_small_600x400': '4М1-16-4М1',
    'pp_round_d400': '4М1-16-4М1',
    'tech_small_300x400': '4М1-16-4М1',
    'tech_small_600x400': '4М1-16-4М1',
    'tech_nonstand_24': '4М1-16-4М1',
    'tech_zak_24': '4М1(зак)-16-4М1(зак)',
    'tech_tripleks_24_33': '3.1.3-12-3.1.3',
    'tech_tripleks_24_44': '4.1.4-8-4.1.4',
    'tech_tripleks_32': '4.1.4',
}

FRAMES = {
    'none': 0,
    'simple_no_zinc': 1500,
    'simple_zinc': 2200,
    'volume_no_zinc': 1500,
    'volume_zinc': 2200,
    'round_no_zinc': 3200,
    'round_zinc': 5200,
    'glass_no_zinc': 1200,
    'glass_zinc': 2000,
    'stainless': 5000,
}

# Человекочитаемые названия позиций рамки остекления — ЕДИНЫЙ источник подписей
# для калькулятора, наряда, КП и паспорта (решение пользователя 2026-12-15:
# «названия в нарядах — из калькулятора, прямая зависимость по позициям»).
# Новая позиция в FRAMES обязана получить здесь подпись — тогда она сама
# попадёт и в выпадающий список, и в наряд, без правок генератора наряда.
FRAME_LABELS = {
    'none': 'Без рамки',
    'simple_no_zinc': 'Простая без цинка',
    'simple_zinc': 'Простая оцинк.',
    'volume_no_zinc': 'Объёмная без цинка',
    'volume_zinc': 'Объёмная оцинк.',
    'round_no_zinc': 'Круглая без цинка',
    'round_zinc': 'Круглая оцинк.',
    'glass_no_zinc': 'Под стекло без цинка',
    'glass_zinc': 'Под стекло оцинк.',
    'stainless': 'Рамка нерж.',
}

FRAMUGI = {
    'none': 0,
    'deaf_up_to_06': 7100,
    'deaf_nonstand': 7100,
    'with_glass': 7100,
    'with_vent': 15500,
}

# Названия типов фрамуги — единый источник подписей (наряд, КП).
FRAMUGA_LABELS = {
    'none': 'Без фрамуги',
    'deaf_up_to_06': 'Глухая до 0.6м²',
    'deaf_nonstand': 'Глухая нестандарт',
    'with_glass': 'Со стеклом',
    'with_vent': 'С вент. решёткой',
}

GRILLES_LUKES = {
    'vent_standart': 2000,
    'vent_nonstand': 8100,
    'luke_in_leaf': 6100,
}

# Названия вент. решёток / лючков — единый источник подписей (наряд, КП).
GRILLE_LUKE_LABELS = {
    'vent_standart': 'Вент. решётка стандартная',
    'vent_nonstand': 'Вент. решётка нестандартная',
    'luke_in_leaf': 'Лючок в полотне',
}

# Порог — единый список (решение пользователя 2026-10-28: «все виды порога
# слить в основной список», раньше было 2 отдельных выбора — «Порог»
# (none/авто/подготовка/без порога) и, только когда «Порог»='none',
# дополнительный «Профиль порога» (стандарт/низкий/транспортир. полоса/14мм)
# — путало сотрудников: часть вариантов была скрыта за первым выбором.
# Названия «Стандартный»/«Низкий» — без цифр (были «Порог 23/39,2 (стандарт)»/
# «Порог 13/24 (низкий)»), остальные — как раньше.
_THRESHOLD_PROFILE_KEYS = ['standard', 'low_14mm', 'transport_strip', 'no_threshold']
THRESHOLDS = {
    'standard': 0,
    'low_14mm': 0,
    'transport_strip': 0,
    'no_threshold': 0,
    'auto_1leaf': 1400,
    'auto_2leaf': 1400,
    'auto_gate': 5000,
    'prep_1p': 300,
    'prep_2p': 600,
}
THRESHOLD_LABELS = {
    'standard': 'Стандартный',
    'low_14mm': 'Порог 14 мм',
    'transport_strip': 'Транспортировочная полоса',
    'no_threshold': 'Без порога',
    'auto_1leaf': 'Авто выпадающий 1 ств.',
    'auto_2leaf': 'Авто выпадающий 2 ств.',
    'auto_gate': 'Авто выпадающий ворота',
    'prep_1p': 'Подготовка 1-пол.',
    'prep_2p': 'Подготовка 2-пол.',
}


def threshold_options_for(pp_class, panels):
    """Доступные значения 'threshold' для конкретного класса/кол-ва полотен —
    решение пользователя 2026-10-24: «по всем видам дверей проверить, чтобы
    было только относительно их вида — если однопольная, не должно быть на
    2 створки». У ДПМ EI60 однопольной — отдельно урезанный список (явная
    просьба): профили/Авто/Без порога, БЕЗ «Подготовка». Остальные классы
    — общее правило: только опции, соответствующие кол-ву полотен (+ «Авто
    ворота» только для двупольных — исторически это вариант для широких
    двупольных конструкций)."""
    base = ['standard', 'low_14mm', 'transport_strip', 'no_threshold']
    if panels == 2:
        return base + ['auto_2leaf', 'prep_2p', 'auto_gate']
    return base + ['auto_1leaf', 'prep_1p']

# Каталоги замка/ручки/цилиндра — решение пользователя 2026-10-24 (полная замена
# старого списка на реальные позиции). Цены — там, где позиция напрямую
# соответствует старой (Апекс/антипаника/раздельная хром/чёрн, подготовки —
# см. PREPARATIONS), перенесены со старых цен; для совсем новых позиций
# (Doorloock-варианты, Меттэм) — 0₽ (нет данных, фиксировать наугад не стали —
# тот же принцип, что и у закалки стекла/толщин металла без цены). ВСЕ цены
# этого каталога читаются через lock_price()/handle_price()/cylinder_price()
# (переопределяемы в админке, см. _get_price) — решение пользователя: «чтобы
# все цены можно было поменять [в настройках]».
# Каталоги замка/ручки/цилиндра/доводчика/доп. решений (ПРАЙС НОВЫЙ 29.10.2026)
HANDLES = {
    'doorlock_black': 0,
    'fire_gray_chrome': 600,
    'separate_black': 500,
    'separate_chrome': 900,
    'doorlock_chrome_no_cyl': 900,
    'skoba_200': 1500,
    'skoba_300': 1800,
    'skoba_800': 5000,
    'skoba_1000': 6000,
    'antipanik_doorlock_1leaf': 13000,
    'antipanik_doorlock_2leaf': 30000,
    'antipanik_rod_1leaf': 8000,
    'antipanik_rod_2leaf': 12000,
    'falling_handle': 300,
    'antipanik_rod': 8000,  # Совместимость со старыми записями
    'own_entry': 0,   # «Своя ручка» — цена вписывается вручную
}
HANDLE_LABELS = {
    'doorlock_black': 'Doorlock черная на планке (базовая)',
    'fire_gray_chrome': 'Ручка пожарная серая / хром (600 ₽)',
    'separate_black': 'Ручка пожарная раздельная чёрная (500 ₽)',
    'separate_chrome': 'Ручка пожарная раздельная хром (900 ₽)',
    'doorlock_chrome_no_cyl': 'Ручка хром без отверстия под цилиндр (900 ₽)',
    'skoba_200': 'Ручка-скоба хром 200 мм (1 500 ₽)',
    'skoba_300': 'Ручка-скоба хром 300 мм (1 800 ₽)',
    'skoba_800': 'Ручка-скоба хром 800 мм (5 000 ₽)',
    'skoba_1000': 'Ручка-скоба хром 1000 мм (6 000 ₽)',
    'antipanik_doorlock_1leaf': 'Антипаника Дорлок на раб. створку (13 000 ₽ / 130 €)',
    'antipanik_doorlock_2leaf': 'Антипаника Дорлок на 2 створки (30 000 ₽ / 300 €)',
    'antipanik_rod_1leaf': 'Антипаника штанга на раб. створку (8 000 ₽)',
    'antipanik_rod_2leaf': 'Антипаника штанга на обе створки (12 000 ₽)',
    'falling_handle': 'Ручка падающая (300 ₽)',
    'antipanik_rod': 'Ручка штанга антипаника (8 000 ₽)',
    'own_entry': 'Своя ручка (своя цена)',
}

LOCKS = {
    'doorlock_pp': 0,
    'apex_1900zn': 700,
    'doorlock_1769c': 700,
    'apex_30r': 700,
    'mettem_zkp2': 2000,
    'antipanik': 750,
    'mettem_zv4': 0,
    'shield_lock': 0,
    'own_entry': 0,   # «Свой замок» — цена вписывается вручную
}
LOCK_LABELS = {
    'doorlock_pp': 'Doorlock п/п (базовый)',
    'apex_1900zn': 'Апекс 1900ZN п/п под раздельную ручку (700 ₽)',
    'doorlock_1769c': 'Doorlock 1769C под раздельную ручку (700 ₽)',
    'apex_30r': 'Апекс 30-R под ручку-скобу (700 ₽)',
    'mettem_zkp2': 'Кодовый замок Меттэм ЖКП2 (2 000 ₽)',
    'antipanik': 'Замок антипаника (750 ₽)',
    'mettem_zv4': 'Меттэм ЗВ4 713.0.0',
    'shield_lock': 'Замок щитовой со скрытой ручкой',
    'own_entry': 'Свой замок (своя цена)',
}

# Цилиндры
CYLINDERS = {
    'kl_kl_40_40': 0,
    'kl_vert_40_40': 300,
    'kl_kl_45_45': 0,
    'kl_none': -100,
    'no_cylinder': 0,
}
CYLINDER_LABELS = {
    'kl_kl_40_40': 'Цилиндр 40/40 кл/кл (базовый)',
    'kl_vert_40_40': 'Цилиндр 40/40 ключ/вертушка (300 ₽)',
    'kl_kl_45_45': 'Цилиндр 45/45 кл/кл',
    'kl_none': 'Без цилиндра',
    'no_cylinder': 'Без отверстия под цилиндр',
}

CLOSERS = {
    'none': 0,
    'prep': 500,
    'standard': 2000,
    'recessed': 13500,
    'coordinator_fuaro': 3200,
    'auto_shpingalet': 6500,
    'hidden_hinge': 3500,
}
CLOSER_LABELS = {
    'none': '❌ Нет доводчика',
    'prep': 'Подготовка под доводчик (500 ₽)',
    'standard': 'Доводчик дверной навесной (2 000 ₽)',
    'recessed': 'Доводчик врезной (13 500 ₽)',
    'coordinator_fuaro': 'Координатор Fuaro Dc-1002 inox (3 200 ₽)',
    'auto_shpingalet': 'Торцевые автошпингалеты 2шт (6 500 ₽)',
    'hidden_hinge': 'Скрытая петля (только для ДТМ) за шт (3 500 ₽)',
}

# ============================================================================
# ДОПОЛНИТЕЛЬНЫЕ РЕШЕНИЯ (Множественный выбор, ПРАЙС НОВЫЙ 29.10.2026 Лист1)
# ============================================================================
EXTRA_SOLUTIONS = {
    'prep_antipanic': {
        'name': 'Подготовка под систему антипаника',
        'price_1p': 1000,
        'price_2p': 1000,
        'unit': '₽/изд',
        'desc': 'Закладные под систему антипаника',
    },
    'prep_domofon': {
        'name': 'Подготовка под домофон / электромагнитный замок',
        'price_1p': 1000,
        'price_2p': 1000,
        'unit': '₽/изд',
        'desc': 'Канал и усиление под электромагнитный замок',
    },
    'prep_skud': {
        'name': 'Подготовка под СКУД, под кабель-канал',
        'price_1p': 1000,
        'price_2p': 1000,
        'unit': '₽/изд',
        'desc': 'Канал под кабель для системы контроля доступа',
    },
    'prep_recessed_closer': {
        'name': 'Подготовка под врезной доводчик',
        'price_1p': 1500,
        'price_2p': 1500,
        'unit': '₽/изд',
        'desc': 'Фрезеровка и усиление короба и полотна под врезной доводчик',
    },
    'prep_closer': {
        'name': 'Подготовка под доводчик',
        'price_1p': 500,
        'price_2p': 500,
        'unit': '₽/изд',
        'desc': 'Подготовка в коробе и полотне под доводчик',
    },
    'prep_gerkon': {
        'name': 'Подготовка под герконы',
        'price_1p': 600,
        'price_2p': 600,
        'unit': '₽/изд',
        'desc': 'Подготовка отверстий и посадочных мест под герконовые датчики',
    },
    'prep_coordinator': {
        'name': 'Координатор закрывания створок',
        'price_1p': 3000,
        'price_2p': 3000,
        'unit': '₽/изд',
        'desc': 'Координатор для правильной очерёдности закрывания двухстворчатых дверей',
    },
    'disassemblable_box': {
        'name': 'Разборная коробка (болтовое соединение)',
        'price_1p': 3000,
        'price_2p': 3000,
        'unit': '₽/изд',
        'desc': 'Разборный профиль на болтовых соединениях',
    },
    'padlock_ears': {
        'name': 'Уши под навесной замок',
        'price_1p': 200,
        'price_2p': 200,
        'unit': '₽/изд',
        'desc': 'Приварные проушины под навесной замок',
    },
    'grounding_bolt': {
        'name': 'Болт под заземление',
        'price_1p': 200,
        'price_2p': 200,
        'unit': '₽/изд',
        'desc': 'Медный/омедненный болт заземления с гайкой',
    },
    'extended_box': {
        'name': 'Расширенная коробка',
        'price_1p': 500,
        'price_2p': 1000,
        'unit': '₽/изд',
        'desc': 'Расширенный профиль короба (500 ₽ 1-пол. / 1000 ₽ 2-пол.)',
    },
    'extra_seal_contour': {
        'name': 'Дополнительный контур уплотнения',
        'price_1p': 0,
        'price_2p': 0,
        'unit': 'в базовой ком-ции',
        'desc': 'Дополнительный резиновый уплотнитель (в базовой комплектации)',
    },
    'oversize_packaging': {
        'name': 'Упаковка негабаритных конструкций',
        'price_1p': 500,
        'price_2p': 500,
        'unit': '₽/изд',
        'desc': 'Усиленная упаковка конструкций свыше стандарта',
    },
    'stretch_wrap': {
        'name': 'Обертывание полотна в стретч-пленку',
        'price_1p': 200,
        'price_2p': 400,
        'unit': '₽/изд',
        'desc': 'Защитная упаковка полотна в стретч (200 ₽ 1-пол. / 400 ₽ 2-пол.)',
    },
}


def get_extra_solution_price(key, panels=1):
    item = EXTRA_SOLUTIONS.get(key)
    if not item:
        return 0
    if key in ('extended_box', 'stretch_wrap'):
        sub_key = f"{key}_{panels}p"
        default = item['price_2p'] if panels == 2 else item['price_1p']
        return _get_price(f'extra::{sub_key}', default)
    default = item['price_1p']
    return _get_price(f'extra::{key}', default)


def lock_price(key):
    return _get_price(f'lock::{key}', LOCKS.get(key, 0))


def handle_price(key):
    return _get_price(f'handle::{key}', HANDLES.get(key, 0))


def cylinder_price(key):
    return _get_price(f'cylinder::{key}', CYLINDERS.get(key, 0))


def threshold_price(key):
    return _get_price(f'threshold::{key}', THRESHOLDS.get(key, 0))


def closer_price(key):
    return _get_price(f'closer::{key}', CLOSERS.get(key, 0))

BUMPERS_1LEAF = ['none', '1side_h300', '2side_h300']
BUMPERS_2LEAF = ['none', '2leaf_h300', '2leaf_2side_h300']


def bumper_options_for(panels):
    """Отбойник — опции только под реальное кол-во полотен (решение пользователя
    2026-10-24: «та же история [с фильтром], что и у порога»). '1side'/'2side' —
    отбойник на ОДНО полотно (имеет смысл только при 1 створке), '2leaf*' — через
    обе створки (только при 2)."""
    return BUMPERS_2LEAF if panels == 2 else BUMPERS_1LEAF

BUMPERS = {
    'none': 0,
    '1side_h300': 1500,
    '2side_h300': 3000,
    '2leaf_h300': 3000,
    '2leaf_2side_h300': 6000,
    'glass_border_stainless': 5000,
}

# Названия вариантов отбойника — единый источник подписей (наряд, КП).
BUMPER_LABELS = {
    'none': 'Без отбойника',
    '1side_h300': '1 сторона, h≤300мм',
    '2side_h300': '2 стороны, h≤300мм',
    '2leaf_h300': '2 створки, h≤300мм',
    '2leaf_2side_h300': '2 створки с 2 сторон',
    'glass_border_stainless': 'Обрамление стекла нерж.',
}

BOX_EXTRAS = {
    'disassemblable': 3000,
    'extended_1p': 500,
    'extended_2p': 1000,
    'stainless_threshold_1p': 1100,
    'stainless_threshold_2p': 2600,
}

PREPARATIONS = {
    'antipanik': 1000,
    'domofon': 1000,
    'skud': 1000,
    'recessed_closer': 1500,
    'grounding': 200,
    'hanging_lock_ears': 200,
    'gerkon': 600,
    'coordinator': 3000,
}

DOBOARY = {
    '1p_no_zinc': 25,
    '1p_zinc': 45,
    '2p_no_zinc': 30,
    '2p_zinc': 55,
    'nonstand_1p': 35,
    'nonstand_2p': 45,
    'nonstand_zinc': 60,
}

# Типы покрытия. 2026-10-21: убрана наценка в % (ЛЮБОЙ тип — цена вручную,
# params['custom_paint_price'], ₽). 2026-10-23 — решение пользователя:
# «считать всё-таки в %» — наценка за цвет/покрытие СНОВА % (params[
# 'paint_surcharge_pct'], вручную вписанный процент — конкретное число по
# прайсу всё ещё не фиксируем, т.к. там только «от 3%»/«от 10%», не точная
# цифра), но считается ОТ base_used («стандартная комплектация» —
# см. КП_шаблон.xlsx лист «Базовая комплектация»: металл 1.2мм, минплита,
# стандартные замок/ручка/цилиндр, шагрень/муар — то, что уже входит в
# базовую цену позиции до наценки за цвет; допы/опции идут НАД base_used,
# наценка на них не распространяется). Также убрана подпись «(RAL K7)» у
# шагрени по просьбе пользователя.
PAINT_TYPES = ['shagren', 'muar', 'matte', 'ral_custom']
PAINT_TYPE_LABELS = {
    'shagren': 'Шагрень', 'muar': 'Муар', 'matte': 'Матовый',
    'ral_custom': 'RAL (нестандартный цвет)',
}

PAINTING_SURCHARGE = {
    'diff_colors_1p': 2500,
    'diff_colors_2p': 3500,
}

INNER_OPENING = {
    '1p': 300,
    '2p': 500,
}

EXTRA_HINGE = 150

PACKAGING = {
    'nonstand': 500,
    'stretch_1p': 200,
    'stretch_2p': 400,
}

# ============================================================================
# БАЗОВЫЕ РАСХОДНИКИ (по сверке с "РАСЧЕТ — одно/двупольная дверь.xlsx")
# Заглушки, уплотнители, растворитель, поролон, пенопласт, стрейч, стреппинг,
# гофротара, углекислота, сварочная проволока, круг зачистной, крепёж, СИЗ,
# противосъёмные штыри, накладка (ответная часть на коробку) — не зависят от
# размера/полотен, всегда на любой двери.
# 2026-07-15: было 1864.5 — пропущены противосъёмные штыри (28₽, строка была в
# файле, но не попала в сумму) и накладка (50₽, отдельная строка "Доп. сырьё"
# в файле, не была учтена вовсе) — вместе это и есть ~90₽ расхождения в
# себестоимости, которое нашёл пользователь.
# 2026-07-15: уплотнитель терморасширяющийся (273.7₽) вынесен из этой суммы —
# на технических дверях (tech_*) он не ставится (наряд-заказ это уже учитывал
# через auto['termo_tape'], но себестоимость всё равно его начисляла всем
# подряд — задвоения не было, просто списывался лишний расход на тех. двери).
# ============================================================================
BASE_CONSUMABLES = 1668.8
TERMO_TAPE_PRICE = 273.7       # уплотнитель терморасширяющийся — только ei60/eis60
GLUE_PER_LEAF = 195.0          # клей полиуретановый Макромер, 0.5кг × 390₽/кг на створку (ЦЕНЫ 26.10.2026)
GLUE_KG_PER_LEAF = 0.5          # расход клея на створку, кг (для ведомости материалов)
HINGE_UNIT_PRICE = 50          # петля приварная, за 1 шт
HINGE_BASE_PER_LEAF = 150      # = 3 × HINGE_UNIT_PRICE — для двупольных (не меняется этим фиксом)
EDGE_BOLT_2P = 160             # торцевая задвижка нерабочей створки, только 2п
HARDWARE_BASE_KIT = 540        # пожарный комплект: замок(230) + ручка(210) + цилиндр(100) (ЦЕНЫ 26.10.2026)


def get_hinges_1p_count(width, height):
    """Кол-во петель на однопольной двери — 2 шт стандартно, при ширине двери
    более 1000мм — 3 шт (решение пользователя 2026-10-28, см. реальный пример
    КП «Образец КП.xlsx»: 860/960мм — 2 петли, 1160мм — 3 петли). Высота >2100мм
    — тоже 3 (отдельная, более ранняя причина, сохранена). Используется и в
    себестоимости, и в наряде (get_auto_params в naryad_generator.py), чтобы
    количество петель не расходилось между ними."""
    return 2 if width <= 1000 and height <= 2100 else 3


# ============================================================================
# ФУНКЦИЯ РАСЧЁТА РАЗМЕРА СТЕКЛА
# ============================================================================
def calculate_glass_order_size(glass_width, glass_height, gap=GLASS_TECH_GAP):
    """Тех. зазор для заказа стекла — 30мм добавляется ЦЕЛИКОМ к ширине и высоте
    (не по 30мм с каждой стороны, суммарно 60мм — это была ошибка)."""
    if not glass_width or not glass_height or glass_width <= 0 or glass_height <= 0:
        return None

    order_width = glass_width + gap
    order_height = glass_height + gap
    
    visible_area = (glass_width / 1000) * (glass_height / 1000)
    order_area = (order_width / 1000) * (order_height / 1000)
    
    return {
        'visible_w': glass_width,
        'visible_h': glass_height,
        'visible_area_m2': round(visible_area, 3),
        'order_w': order_width,
        'order_h': order_height,
        'order_area_m2': round(order_area, 3),
        'gap_mm': gap,
    }


# ============================================================================
# ФУНКЦИИ РАСЧЁТА
# ============================================================================

def get_metal_sheets(panels, width, height):
    table = METAL_TABLE_1P if panels == 1 else METAL_TABLE_2P
    best = None
    best_sum = float('inf')
    for (h_max, w_max), sheets in table.items():
        if height <= h_max and width <= w_max:
            if (h_max + w_max) < best_sum:
                best = sheets
                best_sum = h_max + w_max
    return best if best else 3.0


def get_base_price(door_type, panels, width, height, galvanized=False):
    """galvanized=True — использовать ставку "Оцинковка" из
    PRICE_TABLES_GALVANIZED_PER_M2 (₽/м², без разбивки по размеру — так дано
    в прайсе). Возвращает (price, is_per_m2, has_galvanized_rate) — если для
    категории нет отдельной ставки на оцинковку (tech_double), has_galvanized_rate
    = False и price — цена по обычной (не оцинкованной) стали: не гадаем
    ставку, вызывающий код (calculate_base_price) должен явно предупредить."""
    if galvanized:
        rate = None
        if door_type == 'tech_single':
            rate = PRICE_TABLES_GALVANIZED_PER_M2.get('tech_single')
        elif door_type != 'tech_double':
            key_prefix = {'tech_insulated': 'tech'}.get(door_type, door_type)
            rate = PRICE_TABLES_GALVANIZED_PER_M2.get(f"{key_prefix}_{panels}p")
        if rate is not None:
            return rate, True, True

    if door_type == 'framuga':
        area = (width / 1000) * (height / 1000)
        if area <= 0.6:
            return FRAMUGI.get('deaf_up_to_06', 7100.0), False, False
        return FRAMUGI.get('deaf_nonstand', 7100.0), True, False

    if door_type == 'tech_single':
        return PRICE_TABLES['tech_single']['any'], False, False
    if door_type == 'tech_double':
        return PRICE_TABLES['tech_double']['any'], False, False

    key_prefix = {'tech_insulated': 'tech'}.get(door_type, door_type)
    key = f"{key_prefix}_{panels}p"
    table = PRICE_TABLES.get(key, PRICE_TABLES['ei60_1p'])

    for (w_max, h_max, price) in table:
        if width <= w_max and height <= h_max:
            return price, price < 10000, False
    return table[-1][2], table[-1][2] < 10000, False


def get_max_fixed_price(door_type, panels):
    """Крайняя (максимальная) фиксированная цена категории, ₽/изд.

    Нужна для правила «не дешевле фиксированной»: когда позиция
    считается по прайсу за м², итоговая цена не может быть ниже
    цены самого большого фиксированного размера той же категории.
    Возвращает None, если в категории нет фиксированных позиций —
    тогда правило не применяется.

    Для ОДНОПОЛЬНЫХ дверей правило отключено (решение пользователя
    2026-12-23): однопольная дверь считается только по прайсу, без
    приведения к максимальной фиксированной цене категории. Двупольные
    работают по-прежнему.
    """
    if door_type == 'framuga':
        return None
    if panels == 1 or door_type == 'tech_single':
        # Однопольные (в т.ч. «Однолистовые однопольные») — без приведения
        # к максимальной фиксированной цене категории.
        return None
    if door_type == 'tech_double':
        return PRICE_TABLES['tech_double']['any']
    key_prefix = {'tech_insulated': 'tech'}.get(door_type, door_type)
    table = PRICE_TABLES.get(f"{key_prefix}_{panels}p")
    if not table:
        return None
    fixed = [p for (_w, _h, p) in table if p >= 10000]
    return max(fixed) if fixed else None


def get_plain_base_price(door_type, panels, width, height):
    """Цена обычной (не оцинкованной) двери тех же габаритов, ₽/изд.

    Нужна для правила «не дешевле обычной двери тех же габаритов»: оцинковка
    в прайсе задана только ставкой ₽/м², фиксированных позиций у неё нет,
    поэтому порог «не дешевле фиксированной» к ней неприменим — вместо него
    сравниваем с ценой обычной двери того же размера.
    """
    price, is_per_m2, _ = get_base_price(door_type, panels, width, height, False)
    if is_per_m2:
        total = round(price * (width / 1000) * (height / 1000))
        # Порог «не дешевле фиксированной» к однопольным не применяется.
        floor = get_max_fixed_price(door_type, panels)
        if floor is not None and total < floor:
            total = round(floor)
        return total
    return price


def calculate_base_price(door_type, panels, width, height, galvanized=False):
    """Возвращает (цена_полотна, has_galvanized_rate) — второй элемент False
    означает, что оцинковку запросили, но ставки для этой категории в прайсе
    нет, и вернулась цена по обычной стали (см. get_base_price)."""
    price, is_per_m2, has_galvanized = get_base_price(door_type, panels, width, height, galvanized)
    if is_per_m2:
        area = (width / 1000) * (height / 1000)
        total = round(price * area)
        if has_galvanized:
            # Правило «не дешевле обычной двери тех же габаритов»: оцинковка в
            # прайсе задана только ставкой ₽/м² (фиксированных позиций у неё
            # нет), поэтому на узких дверях она оказывалась дешевле обычной.
            plain_total = get_plain_base_price(door_type, panels, width, height)
            if total < plain_total:
                total = round(plain_total)
        else:
            # Правило «не дешевле фиксированной»: цена по прайсу за м² не может
            # дать изделие дешевле крайней фиксированной цены той же категории.
            # Для однопольных дверей правило отключено — см. get_max_fixed_price.
            floor = get_max_fixed_price(door_type, panels)
            if floor is not None and total < floor:
                total = round(floor)
        return total, has_galvanized
    return price, has_galvanized


def mirror_second_leaf_glazing(params):
    """Двупольная остеклённая дверь с включённым «одинаковое со створкой 1»:
    вторая створка получает тот же тип стекла, размеры, количество и рамку,
    что и рабочая, — иначе её стоимость не попадает в расчёт (вторая створка
    остекляется только вместе с первой, отдельного выбора «без стекла» при
    включённом переключателе быть не может).

    Правило действует только при panels == 2 и выбранном остеклении рабочей
    створки; при glazing_type == 'none' вторая створка не трогается, чтобы
    не затирать явно заданное остекление. Возвращает тот же словарь.
    """
    if not params.get('_g2_same'):
        return params
    if params.get('panels', 1) != 2:
        return params
    g_type = params.get('glazing_type') or 'none'
    if g_type == 'none':
        return params

    params['glazing2_type'] = g_type
    params['glass2_width'] = params.get('glass_width') or 0
    params['glass2_height'] = params.get('glass_height') or 0
    params['glazing2_qty'] = params.get('glazing_qty', 1)
    params['glazing2_area'] = params.get('glazing_area', 0)
    params['frame2'] = params.get('frame', 'none')
    params['has_extra_frame2'] = params.get('has_extra_frame', False)
    params['extra_frame2'] = params.get('extra_frame', 'none')
    return params


def calculate_cost(params, custom_hardware=None):
    """Полный расчёт себестоимости.
    2026-10-25: `params.get(key, default)` НЕ подставляет default, если ключ
    есть, но значение явно None (мастер ПП теперь хранит None как сентинел
    «сотрудник ещё не выбрал» — см. app.py _pp_select_required/DEFAULT_CALC_PARAMS)
    — поэтому ниже `or default` там, где None реально мог бы прийти и
    что-то сломать. На практике мастер блокирует «Рассчитать» до заполнения
    (см. _pp_checklist), это защита НА СЛУЧАЙ прямого вызова извне."""
    # Вторая створка остеклённой двупольной двери стоит столько же, сколько
    # первая, — приводим параметры к этому правилу до расчёта.
    mirror_second_leaf_glazing(params)
    width = params.get('width') or 900
    height = params.get('height') or 2100
    panels = params.get('panels', 1)
    door_type = params.get('door_type', 'ei60')
    box_t = float(params.get('box_metal_thickness') or params.get('metal_thickness') or 1.2)
    leaf_t = float(params.get('leaf_metal_thickness') or params.get('metal_thickness') or 1.2)
    params['box_metal_thickness'] = box_t
    params['leaf_metal_thickness'] = leaf_t
    effective_t = 0.40 * box_t + 0.60 * leaf_t
    metal_thickness = effective_t
    metal_price = params.get('metal_price_per_kg', get_metal_price())
    opening = params.get('opening') or 'outer'
    eur_rate = params.get('eur_rate', get_eur_rate())
    galvanized_steel = params.get('galvanized_steel', False)

    # === 1. МЕТАЛЛ ===
    with_nalichnik = params.get('with_nalichnik', True)
    leaf_depth = params.get('leaf_depth') or 63
    # Ширина рабочей створки для выбора варианта расхода металла — working_leaf_width,
    # как в наряде и схеме (решение пользователя 2026-12-15). Раньше здесь был
    # active_leaf_width: в мастере ПП он не редактируется и всегда 900, поэтому у
    # двупольных дверей с рабочей створкой 1020 мм металл считался по варианту
    # «рабочая 900». Если для рабочей створки варианта в таблицах нет — берём
    # active_leaf_width (старые записи и старое приложение, где это отдельное поле).
    active_leaf_width = params.get('active_leaf_width') or 900
    working_leaf_width = params.get('working_leaf_width') or None
    metal_spec = None
    luke_sheets = get_luke_metal_sheets(width, height) if is_luke_product(params) else None
    if luke_sheets is None and door_type in ('ei60', 'eis60'):
        if working_leaf_width:
            metal_spec = get_pp60_metal_spec(panels, width, height, with_nalichnik,
                                              leaf_depth, working_leaf_width)
        if metal_spec is None:
            metal_spec = get_pp60_metal_spec(panels, width, height, with_nalichnik,
                                              leaf_depth, active_leaf_width)

    if door_type == 'framuga':
        area_m2 = (width / 1000) * (height / 1000)
        sheets = max(0.4, round(area_m2 * 1.5, 1))
        sheet_weight = SHEET_2200_WEIGHT_12 * (metal_thickness / 1.2)
        metal_kg = round(sheets * sheet_weight, 1)
        sheets_desc = f'{sheets:.1f} л (фрамуга)'
    elif luke_sheets is not None:
        # Люк: листы 1,2х1250х2200 по таблице люков (вес — от фактической толщины)
        metal_kg = (luke_sheets * LUKE_SHEET_LENGTH_M * LUKE_SHEET_WIDTH_M
                    * (metal_thickness / 1000) * STEEL_DENSITY)
        sheets_desc = f'{luke_sheets:.1f} л (люк, лист 1,2х1250х2200)'
    elif metal_spec:
        # {длина_листа_м: кол-во} -> вес = длина×1.25(ширина листа)×толщина(м)×плотность
        metal_kg = sum(count * length_m * 1.25 * (metal_thickness / 1000) * STEEL_DENSITY
                        for length_m, count in metal_spec.items())
        sheets_desc = '; '.join(f'{length_m}м×{count:.2f}л' for length_m, count in sorted(metal_spec.items()))
    else:
        sheets = get_metal_sheets(panels, width, height)
        sheet_weight = SHEET_2200_WEIGHT_12 * (metal_thickness / 1.2)
        metal_kg = sheets * sheet_weight
        sheets_desc = f'{sheets:.1f} л × {sheet_weight:.1f} кг'
    metal_cost = round(metal_kg * metal_price)
    
    # === 2. МИНПЛИТА ===
    # ВАЖНО: инициализируем ВСЕ переменные СРАЗУ
    total_volume = 0.0
    minplita_kg = 0.0
    minplita_cost = 0
    
    # tech_single — однолистовая дверь, полости под утеплитель физически нет;
    # tech_insulated — всегда ДТМ, выбора нет (не путать с ei60/eis60, где
    # ДПМ/ДТМ — реальный выбор по таблице расхода металла ПП-60). Плотность
    # и там, и там 125 кг/м³ (решение пользователя 2026-12-15).
    if door_type == 'tech_single':
        minplita_type = 'none'
    elif door_type == 'tech_insulated':
        minplita_type = 'dtm'
    else:
        minplita_type = params.get('minplita_type', 'dpm')
    density = {'dpm': MINPLITA_DPM, 'dtm': MINPLITA_DTM}.get(minplita_type, 0)
    
    if density > 0:
        total_volume = MINPLITA_THICKNESS_M * (height / 1000) * (width / 1000)
        minplita_kg = total_volume * density
        minplita_cost = round(total_volume * get_minplita_price())

    # === 3. КРАСКА (по зонам — короб/полотно отдельно, если разные цвета) ===
    # diff_colors — короб и полотно разных цветов (площадь короба задаётся вручную,
    # т.к. готовой формулы по профилю короба нет — решение пользователя 2026-08-05).
    # «Полотно — наружная/внутренняя сторона разных цветов» (diff_leaf_sides) убрано
    # по просьбе пользователя 2026-10-21. При diff_colors=False расчёт побитово
    # совпадает со старым (1 зона = вся area_m2).
    area_m2 = (width / 1000) * (height / 1000)
    diff_colors = params.get('diff_colors', False)
    box_area_m2 = params.get('box_area_m2', 0) if diff_colors else 0
    leaf_area_m2 = max(area_m2 - box_area_m2, 0)

    def _paint_zone(label, area_zone, ral):
        kg = area_zone * PAINT_KG_PER_M2
        return {'label': label, 'ral': ral, 'area_m2': round(area_zone, 3),
                'kg': round(kg, 3), 'cost': round(kg * get_paint_price())}

    paint_zones = []
    if diff_colors and box_area_m2 > 0:
        paint_zones.append(_paint_zone('Короб', box_area_m2, params.get('box_ral', '')))

    leaf_ral = params.get('leaf_ral', '') if diff_colors else params.get('color_ral', '7035')
    paint_zones.append(_paint_zone('Полотно' if diff_colors else 'Полотно/короб', leaf_area_m2, leaf_ral))

    paint_kg = sum(z['kg'] for z in paint_zones)
    paint_cost_base = sum(z['cost'] for z in paint_zones)

    # === ВЕС ГОТОВОГО ИЗДЕЛИЯ (справочно, не влияет на себестоимость) ===
    # Линейная интерполяция между подтверждёнными точками 1.2 мм (23.84 кг/м²)
    # и 1.4 мм (28 кг/м²). Ранее выбиралась ближайшая точка, из-за чего 1.0,
    # 1.5 мм и смешанные толщины давали неверный скачкообразный результат.
    weight_kg = None
    if door_type != 'tech_single':
        lower_t, upper_t = sorted(WEIGHT_KG_PER_M2)
        lower_rate, upper_rate = WEIGHT_KG_PER_M2[lower_t], WEIGHT_KG_PER_M2[upper_t]
        rate_per_m2 = lower_rate + (effective_t - lower_t) * (upper_rate - lower_rate) / (upper_t - lower_t)
        weight_kg = round(area_m2 * rate_per_m2, 1)

    # === 4. ТРУДОЗАТРАТЫ ===
    labor = params.get('labor', get_default_labor())
    
    # === 5. ФУРНИТУРА ===
    # «Стороны» (доплата за ручку с 2 сторон полотна) убрана по просьбе
    # пользователя 2026-10-24 — больше не умножаем цену ручки.
    if door_type == 'framuga':
        hardware_cost = 0
        hardware_details = []
    else:
        hardware_cost = HARDWARE_BASE_KIT
        hardware_details = []

    handle = 'none' if door_type == 'framuga' else (params.get('handle') or 'none')
    # 'none' — ручек нет вообще (галочка «Ручки» снята в мастере ПП).
    if handle == 'own_entry':
        _hp = round(params.get('handle_custom_price', 0) or 0)
        _hname = (params.get('handle_custom_name') or '').strip() or 'Своя ручка'
        hardware_details.append(f"Ручка: {_hname} (+{_hp}₽)")
        hardware_cost += _hp
    elif handle != 'none':
        if custom_hardware and handle in custom_hardware:
            _hp = custom_hardware[handle]
        else:
            _hp = handle_price(handle)
        hardware_details.append(f"Ручка: {HANDLE_LABELS.get(handle, handle)} (+{_hp}₽)")
        hardware_cost += _hp

    lock = params.get('lock') or 'none'
    # 'none' — замка нет вообще (галочка «Замок» снята в мастере ПП).
    if lock == 'own_entry':
        _lp = round(params.get('lock_custom_price', 0) or 0)
        _lname = (params.get('lock_custom_name') or '').strip() or 'Свой замок'
        hardware_details.append(f"Замок: {_lname} (+{_lp}₽)")
        hardware_cost += _lp
    elif lock != 'none':
        if custom_hardware and lock in custom_hardware:
            _lp = custom_hardware[lock]
        else:
            _lp = lock_price(lock)
        hardware_details.append(f"Замок: {LOCK_LABELS.get(lock, lock)} (+{_lp}₽)")
        hardware_cost += _lp

    # Цилиндр — отдельный раздел (решение пользователя 2026-10-24), показывается
    # после ручек в конструкторе. Заменяет старые no_cylinder/standalone_cylinder.
    cylinder = params.get('cylinder') or 'kl_kl_40_40'
    _cp = cylinder_price(cylinder)
    if _cp:
        hardware_details.append(f"Цилиндр: {CYLINDER_LABELS.get(cylinder, cylinder)} ({_cp:+g} ₽)")
    hardware_cost += _cp

    closer = params.get('closer') or 'none'
    if closer != 'none':
        # Название+цена модели доводчика вручную (решение пользователя
        # 2026-10-28: «при выборе доводчика создавать поле для названия и
        # цены, название пойдёт в наряд») — если вписаны, заменяют цену из
        # каталога/custom_hardware и подпись в наряде (см. naryad_generator.py
        # closer_type_text). Поведение по умолчанию (поля не трогали) не
        # меняется — число предзаполняется ценой из каталога в самом UI.
        _cc_price = params.get('closer_custom_price')
        if _cc_price is not None and float(_cc_price) > 0:
            closer_cost = round(float(_cc_price))
        elif custom_hardware and closer in custom_hardware:
            closer_cost = custom_hardware[closer]
        else:
            closer_cost = closer_price(closer)
        _cc_name = (params.get('closer_custom_name') or '').strip() or (
            'Свой доводчик' if closer == 'own_entry' else CLOSER_LABELS.get(closer, closer)
        )
        hardware_details.append(f"Доводчик: {_cc_name} (+{closer_cost}₽)")
        hardware_cost += closer_cost

    if panels == 2 and params.get('closer_on_both'):
        closer2 = params.get('closer2') or 'none'
        if closer2 != 'none':
            _cc2_price = params.get('closer2_custom_price')
            if _cc2_price is not None and float(_cc2_price) > 0:
                closer2_cost = round(float(_cc2_price))
            elif custom_hardware and closer2 in custom_hardware:
                closer2_cost = custom_hardware[closer2]
            else:
                closer2_cost = closer_price(closer2)
            _cc2_name = (params.get('closer2_custom_name') or '').strip() or (
                'Свой доводчик' if closer2 == 'own_entry' else CLOSER_LABELS.get(closer2, closer2)
            )
            hardware_details.append(f"Доводчик (2-я ств.): {_cc2_name} (+{closer2_cost}₽)")
            hardware_cost += closer2_cost

    threshold = params.get('threshold') or 'standard'
    _tp = threshold_price(threshold)
    if _tp:
        hardware_details.append(f"Порог: {THRESHOLD_LABELS.get(threshold, threshold)} (+{_tp}₽)")
    hardware_cost += _tp

    extra_hinges = params.get('extra_hinges', 0)
    if extra_hinges > 0:
        hardware_cost += extra_hinges * EXTRA_HINGE
        hardware_details.append(f"Доп. петли: {extra_hinges}шт × {EXTRA_HINGE}₽")
    
    vent_grilles = params.get('vent_grilles', 0)
    if vent_grilles > 0:
        is_vent_nonstand = (params.get('vent_grille_type') == 'vent_nonstand' or params.get('vent_nonstand', False))
        if is_vent_nonstand:
            vent_w = params.get('vent_width_mm', 0) / 1000.0
            vent_h = params.get('vent_height_mm', 0) / 1000.0
            vent_price = round((vent_w * vent_h) * GRILLES_LUKES['vent_nonstand'])
            hardware_cost += vent_grilles * vent_price
            hardware_details.append(f"Вент. решётки нестандарт ({params.get('vent_width_mm')}×{params.get('vent_height_mm')} мм): {vent_grilles}шт × {vent_price}₽")
        else:
            hardware_cost += vent_grilles * GRILLES_LUKES['vent_standart']
            hardware_details.append(f"Вент. решётки: {vent_grilles}шт × 2000₽")
    
    # Лючки в полотне — решение пользователя 2026-10-24: только для технических
    # дверей (на противопожарных лючок в полотне нарушает целостность EI60/EIS60).
    # Защита здесь, а не только в UI — старая/legacy запись с leaf_lukes>0 на
    # ei60/eis60 не должна тихо считать цену за физически невозможную опцию.
    leaf_lukes = params.get('leaf_lukes', 0) if door_type not in ('ei60', 'eis60') else 0
    if leaf_lukes > 0:
        hardware_cost += leaf_lukes * GRILLES_LUKES['luke_in_leaf']
        hardware_details.append(f"Лючки: {leaf_lukes}шт × 6100₽")

    # Доп. замок — если задана цена вручную, используем её, иначе берём базовую цену из справочника
    if params.get('additional_lock') and door_type not in ('ei60', 'eis60'):
        _alp = round(float(params.get('additional_lock_price') or 0))
        if _alp <= 0:
            _alp = round(get_additional_lock_price())
        _alname = (params.get('additional_lock_name') or '').strip() or 'Доп. замок'
        hardware_cost += _alp
        hardware_details.append(f"{_alname} (+{_alp}₽)")

    # «Антивандальная рамка с ламелями» убрана по просьбе пользователя 2026-10-24.
    # «Без цилиндра»/«Цилиндр отдельно» — заменены разделом «Цилиндр» выше.

    # === 6. ОСТЕКЛЕНИЕ ===
    # Считаем каждую створку независимо (у двупольных остеклённых — своё стекло
    # на основную и на доп. створку, лист «Блок X-4-3» файла Калькулятор.xlsx).
    # Ключи glazing2_* отсутствуют в старых записях -> .get(..., 'none') = поведение
    # не меняется (одна створка, как раньше).
    def _glaze_one(g_type, g_width, g_height, g_qty, g_area, g_frame, g_extra_frame='none'):
        """(стоимость, glass_order_info|None) для одного проёма остекления."""
        if not g_type or g_type == 'none':
            return 0, None
        price_per_unit = (GLAZING_PP.get(g_type, 0) if g_type.startswith('pp_')
                          else GLAZING_TECH.get(g_type, 0))
        is_per_m2 = g_type not in [
            'pp_small_300x400', 'pp_small_600x400', 'pp_round_d400',
            'tech_small_300x400', 'tech_small_600x400'
        ]
        order_info = None
        if is_per_m2:
            if g_width and g_height:
                order_info = calculate_glass_order_size(g_width, g_height)
                area = order_info['order_area_m2']
            else:
                area = g_area
            cost = round(price_per_unit * area)
            # Правило «не дешевле фиксированной»: стекло за м² не может стоить
            # дешевле крайнего фиксированного прямоугольного стекла семейства
            # (ПП 5000 ₽ / тех 3500 ₽). Рамка считается сверху, отдельно.
            floor = get_glazing_fixed_floor(g_type)
            if floor is not None and price_per_unit > 0 and cost < floor:
                cost = round(floor)
        else:
            cost = price_per_unit * (g_qty or 1)
        if g_frame and g_frame != 'none':
            # Одна объемная рамка без цинка (1 шт) входит в базовую цену КАЖДОГО
            # остекления — и рабочей створки, и второй. Выбор другой рамки
            # заменяет комплектную и оплачивается разницей.
            included_frame_price = FRAMES.get('volume_no_zinc', 0)
            cost += max(0, FRAMES.get(g_frame, 0) - included_frame_price)
        if g_extra_frame and g_extra_frame != 'none':
            cost += FRAMES.get(g_extra_frame, 0)
        return cost, order_info

    glazing_type = params.get('glazing_type', 'none')
    _ef1 = params.get('extra_frame', 'none') if params.get('has_extra_frame') else 'none'
    glazing_cost, glass_order_info = _glaze_one(
        glazing_type,
        params.get('glass_width', 0), params.get('glass_height', 0),
        params.get('glazing_qty', 1), params.get('glazing_area', 0),
        params.get('frame', 'none'),
        _ef1)

    glazing2_type = params.get('glazing2_type', 'none')
    _ef2 = _ef1 if params.get('_g2_same') else (
        params.get('extra_frame2', 'none') if params.get('has_extra_frame2') else 'none'
    )
    glazing2_cost, glass2_order_info = _glaze_one(
        glazing2_type,
        params.get('glass2_width', 0), params.get('glass2_height', 0),
        params.get('glazing2_qty', 1), params.get('glazing2_area', 0),
        params.get('frame2', 'none'),
        _ef2)
    glazing_cost += glazing2_cost
    if glazing2_type != 'none':
        glazing_type = (f"{glazing_type} + {glazing2_type}" if glazing_type != 'none'
                        else glazing2_type)

    # === 7. ФРАМУГА (надстройка над дверью, если это не отдельная фрамуга) ===
    framuga_cost = 0
    framuga_type = params.get('framuga_type', 'none')
    if door_type != 'framuga' and framuga_type != 'none':
        _fr_floor = round(FRAMUGI.get('deaf_up_to_06', 7100.0))
        if framuga_type == 'deaf_up_to_06':
            framuga_cost = _fr_floor
        else:
            framuga_area = params.get('framuga_area', 0)
            if not framuga_area:
                # Площадь фрамуги над дверью: если она не передана явно,
                # считаем её из габаритов фрамуги (мм -> м2).
                try:
                    _fr_w = float(params.get('framuga_width_mm', 0) or 0)
                    _fr_h = float(params.get('framuga_height_mm', 0) or 0)
                except (TypeError, ValueError):
                    _fr_w = _fr_h = 0
                if _fr_w > 0 and _fr_h > 0:
                    framuga_area = round((_fr_w / 1000) * (_fr_h / 1000), 3)
            base_framuga = FRAMUGI.get(framuga_type, 0)
            framuga_cost = round(base_framuga * framuga_area)
            # Правило «не дешевле фиксированной»: фрамуга над дверью любого
            # типа не может стоить дешевле фиксированной цены глухой (до 0,6 м²).
            if framuga_cost < _fr_floor:
                framuga_cost = _fr_floor
            
            if framuga_type == 'with_glass':
                glass_price = params.get('framuga_glass_price', 0)
                glass_cost = round(glass_price * framuga_area)
                # Правило «не дешевле фиксированной» для стекла фрамуги: порог
                # того же семейства, что у остекления самой двери (ПП 5000 ₽ /
                # тех 3500 ₽). Действует только если цена стекла задана.
                _glass_floor = get_framuga_glass_floor(door_type)
                if glass_price and glass_price > 0 and _glass_floor is not None and glass_cost < _glass_floor:
                    glass_cost = round(_glass_floor)
                framuga_cost += glass_cost
    
    # === 8. ОТБОЙНИКИ ===
    bumper = params.get('bumper', 'none')
    bumper_cost = BUMPERS.get(bumper, 0)
    
    # === 9. ДОБОРЫ ===
    dobor_cost = 0
    dobor_mm = params.get('dobor_mm', 0)
    if dobor_mm > 0:
        zinc = params.get('dobor_zinc', False)
        nonstand = params.get('dobor_nonstand', False)
        
        if nonstand:
            rate = DOBOARY['nonstand_zinc'] if zinc else DOBOARY['nonstand_1p' if panels == 1 else 'nonstand_2p']
        else:
            if panels == 1:
                rate = DOBOARY['1p_zinc'] if zinc else DOBOARY['1p_no_zinc']
            else:
                rate = DOBOARY['2p_zinc'] if zinc else DOBOARY['2p_no_zinc']
        dobor_cost = dobor_mm * rate
    
    # === 10. ДОПОЛНИТЕЛЬНЫЕ РЕШЕНИЯ (Множественный выбор, ПРАЙС НОВЫЙ 29.10.2026 Лист1) ===
    extra_solutions = list(params.get('extra_solutions') or [])
    
    # Обратная совместимость с ранее сохранёнными заказами и полями Streamlit (булевы флаги)
    if params.get('disassemblable_box') and 'disassemblable_box' not in extra_solutions:
        extra_solutions.append('disassemblable_box')
    if params.get('extended_box') and 'extended_box' not in extra_solutions:
        extra_solutions.append('extended_box')
    if (params.get('prep_antipanik') or params.get('prep_antipanic')) and 'prep_antipanic' not in extra_solutions:
        extra_solutions.append('prep_antipanic')
    if params.get('prep_domofon') and 'prep_domofon' not in extra_solutions:
        extra_solutions.append('prep_domofon')
    if params.get('prep_skud') and 'prep_skud' not in extra_solutions:
        extra_solutions.append('prep_skud')
    if params.get('prep_recessed_closer') and 'prep_recessed_closer' not in extra_solutions:
        extra_solutions.append('prep_recessed_closer')
    if params.get('prep_closer') and 'prep_closer' not in extra_solutions:
        extra_solutions.append('prep_closer')
    if params.get('prep_hanging_lock') and 'padlock_ears' not in extra_solutions:
        extra_solutions.append('padlock_ears')
    if params.get('prep_grounding') and 'grounding_bolt' not in extra_solutions:
        extra_solutions.append('grounding_bolt')
    if params.get('prep_gerkon') and 'prep_gerkon' not in extra_solutions:
        extra_solutions.append('prep_gerkon')
    if params.get('prep_coordinator') and 'prep_coordinator' not in extra_solutions:
        extra_solutions.append('prep_coordinator')
    if params.get('nonstand_packaging') and 'oversize_packaging' not in extra_solutions:
        extra_solutions.append('oversize_packaging')
    if params.get('stretch_film') and 'stretch_wrap' not in extra_solutions:
        extra_solutions.append('stretch_wrap')

    # Расчёт стоимости дополнительных решений
    extra_solutions_cost = 0
    extra_solutions_details = []
    extra_solutions_qty = params.get('extra_solutions_qty') or {}
    for sol_key in extra_solutions:
        s_price = get_extra_solution_price(sol_key, panels)
        sol_qty = 2 if (panels == 2 and int(extra_solutions_qty.get(sol_key, 1) or 1) == 2) else 1
        line_price = s_price * sol_qty
        extra_solutions_cost += line_price
        s_name = EXTRA_SOLUTIONS.get(sol_key, {}).get('name', sol_key)
        qty_note = " × 2 ств." if sol_qty == 2 else ""
        extra_solutions_details.append(f"{s_name}{qty_note} (+{line_price}₽)")

    # === 11. КОРОБКА ДОП. (остальные опции короба) ===
    box_cost = 0
    if params.get('stainless_threshold'):
        box_cost += BOX_EXTRAS['stainless_threshold_1p'] if panels == 1 else BOX_EXTRAS['stainless_threshold_2p']
    nal_zinc_price = 0
    if params.get('nalichnik_zinc'):
        nal_zinc_price = round(float(params.get('nalichnik_zinc_price') or (800 if panels == 1 else 1200)))
        box_cost += nal_zinc_price
    
    prep_cost = 0

    # === 12. НАДБАВКА ЗА МЕТАЛЛ ===
    # Если задано вручную (params['metal_surcharge']) — используется оно (любая толщина,
    # включая не входящие в METAL_SURCHARGES — напр. 2мм, если когда-нибудь появится в
    # METAL_THICKNESS_OPTIONS). Иначе — таблица по умолчанию (1.0/1.2/1.4/1.5).
    metal_surcharge = params.get('metal_surcharge')
    if metal_surcharge is None:
        def _get_surcharge(t):
            if t in METAL_SURCHARGES:
                tbl = METAL_SURCHARGES[t]
                return tbl['1p'] if panels == 1 else (tbl['2p_wide'] if width > 1500 else tbl['2p'])
            return 0
        metal_surcharge = round(0.40 * _get_surcharge(box_t) + 0.60 * _get_surcharge(leaf_t))
    
    # === 13. ВНУТРЕННЕЕ ОТКРЫВАНИЕ ===
    inner_opening_cost = 0
    if opening == 'inner':
        inner_opening_cost = INNER_OPENING['1p'] if panels == 1 else INNER_OPENING['2p']

    # === 14. БАЗОВЫЕ РАСХОДНИКИ (клей, уплотнители, крепёж, петли, СИЗ и т.д.) ===
    # Перенесено ВЫШЕ покраски (было "16") — нужны для base_door_cost/base_used
    # ДО расчёта наценки за цвет (см. следующий шаг: наценка считается от цены
    # полотна, а не от сырой стоимости краски — решение пользователя 2026-08-13).
    if door_type == 'framuga':
        base_consumables_cost = round(BASE_CONSUMABLES * 0.4)
        glue_cost = 0
        hinges_count_desc = 'без петель (фрамуга)'
        hinge_base_cost = 0
        edge_bolt_cost = 0
        termo_tape_cost = 0
        base_door_cost = (metal_cost + minplita_cost + paint_cost_base + labor + base_consumables_cost)
        
        # Базовая цена продажи фрамуги по прайсу (7100 до 0.6м2 или 7100/м2, решетка 15500/м2)
        fr_variant = params.get('pp_variant', 'framuga_deaf')
        fr_type = params.get('framuga_type', 'none')
        area = (width / 1000) * (height / 1000)
        _fr_floor = round(FRAMUGI.get('deaf_up_to_06', 7100.0))
        if fr_variant == 'framuga_vent' or fr_type == 'with_vent':
            base_price = round(FRAMUGI.get('with_vent', 15500.0) * area)
        elif fr_variant == 'framuga_glazed' or fr_type == 'with_glass':
            base_price = round(FRAMUGI.get('with_glass', 7100.0) * area)
        else: # глухая
            if area <= 0.6:
                base_price = _fr_floor
            else:
                base_price = round(FRAMUGI.get('deaf_nonstand', 7100.0) * area)
        # Правило «не дешевле фиксированной»: фрамуга любого типа (глухая,
        # остеклённая, с вент. решёткой) не может стоить дешевле фиксированной
        # цены глухой фрамуги (до 0,6 м²). Стекло считается сверху, отдельно.
        if base_price < _fr_floor:
            base_price = _fr_floor
        has_galvanized_rate = False
    else:
        base_consumables_cost = round(BASE_CONSUMABLES)
        glue_cost = round(GLUE_PER_LEAF * panels)
        if panels == 1:
            hinges_count_desc = f'{get_hinges_1p_count(width, height)}шт'
            hinge_base_cost = round(get_hinges_1p_count(width, height) * HINGE_UNIT_PRICE)
        else:
            hinges_count_desc = f'{panels} створ. × 3шт'
            hinge_base_cost = round(HINGE_BASE_PER_LEAF * panels)
        edge_bolt_cost = EDGE_BOLT_2P if panels == 2 else 0
        termo_tape_cost = round(TERMO_TAPE_PRICE) if door_type in ('ei60', 'eis60') else 0

        # === 15. БАЗА ПОЛОТНА ===
        base_door_cost = (metal_cost + minplita_cost + paint_cost_base + labor +
                           HARDWARE_BASE_KIT + base_consumables_cost + glue_cost +
                           hinge_base_cost + edge_bolt_cost + termo_tape_cost)

        base_price, has_galvanized_rate = calculate_base_price(door_type, panels, width, height,
                                                                 galvanized=galvanized_steel)
        if params.get('pp_class') == 'dpm_eiws60' and not has_galvanized_rate:
            is_standard = width <= (1300 if panels == 2 else 900) and height <= 2130
            key = f"eiws60_{panels}p_{'std' if is_standard else 'm2'}"
            rate = EIWS60_PRICE_OVERRIDES.get(key)
            if rate is not None:
                base_price = round(rate if is_standard else rate * width * height / 1_000_000)
                if not is_standard:
                    # Правило «не дешевле фиксированной»: нестандарт по м²
                    # не может стоить дешевле фиксированной цены категории.
                    _eiws_floor = EIWS60_PRICE_OVERRIDES.get(f"eiws60_{panels}p_std")
                    # Для однопольных порог «не дешевле фиксированной» отключён.
                    if _eiws_floor is not None and panels != 1 and base_price < _eiws_floor:
                        base_price = round(_eiws_floor)
    use_pricelist_base = params.get('use_pricelist_base', False)
    overhead = params.get('overhead', get_overhead())
    margin_percent = params.get('margin_percent', get_default_margin())
    extra_markup_percent = params.get('extra_markup_percent', 0.0)

    # Прайс НГ-ГРУПП — уже готовая ПРОДАЖНАЯ цена (материалы+труд+накладные+
    # маржа производителя заложены им самим), поэтому свои накладные и маржу
    # калькулятора сверху НЕ начисляем — иначе задвоение. Накладные и маржа
    # калькулятора относятся только к ручному расчёту "с нуля".
    if use_pricelist_base:
        base_used = base_price
        overhead_applied = 0
        calc_margin = 0
    else:
        overhead_applied = overhead
        base_with_overhead = base_door_cost + overhead_applied
        calc_margin = round(base_with_overhead * margin_percent)
        base_used = base_with_overhead + calc_margin

    # === 16. ПОКРАСКА (доплата за тип/цвет покрытия) ===
    # Решение пользователя 2026-10-23: наценка СНОВА % (было кратко — вручную
    # вписанная сумма в ₽, 2026-10-21 — 23) — процент от base_used (цена
    # полотна с накладными/маржой ИЛИ прайсовой, т.е. «стандартная
    # комплектация» — см. комментарий у PAINT_TYPE_LABELS), а НЕ от сырой
    # стоимости краски и НЕ от допов/опций (addons_cost, шаг 17+ — считаются
    # поверх base_used+paint_surcharge, наценка на них не действует). Сам %
    # — params['paint_surcharge_pct'], вручную вписанный (прайс даёт только
    # «от 3%»/«от 10%» — не точные цифры, фиксировать в коде не стали).
    paint_type = params.get('paint_type') or 'shagren'
    custom_p = params.get('custom_paint_price')
    if paint_type == 'ral_custom' and custom_p is not None and float(custom_p) > 0:
        paint_surcharge = round(float(custom_p))
        paint_pct = 0.0
    else:
        paint_pct = max(float(params.get('paint_surcharge_pct', 0) or 0), 0.0) / 100.0
        paint_surcharge = round(base_used * paint_pct)

    if params.get('diff_colors'):
        paint_surcharge += PAINTING_SURCHARGE['diff_colors_1p'] if panels == 1 else PAINTING_SURCHARGE['diff_colors_2p']

    # === 17. УПАКОВКА ===
    packaging_cost = 0
    if params.get('nonstand_packaging') and 'oversize_packaging' not in extra_solutions:
        packaging_cost += PACKAGING['nonstand']
    if params.get('stretch_film') and 'stretch_wrap' not in extra_solutions:
        packaging_cost += PACKAGING['stretch_1p'] if panels == 1 else PACKAGING['stretch_2p']

    # ========================================================================
    # ИТОГО
    # ========================================================================
    # Доп. позиции (произвольные, ad-hoc — ограничители, стопоры и т.п.) — считаются
    # как есть, без повторной маржи/накладных калькулятора, наравне с остальными допами.
    custom_extras = [
        e for e in (params.get('custom_extras') or [])
        if isinstance(e, dict) and ((e.get('name') or '').strip() or float(e.get('price') or 0) > 0)
    ]
    custom_extras_cost = round(sum(float(e.get('price') or 0) * int(e.get('qty') or 1) for e in custom_extras))

    if door_type == 'framuga':
        addons_cost = (paint_surcharge + glazing_cost + extra_solutions_cost +
                       metal_surcharge + packaging_cost + custom_extras_cost)
    else:
        addons_cost = ((hardware_cost - HARDWARE_BASE_KIT) + paint_surcharge +
                       glazing_cost + framuga_cost + bumper_cost + dobor_cost +
                       box_cost + extra_solutions_cost + prep_cost + metal_surcharge + inner_opening_cost +
                       packaging_cost + custom_extras_cost)

    # Допы (фурнитура/остекление/фрамуга/доп.опции и т.п.) — это уже готовые
    # продажные цены (тоже из прайса), свою маржу калькулятора на них не
    # начисляем — добавляются как есть. Опциональная "наценка на итог" —
    # отдельный рычаг, который менеджер может применить сверху ВСЕГО (базы +
    # допов) независимо от того, из чего собрана база — по умолчанию 0%.
    # === РАЗДЕЛЕНИЕ ЦЕНЫ: КОНСТРУКЦИЯ / СТЕКЛОПАКЕТ ===
    # Решение пользователя: в просчёте цена делится на конструкцию (база полотна +
    # все допы, кроме остекления) и стеклопакет (стекло + рамки обеих створок), и к
    # каждому элементу можно применить свою наценку или скидку — в % и в ₽.
    # Проценты — обычные числа (10 = +10 %, -5 = скидка 5 %), рубли — за одну дверь.
    def _adj(key):
        try:
            value = float(params.get(key) or 0)
        except (TypeError, ValueError):
            return 0.0
        if value != value or value in (float('inf'), float('-inf')):
            return 0.0
        return value

    construction_markup_pct = _adj('construction_markup_pct')
    construction_markup_rub = _adj('construction_markup_rub')
    glazing_markup_pct = _adj('glazing_markup_pct')
    glazing_markup_rub = _adj('glazing_markup_rub')

    glazing_price_base = round(glazing_cost)
    construction_price_base = round(base_used + addons_cost - glazing_cost)
    construction_price = max(0, round(construction_price_base * (1 + construction_markup_pct / 100.0)
                                      + construction_markup_rub))
    glazing_price = max(0, round(glazing_price_base * (1 + glazing_markup_pct / 100.0)
                                  + glazing_markup_rub))
    _split_adjusted = bool(construction_markup_pct or construction_markup_rub
                           or glazing_markup_pct or glazing_markup_rub)

    subtotal = base_used + addons_cost
    if _split_adjusted:
        # Цена пересобрана из двух элементов с собственными наценками/скидками.
        subtotal = construction_price + glazing_price
    extra_markup = round(subtotal * extra_markup_percent)
    raw_selling_price = subtotal + extra_markup
    
    # Округление конечной цены до 50/100 в большую сторону
    round_step = params.get('price_rounding_step', 50)
    if round_step in (50, 100) and raw_selling_price > 0:
        selling_price = int(math.ceil(raw_selling_price / float(round_step)) * round_step)
    else:
        selling_price = raw_selling_price

    # total_cost/total_with_overhead — справочная себестоимость ПО РАСЧЁТУ
    # (не зависит от того, какая база выбрана для продажи) — чтобы всегда было
    # видно, во что дверь обходится "по формуле", даже если продаём по прайсу.
    total_cost = base_door_cost + addons_cost
    total_with_overhead = total_cost + overhead_applied
    margin = calc_margin + extra_markup

    delta = round(base_door_cost) - base_price

    # Краска — 1 зона (обычный случай) держит СТАРЫЙ ключ/вид статьи побитово (регресс-
    # безопасно), больше 1 зоны (разные цвета короб/полотно и/или стороны) — отдельная
    # статья на каждую зону с её RAL-кодом.
    paint_articles = {}
    if len(paint_zones) == 1:
        paint_articles['Краска (базовая)'] = {'sum': paint_cost_base, 'unit': f'{paint_kg:.2f} кг'}
    else:
        for z in paint_zones:
            name = f"Краска — {z['label']}" + (f" (RAL {z['ral']})" if z['ral'] else "")
            paint_articles[name] = {'sum': z['cost'], 'unit': f"{z['kg']:.2f} кг, {z['area_m2']:.2f} м²"}

    return {
        'area_m2': round(area_m2, 2),
        'metal_kg': round(metal_kg, 2),
        'minplita_kg': round(minplita_kg, 2),
        'minplita_m3': round(total_volume, 4),
        'glue_kg': round(GLUE_KG_PER_LEAF * panels, 3) if glue_cost else 0,
        'paint_kg': round(paint_kg, 3),
        'paint_zones': paint_zones,
        'articles': {
            'Металл': {'sum': metal_cost, 'unit': f'{sheets_desc} = {metal_kg:.1f} кг'},
            'Минплита': {'sum': minplita_cost, 'unit': f'{total_volume:.3f} м³ ({minplita_kg:.1f} кг)'},
            'Фурнитура': {'sum': hardware_cost, 'unit': '; '.join(hardware_details) if hardware_details else 'базовый комплект'},
            **paint_articles,
            'Доплата за покрытие': {
                'sum': paint_surcharge,
                'unit': f"{PAINT_TYPE_LABELS.get(paint_type, paint_type)}, {paint_pct * 100:g}%",
            },
            'Трудозатраты': {'sum': labor, 'unit': ''},
            'Расходники (база)': {'sum': base_consumables_cost, 'unit': 'клей, уплотнители, крепёж, упаковка, СИЗ'},
            'Клей полиуретановый': {'sum': glue_cost, 'unit': f'{panels} створ.'},
            'Петли (база)': {'sum': hinge_base_cost, 'unit': hinges_count_desc},
            'Задвижка торцевая': {'sum': edge_bolt_cost, 'unit': 'нерабочая створка' if edge_bolt_cost else ''},
            'Терморасширяющаяся лента': {'sum': termo_tape_cost,
                                          'unit': '' if termo_tape_cost else 'не ставится на тех. дверях'},
            'Остекление': {'sum': glazing_cost, 'unit': glazing_type},
            'Фрамуга': {'sum': framuga_cost, 'unit': framuga_type},
            'Отбойники': {'sum': bumper_cost, 'unit': bumper},
            'Доборы': {'sum': dobor_cost, 'unit': f'{dobor_mm} мм'},
            'Коробка доп.': {'sum': box_cost, 'unit': ''},
            'Дополнительные решения': {'sum': extra_solutions_cost, 'unit': '; '.join(extra_solutions_details) if extra_solutions_details else 'не выбраны'},
            'Подготовки': {'sum': prep_cost, 'unit': ''},
            (f'Надбавка металл (кор.{box_t}/пол.{leaf_t}мм)' if box_t != leaf_t else f'Надбавка металл {box_t}мм'): {'sum': metal_surcharge, 'unit': ''},
            'Внутр. открыв.': {'sum': inner_opening_cost, 'unit': ''},
            'Упаковка': {'sum': packaging_cost, 'unit': ''},
            'Доп. позиции': {'sum': custom_extras_cost,
                              'unit': '; '.join(f"{(e.get('name') or '').strip() or 'Своё решение'} ×{int(e.get('qty') or 1)}" for e in custom_extras)},
            'Накладные расходы': {'sum': overhead_applied,
                                   'unit': '' if not use_pricelist_base else 'не начисляются при базе из прайса'},
            'Маржа калькулятора': {'sum': calc_margin,
                                    'unit': '' if not use_pricelist_base else 'не начисляется при базе из прайса'},
            'Доп. наценка на итог': {'sum': extra_markup, 'unit': f'{extra_markup_percent*100:.0f}% от базы+допов'},
        },
        'base_door_cost': round(base_door_cost),
        'addons_cost': round(addons_cost),
        'use_pricelist_base': use_pricelist_base,
        'galvanized_steel': galvanized_steel,
        'has_galvanized_rate': has_galvanized_rate,
        'total_cost': total_cost,
        'overhead': overhead,
        'overhead_applied': overhead_applied,
        'total_with_overhead': total_with_overhead,
        'margin_percent': margin_percent,
        'calc_margin': calc_margin,
        'extra_markup_percent': extra_markup_percent,
        'extra_markup': extra_markup,
        'margin': margin,
        'selling_price': selling_price,
        'construction_price': construction_price,
        'glazing_price': glazing_price,
        'price_split': {
            'construction': {
                'base': construction_price_base,
                'pct': construction_markup_pct,
                'rub': construction_markup_rub,
                'total': construction_price,
            },
            'glazing': {
                'base': glazing_price_base,
                'pct': glazing_markup_pct,
                'rub': glazing_markup_rub,
                'total': glazing_price,
            },
        },
        'base_price': base_price,
        'delta_to_price': delta,
        'glass_order_info': glass_order_info,
        'glass2_order_info': glass2_order_info,
        'weight_kg': weight_kg,
    }


# --- Постоянный каталог нестандартной фурнитуры (custom_hardware в БД) ---
# По аналогии с metal_door_calculator.sync_custom_hardware — добавляет новые
# ключи 'custom_<id>' прямо в HANDLES/LOCKS/CLOSERS, дальше работает как обычная
# опция (calculate_cost и так читает цену через HANDLES.get(handle, 0) и т.п.,
# без необходимости передавать custom_hardware отдельным аргументом).
CUSTOM_HW_CONTAINER_BY_CATEGORY = {
    'handle': 'HANDLES', 'lock': 'LOCKS', 'closer': 'CLOSERS',
}


def sync_custom_pp_hardware(custom_items):
    """custom_items — активная нестандартная фурнитура ПП из БД (список dict с
    id/name/category/price/currency). Цена конвертируется в ₽ по текущему курсу
    один раз при синхронизации. Идемпотентна, вызывать при каждом рендере
    страницы калькулятора."""
    import database as db
    by_category = {}
    for it in custom_items:
        by_category.setdefault(it['category'], []).append(it)
    for category, container_name in CUSTOM_HW_CONTAINER_BY_CATEGORY.items():
        container = globals()[container_name]
        active_keys = {f"custom_{it['id']}" for it in by_category.get(category, [])}
        for stale_key in [k for k in container if k.startswith('custom_') and k not in active_keys]:
            del container[stale_key]
        for it in by_category.get(category, []):
            price_rub = db.convert_to_rub(it['price'], it.get('currency', 'RUB'))
            container[f"custom_{it['id']}"] = price_rub


if __name__ == "__main__":
    test_params = {
        'door_type': 'ei60',
        'panels': 1,
        'width': 900,
        'height': 2100,
        'metal_thickness': 1.2,
        'opening': 'outer',
        'minplita_type': 'dpm',
    }
    result = calculate_cost(test_params)
    print(f"Дверь 1.2мм: себес={result['total_cost']}₽, цена={result['selling_price']}₽")
    
    test_params['metal_thickness'] = 1.4
    result = calculate_cost(test_params)
    print(f"Дверь 1.4мм: себес={result['total_cost']}₽, цена={result['selling_price']}₽")
    
    test_params['metal_thickness'] = 1.5
    result = calculate_cost(test_params)
    print(f"Дверь 1.5мм: себес={result['total_cost']}₽, цена={result['selling_price']}₽")
