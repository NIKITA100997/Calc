"""Наценки и скидки по позиции заказа и по заказу в целом.

Чистая математика без БД и калькулятора — её можно проверить отдельно и
переиспользовать в database.py и в роутах заказов.

Схема (решение пользователя):
  1. base_unit_price — цена из расчёта (или вписанная вручную), ₽ за штуку;
  2. наценка/скидка позиции — процент и рубли за штуку, применяются к базе;
  3. наценка/скидка заказа — процент и рубли на весь заказ, распределяются
     пропорционально сумме позиции (цена × количество) поверх цены позиции.

Проценты — обычные числа: 10 = +10 %, -5 = скидка 5 %.
Рубли — целые, цена за штуку тоже целая.
"""


def _to_float(value, default=0.0):
    """Число из чего угодно (None/строка/мусор → default)."""
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    if result != result or result in (float('inf'), float('-inf')):
        return default
    return result


def apply_item_adjustment(base_unit_price, markup_pct=0.0, markup_rub=0.0):
    """Цена за штуку после наценки/скидки позиции, ₽ (целое, не меньше нуля).

    Сначала процент от базовой цены, затем рубли за штуку.
    """
    base = _to_float(base_unit_price)
    price = base * (1 + _to_float(markup_pct) / 100.0) + _to_float(markup_rub)
    return max(0.0, float(round(price)))


def apply_order_adjustment(prices_qty, order_pct=0.0, order_rub=0.0):
    """Распределяет наценку/скидку заказа по позициям пропорционально их сумме.

    prices_qty — последовательность пар (цена_за_штуку_после_наценки_позиции, количество).
    Возвращает список итоговых цен за штуку (целые ₽) в том же порядке.

    Сумма «цена × количество» после распределения равна целевой сумме заказа
    (если её можно набрать целыми ценами за штуку; иначе отличается не больше
    чем на количество дверей в одной позиции).
    """
    items = [(max(0.0, _to_float(price)), max(1, int(_to_float(qty, 1)))) for price, qty in prices_qty]
    if not items:
        return []

    totals = [price * qty for price, qty in items]
    sum_before = sum(totals)
    target = max(0.0, sum_before * (1 + _to_float(order_pct) / 100.0) + _to_float(order_rub))
    target = float(round(target))

    if abs(_to_float(order_pct)) < 1e-9 and abs(_to_float(order_rub)) < 1e-9:
        return [float(round(price)) for price, _ in items]

    # Если все цены нулевые, пропорционально делить нечего — раскладываем поровну
    # на каждую дверь (вес = количество).
    weights = totals if sum_before > 0 else [float(qty) for _, qty in items]
    weight_sum = sum(weights) or 1.0

    units = [
        max(0, int(round(target * weight / weight_sum / qty)))
        for (_, qty), weight in zip(items, weights)
    ]

    # Остаток от округления добираем целыми рублями: каждый +1 ₽ к цене позиции
    # добавляет к сумме заказа её количество.
    residual = int(round(target)) - sum(unit * qty for unit, (_, qty) in zip(units, items))
    guard = 0
    while residual != 0 and guard < 10000:
        guard += 1
        step = 1 if residual > 0 else -1
        candidates = [
            (index, qty)
            for index, (_, qty) in enumerate(items)
            if step > 0 or units[index] > 0
        ]
        if not candidates:
            break
        best = None
        for index, qty in candidates:
            if abs(residual) >= qty and (best is None or qty > best[1]):
                best = (index, qty)
        if best is None:
            best = min(candidates, key=lambda pair: pair[1])
        units[best[0]] += step
        residual -= step * best[1]

    return [float(unit) for unit in units]


def recalculate_items(items, order_pct=0.0, order_rub=0.0):
    """Полный пересчёт цен позиций заказа.

    items — последовательность словарей с ключами:
      id, quantity, base_unit_price, markup_pct, markup_rub.
    Возвращает список словарей {id, base_unit_price, unit_price, total_price}.
    """
    prepared = []
    for item in items:
        base = _to_float(item.get('base_unit_price'))
        qty = max(1, int(_to_float(item.get('quantity'), 1)))
        item_price = apply_item_adjustment(
            base,
            item.get('markup_pct', 0.0),
            item.get('markup_rub', 0.0),
        )
        prepared.append({
            'id': item.get('id'),
            'quantity': qty,
            'base_unit_price': base,
            'item_price': item_price,
        })

    units = apply_order_adjustment(
        [(row['item_price'], row['quantity']) for row in prepared],
        order_pct,
        order_rub,
    )

    result = []
    for row, unit in zip(prepared, units):
        result.append({
            'id': row['id'],
            'base_unit_price': row['base_unit_price'],
            'unit_price': unit,
            'total_price': unit * row['quantity'],
        })
    return result
