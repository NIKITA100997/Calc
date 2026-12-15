"""Проверка прямой зависимости наряда от справочников калькулятора.

Запуск: python tests/test_naryad_labels.py

Смысл: любая новая позиция в списочном параметре калькулятора обязана иметь
подпись (и формулу стекла, если это остекление) — тогда она сама попадает в
наряд, без правок генератора. Скрипт падает, если подпись/формула забыты или
если наряд перестал брать названия из калькулятора.
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import openpyxl

import calculator as calc
import naryad_generator as ng
from backend.routers.calculator_pp import DEFAULT_PP_PARAMS

errors = []


def check(cond, msg):
    if not cond:
        errors.append(msg)


# 1. Полнота справочников подписей
for name, items, labels in (
    ('FRAMES', calc.FRAMES, calc.FRAME_LABELS),
    ('GLAZING_PP', calc.GLAZING_PP, calc.GLAZING_LABELS),
    ('GLAZING_TECH', calc.GLAZING_TECH, calc.GLAZING_LABELS),
    ('BUMPERS', calc.BUMPERS, calc.BUMPER_LABELS),
    ('FRAMUGI', calc.FRAMUGI, calc.FRAMUGA_LABELS),
    ('GRILLES_LUKES', calc.GRILLES_LUKES, calc.GRILLE_LUKE_LABELS),
    ('THRESHOLDS', calc.THRESHOLDS, calc.THRESHOLD_LABELS),
    ('LOCKS', calc.LOCKS, calc.LOCK_LABELS),
    ('HANDLES', calc.HANDLES, calc.HANDLE_LABELS),
    ('CYLINDERS', calc.CYLINDERS, calc.CYLINDER_LABELS),
    ('CLOSERS', calc.CLOSERS, calc.CLOSER_LABELS),
    ('PAINT_TYPES', {k: 0 for k in calc.PAINT_TYPES}, calc.PAINT_TYPE_LABELS),
):
    missing = [k for k in items if k not in labels]
    check(not missing, f'{name}: нет подписи в справочнике — {missing}')

for key in list(calc.GLAZING_PP) + list(calc.GLAZING_TECH):
    if key != 'none':
        check(key in calc.GLAZING_FORMULAS, f'GLAZING_FORMULAS: нет формулы для {key}')


def make_naryad(params, filename):
    path = ng.generate_naryad_excel(
        {'params': params, 'shilda_num': 'TEST', 'editable': {}, 'scheme_image': None},
        output_filename=filename,
    )
    wb = openpyxl.load_workbook(path)
    return wb, wb[ng.SHEET_NAME], path


# 2. Наряд берёт названия из калькулятора
base = copy.deepcopy(DEFAULT_PP_PARAMS)
base.update(
    panels=2,
    glazing_type='pp_sm4_26', glass_width=400, glass_height=600, glazing_qty=2,
    frame='volume_zinc', frame_position='petlevaya',
    has_extra_frame=True, extra_frame='round_no_zinc',
    glass_position_mode='standard',
    glazing2_type='tech_zak_24', glass2_width=300, glass2_height=400,
    frame2='simple_no_zinc', frame2_position='pritvornaya', _g2_same=False,
    glass2_position_mode='standard',
    closer='standard', closer_on_both=True, closer2='recessed',
    threshold='low_14mm', lock='apex_1900zn', handle='separate_chrome',
    cylinder='kl_vert_40_40', paint_type='muar',
    zaklepki_painter_qty=12, zaklepki_assembler_qty=5,
    extra_solutions=['prep_gerkon'], extra_solutions_qty={'prep_gerkon': 2},
    luke_width_mm=200, luke_height_mm=200, nalichnik_zinc=True,
)
wb, ws, path = make_naryad(base, 'test_labels.xlsx')
try:
    check(calc.THRESHOLD_LABELS['low_14mm'] in str(ws['G10'].value), 'порог: в наряде не название из калькулятора')
    check(calc.FRAME_LABELS['volume_zinc'] in str(ws['F16'].value), 'рамка раб. створки: нет названия из калькулятора')
    check(calc.FRAME_LABELS['simple_no_zinc'] in str(ws['F16'].value), 'рамка доп. створки: нет названия из калькулятора')
    check(calc.FRAME_LABELS['round_no_zinc'] in str(ws['F17'].value), 'доп. рамка: не попала в строку 17')
    check(calc.GLAZING_LABELS['pp_sm4_26'] in str(ws['F18'].value), 'остекление раб. створки: нет названия')
    check(calc.GLAZING_FORMULAS['pp_sm4_26'] in str(ws['G18'].value), 'остекление раб. створки: нет формулы')
    check('×2 шт.' in str(ws['F18'].value), 'остекление раб. створки: нет количества')
    check(calc.GLAZING_LABELS['tech_zak_24'] in str(ws['F19'].value), 'остекление доп. створки: нет названия')
    check(calc.GLAZING_FORMULAS['tech_zak_24'] in str(ws['G19'].value), 'остекление доп. створки: нет формулы')
    check('притворная' in str(ws['B66'].value), 'позиционирование рамки доп. створки не попало в примечание')
    check('Наличник: оцинкованный' in str(ws['B66'].value), 'оцинковка наличника не попала в примечание')
    check('(2 шт.)' in str(ws['B66'].value), 'количество доп. решения не попало в примечание')
    check(str(ws['D43'].value) == '12 шт', f"заклёпки у маляра: {ws['D43'].value!r}")
    check(str(ws['C61'].value) == '5 шт', f"заклёпки у сборщика: {ws['C61'].value!r}")
    check('₽' not in str(ws['C47'].value) and '₽' not in str(ws['C48'].value), 'в названиях замка/ручки осталась цена')
    check('доп. ств.' in str(ws['C54'].value), 'доводчик второй створки не попал в наряд')
    check(str(ws['D41'].value) == calc.PAINT_TYPE_LABELS['muar'], f"тип покрытия: {ws['D41'].value!r}")
finally:
    wb.close()
    if os.path.exists(path):
        os.remove(path)

if errors:
    print('❌ НАЙДЕНЫ ПРОБЛЕМЫ:')
    for e in errors:
        print('  -', e)
    sys.exit(1)

print('✅ Все справочники полны, наряд берёт названия из калькулятора.')
