"""
Визуальный макет листа наряда — рендерит кусок Excel-листа как картинку
(сетка, текст, объединённые ячейки, встроенные картинки), чтобы в редакторе
шаблона наряда (app.py, admin_page, вкладка «🏭 Шаблон наряда») можно было
ВИДЕТЬ реальную компоновку и выбирать ячейку/строку кликом (через
streamlit_drawable_canvas), а не вслепую вводить номер.

2026-10-29 — решение пользователя: «необходимо, чтобы я видел сам макет и
в нём работал». Переиспользует пиксельную геометрию ячеек, уже написанную в
naryad_generator.py для центровки картинок (_col_width_px/_row_height_px/
_split_ref/_EMU_PER_PX) — не дублируем расчёт.
"""
from PIL import Image, ImageDraw, ImageFont

from naryad_generator import (
    _col_width_px, _row_height_px, _split_ref, _EMU_PER_PX,
)

# Разбивка на блоки для просмотра — та же, что подписи в VARIABLE_CATALOG/
# комментариях naryad_generator.py (шапка/наличник, конструктив+сварщику,
# маляру, сборщику, примечание) — рендерить весь лист (300+ строк) разом не
# нужно и нечитаемо.
LAYOUT_BLOCKS = [
    ('Шапка / наличник / порог / схема', 1, 20),
    ('Конструктив / Сварщику', 21, 36),
    ('Маляру', 37, 44),
    ('Сборщику / упаковщику', 45, 64),
    ('Примечание', 65, 69),
]

GRID_LINE = (200, 200, 200)
BORDER_LINE = (90, 90, 90)
TEXT_COLOR = (20, 20, 20)
BG = (255, 255, 255)
HIGHLIGHT_FILL = (210, 240, 210)
WORK_COLS = 10  # A..J — рабочая область наряда (см. naryad_generator._apply_row_inserts)


def _font(size, bold=False):
    try:
        path = "C:\\Windows\\Fonts\\arialbd.ttf" if bold else "C:\\Windows\\Fonts\\arial.ttf"
        return ImageFont.truetype(path, max(8, size))
    except Exception:
        return ImageFont.load_default()


def _wrap_text(draw, text, font, max_w):
    if not text:
        return []
    words = str(text).replace('\n', ' \n ').split(' ')
    lines, cur = [], ''
    for w in words:
        if w == '\n':
            lines.append(cur)
            cur = ''
            continue
        trial = f"{cur} {w}".strip()
        if draw.textbbox((0, 0), trial, font=font)[2] <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _merges_in_view(ws, row_from, row_to):
    return [m for m in ws.merged_cells.ranges
            if m.max_row >= row_from and m.min_row <= row_to
            and m.max_col >= 1 and m.min_col <= WORK_COLS]


def render_sheet_block(ws, row_from, row_to, scale=3, highlight_refs=None):
    """Рисует картинку диапазона строк [row_from, row_to] x колонок A..J.
    Возвращает (PIL.Image, geometry) — geometry нужна resolve_cell_from_xy
    для обратного маппинга клика в ячейку."""
    highlight_refs = highlight_refs or set()

    col_w = [_col_width_px(ws, c) for c in range(1, WORK_COLS + 1)]
    col_left = [0]
    for w in col_w:
        col_left.append(col_left[-1] + w)
    total_w = col_left[-1]

    row_h = [_row_height_px(ws, r) for r in range(row_from, row_to + 1)]
    row_top = [0]
    for h in row_h:
        row_top.append(row_top[-1] + h)
    total_h = row_top[-1]

    def col_bounds(c):
        return col_left[c - 1], col_left[c]

    def row_bounds(r):
        """r — абсолютный номер строки шаблона; клиппится к видимому диапазону."""
        if r < row_from:
            return 0
        if r > row_to + 1:
            return total_h
        return row_top[r - row_from]

    img = Image.new('RGB', (max(1, total_w * scale), max(1, total_h * scale)), BG)
    draw = ImageDraw.Draw(img)

    merges = _merges_in_view(ws, row_from, row_to)
    covered = set()
    for m in merges:
        for r in range(m.min_row, m.max_row + 1):
            for c in range(m.min_col, m.max_col + 1):
                if (r, c) != (m.min_row, m.min_col):
                    covered.add((r, c))

    def _draw_cell(r, c, r2, c2, cell):
        x0, _ = col_bounds(c)
        x1 = col_bounds(min(c2, WORK_COLS))[1]
        y0, y1 = row_bounds(r), row_bounds(r2 + 1)
        x0, x1, y0, y1 = x0 * scale, x1 * scale, y0 * scale, y1 * scale
        ref = f"{cell.column_letter}{cell.row}"
        if ref in highlight_refs:
            draw.rectangle([x0, y0, x1, y1], fill=HIGHLIGHT_FILL)
        draw.rectangle([x0, y0, x1, y1], outline=BORDER_LINE if ref in highlight_refs else GRID_LINE)
        value = cell.value
        if value not in (None, ''):
            sz = int((cell.font.sz or 10) * scale * 0.8)
            font = _font(sz, bool(cell.font.bold))
            pad = 2 * scale
            lines = _wrap_text(draw, value, font, max(4, x1 - x0 - 2 * pad))
            ty = y0 + pad
            for line in lines[:max(1, (y1 - y0) // max(1, sz + 2))]:
                draw.text((x0 + pad, ty), line, fill=TEXT_COLOR, font=font)
                ty += sz + 2

    for c in range(1, WORK_COLS + 1):
        for r in range(row_from, row_to + 1):
            if (r, c) in covered:
                continue
            m = next((m for m in merges if m.min_row == r and m.min_col == c), None)
            if m:
                _draw_cell(r, c, m.max_row, m.max_col, ws.cell(row=r, column=c))
            else:
                _draw_cell(r, c, r, c, ws.cell(row=r, column=c))

    # Встроенные картинки, чей якорь попадает в видимый диапазон.
    for xl_img in getattr(ws, '_images', []):
        anchor = getattr(xl_img, 'anchor', None)
        pos = getattr(anchor, 'pos', None)
        ext = getattr(anchor, 'ext', None)
        if not pos or not ext:
            continue
        ix, iy = pos.x / _EMU_PER_PX, pos.y / _EMU_PER_PX
        iw, ih = ext.cx / _EMU_PER_PX, ext.cy / _EMU_PER_PX
        # pos.y уже в АБСОЛЮТНЫХ px от верха листа — пересчитываем в px от row_from.
        abs_row_from_top = sum(_row_height_px(ws, r) for r in range(1, row_from))
        rel_y = iy - abs_row_from_top
        if rel_y + ih < 0 or rel_y > total_h:
            continue
        try:
            xl_img.ref.seek(0)
            thumb = Image.open(xl_img.ref).convert('RGBA')
            thumb = thumb.resize((max(1, round(iw * scale)), max(1, round(ih * scale))))
            img.paste(thumb, (round(ix * scale), round(rel_y * scale)), thumb)
        except Exception:
            pass

    geometry = {'col_left': col_left, 'row_top': row_top, 'row_from': row_from,
                'row_to': row_to, 'scale': scale}
    return img, geometry


def resolve_cell_from_xy(geometry, x_px, y_px):
    """x_px/y_px — координаты клика НА картинке (уже со scale). Возвращает
    ссылку в терминах того же диапазона, что рендерился (абсолютные номера
    строк шаблона, т.к. render_sheet_block сам их использует)."""
    scale = geometry['scale']
    x, y = x_px / scale, y_px / scale
    col_left = geometry['col_left']
    row_top = geometry['row_top']
    col = WORK_COLS
    for c in range(1, WORK_COLS + 1):
        if x < col_left[c]:
            col = c
            break
    row = geometry['row_to']
    for i, r in enumerate(range(geometry['row_from'], geometry['row_to'] + 1)):
        if y < row_top[i + 1]:
            row = r
            break
    from openpyxl.utils import get_column_letter
    return f"{get_column_letter(col)}{row}"
