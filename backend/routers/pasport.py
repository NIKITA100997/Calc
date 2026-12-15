"""
Роуты для паспорта изделия противопожарной двери (Word / ГОСТ / ТУ).
"""
import os
import sys
import urllib.parse
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import database as db
import pasport_generator as pg
import calculator as calc

router = APIRouter(prefix="/api/pasport", tags=["pasport"])


def _sample_pp_params():
    return {
        "door_type": "ei60",
        "panels": 1,
        "width": 900,
        "height": 2100,
        "opening": "outer",
        "opening_side": "right",
        "metal_thickness": 1.2,
        "leaf_depth": 63,
        "minplita_type": "dpm",
        "color_ral": "7035",
        "paint_type": "shagren",
        "threshold": "standard",
        "closer": "standard",
        "lock": "apex_1900zn",
        "handle": "separate_chrome",
        "cylinder": "kl_kl_40_40",
        "glazing_type": "rect",
        "glass_formula": "pp_sm3_24",
    }


@router.get("/dictionaries")
def get_pasport_dictionaries():
    """Справочники подписей для интерфейса (единый источник — calculator.py)."""
    return {
        "glazing_labels": calc.GLAZING_LABELS,
        "technical_door_types": list(pg.TECH_DOOR_TYPES),
    }


class PasportPreviewIn(BaseModel):
    params: Optional[dict] = None


@router.post("/preview")
def get_pasport_preview_post(payload: Optional[PasportPreviewIn] = None):
    """Возвращает предпросмотр текстовых блоков и сертификационных данных паспорта для переданных параметров."""
    params = (payload.params if payload and payload.params else None) or _sample_pp_params()
    calc.mirror_second_leaf_glazing(params)
    return _generate_pasport_preview_data(params)


@router.get("/preview")
def get_pasport_preview():
    """Возвращает предпросмотр текстовых блоков и сертификационных данных паспорта."""
    return _generate_pasport_preview_data(_sample_pp_params())


class PasportGenerateIn(BaseModel):
    params: Optional[dict] = None
    factory_number: Optional[str] = "0001"
    tu_number: Optional[str] = None


@router.post("/download")
def download_pasport_docx(payload: Optional[PasportGenerateIn] = None):
    """Генерирует и отдаёт файл паспорта Word (.docx) на основе параметров двери."""
    params = (payload.params if payload and payload.params else None) or _sample_pp_params()
    calc.mirror_second_leaf_glazing(params)
    factory_num = (payload.factory_number if payload and payload.factory_number else "0001")
    tu_num = payload.tu_number if payload and payload.tu_number else None

    file_path = pg.generate_pasport_word({
        "params": params,
        "factory_number": factory_num,
        "tu_number": tu_num,
    })

    filename = os.path.basename(file_path)
    encoded_filename = urllib.parse.quote(filename)
    return FileResponse(
        file_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=filename,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_filename}"}
    )


def _generate_pasport_preview_data(params: dict):
    tu_number = pg.get_tu_number(params)
    designation = pg.get_door_designation(params)
    designation_base = pg.get_door_designation(params, include_dims=False)

    full_desc = pg.build_full_description(params, designation)
    acceptance_text = pg.build_acceptance_text(params, designation, params.get("height", 2100), params.get("width", 900), tu_number)
    packaging_text = pg.build_packaging_text(params, designation, tu_number)

    return {
        "params": params,
        "designation": designation,
        "designation_base": designation_base,
        "tu_number": tu_number,
        "is_technical": pg.is_technical_product(params),
        "glass_tu_number": pg.GLASS_TU_NUMBER,
        "full_description": full_desc,
        "acceptance_text": acceptance_text,
        "packaging_text": packaging_text,
        "glass_options": pg.GLASS_DESCRIPTIONS,
        "template_filename": os.path.basename(pg.TEMPLATE_PATH),
    }
