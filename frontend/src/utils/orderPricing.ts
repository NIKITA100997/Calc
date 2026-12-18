/**
 * Наценки и скидки по позиции заказа и по заказу в целом — зеркало order_pricing.py.
 *
 * Нужны просчёту, чтобы показать цену позиции с учётом наценки по двери и по
 * заказу (в заказе эти цены считает сервер). Правила и округление совпадают
 * с серверными: сначала процент позиции, затем рубли позиции, затем наценка
 * заказа распределяется пропорционально сумме позиции (цена × количество).
 */

const toNumber = (value: unknown, fallback = 0): number => {
  const num = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(num)) return fallback
  return num
}

/** Округление «половины к чётному», как в Python round(). */
export const roundHalfEven = (value: number): number => {
  const floor = Math.floor(value)
  const diff = value - floor
  if (Math.abs(diff - 0.5) < 1e-9) {
    return floor % 2 === 0 ? floor : floor + 1
  }
  return Math.round(value)
}

/** Цена за штуку после наценки/скидки позиции, ₽ (целое, не меньше нуля). */
export const applyItemAdjustment = (
  baseUnitPrice: unknown,
  markupPct: unknown = 0,
  markupRub: unknown = 0,
): number => {
  const base = toNumber(baseUnitPrice)
  const price = base * (1 + toNumber(markupPct) / 100) + toNumber(markupRub)
  return Math.max(0, roundHalfEven(price))
}

/**
 * Распределяет наценку/скидку заказа по позициям пропорционально их сумме.
 * pricesQty — пары [цена_за_штуку_после_наценки_позиции, количество].
 * Возвращает итоговые цены за штуку (целые ₽) в том же порядке.
 */
export const applyOrderAdjustment = (
  pricesQty: Array<[unknown, unknown]>,
  orderPct: unknown = 0,
  orderRub: unknown = 0,
): number[] => {
  const items = pricesQty.map(([price, qty]) => [
    Math.max(0, toNumber(price)),
    Math.max(1, Math.trunc(toNumber(qty, 1))),
  ] as [number, number])
  if (!items.length) return []

  const totals = items.map(([price, qty]) => price * qty)
  const sumBefore = totals.reduce((acc, value) => acc + value, 0)
  const pct = toNumber(orderPct)
  const rub = toNumber(orderRub)
  const target = roundHalfEven(Math.max(0, sumBefore * (1 + pct / 100) + rub))

  if (Math.abs(pct) < 1e-9 && Math.abs(rub) < 1e-9) {
    return items.map(([price]) => roundHalfEven(price))
  }

  const weights = sumBefore > 0 ? totals : items.map(([, qty]) => qty)
  const weightSum = weights.reduce((acc, value) => acc + value, 0) || 1

  const units = items.map(
    ([, qty], index) => Math.max(0, Math.trunc(roundHalfEven((target * weights[index]) / weightSum / qty))),
  )

  // Остаток от округления добираем целыми рублями, как на сервере.
  let residual = Math.trunc(target) - units.reduce((acc, unit, index) => acc + unit * items[index][1], 0)
  let guard = 0
  while (residual !== 0 && guard < 10000) {
    guard += 1
    const step = residual > 0 ? 1 : -1
    const candidates: Array<[number, number]> = []
    items.forEach(([, qty], index) => {
      if (step > 0 || units[index] > 0) candidates.push([index, qty])
    })
    if (!candidates.length) break
    let best: [number, number] | null = null
    for (const [index, qty] of candidates) {
      if (Math.abs(residual) >= qty && (best === null || qty > best[1])) best = [index, qty]
    }
    if (best === null) {
      best = candidates.reduce((min, pair) => (pair[1] < min[1] ? pair : min))
    }
    units[best[0]] += step
    residual -= step * best[1]
  }

  return units
}
