# -*- coding: utf-8 -*-
"""Перегенерация metal_consumption_tables.py из книги-источника.

Источник: «Примеры ПП/Теоретический расчет металла (2).xlsx», лист «2200-1250».
Запуск:  python extract_metal_tables.py

Распознаются три вида ячеек:
  * число                      -> листы 2200 (например 2.3 -> {2.2: 2.3})
  * «2500-2,3»                 -> длина листа - количество
  * «1,2 листа 2200 ; 2 листа 2500» -> количество - длина листа
Любая другая запись вызывает ошибку — таблица не собирается «вслепую».
"""
import os
import re
import sys
import unicodedata

from openpyxl import load_workbook

BASE = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(BASE, 'Примеры ПП')
SHEET = '2200-1250'
OUT = os.path.join(BASE, 'metal_consumption_tables.py')

# Порядок вариантов в файле (как в исходной таблице кода).
VARIANT_ORDER = [
    'ПП-60, однопольные 63 полотно с наличником',
    'ПП-60, однопольные 63 полотно без наличника',
    'ПП-60, двупольные 63 полотно с наличником рабочая 900',
    'ПП-60, двупольные 63 полотно без наличника(1020)',
    'ПП-60, однопольные 53 полотно без наличника',
    'ПП-60, двупольные 63 полотно с наличником рабочая 1020',
]

NUM = r'\d+(?:[.,]\d+)?'
RE_LEN_COUNT = re.compile(r'^\s*(2200|2500)\s*[-–—]\s*(%s)\s*$' % NUM)
RE_COUNT_LEN = re.compile(r'^\s*(%s)\s*(?:лист(?:а|ов)?)?\s*[-–—]?\s*(2200|2500)\s*$' % NUM,
                          re.IGNORECASE)

HEADER = '''"""
Таблицы фактического расхода металла (кол-во листов 2200/2500х1250мм)
для дверей ПП-60, извлечены программно из "Примеры ПП/Теоретический
расчет металла (2).xlsx", лист "2200-1250" — не редактировать руками,
при изменении источника перегенерировать через extract_metal_tables.py.

Структура: PP60_METAL_TABLES[имя_варианта][ширина_до_мм][высота_до_мм]
  = {длина_листа_м: кол-во_листов, ...}

Виды ячеек источника: число (листы 2200), «2500-2,3» (длина-количество),
«1,2 листа 2200 ; 2 листа 2500» (количество-длина).
"""

PP60_METAL_TABLES = {
'''


def find_source():
    for name in sorted(os.listdir(SRC_DIR)):
        norm = unicodedata.normalize('NFC', name)
        if (norm.lower().endswith('.xlsx')
                and 'Теоретический расчет металла' in norm
                and 'ЛЮКИ' not in norm.upper()):
            return os.path.join(SRC_DIR, name)
    raise FileNotFoundError('Не найден файл-источник в %s' % SRC_DIR)


def _num(text):
    return float(text.replace(',', '.'))


def _length(raw):
    return 2.5 if raw == '2500' else 2.2


def parse_cell(value):
    """Ячейка источника -> {длина_листа_м: кол-во} либо None, если ячейка пустая."""
    if value is None or value == '':
        return None
    if isinstance(value, (int, float)):
        return {2.2: float(value)}
    text = str(value).strip()
    spec = {}
    for part in text.split(';'):
        part = part.strip()
        if not part:
            continue
        m = RE_LEN_COUNT.match(part)
        if m:
            spec[_length(m.group(1))] = _num(m.group(2))
            continue
        m = RE_COUNT_LEN.match(part)
        if m:
            spec[_length(m.group(2))] = _num(m.group(1))
            continue
        raise ValueError('Неразобранная ячейка источника: %r' % value)
    return spec or None


def read_blocks(path):
    wb = load_workbook(path, data_only=True)
    ws = wb[SHEET]
    titles = []
    for r in range(1, ws.max_row + 1):
        v = ws.cell(row=r, column=2).value
        if isinstance(v, str) and ('ПП-60' in v or 'Технические' in v):
            titles.append((r, v.strip()))

    blocks = {}
    for trow, title in titles:
        hrow = trow + 2
        heights = []
        for c in range(3, ws.max_column + 1):
            h = ws.cell(row=hrow, column=c).value
            if isinstance(h, (int, float)):
                heights.append((c, int(h)))
        rows = []
        r = hrow + 1
        while r <= ws.max_row:
            w = ws.cell(row=r, column=2).value
            if not isinstance(w, (int, float)):
                break
            cells = {}
            for c, h in heights:
                spec = parse_cell(ws.cell(row=r, column=c).value)
                if spec:
                    cells[h] = spec
            rows.append((int(w), cells))
            r += 1
        blocks[title] = rows
    return blocks


def _fmt(value):
    return repr(float(value))


def _fmt_spec(spec):
    return '{%s}' % ', '.join('%s: %s' % (_fmt(k), _fmt(v)) for k, v in spec.items())


def render(blocks):
    lines = [HEADER]
    used = set()
    for variant in VARIANT_ORDER:
        rows = None
        for title, data in blocks.items():
            if title.strip().lower() == variant.strip().lower():
                rows = data
                used.add(title)
                break
        if rows is None:
            raise KeyError('В источнике нет блока «%s»' % variant)
        lines.append("    '%s': {\n" % variant)
        for width, cells in rows:
            body = ', '.join('%d: %s' % (h, _fmt_spec(spec)) for h, spec in cells.items())
            lines.append('        %d: {%s},\n' % (width, body))
        lines.append('    },\n')
    lines.append('}\n')
    skipped = [t for t in blocks if t not in used]
    return ''.join(lines), skipped


def main():
    src = find_source()
    blocks = read_blocks(src)
    text, skipped = render(blocks)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)
    total = sum(len(cells) for v in VARIANT_ORDER for _w, cells in
                next(d for t, d in blocks.items() if t.strip().lower() == v.strip().lower()))
    print('Источник :', src)
    print('Записано :', OUT)
    print('Вариантов:', len(VARIANT_ORDER), '| записей:', total)
    if skipped:
        print('Пропущены блоки источника:', skipped)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
