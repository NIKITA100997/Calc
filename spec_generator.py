"""
Спецификация (структура себестоимости + итог) для калькуляторов, у которых нет
реальных чертежей раскроя как у входных металлических дверей (см.
metal_door_calculator.export_to_excel — там раскрой по факту, отдельный формат).
Используется противопожарным (calculator.py) и межкомнатным (interior_door_calculator.py)
калькуляторами — единый стиль (шапка/детали двери, разбивка по статьям, итог с накладными
и маржой), тот же, что уже использует export_to_excel металла для своего блока "Статья/Сумма".

Это ВНУТРЕННИЙ технический документ (не КП для клиента) — маржа/накладные показаны отдельными
итоговыми строками, а не размазаны по строкам компонентов (в отличие от bdk_kp_generator.py,
где размазывание нужно, чтобы построчная сумма нескольких позиций КП сходилась с ценой продажи
каждой). Подтверждено пользователем 2026-07-22.
"""
import io
import re
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.utils import get_column_letter
import interior_material_cost as imcost

HEADER_FILL = PatternFill(start_color="D9E8F5", end_color="D9E8F5", fill_type="solid")
SUB_HEADER_FILL = PatternFill(start_color="EFEFEF", end_color="EFEFEF", fill_type="solid")
THIN_BORDER = Border(*(Side(style="thin", color="B0B0B0"),) * 4)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)

_GLASS_DIM_RE = re.compile(r'Стекло\s+([\d.,]+)х([\d.,]+)х4\s*мм')
_GENERIC_DIM_RE = re.compile(r'(?<!\d)(\d[\d.,]*)х(\d[\d.,]*)х(\d[\d.,]*)(?=\s|\(|$)')


def _parse_part_dimensions(name):
    """Извлекает (толщина_мм, ширина_мм, длина_мм) из имени детали межкомнатной
    двери (см. interior_material_cost.py) — конвенция названий: "Толщинах
    Ширинах Длина" для большинства деталей (Стоевая/Планка/Филёнка/Багет/
    Вставка/Каркас/Пенопласт/Щит), но "Длинах Ширинах 4 мм" для стекла (толщина
    стекла всегда фикс. 4мм, порядок обратный — иначе даёт перепутанные Ш/Д).
    Возвращает (None, None, None), если формат не распознан (кромка/молдинг/
    фурнитура/труд — у них нет такой тройки размеров в названии, это НЕ ошибка
    парсинга, а честное отсутствие данных)."""
    m = _GLASS_DIM_RE.search(name)
    if m:
        length = float(m.group(1).replace(',', '.'))
        width = float(m.group(2).replace(',', '.'))
        return 4.0, width, length
    m = _GENERIC_DIM_RE.search(name)
    if m:
        thickness = float(m.group(1).replace(',', '.'))
        width = float(m.group(2).replace(',', '.'))
        length = float(m.group(3).replace(',', '.'))
        return thickness, width, length
    return None, None, None


def generate_door_spec_excel(params, result, door_kind_label, size_label=""):
    """params: параметры двери (нужен только custom_name); result: словарь calculate_cost()
    (articles/total_cost/overhead/total_with_overhead/margin_percent/margin/selling_price).
    door_kind_label: 'Противопожарная'/'Межкомнатная' и т.п. size_label: доп. строка с
    размером/моделью для шапки (т.к. у ПП это В×Ш, у межкомнатных — название модели, не
    единый формат). Возвращает BytesIO (.xlsx)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Спецификация"

    header_font = Font(bold=True, size=14)
    sub_font = Font(bold=True, size=11)

    name = (params.get('custom_name') or '').strip() or f"Дверь {door_kind_label.lower()}"
    ws['A1'] = name
    ws['A1'].font = header_font
    ws['A2'] = f"Тип: {door_kind_label}" + (f" | {size_label}" if size_label else "")
    ws['A2'].font = Font(size=10, italic=True)
    ws['A3'] = f"Дата: {datetime.now().strftime('%d.%m.%Y')}"
    ws['A3'].font = Font(size=10, italic=True)

    # Вес готового изделия — только у ПП (calculator.py кладёт 'weight_kg' в
    # result; у межкомнатки/входных такого ключа нет — .get() тихо пропускает
    # строку). None — не гадаем, просто говорим "нет данных" (см.
    # calculator.WEIGHT_KG_PER_M2 — известны только 2 толщины металла).
    if 'weight_kg' in result:
        wk = result['weight_kg']
        ws['A4'] = f"Вес изделия: {wk} кг" if wk is not None else "Вес изделия: нет данных для этой толщины металла"
        ws['A4'].font = Font(size=10, italic=True)

    row = 5
    ws.cell(row=row, column=1, value="Статья").font = sub_font
    ws.cell(row=row, column=1).fill = HEADER_FILL
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
    ws.merge_cells(start_row=row, start_column=6, end_row=row, end_column=7)
    for col in (1, 6, 8):
        ws.cell(row=row, column=col).fill = HEADER_FILL
    ws.cell(row=row, column=6, value="Примечание").font = sub_font
    ws.cell(row=row, column=8, value="Сумма, ₽").font = sub_font
    row += 1

    for art_name, data in result.get('articles', {}).items():
        ws.cell(row=row, column=1, value=art_name)
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
        ws.cell(row=row, column=6, value=data.get('unit', ''))
        ws.merge_cells(start_row=row, start_column=6, end_row=row, end_column=7)
        ws.cell(row=row, column=8, value=data.get('sum', 0))
        for col in range(1, 9):
            ws.cell(row=row, column=col).border = THIN_BORDER
        row += 1

    row += 1
    ws.cell(row=row, column=1, value="Итого себестоимость:").font = header_font
    ws.cell(row=row, column=8, value=result.get('total_cost', 0)).font = header_font
    row += 1
    ws.cell(row=row, column=1, value="Накладные:")
    ws.cell(row=row, column=8, value=result.get('overhead', 0))
    row += 1
    ws.cell(row=row, column=1, value="Итого с накладными:").font = sub_font
    ws.cell(row=row, column=8, value=result.get('total_with_overhead', 0)).font = sub_font
    row += 1
    margin_pct = result.get('margin_percent', 0) * 100
    ws.cell(row=row, column=1, value=f"Маржа ({margin_pct:.0f}%):")
    ws.cell(row=row, column=8, value=result.get('margin', 0))
    row += 1
    ws.cell(row=row, column=1, value="Цена продажи:").font = header_font
    ws.cell(row=row, column=8, value=result.get('selling_price', 0)).font = header_font

    for i, w in enumerate([18, 14, 14, 14, 14, 16, 16, 16], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def generate_interior_spec_excel(params, result, mc_result, size_label=""):
    """Расширенная роспись спецификации межкомнатной двери — та же шапка/итог
    (цена продажи, накладные, маржа), что и generate_door_spec_excel(), ПЛЮС
    полная роспись BOM «от материалов» (interior_material_cost.LEAF_RECIPES):
    таблица деталей с размерами (Толщина/Ширина/Длина, где распознаются из
    названия — см. _parse_part_dimensions) и, под каждой деталью, таблица
    составляющих материалов (МДФ/фанера/клей/плёнка и т.п., см. `materials` в
    mc_result). mc_result — результат interior_door_calculator.get_material_cost_estimate()
    (None/отсутствие детали, если для модели нет BOM-рецепта — тогда эта функция
    вызываться не должна, см. app.py, используй generate_door_spec_excel() как fallback).
    2026-07-30/31."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Спецификация"

    header_font = Font(bold=True, size=14)
    sub_font = Font(bold=True, size=11)

    name = (params.get('custom_name') or '').strip() or "Дверь межкомнатная"
    ws['A1'] = name
    ws['A1'].font = header_font
    ws['A2'] = "Тип: Межкомнатная" + (f" | {size_label}" if size_label else "")
    ws['A2'].font = Font(size=10, italic=True)
    ws['A3'] = f"Дата: {datetime.now().strftime('%d.%m.%Y')}"
    ws['A3'].font = Font(size=10, italic=True)

    row = 5
    ws.cell(row=row, column=1, value="Статья").font = sub_font
    ws.cell(row=row, column=1).fill = HEADER_FILL
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
    ws.merge_cells(start_row=row, start_column=6, end_row=row, end_column=7)
    for col in (1, 6, 8):
        ws.cell(row=row, column=col).fill = HEADER_FILL
    ws.cell(row=row, column=6, value="Примечание").font = sub_font
    ws.cell(row=row, column=8, value="Сумма, ₽").font = sub_font
    row += 1

    for art_name, data in result.get('articles', {}).items():
        ws.cell(row=row, column=1, value=art_name)
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
        ws.cell(row=row, column=6, value=data.get('unit', ''))
        ws.merge_cells(start_row=row, start_column=6, end_row=row, end_column=7)
        ws.cell(row=row, column=8, value=data.get('sum', 0))
        for col in range(1, 9):
            ws.cell(row=row, column=col).border = THIN_BORDER
        row += 1

    row += 1
    ws.cell(row=row, column=1, value="Итого себестоимость:").font = header_font
    ws.cell(row=row, column=8, value=result.get('total_cost', 0)).font = header_font
    row += 1
    ws.cell(row=row, column=1, value="Накладные:")
    ws.cell(row=row, column=8, value=result.get('overhead', 0))
    row += 1
    ws.cell(row=row, column=1, value="Итого с накладными:").font = sub_font
    ws.cell(row=row, column=8, value=result.get('total_with_overhead', 0)).font = sub_font
    row += 1
    margin_pct = result.get('margin_percent', 0) * 100
    ws.cell(row=row, column=1, value=f"Маржа ({margin_pct:.0f}%):")
    ws.cell(row=row, column=8, value=result.get('margin', 0))
    row += 1
    ws.cell(row=row, column=1, value="Цена продажи:").font = header_font
    ws.cell(row=row, column=8, value=result.get('selling_price', 0)).font = header_font

    for i, w in enumerate([18, 14, 14, 14, 14, 16, 16, 16], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    # --- Роспись «от материалов» — новый лист, размеры + состав каждой детали ---
    ws2 = wb.create_sheet("Роспись по материалам")
    ws2['A1'] = "Роспись себестоимости по материалам (справочно, от сырья)"
    ws2['A1'].font = header_font
    ws2.merge_cells('A1:J1')
    ws2['A2'] = ("Параллельный расчёт «от материалов» — не влияет на цену продажи выше, "
                 "показывает физический состав полотна.")
    ws2['A2'].font = Font(size=9, italic=True)
    ws2.merge_cells('A2:J2')

    r = 4
    headers = ["Деталь", "Толщина, мм", "Ширина, мм", "Длина, мм", None, None, None, "Кол-во",
               "Себест-ть за ед., ₽", "Себест-ть за компл., ₽"]
    for col, h in enumerate(headers, start=1):
        if h is None:
            continue
        c = ws2.cell(row=r, column=col, value=h)
        c.font, c.fill, c.border, c.alignment = sub_font, HEADER_FILL, THIN_BORDER, CENTER
    r += 1

    all_parts = list(mc_result.get('parts', [])) + list(mc_result.get('hardware', []))
    for p in all_parts:
        thickness, width, length = _parse_part_dimensions(p['name'])
        vals = [p['name'], thickness, width, length, None, None, None, p['qty'],
                round(p['unit_cost'], 2), round(p['line_total'], 2)]
        for col, v in enumerate(vals, start=1):
            c = ws2.cell(row=r, column=col, value=v)
            c.border = THIN_BORDER
            if col != 1:
                c.alignment = Alignment(horizontal='center')
        r += 1

        materials = p.get('materials')
        if not materials:
            continue
        # у подтаблицы материалов колонки 3/4 — «полный расход» (сколько реально
        # расходуется/оплачивается материала, с запасом на пропил пилой/раскрой
        # партией), 5/6 — «готовый размер» (чистый размер В детали ПОСЛЕ обрезки,
        # готово ≤ расход всегда), 7 — «шт» (кол-во отдельных заготовок = Кол-во
        # ÷ площадь/длина ОДНОЙ заготовки из «расход»). Показываем ТОЛЬКО там, где
        # формула даёт размер однозначно (см. imcost._filenka_items и др. — 5-й
        # элемент кортежа materials, None если позиция — доля общего листа на
        # партию деталей). Колонка 2 (Толщина у детали строкой выше) — под Ед.
        mat_headers = ["Материал", "Ед.", "Ширина расход, мм", "Длина расход, мм",
                       "Ширина готово, мм", "Длина готово, мм", "шт", "Кол-во", "Цена, ₽", "Сумма, ₽"]
        for col, h in enumerate(mat_headers, start=1):
            c = ws2.cell(row=r, column=col, value=h)
            c.font = Font(italic=True, size=9)
            c.fill = SUB_HEADER_FILL
        r += 1
        for mat_name, mat_qty, mat_unit, mat_price, mat_dims in materials:
            if mat_dims:
                gross_w, gross_l, net_w, net_l = mat_dims
            else:
                gross_w = gross_l = net_w = net_l = None
            pcs = imcost.piece_count(mat_qty, mat_unit, mat_dims)
            vals = [f"  {mat_name}", mat_unit, gross_w, gross_l, net_w, net_l,
                    round(pcs, 2) if pcs is not None else None,
                    round(mat_qty, 4), mat_price, round(mat_qty * mat_price, 2)]
            for col, v in enumerate(vals, start=1):
                c = ws2.cell(row=r, column=col, value=v)
                if col != 1:
                    c.alignment = Alignment(horizontal='center')
            r += 1

    if mc_result.get('labor'):
        r += 1
        ws2.cell(row=r, column=1, value="Трудозатраты").font = sub_font
        ws2.cell(row=r, column=1).fill = HEADER_FILL
        r += 1
        for lb in mc_result['labor']:
            vals = [lb['name'], None, None, None, None, None, None, lb['qty'], round(lb['unit_cost'], 2),
                    round(lb['line_total'], 2)]
            for col, v in enumerate(vals, start=1):
                c = ws2.cell(row=r, column=col, value=v)
                c.border = THIN_BORDER
                if col != 1:
                    c.alignment = Alignment(horizontal='center')
            r += 1

    r += 1
    ws2.cell(row=r, column=1, value="Итого по материалам:").font = header_font
    ws2.cell(row=r, column=10, value=round(mc_result.get('total_cost', 0), 2)).font = header_font

    for i, w in enumerate([40, 10, 13, 13, 13, 13, 8, 10, 14, 16], start=1):
        ws2.column_dimensions[get_column_letter(i)].width = w

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
