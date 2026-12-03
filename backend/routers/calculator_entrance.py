"""Company-scoped API for the entrance-door cost calculator."""
import copy
import math
import threading
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import database as db
import interior_material_cost as imcost
import interior_door_calculator as interior_calc
import metal_door_calculator as calc
from backend.auth import require_company_permission

router = APIRouter(prefix="/api/calc/entrance", tags=["calculator_entrance"])
_calculation_lock = threading.RLock()
_CLADDING_STYLES = {
    "pet": ("Царговая", 0.70), "monpet": ("Царговая", 0.70),
    "a": ("Щитовая", 0.40), "vpet": ("Щитовая", 0.40),
}
_CLADDING_MIRROR_EDGE_PRICES = {"facet": ("Фацет", 12.5), "edging": ("Кромкование", 4)}


def _require_entrance_permission(permission: str):
    async def _check(user: dict = Depends(require_company_permission(permission))):
        if user.get("active_company", {}).get("code") != db.ENTRANCE_INTERIOR_COMPANY_CODE:
            raise HTTPException(status_code=403, detail="Выберите компанию «Входные и межкомнатные двери»")
        return user
    return _check


class CalculateIn(BaseModel):
    params: Dict[str, Any]


class SaveCalculationIn(BaseModel):
    params: Dict[str, Any]
    notes: str = ""


class PriceUpdateIn(BaseModel):
    value: float


def _priced_labels(options, unit="₽"):
    return {key: f"{label} — {price} {unit}" for key, (label, price) in options.items()}


def _company_prices():
    company = db.ENTRANCE_INTERIOR_COMPANY_CODE
    overrides = db.get_metal_price_overrides(company)
    shared = db.get_shared_material_overrides(company)
    defaults = {
        thickness: imcost.PRICE_DEFAULTS.get(f"MDF_{thickness}", getattr(imcost, f"MDF_{thickness}"))
        for thickness in (6, 8, 10, 12, 16, 22)
    }
    merged_shared = {t: shared.get(f"mdf_{t}", defaults[t]) for t in defaults}
    metal_shared = {
        f"MDF_STANDARD.{thickness}": round(price * calc.MDF_SHEET_AREA_M2)
        for thickness, price in merged_shared.items()
    }
    return overrides, merged_shared, metal_shared


def _cladding_catalog():
    result = {}
    for key, (style, share) in _CLADDING_STYLES.items():
        series = interior_calc.get_series(key)
        if not series:
            continue
        models = []
        for model in series.get("models", []):
            variants = model.get("variants", [])
            models.append({
                "id": model["id"], "name": model["name"],
                "price": model.get("price"),
                "variants": [{"label": name, "price": price} for name, price in variants],
            })
        result[key] = {
            "label": series["label"], "template": series.get("tpl", ""),
            "type": series["type"], "hint": series.get("hint", ""),
            "style": style, "price_share": share,
            "colors": series.get("colors", []), "models": models,
        }
    return result


@router.get("/interior-model-photo/{series_key}/{model_id}")
def get_interior_model_photo(
    series_key: str,
    model_id: str,
    user: dict = Depends(_require_entrance_permission("calculator.entrance.view")),
):
    """Serve a catalog photo only for a known company-visible interior model."""
    series = interior_calc.get_series(series_key)
    model = interior_calc.get_model(series_key, model_id) if series else None
    if not model:
        raise HTTPException(status_code=404, detail="Модель не найдена")
    photo_path = interior_calc.get_model_photo(series_key, model_id)
    if not photo_path:
        raise HTTPException(status_code=404, detail="Для этой модели фото не найдено")
    return FileResponse(photo_path, headers={"Cache-Control": "private, max-age=3600"})


def _set_cladding_cost(params):
    """Apply the legacy entrance-door cladding price rule to request params."""
    params["interior_cladding_cost"] = 0
    params["interior_cladding_label"] = ""
    if not params.get("has_interior_cladding"):
        return
    series_key = params.get("interior_cladding_series")
    if series_key not in _CLADDING_STYLES:
        raise ValueError("Выберите доступную серию внутренней облицовки")
    model_id = params.get("interior_cladding_model_id")
    model = interior_calc.get_model(series_key, model_id)
    if not model:
        raise ValueError("Выберите модель внутренней облицовки")
    variant_idx = params.get("interior_cladding_variant_idx")
    base = interior_calc.get_base_price(series_key, model_id, variant_idx)
    if not base:
        raise ValueError("Для выбранной модели нужно выбрать вариант")
    base_price, base_label = base
    style, share = _CLADDING_STYLES[series_key]
    design_cost = round(base_price * share)
    mirror_cost = 0
    mirror_description = ""
    if params.get("cladding_has_mirror"):
        width = max(0, float(params.get("cladding_mirror_width_mm") or 0))
        height = max(0, float(params.get("cladding_mirror_height_mm") or 0))
        if width <= 0 or height <= 0:
            raise ValueError("Укажите ширину и высоту зеркала")
        area = (width / 1000) * (height / 1000)
        if style == "Царговая":
            mirror_cost = round(area * 750) - 250
            mirror_description = f"зеркало 4мм {round(area, 3)}м² × 750₽/м² − 250₽ (без ламинации)"
        else:
            edge = params.get("cladding_mirror_edge", "facet")
            if edge not in _CLADDING_MIRROR_EDGE_PRICES:
                raise ValueError("Выберите обработку кромки зеркала")
            edge_label, edge_rate = _CLADDING_MIRROR_EDGE_PRICES[edge]
            perimeter = 2 * (width + height) / 1000
            mirror_cost = round(area * 250 + perimeter * edge_rate)
            mirror_description = f"зеркало 4мм {round(area, 3)}м² × 250₽/м² + {edge_label.lower()} {round(perimeter, 2)}пог.м × {edge_rate}₽/пог.м"
    params["interior_cladding_cost"] = design_cost + mirror_cost
    params["interior_cladding_label"] = f"{base_label} ({style} {int(share * 100)}%)" + (f" + {mirror_description}" if mirror_description else "")


def _normalize_outer_panel_layout(params):
    """Validate browser-drawn panel geometry and recompute the uncovered area."""
    if params.get("outer_panel_mode") != "layout":
        params["outer_panel_layout"] = []
        return
    if params.get("door_type") == "termolux" or not params.get("mdf_outer_side"):
        params["outer_panel_layout"] = []
        return

    width = float(params.get("width") or 0)
    height = float(params.get("height") or 0)
    if not (0 < width <= 5000 and 0 < height <= 5000):
        raise HTTPException(status_code=422, detail="Проверьте размеры двери перед раскроем наружной панели")
    door_area = width * height / 1_000_000
    allowed_films = {name for name, _price, _roll_width in calc.PVC_FILM_PRICE_LIST}
    raw_layout = params.get("outer_panel_layout") or []
    if not isinstance(raw_layout, list) or len(raw_layout) > 40:
        raise HTTPException(status_code=422, detail="В раскладке допускается не более 40 элементов")

    layout = []
    drawn_area = 0.0
    remainder_film = ""
    for item in raw_layout:
        if not isinstance(item, dict):
            raise HTTPException(status_code=422, detail="Некорректная секция раскроя")
        film_name = str(item.get("film_name") or "")
        if film_name and film_name not in allowed_films:
            raise HTTPException(status_code=422, detail="В раскладке указана неизвестная плёнка")
        if item.get("is_remainder"):
            remainder_film = film_name
            continue

        points = item.get("points")
        if not isinstance(points, list) or not 3 <= len(points) <= 100:
            raise HTTPException(status_code=422, detail="Для каждой секции укажите от 3 до 100 точек")
        normalized_points = []
        for point in points:
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                raise HTTPException(status_code=422, detail="Некорректные координаты секции")
            try:
                x, y = float(point[0]), float(point[1])
            except (TypeError, ValueError):
                raise HTTPException(status_code=422, detail="Некорректные координаты секции")
            if not (math.isfinite(x) and math.isfinite(y) and 0 <= x <= 1 and 0 <= y <= 1):
                raise HTTPException(status_code=422, detail="Точки секции должны находиться внутри полотна")
            normalized_points.append([x, y])
        section_area = calc._polygon_area_frac(normalized_points) * door_area
        if section_area <= 0.0001:
            raise HTTPException(status_code=422, detail="Площадь секции должна быть больше нуля")
        drawn_area += section_area
        layout.append({"points": normalized_points, "film_name": film_name})

    if drawn_area > door_area * 1.02:
        raise HTTPException(status_code=422, detail="Суммарная площадь секций больше площади полотна")
    remainder_area = max(0.0, door_area - drawn_area)
    if remainder_area > 0.01 and remainder_film:
        layout.append({"area_m2": remainder_area, "film_name": remainder_film, "is_remainder": True})
    params["outer_panel_layout"] = layout


def _normalize_rib_count(params):
    """Validate the current source calculator's manual stiffener count."""
    raw_count = params.get("rib_count")
    if raw_count is None:
        return
    if isinstance(raw_count, bool):
        raise HTTPException(status_code=422, detail="Некорректное количество рёбер жёсткости")
    try:
        count = int(raw_count)
        if float(raw_count) != count:
            raise ValueError
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Некорректное количество рёбер жёсткости")
    if count not in (0, 1, 2, 3, 4):
        raise HTTPException(status_code=422, detail="Выберите от 0 до 4 рёбер жёсткости")
    if count == 4 and params.get("construction_type") != "welded":
        raise HTTPException(status_code=422, detail="4 ребра доступны только для сварной конструкции")
    params["rib_count"] = count


def _normalize_box_finish_and_dimensions(params):
    """Derive construction flags from UI selections and validate box adjustments."""
    door_type = params.get("door_type", "2k")
    if "outer_finish_kind" in params:
        params["mdf_outer_side"] = door_type != "termolux" and params.get("outer_finish_kind") == "mdf"
    if "inner_finish_kind" in params:
        inner_finish = params.get("inner_finish_kind")
        params["mdf_inner_side"] = inner_finish == "mdf"
        params["has_interior_cladding"] = inner_finish == "interior"

    if door_type not in ("thermo", "termolux"):
        if params.get("mdf_outer_side") and params.get("mdf_inner_side"):
            construction = "2side_mdf"
        elif params.get("fill_type") in ("minvata", "izovol"):
            construction = "welded"
        else:
            construction = "bonded"
        params["construction_type"] = construction

    if not params.get("mdf_outer_side"):
        # This option is only exposed with the outer MDF panel in the source UI.
        params["has_inner_steel_leaf"] = False
    if not (params.get("construction_type") == "2side_mdf" and params.get("has_inner_steel_leaf")):
        params["extra_corner_brackets"] = False

    for field, minimum, maximum, base_fn in (
        ("nalichnik_metal_mm", 30, 150, calc._nalichnik_metal_base_mm),
        ("threshold_height_mm", 20, 100, calc._threshold_height_base_mm),
    ):
        base = base_fn(door_type, params.get("construction_type", "bonded"))
        raw_value = params.get(field, base)
        if raw_value is None:
            raw_value = base
        try:
            value = int(raw_value)
            if isinstance(raw_value, bool) or float(raw_value) != value:
                raise ValueError
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="Размеры наличника и порога должны быть целыми числами")
        if not minimum <= value <= maximum:
            raise HTTPException(status_code=422, detail=f"Проверьте значение «{field}» ({minimum}–{maximum} мм)")
        params[field] = value


@router.get("/schema")
def get_schema(user: dict = Depends(_require_entrance_permission("calculator.entrance.view"))):
    """Return the stable input choices and editable price registry for the UI."""
    with _calculation_lock:
        registry = calc.get_price_registry()
        containers = {row["container"] for row in registry if row.get("container")}
        box_dimension_defaults = {
            door_type: {
                construction: {
                    "nalichnik_metal_mm": calc._nalichnik_metal_base_mm(door_type, construction),
                    "threshold_height_mm": calc._threshold_height_base_mm(door_type, construction),
                }
                for construction in ("bonded", "welded", "2side_mdf")
            }
            for door_type in ("2k", "3k", "thermo", "termolux")
        }
        containers.add("MDF_DENSITY_OPTIONS")
        original = {name: copy.deepcopy(getattr(calc, name)) for name in containers}
        interior_registry = interior_calc.get_price_registry()
        interior_containers = {row["container"] for row in interior_registry if row.get("container")}
        interior_original = {name: copy.deepcopy(getattr(interior_calc, name)) for name in interior_containers}
        interior_original.setdefault("DOOR_SERIES", copy.deepcopy(interior_calc.DOOR_SERIES))
        imcost_original = {t: copy.deepcopy(getattr(imcost, f"MDF_{t}")) for t in (6, 8, 10, 12, 16, 22)}
        try:
            overrides, shared, metal_shared = _company_prices()
            interior_overrides = db.get_interior_catalog_overrides(db.ENTRANCE_INTERIOR_COMPANY_CODE)
            interior_labels = db.get_label_overrides("межкомнатка-каталог", db.ENTRANCE_INTERIOR_COMPANY_CODE)
            imcost.apply_price_overrides({f"MDF_{t}": p for t, p in shared.items()})
            calc.apply_price_overrides({**overrides, **metal_shared})
            interior_calc.apply_price_overrides(interior_overrides)
            interior_calc.apply_label_overrides(interior_labels)
            registry = calc.get_price_registry()
            permissions = user.get("active_company", {}).get("permissions", {})
            return {
                "can_calculate": bool(permissions.get("calculator.entrance.calculate")),
                "can_view_history": bool(permissions.get("history.view")),
                "can_view_prices": bool(permissions.get("prices.view")),
                "can_manage_prices": bool(permissions.get("prices.edit")),
                "door_types": calc.DOOR_TYPES,
                "steel_thickness_options": calc.STEEL_THICKNESS_OPTIONS,
        "leaf_thickness_options_by_type": calc.LEAF_THICKNESS_OPTIONS_BY_TYPE,
        "paint_options": _priced_labels(calc.PAINT, "₽/кг"),
        "fill_types": {"foam": "Пенопласт", "izovol": "Изовол", "minvata": "Минеральная вата"},
        "fill_densities": {
            "foam": list(calc.FOAM_DENSITY),
            "izovol": list(calc.IZOVOL_DENSITY),
            "minvata": [50],
        },
        "mdf_thickness_options": [6, 8, 10, 12, 16, 22],
        "mdf_density_options": {
            key: {"label": label, "thickness_prices": prices}
            for key, (label, prices) in calc.MDF_DENSITY_OPTIONS.items()
        },
        "film_options": [
            {"value": name, "label": f"{name} — {price} ₽/пог. м", "price": price, "roll_width_mm": width}
            for name, price, width in calc.PVC_FILM_PRICE_LIST
        ],
        "lock_lengths_by_type": calc.LOCK_LENGTHS_BY_TYPE,
        "lock_brands": {
            "suvald": _priced_labels(calc.LOCKS_SUVALD),
            "cylinder": _priced_labels(calc.LOCKS_CYLINDER),
        },
        "handle_options": _priced_labels(calc.HANDLE_OPTIONS),
        "peephole_options": _priced_labels(calc.PEEPHOLE),
        "turn_knob_options": _priced_labels(calc.TURN_KNOB_OPTIONS),
        "cylinder_options": _priced_labels(calc.CYLINDER_MECHANISM_OPTIONS),
        "cylinder_turntable_options": _priced_labels(calc.CYLINDER_TURNTABLE_OPTIONS),
        "armor_side_options": [
            {"value": "none", "label": "Не устанавливать"},
            *[{"value": f"armor:{key}", "label": f"Броня: {value[0]} — {value[1]} ₽"} for key, value in calc.ARMOR_ONLY_OPTIONS.items()],
            *[{"value": f"decor:{key}", "label": f"Накладка: {value[0]} — {value[1]} ₽"} for key, value in calc.DECOR_PLATE_OPTIONS.items()],
        ],
        "hinge_options": _priced_labels(calc.HINGES),
        "hinge_count_options": calc.HINGE_COUNTS,
        "thermo_contour_options": calc.THERMO_CONTOUR_OPTIONS,
        "weatherstrip_options": _priced_labels(calc.WEATHERSTRIP, "₽/м"),
        "bolt_options": _priced_labels(calc.BOLT_OPTIONS),
        "opening_side_options": {"left": "Левое", "right": "Правое"},
        "opening_options": {"outer": "Наружное", "inner": "Внутреннее"},
        "box_options": {"closed": "Закрытая коробка", "open": "Открытая коробка"},
        "leaf_pattern_options": ["stamp", "flat", "texture"],
        "stamp_pattern_options": calc.LEAF_STAMP_PATTERNS,
        "leaf_pattern_labor": {
            "auto_by_type": calc.LABOR_BEND_LEAF_BY_TYPE,
            "manual": calc.LABOR_LEAF_BEND_MANUAL_TEXTURE,
        },
        "cnc_milling_options": {
            key: {"label": label, "price": price}
            for key, (label, price) in calc.CNC_MILLING_OUTER_LEVELS.items()
        },
        "uv_print_patina_price": calc.UV_PRINT_PATINA,
        "standard_leaf_sizes": {"widths_mm": list(calc.STANDARD_LEAF_WIDTHS_MM), "height_mm": calc.STANDARD_LEAF_HEIGHT_MM},
        "outer_panel_mode_options": {"single": "Один цвет", "layout": "Несколько секций"},
        "box_dimension_defaults": box_dimension_defaults,
        "nalichnik_thickness_options": calc.NALICHNIK_THICKNESS_OPTIONS,
        "nalichnik_default_width_mm": calc.NALICHNIK_WIDTH_MM,
        "filenka_options": calc.FILENKA_OPTIONS,
        "filenka_positions_by_count": {
            str(count): [
                {"value": key, "label": calc.FILENKA_POSITION_LABELS.get(key, key),
                 "width_mm": dims[0], "height_mm": dims[1]}
                for key, dims in (data.get("glass_positions") or {}).items()
            ]
            for count, data in calc.FILENKA_DATA.items()
        },
        "kovka_options": {"none": "Нет", "inside": "Внутри", "outside": "Снаружи", "both": "С двух сторон"},
        "glazing_price_per_m2": calc.GLAZING_PRICE_PER_M2,
        "glazing_facet_surcharge": calc.GLAZING_FACET_SURCHARGE,
        "glazing_kovka_surcharge": calc.GLAZING_KOVKA_SURCHARGE,
                "interior_cladding": _cladding_catalog(),
                "cladding_mirror": {
                    "tsarg_price_per_m2": 750, "tsarg_lamination_discount": 250,
                    "shchit_price_per_m2": 250,
                    "edge_options": {key: {"label": label, "price_per_m": price}
                                     for key, (label, price) in _CLADDING_MIRROR_EDGE_PRICES.items()},
                },
        "defaults": {
            "door_type": "2k", "width": calc.BASE_WIDTH_MM, "height": calc.BASE_HEIGHT_MM,
            "batch_qty": 1, "thickness_leaf": 1.2, "thickness_leaf_inner": 1.2,
            "thickness_box": 1.2, "leaf_thickness_mm": calc.LEAF_THICKNESS_REFERENCE_MM["2k"],
            "box_type": "closed", "construction_type": "bonded", "rib_count": 3,
            "nalichnik_metal_mm": calc._nalichnik_metal_base_mm("2k", "bonded"),
            "threshold_height_mm": calc._threshold_height_base_mm("2k", "bonded"),
            "extra_corner_brackets": False, "opening_side": "right",
            "opening": "outer", "paint_type": "shagreen_std", "paint_kg": 1.2,
            "fill_type": "foam", "fill_density": 10, "fill_volume_m3": 0.16,
            "lock_length": "длинный", "lock_mechanism": "suvald", "lock_brand": "gardian",
            "second_lock": False, "lock2_mechanism": "suvald", "lock2_brand": "gardian",
            "handle_finish": "black", "has_peephole": True, "peephole": "small",
            "has_turn_knob": True, "turn_knob_finish": "black",
            "armor_outer_choice": "armor:black", "armor_inner_choice": "decor:black",
            "cylinder_mechanism": "standard", "cylinder_mechanism_type": "shaft",
            "cylinder_turntable": "standard", "has_bolt": True, "bolt_type": "standard",
            "hinge_type": "italy", "hinge_count": 3, "weatherstrip": "d_10",
            "lock_area_insulation": True,
            "leaf_count": 1, "width_2": calc.BASE_WIDTH_MM, "hinge_count_2": 2,
            "contour_count": calc.THERMO_DEFAULT_CONTOURS,
            "filenka_count": 1, "filenka_glazed_positions": [], "kovka_position": "none",
            "kovka_overlay": False, "has_glazing": False, "glazing_width_mm": 0,
            "glazing_height_mm": 0, "glazing_facet": False, "glazing_kovka": False,
            "inner_finish_kind": "metal", "has_interior_cladding": False,
            "interior_cladding_series": "pet", "interior_cladding_model_id": None,
            "interior_cladding_variant_idx": 0, "interior_cladding_color_idx": 0,
            "cladding_has_mirror": False, "cladding_mirror_width_mm": 0,
            "cladding_mirror_height_mm": 0, "cladding_mirror_edge": "facet",
            "mdf_thickness": 6, "mdf_density": "standard", "mdf_thickness_outer": 6,
            "mdf_density_outer": "standard", "mdf_thickness_inner": 6,
            "mdf_density_inner": "standard", "mdf_outer_side": False, "mdf_inner_side": False,
            "has_inner_steel_leaf": False, "paint_custom_price": 0,
            "pvc_film_name_outer": "", "pvc_film_name_inner": "",
            "outer_finish_kind": "metal", "leaf_pattern": "stamp", "leaf_stamp_count": 1,
            "mdf_density_outer": "standard", "outer_milling_level": "none", "uv_print_patina": False,
            "has_outer_two_colors": False, "pvc_film_name_outer_2": "",
            "outer_panel_mode": "single", "outer_panel_layout": [],
            "outer_canvas_mode": "polygon", "pvc_film_name_outer_leaf2": "",
            "has_nalichnik_mdf": False, "nalichnik_film_name": "",
            "nalichnik_thickness_mm": calc.NALICHNIK_THICKNESS_OPTIONS[0],
            "nalichnik_width_mm": calc.NALICHNIK_WIDTH_MM, "has_nalichnik_g_obraznyy": False,
            "has_falsh_framuga": False, "falsh_framuga_width_mm": 0,
            "falsh_framuga_height_mm": 0, "falsh_framuga_color_source": "",
            "margin_percent": calc.DEFAULT_MARGIN_PERCENT, "overhead": calc.DEFAULT_OVERHEAD,
        },
                "registry": [
                    {"key": row["key"], "label": row["label"], "group": row["group"],
                     "unit": row["unit"], "value": calc._get_registry_current_value(row)}
                    for row in registry
                ],
                "custom_hardware": [
                    {key: item.get(key) for key in ("id", "name", "category", "price", "currency")}
                    for item in db.get_custom_metal_hardware(company_code=db.ENTRANCE_INTERIOR_COMPANY_CODE)
                ],
            }
        finally:
            for name, value in original.items():
                setattr(calc, name, value)
            for name, value in interior_original.items():
                setattr(interior_calc, name, value)
            for thickness, value in imcost_original.items():
                setattr(imcost, f"MDF_{thickness}", value)


@router.post("/calculate")
def calculate(data: CalculateIn, user: dict = Depends(_require_entrance_permission("calculator.entrance.calculate"))):
    """Calculate with the entrance/interior company's price set and return its snapshot."""
    params = data.params
    if params.get("door_type", "2k") not in calc.DOOR_TYPES:
        raise HTTPException(status_code=422, detail="Неизвестный тип входной двери")
    with _calculation_lock:
        registry = calc.get_price_registry()
        containers = {row["container"] for row in registry if row.get("container")}
        containers.add("MDF_DENSITY_OPTIONS")
        original = {name: copy.deepcopy(getattr(calc, name)) for name in containers}
        interior_registry = interior_calc.get_price_registry()
        interior_containers = {row["container"] for row in interior_registry if row.get("container")}
        interior_original = {name: copy.deepcopy(getattr(interior_calc, name)) for name in interior_containers}
        interior_original.setdefault("DOOR_SERIES", copy.deepcopy(interior_calc.DOOR_SERIES))
        imcost_original = {
            thickness: copy.deepcopy(getattr(imcost, f"MDF_{thickness}"))
            for thickness in (6, 8, 10, 12, 16, 22)
        }
        try:
            overrides, shared, metal_shared = _company_prices()
            interior_overrides = db.get_interior_catalog_overrides(db.ENTRANCE_INTERIOR_COMPANY_CODE)
            interior_labels = db.get_label_overrides("межкомнатка-каталог", db.ENTRANCE_INTERIOR_COMPANY_CODE)
            imcost.apply_price_overrides({f"MDF_{t}": p for t, p in shared.items()})
            calc.apply_price_overrides({**overrides, **metal_shared})
            interior_calc.apply_price_overrides(interior_overrides)
            interior_calc.apply_label_overrides(interior_labels)
            calc.sync_custom_hardware(db.get_custom_metal_hardware(company_code=db.ENTRANCE_INTERIOR_COMPANY_CODE))
            _normalize_outer_panel_layout(params)
            _normalize_box_finish_and_dimensions(params)
            _normalize_rib_count(params)
            _set_cladding_cost(params)
            result = calc.calculate_cost(params)
            effective_prices = {
                row["key"]: calc._get_registry_current_value(row)
                for row in calc.get_price_registry()
            }
            effective_cladding_prices = {
                row["key"]: interior_calc._get_registry_current_value(row)
                for row in interior_calc.get_price_registry()
            }
            return {
                "result": result,
                "price_snapshot": {
                    "effective_prices": effective_prices,
                    "interior_cladding_prices": effective_cladding_prices,
                    "shared_materials": shared,
                    "custom_hardware": [
                        {key: item.get(key) for key in ("id", "name", "category", "price", "currency")}
                        for item in db.get_custom_metal_hardware(company_code=db.ENTRANCE_INTERIOR_COMPANY_CODE)
                    ],
                },
            }
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise HTTPException(status_code=422, detail=f"Не удалось рассчитать параметры двери: {exc}") from exc
        finally:
            for name, value in original.items():
                setattr(calc, name, value)
            for name, value in interior_original.items():
                setattr(interior_calc, name, value)
            for thickness, value in imcost_original.items():
                setattr(imcost, f"MDF_{thickness}", value)


@router.post("/history")
def save_calculation(
    data: SaveCalculationIn,
    user: dict = Depends(_require_entrance_permission("calculator.entrance.calculate")),
):
    """Recalculate with current company prices and save an immutable snapshot."""
    calculated = calculate(CalculateIn(params=copy.deepcopy(data.params)), user)
    result = calculated["result"]
    if result.get("blocked"):
        raise HTTPException(status_code=422, detail="Нельзя сохранить конфигурацию без автоматического расчёта")
    company_code = user["active_company"]["code"]
    calculation_id = db.save_entrance_calculation(
        user_id=user["id"], company_code=company_code,
        params=data.params, result=result,
        price_snapshot=calculated["price_snapshot"], notes=data.notes,
    )
    return {"id": calculation_id, **calculated}


@router.get("/history")
def list_calculations(
    limit: int = 100,
    user: dict = Depends(_require_entrance_permission("history.view")),
):
    """List recent calculations visible to members of the active company."""
    return db.get_entrance_calculations(user["active_company"]["code"], limit)


@router.get("/history/{calculation_id}")
def get_calculation(
    calculation_id: int,
    user: dict = Depends(_require_entrance_permission("history.view")),
):
    """Load a saved calculation only if it belongs to the active company."""
    row = db.get_entrance_calculation(calculation_id, user["active_company"]["code"])
    if row is None:
        raise HTTPException(status_code=404, detail="Расчёт не найден")
    return row


def _current_price_rows(apply_company_overrides=True):
    with _calculation_lock:
        registry = calc.get_price_registry()
        containers = {row["container"] for row in registry if row.get("container")}
        containers.add("MDF_DENSITY_OPTIONS")
        original = {name: copy.deepcopy(getattr(calc, name)) for name in containers}
        try:
            overrides, shared, metal_shared = _company_prices()
            if apply_company_overrides:
                calc.apply_price_overrides({**overrides, **metal_shared})
            registry = calc.get_price_registry()
            return [
                {
                    "key": row["key"], "label": row["label"],
                    "group": row["group"], "unit": row["unit"],
                    "value": calc._get_registry_current_value(row),
                    "is_override": apply_company_overrides and (row["key"] in overrides or (
                        row["key"].startswith("MDF_STANDARD.")
                        and f"mdf_{row['key'].rsplit('.', 1)[1]}" in shared
                    )),
                }
                for row in registry
            ]
        finally:
            for name, value in original.items():
                setattr(calc, name, value)


@router.get("/prices")
def get_prices(user: dict = Depends(_require_entrance_permission("prices.view"))):
    return _current_price_rows()


@router.get("/prices/history")
def get_price_history(user: dict = Depends(_require_entrance_permission("prices.view"))):
    company = user["active_company"]["code"]
    metal = db.get_metal_price_history(company_code=company)
    shared = db.get_shared_material_history(company_code=company)
    return sorted(
        [{**row, "source": "metal"} for row in metal]
        + [{**row, "source": "shared"} for row in shared],
        key=lambda row: row.get("changed_at") or "", reverse=True,
    )[:200]


@router.put("/prices")
def update_price(
    data: PriceUpdateIn,
    key: str,
    user: dict = Depends(_require_entrance_permission("prices.edit")),
):
    if not math.isfinite(data.value) or not 0 <= data.value <= 1_000_000_000:
        raise HTTPException(status_code=422, detail="Цена должна быть числом от 0 до 1 000 000 000")
    rows = {row["key"]: row for row in _current_price_rows()}
    if key not in rows:
        raise HTTPException(status_code=404, detail="Такой цены нет в реестре калькулятора")
    company = user["active_company"]["code"]
    current = rows[key]["value"]
    if key.startswith("MDF_STANDARD."):
        try:
            thickness = int(key.rsplit(".", 1)[1])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Некорректный ключ общей цены МДФ") from exc
        shared = db.get_shared_material_overrides(company)
        defaults = {
            t: imcost.PRICE_DEFAULTS.get(f"MDF_{t}", getattr(imcost, f"MDF_{t}"))
            for t in (6, 8, 10, 12, 16, 22)
        }
        old_shared = shared.get(f"mdf_{thickness}", defaults.get(thickness))
        if old_shared is None:
            raise HTTPException(status_code=422, detail="Неизвестная толщина общей МДФ")
        new_shared = round(data.value / calc.MDF_SHEET_AREA_M2, 2)
        db.set_shared_material_override(
            f"mdf_{thickness}", new_shared, old_shared, user["id"], company,
        )
    else:
        db.set_metal_price_override(key, data.value, current, user["id"], company)
    return next(row for row in _current_price_rows() if row["key"] == key)


@router.delete("/prices")
def reset_price(
    key: str,
    user: dict = Depends(_require_entrance_permission("prices.edit")),
):
    rows = {row["key"]: row for row in _current_price_rows()}
    defaults = {row["key"]: row for row in _current_price_rows(apply_company_overrides=False)}
    if key not in rows:
        raise HTTPException(status_code=404, detail="Такой цены нет в реестре калькулятора")
    company = user["active_company"]["code"]
    if key.startswith("MDF_STANDARD."):
        thickness = int(key.rsplit(".", 1)[1])
        default_sheet_value = defaults[key]["value"]
        default_shared_value = round(default_sheet_value / calc.MDF_SHEET_AREA_M2, 2)
        db.reset_shared_material_override(
            f"mdf_{thickness}", company, old_value=rows[key]["value"] / calc.MDF_SHEET_AREA_M2,
            new_value=default_shared_value, user_id=user["id"],
        )
    else:
        db.reset_metal_price_override(
            key, company, old_value=rows[key]["value"], new_value=defaults[key]["value"],
            user_id=user["id"],
        )
    return next(row for row in _current_price_rows() if row["key"] == key)
