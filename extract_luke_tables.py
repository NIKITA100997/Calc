# -*- coding: utf-8 -*-
"""Перегенерация luke_metal_tables.py из книги «Теоретический расчет металла ЛЮКИ.xlsx».

Источник: «Примеры ПП/Теоретический расчет металла ЛЮКИ.xlsx», лист «Лист1».
Строки — ширина люка (400…1350), столбцы — высота (400…2050), значение —
количество листов 1,2х1250х2200 на один люк.

Пробелы источника дозаполняются (решение пользователя):
  * строка ширины 750 — линейной интерполяцией между 700 и 800;
  * строки 1200/1300/1350 выше 1100 мм — линейной экстраполяцией по ширине
    (от значений 1000 и 1100).
Все дозаполненные ячейки перечислены в LUKE_INTERPOLATED_CELLS.

Запуск:  python extract_luke_tables.py
"""
import os
import sys
import unicodedata

from openpyxl import load_workbook

BASE = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(BASE, 'Примеры ПП')
OUT = os.path.join(BASE, 'luke_metal_tables.py')

HEADER = '''"""
Таблица расхода металла для люка (листы 1,2х1250х2200), извлечена программно
из "Примеры ПП/Теоретический расчет металла ЛЮКИ.xlsx" — не редактировать руками,
при изменении источника перегенерировать через extract_luke_tables.py.

Структура: LUKE_METAL_TABLE[ширина_до_мм][высота_до_мм] = кол-во листов
Люк однопольный ОБН-4с, П.63 (расчёт на лист 1,2х1250х2200).
"""

LUKE_SHEET_LENGTH_M = 2.2
LUKE_SHEET_WIDTH_M = 1.25
LUKE_SHEET_THICKNESS_MM = 1.2

LUKE_METAL_TABLE = {
'''

FOOTER = '''}

# Ячейки, которых нет в источнике: заполнены интерполяцией/экстраполяцией.
LUKE_INTERPOLATED_CELLS = {
'''

TAIL = '''}


def get_luke_metal_sheets(width, height):
    """Кол-во листов на люк по таблице (ближайшие большие ширина и высота).

    None — если размер выходит за пределы таблицы.
    """
    best = None
    best_sum = float('inf')
    for width_max, row in LUKE_METAL_TABLE.items():
        if width > width_max:
            continue
        for height_max, sheets in row.items():
            if height > height_max:
                continue
            s = width_max + height_max
            if s < best_sum:
                best_sum = s
                best = sheets
    return best
'''


def find_source():
    for name in sorted(os.listdir(SRC_DIR)):
        norm = unicodedata.normalize('NFC', name)
        if norm.lower().endswith('.xlsx') and 'ЛЮКИ' in norm.upper():
            return os.path.join(SRC_DIR, name)
    raise FileNotFoundError('Не найден файл ЛЮКИ в %s' % SRC_DIR)


def read_table(path):
    wb = load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]
    heights = {}
    for c in range(3, ws.max_column + 1):
        v = ws.cell(row=6, column=c).value
        if isinstance(v, (int, float)):
            heights[c] = int(v)
    table = {}
    for r in range(7, 21):
        w = ws.cell(row=r, column=2).value
        if not isinstance(w, (int, float)):
            continue
        row = {}
        for c, h in heights.items():
            v = ws.cell(row=r, column=c).value
            if isinstance(v, (int, float)):
                row[h] = round(float(v), 2)
        if row:
            table[int(w)] = row
    return table


def fill_gaps(table):
    interpolated = {}
    base = {}
    all_heights = sorted({h for row in table.values() for h in row})

    # 1. Ширина 750 — середина между 700 и 800.
    if 750 not in table and 700 in table and 800 in table:
        row = {}
        for h in all_heights:
            a = table[700].get(h)
            b = table[800].get(h)
            if a is None or b is None:
                continue
            row[h] = round((a + b) / 2 + 1e-9, 1)
            base[(750, h)] = row[h]
            interpolated[(750, h)] = 'интерполяция по ширине 700/800'
        table[750] = row

    # 2. Ширины 1200/1300/1350 выше 1100 мм — экстраполяция от 1000 и 1100.
    for w in (1200, 1300, 1350):
        if w not in table:
            continue
        row = table[w]
        for h in all_heights:
            if h in row:
                continue
            a = table.get(1000, {}).get(h)
            b = table.get(1100, {}).get(h)
            if a is None or b is None:
                continue
            slope = (b - a) / 100.0
            row[h] = round(b + slope * (w - 1100) + 1e-9, 1)
            base[(w, h)] = row[h]
            interpolated[(w, h)] = 'экстраполяция по ширине 1000/1100'

    # 3. Расход не может убывать с ростом ширины или высоты: дозаполненная
    # ячейка зажимается в коридор между соседями (значения источника не трогаем).
    for _ in range(20):
        changed = False
        for (w, h) in sorted(interpolated):
            row = table[w]
            lo = None
            hi = None
            for h2, v in row.items():
                if h2 < h and (lo is None or v > lo):
                    lo = v
                if h2 > h and (hi is None or v < hi):
                    hi = v
            for w2, r2 in table.items():
                v = r2.get(h)
                if v is None:
                    continue
                if w2 < w and (lo is None or v > lo):
                    lo = v
                if w2 > w and (hi is None or v < hi):
                    hi = v
            v = base[(w, h)]
            if lo is not None and v < lo:
                v = lo
            if hi is not None and v > hi:
                v = hi if (lo is None or lo <= hi) else lo
            v = round(v + 1e-9, 1)
            if v != row[h]:
                row[h] = v
                changed = True
        if not changed:
            break
    return interpolated


def render(table, interpolated):
    lines = [HEADER]
    for w in sorted(table):
        row = table[w]
        body = ', '.join('%d: %s' % (h, repr(row[h])) for h in sorted(row))
        lines.append('    %d: {%s},\n' % (w, body))
    lines.append(FOOTER)
    for (w, h) in sorted(interpolated):
        lines.append("    (%d, %d): '%s',\n" % (w, h, interpolated[(w, h)]))
    lines.append(TAIL)
    return ''.join(lines)


def main():
    src = find_source()
    table = read_table(src)
    source_cells = sum(len(r) for r in table.values())
    interpolated = fill_gaps(table)
    text = render(table, interpolated)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)
    print('Источник :', src)
    print('Записано :', OUT)
    print('Ширин    :', len(table), '| ячеек источника:', source_cells,
          '| дозаполнено:', len(interpolated))
    return 0


if __name__ == '__main__':
    sys.exit(main())
