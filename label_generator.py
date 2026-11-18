"""
Генератор термоэтикеток 100x80 мм (и 80x100 мм) для принтера Godex G500 (и совместимых).
Воспроизводит точный образец этикетки предприятия «НОВЫЙ ГОРОД-ГРУПП» с поддержкой
маркировки клиента из КП, ручного редактирования всех полей и пакетной генерации.
"""

import io
import os
from typing import Any, Dict, List, Optional
from PIL import Image, ImageDraw, ImageFont

import calculator as calc

DEFAULT_COMPANY = "НОВЫЙ ГОРОД-ГРУПП"
DEFAULT_EMAIL = "info@newcity-group.ru"


def _get_font(bold: bool = False, size: int = 24):
    font_files = (
        ["C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/tahomabd.ttf"]
        if bold
        else ["C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/tahoma.ttf"]
    )
    for p in font_files:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def format_label_fields(
    params: Dict[str, Any],
    order_num: str = "1",
    door_num: str = "1",
    client_marking: str = "",
    door_description: str = "",
) -> Dict[str, str]:
    """Форматирует текстовые поля этикетки на основе параметров двери из калькулятора или позиции КП."""
    # 1. Наименование двери
    if door_description and ("ДПМ" in door_description or "ЛПМ" in door_description):
        door_title = door_description
    else:
        panels = int(params.get("panels", 1))
        has_glazing = bool(params.get("glazing_type") and params.get("glazing_type") != "none")
        is_luke = ['lpm', 'lpm_ei60', 'ltm'].includes(params.get("door_type", "")) if hasattr([], "includes") else (
            params.get("door_type") in ('lpm', 'lpm_ei60', 'ltm') or params.get("is_luke")
        )
        prefix = ("ЛПМО" if has_glazing else "ЛПМ") if is_luke else ("ДПМО" if has_glazing else "ДПМ")

        door_type = str(params.get("door_type", "ei60")).lower()
        fire_rating = "EI60"
        if "eiws60" in door_type:
            fire_rating = "EIWS60"
        elif "eis60" in door_type:
            fire_rating = "EIS60"

        opening_pos = "(внут)" if params.get("opening") == "inner" else "(наруж)"
        door_title = f"{prefix}-{panels} {fire_rating} {opening_pos}"

    # 2. Габариты и сторона открывания с пробелом в качестве разделителя тысяч:
    # 1 070х2 070 Левая
    w = int(params.get("width", 900))
    h = int(params.get("height", 2100))
    w_str = f"{w:,}".replace(",", " ")
    h_str = f"{h:,}".replace(",", " ")
    side_str = "Правая" if params.get("opening_side") == "right" else "Левая"

    dims_side = f"{w_str}х{h_str} {side_str}"
    panels = int(params.get("panels", 1))
    if panels == 2 and params.get("working_leaf_width"):
        dims_side += f" (раб. {params.get('working_leaf_width')})"

    # 3. Цвет и тип покрытия:
    ral = params.get("color_ral", "7035")
    paint_key = params.get("paint_type", "shagren")
    paint_label = calc.PAINT_TYPE_LABELS.get(paint_key, "шагрень")
    color_str = f"{ral} {paint_label}".strip()

    # 4. Пометка / маркировка клиента
    mark = client_marking or params.get("client_marking") or ""

    return {
        "order_num": str(order_num),
        "door_num": str(door_num),
        "client_marking": mark.strip(),
        "door_title": door_title,
        "dims_and_side": dims_side,
        "color": color_str,
        "company": DEFAULT_COMPANY,
        "email": DEFAULT_EMAIL,
    }


def render_label_image(
    fields: Dict[str, str],
    orientation: str = "vertical",  # 'vertical' (80x100 mm) or 'horizontal' (100x80 mm)
    dpi: int = 203,
) -> Image.Image:
    """
    Рендерит этикетку 100x80 мм (80x100 мм при вертикальной ориентации).
    При 203 DPI:
    - 80 мм = 640 px
    - 100 мм = 800 px
    """
    w_px = int(80 * dpi / 25.4)   # ~640 px
    h_px = int(100 * dpi / 25.4)  # ~800 px

    im = Image.new("RGB", (w_px, h_px), "white")
    draw = ImageDraw.Draw(im)

    font_company = _get_font(bold=True, size=32)
    font_email = _get_font(bold=True, size=22)
    font_col = _get_font(bold=True, size=26)
    font_order = _get_font(bold=True, size=22)
    font_num = _get_font(bold=True, size=42)

    # 1. Шапка: Название компании и Email
    comp = fields.get("company", DEFAULT_COMPANY)
    bbox_c = draw.textbbox((0, 0), comp, font=font_company)
    draw.text(((w_px - (bbox_c[2] - bbox_c[0])) / 2, 14), comp, fill="black", font=font_company)

    em = fields.get("email", DEFAULT_EMAIL)
    bbox_e = draw.textbbox((0, 0), em, font=font_email)
    draw.text(((w_px - (bbox_e[2] - bbox_e[0])) / 2, 54), em, fill="black", font=font_email)

    line_y = 90
    draw.line([(10, line_y), (w_px - 10, line_y)], fill="black", width=3)

    # 2. Колонки
    client_mark = (fields.get("client_marking") or "").strip()
    has_client_mark = bool(client_mark)

    x_left = 12
    x_right = w_px - 12
    total_w = x_right - x_left

    if has_client_mark:
        # 5 колонок: Заявка | Маркировка клиента | Цвет | Размеры | Название
        col_ratios = [0.15, 0.21, 0.21, 0.21, 0.22]
    else:
        # 4 колонки: Заявка | Цвет | Размеры | Название
        col_ratios = [0.17, 0.27, 0.28, 0.28]

    col_widths = [int(total_w * r) for r in col_ratios]
    col_widths[-1] = total_w - sum(col_widths[:-1])

    xs = [x_left]
    for w in col_widths:
        xs.append(xs[-1] + w)

    bottom_y = h_px - 14
    for x in xs:
        draw.line([(x, line_y), (x, bottom_y)], fill="black", width=3)

    def wrap_text_to_lines(txt: str, f, max_px: int) -> list[str]:
        words = txt.strip().split(" ")
        lines = []
        curr = []
        dummy = Image.new("RGB", (1, 1))
        d = ImageDraw.Draw(dummy)
        for w in words:
            if not w:
                continue
            cand = " ".join(curr + [w]) if curr else w
            bbox = d.textbbox((0, 0), cand, font=f)
            if (bbox[2] - bbox[0]) <= max_px or not curr:
                curr.append(w)
            else:
                lines.append(" ".join(curr))
                curr = [w]
        if curr:
            lines.append(" ".join(curr))
        return lines or [txt]

    def draw_rot(
        text: str,
        font,
        col_idx: int,
        start_y: int,
        max_text_width: int | None = None,
        allow_multiline: bool = True,
    ):
        cx = xs[col_idx]
        cw = col_widths[col_idx]
        avail_len = max_text_width if max_text_width else (bottom_y - start_y - 20)
        avail_thickness = cw - 8

        bbox_single = draw.textbbox((0, 0), text, font=font)
        single_w = bbox_single[2] - bbox_single[0]
        single_h = bbox_single[3] - bbox_single[1]

        chosen_font = font
        lines = [text]
        line_h = single_h
        spacing = 4
        max_w = single_w
        total_th = single_h

        if single_w > avail_len or single_h > avail_thickness:
            start_size = getattr(font, "size", 26)
            min_size = 14 if allow_multiline else 12
            fitted = False
            for size in range(start_size, min_size - 1, -2):
                f = _get_font(bold=True, size=size)
                cur_lines = wrap_text_to_lines(text, f, avail_len) if allow_multiline else [text]
                line_bboxes = [draw.textbbox((0, 0), l, font=f) for l in cur_lines]
                cur_max_w = max((b[2] - b[0]) for b in line_bboxes) if line_bboxes else 0
                cur_lh = max((b[3] - b[1]) for b in line_bboxes) if line_bboxes else size
                cur_sp = 4
                cur_th = len(cur_lines) * cur_lh + (len(cur_lines) - 1) * cur_sp
                if cur_max_w <= avail_len and cur_th <= avail_thickness:
                    chosen_font = f
                    lines = cur_lines
                    line_h = cur_lh
                    spacing = cur_sp
                    max_w = cur_max_w
                    total_th = cur_th
                    fitted = True
                    break

            if not fitted:
                chosen_font = _get_font(bold=True, size=min_size)
                lines = wrap_text_to_lines(text, chosen_font, avail_len) if allow_multiline else [text]
                line_bboxes = [draw.textbbox((0, 0), l, font=chosen_font) for l in lines]
                max_w = max((b[2] - b[0]) for b in line_bboxes) if line_bboxes else avail_len
                line_h = max((b[3] - b[1]) for b in line_bboxes) if line_bboxes else min_size
                spacing = 4
                total_th = len(lines) * line_h + (len(lines) - 1) * spacing

        txt_im = Image.new("RGBA", (max_w + 16, total_th + 16), (255, 255, 255, 0))
        d = ImageDraw.Draw(txt_im)
        curr_y = 8
        for l in lines:
            d.text((8, curr_y), l, fill="black", font=chosen_font)
            curr_y += line_h + spacing

        rot_im = txt_im.rotate(270, expand=True)
        px = cx + (cw - rot_im.width) // 2
        im.paste(rot_im, (px, start_y), rot_im)

    # Колонка 0: Заявка: {номер} + линия + крупный номер двери
    order_val = fields.get("order_num", "1")
    draw_rot(f"Заявка: {order_val}", font_order, 0, line_y + 20, allow_multiline=False)
    short_line_y = line_y + 260
    draw.line([(xs[0], short_line_y), (xs[1], short_line_y)], fill="black", width=3)
    draw_rot(str(fields.get("door_num", "1")), font_num, 0, short_line_y + 30, allow_multiline=False)

    if has_client_mark:
        # Колонка 1: Маркировка клиента
        draw_rot(f"МАРКИРОВКА: {client_mark}", font_col, 1, line_y + 30, allow_multiline=True)
        # Колонка 2: Цвет
        color_val = fields.get("color", "")
        draw_rot(f"ЦВЕТ: {color_val}", font_col, 2, line_y + 40, allow_multiline=False)
        # Колонка 3: Размеры
        draw_rot(fields.get("dims_and_side", ""), font_col, 3, line_y + 30, allow_multiline=False)
        # Колонка 4: Название двери
        draw_rot(fields.get("door_title", ""), font_col, 4, line_y + 20, allow_multiline=True)
    else:
        # Колонка 1: Цвет
        color_val = fields.get("color", "")
        draw_rot(f"ЦВЕТ: {color_val}", font_col, 1, line_y + 40, allow_multiline=False)
        # Колонка 2: Размеры
        draw_rot(fields.get("dims_and_side", ""), font_col, 2, line_y + 30, allow_multiline=False)
        # Колонка 3: Название двери
        draw_rot(fields.get("door_title", ""), font_col, 3, line_y + 20, max_text_width=bottom_y - line_y - 40, allow_multiline=True)

    if orientation == "horizontal":
        # 100 мм ширина x 80 мм высота
        im = im.rotate(90, expand=True)

    return im


def generate_single_label_pdf(fields: Dict[str, str], orientation: str = "horizontal") -> bytes:
    """Генерирует PDF-файл этикетки 100x80 мм (или 80x100 мм) с разрешением 203 DPI."""
    im = render_label_image(fields, orientation=orientation, dpi=203)
    buf = io.BytesIO()
    im.save(buf, "PDF", resolution=203.0)
    return buf.getvalue()


def generate_batch_labels_pdf(labels_fields_list: List[Dict[str, str]], orientation: str = "horizontal") -> bytes:
    """Генерирует единый многостраничный PDF-файл (размер каждой страницы 100x80 мм)."""
    if not labels_fields_list:
        return b""

    images = [render_label_image(f, orientation=orientation, dpi=203) for f in labels_fields_list]
    first_im = images[0]
    rest_ims = images[1:] if len(images) > 1 else []

    buf = io.BytesIO()
    first_im.save(buf, "PDF", resolution=203.0, save_all=True, append_images=rest_ims)
    return buf.getvalue()


def generate_single_label_png(fields: Dict[str, str], orientation: str = "vertical") -> bytes:
    """Возвращает байты PNG для предпросмотра в интерфейсе."""
    im = render_label_image(fields, orientation=orientation, dpi=203)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()
