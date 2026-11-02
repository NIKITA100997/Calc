"""
Роуты редактора шаблона Коммерческого Предложения (КП) —
визуализация и настройка макета КП поверх реального образца
Шаблоны/КП шаблон новый.xlsx (лист «КП») через сетку Univer.
"""
import os
import sys
from typing import Optional

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database as db
import openpyxl
import calculator as calc
from backend.auth import get_current_user, get_optional_user
from backend.routers.naryad import _worksheet_to_univer

router = APIRouter(prefix="/api/kp", tags=["kp"])

TEMPLATE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "Шаблоны",
    "КП шаблон новый.xlsx",
)
SHEET_NAME = "КП"

KP_COLUMNS_SPEC = [
    {"col": "B", "header": "№ п/п", "desc": "Порядковый номер позиции", "var_key": "item_number"},
    {"col": "C", "header": "Наименование", "desc": "Маркировка двери по сертификату (ДПМ1 EI60, ДПМ2 и т.д.)", "var_key": "door_type_text"},
    {"col": "D", "header": "Толщина металла, мм", "desc": "Толщина короба/полотна (напр. 1,2/1,2)", "var_key": "metal_thickness"},
    {"col": "E", "header": "Высота (короб), мм", "desc": "Габаритная высота по коробке", "var_key": "height"},
    {"col": "F", "header": "Ширина (короб), мм", "desc": "Габаритная ширина по коробке", "var_key": "width"},
    {"col": "G", "header": "Ширина раб. створки, мм", "desc": "Ширина рабочей створки для двупольных дверей", "var_key": "working_leaf_width"},
    {"col": "H", "header": "Позиционирование (наруж.)", "desc": "Отметка 'ДА', если наружное позиционирование", "var_key": "positioning"},
    {"col": "I", "header": "Позиционирование (внутр.)", "desc": "Отметка 'ДА', если внутреннее позиционирование", "var_key": "positioning"},
    {"col": "J", "header": "Сторона открывания", "desc": "Левая / Правая", "var_key": "side"},
    {"col": "L", "header": "Наличник", "desc": "Конфигурация и ширина наличников (верх/право/лево)", "var_key": "nalichnik_summary"},
    {"col": "M", "header": "Порог", "desc": "Тип и профиль порога (стандарт, автопорог, без порога)", "var_key": "threshold"},
    {"col": "N", "header": "Цвет RAL / Покрытие", "desc": "RAL и тип покраски (шагрень/глянец)", "var_key": "ral"},
    {"col": "O", "header": "Остекление (раб. створка)", "desc": "Размеры стекла или отметка наличия", "var_key": "has_glazing"},
    {"col": "P", "header": "Остекление (доп. створка)", "desc": "Размеры стекла доп. створки для двупольных", "var_key": "has_glazing2"},
    {"col": "Q", "header": "Тип стекла", "desc": "Формула противопожарного стекла (EI60, триплекс)", "var_key": "glass_formula"},
    {"col": "R", "header": "Фурнитура", "desc": "Комплект замка, ручки и цилиндра", "var_key": "lock"},
    {"col": "S", "header": "Доводчик", "desc": "Модель и тип доводчика", "var_key": "closer_type_text"},
    {"col": "T", "header": "Примечание", "desc": "Сводка опций: доборы, фрамуга, лючки, решётки", "var_key": "notes"},
    {"col": "U", "header": "Кол-во", "desc": "Количество изделий в позиции", "var_key": "quantity"},
    {"col": "V", "header": "Цена за ед., руб.", "desc": "Стоимость за одну дверь с учетом наценки", "var_key": "unit_price"},
    {"col": "W", "header": "Итого, руб.", "desc": "Сумма по позиции (цена × количество)", "var_key": "total_price"},
]


@router.get("/columns")
def get_kp_columns():
    """Возвращает спецификацию колонок таблицы КП."""
    return {"columns": KP_COLUMNS_SPEC}


class KpPreviewIn(BaseModel):
    params: Optional[dict] = None


def _fill_kp_row(ws, door_params: dict):
    """Заполняет строку 15 спецификации КП параметрами двери и рассчитанной стоимостью."""
    try:
        res = calc.calculate_cost(door_params)
        sp = res.get("selling_price", 0)
    except Exception:
        sp = 0

    panels = door_params.get("panels", 1)
    import pasport_generator as pg
    cls_name = pg.get_door_designation(door_params, include_dims=False)
    t = door_params.get("metal_thickness", 1.2)

    ws["B15"] = 1
    ws["C15"] = cls_name
    ws["D15"] = f"{t}/{t}"
    ws["E15"] = door_params.get("height", 2100)
    ws["F15"] = door_params.get("width", 900)
    ws["G15"] = door_params.get("working_leaf_width", 900) if panels == 2 else ""
    ws["H15"] = "ДА" if door_params.get("opening") == "outer" else ""
    ws["I15"] = "ДА" if door_params.get("opening") == "inner" else ""
    ws["J15"] = "Правая" if door_params.get("opening_side") == "right" else "Левая"

    if door_params.get("with_nalichnik"):
        w_z = door_params.get("nalichnik_width_zamkovaya", 60)
        w_v = door_params.get("nalichnik_width_verhniy", 60)
        w_p = door_params.get("nalichnik_width_petlevaya", 60)
        nal_str = f"{w_z}/{w_v}/{w_p}"
        if door_params.get("has_nizhnik"):
            nal_str += f"/{door_params.get('nalichnik_width_nizhniy', 60)}"
        if door_params.get("nalichnik_zinc"):
            nal_str += " (оцинк.)"
        ws["L15"] = nal_str
    else:
        ws["L15"] = "Без наличника"

    th_map = {
        "standard_43": "Стандарт 43 мм",
        "standard_25": "Пониженный 25 мм",
        "drop_automatic": "Автопорог",
        "none": "Без порога",
    }
    ws["M15"] = th_map.get(door_params.get("threshold"), str(door_params.get("threshold", "Стандарт")))
    ws["N15"] = f"RAL {door_params.get('color_ral', '7035')}"

    has_glazing = door_params.get("glazing_type") and door_params.get("glazing_type") != "none"
    if has_glazing:
        ws["O15"] = f"{door_params.get('glass_width', 300)}×{door_params.get('glass_height', 500)}"
        ws["Q15"] = calc.GLAZING_PP.get(door_params.get("glazing_type"), "СМ3 (24мм)")
    else:
        ws["O15"] = "Глухая"
        ws["Q15"] = "—"

    # Фурнитура
    lock_name = calc.LOCK_LABELS.get(door_params.get("lock"), str(door_params.get("lock", "Apecs 1900")))
    handle_name = calc.HANDLE_LABELS.get(door_params.get("handle"), str(door_params.get("handle", "Apecs H")))
    cyl_name = calc.CYLINDER_LABELS.get(door_params.get("cylinder"), str(door_params.get("cylinder", "к/к 40*40")))
    ws["R15"] = f"{lock_name}, {handle_name}, {cyl_name}"

    ws["S15"] = calc.CLOSER_LABELS.get(door_params.get("closer"), "Без доводчика")

    # Примечания (доп. опции)
    notes = []
    if door_params.get("vent_grilles", 0) > 0:
        notes.append(f"Вент. решётка {door_params.get('vent_width_mm', 300)}×{door_params.get('vent_height_mm', 150)}")
    if door_params.get("bumper") and door_params.get("bumper") != "none":
        notes.append(f"Отбойник {door_params.get('bumper')}")
    if door_params.get("framuga_type") and door_params.get("framuga_type") != "none":
        notes.append(f"Фрамуга {door_params.get('framuga_height_mm', 300)} мм")
    ws["T15"] = "; ".join(notes) if notes else "—"

    ws["U15"] = 1
    ws["V15"] = sp
    ws["W15"] = sp
    ws["W27"] = sp


@router.post("/preview")
def get_kp_preview(payload: Optional[KpPreviewIn] = None):
    """Загружает шаблон КП и преобразует его в формат Univer, подставляя параметры расчета."""
    if not os.path.exists(TEMPLATE_PATH):
        return {"grid": {}, "images": []}

    wb = openpyxl.load_workbook(TEMPLATE_PATH, data_only=False)
    ws = wb[SHEET_NAME] if SHEET_NAME in wb.sheetnames else wb.active

    door_params = payload.params if payload and payload.params else None
    if door_params:
        _fill_kp_row(ws, door_params)

    grid = _worksheet_to_univer(ws, row_from=1, row_to=34, col_to=24)
    wb.close()
    return {"grid": grid, "images": []}


@router.post("/download")
def download_kp_excel(payload: Optional[KpPreviewIn] = None):
    """Скачивание готового файла КП в формате .xlsx."""
    if not os.path.exists(TEMPLATE_PATH):
        return Response(status_code=404)

    wb = openpyxl.load_workbook(TEMPLATE_PATH, data_only=False)
    ws = wb[SHEET_NAME] if SHEET_NAME in wb.sheetnames else wb.active

    door_params = payload.params if payload and payload.params else None
    if door_params:
        _fill_kp_row(ws, door_params)

    import io
    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    buf.seek(0)

    filename = "Kommercheskoe_predlozhenie.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )
