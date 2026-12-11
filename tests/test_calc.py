import os
import sys

# Тест запускается как отдельный файл, поэтому корень репозитория
# нужно добавить в пути импорта вручную.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import calculator

print("=" * 60)
print("ТЕСТ 1: Базовая дверь EI-60 900x2100, металл 1.2мм")
print("=" * 60)

params = {
    'door_type': 'ei60',
    'panels': 1,
    'width': 900,
    'height': 2100,
    'metal_thickness': 1.2,
    'opening': 'outer',
    'minplita_type': 'dpm',
}

try:
    result = calculator.calculate_cost(params)
    print(f"✅ Расчёт успешен!")
    print(f"   Себестоимость: {result['total_cost']} ₽")
    print(f"   С накладными:  {result['total_with_overhead']} ₽")
    print(f"   Цена клиенту:  {result['selling_price']} ₽")
    print(f"   Цена по прайсу: {result['base_price']} ₽")
except Exception as e:
    print(f"❌ ОШИБКА: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()

print()
print("=" * 60)
print("ТЕСТ 2: Дверь с доводчиком и стеклом")
print("=" * 60)

params2 = {
    'door_type': 'ei60',
    'panels': 1,
    'width': 900,
    'height': 2100,
    'metal_thickness': 1.2,
    'opening': 'outer',
    'minplita_type': 'dpm',
    'closer': 'standard',
    'glazing_type': 'pp_small_300x400',
    'glass_width': 300,
    'glass_height': 400,
}

try:
    result2 = calculator.calculate_cost(params2)
    print(f"✅ Расчёт успешен!")
    print(f"   Себестоимость: {result2['total_cost']} ₽")
    print(f"   Цена клиенту:  {result2['selling_price']} ₽")
except Exception as e:
    print(f"❌ ОШИБКА: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()

print()
print("=" * 60)
print("ТЕСТ 3: Дверь БЕЗ минплиты (однолистовая)")
print("=" * 60)

params3 = {
    'door_type': 'tech_single',
    'panels': 1,
    'width': 900,
    'height': 2100,
    'metal_thickness': 1.2,
    'opening': 'outer',
    'minplita_type': 'none',
}

try:
    result3 = calculator.calculate_cost(params3)
    print(f"✅ Расчёт успешен!")
    print(f"   Себестоимость: {result3['total_cost']} ₽")
    print(f"   Цена клиенту:  {result3['selling_price']} ₽")
except Exception as e:
    print(f"❌ ОШИБКА: {type(e).__name__}: {e}")
    import traceback
    traceback.print_exc()