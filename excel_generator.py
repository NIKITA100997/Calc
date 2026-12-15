"""
Генератор коммерческих предложений в Excel.

2026-10-28 — полная переделка под реальный образец КП пользователя
(«Образец КП.xlsx» → скопирован в Шаблоны/КП шаблон новый.xlsx): у старого
шаблона (Шаблоны/Ком-е предложение пустое — копия.xlsx) был совсем другой,
куда более простой набор столбцов (толщина/размер/открывание/наличник/порог/
цвет/остекление/фурнитура/доводчик одной строкой-парой на позицию) — реальный
образец даёт куда больше производственной информации одной строкой на
позицию: толщина металла, размеры по коробке, ширина рабочей створки,
позиционирование ОТДЕЛЬНО от стороны открывания, наличник по сторонам (в
абсолютных «право/лево», не «замковая/петлевая» — пересчитывается по
opening_side), порог, цвет+тип покрытия, остекление раб./неработающей
створки + тип, фурнитура, доводчик, примечание (авто-сводка комплектации),
кол-во/цена/сумма. Плюс 2 доп. листа у шаблона — «Базовая комплектация»
(справочная таблица, не зависит от конкретного заказа) и «Конструктив»
(схемы компании) — оба 100% статичные, просто сохраняются как есть при
открытии/сохранении шаблона (картинки и текст трогать не нужно).

Работает поверх реального шаблона: загружает файл как есть (стили, картинки,
доп. листы сохраняются) и точечно заполняет только переменные ячейки листа
«КП».
"""

import os
from copy import copy
from datetime import datetime, timedelta
from openpyxl import load_workbook
from openpyxl.styles import Font

import calculator as calc
import pasport_generator as pg

TEMPLATE_PATH = os.path.join("Шаблоны", "КП шаблон новый.xlsx")
OUTPUT_DIR = "kp_output"

SHEET_NAME = "КП"

# Позиции уже размечены в шаблоне как 12 готовых строк (15-26), ПО ОДНОЙ
# строке на позицию (не парой строк, как в старом шаблоне — у нового образца
# разметка значительно компактнее).
FIRST_ITEM_ROW = 15
ITEM_ROWS_BUILTIN = 12
ROWS_PER_ITEM = 1

TOTAL_ROW_DEFAULT = 27          # строка "ИТОГО:"
SIGNATURE_ROW_DEFAULT = 30      # первая строка блока подписи ("С уважением,")
SIGNATURE_ROWS = 5              # 30..34

# Столбцы таблицы позиций — J/K объединены в каждой строке позиции
# ("Сторона открывания" — одно значение на 2 столбца), остальные — одиночные.
ITEM_COL_GROUPS = ['B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', ('J', 'K'), 'L',
                   'M', 'N', 'O', 'P', 'Q', 'R', 'S', 'T', 'U', 'V', 'W']

TYPE_NAMES = {
    'tech_single': 'Техническая однолистовая',
    'tech_double': 'Техническая однолистовая двупольная',
    'tech_insulated': 'Техническая утеплённая',
    'ei60': 'Противопожарная EI-60',
    'eis60': 'Дымогазонепроницаемая EIS-60',
}

#  2026-10-24: каталог замка/ручки заменён (решение пользователя) — имена
# теперь берутся из calc.HANDLE_LABELS/LOCK_LABELS (единый источник с
# калькулятором), 'doorlock_black'/'doorlock_pp' — базовые (пустая строка,
# как раньше у standard_black/standard_fire). Старые ключи оставлены для
# совместимости со старыми записями (fallback .get(x, x) показал бы код, а
# не пусто/крах — безопасно, но подписи будут на английском для древних КП).
HANDLE_NAMES = {k: ('' if k == 'doorlock_black' else v) for k, v in calc.HANDLE_LABELS.items()}
LOCK_NAMES = {k: ('' if k == 'doorlock_pp' else v) for k, v in calc.LOCK_LABELS.items()}

CLOSER_NAMES = {'standard': 'Навесной', 'recessed': 'Врезной', 'prep': 'Усиление под доводчик'}

# 2026-10-28: «Порог» и «Профиль порога» слиты в один список (threshold) —
# см. calculator.py THRESHOLDS/THRESHOLD_LABELS. Ключи здесь совпадают с
# threshold-кодами профиля (standard/low/...), не отдельным полем.
THRESHOLD_PROFILE_NAMES = {
    'standard': '23/39,2 Стандарт', 'low': '13/24',
    'transport_strip': 'Транспортировочная полоса', 'low_14': '14мм',
}

PAINT_NAMES = {
    'shagren': 'шагрень', 'muar': 'муар', 'matte': 'матовый', 'ral_custom': 'RAL',
    # старые записи до 2026-10-21 (переименование типов покрытия)
    'ral_classic': 'шагрень', 'ral_nonstand': 'нестандарт',
}

# Короткие названия типов остекления для столбца «тип» нового образца КП —
# упрощённая версия app.py:_PP_GLAZING_LABELS (не импортируем оттуда напрямую
# — app.py сам импортирует этот модуль, получился бы цикл).
GLAZING_NAMES = {
    'pp_small_300x400': 'малое 300×400', 'pp_small_600x400': 'малое 600×400',
    'pp_sm3_24': 'СМ3 24мм', 'pp_sm3_26': 'СМ3 26мм',
    'pp_sm4_26': 'СМ4 закал. 26мм', 'pp_sm4_26_ei60': 'СМ4 закал. EI-60 26мм',
    'pp_round_d400': 'круглое D≤400мм',
    'tech_small_300x400': 'малое 300×400', 'tech_small_600x400': 'малое 600×400',
    'tech_nonstand_24': 'нестандарт 24мм', 'tech_zak_24': 'закалённое 24мм',
    'tech_tripleks_24_33': 'триплекс 3/3/12/3/3', 'tech_tripleks_24_44': 'триплекс 4/4/8/4/4',
    'tech_tripleks_32': 'триплекс 32мм',
}


def _fmt_date(value):
    if hasattr(value, 'strftime'):
        return value.strftime("%d.%m.%Y")
    if value:
        return str(value)
    return ""


def _fmt_metal_thickness(mt):
    """'1,2/1,2' — короб/полотно той же толщины (расчёт знает только одну
    толщину на всю дверь) — формат как в реальном образце («1,0/1,0»,
    ОДНА цифра после запятой — не :g, иначе 1.0 превращается в «1», теряя
    сходство с образцом)."""
    s = f"{mt:.1f}".replace('.', ',')
    return f"{s}/{s}"


def _copy_cell_style(src_cell, dst_cell):
    dst_cell.font = copy(src_cell.font)
    dst_cell.fill = copy(src_cell.fill)
    dst_cell.border = copy(src_cell.border)
    dst_cell.alignment = copy(src_cell.alignment)
    dst_cell.number_format = src_cell.number_format


def _copy_item_row_block(ws, src_row, dst_row):
    """Копирует оформление и объединение столбцов ОДНОЙ строки позиции (src -> dst)."""
    for group in ITEM_COL_GROUPS:
        cols = group if isinstance(group, tuple) else (group,)
        for col in cols:
            _copy_cell_style(ws[f"{col}{src_row}"], ws[f"{col}{dst_row}"])
        if len(cols) > 1:
            ws.merge_cells(f"{cols[0]}{dst_row}:{cols[-1]}{dst_row}")
    src_h = ws.row_dimensions[src_row].height
    if src_h:
        ws.row_dimensions[dst_row].height = src_h


def generate_kp_excel(kp_data, output_filename=None):
    """
    Генерирует КП в Excel на основе реального шаблона.

    kp_data: dict с данными КП:
        - customer_name, contact_person, kp_number, kp_date, valid_until,
          payment_terms, production_days, notes, items (список из calculate_cost + quantity)
    """
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)

    if output_filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"КП_{kp_data.get('kp_number', '001')}_{timestamp}.xlsx"

    output_path = os.path.join(OUTPUT_DIR, output_filename)

    if not os.path.exists(TEMPLATE_PATH):
        return _generate_simple_kp(kp_data, output_path)

    wb = load_workbook(TEMPLATE_PATH)
    ws = wb[SHEET_NAME] if SHEET_NAME in wb.sheetnames else wb.active

    items = kp_data.get('items', [])
    n = len(items)
    extra_rows = max(0, n - ITEM_ROWS_BUILTIN)

    if extra_rows:
        footer_first_row = TOTAL_ROW_DEFAULT
        footer_last_row = SIGNATURE_ROW_DEFAULT + SIGNATURE_ROWS - 1

        footer_cells = []
        footer_styles = {}
        for row in range(footer_first_row, footer_last_row + 1):
            for col in "ABCDEFGHIJKLMNOPQRSTUVWX":
                cell = ws[f"{col}{row}"]
                if cell.value is not None:
                    footer_cells.append((row - footer_first_row, col, cell.value))
                footer_styles[(row - footer_first_row, col)] = (
                    copy(cell.font), copy(cell.fill), copy(cell.border),
                    copy(cell.alignment), cell.number_format
                )
        footer_merges = []
        for m in list(ws.merged_cells.ranges):
            if m.min_row >= footer_first_row and m.max_row <= footer_last_row:
                footer_merges.append((m.min_row - footer_first_row, m.min_col,
                                       m.max_row - footer_first_row, m.max_col))
                ws.unmerge_cells(start_row=m.min_row, start_column=m.min_col,
                                  end_row=m.max_row, end_column=m.max_col)

        for row in range(footer_first_row, footer_last_row + 1):
            for col in "ABCDEFGHIJKLMNOPQRSTUVWX":
                ws[f"{col}{row}"] = None

        last_builtin_row = FIRST_ITEM_ROW + (ITEM_ROWS_BUILTIN - 1) * ROWS_PER_ITEM
        for i in range(extra_rows):
            dst_row = footer_first_row + i
            _copy_item_row_block(ws, last_builtin_row, dst_row)

        new_footer_first = footer_first_row + extra_rows

        for row_offset, col, value in footer_cells:
            ws[f"{col}{new_footer_first + row_offset}"] = value
        for (row_offset, col), (font, fill, border, align, numfmt) in footer_styles.items():
            cell = ws[f"{col}{new_footer_first + row_offset}"]
            cell.font, cell.fill, cell.border, cell.alignment, cell.number_format = font, fill, border, align, numfmt
        for min_r_off, min_c, max_r_off, max_c in footer_merges:
            ws.merge_cells(start_row=new_footer_first + min_r_off, start_column=min_c,
                            end_row=new_footer_first + max_r_off, end_column=max_c)

        item_rows = [FIRST_ITEM_ROW + i for i in range(ITEM_ROWS_BUILTIN)]
        item_rows += [footer_first_row + i for i in range(extra_rows)]
        total_row = new_footer_first
    else:
        item_rows = [FIRST_ITEM_ROW + i for i in range(ITEM_ROWS_BUILTIN)]
        total_row = TOTAL_ROW_DEFAULT

    _fill_header(ws, kp_data)

    last_item_row = item_rows[-1] if item_rows else FIRST_ITEM_ROW
    for idx, item in enumerate(items):
        row = item_rows[idx]
        _fill_item_row(ws, row, idx + 1, item)

    # Неиспользованные встроенные слоты шаблона (когда позиций меньше 12) несут
    # текст-заготовку — стираем, иначе в готовом КП видны "пустые" позиции.
    for unused_row in item_rows[n:]:
        for group in ITEM_COL_GROUPS:
            anchor_col = group[0] if isinstance(group, tuple) else group
            ws[f"{anchor_col}{unused_row}"] = None

    ws[f"T{total_row}"] = f"=SUM(T{FIRST_ITEM_ROW}:T{last_item_row})"
    ws[f"V{total_row}"] = f"=SUM(V{FIRST_ITEM_ROW}:V{last_item_row})"

    signature_row = total_row + (SIGNATURE_ROW_DEFAULT - TOTAL_ROW_DEFAULT)
    _fill_manager_signature(ws, signature_row, kp_data.get('manager'))
    _fill_extra_info(ws, kp_data, signature_row + SIGNATURE_ROWS + 2)

    wb.save(output_path)

    return output_path


def _fill_header(ws, kp_data):
    """Заполняет шапку КП (номер/дата заявки и покупателя) поверх текста-плейсхолдера шаблона."""
    kp_number = kp_data.get('kp_number', '')
    kp_date = kp_data.get('kp_date', datetime.now())
    ws['B2'] = f"Коммерческое предложение_{_fmt_date(kp_date)} г." + (f" № {kp_number}" if kp_number else "")

    customer = kp_data.get('customer_name', '')
    contact = kp_data.get('contact_person', '')
    text = f"Покупатель: {customer}"
    if contact:
        text += f", контактное лицо: {contact}"
    ws['B6'] = text


def _fill_manager_signature(ws, sig_row, manager):
    """Подставляет личные контакты менеджера в блок подписи вместо общих контактов компании.
    sig_row — строка «С уважением,» (B{sig_row}); отдел продаж/тел/МАКС/почта — следующие 4."""
    if not manager:
        return
    full_name = manager.get('full_name', '')
    phone = manager.get('phone', '')
    email = manager.get('email', '')
    if full_name:
        ws[f"B{sig_row + 1}"] = full_name
    if phone:
        ws[f"B{sig_row + 2}"] = f"тел: {phone}"
    if email:
        ws[f"B{sig_row + 4}"] = f"Почта: {email}"


def describe_item_name(item):
    """Человекочитаемое наименование позиции по кодам параметров (используется и в Excel, и в UI)."""
    if item.get('_name'):
        return item['_name']
    door_type = item.get('door_type', 'ei60')
    panels = item.get('panels', 1)
    # Реальный класс из пошагового мастера ПП (ЛТМ/ЛПМ и т.п.), если задан —
    # 2026-10-28: включает номер модели по кол-ву полотен (ДПМ1/ДПМ2, см.
    # calc.pp_class_doc_label) — реальная заводская маркировка, слово
    # "однопольная"/"двупольная" тогда избыточно (и не так подписано в
    # реальном КП — там просто "ДПМ1  EI60" без слова). Для старых записей
    # без pp_class — прежнее поведение (TYPE_NAMES + слово).
    pp_class = item.get('pp_class')
    is_tech = pg.is_technical_product(item)
    if is_tech and not pp_class:
        # Техническая дверь без pp_class (старые записи): маркировка по её типу
        # (ДТМ/ЛТМ). Раньше pp_class_doc_label(None) подставлял ДПМ EI60 —
        # техническая дверь в КП выглядела противопожарной.
        try:
            type_name = pg.get_door_designation(item, include_dims=False)
        except Exception:
            type_name = None
    else:
        try:
            type_name = calc.pp_class_doc_label(pp_class, panels)
        except Exception:
            type_name = None
    if type_name:
        return type_name
    # Техническая дверь без pp_class (старые записи) раньше получала
    # «Противопожарная EI-60» — теперь честное название по типу.
    if pg.is_technical_product(item):
        type_name = TYPE_NAMES.get(door_type, 'Техническая')
    else:
        type_name = TYPE_NAMES.get(door_type, 'Противопожарная EI-60')
    panels_word = 'однопольная' if panels == 1 else 'двупольная'
    return f"{type_name} {panels_word}"


def describe_item_hardware(item):
    """Текстовое описание фурнитуры позиции по кодам ручки/замка/цилиндра.
    2026-10-29 — «Свой замок»/«Своя ручка» (lock/handle == 'own_entry', цена и
    название вписываются вручную в мастере) раньше попадали сюда в общий
    LOCK_NAMES/HANDLE_NAMES.get(...) и показывали родовую подпись каталога
    («Свой замок (своя цена)»/«Своя ручка (своя цена)»), а не реально
    вписанное сотрудником название — замок визуально «пропадал» из КП
    (подтверждено пользователем: «как будто в него не вошёл замок»). Теперь,
    как и у доводчика (closer_custom_name), приоритет у вписанного названия."""
    if item.get('kind') == 'service':
        return ''
    if item.get('_hardware'):
        return item['_hardware']
    lock = item.get('lock', 'doorlock_pp')
    if lock == 'own_entry':
        lock_name = (item.get('lock_custom_name') or '').strip() or 'Свой замок'
    else:
        lock_name = LOCK_NAMES.get(lock, '')
    handle = item.get('handle', 'doorlock_black')
    if handle == 'own_entry':
        handle_name = (item.get('handle_custom_name') or '').strip() or 'Своя ручка'
    else:
        handle_name = HANDLE_NAMES.get(handle, '')
    cylinder = item.get('cylinder', 'kl_kl_40_40')
    cylinder_name = calc.CYLINDER_LABELS.get(cylinder, '') if cylinder != 'no_cylinder' else ''
    hardware_bits = [b for b in (lock_name, handle_name, cylinder_name) if b]
    return '; '.join(hardware_bits) if hardware_bits else 'базовая комплектация'


def _describe_nalichnik(item):
    """«Сверху N   Правый N     Левый N   Снизу [N]» — образец КП задаёт стороны
    наличника АБСОЛЮТНО («право/лево»), не «замковая/петлевая», как у нас во
    внутренней модели (nalichnik_width_zamkovaya/petlevaya — относительно
    механизма двери, не физической стороны) — пересчитываем через
    opening_side (решение по сверке с реальным образцом, 2026-10-28): при
    открывании «левая» замковая сторона физически справа (и наоборот)."""
    if not item.get('with_nalichnik', True):
        return ''
    verhniy = item.get('nalichnik_width_verhniy', 60)
    zamk = item.get('nalichnik_width_zamkovaya', 60)
    petl = item.get('nalichnik_width_petlevaya', 60)
    if item.get('opening_side', 'right') == 'left':
        right_val, left_val = zamk, petl
    else:
        right_val, left_val = petl, zamk
    text = f"Сверху {verhniy}   Правый {right_val}     Левый {left_val}   Снизу"
    if item.get('has_nizhnik', True):
        text += f" {item.get('nalichnik_width_nizhniy', 60)}"
    return text


def _describe_item_notes(item):
    """Авто-сводка базовой комплектации для столбца «Примечание» — по
    реальному образцу КП: «усиление под доводчик в раме и полотне, 2 контура
    уплотнения, ответная планка из нержавеющей стали, монтажные уши в
    комплекте, N петли» (орфография «двоводчик» в образце — опечатка
    первоисточника, у нас — исправлено). Доводчик упомянут здесь ТОЛЬКО если
    реально выбран (closer != 'none') — в образце это текстовое следствие
    выбора доводчика, а не отдельная позиция-галочка."""
    bi = item.get('base_items') or {}
    parts = []
    if item.get('closer', 'none') != 'none':
        parts.append('усиление под доводчик в раме и полотне')
    if bi.get('kontur_polotno', True) and bi.get('kontur_korobka', True):
        parts.append('2 контура уплотнения')
    if bi.get('otvetnaya_planka', True) and item.get('door_type') != 'tech_single':
        parts.append('ответная планка из нержавеющей стали')
    if bi.get('montaj_ushi', True) and item.get('door_type') != 'tech_single':
        parts.append('монтажные уши в комплекте')

    panels = item.get('panels', 1)
    if panels == 1:
        hinges_txt = f"{calc.get_hinges_1p_count(item.get('width', 900), item.get('height', 2100))} петли"
    else:
        # Двупольные — всегда 3+3 (решение пользователя, см. calc.HINGE_BASE_PER_LEAF
        # и naryad_generator.get_auto_params: «3 петли на КАЖДУЮ створку»).
        hinges_txt = "3+3 петли"

    base_txt = (', '.join(parts) + ', \n' + hinges_txt) if parts else hinges_txt
    user_notes = (item.get('notes') or '').strip()
    return f"{base_txt}\n{user_notes}" if user_notes else base_txt


def _fill_item_row(ws, row, number, item):
    """Заполняет одну позицию (одна строка, не пара строк — новый шаблон)."""
    ws[f"B{row}"] = number

    if item.get('kind') == 'service':
        # Услуга (логистика, монтаж и т.п.) — без параметров двери, только название/кол-во/цена.
        for col in ('D', 'E', 'F', 'G', 'H', 'I', 'J', 'L', 'M', 'N', 'O', 'P', 'Q', 'R', 'S', 'W'):
            ws[f"{col}{row}"] = None
        ws[f"C{row}"] = describe_item_name(item)
        notes = item.get('notes', '')
        ws[f"S{row}"] = notes if notes else None
        quantity = item.get('quantity', 1)
        ws[f"T{row}"] = quantity
        ws[f"U{row}"] = item.get('selling_price', 0)
        ws[f"V{row}"] = f"=U{row}*T{row}"
        return

    panels = item.get('panels', 1)
    width = item.get('width', 900)
    height = item.get('height', 2100)
    metal_thickness = item.get('metal_thickness', 1.2)

    ws[f"C{row}"] = describe_item_name(item)
    ws[f"D{row}"] = _fmt_metal_thickness(metal_thickness)
    ws[f"E{row}"] = height
    ws[f"F{row}"] = width

    if panels == 2:
        ws[f"G{row}"] = item.get('working_leaf_width', '') or None
    else:
        ws[f"G{row}"] = None

    opening = item.get('opening', 'outer')
    ws[f"H{row}"] = 'ДА' if opening == 'outer' else None
    ws[f"I{row}"] = 'ДА' if opening == 'inner' else None

    side = item.get('opening_side', 'right')
    ws[f"J{row}"] = 'правая' if side == 'right' else 'левая'

    ws[f"L{row}"] = _describe_nalichnik(item) or None

    threshold = item.get('threshold', 'standard')
    ws[f"M{row}"] = calc.THRESHOLD_LABELS.get(threshold, threshold).lower()

    color_ral = item.get('color_ral', '7035')
    paint_txt = PAINT_NAMES.get(item.get('paint_type', 'shagren'), 'шагрень')
    if item.get('diff_colors'):
        box_ral = item.get('box_ral') or color_ral
        leaf_ral = item.get('leaf_ral') or color_ral
        ws[f"N{row}"] = f"рал {box_ral}/{leaf_ral}\n\n{paint_txt}"
    else:
        ws[f"N{row}"] = f"рал {color_ral}\n\n{paint_txt}"

    glazing_type = item.get('glazing_type', 'none')
    if glazing_type != 'none':
        glass_w = item.get('glass_width', 0)
        glass_h = item.get('glass_height', 0)
        ws[f"O{row}"] = f"{glass_w}×{glass_h}" if (glass_w and glass_h) else 'да'
    else:
        ws[f"O{row}"] = None

    glazing2_type = item.get('glazing2_type', 'none') if panels == 2 else 'none'
    if glazing2_type != 'none':
        glass2_w = item.get('glass2_width', 0)
        glass2_h = item.get('glass2_height', 0)
        ws[f"P{row}"] = f"{glass2_w}×{glass2_h}" if (glass2_w and glass2_h) else 'да'
    else:
        ws[f"P{row}"] = None

    glazing_labels = [GLAZING_NAMES.get(t) for t in (glazing_type, glazing2_type)
                      if t not in (None, 'none') and GLAZING_NAMES.get(t)]
    ws[f"W{row}"] = ', '.join(dict.fromkeys(glazing_labels)) if glazing_labels else None

    ws[f"Q{row}"] = describe_item_hardware(item)

    closer = item.get('closer', 'none')
    if closer == 'none':
        ws[f"R{row}"] = 'нет'
    else:
        custom_name = (item.get('closer_custom_name') or '').strip()
        ws[f"R{row}"] = (custom_name or CLOSER_NAMES.get(closer, closer)).lower()

    ws[f"S{row}"] = _describe_item_notes(item)

    quantity = item.get('quantity', 1)
    ws[f"T{row}"] = quantity
    ws[f"U{row}"] = item.get('selling_price', 0)
    ws[f"V{row}"] = f"=U{row}*T{row}"


def _fill_extra_info(ws, kp_data, start_row):
    """В шаблоне нет отдельных ячеек под срок действия/условия оплаты/примечание к
    КП в целом — дописываем их текстом в свободную область под блоком подписи."""
    lines = [
        f"Действительно до: {_fmt_date(kp_data.get('valid_until'))}",
        f"Условия оплаты: {kp_data.get('payment_terms', '')}",
        f"Срок изготовления: {kp_data.get('production_days', 10)} р.д.",
    ]
    notes = kp_data.get('notes', '')
    if notes:
        lines.append(f"Примечание: {notes}")

    for i, line in enumerate(lines):
        ws.cell(row=start_row + i, column=2, value=line)


def _generate_simple_kp(kp_data, output_path):
    """Упрощённая генерация КП без шаблона (если файл шаблона не найден)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment

    wb = Workbook()
    ws = wb.active
    ws.title = "КП"

    ws['A1'] = 'КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ'
    ws['A1'].font = Font(bold=True, size=14)

    ws['A3'] = 'Поставщик:'
    ws['B3'] = 'ООО "НГ-ГРУПП"'
    ws['A4'] = 'Адрес:'
    ws['B4'] = '308519, Белгородская обл., м.о. Белгородский, парк. Промышленный Северный-2, зд.1, к.8А'
    ws['A5'] = 'Телефон:'
    ws['B5'] = '8 (980) 391-12-22'
    ws['A6'] = 'E-mail:'
    ws['B6'] = 'info@newcity-group.ru'

    ws['A8'] = 'Покупатель:'
    ws['B8'] = kp_data.get('customer_name', '')
    ws['A9'] = 'Контактное лицо:'
    ws['B9'] = kp_data.get('contact_person', '')
    ws['A10'] = '№ КП:'
    ws['B10'] = kp_data.get('kp_number', '')

    kp_date = kp_data.get('kp_date', datetime.now())
    ws['A11'] = 'Дата:'
    ws['B11'] = kp_date.strftime("%d.%m.%Y") if hasattr(kp_date, 'strftime') else str(kp_date)

    headers = ['№', 'Наименование', 'Размер (В×Ш)', 'Кол-во', 'Цена, ₽', 'Сумма, ₽']
    for col, header in enumerate(headers, start=1):
        cell = ws.cell(row=13, column=col, value=header)
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal='center')

    items = kp_data.get('items', [])
    total_sum = 0

    for idx, item in enumerate(items):
        row = 14 + idx
        ws.cell(row=row, column=1, value=idx + 1)

        width = item.get('width', 900)
        height = item.get('height', 2100)

        # describe_item_name() уже сама предпочитает item['_name'] (куда
        # _items_for_db_save() бакает custom_name) — раньше здесь была
        # отдельная генерация имени по TYPE_NAMES, полностью игнорировавшая
        # и _name, и custom_name (тот же класс бага, что был в основном пути
        # generate_kp_excel, найдено и исправлено 2026-08-10).
        name = describe_item_name(item)
        ws.cell(row=row, column=2, value=name)
        ws.cell(row=row, column=3, value=f"{height}×{width}")

        quantity = item.get('quantity', 1)
        ws.cell(row=row, column=4, value=quantity)

        price = item.get('selling_price', 0)
        ws.cell(row=row, column=5, value=price)

        total = price * quantity
        ws.cell(row=row, column=6, value=total)
        total_sum += total

    total_row = 14 + len(items) + 1
    ws.cell(row=total_row, column=5, value='ИТОГО:')
    ws.cell(row=total_row, column=5).font = Font(bold=True)
    ws.cell(row=total_row, column=6, value=total_sum)
    ws.cell(row=total_row, column=6).font = Font(bold=True)

    sign_row = total_row + 3
    ws.cell(row=sign_row, column=1, value='С уважением,')
    ws.cell(row=sign_row + 1, column=1, value='отдел продаж "Новый Город - групп"')
    ws.cell(row=sign_row + 2, column=1, value='тел: 8-980-391-12-22')

    ws.column_dimensions['A'].width = 5
    ws.column_dimensions['B'].width = 50
    ws.column_dimensions['C'].width = 15
    ws.column_dimensions['D'].width = 10
    ws.column_dimensions['E'].width = 15
    ws.column_dimensions['F'].width = 15

    wb.save(output_path)

    return output_path


# ============================================================================
# ТЕСТ
# ============================================================================
if __name__ == "__main__":
    test_kp = {
        'kp_number': 'КП-001',
        'customer_name': 'ООО "Тестовый Заказчик"',
        'contact_person': 'Иванов Иван Иванович',
        'kp_date': datetime.now(),
        'valid_until': datetime.now() + timedelta(days=10),
        'payment_terms': 'Предоплата 50%',
        'production_days': 10,
        'notes': 'Доставка за счёт заказчика',
        'items': [
            {
                'door_type': 'ei60', 'pp_class': 'dpm_ei60', 'panels': 1, 'width': 900, 'height': 2100,
                'metal_thickness': 1.2, 'opening': 'outer', 'opening_side': 'right',
                'has_nizhnik': True, 'threshold': 'standard', 'color_ral': '7035',
                'paint_type': 'shagren', 'handle': 'doorlock_black', 'lock': 'doorlock_pp',
                'cylinder': 'kl_kl_40_40', 'closer': 'standard',
                'quantity': 2, 'selling_price': 14700, 'production_days': 10,
            },
            {
                'door_type': 'ei60', 'pp_class': 'dpm_ei60', 'panels': 2, 'width': 1300, 'height': 2100,
                'metal_thickness': 1.2, 'opening': 'outer', 'opening_side': 'right',
                'has_nizhnik': True, 'threshold': 'standard', 'color_ral': '7035',
                'paint_type': 'shagren', 'handle': 'separate_chrome', 'lock': 'doorlock_pp',
                'cylinder': 'kl_kl_40_40', 'closer': 'none', 'working_leaf_width': 900,
                'quantity': 1, 'selling_price': 22650, 'production_days': 10,
            },
        ]
    }

    output_file = generate_kp_excel(test_kp)
    print(f"\n📄 Файл создан: {output_file}")
