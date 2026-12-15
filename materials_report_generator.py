"""
Отчёт по суммарному расходу материалов (металл/минплита/краска) на весь заказ —
для снабжения (закупки). Только позиции ПП (calc_kind not in NON_PP_CALC_KINDS) —
единственный калькулятор, где calculate_cost() отдаёт структурированные величины
расхода (metal_kg/minplita_kg/paint_zones), см. решение пользователя 2026-08-05.

Внутренний документ снабжения, не клиентский бланк — генерируется с нуля через
openpyxl (без Excel-шаблона), не логируется в БД documents (там CHECK-constraint
на doc_type ограничен 'kp_excel'/'naryad'/'pasport', расширять ради внутреннего
документа не стали).
"""

import os
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
import calculator as calc

OUTPUT_DIR = "materials_output"

HEADER_FILL = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")


def compute_materials_totals(items):
    """Пересчитывает calculator.calculate_cost(item) для каждой позиции (item уже
    содержит все нужные параметры калькулятора — см. {**params, **result} при
    "Добавить в КП") и суммирует расход по ключу материала. Работает и для позиций,
    сохранённых ДО появления зонального расчёта краски — calculate_cost() сам
    подставит дефолты (.get с fallback) для отсутствующих полей.

    Возвращает список словарей {material, qty, unit, cost}, отсортированный по
    названию материала — только ИТОГИ по заказу (без разбивки по позициям, решение
    пользователя 2026-08-05)."""
    totals = {}

    def _add(key, label, qty, unit, cost):
        t = totals.setdefault(key, {'material': label, 'qty': 0.0, 'unit': unit, 'cost': 0.0})
        t['qty'] += qty
        t['cost'] += cost

    for item in items:
        result = calc.calculate_cost(item)
        metal_thickness = item.get('metal_thickness', 0)
        _add(f"metal_{metal_thickness}", f"Металл {metal_thickness}мм",
             result.get('metal_kg', 0), 'кг', result['articles'].get('Металл', {}).get('sum', 0))

        minplita_type = item.get('minplita_type', 'dpm')
        minplita_kg = result.get('minplita_kg', 0)
        if minplita_kg:
            label = {'dpm': f'Минплита {calc.MINPLITA_DPM} кг/м³',
                      'dtm': f'Минплита {calc.MINPLITA_DTM} кг/м³'}.get(minplita_type, 'Минплита')
            _add(f"minplita_{minplita_type}", label, minplita_kg, 'кг',
                 result['articles'].get('Минплита', {}).get('sum', 0))

        for zone in result.get('paint_zones', []):
            ral = zone.get('ral') or '—'
            _add(f"paint_{ral}", f"Краска RAL {ral}", zone['kg'], 'кг', zone['cost'])

    return [totals[k] for k in sorted(totals.keys())]


def generate_materials_report_excel(items, order_label, output_filename=None):
    """items — список ПП-позиций (уже отфильтрованных по calc_kind), order_label —
    строка для шапки документа (например "ID 42 | Заказ Иванов")."""
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)

    if output_filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"Расход_материалов_{timestamp}.xlsx"
    output_path = os.path.join(OUTPUT_DIR, output_filename)

    totals = compute_materials_totals(items)

    wb = Workbook()
    ws = wb.active
    ws.title = "Расход материалов"

    ws["A1"] = "РАСХОД МАТЕРИАЛОВ ПО ЗАКАЗУ"
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = order_label
    ws["A2"].font = Font(size=10)
    ws["A3"] = f"Позиций (ПП): {len(items)}  |  Сформировано: {datetime.now().strftime('%d.%m.%Y %H:%M')}"
    ws["A3"].font = Font(size=9, italic=True)

    header_row = 5
    headers = ["Материал", "Кол-во", "Ед.", "Сумма, ₽"]
    for col, title in enumerate(headers, start=1):
        c = ws.cell(row=header_row, column=col, value=title)
        c.font = Font(bold=True, size=10)
        c.fill = HEADER_FILL
        c.alignment = Alignment(horizontal="center")

    row = header_row + 1
    total_cost = 0.0
    for t in totals:
        ws.cell(row=row, column=1, value=t['material']).font = Font(size=10)
        ws.cell(row=row, column=2, value=round(t['qty'], 2)).alignment = Alignment(horizontal="right")
        ws.cell(row=row, column=3, value=t['unit']).alignment = Alignment(horizontal="center")
        ws.cell(row=row, column=4, value=round(t['cost'])).alignment = Alignment(horizontal="right")
        total_cost += t['cost']
        row += 1

    ws.cell(row=row, column=1, value="ИТОГО").font = Font(bold=True, size=10)
    ws.cell(row=row, column=4, value=round(total_cost)).font = Font(bold=True, size=10)

    ws.column_dimensions['A'].width = 30
    ws.column_dimensions['B'].width = 12
    ws.column_dimensions['C'].width = 8
    ws.column_dimensions['D'].width = 14

    wb.save(output_path)
    return output_path
