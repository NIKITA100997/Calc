"""
Роуты редактора шаблона наряда — Фаза 0 миграции со Streamlit на FastAPI+React
(см. план в памяти проекта). Тонкая обёртка НАД уже существующими и
протестированными функциями naryad_generator.py/database.py — бизнес-логика
не дублируется и не переписывается, только вызывается из HTTP вместо виджетов.
"""
import base64
import os
import sys
from typing import Optional

from fastapi import APIRouter, Depends, Response, HTTPException
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database as db
import naryad_generator as ng
import door_scheme
import calculator as calc
from openpyxl.utils import get_column_letter

from backend.auth import get_current_user, get_optional_user
from backend.naryad_glazing import validate_glazing_position
from backend.services import naryad_values

router = APIRouter(prefix="/api/naryad", tags=["naryad"])


# ============================================================================
# СПРАВОЧНИКИ (каталог переменных / список печатных полей)
# ============================================================================

@router.get("/variables")
def get_variables(user: Optional[dict] = Depends(get_optional_user)):
    # 1. Привязки по умолчанию из NARYAD_PRINTABLE_FIELDS
    default_by_key = {}
    for f in ng.NARYAD_PRINTABLE_FIELDS:
        if f.get("kind") == "variable" and f.get("variable_key") and f.get("value_cell"):
            default_by_key.setdefault(f["variable_key"], []).append(f["value_cell"])

    # 2. Пользовательские привязки из БД (перекрывают дефолтные)
    bindings = db.get_naryad_template_bindings(active_only=True)
    overridden_cells = {b["cell_ref"] for b in bindings}
    db_by_key = {}
    for b in bindings:
        vk = b.get("variable_key")
        if vk:
            db_by_key.setdefault(vk, []).append(b["cell_ref"])

    result = []
    for key, label, group in ng.VARIABLE_CATALOG:
        cells = set(db_by_key.get(key, []))
        cells |= {c for c in default_by_key.get(key, []) if c not in overridden_cells}
        result.append({
            "key": key,
            "label": label,
            "group": group,
            "bound_cells": sorted(list(cells)),
        })
    return result


@router.get("/fields")
def get_fields(user: Optional[dict] = Depends(get_optional_user)):
    return {"fields": ng.NARYAD_PRINTABLE_FIELDS, "section_order": ng.NARYAD_SECTION_ORDER}


# ============================================================================
# ПРИВЯЗКИ (ячейка -> переменная) — то же хранилище, что уже использует
# Streamlit-редактор (naryad_template_bindings), оба приложения делят его.
# ============================================================================

class BindingIn(BaseModel):
    cell_ref: str
    variable_key: Optional[str] = None


@router.get("/bindings")
def get_bindings(user: Optional[dict] = Depends(get_optional_user)):
    return db.get_naryad_template_bindings(active_only=True)


@router.put("/bindings")
def set_binding(binding: BindingIn, user: Optional[dict] = Depends(get_optional_user)):
    user_id = user["id"] if user else 1
    db.set_naryad_template_binding_for_cell(binding.cell_ref, binding.variable_key, user_id)
    return {"ok": True}


# ============================================================================
# ПЕРЕИМЕНОВАНИЯ ПОДПИСЕЙ — тот же label_overrides('naryad_cells'), что уже
# использует Streamlit-редактор (запись 33 в памяти проекта).
# ============================================================================

class LabelIn(BaseModel):
    cell_ref: str
    text: str


@router.get("/labels")
def get_labels(user: Optional[dict] = Depends(get_optional_user)):
    return db.get_label_overrides("naryad_cells")


@router.put("/labels")
def set_label(label: LabelIn, user: Optional[dict] = Depends(get_optional_user)):
    user_id = user["id"] if user else 1
    text = (label.text or "").strip()
    if text:
        db.set_label_override("naryad_cells", label.cell_ref, text, user_id)
    else:
        db.reset_label_override("naryad_cells", label.cell_ref)
    return {"ok": True}


# ============================================================================
# ПРЕДПРОСМОТР — реальная генерация на условной двери (naryad_generator.
# generate_naryad_excel как есть, не переписываем) + конвертация результата
# в формат, понятный x-spreadsheet (фронтенд рисует НАСТОЯЩУЮ сетку).
# ============================================================================

def _naryad_sample_params():
    """Та же условная дверь, что уже используется в Streamlit-редакторе
    (app.py:_naryad_sample_params) — держим в синхроне вручную, т.к. это
    простой статический словарь-пример, не стоит городить общий модуль
    ради одного места использования на этой фазе."""
    return {
        "door_type": "ei60", "panels": 1, "width": 900, "height": 2100,
        "opening": "outer", "opening_side": "right", "metal_thickness": 1.2,
        "leaf_depth": 63, "minplita_type": "dpm", "color_ral": "7035", "paint_type": "shagren",
        "threshold": "standard", "closer": "standard", "lock": "apex_1900zn",
        "handle": "separate_chrome", "cylinder": "kl_kl_40_40", "base_items": {},
    }


def _with_template_overrides(naryad_data: dict) -> dict:
    naryad_data = dict(naryad_data)
    naryad_data["template_rows"] = db.get_naryad_template_rows()
    naryad_data["template_bindings"] = db.get_naryad_template_bindings(active_only=True)
    naryad_data["template_images"] = db.get_naryad_template_images()
    naryad_data["template_labels"] = db.get_label_overrides("naryad_cells")
    return naryad_data


def _cell_bgcolor(cell):
    """CSS-цвет фона ячейки ("#RRGGBB") или None — 2026-10-29: раньше фон
    вообще не передавался (только bold), пользователь заметил, что макет
    "не похож на наряд" — в реальном документе у заголовков блоков
    (Сварщику/Маляру/...) есть заливка (подтверждено сканом сгенерированного
    файла — #EEECE1). openpyxl иногда бросает/отдаёт не-строку из
    .fgColor.rgb для indexed/theme-цветов — оборачиваем в try. Белые/
    прозрачные заливки (FFFFFF, 000000 с нулевым альфа) пропускаем — не несут
    смысла, только зашумляют."""
    try:
        if not cell.fill or cell.fill.patternType != "solid":
            return None
        rgb = cell.fill.fgColor.rgb
        if not isinstance(rgb, str) or len(rgb) != 8:
            return None
        hex6 = rgb[2:]  # ARGB -> RGB
        if hex6.upper() in ("FFFFFF", "000000"):
            return None
        return f"#{hex6}"
    except Exception:
        return None


def _worksheet_to_univer(ws, row_from=1, row_to=70, col_to=10):
    """Конвертирует кусок openpyxl-листа в снэпшот Univer (IWorkbookData) —
    см. frontend/src/components/NaryadGrid.tsx (univerAPI.createWorkbook).
    Числа строк/столбцов в Univer — 0-based. Заменяет прежний
    `_worksheet_to_xspreadsheet` (x-data-spreadsheet) — та библиотека не
    умеет картинки в принципе (2026-10-29, см. память проекта), поэтому
    грид переведён на Univer (Apache-2.0 ядро, подтверждённый программный
    Facade API для вставки картинок — FWorksheet.insertImage)."""
    merges = [m for m in ws.merged_cells.ranges
              if m.max_row >= row_from and m.min_row <= row_to and m.min_col <= col_to]
    merge_master = {(m.min_row, m.min_col): (m.max_row - m.min_row, m.max_col - m.min_col) for m in merges}
    covered = set()
    for m in merges:
        for r in range(m.min_row, m.max_row + 1):
            for c in range(m.min_col, m.max_col + 1):
                if (r, c) != (m.min_row, m.min_col):
                    covered.add((r, c))

    styles = {}
    style_index = {}

    def _style_for(bold, bgcolor):
        if not bold and not bgcolor:
            return None
        key = (bold, bgcolor)
        if key not in style_index:
            style_id = f"s{len(style_index)}"
            style = {}
            if bold:
                style["bl"] = 1
            if bgcolor:
                style["bg"] = {"rgb": bgcolor}
            styles[style_id] = style
            style_index[key] = style_id
        return style_index[key]

    cell_data = {}
    for r in range(row_from, row_to + 1):
        row_cells = {}
        for c in range(1, col_to + 1):
            if (r, c) in covered:
                continue
            cell = ws.cell(row=r, column=c)
            bgcolor = _cell_bgcolor(cell)
            is_merge_master = (r, c) in merge_master
            if cell.value in (None, "") and not is_merge_master and not bgcolor:
                continue
            data = {"v": "" if cell.value is None else str(cell.value)}
            style_id = _style_for(bool(cell.font and cell.font.bold), bgcolor)
            if style_id is not None:
                data["s"] = style_id
            row_cells[c - 1] = data
        if row_cells:
            cell_data[r - row_from] = row_cells

    column_data = {c - 1: {"w": max(40, ng._col_width_px(ws, c))} for c in range(1, col_to + 1)}
    row_data = {r - row_from: {"h": ng._row_height_px(ws, r)} for r in range(row_from, row_to + 1)}
    merge_data = [
        {"startRow": m.min_row - row_from, "endRow": m.max_row - row_from,
         "startColumn": m.min_col - 1, "endColumn": m.max_col - 1}
        for m in merges
    ]

    sheet_id = "naryad"
    return {
        "id": "naryad-workbook",
        "sheetOrder": [sheet_id],
        "name": "Наряд",
        "locale": "ruRU",
        "styles": styles,
        "sheets": {
            sheet_id: {
                "id": sheet_id,
                "name": "Наряд",
                "rowCount": row_to - row_from + 1,
                "columnCount": col_to,
                "cellData": cell_data,
                "rowData": row_data,
                "columnData": column_data,
                "mergeData": merge_data,
            },
        },
    }


def _image_anchor_to_cell(ws, anchor):
    """(col0, row0, offset_x_px, offset_y_px, width_px, height_px) — 0-based
    col/row, как ожидает Univer Facade API (FWorksheet.insertImage). Картинки
    в наряде встречаются с двумя видами якоря (проверено напрямую на реально
    сгенерированном файле, 2026-10-29): AbsoluteAnchor (абсолютные px от угла
    листа — так уже лежит схема открывания в самом файле-шаблоне, или когда
    настроена привязка через _center_image_in_cell) и OneCellAnchor
    (привязка к ячейке + отступ в EMU — так добавляется схема полотна без
    настроенной привязки, см. naryad_generator.py `ws.add_image(xl_img, "B5")`)."""
    width_px = round(anchor.ext.cx / ng._EMU_PER_PX)
    height_px = round(anchor.ext.cy / ng._EMU_PER_PX)
    if getattr(anchor, "pos", None) is not None:
        abs_x = anchor.pos.x / ng._EMU_PER_PX
        abs_y = anchor.pos.y / ng._EMU_PER_PX
        col0, cum = 0, 0
        while cum + ng._col_width_px(ws, col0 + 1) <= abs_x and col0 < 200:
            cum += ng._col_width_px(ws, col0 + 1)
            col0 += 1
        row0, cum_y = 0, 0
        while cum_y + ng._row_height_px(ws, row0 + 1) <= abs_y and row0 < 500:
            cum_y += ng._row_height_px(ws, row0 + 1)
            row0 += 1
        return col0, row0, abs_x - cum, abs_y - cum_y, width_px, height_px
    frm = anchor._from
    return frm.col, frm.row, frm.colOff / ng._EMU_PER_PX, frm.rowOff / ng._EMU_PER_PX, width_px, height_px


def _extract_images(ws):
    """Картинки реально вставленные в лист (naryad_generator.py уже вставляет
    их в итоговый .xlsx — схема открывания и схема полотна, см. память
    проекта) — как base64 data-URL + позиция в px, для вставки на фронтенде
    через FWorksheet.insertImage после загрузки грида (x-data-spreadsheet не
    умел картинки вообще, см. запись в памяти проекта от 2026-10-29)."""
    images = []
    for img in getattr(ws, "_images", []):
        try:
            col0, row0, off_x, off_y, width_px, height_px = _image_anchor_to_cell(ws, img.anchor)
            fmt = (img.format or "png").lower()
            mime = "jpeg" if fmt in ("jpg", "jpeg") else fmt
            data_url = f"data:image/{mime};base64,{base64.b64encode(img._data()).decode('ascii')}"
        except Exception:
            continue
        images.append({
            "column": col0, "row": row0, "offsetX": off_x, "offsetY": off_y,
            "width": width_px, "height": height_px, "dataUrl": data_url,
        })
    return images


class PreviewIn(BaseModel):
    params: Optional[dict] = None


@router.post("/preview")
def generate_preview(payload: Optional[PreviewIn] = None, user: Optional[dict] = Depends(get_optional_user)):
    door_params = (payload.params if payload and payload.params else None) or _naryad_sample_params()
    calc.mirror_second_leaf_glazing(door_params)
    try:
        validate_glazing_position(door_params)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    
    scheme_img = None
    try:
        scheme_img, _ = door_scheme.render_scheme(door_params)
    except Exception as e:
        print("Error rendering door scheme for naryad:", e)

    naryad_data = _with_template_overrides({
        "params": door_params,
        "shilda_num": "ПРЕДПРОСМОТР",
        "editable": {},
        "scheme_image": scheme_img,
    })
    path = ng.generate_naryad_excel(naryad_data)
    try:
        import openpyxl
        wb = openpyxl.load_workbook(path)
        try:
            ws = wb[ng.SHEET_NAME] if ng.SHEET_NAME in wb.sheetnames else wb.active
            # Содержательная область обычно заканчивается у строки ~68 (+ запас на
            # вставленные строки) — та же логика, что уже в app.py (Streamlit-версия).
            last_row = min(ws.max_row, 69 + sum(r.get("count", 1) for r in db.get_naryad_template_rows()))
            grid = _worksheet_to_univer(ws, row_from=1, row_to=last_row)
            images = _extract_images(ws)
        finally:
            # 2026-10-29 — без явного close() openpyxl иногда ещё держит файл
            # открытым на Windows в момент os.remove() ниже -> PermissionError
            # [WinError 32] (поймано живьём через браузер: запрос реально
            # долетал до backend и падал с 500 именно здесь, а браузер
            # показывал это как "заблокировано CORS-политикой" — Starlette
            # в такой ситуации не всегда успевает навесить CORS-заголовки на
            # ответ с необработанным исключением, поэтому ошибка маскировалась
            # под CORS, хотя дело было в этом файле).
            wb.close()
    finally:
        # 2026-10-29, продолжение — явный wb.close() выше НЕ устранил
        # PermissionError [WinError 32] (поймано повторно, тот же traceback,
        # тот же os.remove) — похоже на антивирус/Windows Defender,
        # транзиторно сканирующий свежесозданный .xlsx в момент, когда его
        # пытается удалить СЕРВЕРНЫЙ процесс (в интерактивном прямом вызове
        # из терминала — 10 повторов подряд — ни разу не воспроизвелось,
        # видимо из-за иного контекста процесса для AV). Решение: удаление
        # — не критичная для ответа операция (grid уже посчитан), поэтому
        # не даём сбою тут обрушивать весь запрос 500-й — несколько попыток
        # с паузой, и если не вышло — тихо оставляем файл (не теряем ответ
        # ради уборки временного файла).
        import time
        for attempt in range(5):
            try:
                if os.path.exists(path):
                    os.remove(path)
                break
            except PermissionError:
                if attempt == 4:
                    break
                time.sleep(0.3)
    return {"grid": grid, "images": images}


@router.post("/values")
def get_naryad_values(payload: Optional[PreviewIn] = None, user: Optional[dict] = Depends(get_optional_user)):
    """Значения для карточки заказа — ровно те, что попадают в бумажный наряд.

    Карточка заказа раньше пересчитывала значения сама (в TypeScript, из сырых
    params) и показывала сырые коды фурнитуры и «2 петли». Теперь источник
    один — генератор бумажного наряда (naryad_generator.get_auto_params).
    """
    door_params = (payload.params if payload and payload.params else None) or _naryad_sample_params()
    calc.mirror_second_leaf_glazing(door_params)
    try:
        return naryad_values.build_naryad_values(door_params)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Не удалось рассчитать значения наряда: {exc}")


@router.post("/download")
def download_naryad(payload: Optional[PreviewIn] = None):
    door_params = (payload.params if payload and payload.params else None) or _naryad_sample_params()
    calc.mirror_second_leaf_glazing(door_params)
    try:
        validate_glazing_position(door_params)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    scheme_img = None
    try:
        scheme_img, _ = door_scheme.render_scheme(door_params)
    except Exception as e:
        print("Error rendering door scheme for naryad download:", e)

    naryad_data = _with_template_overrides({
        "params": door_params,
        "shilda_num": "0001",
        "editable": {},
        "scheme_image": scheme_img,
    })
    path = ng.generate_naryad_excel(naryad_data)
    with open(path, "rb") as f:
        content = f.read()
    try:
        os.remove(path)
    except Exception:
        pass

    filename = f"Naryad_{door_params.get('pp_class', 'DPM')}_{door_params.get('width', 900)}x{door_params.get('height', 2100)}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )
