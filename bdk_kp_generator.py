"""
Генератор коммерческих предложений в Excel для ООО «Белгородская дверная компания» (БДК) —
вторая производственная компания группы, отвечает за входные металлические и межкомнатные
двери (см. metal_door_calculator.py / interior_door_calculator.py), а также за СМЕШАННЫЕ КП
(ПП + входные/межкомнатные вместе — при смешении типов позиций всё идёт одним файлом БДК,
см. app.py). Точная копия реального образца "Шаблоны/КП_07.07 РЕГИОН.xlsx" (шапка/колонки/
подвал/цвета) — строится заново через openpyxl (сам файл-образец уже заполнен чужими данными
прошлого КП, не пустой шаблон для точечной вставки), но воспроизводит его структуру построчно,
включая настоящие Excel-формулы (=F*G для сумм) — подтверждено пользователем 2026-07-28.
"""

import os
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.drawing.image import Image as XLImage
from openpyxl.utils import get_column_letter

OUTPUT_DIR = "kp_output"
LOGO_PATH = os.path.join("Документы", "logo.png")

# Полные реквизиты — образец их не показывает вообще (только город/телефон/email в шапке),
# но для реального коммерческого документа они нужны — оставлены отдельным блоком в самом
# низу, после подписей, не в шапке (чтобы не портить точную копию видимой части образца).
BDK_REQUISITES = {
    "name": 'ООО «Белгородская дверная компания»',
    "tagline": "Производство и поставка дверей",
    "city_line": "г. Белгород",
    "phone": "8 800 234 0022",  # обновлено 2026-10-06 по просьбе пользователя
    "email": "info.bdk@bk.ru",
    "manager_default": "Максим Игоревич",
    "address": "308519, Белгородская обл., Белгородский р-н, пгт. Северный, тер. Транспортная, зд. 12",
    "ogrn": "1133123015024",
    "inn": "3123327280",
    "kpp": "313001001",
    "bank": "Белгородское отделение №8592 ПАО Сбербанк г. Белгород",
    "bik": "041403633",
    "corr_account": "30101810100000000633",
    "settle_account": "40702810207000068988",
}

# Название документа "БДК Дверное полотно {модель}" — как в образце — только у
# входных/межкомнатных (там правда "полотно"); у ПП — просто тип двери (новый сценарий,
# смешанное КП, образец такого не показывает).
DOOR_KIND_LABELS = {"metal": "Входная", "interior": "Межкомнатная", "pp": "Противопожарная",
                     "interior_trim": "Погонаж", "interior_construct": "Конструктор",
                     "interior_construct_shchitovaya": "Конструктор (щитовая)"}

HEADER_FILL = PatternFill(start_color="FF5BB5F0", end_color="FF5BB5F0", fill_type="solid")
BAND_FILLS = [
    PatternFill(start_color="FFEBF6FD", end_color="FFEBF6FD", fill_type="solid"),
    PatternFill(start_color="FFFFFFFF", end_color="FFFFFFFF", fill_type="solid"),
]
THIN_BORDER = Border(*(Side(style="thin", color="B0B0B0"),) * 4)
MONEY_FMT = "#,##0.00"

# A=№, B:E=Наименования/Работы (объединены), F=Цена за ед., G=Кол-во, H=Сумма — те же
# колонки/подписи/ширины, что в образце.
COL_WIDTHS = {"A": 12, "B": 19, "C": 6.5, "D": 10, "E": 15.5, "F": 12, "G": 10, "H": 16}
NAME_MERGE_COLS = ("B", "E")


def _fmt_date(value):
    if hasattr(value, "strftime"):
        return value.strftime("%d.%m.%Y")
    return str(value) if value else ""


def _merge_name(ws, row):
    ws.merge_cells(f"{NAME_MERGE_COLS[0]}{row}:{NAME_MERGE_COLS[1]}{row}")


def _set_row(ws, row, name_value, price, qty_value, sum_formula, *, bold_pos=None,
             fill=None, name_bold=False, indent=False):
    """Пишет одну строку позиции: A=№ (только у строки-заголовка), B:E=название,
    F=цена за ед., G=кол-во (число или формула-строка "=..."), H=сумма (формула
    "=F{row}*G{row}", как в образце — настоящая Excel-формула, не готовое число)."""
    if bold_pos is not None:
        c = ws.cell(row=row, column=1, value=bold_pos)
        c.font = Font(bold=True, size=10)
        if fill:
            c.fill = fill
    _merge_name(ws, row)
    name_cell = ws.cell(row=row, column=2, value=(f"    {name_value}" if indent else name_value))
    name_cell.font = Font(bold=name_bold, size=9)
    name_cell.alignment = Alignment(wrap_text=True, vertical="center")
    if fill:
        for col in range(2, 6):
            ws.cell(row=row, column=col).fill = fill
    price_cell = ws.cell(row=row, column=6, value=round(price, 2))
    price_cell.number_format = MONEY_FMT
    price_cell.font = Font(size=9)
    qty_cell = ws.cell(row=row, column=7, value=qty_value)
    qty_cell.font = Font(bold=True, size=8)
    sum_cell = ws.cell(row=row, column=8, value=f"=F{row}*G{row}")
    sum_cell.number_format = MONEY_FMT
    sum_cell.font = Font(size=9)
    if fill:
        price_cell.fill = fill
        qty_cell.fill = fill
        sum_cell.fill = fill
    for col in range(1, 9):
        ws.cell(row=row, column=col).border = THIN_BORDER


def _position_block(ws, row, item, band_fill):
    """Одна позиция КП: строка-заголовок (цена самой двери, № позиции, жирным) +
    построчный состав (фурнитура/погонаж/доп. позиции — по calc_kind, см. ниже),
    как в реальном образце (rows 11-18/19-28 и т.д. в Шаблоны/КП_07.07 РЕГИОН.xlsx).
    Возвращает следующую свободную строку."""
    kind = item.get("calc_kind", "metal")
    name = item.get("custom_name") or item.get("_name") or DOOR_KIND_LABELS.get(kind, "Позиция")
    quantity = item.get("quantity", 1) or 1
    price = item.get("selling_price", 0)
    articles = item.get("articles") or {}
    nonzero_articles = [(n, d) for n, d in articles.items() if d.get("sum", 0)]
    cost_total_per_door = sum(d.get("sum", 0) for _, d in nonzero_articles)
    # Наценка калькулятора (маржа/накладные, не входит в articles) размазывается
    # пропорционально по строкам компонентов — та же идея, что и раньше, но теперь H
    # считается настоящей формулой F*G, поэтому округление построчно уже не может
    # "разъехаться" с реальной суммой — просто округляем каждую цену до копеек.
    markup_factor = (price / cost_total_per_door) if cost_total_per_door else 1

    if kind == "metal":
        # Только фурнитура (category='hardware') и доп. позиции (category='extra') —
        # сталь/МДФ/наполнение/покраска/трудозатраты сворачиваются в цену двери.
        # Подтверждено пользователем 2026-07-23.
        shown = [(n, d) for n, d in nonzero_articles if d.get("category") in ("hardware", "extra")]
    elif kind == "interior":
        # Погонаж и доп. фурнитура (Ajax и т.п.) показываются ПОСТРОЧНО, как в
        # реальном образце (короб/наличник/добор/ограничитель/петля/ручка/защёлка) —
        # межкомнатные не имеют "сырых" статей типа стали/покраски, которые стоило
        # бы прятать. Единственная статья, которую сворачиваем в цену двери — САМА
        # модель/вариант (первая добавленная статья, напр. "С-3 — Стекло
        # прозрачное") — она и есть "БДК Дверное полотно {модель}".
        base_key = next(iter(articles), None)
        shown = [(n, d) for n, d in nonzero_articles if n != base_key]
    elif kind == "interior_trim":
        # Отдельная позиция «только погонаж» (без полотна, см. app.py
        # _render_trim_only_calculator, решение пользователя 2026-08-04) — нет
        # "базовой" статьи модели, которую стоило бы прятать в заголовок, ВСЕ
        # статьи (короб/наличник/добор/планки/доп. позиции) показываются
        # построчно, заголовок остаётся нулевым (просто название позиции).
        shown = nonzero_articles
    elif kind in ("interior_construct", "interior_construct_shchitovaya"):
        # Конструктор (свободная сборка полотна из деталей — каркасная ИЛИ
        # щитовая ветка, см. app.py _render_construct_karkas_ui/
        # _render_construct_shchitovaya_ui, решение пользователя 2026-08-05) —
        # как у interior_trim: нет единой "модельной" статьи (полотно собрано
        # из отдельных приценённых деталей — стоевой/поперечной/планок/вставок
        # ИЛИ каркаса/панелей/пенопласта), поэтому ВСЕ статьи построчно,
        # заголовок нулевой.
        shown = nonzero_articles
    elif kind == "steklo":
        # Стеклопакеты (Calc_dev/steklo_order_generator.py, решение пользователя
        # 2026-09-23) — себестоимость клиенту не расшифровываем, как и у ПП
        # ниже: одна строка на позицию (custom_name уже содержит формулу
        # заполнения + габариты, см. steklo_order_generator.build_kp_items),
        # цена уже с наценкой.
        shown = []
    else:
        # ПП в смешанном КП — новый сценарий (образец его не показывает вообще).
        # Консервативно: без построчной расшифровки статей (там сырая себестоимость
        # материалов/трудозатрат ПП-калькулятора, не предназначенная для клиента) —
        # только сама дверь одной строкой.
        shown = []

    hidden_cost = cost_total_per_door - sum(d.get("sum", 0) for _, d in shown)
    header_price = round(hidden_cost * markup_factor, 2) if cost_total_per_door else price
    if kind in ("metal", "interior"):
        door_label = f"БДК Дверное полотно {name}"
    elif kind == "interior_trim":
        door_label = f"БДК Погонаж {name}"
    elif kind == "interior_construct":
        door_label = f"БДК Конструктор {name}"
    elif kind == "interior_construct_shchitovaya":
        door_label = f"БДК Конструктор (щитовая) {name}"
    else:
        door_label = f"{DOOR_KIND_LABELS.get(kind, '')} {name}".strip()

    header_row = row
    _set_row(ws, row, door_label, header_price, quantity, None,
             bold_pos=None, fill=band_fill, name_bold=False)
    # № позиции — отдельно, чтобы не зависеть от auto-name (упрощает регенерацию).
    ws.cell(row=header_row, column=1).font = Font(bold=True, size=10)
    row += 1

    for art_name, art_data in shown:
        sub_price = round(art_data.get("sum", 0) * markup_factor, 2)
        _set_row(ws, row, art_name, sub_price, f"=G{header_row}", None, fill=band_fill, indent=True)
        row += 1

    return row


def _steklo_item_row(ws, row, idx, item, band_fill):
    """Одна строка стеклопакета в «стекольном» варианте таблицы КП —
    РАЗДЕЛЬНЫЕ колонки (заполнение/ширина/высота/кол-во/площадь 1 шт/площадь
    по строке/цена/сумма) вместо общей мерженой «Наименования/Работы» —
    решение пользователя 2026-09-23: «нужно чтобы в кп отображалось
    отдельными столбцами — название, ширина, высота, кол-во, площадь 1 шт,
    площадь по строке, цена». Площадь по строке и сумма — настоящие
    Excel-формулы (тот же приём, что H=F*G у остальных калькуляторов), не
    готовые числа. Возвращает следующую свободную строку."""
    name = item.get("custom_name") or item.get("_name") or "Стеклопакет"
    width_mm = item.get("width_mm") or 0
    height_mm = item.get("height_mm") or 0
    qty = item.get("quantity", 1) or 1
    price = item.get("selling_price", 0)
    area_1 = item.get("area_m2")
    if area_1 is None:
        area_1 = round((width_mm / 1000.0) * (height_mm / 1000.0), 3)

    cells = [
        (1, idx, {"bold": True}, "center"),
        (2, name, {}, None),
        (3, width_mm, {}, "center"),
        (4, height_mm, {}, "center"),
        (5, qty, {"bold": True}, "center"),
        (6, round(area_1, 3), {}, "center"),
        (7, f"=F{row}*E{row}", {}, "center"),
        (8, round(price, 2), {}, None),
        (9, f"=H{row}*E{row}", {}, None),
    ]
    for col, value, font_kw, align in cells:
        c = ws.cell(row=row, column=col, value=value)
        c.font = Font(size=9, **font_kw)
        if col in (6, 7):
            c.number_format = "0.000"
        if col in (8, 9):
            c.number_format = MONEY_FMT
        if align:
            c.alignment = Alignment(horizontal=align)
        elif col == 2:
            c.alignment = Alignment(wrap_text=True, vertical="center")
        c.border = THIN_BORDER
        if band_fill:
            c.fill = band_fill
    return row + 1


def generate_bdk_kp_excel(kp_data, output_filename=None):
    """
    Генерирует КП БДК в Excel — точная копия "Шаблоны/КП_07.07 РЕГИОН.xlsx".
    kp_data: тот же формат, что и excel_generator.generate_kp_excel — customer_name,
    contact_person, kp_number, kp_date, valid_until, payment_terms, production_days,
    notes, items (позиции с calc_kind in ('metal', 'interior', 'interior_trim',
    'interior_construct', 'pp') — при смешанном
    КП сюда попадают ВСЕ позиции, см. app.py), manager.

    Если ВСЕ позиции — calc_kind='steklo' (стеклопакеты, см. app.py/
    steklo_order_page), таблица позиций строится ИНАЧЕ — раздельными
    столбцами (заполнение/ширина/высота/кол-во/площадь 1 шт/площадь по
    строке/цена/сумма, см. _steklo_item_row) вместо общей мерженой
    «Наименования/Работы», т.к. для стеклопакета эти габариты — ключевая
    информация клиенту, а не деталь, которую стоит прятать в текст названия.
    Смешанные КП (стекло + что-то ещё) используют ОБЫЧНЫЙ формат — эта ветка
    только для чисто стекольного КП (текущий сценарий steklo_order_page —
    там КП всегда только из позиций стеклопакетов).
    """
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)

    if output_filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"КП-БДК_{kp_data.get('kp_number', '001')}_{timestamp}.xlsx"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    items = kp_data.get("items", [])
    _is_steklo_only = bool(items) and all(it.get("calc_kind") == "steklo" for it in items)

    wb = Workbook()
    ws = wb.active
    ws.title = "КП"

    for col, width in COL_WIDTHS.items():
        ws.column_dimensions[col].width = width
    if _is_steklo_only:
        ws.column_dimensions["B"].width = 30
        ws.column_dimensions["C"].width = 11
        ws.column_dimensions["D"].width = 11
        ws.column_dimensions["F"].width = 13
        ws.column_dimensions["G"].width = 15
        ws.column_dimensions["I"].width = 16

    # --- Шапка (rows 1-9, как в образце) ---
    if os.path.exists(LOGO_PATH):
        img = XLImage(LOGO_PATH)
        img.width = img.height = 70
        ws.add_image(img, "A1")
        ws.merge_cells("A1:A3")

    ws["B1"] = BDK_REQUISITES["name"]
    ws["B1"].font = Font(bold=True, size=14)
    ws["B2"] = BDK_REQUISITES["tagline"]
    ws["B2"].font = Font(size=10)
    ws["B3"] = f"{BDK_REQUISITES['city_line']}  |  Тел.: {BDK_REQUISITES['phone']} |  Email: {BDK_REQUISITES['email']}"
    ws["B3"].font = Font(size=9)

    ws.merge_cells("A4:J5")
    ws["A4"] = "КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ"
    ws["A4"].font = Font(bold=True, size=14)

    ws.merge_cells("B6:E6")
    ws["A6"] = "№ КП:"
    ws["B6"] = kp_data.get("kp_number") or "б/н"
    ws.merge_cells("F6:G6")
    ws["F6"] = "Дата:"
    ws.merge_cells("H6:J6")
    ws["H6"] = f"{_fmt_date(kp_data.get('kp_date') or datetime.now())} г."

    ws.merge_cells("B7:E7")
    ws["A7"] = "Организация:"
    ws["B7"] = kp_data.get("customer_name", "")
    ws.merge_cells("F7:G7")
    ws["F7"] = "Действительно до:"
    ws.merge_cells("H7:J7")
    ws["H7"] = f"{_fmt_date(kp_data.get('valid_until'))} г." if kp_data.get("valid_until") else ""

    for ref in ("A6", "A7", "B6", "B7", "F6", "F7", "H6", "H7"):
        ws[ref].font = Font(size=9)

    ws.merge_cells(f"A9:{'I' if _is_steklo_only else 'H'}9")
    ws["A9"] = "СОСТАВ ПРЕДЛОЖЕНИЯ"
    ws["A9"].font = Font(bold=True, size=11)

    # --- Заголовок таблицы (row 10, как в образце; для чисто стекольного
    # --- КП — свои раздельные колонки, см. docstring выше) ---
    header_row = 10
    if _is_steklo_only:
        labels = {"A": "№", "B": "Заполнение", "C": "Ширина, мм", "D": "Высота, мм",
                  "E": "Кол-во, шт.", "F": "Площадь 1 шт, м²", "G": "Площадь по строке, м²",
                  "H": "Цена за ед., руб.(с НДС)", "I": "Сумма, руб. (с НДС)"}
    else:
        ws.merge_cells(f"B{header_row}:E{header_row}")
        labels = {"A": "№", "B": "Наименования/Работы", "F": "Цена за ед., руб.(с НДС)",
                  "G": "Кол-во, шт.", "H": "Сумма, руб. (с НДС)"}
    for col, label in labels.items():
        cell = ws[f"{col}{header_row}"]
        cell.value = label
        cell.font = Font(bold=True, size=9)
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER

    # --- Позиции (rows 11+, как в образце — переменное число строк на позицию) ---
    row = header_row + 1
    first_item_row = row
    if _is_steklo_only:
        for idx, item in enumerate(items, start=1):
            band_fill = BAND_FILLS[(idx - 1) % 2]
            row = _steklo_item_row(ws, row, idx, item, band_fill)
    else:
        for idx, item in enumerate(items):
            band_fill = BAND_FILLS[idx % 2]
            row = _position_block(ws, row, item, band_fill)
    last_item_row = row - 1

    # --- Итого (настоящие формулы SUM/НДС, как в образце) ---
    sum_col = "I" if _is_steklo_only else "H"
    total_label_end_col = "H" if _is_steklo_only else "G"
    total_row = row
    ws.merge_cells(f"A{total_row}:{total_label_end_col}{total_row}")
    ws[f"A{total_row}"] = "ИТОГО:"
    ws[f"A{total_row}"].font = Font(bold=True, size=10)
    if last_item_row >= first_item_row:
        ws[f"{sum_col}{total_row}"] = f"=SUM({sum_col}{first_item_row}:{sum_col}{last_item_row})"
    else:
        ws[f"{sum_col}{total_row}"] = 0
    ws[f"{sum_col}{total_row}"].font = Font(bold=True, size=10)
    ws[f"{sum_col}{total_row}"].number_format = MONEY_FMT
    row += 1
    ws.merge_cells(f"A{row}:{total_label_end_col}{row}")
    ws[f"A{row}"] = "в т.ч. НДС 22%:"
    ws[f"A{row}"].font = Font(size=9)
    ws[f"{sum_col}{row}"] = f"={sum_col}{total_row}*22/122"
    ws[f"{sum_col}{row}"].font = Font(size=9)
    ws[f"{sum_col}{row}"].number_format = MONEY_FMT
    row += 2

    # --- Условия сотрудничества (тот же порядок полей, что в образце) ---
    ws.merge_cells(f"A{row}:{'I' if _is_steklo_only else 'H'}{row}")
    ws[f"A{row}"] = "УСЛОВИЯ СОТРУДНИЧЕСТВА"
    ws[f"A{row}"].font = Font(bold=True, size=11)
    row += 1
    manager = kp_data.get("manager") or {}
    terms = (
        ("Срок изготовления:", f"{kp_data.get('production_days', 10)} р.д. с момента оплаты"),
        ("Условия оплаты:", kp_data.get("payment_terms", "")),
        ("Доставка:", "доставка за счёт заказчика"),
        ("Гарантия:", "12 месяцев"),
        ("Менеджер:", manager.get("full_name") or BDK_REQUISITES["manager_default"]),
        ("Контакт:", "/".join(v for v in (manager.get("email") or BDK_REQUISITES["email"],
                                           manager.get("phone") or BDK_REQUISITES["phone"]) if v)),
        ("Примечание:", kp_data.get("notes", "")),
    )
    for label, value in terms:
        ws[f"A{row}"] = label
        ws[f"A{row}"].font = Font(bold=True, size=9)
        ws[f"B{row}"] = value
        ws[f"B{row}"].font = Font(size=9)
        row += 1

    # --- Подписи (как в образце) ---
    row += 1
    ws.merge_cells(f"A{row}:D{row}")
    ws.merge_cells(f"F{row}:H{row}")
    ws[f"A{row}"] = "От поставщика:"
    ws[f"F{row}"] = "От покупателя (согласовано):"
    for ref in (f"A{row}", f"F{row}"):
        ws[ref].font = Font(size=9)
    row += 1
    ws.merge_cells(f"A{row}:D{row}")
    ws.merge_cells(f"F{row}:H{row}")
    ws[f"A{row}"] = "________________  /  ____________________"
    ws[f"F{row}"] = "________________  /  ____________________"
    for ref in (f"A{row}", f"F{row}"):
        ws[ref].font = Font(size=10)
    row += 1
    ws.merge_cells(f"A{row}:B{row}")
    ws.merge_cells(f"C{row}:D{row}")
    ws.merge_cells(f"F{row}:G{row}")
    ws[f"A{row}"] = "подпись"
    ws[f"C{row}"] = "ФИО"
    ws[f"F{row}"] = "подпись"
    for ref in (f"A{row}", f"C{row}", f"F{row}"):
        ws[ref].font = Font(size=8)
    row += 1
    ws.merge_cells(f"A{row}:D{row}")
    ws.merge_cells(f"F{row}:H{row}")
    ws[f"A{row}"] = "М.П."
    ws[f"F{row}"] = "М.П."
    for ref in (f"A{row}", f"F{row}"):
        ws[ref].font = Font(size=9)

    # --- Полные реквизиты — образец их не показывает, добавлены отдельным блоком в
    # самом низу (после подписей) для реального коммерческого документа. ---
    row += 2
    ws[f"A{row}"] = "Реквизиты:"
    ws[f"A{row}"].font = Font(bold=True, size=9)
    row += 1
    for line in (
        f"{BDK_REQUISITES['name']}, {BDK_REQUISITES['address']}",
        f"ОГРН {BDK_REQUISITES['ogrn']}, ИНН {BDK_REQUISITES['inn']}, КПП {BDK_REQUISITES['kpp']}",
        f"{BDK_REQUISITES['bank']}, БИК {BDK_REQUISITES['bik']}",
        f"Кор.сч {BDK_REQUISITES['corr_account']}, Расч.сч {BDK_REQUISITES['settle_account']}",
    ):
        ws[f"A{row}"] = line
        ws[f"A{row}"].font = Font(size=9)
        row += 1

    wb.save(output_path)
    return output_path
