"""
Генератор термоэтикеток 100x80 мм (и 80x100 мм) для принтера Godex G500 (и совместимых).
Воспроизводит точный образец этикетки предприятия «НОВЫЙ ГОРОД-ГРУПП» с поддержкой
маркировки клиента из КП, ручного редактирования всех полей и пакетной генерации.
Качественная печать 300 DPI, увеличенные шрифты, отсутствие артефактов полутонов.
"""

import io
import os
from typing import Any, Dict, List, Optional
from PIL import Image, ImageDraw, ImageFont

import calculator as calc
import pasport_generator as pg

DEFAULT_COMPANY = "НОВЫЙ ГОРОД-ГРУПП"
DEFAULT_EMAIL = "info@newcity-group.ru"


def _get_font(bold: bool = False, size: int = 36):
    font_files = (
        [
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/tahomabd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/tahoma.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for p in font_files:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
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
    door_type_str = str(params.get("door_type", "")).lower()
    is_framuga = (door_type_str == "framuga") or ("фрамуг" in (door_description or "").lower())

    if door_description and ("ДПМ" in door_description or "ЛПМ" in door_description or "ДТМ" in door_description or "ЛТМ" in door_description or "Фрамуг" in door_description or "фрамуг" in door_description):
        door_title = door_description
    elif is_framuga:
        has_glazing = bool(params.get("glazing_type") and params.get("glazing_type") != "none")
        has_vent = int(params.get("vent_grilles") or 0) > 0
        if has_glazing:
            door_title = "Фрамуга со стеклом"
        elif has_vent:
            door_title = "Фрамуга с вент. решёткой"
        else:
            door_title = "Фрамуга глухая"
    else:
        panels = int(params.get("panels", 1))
        has_glazing = bool(params.get("glazing_type") and params.get("glazing_type") != "none")
        is_luke = (
            door_type_str in ("lpm", "lpm_ei60", "ltm") or bool(params.get("is_luke"))
        )
        # Техническая дверь (ДТМ/ЛТМ) — без предела огнестойкости: раньше этикетка
        # всегда получала «ДПМ-1 EI60», то есть выдавала техническую дверь за
        # противопожарную.
        is_tech = pg.is_technical_product(params)
        if is_luke:
            prefix = ("ЛТМО" if has_glazing else "ЛТМ") if is_tech else ("ЛПМО" if has_glazing else "ЛПМ")
        else:
            prefix = ("ДТМО" if has_glazing else "ДТМ") if is_tech else ("ДПМО" if has_glazing else "ДПМ")

        fire_rating = ""
        if not is_tech:
            fire_rating = "EI60"
            if "eiws60" in door_type_str:
                fire_rating = "EIWS60"
            elif "eis60" in door_type_str:
                fire_rating = "EIS60"

        opening_pos = "(внут)" if params.get("opening") == "inner" else "(наруж)"
        door_title = " ".join(x for x in (f"{prefix}-{panels}", fire_rating, opening_pos) if x)

    # 2. Габариты и сторона открывания с пробелом в качестве разделителя тысяч:
    # 1 070х2 070 Левая (для фрамуги — без стороны открывания: 1 070х400)
    w = int(params.get("width", 900))
    h = int(params.get("height", 2100))
    w_str = f"{w:,}".replace(",", " ")
    h_str = f"{h:,}".replace(",", " ")
    if is_framuga:
        dims_side = f"{w_str}х{h_str}"
    else:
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
    dpi: int = 300,
) -> Image.Image:
    """
    Рендерит этикетку 100x80 мм (80x100 мм при вертикальной ориентации).
    Стандарт печати: 300 DPI для высокой чёткости без пикселизации.
    При 300 DPI:
    - 80 мм = 944 px
    - 100 мм = 1181 px
    """
    w_px = int(80 * dpi / 25.4)   # ~944 px
    h_px = int(100 * dpi / 25.4)  # ~1181 px
    scale = dpi / 300.0

    im = Image.new("RGB", (w_px, h_px), "white")
    draw = ImageDraw.Draw(im)

    client_mark = (fields.get("client_marking") or "").strip()
    has_client_mark = bool(client_mark)

    font_company = _get_font(bold=True, size=max(16, int(46 * scale)))
    font_email = _get_font(bold=True, size=max(12, int(30 * scale)))
    font_col = _get_font(bold=True, size=max(14, int((46 if has_client_mark else 50) * scale)))
    font_order = _get_font(bold=True, size=max(16, int(52 * scale)))
    font_num = _get_font(bold=True, size=max(20, int(78 * scale)))

    # 1. Шапка: Название компании и Email (крупно и по центру)
    comp = fields.get("company", DEFAULT_COMPANY)
    bbox_c = draw.textbbox((0, 0), comp, font=font_company)
    draw.text(((w_px - (bbox_c[2] - bbox_c[0])) / 2, int(16 * scale)), comp, fill="black", font=font_company)

    em = fields.get("email", DEFAULT_EMAIL)
    bbox_e = draw.textbbox((0, 0), em, font=font_email)
    draw.text(((w_px - (bbox_e[2] - bbox_e[0])) / 2, int(68 * scale)), em, fill="black", font=font_email)

    line_y = int(122 * scale)
    line_width = max(2, int(4 * scale))
    side_inset = int(15 * scale)
    draw.line([(side_inset, line_y), (w_px - side_inset, line_y)], fill="black", width=line_width)

    # 2. Колонки
    x_left = side_inset
    x_right = w_px - side_inset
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

    bottom_y = h_px - int(18 * scale)
    for x in xs:
        draw.line([(x, line_y), (x, bottom_y)], fill="black", width=line_width)
    draw.line([(x_left, bottom_y), (x_right, bottom_y)], fill="black", width=line_width)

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
        if not text.strip():
            return
        avail_len = max_text_width if max_text_width else (bottom_y - start_y - int(18 * scale))
        avail_thickness = cw - int(12 * scale)

        bbox_single = draw.textbbox((0, 0), text, font=font)
        single_w = bbox_single[2] - bbox_single[0]
        single_h = bbox_single[3] - bbox_single[1]

        chosen_font = font
        lines = [text]
        line_h = single_h
        spacing = max(3, int(6 * scale))
        max_w = single_w
        total_th = single_h

        if single_w > avail_len or single_h > avail_thickness:
            start_size = getattr(font, "size", int(46 * scale))
            min_size = int(26 * scale) if allow_multiline else int(24 * scale)
            fitted = False
            for size in range(start_size, min_size - 1, -2):
                f = _get_font(bold=True, size=size)
                cur_lines = wrap_text_to_lines(text, f, avail_len) if allow_multiline else [text]
                line_bboxes = [draw.textbbox((0, 0), l, font=f) for l in cur_lines]
                cur_max_w = max((b[2] - b[0]) for b in line_bboxes) if line_bboxes else 0
                cur_lh = max((b[3] - b[1]) for b in line_bboxes) if line_bboxes else size
                cur_sp = max(3, int(6 * scale))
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
                spacing = max(3, int(6 * scale))
                total_th = len(lines) * line_h + (len(lines) - 1) * spacing

        # Маска точного размера не закрашивает рамку белыми полями.
        mask = Image.new("L", (max(1, max_w), max(1, total_th)))
        d = ImageDraw.Draw(mask)
        curr_y = 0
        for l in lines:
            left, top, _, _ = draw.textbbox((0, 0), l, font=chosen_font)
            d.text((-left, curr_y - top), l, fill=255, font=chosen_font)
            curr_y += line_h + spacing

        # Если название не поместилось даже минимальным шрифтом, уменьшаем весь текст.
        mask.thumbnail((max(1, avail_len), max(1, avail_thickness)), Image.Resampling.LANCZOS)
        rot_im = mask.transpose(Image.ROTATE_270)
        px = cx + (cw - rot_im.width) // 2
        im.paste((0, 0, 0), (px, start_y, px + rot_im.width, start_y + rot_im.height), rot_im)

    # Колонка 0: Заявка: {номер} + линия + крупный номер двери
    order_val = fields.get("order_num", "1")
    short_line_y = line_y + int(450 * scale)
    draw_rot(
        f"Заявка: {order_val}",
        font_order,
        0,
        line_y + int(24 * scale),
        max_text_width=short_line_y - line_y - int(36 * scale),
        allow_multiline=True,
    )
    draw.line([(xs[0], short_line_y), (xs[1], short_line_y)], fill="black", width=line_width)
    draw_rot(str(fields.get("door_num", "1")), font_num, 0, short_line_y + int(30 * scale), allow_multiline=False)

    if has_client_mark:
        # Колонка 1: Маркировка клиента
        draw_rot(f"МАРКИРОВКА: {client_mark}", font_col, 1, line_y + int(30 * scale), allow_multiline=True)
        # Колонка 2: Цвет
        color_val = fields.get("color", "")
        draw_rot(f"ЦВЕТ: {color_val}", font_col, 2, line_y + int(30 * scale), allow_multiline=False)
        # Колонка 3: Размеры
        draw_rot(fields.get("dims_and_side", ""), font_col, 3, line_y + int(30 * scale), allow_multiline=False)
        # Колонка 4: Название двери
        draw_rot(fields.get("door_title", ""), font_col, 4, line_y + int(24 * scale), allow_multiline=True)
    else:
        # Колонка 1: Цвет
        color_val = fields.get("color", "")
        draw_rot(f"ЦВЕТ: {color_val}", font_col, 1, line_y + int(30 * scale), allow_multiline=False)
        # Колонка 2: Размеры
        draw_rot(fields.get("dims_and_side", ""), font_col, 2, line_y + int(30 * scale), allow_multiline=False)
        # Колонка 3: Название двери
        draw_rot(fields.get("door_title", ""), font_col, 3, line_y + int(24 * scale), max_text_width=bottom_y - line_y - int(40 * scale), allow_multiline=True)

    if orientation == "horizontal":
        # 100 мм ширина x 80 мм высота
        im = im.transpose(Image.ROTATE_90)

    return im


def is_transom_label(fields: Dict[str, str]) -> bool:
    return (fields.get("door_title") or "").lstrip().casefold().startswith("фрамуг")


def generate_vector_label_pdf(fields: Dict[str, str], orientation: str) -> bytes:
    return generate_vector_labels_pdf([fields], orientation)


def generate_vector_labels_pdf(labels: List[Dict[str, str]], orientation: str) -> bytes:
    """Печатная этикетка с текстом и линиями PDF, в физических размерах."""
    from reportlab.lib.units import mm
    from reportlab.lib.utils import simpleSplit
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas

    font_name = "DoorLabelBold"
    if font_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(font_name, _get_font(bold=True).path))

    buffer = io.BytesIO()
    dimensions = (80 * mm, 100 * mm) if orientation == "vertical" else (100 * mm, 80 * mm)
    page = Canvas(buffer, pagesize=dimensions)
    for fields in labels:
        if orientation == "vertical":
            page.translate(0, 100 * mm)
            page.rotate(-90)

        def write(text: str, x: float, bottom: float, width: float, height: float, size: float, *, centered: bool = False):
            if not text.strip():
                return
            text = " ".join(text.split())
            while True:
                lines = simpleSplit(text, font_name, size, width * mm)
                leading = size * 1.15
                if len(lines) * leading <= height * mm and all(
                    pdfmetrics.stringWidth(line, font_name, size) <= width * mm for line in lines
                ):
                    break
                size *= 0.92
            page.setFont(font_name, size)
            first_baseline = (bottom + height / 2) * mm + (len(lines) - 1) * leading / 2 - size * 0.33
            draw_line = page.drawCentredString if centered else page.drawString
            anchor_x = x + width / 2 if centered else x
            for index, line in enumerate(lines):
                draw_line(anchor_x * mm, first_baseline - index * leading, line)

        page.saveState()
        page.translate(0, 2 * mm)
        page.rotate(90)
        write(fields.get("company", DEFAULT_COMPANY), 0, -11, 76, 10, 22, centered=True)
        write(fields.get("email", DEFAULT_EMAIL), 0, -18, 76, 7, 15, centered=True)
        page.restoreState()

        marking = (fields.get("client_marking") or "").strip()
        rows = [
            (fields.get("door_title", ""), 30),
            (fields.get("dims_and_side", ""), 28),
            ("ЦВЕТ: " + fields.get("color", ""), 28),
        ]
        if marking:
            rows.insert(1, ("МАРКИРОВКА: " + marking, 26))

        page.setLineWidth(0.55)
        page.rect(19 * mm, 2 * mm, 79 * mm, 76 * mm)
        row_height = 58 / len(rows)
        for index, (value, size) in enumerate(rows, start=1):
            bottom = 78 - index * row_height
            page.line(19 * mm, bottom * mm, 98 * mm, bottom * mm)
            write(value, 21, bottom + 1, 75, row_height - 2, size)

        page.line(72 * mm, 2 * mm, 72 * mm, 20 * mm)
        write("Заявка: " + str(fields.get("order_num", "1")), 21, 3, 49, 16, 24)
        write(str(fields.get("door_num", "1")), 74, 3, 22, 16, 38)
        page.showPage()
    page.save()
    return buffer.getvalue()


def generate_single_label_pdf(fields: Dict[str, str], orientation: str = "horizontal", dpi: int = 300) -> bytes:
    """Генерирует PDF-файл этикетки 100x80 мм (или 80x100 мм) с чётким разрешением 300 DPI."""
    im = render_label_image(fields, orientation=orientation, dpi=dpi)
    buf = io.BytesIO()
    im.save(buf, "PDF", resolution=float(dpi))
    return buf.getvalue()


def generate_batch_labels_pdf(labels_fields_list: List[Dict[str, str]], orientation: str = "horizontal", dpi: int = 300) -> bytes:
    """Генерирует единый многостраничный PDF-файл (размер каждой страницы 100x80 мм) с разрешением 300 DPI."""
    if not labels_fields_list:
        return b""

    images = [render_label_image(f, orientation=orientation, dpi=dpi) for f in labels_fields_list]
    first_im = images[0]
    rest_ims = images[1:] if len(images) > 1 else []

    buf = io.BytesIO()
    first_im.save(buf, "PDF", resolution=float(dpi), save_all=True, append_images=rest_ims)
    return buf.getvalue()


def generate_single_label_png(fields: Dict[str, str], orientation: str = "vertical", dpi: int = 300) -> bytes:
    """Возвращает чёткие байты PNG для предпросмотра в интерфейсе."""
    im = render_label_image(fields, orientation=orientation, dpi=dpi)
    buf = io.BytesIO()
    im.save(buf, "PNG", dpi=(dpi, dpi))
    return buf.getvalue()


def generate_thermal_label_png(fields: Dict[str, str], orientation: str) -> bytes:
    """Однобитный растр для термоголовки 8 точек/мм."""
    image = render_label_image(fields, orientation=orientation, dpi=600).convert("L")
    size = (800, 640) if orientation == "horizontal" else (640, 800)
    grayscale = image.resize(size, Image.Resampling.LANCZOS)
    monochrome = grayscale.point([0] * 168 + [255] * 88, mode="1")
    buffer = io.BytesIO()
    monochrome.save(buffer, "PNG", dpi=(203.2, 203.2))
    return buffer.getvalue()


_CODE128_PATTERNS = [
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
    "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
    "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
    "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
    "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
    "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
    "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
    "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
    "114131", "311141", "411131", "211412", "211214", "211232", "2331112",
]


def _render_code128_image(text: str, module_w: int = 3, height: int = 56, quiet_modules: int = 10):
    """Рендерит линейный штрих-код Code 128 (Code Set B) без внешних зависимостей."""
    from PIL import Image, ImageDraw

    safe = "".join(ch if 32 <= ord(ch) <= 126 else "-" for ch in (text or ""))
    if not safe:
        safe = "0"

    codes = [104]  # Start B
    checksum = 104
    for idx, ch in enumerate(safe, start=1):
        val = ord(ch) - 32
        codes.append(val)
        checksum += idx * val
    codes.append(checksum % 103)
    codes.append(106)  # Stop

    modules: List[int] = [0] * quiet_modules
    for code_val in codes:
        pattern = _CODE128_PATTERNS[code_val]
        is_bar = True
        for digit in pattern:
            modules.extend([1 if is_bar else 0] * int(digit))
            is_bar = not is_bar
    modules.extend([0] * quiet_modules)

    w = len(modules) * module_w
    img = Image.new("RGB", (w, height), "white")
    draw = ImageDraw.Draw(img)
    for i, bit in enumerate(modules):
        if bit:
            x0 = i * module_w
            draw.rectangle([x0, 0, x0 + module_w - 1, height - 1], fill="black")
    return img


def generate_qr_sheet_pdf(invoice_num: str, items: List[Dict[str, Any]], dpi: int = 150, code_type: str = "qr") -> bytes:
    """Генерирует лист(ы) А4 PDF:
    - code_type='qr': 3 колонки, 24 двери/лист, крупные QR-коды 22x22 мм.
    - code_type='barcode': 2 колонки, 14 дверей/лист, линейные 1D-штрихкоды Code 128 (для Netum C740 и др.)."""
    import qrcode
    from PIL import Image, ImageDraw

    if not items:
        return b""

    is_barcode = (code_type == "barcode")

    # A4 portrait at 150 DPI: 210x297 mm -> 1240x1754 px
    page_w = int(round(210 / 25.4 * dpi))
    page_h = int(round(297 / 25.4 * dpi))
    margin = int(round(7.5 / 25.4 * dpi))  # ~44 px
    cols_count = 2 if is_barcode else 3
    col_gap = 24 if is_barcode else 18
    col_w = (page_w - margin * 2 - col_gap * (cols_count - 1)) // cols_count  # 564 px (barcode) / ~372 px (qr)

    f_title = _get_font(bold=True, size=24)
    f_sub = _get_font(bold=False, size=15)
    f_num = _get_font(bold=True, size=28)
    f_mark = _get_font(bold=True, size=13)
    f_door = _get_font(bold=True, size=12)
    f_meta = _get_font(bold=False, size=11)
    f_code = _get_font(bold=True, size=11)

    def _wrap_text(draw_obj, text: str, font, max_w: int, max_lines: int = 4) -> List[str]:
        words = (text or "").split()
        if not words:
            return []
        lines: List[str] = []
        cur = ""
        for w in words:
            cand = f"{cur} {w}".strip() if cur else w
            bbox = draw_obj.textbbox((0, 0), cand, font=font)
            if bbox[2] - bbox[0] <= max_w:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                    cur = w
                else:
                    cut = w
                    while cut and draw_obj.textbbox((0, 0), cut + "…", font=font)[2] > max_w:
                        cut = cut[:-1]
                    lines.append((cut or w[:1]) + "…")
                    cur = ""
                if len(lines) >= max_lines:
                    break
        if cur and len(lines) < max_lines:
            lines.append(cur)
        elif cur and len(lines) == max_lines:
            last = lines[-1]
            while last and draw_obj.textbbox((0, 0), last + "…", font=font)[2] > max_w:
                last = last[:-1]
            lines[-1] = last + "…"
        return lines

    header_h = 66
    row_h = 228 if is_barcode else 196
    card_h = 202 if is_barcode else 174
    rows_per_col = max(1, (page_h - margin * 2 - header_h) // row_h)  # 7 (barcode=14/лист) / 8 (qr=24/лист)
    items_per_page = rows_per_col * cols_count

    pages: List[Image.Image] = []
    total_pages = (len(items) + items_per_page - 1) // items_per_page

    for p_idx in range(total_pages):
        img = Image.new("RGB", (page_w, page_h), "white")
        draw = ImageDraw.Draw(img)

        y_top = margin
        sheet_label = "ЛИСТ ШТРИХ-КОДОВ (1D)" if is_barcode else "ЛИСТ QR-КОДОВ"
        draw.text((margin, y_top), f"{sheet_label} — Счёт / Заявка № {invoice_num}", fill="black", font=f_title)
        draw.text(
            (margin, y_top + 32),
            f"Всего дверей: {len(items)} шт   |   Стр. {p_idx + 1} из {total_pages}   |   Прикрепить к наряду",
            fill="#444444",
            font=f_sub,
        )
        draw.line([(margin, y_top + 56), (page_w - margin, y_top + 56)], fill="#1677ff", width=2)

        chunk = items[p_idx * items_per_page : (p_idx + 1) * items_per_page]
        qr_size = 130  # ~22 x 22 мм (не меняем размер кода)
        text_pad = 8 if is_barcode else 7
        text_max_w = (col_w - text_pad * 2) if is_barcode else (col_w - qr_size - text_pad * 3)

        for idx_in_page, it in enumerate(chunk):
            col_i = idx_in_page % cols_count
            row_i = idx_in_page // cols_count
            x0 = margin + col_i * (col_w + col_gap)
            y0 = margin + header_h + row_i * row_h

            fields = it.get("fields") or {}
            scan_code = str(it.get("scan_code") or "")
            door_num = str(it.get("door_num") or fields.get("door_num") or it.get("seq_num") or "")
            title = str(fields.get("door_title") or "")
            marking = str(fields.get("client_marking") or "")
            dims = str(fields.get("dims_and_side") or "")
            color = str(fields.get("color") or "")

            draw.rectangle([x0, y0, x0 + col_w, y0 + card_h], outline="#444444", width=2)

            # 1-я строка: КРУПНЫЙ № двери + маркировка справа/рядом
            num_txt = f"№{door_num}"
            draw.text((x0 + text_pad, y0 + 4), num_txt, fill="#000000", font=f_num)
            num_bbox = draw.textbbox((0, 0), num_txt, font=f_num)
            num_w = num_bbox[2] - num_bbox[0]
            if marking:
                mark_avail_w = max(40, text_max_w - num_w - 8)
                mark_lines = _wrap_text(draw, f"({marking})", f_mark, mark_avail_w, max_lines=1)
                if mark_lines:
                    draw.text((x0 + text_pad + num_w + 6, y0 + 15), mark_lines[0], fill="#222222", font=f_mark)

            if is_barcode:
                # 1D-режим (2 широкие колонки): название + размеры сверху, широкий Code 128 снизу
                title_lines = _wrap_text(draw, title, f_door, text_max_w, max_lines=2)
                ty = y0 + 38
                for tl in title_lines:
                    draw.text((x0 + text_pad, ty), tl, fill="#111111", font=f_door)
                    ty += 15
                meta_str = f"{dims} · {color}".strip(" ·")
                meta_lines = _wrap_text(draw, meta_str, f_meta, text_max_w, max_lines=1)
                if meta_lines:
                    draw.text((x0 + text_pad, ty + 2), meta_lines[0], fill="#444444", font=f_meta)

                bc_img = _render_code128_image(scan_code, module_w=3, height=58, quiet_modules=10)
                max_bc_w = col_w - text_pad * 2
                if bc_img.width > max_bc_w:
                    bc_img = _render_code128_image(scan_code, module_w=2, height=58, quiet_modules=8)
                bc_x = x0 + (col_w - bc_img.width) // 2
                bc_y = y0 + card_h - 86
                img.paste(bc_img, (bc_x, bc_y))

                code_bbox = draw.textbbox((0, 0), scan_code, font=f_code)
                code_w = code_bbox[2] - code_bbox[0]
                draw.text((x0 + (col_w - code_w) // 2, y0 + card_h - 22), scan_code, fill="#1677ff", font=f_code)
            else:
                # Полное название двери с переносом до 4 строк
                title_lines = _wrap_text(draw, title, f_door, text_max_w, max_lines=4)
                ty = y0 + 38
                for tl in title_lines:
                    draw.text((x0 + text_pad, ty), tl, fill="#111111", font=f_door)
                    ty += 15

                # Размеры / цвет
                meta_str = f"{dims} · {color}".strip(" ·")
                meta_lines = _wrap_text(draw, meta_str, f_meta, text_max_w, max_lines=2)
                my = max(ty + 4, y0 + card_h - 46)
                for ml in meta_lines[:1]:
                    draw.text((x0 + text_pad, my), ml, fill="#444444", font=f_meta)

                # Код под текстом
                draw.text((x0 + text_pad, y0 + card_h - 22), scan_code, fill="#1677ff", font=f_code)

                # Крупный QR-код справа (130x130 px, зазор по вертикали ~66 px)
                qr = qrcode.QRCode(version=1, box_size=5, border=2)
                qr.add_data(scan_code)
                qr.make(fit=True)
                qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
                qr_img = qr_img.resize((qr_size, qr_size), Image.NEAREST)
                qr_x = x0 + col_w - qr_size - text_pad
                qr_y = y0 + (card_h - qr_size) // 2
                img.paste(qr_img, (qr_x, qr_y))

        pages.append(img)

    buf = io.BytesIO()
    pages[0].save(buf, "PDF", resolution=float(dpi), save_all=True, append_images=pages[1:])
    return buf.getvalue()
