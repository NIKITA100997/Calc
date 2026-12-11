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
    columns["marking"] = next((col for text, col in all_headers if "маркировка" in text), 0)
    columns["item_type"] = next((col for text, col in all_headers if re.search(r"\bтип\b", text) and "покрыти" not in text and "двер" not in text), 0)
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
        match = re.search(r"(?i)(?:счет[а-я]*|invoice)\s*(?:№|N|#)?\s*([0-9A-Za-z._/-]+)", preferred)
        if match:
            return match.group(1).strip("./-")
        if re.fullmatch(r"[0-9A-Za-z._/-]+", preferred):
            return preferred.strip("./-")
    for ws in workbook.worksheets:
        for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 8), max_col=min(ws.max_column, 8)):
            for cell in row:
                text = _cell_text(cell.value)
                match = re.search(r"(?i)(?:счет[а-я]*|invoice)\s*(?:№|N|#)?\s*([0-9A-Za-z._/-]+)", text)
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


AVAILABLE_COLUMN_ROLES = [
    {"key": "quantity", "label": "Количество дверей (обязательно)", "required": True},
    {"key": "description", "label": "Наименование / Модель (заводское)"},
    {"key": "customer_name", "label": "Номенклатура заказчика (полное имя)"},
    {"key": "marking", "label": "Маркировка изделий"},
    {"key": "item_type", "label": "Тип изделия / Доп. инфо"},
    {"key": "height", "label": "Высота по коробке, мм"},
    {"key": "width", "label": "Ширина по коробке, мм"},
    {"key": "working_width", "label": "Ширина рабочей створки, мм"},
    {"key": "side", "label": "Сторона открывания"},
    {"key": "color", "label": "Цвет / RAL"},
    {"key": "item", "label": "№ п/п (номер позиции)"},
    {"key": "ignore", "label": "— Пропустить (не использовать) —"},
]


def preview_specification(content: bytes, filename: str) -> dict[str, Any]:
    """Генерирует предпросмотр структуры файла спецификации для ручной настройки колонок."""
    if not filename.lower().endswith(".xlsx"):
        raise ValueError("Загрузите спецификацию в формате .xlsx")
    if not content or len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("Файл пустой или превышает допустимый размер 15 МБ")
    if not _uncompressed_size_ok(content):
        raise ValueError("Файл повреждён или содержит слишком много данных")
    try:
        workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=False)
    except Exception as exc:
        raise ValueError("Не удалось прочитать XLSX. Проверьте, что файл не защищён паролем.") from exc

    try:
        spec = _find_spec_sheet(workbook)
        if not spec:
            raise ValueError("Не нашёл таблицу спецификации. Нужны столбцы «Наименование», «Размеры» и «Кол-во».")
        _, ws, header_row, detected_columns = spec
        invoice = _invoice_number(workbook, ws)

        from openpyxl.utils import get_column_letter

        columns_info = []
        for col_idx in range(1, ws.max_column + 1):
            col_letter = get_column_letter(col_idx)
            header_parts = [_cell_text(ws.cell(r, col_idx).value)
                            for r in range(max(1, header_row), min(header_row + 4, ws.max_row) + 1)]
            header_text = " / ".join(p for p in header_parts if p)

            samples = []
            for r in range(header_row + 1, min(header_row + 30, ws.max_row + 1)):
                val = _cell_text(ws.cell(r, col_idx).value)
                if val and val not in samples and "итого" not in val.lower() and "всего" not in val.lower():
                    samples.append(val)
                if len(samples) >= 3:
                    break

            if not header_text and not samples:
                continue

            detected_role = "ignore"
            for role_name, assigned_col in detected_columns.items():
                if assigned_col == col_idx:
                    detected_role = role_name
                    break

            columns_info.append({
                "col_index": col_idx,
                "col_letter": col_letter,
                "header_text": header_text or f"Столбец {col_letter}",
                "detected_role": detected_role,
                "sample_values": samples,
            })

        sample_rows = []
        for r in range(max(1, header_row), min(header_row + 15, ws.max_row + 1)):
            row_vals = {}
            has_data = False
            for col_idx in range(1, ws.max_column + 1):
                val = _cell_text(ws.cell(r, col_idx).value)
                if val:
                    row_vals[str(col_idx)] = val
                    has_data = True
            if has_data:
                sample_rows.append({
                    "row_num": r,
                    "is_header": r <= header_row + 2,
                    "cells": row_vals,
                })

        sheet_names = [s.title for s in workbook.worksheets]

        return {
            "filename": filename,
            "invoice_num": invoice,
            "sheet_name": ws.title,
            "sheets": sheet_names,
            "header_row": header_row,
            "detected_columns": detected_columns,
            "columns_info": columns_info,
            "sample_rows": sample_rows,
            "available_roles": AVAILABLE_COLUMN_ROLES,
        }
    finally:
        workbook.close()


def parse_specification(
    content: bytes,
    filename: str,
    custom_columns: dict[str, int] | None = None,
    header_row_override: int | None = None,
    sheet_name_override: str | None = None,
    custom_invoice: str | None = None,
) -> dict[str, Any]:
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
        if sheet_name_override and sheet_name_override in workbook.sheetnames:
            ws = workbook[sheet_name_override]
        if header_row_override and header_row_override > 0:
            header_row = header_row_override

        if custom_columns is not None:
            # Сбрасываем и применяем пользовательское назначение колонок
            known_roles = ["quantity", "item", "description", "customer_name", "marking", "item_type", "height", "width", "working_width", "side", "color", "positioning"]
            for r in known_roles:
                columns[r] = 0
            for role, col_idx in custom_columns.items():
                if role != "ignore" and isinstance(col_idx, int) and col_idx > 0:
                    columns[role] = col_idx

        job_sheet = _find_job_sheet(workbook)
        job_ws = job_sheet[0] if job_sheet else None
        job_col = job_sheet[2] if job_sheet else 0

        invoice = (custom_invoice.strip() if custom_invoice else "") or _invoice_number(workbook, ws)
        labels: list[dict[str, Any]] = []
        groups: list[dict[str, Any]] = []
        issues: list[dict[str, Any]] = []
        source_total = 0
        door_number = 0
        preceding_doors: list[str] = []
        footer_total = None

        for row_num in range(header_row + 1, ws.max_row + 1):
            qty_value = ws.cell(row_num, columns["quantity"]).value if columns.get("quantity") else None
            item_value = ws.cell(row_num, columns["item"]).value if columns.get("item") else None
            description = _cell_text(ws.cell(row_num, columns["description"]).value) if columns.get("description") else ""
            customer_text = _cell_text(ws.cell(row_num, columns["customer_name"]).value) if columns.get("customer_name") else ""
            item_label = _cell_text(item_value)
            if any(re.fullmatch(r"(?:итого|всего)\s*:?", _norm(value))
                   for value in (item_value, description, customer_text)):
                footer_total = _number(qty_value)
                break
            if not description and not customer_text:
                continue
            quantity = _number(qty_value)
            if quantity is None:
                preceding_doors = []
                issues.append({"kind": "quantity", "row": row_num,
                               "message": f"Строка {row_num}: не распознано количество дверей."})
                continue
            source_total += quantity
            if source_total > MAX_LABELS:
                raise ValueError(f"В спецификации больше {MAX_LABELS} дверей; импорт остановлен.")

            explicit_mark = ws.cell(row_num, columns["marking"]).value if columns.get("marking") else None
            client_marking = _customer_marking(explicit_mark, customer_text or description)
            item_type_val = _cell_text(ws.cell(row_num, columns["item_type"]).value) if columns.get("item_type") else ""

            # Если указан столбец «тип» и содержит дополнительную информацию, добавляем её к маркировке/наименованию
            if item_type_val and item_type_val.lower() not in client_marking.lower() and item_type_val.lower() not in (customer_text or description).lower():
                if client_marking:
                    client_marking = f"{client_marking} ({item_type_val})"
                else:
                    client_marking = item_type_val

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

            standalone_transom = door_title.lstrip().casefold().startswith("фрамуг")
            if standalone_transom:
                row_numbers = [""] * quantity
                if len(preceding_doors) == 1:
                    row_numbers = preceding_doors * quantity
                elif len(preceding_doors) == quantity:
                    row_numbers = preceding_doors
                if not row_numbers[0]:
                    issues.append({"kind": "field", "row": row_num,
                                   "message": f"Строка {row_num}: укажите номера дверей для фрамуг вручную."})
            else:
                row_numbers = [str(number) for number in range(door_number + 1, door_number + quantity + 1)]
                door_number += quantity
                preceding_doors = row_numbers
            label_start = len(labels)
            for unit_index, number in enumerate(row_numbers, start=1):
                labels.append({
                    "id": f"r{row_num}-d{unit_index}",
                    "source_row": row_num,
                    "item_number": item_label or str(len(groups) + 1),
                    "unit_index": unit_index,
                    "fields": {
                        "order_num": invoice,
                        "door_num": number,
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
