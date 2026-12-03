"""
Калькулятор себестоимости входной металлической двери (2х- и 3х-контурная).

Отличие от calculator.py (противопожарные ПП-двери): металл считается не по
сумме веса деталей "как есть", а по раскрою листа партией — см. calculate_steel_cost().
Источники данных: Калькулятор металл/дверь 2х контурная.xlsx и дверь 3х контурная.xlsx
(список деталей, базовые размеры, правила масштабирования J/K) + отдельно
подтверждённый пользователем прайс на фурнитуру/материалы (цены в этих xlsx
устарели, не используются).

Важно про J/K из исходников: колонка J = "меняется ширина", K = "меняется высота",
но КОТОРАЯ из пары (ДЛИННА/ШИРИНА) детали реально трекает ширину/высоту двери —
не фиксировано (для одной и той же по смыслу детали в файлах 2х- и 3х-контурной
это может быть разный столбец). Поэтому у каждой детали здесь заданы независимо
length_axis/width_axis (None/'height'/'width') — какой из хранимых размеров и по
какой оси двери растёт аддитивно в мм, определено сверкой с базовым размером
двери (2050×960) в каждом файле отдельно, а не скопировано по аналогии.
"""
import math

BASE_HEIGHT_MM = 2050
BASE_WIDTH_MM = 960

# Добавлены 0.9/1.1/1.3мм — реальный ассортимент толщин рулонной стали, подтверждено
# пользователем 2026-07-31 вместе с STEEL_ROLL_WIDTH_MM_BY_THICKNESS ниже. 1.8мм
# оставлена (была раньше) — ширина рулона под неё не подтверждена, см. фоллбэк
# в _max_roll_width_mm().
STEEL_THICKNESS_OPTIONS = [0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.8]
STEEL_PRICE_PER_KG = 75
STEEL_DENSITY = 7.85  # кг на (м² × мм толщины)

# Базовые размеры короба уже учтены в калиброванном расходе металла. Изменение
# размеров добавляет/убавляет только разницу от этой базы.
NALICHNIK_METAL_BASE_MM = {
    ('2k', 'bonded'): 65, ('2k', 'welded'): 70, ('2k', '2side_mdf'): 65,
    ('3k', 'bonded'): 75, ('3k', 'welded'): 65, ('3k', '2side_mdf'): 75,
    'thermo': 75, 'termolux': 75,
}
THRESHOLD_HEIGHT_BASE_MM = {
    ('2k', 'bonded'): 44, ('2k', 'welded'): 44, ('2k', '2side_mdf'): 44,
    ('3k', 'bonded'): 60, ('3k', 'welded'): 60, ('3k', '2side_mdf'): 60,
    'thermo': 56, 'termolux': 53,
}
MDF_PANEL_THICKNESS_BASE_MM = 6.0


def _nalichnik_metal_base_mm(door_type, construction_type):
    if door_type in ('thermo', 'termolux'):
        return NALICHNIK_METAL_BASE_MM.get(door_type, 75)
    return NALICHNIK_METAL_BASE_MM.get((door_type, construction_type), 65)


def _threshold_height_base_mm(door_type, construction_type):
    if door_type in ('thermo', 'termolux'):
        return THRESHOLD_HEIGHT_BASE_MM.get(door_type, 44)
    return THRESHOLD_HEIGHT_BASE_MM.get((door_type, construction_type), 44)


def _box_dimension_extra_steel_cost(params):
    """Возвращает ценовую дельту металла для наличника, порога и толщины МДФ."""
    door_type = params.get('door_type', '2k')
    construction_type = params.get('construction_type', 'bonded')
    width_mm = params.get('width', BASE_WIDTH_MM)
    height_mm = params.get('height', BASE_HEIGHT_MM)
    thickness_box = params.get('thickness_box', 1.2)
    perimeter_run_m = (2 * height_mm + width_mm) / 1000.0

    def steel_cost_for(delta_mm, run_m):
        area_m2 = run_m * (delta_mm / 1000.0)
        return area_m2 * thickness_box * STEEL_DENSITY * STEEL_PRICE_PER_KG

    lines = []
    nal_base = _nalichnik_metal_base_mm(door_type, construction_type)
    nal_delta_mm = params.get('nalichnik_metal_mm', nal_base) - nal_base
    if nal_delta_mm:
        cost = steel_cost_for(nal_delta_mm, perimeter_run_m)
        lines.append(('Металл: наличник (короб)', cost,
                      f"{nal_base + nal_delta_mm}мм (база {nal_base}мм), Δ{nal_delta_mm:+d}мм"))

    threshold_base = _threshold_height_base_mm(door_type, construction_type)
    threshold_delta_mm = params.get('threshold_height_mm', threshold_base) - threshold_base
    if threshold_delta_mm:
        cost = steel_cost_for(2 * threshold_delta_mm, width_mm / 1000.0)
        lines.append(('Металл: высота порога', cost,
                      f"{threshold_base + threshold_delta_mm}мм (база {threshold_base}мм), Δ{threshold_delta_mm:+d}мм"))

    if construction_type == 'welded' and params.get('mdf_inner_side', False):
        mdf_thickness = params.get('mdf_thickness_inner', params.get('mdf_thickness', 6))
        mdf_delta_mm = mdf_thickness - MDF_PANEL_THICKNESS_BASE_MM
        if mdf_delta_mm:
            cost = -steel_cost_for(mdf_delta_mm, perimeter_run_m)
            lines.append(('Металл: экономия от толщины МДФ-панели', cost,
                          f"панель {mdf_thickness}мм (база {MDF_PANEL_THICKNESS_BASE_MM:g}мм), "
                          f"Δ{mdf_delta_mm:+g}мм"))
    return lines

# Реальная ширина рулона стали в поставке — зависит от толщины (тоньше сталь —
# уже доступные рулоны). Определяет фактический максимум ширины детали, которая
# режется вдоль ширины рулона (см. _max_roll_width_mm/check_parts_fit_sheets) —
# не абстрактный MAX_SHEET_W_MM для всех толщин одинаково. Подтверждено
# пользователем 2026-07-31.
STEEL_ROLL_WIDTH_MM_BY_THICKNESS = {
    0.8: [930, 1030],
    0.9: [1050, 1150, 1250],
    1.0: [1050, 1150, 1250],
    1.1: [1250],
    1.2: [1250],
    1.3: [1250],
    1.4: [1250],
    1.5: [1250],
}


def _max_roll_width_mm(thickness_mm):
    """Максимальная реально доступная ширина рулона под конкретную толщину стали —
    фоллбэк на общий MAX_SHEET_W_MM, если толщина не из подтверждённой таблицы
    (напр. 1.8мм — ширина рулона под неё не подтверждена)."""
    widths = STEEL_ROLL_WIDTH_MM_BY_THICKNESS.get(thickness_mm)
    return max(widths) if widths else MAX_SHEET_W_MM

# Толщина ПОЛОТНА (мм, глубина двери, не толщина стали) — реальный ассортимент по
# типу двери. У 2к/3к — выбор из диапазона; у thermo/termolux — фиксированное
# значение (диапазон из 1 варианта), т.к. это премиальные линейки с одной толщиной.
# Референс — толщина, под которую УЖЕ зашиты текущие мм в REAL_SHEET_TYPES_BY_DOOR_TYPE
# (Б70=70мм/2к, Т100=100мм/3к, см. комментарий выше "Реальные соотношения..."), поэтому
# у thermo/termolux дельта от референса всегда 0 — расчёт стали для них не меняется.
# Подтверждено пользователем 2026-07-23.
LEAF_THICKNESS_OPTIONS_BY_TYPE = {
    '2k': [50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 100], '3k': [90, 95, 100],
    'thermo': [100], 'termolux': [110],
}
LEAF_THICKNESS_REFERENCE_MM = {'2k': 70, '3k': 100, 'thermo': 100, 'termolux': 110}

# Максимальный физический лист рулонной стали, который вообще можно получить —
# используется только как ограничение при проверке "помещается ли деталь"
# (check_parts_fit_sheets), на себестоимость/кол-во листов не влияет (это
# считается по REAL_SHEET_TYPES_BY_DOOR_TYPE, реальным размерам с чертежа/счёта).
MAX_SHEET_W_MM = 1250
MAX_SHEET_L_MM = 3000

DOOR_TYPES = {'2k': '2х-контурная', '3k': '3х-контурная', 'thermo': 'Терморазрыв',
              'termolux': 'Термолюкс (филёнчатая, премиум)'}

# Кол-во контуров уплотнителя по типу двери (фиксировано для 2к/3к, выбирается
# для терморазрыва — стандарт 3, редко по желанию клиента можно 4, тогда 4-й
# контур обязательно П-образный, остальные — любые на выбор согласно ТЗ).
CONTOUR_COUNT_BY_TYPE = {'2k': 2, '3k': 3}
THERMO_CONTOUR_OPTIONS = [2, 3, 4]
THERMO_DEFAULT_CONTOURS = 3
CORK_GASKET_PRICE_PER_M = 45  # пробковый уплотнитель для терморазрыва, р/м (заменил спейсер)

# ============================================================================
# СТАЛЬНЫЕ ДЕТАЛИ
# group: leaf(полотно) / box(короб) / other(остальные, всегда max толщина)
# length_axis/width_axis: None|'height'|'width' — растёт ли length/width
#   аддитивно вместе с высотой/шириной двери
# ============================================================================
STEEL_PARTS_2K = [
    dict(key='leaf_outer', name='Металл полотно (наружный лист)', group='leaf',
         length=2190, width=1150, qty=1, length_axis='height', width_axis='width'),
    dict(key='leaf_inner', name='Металл внутренний лист на полотно', group='leaf',
         length=2080, width=1030, qty=1, length_axis='height', width_axis='width'),
    dict(key='rib', name='Металл ребро жёсткости', group='leaf',
         length=1970, width=250, qty=None, length_axis='height', width_axis=None,
         qty_rule='width'),  # 1 ребро <=800мм, 2 ребра <=900мм, 3 ребра >900мм
    dict(key='jamb', name='Металл стоевые (косяки)', group='box',
         length=2100, width=236, qty=2, length_axis='height', width_axis=None),
    dict(key='mount_ear', name='Металл уши монтажные', group='other',
         length=50, width=200, qty=4, length_axis=None, width_axis=None),
    dict(key='jamb_pocket', name='Металл карман на стоевую под ригеля', group='box',
         length=620, width=230, qty=1, length_axis=None, width_axis=None),
    dict(key='crossbar', name='Металл поперечка', group='box',
         length=1060, width=236, qty=1, length_axis='width', width_axis=None),
    dict(key='threshold', name='Порог', group='box',
         length=933, width=189, qty=1, length_axis='width', width_axis=None),
    dict(key='corner_jamb', name='Металл уголки стоевой', group='other',
         length=2000, width=65, qty=1, length_axis='height', width_axis=None),
    dict(key='corner_crossbar', name='Металл уголки поперечный', group='other',
         length=960, width=65, qty=1, length_axis='width', width_axis=None),
    # заглушка на стоевую (закрытая коробка) — исправлено 2026-07-31 пользователем
    # в исходнике "дверь 2х контурная.xlsx" (та же потерянная разрядность, что у
    # 3к/термолюкса выше): ширина 910→91мм.
    dict(key='plug_jamb_closed', name='Заглушка на стоевую (закрытая коробка)', group='other',
         length=2050, width=91, qty=2, length_axis='height', width_axis=None, box_type='closed'),
    dict(key='plug_jamb_open', name='Заглушка на стоевую (открытая коробка)', group='other',
         length=200, width=910, qty=2, length_axis=None, width_axis=None, box_type='open'),
    dict(key='plug_crossbar_closed', name='Заглушка на поперечку (закрытая коробка)', group='other',
         length=910, width=91, qty=1, length_axis='width', width_axis=None, box_type='closed'),
    dict(key='plug_crossbar_open', name='Заглушка на поперечку (открытая коробка)', group='other',
         length=100, width=190, qty=2, length_axis=None, width_axis=None, box_type='open'),
    dict(key='plug_threshold_closed', name='Заглушка на порог (закрытая коробка)', group='other',
         length=910, width=91, qty=1, length_axis='width', width_axis=None, box_type='closed'),
    dict(key='plug_threshold_open', name='Заглушка на порог (открытая коробка)', group='other',
         length=100, width=190, qty=2, length_axis=None, width_axis=None, box_type='open'),
    dict(key='lock_reinf_long', name='Усилитель замочной части — 1 замок длинный', group='leaf',
         length=348, width=163, qty=1, length_axis=None, width_axis=None, lock_len='длинный'),
    dict(key='lock_reinf_short', name='Усилитель замочной части — 1 замок короткий', group='leaf',
         length=167, width=100, qty=1, length_axis=None, width_axis=None, lock_len='короткий'),
    dict(key='lock_reinf_medium', name='Усилитель замочной части — 1 замок средний', group='leaf',
         length=200, width=140, qty=1, length_axis=None, width_axis=None, lock_len='средний'),
    dict(key='lock_reinf_double', name='Усилитель замочной части — 2 замка', group='leaf',
         length=620, width=430, qty=1, length_axis=None, width_axis=None, lock_len='2locks'),
    dict(key='hinge_reinf_2', name='Усилитель петель — 2 петли', group='box',
         length=200, width=35, qty=2, length_axis=None, width_axis=None, hinge_count=2),
    dict(key='hinge_reinf_3', name='Усилитель петель — 3 петли', group='box',
         length=200, width=36, qty=3, length_axis=None, width_axis=None, hinge_count=3),
    dict(key='hinge_reinf_4', name='Усилитель петель — 4 петли', group='box',
         length=200, width=37, qty=4, length_axis=None, width_axis=None, hinge_count=4),
    dict(key='hinge_reinf_6', name='Усилитель петель — 6 петель', group='box',
         length=200, width=38, qty=6, length_axis=None, width_axis=None, hinge_count=6),
    # исправлено пользователем в исходнике: было 1.15м (похоже на опечатку/копию
    # исправление разрядности по актуальному источнику Calc: 115×219мм, qty=7 на дверь
    dict(key='hinge_jamb_reinf', name='Усилитель петлевой стоевой полотна', group='leaf',
         length=115, width=219, qty=7, length_axis=None, width_axis=None),
]

STEEL_PARTS_3K = [
    # width=1180 (было 1250) — синхронизировано с реальным расходом листа полотна
    # на референсной ширине 960мм из REAL_SHEET_TYPES_BY_DOOR_TYPE['3k'] (подтверждено
    # пользователем 2026-07-20); при максимуме ширины двери 1010мм (см. MAX_WIDTH_BY_DOOR_TYPE)
    # это даёт 1180+50=1230мм — укладывается в максимальный лист 1250мм.
    dict(key='leaf_outer', name='Металл полотно (наружный лист)', group='leaf',
         length=2280, width=1180, qty=1, length_axis='height', width_axis='width'),
    dict(key='leaf_inner', name='Металл внутренний лист на полотно', group='leaf',
         length=2200, width=1130, qty=1, length_axis='height', width_axis='width'),
    dict(key='rib', name='Металл ребро жёсткости', group='leaf',
         length=1970, width=250, qty=None, length_axis='height', width_axis=None,
         qty_rule='width'),
    dict(key='jamb', name='Металл стоевые (косяки)', group='box',
         length=2115, width=305, qty=2, length_axis='height', width_axis=None),
    dict(key='mount_ear', name='Металл уши монтажные', group='other',
         length=50, width=200, qty=4, length_axis=None, width_axis=None),
    dict(key='jamb_pocket', name='Металл карман на стоевую под ригеля', group='box',
         length=660, width=530, qty=1, length_axis=None, width_axis=None),
    dict(key='crossbar', name='Металл поперечка', group='box',
         length=305, width=1091, qty=1, length_axis=None, width_axis='width'),
    dict(key='threshold', name='Порог', group='box',
         length=246, width=943, qty=1, length_axis=None, width_axis='width'),
    dict(key='corner_jamb', name='Металл уголки стоевой', group='other',
         length=2115, width=65, qty=1, length_axis='height', width_axis=None),
    dict(key='corner_crossbar', name='Металл уголки поперечный', group='other',
         length=1091, width=65, qty=1, length_axis='width', width_axis=None),
    # closed-box заглушки — исправлено 2026-07-31 пользователем в исходнике
    # "дверь 3х контурная.xlsx": была потеряна разрядность (лишний порядок,
    # напр. 1.2м вместо 0.12м) у стоевой/поперечки/порога — подтверждено
    # пользователем по факту сверки с ПДФ-чертежами.
    dict(key='plug_jamb_closed', name='Заглушка на стоевую (закрытая коробка)', group='other',
         length=2050, width=120, qty=2, length_axis='height', width_axis=None, box_type='closed'),
    dict(key='plug_jamb_open', name='Заглушка на стоевую (открытая коробка)', group='other',
         length=200, width=120, qty=6, length_axis=None, width_axis=None, box_type='open'),
    dict(key='plug_crossbar_closed', name='Заглушка на поперечку (закрытая коробка)', group='other',
         length=120, width=895, qty=1, length_axis=None, width_axis='width', box_type='closed'),
    dict(key='plug_crossbar_open', name='Заглушка на поперечку (открытая коробка)', group='other',
         length=100, width=120, qty=2, length_axis=None, width_axis=None, box_type='open'),
    dict(key='plug_threshold_closed', name='Заглушка на порог (закрытая коробка)', group='other',
         length=120, width=895, qty=1, length_axis=None, width_axis='width', box_type='closed'),
    dict(key='plug_threshold_open', name='Заглушка на порог (открытая коробка)', group='other',
         length=100, width=120, qty=2, length_axis=None, width_axis=None, box_type='open'),
    dict(key='lock_reinf_long', name='Усилитель замочной части — 1 замок длинный', group='leaf',
         length=380, width=163, qty=1, length_axis=None, width_axis=None, lock_len='длинный'),
    dict(key='lock_reinf_short', name='Усилитель замочной части — 1 замок короткий', group='leaf',
         length=100, width=167, qty=1, length_axis=None, width_axis=None, lock_len='короткий'),
    dict(key='lock_reinf_double', name='Усилитель замочной части — 2 замка', group='leaf',
         length=530, width=660, qty=1, length_axis=None, width_axis=None, lock_len='2locks'),
    dict(key='hinge_reinf_2', name='Усилитель петель — 2 петли', group='box',
         length=200, width=35, qty=2, length_axis=None, width_axis=None, hinge_count=2),
    dict(key='hinge_reinf_3', name='Усилитель петель — 3 петли', group='box',
         length=200, width=36, qty=3, length_axis=None, width_axis=None, hinge_count=3),
    dict(key='hinge_reinf_4', name='Усилитель петель — 4 петли', group='box',
         length=200, width=37, qty=4, length_axis=None, width_axis=None, hinge_count=4),
    dict(key='hinge_reinf_6', name='Усилитель петель — 6 петель', group='box',
         length=200, width=38, qty=6, length_axis=None, width_axis=None, hinge_count=6),
    # тот же размер, что и в 2х-контурной (115×2190мм) — сам файл 3х-контурной
    # пользователь не менял (там всё ещё 1.15м), но это явно та же деталь,
    # исправление разрядности по актуальному источнику Calc; qty=1 (не 7)
    dict(key='hinge_jamb_reinf', name='Усилитель петлевой стоевой полотна', group='leaf',
         length=115, width=219, qty=1, length_axis=None, width_axis=None),
]

# 3х-контурная с терморазрывом: отдельный набор деталей (не "3к + доп. уплотнитель") —
# добавлены детали "притвора" под термовставку, и у этой двери есть ТОЛЬКО открытая
# коробка (закрытых вариантов заглушек в исходнике нет вообще), усилитель замочной
# части один на все случаи (не зависит от кол-ва замков), сварка/сборка — фиксированные
# значения (не выбор клеевая/сварная), у монтажных ушей другие опции количества (1/6).
STEEL_PARTS_THERMO = [
    dict(key='leaf_outer', name='Металл полотно (наружный лист)', group='leaf',
         length=2300, width=1250, qty=1, length_axis='height', width_axis='width'),
    dict(key='leaf_inner', name='Металл внутренний лист на полотно', group='leaf',
         length=2180, width=1150, qty=1, length_axis='height', width_axis='width'),
    dict(key='rib', name='Металл ребро жёсткости', group='leaf',
         length=1970, width=250, qty=None, length_axis='height', width_axis=None,
         qty_rule='width'),
    dict(key='jamb', name='Металл стоевые (косяки)', group='box',
         length=2115, width=198, qty=2, length_axis='height', width_axis=None),
    dict(key='jamb_pritvor', name='Металл стоевые притвора', group='box',
         length=2050, width=164, qty=2, length_axis='height', width_axis=None),
    dict(key='mount_ear', name='Металл уши монтажные', group='other',
         length=50, width=200, qty=6, length_axis=None, width_axis=None),
    dict(key='jamb_pocket', name='Металл карман на стоевую под ригеля', group='box',
         length=620, width=230, qty=1, length_axis=None, width_axis=None),
    dict(key='crossbar', name='Металл поперечка', group='box',
         length=1091, width=198, qty=1, length_axis='width', width_axis=None),
    dict(key='crossbar_pritvor', name='Металл поперечка притвора', group='box',
         length=887, width=164, qty=1, length_axis='width', width_axis=None),
    dict(key='threshold', name='Порог', group='box',
         length=943, width=140, qty=1, length_axis='width', width_axis=None),
    dict(key='threshold_pritvor', name='Порог притвора', group='box',
         length=887, width=169, qty=1, length_axis='width', width_axis=None),
    dict(key='corner_jamb', name='Металл уголки стоевой', group='other',
         length=2115, width=750, qty=2, length_axis='height', width_axis=None),
    dict(key='corner_crossbar', name='Металл уголки поперечный', group='other',
         length=1091, width=750, qty=2, length_axis='width', width_axis=None),
    dict(key='plug_jamb_pritvor_open', name='Заглушка на стоевую притворную (открытая коробка)', group='other',
         length=750, width=430, qty=10, length_axis='height', width_axis=None),
    dict(key='plug_jamb_open', name='Заглушка на стоевую (открытая коробка)', group='other',
         length=125, width=76, qty=6, length_axis=None, width_axis=None),
    dict(key='plug_crossbar_pritvor_open', name='Заглушка на поперечку притворную (открытая коробка)', group='other',
         length=75, width=43, qty=2, length_axis='width', width_axis=None),
    dict(key='plug_crossbar_open', name='Заглушка на поперечку (открытая коробка)', group='other',
         length=91, width=73, qty=2, length_axis=None, width_axis=None),
    dict(key='plug_threshold_pritvor_open', name='Заглушка на порог притворный (открытая коробка)', group='other',
         length=75, width=43, qty=2, length_axis='width', width_axis=None),
    dict(key='plug_threshold_open', name='Заглушка на порог (открытая коробка)', group='other',
         length=91, width=73, qty=2, length_axis=None, width_axis=None),
    # один общий усилитель замочной части — не зависит от 1/2 замков (в файле
    # только этот вариант, отдельных "длинный/короткий" для термо нет)
    dict(key='lock_reinf_thermo', name='Усилитель замочной части', group='leaf',
         length=150, width=650, qty=1, length_axis=None, width_axis=None),
    dict(key='hinge_reinf_2', name='Усилитель петель — 2 петли', group='box',
         length=200, width=35, qty=2, length_axis=None, width_axis=None, hinge_count=2),
    dict(key='hinge_reinf_3', name='Усилитель петель — 3 петли', group='box',
         length=200, width=36, qty=3, length_axis=None, width_axis=None, hinge_count=3),
    dict(key='hinge_reinf_4', name='Усилитель петель — 4 петли', group='box',
         length=200, width=37, qty=4, length_axis=None, width_axis=None, hinge_count=4),
    dict(key='hinge_reinf_6', name='Усилитель петель — 6 петель', group='box',
         length=200, width=38, qty=6, length_axis=None, width_axis=None, hinge_count=6),
    dict(key='hinge_jamb_reinf', name='Усилитель петлевой стоевой полотна', group='leaf',
         length=115, width=219, qty=1, length_axis=None, width_axis=None),
]

# Термолюкс (премиум-сегмент) — своя, отдельная от thermo, размерная база деталей короба
# (Термолюкс.xlsx, лист "Дверь 3х контурная термолюкс", строки 5-29 + чертёж
# "Термолюкс 960х2050.pdf"). В отличие от thermo, в исходнике ЕСТЬ оба варианта
# короба (закрытая И открытая), поэтому box_type здесь — реальный выбор, не
# скрыт как у thermo; усилитель замка — один универсальный (как у thermo, не
# зависит от 1/2 замков); нет отдельных "притворных" заглушек (в файле их
# просто нет, в отличие от thermo). Полотно/декор (филёнки+остекление+ковка) —
# отдельно в FILENKA_DATA, т.к. это не деталь короба, а надстройка над полотном.
STEEL_PARTS_TERMOLUX = [
    dict(key='leaf_outer', name='Металл полотно (наружный лист)', group='leaf',
         length=2240, width=1250, qty=1, length_axis='height', width_axis='width'),
    dict(key='leaf_inner', name='Металл внутренний лист на полотно', group='leaf',
         length=2180, width=1150, qty=1, length_axis='height', width_axis='width'),
    dict(key='rib', name='Металл ребро жёсткости', group='leaf',
         length=1970, width=250, qty=None, length_axis='height', width_axis=None,
         qty_rule='width'),
    dict(key='jamb', name='Металл стоевые (косяки)', group='box',
         length=2115, width=194, qty=2, length_axis='height', width_axis=None),
    dict(key='jamb_pritvor', name='Металл стоевые притвора', group='box',
         length=2050, width=164, qty=2, length_axis='height', width_axis=None),
    dict(key='mount_ear', name='Металл уши монтажные', group='other',
         length=50, width=200, qty=6, length_axis=None, width_axis=None),
    dict(key='jamb_pocket', name='Металл карман на стоевую под ригеля', group='box',
         length=620, width=230, qty=1, length_axis=None, width_axis=None),
    dict(key='crossbar', name='Металл поперечка', group='box',
         length=1091, width=194, qty=1, length_axis='width', width_axis=None),
    dict(key='crossbar_pritvor', name='Металл поперечка притвора', group='box',
         length=958, width=150, qty=1, length_axis='width', width_axis=None),
    dict(key='threshold', name='Порог', group='box',
         length=958, width=130, qty=1, length_axis='width', width_axis=None),
    dict(key='threshold_pritvor', name='Порог притвора', group='box',
         length=958, width=152, qty=1, length_axis='width', width_axis=None),
    dict(key='corner_jamb', name='Металл уголки стоевой', group='other',
         length=2115, width=750, qty=2, length_axis='height', width_axis=None),
    dict(key='corner_crossbar', name='Металл уголки поперечный', group='other',
         length=1091, width=750, qty=2, length_axis='width', width_axis=None),
    # closed-box заглушки — исправлено 2026-07-31 пользователем в исходнике
    # "Термолюкс.xlsx" (потерянная разрядность, тот же баг, что и у 3к-контурной).
    dict(key='plug_jamb_closed', name='Заглушка на стоевую (закрытая коробка)', group='other',
         length=2050, width=91, qty=2, length_axis='height', width_axis=None, box_type='closed'),
    dict(key='plug_jamb_open', name='Заглушка на стоевую (открытая коробка)', group='other',
         length=200, width=910, qty=2, length_axis=None, width_axis=None, box_type='open'),
    dict(key='plug_crossbar_closed', name='Заглушка на поперечку (закрытая коробка)', group='other',
         length=91, width=885, qty=1, length_axis='width', width_axis=None, box_type='closed'),
    dict(key='plug_crossbar_open', name='Заглушка на поперечку (открытая коробка)', group='other',
         length=100, width=191, qty=2, length_axis=None, width_axis=None, box_type='open'),
    dict(key='plug_threshold_closed', name='Заглушка на порог (закрытая коробка)', group='other',
         length=91, width=885, qty=1, length_axis='width', width_axis=None, box_type='closed'),
    dict(key='plug_threshold_open', name='Заглушка на порог (открытая коробка)', group='other',
         length=100, width=191, qty=2, length_axis=None, width_axis=None, box_type='open'),
    # один общий усилитель замка — не зависит от 1/2 замков (как у thermo)
    dict(key='lock_reinf_termolux', name='Усилитель замочной части', group='leaf',
         length=150, width=650, qty=1, length_axis=None, width_axis=None),
    dict(key='hinge_reinf_2', name='Усилитель петель — 2 петли', group='box',
         length=200, width=35, qty=2, length_axis=None, width_axis=None, hinge_count=2),
    dict(key='hinge_reinf_3', name='Усилитель петель — 3 петли', group='box',
         length=200, width=36, qty=3, length_axis=None, width_axis=None, hinge_count=3),
    dict(key='hinge_reinf_4', name='Усилитель петель — 4 петли', group='box',
         length=200, width=37, qty=4, length_axis=None, width_axis=None, hinge_count=4),
    dict(key='hinge_reinf_6', name='Усилитель петель — 6 петель', group='box',
         length=200, width=38, qty=6, length_axis=None, width_axis=None, hinge_count=6),
    # тот же размер 115×219мм, что и у 2к/3к/thermo
    dict(key='hinge_jamb_reinf', name='Усилитель петлевой стоевой полотна', group='leaf',
         length=115, width=219, qty=1, length_axis=None, width_axis=None),
]

STEEL_PARTS_BY_TYPE = {'2k': STEEL_PARTS_2K, '3k': STEEL_PARTS_3K, 'thermo': STEEL_PARTS_THERMO,
                        'termolux': STEEL_PARTS_TERMOLUX}
MOUNT_EAR_OPTIONS_BY_TYPE = {'2k': [4, 6], '3k': [4, 6], 'thermo': [1, 6], 'termolux': [1, 6]}

# Детали, чей L×Ш в STEEL_PARTS_BY_TYPE не годится для площади/стоимости в печатной
# таблице export_to_excel(). Раньше здесь был 'plug_jamb_closed' (2050×910мм у 2к,
# 2050×1200мм у 3к — подтверждено пользователем 2026-07-28, показывало абсурдные
# ~3.7м²/23000₽) — но 2026-07-31 пользователь нашёл настоящую причину (потерянная
# разрядность в исходных Excel-файлах "дверь 2х/3х контурная.xlsx"/"Термолюкс.xlsx"
# — было, напр., 1.2м вместо 0.12м) и поправил файлы; STEEL_PARTS_* обновлены под
# исправленные значения (2050×91мм у 2к/термолюкса, 2050×120мм у 3к) — теперь размер
# реальный, скрывать больше не нужно. Набор оставлен пустым (не удалён), чтобы можно
# было быстро добавить сюда ключ, если найдётся ещё одна деталь с похожей проблемой.
NO_AREA_DISPLAY_KEYS = set()

# Реальные соотношения "листов на N дверей" — по чертежам раскроя из папки
# "Калькулятор металл/" (Б70=2k, Т100=3k, Терм3=thermo, Термолюкс=termolux; сверено
# один-в-один по размерам стоевой/порога/поперечины со STEEL_PARTS_*). Полотно и короб
# кроятся по 1 (иногда 2) листа на дверь — большие листы, размер берётся с реального
# чертежа для типа двери, масштабируется вместе с дверью (см. _scaled_sheet_dims_mm).
# Мелкие детали (усилитель замка, заглушки) — отдельные листы, с одного выходит сразу
# на много дверей (12-19) — так подтверждено чертежами у 2k/3k; у thermo/termolux
# отдельных листов на мелкие детали на чертеже нет вообще (кроятся из остатков
# полотна/короба бесплатно) — подтверждено пользователем 2026-07-18.
# ДОПУЩЕНИЕ: чертежи даны только для референсного размера 960×2050мм — для другого
# размера двери большие листы (полотно/короб) масштабируются аддитивно тем же
# способом, что и обычные детали; мелкие листы (лок-рамка/заглушки) считаются
# фиксированного размера независимо от размера двери (в STEEL_PARTS_* эти детали и
# так не растут с дверью — length_axis/width_axis=None).
REAL_SHEET_TYPES_BY_DOOR_TYPE = {
    # 2k — сверено дважды по реальным данным заказа 234×Х70=2k, 960×2050:
    # 1) счёт №1141 + "расход металла к счету 1141.jpg" (партия целиком);
    # 2) "себестоимость Х-70 с тиснением Лазурь 7024 960х2050 июль 75.xlsx" —
    # прямой расход НА ОДНУ дверь, самый точный источник (расход листа полотна=1,
    # коробки=0.5, поперечки=0.125, порога=0.125 — совпадает год-в-год с расчётом
    # по счёту №1141: короб 2.0 дв./лист, поперечка/порог 8 дв./лист). Отдельного
    # листа на "уголки стоевые" в этом файле нет вообще — усилители (замковые +
    # петлевые + петлевой стоевой) считаются одной строкой ПО ВЕСУ (3кг/дверь), не
    # отдельным листом (см. REINFORCEMENT_WEIGHT_KG_BY_TYPE ниже) — это и объясняло
    # прежнее сильное завышение (qty=7 у "усилитель петлевой стоевой полотна" в
    # исходном xlsx было опечаткой/ошибкой, реальный вес всех усилителей вместе —
    # всего 3кг, а не 16+кг, как выходило по сумме площади плюс qty=7).
    '2k': [
        dict(group='leaf', width_mm=1150, length_mm=2170, thickness_param='thickness_leaf',
             doors_per_sheet=1, scales=True),  # металл полотно (расход=1)
        dict(group='box', width_mm=1250, length_mm=2110, thickness_param='thickness_box',
             doors_per_sheet=2, scales=True),  # металл коробка (расход=0.5)
        dict(group='other', width_mm=1050, length_mm=2020, thickness_param='thickness_box',
             doors_per_sheet=8, scales=False),  # металл поперечка (расход=0.125)
        dict(group='other', width_mm=1050, length_mm=1820, thickness_param='thickness_box',
             doors_per_sheet=8, scales=False),  # металл порог (расход=0.125)
    ],
    '3k': [
        # Расход полотна на референсной ширине 960мм — 1180мм (подтверждено
        # пользователем 2026-07-20; максимум ширины двери для 3к — 1010мм, см.
        # MAX_WIDTH_BY_DOOR_TYPE/check_max_width, дальше лист уже не помещается).
        dict(group='leaf', width_mm=1180, length_mm=2280, thickness_param='thickness_leaf',
             doors_per_sheet=1, scales=True),
        dict(group='box', width_mm=1250, length_mm=2130, thickness_param='thickness_box',
             doors_per_sheet=2, scales=True),
        dict(group='other', width_mm=1250, length_mm=880, thickness_param='thickness_leaf',
             doors_per_sheet=19, scales=False),  # усилитель замка
        dict(group='other', width_mm=1250, length_mm=1970, thickness_param='thickness_leaf',
             doors_per_sheet=16, scales=False),  # заглушка на стоевую
        dict(group='other', width_mm=1250, length_mm=2390, thickness_param='thickness_box',
             doors_per_sheet=5, scales=False),  # заглушка на порог/поперечку
    ],
    'thermo': [
        dict(group='leaf', width_mm=1250, length_mm=2300, thickness_param='thickness_leaf',
             doors_per_sheet=1, scales=True),
        dict(group='box', width_mm=1250, length_mm=2130, thickness_param='thickness_box',
             doors_per_sheet=1, scales=True),
    ],
    'termolux': [
        dict(group='leaf', width_mm=1250, length_mm=2240, thickness_param='thickness_leaf',
             doors_per_sheet=1, scales=True),
        dict(group='box', width_mm=1250, length_mm=2130, thickness_param='thickness_box',
             doors_per_sheet=1, scales=True),
    ],
}

# Усилители (замковые + петлевые + петлевой стоевой, вместе) — по факту считаются
# ПО ВЕСУ на дверь, не отдельным листом (см. "себестоимость Х-70..." — расход=3кг,
# подтверждено 2026-07-18). Для 3k/thermo/termolux такого прямого подтверждения нет —
# у них "усилитель замка" по-прежнему в REAL_SHEET_TYPES_BY_DOOR_TYPE как лист на
# несколько дверей (старое допущение по чертежу), не переведён на вес.
REINFORCEMENT_WEIGHT_KG_BY_TYPE = {'2k': 3.0}


def _scaled_sheet_dims_mm(entry, width_mm, height_mm, box_length_delta_mm=0):
    """Аддитивное масштабирование большого листа (полотно/короб) вместе с дверью —
    длина растёт с высотой всегда, ширина — с шириной двери только у полотна (короб
    кроится из рулона фиксированной ширины). Мелкие листы (scales=False) — фиксированного
    размера, не растут с дверью. box_length_delta_mm — доп. отклонение длины отреза
    короба от толщины полотна (см. LEAF_THICKNESS_REFERENCE_MM) — подтверждено
    пользователем 2026-07-23: на сколько толщина полотна отличается от референсной,
    настолько же меняется длина отреза короба."""
    length, width = entry['length_mm'], entry['width_mm']
    if entry.get('scales'):
        length += (height_mm - BASE_HEIGHT_MM)
        if entry['group'] == 'leaf':
            width += (width_mm - BASE_WIDTH_MM)
    if entry['group'] == 'box':
        length += box_length_delta_mm
    return max(length, 1), max(width, 1)

# Толщина этой детали (2/3мм) не входит в общий список 0.8-1.8 — отдельная опция,
# нужна только при выборе конструкции "2-сторонний МДФ"
HINGE_REINF_2SIDE_MDF = dict(
    key='hinge_reinf_2side_mdf', name='Усилитель петель (2-сторонний МДФ)', group='box',
    length=120, width=65, qty=1, length_axis=None, width_axis=None,
)

LOCK_LENGTHS_BY_TYPE = {
    '2k': ['длинный', 'средний', 'короткий'],
    '3k': ['длинный', 'короткий'],  # у 3х-контурной нет "среднего" — только у 2х-контурной
    'thermo': [],  # у терморазрыва один универсальный усилитель, длина не выбирается
    'termolux': [],  # как и у thermo — один универсальный усилитель замка
}
HINGE_COUNTS = [2, 3, 4, 6]

# ============================================================================
# ТЕРМОЛЮКС — ФИЛЁНКИ + ОСТЕКЛЕНИЕ + КОВКА (Термолюкс.xlsx, строки 135-195).
# Только у термолюкса. Ребро жёсткости (труба 40×20, 2 шт) — одно и то же для
# любого кол-ва филёнок ("не важно", файл сам так и говорит). glass_positions —
# ИМЕНОВАННЫЕ позиции (не все филёнки способны остекляться — у 3х-филёнчатой,
# например, в файле есть размер рамки только на верхнюю и нижнюю, средняя
# всегда глухая), каждая позиция включается/выключается НЕЗАВИСИМО (подтверждено
# пользователем — клиент реально может остеклить одну филёнку, а остальные
# оставить глухими). kovka_inside/kovka_outside — {'center': (длина_мм, кол-во),
# 'crossbars': (...)}, труба 10×10 (внутри) / 15×15 (снаружи); это ОДНА ковка на
# всю дверь (в файле не разбита по позициям), включается, если остеклена хотя бы
# одна филёнка; None — вариант не предусмотрен в источнике (у 1-филёнки, например,
# нет "снаружи" вообще). Цены на трубу и на лист 5мм под накладную ковку в
# источнике не указаны — подтверждено пользователем ставить 0₽ как заглушку.
# ============================================================================
FILENKA_OPTIONS = [1, 2, 3, 6, 8, 10]
FILENKA_RIB_LENGTH_MM = 1980
FILENKA_RIB_QTY = 2
FILENKA_POSITION_LABELS = {'single': 'Единая (вся дверь)', 'top': 'Верхняя', 'bottom': 'Нижняя'}

FILENKA_DATA = {
    # glass_positions: (ширина_мм, высота_мм, кол-во отрезков трубы) — порядок
    # подтверждён 2026-07-17 по реальным фото моделей (1F/2F/3F/10F): в
    # исходнике xlsx числа шли как "длинна/ширина" колонки, но которое из них
    # реально ширина/высота ПРОЁМА — не было ясно (для стоимости неважно,
    # площадь/периметр симметричны, но для схемы важно). Пример: у 2х-филёнчатой
    # верхняя филёнка на фото — узкая и ВЫСОКАЯ, нижняя — шире и НИЗКАЯ; у
    # 10-филёнчатой центральная стеклянная полоса — узкая и очень высокая.
    1: {
        'glass_positions': {'single': (488, 1576, 2)},
        'kovka_inside': {'center': (1576, 1), 'crossbars': (488, 3)},
        'kovka_outside': None,
    },
    2: {
        'glass_positions': {'top': (488, 902, 2), 'bottom': (489, 400, 2)},
        'kovka_inside': {'center': (900, 1), 'crossbars': (488, 2)},
        'kovka_outside': {'center': (900, 1), 'crossbars': (488, 2)},
    },
    3: {
        # средняя (3-я) филёнка в файле не имеет рамки под стекло вообще —
        # у 3х-филёнчатой остеклять можно только верхнюю и/или нижнюю, средняя
        # всегда глухая (разделительный ригель) — подтверждено и фото (средняя
        # полоса заметно короче верхней/нижней панелей)
        'glass_positions': {'top': (488, 898, 2), 'bottom': (489, 450, 2)},
        'kovka_inside': {'center': (900, 1), 'crossbars': (488, 2)},
        'kovka_outside': {'center': (900, 1), 'crossbars': (488, 2)},
    },
    6: {
        # 2 колонки × 3 панели (квадрат сверху/длинная посередине/квадрат снизу),
        # только глухая — подтверждено реальными фото 6Ф (Калькулятор металл/
        # Входные/, 2026-07-23), остекления/ковки в этой модели нет.
        'glass_positions': None,
        'kovka_inside': None,
        'kovka_outside': None,
    },
    8: {
        'glass_positions': None,  # подтверждено: 8-филёнчатая только глухая
        'kovka_inside': None,
        'kovka_outside': None,
    },
    10: {
        # РЕАЛЬНАЯ раскладка по фото (10F-SO-STEKLOM/10F-GLUHAYA), СОВСЕМ не
        # горизонтальные полосы, как рисовалось раньше: 3 колонки — слева и
        # справа по 3 глухие панели (маленький квадрат сверху, длинная посередине,
        # маленький квадрат снизу), в центре — узкая высокая стеклянная полоса
        # с ковкой (декоративные скобы+квадратные медальоны). Остекление тут
        # всё ещё "всё или ничего" (одна общая центральная полоса, не 10
        # независимых филёнок) — цифра "10" в названии похоже считает не панели,
        # а декоративные элементы модели (уточнить у пользователя при случае).
        'glass_positions': {'single': (200, 1290, 2)},
        'kovka_inside': {'center': (1290, 1), 'crossbars': (200, 3)},
        'kovka_outside': {'center': (1290, 1), 'crossbars': (200, 3)},
        # накладная ковка — доп. вариант только у 10-филёнчатой, отдельный
        # материал (лист 5мм), а не труба
        'kovka_overlay_area_m2': round(1290 * 200 / 1_000_000, 3),
    },
}

TUBE_PRICE_PER_M = {'40x20': 0, '25x25': 0, '10x10': 0, '15x15': 0}  # цена уточняется
KOVKA_OVERLAY_SHEET_PRICE_PER_M2 = 0  # лист 5мм под накладную ковку — цена уточняется

# ============================================================================
# ФУРНИТУРА И МАТЕРИАЛЫ — актуальные цены (не из xlsx, отдельно подтверждены пользователем).
# Общие для обоих типов двери (не зависят от 2х/3х-контурности).
# ============================================================================
HINGES = {
    'italy': ('Петли Италия', 140),
    'china': ('Петли Китай (простые)', 50),
    'flag': ('Петли на флажке', 70),
}

PAINT = {
    'muar_9005': ('Муар, чёрный RAL 9005', 400),
    'shagreen_std': ('Шагрень (9003/9016/7035)', 500),
    'copper': ('Медь', 600),
    'black_boucle': ('Чёрный букле', 500),
    'matte_metallic': ('Глубокоматовая шагрень с металликом (7016/8019)', 750),
    'custom_ral': ('Другой RAL — цена по запросу', None),  # ручной ввод цены
}

FOAM_DENSITY = {
    10: 3000,
    40: 0, 50: 0, 60: 0, 80: 0,  # цена пока не прописана
}
IZOVOL_DENSITY = {
    50: 4250, 60: 0, 70: 0, 90: 6600, 100: 0, 110: 0, 125: 12950, 150: 15650,
}
MINVATA_PRICE = 0  # 50кг/м3, цена пока не прописана
PENOPLEX_LOCK_PRICE = 8800  # 45кг/м3, для утепления замковых скважин, р/м3
FOLGOIZOL_PRICE = 145  # р/м2

MACROMER_GLUE_PRICE = 410  # р/кг — клей для сборки сэндвича полотна (металл-утеплитель-металл/МДФ)
LIQUID_NAILS_PRICE = 0  # р/кг — жидкие гвозди для наружной МДФ-панели, цена уточняется (задать в админке)
# Клей макромер — 2 порции на дверь (под утеплитель и над ним), порция зависит
# от типа наполнения (плитный утеплитель гуще/толще пенопласта). Подтверждено
# пользователем 2026-07-21.
MACROMER_GLUE_PORTION_BY_FILL = {'foam': 0.25, 'izovol': 0.25, 'minvata': 0.25}  # кг, за 1 порцию
OUTER_PANEL_GLUE_KG = 0.028  # жидкие гвозди на наружную МДФ-панель, 28г (фикс., подтверждено 2026-07-21)

# Плёнка ПВХ — прайс "Стоимость комплектующих металлических дверей (по заказам
# 2026 г.).xls", разделы "ПЛЕНКИ"/"Пленка ПВХ". Цена за пог.м при ширине рулона
# 1400мм (или 1260мм — указано отдельно), ширина рулона покрывает ширину
# полотна целиком, поэтому расход считается по ДЛИНЕ отреза, не по площади.
PVC_FILM_PRICE_LIST = [
    ('БЕЛЫЙ бланко', 120.95, 1400),
    ('Венге', 125.69, 1400),
    ('Капучино', 126.12, 1400),
    ('Белое дерево', 110.92, 1260),
    ('Венге ГринВуд', 102.17, 1400),
    ('Венге распил Кофе', 111.7, 1400),
    ('Дуб золотой', 102.17, 1400),
    ('Дуб коньячный', 105.37, 1400),
    ('Ель Карпатская', 110.92, 1400),
    ('Роял вуд Белый', 149.45, 1400),
    ('Роял вуд Графит', 283.56, 1400),
    ('Сандал Серый', 120.0, 1400),
    ('Ясень Ривьера Айс', 69.33, 1400),
    ('Almon 1400*0,18мм plenki.com', 96.66, 1400),
    ('Black Shell 1400*0,2мм', 106.25, 1400),
    ('Graphite Shell 1400*0,2мм', 109.82, 1400),
    ('Look Art 1400*0,15мм plenki.com', 77.03, 1400),
    ('Nordic Oak 1260*0,12мм plenki.com', 60.25, 1260),
    ('Slate Art 1400*0,15мм plenki.com', 84.43, 1400),
    ('White Pro 1400*0,15мм plenki.com', 80.24, 1400),
    ('TF 92 IE-X-38 SJ36 (Black Сarbon, 5,5-6,5 GU) 1400*0,25мм', 187.3, 1400),
    ('TF-53 Бьянко', 112.98, 1400),
    ('TF-53 Венге', 111.13, 1400),
    ('TF-53 Капучино', 111.13, 1400),
    ('Эмалит серый TF 77-IE-X-32 0,18мм', 97.02, 1400),
    ('TF 30 IE-XM-04 Алюминий Браш лайт', 137.72, 1400),
    ('TF 40 IE-X-89 SJ05 (Graphite)', 196.0, 1400),
    ('Белая гладкая', 93.44, 1400),
    ('Бетон графит', 102.52, 1400),
    ('Бетон снежный', 104.27, 1400),
    ('Дуб шале 123 графит', 106.0, 1400),
    ('Дуб шале 127 седой', 106.27, 1400),
    ('Канадский Дуб Арктик горизонтальный', 70.73, 1400),
    ('Канадский Дуб Пацифик горизонтальный', 112.0, 1400),
    ('Каштан Мускат TF 22 IE-3B-88', 124.81, 1400),
    ('Полипропилен Аляска', 129.55, 1400),
    ('Бетон светлый ВДМ', 58.06, 1400),
    ('Бетон тёмный ВДМ', 58.06, 1400),
    ('Графит нубук абсолют AS 1806-EVO', 303.34, 1400),
    ('Ясень белый эво ZB 860-EVO', 215.47, 1400),
    ('Альберо Блэк ZB519', 238.02, 1400),
    ('Венге рифлёный', 133.77, 1400),
    ('Лофт графит ГринВуд', 108.6, 1400),
    ('Лофт черный ГринВуд', 132.95, 1400),
    ('Санд Амарок', 328.55, 1400),
    ('Санд Антрацит', 238.85, 1400),
    ('Венге продольный', 117.0, 1400),
    ('Дуб кантри тёмный', 99.0, 1400),
    ('Дуб шоколадный', 121.43, 1400),
    ('Сандал Белый', 92.0, 1400),
    ('ЭкоДуб', 60.0, 1400),
    ('Дуб Вотан', 92.28, 1400),
]

# Расход плёнки — по длине отреза от рулона (ширина рулона уже покрывает
# ширину полотна целиком, платим за неё всегда целиком независимо от того,
# сколько реально используется — так и заложено ценой ₽/пог.м): и внутренняя,
# и наружная панель клеятся в ПРЕССЕ ФИКСИРОВАННОГО размера — отрез не зависит
# от размера двери, а определяется длиной пресса. Пресс должен ПОЛНОСТЬЮ
# ОКУТАТЬ деталь (деталь(и) кладутся на постамент, плёнка заворачивается за
# края) — поэтому реальный расход БОЛЬШЕ, чем голый размер полотна/детали под
# прессом. Точные цифры расхода — подтверждено пользователем 2026-08-03,
# это УЖЕ ПОЛНЫЙ расход (окутывание+запас вместе, доп. % сверху не нужен —
# заменяет более раннее черновое допущение "запас 5%", см. историю):
# наружный пресс — 2.5м, внутренний — 2.2м. Ширина прессов (наружный/
# наличники — 1400мм, внутренний — 1000мм) подтверждена ранее (2026-07-20) и
# пока не менялась. Раскрой count капасити (наличники/наружная canvas-раскладка/
# фальшфрамуга) и стоимость плёнки теперь считаются ОДНИМ И ТЕМ ЖЕ числом —
# отдельной "сырой" (без запаса) длины больше нет, т.к. сам расход уже полный.
INNER_PRESS_LENGTH_M = 2.2
PVC_FILM_INNER_LENGTH_M = INNER_PRESS_LENGTH_M

# --- Наличники из МДФ (доп. опция, только вместе с наружной панелью) ---
# Пресс для наружной панели/наличников — 1400×2500мм; для внутренней —
# 1000×2200мм. Вместимость по ширине — ГЕОМЕТРИЧЕСКАЯ, не магическая константа
# (см. _nalichnik_capacity): деталь кладётся на постамент с зазором между
# соседними деталями (не от размера пресса, а от необходимости отвода
# инструмента/доступа при окутывании). Стандартный наличник — 75мм, зазор
# 100мм → floor(1400/(75+100)) = 8 деталей на прогон (подтверждено пользователем
# 2026-08-03 — раньше "8" было просто константой без понимания физики, теперь
# выводится по факту детали/зазора, что позволит пересчитать для другого
# профиля наличника). Наличник 22мм Г-образный (закрывает металл вровень с
# наружной панелью) — ДРУГОЙ профиль, зазор у него 150мм (подтверждено
# 2026-08-03), но точная ШИРИНА этого профиля ещё не подтверждена — capacity
# для него пока не выведена, используем только для стандартного 75мм-профиля.
# НАПРАВЛЕННОСТЬ РИСУНКА ПЛЁНКИ (без направленности / гориз. / верт.) тоже
# напрямую влияет на вместимость пресса (подтверждено 2026-08-03) — деталь,
# видимо, нельзя произвольно поворачивать при направленном рисунке, что меняет
# укладку. Конкретное правило/цифра для направленной плёнки ЕЩЁ НЕ дана
# пользователем — _nalichnik_capacity() пока считает только ненаправленный
# (стандартный) случай, направленность не смоделирована.
#
# 1 верхний + 1 боковой наличник клеятся вместе с наружной панелью на том же
# прессе бесплатно (используют её же остаток площади); оставшийся 1 боковой
# наличник на дверь "подсаживается" на отдельный пресс такого же размера —
# считаем по партии (batch_qty) и делим обратно на дверь — тот же приём, что
# в раскрое металла (REAL_SHEET_TYPES_BY_DOOR_TYPE). Подтверждено
# пользователем 2026-07-20.
OUTER_PRESS_WIDTH_M = 1.4
OUTER_PRESS_LENGTH_M = 2.5
PVC_FILM_OUTER_LENGTH_M = OUTER_PRESS_LENGTH_M
NALICHNIK_WIDTH_MM = 75
NALICHNIK_GAP_MM = 100


def _nalichnik_capacity(width_mm=NALICHNIK_WIDTH_MM, gap_mm=NALICHNIK_GAP_MM):
    """Сколько деталей (наличников) помещается в один прогон пресса по ширине
    (1400мм) — деталь+зазор между соседними (см. коммент к константам выше).
    Направленность плёнки пока не смоделирована (недостаточно данных —
    подтверждено пользователем, что она напрямую влияет на вместимость, но
    конкретное правило не дано)."""
    return int((OUTER_PRESS_WIDTH_M * 1000) // (width_mm + gap_mm))


# Зазор между соседними наличниками в прессе — зависит от ТОЛЩИНЫ детали (не
# от ширины и не от произвольного "профиля" — это была неверная модель,
# исправлено 2026-08-03): толще деталь — больше нужно места инструменту на
# окутывание. Подтверждено пользователем: 10/12мм (стандартный плоский
# наличник) — зазор 100мм; 22мм (Г-образный, закрывает металл вровень с
# наружной панелью) — зазор 150мм. Другие толщины (6/8/16мм) НЕ подтверждены —
# селектор толщины наличника (NALICHNIK_THICKNESS_OPTIONS) сознательно
# ограничен только этими тремя значениями, чтобы не подставлять угаданный
# зазор для неподтверждённой толщины.
NALICHNIK_THICKNESS_OPTIONS = [10, 12, 22]
NALICHNIK_GAP_BY_THICKNESS_MM = {10: 100, 12: 100, 22: 150}

# боковых наличников на один доп. пресс — дефолт для стандартного профиля
# (75мм+100мм зазор), теперь выводится геометрически (см. _nalichnik_capacity),
# а не задаётся магическим числом. _nalichnik_articles() пересчитывает это
# заново под конкретные width_mm/profile из params, а не полагается на этот
# дефолт — он остаётся только как справочное значение по умолчанию.
NALICHNIK_PRESS_CAPACITY_SIDE = _nalichnik_capacity()

# Г-образный наличник — ОТДЕЛЬНЫЙ, независимый от толщины признак (не путать
# с гибридным толщина=22мм — это только про зазор/МДФ-цену). Г-образный
# профиль закрывает металлический наличник вровень с наружной панелью и
# требует ДОП. ФРЕЗЕРОВКУ (подтверждено пользователем 2026-08-03: важно
# сохранить как отдельный флаг, а не только как значение толщины — раньше
# по ошибке был схлопнут в один параметр с толщиной). Цена/база расчёта
# фрезеровки ЕЩЁ НЕ дана пользователем — 0 и явная пометка в UI/articles,
# не угадываем (тот же приём, что LIQUID_NAILS_PRICE выше).
LABOR_NALICHNIK_G_OBRAZNYY_MILLING = 0  # ₽/шт (наличник), цена уточняется (задать в админке)

MDF_SHEET_AREA_M2 = 2.8 * 2.07  # лист 2800х2070мм
# МДФ средней плотности («стандарт») — цена ТЕПЕРЬ ОБЩАЯ с межкомнаткой
# (interior_material_cost.MDF_6/8/10/12/16/22), решение пользователя 2026-08-03:
# раньше входные считали свою отдельную цену за лист, она расходилась с
# межкомнаткой на 11-14% (входные были дороже — видимо, устарело). Значения
# ниже — снимок межкомнатских ₽/м² × MDF_SHEET_AREA_M2 (перевод в ₽/лист,
# конвенция входных) НА МОМЕНТ ИМПОРТА — реальный источник правды теперь общий
# admin-реестр (см. database.get_shared_material_overrides()/
# app.apply_shared_material_overrides()), эти толщины БОЛЬШЕ НЕ в
# get_price_registry() этого модуля (редактируются только через общую
# вкладку «Материалы»). 19/28мм у входных нет вообще (не было и раньше).
MDF_STANDARD = {
    6: round(170.88 * MDF_SHEET_AREA_M2), 8: round(221.6 * MDF_SHEET_AREA_M2),
    10: round(260.1 * MDF_SHEET_AREA_M2), 12: round(297.67 * MDF_SHEET_AREA_M2),
    16: round(384.39 * MDF_SHEET_AREA_M2), 22: round(540.26 * MDF_SHEET_AREA_M2),
}
# Высокоплотный МДФ (F) — нет варианта 12мм. Ламинированный (FM, с одной
# стороны белый) — только 22мм. Подтверждено пользователем 2026-07-18.
MDF_HIGH_DENSITY = {
    6: 1282, 8: 1671, 10: 2075, 16: 3098, 22: 4471,
}
MDF_LAMINATED_WHITE_22 = 5774
MDF_DENSITY_OPTIONS = {
    'standard': ('Средней плотности', MDF_STANDARD),
    'high': ('Высокой плотности (F)', MDF_HIGH_DENSITY),
    'laminated_white': ('Ламинированный белый 22мм (FM)', {22: MDF_LAMINATED_WHITE_22}),
}

# --- МДФ: внутренняя панель всегда, наружная — выбираемая опция (кроме
# термолюкса, у него наружная сторона — филёнки+ковка, не гладкая МДФ-панель).
# Внутренняя панель — размеры на референсной ширине 960мм (Размеры панелей по
# металлоконструкциям.xlsx, файл даёт также 860мм; 960 совпадает с BASE_WIDTH_MM
# и используется как база для масштабирования). ДОПУЩЕНИЕ (файл прямо этого не
# утверждает, в нём только 2 контрольные точки 860/960): панель растёт аддитивно
# вместе с дверью так же, как стальные детали.
MDF_PANEL_BASE_960 = {
    '2k': {'inner': (885, 1976)},
    '3k': {'inner': (866, 1949)},
    'thermo': {'inner': (863, 1955)},
    'termolux': {'inner': (910, 1996)},
}
# Наружная панель — теперь доступна на всех типах кроме термолюкса, расход
# считается проще: размер двери + 5% на запас (подтверждено пользователем
# 2026-07-18), а не аддитивным масштабированием от базы, как внутренняя.
MDF_OUTER_WASTE_FACTOR = 1.05


def _mdf_inner_area_m2(door_type, width_mm, height_mm):
    """Площадь внутренней МДФ-панели под текущий размер двери — масштабируется
    аддитивно от базы на 960мм (MDF_PANEL_BASE_960)."""
    bw, bh = MDF_PANEL_BASE_960.get(door_type, MDF_PANEL_BASE_960['3k'])['inner']
    w = bw + (width_mm - BASE_WIDTH_MM)
    h = bh + (height_mm - BASE_HEIGHT_MM)
    return (w / 1000) * (h / 1000)


def _mdf_outer_area_m2(width_mm, height_mm):
    """Площадь наружной МДФ-панели — размер двери + 5% на запас."""
    return (width_mm / 1000) * (height_mm / 1000) * MDF_OUTER_WASTE_FACTOR


def _polygon_area_frac(points):
    """Площадь многоугольника (формула шнуровки/shoelace) в ДОЛЯХ (0..1²) —
    points это [(x_frac, y_frac), ...] относительно ширины/высоты двери, не мм.
    Умножить на реальную площадь двери отдельно (см. _outer_panel_press_articles)."""
    if len(points) < 3:
        return 0.0
    area2 = 0.0
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        area2 += x1 * y2 - x2 * y1
    return abs(area2) / 2


def _outer_panel_press_articles(params, mdf_price_per_m2):
    """Плёнка наружной панели, нарисованной секциями на canvas
    (params['outer_panel_layout'] — [{'points': [(x_frac,y_frac),...],
    'film_name': ...}, ...]) — вместо "1 цвет"/"2 цвета" (ровно 1 или 2
    фикс. прогона пресса, см. ветку else в calculate_cost) считаем ОБЩИЙ ПУЛ
    площади под пресс НА КАЖДЫЙ РАЗЛИЧНЫЙ цвет: секции этого цвета (за всю
    партию batch_qty дверей — раскладка одна на весь заказ). press_runs =
    ceil(площадь_партии/площадь пресса) — несколько мелких кусков одного
    цвета МОГУТ поместиться в 1 прогон, а не "1 прогон на цвет всегда".
    Подтверждено пользователем 2026-07-23 (взамен первой версии, где было "1
    прогон на цвет"). Наличники — своя независимая функция _nalichnik_articles,
    больше не завязана на эту (подтверждено пользователем 2026-07-24: наличники
    доступны и без наружной МДФ-панели)."""
    layout = params.get('outer_panel_layout') or []
    door_width_mm = params.get('width', BASE_WIDTH_MM)
    door_height_mm = params.get('height', BASE_HEIGHT_MM)
    door_area_m2 = (door_width_mm / 1000) * (door_height_mm / 1000)
    press_area_m2 = OUTER_PRESS_WIDTH_M * OUTER_PRESS_LENGTH_M
    batch_qty = max(params.get('batch_qty', 1), 1)

    area_per_door_by_color = {}
    for section in layout:
        film_name = section.get('film_name')
        if not film_name:
            continue
        # Секция-"остаток" (непокрытая нарисованными фигурами часть панели —
        # вся дверь всегда МДФ, покрытие всегда полное, см. app.py) хранит
        # готовую площадь напрямую, без геометрии/points.
        if 'area_m2' in section:
            area_m2 = section['area_m2']
        else:
            area_m2 = _polygon_area_frac(section.get('points', [])) * door_area_m2
        area_per_door_by_color[film_name] = area_per_door_by_color.get(film_name, 0.0) + area_m2

    articles = {}
    for film_name, area_per_door in area_per_door_by_color.items():
        area_batch = area_per_door * batch_qty
        if area_batch <= 0:
            continue
        press_runs = math.ceil(area_batch / press_area_m2) if press_area_m2 > 0 else 0
        film_rate = next((price for name, price, _w in PVC_FILM_PRICE_LIST if name == film_name), 0)
        # PVC_FILM_OUTER_LENGTH_M — полный расход плёнки на 1 прогон (2.5м,
        # окутывание+запас уже внутри, см. коммент к константам выше).
        cost_per_door = (press_runs * film_rate * PVC_FILM_OUTER_LENGTH_M) / batch_qty
        articles[f'Плёнка ПВХ (наружная, {film_name})'] = {
            'sum': round(cost_per_door),
            'unit': f'{film_name}, {press_runs} прогон(ов) на партию {batch_qty} шт. '
                    f'(секции {round(area_per_door, 2)}м²/дверь)',
            'price': film_rate, 'qty': f'{PVC_FILM_OUTER_LENGTH_M} пог.м × {press_runs}'}
    return articles


def _outer_panel_colors_in_use(params):
    """Цвета плёнки, которые дверь и так уже использует на наружной панели (или
    секциях, если раскладка нарисована) — независимо от режима (canvas/1-2
    цвета). Нужно только чтобы понять, "едут" ли наличники бесплатно с уже
    идущим прогоном пресса того же цвета (см. _nalichnik_articles)."""
    door_type = params.get('door_type')
    has_outer_mdf = door_type != 'termolux' and params.get('mdf_outer_side', False)
    if not has_outer_mdf:
        return set()
    layout = params.get('outer_panel_layout') or []
    if layout:
        return {s.get('film_name') for s in layout if s.get('film_name')}
    colors = set()
    if params.get('pvc_film_name_outer'):
        colors.add(params['pvc_film_name_outer'])
    if params.get('has_outer_two_colors') and params.get('pvc_film_name_outer_2'):
        colors.add(params['pvc_film_name_outer_2'])
    return colors


def _nalichnik_articles(params):
    """Наличники из МДФ — независимая опция (подтверждено пользователем
    2026-07-24: доступны ВСЕГДА, не только вместе с наружной МДФ-панелью, свой
    независимый выбор цвета плёнки nalichnik_film_name). Если наружная панель
    двери и так уже красится в ТОТ ЖЕ цвет — 1 верхний + 1 боковой наличник
    едут бесплатно на том же прессе, остаётся досчитать только 1 боковой доп.
    Если панели нет или цвет другой — скидки нет, весь комплект (1 верх.+2
    бок.) идёт отдельным прессом партии.

    Толщина наличника (nalichnik_thickness_mm, см. NALICHNIK_THICKNESS_OPTIONS)
    — НЕЗАВИСИМАЯ от толщины самой наружной МДФ-панели величина (подтверждено
    пользователем 2026-08-03 — наличник может быть 22мм, даже если панель
    6мм), определяет ОДНОВРЕМЕННО: (1) цену МДФ за м² (своя, не наследуется от
    панели) и (2) зазор между деталями в прессе, а значит и вместимость
    (см. NALICHNIK_GAP_BY_THICKNESS_MM/_nalichnik_capacity). Плотность МДФ
    (density) наличника пока не выделена в отдельный параметр — берётся общая
    с наружной панелью (mdf_density_outer)."""
    if not params.get('has_nalichnik_mdf', False):
        return {}
    nal_film_name = params.get('nalichnik_film_name', '')
    if not nal_film_name:
        return {}
    batch_qty = max(params.get('batch_qty', 1), 1)
    press_area_m2 = OUTER_PRESS_WIDTH_M * OUTER_PRESS_LENGTH_M

    nal_width_mm = params.get('nalichnik_width_mm', NALICHNIK_WIDTH_MM)
    nal_thickness_mm = params.get('nalichnik_thickness_mm', NALICHNIK_THICKNESS_OPTIONS[0])
    nal_gap_mm = NALICHNIK_GAP_BY_THICKNESS_MM.get(nal_thickness_mm, NALICHNIK_GAP_MM)
    nal_capacity = _nalichnik_capacity(nal_width_mm, nal_gap_mm)

    nal_density = params.get('mdf_density_outer', params.get('mdf_density', 'standard'))
    nal_price_table = MDF_DENSITY_OPTIONS.get(nal_density, MDF_DENSITY_OPTIONS['standard'])[1]
    nal_price_per_sheet = nal_price_table.get(nal_thickness_mm, 0)
    mdf_price_per_m2 = (nal_price_per_sheet / MDF_SHEET_AREA_M2) if MDF_SHEET_AREA_M2 > 0 else 0

    shares_press = nal_film_name in _outer_panel_colors_in_use(params)
    nal_units_per_door = 1 if shares_press else 3
    press_runs = math.ceil((nal_units_per_door * batch_qty) / nal_capacity)
    nal_mdf_area_batch = press_runs * press_area_m2
    nal_mdf_cost_per_door = (nal_mdf_area_batch * mdf_price_per_m2) / batch_qty
    nal_film_rate = next((price for name, price, _w in PVC_FILM_PRICE_LIST if name == nal_film_name), 0)
    # PVC_FILM_OUTER_LENGTH_M — полный расход плёнки на 1 прогон (2.5м,
    # окутывание+запас уже внутри, см. коммент к константам выше).
    nal_film_cost_per_door = (press_runs * nal_film_rate * PVC_FILM_OUTER_LENGTH_M) / batch_qty
    share_note = '1 верх.+1 бок. — бесплатно с наружной панелью того же цвета' if shares_press \
        else 'отдельный пресс — наружная панель другого цвета или её нет'
    result = {
        'МДФ на наличники': {
            'sum': round(nal_mdf_cost_per_door),
            'unit': f'{nal_thickness_mm}мм, 1 верх.+2 бок. на дверь ({share_note}), '
                    f'{press_runs} пресс(ов) на партию {batch_qty} шт.',
            'price': round(mdf_price_per_m2), 'qty': f'{round(nal_mdf_area_batch / batch_qty, 3)} м²',
            'category': 'extra',
        },
        'Плёнка на наличники': {
            'sum': round(nal_film_cost_per_door),
            'unit': f'{nal_film_name}, {share_note}',
            'price': nal_film_rate, 'qty': f'{press_runs} прогон(ов)',
            'category': 'extra',
        },
    }
    # Г-образный наличник — доп. фрезеровка (закрыть металл вровень с наружной
    # панелью), НЕЗАВИСИМЫЙ от толщины признак (важно как отдельная позиция —
    # подтверждено пользователем 2026-08-03). Цена ещё не дана — 0, явно
    # помечено, не угадываем (см. LABOR_NALICHNIK_G_OBRAZNYY_MILLING).
    if params.get('has_nalichnik_g_obraznyy', False):
        result['Фрезеровка наличника (Г-образный)'] = {
            'sum': round(LABOR_NALICHNIK_G_OBRAZNYY_MILLING * nal_units_per_door),
            'unit': 'цена уточняется (задать в админке)' if LABOR_NALICHNIK_G_OBRAZNYY_MILLING == 0 else '',
            'price': LABOR_NALICHNIK_G_OBRAZNYY_MILLING, 'qty': f'{nal_units_per_door} шт',
            'category': 'extra',
        }
    return result


def _falsh_framuga_articles(params, mdf_price_per_m2):
    """Фальшфрамуга — декоративная накладка НА СТЕНУ над дверью (не часть
    полотна/короба), повторяет дизайн наружной МДФ-панели (тот же цвет плёнки
    — выбирается из уже используемых на панели цветов, см.
    _outer_panel_colors_in_use), площадь считается по реальным размерам
    (falsh_framuga_width_mm × falsh_framuga_height_mm), а не по фиксированным
    "штукам", как наличники — она не делит пресс с панелью (отдельный кусок
    материала со своими габаритами), только МДФ-плита по факту площади (тот же
    5%-запас, что и у самой панели) + плёнка отдельным(и) прогоном(ами) пресса
    по факту площади. Подтверждено пользователем 2026-07-24 (настоящая
    функциональная фрамуга — отдельная, более поздняя задача)."""
    if not params.get('has_falsh_framuga', False):
        return {}
    color = params.get('falsh_framuga_color_source', '')
    if not color:
        return {}
    width_mm = params.get('falsh_framuga_width_mm', 0)
    height_mm = params.get('falsh_framuga_height_mm', 0)
    if width_mm <= 0 or height_mm <= 0:
        return {}
    batch_qty = max(params.get('batch_qty', 1), 1)
    area_m2 = (width_mm / 1000) * (height_mm / 1000) * MDF_OUTER_WASTE_FACTOR
    mdf_cost_per_door = area_m2 * mdf_price_per_m2

    press_area_m2 = OUTER_PRESS_WIDTH_M * OUTER_PRESS_LENGTH_M
    press_runs = math.ceil((area_m2 * batch_qty) / press_area_m2) if press_area_m2 > 0 else 0
    film_rate = next((price for name, price, _w in PVC_FILM_PRICE_LIST if name == color), 0)
    # PVC_FILM_OUTER_LENGTH_M — полный расход плёнки на 1 прогон (2.5м,
    # окутывание+запас уже внутри, см. коммент к константам выше).
    film_cost_per_door = (press_runs * film_rate * PVC_FILM_OUTER_LENGTH_M) / batch_qty

    return {
        'МДФ на фальшфрамугу': {
            'sum': round(mdf_cost_per_door),
            'unit': f'{width_mm}×{height_mm}мм, {press_runs} пресс(ов) на партию {batch_qty} шт.',
            'price': round(mdf_price_per_m2), 'qty': f'{round(area_m2, 3)} м²',
            'category': 'extra',
        },
        'Плёнка на фальшфрамугу': {
            'sum': round(film_cost_per_door),
            'unit': f'{color}',
            'price': film_rate, 'qty': f'{press_runs} прогон(ов)',
            'category': 'extra',
        },
    }


# Стеклопакет (все 4 типа дверей) — во входные всегда 2х-камерный, 2500₽/м².
# Площадь для расчёта округляется вверх до шага 0.5м² (0-0.5м² -> 0.5м²,
# 0.51-1м² -> 1м²) — подтверждено пользователем 2026-07-17. Больше 1м² во
# входные двери стеклопакет не ставится вообще (реальное производственное
# ограничение, не просто верхняя граница округления) — подтверждено отдельно.
# Фацет и внутренняя ковка — фиксированная доплата +1000₽ каждая, НЕ зависит
# от площади (0.5 или 1м² — одна и та же доплата).
GLAZING_PRICE_PER_M2 = 2500
GLAZING_AREA_STEP_M2 = 0.5
GLAZING_MAX_AREA_M2 = 1.0
GLAZING_FACET_SURCHARGE = 1000
GLAZING_KOVKA_SURCHARGE = 1000


# Реальное физическое ограничение ширины — при большей ширине лист полотна не
# помещается в поставляемый рулон (см. MAX_SHEET_W_MM). Подтверждено пользователем
# 2026-07-20, пока только для 3х-контурной.
MAX_WIDTH_BY_DOOR_TYPE = {'3k': 1010}


def check_max_width(params):
    """Максимальная ширина двери для типов, где она физически ограничена
    (см. MAX_WIDTH_BY_DOOR_TYPE) — не абстрактный диапазон UI, реальный лимит листа."""
    door_type = params.get('door_type')
    max_w = MAX_WIDTH_BY_DOOR_TYPE.get(door_type)
    width_mm = params.get('width', BASE_WIDTH_MM)
    if max_w and width_mm > max_w:
        return [f"ширина {width_mm}мм больше максимума {max_w}мм для типа "
                f"«{DOOR_TYPES.get(door_type, door_type)}»"]
    return []


def check_glazing_area(params):
    """Стеклопакет больше 1м² во входные двери не ставится — реальное
    ограничение, проверяется так же, как помещаемость деталей на лист
    (см. check_parts_fit_sheets), а не просто отражается в округлении цены."""
    if not params.get('has_glazing', False):
        return []
    w_mm = params.get('glazing_width_mm', 0)
    h_mm = params.get('glazing_height_mm', 0)
    area_m2 = (w_mm / 1000) * (h_mm / 1000)
    if area_m2 > GLAZING_MAX_AREA_M2:
        return [f"стеклопакет {w_mm}×{h_mm}мм ({round(area_m2, 3)}м²) больше {GLAZING_MAX_AREA_M2}м² — "
                f"такие во входные двери не ставятся"]
    return []


def _round_glazing_area(area_m2):
    """Площадь стеклопакета для биллинга — округление ВВЕРХ до шага 0.5м²
    (0м² < x <= 0.5м² -> 0.5м²; 0.5м² < x <= 1м² -> 1м²)."""
    if area_m2 <= 0:
        return 0.0
    return math.ceil(area_m2 / GLAZING_AREA_STEP_M2) * GLAZING_AREA_STEP_M2


def render_filenka_scheme(filenka_count, glazed_positions, canvas_w=220, canvas_h=380):
    """Схематичный превью полотна термолюкса — раскладка по кол-ву филёнок,
    остеклённые (по glazed_positions) закрашены по-другому, глухие — сплошным
    цветом. УСЛОВНАЯ схема (не чертёж, пропорции не масштабные) — только чтобы
    наглядно видеть, что реально выбрано, до того как появятся настоящие
    чертежи термолюкса с точной раскладкой филёнок."""
    from PIL import Image, ImageDraw, ImageFont
    import io

    def _filenka_font(size):
        try:
            return ImageFont.truetype("C:\\Windows\\Fonts\\arial.ttf", size)
        except Exception:
            return ImageFont.load_default()

    line_c = (60, 60, 60)
    glass_fill = (214, 226, 232)
    glass_hatch = (150, 175, 185)
    blind_fill = (222, 213, 196)
    margin = 14
    font = _filenka_font(13)

    img = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = margin, margin, canvas_w - margin, canvas_h - margin
    d.rectangle([x0, y0, x1, y1], outline=line_c, width=3)

    def draw_panel(px0, py0, px1, py1, label, glazed):
        d.rectangle([px0, py0, px1, py1], outline=line_c, width=2,
                     fill=glass_fill if glazed else blind_fill)
        if glazed:
            step = 16
            xx = int(px0 - (py1 - py0))
            while xx < px1:
                d.line([(xx, py1), (xx + (py1 - py0), py0)], fill=glass_hatch, width=1)
                xx += step
        if label:
            try:
                tw = d.textlength(label, font=font)
            except AttributeError:
                tw = len(label) * 7
            d.text(((px0 + px1) / 2 - tw / 2, (py0 + py1) / 2 - 7), label, fill=line_c, font=font)

    ix0, iy0, ix1, iy1 = x0 + 6, y0 + 6, x1 - 6, y1 - 6

    # Пропорции — по реальным фото моделей (1F/2F/3F/6F/8F/10F, 2026-07-17),
    # не абстрактные равные доли (раньше рисовалось равными третями/полосой —
    # не совпадало с реальной раскладкой).
    if filenka_count == 8:
        # 2 колонки х 4 ряда, панели примерно равные — подтверждено фото 8F
        cols, rows, gap = 2, 4, 4
        cell_w, cell_h = (ix1 - ix0) / cols, (iy1 - iy0) / rows
        for r in range(rows):
            for c in range(cols):
                draw_panel(ix0 + c * cell_w + gap, iy0 + r * cell_h + gap,
                           ix0 + (c + 1) * cell_w - gap, iy0 + (r + 1) * cell_h - gap, None, False)
    elif filenka_count == 10:
        # Реальная раскладка (уточнено пользователем по фото 10F, 2026-07-17):
        # 3 колонки. Слева и справа — по 4 глухие панели каждая: квадрат сверху,
        # ДВЕ длинные панели между ними, квадрат снизу (не одна длинная, как
        # рисовалось раньше). В центре — 2 панели: длинная сверху (тут стекло +
        # ковка) и короче снизу (глухая). Итого 4+4+2=10.
        col_gap = 6
        side_w = (ix1 - ix0) * 0.28
        center_x0 = ix0 + side_w + col_gap
        center_x1 = ix1 - side_w - col_gap
        is_glazed = 'single' in glazed_positions

        def draw_side_column(cx0, cx1):
            sq_h = (iy1 - iy0) * 0.13
            gap = 4
            long_h = (iy1 - iy0 - 2 * sq_h - 3 * gap) / 2
            y = iy0
            draw_panel(cx0, y, cx1, y + sq_h, None, False); y += sq_h + gap
            draw_panel(cx0, y, cx1, y + long_h, None, False); y += long_h + gap
            draw_panel(cx0, y, cx1, y + long_h, None, False); y += long_h + gap
            draw_panel(cx0, y, cx1, iy1, None, False)

        draw_side_column(ix0, ix0 + side_w)

        center_gap = 5
        upper_h = (iy1 - iy0) * 0.68
        draw_panel(center_x0, iy0, center_x1, iy0 + upper_h, None, is_glazed)
        draw_panel(center_x0, iy0 + upper_h + center_gap, center_x1, iy1, None, False)
        if is_glazed:
            # намёк на ковку — пара квадратных "медальонов" на верхней полосе
            cx_mid = (center_x0 + center_x1) / 2
            for frac in (0.22, 0.55):
                cy = iy0 + upper_h * frac
                s = (center_x1 - center_x0) * 0.55
                d.rectangle([cx_mid - s / 2, cy - s / 2, cx_mid + s / 2, cy + s / 2], outline=line_c, width=2)

        draw_side_column(ix1 - side_w, ix1)
    elif filenka_count == 6:
        # 2 колонки, в каждой: квадрат сверху / длинная посередине / квадрат
        # снизу — пропорции по реальному фото 6Ф (Входные/, 2026-07-23), только
        # глухая (у этой модели нет остекления/ковки).
        col_gap = 6
        col_w = (ix1 - ix0 - col_gap) / 2
        sq_h = (iy1 - iy0) * 0.15
        row_gap = 4
        long_h = (iy1 - iy0) - 2 * sq_h - 2 * row_gap

        def draw_6_column(cx0, cx1):
            y = iy0
            draw_panel(cx0, y, cx1, y + sq_h, None, False); y += sq_h + row_gap
            draw_panel(cx0, y, cx1, y + long_h, None, False); y += long_h + row_gap
            draw_panel(cx0, y, cx1, iy1, None, False)

        draw_6_column(ix0, ix0 + col_w)
        draw_6_column(ix0 + col_w + col_gap, ix1)
    elif filenka_count == 1:
        draw_panel(ix0, iy0, ix1, iy1, "Единая", 'single' in glazed_positions)
    elif filenka_count == 2:
        # верхняя заметно выше нижней (902мм vs 400мм по факту) — подтверждено фото 2F
        top_h, bottom_h = 902, 400
        mid = iy0 + (iy1 - iy0) * (top_h / (top_h + bottom_h))
        draw_panel(ix0, iy0, ix1, mid - 3, "Верхняя", 'top' in glazed_positions)
        draw_panel(ix0, mid + 3, ix1, iy1, "Нижняя", 'bottom' in glazed_positions)
    elif filenka_count == 3:
        # верхняя самая высокая, средняя — тонкий глухой ригель, нижняя средняя —
        # подтверждено фото 3F (средняя высота не задана в источнике, взята
        # иллюстративно — только средняя ВСЕГДА заметно уже верхней/нижней)
        top_h, mid_h, bottom_h = 898, 250, 450
        total = top_h + mid_h + bottom_h
        h1 = (iy1 - iy0 - 12) * (top_h / total)
        h2 = (iy1 - iy0 - 12) * (mid_h / total)
        draw_panel(ix0, iy0, ix1, iy0 + h1, "Верхняя", 'top' in glazed_positions)
        draw_panel(ix0, iy0 + h1 + 6, ix1, iy0 + h1 + h2 + 6, "Средняя (глухая)", False)
        draw_panel(ix0, iy0 + h1 + h2 + 12, ix1, iy1, "Нижняя", 'bottom' in glazed_positions)

    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return buf


WEATHERSTRIP = {
    'p_5_5': ('П-обр 5.5мм', 10),
    'd_10': ('Д-обр 10мм (стандарт)', 16),
    'd_14': ('Д-обр 14мм', 21),
    'e_9x4': ('Е-обр 9×4мм', 10),
    'e_10x5': ('Е-обр 10×5мм', 25),
    'ppzh_15x1': ('ППЖ 15×1мм', 22),
    'ppzh_10x1_5': ('ППЖ 10×1.5мм', 34),
}


LOCKS_CYLINDER = {
    'gardian': ('Гардиан 32.11', 726),
    'border': ('Бордер 79060', 711),
    'galeon': ('Галеон 816', 330),
}
LOCKS_SUVALD = {
    'gardian': ('Гардиан 30.01', 973),
    'border': ('Бордер 87354', 712),
    'galeon': ('Галеон 817', 352),
}

LOCK_HARDWARE_CYLINDER = {
    'insert': ('Вставка на шток', 12),
}
# Цилиндровый механизм («ЦМ ... шток») раньше был фиксированной строкой внутри
# LOCK_HARDWARE_CYLINDER — стал выбираемым (разные варианты нужны напр. под
# разную толщину полотна), вынесен в свой словарь; цены/варианты пользователь
# вносит вручную через админку (реестр цен + постоянный каталог нестандартной
# фурнитуры). Подтверждено пользователем 2026-07-27.
CYLINDER_MECHANISM_OPTIONS = {
    'standard': ('ЦМ 60×10×25 шток', 220),
}
# "Вертушка на шток" раньше была фиксированной строкой внутри LOCK_HARDWARE_CYLINDER
# — стала выбираемой (см. «Коммерческое комплекты фурнитуры.docx», разные варианты
# по цвету/серии), вынесена в свой словарь. Подтверждено пользователем 2026-07-23.
CYLINDER_TURNTABLE_OPTIONS = {
    'standard': ('Вертушка на шток', 80),
    'kit21_black': ('Вертушка на шток black', 60),
    'kit21_grafit': ('Вертушок на цилиндр графит', 80),
    'kit21_scc': ('Вертушок на штоковый цилиндр матовый хром', 80),
    'kit17_black': ('Вертушка на шток black', 58),
    'kit17_grafit': ('Вертушок на штоковый цилиндр графит', 90),
    'kit17_scc': ('Вертушок на штоковый цилиндр матовый хром', 60),
    'kit_oval_black': ('Вертушка на шток black', 70),
}
# Эксцентрик — вариантов по отделке в прайсе не нашлось (только "на 2-х створку",
# это другой типоразмер, не цвет), оставляю фиксированной ценой.
ECCENTRIC_PRICE = 30  # Эксцентрик Крит

# --- Фурнитура замка, выбираемая по отделке/модели (черновые цены из старого
# прайса поставщика — подтверждена пользователем только позиция "чёрный" в
# каждой категории, остальные ("сатин"/"хром") — черновик, ждут проверки.
# Дополнено 2026-07-23 реальными комплектами из «Коммерческое комплекты
# фурнитуры.docx» — 21/17 серия × Black/Grafit/SCC + овальная чёрная. ---
HANDLE_OPTIONS = {
    'black': ('Ручка 19-317 чёрная', 300),
    'satin': ('Ручка FZ19-317 сатин', 290),
    'chrome': ('Ручка FZ18-119 хром', 350),
    'kit21_black': ('Ручка FZ21-241 чёрная (квадрат 170мм)', 300),
    'kit21_grafit': ('Ручка FZ21-241 графит (квадрат 170мм)', 420),
    'kit21_scc': ('Ручка FZ21-241 матовый хром (квадрат 170мм)', 400),
    'kit17_black': ('Ручка FZ19-517 чёрная', 330),
    'kit17_grafit': ('Ручка FZ19-233 графит', 420),
    'kit17_scc': ('Ручка FZ19-317 матовый хром', 400),
    'kit_oval_black': ('Ручка FZ8-119 чёрная (квадрат 150мм)', 290),
}
TURN_KNOB_OPTIONS = {
    'black': ('Поворотник 177 чёрный', 100),
    'satin': ('Поворотник 177 сатин', 80),
    'chrome': ('Поворотник FZ18-186 хром', 140),
    'kit21_black': ('Вертушок FZ21-177 чёрный', 110),
    'kit21_grafit': ('Вертушок FZ21-177 графит', 190),
    'kit21_scc': ('Вертушок FZ21-177 матовый хром', 190),
    'kit17_black': ('Вертушок 177 чёрный', 117),
    'kit17_grafit': ('Вертушок 177 графит', 190),
    'kit17_scc': ('Вертушок 177 матовый хром', 140),
    'kit_oval_black': ('Вертушок 126-1 (8×8) 75мм чёрный', 120),
}
# Броня и накладки — одна и та же физическая позиция (подтверждено пользователем
# 2026-07-23) — раньше были 2 отдельных словаря (ARMOR_PLATE_OPTIONS/
# SUVALD_PLATES_OPTIONS), объединены в один с суммарной ценой. Доступна для ЛЮБОГО
# механизма замка (раньше — только сувальдный; каждый комплект в докс-файле
# включает броненакладку+накладку независимо от серии, т.е. это общая позиция).
ARMOR_PLATE_OPTIONS = {
    'black': ('Броня 16-7 чёрная + ответка + накладки сувальдные, компл.', 340),
    'satin': ('Броня 16-7-5 сатин + накладки сувальдные, компл.', 245),
    'chrome': ('Броня 16-8 хром (ZS18-HL) + накладки сувальдные, компл.', 360),
    'kit21_black': ('Броненакладка 16-21+Z21-Y чёрная + накладка ZS-21-X, компл.', 320),
    'kit21_grafit': ('Броненакладка 16-21-1-Z+ZS21-HLGR + накладка ZS21-X, графит', 610),
    'kit21_scc': ('Броненакладка 16-21-1-Z+ZS21-HL + накладка ZS21-X, матовый хром', 580),
    'kit17_black': ('Броненакладка 16-7+ZS17-Y чёрная + накладка ZS-17, компл.', 377),
    'kit17_grafit': ('Броненакладка 16-7+ZS17-HL + накладка ZS17, графит', 600),
    'kit17_scc': ('Броненакладка 16-7+ZS17-HL (врезная) + накладка ZS17, матовый хром', 420),
    'kit_oval_black': ('Броненакладка 16-4+ZS2-HL + накладка ZS2-X, чёрная', 350),
}
# Броня и накладка — РАЗНЫЕ физические позиции, которые могут стоять на РАЗНЫХ
# сторонах двери независимо (напр. броня снаружи + декоративная накладка
# изнутри, или накладка с обеих сторон без брони вообще) — подтверждено
# пользователем 2026-07-27, уточняет более раннее решение "броня и накладка —
# одно и то же" (см. ARMOR_PLATE_OPTIONS выше, которое остаётся как есть —
# используется старыми сохранёнными расчётами без per-side полей). Цены для
# black/satin/chrome — реальный разбитый компонент из прайса (эти же 3 цвета
# суммировались в ARMOR_PLATE_OPTIONS при объединении 2026-07-23: 200+140=340,
# 125+120=245, 210+150=360); kit-варианты пока не разбиты на компоненты (нет
# точных данных по разбивке) — добавляются сюда через админку по мере надобности.
ARMOR_ONLY_OPTIONS = {
    'black': ('Броня 16-7 чёрная + ответка', 200),
    'satin': ('Броня 16-7-5 сатин', 125),
    'chrome': ('Броня 16-8 хром (ZS18-HL)', 210),
}
DECOR_PLATE_OPTIONS = {
    'black': ('Накладка сувальдная чёрная', 140),
    'satin': ('Накладка сувальдная сатин', 120),
    'chrome': ('Накладка сувальдная хром', 150),
}
BOLT_OPTIONS = {
    'standard': ('Задвижка', 60),
    'night': ('Задвижка ночная (L-0260-8-CR)', 50),
    'end': ('Задвижка торцевая (FB-04-160)', 68),
}

SCREWS_LOCK = 1.0     # р/шт
SCREWS_PLATES = 0.5   # р/шт
SCREWS_CORNERS = 1.0  # р/шт

PACKAGING_BOX = {
    '3l_plain': ('Гофроящик 3-слойный без печати', 130),
    '5l_plain': ('Гофроящик 5-слойный без печати', 245),
    '3l_bdk': ('Гофроящик 3-слойный печать БДК', 135),
    '5l_bdk': ('Гофроящик 5-слойный печать БДК', 256),
}
PEEPHOLE = {
    'small': ('Глазок чёрный 50-90мм', 35),
    'large': ('Глазок чёрный 70-130мм', 45),
    'kit21_black': ('Глазок MY003-75/130 чёрный (пластик)', 60),
    'kit21_grafit': ('Глазок MY003-70/130 графит', 180),
    'kit21_scc': ('Глазок MY004-70/130 матовый хром', 130),
    'kit17_black': ('Глазок MY003-75/130 чёрный (пластик)', 65),
    'kit17_grafit': ('Глазок MY003-70/130 графит', 190),
    'kit17_scc': ('Глазок MY004-70/130 матовый хром', 130),
    'kit_oval_black': ('Глазок MY001-70/130 чёрный', 100),
}
TAPE_PRICE_PER_M = 1
HARDWARE_BOX_PRICE = 15

# ============================================================================
# ТРУДОЗАТРАТЫ — расписаны по реальному тех. регламенту и таблице трудозатрат
# производства (сверено пользователем 2026-07-21). Флет-статьи одинаковы для
# любой двери; остальное зависит от типа двери/конструкции/наполнения/отделки —
# см. привязки в calculate_cost() ниже, каждая объяснена там же.
# ============================================================================
LABOR_COMMON = {
    'cutting': ('Раскрой комплекта', 100),
    'stamp': ('Штамп', 50),
    'packaging_final': ('Упаковка готового изделия', 25),
    'loading': ('Погрузка', 38),
}
LABOR_BEND_BOX_BY_TYPE = {'2k': 72, '3k': 96, 'thermo': 124, 'termolux': 144}  # "Гибка комплекта коробки"
# "Гибка комплекта полотна" — 3k уточнён по реальной таблице (32, было 24);
# 2k/thermo/termolux не сверялись отдельно, оставлены как были.
LABOR_BEND_LEAF_BY_TYPE = {'2k': 24, '3k': 32, 'thermo': 29, 'termolux': 45}
LABOR_LEAF_BEND_MANUAL_TEXTURE = 103  # ручная гибка — нестандартный размер ИЛИ плоское/тиснение вместо штампа

# Стандартный размер короба, на котором можно применить штамп полотна —
# ширина 860 ИЛИ 960мм, высота РОВНО 2050мм (без допуска). Штампы (номер
# филёнки 1/2/3/6/8/10) — чисто визуальный узор, не влияет на цену.
# Применимо ко всем типам, КРОМЕ термолюкса (своя филёнчатая система).
# Подтверждено пользователем 2026-07-22.
STANDARD_LEAF_WIDTHS_MM = (860, 960)
STANDARD_LEAF_HEIGHT_MM = 2050
LEAF_STAMP_PATTERNS = [1, 2, 3, 6, 8, 10]


def is_standard_leaf_size(width_mm, height_mm):
    return width_mm in STANDARD_LEAF_WIDTHS_MM and height_mm == STANDARD_LEAF_HEIGHT_MM
PAINT_LABOR_BY_TYPE = {'2k': 209, '3k': 190, 'thermo': 180, 'termolux': 428}   # "Покраска конструкции" (клееная/2side_mdf)
# У терморазрыва с 4 контурами уплотнителя (см. THERMO_CONTOUR_OPTIONS/
# contour_count) покраска дороже, чем базовые 180₽ (2/3 контура) — добавлено
# 2026-07-31 по "дверь 3х контурная_с корректировками.xlsx" ("покраска двери
# 4х контурный терморазрыв").
PAINT_LABOR_THERMO_4CONTOUR = 278
PAINT_WELDED_LABOR = 220  # покраска сварной двери — заменяет PAINT_LABOR_BY_TYPE при construction_type=='welded'
PAINT_MUAR_PREP = 100  # доп. подготовка к цвету муар — paint_type=='muar_9005'
# У термолюкса "Упаковка готового изделия" дороже (филёнки/остекление/ковка) —
# 150₽ вместо общих 25₽ из LABOR_COMMON.
PACKAGING_LABOR_BY_TYPE = {'termolux': 150}

# --- Доплаты гибки короба (все привязаны к уже существующим параметрам, кроме
# двух отдельных чекбоксов — обналичка с перегибом/заглушка гнутая, у них нет
# производственной привязки к другим полям, подтверждено пользователем) ---
LABOR_LOCK_POCKET = 4  # карман на стоевую под ригель — есть всегда (усилитель замка ставится всегда)
LABOR_CLOSED_BOX_INSULATION = 100  # утепление закрытой коробки — box_type=='closed'
LABOR_EXTRA_HINGE_WELD = 50  # за каждую петлю сверх 2х (hinge_count-2, если > 0)
LABOR_BOX_FOLD_TRIM = 12  # обналичка с перегибом (отдельный чекбокс)
LABOR_BENT_PLUG = 2  # заглушка гнутая (отдельный чекбокс)
# Добавлено 2026-07-31 по "дверь 3х контурная_с корректировками.xlsx":
LABOR_RIB_WELD = 100  # сварка ОДНОГО ребра жёсткости — начисляется за каждое (см. _rib_qty)
LABOR_LEAF_EXTRA_STEEL_INSULATION = 100  # утепление полотна — если ставится доп. стальной лист
# (has_inner_steel_leaf=True поверх наружной МДФ-обшивки, см. get_active_parts)

# --- Сварка/сборка — 2к/3к, по конструкции (клеевая/сварная/2-сторонний МДФ) и
# контурности (2 или 3 контура — совпадает с door_type для 2k/3k). ---
WELDING_BY_CONSTRUCTION_CONTOUR = {
    ('bonded', 2): ('Сварка/зачистка — клееная, 2-контурная', 350),
    ('bonded', 3): ('Сварка/зачистка — клееная, 3-контурная', 450),
    ('welded', 2): ('Сварка/зачистка — сварная, 2-контурная', 500),
    ('welded', 3): ('Сварка/зачистка — сварная, 3-контурная', 550),
}
# Минвата на сварной двери — фиксированная ставка ВМЕСТО обычной сварной по
# контурам (подтверждено пользователем 2026-07-21: заменяет, не добавляется).
WELDING_MINVATA_WELDED = ('Сварка/зачистка — сварная, утепление мин. плитой', 500)
LABOR_2SIDE_MDF_HINGE_SHIFT = 70  # смещение петель на обналичку (2-сторонний МДФ), доп. к своей сварке
ASSEMBLY_BONDED = ('Сборка — клееная', 375)
ASSEMBLY_WELDED = ('Сборка — сварная', 350)
ASSEMBLY_2SIDE_MDF = ('Сборка — 2-сторонний МДФ', 500)
# У терморазрыва сварка/сборка — не выбор вариантов, а фиксированные значения
WELDING_THERMO = ('Сварка/зачистка — терморазрыв', 650)
ASSEMBLY_THERMO = ('Сборка — терморазрыв', 750)
# У термолюкса сварка/сборка тоже фиксированы, но зависят от глухая/остеклённая
# (не от 1/2 замков и не от конструкции, как у 2к/3к)
WELDING_TERMOLUX_GLAZED = ('Сварка/зачистка — термолюкс остеклённая', 1500)
WELDING_TERMOLUX_BLIND = ('Сварка/зачистка — термолюкс глухая', 1000)
ASSEMBLY_TERMOLUX_GLAZED = ('Сборка — термолюкс остеклённая', 1200)
ASSEMBLY_TERMOLUX_BLIND = ('Сборка — термолюкс глухая', 800)

# --- Двухпольная дверь (leaf_count==2) — сварка/сборка/покраска ЗАМЕНЯЮТСЯ
# этими фиксированными ставками на весь двухстворчатый узел целиком (не
# удваиваются и не зависят от конструкции/контурности) — подтверждено
# пользователем 2026-07-22. Гибка короба/полотна такой отдельной ставки не
# получали — гибка полотна считается дважды (по своим правилам для каждого
# полотна), гибка короба — один раз как обычно.
WELDING_DOUBLE_LEAF = ('Сварка/зачистка — двухстворчатая', 1200)
ASSEMBLY_DOUBLE_LEAF = ('Сборка — двухстворчатая', 500)
# 417 (не 361) — исправлено 2026-07-31: в исходнике "дверь 3х контурная_с
# корректировками.xlsx" эта позиция встречается ДВАЖДЫ с разными числами
# (361 и 417), пользователь подтвердил — верно 417.
PAINT_DOUBLE_LEAF = 417
ESPAGNOLETTE_PRICE = 0  # шпингалеты верх-низ на 2-е (пассивное) полотно, цена уточняется

# --- ЧПУ-фрезеровка панелей — внутренняя всегда 50 (если есть внутр. МДФ),
# наружная — по уровню сложности врезки (только если есть наружная МДФ). ---
CNC_MILLING_INNER = 50
CNC_MILLING_OUTER_LEVELS = {
    'none': ('Нет фрезеровки', 0),
    'simple': ('Простая полоска / до 20% панели', 50),
    'medium60': ('До 60% панели', 100),
    'two_panel': ('2 панели (20%+60%)', 150),
    'complex': ('Сложная фрезеровка', 150),
}
UV_PRINT_PATINA = 170  # УФ печать — патина/чернение во врезерованных панелях (чекбокс)
# Фрезеровка пенопласта под штампованное полотно — рельеф штампа продавливает
# профиль, наполнение нужно фрезеровать под этот профиль. Добавлено 2026-07-31
# по "дверь 3х контурная_с корректировками.xlsx" ("если есть штамп"/"если штамп
# с двух сторон"). ПРЕДПОЛОЖЕНИЕ (не подтверждено пользователем явно): "с двух
# сторон" = штамп есть с обеих сторон полотна одновременно — это возможно,
# только когда НИ снаружи, НИ изнутри нет МДФ-обшивки (обшивка с любой стороны
# закрывает металл декоративной панелью, штамповать эту сторону незачем); если
# МДФ есть ровно с одной стороны — штампуется только открытая металлом сторона
# (одна сторона). Проверить у производства при случае.
LABOR_FOAM_MILLING_STAMP_ONE_SIDE = 50
LABOR_FOAM_MILLING_STAMP_BOTH_SIDES = 100

# --- Клей+ламинация панелей — раньше были флет-статьями LABOR_COMMON
# (начислялись всегда, даже без МДФ вообще) — теперь привязаны к наличию
# внутренней/наружной МДФ-панели соответственно (подтверждено 2026-07-21).
LAMINATION_INNER_GLUE = 20
LAMINATION_INNER_LABOR = 25
LAMINATION_OUTER_GLUE = 45
LAMINATION_OUTER_LABOR = 53

DEFAULT_MARGIN_PERCENT = 0.20
DEFAULT_OVERHEAD = 1500


def _scaled_dims_mm(part, width_mm, height_mm):
    """Аддитивное мм-масштабирование: выросла дверь на 20мм — деталь тоже на 20мм.
    length и width масштабируются НЕЗАВИСИМО (у полотна растут оба сразу — по
    высоте и по ширине одновременно, у большинства других деталей — максимум одна)."""
    length, width = part['length'], part['width']
    if part.get('length_axis') == 'height':
        length += (height_mm - BASE_HEIGHT_MM)
    elif part.get('length_axis') == 'width':
        length += (width_mm - BASE_WIDTH_MM)
    if part.get('width_axis') == 'height':
        width += (height_mm - BASE_HEIGHT_MM)
    elif part.get('width_axis') == 'width':
        width += (width_mm - BASE_WIDTH_MM)
    return max(length, 1), max(width, 1)


def contour_length_m(height_mm, width_mm):
    """Длина уплотнителя на ОДИН контур, с запасом 10% (формула из исходников:
    периметр полотна × 2 × 1.1 — периметр здесь 2×(В+Ш), отсюда и общий вид
    ROUND((N×(В+Ш))/1000×2×1.1,2) в файлах, где N — число контуров)."""
    return round(((height_mm + width_mm) / 1000) * 2 * 1.1, 2)


def _rib_qty(width_mm):
    """металл ребро жесткости: если 800 — 1 ребро, если 900 — 2 ребра, если больше — 3."""
    if width_mm <= 800:
        return 1
    elif width_mm <= 900:
        return 2
    return 3


def _rib_count(params):
    """Использует ручной выбор рёбер; старые расчёты без поля сохраняют подбор по ширине."""
    count = params.get('rib_count')
    if count in (0, 1, 2, 3, 4):
        return count
    return _rib_qty(params.get('width', BASE_WIDTH_MM))


def inner_steel_needed(params):
    """Внутренний стальной лист заменяется МДФ/межкомнатной облицовкой, если не включён обратно."""
    door_type = params.get('door_type', '2k')
    has_outer_mdf = door_type != 'termolux' and params.get('mdf_outer_side', False)
    has_nonmetal_inner = params.get('mdf_inner_side', False) or params.get('has_interior_cladding', False)
    return not (has_outer_mdf or has_nonmetal_inner) or params.get('has_inner_steel_leaf', False)


def get_active_parts(params):
    """Список деталей, реально нужных под конкретную комплектацию (короб/замок/петли)."""
    door_type = params.get('door_type', '2k')
    steel_parts = STEEL_PARTS_BY_TYPE.get(door_type, STEEL_PARTS_2K)
    box_type = params.get('box_type', 'closed')
    lock_len = params.get('lock_length', 'длинный')
    two_locks = params.get('second_lock', False)
    hinge_count = params.get('hinge_count', 3)
    mount_ear_qty = params.get('mount_ear_qty', 4)

    inner_steel_needed_now = inner_steel_needed(params)
    two_sided_mdf = bool(params.get('mdf_outer_side', False) and params.get('mdf_inner_side', False))
    extra_corners = bool(two_sided_mdf and params.get('has_inner_steel_leaf', False)
                         and params.get('extra_corner_brackets', False))

    active = []
    for part in steel_parts:
        if part['key'] == 'leaf_inner' and not inner_steel_needed_now:
            continue
        if part['key'] == 'hinge_jamb_reinf' and not two_sided_mdf:
            continue
        if part['key'] == 'rib' and _rib_count(params) == 0:
            continue
        if part.get('box_type') and part['box_type'] != box_type:
            continue
        if part.get('lock_len'):
            if two_locks:
                if part['lock_len'] != '2locks':
                    continue
            else:
                if part['lock_len'] == '2locks' or part['lock_len'] != lock_len:
                    continue
        if part.get('hinge_count') and part['hinge_count'] != hinge_count:
            continue
        p = dict(part)
        if part['key'] == 'mount_ear':
            p['qty'] = mount_ear_qty
        if part['key'] == 'rib':
            p['qty'] = _rib_count(params)
        active.append(p)

    if params.get('construction_type') == '2side_mdf':
        active.append(dict(HINGE_REINF_2SIDE_MDF))
    if extra_corners:
        for base_key, extra_key, extra_name in (
            ('corner_jamb', 'corner_jamb_extra', 'Металл уголок стоевой (доп.)'),
            ('corner_crossbar', 'corner_crossbar_extra', 'Металл уголок поперечный (доп.)'),
        ):
            base = next((part for part in active if part['key'] == base_key), None)
            if base:
                extra = dict(base)
                extra.update(key=extra_key, name=extra_name, qty=2)
                active.append(extra)
    return active


def _part_thickness_mm(part, params):
    """Толщина стали КОНКРЕТНОЙ детали — не просто толщина её группы. У полотна
    наружный и внутренний лист могут иметь РАЗНУЮ толщину (thickness_leaf vs
    thickness_leaf_inner, см. calculate_steel_cost) — если проверять по одной
    "толщине группы" (напр. толстой наружной), тонкий внутренний лист мог бы
    пройти проверку рулона, даже если реально на свою (более узкую) ширину
    рулона не помещается. 'other' — как и везде, толще из полотна/короба
    (детали этой группы режутся из остатков большего листа)."""
    thickness_leaf = params.get('thickness_leaf', 1.2)
    thickness_box = params.get('thickness_box', 1.2)
    if part['key'] == 'leaf_inner':
        return params.get('thickness_leaf_inner', thickness_leaf)
    if part['group'] == 'leaf':
        return thickness_leaf
    if part['group'] == 'box':
        return thickness_box
    return max(thickness_leaf, thickness_box)


def check_parts_fit_sheets(params):
    """Реальное ограничение размера двери — не абстрактный диапазон, а то,
    помещается ли КАЖДАЯ (уже смасштабированная под текущую ширину/высоту)
    деталь на свой лист. Ширина листа зависит от ВЫБРАННОЙ толщины стали
    ИМЕННО ЭТОЙ детали (см. _part_thickness_mm — наружный/внутренний лист
    полотна проверяются РАЗДЕЛЬНО по своей толщине, не общей толщиной группы;
    см. STEEL_ROLL_WIDTH_MM_BY_THICKNESS/_max_roll_width_mm) — тоньше сталь,
    уже доступный рулон. Деталь можно положить любой из двух сторон к длине
    листа (поворот при раскрое) — не помещается, только если не подходит ни
    в одной ориентации. Возвращает список текстовых ошибок (пустой список —
    всё ок)."""
    width_mm = params.get('width', BASE_WIDTH_MM)
    height_mm = params.get('height', BASE_HEIGHT_MM)

    errors = []
    for part in get_active_parts(params):
        length_mm, width_part_mm = _scaled_dims_mm(part, width_mm, height_mm)
        part_thickness = _part_thickness_mm(part, params)
        max_sheet_w = _max_roll_width_mm(part_thickness)
        fits_straight = length_mm <= MAX_SHEET_L_MM and width_part_mm <= max_sheet_w
        fits_rotated = length_mm <= max_sheet_w and width_part_mm <= MAX_SHEET_L_MM
        if not (fits_straight or fits_rotated):
            errors.append(
                f"деталь «{part['name']}» ({round(length_mm)}×{round(width_part_mm)}мм) не помещается "
                f"на максимальный рулон {max_sheet_w}×{MAX_SHEET_L_MM}мм (толщина {part_thickness}мм)"
            )
    return errors


def calculate_steel_cost(params):
    """
    Себестоимость металла — по реальным листам раскроя (см. REAL_SHEET_TYPES_BY_DOOR_TYPE),
    не по сумме площади деталей: полотно/короб — 1 (иногда 2) двери на лист, размер листа
    берётся с реального чертежа для типа двери; мелкие детали (усилитель замка, заглушки) —
    отдельные листы, с одного выходит сразу на много дверей, где это подтверждено чертежом.
    Раньше считалось суммой площади ВСЕХ деталей группы делённой на условную "полезную площадь
    листа" — сильно завышало кол-во листов для групп со смесью больших и мелких деталей
    (подтверждено пользователем на реальном заказе 234×2к: было 621 лист на полотно вместо 234).
    """
    width_mm = params.get('width', BASE_WIDTH_MM)
    height_mm = params.get('height', BASE_HEIGHT_MM)
    batch_qty = max(params.get('batch_qty', 1), 1)

    thickness_leaf = params.get('thickness_leaf', 1.2)
    thickness_box = params.get('thickness_box', 1.2)
    thickness_by_param = {'thickness_leaf': thickness_leaf, 'thickness_box': thickness_box}

    door_type = params.get('door_type', '2k')
    sheet_types = REAL_SHEET_TYPES_BY_DOOR_TYPE.get(door_type, REAL_SHEET_TYPES_BY_DOOR_TYPE['2k'])

    # Толщина полотна (мм, глубина двери) — отклонение от референсной толщины этого
    # типа двери напрямую увеличивает/уменьшает длину отреза короба (см.
    # _scaled_sheet_dims_mm). У thermo/termolux диапазон из 1 значения = референсу,
    # дельта всегда 0. Подтверждено пользователем 2026-07-23.
    leaf_reference_mm = LEAF_THICKNESS_REFERENCE_MM.get(door_type, 70)
    leaf_thickness_mm = params.get('leaf_thickness_mm', leaf_reference_mm)
    box_length_delta_mm = leaf_thickness_mm - leaf_reference_mm

    # Внутренний лист металла на полотно — см. inner_steel_needed() (единая точка
    # правды: по стандарту не используется при наружной МДФ-обшивке ЛИБО
    # внутренней МДФ/межкомнатке — см. её докстринг). У него своя толщина
    # thickness_leaf_inner (не обязательно равна thickness_leaf наружного слоя,
    # подтверждено пользователем 2026-07-23 — раньше был один thickness_leaf на весь
    # combined-лист полотна).
    thickness_leaf_inner = params.get('thickness_leaf_inner', thickness_leaf)
    inner_steel_needed_ = inner_steel_needed(params)

    result = {group: {'area_per_door_m2': 0.0, 'inner_area_per_door_m2': 0.0, 'sheets_needed': 0,
                       'batch_cost': 0.0, 'cost_per_door': 0.0, 'thickness_weight_sum': 0.0}
              for group in ('leaf', 'box', 'other')}

    # Двухпольная дверь (leaf_count==2) — у полотна своя раскройка НА КАЖДОЕ
    # полотно отдельно (2-е полотно — своя ширина width_2), раскрой листа
    # полотна считается по тому же принципу дважды и суммируется. Короб/прочее
    # считаются один раз как обычно — их себестоимость (в отличие от полотна)
    # и так не зависит от ширины двери (масштабируется только по высоте, лист
    # короба режется из рулона фиксированной ширины). Подтверждено
    # пользователем 2026-07-22.
    is_double_leaf = params.get('leaf_count', 1) == 2 and door_type in ('2k', '3k')
    leaf_widths = [width_mm, params.get('width_2', width_mm)] if is_double_leaf else [width_mm]

    total_cost = 0.0
    for entry in sheet_types:
        if entry['group'] == 'leaf':
            leaf_inner_part = next(
                (p for p in STEEL_PARTS_BY_TYPE.get(door_type, STEEL_PARTS_2K) if p['key'] == 'leaf_inner'), None)
            for leaf_width_mm in leaf_widths:
                length_mm, sheet_width_mm = _scaled_sheet_dims_mm(
                    entry, leaf_width_mm, height_mm, box_length_delta_mm)
                sheet_area_m2 = (length_mm / 1000) * (sheet_width_mm / 1000)

                # Внутренний лист — ДОБАВКА поверх сплошного наружного (два полных
                # слоя металла, а не один комбинированный контур с разной толщиной
                # по зонам). Раньше площадь внутреннего листа ВЫЧИТАЛАСЬ из наружной
                # (outer_area_m2 = sheet_area_m2 - inner_area_m2), из-за чего вес
                # получался почти вдвое меньше реального — наружный лист по факту
                # идёт СПЛОШНЫМ по всей площади, внутренний лежит поверх него в
                # своей (обычно чуть меньшей) области. Подтверждено пользователем
                # 2026-09-11 (было подтверждено иначе 2026-07-23 — пересмотрено).
                inner_area_m2 = 0.0
                if inner_steel_needed_ and leaf_inner_part:
                    length_i, width_i = _scaled_dims_mm(leaf_inner_part, leaf_width_mm, height_mm)
                    inner_area_m2 = (length_i / 1000) * (width_i / 1000)
                sheet_weight_kg = (sheet_area_m2 * thickness_leaf
                                   + inner_area_m2 * thickness_leaf_inner) * STEEL_DENSITY
                thickness = thickness_leaf if sheet_area_m2 <= 0 else (sheet_weight_kg / sheet_area_m2 / STEEL_DENSITY)
                sheet_cost = sheet_weight_kg * STEEL_PRICE_PER_KG

                doors_per_sheet = entry['doors_per_sheet']
                sheets_needed = math.ceil(batch_qty / doors_per_sheet)
                batch_cost = sheets_needed * sheet_cost
                cost_per_door = batch_cost / batch_qty if batch_qty else 0

                g = result['leaf']
                g['area_per_door_m2'] += sheet_area_m2 / doors_per_sheet
                g['inner_area_per_door_m2'] += inner_area_m2 / doors_per_sheet
                g['sheets_needed'] += sheets_needed
                g['batch_cost'] += batch_cost
                g['cost_per_door'] += cost_per_door
                g['thickness_weight_sum'] += thickness * batch_cost
                total_cost += cost_per_door
            continue

        length_mm, sheet_width_mm = _scaled_sheet_dims_mm(entry, width_mm, height_mm, box_length_delta_mm)
        sheet_area_m2 = (length_mm / 1000) * (sheet_width_mm / 1000)
        thickness = thickness_by_param[entry['thickness_param']]
        sheet_weight_kg = thickness * sheet_area_m2 * STEEL_DENSITY
        sheet_cost = sheet_weight_kg * STEEL_PRICE_PER_KG

        doors_per_sheet = entry['doors_per_sheet']
        # "other" (уголки/заглушки/порог/поперечка на партионных листах, доли
        # дверей на лист вида 8/16/19/5) — решение пользователя 2026-09-18: пока
        # партия НЕ набирает целый лист этой детали (batch_qty < doors_per_sheet),
        # деталь режут из остатков прошлых раскроев бесплатно, отдельный лист не
        # покупается — иначе заказ на 1 дверь получал полный лист "про запас"
        # (до 50%+ всей себестоимости металла), которого на реальных чертежах
        # раскроя "... (на 1 дверь)" нет вовсе (см. Б70/Т100/Х70/Н95). Как только
        # партия достигает/превышает доли на лист — обычная покупка целыми
        # листами, как и раньше (group='box' эта логика не касается: короб на
        # чертеже "на 1 дверь" — всегда целый лист, тот же размер, что и на
        # "на 2 двери").
        if entry['group'] == 'other' and batch_qty < doors_per_sheet:
            sheets_needed = 0
            batch_cost = 0.0
            cost_per_door = 0.0
        else:
            sheets_needed = math.ceil(batch_qty / doors_per_sheet)
            batch_cost = sheets_needed * sheet_cost
            cost_per_door = batch_cost / batch_qty if batch_qty else 0

        g = result[entry['group']]
        g['area_per_door_m2'] += (sheet_area_m2 / doors_per_sheet) if sheets_needed else 0
        g['sheets_needed'] += sheets_needed
        g['batch_cost'] += batch_cost
        g['cost_per_door'] += cost_per_door
        g['thickness_weight_sum'] += thickness * batch_cost
        total_cost += cost_per_door

    # (Внутренний лист металла на полотно — по стандарту не используется при наружной
    # МДФ-обшивке, см. get_active_parts/inner_steel_needed выше — теперь учитывается
    # СРАЗУ корректно внутри цикла по группе 'leaf' через split outer/inner area+
    # thickness, без постфактум-вычитания, как было раньше. Подтверждено 2026-07-23.)

    # Усилители (замковые+петлевые+петлевой стоевой) — по весу на дверь, не листом
    # (см. REINFORCEMENT_WEIGHT_KG_BY_TYPE) — не создаёт "листов", только вес/цену.
    reinforcement_kg = REINFORCEMENT_WEIGHT_KG_BY_TYPE.get(door_type, 0)
    if reinforcement_kg:
        reinforcement_cost_per_door = reinforcement_kg * STEEL_PRICE_PER_KG
        g = result['other']
        g['batch_cost'] += reinforcement_cost_per_door * batch_qty
        g['cost_per_door'] += reinforcement_cost_per_door
        g['thickness_weight_sum'] += thickness_box * (reinforcement_cost_per_door * batch_qty)
        total_cost += reinforcement_cost_per_door

    for group, g in result.items():
        # Толщина группы — средневзвешенная по стоимости (группа может сочетать
        # несколько реальных листов разной толщины, напр. "other" у 2k/3k).
        avg_thickness = (g['thickness_weight_sum'] / g['batch_cost']) if g['batch_cost'] else 0
        result[group] = {
            'area_per_door_m2': round(g['area_per_door_m2'], 3),
            'inner_area_per_door_m2': round(g['inner_area_per_door_m2'], 3),
            'total_area_m2': round(g['area_per_door_m2'] * batch_qty, 3),
            'sheets_needed': g['sheets_needed'],
            'sheet_cost': round(g['batch_cost'] / g['sheets_needed']) if g['sheets_needed'] else 0,
            'batch_cost': round(g['batch_cost']),
            'cost_per_door': round(g['cost_per_door']),
            'thickness': round(avg_thickness, 2),
        }

    result['total'] = round(total_cost)
    return result


def _armor_side_article(choice):
    """choice — 'none' / 'armor:<key>' / 'decor:<key>' -> (name, price) или None
    (ничего не ставится на эту сторону). См. ARMOR_ONLY_OPTIONS/DECOR_PLATE_OPTIONS."""
    if not choice or choice == 'none':
        return None
    kind, _, key = choice.partition(':')
    table = {'armor': ARMOR_ONLY_OPTIONS, 'decor': DECOR_PLATE_OPTIONS}.get(kind)
    if table is None:
        return None
    return table.get(key)


def calculate_cost(params):
    """Главная функция — считает полную себестоимость и цену двери (аналог calculator.calculate_cost)."""
    door_type = params.get('door_type', '2k')
    steel = calculate_steel_cost(params)
    articles = {}
    inner_steel_used = inner_steel_needed(params)
    leaf_sheets = steel['leaf']['sheets_needed']
    leaf_has_inner_display = inner_steel_used and steel['leaf'].get('inner_area_per_door_m2', 0) > 0
    leaf_sheets_display = f"{leaf_sheets}нар.+{leaf_sheets}вн." if leaf_has_inner_display else str(leaf_sheets)
    articles['Металл (раскрой партией)'] = {
        'sum': steel['total'],
        'unit': f"партия {max(params.get('batch_qty', 1), 1)} шт, "
                f"{leaf_sheets_display}+{steel['box']['sheets_needed']}+{steel['other']['sheets_needed']} листов"
                + ('' if inner_steel_used else ' (без внутреннего листа полотна — неметаллическая отделка)')
    }
    for extra_name, extra_cost, extra_note in _box_dimension_extra_steel_cost(params):
        articles[extra_name] = {'sum': round(extra_cost), 'unit': extra_note}

    # --- Петли ---
    hinge_key = params.get('hinge_type', 'italy')
    hinge_count = params.get('hinge_count', 3)
    hinge_name, hinge_price = HINGES.get(hinge_key, HINGES['italy'])
    articles['Петли'] = {'sum': round(hinge_price * hinge_count), 'unit': hinge_name,
                          'price': hinge_price, 'qty': f'{hinge_count} шт', 'category': 'hardware'}

    # --- Двухпольная дверь — 2-е (пассивное) полотно: свои петли (свой выбор
    # кол-ва), шпингалеты верх-низ вместо полноценного замка (приёмная планка
    # основного замка переезжает на это полотно — цена не меняется, отдельно
    # не считаем). Подтверждено пользователем 2026-07-22.
    if params.get('leaf_count', 1) == 2 and door_type in ('2k', '3k'):
        hinge_count_2 = params.get('hinge_count_2', 2)
        articles['Петли (2-е полотно)'] = {
            'sum': round(hinge_price * hinge_count_2), 'unit': hinge_name,
            'price': hinge_price, 'qty': f'{hinge_count_2} шт', 'category': 'hardware'}
        articles['Шпингалеты верх-низ (2-е полотно)'] = {
            'sum': round(ESPAGNOLETTE_PRICE), 'unit': '',
            'price': ESPAGNOLETTE_PRICE, 'qty': '1 шт', 'category': 'hardware'}

    # --- Покраска ---
    paint_key = params.get('paint_type', 'shagreen_std')
    paint_name, paint_price = PAINT.get(paint_key, PAINT['shagreen_std'])
    paint_kg = params.get('paint_kg', 1.2)
    if paint_price is None:
        paint_price = params.get('paint_custom_price', 0)
    articles['Порошковая покраска'] = {'sum': round(paint_price * paint_kg), 'unit': paint_name,
                                        'price': paint_price, 'qty': f'{paint_kg} кг'}

    # --- Наполнение ---
    # Объём утеплителя = площадь двери × толщина слоя утеплителя, где толщина слоя =
    # толщина полотна МИНУС толщина всех панелей сэндвича (наружная сталь/МДФ +
    # внутренняя сталь/МДФ, если есть). Раньше был фиксированный объём 0.16м³ для
    # любой двери — не зависел ни от размера, ни от толщины. Подтверждено
    # пользователем 2026-07-23.
    fill_cost = 0
    fill_type = params.get('fill_type', 'foam')
    door_width_mm_fill = params.get('width', BASE_WIDTH_MM)
    door_height_mm_fill = params.get('height', BASE_HEIGHT_MM)
    leaf_reference_mm_fill = LEAF_THICKNESS_REFERENCE_MM.get(door_type, 70)
    leaf_thickness_mm_fill = params.get('leaf_thickness_mm', leaf_reference_mm_fill)
    # Толщина МДФ теперь своя для наружной и внутренней панели (см. МДФ обшивка
    # ниже) — при отсутствии нового поля падаем на старое общее mdf_thickness
    # (обратная совместимость со старыми сохранёнными расчётами, где панели
    # были одной толщины). Подтверждено пользователем 2026-07-27.
    mdf_thickness_outer_fill = params.get('mdf_thickness_outer', params.get('mdf_thickness', 6))
    mdf_thickness_inner_fill = params.get('mdf_thickness_inner', params.get('mdf_thickness', 6))
    has_outer_mdf_for_steel = door_type != 'termolux' and params.get('mdf_outer_side', False)
    outer_panel_mm = mdf_thickness_outer_fill if has_outer_mdf_for_steel else params.get('thickness_leaf', 1.2)
    inner_panel_mm = 0.0
    if inner_steel_used:
        inner_panel_mm += params.get('thickness_leaf_inner', params.get('thickness_leaf', 1.2))
    if params.get('mdf_inner_side', False):
        inner_panel_mm += mdf_thickness_inner_fill
    insulation_thickness_mm = max(leaf_thickness_mm_fill - outer_panel_mm - inner_panel_mm, 0)
    fill_volume_m3 = ((door_width_mm_fill / 1000) * (door_height_mm_fill / 1000)
                       * (insulation_thickness_mm / 1000))
    fill_price_per_m3 = 0
    if fill_type == 'foam':
        density = params.get('fill_density', 10)
        fill_price_per_m3 = FOAM_DENSITY.get(density, 0)
        fill_cost = fill_price_per_m3 * fill_volume_m3
        fill_unit = f'пенопласт {density}кг/м³'
    elif fill_type == 'izovol':
        density = params.get('fill_density', 50)
        fill_price_per_m3 = IZOVOL_DENSITY.get(density, 0)
        fill_cost = fill_price_per_m3 * fill_volume_m3
        fill_unit = f'изовол {density}кг/м³'
    elif fill_type == 'minvata':
        fill_price_per_m3 = MINVATA_PRICE
        fill_cost = fill_price_per_m3 * fill_volume_m3
        fill_unit = 'мин. вата 50кг/м³'
    else:
        fill_cost = 0
        fill_unit = ''
    articles['Наполнение'] = {'sum': round(fill_cost), 'unit': fill_unit,
                               'price': round(fill_price_per_m3), 'qty': f'{round(fill_volume_m3, 3)} м³'}

    # Утепление замковых скважин — на 1 замок; при 2 замках (second_lock) две
    # скважины, значит объём удваивается. Подтверждено пользователем 2026-07-21.
    lock_area_insulation = params.get('lock_area_insulation', True)
    if lock_area_insulation:
        lock_count = 2 if params.get('second_lock', False) else 1
        pn_volume = params.get('penoplex_volume_m3', 0.01) * lock_count
        articles['Утепление замковых скважин (пеноплекс)'] = {
            'sum': round(PENOPLEX_LOCK_PRICE * pn_volume),
            'unit': 'пеноплекс 45кг/м³' + (' ×2 (2 замка)' if lock_count == 2 else ''),
            'price': PENOPLEX_LOCK_PRICE, 'qty': f'{round(pn_volume, 4)} м³'}

    # Фольгоизол (терморазрыв) — раньше отдельный чекбокс, доступный для ЛЮБОГО
    # типа двери, хотя терморазрыв уже отдельный door_type='thermo' — избыточный
    # выбор, привязано напрямую к типу двери. Подтверждено пользователем 2026-07-21.
    if door_type == 'thermo':
        folgo_area_m2 = params.get('folgoizol_area_m2', 1.0)
        articles['Фольгоизол (терморазрыв)'] = {'sum': round(FOLGOIZOL_PRICE * folgo_area_m2), 'unit': '',
                                                 'price': FOLGOIZOL_PRICE, 'qty': f'{folgo_area_m2} м²'}

    # --- МДФ (внутренняя всегда, наружная — выбираемая опция кроме термолюкса) ---
    # Толщина/плотность — своя для каждой стороны (подтверждено пользователем
    # 2026-07-27: раньше был один общий mdf_thickness/mdf_density на обе панели).
    # Старые сохранённые расчёты (без mdf_thickness_outer/inner) падают на
    # общее mdf_thickness/mdf_density — обе стороны получаются одинаковыми,
    # как и было раньше (полная обратная совместимость).
    door_width_mm = params.get('width', BASE_WIDTH_MM)
    door_height_mm = params.get('height', BASE_HEIGHT_MM)
    mdf_thickness_outer = params.get('mdf_thickness_outer', params.get('mdf_thickness', 6))
    mdf_density_outer = params.get('mdf_density_outer', params.get('mdf_density', 'standard'))
    mdf_thickness_inner = params.get('mdf_thickness_inner', params.get('mdf_thickness', 6))
    mdf_density_inner = params.get('mdf_density_inner', params.get('mdf_density', 'standard'))

    mdf_price_table_outer = MDF_DENSITY_OPTIONS.get(mdf_density_outer, MDF_DENSITY_OPTIONS['standard'])[1]
    mdf_price_per_sheet_outer = mdf_price_table_outer.get(mdf_thickness_outer, 0)
    mdf_price_table_inner = MDF_DENSITY_OPTIONS.get(mdf_density_inner, MDF_DENSITY_OPTIONS['standard'])[1]
    mdf_price_per_sheet_inner = mdf_price_table_inner.get(mdf_thickness_inner, 0)
    # Стоимость — по факту площади (5% запас уже в _mdf_outer_area_m2), НЕ
    # округлением до целого листа: раньше платили за целый лист даже когда
    # реально нужна была его малая доля — исправлено 2026-07-23. MDF_SHEET_AREA_M2
    # остаётся только как способ перевести цену листа в цену за м².
    mdf_price_per_m2_outer = (mdf_price_per_sheet_outer / MDF_SHEET_AREA_M2) if MDF_SHEET_AREA_M2 > 0 else 0
    mdf_price_per_m2_inner = (mdf_price_per_sheet_inner / MDF_SHEET_AREA_M2) if MDF_SHEET_AREA_M2 > 0 else 0

    # Внутренняя обшивка — раньше была всегда, теперь опция, выключенная по
    # умолчанию: по стандарту при заказе наружной МДФ внутренняя не ставится и
    # не должна начисляться сама по себе (подтверждено пользователем 2026-07-20,
    # повторно уточнено 2026-07-20 — раньше дефолт ошибочно был True, из-за чего
    # плёнка/панель по обеим сторонам считались одновременно даже когда клиент
    # заказывал только наружную отделку).
    is_double_leaf_mdf = params.get('leaf_count', 1) == 2 and door_type in ('2k', '3k')
    has_inner_mdf = params.get('mdf_inner_side', False)
    inner_area_m2 = _mdf_inner_area_m2(door_type, door_width_mm, door_height_mm) if has_inner_mdf else 0
    has_outer_mdf = door_type != 'termolux' and params.get('mdf_outer_side', False)
    outer_area_m2 = 0.0
    outer_sides_desc = []
    if has_outer_mdf:
        outer_area_m2 += _mdf_outer_area_m2(door_width_mm, door_height_mm)
        outer_sides_desc.append('outer')
        # Двухпольная — наружная МДФ-панель есть и на 2-м полотне (своя ширина,
        # тот же тип отделки, но материал/цвет может быть свой). Подтверждено
        # пользователем 2026-07-22.
        if is_double_leaf_mdf:
            outer_area_m2 += _mdf_outer_area_m2(params.get('width_2', door_width_mm), door_height_mm)
            outer_sides_desc.append('outer 2-е полотно')

    if has_inner_mdf:
        articles['МДФ обшивка (внутр.)'] = {
            'sum': round(inner_area_m2 * mdf_price_per_m2_inner),
            'unit': f"{mdf_thickness_inner}мм",
            'price': round(mdf_price_per_m2_inner), 'qty': f'{round(inner_area_m2, 3)} м²'}
    if has_outer_mdf:
        articles['МДФ обшивка (наружн.)'] = {
            'sum': round(outer_area_m2 * mdf_price_per_m2_outer),
            'unit': f"{mdf_thickness_outer}мм ({'+'.join(outer_sides_desc)})",
            'price': round(mdf_price_per_m2_outer), 'qty': f'{round(outer_area_m2, 3)} м²'}
    # Наружная плёнка/наличники/фальшфрамуга ниже все считаются по цене
    # НАРУЖНОЙ панели (mdf_price_per_m2_outer) — они физически используют тот
    # же лист/пресс, что и наружная МДФ-панель, не внутреннюю.
    mdf_price_per_m2 = mdf_price_per_m2_outer

    # --- Клей макромер — сборка сэндвича полотна (металл-утеплитель-металл/МДФ),
    # ВСЕГДА присутствует независимо от МДФ: заливается на наружное металл.
    # полотно ПЕРЕД утеплителем, и такая же порция — поверх утеплителя перед
    # закрытием (внутренним металл. листом или МДФ-панелью, если она есть —
    # порция та же, отдельно клеить МДФ изнутри не нужно). Порция зависит от
    # наполнения: пенопласт — 150г, изовол/минвата — 250г (плитный утеплитель
    # толще/плотнее). Итого 2 порции на дверь. Подтверждено пользователем
    # 2026-07-21 (заменяет прежнее ошибочное деление на "внутр./наружн. панель").
    fill_type_for_glue = params.get('fill_type', 'foam')
    macromer_portion_kg = MACROMER_GLUE_PORTION_BY_FILL.get(fill_type_for_glue, MACROMER_GLUE_PORTION_BY_FILL['foam'])
    macromer_total_kg = 2 * macromer_portion_kg
    articles['Клей макромер (сборка полотна)'] = {
        'sum': round(MACROMER_GLUE_PRICE * macromer_total_kg),
        'unit': f'({fill_type_for_glue})',
        'price': MACROMER_GLUE_PRICE, 'qty': f'{macromer_total_kg} кг'}

    # --- Жидкие гвозди — только наклейка наружной декоративной МДФ-панели
    # поверх уже собранного полотна, отдельная от сборки сэндвича операция.
    if has_outer_mdf:
        outer_glue_kg = params.get('outer_panel_glue_kg', OUTER_PANEL_GLUE_KG)
        articles['Жидкие гвозди (наружн. МДФ-панель)'] = {
            'sum': round(LIQUID_NAILS_PRICE * outer_glue_kg), 'unit': '',
            'price': LIQUID_NAILS_PRICE, 'qty': f'{outer_glue_kg} кг'}

    # --- Плёнка ПВХ (расход по длине отреза от рулона, см. PVC_FILM_* выше) ---
    # Внутренняя и наружная панели могут быть в разной плёнке. Внутренняя плёнка
    # не нужна, если нет самой внутренней МДФ-обшивки (has_inner_mdf=False) или
    # если внутренняя панель уже закрыта дизайном межкомнатной двери
    # (interior_cladding) — тогда плёнку на неё класть не нужно.
    film_name_inner = (params.get('pvc_film_name_inner', '')
                        if has_inner_mdf and not params.get('has_interior_cladding', False) else '')
    if film_name_inner:
        film_rate_inner = next((price for name, price, _w in PVC_FILM_PRICE_LIST if name == film_name_inner), 0)
        articles['Плёнка ПВХ (внутренняя)'] = {
            'sum': round(film_rate_inner * PVC_FILM_INNER_LENGTH_M),
            'unit': f'{film_name_inner} (фикс.)',
            'price': film_rate_inner, 'qty': f'{PVC_FILM_INNER_LENGTH_M} пог.м'}

    # Если раскладка нарисована на canvas (outer_panel_layout) — считаем ВСЮ
    # плёнку наружной панели + наличники через общий пул под пресс (площадь,
    # не "1 цвет = 1 прогон"). Иначе — старая логика 1/2 цвета ниже, без
    # изменений (обратная совместимость со всеми сохранёнными расчётами).
    outer_layout = params.get('outer_panel_layout') or []
    if has_outer_mdf and outer_layout:
        articles.update(_outer_panel_press_articles(params, mdf_price_per_m2))
    else:
        # Наружная панель может состоять из 2 частей в РАЗНОМ цвете плёнки (напр.
        # верх/низ разных панелей) — каждый цвет клеится своим press-циклом, т.е.
        # расход плёнки удваивается (2 отдельных фикс. отреза), а не делится
        # пополам. Подтверждено пользователем 2026-07-20.
        has_outer_two_colors = has_outer_mdf and params.get('has_outer_two_colors', False)
        film_name_outer = params.get('pvc_film_name_outer', '') if has_outer_mdf else ''
        film_name_outer_2 = params.get('pvc_film_name_outer_2', '') if has_outer_two_colors else ''
        if film_name_outer:
            film_rate_outer = next((price for name, price, _w in PVC_FILM_PRICE_LIST if name == film_name_outer), 0)
            label = 'Плёнка ПВХ (наружная, панель 1)' if has_outer_two_colors else 'Плёнка ПВХ (наружная)'
            articles[label] = {
                'sum': round(film_rate_outer * PVC_FILM_OUTER_LENGTH_M),
                'unit': f'{film_name_outer} (фикс.)',
                'price': film_rate_outer, 'qty': f'{PVC_FILM_OUTER_LENGTH_M} пог.м'}
        if film_name_outer_2:
            film_rate_outer_2 = next((price for name, price, _w in PVC_FILM_PRICE_LIST if name == film_name_outer_2), 0)
            articles['Плёнка ПВХ (наружная, панель 2)'] = {
                'sum': round(film_rate_outer_2 * PVC_FILM_OUTER_LENGTH_M),
                'unit': f'{film_name_outer_2} (фикс.)',
                'price': film_rate_outer_2, 'qty': f'{PVC_FILM_OUTER_LENGTH_M} пог.м'}

    # Наличники из МДФ — независимая опция (не требует наружной МДФ-панели,
    # подтверждено пользователем 2026-07-24), см. _nalichnik_articles.
    articles.update(_nalichnik_articles(params))

    # Фальшфрамуга — накладка на стену, повторяет дизайн наружной панели,
    # см. _falsh_framuga_articles. Подтверждено пользователем 2026-07-24.
    articles.update(_falsh_framuga_articles(params, mdf_price_per_m2))

    # Двухпольная — 2-е полотно тоже наружная МДФ (тот же тип отделки), но
    # плёнка/дизайн может быть своя (отдельный цвет). Отдельная от "наружная,
    # панель 2" выше — та про 2 цвета НА ОДНОМ полотне, эта — про ВТОРОЕ
    # полотно целиком. Подтверждено пользователем 2026-07-22. Раскладка на
    # canvas сейчас поддержана только для 1-го полотна — 2-е всегда одноцветное.
    if is_double_leaf_mdf and has_outer_mdf:
        film_name_outer_leaf2 = params.get('pvc_film_name_outer_leaf2', '')
        if film_name_outer_leaf2:
            film_rate_outer_leaf2 = next(
                (price for name, price, _w in PVC_FILM_PRICE_LIST if name == film_name_outer_leaf2), 0)
            articles['Плёнка ПВХ (2-е полотно)'] = {
                'sum': round(film_rate_outer_leaf2 * PVC_FILM_OUTER_LENGTH_M),
                'unit': f'{film_name_outer_leaf2} (фикс.)',
                'price': film_rate_outer_leaf2, 'qty': f'{PVC_FILM_OUTER_LENGTH_M} пог.м'}

    # --- Стеклопакет (2х-камерный, свой размер) — для 2к/3к/thermo. У
    # термолюкса стекло в филёнках считается АВТОМАТИЧЕСКИ ниже (по тем же
    # ценам/правилам, но от известного размера каждой остеклённой филёнки —
    # свой размер тут вводить не нужно, это раньше был отдельный несвязанный
    # блок, что и путало).
    if params.get('has_glazing', False) and door_type != 'termolux':
        glazing_w_mm = params.get('glazing_width_mm', 0)
        glazing_h_mm = params.get('glazing_height_mm', 0)
        raw_area_m2 = (glazing_w_mm / 1000) * (glazing_h_mm / 1000)
        billed_area_m2 = _round_glazing_area(raw_area_m2)
        glazing_cost = billed_area_m2 * GLAZING_PRICE_PER_M2
        extras = []
        if params.get('glazing_facet', False):
            glazing_cost += GLAZING_FACET_SURCHARGE
            extras.append('фацет')
        if params.get('glazing_kovka', False):
            glazing_cost += GLAZING_KOVKA_SURCHARGE
            extras.append('внутр. ковка')
        extras_desc = f", +{'+'.join(extras)}" if extras else ''
        articles['Стеклопакет'] = {
            'sum': round(glazing_cost),
            'unit': f'2х-камерный, {glazing_w_mm}×{glazing_h_mm}мм ({round(raw_area_m2, 3)}м² → '
                    f'{billed_area_m2}м² для расчёта){extras_desc}',
            'price': GLAZING_PRICE_PER_M2, 'qty': f'{billed_area_m2} м²'}

    # --- Внутренняя отделка по дизайну межкомнатной двери (царговая/щитовая) ---
    # Цена уже посчитана в app.py (icalc.get_base_price() × 70%/40%) — этот модуль
    # не завязан на interior_door_calculator.py, просто добавляет готовое число статьёй.
    if params.get('interior_cladding_cost'):
        articles['Внутренняя отделка (дизайн межкомнатной двери)'] = {
            'sum': round(params['interior_cladding_cost']),
            'unit': params.get('interior_cladding_label', '')}

    # --- Филёнки + рамки под стекло + ковка (только термолюкс) ---
    if door_type == 'termolux':
        filenka_count = params.get('filenka_count', 1)
        fdata = FILENKA_DATA.get(filenka_count, FILENKA_DATA[1])

        rib_cost = FILENKA_RIB_QTY * (FILENKA_RIB_LENGTH_MM / 1000) * TUBE_PRICE_PER_M['40x20']
        articles['Рёбра жёсткости филёнок'] = {
            'sum': round(rib_cost),
            'unit': 'труба 40×20' + (', цена уточняется' if not TUBE_PRICE_PER_M['40x20'] else ''),
            'price': TUBE_PRICE_PER_M['40x20'],
            'qty': f'{round(FILENKA_RIB_QTY * FILENKA_RIB_LENGTH_MM / 1000, 2)} м'}

        # filenka_glazed_positions — список ВЫБРАННЫХ позиций (напр. только
        # 'top') — не все филёнки способны остекляться в принципе (см.
        # glass_positions выше), поэтому берём пересечение с тем, что реально
        # предусмотрено в источнике для этого кол-ва филёнок.
        available_positions = fdata['glass_positions'] or {}
        glazed_positions = [p for p in params.get('filenka_glazed_positions', []) if p in available_positions]
        is_glazed = bool(glazed_positions)
        if is_glazed:
            frame_tube_m = sum(available_positions[p][2] * 2 * (available_positions[p][0] + available_positions[p][1]) / 1000
                                for p in glazed_positions)
            pos_desc = ', '.join(FILENKA_POSITION_LABELS.get(p, p) for p in glazed_positions)
            articles['Рамки под стекло (филёнки)'] = {
                'sum': round(frame_tube_m * TUBE_PRICE_PER_M['25x25']),
                'unit': f'{pos_desc}, труба 25×25, цена уточняется',
                'price': TUBE_PRICE_PER_M['25x25'], 'qty': f'{round(frame_tube_m, 2)} м'}

            # Само стекло — 2х-камерный стеклопакет, та же формула/цена, что и
            # для 2к/3к/thermo (2500₽/м², округление до шага 0.5м²), но размер
            # берётся из глазс_positions каждой остеклённой филёнки — свой
            # размер вводить не нужно.
            glass_cost = 0.0
            glass_billed_total_m2 = 0.0
            glass_desc_parts = []
            for p in glazed_positions:
                w_mm, h_mm, _qty = available_positions[p]
                raw_m2 = (w_mm / 1000) * (h_mm / 1000)
                billed_m2 = _round_glazing_area(raw_m2)
                glass_cost += billed_m2 * GLAZING_PRICE_PER_M2
                glass_billed_total_m2 += billed_m2
                glass_desc_parts.append(f"{FILENKA_POSITION_LABELS.get(p, p)} {w_mm}×{h_mm}мм→{billed_m2}м²")
            articles['Стекло в филёнках'] = {
                'sum': round(glass_cost),
                'unit': f"2х-камерный, {'; '.join(glass_desc_parts)}",
                'price': GLAZING_PRICE_PER_M2, 'qty': f'{round(glass_billed_total_m2, 2)} м²'}

            kovka_position = params.get('kovka_position', 'none')  # none/inside/outside/both
            if kovka_position != 'none':
                kovka_tube_m = 0.0
                kovka_desc = []
                if kovka_position in ('inside', 'both') and fdata['kovka_inside']:
                    ki = fdata['kovka_inside']
                    kovka_tube_m += ki['center'][0] / 1000 * ki['center'][1] \
                        + ki['crossbars'][0] / 1000 * ki['crossbars'][1]
                    kovka_desc.append('внутри (труба 10×10)')
                if kovka_position in ('outside', 'both') and fdata['kovka_outside']:
                    ko = fdata['kovka_outside']
                    kovka_tube_m += ko['center'][0] / 1000 * ko['center'][1] \
                        + ko['crossbars'][0] / 1000 * ko['crossbars'][1]
                    kovka_desc.append('снаружи (труба 15×15)')
                if kovka_desc:
                    articles['Ковка'] = {
                        'sum': round(kovka_tube_m * TUBE_PRICE_PER_M['10x10']),
                        'unit': f"{', '.join(kovka_desc)}, цена уточняется",
                        'price': TUBE_PRICE_PER_M['10x10'], 'qty': f'{round(kovka_tube_m, 2)} м'}

            if params.get('kovka_overlay', False) and fdata.get('kovka_overlay_area_m2'):
                articles['Накладная ковка (лист 5мм)'] = {
                    'sum': round(fdata['kovka_overlay_area_m2'] * KOVKA_OVERLAY_SHEET_PRICE_PER_M2),
                    'unit': 'цена уточняется',
                    'price': KOVKA_OVERLAY_SHEET_PRICE_PER_M2, 'qty': f"{fdata['kovka_overlay_area_m2']} м²"}

    # --- Уплотнитель — по контурам: длина/дверь = кол-во контуров × периметр
    # полотна × 1.1 запас (~6м на 1 контур). У 2к/3к контуров фиксировано
    # (2/3), у терморазрыва — выбор 2/3(станд.)/4; если контуров 4, 4-й ВСЕГДА
    # П-образный, остальные — любые на выбор (согласно ТЗ).
    weatherstrip_key = params.get('weatherstrip', 'd_10')
    ws_name, ws_price = WEATHERSTRIP.get(weatherstrip_key, WEATHERSTRIP['d_10'])
    one_contour_m = contour_length_m(params.get('height', BASE_HEIGHT_MM), params.get('width', BASE_WIDTH_MM))
    contour_count = CONTOUR_COUNT_BY_TYPE.get(door_type, params.get('contour_count', THERMO_DEFAULT_CONTOURS))

    if door_type == 'thermo' and contour_count == 4:
        pobr_name, pobr_price = WEATHERSTRIP['p_5_5']
        ws_cost = 3 * one_contour_m * ws_price + 1 * one_contour_m * pobr_price
        ws_unit = f'{ws_name} × 3 контура + {pobr_name} × 1 контур (4-й — только П-обр)'
    else:
        ws_cost = contour_count * one_contour_m * ws_price
        ws_unit = ws_name
    articles['Уплотнитель'] = {'sum': round(ws_cost), 'unit': ws_unit,
                                'price': ws_price, 'qty': f'{contour_count} конт. × {one_contour_m} м'}

    if door_type == 'thermo':
        cork_cost = contour_count * one_contour_m * CORK_GASKET_PRICE_PER_M
        articles['Пробковый уплотнитель (терморазрыв)'] = {
            'sum': round(cork_cost), 'unit': '',
            'price': CORK_GASKET_PRICE_PER_M, 'qty': f'{contour_count} конт. × {one_contour_m} м'}

    # Противопожарный вариант EI 30 — доп. контур уплотнителя ИЗ ППЖ 10×1.5,
    # ПОВЕРХ обычного уплотнителя (не замена), независимо от door_type/уже
    # выбранного типа уплотнителя. Подтверждено пользователем 2026-07-27.
    if params.get('has_ei30', False):
        ppzh_name, ppzh_price = WEATHERSTRIP['ppzh_10x1_5']
        articles['Уплотнитель ППЖ (EI 30)'] = {
            'sum': round(one_contour_m * ppzh_price),
            'unit': f'{ppzh_name} (доп. контур)',
            'price': ppzh_price, 'qty': f'{one_contour_m} м',
            'category': 'extra'}

    # --- Замки ---
    lock_mechanism = params.get('lock_mechanism', 'suvald')  # sувальдный/цилиндровый
    lock_brand = params.get('lock_brand', 'gardian')
    locks_table = LOCKS_SUVALD if lock_mechanism == 'suvald' else LOCKS_CYLINDER
    lock_name, lock_price = locks_table.get(lock_brand, list(locks_table.values())[0])
    articles['Замок основной'] = {'sum': lock_price, 'unit': lock_name,
                                   'price': lock_price, 'qty': '1 шт', 'category': 'hardware'}

    if params.get('second_lock', False):
        lock2_mechanism = params.get('lock2_mechanism', 'suvald')
        lock2_brand = params.get('lock2_brand', 'gardian')
        locks2_table = LOCKS_SUVALD if lock2_mechanism == 'suvald' else LOCKS_CYLINDER
        lock2_name, lock2_price = locks2_table.get(lock2_brand, list(locks2_table.values())[0])
        articles['Замок дополнительный'] = {'sum': lock2_price, 'unit': lock2_name,
                                             'price': lock2_price, 'qty': '1 шт', 'category': 'hardware'}

    # --- Фурнитура замка — каждый компонент отдельной строкой (подтверждено
    # пользователем 2026-07-23). Броня/накладки — ОДНА позиция (это одно и то
    # же), доступна для ЛЮБОГО механизма замка (раньше — только сувальдный).
    # Поворотник теперь опционален (не у каждой двери он есть). Задвижка —
    # независимый переключатель ("третий замок"), не привязана к механизму.
    handle_name, handle_price = HANDLE_OPTIONS.get(
        params.get('handle_finish', 'black'), HANDLE_OPTIONS['black'])
    articles['Ручка'] = {'sum': round(handle_price), 'unit': handle_name,
                          'price': round(handle_price), 'qty': '1 шт', 'category': 'hardware'}

    if params.get('has_turn_knob', True):
        turn_knob_name, turn_knob_price = TURN_KNOB_OPTIONS.get(
            params.get('turn_knob_finish', 'black'), TURN_KNOB_OPTIONS['black'])
        articles['Поворотник'] = {'sum': round(turn_knob_price), 'unit': turn_knob_name,
                                   'price': round(turn_knob_price), 'qty': '1 шт', 'category': 'hardware'}

    # Броня/накладка — по сторонам НЕЗАВИСИМО (наружная/внутренняя могут быть
    # броня, накладка или ничего), подтверждено пользователем 2026-07-27 —
    # уточняет более раннее "броня и накладка — одно и то же". Новые расчёты
    # (через актуальный UI) ВСЕГДА выставляют armor_outer_choice/
    # armor_inner_choice явно — их отсутствие означает старый сохранённый
    # расчёт БЕЗ per-side полей, для которого используем старую совмещённую
    # модель (armor_plate_finish) без изменения цены.
    if 'armor_outer_choice' in params or 'armor_inner_choice' in params:
        outer_pick = _armor_side_article(params.get('armor_outer_choice', 'none'))
        if outer_pick:
            articles['Бронепластины/накладка (наружн.)'] = {
                'sum': round(outer_pick[1]), 'unit': outer_pick[0],
                'price': round(outer_pick[1]), 'qty': '1 шт', 'category': 'hardware'}
        inner_pick = _armor_side_article(params.get('armor_inner_choice', 'none'))
        if inner_pick:
            articles['Бронепластины/накладка (внутр.)'] = {
                'sum': round(inner_pick[1]), 'unit': inner_pick[0],
                'price': round(inner_pick[1]), 'qty': '1 шт', 'category': 'hardware'}
    else:
        armor_name, armor_price = ARMOR_PLATE_OPTIONS.get(
            params.get('armor_plate_finish', 'black'), ARMOR_PLATE_OPTIONS['black'])
        articles['Бронепластины'] = {'sum': round(armor_price), 'unit': armor_name,
                                      'price': round(armor_price), 'qty': '1 шт', 'category': 'hardware'}

    if lock_mechanism == 'suvald':
        articles['Эксцентрик'] = {'sum': round(ECCENTRIC_PRICE), 'unit': 'Эксцентрик Крит',
                                   'price': round(ECCENTRIC_PRICE), 'qty': '1 шт', 'category': 'hardware'}
    else:
        mech_name, mech_price = CYLINDER_MECHANISM_OPTIONS.get(
            params.get('cylinder_mechanism', 'standard'), CYLINDER_MECHANISM_OPTIONS['standard'])
        articles[mech_name] = {'sum': round(mech_price), 'unit': '',
                                'price': round(mech_price), 'qty': '1 шт', 'category': 'hardware'}
        # Тип задней части цилиндра — ключ-ключ / ключ-шток / ключ-вертушка
        # (подтверждено пользователем 2026-07-27): вертушка на шток и вставка
        # нужны ТОЛЬКО у "ключ-шток" — у "ключ-вертушка" вертушка уже встроена
        # в сам механизм (как напр. Z3002Knob), у "ключ-ключ" вообще нет ни
        # штока, ни вертушки. Default 'shaft' — старое поведение (единственный
        # существовавший вариант ЦМ был буквально "...шток").
        if params.get('cylinder_mechanism_type', 'shaft') == 'shaft':
            turntable_name, turntable_price = CYLINDER_TURNTABLE_OPTIONS.get(
                params.get('cylinder_turntable', 'standard'), CYLINDER_TURNTABLE_OPTIONS['standard'])
            articles[turntable_name] = {'sum': round(turntable_price), 'unit': '',
                                         'price': round(turntable_price), 'qty': '1 шт', 'category': 'hardware'}
            for cyl_name, cyl_price in LOCK_HARDWARE_CYLINDER.values():
                articles[cyl_name] = {'sum': round(cyl_price), 'unit': '',
                                       'price': round(cyl_price), 'qty': '1 шт', 'category': 'hardware'}

    if params.get('has_bolt', True):
        bolt_name, bolt_price = BOLT_OPTIONS.get(
            params.get('bolt_type', 'standard'), BOLT_OPTIONS['standard'])
        articles['Задвижка'] = {'sum': round(bolt_price), 'unit': bolt_name,
                                 'price': round(bolt_price), 'qty': '1 шт', 'category': 'hardware'}

    # Доп. замок — свой независимый набор фурнитуры (без ручки — одна ручка на
    # дверь, подтверждено пользователем 2026-07-23): поворотник опционален,
    # бронепластины всегда доступны, эксцентрик/цилиндровые детали — по
    # механизму ВТОРОГО замка (может отличаться от основного).
    if params.get('second_lock', False):
        lock2_mechanism = params.get('lock2_mechanism', 'suvald')
        if params.get('has_turn_knob_2', False):
            tk2_name, tk2_price = TURN_KNOB_OPTIONS.get(
                params.get('turn_knob_finish_2', 'black'), TURN_KNOB_OPTIONS['black'])
            articles['Поворотник (доп. замок)'] = {'sum': round(tk2_price), 'unit': tk2_name,
                                                    'price': round(tk2_price), 'qty': '1 шт', 'category': 'hardware'}

        if 'armor_outer_choice_2' in params or 'armor_inner_choice_2' in params:
            outer2_pick = _armor_side_article(params.get('armor_outer_choice_2', 'none'))
            if outer2_pick:
                articles['Бронепластины/накладка (наружн., доп. замок)'] = {
                    'sum': round(outer2_pick[1]), 'unit': outer2_pick[0],
                    'price': round(outer2_pick[1]), 'qty': '1 шт', 'category': 'hardware'}
            inner2_pick = _armor_side_article(params.get('armor_inner_choice_2', 'none'))
            if inner2_pick:
                articles['Бронепластины/накладка (внутр., доп. замок)'] = {
                    'sum': round(inner2_pick[1]), 'unit': inner2_pick[0],
                    'price': round(inner2_pick[1]), 'qty': '1 шт', 'category': 'hardware'}
        else:
            armor2_name, armor2_price = ARMOR_PLATE_OPTIONS.get(
                params.get('armor_plate_finish_2', 'black'), ARMOR_PLATE_OPTIONS['black'])
            articles['Бронепластины (доп. замок)'] = {'sum': round(armor2_price), 'unit': armor2_name,
                                                       'price': round(armor2_price), 'qty': '1 шт',
                                                       'category': 'hardware'}

        if lock2_mechanism == 'suvald':
            articles['Эксцентрик (доп. замок)'] = {'sum': round(ECCENTRIC_PRICE), 'unit': 'Эксцентрик Крит',
                                                     'price': round(ECCENTRIC_PRICE), 'qty': '1 шт',
                                                     'category': 'hardware'}
        else:
            mech2_name, mech2_price = CYLINDER_MECHANISM_OPTIONS.get(
                params.get('cylinder_mechanism_2', 'standard'), CYLINDER_MECHANISM_OPTIONS['standard'])
            articles[f'{mech2_name} (доп. замок)'] = {'sum': round(mech2_price), 'unit': '',
                                                       'price': round(mech2_price), 'qty': '1 шт',
                                                       'category': 'hardware'}
            if params.get('cylinder_mechanism_type_2', 'shaft') == 'shaft':
                for cyl_name, cyl_price in LOCK_HARDWARE_CYLINDER.values():
                    articles[f'{cyl_name} (доп. замок)'] = {'sum': round(cyl_price), 'unit': '',
                                                             'price': round(cyl_price), 'qty': '1 шт',
                                                             'category': 'hardware'}

    # Глазок — тоже фурнитура, не расходник упаковки (перенесено из "Упаковка"
    # 2026-07-23 по замечанию пользователя). Опционален (не у каждой двери) —
    # has_peephole default True сохраняет поведение старых сохранённых расчётов.
    if params.get('has_peephole', True):
        peephole_key = params.get('peephole', 'small')
        peephole_name, peephole_price = PEEPHOLE.get(peephole_key, PEEPHOLE['small'])
        articles['Глазок'] = {'sum': round(peephole_price), 'unit': peephole_name,
                               'price': round(peephole_price), 'qty': '1 шт', 'category': 'hardware'}

    # --- Саморезы ---
    screws_cost = SCREWS_LOCK * 10 + SCREWS_PLATES * 8 + SCREWS_CORNERS * 8
    articles['Саморезы'] = {'sum': round(screws_cost), 'unit': ''}

    # --- Упаковка (глазок отсюда убран — см. выше) ---
    box_key = params.get('packaging_box', '3l_plain')
    box_name, box_price = PACKAGING_BOX.get(box_key, PACKAGING_BOX['3l_plain'])
    packaging_cost = box_price * 2 + TAPE_PRICE_PER_M * 16 + HARDWARE_BOX_PRICE
    articles['Упаковка'] = {'sum': round(packaging_cost), 'unit': box_name}

    if params.get('has_custom_decor', False):
        articles['Декоративный элемент индивидуально'] = {
            'sum': round(params.get('custom_decor_price', 0)), 'unit': 'по запросу тех. отдела'}

    # --- Работа (расписана по статьям, не одной суммой — подтверждено
    # пользователем 2026-07-20, чтобы видеть вклад каждой операции; привязки к
    # параметрам — по реальной таблице трудозатрат и тех. регламенту,
    # подтверждено пользователем 2026-07-21). ---
    # "Упаковка готового изделия" у термолюкса дороже (150₽), чем у остальных
    # типов (25₽, из LABOR_COMMON) — единственная статья LABOR_COMMON, которая
    # переопределяется по типу двери.
    LABOR_ARTICLE_NAMES = {
        'cutting': 'Трудозатраты: раскрой комплекта',
        'stamp': 'Трудозатраты: штамп',
        'packaging_final': 'Трудозатраты: упаковка готового изделия',
        'loading': 'Трудозатраты: погрузка',
    }
    for key, (_, price) in LABOR_COMMON.items():
        if key == 'packaging_final' and door_type in PACKAGING_LABOR_BY_TYPE:
            continue
        articles[LABOR_ARTICLE_NAMES[key]] = {'sum': round(price), 'unit': '',
                                               'price': round(price), 'qty': '1'}
    if door_type in PACKAGING_LABOR_BY_TYPE:
        articles[LABOR_ARTICLE_NAMES['packaging_final']] = {
            'sum': round(PACKAGING_LABOR_BY_TYPE[door_type]), 'unit': '',
            'price': round(PACKAGING_LABOR_BY_TYPE[door_type]), 'qty': '1'}

    # --- Гибка комплекта короба: база по типу двери + доплаты. Карман под
    # ригель (+4) есть всегда (усилитель замка ставится на любую дверь).
    # Утепление закрытой коробки (+100) — box_type=='closed'. Доп. петли сверх
    # 2х (+50 за каждую) — если hinge_count>2. Обналичка с перегибом (+12) и
    # заглушка гнутая (+2) — отдельные чекбоксы, без привязки к другим полям
    # (подтверждено пользователем — нет производственной зависимости).
    box_bend_cost = LABOR_BEND_BOX_BY_TYPE.get(door_type, 72) + LABOR_LOCK_POCKET
    box_bend_notes = ['карман']
    if params.get('box_type', 'closed') == 'closed':
        box_bend_cost += LABOR_CLOSED_BOX_INSULATION
        box_bend_notes.append('утепление короба')
    is_double_leaf_labor = params.get('leaf_count', 1) == 2 and door_type in ('2k', '3k')
    extra_hinges = max(0, params.get('hinge_count', 2) - 2)
    if is_double_leaf_labor:
        extra_hinges += max(0, params.get('hinge_count_2', 2) - 2)
    if extra_hinges:
        box_bend_cost += extra_hinges * LABOR_EXTRA_HINGE_WELD
        box_bend_notes.append(f'+{extra_hinges} петли')
    if params.get('box_fold_trim', False):
        box_bend_cost += LABOR_BOX_FOLD_TRIM
        box_bend_notes.append('обналичка с перегибом')
    if params.get('bent_plug_extra', False):
        box_bend_cost += LABOR_BENT_PLUG
        box_bend_notes.append('заглушка гнутая')
    articles['Трудозатраты: гибка комплекта короба'] = {
        'sum': round(box_bend_cost), 'unit': ' + '.join(box_bend_notes)}

    # --- Гибка комплекта полотна: штамп на СТАНДАРТНОМ размере короба (ширина
    # 860 или 960мм, высота 2050мм) — автомат (панелегиб, по типу двери);
    # любое другое сочетание — нестандартный размер (штамп не встаёт,
    # смещаются пропорции), ИЛИ стандартный размер, но выбрано плоское/тиснение
    # вместо штампа — 103₽ ручная гибка. Штампы (1/2/3/6/8/10ф) — чисто
    # визуальный узор полотна, сам номер на цену не влияет. У термолюкса своя
    # филёнчатая система, это сюда не относится. Заменяет прежний отдельный
    # чекбокс "сложное тиснение". Подтверждено пользователем 2026-07-22.
    if door_type == 'termolux':
        leaf_bend_termolux = round(LABOR_BEND_LEAF_BY_TYPE.get(door_type, 45))
        articles['Трудозатраты: гибка комплекта полотна'] = {
            'sum': leaf_bend_termolux, 'unit': '', 'price': leaf_bend_termolux, 'qty': '1'}
    else:
        leaf_pattern = params.get('leaf_pattern', 'stamp')

        def _leaf_bend(leaf_width_mm, stamp_count):
            is_standard_size = is_standard_leaf_size(leaf_width_mm, door_height_mm)
            # Штамп и плоское — оба гнутся на автомате (панелегиб), если размер
            # стандартный (плоское полотно физически проходит через тот же
            # станок, что и под штамп — уточнено пользователем 2026-07-22,
            # изначально было ошибочно записано как всегда 103₽). Тиснение —
            # ВСЕГДА вручную (103₽), независимо от размера, т.к. это ручная
            # работа не через штамп.
            if leaf_pattern in ('stamp', 'flat') and is_standard_size:
                label = f'штамп {stamp_count}ф' if leaf_pattern == 'stamp' else 'плоское полотно'
                return round(LABOR_BEND_LEAF_BY_TYPE.get(door_type, 24)), f'панелегиб (авто) — {label}'
            reason = 'нестандартный размер' if not is_standard_size else {
                'flat': 'плоское полотно', 'texture': 'тиснение'}.get(leaf_pattern, leaf_pattern)
            return round(LABOR_LEAF_BEND_MANUAL_TEXTURE), f'ручная гибка — {reason}'

        if is_double_leaf_labor:
            # Двухпольная — гибка полотна считается ДВАЖДЫ, по своим правилам
            # для каждого полотна отдельно (узор общий, но размер у каждого
            # свой) — своей отдельной ставки на эту операцию нет в таблице
            # трудозатрат, в отличие от сварки/сборки/покраски.
            sum1, unit1 = _leaf_bend(door_width_mm, params.get('leaf_stamp_count', 1))
            sum2, unit2 = _leaf_bend(params.get('width_2', door_width_mm), params.get('leaf_stamp_count', 1))
            articles['Трудозатраты: гибка полотна 1'] = {'sum': sum1, 'unit': unit1, 'price': sum1, 'qty': '1'}
            articles['Трудозатраты: гибка полотна 2'] = {'sum': sum2, 'unit': unit2, 'price': sum2, 'qty': '1'}
        else:
            leaf_sum, leaf_unit = _leaf_bend(door_width_mm, params.get('leaf_stamp_count', 1))
            articles['Трудозатраты: гибка комплекта полотна'] = {
                'sum': leaf_sum, 'unit': leaf_unit, 'price': leaf_sum, 'qty': '1'}

    # --- Сварка рёбер жёсткости (+100₽ за каждое, см. _rib_qty) и утепление
    # полотна доп. стальным листом (+100₽, только если реально добавлен —
    # has_inner_steel_leaf с наружной МДФ-обшивкой). Добавлено 2026-07-31 по
    # "дверь 3х контурная_с корректировками.xlsx".
    rib_qty_labor = _rib_count(params)
    if rib_qty_labor:
        rib_weld_cost = rib_qty_labor * LABOR_RIB_WELD
        articles['Трудозатраты: сварка рёбер жёсткости'] = {
            'sum': round(rib_weld_cost), 'unit': f'{rib_qty_labor} шт',
            'price': round(LABOR_RIB_WELD), 'qty': rib_qty_labor}
    if has_outer_mdf and params.get('has_inner_steel_leaf', False):
        articles['Трудозатраты: утепление полотна (доп. стальной лист)'] = {
            'sum': round(LABOR_LEAF_EXTRA_STEEL_INSULATION), 'unit': '',
            'price': round(LABOR_LEAF_EXTRA_STEEL_INSULATION), 'qty': '1'}

    # --- Фрезеровка пенопласта под штампованное полотно (см. коммент к
    # LABOR_FOAM_MILLING_STAMP_ONE_SIDE выше про допущение "одна/обе стороны").
    if door_type != 'termolux' and leaf_pattern == 'stamp':
        if not has_inner_mdf and not has_outer_mdf:
            foam_mill_cost, foam_mill_note = LABOR_FOAM_MILLING_STAMP_BOTH_SIDES, 'штамп с двух сторон'
        else:
            foam_mill_cost, foam_mill_note = LABOR_FOAM_MILLING_STAMP_ONE_SIDE, 'штамп с одной стороны'
        articles['Трудозатраты: фрезеровка пенопласта (под штамп)'] = {
            'sum': round(foam_mill_cost), 'unit': foam_mill_note,
            'price': round(foam_mill_cost), 'qty': '1'}

    # --- ЧПУ-фрезеровка панелей — внутренняя (флет, если есть внутр. МДФ) и
    # наружная (по уровню сложности врезки, если есть наруж. МДФ) + УФ печать
    # (патина/чернение) отдельным чекбоксом поверх наружной фрезеровки.
    if has_inner_mdf:
        articles['Трудозатраты: фрезеровка ЧПУ (внутр. панель)'] = {
            'sum': round(CNC_MILLING_INNER), 'unit': '', 'price': round(CNC_MILLING_INNER), 'qty': '1'}
    if has_outer_mdf:
        outer_milling_level = params.get('outer_milling_level', 'none')
        level_label, level_price = CNC_MILLING_OUTER_LEVELS.get(
            outer_milling_level, CNC_MILLING_OUTER_LEVELS['none'])
        if level_price:
            articles['Трудозатраты: фрезеровка ЧПУ (наружн. панель)'] = {
                'sum': round(level_price), 'unit': level_label, 'price': round(level_price), 'qty': '1'}
        if outer_milling_level != 'none' and params.get('uv_print_patina', False):
            articles['Трудозатраты: УФ печать (патина/чернение)'] = {
                'sum': round(UV_PRINT_PATINA), 'unit': '', 'price': round(UV_PRINT_PATINA), 'qty': '1'}

    # --- Клей+ламинация панелей — раньше начислялись всегда (даже без МДФ),
    # теперь привязаны к наличию внутренней/наружной МДФ-панели.
    if has_inner_mdf:
        articles['Трудозатраты: клей для ламинации (внутр. панель)'] = {
            'sum': round(LAMINATION_INNER_GLUE), 'unit': '', 'price': round(LAMINATION_INNER_GLUE), 'qty': '1'}
        articles['Трудозатраты: ламинация (внутр. панель)'] = {
            'sum': round(LAMINATION_INNER_LABOR), 'unit': '', 'price': round(LAMINATION_INNER_LABOR), 'qty': '1'}
    if has_outer_mdf:
        articles['Трудозатраты: клей для ламинации (наружн. панель)'] = {
            'sum': round(LAMINATION_OUTER_GLUE), 'unit': '', 'price': round(LAMINATION_OUTER_GLUE), 'qty': '1'}
        articles['Трудозатраты: ламинация (наружн. панель)'] = {
            'sum': round(LAMINATION_OUTER_LABOR), 'unit': '', 'price': round(LAMINATION_OUTER_LABOR), 'qty': '1'}

    if door_type == 'thermo':
        # у терморазрыва сварка/сборка/покраска — фиксированные значения, нет
        # выбора клеевая/сварная или 2-сторонний МДФ (в исходнике один вариант)
        articles[f'Трудозатраты: {WELDING_THERMO[0]}'] = {
            'sum': round(WELDING_THERMO[1]), 'unit': '', 'price': round(WELDING_THERMO[1]), 'qty': '1'}
        articles[f'Трудозатраты: {ASSEMBLY_THERMO[0]}'] = {
            'sum': round(ASSEMBLY_THERMO[1]), 'unit': '', 'price': round(ASSEMBLY_THERMO[1]), 'qty': '1'}
        # 4-контурный терморазрыв красится дороже (278₽) базовых 180₽ —
        # добавлено 2026-07-31.
        thermo_contour_count = params.get('contour_count', THERMO_DEFAULT_CONTOURS)
        if thermo_contour_count == 4:
            paint_labor_thermo = round(PAINT_LABOR_THERMO_4CONTOUR)
        else:
            paint_labor_thermo = round(PAINT_LABOR_BY_TYPE.get(door_type, 180))
        articles['Трудозатраты: покраска конструкции'] = {
            'sum': paint_labor_thermo, 'unit': '', 'price': paint_labor_thermo, 'qty': '1'}
    elif door_type == 'termolux':
        # у термолюкса сварка/сборка тоже фиксированы, но зависят от того,
        # остеклена дверь (хотя бы одна филёнка выбрана) или полностью глухая
        fdata_labor = FILENKA_DATA.get(params.get('filenka_count', 1), FILENKA_DATA[1])
        available_positions_labor = fdata_labor['glass_positions'] or {}
        is_glazed = any(p in available_positions_labor for p in params.get('filenka_glazed_positions', []))
        welding_labor = WELDING_TERMOLUX_GLAZED if is_glazed else WELDING_TERMOLUX_BLIND
        assembly_labor = ASSEMBLY_TERMOLUX_GLAZED if is_glazed else ASSEMBLY_TERMOLUX_BLIND
        articles[f'Трудозатраты: {welding_labor[0]}'] = {
            'sum': round(welding_labor[1]), 'unit': '', 'price': round(welding_labor[1]), 'qty': '1'}
        articles[f'Трудозатраты: {assembly_labor[0]}'] = {
            'sum': round(assembly_labor[1]), 'unit': '', 'price': round(assembly_labor[1]), 'qty': '1'}
        paint_labor_termolux = round(PAINT_LABOR_BY_TYPE.get(door_type, 428))
        articles['Трудозатраты: покраска конструкции'] = {
            'sum': paint_labor_termolux, 'unit': '', 'price': paint_labor_termolux, 'qty': '1'}
    elif is_double_leaf_labor:
        # Двухпольная дверь — сварка/сборка/покраска ЗАМЕНЯЮТСЯ фикс. ставками
        # на весь двухстворчатый узел (не по конструкции/контурности — своя
        # отдельная технология). Подтверждено пользователем 2026-07-22.
        articles[f'Трудозатраты: {WELDING_DOUBLE_LEAF[0]}'] = {
            'sum': round(WELDING_DOUBLE_LEAF[1]), 'unit': '', 'price': round(WELDING_DOUBLE_LEAF[1]), 'qty': '1'}
        articles[f'Трудозатраты: {ASSEMBLY_DOUBLE_LEAF[0]}'] = {
            'sum': round(ASSEMBLY_DOUBLE_LEAF[1]), 'unit': '', 'price': round(ASSEMBLY_DOUBLE_LEAF[1]), 'qty': '1'}
        articles['Трудозатраты: покраска конструкции'] = {
            'sum': round(PAINT_DOUBLE_LEAF), 'unit': 'двухстворчатая',
            'price': round(PAINT_DOUBLE_LEAF), 'qty': '1'}
        if params.get('paint_type') == 'muar_9005':
            articles['Трудозатраты: доп. подготовка к цвету муар'] = {
                'sum': round(PAINT_MUAR_PREP), 'unit': '', 'price': round(PAINT_MUAR_PREP), 'qty': '1'}
    else:
        # 2к/3к — сварка по конструкции (клеевая/сварная/2-сторонний МДФ) и
        # контурности (2к=2 контура, 3к=3 контура); минвата на сварной двери —
        # фиксированная ставка ВМЕСТО обычной сварной по контурам (заменяет).
        construction_type = params.get('construction_type', 'bonded')  # bonded/welded/2side_mdf
        contour_count = CONTOUR_COUNT_BY_TYPE.get(door_type, 2)
        if construction_type == 'welded' and params.get('fill_type') == 'minvata':
            welding_labor = WELDING_MINVATA_WELDED
        else:
            weld_construction_key = 'welded' if construction_type == 'welded' else 'bonded'
            welding_labor = WELDING_BY_CONSTRUCTION_CONTOUR[(weld_construction_key, contour_count)]
        articles[f'Трудозатраты: {welding_labor[0]}'] = {
            'sum': round(welding_labor[1]), 'unit': '', 'price': round(welding_labor[1]), 'qty': '1'}
        if construction_type == '2side_mdf':
            articles['Трудозатраты: смещение петель на обналичку (2-сторонний МДФ)'] = {
                'sum': round(LABOR_2SIDE_MDF_HINGE_SHIFT), 'unit': '',
                'price': round(LABOR_2SIDE_MDF_HINGE_SHIFT), 'qty': '1'}

        if construction_type == '2side_mdf':
            assembly_labor = ASSEMBLY_2SIDE_MDF
        elif construction_type == 'welded':
            assembly_labor = ASSEMBLY_WELDED
        else:
            assembly_labor = ASSEMBLY_BONDED
        articles[f'Трудозатраты: {assembly_labor[0]}'] = {
            'sum': round(assembly_labor[1]), 'unit': '', 'price': round(assembly_labor[1]), 'qty': '1'}

        # Покраска — по конструкции: сварная фиксированная ставка (220),
        # иначе по типу двери (клееная/2-сторонний МДФ); + доп. подготовка
        # к цвету муар поверх, независимо от конструкции.
        if construction_type == 'welded':
            articles['Трудозатраты: покраска конструкции'] = {
                'sum': round(PAINT_WELDED_LABOR), 'unit': 'сварная',
                'price': round(PAINT_WELDED_LABOR), 'qty': '1'}
        else:
            paint_labor_default = round(PAINT_LABOR_BY_TYPE.get(door_type, 209))
            articles['Трудозатраты: покраска конструкции'] = {
                'sum': paint_labor_default, 'unit': '', 'price': paint_labor_default, 'qty': '1'}
        if params.get('paint_type') == 'muar_9005':
            articles['Трудозатраты: доп. подготовка к цвету муар'] = {
                'sum': round(PAINT_MUAR_PREP), 'unit': '', 'price': round(PAINT_MUAR_PREP), 'qty': '1'}

    # --- Внутреннее открывание — сварка дороже на 105₽ (подтверждено пользователем
    # 2026-07-17), не зависит от типа двери/конструкции.
    if params.get('opening', 'outer') == 'inner':
        articles['Внутреннее открывание (сварка)'] = {'sum': 105, 'unit': '', 'price': 105, 'qty': '1'}

    # --- Доп. позиции (произвольные, ad-hoc — ограничители, стопоры и т.п.) ---
    extras = params.get('custom_extras', [])
    extras_cost = sum(e.get('price', 0) * e.get('qty', 1) for e in extras)
    if extras:
        articles['Доп. позиции'] = {
            'sum': round(extras_cost),
            'unit': '; '.join(f"{e['name']} ×{e.get('qty', 1)}" for e in extras),
            'category': 'extra',
        }

    # --- Итог ---
    total_cost = sum(a['sum'] for a in articles.values())
    overhead = params.get('overhead', DEFAULT_OVERHEAD)
    total_with_overhead = total_cost + overhead
    margin_percent = params.get('margin_percent', DEFAULT_MARGIN_PERCENT)
    margin = round(total_with_overhead * margin_percent)
    selling_price = total_with_overhead + margin

    return {
        'articles': articles,
        'steel_detail': steel,
        'total_cost': total_cost,
        'overhead': overhead,
        'total_with_overhead': total_with_overhead,
        'margin_percent': margin_percent,
        'margin': margin,
        'selling_price': selling_price,
    }


def export_to_excel(params, result):
    """Экспорт расчёта в Excel — таблица деталей в духе исходных файлов
    ("дверь 2х/3х контурная.xlsx": номенклатура/толщина/длина/ширина), но с
    реальными посчитанными (масштабированными под текущий размер) значениями,
    плюс фурнитура/материалы и итоги. Возвращает BytesIO, готовый для download_button."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter

    door_type = params.get('door_type', '2k')
    width_mm = params.get('width', BASE_WIDTH_MM)
    height_mm = params.get('height', BASE_HEIGHT_MM)
    batch_qty = max(params.get('batch_qty', 1), 1)

    wb = Workbook()
    ws = wb.active
    ws.title = "Спецификация"

    header_font = Font(bold=True, size=13)
    sub_font = Font(bold=True, size=10)
    table_header_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    thin = Side(style='thin', color='999999')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal='center', wrap_text=True)

    ws['A1'] = f"Дверь входная {DOOR_TYPES.get(door_type, door_type)}"
    ws['A1'].font = header_font

    ws['A3'] = "Размер двери:"
    ws['A3'].font = sub_font
    ws['B3'], ws['C3'] = "высота, мм", height_mm
    ws['D3'], ws['E3'] = "ширина, мм", width_mm
    ws['F3'], ws['G3'] = "партия, шт", batch_qty

    row = 5
    headers = ["№", "Номенклатура", "Толщина, мм", "Длина, мм", "Ширина, мм",
               "Кол-во, шт", "Площадь, м²", "Вес, кг", "Стоимость металла, ₽"]
    for col, h in enumerate(headers, start=1):
        c = ws.cell(row=row, column=col, value=h)
        c.font, c.fill, c.border, c.alignment = sub_font, table_header_fill, border, center

    thickness_leaf = params.get('thickness_leaf', 1.2)
    thickness_box = params.get('thickness_box', 1.2)
    thickness_fallback_by_group = {'leaf': thickness_leaf, 'box': thickness_box,
                                    'other': max(thickness_leaf, thickness_box)}

    steel = result['steel_detail']
    # Толщина группы "other" — берём РЕАЛЬНУЮ средневзвешенную (steel['other']['thickness'],
    # уже посчитана в calculate_steel_cost по факту разных реальных листов группы —
    # напр. у 3к смешивает несколько толщин, средняя 1.35мм, а не max(leaf,box)=1.5мм).
    # Фоллбэк на предположение — только если реальная толщина 0 (у thermo/termolux
    # группа "other" бесплатная, режется из остатков — там нет "своего" реального
    # листа, себестоимость=0, но деталь физически всё равно из металла, поэтому вес
    # не должен обнуляться). Для "leaf"/"box" группа-среднее НЕ годится — у полотна
    # наружный и внутренний лист могут быть РАЗНОЙ толщины (thickness_leaf vs
    # thickness_leaf_inner), общее среднее по группе искажало бы толщину каждой
    # ОТДЕЛЬНОЙ строки (подтверждено пользователем 2026-07-31: наружный лист 0.8мм
    # показывал 1.14мм — среднее с более толстым внутренним листом). Для этих групп
    # берём точную толщину КОНКРЕТНОЙ детали (см. _part_thickness_mm).
    other_thickness = (steel['other']['thickness'] if steel['other']['thickness'] > 0
                        else thickness_fallback_by_group['other'])
    active_parts = get_active_parts(params)

    # ориентировочная цена за м² по группе — чтобы разбить общую (нестинговую)
    # себестоимость группы по деталям пропорционально их площади. ВАЖНО: делить
    # нужно на СУММУ ПЛОЩАДЕЙ САМИХ ОТОБРАЖАЕМЫХ ДЕТАЛЕЙ этой группы, а НЕ на
    # steel[g]['area_per_door_m2'] (это площадь РЕАЛЬНОГО раскроя листа —
    # нестинговая, обычно в разы МЕНЬШЕ суммы сырых bounding-box площадей всех
    # деталей группы, т.к. несколько деталей вырезаются с одного листа с общими
    # резами/отходом). Деление на неё давало оценку по каждой детали, в разы
    # завышенную относительно реальной суммы группы (подтверждено пользователем
    # 2026-07-31: первая таблица показывала суммы в 2-4 раза больше второй).
    # При делении на сумму площадей САМИХ деталей — оценка по-прежнему
    # ориентировочная (реальный раскрой неравномерен), но сумма по группе
    # гарантированно совпадает с её настоящей себестоимостью.
    group_area_sum = {'leaf': 0.0, 'box': 0.0, 'other': 0.0}
    for part in active_parts:
        if part['key'] in NO_AREA_DISPLAY_KEYS:
            continue
        length_mm, width_part_mm = _scaled_dims_mm(part, width_mm, height_mm)
        qty = part.get('qty', 1)
        group_area_sum[part['group']] += (length_mm / 1000) * (width_part_mm / 1000) * qty

    cost_per_m2_by_group = {
        g: (steel[g]['cost_per_door'] / group_area_sum[g]) if group_area_sum[g] > 0 else 0
        for g in ('leaf', 'box', 'other')
    }

    row += 1
    for idx, part in enumerate(active_parts, start=1):
        length_mm, width_part_mm = _scaled_dims_mm(part, width_mm, height_mm)
        qty = part.get('qty', 1)
        part_thickness = other_thickness if part['group'] == 'other' else _part_thickness_mm(part, params)
        if part['key'] in NO_AREA_DISPLAY_KEYS:
            # Размеры этой детали в STEEL_PARTS не соответствуют реальному раскрою
            # (расход считается по группе целиком через REAL_SHEET_TYPES_BY_DOOR_TYPE,
            # не по этой конкретной детали) — площадь/стоимость по сырым L×Ш давали
            # абсурдно большое число (подтверждено пользователем 2026-07-28: лист
            # "Заглушка на стоевую (закрытая коробка)" показывал ~3.7м²/23000₽,
            # хотя реальный расход этой группы в разы меньше). Не выдумываем размер —
            # показываем прочерк, реальная стоимость уже учтена в итоге по группе ниже.
            area_m2, weight_kg, cost = "—", "—", "—"
        else:
            area_m2 = round((length_mm / 1000) * (width_part_mm / 1000) * qty, 3)
            weight_kg = round(area_m2 * part_thickness * STEEL_DENSITY, 2)
            cost = round(area_m2 * cost_per_m2_by_group.get(part['group'], 0))
        vals = [idx, part['name'], part_thickness,
                round(length_mm), round(width_part_mm), qty, area_m2, weight_kg, cost]
        for col, v in enumerate(vals, start=1):
            c = ws.cell(row=row, column=col, value=v)
            c.border = border
            if col != 2:
                c.alignment = Alignment(horizontal='center')
        row += 1

    group_labels = {'leaf': 'Полотно', 'box': 'Короб', 'other': 'Остальные'}

    row += 1
    breakdown_headers = ["Группа", "Толщина, мм", "Площадь/дверь, м²",
                         "Листов на партию", "Себестоимость/дверь, ₽"]
    for col, h in enumerate(breakdown_headers, start=1):
        c = ws.cell(row=row, column=col, value=h)
        c.font, c.fill, c.border, c.alignment = sub_font, table_header_fill, border, center
    # Тут толщина ПО ГРУППЕ (не по детали) — уместно, таблица про группы целиком
    # (реальная средневзвешенная, см. коммент выше про other_thickness).
    thickness_by_group_display = {
        g: (steel[g]['thickness'] if steel[g]['thickness'] > 0 else thickness_fallback_by_group[g])
        for g in ('leaf', 'box', 'other')
    }
    row += 1
    for g in ('leaf', 'box', 'other'):
        vals = [group_labels[g], thickness_by_group_display[g],
                steel[g]['area_per_door_m2'], steel[g]['sheets_needed'], steel[g]['cost_per_door']]
        for col, v in enumerate(vals, start=1):
            c = ws.cell(row=row, column=col, value=v)
            c.border = border
            if col != 1:
                c.alignment = Alignment(horizontal='center')
        row += 1

    ws.cell(row=row, column=1, value="Итого металл:").font = sub_font
    ws.cell(row=row, column=5, value=steel['total']).font = sub_font
    row += 2

    ws.cell(row=row, column=1, value="Статья").font = sub_font
    ws.cell(row=row, column=1).fill = table_header_fill
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
    ws.merge_cells(start_row=row, start_column=5, end_row=row, end_column=6)
    for col in (5, 7, 8, 9):
        ws.cell(row=row, column=col).fill = table_header_fill
    ws.cell(row=row, column=5, value="Примечание").font = sub_font
    ws.cell(row=row, column=7, value="Цена, ₽").font = sub_font
    ws.cell(row=row, column=8, value="Кол-во").font = sub_font
    ws.cell(row=row, column=9, value="Сумма, ₽").font = sub_font
    row += 1

    for name, data in result['articles'].items():
        ws.cell(row=row, column=1, value=name)
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=4)
        ws.cell(row=row, column=5, value=data['unit'])
        ws.merge_cells(start_row=row, start_column=5, end_row=row, end_column=6)
        price_cell = ws.cell(row=row, column=7, value=data.get('price'))
        price_cell.alignment = Alignment(horizontal='center')
        qty_cell = ws.cell(row=row, column=8, value=data.get('qty', ''))
        qty_cell.alignment = Alignment(horizontal='center')
        ws.cell(row=row, column=9, value=data['sum'])
        row += 1

    row += 1
    ws.cell(row=row, column=1, value="Итого себестоимость:").font = header_font
    ws.cell(row=row, column=9, value=result['total_cost']).font = header_font
    row += 1
    ws.cell(row=row, column=1, value="Накладные:")
    ws.cell(row=row, column=9, value=result['overhead'])
    row += 1
    ws.cell(row=row, column=1, value="Итого с накладными:").font = sub_font
    ws.cell(row=row, column=9, value=result['total_with_overhead']).font = sub_font
    row += 1
    ws.cell(row=row, column=1, value=f"Маржа ({result['margin_percent'] * 100:.0f}%):")
    ws.cell(row=row, column=9, value=result['margin'])
    row += 1
    ws.cell(row=row, column=1, value="Цена продажи:").font = header_font
    ws.cell(row=row, column=9, value=result['selling_price']).font = header_font

    # колонка A двойного назначения (индекс детали / подпись "Размер двери"/
    # названия групп раскроя) — должна быть достаточно широкой для самой
    # длинной подписи, иначе Excel обрежет текст (соседняя ячейка не пустая,
    # overflow не работает); колонка G/H (Примечание) — для длинных заметок
    # по фурнитуре, тоже не помещалась при ширине 10
    for i, w in enumerate([16, 45, 12, 10, 10, 10, 30, 30, 16], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    import io
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


# ============================================================================
# РЕЕСТР РЕДАКТИРУЕМЫХ ЦЕН (для админки, app.py) — каждый элемент описывает
# ОДНУ числовую цену. Оверрайды из БД (database.get_metal_price_overrides())
# применяются через apply_price_overrides(), которая МУТИРУЕТ существующие
# словари/переменные ПО МЕСТУ — все функции этого модуля читают эти же объекты
# по глобальному имени при каждом вызове, поэтому одна мутация видна везде без
# необходимости переписывать сотни мест использования. Добавлено 2026-07-21.
# ============================================================================

def _registry_scalar(name, label, group, unit='₽'):
    return [{'key': name, 'label': label, 'group': group, 'unit': unit,
             'kind': 'scalar', 'container': name}]


def _registry_opt_dict(container_name, group, unit='₽', skip_keys=()):
    items = []
    for k, v in globals()[container_name].items():
        if k in skip_keys:
            continue
        label, price = v
        if price is None:
            continue
        items.append({'key': f'{container_name}.{k}', 'label': label, 'group': group,
                       'unit': unit, 'kind': 'opt_dict', 'container': container_name, 'subkey': k})
    return items


def _registry_flat_dict(container_name, group, label_prefix='', unit='₽', label_map=None):
    items = []
    for k, price in globals()[container_name].items():
        lbl = f"{label_prefix}{(label_map or {}).get(k, k)}"
        items.append({'key': f'{container_name}.{k}', 'label': lbl, 'group': group,
                       'unit': unit, 'kind': 'flat_dict', 'container': container_name, 'subkey': k})
    return items


def _registry_labor_tuple(container_name, group, unit='₽'):
    label, _price = globals()[container_name]
    return [{'key': container_name, 'label': label, 'group': group, 'unit': unit,
             'kind': 'labor_tuple', 'container': container_name}]


def _registry_keyed_tuple_dict(container_name, group, unit='₽'):
    """Для словарей вида {(любой ключ, напр. кортеж): (label, price)} — напр.
    WELDING_BY_CONSTRUCTION_CONTOUR, где ключ — (construction_type, contour_count)."""
    items = []
    for k, (label, _price) in globals()[container_name].items():
        key_str = '_'.join(str(part) for part in k) if isinstance(k, tuple) else str(k)
        items.append({'key': f'{container_name}.{key_str}', 'label': label, 'group': group,
                       'unit': unit, 'kind': 'keyed_tuple_dict', 'container': container_name, 'subkey': k})
    return items


def _registry_film_list(group='Плёнка ПВХ'):
    items = []
    for name, _price, width in PVC_FILM_PRICE_LIST:
        items.append({'key': f'PVC_FILM_PRICE_LIST.{name}', 'label': f'{name} (рулон {width}мм)',
                       'group': group, 'unit': '₽/пог.м', 'kind': 'film_list',
                       'container': 'PVC_FILM_PRICE_LIST', 'subkey': name})
    return items


def get_price_registry():
    """Полный список редактируемых цен, сгруппированных по 'group' — источник
    правды и для админки, и для apply_price_overrides()/снимка дефолтов."""
    items = []
    items += _registry_scalar('STEEL_PRICE_PER_KG', 'Сталь', 'Металл', '₽/кг')
    # МДФ средней плотности («стандарт») ОСТАЁТСЯ в реестре (нужно для
    # apply_price_overrides()/PRICE_DEFAULTS — они умеют мутировать только то,
    # что здесь зарегистрировано), но в НОВОЙ единой вкладке «Материалы»
    # (app.py) эти 6 позиций скрываются из "родного" списка входных и
    # рендерятся ОДИН РАЗ в общем блоке «МДФ (общее)» — см.
    # app.SHARED_MDF_THICKNESSES/apply_shared_material_overrides(), решение
    # пользователя 2026-08-03. Руками через обычный per-key save/reset их
    # больше трогать не нужно (значение придёт из shared_material_overrides).
    items += _registry_flat_dict('MDF_STANDARD', 'МДФ (средней плотности, общее с межкомнаткой)',
                                  unit='₽/лист')
    items += _registry_flat_dict('MDF_HIGH_DENSITY', 'МДФ повышенной плотности (только входные)', unit='₽/лист')
    items += _registry_scalar('MDF_LAMINATED_WHITE_22', 'МДФ ламинированный белый 22мм (только входные)',
                               'МДФ повышенной плотности (только входные)', '₽/лист')
    items += _registry_film_list()
    items += _registry_opt_dict('HINGES', 'Петли')
    items += _registry_opt_dict('PAINT', 'Покраска', skip_keys=('custom_ral',))
    items += _registry_flat_dict('FOAM_DENSITY', 'Наполнение', label_prefix='Пенопласт ', unit='₽/м³',
                                  label_map={k: f'{k}кг/м³' for k in FOAM_DENSITY})
    items += _registry_flat_dict('IZOVOL_DENSITY', 'Наполнение', label_prefix='Изовол ', unit='₽/м³',
                                  label_map={k: f'{k}кг/м³' for k in IZOVOL_DENSITY})
    items += _registry_scalar('MINVATA_PRICE', 'Минвата', 'Наполнение', '₽/м³')
    items += _registry_scalar('PENOPLEX_LOCK_PRICE', 'Пеноплекс (утепление замка)', 'Наполнение', '₽/м³')
    items += _registry_scalar('FOLGOIZOL_PRICE', 'Фольгоизол (терморазрыв)', 'Наполнение', '₽/м²')
    items += _registry_scalar('MACROMER_GLUE_PRICE', 'Клей макромер', 'Клей', '₽/кг')
    items += _registry_opt_dict('WEATHERSTRIP', 'Уплотнитель')
    items += _registry_scalar('CORK_GASKET_PRICE_PER_M', 'Пробковый уплотнитель', 'Уплотнитель', '₽/м')
    items += _registry_opt_dict('LOCKS_CYLINDER', 'Замки (цилиндровый механизм)')
    items += _registry_opt_dict('LOCKS_SUVALD', 'Замки (сувальдный механизм)')
    items += _registry_opt_dict('LOCK_HARDWARE_CYLINDER', 'Фурнитура замка (цилиндровый)')
    items += _registry_opt_dict('CYLINDER_TURNTABLE_OPTIONS', 'Фурнитура замка (цилиндровый)')
    items += _registry_opt_dict('CYLINDER_MECHANISM_OPTIONS', 'Фурнитура замка (цилиндровый)')
    items += _registry_scalar('ECCENTRIC_PRICE', 'Эксцентрик', 'Фурнитура замка (прочее)')
    items += _registry_opt_dict('HANDLE_OPTIONS', 'Фурнитура замка (ручка)')
    items += _registry_opt_dict('TURN_KNOB_OPTIONS', 'Фурнитура замка (поворотник)')
    items += _registry_opt_dict('ARMOR_PLATE_OPTIONS', 'Фурнитура замка (бронепластины/накладки)')
    items += _registry_opt_dict('ARMOR_ONLY_OPTIONS', 'Фурнитура замка (бронепластины/накладки)')
    items += _registry_opt_dict('DECOR_PLATE_OPTIONS', 'Фурнитура замка (бронепластины/накладки)')
    items += _registry_opt_dict('BOLT_OPTIONS', 'Фурнитура замка (задвижка)')
    items += _registry_scalar('SCREWS_LOCK', 'Саморезы (замок)', 'Крепёж', '₽/шт')
    items += _registry_scalar('SCREWS_PLATES', 'Саморезы (накладки)', 'Крепёж', '₽/шт')
    items += _registry_scalar('SCREWS_CORNERS', 'Саморезы (уголки)', 'Крепёж', '₽/шт')
    items += _registry_opt_dict('PACKAGING_BOX', 'Упаковка')
    items += _registry_opt_dict('PEEPHOLE', 'Упаковка')
    items += _registry_scalar('TAPE_PRICE_PER_M', 'Скотч', 'Упаковка', '₽/м')
    items += _registry_scalar('HARDWARE_BOX_PRICE', 'Коробка под фурнитуру', 'Упаковка')
    items += _registry_scalar('GLAZING_PRICE_PER_M2', 'Стеклопакет', 'Стеклопакет', '₽/м²')
    items += _registry_scalar('GLAZING_FACET_SURCHARGE', 'Фацет (доплата)', 'Стеклопакет')
    items += _registry_scalar('GLAZING_KOVKA_SURCHARGE', 'Внутренняя ковка (доплата)', 'Стеклопакет')
    # Найдено аудитом 2026-08-04: были определены (и использовались в расчёте
    # филёнок/ковки термолюкса — рёбра/рамки под стекло/ковка), но не входили
    # в реестр — оставались 0 без пути редактирования из админки. Добавлено.
    items += _registry_flat_dict('TUBE_PRICE_PER_M', 'Ковка (труба, термолюкс)', unit='₽/м',
                                  label_map={'40x20': 'Труба 40×20 (рёбра филёнок)',
                                             '25x25': 'Труба 25×25 (рамки под стекло)',
                                             '10x10': 'Труба 10×10 (ковка внутри)',
                                             '15x15': 'Труба 15×15 (ковка снаружи)'})
    items += _registry_scalar('KOVKA_OVERLAY_SHEET_PRICE_PER_M2', 'Лист 5мм под накладную ковку',
                               'Ковка (труба, термолюкс)', '₽/м²')
    items += _registry_scalar('LIQUID_NAILS_PRICE', 'Жидкие гвозди (наружн. МДФ-панель)', 'Клей', '₽/кг')
    items += _registry_scalar('LABOR_NALICHNIK_G_OBRAZNYY_MILLING',
                               'Фрезеровка наличника (Г-образный)', 'Трудозатраты (фрезеровка)', '₽/шт')
    items += _registry_scalar('OUTER_PANEL_GLUE_KG', 'Расход жидких гвоздей (наружн. панель)', 'Клей', 'кг')
    items += _registry_flat_dict('MACROMER_GLUE_PORTION_BY_FILL', 'Клей',
                                  label_prefix='Порция макромера — ', unit='кг/порция')
    items += _registry_opt_dict('LABOR_COMMON', 'Трудозатраты (общие)')
    items += _registry_flat_dict('LABOR_BEND_BOX_BY_TYPE', 'Трудозатраты (гибка короба)', label_map=DOOR_TYPES)
    items += _registry_flat_dict('LABOR_BEND_LEAF_BY_TYPE', 'Трудозатраты (гибка полотна)', label_map=DOOR_TYPES)
    items += _registry_flat_dict('PAINT_LABOR_BY_TYPE', 'Трудозатраты (покраска)', label_map=DOOR_TYPES)
    items += _registry_flat_dict('PACKAGING_LABOR_BY_TYPE', 'Трудозатраты (упаковка спец.)', label_map=DOOR_TYPES)
    items += _registry_keyed_tuple_dict('WELDING_BY_CONSTRUCTION_CONTOUR', 'Трудозатраты (сварка/сборка)')
    for tup_name in ('WELDING_MINVATA_WELDED', 'ASSEMBLY_BONDED', 'ASSEMBLY_WELDED', 'ASSEMBLY_2SIDE_MDF',
                      'WELDING_THERMO', 'ASSEMBLY_THERMO', 'WELDING_TERMOLUX_GLAZED',
                      'WELDING_TERMOLUX_BLIND', 'ASSEMBLY_TERMOLUX_GLAZED', 'ASSEMBLY_TERMOLUX_BLIND',
                      'WELDING_DOUBLE_LEAF', 'ASSEMBLY_DOUBLE_LEAF'):
        items += _registry_labor_tuple(tup_name, 'Трудозатраты (сварка/сборка)')
    items += _registry_scalar('PAINT_DOUBLE_LEAF', 'Покраска — двухстворчатая', 'Трудозатраты (покраска)')
    items += _registry_scalar('ESPAGNOLETTE_PRICE', 'Шпингалеты верх-низ (2-е полотно)', 'Фурнитура замка (прочее)')
    items += _registry_scalar('LABOR_2SIDE_MDF_HINGE_SHIFT', 'Смещение петель на обналичку (2-сторонний МДФ)',
                               'Трудозатраты (сварка/сборка)')
    items += _registry_scalar('LABOR_LOCK_POCKET', 'Карман под ригель', 'Трудозатраты (гибка короба)')
    items += _registry_scalar('LABOR_CLOSED_BOX_INSULATION', 'Утепление закрытой коробки',
                               'Трудозатраты (гибка короба)')
    items += _registry_scalar('LABOR_EXTRA_HINGE_WELD', 'Доп. петля сверх 2х (за шт.)', 'Трудозатраты (гибка короба)')
    items += _registry_scalar('LABOR_BOX_FOLD_TRIM', 'Обналичка с перегибом', 'Трудозатраты (гибка короба)')
    items += _registry_scalar('LABOR_BENT_PLUG', 'Заглушка гнутая', 'Трудозатраты (гибка короба)')
    items += _registry_scalar('LABOR_LEAF_BEND_MANUAL_TEXTURE', 'Ручная гибка (нестандарт/плоское/тиснение)',
                               'Трудозатраты (гибка полотна)')
    items += _registry_scalar('PAINT_WELDED_LABOR', 'Покраска — сварная', 'Трудозатраты (покраска)')
    items += _registry_scalar('PAINT_MUAR_PREP', 'Доп. подготовка к цвету муар', 'Трудозатраты (покраска)')
    items += _registry_scalar('CNC_MILLING_INNER', 'ЧПУ-фрезеровка (внутр. панель)', 'Трудозатраты (фрезеровка)')
    items += _registry_opt_dict('CNC_MILLING_OUTER_LEVELS', 'Трудозатраты (фрезеровка)', skip_keys=('none',))
    items += _registry_scalar('UV_PRINT_PATINA', 'УФ печать (патина/чернение)', 'Трудозатраты (фрезеровка)')
    items += _registry_scalar('LAMINATION_INNER_GLUE', 'Клей для ламинации (внутр. панель)',
                               'Трудозатраты (ламинация)')
    items += _registry_scalar('LAMINATION_INNER_LABOR', 'Ламинация (внутр. панель)', 'Трудозатраты (ламинация)')
    items += _registry_scalar('LAMINATION_OUTER_GLUE', 'Клей для ламинации (наружн. панель)',
                               'Трудозатраты (ламинация)')
    items += _registry_scalar('LAMINATION_OUTER_LABOR', 'Ламинация (наружн. панель)', 'Трудозатраты (ламинация)')
    items += _registry_scalar('LABOR_RIB_WELD', 'Сварка ребра жёсткости (за шт.)', 'Трудозатраты (гибка полотна)')
    items += _registry_scalar('LABOR_LEAF_EXTRA_STEEL_INSULATION', 'Утепление полотна (доп. стальной лист)',
                               'Трудозатраты (гибка полотна)')
    items += _registry_scalar('LABOR_FOAM_MILLING_STAMP_ONE_SIDE', 'Фрезеровка пенопласта под штамп (1 сторона)',
                               'Трудозатраты (фрезеровка)')
    items += _registry_scalar('LABOR_FOAM_MILLING_STAMP_BOTH_SIDES', 'Фрезеровка пенопласта под штамп (2 стороны)',
                               'Трудозатраты (фрезеровка)')
    items += _registry_scalar('PAINT_LABOR_THERMO_4CONTOUR', 'Покраска — терморазрыв 4-контурный',
                               'Трудозатраты (покраска)')
    return items


def _get_registry_current_value(item):
    kind, container_name = item['kind'], item['container']
    container = globals()[container_name]
    if kind == 'scalar':
        return container
    if kind == 'opt_dict':
        return container[item['subkey']][1]
    if kind == 'flat_dict':
        return container[item['subkey']]
    if kind == 'labor_tuple':
        return container[1]
    if kind == 'film_list':
        return next(p for n, p, _w in container if n == item['subkey'])
    if kind == 'keyed_tuple_dict':
        return container[item['subkey']][1]
    raise ValueError(f"unknown registry kind: {kind}")


def apply_price_overrides(overrides):
    """Мутирует контейнеры цен по месту значениями из overrides ({key: value}),
    полученными из database.get_metal_price_overrides(). Вызывается перед
    каждым расчётом/рендером страницы калькулятора (см. app.py) — идемпотентна,
    можно звать многократно за один запуск скрипта."""
    if not overrides:
        return
    for item in get_price_registry():
        key = item['key']
        if key not in overrides:
            continue
        new_value = overrides[key]
        kind, container_name = item['kind'], item['container']
        if kind == 'scalar':
            globals()[container_name] = new_value
            # MDF_DENSITY_OPTIONS keeps a nested copy of this scalar for the
            # thickness selector and cost formula; keep that view in sync too.
            if container_name == 'MDF_LAMINATED_WHITE_22':
                MDF_DENSITY_OPTIONS['laminated_white'][1][22] = new_value
        elif kind == 'opt_dict':
            container = globals()[container_name]
            label, _old = container[item['subkey']]
            container[item['subkey']] = (label, new_value)
        elif kind == 'flat_dict':
            globals()[container_name][item['subkey']] = new_value
        elif kind == 'labor_tuple':
            label, _old = globals()[container_name]
            globals()[container_name] = (label, new_value)
        elif kind == 'film_list':
            lst = globals()[container_name]
            for i, (name, _price, width) in enumerate(lst):
                if name == item['subkey']:
                    lst[i] = (name, new_value, width)
                    break
        elif kind == 'keyed_tuple_dict':
            container = globals()[container_name]
            label, _old = container[item['subkey']]
            container[item['subkey']] = (label, new_value)


# Виды реестра, у которых название — часть самой структуры (tuple label+price)
# И ключ реестра СТАБИЛЕН независимо от текущего названия (opt_dict/
# keyed_tuple_dict/labor_tuple индексируются по отдельному dict-ключу или
# по имени контейнера — не по самому названию). 'film_list' НАРОЧНО исключён:
# его subkey — это САМО название (PVC_FILM_PRICE_LIST — плоский список без
# отдельного id), переименование сломало бы стабильность ключа при
# следующей пересборке реестра (override перестал бы находиться). У
# 'scalar'/'flat_dict' название — просто подпись в админке (позиция не
# выбирается из списка по имени), переименовывать там нечего для расчёта.
RENAMABLE_KINDS = {'opt_dict', 'labor_tuple', 'keyed_tuple_dict'}


def _get_registry_current_label(item):
    kind, container_name = item['kind'], item['container']
    container = globals()[container_name]
    if kind == 'labor_tuple':
        return container[0]
    return container[item['subkey']][0]  # opt_dict/keyed_tuple_dict


def apply_label_overrides(overrides):
    """Мутирует НАЗВАНИЯ (не цену) позиций реестра по месту — те же контейнеры,
    что и apply_price_overrides(), только для kind из RENAMABLE_KINDS.
    overrides — {key: label}, из database.get_label_overrides(system)."""
    if not overrides:
        return
    for item in get_price_registry():
        key = item['key']
        if key not in overrides or item['kind'] not in RENAMABLE_KINDS:
            continue
        new_label = overrides[key]
        kind, container_name = item['kind'], item['container']
        if kind == 'opt_dict' or kind == 'keyed_tuple_dict':
            container = globals()[container_name]
            _old, price = container[item['subkey']]
            container[item['subkey']] = (new_label, price)
        elif kind == 'labor_tuple':
            _old, price = globals()[container_name]
            globals()[container_name] = (new_label, price)


# Снимок цен ПО УМОЛЧАНИЮ (из кода, до применения каких-либо оверрайдов) — нужен
# для отображения "по умолчанию"/кнопки "Сбросить" в админке. Вычисляется РОВНО
# ОДИН РАЗ при первом импорте модуля, до вызова apply_price_overrides.
PRICE_DEFAULTS = {item['key']: _get_registry_current_value(item) for item in get_price_registry()}
# Аналогичный снимок названий ПО УМОЛЧАНИЮ — только для переименовываемых видов.
LABEL_DEFAULTS = {item['key']: _get_registry_current_label(item) for item in get_price_registry()
                   if item['kind'] in RENAMABLE_KINDS}


# --- Постоянный каталог нестандартной фурнитуры (custom_metal_hardware в БД) ---
# Добавляет новые ключи 'custom_<id>' в соответствующий OPTIONS-словарь — дальше
# работает как обычная опция (существующий код селектора/расчёта не меняется).
CUSTOM_HW_CONTAINER_BY_CATEGORY = {
    'handle': 'HANDLE_OPTIONS', 'turn_knob': 'TURN_KNOB_OPTIONS',
    'armor_plate': 'ARMOR_PLATE_OPTIONS',  # старая совмещённая позиция, только для старых расчётов
    'armor_only': 'ARMOR_ONLY_OPTIONS', 'decor_plate': 'DECOR_PLATE_OPTIONS',  # новая per-side модель
    'bolt': 'BOLT_OPTIONS', 'lock_cylinder': 'LOCKS_CYLINDER', 'lock_suvald': 'LOCKS_SUVALD',
    'cylinder_mechanism': 'CYLINDER_MECHANISM_OPTIONS',
}


def sync_custom_hardware(custom_items):
    """custom_items — активная нестандартная фурнитура из БД (список dict с
    id/name/category/price/currency). Добавляет/обновляет ключи 'custom_<id>' в
    нужном OPTIONS-словаре и убирает те, которых больше нет (удалены/
    деактивированы). Цена конвертируется в ₽ по текущему курсу один раз при
    синхронизации (currency='RUB' — без изменений). Идемпотентна, вызывать при
    каждом рендере страницы калькулятора."""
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
            container[f"custom_{it['id']}"] = (it['name'], price_rub)


if __name__ == "__main__":
    for dt in ('2k', '3k', 'thermo'):
        test_params = {
            'door_type': dt, 'width': 960, 'height': 2050, 'batch_qty': 1,
            'thickness_leaf': 1.2, 'thickness_box': 1.2,
            'box_type': 'open' if dt == 'thermo' else 'closed',
            'lock_length': 'длинный', 'second_lock': False,
            'hinge_count': 3, 'hinge_type': 'italy', 'mount_ear_qty': 6,
            'paint_type': 'shagreen_std', 'fill_type': 'foam', 'fill_density': 10,
            'mdf_thickness': 6, 'weatherstrip': 'd_10',
            'contour_count': THERMO_DEFAULT_CONTOURS,
            'lock_mechanism': 'suvald', 'lock_brand': 'gardian',
            'packaging_box': '3l_plain', 'peephole': 'small',
        }
        result = calculate_cost(test_params)
        print(dt, "Себестоимость:", result['total_cost'], "Цена продажи:", result['selling_price'],
              "steel:", result['steel_detail']['total'])
