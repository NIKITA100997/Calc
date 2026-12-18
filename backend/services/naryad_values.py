"""
Единый источник значений для бумажного наряда, карточки заказа и «Ведомости материалов».

Карточка заказа и ведомость раньше считали значения сами: карточка — в TypeScript
прямо из сырых params (поэтому показывала «doorlock pp» и «2 петли»), ведомость —
по своим старым справочникам (поэтому в ней было «Замок doorlock_pp»).

Здесь всё считается теми же функциями, что и бумажный наряд:
naryad_generator.get_auto_params() + справочники калькулятора (calculator.py).
"""
import calculator as calc
import naryad_generator as ng

# Наличник: тип и ширины по сторонам (замковая / верхняя / петлевая / нижняя) —
# как в наряде, строка 7 шаблона «Наряд заказ новый.xlsx».
NALICHNIK_TYPE = 'ОБН (стандарт)'
NALICHNIK_WIDTHS = (60, 60, 60, 60)
NALICHNIK_SIDES = ('Замковая', 'Верхний', 'Петлевая', 'Нижний')


def build_naryad_values(params: dict) -> dict:
    """Значения для карточки заказа и ведомости — ровно те, что попадают в наряд."""
    params = dict(params or {})
    auto = ng.get_auto_params(params)
    panels = int(params.get('panels') or 1)

    # --- Фурнитура: справочные названия без цен в скобках ---
    hardware = {
        'lock': auto.get('lock') or '',
        'handle': auto.get('handle') or '',
        'cylinder': auto.get('cylinder') or '',
        'closer': auto.get('closer_type_text') or '',
    }

    # --- Петли (как в наряде: 1-створка по формуле, 2-створка — 3 + 3) ---
    extra = int(auto.get('extra_hinges') or 0)
    if panels == 1:
        one = int(auto.get('hinges_1p') or 0) + extra
        hinges = {
            'one_leaf': one,
            'two_leaf_main': 0,
            'two_leaf_add': 0,
            'extra': extra,
            'text': f'{one} шт' + (f' (+{extra} доп.)' if extra else ''),
        }
    else:
        main = int(auto.get('hinges_2p_main') or 0) + extra
        add = int(auto.get('hinges_2p_add') or 0)
        hinges = {
            'one_leaf': 0,
            'two_leaf_main': main,
            'two_leaf_add': add,
            'extra': extra,
            'text': (f'раб. створка {main} шт / доп. створка {add} шт'
                     + (f' (+{extra} доп.)' if extra else '')),
        }

    # --- Заклёпки: у маляра и у сборщика (строки 43 и 61 наряда) ---
    rivets = {
        'painter': int(auto.get('zaklepki_painter_qty') or 0),
        'assembler': int(auto.get('zaklepki_assembler_qty') or 0),
    }

    # --- Упаковка (строка 63 наряда) ---
    pack_bits = []
    if params.get('nonstand_packaging'):
        pack_bits.append('негабарит')
    if auto.get('stretch_film_on'):
        pack_bits.append('стретч-плёнка')
    packaging = ', '.join(pack_bits) if pack_bits else 'стандарт'

    # --- Наличник (строки 5-7 наряда) ---
    with_nalichnik = params.get('with_nalichnik', True) is not False
    nalichnik = {
        'type': NALICHNIK_TYPE if with_nalichnik else 'Без наличника',
        'zinc': bool(auto.get('nalichnik_zinc_on')),
        'sides': list(NALICHNIK_SIDES),
        'widths': list(NALICHNIK_WIDTHS) if with_nalichnik else [0, 0, 0, 0],
    }

    # --- Остекление: заказной размер с техзазором (строка 18 наряда) ---
    glass = {
        'has': bool(auto.get('has_glazing')),
        'type': auto.get('glass_name') or '',
        'formula': auto.get('glass_formula') or '',
        'order_width': int(auto.get('glass_w') or 0),
        'order_height': int(auto.get('glass_h') or 0),
        'visible_width': int(params.get('glass_width') or 0),
        'visible_height': int(params.get('glass_height') or 0),
    }

    # --- Анкерные отверстия (строка 13) и противосъёмы (строки 11 и 55) ---
    anchors_on = bool(auto.get('zaglushki_anker_on', True))
    antisjem_on = bool(auto.get('antisjem_on', True))
    antisjem_qty = int(auto.get('antisjem_qty') or (2 if panels == 1 else 4))
    antisjem = {
        'on': antisjem_on,
        'qty': antisjem_qty if antisjem_on else 0,
        'text': ((f'однопольная - {antisjem_qty} шт' if panels == 1
                  else f'двупольная - {antisjem_qty} шт') if antisjem_on else 'нет'),
    }

    # --- Минплата: высота (мм) и плотность (кг/м3) — строки 27/28 наряда ---
    density = int(auto.get('minplita_density') or 0)
    minplita = {
        'height': calc.MINPLITA_HEIGHT_MM if density else 0,
        'density': density,
        'type': params.get('minplita_type') or 'dpm',
    }

    # --- Уплотнители: термолента по «Базе изделия», D-профиль всегда ---
    seals = {
        'termo_lenta': auto.get('termo_tape') == 'ДА',
        'rubber_d': True,
    }

    # --- Металл короба и полотна (строка 21 наряда) ---
    metal = {
        'box': params.get('box_metal_thickness') or params.get('metal_thickness', 1.2),
        'leaf': params.get('leaf_metal_thickness') or params.get('metal_thickness', 1.2),
    }

    # Фрамуга: фурнитуры и петель нет (сторона открывания в карточке не показывается).
    is_framuga = ng._is_framuga(params)
    if is_framuga:
        hardware = {'lock': '', 'handle': '', 'cylinder': '', 'closer': ''}
        hinges = {'one_leaf': 0, 'two_leaf_main': 0, 'two_leaf_add': 0, 'extra': 0, 'text': ''}

    return {
        'is_framuga': is_framuga,
        'hardware': hardware,
        'hinges': hinges,
        'rivets': rivets,
        'packaging': packaging,
        'threshold': auto.get('threshold_text') or '',
        'nalichnik': nalichnik,
        'glass': glass,
        'anchors': {
            'on': anchors_on,
            'text': 'ДА' if anchors_on else 'НЕТ',
            'zaglushki_qty': int(params.get('zaglushki_anker_qty', 6) or 0) if anchors_on else 0,
        },
        'antisjem': antisjem,
        'minplita': minplita,
        'seals': seals,
        'metal': metal,
    }
