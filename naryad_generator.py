"""

Генератор наряда-заказа в Excel

Работает поверх реального шаблона "Шаблоны/Наряд заказ новый.xlsx": загружает

файл как есть (стили, картинки-схемы сохраняются) и точечно заполняет/подсвечивает

только переменные ячейки.

"""



import os

import io

import re

from copy import copy as _copy_style

from datetime import datetime

from openpyxl import load_workbook

from openpyxl.styles import PatternFill, Font, Alignment

from openpyxl.drawing.image import Image as XLImage

from openpyxl.drawing.spreadsheet_drawing import AbsoluteAnchor

from openpyxl.drawing.xdr import XDRPositiveSize2D, XDRPoint2D

from openpyxl.utils import column_index_from_string, get_column_letter

import calculator as calc



TEMPLATE_PATH = os.path.join("Шаблоны", "Наряд заказ новый.xlsx")

OUTPUT_DIR = "naryad_output"

SHEET_NAME = "Наряд заказ"



# Индекс картинки открывания в шаблоне (ws._images, порядок как в файле) под

# каждую комбинацию сторона+позиционирование — см. door_scheme.py и

# исследование шаблона: 0=Правая стандарт, 1=Правая во внутрь,

# 2=Левая во внутрь, 3=Левая стандарт. Оставляем только нужную, остальные 3 —

# удаляем перед сохранением, чтобы не было путаницы у сборщика.

_OPENING_IMAGE_INDEX = {

    ('right', 'outer'): 0,

    ('right', 'inner'): 1,

    ('left', 'inner'): 2,

    ('left', 'outer'): 3,

}



YELLOW_FILL = PatternFill(start_color='FFFF00', end_color='FFFF00', fill_type='solid')

NO_FILL = PatternFill(fill_type=None)



# Ячейки-"мусор" из черновика шаблона (случайный текст, оставшийся при тестировании

# объединения ячеек) — не являются реальными полями, поэтому очищаются.

JUNK_CELLS = ['C5', 'E5', 'B6', 'B9', 'B14', 'E16', 'E17']





# ============================================================================

# АВТО-ЗАПОЛНЕНИЕ ПРОИЗВОДСТВЕННЫХ ПАРАМЕТРОВ

# ============================================================================



def _is_framuga(params):
    """Фрамуга как отдельное изделие (door_type / pp_class == 'framuga').

    Не открывается: нет стороны открывания, позиционирования, фурнитуры и петель
    (решение пользователя). Вспомогательный признак — pp_variant 'framuga_*'.
    """
    if not params:
        return False
    if str(params.get('door_type') or '').lower() == 'framuga':
        return True
    if str(params.get('pp_class') or '').lower() == 'framuga':
        return True
    return str(params.get('pp_variant') or '').lower().startswith('framuga_')


def get_auto_params(params):

    """Автоматически определяет параметры на основе комплектации"""

    auto = {}

    door_type = params.get('door_type', 'ei60')



    # Базовая комплектация из мастера ПП (app.py: _PP_BASE_ITEMS). Пусто/нет ключа

    # = включено. На цену не влияет, но нужно в наряде (что ставить / чего НЕ ставить).

    bi = params.get('base_items') or {}

    # 2026-10-29 — «anker_otverstiya» (Анкерные отверстия) убран как отдельный

    # пункт — решение пользователя («анкерные отверстия = заглушки»): в

    # реальном наряде нет отдельной строки под него, объединён с

    # «Заглушки анкерные» (см. app.py _PP_BASE_ITEMS и ниже — та же галочка

    # теперь заполняет и верхнюю строку «Анк. отверстия»).

    _BASE_LABELS = {

        'uteplitel': 'Утеплитель', 'uteplenie_korobki': 'Утепление коробки',

        'montaj_ushi': 'Монтажные уши', 'zaklepki': 'Вытяжные заклёпки (полотно и короб)',

        'protivosjem': 'Противосъёмы', 'otvetnaya_planka': 'Ответная планка из нержавейки',

        'zaglushki_anker': 'Заглушки анкерные / анкерные отверстия',

        'kontur_polotno': 'Контур уплотнения — полотно',

        'kontur_korobka': 'Контур уплотнения — коробка',

        'termo_lenta': 'Терморасширяющая лента',

    }

    _base_keys = list(_BASE_LABELS)

    if door_type not in ('ei60', 'eis60'):

        _base_keys = [k for k in _base_keys if k != 'termo_lenta']



    # Редактируемые характеристики под пунктами «База изделия» (app.py:

    # _PP_BASE_ITEM_FIELDS) — решение пользователя 2026-10-24: показать

    # вписанное значение в скобках рядом с названием пункта, если он включён.

    _BASE_ITEM_FIELD_KEYS = {

        'montaj_ushi': ('montaj_ushi_size_mm', 'мм'),

        'zaglushki_anker': ('zaglushki_anker_qty', 'шт'),

        'protivosjem': ('protivosjem_diameter_mm', 'мм'),

        'kontur_polotno': ('kontur_polotno_profile', None),

        'kontur_korobka': ('kontur_korobka_profile', None),

    }



    def _base_label_with_value(k):

        label = _BASE_LABELS[k]

        field = _BASE_ITEM_FIELD_KEYS.get(k)

        if not field:

            return label

        fkey, unit = field

        val = params.get(fkey)

        if val in (None, ''):

            return label

        return f"{label} ({val}{unit or ''})"



    # 2026-10-29 — решение пользователя (прислал скриншоты реального наряда):

    # «эта информация идёт в тело наряда, часть её ты ещё в примечание

    # пишешь» — то, что уже отображается СВОЕЙ строкой ДА/НЕТ в теле наряда

    # (и ДЕЙСТВИТЕЛЬНО учитывает галочку «База изделия», не статика) не нужно

    # повторно перечислять в «Базовая комплектация»/«НЕ входит» в Примечании —

    # дублирование путает (то же самое говорится дважды разными словами).

    # 2026-10-29, продолжение: после сверки точных номеров строк реального

    # наряда (прислал пользователь) дотянули гейтинг по галочке «База

    # изделия» ещё для 5 пунктов (уши/заглушки-отверстия/контур полотно/

    # контур короба/заклёпки — раньше писались в тело БЕЗ учёта галочки или

    # не писались вовсе, теперь учитывают, см. generate_naryad_excel) — они

    # тоже уходят из этого списка. Остаётся только «утеплитель» (нет своей

    # ДА/НЕТ строки в наряде вообще — только числа высоты/плотности

    # минплиты, которые не зависят от этой галочки).

    _BASE_KEYS_WITH_OWN_GATED_ROW = {
        'protivosjem', 'otvetnaya_planka', 'uteplenie_korobki', 'termo_lenta',
        'montaj_ushi', 'zaglushki_anker', 'kontur_polotno', 'kontur_korobka', 'zaklepki',
        'usilenie_dovodchik',
    }
    _base_keys_for_notes = [k for k in _base_keys if k not in _BASE_KEYS_WITH_OWN_GATED_ROW]
    auto['base_included'] = [_base_label_with_value(k) for k in _base_keys_for_notes if bi.get(k, True)]
    auto['base_excluded'] = [_BASE_LABELS[k] for k in _base_keys_for_notes if not bi.get(k, True)]

    # 2026-10-25: раньше antisjem/antisjem_qty считались, но НИГДЕ не писались
    # в файл (мёртвый код) — строка «Противосъёмы» в наряде показывала
    # статичное «ДА» независимо от галочки в «База изделия». Теперь реально
    # используется (см. generate_naryad_excel) и явно учитывает галочку.
    auto['antisjem_on'] = bi.get('protivosjem', True)
    auto['antisjem'] = 'ДА' if auto['antisjem_on'] else 'НЕТ'
    auto['antisjem_qty'] = (2 if params.get('panels', 1) == 1 else 4) if auto['antisjem_on'] else 0

    has_closer = params.get('closer', 'none') not in ('none', '', None)
    extra_sols = set(params.get('extra_solutions') or [])
    has_prep_closer = has_closer or ('prep_closer' in extra_sols) or ('prep_recessed_closer' in extra_sols) or bool(params.get('prep_closer'))

    # Подготовка под доводчик (в коробе / сварщику) — только при выборе доводчика или опции подготовки
    auto['prep_closer_box_on'] = has_prep_closer
    auto['prep_closer_box'] = 'ДА' if has_prep_closer else 'НЕТ'

    # Усиление под доводчик — базовая комплектация полотна, идёт всегда в наряде
    auto['prep_closer_weld_on'] = bi.get('usilenie_dovodchik', True)
    auto['prep_closer_weld'] = 'ДА' if auto['prep_closer_weld_on'] else 'НЕТ'

    # Тип доводчика — решение пользователя 2026-10-25: наряд должен показывать

    # НЕ просто «ДА», а какой конкретно (навесной/врезной/усиление) — это

    # разные операции для сборщика. 2026-10-28: если вписана модель вручную

    # (closer_custom_name, «при выборе доводчика создавать поле для названия

    # и цены — название пойдёт в наряд») — показываем её вместо общей подписи.

    if has_closer:
        _custom = (params.get('closer_custom_name') or '').strip()
        if _custom:
            auto['closer_type_text'] = _custom
        else:
            auto['closer_type_text'] = _calc_label(calc.CLOSER_LABELS, params.get('closer', 'none'),

                                              own_default='Свой доводчик')
    else:
        auto['closer_type_text'] = ''



    # Галочки «База изделия», которые раньше проверялись по door_type/наличию

    # минплиты вместо своего реального флага — 2026-10-25.

    auto['otvetnaya_planka_on'] = bi.get('otvetnaya_planka', True)

    auto['uteplenie_korobki_on'] = bi.get('uteplenie_korobki', True)

    # 2026-10-29 — «Заглушки анкерные» и «Анкерные отверстия» объединены в

    # один пункт (решение пользователя) — одна галочка гейтит и нижнюю

    # строку «Заглушки анкерные» (C57), и верхнюю «Анк. отверстия» (G13/I13).

    auto['zaglushki_anker_on'] = bi.get('zaglushki_anker', True)

    auto['montaj_ushi_on'] = bi.get('montaj_ushi', True)

    auto['kontur_polotno_on'] = bi.get('kontur_polotno', True)

    auto['kontur_korobka_on'] = bi.get('kontur_korobka', True)

    auto['zaklepki_on'] = bi.get('zaklepki', True)



    # Доп. петли (params['extra_hinges'], +150₽/шт в себестоимости) — раньше

    # НЕ попадали в наряд вообще, сварщик видел только автоматический расчёт

    # по формуле (calc.get_hinges_1p_count) без ручной добавки.

    auto['extra_hinges'] = params.get('extra_hinges', 0)



    _anchor_labels = {'center': 'по центру', 'top': 'вверху', 'bottom': 'внизу',

                       'lock_side': 'притворная', 'hinge_side': 'петлевая'}



    glazing_type = params.get('glazing_type', 'none')

    auto['has_glazing'] = glazing_type != 'none'

    # Название позиции остекления и формула стеклопакета — из справочников

    # калькулятора (calc.GLAZING_LABELS / calc.GLAZING_FORMULAS): прямая

    # зависимость, новая позиция в калькуляторе попадает в наряд без правок

    # генератора. Раньше формулы дублировались (9 из 14 позиций, остальные —

    # «ф-ла: уточнить»), теперь список единый.



    def _glass_formula(g_type):

        return calc.GLAZING_FORMULAS.get(g_type, 'уточнить')



    def _glass_name(g_type):

        return _clean_label(calc.GLAZING_LABELS.get(g_type, g_type))



    if auto['has_glazing']:



        auto['glass_formula'] = _glass_formula(glazing_type)



        auto['glass_name'] = _glass_name(glazing_type)



        auto['glazing_qty'] = int(params.get('glazing_qty', 1) or 1)

        _visible_w = params.get('glass_width', 0)
        _visible_h = params.get('glass_height', 0)
        _glass_size = (calc.calculate_glass_order_size(_visible_w, _visible_h)
                       if _visible_w and _visible_h else None)
        auto['glass_w'] = _glass_size['order_w'] if _glass_size else _visible_w
        auto['glass_h'] = _glass_size['order_h'] if _glass_size else _visible_h

        auto['frame_type'] = 'объемная' if 'round' in params.get('frame', '') or 'volume' in params.get('frame', '') else 'плоская'

        auto['frame_zinc'] = 'оцинк' if 'zinc' in params.get('frame', '') else 'без цинка'



        # Название рамки — из calc.FRAME_LABELS (оцинковка уже в самой подписи;

        # раньше frame_zinc считался, но в наряд не попадал).

        _frame_code = params.get('frame', 'none')

        auto['frame_label'] = _clean_label(calc.FRAME_LABELS.get(_frame_code, _frame_code))



        # Дополнительная рамка рабочей створки — раньше не попадала в наряд вовсе.

        _ef1 = params.get('extra_frame', 'none') if params.get('has_extra_frame') else 'none'

        auto['extra_frame_on'] = _ef1 != 'none'

        auto['extra_frame_label'] = _clean_label(calc.FRAME_LABELS.get(_ef1, _ef1)) if auto['extra_frame_on'] else ''

        _g1_mode = params.get('glass_position_mode')
        _g1_bot = params.get('glass_pos_bottom_mm')
        auto['glass_anchor_text'] = (
            f"От пола {int(_g1_bot)} мм" if _g1_mode == 'custom' and _g1_bot is not None
            else 'Стандарт — по решению конструктора' if _g1_mode == 'standard'
            else ''
        )



    # Остекление доп. створки (2-польная остеклённая) — 2026-10-25: раньше

    # вообще не попадало в наряд (ни формула, ни размер, ни тип рамки доп.

    # створки), хотя в шаблоне под это есть отдельные строки (F17/F19/F20).

    glazing2_type = params.get('glazing2_type', 'none')

    auto['has_glazing2'] = glazing2_type != 'none'

    if auto['has_glazing2']:

        auto['glass2_formula'] = _glass_formula(glazing2_type)



        auto['glass2_name'] = _glass_name(glazing2_type)



        auto['glazing2_qty'] = int(params.get('glazing2_qty', 1) or 1)

        _visible_w2 = params.get('glass2_width', 0)
        _visible_h2 = params.get('glass2_height', 0)
        _glass_size2 = (calc.calculate_glass_order_size(_visible_w2, _visible_h2)
                        if _visible_w2 and _visible_h2 else None)
        auto['glass2_w'] = _glass_size2['order_w'] if _glass_size2 else _visible_w2
        auto['glass2_h'] = _glass_size2['order_h'] if _glass_size2 else _visible_h2

        frame2 = params.get('frame2', 'none')

        auto['frame2_type'] = 'объемная' if ('round' in frame2 or 'volume' in frame2) else 'плоская'



        auto['frame2_label'] = _clean_label(calc.FRAME_LABELS.get(frame2, frame2))



        _ef2 = params.get('extra_frame2', 'none') if params.get('has_extra_frame2') else 'none'

        auto['extra_frame2_on'] = _ef2 != 'none'

        auto['extra_frame2_label'] = _clean_label(calc.FRAME_LABELS.get(_ef2, _ef2)) if auto['extra_frame2_on'] else ''



        # Позиционирование рамки доп. створки — раньше в наряд не переносилось.

        _pos2 = params.get('frame2_position', 'petlevaya')

        auto['frame2_position_text'] = {'petlevaya': 'петлевая', 'pritvornaya': 'притворная'}.get(_pos2, _pos2)

        _g2_mode = params.get('glass2_position_mode')
        _g2_bot = params.get('glass2_pos_bottom_mm')
        if params.get('_g2_same'):
            _g2_mode = _g2_mode or params.get('glass_position_mode')
            _g2_bot = _g2_bot if _g2_bot is not None else params.get('glass_pos_bottom_mm')
        auto['glass2_anchor_text'] = (
            f"От пола {int(_g2_bot)} мм" if _g2_mode == 'custom' and _g2_bot is not None
            else 'Стандарт — по решению конструктора' if _g2_mode == 'standard'
            else ''
        )



    # Доводчик на вторую створку (closer_on_both/closer2) — раньше в наряд не

    # попадал вовсе, хотя цена считалась (calculator.py).

    auto['closer2_on'] = bool(params.get('panels', 1) == 2 and params.get('closer_on_both')

                              and params.get('closer2') not in ('none', '', None))

    if auto['closer2_on']:

        _custom2 = (params.get('closer2_custom_name') or '').strip()

        auto['closer2_type_text'] = _custom2 or _calc_label(calc.CLOSER_LABELS, params.get('closer2'),

                                                           own_default='Свой доводчик')

    else:

        auto['closer2_type_text'] = ''



    # Оцинковка наличника — раньше в наряд не переносилась.

    auto['nalichnik_zinc_on'] = bool(params.get('nalichnik_zinc'))



    # Заклёпки: калькулятор хранит zaklepki_painter_qty / zaklepki_assembler_qty,

    # наряд раньше читал несуществующие zaklepki_malyar_qty / zaklepki_sborka_qty —

    # в наряде всегда было 8 и 2 шт. Старые имена оставлены алиасами, чтобы не

    # ломать уже настроенные привязки шаблона и сохранённые правки редактора.

    auto['zaklepki_painter_qty'] = _param_with_legacy(params, 'zaklepki_painter_qty', 'zaklepki_malyar_qty', 8)

    auto['zaklepki_assembler_qty'] = _param_with_legacy(params, 'zaklepki_assembler_qty', 'zaklepki_sborka_qty', 2)

    auto['zaklepki_malyar_qty'] = auto['zaklepki_painter_qty']

    auto['zaklepki_sborka_qty'] = auto['zaklepki_assembler_qty']



    auto['side'] = 'ВНУТРЕННЕЕ' if params.get('opening', 'outer') == 'inner' else 'НАРУЖНОЕ'

    auto['positioning'] = 'ПРАВАЯ' if params.get('opening_side', 'right') == 'right' else 'ЛЕВАЯ'



    # tech_single — однолистовая, утеплителя нет вообще; tech_insulated — всегда
    # ДТМ без выбора (см. ту же логику в calculator.py calculate_cost). Плотность
    # везде 125 кг/м³ — берём из констант калькулятора, не из своей таблицы.

    if door_type == 'tech_single':

        minplita_type = 'none'

    elif door_type == 'tech_insulated':

        minplita_type = 'dtm'

    else:

        minplita_type = params.get('minplita_type', 'dpm')

    auto['minplita_density'] = {'dpm': calc.MINPLITA_DPM, 'dtm': calc.MINPLITA_DTM}.get(minplita_type, 0)



    if params.get('panels', 1) == 1:

        auto['hinges_1p'] = calc.get_hinges_1p_count(params.get('width', 900), params.get('height', 2100))

        auto['hinges_2p_main'] = 0

        auto['hinges_2p_add'] = 0

    else:

        # Двупольные — 3 петли на КАЖДУЮ створку (не 3+2) — уже так было в

        # себестоимости (HINGE_BASE_PER_LEAF=150=3×50 на створку), но наряд

        # показывал доп. створку как 2 шт — расхождение с реальным монтажом.

        auto['hinges_1p'] = 0

        auto['hinges_2p_main'] = 3

        auto['hinges_2p_add'] = 3



    auto['ral'] = params.get('color_ral', '7035')

    # Тип покрытия — название из справочника калькулятора calc.PAINT_TYPE_LABELS

    # (прямая зависимость); старые коды до 2026-10-21 — только для древних записей.

    _LEGACY_PAINT_NAMES = {'ral_classic': 'Шагрень', 'ral_nonstand': 'Шагрень'}

    _paint_code = params.get('paint_type', 'shagren')

    auto['paint_type'] = (calc.PAINT_TYPE_LABELS.get(_paint_code)

                          or _LEGACY_PAINT_NAMES.get(_paint_code)

                          or _paint_code)

    # Короб/полотно в разные цвета (diff_colors) — раньше D40 показывал только

    # ОДИН RAL (color_ral), маляр не узнал бы о втором цвете короба. 2026-10-25.

    auto['diff_colors_on'] = bool(params.get('diff_colors'))

    if auto['diff_colors_on']:

        auto['box_ral'] = params.get('box_ral') or auto['ral']

        auto['leaf_ral'] = params.get('leaf_ral') or auto['ral']



    auto['lock'] = _get_lock_name(params.get('lock', 'doorlock_pp'), params.get('lock_custom_name'))

    auto['handle'] = _get_handle_name(params.get('handle', 'doorlock_black'), params.get('handle_custom_name'))

    # Цилиндр — общий источник для наряда, карточки заказа и ведомости:
    # название из справочника калькулятора без цены, неизвестный код виден как есть.
    auto['cylinder'] = _calc_label(calc.CYLINDER_LABELS, params.get('cylinder', 'kl_kl_40_40'),
                                   params.get('cylinder_custom_name'), own_default='Свой цилиндр')

    auto['auto_threshold'] = 'ДА' if 'auto' in params.get('threshold', '') else ''



    auto['threshold_text'] = _threshold_text(params.get('threshold', 'standard'))

    auto['closer'] = 'ДА' if has_closer else ''



    # Доп. замок (название+цена вручную, 2026-10-24) — раньше наряд (B51

    # «Доп.замок» в шаблоне) никогда не заполнялся. Недоступен у

    # противопожарных (calculator.py), но наряд не завязан на это — просто

    # покажет то, что реально записано в params.

    auto['additional_lock_on'] = bool(params.get('additional_lock'))

    if auto['additional_lock_on']:

        auto['additional_lock_text'] = (params.get('additional_lock_name') or '').strip() or 'Доп. замок'



    auto['termo_tape'] = ('ДА' if door_type in ['ei60', 'eis60'] and bi.get('termo_lenta', True)

                          else 'НЕТ')



    # Толщина полотна (63/53мм, только ei60 однопольная без наличника) — было

    # ЗАШИТО статикой в шаблоне (B4 «Толщина полотна 63 мм»), независимо от

    # реально выбранного params['leaf_depth']. 2026-10-25.

    auto['leaf_depth'] = params.get('leaf_depth', 63)



    # Оцинковка — раньше нигде не попадала в наряд, хотя это важно для

    # раскроя/сборки. Один флажок на весь металл (полотно+короб вместе) —

    # «galvanized_box» отдельно был временно добавлен 2026-10-24 и убран

    # 2026-10-25 (решение пользователя: это не отдельная позиция).

    auto['galvanized_steel_on'] = bool(params.get('galvanized_steel'))



    # Ширина рабочей створки (двупольные) — раньше нигде не было в наряде.

    if params.get('panels', 1) == 2:

        auto['working_leaf_width'] = params.get('working_leaf_width') or (params.get('width', 0) // 2)



    # Добор — ширина/оцинковка/нестандарт (dobor_mm>0) — раньше нигде не было.

    auto['dobor_on'] = params.get('dobor_mm', 0) > 0

    if auto['dobor_on']:

        auto['dobor_mm'] = params['dobor_mm']

        auto['dobor_zinc'] = bool(params.get('dobor_zinc'))

        auto['dobor_nonstand'] = bool(params.get('dobor_nonstand'))



    # Отбойник (нержавейка) — раньше нигде не было в наряде.

    bumper = params.get('bumper', 'none')

    auto['bumper_on'] = bumper != 'none'

    if auto['bumper_on']:

        auto['bumper_text'] = _clean_label(calc.BUMPER_LABELS.get(bumper, bumper))



    # Лючки в полотне (только технические, см. calculator.py) — раньше нигде

    # не было в наряде.

    auto['leaf_lukes_qty'] = params.get('leaf_lukes', 0) if door_type not in ('ei60', 'eis60') else 0



    # Фрамуга над дверью — раньше нигде не было в наряде вообще.

    framuga_type = params.get('framuga_type', 'none')

    auto['framuga_on'] = framuga_type != 'none'

    if auto['framuga_on']:

        auto['framuga_text'] = _clean_label(calc.FRAMUGA_LABELS.get(framuga_type, framuga_type))

        if framuga_type != 'deaf_up_to_06':

            auto['framuga_size'] = (f"{params.get('framuga_width_mm', 0)}×"

                                     f"{params.get('framuga_height_mm', 0)} мм")



    # Накладка на порог нерж. (stainless_threshold) — шаблон уже имеет под это

    # строку B50 «Накладка низ/верх», раньше никогда не заполнялась.

    auto['stainless_threshold_on'] = bool(params.get('stainless_threshold'))



    # Короб: разборная/расширенная, упаковка — поддержка как прямых флагов, так и extra_solutions
    _extra_sols = set(params.get('extra_solutions') or [])
    auto['disassemblable_box_on'] = bool(params.get('disassemblable_box') or ('disassemblable_box' in _extra_sols))
    auto['extended_box_on'] = bool(params.get('extended_box') or ('extended_box' in _extra_sols))
    auto['stretch_film_on'] = bool(params.get('stretch_film') or ('stretch_film' in _extra_sols) or ('stretch_wrap' in _extra_sols))
    auto['nonstand_packaging_on'] = bool(params.get('nonstand_packaging') or ('nonstand_packaging' in _extra_sols) or ('oversize_packaging' in _extra_sols))



    # Доп. позиции цилиндра — уже показывается через C49 (calc.CYLINDER_LABELS),

    # без изменений здесь.



    # Пошаговый мастер ПП пишет реальный класс изделия в params['pp_class']

    # (ЛПМ EI60 ≠ ДПМ EI60, хотя оба считаются как ei60) — предпочитаем его.

    # 2026-10-28: номер модели (ДПМ1/ДПМ2) теперь зависит от кол-ва полотен

    # (см. calc.pp_class_doc_label) — по сертификату/реальному наряду,

    # однопольная и двупольная ДПМ EI60 — это РАЗНЫЕ модели, не одна и та же.

    import pasport_generator as pg
    # Официальное обозначение изделия по паспорту/ГОСТ (ДПМ1-н-EI60, ДПМО2-н-EIS60, ЛПМ1-н-EI60)
    auto['door_type_text'] = pg.get_door_designation(params, include_dims=False)
    auto['door_designation'] = pg.get_door_designation(params, include_dims=True)

    # --- Фрамуга: нет стороны открывания, позиционирования, фурнитуры и петель ---
    if _is_framuga(params):
        auto['is_framuga'] = True
        auto['side'] = ''
        auto['positioning'] = ''
        auto['opening'] = ''
        auto['opening_side'] = ''
        auto['hinges_1p'] = 0
        auto['hinges_2p_main'] = 0
        auto['hinges_2p_add'] = 0
        auto['extra_hinges'] = 0
        auto['lock'] = ''
        auto['handle'] = ''
        auto['cylinder'] = ''
        auto['closer'] = ''
        auto['closer_type_text'] = ''
        auto['closer2_type_text'] = ''
        auto['closer2_on'] = False
        auto['additional_lock_on'] = False
        auto['additional_lock_text'] = ''
        auto['prep_closer_box_on'] = False
        auto['prep_closer_box'] = 'НЕТ'
        auto['prep_closer_weld_on'] = False
        auto['prep_closer_weld'] = 'НЕТ'
        auto['threshold_text'] = ''
        auto['auto_threshold'] = ''
        auto['stainless_threshold_on'] = False
        auto['antisjem_on'] = False
        auto['antisjem'] = 'НЕТ'
        auto['antisjem_qty'] = 0
        auto['otvetnaya_planka_on'] = False




    return auto





# Цена в скобках — часть «витринной» подписи калькулятора, в наряде она лишняя

# (сборщику нужна позиция, а не цена). Раньше вырезалась только у доводчика, у

# замка/ручки/цилиндра оставалась — теперь одинаково для всех позиций.

_PRICE_SUFFIX_RE = re.compile(r'\s*\([^()]*(?:₽|€|\$)[^()]*\)')





def _clean_label(label):

    """Подпись позиции из справочника калькулятора без цены в скобках."""

    if not label:

        return ''

    return _PRICE_SUFFIX_RE.sub('', str(label)).strip()





def _calc_label(labels, code, custom_name=None, own_key='own_entry', own_default=''):

    """Название позиции из справочника калькулятора — прямая зависимость.



    labels — словарь подписей калькулятора (calc.LOCK_LABELS, calc.FRAME_LABELS,

    ...). Своя позиция (own_entry) показывает вписанное название; неизвестный

    код — сам код (как раньше у замка/ручки), чтобы новая или чужая запись была

    видна, а не подменялась молча.

    """

    if not code or code == 'none':

        return ''

    if code == own_key:

        return (custom_name or '').strip() or own_default

    return _clean_label(labels.get(code, code))





def _wrap_cell(ws, cell_ref, chars_per_line=22):

    """Перенос текста + высота строки под содержимое: длинное название позиции

    из справочника калькулятора не обрезается соседней ячейкой."""

    cell = ws[cell_ref]

    text = str(cell.value or '')

    al = cell.alignment

    cell.alignment = Alignment(horizontal=al.horizontal, vertical=al.vertical or 'center',

                               wrap_text=True, indent=al.indent)

    try:

        row = _split_ref(ws.resolve(cell_ref))[1]

        lines = max(1, -(-len(text) // max(8, chars_per_line)))

        current = ws.row_dimensions[row].height or 15

        needed = lines * 14.5

        if needed > current:

            ws.row_dimensions[row].height = needed

    except Exception:

        pass





def _param_with_legacy(params, key, legacy_key, default):

    """Значение параметра калькулятора; старое имя — только для древних записей."""

    val = params.get(key)

    if val in (None, ''):

        val = params.get(legacy_key)

    return default if val in (None, '') else val





# Старые коды порога (до слияния «Порог»/«Профиль порога» в один список) —

# только для совместимости с древними записями; актуальные названия — в

# calc.THRESHOLD_LABELS.

_LEGACY_THRESHOLD_NAMES = {

    'low': '13/24',

    'low_14': '14мм',

    'auto': 'Авто',

    'auto_standard': 'Авто',

}





def _threshold_text(code):

    """Название порога из справочника калькулятора (прямая зависимость)."""

    return calc.THRESHOLD_LABELS.get(code) or _LEGACY_THRESHOLD_NAMES.get(code) or code





def _get_lock_name(lock_code, custom_name=None):

    """Название замка — из calc.LOCK_LABELS (единый источник с калькулятором/КП)."""

    return _calc_label(calc.LOCK_LABELS, lock_code, custom_name, own_default='Свой замок')





def _get_handle_name(handle_code, custom_name=None):

    """См. _get_lock_name — тот же принцип, calc.HANDLE_LABELS."""

    return _calc_label(calc.HANDLE_LABELS, handle_code, custom_name, own_default='Своя ручка')





# ============================================================================

# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ

# ============================================================================



def _highlight(ws, cell_ref, on):

    """Снимает жёлтое выделение. Если опция выключена (on=False), очищает значение ячейки."""

    ws[cell_ref].fill = NO_FILL

    if not on:

        ws[cell_ref] = None





def _pick(ws, cell_a, cell_b, condition):

    """Оставляет значение в cell_a если condition, иначе в cell_b. Невыбранную ячейку очищает (без жёлтой заливки)."""

    ws[cell_a].fill = NO_FILL

    ws[cell_b].fill = NO_FILL

    if condition:

        ws[cell_b] = None

    else:

        ws[cell_a] = None





def _append(ws, cell_ref, suffix):

    """Дописывает значение к статичному тексту ячейки-подписи шаблона."""

    current = ws[cell_ref].value or ""

    ws[cell_ref] = f"{current}{suffix}"





def _ensure_font(ws, cell_ref, bold=None, size=None):

    """Выставляет bold/size на ячейку со значением, сохраняя остальные атрибуты

    шрифта (имя, цвет, курсив) — решение пользователя 2026-10-28: «толщина

    [шрифта] и выделение текста должны совпадать» с реальным наядом. Сверка

    построчно показала, что часть «ответных» ячеек, заполняемых напрямую

    (`ws[...] = value`, БЕЗ прохода через `_pick`/`_highlight`, которые меняют

    только заливку, не шрифт), несёт мелкий невыделенный шрифт пустой

    заготовки шаблона — не тот жирный крупный, что виден в реальном

    заполненном наряде. Используется только для ячеек, где это подтверждено

    сверкой с реальным образцом (см. память calc-vs-calc-dev-divergence.md,

    запись от 2026-10-28) — не гадаем по остальным непроверенным ячейкам."""

    cell = ws[cell_ref]

    f = cell.font

    cell.font = Font(name=f.name or 'Arial',

                      size=size if size is not None else f.sz,

                      bold=bold if bold is not None else f.bold,

                      italic=f.italic, color=f.color)





# ============================================================================

# РЕДАКТОР ШАБЛОНА НАРЯДА — 2026-10-29 (решение пользователя): вместо того,

# чтобы каждый раз исправлять хардкод-ссылки на ячейки в этом файле, админ

# сам настраивает в UI (app.py admin_page, вкладка «Шаблон наряда»), какая

# переменная идёт в какую ячейку, какие строки добавить внутрь блоков, и к

# каким ячейкам привязать 2 плавающие картинки. Всё это хранится в БД

# (database.py: naryad_template_rows/_bindings/_images) и передаётся сюда

# через naryad_data['template_rows']/['template_bindings']/['template_images']

# (тот же приём, что уже был у naryad_data['editable']).

#

# Вся остальная функция generate_naryad_excel() ниже (унаследованная,

# "боевая" логика — ~250 строк) НЕ меняется ни на строку: она пишет во ВСЕ

# ячейки через `ws[ref] = ...`/`ws.merge_cells(...)`/`ws.add_image(...)` —

# поэтому если обернуть лист в _ShiftedSheet ДО того, как эта логика

# выполнится, вставка новых строк становится безопасной для всего файла

# разом, без переписывания каждой ссылки вручную.

# ============================================================================



_CELL_REF_RE = re.compile(r'^([A-Za-z]+)(\d+)$')





def _split_ref(ref):

    m = _CELL_REF_RE.match(ref.strip())

    if not m:

        raise ValueError(f"Некорректная ссылка на ячейку: {ref!r}")

    return m.group(1).upper(), int(m.group(2))





def _build_row_shift_fn(row_inserts):

    """row_inserts — [{'after_row': int, 'count': int, 'cells': [...], ...}, ...]

    в ТЕРМИНАХ ОРИГИНАЛЬНОЙ (до всех вставок) нумерации строк шаблона.

    Возвращает функцию original_row -> итоговый_row (после применения всех

    вставок); `cells`/`copy_style_from_row` сохраняются как есть для

    дальнейшего использования в _apply_row_inserts."""

    inserts = sorted(

        ({'after_row': int(r['after_row']), 'count': int(r.get('count', 1) or 1),

          'cells': r.get('cells') or [], 'copy_style_from_row': r.get('copy_style_from_row')}

         for r in (row_inserts or []) if int(r.get('count', 1) or 1) > 0),

        key=lambda r: r['after_row'])



    def shift(original_row):

        return original_row + sum(r['count'] for r in inserts if r['after_row'] < original_row)

    shift.inserts = inserts

    return shift





class _ShiftedSheet:

    """Тонкая обёртка над листом openpyxl — транслирует ссылки на ячейки с

    ОРИГИНАЛЬНОЙ (до вставок) нумерации строк на итоговую, после применения

    настроенных через редактор вставок строк. Если вставок нет — прозрачна,

    текущее поведение не меняется ни для одной ячейки."""



    def __init__(self, ws, shift_fn):

        object.__setattr__(self, '_ws', ws)

        object.__setattr__(self, '_shift', shift_fn)



    def _tr(self, ref):

        col, row = _split_ref(ref)

        return f"{col}{self._shift(row)}"



    def resolve(self, ref):

        """Публичный алиас _tr — для кода вне этого класса (напр. центровка

        картинок), которому нужно перевести ссылку редактора (в ОРИГИНАЛЬНОЙ

        нумерации) в итоговую, не трогая саму ячейку."""

        return self._tr(ref)



    def __getitem__(self, ref):

        return self._ws[self._tr(ref)]



    def __setitem__(self, ref, value):

        self._ws[self._tr(ref)] = value



    def merge_cells(self, range_str):

        start, end = range_str.split(':')

        self._ws.merge_cells(f"{self._tr(start)}:{self._tr(end)}")



    def add_image(self, img, ref):

        self._ws.add_image(img, self._tr(ref))



    def __getattr__(self, name):

        # Всё остальное (ws._images, ws.column_dimensions, ws.row_dimensions

        # и т.п.) — проброс напрямую на реальный лист без трансляции, этим

        # пользуется только код картинок/центровки, который сам транслирует

        # нужные ссылки явно (см. _center_image_in_cell).

        return getattr(self._ws, name)



    def __setattr__(self, name, value):

        # ws._images = [...] (выбор картинки открывания) должен попасть на

        # РЕАЛЬНЫЙ лист, а не молча осесть атрибутом на самой обёртке —

        # без этого override вся остальная логика работала бы (чтение через

        # __getattr__), а запись в ._images была бы не видна при сохранении.

        if name in ('_ws', '_shift'):

            object.__setattr__(self, name, value)

        else:

            setattr(self._ws, name, value)





def _apply_row_inserts(ws, row_inserts, context=None):

    """Физически вставляет настроенные строки в лист (openpyxl.insert_rows),

    копируя оформление строки-донора. Обрабатывает от БОЛЬШИХ after_row к

    МЕНЬШИМ, чтобы более ранняя (меньший номер) вставка не «уезжала» из-за

    уже обработанной более поздней — так после цикла каждая вставка попадает

    ровно туда, где её настроил админ, в терминах ОРИГИНАЛЬНОЙ нумерации.

    Возвращает shift_fn (см. _build_row_shift_fn) для дальнейшего использования.



    ИЗВЕСТНОЕ ограничение openpyxl: плавающие картинки (opening-схема в

    районе строк 17-20, схема полотна на B5) НЕ сдвигаются insert_rows

    автоматически — вставки строго НИЖЕ этой зоны (блоки Сварщику/Маляру/

    Сборщику, с ~21 строки) безопасны всегда; выше — безопасны, только если

    обе картинки уже привязаны к ячейке через template_images (тогда их

    позиция каждый раз вычисляется заново от итоговых координат ячейки)."""

    shift_fn = _build_row_shift_fn(row_inserts)

    context = context or {}

    # Вставляем от конца листа к началу (а не от большего after_row к

    # меньшему, см. docstring) — на практике это одно и то же, т.к. after_row

    # уже отсортирован по возрастанию в _build_row_shift_fn.inserts.

    for ins in reversed(shift_fn.inserts):

        after_row, count = ins['after_row'], ins['count']

        donor_row = ins['copy_style_from_row'] or after_row

        ws.insert_rows(after_row + 1, amount=count)

        for i in range(count):

            dst_row = after_row + 1 + i

            for col_idx in range(1, 11):  # A..J — рабочая область наряда

                col = get_column_letter(col_idx)

                src_cell = ws[f"{col}{donor_row}"]

                dst_cell = ws[f"{col}{dst_row}"]

                dst_cell.font = _copy_style(src_cell.font)

                dst_cell.fill = _copy_style(src_cell.fill)

                dst_cell.border = _copy_style(src_cell.border)

                dst_cell.alignment = _copy_style(src_cell.alignment)

                dst_cell.number_format = src_cell.number_format

            donor_h = ws.row_dimensions[donor_row].height

            if donor_h:

                ws.row_dimensions[dst_row].height = donor_h

            # Содержимое новой строки — настраивается ВМЕСТЕ со вставкой (не

            # отдельной привязкой по номеру строки, см. docstring

            # database.get_naryad_template_rows: для ещё не существующих в

            # оригинале строк номер нельзя транслировать тем же способом,

            # что и для существующих ячеек). cells — список словарей для

            # ЭТОЙ конкретной новой строки (count>1 — то же содержимое на

            # все count строк, редкий случай, но не падаем).

            for c in ins['cells']:

                col = (c.get('col') or '').strip().upper()

                var_key = c.get('variable_key')

                if not col or not var_key:

                    continue

                value = context.get(var_key)

                if value is None or value == '':

                    continue

                prefix = c.get('prefix') or ''

                suffix = c.get('suffix') or ''

                ws[f"{col}{dst_row}"] = f"{prefix}{value}{suffix}"

    return shift_fn





# Каталог переменных для редактора — ключи берутся как есть из params/auto

# (см. get_auto_params выше) и выводятся в УЖЕ готовом текстовом виде, так

# же, как их пишет в ячейки текущая "боевая" логика ниже — переменная NOT

# пересчитывается заново, каталог только ДОКУМЕНТИРУЕТ существующие ключи.

# 2026-10-29 — пользователь: «абсолютно всё, что может измениться через

# калькулятор, должно в виде переменной попадать в наряд» (память проекта,

# план «Фаза 0.6»). auto-часть каталога (вычисляемые в get_auto_params поля)

# собирается АВТОМАТИЧЕСКИ: _maximal_sample_params() включает ВСЕ

# опциональные блоки разом, чтобы get_auto_params() выставил абсолютно все

# условные ключи auto[...] за один вызов — каталог не отстаёт от кода сам

# по себе, новое поле в get_auto_params() появится здесь без ручной правки.

# params-часть (сырые параметры калькулятора) дополнена вручную построчной

# сверкой с app.py:DEFAULT_CALC_PARAMS — автоматически взять их оттуда

# нельзя: app.py импортирует ИЗ этого модуля (app.py:22), обратный импорт

# дал бы циклическую зависимость, плюс app.py на уровне модуля вызывает

# st.set_page_config() — нельзя импортировать и из FastAPI-бэкенда.

#

# Сознательно НЕ в каталоге (не добавлялись в _VARIABLE_LABELS, поэтому не

# появляются): внутренние ценовые рычаги (margin_percent,

# extra_markup_percent, *_custom_price, framuga_glass_price,

# custom_paint_price, paint_surcharge_pct, price_rounding_step,

# box_area_m2, use_pricelist_base) — влияют на цену, не на наряд; явно

# помеченные мёртвыми в app.py (hardware_sides, no_cylinder,

# standalone_cylinder, anti_vandal_frame); составные типы (base_items —

# dict, custom_extras — list); custom_name (название позиции КП, не поле

# наряда). Админ-поля шапки наряда (дата отгрузки/счёт/№ партии/шильда/

# примечание) — НЕ калькуляторные переменные вообще (приходят из формы

# наряда, см. naryad_data.get('ship_date'/'invoice'/...) в generate_naryad_excel).

_VARIABLE_LABELS = {

    # --- auto-поля (вычисляются в get_auto_params) ---

    'door_type_text': ('Тип двери (маркировка по сертификату)', 'Общее'),

    'leaf_depth': ('Толщина полотна, мм', 'Общее'),

    'side': ('Тип открывания (наружное/внутреннее)', 'Общее'),

    'positioning': ('Позиционирование (правая/левая петлевая сторона)', 'Общее'),

    'ral': ('Цвет RAL', 'Маляру'),

    'paint_type': ('Тип покрытия', 'Маляру'),

    'prep_closer_box': ('Подготовка под доводчик (в коробе) ДА/НЕТ', 'Конструктив'),

    'prep_closer_weld': ('Усиление под доводчик (сварка) ДА/НЕТ', 'Сварщику'),

    'closer_type_text': ('Тип/модель доводчика', 'Сборщику'),

    'antisjem': ('Противосъёмы ДА/НЕТ', 'Сборщику'),

    'antisjem_qty': ('Противосъёмы, кол-во', 'Сборщику'),

    'hinges_1p': ('Петли, однопольная (без доп.)', 'Сварщику'),

    'hinges_2p_main': ('Петли, двупольная — раб. створка', 'Сварщику'),

    'hinges_2p_add': ('Петли, двупольная — доп. створка', 'Сварщику'),

    'extra_hinges': ('Доп. петли, шт', 'Сварщику'),

    'lock': ('Замок (название)', 'Сборщику'),

    'handle': ('Ручка (название)', 'Сборщику'),

    'has_glazing': ('Остекление основной створки: есть/нет', 'Остекление'),

    'glass_formula': ('Формула стекла (раб. створка)', 'Остекление'),

    'glass_w': ('Ширина стекла, мм (раб. створка)', 'Остекление'),

    'glass_h': ('Высота стекла, мм (раб. створка)', 'Остекление'),

    'glass2_formula': ('Формула стекла (доп. створка)', 'Остекление'),

    'glass2_w': ('Ширина стекла, мм (доп. створка)', 'Остекление'),

    'glass2_h': ('Высота стекла, мм (доп. створка)', 'Остекление'),

    'minplita_density': ('Плотность минплиты, кг/м³', 'Конструктив'),

    'galvanized_steel_on': ('Оцинковка вкл/выкл', 'Маляру'),

    'zaglushki_anker_on': ('Заглушки анкерные / анк. отверстия вкл/выкл', 'Сборщику'),

    'montaj_ushi_on': ('Монтажные уши вкл/выкл', 'Маляру'),

    'kontur_polotno_on': ('Контур уплотнения — полотно вкл/выкл', 'Сборщику'),

    'kontur_korobka_on': ('Контур уплотнения — короб вкл/выкл', 'Сборщику'),

    'zaklepki_on': ('Вытяжные заклёпки вкл/выкл', 'Маляру/Сборщику'),

    # новые auto-поля (реальный пробел, план «Фаза 0.6»)

    'base_included': ('Базовая комплектация — что входит (список)', 'Прочее'),

    'base_excluded': ('Базовая комплектация — что НЕ входит (список)', 'Прочее'),

    'antisjem_on': ('Противосъёмы вкл/выкл', 'Сборщику'),

    'otvetnaya_planka_on': ('Ответная планка из нержавейки вкл/выкл', 'Сборщику'),

    'uteplenie_korobki_on': ('Утепление коробки вкл/выкл', 'Сварщику'),

    'frame_type': ('Тип рамки остекления (раб. створка)', 'Остекление'),

    'frame_zinc': ('Оцинковка рамки остекления (раб. створка)', 'Остекление'),

    'frame_label': ('Рамка остекления — название (раб. створка)', 'Остекление'),

    'frame2_label': ('Рамка остекления — название (доп. створка)', 'Остекление'),

    'extra_frame_on': ('Доп. рамка вкл/выкл (раб. створка)', 'Остекление'),

    'extra_frame_label': ('Доп. рамка — название (раб. створка)', 'Остекление'),

    'extra_frame2_on': ('Доп. рамка вкл/выкл (доп. створка)', 'Остекление'),

    'extra_frame2_label': ('Доп. рамка — название (доп. створка)', 'Остекление'),

    'frame2_position_text': ('Позиционирование рамки (доп. створка)', 'Остекление'),

    'glass_name': ('Остекление — название (раб. створка)', 'Остекление'),

    'glass2_name': ('Остекление — название (доп. створка)', 'Остекление'),

    'glazing_qty': ('Остекление — кол-во (раб. створка)', 'Остекление'),

    'glazing2_qty': ('Остекление — кол-во (доп. створка)', 'Остекление'),

    'closer2_on': ('Доводчик на 2-ю створку вкл/выкл', 'Сборщику'),

    'closer2_type_text': ('Доводчик на 2-ю створку — тип/модель', 'Сборщику'),

    'nalichnik_zinc_on': ('Наличник оцинкованный вкл/выкл', 'Наличник'),

    'glass_anchor_text': ('Привязка остекления (раб. створка)', 'Остекление'),

    'has_glazing2': ('Остекление доп. створки: есть/нет', 'Остекление'),

    'frame2_type': ('Тип рамки остекления (доп. створка)', 'Остекление'),

    'glass2_anchor_text': ('Привязка остекления (доп. створка)', 'Остекление'),

    'diff_colors_on': ('Разные цвета короба/полотна вкл/выкл', 'Маляру'),

    'box_ral': ('Цвет RAL короба (если отличается)', 'Маляру'),

    'leaf_ral': ('Цвет RAL полотна (если отличается)', 'Маляру'),

    'auto_threshold': ('Автопорог ДА/пусто', 'Сборщику'),

    'closer': ('Доводчик ДА/пусто', 'Сборщику'),

    'additional_lock_on': ('Доп. замок вкл/выкл', 'Сборщику'),

    'additional_lock_text': ('Доп. замок — название', 'Сборщику'),

    'termo_tape': ('Терморасширяющая лента ДА/НЕТ', 'Маляру/Сборщику'),

    'working_leaf_width': ('Ширина рабочей створки, мм (двупольные)', 'Конструктив'),

    'dobor_on': ('Добор вкл/выкл', 'Конструктив'),

    'dobor_mm': ('Добор, ширина мм', 'Конструктив'),

    'dobor_zinc': ('Добор — оцинковка вкл/выкл', 'Конструктив'),

    'dobor_nonstand': ('Добор — нестандарт вкл/выкл', 'Конструктив'),

    'bumper_on': ('Отбойник вкл/выкл', 'Сборщику'),

    'bumper_text': ('Отбойник — вариант', 'Сборщику'),

    'leaf_lukes_qty': ('Лючки в полотне, кол-во', 'Конструктив'),

    'framuga_on': ('Фрамуга вкл/выкл', 'Остекление'),

    'framuga_text': ('Фрамуга — тип', 'Остекление'),

    'framuga_size': ('Фрамуга — размер', 'Остекление'),

    'stainless_threshold_on': ('Накладка на порог нерж. вкл/выкл', 'Сборщику'),

    'disassemblable_box_on': ('Короб разборный вкл/выкл', 'Конструктив'),

    'extended_box_on': ('Короб расширенный вкл/выкл', 'Конструктив'),

    'stretch_film_on': ('Стретч-плёнка вкл/выкл', 'Конструктив'),

    'nonstand_packaging_on': ('Нестандартная упаковка вкл/выкл', 'Конструктив'),



    # --- сырые параметры калькулятора (params, не auto) — то, что сотрудник

    # выбрал в мастере ПП напрямую, без доп. форматирования.

    'width': ('Ширина (по коробу), мм', 'Общее'),

    'height': ('Высота (по коробу), мм', 'Общее'),

    'panels': ('Кол-во полотен', 'Общее'),

    'metal_thickness': ('Толщина металла, мм', 'Конструктив'),

    'color_ral': ('RAL (сырой код из калькулятора)', 'Маляру'),

    'montaj_ushi_size_mm': ('Монтажные уши, размер мм', 'Маляру'),

    'zaglushki_anker_qty': ('Заглушки анкерные, кол-во', 'Сборщику'),

    'zaklepki_painter_qty': ('Заклёпки у маляра, кол-во', 'Маляру'),

    'zaklepki_malyar_qty': ('Заклёпки у маляра, кол-во (старое имя)', 'Маляру'),

    'zaklepki_assembler_qty': ('Заклёпки у сборщика, кол-во', 'Сборщику'),

    'zaklepki_sborka_qty': ('Заклёпки у сборщика, кол-во (старое имя)', 'Сборщику'),

    'kontur_polotno_profile': ('Профиль контура — полотно', 'Сборщику'),

    'kontur_korobka_profile': ('Профиль контура — короб', 'Сборщику'),

    'protivosjem_diameter_mm': ('Противосъём, диаметр мм', 'Сборщику'),

    # новые params-поля (реальный пробел, план «Фаза 0.6»)

    'nalichnik_width_zamkovaya': ('Наличник — замковая сторона, мм', 'Наличник'),

    'nalichnik_width_verhniy': ('Наличник — верхний, мм', 'Наличник'),

    'nalichnik_width_petlevaya': ('Наличник — петлевая сторона, мм', 'Наличник'),

    'nalichnik_width_nizhniy': ('Наличник — нижний, мм', 'Наличник'),

    'has_nizhnik': ('Нижний наличник: есть/нет', 'Наличник'),

    'vent_width_mm': ('Вент. решётка — ширина, мм', 'Конструктив'),

    'vent_height_mm': ('Вент. решётка — высота, мм', 'Конструктив'),

    'vent_grille_type': ('Вент. решётка — тип', 'Конструктив'),

    'luke_width_mm': ('Лючок — ширина, мм', 'Конструктив'),

    'luke_height_mm': ('Лючок — высота, мм', 'Конструктив'),

    'framuga_width_mm': ('Фрамуга — ширина, мм', 'Остекление'),

    'framuga_height_mm': ('Фрамуга — высота, мм', 'Остекление'),

    'cylinder': ('Цилиндр (сырой код из калькулятора)', 'Сборщику'),

    'threshold': ('Порог (сырой код из калькулятора)', 'Наличник'),

    'threshold_text': ('Порог — название', 'Наличник'),

    'prep_closer_box_on': ('Подготовка под доводчик (в коробе) вкл/выкл', 'Конструктив'),

    'prep_closer_weld_on': ('Усиление под доводчик (сварка) вкл/выкл', 'Сварщику'),

    'frame2_position': ('Позиционирование рамки доп. створки (сырой код)', 'Остекление'),

    'has_extra_frame': ('Доп. рамка рабочей створки: есть/нет', 'Остекление'),

    'extra_frame': ('Доп. рамка рабочей створки (сырой код)', 'Остекление'),

    'has_extra_frame2': ('Доп. рамка доп. створки: есть/нет', 'Остекление'),

    'extra_frame2': ('Доп. рамка доп. створки (сырой код)', 'Остекление'),

    'closer_on_both': ('Доводчик на обе створки: есть/нет', 'Сборщику'),

    'closer2': ('Доводчик 2-й створки (сырой код)', 'Сборщику'),

    'nalichnik_zinc': ('Наличник оцинкованный: есть/нет', 'Наличник'),

    'door_type': ('Тип двери (сырой код из калькулятора)', 'Общее'),

    'glazing_type': ('Остекление — сырой код (раб. створка)', 'Остекление'),

    'glazing2_type': ('Остекление — сырой код (доп. створка)', 'Остекление'),

    # Новые переменные калькулятора (Фаза 0.6)
    'box_metal_thickness': ('Толщина металла короба, мм', 'Конструктив'),

    'leaf_metal_thickness': ('Толщина металла полотна, мм', 'Конструктив'),

    'vent_from_bottom': ('Высота решётки от низа полотна, мм', 'Конструктив'),

    'glass_anchor_y': ('Высота стекла от низа полотна (раб. створка), мм', 'Остекление'),

    'glass2_anchor_y': ('Высота стекла от низа полотна (доп. створка), мм', 'Остекление'),

    'glass_width': ('Ширина стекла, мм (раб. створка)', 'Остекление'),

    'glass_height': ('Высота стекла, мм (раб. створка)', 'Остекление'),

    'glass2_width': ('Ширина стекла, мм (доп. створка)', 'Остекление'),

    'glass2_height': ('Высота стекла, мм (доп. створка)', 'Остекление'),

    'client_marking': ('Пометка / маркировка клиента', 'Общее'),

    'door_designation': ('Полное обозначение двери с габаритами', 'Общее'),

    'opening': ('Тип открывания (наружу/внутрь)', 'Общее'),

    'opening_side': ('Позиционирование (правая/левая петлевая сторона)', 'Общее'),

}





def _maximal_sample_params():

    """Параметры со ВСЕМИ опциональными блоками включёнными разом — нужно

    ТОЛЬКО чтобы get_auto_params() выставил абсолютно все условные ключи

    auto[...] за один вызов (полнота каталога переменных, см. комментарий

    выше) — НЕ используется для реального наряда, значения не обязаны быть

    согласованными между собой как настоящий заказ."""

    return dict(

        door_type='ei60', panels=2, width=1400, height=2100,

        working_leaf_width=900, base_items={},

        closer='standard', closer_custom_name='', extra_hinges=1,

        closer_on_both=True, closer2='recessed', closer2_custom_name='',

        nalichnik_zinc=True, luke_width_mm=200, luke_height_mm=200,

        extra_solutions_qty={'prep_gerkon': 2}, vent_grille_type='vent_nonstand',

        glazing_type='pp_sm3_24', glass_width=300, glass_height=500, glazing_qty=2,

        frame_position='petlevaya', has_extra_frame=True, extra_frame='volume_zinc',

        frame='round_zinc', glass_anchor='center',

        glazing2_type='tech_zak_24', glass2_width=300, glass2_height=500, glazing2_qty=2,

        frame2_position='pritvornaya', has_extra_frame2=True, extra_frame2='round_no_zinc',

        frame2='round_zinc', glass2_anchor='center',

        opening='outer', opening_side='right', minplita_type='dpm',

        color_ral='7035', paint_type='shagren',

        diff_colors=True, box_ral='7035', leaf_ral='9003',

        lock='apex_1900zn', lock_custom_name='',

        handle='separate_chrome', handle_custom_name='',

        threshold='auto_2leaf',

        additional_lock=True, additional_lock_name='Доп. замок',

        leaf_depth=63, galvanized_steel=True,

        dobor_mm=100, dobor_zinc=True, dobor_nonstand=True,

        bumper='1side_h300', leaf_lukes=2,

        framuga_type='with_glass', framuga_width_mm=900, framuga_height_mm=300,

        stainless_threshold=True, disassemblable_box=True, extended_box=True,

        stretch_film=True, nonstand_packaging=True, pp_class=None,
        box_metal_thickness=1.5, leaf_metal_thickness=1.2,
        vent_from_bottom=300, glass_anchor_y=1100, glass2_anchor_y=1100,
        client_marking='Д-1', door_designation='ДПМ1-н-EI60-2100х900',

    )





def _label_for(key):

    """Подпись и группа для переменной — из ручного словаря выше, либо

    автоматический фолбэк. Новое поле калькулятора становится видимым и

    доступным для привязки сразу, не блокируясь на том, что кто-то ещё не

    написал ему красивое русское название — просто попадает в группу

    «Без подписи» до тех пор, пока его не допишут в _VARIABLE_LABELS."""

    if key in _VARIABLE_LABELS:

        return _VARIABLE_LABELS[key]

    return (key.replace('_', ' ').capitalize(), 'Без подписи')





def _build_variable_catalog():

    keys = set(get_auto_params(_maximal_sample_params()).keys())

    keys |= set(_VARIABLE_LABELS.keys())

    return sorted(

        ((key,) + _label_for(key) for key in keys),

        key=lambda t: (t[2], t[1]),

    )





VARIABLE_CATALOG = _build_variable_catalog()





# 2026-10-29 — решение пользователя (после неудачной попытки с картинкой:

# «ты не понял... макет в виде таблицы итоговой, в которой все строки идут

# так как и будут печататься, с названиями редактируемыми и полями, в

# которое необходимо вставить/выбрать переменную») — «макет» это не

# изображение, а ПЕЧАТНЫЙ ПОРЯДОК СТРОК документа как редактируемая

# таблица: название (подпись) + какая переменная туда подставляется.

#

# Собрано ВРУЧНУЮ построчным аудитом реального кода generate_naryad_excel()

# ниже (каждая запись = один `ws[ref] = ...`/`_pick(...)`/`_highlight(...)`

# вызов) — НЕ автогенерацией по пустому шаблону (та уже дважды подводила в

# этой сессии, записи 29/30 — часть ячеек в блан-шаблоне пустая/статика,

# реальная структура видна только в коде, который их заполняет).

#

# kind='variable' — простая прямая запись auto/params-значения в ЯЧЕЙКУ,

# можно назначить любую переменную из VARIABLE_CATALOG вместо дефолтной

# (таблица в app.py это позволяет). kind='auto' — условная/парная логика

# (_pick между 2 готовыми подписями по условию, _highlight, _append к

# статике) — вставить туда «любую переменную» нельзя (это не одно значение,

# а выбор между вариантами по правилу), в таблице редактируется только

# НАЗВАНИЕ (подпись). label_cell=None — название встроено в ту же ячейку,

# что и значение (не отдельная подпись рядом), редактирование названия для

# таких полей не предлагается.

#

# Административные поля шапки (дата отгрузки/счёт/№ партии/шильда/

# примечание к наряду) — НЕ калькуляторные переменные (их значение приходит

# из формы наряда, не из расчёта двери) — сознательно не включены.

NARYAD_PRINTABLE_FIELDS = [

    {'row': 3, 'label_cell': 'B2', 'default_label': 'Тип двери', 'value_cell': 'B3',

     'kind': 'variable', 'variable_key': 'door_type_text', 'group': 'Шапка'},

    {'row': 4, 'label_cell': None, 'default_label': 'Толщина полотна', 'value_cell': 'B4',

     'kind': 'variable', 'variable_key': 'leaf_depth', 'group': 'Шапка'},

    {'row': 7, 'label_cell': 'F7', 'default_label': 'ОБН (стандарт)', 'value_cell': None,

     'kind': 'auto', 'group': 'Наличник'},

    {'row': 7, 'label_cell': 'G6', 'default_label': 'Наличник — замковая сторона, мм', 'value_cell': 'G7',

     'kind': 'variable', 'variable_key': 'nalichnik_width_zamkovaya', 'group': 'Наличник'},

    {'row': 7, 'label_cell': 'H6', 'default_label': 'Наличник — верхний, мм', 'value_cell': 'H7',

     'kind': 'variable', 'variable_key': 'nalichnik_width_verhniy', 'group': 'Наличник'},

    {'row': 7, 'label_cell': 'I6', 'default_label': 'Наличник — петлевая сторона, мм', 'value_cell': 'I7',

     'kind': 'variable', 'variable_key': 'nalichnik_width_petlevaya', 'group': 'Наличник'},

    {'row': 7, 'label_cell': 'J6', 'default_label': 'Наличник — нижний, мм', 'value_cell': 'J7',

     'kind': 'variable', 'variable_key': 'nalichnik_width_nizhniy', 'group': 'Наличник'},

    {'row': 8, 'label_cell': 'F8', 'default_label': 'ОБН (на притворе)', 'value_cell': None,

     'kind': 'auto', 'group': 'Наличник'},

    {'row': 9, 'label_cell': 'F9', 'default_label': 'без ОБН', 'value_cell': None,

     'kind': 'auto', 'group': 'Наличник'},

    {'row': 10, 'label_cell': 'F10', 'default_label': 'Порог', 'value_cell': 'G10',

     'kind': 'variable', 'variable_key': 'threshold_text', 'group': 'Наличник'},

    {'row': 12, 'label_cell': 'F12', 'default_label': 'Подготовка под доводчик (в коробе)', 'value_cell': None,

     'kind': 'auto', 'group': 'Наличник'},

    {'row': 13, 'label_cell': 'F13', 'default_label': 'Анк. отверстия', 'value_cell': None,

     'kind': 'auto', 'group': 'Наличник'},

    {'row': 16, 'label_cell': 'F16', 'default_label': 'Тип рамки', 'value_cell': None,

     'kind': 'auto', 'group': 'Остекление двери'},

    {'row': 17, 'label_cell': 'F17', 'default_label': 'Дополнительная рамка', 'value_cell': None,

     'kind': 'auto', 'group': 'Остекление двери'},

    {'row': 18, 'label_cell': 'F18', 'default_label': 'Тип стекла (раб ст) — формула', 'value_cell': 'G18',

     'kind': 'variable', 'variable_key': 'glass_formula', 'group': 'Остекление двери'},

    {'row': 18, 'label_cell': None, 'default_label': 'Тип стекла (раб ст) — высота', 'value_cell': 'I18',

     'kind': 'variable', 'variable_key': 'glass_h', 'group': 'Остекление двери'},

    {'row': 18, 'label_cell': None, 'default_label': 'Тип стекла (раб ст) — ширина', 'value_cell': 'J18',

     'kind': 'variable', 'variable_key': 'glass_w', 'group': 'Остекление двери'},

    {'row': 19, 'label_cell': 'F19', 'default_label': 'Тип стекла (доп ст) — формула', 'value_cell': 'G19',

     'kind': 'variable', 'variable_key': 'glass2_formula', 'group': 'Остекление двери'},

    {'row': 19, 'label_cell': None, 'default_label': 'Тип стекла (доп ст) — высота', 'value_cell': 'I19',

     'kind': 'variable', 'variable_key': 'glass2_h', 'group': 'Остекление двери'},

    {'row': 19, 'label_cell': None, 'default_label': 'Тип стекла (доп ст) — ширина', 'value_cell': 'J19',

     'kind': 'variable', 'variable_key': 'glass2_w', 'group': 'Остекление двери'},

    {'row': 20, 'label_cell': 'F20', 'default_label': 'Привязка (раб. створка)', 'value_cell': 'G20',

     'kind': 'auto', 'group': 'Остекление двери'},

    {'row': 20, 'label_cell': None, 'default_label': 'Привязка (доп. створка)', 'value_cell': 'I20',

     'kind': 'auto', 'group': 'Остекление двери'},

    {'row': 18, 'label_cell': 'B18', 'default_label': 'Тип открывания', 'value_cell': None,

     'kind': 'auto', 'group': 'Шапка'},

    {'row': 21, 'label_cell': None, 'default_label': 'Толщина металла — короб', 'value_cell': 'B21',

     'kind': 'variable', 'variable_key': 'box_metal_thickness', 'group': 'Участок склейки'},

    {'row': 21, 'label_cell': None, 'default_label': 'Толщина металла — полотно', 'value_cell': 'C21',

     'kind': 'variable', 'variable_key': 'leaf_metal_thickness', 'group': 'Участок склейки'},

    {'row': 21, 'label_cell': None, 'default_label': 'Толщина металла — внутр.', 'value_cell': 'D21',

     'kind': 'variable', 'variable_key': 'metal_thickness', 'group': 'Участок склейки'},

    {'row': 26, 'label_cell': 'B26', 'default_label': 'Позиционирование', 'value_cell': None,

     'kind': 'auto', 'group': 'Участок склейки'},

    {'row': 27, 'label_cell': 'B27', 'default_label': 'Утеплитель', 'value_cell': None,

     'kind': 'auto', 'group': 'Участок склейки'},

    {'row': 29, 'label_cell': 'B29', 'default_label': 'Усиление под доводчик', 'value_cell': None,

     'kind': 'auto', 'group': 'Участок склейки'},

    {'row': 30, 'label_cell': 'B30', 'default_label': 'Усиление под стеклопакет', 'value_cell': None,

     'kind': 'auto', 'group': 'Участок склейки'},

    {'row': 33, 'label_cell': 'B33', 'default_label': 'Петли, однопольная', 'value_cell': None,

     'kind': 'auto', 'group': 'Сварщику'},

    {'row': 34, 'label_cell': 'B34', 'default_label': 'Петли, двупольная', 'value_cell': None,

     'kind': 'auto', 'group': 'Сварщику'},

    {'row': 35, 'label_cell': 'B35', 'default_label': 'Подготовка под доводчик', 'value_cell': None,

     'kind': 'auto', 'group': 'Сварщику'},

    {'row': 36, 'label_cell': 'B36', 'default_label': 'Утепление коробки', 'value_cell': None,

     'kind': 'auto', 'group': 'Сварщику'},

    {'row': 40, 'label_cell': 'B40', 'default_label': 'Окрас двери RAL', 'value_cell': 'D40',

     'kind': 'variable', 'variable_key': 'ral', 'group': 'Маляру'},

    {'row': 41, 'label_cell': 'B41', 'default_label': 'Тип покрытия', 'value_cell': 'D41',

     'kind': 'variable', 'variable_key': 'paint_type', 'group': 'Маляру'},

    {'row': 42, 'label_cell': 'B42', 'default_label': 'Уши', 'value_cell': 'C42',

     'kind': 'variable', 'variable_key': 'montaj_ushi_size_mm', 'group': 'Маляру'},

    {'row': 43, 'label_cell': 'B43', 'default_label': 'Вытяжные заклепки (у маляра)', 'value_cell': 'D43',

     'kind': 'variable', 'variable_key': 'zaklepki_painter_qty', 'group': 'Маляру'},

    {'row': 47, 'label_cell': 'B47', 'default_label': 'Замок', 'value_cell': 'C47',

     'kind': 'variable', 'variable_key': 'lock', 'group': 'Сборщику/упаковщику'},

    {'row': 48, 'label_cell': 'B48', 'default_label': 'Ручка', 'value_cell': 'C48',

     'kind': 'variable', 'variable_key': 'handle', 'group': 'Сборщику/упаковщику'},

    {'row': 49, 'label_cell': 'B49', 'default_label': 'Цилиндр', 'value_cell': 'C49',

     'kind': 'auto', 'group': 'Сборщику/упаковщику'},

    {'row': 50, 'label_cell': 'B50', 'default_label': 'Накладка низ/верх (нерж)', 'value_cell': 'C50',

     'kind': 'variable', 'variable_key': 'stainless_threshold_on', 'group': 'Сборщику/упаковщику'},

    {'row': 51, 'label_cell': 'B51', 'default_label': 'Доп. замок', 'value_cell': 'C51',

     'kind': 'variable', 'variable_key': 'additional_lock_text', 'group': 'Сборщику/упаковщику'},

    {'row': 52, 'label_cell': 'B52', 'default_label': 'Вент. решётка', 'value_cell': 'C52',

     'kind': 'variable', 'variable_key': 'vent_grille_type', 'group': 'Сборщику/упаковщику'},

    {'row': 53, 'label_cell': 'B53', 'default_label': 'Автопорог', 'value_cell': 'C53',

     'kind': 'variable', 'variable_key': 'auto_threshold', 'group': 'Сборщику/упаковщику'},

    {'row': 54, 'label_cell': 'B54', 'default_label': 'Доводчик', 'value_cell': 'C54',

     'kind': 'variable', 'variable_key': 'closer_type_text', 'group': 'Сборщику/упаковщику'},

    {'row': 55, 'label_cell': 'B55', 'default_label': 'Противосъемы', 'value_cell': None,

     'kind': 'auto', 'group': 'Сборщику/упаковщику'},

    {'row': 56, 'label_cell': 'B56', 'default_label': 'Ответная планка из нерж', 'value_cell': None,

     'kind': 'auto', 'group': 'Сборщику/упаковщику'},

    {'row': 57, 'label_cell': 'B57', 'default_label': 'Заглушки анкерные', 'value_cell': 'C57',

     'kind': 'variable', 'variable_key': 'zaglushki_anker_qty', 'group': 'Сборщику/упаковщику'},

    {'row': 58, 'label_cell': 'B58', 'default_label': 'Контур полотно', 'value_cell': 'C58',

     'kind': 'variable', 'variable_key': 'kontur_polotno_profile', 'group': 'Сборщику/упаковщику'},

    {'row': 59, 'label_cell': 'B59', 'default_label': 'Контур коробка', 'value_cell': 'C59',

     'kind': 'variable', 'variable_key': 'kontur_korobka_profile', 'group': 'Сборщику/упаковщику'},

    {'row': 60, 'label_cell': 'B60', 'default_label': 'Терморасширяющая лента', 'value_cell': 'D60',

     'kind': 'variable', 'variable_key': 'termo_tape', 'group': 'Сборщику/упаковщику'},

    {'row': 61, 'label_cell': 'B61', 'default_label': 'Вытяжные заклепки (у сборщика)', 'value_cell': 'C61',

     'kind': 'variable', 'variable_key': 'zaklepki_assembler_qty', 'group': 'Сборщику/упаковщику'},

    {'row': 63, 'label_cell': 'B63', 'default_label': 'Упаковка', 'value_cell': None,

     'kind': 'auto', 'group': 'Сборщику/упаковщику'},

]



# Порядок разделов — ровно как в напечатанном наряде сверху вниз (названия

# групп выше совпадают с реальными заголовками блоков в документе, см.

# шапку/"Наличник"/"Остекление двери"/"Участок склейки"/"Сварщику"/"Маляру"/

# "Сборщику/упаковщику") — 2026-10-29, решение пользователя: «макет, который

# визуально будет повторять наряд печатный».

NARYAD_SECTION_ORDER = ['Шапка', 'Наличник', 'Остекление двери', 'Участок склейки',

                        'Сварщику', 'Маляру', 'Сборщику/упаковщику']





_EMU_PER_PX = 9525

_DEFAULT_COL_WIDTH_PX = 64   # ~8.43 символа — дефолт Excel, если ширина колонки не задана явно

_DEFAULT_ROW_HEIGHT_PX = 20  # 15pt — дефолт Excel, если высота строки не задана явно





def _col_width_px(ws, col_idx):

    letter = get_column_letter(col_idx)

    dim = ws.column_dimensions.get(letter) if hasattr(ws.column_dimensions, 'get') else None

    width = dim.width if dim and dim.width else None

    return round(width * 7 + 5) if width else _DEFAULT_COL_WIDTH_PX





def _row_height_px(ws, row_idx):

    dim = ws.row_dimensions.get(row_idx) if hasattr(ws.row_dimensions, 'get') else None

    height = dim.height if dim and dim.height else None

    return round(height * 96 / 72) if height else _DEFAULT_ROW_HEIGHT_PX





def _cell_bounds_px(ws, cell_ref):

    """(left_px, top_px, width_px, height_px) целевой ячейки — считает от

    суммы ширин/высот ВСЕХ предыдущих колонок/строк (включая дефолтные, там

    где явная ширина/высота в шаблоне не задана)."""

    col, row = _split_ref(cell_ref)

    col_idx = column_index_from_string(col)

    left = sum(_col_width_px(ws, c) for c in range(1, col_idx))

    top = sum(_row_height_px(ws, r) for r in range(1, row))

    return left, top, _col_width_px(ws, col_idx), _row_height_px(ws, row)





def _center_image_in_cell(ws, xl_img, cell_ref, img_w_px=None, img_h_px=None):

    """Центрирует картинку xl_img внутри границ ячейки cell_ref (ссылка уже

    должна быть в ИТОГОВЫХ координатах — после применения сдвигов от вставки

    строк, если они есть). Выставляет абсолютный якорь (EMU) — не зависит от

    того, какая позиция была у картинки в самом файле шаблона. Если

    img_w_px/img_h_px не заданы — берёт текущий размер картинки из её

    СОБСТВЕННОГО якоря (используется для уже вставленных в шаблон картинок,

    напр. opening-схемы — меняем только позицию, не размер)."""

    if img_w_px is None or img_h_px is None:

        ext = xl_img.anchor.ext

        img_w_px = round(ext.cx / _EMU_PER_PX)

        img_h_px = round(ext.cy / _EMU_PER_PX)

    left, top, cell_w, cell_h = _cell_bounds_px(ws, cell_ref)

    x = left + max(0, (cell_w - img_w_px) // 2)

    y = top + max(0, (cell_h - img_h_px) // 2)

    xl_img.anchor = AbsoluteAnchor(

        pos=XDRPoint2D(x * _EMU_PER_PX, y * _EMU_PER_PX),

        ext=XDRPositiveSize2D(img_w_px * _EMU_PER_PX, img_h_px * _EMU_PER_PX),

    )





def _apply_template_bindings(ws, bindings, context):

    """bindings — [{'cell_ref', 'variable_key', 'prefix', 'suffix', 'active'}, ...]

    (из naryad_data['template_bindings'], см. database.get_naryad_template_bindings).

    context — объединённый {**params, **auto}. Пустая ссылка/переменная/

    значение — ячейка не трогается (не затираем существующее пустым)."""

    for b in (bindings or []):

        if not b.get('active', True):

            continue

        cell_ref = (b.get('cell_ref') or '').strip()

        var_key = b.get('variable_key')

        if not cell_ref or not var_key:

            continue

        value = context.get(var_key)

        if value is None or value == '':

            continue

        prefix = b.get('prefix') or ''

        suffix = b.get('suffix') or ''

        ws[cell_ref] = f"{prefix}{value}{suffix}"





# ============================================================================

# ГЕНЕРАЦИЯ НАРЯДА-ЗАКАЗА

# ============================================================================



def generate_naryad_excel(naryad_data, output_filename=None):

    if not os.path.exists(OUTPUT_DIR):

        os.makedirs(OUTPUT_DIR)



    if output_filename is None:

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        output_filename = f"Наряд_{naryad_data.get('invoice', '001')}_{timestamp}.xlsx"



    output_path = os.path.join(OUTPUT_DIR, output_filename)



    params = naryad_data.get('params') or (naryad_data if ('width' in naryad_data or 'height' in naryad_data) else {})

    editable = naryad_data.get('editable', {})

    auto = get_auto_params(params)

    for key, value in editable.items():



        if value is not None and value != '':



            auto[key] = value



    # Правка редактора по старому имени заклёпок должна действовать и на новое

    # (и наоборот) — иначе ячейка наряда не изменится.

    if editable.get('zaklepki_malyar_qty') not in (None, '') and editable.get('zaklepki_painter_qty') in (None, ''):

        auto['zaklepki_painter_qty'] = editable['zaklepki_malyar_qty']

    if editable.get('zaklepki_sborka_qty') not in (None, '') and editable.get('zaklepki_assembler_qty') in (None, ''):

        auto['zaklepki_assembler_qty'] = editable['zaklepki_sborka_qty']

    auto['zaklepki_malyar_qty'] = auto.get('zaklepki_painter_qty')

    auto['zaklepki_sborka_qty'] = auto.get('zaklepki_assembler_qty')



    wb = load_workbook(TEMPLATE_PATH)

    ws = wb[SHEET_NAME] if SHEET_NAME in wb.sheetnames else wb.active



    # 2026-10-29 — редактор шаблона наряда (решение пользователя): вставки

    # строк применяются САМЫМИ ПЕРВЫМИ, до всей остальной логики, затем лист

    # оборачивается в _ShiftedSheet — вся логика ниже (унаследованная, писана

    # через ws[ref]/ws.merge_cells/ws.add_image) продолжает работать как

    # есть, без единой правки, независимо от того, вставлены строки или нет.

    row_inserts = naryad_data.get('template_rows') or []

    shift_fn = _apply_row_inserts(ws, row_inserts, context={**params, **auto})

    real_ws = ws

    ws = _ShiftedSheet(real_ws, shift_fn)



    for ref in JUNK_CELLS:

        ws[ref] = None



    # --- Картинка открывания: оставляем только подходящую под сторону+позиционирование ---

    # 2026-10-28 — решение пользователя: картинка «привязана не к центру окна,

    # в котором она располагаться должна». Раньше ЛЮБАЯ из 4 картинок

    # (idx 0..3 — Правая стандарт/во внутрь, Левая во внутрь/стандарт) при

    # сохранении насильно переносилась на позицию/размер картинки idx0

    # («Правая стандарт», (571,494)px) — т.е. 3 из 4 вариантов ВСЕГДА

    # получали чужую позицию. По факту в шаблоне у «правых» (idx 0,1, x≈571-

    # 573px) и «левых» (idx 2,3, x≈854-864px) картинок своё, РАЗНОЕ исходное

    # место — это не случайный сдвиг при копировании, а то, где их

    # изначально разместили в шаблоне под свой конкретный случай. Теперь —

    # оставляем картинку на её СОБСТВЕННОМ исходном месте (ничего не

    # переносим), просто удаляем 3 неиспользуемые.

    side = params.get('opening_side', 'right')

    position = 'inner' if params.get('opening', 'outer') == 'inner' else 'outer'

    keep_idx = _OPENING_IMAGE_INDEX.get((side, position))

    template_images = naryad_data.get('template_images') or {}

    if keep_idx is not None and len(ws._images) > keep_idx:

        kept_img = ws._images[keep_idx]

        ws._images = [kept_img]

        # 2026-10-29 — решение пользователя («открывание — это ячейка E20»):

        # если привязка настроена в редакторе, картинка центрируется в

        # указанной ячейке (пересчитывается заново от итоговых координат

        # ячейки) ВМЕСТО того, чтобы полагаться на зашитую в файл позицию —

        # устраняет класс багов, который уже дважды был найден вручную в

        # этой сессии (позиция «привязана не к центру окна»).

        opening_binding = template_images.get('opening_scheme')

        if opening_binding and opening_binding.get('active') and opening_binding.get('cell_ref'):

            final_ref = ws.resolve(opening_binding['cell_ref'])

            _center_image_in_cell(real_ws, kept_img, final_ref)

        else:

            # Центрирование строго по центру выделенного окна F21:J27 (left=545, top=485, w=531, h=180)

            shift_rows_before_21 = sum(r['count'] for r in shift_fn.inserts if r['after_row'] < 21)

            shift_y_open = sum(_row_height_px(real_ws, r) for r in range(21, 21 + shift_rows_before_21)) if shift_rows_before_21 else 0

            ext = kept_img.anchor.ext

            img_w = round(ext.cx / _EMU_PER_PX)

            img_h = round(ext.cy / _EMU_PER_PX)

            win_left = 545

            win_top = 485 + shift_y_open

            win_w = 531

            win_h = 180

            x_open = win_left + max(0, (win_w - img_w) // 2)

            y_open = win_top + max(0, (win_h - img_h) // 2)

            kept_img.anchor = AbsoluteAnchor(

                pos=XDRPoint2D(x_open * _EMU_PER_PX, y_open * _EMU_PER_PX),

                ext=XDRPositiveSize2D(img_w * _EMU_PER_PX, img_h * _EMU_PER_PX),

            )



    # Фрамуга не открывается — схема открывания в наряде не нужна.
    if _is_framuga(params):
        ws._images = []

    # --- Схема полотна ---

    scheme_image = naryad_data.get('scheme_image')

    if scheme_image is not None:

        # Выделенное окно B5:E17: left=39px, top=116px, width=506px, height=286px

        win_w, win_h = 506, 286

        pad = 10

        max_w, max_h = win_w - 2 * pad, win_h - 2 * pad

        scale = min(max_w / max(1, scheme_image.width), max_h / max(1, scheme_image.height))

        target_w = max(1, round(scheme_image.width * scale))

        target_h = max(1, round(scheme_image.height * scale))

        resized = scheme_image.resize((target_w, target_h))

        buf = io.BytesIO()

        resized.save(buf, format='PNG')

        buf.seek(0)

        xl_img = XLImage(buf)



        leaf_binding = template_images.get('leaf_scheme')

        if leaf_binding and leaf_binding.get('active') and leaf_binding.get('cell_ref'):

            final_ref = ws.resolve(leaf_binding['cell_ref'])

            _center_image_in_cell(real_ws, xl_img, final_ref, target_w, target_h)

        else:

            shift_rows_before = sum(r['count'] for r in shift_fn.inserts if r['after_row'] < 5)

            shift_y_px = sum(_row_height_px(real_ws, r) for r in range(5, 5 + shift_rows_before)) if shift_rows_before else 0

            x_px = 39 + max(0, (win_w - target_w) // 2)

            y_px = 116 + shift_y_px + max(0, (win_h - target_h) // 2)

            xl_img.anchor = AbsoluteAnchor(

                pos=XDRPoint2D(x_px * _EMU_PER_PX, y_px * _EMU_PER_PX),

                ext=XDRPositiveSize2D(target_w * _EMU_PER_PX, target_h * _EMU_PER_PX),

            )

        real_ws.add_image(xl_img)



    panels = params.get('panels', 1)

    door_type = params.get('door_type', 'ei60')



    # --- Шапка (строка 3) ---

    # F3: номер текущей двери / всего дверей в КП (например, 1/100)

    # H3: номер текущей двери / кол-во таких дверей (например, 1/10)

    ws['B3'] = auto.get('door_type_text', '')

    ws['C3'] = naryad_data.get('ship_date', '')

    ws['D3'] = naryad_data.get('invoice', '')

    ws['F3'] = naryad_data.get('f3_door_number') or naryad_data.get('order_qty', '1/1')

    ws['H3'] = naryad_data.get('h3_door_number') or naryad_data.get('item_qty', '1/1')

    # 2026-10-28: сверка с реальным наядом — значения строки 3 жирные, 14пт

    # (у пустой заготовки шаблона часть этих ячеек были мелкие/не жирные).

    for _ref in ('B3', 'C3', 'D3', 'F3', 'H3'):

        _ensure_font(ws, _ref, bold=True, size=14)



    # --- Толщина полотна (строка 4) --- 2026-10-25: раньше статика «63 мм»

    # из шаблона, независимо от реального params['leaf_depth'] (63/53).

    ws['B4'] = f"Толщина полотна                                        {auto.get('leaf_depth', 63)} мм"



    # --- Наличник / ОБН (строки 6-9) ---

    has_nizhnik = params.get('has_nizhnik', False)

    with_nalichnik = params.get('with_nalichnik', True)

    if not with_nalichnik:

        obn_type = 'none'

    elif params.get('opening', 'outer') == 'inner':

        obn_type = 'pritvor'

    else:

        obn_type = 'standard'

    _highlight(ws, 'F7', obn_type == 'standard')

    _highlight(ws, 'F8', obn_type == 'pritvor')

    _highlight(ws, 'F9', obn_type == 'none')

    if with_nalichnik:

        width_row = 7 if obn_type == 'standard' else 8

        ws[f'G{width_row}'] = params.get('nalichnik_width_zamkovaya', 60)

        ws[f'H{width_row}'] = params.get('nalichnik_width_verhniy', 60)

        ws[f'I{width_row}'] = params.get('nalichnik_width_petlevaya', 60)

        if has_nizhnik:

            ws[f'J{width_row}'] = params.get('nalichnik_width_nizhniy', 60)

        else:

            ws[f'J{width_row}'] = None

        # 2026-10-28: сверка с реальным наядом — размеры наличника жирные, 14пт.

        for _col in ('G', 'H', 'I', 'J'):

            _ensure_font(ws, f'{_col}{width_row}', bold=True, size=14)

        if obn_type == 'pritvor':
            # На внутреннем открывании маркируем стороны, где размер ОБН задан.
            # В этой строке цеху нужен признак наличия, не размер детали.
            _side_widths = (
                ('G', 'nalichnik_width_zamkovaya'),
                ('H', 'nalichnik_width_verhniy'),
                ('I', 'nalichnik_width_petlevaya'),
                ('J', 'nalichnik_width_nizhniy'),
            )
            for _col, _key in _side_widths:
                if _col == 'J' and not has_nizhnik:
                    ws[f'{_col}8'] = None
                    continue
                _value = params.get(_key, 60)
                ws[f'{_col}8'] = 'ДА' if float(_value or 0) > 0 else None
                if ws[f'{_col}8'] is not None:
                    _ensure_font(ws, f'{_col}8', bold=True, size=14)

    else:
        # Отдельная строка базового исполнения: без ОБН по всем сторонам.
        for _col in ('G', 'H', 'I', 'J'):
            ws[f'{_col}9'] = 'ДА'
            _ensure_font(ws, f'{_col}9', bold=True, size=14)



    # --- Порог (строка 10) --- 2026-10-28: «Порог» и «Профиль порога» слиты

    # в один список (threshold) — профиль больше не отдельное поле.

    threshold = params.get('threshold', 'standard')

    # Название порога — из справочника калькулятора calc.THRESHOLD_LABELS (прямая

    # зависимость: новый вид порога в калькуляторе сам попадает в наряд). Раньше

    # наряд знал только 4 старых кода ('low', 'low_14', ...), а актуальные

    # (low_14mm, prep_1p, prep_2p) молча показывал как «23/39,2 Стандарт».

    # Старые коды оставлены только для совместимости с древними записями.

    profile_text = _threshold_text(threshold)

    ws['G10'] = profile_text

    # 2026-10-28: сверка с реальным наядом — жирный, 12пт (не 14, как у

    # соседних «ответных» ячеек — именно так в образце).

    _ensure_font(ws, 'G10', bold=True, size=12)



    # --- Подготовка под доводчик, в коробе (строка 12) ---
    has_closer = params.get('closer', 'none') not in ('none', '', None)
    _pick(ws, 'H12', 'J12', auto.get('prep_closer_box_on', False))



    # --- Анк. отверстия (строка 13) --- 2026-10-29: раньше auto['anker_holes']

    # считался, но НИГДЕ не писался (мёртвый код) — строка оставалась

    # статикой из шаблона. Решение пользователя: «анкерные отверстия =

    # заглушки» — объединены в один пункт «База изделия», одна галочка

    # (zaglushki_anker) гейтит и эту строку, и «Заглушки анкерные» (C57).

    _anker_on = auto.get('zaglushki_anker_on', True)

    for _ref in ('G13', 'I13'):

        ws[_ref] = 'ДА' if _anker_on else None



    # --- Остекление (строки 14-20) ---

    has_g1 = bool(auto.get('has_glazing'))

    has_g2 = bool(auto.get('has_glazing2'))



    if has_g1:

        # Позиционирование рамки рабочей створки (петлевая / притворная)

        _pos = params.get('frame_position', 'petlevaya')

        _pick(ws, 'H15', 'J15', _pos != 'pritvornaya')



        # Тип рамки — название позиции из справочника калькулятора (оцинковка

        # уже в самой подписи) вместо «объемная/плоская» без цинка. Для

        # двупольной доп. створки — в той же строке.

        _frame_txt = f"Тип рамки : {auto.get('frame_label', '')}"

        if has_g2 and auto.get('frame2_label'):

            _frame_txt += f" | доп. ств.: {auto['frame2_label']}"

        ws['F16'] = _frame_txt

        ws['H16'] = None

        ws['J16'] = None



        # Название остекления — из справочника калькулятора, с количеством

        # (glazing_qty раньше в наряд не попадал).

        _g1_txt = f"Тип стекла (раб ст): {auto.get('glass_name', '')}"

        if auto.get('glazing_qty', 1) > 1:

            _g1_txt += f" ×{auto['glazing_qty']} шт."

        ws['F18'] = _g1_txt

        _wrap_cell(ws, 'F18')



        ws['G18'] = f"ф-ла: {auto.get('glass_formula', '')}"

        ws['I18'] = f"в {auto.get('glass_h', '')}"

        ws['J18'] = f"ш {auto.get('glass_w', '')}"

        ws['G20'] = auto.get('glass_anchor_text', '')



    else:



        ws['F15'] = None

        ws['H15'] = None

        ws['J15'] = None

        if has_g2 and auto.get('frame2_label'):

            ws['F16'] = f"Тип рамки : доп. ств.: {auto['frame2_label']}"

        else:

            ws['F16'] = None

        ws['H16'] = None

        ws['J16'] = None

        ws['F18'] = None

        ws['G18'] = None

        ws['I18'] = None

        ws['J18'] = None

        ws['G20'] = None



    if has_g2:



        _g2_txt = f"Тип стекла (доп ст): {auto.get('glass2_name', '')}"

        if auto.get('glazing2_qty', 1) > 1:

            _g2_txt += f" ×{auto['glazing2_qty']} шт."

        ws['F19'] = _g2_txt

        _wrap_cell(ws, 'F19')



        ws['G19'] = f"ф-ла: {auto.get('glass2_formula', '')}"

        ws['I19'] = f"в {auto.get('glass2_h', '')}"

        ws['J19'] = f"ш {auto.get('glass2_w', '')}"

        ws['I20'] = auto.get('glass2_anchor_text', '')



    else:



        ws['F19'] = None

        ws['G19'] = None

        ws['I19'] = None

        ws['J19'] = None

        ws['I20'] = None



    # Дополнительная рамка (строка 17) — раньше сюда попадал тип рамки ВТОРОЙ

    # створки, а has_extra_frame / extra_frame / has_extra_frame2 / extra_frame2

    # не попадали в наряд вовсе. Теперь строка заполняется по своему назначению,

    # названия — из calc.FRAME_LABELS.

    _extra_bits = []

    if auto.get('extra_frame_on'):

        _extra_bits.append(f"раб. ств. — {auto.get('extra_frame_label', '')}")

    if auto.get('extra_frame2_on'):

        _extra_bits.append(f"доп. ств. — {auto.get('extra_frame2_label', '')}")

    if _extra_bits:

        ws['F17'] = "Дополнительная рамка: " + "; ".join(_extra_bits)

        _wrap_cell(ws, 'F17', chars_per_line=34)

    else:

        ws['F17'] = None

    ws['H17'] = None

    ws['J17'] = None



    if not has_g1 and not has_g2:

        ws['F14'] = 'Остекление двери: НЕТ'

        ws['F20'] = None



    # --- Сторона открывания (строки 18-19) ---

    # C18 = ЛЕВАЯ, D18 = ПРАВАЯ — признак берётся из opening_side.

    # 2026-12-15: раньше здесь стоял opening (наружу/внутрь), а в строке 26 —

    # opening_side, из-за чего сторона и позиционирование были перепутаны.

    _pick(ws, 'C18', 'D18', params.get('opening_side', 'right') == 'left')



    # --- Толщина металла (строка 21) ---

    box_t = params.get('box_metal_thickness') or params.get('metal_thickness', 1.2)

    leaf_t = params.get('leaf_metal_thickness') or params.get('metal_thickness', 1.2)

    ws['B21'] = f"короб (мм)- {box_t}"

    ws['C21'] = f"полотно (мм)- {leaf_t}"

    ws['D21'] = f"внутр (мм)- {leaf_t}"



    # --- Участок склейки (строки 26-30) ---

    # C26 = наружное, D26 = внутреннее — признак берётся из opening.

    _pick(ws, 'C26', 'D26', params.get('opening', 'outer') == 'outer')

    # 2026-10-28: сверка с реальным наядом — «наружное»/«внутреннее» жирным

    # (заготовка шаблона была не жирной); на обеих ячейках — чтобы была верной

    # независимо от того, какая из двух реально содержит значение.

    _ensure_font(ws, 'C26', bold=True)

    _ensure_font(ws, 'D26', bold=True)

    # Плотность минплиты — пишем явно (в шаблоне статика «-90» / «-125»). Раньше
    # при отсутствии утеплителя (однолистовая) в наряде всё равно оставалось
    # «Плотность мин плиты -125» из шаблона.
    _mp_density = int(auto.get('minplita_density') or 0)
    if _mp_density and _mp_density == calc.MINPLITA_DPM:
        ws['C27'] = f"Высота мин плиты (мм) - {calc.MINPLITA_HEIGHT_MM}"
        ws['D27'] = None
        ws['D28'] = f"Плотность мин плиты (кг/м3) -{_mp_density}"
    elif _mp_density:
        ws['C27'] = f"Высота мин плиты (мм) - {calc.MINPLITA_HEIGHT_MM}"
        ws['D27'] = f"Плотность мин плиты (кг/м3) -{_mp_density}"
        ws['D28'] = None
    else:
        ws['C27'] = None
        ws['D27'] = None
        ws['D28'] = None

    # Усиление под доводчик — базовая комплектация полотна, идёт всегда
    _highlight(ws, 'C29', auto.get('prep_closer_weld_on', True))

    _pick(ws, 'C30', 'D30', auto.get('has_glazing', False))



    # --- Сварщику (строки 33-36) ---

    # Доп. петли (params['extra_hinges']) — 2026-10-25: раньше не попадали в

    # наряд, сварщик видел только автоматический расчёт по формуле.

    _extra_h = auto.get('extra_hinges', 0)

    if panels == 1:

        _total_h = auto.get('hinges_1p', 0) + _extra_h

        _append(ws, 'D33', str(_total_h) + (f" (+{_extra_h} доп.)" if _extra_h else ""))

    else:

        _total_main = auto.get('hinges_2p_main', 0) + _extra_h

        _append(ws, 'C34', str(_total_main) + (f" (+{_extra_h} доп.)" if _extra_h else ""))

        _append(ws, 'D34', str(auto.get('hinges_2p_add', 0)))

    # Подготовка под доводчик — только при выборе доводчика или опции подготовки
    _pick(ws, 'C35', 'D35', auto.get('prep_closer_box_on', False))

    # «Утепление коробки» — 2026-10-25: раньше зависело ТОЛЬКО от наличия

    # минплиты, игнорируя свою собственную галочку в «База изделия»

    # (uteplenie_korobki) — теперь учитывает оба условия.

    _pick(ws, 'C36', 'D36', auto.get('minplita_density', 0) > 0 and auto.get('uteplenie_korobki_on', True))



    # --- Маляру (строки 40-41) ---

    # diff_colors (короб/полотно разные цвета) — 2026-10-25: раньше D40

    # показывал только ОДИН RAL, маляр не узнал бы о втором цвете короба.

    if auto.get('diff_colors_on'):

        ws['D40'] = f"короб {auto.get('box_ral', auto.get('ral'))} / полотно {auto.get('leaf_ral', auto.get('ral'))}"

    else:

        ws['D40'] = auto.get('ral', '7035')

    ws['D41'] = auto.get('paint_type', 'шагрень')

    # Оцинковка — раньше нигде не попадала в наряд. Один флажок на весь

    # металл (полотно+короб вместе, см. запись 2026-10-25).

    if auto.get('galvanized_steel_on'):

        _append(ws, 'D41', " (оцинковка)")

    # 2026-10-28: сверка с реальным наядом — RAL и тип покрытия жирные, 14пт.

    _ensure_font(ws, 'D40', bold=True, size=14)

    _ensure_font(ws, 'D41', bold=True, size=14)



    # --- Монтажные уши (строка 42) --- 2026-10-25: размер теперь из

    # params['montaj_ushi_size_mm'] (редактируемое поле «База изделия»),

    # раньше была зашита статика «150 мм» независимо от ввода. 2026-10-29:

    # раньше писалось ВСЕГДА (кроме tech_single), независимо от галочки

    # «Монтажные уши» в «База изделия» — теперь учитывает её тоже.

    if door_type == 'tech_single' or not auto.get('montaj_ushi_on', True):

        ws['B42'] = None

        ws['C42'] = None

    else:

        ws['C42'] = f"{params.get('montaj_ushi_size_mm', 150)} мм"



    # --- Вытяжные заклёпки у маляра (строка 43) --- 2026-10-29: раньше эта

    # ячейка в принципе никогда не заполнялась кодом — в выгруженном наряде

    # оставался статичный текст «8 шт» из исходного примера-шаблона, ОДИН И

    # ТОТ ЖЕ для любой двери. Теперь — редактируемое поле (по умолчанию то

    # же «8», как в реальном примере), гейтится галочкой «Вытяжные заклёпки».

    if auto.get('zaklepki_on', True):

        ws['D43'] = f"{auto.get('zaklepki_painter_qty', 8)} шт"

    else:

        ws['D43'] = None



    # --- Сборщику/упаковщику (строки 47-63) ---

    ws['C47'] = auto.get('lock', '')

    ws['C48'] = auto.get('handle', '')



    # Цилиндр — 2026-10-24: отдельный раздел calc.CYLINDER_LABELS (решение

    # пользователя), заменил старые no_cylinder/standalone_cylinder.

    # Название — из справочника калькулятора, без цены. Неизвестный код раньше

    # молча подменялся «Ключ/ключ 40*40» — теперь виден как есть.

    _cyl_code = params.get('cylinder', 'kl_kl_40_40')

    ws['C49'] = auto.get('cylinder') or _cyl_code

    # 2026-10-28: сверка с реальным наядом — названия замка/ручки/цилиндра

    # НЕ жирные, 12пт (заготовка шаблона была мельче, 10пт).

    for _ref in ('C47', 'C48', 'C49'):

        _ensure_font(ws, _ref, size=12)



    # Накладка низ/верх (stainless_threshold) — 2026-10-25: строка B50 в

    # шаблоне существовала, но код её никогда не заполнял.

    ws['C50'] = 'ДА' if auto.get('stainless_threshold_on') else 'НЕТ'



    # Доп. замок (название+цена вручную) — 2026-10-24/25: строка B51 в

    # шаблоне существовала, но код её никогда не заполнял.

    ws['C51'] = auto.get('additional_lock_text', '') if auto.get('additional_lock_on') else 'НЕТ'



    # Вент. решётки — 2026-10-25: шаблонная подпись B52 была «Цилиндр»

    # (дубль смысла с B49), но под неё ничего подходящего не было отведено —

    # переименовываем ТОЛЬКО в сгенерированном файле (сам шаблон не трогаем),

    # чтобы не путать сборщика: это вент. решётка, не второй цилиндр.

    ws['B52'] = 'Вент. решётка'

    vent_count = params.get('vent_grilles', 0)

    if vent_count > 0:

        pos_b = params.get('vent_pos_bottom_mm', '')

        pos_str = f", от низа {pos_b} мм" if pos_b else ""

        # Название решётки — из справочника калькулятора calc.GRILLE_LUKE_LABELS.

        _vg_code = params.get('vent_grille_type') or ('vent_nonstand' if params.get('vent_nonstand') else 'vent_standart')

        _vg_name = _clean_label(calc.GRILLE_LUKE_LABELS.get(_vg_code, _vg_code))

        _vg_size = (f" {params.get('vent_width_mm', 0)}×{params.get('vent_height_mm', 0)} мм"

                    if _vg_code == 'vent_nonstand' else '')

        ws['C52'] = f"{_vg_name}{_vg_size}{pos_str} ({vent_count} шт.)"

    else:

        ws['C52'] = 'НЕТ'



    if auto.get('auto_threshold') == 'ДА':

        ws['C53'] = 'ДА'

    # Доводчик — 2026-10-25: раньше только «ДА» (не видно, какой именно —

    # навесной/врезной/подготовка — разные операции для сборщика).

    if has_closer:

        _closer_txt = auto.get('closer_type_text') or 'ДА'

        if auto.get('closer2_on'):

            _closer_txt += f" + доп. ств.: {auto.get('closer2_type_text') or 'ДА'}"

        ws['C54'] = _closer_txt

    # Противосъёмы — 2026-10-25: раньше ЗАВИСЕЛО ТОЛЬКО от кол-ва полотен,

    # полностью игнорируя галочку «Противосъёмы» в «База изделия»

    # (auto['antisjem']/['antisjem_qty'] считались, но не использовались —

    # мёртвый код). Теперь правильно учитывает и то, и то.

    # Строка 11 «Противосъемы» (J11) — раньше оставалась статикой «ДА» из шаблона
    # даже при ВЫКЛЮЧЕННОЙ опции (строка 55 при этом очищалась) — противоречие
    # в самом наряде. Теперь значение совпадает с опцией «База изделия».
    ws['J11'] = auto.get('antisjem') or 'НЕТ'

    if auto.get('antisjem_on', True):

        # Текст пишем явно, с количеством из расчёта (2 шт. однопольная / 4 шт.
        # двупольная) — в шаблоне статика «однопольная - 2шт» / «двупольная - 4шт»
        # без пробела, а при выключенной галочке ячейки просто очищались.
        _as_qty = auto.get('antisjem_qty') or (2 if panels == 1 else 4)
        ws['C55'] = f"однопольная - {_as_qty} шт" if panels == 1 else None
        ws['D55'] = f"двупольная - {_as_qty} шт" if panels != 1 else None

    else:

        ws['C55'] = None

        ws['D55'] = None

    # Ответная планка из нержавейки — 2026-10-25: раньше зависело ТОЛЬКО от

    # door_type (tech_single/не), игнорируя свою галочку otvetnaya_planka.

    _pick(ws, 'C56', 'D56', door_type != 'tech_single' and auto.get('otvetnaya_planka_on', True))

    # Заглушки анкерные / контуры уплотнения — 2026-10-25: редактируемые поля

    # «База изделия» (zaglushki_anker_qty/kontur_polotno_profile/

    # kontur_korobka_profile), раньше шаблон показывал статику «6 шт»/

    # «1 шт 12*10»/«1 шт 9*8» независимо от ввода. 2026-10-29: раньше

    # писалось ВСЕГДА, независимо от своей галочки «База изделия» — теперь

    # учитывает её тоже (как уже сделано для противосъёмов/ответной планки).

    ws['C57'] = f"{params.get('zaglushki_anker_qty', 6)} шт" if auto.get('zaglushki_anker_on', True) else None

    ws['C58'] = f"1 шт {params.get('kontur_polotno_profile', 'D-12×10')}" if auto.get('kontur_polotno_on', True) else None

    ws['C59'] = f"1 шт {params.get('kontur_korobka_profile', 'D-9×8')}" if auto.get('kontur_korobka_on', True) else None

    _pick(ws, 'D60', 'E60', auto.get('termo_tape') == 'ДА')

    # --- Вытяжные заклёпки у сборщика (строка 61) --- 2026-10-29: как и D43

    # (у маляра), эта ячейка раньше НИКОГДА не заполнялась кодом — оставался

    # статичный «2 шт» из исходного примера-шаблона независимо от двери.

    if auto.get('zaklepki_on', True):

        ws['C61'] = f"{auto.get('zaklepki_assembler_qty', 2)} шт"

    else:

        ws['C61'] = None

    ws['C62'] = naryad_data.get('shilda_num', '')

    # 2026-10-28: сверка с реальным наядом — номер шильды жирный, 14пт.

    _ensure_font(ws, 'C62', bold=True, size=14)

    _pack_bits = []

    if params.get('nonstand_packaging'):

        _pack_bits.append('негабарит')

    if auto.get('stretch_film_on'):

        _pack_bits.append('стретч-плёнка')

    ws['C63'] = ', '.join(_pack_bits) if _pack_bits else 'стандарт'



    # --- Примечание и Дополнительные позиции (строки 66-68) ---

    custom_extras = params.get('custom_extras', [])

    extras_formatted = []

    if custom_extras:

        for e in custom_extras:

            name = e.get('name', 'Доп. позиция')

            qty = e.get('qty', 1)

            extras_formatted.append(f"• {name}" + (f" ({qty} шт.)" if qty > 1 else ""))

    

    # Конструктивные элементы без своей ячейки в шаблоне — 2026-10-25: раньше

    # вообще не попадали в наряд (рабочая створка, добор, отбойник, лючки,

    # фрамуга, короб разборный/расширенный). Решение пользователя: «наряд

    # должен иметь 100% информации» — кладём отдельным явным блоком в

    # примечание, так гарантированно не потеряется, даже если для конкретной

    # позиции в печатной форме нет выделенной строки.

    construct_bits = []

    if panels == 2 and auto.get('working_leaf_width'):

        construct_bits.append(f"Ширина рабочей створки: {auto['working_leaf_width']} мм")

    if auto.get('dobor_on'):

        _dobor_txt = f"Добор: {auto['dobor_mm']} мм"

        _dobor_tags = []

        if auto.get('dobor_zinc'):

            _dobor_tags.append('оцинк.')

        if auto.get('dobor_nonstand'):

            _dobor_tags.append('нестандарт')

        if _dobor_tags:

            _dobor_txt += f" ({', '.join(_dobor_tags)})"

        construct_bits.append(_dobor_txt)

    if auto.get('bumper_on'):

        construct_bits.append(f"Отбойник (нержавейка): {auto['bumper_text']}")

    if auto.get('leaf_lukes_qty', 0) > 0:

        _luke_txt = f"Лючки в полотне: {auto['leaf_lukes_qty']} шт."

        _lw, _lh = params.get('luke_width_mm'), params.get('luke_height_mm')

        if _lw and _lh:

            _luke_txt += f" {_lw}×{_lh} мм"

        construct_bits.append(_luke_txt)

    if auto.get('framuga_on'):

        _framuga_txt = f"Фрамуга над дверью: {auto['framuga_text']}"

        if auto.get('framuga_size'):

            _framuga_txt += f", {auto['framuga_size']}"

        construct_bits.append(_framuga_txt)

    _extra_sols = set(params.get('extra_solutions') or [])
    if auto.get('disassemblable_box_on'):
        construct_bits.append("Короб: разборный (болтовое соединение)")
    if auto.get('extended_box_on'):
        construct_bits.append("Короб: расширенный")

    # Количество доп. решения — как в калькуляторе (calculator.py: 2 шт. только

    # для двупольной при extra_solutions_qty[key] == 2); раньше не переносилось.

    _sol_qty_map = params.get('extra_solutions_qty') or {}

    for sol_key in _extra_sols:

        if sol_key in ('disassemblable_box', 'extended_box', 'stretch_film', 'stretch_wrap', 'nonstand_packaging', 'oversize_packaging'):

            continue

        sol_def = getattr(calc, 'EXTRA_SOLUTIONS', {}).get(sol_key)

        if sol_def:

            _sol_name = sol_def.get('name', sol_key)

            try:

                _sol_qty = 2 if (panels == 2 and int(_sol_qty_map.get(sol_key, 1) or 1) == 2) else 1

            except (TypeError, ValueError):

                _sol_qty = 1

            construct_bits.append(_sol_name + (f" ({_sol_qty} шт.)" if _sol_qty > 1 else ''))



    if has_g2 and auto.get('frame2_position_text'):

        construct_bits.append(f"Позиционирование рамки доп. створки: {auto['frame2_position_text']}")



    if auto.get('nalichnik_zinc_on') and params.get('with_nalichnik', True):

        construct_bits.append("Наличник: оцинкованный")



    notes = naryad_data.get('notes', '')

    combined_notes_parts = []

    if notes:

        combined_notes_parts.append(notes)

    if extras_formatted:

        combined_notes_parts.append("Дополнительные позиции:\n" + "\n".join(extras_formatted))

    if construct_bits:

        combined_notes_parts.append("Конструктив:\n" + "\n".join(f"• {b}" for b in construct_bits))

    # Базовая комплектация — что ставить и (важнее) чего НЕ ставить

    if auto.get('base_included'):

        combined_notes_parts.append("Базовая комплектация: " + ", ".join(auto['base_included']))

    if auto.get('base_excluded'):

        combined_notes_parts.append("⚠ НЕ входит: " + ", ".join(auto['base_excluded']))



    if combined_notes_parts:

        final_notes = "\n\n".join(combined_notes_parts)

        ws.merge_cells('B66:J68')

        ws['B66'] = final_notes



    # --- Привязки редактора шаблона (ячейка -> переменная) — ПОСЛЕДНИЙ шаг,

    # после всей "боевой" логики выше, чтобы можно было переопределить

    # любую уже заполненную ячейку, а не только пустые. ---

    # --- Фрамуга: в наряде нет стороны открывания, позиционирования, фурнитуры и петель ---
    if _is_framuga(params):
        for _ref in ('B18', 'C18', 'D18',                     # сторона открывания
                     'B26', 'C26', 'D26',                     # позиционирование
                     'B33', 'D33', 'B34', 'C34', 'D34',       # петли
                     'B35', 'C35', 'D35',                     # подготовка под доводчик
                     'B47', 'C47', 'E47',                     # замок
                     'B48', 'C48', 'E48',                     # ручка
                     'B49', 'C49', 'E49',                     # цилиндр
                     'B50', 'C50',                            # накладка на порог
                     'B51', 'C51',                            # доп. замок
                     'B53', 'C53',                            # автопорог
                     'B54', 'C54',                            # доводчик
                     'F11', 'J11', 'B55', 'C55', 'D55',       # противосъёмы
                     'B56', 'C56', 'D56'):                    # ответная планка
            ws[_ref] = None

    context = {**params, **auto}

    _apply_template_bindings(ws, naryad_data.get('template_bindings'), context)



    # --- Переименованные подписи (редактор шаблона, таблица «Макет наряда»,

    # app.py) — литеральный текст поверх label_cell, напр. если «Заглушки

    # анкерные» переименовали в своё название. Ключ cell_ref — в терминах

    # ОРИГИНАЛЬНОГО шаблона, как и у template_bindings — транслируется тем

    # же _ShiftedSheet. ---

    for _ref, _text in (naryad_data.get('template_labels') or {}).items():

        if _text:

            ws[_ref] = _text



    wb.save(output_path)

    return output_path





# ============================================================================

# ТЕСТ

# ============================================================================

if __name__ == "__main__":

    test_data = {

        'params': {

            'door_type': 'ei60',

            'panels': 1,

            'width': 900,

            'height': 2100,

            'metal_thickness': 1.2,

            'opening': 'outer',

            'opening_side': 'right',

            'minplita_type': 'dpm',

            'handle': 'separate_chrome',

            'closer': 'standard',

            'glazing_type': 'pp_small_300x400',

            'glass_width': 300,

            'glass_height': 400,

            'paint_type': 'shagren',

            'color_ral': '7035',

            'threshold': 'prep_1p',

            'has_nizhnik': True,

            'with_nalichnik': True,

            'nalichnik_width_zamkovaya': 80,

            'nalichnik_width_verhniy': 80,

            'nalichnik_width_petlevaya': 80,

            'nalichnik_width_nizhniy': 80,

        },

        'ship_date': '15.07.2026',

        'invoice': 'СЧ-001',

        'order_qty': '1/5',

        'shilda_num': '0065',

        'notes': 'Срочный заказ',

        'editable': {},

    }

    try:

        from PIL import Image as PILImage

        test_data['scheme_image'] = PILImage.new('RGB', (400, 1400), color=(200, 200, 200))

    except ImportError:

        pass



    output = generate_naryad_excel(test_data)

    print(f"\n📄 Файл создан: {output}")

