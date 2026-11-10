"""Read door label data and shield-number ranges from sales specification XLSX files."""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any

from openpyxl import load_workbook


MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
MAX_LABELS = 2000
DEFAULT_COMPANY = "НОВЫЙ ГОРОД-ГРУПП"
DEFAULT_EMAIL = "info@newcity-group.ru"


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return re.sub(r"\s+", " ", str(value)).strip()


def _norm(value: Any) -> str:
    return _cell_text(value).lower().replace("ё", "е")


def _header_map(ws) -> tuple[int, dict[str, int], int] | None:
    best: tuple[int, int, dict[str, int], int] | None = None
    for row_num in range(1, min(ws.max_row, 30) + 1):
        values = [_norm(ws.cell(row_num, col).value) for col in range(1, ws.max_column + 1)]
        quantity_col = next((i + 1 for i, v in enumerate(values)
                             if "кол-во" in v or "количество" in v), None)
        item_col = next((i + 1 for i, v in enumerate(values)
                         if "№ п/п" in v or v in {"№", "n п/п"}), None)
        has_name = any("наименование" in v or "номенклатура" in v for v in values)
        if quantity_col and has_name:
            score = 4 + (2 if item_col else 0) + (2 if any("размеры по коробке" in v for v in values) else 0)
            if best is None or score > best[0]:
                best = (score, row_num, {}, quantity_col)
    if best is None:
        return None

    _, header_row, _, quantity_col = best
    combined: dict[str, int] = {}
    aliases: dict[str, list[int]] = {}
    for col in range(1, ws.max_column + 1):
        parts = [_norm(ws.cell(r, col).value)
                 for r in range(header_row, min(header_row + 4, ws.max_row) + 1)]
        text = " ".join(part for part in parts if part)
        if text:
            aliases.setdefault(text, []).append(col)

    columns: dict[str, int] = {"quantity": quantity_col}
    all_headers = [(text, cols[0]) for text, cols in aliases.items()]
    columns["item"] = next((col for text, col in all_headers if "№ п/п" in text or text.strip() == "№"), 0)
    columns["description"] = next((col for text, col in all_headers
                                    if "наименование" in text and "номенклатура заказчика" not in text), 0)
    columns["customer_name"] = next((col for text, col in all_headers if "номенклатура заказчика" in text), 0)
    columns["marking"] = next((col for text, col in all_headers if "маркировка изделий" in text or "маркировка клиента" in text), 0)
    columns["height"] = next((col for text, col in all_headers if re.search(r"\bвысота\b", text)), 0)
    columns["width"] = next((col for text, col in all_headers
                             if re.search(r"\bширина\b", text) and "рабоч" not in text), 0)
    columns["working_width"] = next((col for text, col in all_headers
                                     if "рабоч" in text and "створ" in text), 0)
    columns["side"] = next((col for text, col in all_headers if "сторона открывания" in text), 0)
    columns["color"] = next((col for text, col in all_headers if "цвет" in text or "ral" in text), 0)
    columns["positioning"] = next((col for text, col in all_headers if "позиционирование" in text), 0)
    return header_row, columns, quantity_col


def _number(value: Any) -> int | None:
    if value is None or _cell_text(value) == "":
        return None
    try:
        n = float(str(value).replace(" ", "").replace(",", "."))
        return int(n) if n > 0 and n.is_integer() else None
    except (TypeError, ValueError):
        return None


def _dimension(value: Any) -> str:
    number = _number(value)
    return f"{number:,}".replace(",", " ") if number else ""


def _customer_marking(explicit: Any, customer_text: str) -> str:
    value = _cell_text(explicit)
    if value:
        return value
    matches = re.findall(r"\(([^()]*)\)", customer_text)
    for match in reversed(matches):
        cleaned = _cell_text(match)
        if cleaned and not re.search(r"(?i)^позиция\s+\d+", cleaned):
            return cleaned
    return ""


def _full_door_title(description: str, customer_text: str, marking: str) -> str:
    """Keep the complete customer nomenclature, separating its marking for display after the name."""
    title = _cell_text(customer_text or description)
    mark = _cell_text(marking)
    if mark:
        title = re.sub(rf"\s*\(\s*{re.escape(mark)}\s*\)", "", title, flags=re.IGNORECASE)
        title = re.sub(r"\s+", " ", title).strip()
    return title


def _color(value: Any) -> str:
    raw = _cell_text(value)
    if not raw:
        return ""
    raw = re.sub(r"(?i)\b(?:ral|рал)\s*", "", raw)
    raw = raw.replace("/", " ").replace("\\", " ")
    return re.sub(r"\s+", " ", raw).strip(" -")


def _side(value: Any, fallback: str) -> str:
    raw = _norm(value or fallback)
    has_left = bool(re.search(r"лев", raw))
    has_right = bool(re.search(r"прав", raw))
    if has_left != has_right:
        return "Левая" if has_left else "Правая"
    return ""


def _find_spec_sheet(workbook):
    candidates = []
    for ws in workbook.worksheets:
        found = _header_map(ws)
        if not found:
            continue
        header_row, columns, _ = found
        score = sum(bool(columns.get(key)) for key in ("description", "height", "width", "side", "color", "marking"))
        if ws.title.strip().lower() == "кп":
            score += 3
        candidates.append((score, ws, header_row, columns))
    return max(candidates, key=lambda x: x[0]) if candidates else None


def _find_job_sheet(workbook):
    for ws in workbook.worksheets:
        for row_num in range(1, min(ws.max_row, 30) + 1):
            headers = [_norm(ws.cell(row_num, col).value) for col in range(1, ws.max_column + 1)]
            job_col = next((i + 1 for i, v in enumerate(headers) if "наряд" in v), None)
            if job_col:
                return ws, row_num, job_col
    return None


def _invoice_number(workbook, preferred_sheet=None) -> str:
    # The source specifications put the invoice/request identifier in B2 (R2C2).
    preferred = _cell_text(preferred_sheet.cell(2, 2).value) if preferred_sheet else ""
    if preferred:
        match = re.search(r"(?i)(?:счет|сч[её]т)\s*(?:№|N)?\s*([A-Za-zА-Яа-я0-9._/-]+)", preferred)
        if match:
            return match.group(1).strip("./-")
        if re.fullmatch(r"[A-Za-zА-Яа-я0-9._/-]+", preferred):
            return preferred.strip("./-")
    for ws in workbook.worksheets:
        for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 8), max_col=min(ws.max_column, 8)):
            for cell in row:
                text = _cell_text(cell.value)
                match = re.search(r"(?i)(?:счет|сч[её]т)\s*(?:№|N)?\s*([A-Za-zА-Яа-я0-9._/-]+)", text)
                if match:
                    return match.group(1).strip("./-")
    return ""


def _uncompressed_size_ok(content: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            infos = archive.infolist()
            return len(infos) <= 3000 and sum(info.file_size for info in infos) <= MAX_UNPACKED_BYTES
    except zipfile.BadZipFile:
        return False


def parse_specification(content: bytes, filename: str) -> dict[str, Any]:
    if not filename.lower().endswith(".xlsx"):
        raise ValueError("Загрузите спецификацию в формате .xlsx")
    if not content or len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("Файл пустой или превышает допустимый размер 15 МБ")
    if not _uncompressed_size_ok(content):
        raise ValueError("Файл повреждён или содержит слишком много данных")
    try:
        workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=False)
    except Exception as exc:
        raise ValueError("Не удалось прочитать XLSX. Проверьте, что файл не защищён паролем и не повреждён.") from exc

    try:
        spec = _find_spec_sheet(workbook)
        if not spec:
            raise ValueError("Не нашёл таблицу спецификации. Нужны столбцы «Наименование», «Размеры» и «Кол-во».")
        _, ws, header_row, columns = spec
        job_sheet = _find_job_sheet(workbook)
        job_ws = job_sheet[0] if job_sheet else None
        job_col = job_sheet[2] if job_sheet else 0

        invoice = _invoice_number(workbook, ws)
        labels: list[dict[str, Any]] = []
        groups: list[dict[str, Any]] = []
        issues: list[dict[str, Any]] = []
        source_total = 0
        footer_total = None

        for row_num in range(header_row + 1, ws.max_row + 1):
            qty_value = ws.cell(row_num, columns["quantity"]).value
            item_value = ws.cell(row_num, columns["item"]).value if columns.get("item") else None
            description = _cell_text(ws.cell(row_num, columns["description"]).value) if columns.get("description") else ""
            customer_text = _cell_text(ws.cell(row_num, columns["customer_name"]).value) if columns.get("customer_name") else ""
            item_label = _cell_text(item_value)
            if "итого" in _norm(item_value) or "всего" in _norm(item_value):
                footer_total = _number(qty_value)
                continue
            if not description and not customer_text:
                continue
            quantity = _number(qty_value)
            if quantity is None:
                issues.append({"kind": "quantity", "row": row_num,
                               "message": f"Строка {row_num}: не распознано количество дверей."})
                continue
            source_total += quantity
            if source_total > MAX_LABELS:
                raise ValueError(f"В спецификации больше {MAX_LABELS} дверей; импорт остановлен.")

            explicit_mark = ws.cell(row_num, columns["marking"]).value if columns.get("marking") else None
            client_marking = _customer_marking(explicit_mark, customer_text or description)
            # Customer nomenclature is the full human-readable name on sheets that provide it;
            # the shorter manufacturer model is only a fallback. Keep marking separately so
            # it can be edited and printed after the full name without an extra label.
            door_title = _full_door_title(description, customer_text, client_marking)
            height = _dimension(ws.cell(row_num, columns["height"]).value) if columns.get("height") else ""
            width = _dimension(ws.cell(row_num, columns["width"]).value) if columns.get("width") else ""
            side_raw = ws.cell(row_num, columns["side"]).value if columns.get("side") else ""
            side = _side(side_raw, customer_text or description)
            working_width = _dimension(ws.cell(row_num, columns["working_width"]).value) if columns.get("working_width") else ""
            dims = f"{width}х{height}".strip("х")
            if side:
                dims += f" {side}"
            if working_width:
                dims += f" (раб. {working_width})"
            color_raw = ws.cell(row_num, columns["color"]).value if columns.get("color") else ""
            color = _color(color_raw)
            if not invoice:
                issues.append({"kind": "invoice", "row": row_num, "message": "Не распознан номер счёта; заполните его перед печатью."})
            for label_name, value in (("тип двери", door_title), ("размер и открывание", dims), ("цвет", color)):
                if not value:
                    issues.append({"kind": "field", "row": row_num,
                                   "message": f"Строка {row_num}: не распознано поле «{label_name}». Заполните его в редакторе."})

            label_start = len(labels)
            for unit_index in range(quantity):
                labels.append({
                    "id": f"r{row_num}-d{unit_index + 1}",
                    "source_row": row_num,
                    "item_number": item_label or str(len(groups) + 1),
                    "unit_index": unit_index + 1,
                    "fields": {
                        "order_num": invoice,
                        "door_num": str(len(labels) + 1),
                        "client_marking": client_marking,
                        "door_title": door_title,
                        "dims_and_side": dims,
                        "color": color,
                        "company": DEFAULT_COMPANY,
                        "email": DEFAULT_EMAIL,
                    },
                })
            groups.append({
                "source_row": row_num,
                "item_number": item_label,
                "description": customer_text or description,
                "quantity": quantity,
                "job_range": _cell_text(job_ws.cell(row_num, job_col).value) if job_ws and job_col else "",
                "label_start": label_start,
                "label_count": quantity,
            })

        if not labels:
            raise ValueError("В спецификации не нашлось строк с дверями и количеством.")
        if footer_total is not None and footer_total != source_total:
            issues.append({"kind": "total", "row": None,
                           "message": f"Сумма количеств по строкам ({source_total}) не совпадает с итогом спецификации ({footer_total}). Проверьте состав пакета."})
        return {
            "filename": filename,
            "invoice_num": invoice,
            "spec_sheet": ws.title,
            "auxiliary_sheet": job_ws.title if job_ws else None,
            "expected_total": footer_total,
            "label_count": len(labels),
            "groups": groups,
            "labels": labels,
            "issues": issues,
        }
    finally:
        workbook.close()
