"""
Схема полотна для наряда-заказа — авто-раскладка блоков (остекление, вент.
решётка, лючки, отбойник, стекло фрамуги) с ручной коррекцией сдвигом.

Портировано из интерактивного JS-прототипа (артефакт "Редактор схемы полотна
для наряда"). Правила раскладки:

- Отбойник всегда вплотную к нижнему краю створки — жёсткое правило, без
  ручной коррекции по Y.
- Остекление/решётка/лючки центрируются стопкой сверху вниз над отбойником
  (если он есть), в порядке: остекление -> решётка -> лючки.
- Каждый блок ограничен так, чтобы не наложиться на соседа по стопке, не выйти
  за границы полотна и не залезть на отбойник — при вырожденном случае (места
  не хватает даже на дефолт) диапазон схлопывается в 0, а не переворачивается.
- Стекло фрамуги (если фрамуга остеклённая) ограничено собственным проёмом
  фрамуги, независимо от полотна.

Расчёт раскладки (`_build_scheme`) и её отрисовка в PIL — одна и та же
функция с флагом `dry_run`: правила позиционирования и клэмпинг выполняются
ОДИНАКОВО в обоих режимах, различается только то, пишутся ли пиксели в
картинку. Это единственный источник правды для раскладки, используемый и
`render_scheme` (итоговая картинка для наряда), и `compute_layout`
(раскладка в px + диапазоны коррекции для интерактивного JS-редактора на
фронтенде, без рисования) — гарантирует, что предпросмотр в редакторе
WYSIWYG совпадает с тем, что реально попадёт в наряд.
"""
from PIL import Image, ImageDraw, ImageFont

# 2026-12-15: без этого импорта _build_scheme падал с NameError на однопольных
# дверях (calc.get_hinges_1p_count в подсчёте петель) — схема полотна не строилась.
import calculator as calc

LINE = (60, 60, 60)
INK = (30, 28, 25)
DIM = (25, 25, 25)
BG = (255, 255, 255)
GLASS_FILL = (214, 226, 232)
GLASS_HATCH = (150, 175, 185)
VENT_FILL = (235, 232, 226)
BUMPER_FILL = (225, 218, 205)

GAP = 16
MARGIN = 24
BUMPER_H = 40
BUMPER_EDGE_GAP = 6


def _font(size, bold=False):
    try:
        path = "C:\\Windows\\Fonts\\arialbd.ttf" if bold else "C:\\Windows\\Fonts\\arial.ttf"
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


# ============================================================================
# ИЗВЛЕЧЕНИЕ ПАРАМЕТРОВ СХЕМЫ ИЗ ПАРАМЕТРОВ КАЛЬКУЛЯТОРА
# ============================================================================
FIXED_GLASS = {
    'pp_small_300x400': (300, 400),
    'pp_small_600x400': (600, 400),
    'tech_small_300x400': (300, 400),
    'tech_small_600x400': (600, 400),
    'pp_round_d400': (400, 400),
}


def extract_scheme_params(calc_params):
    """Достаёт из params калькулятора то, что нужно для отрисовки схемы полотна."""
    panels = int(calc_params.get('panels') or 1)
    width = int(calc_params.get('width') or 900)
    height = int(calc_params.get('height') or 2100)
    working_leaf_width = calc_params.get('working_leaf_width')
    if not working_leaf_width:
        working_leaf_width = int(width * 0.7) if panels == 2 else width
    else:
        working_leaf_width = int(working_leaf_width)
    opening_side = calc_params.get('opening_side', 'right')

    # Остекление створки 1 (основной / рабочей)
    glazing_type_raw = calc_params.get('glazing_type', 'none')
    if glazing_type_raw in ('none', None, ''):
        glazing_type_work = 'none'
    elif glazing_type_raw == 'pp_round_d400':
        glazing_type_work = 'round'
    else:
        glazing_type_work = 'rect'

    # Остекление створки 2 (притворной / нерабочей для 2-польных)
    g2_same = calc_params.get('_g2_same')
    if g2_same is None:
        g2_same = True if panels == 2 else False
    else:
        g2_same = bool(g2_same)

    glazing2_type_raw = calc_params.get('glazing2_type')
    if panels == 2:
        if glazing2_type_raw is None and g2_same:
            glazing2_type_raw = glazing_type_raw
        elif glazing2_type_raw in ('none', None, ''):
            glazing2_type_raw = 'none'
    else:
        glazing2_type_raw = 'none'

    if glazing2_type_raw in ('none', None, ''):
        glazing_type_sec = 'none'
    elif glazing2_type_raw == 'pp_round_d400':
        glazing_type_sec = 'round'
    else:
        glazing_type_sec = 'rect'

    # Дефолтные размеры, если стекло включено, но размеры не заполнены
    def_w1, def_h1 = FIXED_GLASS.get(glazing_type_raw, (300, 800))
    raw_w1 = calc_params.get('glass_width')
    glass_w = int(raw_w1) if raw_w1 and int(raw_w1) > 0 else (def_w1 if glazing_type_work != 'none' else 0)
    raw_h1 = calc_params.get('glass_height')
    glass_h = int(raw_h1) if raw_h1 and int(raw_h1) > 0 else (def_h1 if glazing_type_work != 'none' else 0)

    def_w2, def_h2 = FIXED_GLASS.get(glazing2_type_raw, (300, 800))
    if g2_same and glazing_type_work != 'none':
        glass_w_sec = glass_w
        glass_h_sec = glass_h
    else:
        raw_w2 = calc_params.get('glass2_width') or calc_params.get('glass_width_secondary')
        glass_w_sec = int(raw_w2) if raw_w2 and int(raw_w2) > 0 else (def_w2 if glazing_type_sec != 'none' else 0)
        raw_h2 = calc_params.get('glass2_height') or calc_params.get('glass_height_secondary')
        glass_h_sec = int(raw_h2) if raw_h2 and int(raw_h2) > 0 else (def_h2 if glazing_type_sec != 'none' else 0)

    # Определение активных створок с остеклением
    explicit_leaf = calc_params.get('glazing_leaf')
    if explicit_leaf in ('both', 'working', 'secondary'):
        glazing_leaf = explicit_leaf
    else:
        if panels == 2:
            has_w = glazing_type_work != 'none'
            has_s = glazing_type_sec != 'none'
            if has_w and has_s:
                glazing_leaf = 'both'
            elif has_s:
                glazing_leaf = 'secondary'
            elif has_w:
                glazing_leaf = 'working'
            else:
                glazing_leaf = 'none'
        else:
            glazing_leaf = 'working' if glazing_type_work != 'none' else 'none'

    glazing_type = 'round' if (glazing_type_work == 'round' or glazing_type_sec == 'round') else ('rect' if (glazing_type_work != 'none' or glazing_type_sec != 'none') else 'none')

    framuga_type_raw = calc_params.get('framuga_type', 'none')
    framuga_map = {'none': 'none', 'deaf_up_to_06': 'blind', 'deaf_nonstand': 'blind',
                   'with_glass': 'glass', 'with_vent': 'vent'}
    framuga_type = framuga_map.get(framuga_type_raw, 'none')
    framuga_h = calc_params.get('framuga_height_mm', 0)
    framuga_glass_w = calc_params.get('framuga_glass_width_mm', 0)
    framuga_glass_h = calc_params.get('framuga_glass_height_mm', 0)

    vent_count = calc_params.get('vent_grilles', 0)
    vent_w_mm = calc_params.get('vent_width_mm', 0)
    vent_h_mm = calc_params.get('vent_height_mm', 0)
    vent_pos_bottom_mm = calc_params.get('vent_pos_bottom_mm', 150)
    vent_anchor = calc_params.get('vent_anchor', 'center')
    lukes_count = calc_params.get('leaf_lukes', 0)
    luke_w_mm = calc_params.get('luke_width_mm', 0)
    luke_h_mm = calc_params.get('luke_height_mm', 0)

    pp_class = calc_params.get('pp_class', '')
    pp_variant = calc_params.get('pp_variant', '')
    is_framuga = (pp_class == 'framuga') or (pp_variant in ('framuga_deaf', 'framuga_glazed', 'framuga_vent'))
    if is_framuga:
        panels = 1
        working_leaf_width = width
        if pp_variant == 'framuga_glazed':
            glazing_type = 'rect'
            glazing_type_work = 'rect'
            glazing_leaf = 'working'
            if not glass_w:
                raw_gw = calc_params.get('glass_width')
                glass_w = int(raw_gw) if raw_gw and int(raw_gw) > 0 else 300
            if not glass_h:
                raw_gh = calc_params.get('glass_height')
                glass_h = int(raw_gh) if raw_gh and int(raw_gh) > 0 else 200
        elif pp_variant == 'framuga_vent':
            glazing_type = 'none'
            glazing_type_work = 'none'
            glazing_leaf = 'none'
            vent_count = 1
            if not vent_w_mm:
                raw_vw = calc_params.get('vent_width_mm') or calc_params.get('vent_width')
                vent_w_mm = int(raw_vw) if raw_vw and int(raw_vw) > 0 else 300
            if not vent_h_mm:
                raw_vh = calc_params.get('vent_height_mm') or calc_params.get('vent_height')
                vent_h_mm = int(raw_vh) if raw_vh and int(raw_vh) > 0 else 150
        else:
            glazing_type = 'none'
            glazing_type_work = 'none'
            glazing_leaf = 'none'
            vent_count = 0
    else:
        if vent_count is None or vent_count == 0:
            if calc_params.get('vent_grille') or calc_params.get('vent_grilles'):
                try:
                    vent_count = int(calc_params.get('vent_grilles') or 1)
                except Exception:
                    vent_count = 1
            else:
                vent_count = 0
        if not vent_w_mm:
            vent_w_mm = int(calc_params.get('vent_width') or 0)
        if not vent_h_mm:
            vent_h_mm = int(calc_params.get('vent_height') or 0)

    bumper_raw = calc_params.get('bumper', 'none')
    if bumper_raw == 'none':
        bumper_type = 'none'
    elif '2leaf' in bumper_raw or '2side' in bumper_raw:
        bumper_type = '2leaf'
    else:
        bumper_type = '1leaf'

    return dict(
        panels=panels, width=width, height=height, working_leaf_width=working_leaf_width,
        opening_side=opening_side, glazing_type=glazing_type,
        glazing_type_work=glazing_type_work, glazing_type_sec=glazing_type_sec,
        glass_w=glass_w, glass_h=glass_h,
        glazing_leaf=glazing_leaf, glass_w_sec=glass_w_sec, glass_h_sec=glass_h_sec,
        framuga_type=framuga_type, framuga_h=framuga_h,
        framuga_glass_w=framuga_glass_w, framuga_glass_h=framuga_glass_h,
        vent_count=vent_count, vent_w_mm=vent_w_mm, vent_h_mm=vent_h_mm,
        vent_pos_bottom_mm=vent_pos_bottom_mm, vent_anchor=vent_anchor,
        lukes_count=lukes_count, luke_w_mm=luke_w_mm, luke_h_mm=luke_h_mm,
        bumper_type=bumper_type, is_framuga=is_framuga,
    )


def get_active_blocks(p):
    """Список блоков, у которых есть смысл показать ручную коррекцию (для UI)."""
    blocks = []
    if p['glazing_leaf'] == 'both' and p['panels'] == 2:
        blocks.append(('glazing_working', '🪟 Остекление (раб. створка)'))
        blocks.append(('glazing_secondary', '🪟 Остекление (доп. створка)'))
    elif p['glazing_leaf'] == 'secondary' and p['panels'] == 2:
        blocks.append(('glazing_secondary', '🪟 Остекление (доп. створка)'))
    elif p['glazing_leaf'] == 'working' or (p['glazing_type'] != 'none' and p['panels'] == 1):
        blocks.append(('glazing_working', '🪟 Остекление'))
    if p['framuga_type'] == 'glass':
        blocks.append(('framuga', '⬛ Стекло фрамуги'))
    if p['vent_count'] > 0:
        blocks.append(('vent', '🌬 Вент. решётка'))
    if p['lukes_count'] > 0:
        blocks.append(('lukes', '⬜ Лючки'))
    return blocks


def _hatch_box(img, x0, y0, x1, y1, color, step=10):
    w, h = max(int(x1 - x0), 1), max(int(y1 - y0), 1)
    hatch = Image.new("L", (w, h), 0)
    hd = ImageDraw.Draw(hatch)
    xx = -h
    while xx < w:
        hd.line([xx, h, xx + h, 0], fill=255, width=1)
        xx += step
    layer = Image.new("RGB", (w, h), color)
    img.paste(layer, (int(x0), int(y0)), hatch)


def _build_scheme(calc_params, offsets, canvas_w, canvas_h, dry_run):
    """Общая раскладка + (если не dry_run) отрисовка PIL. `offsets` —
    словарь {key: {'dx':мм,'dy':мм}}, мутируется на месте (клэмпится под
    текущие параметры — так же, как в JS-прототипе), ОДИНАКОВО в обоих
    режимах. Возвращает (img_or_None, ranges, records):
    - `img` — холст RGBA (без обрезки) при dry_run=False, иначе None;
    - `ranges` — {key: (dxMin,dxMax,dyMin,dyMax)} в мм;
    - `records` — раскладка блоков в px для интерактивного редактора
      (см. `compute_layout`), заполняется всегда (дёшево, только числа).
    """
    p = extract_scheme_params(calc_params)
    ranges = {}
    records = {
        'leaves': {}, 'framuga_box': None, 'framuga_glass': None,
        'blocks': {}, 'block_bounds': {}, 'bumpers': {}, 'hinges': {},
        'handle': None, 'dims': {}, 'scale': None, 'mm': {},
    }

    width, height, panels = p['width'], p['height'], p['panels']
    framuga_type, framuga_h_mm = p['framuga_type'], p['framuga_h']

    pad = 120
    total_h_mm = height + (framuga_h_mm if framuga_type != 'none' else 0)
    scale = min(280 / max(width, total_h_mm * 0.55, 1), 0.17)
    W = width * scale
    H = height * scale
    # минимум 10px — защита от нулевой/крошечной высоты фрамуги (например, тип
    # выбрали, а высоту ещё не задали), иначе ниже уходим в отрицательные размеры
    FH = max(framuga_h_mm * scale, 10) if framuga_type != 'none' else 0
    records['scale'] = scale

    img = None
    d = None
    if not dry_run:
        img = Image.new("RGBA", (canvas_w, canvas_h), (255, 255, 255, 0))
        d = ImageDraw.Draw(img)

    x0 = pad
    y_top = 50
    y0 = y_top
    if framuga_type != 'none':
        fy0, fy1 = y_top, y_top + FH
        if not dry_run:
            d.rectangle([x0, fy0, x0 + W, fy1], outline=LINE, width=3)
        records['framuga_box'] = (x0, fy0, x0 + W, fy1)
        if framuga_type == 'glass':
            margin = 6
            fg_w_mm, fg_h_mm = p['framuga_glass_w'], p['framuga_glass_h']
            fg_w = fg_w_mm * scale if fg_w_mm > 0 else W - 12
            fg_h = fg_h_mm * scale if fg_h_mm > 0 else (fy1 - fy0) - 12
            # не даём стеклу стать отрицательным/нулевым, даже если фрамуга совсем узкая/низкая
            fg_w = max(4, min(fg_w, W - 4))
            fg_h = max(4, min(fg_h, (fy1 - fy0) - 4))
            def_fcx, def_fcy = x0 + W / 2, (fy0 + fy1) / 2
            off = offsets.setdefault('framuga', {'dx': 0, 'dy': 0})
            cx_min, cx_max = x0 + margin + fg_w / 2, x0 + W - margin - fg_w / 2
            cy_min, cy_max = fy0 + margin + fg_h / 2, fy1 - margin - fg_h / 2
            if cx_min <= cx_max:
                dx_lo, dx_hi = (cx_min - def_fcx) / scale, (cx_max - def_fcx) / scale
            else:
                dx_lo = dx_hi = 0
            if cy_min <= cy_max:
                dy_lo, dy_hi = (cy_min - def_fcy) / scale, (cy_max - def_fcy) / scale
            else:
                dy_lo = dy_hi = 0
            off['dx'] = _clamp(off['dx'], dx_lo, dx_hi)
            off['dy'] = _clamp(off['dy'], dy_lo, dy_hi)
            fcx = _clamp(def_fcx + off['dx'] * scale, cx_min, cx_max) if cx_min <= cx_max else def_fcx
            fcy = _clamp(def_fcy + off['dy'] * scale, cy_min, cy_max) if cy_min <= cy_max else def_fcy
            ranges['framuga'] = (round(dx_lo), round(dx_hi), round(dy_lo), round(dy_hi))
            gx0, gy0, gx1, gy1 = fcx - fg_w / 2, fcy - fg_h / 2, fcx + fg_w / 2, fcy + fg_h / 2
            records['framuga_glass'] = {
                'cx': fcx, 'cy': fcy, 'width': fg_w, 'height': fg_h,
                'default_cx': def_fcx, 'default_cy': def_fcy,
                'x_min': cx_min, 'x_max': cx_max, 'y_min': cy_min, 'y_max': cy_max,
            }
            if not dry_run:
                _hatch_box(img, gx0, gy0, gx1, gy1, GLASS_HATCH)
                d.rectangle([gx0, gy0, gx1, gy1], outline=LINE, width=1)
        elif framuga_type == 'vent':
            if not dry_run:
                for s in range(1, 5):
                    yy = fy0 + (fy1 - fy0) * s / 5
                    d.line([x0 + 8, yy, x0 + W - 8, yy], fill=LINE, width=1)
        y0 = fy1 + 26
    x1 = x0 + W
    y1 = y0 + H

    # --- полотна ---
    leaves = {}
    work_w_mm = p['working_leaf_width']
    if panels == 1:
        if not dry_run:
            d.rectangle([x0, y0, x1, y1], outline=LINE, width=3)
        leaves['working'] = (x0, y0, x1, y1)
    else:
        # защита от некорректных данных (ширина рабочей створки >= всей двери и т.п.),
        # иначе доп. створка получает отрицательную ширину и PIL падает
        work_w_mm = max(100, min(work_w_mm, width - 100))
        work_W = work_w_mm * scale
        # "Правая" — петли рабочей створки у правого (внешнего) косяка, поэтому
        # рабочая створка стоит в правой части проёма (см. эталонные картинки
        # открывания в шаблоне наряда: там же круг-петля справа для "Правая").
        if p['opening_side'] == 'right':
            xm = x1 - work_W
            work_box, sec_box = (xm, y0, x1, y1), (x0, y0, xm, y1)
        else:
            xm = x0 + work_W
            work_box, sec_box = (x0, y0, xm, y1), (xm, y0, x1, y1)
        if not dry_run:
            d.rectangle(work_box, outline=LINE, width=3)
            d.rectangle(sec_box, outline=LINE, width=3)
            d.line([xm, y0, xm, y1], fill=LINE, width=2)
        leaves['working'], leaves['secondary'] = work_box, sec_box
    records['leaves'] = dict(leaves)
    records['mm'] = {'width': width, 'height': height, 'work_leaf_width': work_w_mm}

    glazing_type = p['glazing_type']
    glass_w_px, glass_h_px = p['glass_w'] * scale, p['glass_h'] * scale
    glass_w_sec_px, glass_h_sec_px = p['glass_w_sec'] * scale, p['glass_h_sec'] * scale

    def glass_size_of(leaf_key):
        return (glass_w_sec_px, glass_h_sec_px) if leaf_key == 'secondary' else (glass_w_px, glass_h_px)

    if glazing_type == 'none':
        glazing_targets = []
    elif p['glazing_leaf'] == 'both' and panels == 2:
        glazing_targets = ['working', 'secondary']
    elif p['glazing_leaf'] == 'secondary' and panels == 2:
        glazing_targets = ['secondary']
    else:
        glazing_targets = ['working']

    vent_count = p['vent_count']
    # реальный размер решётки, если задан в секции чертежей — иначе прежний
    # плейсхолдер (доля от ширины створки / условная высота)
    vent_gw = p['vent_w_mm'] * scale if p['vent_w_mm'] > 0 else (leaves['working'][2] - leaves['working'][0]) * 0.55
    vent_gh = p['vent_h_mm'] * scale if p['vent_h_mm'] > 0 else 120 * scale
    vent_block_h = (vent_count * (vent_gh + 8) - 8) if vent_count > 0 else 0

    lukes_count = p['lukes_count']
    # реальный размер лючка, если задан в секции чертежей — иначе прежний плейсхолдер (квадрат 150мм)
    luke_w = p['luke_w_mm'] * scale + 10 if p['luke_w_mm'] > 0 else 150 * scale + 10
    luke_h = p['luke_h_mm'] * scale + 10 if p['luke_h_mm'] > 0 else 150 * scale + 10
    lukes_total_w = (lukes_count * luke_w + (lukes_count - 1) * 10) if lukes_count > 0 else 0

    bumper_type = p['bumper_type']
    if bumper_type == 'none':
        bumper_targets = []
    elif bumper_type == '2leaf' and panels == 2:
        bumper_targets = ['working', 'secondary']
    else:
        bumper_targets = ['working']

    def draw_glazing_at(target_leaf, cx, cy):
        gw, gh = glass_size_of(target_leaf)
        key = 'glazing_working' if target_leaf == 'working' else 'glazing_secondary'
        leaf_shape = p['glazing_type_sec'] if target_leaf == 'secondary' else p['glazing_type_work']
        shape = 'round' if leaf_shape == 'round' else 'rect'
        records['blocks'][key] = {
            **records['block_bounds'].get(key, {}),
            'cx': cx, 'cy': cy, 'width': gw, 'height': gh,
            'shape': shape,
        }
        if dry_run:
            return
        gx0, gy0, gx1, gy1 = cx - gw / 2, cy - gh / 2, cx + gw / 2, cy + gh / 2
        if shape == 'round':
            d.ellipse([gx0, gy0, gx1, gy1], fill=GLASS_FILL, outline=LINE, width=2)
            mask = Image.new("L", (max(int(gw), 1), max(int(gh), 1)), 0)
            ImageDraw.Draw(mask).ellipse([0, 0, mask.width - 1, mask.height - 1], fill=255)
            hlines = Image.new("L", mask.size, 0)
            hd = ImageDraw.Draw(hlines)
            xx = -mask.height
            while xx < mask.width:
                hd.line([xx, mask.height, xx + mask.height, 0], fill=255, width=1)
                xx += 10
            combined = Image.new("L", mask.size, 0)
            combined.paste(hlines, (0, 0), mask)
            img.paste(Image.new("RGB", mask.size, GLASS_HATCH), (int(gx0), int(gy0)), combined)
            d.ellipse([gx0, gy0, gx1, gy1], outline=LINE, width=2)
        else:
            d.rectangle([gx0, gy0, gx1, gy1], fill=GLASS_FILL)
            _hatch_box(img, gx0, gy0, gx1, gy1, GLASS_HATCH)
            d.rectangle([gx0, gy0, gx1, gy1], outline=LINE, width=2)

    def draw_vent_at(cx, cy):
        records['blocks']['vent'] = {
            **records['block_bounds'].get('vent', {}),
            'cx': cx, 'cy': cy, 'width': vent_gw, 'height': vent_block_h,
            'shape': 'vent', 'count': vent_count, 'item_height': vent_gh,
        }
        if dry_run:
            return
        gy0 = cy - vent_block_h / 2
        for i in range(vent_count):
            gyy0 = gy0 + i * (vent_gh + 8)
            gyy1 = gyy0 + vent_gh
            gx0, gx1 = cx - vent_gw / 2, cx + vent_gw / 2
            d.rectangle([gx0, gyy0, gx1, gyy1], fill=VENT_FILL, outline=LINE, width=2)
            for s in range(1, 5):
                yy = gyy0 + (gyy1 - gyy0) * s / 5
                d.line([gx0 + 4, yy, gx1 - 4, yy], fill=LINE, width=1)

    def draw_lukes_at(cx, cy):
        records['blocks']['lukes'] = {
            **records['block_bounds'].get('lukes', {}),
            'cx': cx, 'cy': cy, 'width': lukes_total_w, 'height': luke_h,
            'shape': 'lukes', 'count': lukes_count, 'item_width': luke_w,
        }
        if dry_run:
            return
        base_y = cy - luke_h / 2
        for i in range(lukes_count):
            bx0 = cx - lukes_total_w / 2 + i * (luke_w + 10)
            d.rectangle([bx0, base_y, bx0 + luke_w, base_y + luke_h], outline=LINE, width=2)
            d.line([bx0, base_y, bx0 + luke_w, base_y + luke_h], fill=LINE, width=1)
            d.line([bx0 + luke_w, base_y, bx0, base_y + luke_h], fill=LINE, width=1)

    def draw_bumper_at(leaf_key, cx, cy):
        lx0, _, lx1, _ = leaves[leaf_key]
        w = max(4, (lx1 - lx0) - 6)  # защита от отрицательной ширины на очень узкой створке
        records['bumpers'][leaf_key] = {'cx': cx, 'cy': cy, 'width': w, 'height': BUMPER_H}
        if dry_run:
            return
        y0b, y1b = cy - BUMPER_H / 2, cy + BUMPER_H / 2
        d.rectangle([cx - w / 2, y0b, cx + w / 2, y1b], fill=BUMPER_FILL, outline=LINE, width=1)

    def place_bumper_flush(leaf_key):
        if leaf_key not in bumper_targets:
            return None
        lx0, _, lx1, ly1 = leaves[leaf_key]
        cx = (lx0 + lx1) / 2
        cy = ly1 - BUMPER_EDGE_GAP - BUMPER_H / 2
        draw_bumper_at(leaf_key, cx, cy)
        return cy - BUMPER_H / 2

    def place_chain(leaf_key, blocks, bottom_limit):
        if not blocks:
            return
        lx0, ly0, lx1, ly1 = leaves[leaf_key]
        top = ly0 + MARGIN
        bottom = (bottom_limit - GAP) if bottom_limit is not None else (ly1 - MARGIN)
        total_h = sum(b['height'] for b in blocks) + GAP * (len(blocks) - 1)
        cursor = (top + bottom) / 2 - total_h / 2
        defaults = []
        for b in blocks:
            defaults.append(cursor + b['height'] / 2)
            cursor += b['height'] + GAP

        prev_bottom = top
        def_cx = (lx0 + lx1) / 2
        for i, b in enumerate(blocks):
            off = offsets.setdefault(b['key'], {'dx': 0, 'dy': 0})
            if b['key'] == 'vent':
                v_bottom_mm = p.get('vent_pos_bottom_mm', 150)
                v_anchor = p.get('vent_anchor', 'center')
                if off['dy'] == 0 and v_bottom_mm:
                    target_cy = ly1 - (v_bottom_mm * scale + b['height'] / 2)
                    off['dy'] = (target_cy - defaults[i]) / scale
                if off['dx'] == 0:
                    cx_min_v = lx0 + MARGIN + b['width'] / 2
                    cx_max_v = lx1 - MARGIN - b['width'] / 2
                    is_right_op = p.get('opening_side', 'right') == 'right'
                    if v_anchor == 'lock_side':
                        target_cx = cx_min_v if is_right_op else cx_max_v
                        off['dx'] = (target_cx - def_cx) / scale
                    elif v_anchor == 'hinge_side':
                        target_cx = cx_max_v if is_right_op else cx_min_v
                        off['dx'] = (target_cx - def_cx) / scale
            remaining = sum(bb['height'] + GAP for bb in blocks[i + 1:])
            min_center = prev_bottom + b['height'] / 2
            max_center = (bottom - remaining) - b['height'] / 2
            if min_center <= max_center:
                dy_lo, dy_hi = (min_center - defaults[i]) / scale, (max_center - defaults[i]) / scale
            else:
                dy_lo = dy_hi = 0
            off['dy'] = _clamp(off['dy'], dy_lo, dy_hi)
            final_center = _clamp(defaults[i] + off['dy'] * scale, min_center, max_center) if min_center <= max_center else defaults[i]

            leaf_w = lx1 - lx0
            # Если блок шире створки с минимальными зазорами, ужимаем его под ширину створки
            if b['width'] > max(4, leaf_w - 12):
                b['width'] = max(4, leaf_w - 12)
            margin_x = min(MARGIN, max(4, (leaf_w - b['width']) / 2))
            cx_min = lx0 + margin_x + b['width'] / 2
            cx_max = lx1 - margin_x - b['width'] / 2
            if cx_min <= cx_max:
                dx_lo, dx_hi = (cx_min - def_cx) / scale, (cx_max - def_cx) / scale
            else:
                cx_min = cx_max = def_cx
                dx_lo = dx_hi = 0
            off['dx'] = _clamp(off['dx'], dx_lo, dx_hi)
            final_cx = _clamp(def_cx + off['dx'] * scale, cx_min, cx_max) if cx_min <= cx_max else def_cx

            records['block_bounds'][b['key']] = {
                'default_cx': def_cx, 'default_cy': defaults[i],
                'x_min': cx_min, 'x_max': cx_max, 'y_min': min_center, 'y_max': max_center,
            }
            b['draw'](final_cx, final_center)
            ranges[b['key']] = (round(dx_lo), round(dx_hi), round(dy_lo), round(dy_hi))
            prev_bottom = final_center + b['height'] / 2 + GAP

    bumper_top_working = place_bumper_flush('working')
    bumper_top_secondary = place_bumper_flush('secondary')

    working_blocks = []
    if 'working' in glazing_targets:
        gw, gh = glass_size_of('working')
        working_blocks.append({'key': 'glazing_working', 'height': gh, 'width': gw,
                                'draw': lambda cx, cy: draw_glazing_at('working', cx, cy)})
    if vent_count > 0:
        working_blocks.append({'key': 'vent', 'height': vent_block_h, 'width': vent_gw, 'draw': draw_vent_at})
    if lukes_count > 0:
        working_blocks.append({'key': 'lukes', 'height': luke_h, 'width': lukes_total_w, 'draw': draw_lukes_at})
    place_chain('working', working_blocks, bumper_top_working)

    secondary_blocks = []
    if 'secondary' in glazing_targets:
        gw, gh = glass_size_of('secondary')
        secondary_blocks.append({'key': 'glazing_secondary', 'height': gh, 'width': gw,
                                  'draw': lambda cx, cy: draw_glazing_at('secondary', cx, cy)})
    place_chain('secondary', secondary_blocks, bumper_top_secondary)

    # --- петли ---
    hinge_count_working = (calc.get_hinges_1p_count(width, height) if panels == 1 else 3) + calc_params.get('extra_hinges', 0)
    hinge_side_working = p['opening_side']  # 'right' -> петли справа, 'left' -> петли слева

    def _draw_hinges(leaf_key, leaf_box, hinge_side, count):
        bx0, by0, bx1, by1 = leaf_box
        hx = bx1 if hinge_side == 'right' else bx0
        h_height = max(10, 14 * scale / 0.15)
        h_width = max(4, 6 * scale / 0.15)
        margin = max(15, 30 * scale / 0.15)
        if count <= 1:
            ys = [(by0 + by1) / 2]
        elif count == 2:
            ys = [by0 + margin, by1 - margin]
        elif count == 3:
            # Третью петлю располагаем ближе к верхней, как задано для
            # производственной схемы: верхняя, верхняя треть, нижняя.
            ys = [by0 + margin, by0 + (by1 - by0) / 3, by1 - margin]
        else:
            step = (by1 - by0 - 2 * margin) / (count - 1)
            ys = [by0 + margin + i * step for i in range(count)]
        rects = []
        for y in ys:
            x0_h = hx - (0 if hinge_side == 'right' else h_width)
            x1_h = hx + (h_width if hinge_side == 'right' else 0)
            y0_h = y - h_height / 2
            y1_h = y + h_height / 2
            rects.append((x0_h, y0_h, x1_h, y1_h))
            if not dry_run:
                d.rectangle([x0_h, y0_h, x1_h, y1_h], fill=(180, 180, 180), outline=LINE, width=1)
                d.line([(x0_h + x1_h) / 2, y0_h, (x0_h + x1_h) / 2, y1_h], fill=LINE, width=1)
        records['hinges'][leaf_key] = rects

    if not p.get('is_framuga'):
        _draw_hinges('working', leaves['working'], hinge_side_working, hinge_count_working)
        if panels == 2 and 'secondary' in leaves:
            # Для 2-й створки петли на противоположной стороне проёма
            hinge_side_sec = 'left' if hinge_side_working == 'right' else 'right'
            _draw_hinges('secondary', leaves['secondary'], hinge_side_sec, 3)

        # --- ручка ---
        hx0, hy0, hx1, hy1 = leaves['working']
        handle_y = hy0 + (hy1 - hy0) * 0.5
        # ручка — на стороне, противоположной петле ("Правая" = петля справа => ручка слева)
        handle_x = hx0 + 10 if p['opening_side'] == 'right' else hx1 - 10
        records['handle'] = {'x': handle_x, 'y': handle_y, 'r': 4}
        if not dry_run:
            d.ellipse([handle_x - 4, handle_y - 4, handle_x + 4, handle_y + 4], outline=LINE, width=2)

    # --- размеры вставных элементов (видимый размер) ---
    # Наряд показывает габарит по световому проёму; технологические +30 мм
    # добавляются только в текстовую спецификацию стекла.
    font_insert = _font(15, bold=True)
    _dimensioned_blocks = list(records['blocks'].items())
    if records.get('framuga_glass'):
        _dimensioned_blocks.append(('framuga_glass', records['framuga_glass']))

    # К какой створке относится вставка. По границам створки считаем свободное
    # место под подписи: подпись не должна наезжать на стык створок (у левой
    # створки двупольной двери стык как раз справа) и не должна закрываться
    # соседним блоком (решётка или лючок под остеклением).
    _BLOCK_LEAF = {
        'glazing_working': 'working',
        'glazing_secondary': 'secondary',
        'vent': 'working',
        'lukes': 'working',
    }
    _leaf_blocks = {}
    for _k, _b in records['blocks'].items():
        _leaf = _BLOCK_LEAF.get(_k)
        if _leaf and _leaf in leaves:
            _leaf_blocks.setdefault(_leaf, []).append(_b)
    for _lst in _leaf_blocks.values():
        _lst.sort(key=lambda _b: _b.get('cy', 0))

    _DIM_PAD = 4      # отступ размерной линии от края вставки
    _DIM_GAP = 5      # зазор между размерной линией и подписью
    _V_LABEL_W = 24   # ширина вертикальной подписи (после поворота на 90 градусов)

    def _text_metrics(text, font):
        try:
            length = font.getlength(text)
            bb = font.getbbox(text)
            return length, max(8, bb[3] - bb[1])
        except Exception:
            return len(text) * 7.5, 18

    for block_key, block in _dimensioned_blocks:
        if block_key not in ('glazing_working', 'glazing_secondary', 'vent', 'lukes', 'framuga_glass'):
            continue
        bw, bh = block.get('width', 0), block.get('height', 0)
        cx, cy = block.get('cx', 0), block.get('cy', 0)
        if not bw or not bh:
            continue
        width_mm = round(bw / scale)
        height_mm = round(bh / scale)
        bx0, bx1 = cx - bw / 2, cx + bw / 2
        by0, by1 = cy - bh / 2, cy + bh / 2

        leaf_key = _BLOCK_LEAF.get(block_key)
        if leaf_key and leaf_key in leaves:
            lx0, _, lx1, ly1 = leaves[leaf_key]
        elif block_key == 'framuga_glass' and records.get('framuga_box'):
            lx0, _, lx1, ly1 = records['framuga_box']
        else:
            lx0, ly0, lx1, ly1 = x0, y0, x1, y1

        label_w = f'{width_mm} мм'
        label_h = f'{height_mm} мм'
        tw, th = _text_metrics(label_w, font_insert)

        # --- вертикальная подпись высоты ---
        # Снаружи справа места хватает не всегда: у левой створки двупольной
        # двери справа от вставки стык створок, и подпись наезжала на него.
        # Тогда ставим подпись слева, а если и там тесно — внутри створки, на
        # стороне, противоположной стыку.
        need_v = _DIM_PAD + _DIM_GAP + _V_LABEL_W
        if lx1 - bx1 >= need_v + 2:
            v_side = 'right'
        elif bx0 - lx0 >= need_v + 2:
            v_side = 'left'
        else:
            v_side = 'inside'

        if v_side == 'right':
            dim_x_insert = bx1 + _DIM_PAD
            v_text_x = dim_x_insert + _DIM_GAP
        elif v_side == 'left':
            dim_x_insert = bx0 - _DIM_PAD
            v_text_x = dim_x_insert - _DIM_GAP - _V_LABEL_W
        elif leaf_key == 'secondary':
            # стык справа — подпись уходит влево, к внешнему краю створки
            v_text_x = lx0 + _DIM_PAD
            dim_x_insert = v_text_x + _V_LABEL_W + _DIM_GAP
        elif leaf_key == 'working' and panels == 2:
            # стык слева — подпись уходит вправо, к внешнему краю створки
            v_text_x = lx1 - _DIM_PAD - _V_LABEL_W
            dim_x_insert = v_text_x - _DIM_GAP
        else:
            dim_x_insert = bx1 - _DIM_PAD
            v_text_x = dim_x_insert - _DIM_GAP - _V_LABEL_W
            if v_text_x < lx0 + _DIM_PAD:
                v_text_x = lx0 + _DIM_PAD
                dim_x_insert = v_text_x + _V_LABEL_W + _DIM_GAP

        # --- горизонтальная подпись ширины ---
        # Под вставкой место есть не всегда (под остеклением может стоять
        # решётка или лючок) — тогда подпись уходит внутрь вставки.
        below_limit = ly1
        for _b in _leaf_blocks.get(leaf_key, []):
            if _b is block:
                continue
            if _b.get('cy', 0) > cy + 1:
                below_limit = min(below_limit, _b.get('cy', 0) - _b.get('height', 0) / 2)
        # запас от нижнего края створки, иначе подпись липнет к нему
        w_inside = (by1 + 7 + th + 4) > below_limit
        if w_inside and (by1 - 4 - th - 2) < by0 + 1:
            w_inside = False       # внутри не помещается — оставляем под вставкой
        if not w_inside:
            dim_y_w = by1 + 4
            w_text_y = by1 + 7
        else:
            dim_y_w = by1 - 4
            w_text_y = by1 - 4 - th - 2
        w_text_x = max(bx0 + 2, min(cx - tw / 2, bx1 - tw - 2))
        if v_side == 'inside':
            # горизонтальная подпись не должна заезжать на вертикальную
            _strip_right = v_text_x + _V_LABEL_W
            if w_text_x < _strip_right and w_text_x + tw > _strip_right - 4:
                w_text_x = max(bx0 + 2, _strip_right - 4 - tw)

        records['dims'][f'{block_key}_width'] = {
            'x0': bx0, 'x1': bx1, 'y': dim_y_w, 'label': label_w}
        records['dims'][f'{block_key}_height'] = {
            'x': dim_x_insert, 'y0': by0, 'y1': by1, 'label': label_h}

        if not dry_run:
            # горизонтальная подпись ширины (на подложке, если стоит внутри)
            if w_inside:
                d.rectangle([w_text_x - 3, w_text_y - 2, w_text_x + tw + 3, w_text_y + th + 2],
                            fill=(255, 255, 255, 255))
            d.line([bx0, dim_y_w, bx1, dim_y_w], fill=DIM, width=1)
            d.line([bx0, dim_y_w - 3, bx0, dim_y_w + 3], fill=DIM, width=1)
            d.line([bx1, dim_y_w - 3, bx1, dim_y_w + 3], fill=DIM, width=1)
            d.text((w_text_x, w_text_y), label_w, fill=DIM, font=font_insert)

            # Вертикальный размер вставки оформляем размерной линией с
            # засечками, как у габарита двери. Подпись кладём на белую
            # подложку — иначе она теряется на штриховке стекла.
            d.line([dim_x_insert, by0, dim_x_insert, by1], fill=DIM, width=1)
            d.line([dim_x_insert - 3, by0, dim_x_insert + 3, by0], fill=DIM, width=1)
            d.line([dim_x_insert - 3, by1, dim_x_insert + 3, by1], fill=DIM, width=1)
            label_h_w = int(font_insert.getlength(label_h) + 8)
            label_h_img = Image.new("RGBA", (label_h_w, _V_LABEL_W), (255, 255, 255, 255))
            ImageDraw.Draw(label_h_img).text((4, 3), label_h, fill=DIM, font=font_insert)
            label_h_img = label_h_img.rotate(90, expand=True)
            img.paste(label_h_img, (int(v_text_x), int(cy - label_h_img.height / 2)), label_h_img)


    # --- размеры двери ---
    dim_y = y1 + 32
    records['dims']['width'] = {'x0': x0, 'x1': x1, 'y': dim_y, 'label': f"{width} мм"}
    if not dry_run:
        d.line([x0, dim_y, x1, dim_y], fill=DIM, width=2)
        d.line([x0, dim_y - 8, x0, dim_y + 8], fill=DIM, width=2)
        d.line([x1, dim_y - 8, x1, dim_y + 8], fill=DIM, width=2)
        font_b = _font(24, bold=True)
        label = f"{width} мм"
        tw = d.textlength(label, font=font_b)
        d.text(((x0 + x1) / 2 - tw / 2, dim_y + 8), label, fill=DIM, font=font_b)

    if panels == 2:
        records['dims']['leaf_segments'] = []
        if not dry_run:
            font_s = _font(18, bold=True)
        for box, w_mm in ((leaves['working'], work_w_mm), (leaves['secondary'], width - work_w_mm)):
            bx0, _, bx1, _ = box
            seg_label = f"{w_mm} мм"
            records['dims']['leaf_segments'].append({'x': (bx0 + bx1) / 2, 'y': y1 + 6, 'label': seg_label})
            if not dry_run:
                tw2 = d.textlength(seg_label, font=font_s)
                d.text(((bx0 + bx1) / 2 - tw2 / 2, y1 + 8), seg_label, fill=DIM, font=font_s)

    dim_x = x0 - 36
    records['dims']['height'] = {'x': dim_x, 'y0': y0, 'y1': y1, 'label': str(height)}
    if not dry_run:
        d.line([dim_x, y0, dim_x, y1], fill=DIM, width=2)
        d.line([dim_x - 8, y0, dim_x + 8, y0], fill=DIM, width=2)
        d.line([dim_x - 8, y1, dim_x + 8, y1], fill=DIM, width=2)
        lbl_h = f"{height} мм"
        tw_h = d.textlength(lbl_h, font=font_b)
        vert_w = int(tw_h + 16)
        vert_h = 42
        vert = Image.new("RGBA", (vert_w, vert_h), (255, 255, 255, 0))
        ImageDraw.Draw(vert).text((8, 4), lbl_h, fill=DIM, font=font_b)
        vert = vert.rotate(90, expand=True)
        paste_x = int(dim_x - 8 - vert.width)
        paste_y = int((y0 + y1) / 2 - vert.height / 2)
        img.paste(vert, (paste_x, paste_y), vert)

    if framuga_type != 'none':
        records['dims']['framuga_height'] = {'x': dim_x, 'y0': y_top, 'y1': y0 - 26, 'label': str(framuga_h_mm)}
        if not dry_run:
            d.line([dim_x, y_top, dim_x, y0 - 26], fill=DIM, width=2)
            font_fs = _font(18, bold=True)
            tw3 = d.textlength(f"{framuga_h_mm} мм", font=font_fs)
            d.text((dim_x - 24 - tw3 / 2, (y_top + y0 - 26) / 2 - 10), f"{framuga_h_mm} мм", fill=DIM, font=font_fs)

    return img, ranges, records


def compute_layout(calc_params, offsets=None, canvas_w=900, canvas_h=900):
    """Раскладка схемы полотна для интерактивного JS-редактора — те же
    правила позиционирования и тот же клэмпинг, что использует
    `render_scheme` (общий код в `_build_scheme`), без рисования PIL.
    `offsets` мутируется на месте (клэмпится под текущие параметры), как и
    в `render_scheme`. Возвращает словарь с раскладкой в px (холст
    `canvas_w`x`canvas_h`, БЕЗ финальной обрезки — обрезка актуальна только
    для итоговой картинки в наряде, не для интерактивного редактора)."""
    if offsets is None:
        offsets = {}
    _img, ranges, records = _build_scheme(calc_params, offsets, canvas_w, canvas_h, dry_run=True)
    active = get_active_blocks(extract_scheme_params(calc_params))
    return {
        'canvas_w': canvas_w, 'canvas_h': canvas_h,
        'scale': records['scale'], 'mm': records['mm'],
        'ranges': ranges, 'offsets': offsets,
        'active_blocks': [{'key': k, 'label': lbl} for k, lbl in active],
        'leaves': records['leaves'],
        'framuga_box': records['framuga_box'], 'framuga_glass': records['framuga_glass'],
        'blocks': records['blocks'], 'bumpers': records['bumpers'],
        'hinges': records['hinges'], 'handle': records['handle'], 'dims': records['dims'],
    }


def render_scheme(calc_params, offsets=None, canvas_w=900, canvas_h=900):
    """
    Рисует схему полотна. `offsets` — словарь {key: {'dx':мм,'dy':мм}}, мутируется
    на месте (клэмпится под текущие параметры — так же, как в JS-прототипе).
    Возвращает (PIL.Image, ranges) где ranges — {key: (dxMin,dxMax,dyMin,dyMax)} в мм,
    для построения виджетов коррекции с реальными границами.

    Холст рисуется с запасом (canvas_w/canvas_h) на прозрачном фоне, а в конце
    обрезается по фактическому содержимому — иначе при вставке в Excel большое
    белое поле вокруг схемы перекрывает соседние подписи шаблона.
    """
    if offsets is None:
        offsets = {}
    img, ranges, _records = _build_scheme(calc_params, offsets, canvas_w, canvas_h, dry_run=False)

    # обрезаем по фактически отрисованному содержимому (холст рисовался с запасом
    # на прозрачном фоне) — иначе при вставке в Excel лишнее пустое поле вокруг
    # перекрывает соседние подписи шаблона
    bbox = img.getchannel('A').getbbox()
    if bbox:
        crop_pad = 14
        x0c, y0c, x1c, y1c = bbox
        x0c = max(0, x0c - crop_pad)
        y0c = max(0, y0c - crop_pad)
        x1c = min(img.width, x1c + crop_pad)
        y1c = min(img.height, y1c + crop_pad)
        img = img.crop((x0c, y0c, x1c, y1c))

    return img, ranges
