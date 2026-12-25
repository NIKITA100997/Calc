"""
Doors CRM — главный файл приложения
Версия 4.0 — с нарядом-заказом
"""

import os
import copy
import json
import io
import re
import uuid
import zipfile
from urllib.parse import quote
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import database as db
import calculator as calc
from excel_generator import generate_kp_excel, describe_item_name, describe_item_hardware
from bdk_kp_generator import generate_bdk_kp_excel
from spec_generator import generate_door_spec_excel, generate_interior_spec_excel
from naryad_generator import (generate_naryad_excel, get_auto_params, VARIABLE_CATALOG,
                               NARYAD_PRINTABLE_FIELDS, NARYAD_SECTION_ORDER,
                               TEMPLATE_PATH as NARYAD_TEMPLATE_PATH, SHEET_NAME as NARYAD_SHEET_NAME)
from pasport_generator import generate_pasport_word, get_door_designation
from materials_report_generator import generate_materials_report_excel, compute_materials_totals
from steklo_order_generator import (
    generate_steklo_report_excel, compute_rows as _steklo_compute_rows,
    build_filling as _steklo_build_filling, PACKET_TYPES as _STEKLO_PACKET_TYPES,
    TRIPLEX_ONLY_TYPE as _STEKLO_TRIPLEX_ONLY,
    GLASS_ONLY_TYPE as _STEKLO_GLASS_ONLY,
    PRETEMPERED_GLASSES as _STEKLO_PRETEMPERED_GLASSES,
    glass_options as _steklo_glass_options, spacer_options as _steklo_spacer_options,
    cost_price_catalog as _steklo_price_catalog,
    generate_cost_price_template_excel as _steklo_price_template_xlsx,
    generate_cost_check_excel as _steklo_cost_check_xlsx,
    save_price_overrides as _steklo_save_prices,
    load_price_overrides as _steklo_load_prices,
    export_sales_order_json as _steklo_export_sales_order_json,
    import_sales_order_json as _steklo_import_sales_order_json,
    TEMPER_KINDS as _STEKLO_TEMPER_KINDS, TEMPER_LABELS as _STEKLO_TEMPER_LABELS,
    temper_default_price as _steklo_temper_default_price,
    is_assembled_triplex as _steklo_is_assembled_triplex,
    temper_kind as _steklo_temper_kind,
    is_facet_eligible as _steklo_is_facet_eligible,
    cost_breakdown as _steklo_cost_breakdown,
    generate_materials_summary_excel as _steklo_materials_summary_xlsx,
    TRIPLEX_FILM_TYPES as _STEKLO_FILM_TYPES,
    TRIPLEX_FILM_TYPE_DEFAULT as _STEKLO_FILM_TYPE_DEFAULT,
    FIRE_GELS as _STEKLO_FIRE_GELS,
    FIRE_GEL_DEFAULT as _STEKLO_FIRE_GEL_DEFAULT,
    normalize_fire_gel as _steklo_normalize_fire_gel,
    build_kp_items as _steklo_build_kp_items,
    import_report_xlsx as _steklo_import_report_xlsx,
    compute_combined_batch_savings as _steklo_compute_combined_batch_savings,
    apply_combined_batch as _steklo_apply_combined_batch)
import door_scheme
import bitrix_sync
import metal_door_calculator as mcalc
import interior_door_calculator as icalc

# 2026-10-29 — новый FastAPI+React фронтенд (Фаза 0/0.5, strangler fig,
# см. память проекта) — здесь используется только для ссылки-перехода на
# интерактивный редактор схемы полотна (наряд.py:naryad_page). Порт может
# отличаться, если 5173 занят (Vite сам берёт следующий свободный) —
# править здесь, если реально используемый порт другой.
FRONTEND_BASE_URL = "http://localhost:5173"

# ============================================================================
# НАСТРОЙКИ СТРАНИЦЫ
# ============================================================================
st.set_page_config(
    page_title="Doors CRM",
    page_icon="🚪",
    layout="wide",
    initial_sidebar_state="expanded"
)

if 'db_initialized' not in st.session_state:
    db.init_db()
    st.session_state.db_initialized = True

# Базовые цвета/радиус/шрифт — через .streamlit/config.toml ([theme], официальный
# механизм Streamlit, переживает обновления версии). Здесь — только точечная доводка
# того, что config.toml не покрывает (тени на карточках, чуть плотнее заголовки) —
# таргетинг на data-testid Streamlit 1.5x; если после обновления Streamlit разметка
# изменится, эти конкретные штрихи могут перестать применяться (сама тема — нет).
st.markdown("""
<style>
[data-testid="stVerticalBlockBorderWrapper"] {
    box-shadow: 0 1px 2px rgba(30,24,18,0.04), 0 1px 8px rgba(30,24,18,0.03);
}
[data-testid="stMetric"] {
    background: transparent;
}
[data-testid="stMetricValue"] {
    font-weight: 800;
    letter-spacing: -0.01em;
}
h1, h2, h3 {
    letter-spacing: -0.015em;
}
.stButton > button[kind="primary"] {
    font-weight: 650;
    box-shadow: 0 1px 2px rgba(30,24,18,0.04), 0 1px 8px rgba(30,24,18,0.03);
}
</style>
""", unsafe_allow_html=True)

# ============================================================================
# ПАРАМЕТРЫ КАЛЬКУЛЯТОРА ПО УМОЛЧАНИЮ
# ============================================================================
DEFAULT_CALC_PARAMS = {
    'custom_name': '',
    # 2026-10-25 — решение пользователя: «убрать везде стандартные значения,
    # сделать проверку на заполненность» (экраны «Конструктив»+«Фурнитура») —
    # None/0/'' здесь означает «сотрудник ещё не выбрал», а не настоящий
    # дефолт. См. _pp_select_required/_pp_radio_required и
    # _pp_missing_fields() — экран «Конструктив» выше в файле.
    'door_type': 'ei60', 'panels': 1, 'width': 0, 'height': 0,
    'metal_thickness': None, 'opening': None, 'opening_side': None,
    'minplita_type': 'dpm', 'margin_percent': 0.15, 'extra_markup_percent': 0.0,
    'with_nalichnik': True, 'leaf_depth': None, 'active_leaf_width': None,
    'handle': None, 'lock': None, 'closer': 'none',
    'closer_custom_name': '', 'closer_custom_price': None,
    # 2026-10-28: «Порог»/«Профиль порога» слиты в один список — threshold_profile
    # больше не отдельное поле (см. calc.THRESHOLDS/THRESHOLD_LABELS).
    'threshold': None, 'extra_hinges': 0, 'vent_grilles': 0, 'leaf_lukes': 0,
    'glazing_type': 'none', 'glass_width': 0, 'glass_height': 0,
    'glazing_qty': 1, 'frame': 'none',
    # Остекление доп. створки (двупольные остеклённые) — независимый набор,
    # см. calculator.py: блок «6. ОСТЕКЛЕНИЕ» и лист «Блок X-4-3» Калькулятор.xlsx.
    'glazing2_type': 'none', 'glass2_width': 0, 'glass2_height': 0,
    'glazing2_qty': 1, 'frame2': 'none',
    # Привязка проёма и позиционирование рамки (лист «Блок X-3») — для наряда/
    # схемы полотна; в расчёт цены не входят.
    'glass_anchor': 'center', 'frame_position': 'flush',
    'glass2_anchor': 'center', 'frame2_position': 'flush', 'vent_anchor': 'bottom',
    # Пошаговый мастер ПП: класс изделия (PP_CLASSES) и вариант (PP_VARIANTS).
    'pp_class': None, 'pp_variant': None,
    # Базовая комплектация (экран «Прочее», _PP_BASE_ITEMS) — {ключ: bool},
    # пусто = всё включено; в цену не входит, идёт в наряд-заказ.
    'base_items': {},
    'framuga_type': 'none', 'framuga_area': 0, 'framuga_glass_price': 0,
    'framuga_width_mm': 0, 'framuga_height_mm': 0,
    'vent_width_mm': 0, 'vent_height_mm': 0, 'luke_width_mm': 0, 'luke_height_mm': 0,
    'bumper': 'none', 'dobor_mm': 0, 'dobor_zinc': False, 'dobor_nonstand': False,
    'paint_type': None, 'diff_colors': False, 'color_ral': '',
    'diff_leaf_sides': False, 'box_area_m2': 0.0, 'box_ral': '', 'leaf_ral': '',
    'leaf_outer_ral': '', 'leaf_inner_ral': '',
    'disassemblable_box': False, 'extended_box': False, 'stainless_threshold': False,
    'prep_antipanik': False, 'prep_domofon': False, 'prep_skud': False,
    'prep_recessed_closer': False, 'prep_grounding': False, 'prep_hanging_lock': False, 'prep_gerkon': False,
    'prep_coordinator': False,
    'nonstand_packaging': False, 'stretch_film': False,
    'has_nizhnik': False, 'working_leaf_width': 0,
    'nalichnik_width_zamkovaya': 0, 'nalichnik_width_verhniy': 0,
    'nalichnik_width_petlevaya': 0, 'nalichnik_width_nizhniy': 0,
    'additional_lock': False, 'additional_lock_name': '', 'additional_lock_price': 0,
    'lock_custom_name': '', 'lock_custom_price': 0,
    'handle_custom_name': '', 'handle_custom_price': 0,
    'cylinder': None,
    # Ниже — больше НЕ читаются calculate_cost()/мастером (убраны 2026-10-24:
    # «Стороны», «Антивандальная рамка», старые булевы цилиндра), но ключи
    # оставлены в дефолтах — старая форма (?legacy=1) до сих пор обращается к
    # ним по params[...] БЕЗ .get() (прямой доступ по ключу) — без этих
    # дефолтов её рендер упал бы с KeyError.
    'hardware_sides': 1, 'no_cylinder': False, 'standalone_cylinder': False,
    'anti_vandal_frame': False,
    'use_pricelist_base': True, 'galvanized_steel': False,
    'montaj_ushi_size_mm': 150, 'zaglushki_anker_qty': 6,
    'protivosjem_diameter_mm': 14, 'kontur_polotno_profile': 'D-12×10',
    'kontur_korobka_profile': 'D-9×8', 'zaklepki_malyar_qty': 8, 'zaklepki_sborka_qty': 2,
    'vent_grille_type': 'vent_standart',
    'custom_paint_price': 0, 'paint_surcharge_pct': 0.0, 'price_rounding_step': 50,
    'custom_extras': [],
}

# ============================================================================
# ПОЗИЦИИ ПРАЙС-ЛИСТА НГ-ГРУПП (для быстрого выбора в калькуляторе)
# ============================================================================
_PRICE_LIST_DOOR_LABELS = {'ei60': '🔥 EI-60', 'eis60': '💨 EIS-60', 'tech_insulated': '🛡 Тех. утеплённая'}
_PRICE_LIST_TABLE_PREFIX = {'ei60': 'ei60', 'eis60': 'eis60', 'tech_insulated': 'tech'}


def _idx(options, value, default=0):
    """Индекс value в options для index= у selectbox/radio — без этого виджет
    показывает своё последнее состояние, а не значение из params (сброс/подстановка
    из прайса/открытие черновика визуально не применялись бы)."""
    try:
        return list(options).index(value)
    except ValueError:
        return default


# Экраны «Конструктив»/«Фурнитура» ПП-мастера — решение пользователя
# 2026-10-25: «убрать везде стандартные значения, сделать проверку на
# заполненность, чтобы сотрудник точно прошёл по всем пунктам». _PP_UNSET —
# сентинел-пункт, который принудительно ставится ПЕРВЫМ в списке опций
# selectbox/radio, пока params[key] is None — реальное значение нигде не
# подставляется молча. _pp_select_required/_pp_radio_required возвращают
# None, если сотрудник ещё не сделал выбор (читается _pp_missing_fields()).
_PP_UNSET = "—"


def _pp_select_required(label, options, params, params_key, format_func=None, **kwargs):
    """params_key — ключ в params (не путать с kwargs['key'] — ключом виджета
    Streamlit, который можно передать отдельно через **kwargs)."""
    opts = [_PP_UNSET] + list(options)
    idx = _idx(opts, params.get(params_key), 0)
    # str(x) — без format_func Streamlit сам делал бы str() на отображение;
    # передавая СВОЙ format_func (даже тождественный), мы это отключаем, так
    # что сырое число (напр. 1.2) ломает протобуф-сериализацию ("bad argument
    # type") — приводим явно, это и была настоящая причина краша при проверке.
    def _fmt(x):
        return "— выберите —" if x == _PP_UNSET else (format_func(x) if format_func else str(x))
    status = "🟢" if params.get(params_key) is not None else "🔴"
    val = st.selectbox(f"{status} {label}", opts, index=idx, format_func=_fmt, **kwargs)
    params[params_key] = None if val == _PP_UNSET else val
    return params[params_key]


def _pp_radio_required(label, options, params, params_key, format_func=None, **kwargs):
    """params_key — ключ в params (не путать с kwargs['key'] — ключом виджета)."""
    opts = [_PP_UNSET] + list(options)
    idx = _idx(opts, params.get(params_key), 0)
    def _fmt(x):
        return "— выберите —" if x == _PP_UNSET else (format_func(x) if format_func else str(x))
    status = "🟢" if params.get(params_key) is not None else "🔴"
    val = st.radio(f"{status} {label}", opts, index=idx, format_func=_fmt, **kwargs)
    params[params_key] = None if val == _PP_UNSET else val
    return params[params_key]


def _pp_checklist(params):
    """Чек-лист заполненности экранов «Конструктив»/«Фурнитура» ПП-мастера —
    решение пользователя 2026-10-25: «сделать проверку на заполненность,
    чтобы сотрудник точно прошёл по всем пунктам». Каждый пункт — (подпись,
    заполнено?); условные пункты (напр. RAL короба — только если включены
    «разные цвета») включаются в список ТОЛЬКО когда реально показываются на
    экране — иначе чек-лист требовал бы заполнить поля, которых сотрудник
    физически не видит. Возвращает список (label, bool)."""
    is_fire = params.get('door_type') in ('ei60', 'eis60')
    is_double = params.get('panels') == 2
    items = [
        ("Ширина", bool(params.get('width'))),
        ("Высота", bool(params.get('height'))),
        ("Тип открывания", params.get('opening') is not None),
        ("Позиционирование", params.get('opening_side') is not None),
        ("Толщина металла", params.get('metal_thickness') is not None),
        ("Тип покрытия", params.get('paint_type') is not None),
        ("Цвет покрытия (RAL)", bool((params.get('color_ral') or '').strip())),
        ("Порог", params.get('threshold') is not None),
        ("Замок", params.get('lock') is not None),
        ("Ручки", params.get('handle') is not None),
        ("Цилиндр", params.get('cylinder') is not None),
        ("Доводчик", params.get('closer') is not None),
    ]
    if is_double:
        items.append(("Ширина основной створки", bool(params.get('working_leaf_width'))))
    if is_fire and not is_double:
        items.append(("Толщина полотна", params.get('leaf_depth') is not None))
    if is_fire and is_double and params.get('with_nalichnik'):
        items.append(("Ширина рабочей створки", params.get('active_leaf_width') is not None))
    if params.get('diff_colors'):
        items.append(("RAL короба", bool((params.get('box_ral') or '').strip())))
        items.append(("RAL полотна", bool((params.get('leaf_ral') or '').strip())))
        items.append(("Площадь короба", bool(params.get('box_area_m2'))))
    if params.get('with_nalichnik'):
        items.append(("Наличник — замковая", bool(params.get('nalichnik_width_zamkovaya'))))
        items.append(("Наличник — верхний", bool(params.get('nalichnik_width_verhniy'))))
        items.append(("Наличник — петлевая", bool(params.get('nalichnik_width_petlevaya'))))
        if params.get('has_nizhnik', True):
            items.append(("Наличник — нижний", bool(params.get('nalichnik_width_nizhniy'))))
    if params.get('glazing_type') not in (None, 'none') and params.get('glazing_type') not in _PP_GLAZING_PER_UNIT:
        items.append(("Видимый размер стекла", bool(params.get('glass_width') and params.get('glass_height'))))
    if (is_double and params.get('glazing2_type') not in (None, 'none')
            and params.get('glazing2_type') not in _PP_GLAZING_PER_UNIT):
        items.append(("Видимый размер стекла (доп. створка)",
                      bool(params.get('glass2_width') and params.get('glass2_height'))))
    if params.get('lock') == 'own_entry':
        items.append(("Название своего замка", bool((params.get('lock_custom_name') or '').strip())))
    if params.get('handle') == 'own_entry':
        items.append(("Название своей ручки", bool((params.get('handle_custom_name') or '').strip())))
    if params.get('additional_lock'):
        items.append(("Название доп. замка", bool((params.get('additional_lock_name') or '').strip())))
    return items


def _steklo_temper_price_field(kind, current_price, key_prefix, label_suffix=""):
    """Выбирает текущую цену из прайса или разрешает ввести её вручную.

    current_price — уже сохранённая цена этой позиции: совпадение с ценой
    прайса выбирает режим «Из прайса», любое другое значение сохраняется как
    ручное. Старые значения ключа выбора (названия поставщиков) сбрасываются.
    """
    price_key = f"{key_prefix}_sel"
    manual_key = f"{key_prefix}_manual"
    price_from_catalog = _steklo_temper_default_price(kind)
    choices = ["price", "manual"]
    if st.session_state.get(price_key) not in choices:
        st.session_state.pop(price_key, None)
    price_is_current = (
        current_price is None and price_from_catalog is None
        or current_price is not None and price_from_catalog is not None
        and abs(float(current_price) - float(price_from_catalog)) < 0.01
    )
    default_choice = "price" if price_is_current else "manual"

    def _price_label(choice):
        if choice == "manual":
            return "✏️ Вручную"
        if price_from_catalog is None:
            return "Из прайса — цена не задана"
        return f"Из прайса — {price_from_catalog:g} ₽/м²"

    choice = st.selectbox("Цена закалки" + label_suffix, choices,
                          format_func=_price_label,
                          index=choices.index(default_choice), key=price_key)
    if choice == "manual":
        return st.number_input(
            "Цена вручную, ₽/м²", min_value=0.0,
            value=float(current_price) if current_price is not None else 0.0,
            step=10.0, key=manual_key)
    st.session_state.pop(manual_key, None)
    return price_from_catalog


def _pp_hw_label(x, static_labels, custom_items_by_id):
    """format_func для селекторов ручки/замка/доводчика ПП. calc.HANDLES/LOCKS/
    CLOSERS — плоские {ключ: цена} словари без названия (в отличие от входных,
    где HANDLE_OPTIONS хранит (имя, цена) — у ПП имя лежит отдельно, в
    захардкоженном static_labels для встроенных опций). Для 'custom_<id>' имя
    берём из каталога нестандартной фурнитуры (custom_hardware в БД)."""
    if x.startswith('custom_'):
        item = custom_items_by_id.get(int(x.removeprefix('custom_')))
        if item:
            symbol = {'RUB': '₽', 'EUR': '€', 'USD': '$'}.get(item['currency'], '₽')
            return f"{item['name']} (+{item['price']:.0f}{symbol})"
        return x
    return static_labels.get(x, x)


# Толщины МДФ «стандарт», ОБЩИЕ для входных и межкомнатки (решение пользователя
# 2026-08-03 — единственный материал, реально совпадающий между калькуляторами,
# см. память проекта). Ключ в shared_material_overrides — 'mdf_<толщина>',
# значение — ₽/м² (конвенция межкомнатки, она стала канонической).
SHARED_MDF_THICKNESSES = (6, 8, 10, 12, 16, 22)


def apply_shared_material_overrides():
    """Применяет общие материальные оверрайды (пока только МДФ-стандарт) к
    ОБОИМ калькуляторам — вызывается перед рендером/расчётом metal и interior,
    идемпотентна (как и apply_price_overrides() каждого модуля по отдельности).
    Межкомнатка получает цену напрямую (₽/м², её родная конвенция); входные —
    пересчитанную в ₽/лист (mcalc.MDF_SHEET_AREA_M2), т.к. их MDF_STANDARD
    исторически хранится за лист. Дефолты (если оверрайда ещё нет) — текущие
    MDF_6..22 межкомнатки (это и есть «канонические» значения по решению
    пользователя, см. план 2026-08-03)."""
    shared = db.get_shared_material_overrides()
    # PRICE_DEFAULTS — снимок НА МОМЕНТ ИМПОРТА модуля (см. interior_material_cost.py),
    # т.е. настоящий "код-дефолт", не текущее (потенциально уже применённое) значение.
    defaults = {t: icalc.imcost.PRICE_DEFAULTS.get(f'MDF_{t}', getattr(icalc.imcost, f'MDF_{t}'))
                for t in SHARED_MDF_THICKNESSES}
    merged = {t: shared.get(f'mdf_{t}', defaults[t]) for t in SHARED_MDF_THICKNESSES}
    icalc.imcost.apply_price_overrides({f'MDF_{t}': v for t, v in merged.items()})
    mcalc.apply_price_overrides({f'MDF_STANDARD.{t}': round(v * mcalc.MDF_SHEET_AREA_M2)
                                  for t, v in merged.items()})


# --- Единая админ-таблица цен (Материалы/Трудозатраты/Комплектующие) — 2026-08-03 ---
# Классификация групп реестра входных: материал vs труд vs "прочее" (остаётся в
# «Комплектующие: входные», единственной вкладке, которая всё ещё специфична
# только для входных — у межкомнатки такого остатка нет, там либо материал,
# либо «Трудозатраты (...)»). Ключи — ТОЧНЫЕ строки group из
# metal_door_calculator.get_price_registry() (см. код там же).
METAL_MATERIAL_GROUPS = {
    'Металл', 'МДФ (средней плотности, общее с межкомнаткой)',
    'МДФ повышенной плотности (только входные)', 'Плёнка ПВХ', 'Наполнение',
    'Клей', 'Уплотнитель', 'Крепёж', 'Ковка (труба, термолюкс)',
}

# Ключи МДФ-стандарта в "родных" реестрах — исключаются из обычного постатейного
# списка (входные/межкомнатка), т.к. рендерятся ОДИН РАЗ отдельным общим блоком.
_SHARED_MDF_METAL_KEYS = {f'MDF_STANDARD.{t}' for t in SHARED_MDF_THICKNESSES}
_SHARED_MDF_INTERIOR_KEYS = {f'MDF_{t}' for t in SHARED_MDF_THICKNESSES}

# Источники цен — по одному описанию на калькулятор, чтобы единый рендерер
# _render_price_items() мог работать с элементами из ОБОИХ реестров сразу,
# не дублируя код (тот же паттерн label/дефолт/number_input/save-reset, что
# был раньше в отдельных вкладках 5/7).
_PRICE_SOURCES = {
    'входные': dict(
        get_current=lambda item: mcalc._get_registry_current_value(item),
        get_default=lambda key, current: mcalc.PRICE_DEFAULTS.get(key, current),
        get_overrides=db.get_metal_price_overrides,
        save=db.set_metal_price_override,
        reset=db.reset_metal_price_override,
        # Переименование встроенных позиций (не цена — название) — решение
        # пользователя 2026-08-04: «в т.ч. у стандартной [фурнитуры] возможность
        # менять название». Только там, где название — часть данных, реально
        # видна калькулятору/Excel (см. mcalc.RENAMABLE_KINDS) — не у голых цен.
        is_renamable=lambda item: item['kind'] in mcalc.RENAMABLE_KINDS,
        get_label=lambda item: mcalc._get_registry_current_label(item),
        get_label_default=lambda key, current: mcalc.LABEL_DEFAULTS.get(key, current),
        get_label_overrides=lambda: db.get_label_overrides('входные'),
        save_label=lambda key, label, uid: db.set_label_override('входные', key, label, uid),
        reset_label=lambda key: db.reset_label_override('входные', key),
    ),
    'межкомнатка': dict(
        get_current=lambda item: icalc.imcost._get_registry_current_value(item),
        get_default=lambda key, current: icalc.imcost.PRICE_DEFAULTS.get(key, current),
        get_overrides=db.get_interior_price_overrides,
        save=db.set_interior_price_override,
        reset=db.reset_interior_price_override,
        # Переименование НЕ поддержано — это справочный BOM-регистр
        # (себестоимость, не влияет на то, что видит клиент), не настоящий
        # каталог с выпадающими списками.
    ),
    # Отдельный источник от 'межкомнатка' выше — та BOM/справочная себестоимость
    # (не влияет на цену клиенту), а это — реальные продажные цены каталога
    # (модели/варианты/погонаж/фурнитура из interior_door_calculator.py).
    # Разные имена источника нарочно, чтобы не путать в истории изменений.
    'межкомнатка-каталог': dict(
        get_current=lambda item: icalc._get_registry_current_value(item),
        get_default=lambda key, current: icalc.PRICE_DEFAULTS.get(key, current),
        get_overrides=db.get_interior_catalog_overrides,
        save=db.set_interior_catalog_override,
        reset=db.reset_interior_catalog_override,
        is_renamable=lambda item: item['kind'] in icalc.RENAMABLE_KINDS,
        get_label=lambda item: icalc._get_registry_current_label(item),
        get_label_default=lambda key, current: icalc.LABEL_DEFAULTS.get(key, current),
        get_label_overrides=lambda: db.get_label_overrides('межкомнатка-каталог'),
        save_label=lambda key, label, uid: db.set_label_override('межкомнатка-каталог', key, label, uid),
        reset_label=lambda key: db.reset_label_override('межкомнатка-каталог', key),
    ),
}


def _render_price_items(rows, key_prefix, search_key, tag_source, group_extra_render=None):
    """rows — [(source, item), ...] откуда source — ключ _PRICE_SOURCES ('входные'/
    'межкомнатка'). Группирует по item['group'] (общие для обоих калькуляторов
    названия групп — напр. «Плёнка ПВХ» — сливаются в один экспандер, каждая
    строка всё равно помечена своим источником и считается/сохраняется через
    свой калькулятор). tag_source=True добавляет "· источник" к подписи (нужно
    во вкладках, где смешаны оба калькулятора; для чисто-однокалькуляторных
    вкладок можно выключить, там и так очевидно). group_extra_render — опционально
    {group: callable} — рисуется ВНУТРИ того же expander'а, сразу после
    регистровых строк этой группы (напр. нестандартная фурнитура той же
    категории — единый список вместо отдельного раздела, см. Справочник)."""
    overrides_cache = {src: _PRICE_SOURCES[src]['get_overrides']() for src in set(s for s, _ in rows)}
    label_overrides_cache = {src: _PRICE_SOURCES[src]['get_label_overrides']()
                              for src in set(s for s, _ in rows) if _PRICE_SOURCES[src].get('get_label_overrides')}
    groups = {}
    for src, item in rows:
        groups.setdefault(item['group'], []).append((src, item))

    search = st.text_input("🔎 Поиск по названию", key=search_key)
    all_groups = set(groups.keys()) | set((group_extra_render or {}).keys())
    for group in sorted(all_groups):
        group_rows = [(s, it) for s, it in groups.get(group, [])
                      if not search or search.lower() in it['label'].lower()]
        has_extra = group_extra_render and group in group_extra_render
        if not group_rows and not has_extra:
            continue
        with st.expander(f"{group} ({len(group_rows)})"):
            for src, item in group_rows:
                cfg = _PRICE_SOURCES[src]
                key = item['key']
                current = cfg['get_current'](item)
                default = cfg['get_default'](key, current)
                overrides = overrides_cache[src]
                is_overridden = key in overrides

                is_renamable = bool(cfg.get('is_renamable') and cfg['is_renamable'](item))
                current_label = cfg['get_label'](item) if is_renamable else item['label']
                label_overrides = label_overrides_cache.get(src, {})
                label_is_overridden = is_renamable and key in label_overrides
                label_default = cfg['get_label_default'](key, current_label) if is_renamable else None
                rename_flag_key = f"_renaming_{key_prefix}_{src}_{key}"

                c1, c2, c3 = st.columns([3, 1.3, 1])
                with c1:
                    label = current_label
                    if tag_source:
                        label += f" · _{src}_"
                    if label_is_overridden:
                        label += " ✏️"
                    if is_overridden:
                        label += " 🔶"
                    elif current == 0:
                        label += " ❗не задано"
                    st.markdown(f"**{label}**")
                    st.caption(f"по умолчанию: {default} {item['unit']}")
                with c2:
                    new_val = _price_input(item['unit'], current, key=f"{key_prefix}_{src}_{key}")
                with c3:
                    if st.button("💾", key=f"{key_prefix}_{src}_save_{key}", help="Сохранить"):
                        cfg['save'](key, new_val, current, st.session_state.user['id'])
                        st.success(f"✅ {item['label']} = {new_val} {item['unit']}")
                        st.rerun()
                    if is_overridden and st.button("↺", key=f"{key_prefix}_{src}_reset_{key}",
                                                    help="Сбросить к умолчанию"):
                        cfg['reset'](key)
                        st.success(f"✅ {item['label']} сброшено к {default} {item['unit']}")
                        st.rerun()
                    if is_renamable and st.button("✏️", key=f"{key_prefix}_{src}_renamebtn_{key}",
                                                   help="Переименовать"):
                        st.session_state[rename_flag_key] = not st.session_state.get(rename_flag_key, False)

                if is_renamable and st.session_state.get(rename_flag_key):
                    rc1, rc2, rc3 = st.columns([3, 1, 1])
                    with rc1:
                        new_label = st.text_input("Новое название", value=current_label,
                                                   key=f"{key_prefix}_{src}_newlabel_{key}",
                                                   label_visibility="collapsed")
                    with rc2:
                        if st.button("💾 Название", key=f"{key_prefix}_{src}_savelabel_{key}"):
                            if new_label.strip():
                                cfg['save_label'](key, new_label.strip(), st.session_state.user['id'])
                                st.session_state.pop(rename_flag_key, None)
                                st.success(f"✅ Переименовано: {new_label.strip()}")
                                st.rerun()
                            else:
                                st.warning("⚠️ Название не может быть пустым")
                    with rc3:
                        if label_is_overridden and st.button("↺ Название",
                                                               key=f"{key_prefix}_{src}_resetlabel_{key}"):
                            cfg['reset_label'](key)
                            st.session_state.pop(rename_flag_key, None)
                            st.success(f"✅ Название сброшено к «{label_default}»")
                            st.rerun()
                st.divider()
            if has_extra:
                group_extra_render[group]()


def _price_input(unit, current, key):
    """number_input для цены — если текущее значение 0 (цена не задана — все
    такие позиции в коде явно помечены комментарием "цена уточняется"/"не
    прописана", это не легитимный нулевой тариф), поле показывается ПУСТЫМ
    (value=None + placeholder) вместо "0.0" — можно сразу печатать цифры, не
    стирая ноль предварительно. Решение пользователя 2026-08-03. Пустое
    нетронутое поле трактуется как 0.0 (ничего не изменилось)."""
    if current == 0:
        val = st.number_input(unit, min_value=0.0, value=None, step=1.0,
                               placeholder="не задано", key=key, label_visibility="collapsed")
        return val if val is not None else 0.0
    return st.number_input(unit, min_value=0.0, value=float(current), step=1.0,
                            key=key, label_visibility="collapsed")


# --- Импорт цен из 1С-выгрузки — 2026-08-04 ---
# Формат файла подтверждён пользователем: лист(ы) с 3 колонками "Наименование" /
# "Стоимость базовой единицы измерения" / "Единица измерения по классификатору"
# (тот же формат, что уже встречался в Себесы/себестоимость погонаж 22.12.25 по
# Гомелю.xlsx, листы 3-4) — строки-разделы (напр. "Столярный материал") без
# цены пропускаются автоматически (цена не число → не строка с ценой).
def _normalize_price_name(s):
    """Нормализация для сопоставления имён — нижний регистр, без скобочных
    уточнений (они у нас — техническая пометка вроде "(общее с входными)",
    в 1С их не будет), схлопнутые пробелы."""
    import re
    s = re.sub(r'\s*\([^)]*\)', '', s.lower())
    return re.sub(r'\s+', ' ', s).strip()



# Разные выгрузки 1С кладут название/цену/единицу/валюту/курс не в одни и те
# же колонки — подтверждено на реальных файлах из Себесы/: у "себестоимость
# погонаж...xlsx" (Лист3/4) заголовок "Наименование"/"Стоимость базовой
# единицы измерения"/"Единица измерения по классификатору" (колонки 0/1/2), а
# у "Цены для конструктора(*).xls" — "Ссылка"/"Стоимость за единицу
# измерения"/"Единица измерения"/"Валюта"/"Курс" (колонки 0/3/4/5/6, между
# названием и ценой — пустые колонки). Поэтому колонки определяются ПО
# ЗАГОЛОВКУ листа, а не по фиксированному индексу — так же это защищает от
# ложных совпадений на листах, которые вообще не прайс (напр. Лист1/Лист2 того
# же файла — таблицы раскроя/подбора цвета без такого заголовка, там ничего не
# найдётся и весь лист корректно пропустится). currency-конвертация — по
# курсу ИЗ САМОГО файла (не по текущему курсу приложения), т.к. это снимок на
# дату выгрузки.
_IMPORT_NAME_HEADER_RE = re.compile(r'наименование|ссылка', re.IGNORECASE)
_IMPORT_PRICE_HEADER_RE = re.compile(r'стоимост|цена', re.IGNORECASE)
_IMPORT_UNIT_HEADER_RE = re.compile(r'единиц', re.IGNORECASE)
_IMPORT_CURRENCY_HEADER_RE = re.compile(r'валют', re.IGNORECASE)
_IMPORT_RATE_HEADER_RE = re.compile(r'курс', re.IGNORECASE)
_IMPORT_CURRENCY_CODES = {'RUB': 'RUB', 'EUR': 'EUR', 'USD': 'USD', '₽': 'RUB', '€': 'EUR', '$': 'USD'}


def _detect_price_header(row):
    """Ищет в строке колонки название/цена/единица/валюта/курс по подписям
    заголовка. Возвращает (name_idx, price_idx, unit_idx, currency_idx,
    rate_idx) или None, если строка не похожа на заголовок таблицы цен (нет
    одновременно и колонки-названия, и колонки-цены)."""
    name_idx = price_idx = unit_idx = currency_idx = rate_idx = None
    for i, v in enumerate(row):
        if not isinstance(v, str) or not v.strip():
            continue
        if name_idx is None and _IMPORT_NAME_HEADER_RE.search(v):
            name_idx = i
        elif price_idx is None and _IMPORT_PRICE_HEADER_RE.search(v):
            price_idx = i
        elif unit_idx is None and _IMPORT_UNIT_HEADER_RE.search(v):
            unit_idx = i
        elif currency_idx is None and _IMPORT_CURRENCY_HEADER_RE.search(v):
            currency_idx = i
        elif rate_idx is None and _IMPORT_RATE_HEADER_RE.search(v):
            rate_idx = i
    if name_idx is not None and price_idx is not None:
        return name_idx, price_idx, unit_idx, currency_idx, rate_idx
    return None


def parse_price_import_file(file_bytes):
    """Читает Excel любой структуры (сколько угодно листов), оба формата —
    современный .xlsx (openpyxl) и старый бинарный .xls (xlrd) — 1С по
    умолчанию иногда экспортирует именно в .xls ("Excel 97-2003"), отсюда
    MIME application/vnd.ms-excel, который openpyxl прочитать не может.
    На каждом листе ищем первую строку-заголовок (см. _detect_price_header) —
    дальше её колонки применяются ко всем строкам листа. Возвращает
    [(имя, цена_в_рублях, единица), ...]."""
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
        sheets_rows = [ws.iter_rows(values_only=True) for ws in wb.worksheets]
    except Exception:
        import xlrd
        wb = xlrd.open_workbook(file_contents=file_bytes)
        sheets_rows = [(sheet.row_values(r) for r in range(sheet.nrows)) for sheet in wb.sheets()]

    def is_num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    rows = []
    for sheet_rows in sheets_rows:
        header = None
        for row in sheet_rows:
            if header is None:
                header = _detect_price_header(row)
                continue  # строка-заголовок сама по себе не ценовая строка
            name_idx, price_idx, unit_idx, currency_idx, rate_idx = header
            if len(row) <= max(name_idx, price_idx):
                continue
            name = row[name_idx]
            if not isinstance(name, str) or not name.strip():
                continue
            price_raw = row[price_idx]
            if not is_num(price_raw):
                continue
            price = float(price_raw)

            unit = row[unit_idx] if unit_idx is not None and unit_idx < len(row) else None
            unit = unit.strip() if isinstance(unit, str) and unit.strip() else None
            currency = None
            if currency_idx is not None and currency_idx < len(row) and isinstance(row[currency_idx], str):
                currency = _IMPORT_CURRENCY_CODES.get(row[currency_idx].strip().upper())
            rate = None
            if rate_idx is not None and rate_idx < len(row) and is_num(row[rate_idx]):
                rate = float(row[rate_idx])
            if currency and currency != 'RUB' and rate:
                unit = f"{unit or ''} ({price_raw} {currency}×{rate:.0f})".strip()
                price = price * rate

            rows.append((name.strip(), price, unit))
    return rows


def _build_price_match_index():
    """{normalized_name: [(система, ключ, подпись, текущее_значение), ...]} по
    ВСЕМ системам сразу (общий МДФ + ПП + входные + межкомнатка + межкомнатка-
    каталог) — общий МДФ
    имеет приоритет (единый источник правды для стандартных толщин, см.
    apply_shared_material_overrides()), поэтому у MDF_STANDARD/MDF_6..22
    родные ключи каждого калькулятора СКРЫТЫ из индекса (как и в самих
    вкладках «Материалы») — иначе одно и то же имя 1С совпало бы трижды."""
    index = {}

    def add(system, key, label, current):
        index.setdefault(_normalize_price_name(label), []).append((system, key, label, current))

    for t in SHARED_MDF_THICKNESSES:
        add('Общее (материалы)', f'mdf_{t}', f'МДФ {t}мм', getattr(icalc.imcost, f'MDF_{t}'))
    for p in db.get_all_base_prices():
        add('ПП', p['key_name'], p['display_name'], p['value'])
    for item in mcalc.get_price_registry():
        if item['key'] in _SHARED_MDF_METAL_KEYS:
            continue
        add('входные', item['key'], item['label'], mcalc._get_registry_current_value(item))
    for item in icalc.imcost.get_price_registry():
        if item['key'] in _SHARED_MDF_INTERIOR_KEYS:
            continue
        add('межкомнатка', item['key'], item['label'], icalc.imcost._get_registry_current_value(item))
    for item in icalc.get_price_registry():
        add('межкомнатка-каталог', item['key'], item['label'], icalc._get_registry_current_value(item))
    return index


def _match_price_name(index, name):
    """Точное совпадение по нормализованному имени, иначе — подстрока в обе
    стороны (нужно для плёнок, где в 1С часто просто "Bolton Oak", а у нас
    подпись длиннее — "Bolton Oak (рулон 1400мм)"). Возвращает [] если нет
    совпадений вообще — тогда позиция в предпросмотре помечается "не найдено"."""
    norm = _normalize_price_name(name)
    if norm in index:
        return index[norm]
    matches = []
    for key_norm, entries in index.items():
        if norm in key_norm or key_norm in norm:
            matches.extend(entries)
    return matches


# Отдельно от строки эта строка не подсказка "нет совпадения" — специальное
# значение "не выбрано" в селекторе ручного выбора цели импорта (см. tab5).
PRICE_IMPORT_NO_TARGET = "— не выбрано —"


def _flat_price_targets(index):
    """Плоский список ВСЕХ позиций справочника (по всем системам), для
    ручного выбора цели импорта — {"название — система": (система, ключ,
    текущее_значение)}. Позволяет выбрать любую позицию вручную, а не только
    ту, что подобралась автоматически по совпадению имени (пользователь может
    захотеть направить строку 1С в другую позицию или туда, где авто-поиск
    ничего не нашёл)."""
    targets = {}
    for entries in index.values():
        for system, key, label, current in entries:
            targets[f"{label} — {system}"] = (system, key, current)
    return targets


def _apply_matched_price(system, key, new_val, current, user_id):
    """Записывает новое значение через УЖЕ существующий механизм оверрайдов
    нужной системы — тот же путь, что и обычное ручное сохранение цены."""
    if system == 'Общее (материалы)':
        db.set_shared_material_override(key, new_val, current, user_id)
    elif system == 'входные':
        db.set_metal_price_override(key, new_val, current, user_id)
    elif system == 'межкомнатка':
        db.set_interior_price_override(key, new_val, current, user_id)
    elif system == 'межкомнатка-каталог':
        db.set_interior_catalog_override(key, new_val, current, user_id)
    elif system == 'ПП':
        db.update_base_price(key, new_val, user_id)


def _render_shared_mdf_editor():
    """Отдельный блок «МДФ (общее для входных и межкомнатки)» — пишет в
    shared_material_overrides, воздействует на ОБА калькулятора сразу
    (см. apply_shared_material_overrides()). Решение пользователя 2026-08-03."""
    st.markdown("##### 🧱 МДФ (средней плотности) — общее для входных и межкомнатки")
    st.caption("Одно значение действует сразу в обоих калькуляторах — не нужно менять дважды.")
    shared_overrides = db.get_shared_material_overrides()
    for t in SHARED_MDF_THICKNESSES:
        key = f'mdf_{t}'
        current = getattr(icalc.imcost, f'MDF_{t}')
        default = icalc.imcost.PRICE_DEFAULTS.get(f'MDF_{t}', current)
        is_overridden = key in shared_overrides
        c1, c2, c3 = st.columns([3, 1.3, 1])
        with c1:
            label = f"МДФ {t}мм" + (" 🔶" if is_overridden else "")
            st.markdown(f"**{label}**")
            st.caption(f"по умолчанию: {default} ₽/м²")
        with c2:
            new_val = _price_input("₽/м²", current, key=f"shared_mdf_{t}")
        with c3:
            if st.button("💾", key=f"shared_mdf_save_{t}", help="Сохранить"):
                db.set_shared_material_override(key, new_val, current, st.session_state.user['id'])
                st.success(f"✅ МДФ {t}мм = {new_val} ₽/м² (входные + межкомнатка)")
                st.rerun()
            if is_overridden and st.button("↺", key=f"shared_mdf_reset_{t}", help="Сбросить к умолчанию"):
                db.reset_shared_material_override(key)
                st.success(f"✅ МДФ {t}мм сброшено к {default} ₽/м²")
                st.rerun()
        st.divider()


def _render_custom_hardware_catalog(categories, get_items, add_fn, delete_fn, key_prefix,
                                     currencies=('RUB', 'EUR', 'USD'), update_fn=None, has_description=False):
    """Единая CRUD-панель для вручную добавляемых позиций справочника (нестандартная
    фурнитура) — общая для ПП и входных, чтобы не дублировать форму в двух местах
    (раньше — отдельные вкладки «Нестандартная фурнитура»/«...: входные»).
    categories — {ключ_категории: подпись}. get_items() -> список dict (id/name/
    category/price/currency[/description]). add_fn(name, category, price, user_id,
    currency). delete_fn(id). update_fn(id, name, category, price, currency
    [, description]) — если задан, добавляет редактирование существующей позиции
    (название/категория/цена/валюта[/описание]), не только добавление/удаление —
    решение пользователя 2026-08-04 («нужно менять категорию/название/описание,
    не только добавлять»). has_description — показывать ли поле «Описание»
    (есть только у ПП — custom_hardware, у входных custom_metal_hardware такой
    колонки нет). Добавление — сразу внутри нужной категории (без отдельного
    выбора категории в форме) — «добавлять напрямую в справочник»."""
    st.markdown("##### ➕ Нестандартные позиции")
    st.caption("Добавляются прямо здесь, в своей категории — сразу появляются доп. "
               "вариантом в выпадающем списке калькулятора у всех менеджеров.")
    items = get_items()
    by_cat = {}
    for it in items:
        by_cat.setdefault(it['category'], []).append(it)
    cat_keys_all = list(categories.keys())
    for cat_key, cat_label in categories.items():
        cat_items = by_cat.get(cat_key, [])
        with st.expander(f"{cat_label} ({len(cat_items)})"):
            if cat_items:
                rows = [{'ID': it['id'], 'Название': it['name'],
                         'Цена': it['price'], 'Валюта': it.get('currency', 'RUB')}
                        for it in cat_items]
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

                if update_fn:
                    edit_id = st.selectbox("✏️ Изменить позицию (ID)", [None] + [it['id'] for it in cat_items],
                                            key=f"{key_prefix}_edit_{cat_key}")
                    if edit_id:
                        item = next(it for it in cat_items if it['id'] == edit_id)
                        ec1, ec2, ec3, ec4 = st.columns([2, 1, 1, 1.4])
                        with ec1:
                            e_name = st.text_input("Название", value=item['name'],
                                                    key=f"{key_prefix}_ename_{edit_id}")
                        with ec2:
                            e_price = st.number_input("Цена", min_value=0.0, step=10.0,
                                                       value=float(item['price']),
                                                       key=f"{key_prefix}_eprice_{edit_id}")
                        with ec3:
                            e_currency = st.selectbox("Валюта", currencies,
                                                       index=_idx(currencies, item.get('currency', 'RUB')),
                                                       key=f"{key_prefix}_ecur_{edit_id}")
                        with ec4:
                            e_cat = st.selectbox("Категория", cat_keys_all, format_func=lambda k: categories[k],
                                                  index=_idx(cat_keys_all, item['category']),
                                                  key=f"{key_prefix}_ecat_{edit_id}")
                        e_desc = None
                        if has_description:
                            e_desc = st.text_input("Описание", value=item.get('description') or '',
                                                    key=f"{key_prefix}_edesc_{edit_id}")
                        if st.button("💾 Сохранить изменения", key=f"{key_prefix}_esave_{edit_id}"):
                            if e_name.strip() and e_price > 0:
                                if has_description:
                                    update_fn(edit_id, e_name.strip(), e_cat, e_price, e_currency, e_desc.strip())
                                else:
                                    update_fn(edit_id, e_name.strip(), e_cat, e_price, e_currency)
                                st.success("✅ Изменения сохранены")
                                st.rerun()
                            else:
                                st.warning("⚠️ Укажите название и цену")

                del_id = st.selectbox("🗑 Удалить позицию (ID)", [None] + [it['id'] for it in cat_items],
                                       key=f"{key_prefix}_del_{cat_key}")
                if del_id and st.button("🗑 Удалить", key=f"{key_prefix}_delbtn_{cat_key}"):
                    delete_fn(del_id)
                    st.success("✅ Удалено")
                    st.rerun()
            else:
                st.caption("Пока нет позиций.")
            st.markdown("**➕ Добавить новую:**")
            c1, c2, c3 = st.columns([2, 1, 1])
            with c1:
                new_name = st.text_input("Название", key=f"{key_prefix}_name_{cat_key}",
                                          placeholder="Например: Ручка Hoppe")
            with c2:
                new_price = st.number_input("Цена", min_value=0.0, step=10.0,
                                             key=f"{key_prefix}_price_{cat_key}")
            with c3:
                new_currency = st.selectbox("Валюта", currencies, key=f"{key_prefix}_cur_{cat_key}")
            if st.button("➕ Добавить", key=f"{key_prefix}_add_{cat_key}"):
                if new_name.strip() and new_price > 0:
                    add_fn(new_name.strip(), cat_key, new_price, st.session_state.user['id'], new_currency)
                    st.success(f"✅ Добавлено: {new_name.strip()}")
                    st.rerun()
                else:
                    st.warning("⚠️ Укажите название и цену")


def _render_custom_hw_in_group(categories, get_items, add_fn, delete_fn, key_prefix,
                                currencies=('RUB', 'EUR', 'USD'), update_fn=None, all_categories=None):
    """Нестандартная фурнитура ВНУТРИ уже открытого st.expander регистровой
    группы — единый список вместо отдельного раздела (решение пользователя
    2026-08-04: «нестандартная фурнитура» — искусственное деление, custom-
    позиции становятся обычными опциями того же выпадающего списка, что и
    встроенные, значит и в справочнике должны быть в том же списке).
    categories — {ключ_категории: подпись}; больше одного элемента — когда
    несколько категорий уже слиты в одну регистровую группу (см.
    METAL_CUSTOM_HW_GROUP_MAP) — тогда показываем колонку «Категория» и
    добавляем селектор категории в форму добавления. update_fn(id, name,
    category, price, currency) — если задан, добавляет редактирование
    существующей позиции (решение пользователя 2026-08-04 — нужно менять не
    только добавлять, но и название/категорию/цену уже добавленной позиции).
    all_categories — полный словарь категорий для селектора категории ПРИ
    РЕДАКТИРОВАНИИ (можно перенести позицию в категорию из ДРУГОЙ регистровой
    группы, не только внутри текущей merged-группы) — по умолчанию = categories."""
    multi = len(categories) > 1
    items = [it for it in get_items() if it['category'] in categories]
    st.caption("➕ Нестандартные (добавлены вручную):")
    if items:
        rows = [{'ID': it['id'], 'Название': it['name'],
                 **({'Категория': categories[it['category']]} if multi else {}),
                 'Цена': it['price'], 'Валюта': it.get('currency', 'RUB')} for it in items]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        if update_fn:
            edit_cats = all_categories or categories
            edit_id = st.selectbox("✏️ Изменить позицию (ID)", [None] + [it['id'] for it in items],
                                    key=f"{key_prefix}_edit")
            if edit_id:
                item = next(it for it in items if it['id'] == edit_id)
                ec1, ec2, ec3, ec4 = st.columns([2, 1, 1, 1.4])
                with ec1:
                    e_name = st.text_input("Название", value=item['name'], key=f"{key_prefix}_ename_{edit_id}")
                with ec2:
                    e_price = st.number_input("Цена", min_value=0.0, step=10.0, value=float(item['price']),
                                               key=f"{key_prefix}_eprice_{edit_id}")
                with ec3:
                    e_currency = st.selectbox("Валюта", currencies,
                                               index=_idx(currencies, item.get('currency', 'RUB')),
                                               key=f"{key_prefix}_ecur_{edit_id}")
                with ec4:
                    ecat_keys = list(edit_cats.keys())
                    e_cat = st.selectbox("Категория", ecat_keys, format_func=lambda k: edit_cats[k],
                                          index=_idx(ecat_keys, item['category']), key=f"{key_prefix}_ecat_{edit_id}")
                if st.button("💾 Сохранить изменения", key=f"{key_prefix}_esave_{edit_id}"):
                    if e_name.strip() and e_price > 0:
                        update_fn(edit_id, e_name.strip(), e_cat, e_price, e_currency)
                        st.success("✅ Изменения сохранены")
                        st.rerun()
                    else:
                        st.warning("⚠️ Укажите название и цену")

        del_id = st.selectbox("🗑 Удалить нестандартную позицию (ID)", [None] + [it['id'] for it in items],
                               key=f"{key_prefix}_del")
        if del_id and st.button("🗑 Удалить", key=f"{key_prefix}_delbtn"):
            delete_fn(del_id)
            st.success("✅ Удалено")
            st.rerun()
    else:
        st.caption("Пока нет нестандартных позиций.")

    st.markdown("**➕ Добавить новую:**")
    cols = st.columns([2, 1, 1, 1.4] if multi else [2, 1, 1])
    with cols[0]:
        new_name = st.text_input("Название", key=f"{key_prefix}_name", placeholder="Например: Ручка Hoppe")
    with cols[1]:
        new_price = st.number_input("Цена", min_value=0.0, step=10.0, key=f"{key_prefix}_price")
    with cols[2]:
        new_currency = st.selectbox("Валюта", currencies, key=f"{key_prefix}_cur")
    if multi:
        with cols[3]:
            new_cat = st.selectbox("Категория", list(categories.keys()),
                                    format_func=lambda k: categories[k], key=f"{key_prefix}_cat")
    else:
        new_cat = next(iter(categories))
    if st.button("➕ Добавить", key=f"{key_prefix}_add"):
        if new_name.strip() and new_price > 0:
            add_fn(new_name.strip(), new_cat, new_price, st.session_state.user['id'], new_currency)
            st.success(f"✅ Добавлено: {new_name.strip()}")
            st.rerun()
        else:
            st.warning("⚠️ Укажите название и цену")


def _resolve_trim_selections(series_key, trim_qty):
    """{item_name: (qty, catalog_price)} для позиций погонажа с qty>0 — по
    ключам params['trim_qty'] ('title|index', см. основную форму межкомнатки)
    и таблицам interior_door_calculator.DOOR_SERIES[series_key]['trim']. Нужно,
    чтобы «поженить» реальные количества, введённые в калькуляторе, с
    себестоимостью погонажа (icalc.imcost.POGONAZH_ITEM_COST), не заводя
    отдельный повторный выбор — решение пользователя 2026-08-03."""
    s = icalc.get_series(series_key) or {}
    by_title = {tbl['title']: tbl['items'] for tbl in (s.get('trim') or [])}
    result = {}
    for key, qty in (trim_qty or {}).items():
        if not qty or qty <= 0:
            continue
        title, sep, idx_str = key.rpartition('|')
        if not sep:
            continue
        items = by_title.get(title)
        if not items or not idx_str.isdigit():
            continue
        idx = int(idx_str)
        if idx >= len(items):
            continue
        name, price = items[idx]
        result[name] = (qty, price)
    return result


def _armor_side_choices():
    """Опции для селектора брони/накладки НА ОДНУ сторону двери (наружн./внутр.,
    независимо друг от друга) — 'none' + все варианты брони (ARMOR_ONLY_OPTIONS)
    + все варианты накладки (DECOR_PLATE_OPTIONS), см. metal_door_calculator.py:
    _armor_side_article. Подтверждено пользователем 2026-07-27."""
    return (['none'] + [f'armor:{k}' for k in mcalc.ARMOR_ONLY_OPTIONS]
            + [f'decor:{k}' for k in mcalc.DECOR_PLATE_OPTIONS])


def _armor_side_label(choice):
    if choice == 'none':
        return '— Не ставить —'
    kind, _, key = choice.partition(':')
    table = mcalc.ARMOR_ONLY_OPTIONS if kind == 'armor' else mcalc.DECOR_PLATE_OPTIONS
    name, price = table[key]
    prefix = '🛡 Броня: ' if kind == 'armor' else '▫ Накладка: '
    return f"{prefix}{name} — {price}₽"


def _tile_photo(path, target_ratio):
    """Вписывает фото модели в canvas с заданным соотношением ширина/высота, добавляя
    белые поля (без обрезки) — фото моделей извлечены из разных мест прайса и кадрированы
    неодинаково, из-за чего плитки в сетке моделей получались бы разной высоты."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    target_h = round(w / target_ratio)
    if target_h >= h:
        canvas_w, canvas_h = w, target_h
    else:
        canvas_w, canvas_h = round(h * target_ratio), h
    canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
    canvas.paste(im, ((canvas_w - w) // 2, (canvas_h - h) // 2))
    return canvas


def _series_photo_ratio(series_key, model_ids, default=0.41):
    """Медианное соотношение ширина/высота фото серии — целевой canvas для _tile_photo,
    чтобы паддинг был минимальным для большинства фото серии, а не только части."""
    from PIL import Image
    ratios = []
    for mid in model_ids:
        photo = icalc.get_model_photo(series_key, mid)
        if photo:
            with Image.open(photo) as im:
                ratios.append(im.size[0] / im.size[1])
    if not ratios:
        return default
    ratios.sort()
    return ratios[len(ratios) // 2]


def _kp_field(widget_fn, label, key, default, **kwargs):
    """Виджет заголовка КП (клиент/номер/сроки и т.п.), переживающий переход на
    другую страницу и обратно (напр. "✏️ Редактировать позицию" -> калькулятор
    -> назад в КП). Streamlit удаляет session_state виджета, если тот не был
    отрисован хотя бы на одном ре-рендере (переход на другую "страницу" здесь —
    это просто не-вызов kp_page() в этом прогоне скрипта) — без этой обёртки
    все поля "Данные клиента" обнулялись бы при каждом таком переходе. Реальное
    хранилище — kp_header (обычный, не привязанный к виджету словарь в
    session_state, который переходы не трогают); ключ виджета досоздаём из него
    перед созданием самого виджета."""
    header = st.session_state.setdefault('kp_header', {})
    if key not in st.session_state:
        st.session_state[key] = header.get(key, default)
    value = widget_fn(label, key=key, **kwargs)
    header[key] = value
    return value


def _ranged_num_input(label, key, min_value, max_value, current, step=10, help=None,
                       error_bucket_key='metal_range_errors'):
    """number_input, где границы проверяются НАШИМ кодом, а не передаются в
    сам st.number_input. Если отдать min_value/max_value виджету напрямую,
    Streamlit при печати числа вручную сам молча откатывает его к последнему
    валидному значению ДО того, как наш код успевает это увидеть — из Python
    невозможно понять, что был невалидный ввод, а значит нельзя ни показать
    предупреждение, ни заблокировать расчёт. Поэтому здесь виджету границы не
    передаются (он честно возвращает то, что реально ввёл пользователь), а
    диапазон проверяем сами — и по факту нарушения копим в
    session_state[error_bucket_key] за этот прогон, чтобы вызывающий код
    показал один общий красный баннер у результата и заблокировал «Рассчитать»."""
    raw = st.number_input(label, value=current, step=step, key=key, help=help)
    clamped = max(min_value, min(max_value, raw))
    if raw != clamped:
        st.session_state.setdefault(error_bucket_key, []).append(
            f"{label}: введено {raw}, допустимо {min_value}–{max_value}")
    return clamped


def _capped_num_input(label, key, max_value, current, step=10, help=None):
    """number_input с потолком, который может меняться (например, при смене типа
    остекления/фрамуги) — если у виджета в session_state уже лежит значение выше
    нового потолка, Streamlit падает при рендере, поэтому стираем стейт заранее.

    Также помнит значение в kp_header (тот же приём, что и в _kp_field) — эти
    поля (размеры для схемы наряда) нигде не сохраняются постоянно, а `current`
    каждый раз пересчитывается заново из params, который сам пересобирается из
    источника (расчёт/история/КП) при каждом заходе на страницу наряда. Без
    этого любой уход со страницы наряда и возврат обнулял бы введённые размеры."""
    store = st.session_state.setdefault('kp_header', {})
    if key not in st.session_state:
        current = store.get(key, current)
    if key in st.session_state and st.session_state[key] > max_value:
        del st.session_state[key]
    value = st.number_input(label, 0, max_value, min(max(int(current or 0), 0), max_value),
                             step=step, key=key, help=help)
    store[key] = value
    return value


def get_price_list_positions():
    """Готовые позиции из прайса НГ-ГРУПП (только фиксированные размерные вилки —
    без строк 'за м²' для нестандартных габаритов, у них нет одного конкретного размера)."""
    positions = []
    for door_type, label in _PRICE_LIST_DOOR_LABELS.items():
        prefix = _PRICE_LIST_TABLE_PREFIX[door_type]
        for panels in (1, 2):
            table = calc.PRICE_TABLES.get(f"{prefix}_{panels}p", [])
            for w_max, h_max, price in table:
                if price >= 10000:  # фиксированная цена за штуку, не "за м²"
                    positions.append({
                        'door_type': door_type, 'panels': panels, 'width': w_max, 'height': h_max,
                        'price': price,
                        'label': f"{label} {panels}п. до {w_max}×{h_max} мм — {price:,} ₽".replace(',', ' '),
                    })
    positions.append({'door_type': 'tech_single', 'panels': 1, 'width': 900, 'height': 2100,
                       'price': calc.PRICE_TABLES['tech_single']['any'],
                       'label': '📋 Тех. 1-лист. любая ширина — 11 000 ₽'})
    positions.append({'door_type': 'tech_double', 'panels': 2, 'width': 1500, 'height': 2100,
                       'price': calc.PRICE_TABLES['tech_double']['any'],
                       'label': '📋 Тех. 2-пол. любая ширина — 14 200 ₽'})
    return positions


# ============================================================================
# АВТОРИЗАЦИЯ
# ============================================================================
def login_page():
    st.title("🚪 Doors CRM")
    st.subheader("Вход в систему")
    
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        with st.form("login_form"):
            username = st.text_input("Логин")
            password = st.text_input("Пароль", type="password")
            submitted = st.form_submit_button("Войти", use_container_width=True)
            
            if submitted:
                user = db.authenticate_user(username, password)
                if user:
                    company_access = db.get_user_company_access(user['id'], db.FIRE_COMPANY_CODE)
                    if company_access:
                        st.session_state.user = user
                        st.session_state.logged_in = True
                        st.rerun()
                    else:
                        st.error("❌ У этой учётной записи нет доступа к контуру противопожарных дверей")
                else:
                    st.error("❌ Неверный логин или пароль")
        
        st.info("💡 **Дефолтный админ:** `admin` / `admin123`")


# ============================================================================
# ГЛАВНАЯ ФУНКЦИЯ
# ============================================================================
def _legacy_streamlit_allows_entrance_interior(user_id):
    # This legacy UI saves mixed calculator items into shared orders and КП.
    # Keep the non-PP screens hidden until its persistence layer has explicit
    # company selection and per-row ownership. Membership alone is not enough.
    return False


def _bootstrap_bitrix_deeplink():
    """Однократный переход на конкретный заказ по ссылке из Bitrix (?order_id=N) —
    работает только в пределах локальной сети (ссылка на LAN-адрес машины, где
    запущен Streamlit; см. bitrix_sync.py/план моста синхронизации). Query-параметр
    сразу же удаляется — иначе он остался бы в адресной строке браузера и
    переоткрывал бы тот же заказ на КАЖДЫЙ следующий rerun, даже после того как
    менеджер ушёл на другую страницу приложения."""
    order_id_param = st.query_params.get('order_id')
    if not order_id_param:
        return
    del st.query_params['order_id']
    try:
        order_id = int(order_id_param)
    except (TypeError, ValueError):
        return
    if db.get_order(order_id):
        st.session_state['order_detail_id'] = order_id
        st.session_state['_force_menu'] = "📁 Заказ"


def main_app():
    user = st.session_state.user
    fire_access = db.get_user_company_access(user['id'], db.FIRE_COMPANY_CODE)
    if fire_access:
        user = {**user, 'role': fire_access['role'], 'company_permissions': fire_access['permissions']}
        st.session_state.user = user
    has_entrance_interior_access = _legacy_streamlit_allows_entrance_interior(user['id'])
    if not has_entrance_interior_access and isinstance(st.session_state.get('kp_items'), list):
        visible_kp_items = [
            item for item in st.session_state['kp_items']
            if item.get('calc_kind', 'pp') not in NON_PP_CALC_KINDS
        ]
        if len(visible_kp_items) != len(st.session_state['kp_items']):
            st.session_state['kp_items'] = visible_kp_items
            st.session_state['_hidden_non_pp_session_items'] = True
    _bootstrap_bitrix_deeplink()

    with st.sidebar:
        st.title(f"🚪 Doors CRM")
        st.write(f"**{user['full_name']}**")
        st.caption(f"Роль: {'👑 Администратор' if user['role'] == 'admin' else '👤 Менеджер'}")
        if st.session_state.pop('_hidden_non_pp_session_items', False):
            st.warning("Позиции входных/межкомнатных дверей скрыты в контуре ПП. Сохранённые записи остаются в базе и доступны после настройки отдельного рабочего доступа.")
        st.divider()

        # Меню сгруппировано по смыслу (Расчёт / Справка / Документы / Прочее) —
        # раньше был один плоский st.radio на 9-10 пунктов без разделения. Кнопки
        # вместо radio — чтобы вставить подписи-разделители между группами
        # (у st.radio нет способа показать заголовок между вариантами одного
        # виджета).
        # Раньше калькулятор/прайсы/наряд+паспорт были отдельными пунктами меню
        # (3+2+2 = 7 кнопок) — свёрнуты в 3 пункта с внутренним переключателем
        # (тот же приём, что и на странице заказа) по решению пользователя
        # 2026-08-05 (аудит навигации: «минимальный переход по вкладкам»).
        menu_groups = [
            ("Главная", ["🏠 Доска заказов"]),
            ("Расчёт", ["🚪 Калькулятор", "🪟 Калькулятор стеклопакета", "📋 Заказ стеклопакетов"]),
            ("Справка", ["📋 Прайсы", "📋 История расчётов"]),
            ("Документы", ["👥 Клиенты", "📄 Коммерческое предложение", "🏭 Производство"]),
            ("Прочее", (["📖 Инструкция", "📚 База знаний"] if has_entrance_interior_access else [])
                       + (["👥 Управление (админ)"] if user['role'] == 'admin' else [])),
        ]
        all_menu_items = [item for _, items in menu_groups for item in items]

        # Программный переход (напр. "✏️ Редактировать позицию КП" -> Калькулятор)
        # пишет значение НАПРЯМУЮ в session_state ДО того, как соответствующая
        # кнопка будет создана в этом же прогоне — тот же приём, что раньше был
        # у main_menu_radio (см. историю правок), просто ключ состояния теперь
        # называется current_page (кнопки, в отличие от radio, не имеют одного
        # общего виджета со своим key, поэтому состояние держим сами).
        if 'current_page' not in st.session_state:
            st.session_state['current_page'] = all_menu_items[0]
        if st.session_state.get('current_page') not in all_menu_items:
            st.session_state['current_page'] = all_menu_items[0]
        target_menu = st.session_state.pop('_force_menu', None)
        if target_menu in all_menu_items:
            st.session_state['current_page'] = target_menu

        # Счётчики рядом с пунктами меню (по образцу списков TickTick) — только
        # там, где "сколько дел ждёт" осмысленно. Button label НЕ рендерит
        # цветные :color-badge[] директивы (Streamlit разворачивает
        # неподдерживаемые Markdown-элементы до простого текста — поддержаны
        # только Bold/Italics/Strikethrough/Inline Code/Links/Images), поэтому
        # счётчик — обычный текстовый суффикс, не цветной бейдж.
        nav_badge_counts = {
            "🏠 Доска заказов": db.count_active_orders(),
            "📄 Коммерческое предложение": db.count_draft_kp(
                user_id=None if user['role'] == 'admin' else user['id']),
            "🪟 Калькулятор стеклопакета": db.count_pending_steklo_sales_orders(),
        }

        for group_name, items in menu_groups:
            st.caption(group_name)
            for item in items:
                is_active = st.session_state['current_page'] == item
                count = nav_badge_counts.get(item)
                label = f"{item} ({count})" if count else item
                if st.button(label, use_container_width=True, key=f"nav_{item}",
                             type="primary" if is_active else "secondary"):
                    st.session_state['current_page'] = item
                    st.rerun()
            st.divider()
        menu = st.session_state['current_page']

        if st.button("🚪 Выйти", use_container_width=True):
            st.session_state.clear()
            st.rerun()
    
    if menu == "🚪 Калькулятор":
        main_calculator_page()
    elif menu == "🪟 Калькулятор стеклопакета":
        steklo_order_page()
    elif menu == "📋 Заказ стеклопакетов":
        steklo_sales_order_page()
    elif menu == "📋 Прайсы":
        prices_page()
    elif menu == "📋 История расчётов":
        history_page()
    elif menu == "🏠 Доска заказов":
        orders_page()
    elif menu == "📁 Заказ":
        order_detail_page()
    elif menu == "👥 Клиенты":
        clients_page()
    elif menu == "📄 Коммерческое предложение":
        kp_page()
    elif menu == "🏭 Производство":
        production_page()
    elif menu == "📖 Инструкция":
        instruction_page()
    elif menu == "📚 База знаний":
        knowledge_base_page()
    elif menu == "👥 Управление (админ)":
        admin_page()


@st.dialog("➕ Доп. позиция")
def _add_custom_extra_dialog(params_key):
    """Произвольная ad-hoc позиция (ограничитель, стопор и т.п.) — общий диалог для
    всех 3 калькуляторов, параметризованный ключом session_state с params."""
    st.caption("Например: ограничитель, стопор и т.п. — то, чего нет отдельным полем в калькуляторе.")
    name = st.text_input("Название", key="custom_extra_name")
    c1, c2 = st.columns(2)
    with c1:
        price = st.number_input("Цена, ₽/шт", min_value=0, value=0, step=100, key="custom_extra_price")
    with c2:
        qty = st.number_input("Кол-во", min_value=1, value=1, key="custom_extra_qty")
    if st.button("Добавить", type="primary", use_container_width=True):
        if not name.strip():
            st.error("❌ Укажите название")
        else:
            st.session_state[params_key].setdefault('custom_extras', []).append(
                {'name': name.strip(), 'price': price, 'qty': qty})
            for k in ('custom_extra_name', 'custom_extra_price', 'custom_extra_qty'):
                st.session_state.pop(k, None)
            st.rerun()


def _render_custom_extras(params, params_key, catalog_items=None):
    """Список уже добавленных доп. позиций (с удалением) + кнопка добавить — общий
    блок, переиспользуемый во всех 3 калькуляторах. catalog_items (опционально) —
    постоянный каталог (напр. нестандартная фурнитура «прочее» для входных дверей),
    чтобы добавлять готовую позицию в один клик вместо ручного ввода названия/цены."""
    st.markdown("**➕ Доп. позиции** (ограничители, стопоры и т.п.)")
    for idx, extra in enumerate(params.get('custom_extras', [])):
        c1, c2, c3 = st.columns([3, 2, 1])
        c1.write(extra['name'])
        c2.write(f"{extra['price']:,.0f} ₽/шт × {extra['qty']}".replace(",", " "))
        if c3.button("🗑", key=f"{params_key}_extra_remove_{idx}"):
            params['custom_extras'].pop(idx)
            st.rerun()
    if catalog_items:
        c1, c2 = st.columns([3, 1])
        with c1:
            pick = st.selectbox(
                "Из каталога", [None] + catalog_items, format_func=lambda h: '—' if h is None else
                f"{h['name']} ({h['price']:,.0f} ₽)".replace(",", " "),
                key=f"{params_key}_extra_catalog_pick", label_visibility="collapsed")
        with c2:
            if st.button("➕ Добавить из каталога", key=f"{params_key}_extra_catalog_add") and pick:
                params.setdefault('custom_extras', []).append(
                    {'name': pick['name'], 'price': pick['price'], 'qty': 1})
                st.rerun()
    if st.button("➕ Добавить доп. позицию", key=f"{params_key}_extra_add_btn"):
        _add_custom_extra_dialog(params_key)


@st.dialog("Позиция добавлена в КП")
def _kp_post_add_dialog(params_key='calc_params', order_mode=False):
    """Диалог быстрого перехода после добавления двери в КП."""
    total = len(st.session_state.get('kp_items', []))
    st.success(f"✅ Позиция успешно добавлена в КП! (Всего в КП: {total})")
    st.write("Выберите следующее действие:")
    c1, c2 = st.columns(2)
    with c1:
        if st.button("➕ Просчитать ещё позицию", type="primary", use_container_width=True, key="dlg_btn_calc_more"):
            prefix = "calc_"
            if params_key == 'metal_calc_params':
                prefix = "metal_"
                st.session_state[params_key] = DEFAULT_METAL_PARAMS.copy()
            elif params_key == 'interior_calc_params':
                prefix = "interior_"
                st.session_state[params_key] = DEFAULT_INTERIOR_PARAMS.copy()
            else:
                st.session_state['calc_params'] = DEFAULT_CALC_PARAMS.copy()

            for k in list(st.session_state.keys()):
                if k.startswith(prefix) or k in ('last_result', 'metal_last_result', 'interior_last_result'):
                    del st.session_state[k]

            st.rerun()
    with c2:
        target_menu = "📁 Заказ" if order_mode else "📄 Коммерческое предложение"
        btn_label = "📁 Перейти в заказ" if order_mode else "📄 Перейти в КП"
        if st.button(btn_label, use_container_width=True, key="dlg_btn_go_to_kp"):
            st.session_state._force_menu = target_menu
            st.rerun()



# ============================================================================
# ОБЪЕДИНЁННЫЕ ПУНКТЫ МЕНЮ (калькулятор/прайсы/производство — раньше отдельные
# пункты, свёрнуты в 1 с внутренним переключателем, см. решение пользователя
# 2026-08-05 у menu_groups выше)
# ============================================================================
def main_calculator_page():
    calculator_options = ["Противопожарная"]
    if _legacy_streamlit_allows_entrance_interior(st.session_state.user['id']):
        calculator_options.extend(["Входная", "Межкомнатная"])
    if st.session_state.get('main_calc_choice') not in calculator_options:
        st.session_state['main_calc_choice'] = calculator_options[0]
    calc_choice = st.radio("Тип двери", calculator_options,
                            horizontal=True, key="main_calc_choice")
    if calc_choice == "Противопожарная":
        calculator_page()
    elif calc_choice == "Входная":
        metal_door_calculator_page()
    else:
        interior_door_calculator_page()


def prices_page():
    price_options = ["НГ ГРУПП (ПП)"]
    if _legacy_streamlit_allows_entrance_interior(st.session_state.user['id']):
        price_options.append("Межкомнатные (БДК)")
    if st.session_state.get('prices_choice') not in price_options:
        st.session_state['prices_choice'] = price_options[0]
    price_choice = st.radio("Прайс", price_options,
                             horizontal=True, key="prices_choice")
    if price_choice == "НГ ГРУПП (ПП)":
        price_page()
    else:
        interior_price_page()


def production_page():
    _prod_opts = ["🏭 Наряд-заказ", "📘 Паспорт изделия", "🏷 Реестр шильд"]
    # старое значение «🪟 Заказ стеклопакетов» переехало в отдельное меню — не роняем radio
    if st.session_state.get("production_choice") not in _prod_opts:
        st.session_state.pop("production_choice", None)
    prod_choice = st.radio("Раздел", _prod_opts, horizontal=True, key="production_choice")
    if prod_choice == "🏭 Наряд-заказ":
        naryad_page()
    elif prod_choice == "📘 Паспорт изделия":
        pasport_page()
    else:
        shield_registry_page()


# ============================================================================
# Короткая справка-попап прямо в калькуляторе (решение пользователя 2026-08-10:
# полную «📖 Инструкцию» открывать лень посреди расчёта — тут только самое частое,
# что реально путает; за подробностями/полными наценками — ссылка на нужную
# вкладку «📖 Инструкция»). Текст сокращённый и написан отдельно от instruction_page()
# намеренно — попап должен быть коротким, а не копией полной вкладки.
# ============================================================================
CALC_HELP_POPOVER_MD = {
    'pp': """
- **Размеры — по коробке**, не по проёму; размер полотна считается сам.
- **Стекло** — вводите ВИДИМЫЙ размер, +30мм к ширине/высоте под тех. зазор система
  добавит сама (300×400мм видимого → 330×430мм в расчёте).
- **Толщина металла** — только из фиксированного списка (0.8/1.0/1.2/1.4/1.5/1.8мм),
  свободный ввод не нужен, так и в реальном прокате.
- **Вес** рассчитывается по площади двери и эффективной толщине металла; для толщин
  между контрольными 1.2/1.4мм используется интерполяция.

Полные наценки и формулы → «📖 Инструкция» → вкладка «🧯 Противопожарные».
""",
    'metal': """
- **Себестоимость металла — реальный раскрой** (сколько дверей на лист по факту), а не
  сумма площади деталей — так точнее совпадает со счетами поставщика.
- **МДФ снаружи и внутри — раздельно**: свои плотность/толщина/плёнка на каждую панель.
- **Наличники — независимая опция**, не привязаны к наружной МДФ-панели; если цвет
  плёнки совпадает — часть наличников поедет на прессе бесплатно, калькулятор посчитает
  это сам.
- **Броня/накладка и второй замок** — отдельные независимые наборы, не копия основного.

Полные наценки и формулы → «📖 Инструкция» → вкладка «🚪 Входные».
""",
    'interior': """
- **Цена — из прайса серии** (опт VIP готовой линейки) + допы, не расчёт «от материала».
  Нет подходящей модели в серии → нестандарт, к технологу.
- **Погонаж считается НА ОДНУ дверь и часто дробный** (2.5 короба, 5 наличников и т.п.) —
  это нормальный расход, не ошибка округления.
- **Партия** — умножение на количество дверей происходит в КП, не в самом калькуляторе.
- **«📦 Только погонаж»** — отдельный режим для позиции БЕЗ полотна (переключатель вверху
  страницы).

Полные принципы и советы → «📖 Инструкция» → вкладка «🚪 Межкомнатные».
""",
}


def _calc_help_popover(kind):
    with st.popover("❓ Как считать эту дверь", use_container_width=False):
        st.markdown(CALC_HELP_POPOVER_MD[kind])


# ============================================================================
# ПОШАГОВЫЙ МАСТЕР ПП (класс изделия → вариант → экраны). Схема из
# «Примеры ПП/Калькулятор.xlsx» (52 листа). Расчёт по-прежнему идёт по 5
# canonical door_type (ei60/eis60/tech_insulated/tech_single/tech_double) —
# класс/вариант это только слой представления, см. _pp_apply_class_variant().
# ============================================================================

# pp_class -> параметры класса. door_type — на что мапится для calculate_cost()
# и генераторов (лист «Информация» файла: EIS60≈EI60, ЛТМ=ДТМ, ЛПМ EI60=EI60).
PP_CLASSES = {
    'dpm_ei60':   {'door_type': 'ei60',           'label': '🔥 ДПМ EI60',
                   'desc': 'полнотелая противопожарная, EI 60'},
    'dpm_eis60':  {'door_type': 'eis60',          'label': '💨 ДПМ EIS60',
                   'desc': 'EI 60 + дымозащита'},
    'dpm_eiws60': {'door_type': 'eis60',          'label': '🌡 ДПМ EIWS60',
                   'desc': 'EI 60 + защита от теплового излучения', 'quote_only': True},
    'dtm':        {'door_type': 'tech_insulated', 'label': '🛡 ДТМ (утеплённая)',
                   'desc': 'техническая утеплённая, минплита'},
    'dtm_single': {'door_type': 'tech_single',    'label': '📋 ДТМ однолистовая',
                   'desc': 'без полости под утеплитель'},
    'ltm':        {'door_type': 'tech_insulated', 'label': '🔳 ЛТМ (люк техн.)',
                   'desc': 'считается как ДТМ'},
    'lpm_ei60':   {'door_type': 'ei60',           'label': '🔥 ЛПМ EI60 (люк)',
                   'desc': 'считается как двери EI60'},
    'germo':      {'door_type': 'ei60',           'label': '🚪 Гермодвери',
                   'desc': 'герметичные', 'quote_only': True},
    'components': {'door_type': 'ei60',           'label': '🧰 Комплектующие',
                   'desc': 'позиции без двери', 'components_only': True},
}

# pp_variant -> (panels, есть вкладка «Остекление», есть остекление доп. створки)
PP_VARIANTS = {
    'single':        (1, False, False),
    'double':        (2, False, False),
    'single_glazed': (1, True,  False),
    'double_glazed': (2, True,  True),
}
PP_VARIANT_LABELS = {
    'single': '▯ Однопольная', 'double': '▯▯ Двупольная',
    'single_glazed': '▯ Однопольная остеклённая',
    'double_glazed': '▯▯ Двупольная остеклённая',
}

# Общие для основной и доп. створки списки/подписи остекления и рамок — чтобы не
# дублировать большой format-словарь. Старая форма (calculator_page_legacy) держит
# свою инлайн-копию, её не трогаем.
def _pp_framuga_glass_options(door_type):
    """
    Варианты стекла фрамуги по семейству двери: [(ключ, подпись, ₽/м²)].

    Ставки — из прайс-листа НГ-ГРУПП (разделы «ОСТЕКЛЕНИЕ ДЛЯ
    ПРОТИВОПОЖАРНЫХ/ТЕХНИЧЕСКИХ ДВЕРЕЙ»): у противопожарных дверей —
    пожарный стеклопакет, у технических — технический. Раньше цену стекла
    фрамуги вносили вручную, и в разных расчётах она отличалась.
    """
    return calc.get_framuga_glass_types(door_type)


def _render_framuga_glass_price(params, key_prefix='calc'):
    """
    Выбор стекла фрамуги: ставка из прайса или своя цена (₽/м²).

    Фрамуга — отдельный проём над дверью, её остекление большое и считается
    по м², поэтому берутся м²-ставки прайс-листа, а не фиксированные цены
    маленьких остеклений «за изделие».
    """
    door_type = params.get('door_type', 'ei60')
    opts = _pp_framuga_glass_options(door_type)
    family = 'pp' if door_type in ('ei60', 'eis60', 'framuga') else 'tech'
    cur = int(params.get('framuga_glass_price', 0) or 0)
    labels = {k: (f"{lbl} — {price:,} ₽/м²".replace(',', ' ')) for k, lbl, price in opts}
    labels['custom'] = f"Своя цена ({cur:,} ₽/м²)".replace(',', ' ')
    keys = [k for k, _l, _p in opts] + ['custom']
    matched = next((k for k, _l, price in opts if price == cur), None)
    selected = st.selectbox(
        "Стекло фрамуги (ставка из прайса)", keys,
        index=keys.index(matched if matched else opts[0][0]),
        format_func=lambda k: labels[k],
        key=f"{key_prefix}_framuga_glass_type_{family}",
        help="Ставка за м² из прайс-листа НГ-ГРУПП: у противопожарных дверей — "
             "пожарный стеклопакет, у технических — технический. «Своя цена» — "
             "если стекло посчитано отдельно.",
    )
    if selected == 'custom':
        params['framuga_glass_price'] = st.number_input(
            "Цена стекла фрамуги, ₽/м²", 0, 50000, cur, step=100,
            key=f"{key_prefix}_framuga_glass_price")
    else:
        params['framuga_glass_price'] = next(p for k, _l, p in opts if k == selected)
        st.caption(f"Цена стекла фрамуги: **{params['framuga_glass_price']:,} ₽/м²**".replace(',', ' '))


def _pp_glazing_options():
    return ['none'] + list(calc.GLAZING_PP.keys())[1:] + list(calc.GLAZING_TECH.keys())[1:]

_PP_GLAZING_LABELS = {
    'none': '❌ Без остекления',
    'pp_small_300x400': 'ПП малое 300×400',
    'pp_small_600x400': 'ПП малое 600×400',
    'pp_sm3_24': 'ПП СМ3 (24мм)',
    'pp_sm3_26': 'ПП СМ3 (26мм)',
    'pp_sm4_26': 'ПП СМ4 закал. (26мм)',
    'pp_sm4_26_ei60': 'ПП СМ4 закал. EI-60 (26мм)',
    'pp_round_d400': 'ПП круглое D≤400мм',
    'tech_small_300x400': 'Тех. малое 300×400',
    'tech_small_600x400': 'Тех. малое 600×400',
    'tech_nonstand_24': 'Тех. нестандарт (24мм)',
    'tech_zak_24': 'Тех. закалённое (24мм)',
    'tech_tripleks_24_33': 'Тех. триплекс 3/3/12/3/3',
    'tech_tripleks_24_44': 'Тех. триплекс 4/4/8/4/4',
    'tech_tripleks_32': 'Тех. триплекс (32мм)',
}
_PP_GLAZING_HELP = (
    "ПП малое 300×400 — 3500₽/шт · 600×400 — 5000₽/шт · СМ3 24мм — 13600₽/м² · "
    "СМ3 26мм — 15000₽/м² · СМ4 закал. 26мм — 16600₽/м² · СМ4 закал. EI-60 26мм — "
    "18000₽/м² · круглое D≤400мм — 7000₽/шт · Тех. малое 300×400 — 3000₽/шт · "
    "600×400 — 3500₽/шт · нестандарт 24мм — 4500₽/м² · закалённое 24мм — "
    "7400₽/м² · триплекс 3/3/12/3/3 — 8500₽/м² · триплекс 4/4/8/4/4 — 10200₽/м² · "
    "триплекс 32мм — 16600₽/м²"
)
_PP_FRAME_LABELS = {
    'none': 'Нет',
    'simple_no_zinc': 'Простая без цинка',
    'simple_zinc': 'Простая оцинк.',
    'volume_no_zinc': 'Объёмная без цинка',
    'volume_zinc': 'Объёмная оцинк.',
    'round_no_zinc': 'Круглая без цинка',
    'round_zinc': 'Круглая оцинк.',
    'glass_no_zinc': 'На стекло без цинка',
    'glass_zinc': 'На стекло оцинк.',
    'stainless': 'Обрамление нерж.',
}
_PP_FRAME_HELP = ("Простая без цинка +1500₽ / оцинк. +2200₽ · Объёмная без цинка +1500₽ / оцинк. "
                  "+2200₽ · Круглая без цинка +3200₽ / оцинк. +5200₽ · На стекло без цинка "
                  "+1200₽ / оцинк. +2000₽ · Обрамление нерж. +5000₽")
_PP_GLAZING_PER_UNIT = ['pp_small_300x400', 'pp_small_600x400', 'pp_round_d400',
                        'tech_small_300x400', 'tech_small_600x400']


def _pp_apply_class_variant(params):
    """Проставляет canonical door_type / panels / minplita_type из выбранного
    класса и варианта — чтобы calculate_cost() и генераторы получали привычные
    значения. Идемпотентна, вызывается перед рендером экранов."""
    cls = params.get('pp_class')
    if not cls or cls not in PP_CLASSES:
        return
    door_type = PP_CLASSES[cls]['door_type']
    var = params.get('pp_variant')
    if var in PP_VARIANTS:
        panels, has_glazing, _ = PP_VARIANTS[var]
        params['panels'] = panels
        if cls == 'dtm_single' and panels == 2:
            door_type = 'tech_double'
        if not has_glazing:
            params['glazing_type'] = 'none'
            params['glazing2_type'] = 'none'
    params['door_type'] = door_type
    # то же принудительное поведение, что у отключённого селектора «Наполнитель»
    # в старой форме
    if door_type == 'tech_single':
        params['minplita_type'] = 'none'
    elif door_type == 'tech_insulated':
        params['minplita_type'] = 'dtm'


def _derive_pp_class_variant(params):
    """Обратный вывод класса/варианта из door_type+panels+остекления — для
    открытия старых записей (история/черновик КП), где pp_class ещё нет."""
    door_type = params.get('door_type', 'ei60')
    panels = params.get('panels', 1)
    glazed = params.get('glazing_type', 'none') not in (None, 'none')
    cls = {'ei60': 'dpm_ei60', 'eis60': 'dpm_eis60', 'tech_insulated': 'dtm',
           'tech_single': 'dtm_single', 'tech_double': 'dtm_single'}.get(door_type, 'dpm_ei60')
    if panels == 2 and glazed:
        var = 'double_glazed'
    elif panels == 2:
        var = 'double'
    elif glazed:
        var = 'single_glazed'
    else:
        var = 'single'
    return cls, var


def _pp_step_class(params):
    st.markdown("#### Шаг 1 — класс изделия")
    st.caption("Выберите тип двери. Изменить можно в любой момент — введённые параметры не потеряются.")
    keys = list(PP_CLASSES.keys())
    for i in range(0, len(keys), 3):
        cols = st.columns(3)
        for col, key in zip(cols, keys[i:i + 3]):
            info = PP_CLASSES[key]
            with col:
                if st.button(info['label'], use_container_width=True, key=f"ppcls_{key}"):
                    params['pp_class'] = key
                    params['pp_variant'] = None
                    st.session_state.calc_params = params
                    st.rerun()
                st.caption(info['desc'])


def _pp_step_variant(params, cls):
    st.markdown(f"#### Шаг 2 — вариант · {PP_CLASSES[cls]['label']}")
    st.caption("Число полотен и наличие остекления определяют, какие экраны и поля будут дальше.")
    order = ['single', 'double', 'single_glazed', 'double_glazed']
    for i in range(0, 4, 2):
        row = st.columns(2)
        for col, var in zip(row, order[i:i + 2]):
            with col:
                if st.button(PP_VARIANT_LABELS[var], use_container_width=True, key=f"ppvar_{var}"):
                    params['pp_variant'] = var
                    st.session_state.calc_params = params
                    st.rerun()


def _pp_breadcrumb(params):
    cls = params.get('pp_class')
    var = params.get('pp_variant')
    # 2026-10-28 — решение пользователя: названия дверей везде (не только в
    # документах) должны быть по сертификату — «ДПМ1 EI60»/«ДПМ2 EI60» (номер
    # модели по кол-ву полотен), а не просто «ДПМ EI60». Цифра известна только
    # ПОСЛЕ выбора варианта (Шаг 2, там же задаются panels) — до этого момента
    # показываем обычную метку класса (цифра ещё не определена).
    class_label = PP_CLASSES[cls]['label'] if cls in PP_CLASSES else '—'
    if cls and var in PP_VARIANTS:
        panels = PP_VARIANTS[var][0]
        doc_label = calc.pp_class_doc_label(cls, panels)
        if doc_label:
            icon = class_label.split(' ', 1)[0]
            class_label = f"{icon} {doc_label}"
    parts = ["🧯 Противопожарная", class_label]
    if var in PP_VARIANT_LABELS:
        parts.append(PP_VARIANT_LABELS[var])
    c1, c2 = st.columns([5, 1])
    with c1:
        st.markdown("  ›  ".join(parts))
    with c2:
        if st.button("✎ изменить", use_container_width=True, key="pp_wizard_reset"):
            params['pp_class'] = None
            params['pp_variant'] = None
            st.session_state.calc_params = params
            st.rerun()


# ---------------------------------------------------------------------------
# Экраны мастера. Состав каждого экрана — по листам «Калькулятор.xlsx»
# (Блок X-1 Конструктив / X-2 Фурнитура / X-3 Остекление / X-4 Прочее «БАЗА»),
# а не по карточкам старой формы. Поля, которых в схеме нет, но которые нужны
# движку/выгрузкам (порог, фрамуга, отбойник, покраска в 2 цвета), добавлены
# в наиболее близкий по смыслу раздел и помечены.
# ---------------------------------------------------------------------------
_PP_ANCHOR_LABELS = {'center': 'по центру', 'top': 'вверху', 'bottom': 'внизу',
                     'lock_side': 'со стороны замка', 'hinge_side': 'со стороны петель'}
_PP_FRAME_POS_LABELS = {'flush': 'заподлицо', 'outer': 'выступает наружу', 'inner': 'выступает внутрь'}


def _ppw_metal_surcharge_autofill(params):
    """Автоподстановка надбавки за металл (та же логика с задокументированными
    багами, что в старой форме) — вызывается из экрана «Конструктив»."""
    _surcharge_key = (params['metal_thickness'], params['panels'], params['width'] > 1500)
    if (st.session_state.get('_prev_metal_surcharge_key') != _surcharge_key
            or 'metal_surcharge' not in params):
        st.session_state['_prev_metal_surcharge_key'] = _surcharge_key
        if params['metal_thickness'] in calc.METAL_SURCHARGES:
            _t = calc.METAL_SURCHARGES[params['metal_thickness']]
            params['metal_surcharge'] = (_t['2p_wide'] if (params['panels'] == 2 and params['width'] > 1500)
                                          else _t['2p'] if params['panels'] == 2 else _t['1p'])
        else:
            params['metal_surcharge'] = 0
        st.session_state['calc_metal_surcharge'] = int(params['metal_surcharge'])


def _ppw_paint_block(params):
    """Покрытие: тип + цвет + доплата. Лист X-1 («тип покрытия» / «цвет
    покрытия»). 2026-10-21: 4 равноправных типа (шагрень/муар/матовый/RAL).
    2026-10-23 — решение пользователя: доплата СНОВА % (не ₽), считается от
    base_used («стандартная комплектация», см. комментарий у
    calc.PAINT_TYPE_LABELS) — допы/опции наценку не получают. % — вручную
    (прайс даёт только «от 3%»/«от 10%», не точную цифру)."""
    c1, c2 = st.columns(2)
    with c1:
        _pp_select_required(
            "Тип покрытия", calc.PAINT_TYPES, params, 'paint_type',
            format_func=lambda x: calc.PAINT_TYPE_LABELS.get(x, x),
            help="Доплата за нестандартный цвет — отдельным полем ниже, в % от стандартной "
                 "комплектации (обычно 0%, если цвет базовый).")
    with c2:
        params['color_ral'] = st.text_input(
            f"{'🟢' if (params.get('color_ral') or '').strip() else '🔴'} Цвет покрытия (RAL)",
            value=params.get('color_ral', ''),
                                            placeholder="напр. 7035", key="calc_color_ral")
    params['paint_surcharge_pct'] = st.number_input(
        "Доплата за цвет/покрытие, %", min_value=0.0, value=float(params.get('paint_surcharge_pct', 0.0) or 0.0),
        step=0.5,
        help="0% — цвет базовый, без доплаты. Процент — от цены стандартной комплектации "
             "(база двери, без допов/опций) — вписывается вручную по факту заказа (единый "
             "механизм для всех 4 типов покрытия).",
        key="calc_paint_surcharge_pct")
    params['diff_colors'] = st.checkbox(
        "Короб и полотно — разные цвета", value=params['diff_colors'],
        help="+2500₽ (однопольная) / +3500₽ (двупольная). Доплата за сложность покраски + расход "
             "краски считается отдельно по площади короба и полотна.")
    if params['diff_colors']:
        # 2026-10-25: убран молчаливый фоллбэк на color_ral — короб и полотно
        # требуют СВОЙ явно вписанный RAL, иначе легко забыть указать второй
        # цвет и уйти в производство с одним цветом по ошибке.
        bc1, bc2 = st.columns(2)
        with bc1:
            params['box_ral'] = st.text_input(
                f"{'🟢' if (params.get('box_ral') or '').strip() else '🔴'} RAL короба",
                value=params.get('box_ral', ''), placeholder="напр. 7035", key="pp_box_ral")
        with bc2:
            params['box_area_m2'] = st.number_input(
                "Площадь короба, м²", min_value=0.0, value=float(params.get('box_area_m2', 0.0)),
                step=0.05, key="pp_box_area_m2", help="Остаток общей площади идёт на полотно.")
        total_area_m2 = (params['width'] / 1000) * (params['height'] / 1000)
        if params['box_area_m2'] > total_area_m2:
            st.warning(f"⚠️ Площадь короба ({params['box_area_m2']:.2f} м²) больше общей площади "
                       f"двери ({total_area_m2:.2f} м²) — на полотно останется 0.")
        params['leaf_ral'] = st.text_input(
            f"{'🟢' if (params.get('leaf_ral') or '').strip() else '🔴'} RAL полотна",
            value=params.get('leaf_ral', ''), placeholder="напр. 9005", key="pp_leaf_ral")


def _ppw_screen_construction(params):
    """Экран «Конструктив» — лист «Блок X-1»: размеры, открывание, толщины,
    петли, покрытие (тип+цвет), наличник (4 стороны), добор+наличник, оцинковка,
    описание. + порог (в схеме нет, нужен движку/наряду)."""
    is_fire = params['door_type'] in ('ei60', 'eis60')
    is_double = params['panels'] == 2

    with st.container(border=True):
        st.subheader("📐 Размеры")
        st.caption("0 — размер не вписан (проверяется перед расчётом). Реальный диапазон — в подсказке.")
        cols = st.columns(3 if is_double else 2)
        with cols[0]:
            # min_value=0 — 2026-10-25, решение пользователя: убраны стандартные
            # значения, 0 = «не заполнено» (реальный диапазон 600-2500 — в
            # подсказке и проверке заполненности, см. _pp_missing_fields).
            params['width'] = st.number_input(
                f"{'🟢' if params['width'] else '🔴'} Ширина, мм", 0, 2500, params['width'], step=10,
                                              help="Размер по коробке. Рабочий диапазон 600-2500мм.",
                                              key="calc_width")
        with cols[1]:
            # Верхнюю границу всё ещё подрезаем (старые черновики могли иметь
            # высоту до 2800, см. запись 2026-10-21) — но 0 (сентинел «не
            # заполнено») через эту подрезку НЕ трогаем, min_value тоже 0.
            if params['height'] > 2400:
                params['height'] = 2400
            if (st.session_state.get('calc_height') or 0) > 2400:
                st.session_state['calc_height'] = 2400
            params['height'] = st.number_input(
                f"{'🟢' if params['height'] else '🔴'} Высота, мм", 0, 2400, params['height'], step=10,
                                               help="Размер по коробке. Рабочий диапазон 1400-2400мм — "
                                                    "по прайс-листу «НГ-ГРУПП» выше этой высоты позиций нет.",
                                               key="calc_height")
        if is_double:
            with cols[2]:
                params['working_leaf_width'] = st.number_input(
                    f"{'🟢' if params['working_leaf_width'] else '🔴'} Ширина основной створки, мм",
                    0, 2000, params['working_leaf_width'], step=10,
                    help="Ширина активного (рабочего) полотна — идёт в КП и наряд-заказ. "
                         "Рабочий диапазон 200-2000мм.",
                    key="calc_working_leaf_width")

    with st.container(border=True):
        st.subheader("🚪 Открывание, порог и конструкция")
        oc1, oc2, oc3 = st.columns([1, 1, 1.5])
        with oc1:
            opening_options = ['outer', 'inner']
            _pp_radio_required(
                "Тип открывания", opening_options, params, 'opening',
                format_func=lambda x: '🚪 Наружное' if x == 'outer' else '🚪 Внутр.',
                horizontal=True, help="Внутреннее открывание: +300₽ (однопольная) / +500₽ (двупольная)")
        with oc2:
            side_options = ['right', 'left']
            _pp_radio_required(
                "Позиционирование", side_options, params, 'opening_side',
                format_func=lambda x: '➡️ Правая' if x == 'right' else '⬅️ Левая', horizontal=True)
        with oc3:
            threshold_options = calc.threshold_options_for(params.get('pp_class'), params['panels'])
            _pp_select_required(
                "Порог", threshold_options, params, 'threshold',
                format_func=lambda x: calc.THRESHOLD_LABELS.get(x, x),
                help="Стандартный, 14 мм и транспортировочная полоса — 0 ₽. Авто и подготовка — по прайсу.",
                key="calc_threshold_compact")

        mc1, mc2, mc3 = st.columns(3)
        with mc1:
            # Наполнитель полотна — решение пользователя 2026-10-24: «убрать
            # везде минплиту 90, оставить как справочную строку, так как она
            # везде одна и та же» — наполнитель полностью определяется типом
            # двери, выбора никогда не было по факту (ДПМ/ЛПМ всегда 125,
            # ДТМ всегда 90, однолистовая/tech_double всегда без наполнителя),
            # поэтому виджет убран — только текст.
            _minplita_by_door_type = {
                'tech_single': ('none', '❌ Без наполнителя (однолистовая)'),
                'tech_double': ('none', '❌ Без наполнителя (без полости)'),
                'tech_insulated': ('dtm', '🧱 Минплита, 90 кг/м³'),
            }
            _mt, _mt_label = _minplita_by_door_type.get(params['door_type'], ('dpm', '🧱 Минплита, 125 кг/м³'))
            params['minplita_type'] = _mt
            st.caption("Наполнитель (фиксировано по типу двери):")
            st.markdown(f"**{_mt_label}**")
        with mc2:
            _pp_select_required(
                "Толщина металла, мм", calc.METAL_THICKNESS_OPTIONS, params, 'metal_thickness',
                help="Полотно и короб. 1.2мм — базовая. Для 1.0/1.4/1.5мм надбавка (или скидка — для "
                     "1.0мм) подставится автоматически.",
                key="calc_metal_thickness")
        with mc3:
            # 2026-10-28 — решение пользователя: поле «Толщина полотна»
            # (глубина 63/53мм — НЕ путать с «Толщина металла» в mc2, это
            # разные параметры) было "неактивно и непонятно, от чего зависит".
            # Зависит ТОЛЬКО от наличника (53мм данных с наличником нет) и от
            # кол-ва полотен (у двупольных данных по 53мм нет вовсе) — к
            # оцинковке отношения не имеет. Раньше при любом из этих условий
            # виджет был просто disabled=True (выглядит как "сломанное" серое
            # поле без объяснения) — теперь вместо серого виджета явно
            # показывается зафиксированное значение с причиной.
            if is_fire and not is_double:
                if params['with_nalichnik']:
                    params['leaf_depth'] = 63
                    st.caption("Толщина полотна, мм")
                    st.markdown("**63 мм** 🔒")
                    st.caption("С наличником — данных по 53мм нет, поле зафиксировано.")
                else:
                    depth_options = [63, 53]
                    _pp_select_required(
                        "Толщина полотна, мм", depth_options, params, 'leaf_depth',
                        help="53мм — доступно только без наличника (это условие уже выполнено).")
            elif is_fire:
                params['leaf_depth'] = 63
                st.caption("Толщина полотна, мм")
                st.markdown("**63 мм** 🔒")
                st.caption("Зафиксировано для двупольных — данных по 53мм нет.")

        _ppw_metal_surcharge_autofill(params)
        sc1, sc2 = st.columns(2)
        with sc1:
            # Решение пользователя 2026-10-23: в стандартной комплектации (1.2мм,
            # надбавка 0₽) строка не нужна на виду — скрыта в expander, раскрывается
            # по желанию. min_value отрицательный — 1.0мм в прайсе даёт СКИДКУ
            # (см. METAL_SURCHARGES), автоподстановка пишет туда -500/-700.
            _ms = params.get('metal_surcharge', 0) or 0
            st.caption(f"Надбавка за металл: **{_ms:+.0f} ₽** (автоматически, от толщины)")
            with st.expander("✏️ Изменить вручную", expanded=False):
                params['metal_surcharge'] = st.number_input(
                    "Надбавка за металл, ₽", min_value=-10000, step=100,
                    help="Автоподстановка для 1.0/1.4/1.5мм (1.0мм — это скидка, число будет "
                         "отрицательным) — для другой толщины впишите сумму сами",
                    key="calc_metal_surcharge")
        with sc2:
            # 2026-10-25: «galvanized_box» убран — решение пользователя:
            # «я ошибся, не коробка (короб оцинкованный, если полотно
            # оцинкованное)» — короб и полотно оцинковываются ВМЕСТЕ, одним
            # флажком. Реальный запрос был про доборы/наличники (см. ниже).
            params['galvanized_steel'] = st.checkbox(
                "🔩 Оцинкованная сталь", value=params.get('galvanized_steel', False),
                help="Ставка «Оцинковка» из прайса НГ-ГРУПП — только при базе «Прайс НГ-ГРУПП». "
                     "Относится к полотну И коробу вместе (один металл).",
                key="calc_galvanized_steel")

        pc1, pc2 = st.columns(2)
        with pc1:
            params['extra_hinges'] = st.number_input("Петли — дополнительно, шт.", 0, 10,
                                                     params['extra_hinges'], help="150₽/шт",
                                                     key="calc_extra_hinges")
        if is_fire and is_double:
            with pc2:
                if params['with_nalichnik']:
                    leaf_w_options = [900, 1020]
                    _pp_radio_required(
                        "Ширина рабочей створки, мм", leaf_w_options, params, 'active_leaf_width',
                        horizontal=True)
                else:
                    params['active_leaf_width'] = 900

    with st.container(border=True):
        st.subheader("🎨 Покрытие")
        _ppw_paint_block(params)

    with st.container(border=True):
        st.subheader("📏 Наличник и добор")
        cw1, cw2 = st.columns([1, 3])
        with cw1:
            params['with_nalichnik'] = st.checkbox("С наличником", value=params['with_nalichnik'],
                                                   key="calc_with_nalichnik")
        with cw2:
            params['has_nizhnik'] = st.checkbox(
                "Нижний наличник (у порога)", value=params.get('has_nizhnik', True),
                disabled=not params['with_nalichnik'], key="calc_has_nizhnik")
        nd = not params['with_nalichnik']
        # Решение пользователя 2026-10-24: при внутреннем открывании максимальный
        # размер наличников — 40мм (не 100, как при наружном). clamp значений ДО
        # рендера виджетов (и в params, и в session_state[key]) — иначе переключение
        # открывания с уже введённым >40мм упало бы с StreamlitAPIException.
        _nal_max = 40 if params['opening'] == 'inner' else 100
        for _nk in ('calc_nalichnik_width_zamkovaya', 'calc_nalichnik_width_verhniy',
                    'calc_nalichnik_width_petlevaya', 'calc_nalichnik_width_nizhniy'):
            if st.session_state.get(_nk) is not None and st.session_state[_nk] > _nal_max:
                st.session_state[_nk] = _nal_max
        for _pk in ('nalichnik_width_zamkovaya', 'nalichnik_width_verhniy',
                    'nalichnik_width_petlevaya', 'nalichnik_width_nizhniy'):
            if params.get(_pk, 60) > _nal_max:
                params[_pk] = _nal_max
        # min_value=0 — 2026-10-25: 0 = сентинел «не заполнено» (убраны
        # стандартные значения), реальный рабочий диапазон 40-100/40 — в
        # подсказке и проверке заполненности (_pp_checklist).
        c4a, c4b, c4c, c4d = st.columns(4)
        with c4a:
            params['nalichnik_width_zamkovaya'] = st.number_input(
                "Замковая, мм", 0, _nal_max, params.get('nalichnik_width_zamkovaya', 0), step=5,
                disabled=nd, help="Рабочий диапазон 40мм — макс.", key="calc_nalichnik_width_zamkovaya")
        with c4b:
            params['nalichnik_width_verhniy'] = st.number_input(
                "Верхний, мм", 0, _nal_max, params.get('nalichnik_width_verhniy', 0), step=5,
                disabled=nd, help="Рабочий диапазон 40мм — макс.", key="calc_nalichnik_width_verhniy")
        with c4c:
            params['nalichnik_width_petlevaya'] = st.number_input(
                "Петлевая, мм", 0, _nal_max, params.get('nalichnik_width_petlevaya', 0), step=5,
                disabled=nd, help="Рабочий диапазон 40мм — макс.", key="calc_nalichnik_width_petlevaya")
        with c4d:
            params['nalichnik_width_nizhniy'] = st.number_input(
                "Нижний, мм", 0, _nal_max, params.get('nalichnik_width_nizhniy', 0), step=5,
                disabled=nd or not params.get('has_nizhnik', True),
                help="Рабочий диапазон 40мм — макс.", key="calc_nalichnik_width_nizhniy")
        st.caption("Добор")
        dc1, dc2 = st.columns(2)
        with dc1:
            params['dobor_mm'] = st.number_input(
                "Ширина добора, мм", 0, 500, params['dobor_mm'],
                help="25/30/35₽ (без цинка), 45/55/60₽ (оцинк.) за мм", key="calc_dobor_mm")
        if params['dobor_mm'] > 0:
            with dc2:
                params['dobor_zinc'] = st.checkbox("Оцинк.", value=params.get('dobor_zinc', False),
                                                   help="+20₽/мм", key="calc_dobor_zinc")
                params['dobor_nonstand'] = st.checkbox("Нестандарт", help="+10₽/мм",
                                                       value=params.get('dobor_nonstand', False),
                                                       key="calc_dobor_nonstand")

def _ppw_screen_hardware(params, custom_pp_hw_by_id):
    """Экран «Фурнитура» — лист «Блок X-2»: Замок, Ручки, Цилиндр (после
    ручек), Доводчик, Доп. замок. Каждая строка начинается с галочки «эта
    позиция есть в изделии» — селектор появляется только если она включена;
    выключенная галочка = позиции нет вообще (в расчёт и наряд не идёт).
    2026-10-24 — решение пользователя: каталог замка/ручки заменён на реальные
    позиции (calc.LOCKS/HANDLES/LOCK_LABELS/HANDLE_LABELS), добавлен раздел
    «Цилиндр» (после ручек), убраны «Стороны» и «Антивандальная рамка», «Доп.
    замок» теперь название+цена вручную (как и «Свой замок»/«Своя ручка»);
    «Доп. замок» убран для противопожарных (ei60/eis60)."""
    is_fire = params['door_type'] in ('ei60', 'eis60')
    with st.container(border=True):
        st.subheader("🔐 Фурнитура")

        # --- Замок ---
        lock_on = st.checkbox(
            "Замок", value=params.get('lock', 'none') != 'none',
            help="Снять — дверь без замка", key="calc_hw_lock_on")
        if lock_on:
            lock_options = list(calc.LOCKS.keys())
            if params.get('lock') == 'none':
                params['lock'] = None
            _pp_select_required(
                "Замок", lock_options, params, 'lock',
                label_visibility="collapsed",
                format_func=lambda x: _pp_hw_label(x, calc.LOCK_LABELS, custom_pp_hw_by_id),
                help="Апекс 1900ZN +700₽ · Замок антипаника +750₽ · Подготовка под "
                     "электромеханический замок/СКУД/антипанику — +1000₽ каждая "
                     "(цены — в админке «Справочник → ПП»)")
            if params['lock'] == 'own_entry':
                lc1, lc2 = st.columns([3, 1])
                with lc1:
                    params['lock_custom_name'] = st.text_input(
                        "Название замка", value=params.get('lock_custom_name', ''),
                        key="calc_lock_custom_name")
                with lc2:
                    params['lock_custom_price'] = st.number_input(
                        "Цена, ₽", min_value=0, value=int(params.get('lock_custom_price', 0) or 0),
                        step=100, key="calc_lock_custom_price")
        else:
            params['lock'] = 'none'

        # --- Ручки ---
        handle_on = st.checkbox(
            "Ручки", value=params.get('handle', 'none') != 'none',
            help="Снять — дверь без ручек", key="calc_hw_handle_on")
        if handle_on:
            handle_options = list(calc.HANDLES.keys())
            if params.get('handle') == 'none':
                params['handle'] = None
            _pp_select_required(
                "Ручки", handle_options, params, 'handle',
                label_visibility="collapsed",
                format_func=lambda x: _pp_hw_label(x, calc.HANDLE_LABELS, custom_pp_hw_by_id),
                help="Ручка раздельная хром +900₽ · раздельная черн +500₽ · Doorloock хром без "
                     "отверстия под цилиндр +900₽ · штанга антипаника +8000₽ (цены — в админке "
                     "«Справочник → ПП»)")
            if params['handle'] == 'own_entry':
                hc1, hc2 = st.columns([3, 1])
                with hc1:
                    params['handle_custom_name'] = st.text_input(
                        "Название ручки", value=params.get('handle_custom_name', ''),
                        key="calc_handle_custom_name")
                with hc2:
                    params['handle_custom_price'] = st.number_input(
                        "Цена, ₽", min_value=0, value=int(params.get('handle_custom_price', 0) or 0),
                        step=100, key="calc_handle_custom_price")
        else:
            params['handle'] = 'none'

        # --- Цилиндр (после ручек) ---
        cylinder_options = list(calc.CYLINDERS.keys())
        _pp_select_required(
            "Цилиндр", cylinder_options, params, 'cylinder',
            format_func=lambda x: calc.CYLINDER_LABELS.get(x, x),
            help="Цены — в админке «Справочник → ПП» (все 4 варианта по умолчанию 0₽, "
                 "пока не заданы фактические цены).", key="calc_cylinder")

        # --- Доводчик --- (3-й пункт «Подготовка под доводчик» — решение
        # пользователя 2026-10-24: раньше это был отдельный чекбокс на экране
        # «Прочее», теперь — часть этого же выбора, чтобы нельзя было выбрать
        # одновременно и реальный доводчик, и подготовку под него)
        closer_on = st.checkbox(
            "Доводчик", value=params.get('closer', 'none') != 'none', key="calc_hw_closer_on")
        if closer_on:
            closer_options = [o for o in calc.CLOSERS.keys() if o != 'none']
            if params.get('closer') == 'none':
                params['closer'] = None
            _pp_select_required(
                "Доводчик", closer_options, params, 'closer',
                label_visibility="collapsed",
                format_func=lambda x: _pp_hw_label(x, calc.CLOSER_LABELS, custom_pp_hw_by_id),
                help="Навесной +2000₽ · Врезной +13500₽ · Усиление под доводчик +1500₽")
            if params['closer']:
                # Модель+цена вручную — решение пользователя 2026-10-28: «при
                # выборе доводчика создавать поле для названия и цены, название
                # пойдёт в наряд» (конкретная модель доводчика важна сборщику).
                # Цена предзаполняется каталожной — менять не обязательно.
                clc1, clc2 = st.columns([3, 1])
                with clc1:
                    params['closer_custom_name'] = st.text_input(
                        "Модель доводчика", value=params.get('closer_custom_name', ''),
                        placeholder=calc.CLOSER_LABELS.get(params['closer'], ''),
                        help="Название пойдёт в наряд-заказ", key="calc_closer_custom_name")
                with clc2:
                    _closer_default_price = calc.CLOSERS.get(params['closer'], 0)
                    _closer_price_val = params.get('closer_custom_price')
                    params['closer_custom_price'] = st.number_input(
                        "Цена, ₽", min_value=0,
                        value=int(_closer_price_val if _closer_price_val is not None else _closer_default_price),
                        step=100, key="calc_closer_custom_price")
        else:
            params['closer'] = 'none'

        # --- Доп. замок (название + цена вручную) --- недоступен у
        # противопожарных дверей (решение пользователя 2026-10-24).
        if not is_fire:
            params['additional_lock'] = st.checkbox(
                "Доп. замок", value=params['additional_lock'], key="calc_additional_lock")
            if params['additional_lock']:
                ac1, ac2 = st.columns([3, 1])
                with ac1:
                    params['additional_lock_name'] = st.text_input(
                        "Название доп. замка", value=params.get('additional_lock_name', ''),
                        key="calc_additional_lock_name")
                with ac2:
                    params['additional_lock_price'] = st.number_input(
                        "Цена, ₽", min_value=0, value=int(params.get('additional_lock_price', 0) or 0),
                        step=100, key="calc_additional_lock_price")
        else:
            params['additional_lock'] = False


def _ppw_glaze_fields(params, kt, kw, kh, kq, kf, ka, kfp, key_prefix):
    """Поля одного проёма остекления — лист «Блок X-3»: тип стекла (ф-ла),
    размер в свету (ширина/высота/привязка), позиционирование рамки, тип рамки.
    kt/kw/kh/kq/kf/ka/kfp — ключи в params, key_prefix — префикс st-виджетов."""
    glazing_options = _pp_glazing_options()
    params[kt] = st.selectbox(
        "Тип стекла (формула)", glazing_options, index=_idx(glazing_options, params.get(kt, 'none')),
        format_func=lambda x: _PP_GLAZING_LABELS.get(x, x), help=_PP_GLAZING_HELP,
        key=f"{key_prefix}_type")
    if params[kt] != 'none':
        is_per_m2 = params[kt] not in _PP_GLAZING_PER_UNIT
        if not is_per_m2:
            params[kq] = st.number_input("Количество, шт.", 1, 10, params.get(kq, 1),
                                         key=f"{key_prefix}_qty")
        else:
            st.caption("Размер в свету:")
            gc1, gc2, gc3 = st.columns(3)
            with gc1:
                params[kw] = st.number_input(
                                             f"{'🟢' if params.get(kw, 0) and params.get(kh, 0) else '🔴'} Видимая ширина, мм",
                                             0, 2000, params.get(kw, 0), step=10,
                                             help="+30мм к размеру для заказа (тех. зазор)",
                                             key=f"{key_prefix}_w")
            with gc2:
                params[kh] = st.number_input(
                                             f"{'🟢' if params.get(kw, 0) and params.get(kh, 0) else '🔴'} Видимая высота, мм",
                                             0, 3000, params.get(kh, 0), step=10,
                                             key=f"{key_prefix}_h")
            with gc3:
                anchor_opts = list(_PP_ANCHOR_LABELS.keys())
                params[ka] = st.selectbox("Привязка", anchor_opts,
                                          index=_idx(anchor_opts, params.get(ka, 'center')),
                                          format_func=lambda x: _PP_ANCHOR_LABELS[x],
                                          key=f"{key_prefix}_anchor")
            if params.get(kw, 0) > 0 and params.get(kh, 0) > 0:
                gi = calc.calculate_glass_order_size(params[kw], params[kh])
                st.caption(f"📦 Для заказа: **{gi['order_w']}×{gi['order_h']} мм**, "
                           f"площадь **{gi['order_area_m2']} м²**")
    rc1, rc2 = st.columns(2)
    with rc1:
        fp_opts = list(_PP_FRAME_POS_LABELS.keys())
        params[kfp] = st.selectbox("Позиционирование рамки", fp_opts,
                                   index=_idx(fp_opts, params.get(kfp, 'flush')),
                                   format_func=lambda x: _PP_FRAME_POS_LABELS[x],
                                   key=f"{key_prefix}_fpos")
    with rc2:
        frame_options = list(calc.FRAMES.keys())
        params[kf] = st.selectbox(
            "Тип рамки", frame_options, index=_idx(frame_options, params.get(kf, 'none')),
            format_func=lambda x: _PP_FRAME_LABELS.get(x, x), help=_PP_FRAME_HELP,
            key=f"{key_prefix}_frame")


def _ppw_screen_glazing(params, second_leaf=False):
    """Экран «Остекление» — лист «Блок X-3» (у двупольных X-4-3: осн. + доп.
    створка). + фрамуга (в схеме нет, нужна движку)."""
    if second_leaf:
        gc1, gc2 = st.columns(2)
        with gc1:
            with st.container(border=True):
                st.subheader("🪟 Основная створка")
                _ppw_glaze_fields(params, 'glazing_type', 'glass_width', 'glass_height', 'glazing_qty',
                                  'frame', 'glass_anchor', 'frame_position', 'calc_glazing')
        with gc2:
            with st.container(border=True):
                st.subheader("🪟 Доп. створка")
                same = st.checkbox("= как у основной створки", value=params.get('_g2_same', True),
                                   key="calc_g2_same")
                params['_g2_same'] = same
                if same:
                    for src, dst in (('glazing_type', 'glazing2_type'), ('glass_width', 'glass2_width'),
                                     ('glass_height', 'glass2_height'), ('glazing_qty', 'glazing2_qty'),
                                     ('frame', 'frame2'), ('glass_anchor', 'glass2_anchor'),
                                     ('frame_position', 'frame2_position')):
                        params[dst] = params.get(src)
                    if params.get('glazing2_type', 'none') != 'none':
                        st.caption("Стекло доп. створки — как основное: "
                                   f"{_PP_GLAZING_LABELS.get(params['glazing2_type'], params['glazing2_type'])}")
                else:
                    _ppw_glaze_fields(params, 'glazing2_type', 'glass2_width', 'glass2_height',
                                      'glazing2_qty', 'frame2', 'glass2_anchor', 'frame2_position',
                                      'calc_glazing2')
    else:
        with st.container(border=True):
            st.subheader("🪟 Остекление полотна")
            _ppw_glaze_fields(params, 'glazing_type', 'glass_width', 'glass_height', 'glazing_qty',
                              'frame', 'glass_anchor', 'frame_position', 'calc_glazing')

    with st.container(border=True):
        st.subheader("Фрамуга над дверью")
        st.caption("В схеме файла отдельного листа нет — оставлено, т.к. учитывается в расчёте.")
        framuga_options = list(calc.FRAMUGI.keys())
        params['framuga_type'] = st.selectbox(
            "Тип фрамуги", framuga_options, index=_idx(framuga_options, params['framuga_type']),
            format_func=lambda x: {
                'none': '❌ Нет', 'deaf_up_to_06': 'Глухая до 0.6м²',
                'deaf_nonstand': 'Глухая нестандарт',
                'with_glass': 'Со стеклом', 'with_vent': 'С вент. решёткой',
            }.get(x, x),
            help="Глухая до 0.6м² — 7100₽/шт · нестандарт — 7100₽/м² · со стеклом — "
                 "7100₽/м² + стекло · с вент. решёткой — 15500₽/м²")
        if params['framuga_type'] not in ['none', 'deaf_up_to_06']:
            fc1, fc2 = st.columns(2)
            with fc1:
                params['framuga_width_mm'] = st.number_input(
                    "Ширина фрамуги, мм", 0, 3000, params.get('framuga_width_mm', 0), step=10,
                    key="calc_framuga_width_mm")
            with fc2:
                params['framuga_height_mm'] = st.number_input(
                    "Высота фрамуги, мм", 0, 1500, params.get('framuga_height_mm', 0), step=10,
                    key="calc_framuga_height_mm")
            params['framuga_area'] = round(
                (params['framuga_width_mm'] / 1000) * (params['framuga_height_mm'] / 1000), 3)
            if params['framuga_width_mm'] > 0 and params['framuga_height_mm'] > 0:
                st.caption(f"📐 Площадь фрамуги: **{params['framuga_area']} м²**")
            if params['framuga_type'] == 'with_glass':
                _render_framuga_glass_price(params)


# Базовая комплектация (лист X-4 «БАЗА»): (ключ, подпись). На цену не влияет —
# идёт в наряд-заказ. Все включены по умолчанию; снятая галочка = позиции нет,
# и в наряде она попадёт в строку «НЕ входит». Хранится в params['base_items']
# как {ключ: bool}; отсутствие ключа = включено (старые записи не мигрируем).
_PP_BASE_ITEMS = [
    ('uteplitel', 'Утеплитель'),
    ('uteplenie_korobki', 'Утепление коробки'),
    ('montaj_ushi', 'Монтажные уши'),
    ('zaklepki', 'Вытяжные заклёпки (полотно и короб)'),
    ('protivosjem', 'Противосъёмы'),
    ('otvetnaya_planka', 'Ответная планка из нержавеющей стали'),
    # 2026-10-29 — решение пользователя (сверка с реальным нарядом): «анкерные
    # отверстия = заглушки» — в реальном производстве это один и тот же шаг
    # (отверстия сверлятся под заглушки), отдельной галочки «Анкерные
    # отверстия» в наряде нет своей строки — раньше она молча никуда не
    # писалась (мёртвый код в naryad_generator.get_auto_params). Объединено в
    # один пункт — «Заглушки анкерные» теперь также заполняет верхнюю строку
    # «Анк. отверстия» в наряде (см. naryad_generator.py).
    ('zaglushki_anker', 'Заглушки анкерные / анкерные отверстия'),
    ('kontur_polotno', 'Контур уплотнения — полотно'),
    ('kontur_korobka', 'Контур уплотнения — коробка'),
]

# Редактируемая характеристика под отдельными пунктами «База изделия» —
# решение пользователя 2026-10-24: «монтажные уши — поле размер 150
# (редактируемый), анкерные отверстия — кол-во редактируемое и так далее».
# Значения по умолчанию — из «Базовая комплектация» (Примеры ПП/КП_шаблон.xlsx):
# монтажные пластины L-150мм, анкерные отверстия/заглушки — 6шт, противосъём
# Ø-14мм, контуры уплотнения D-12×10 (полотно, ДПМ/ДТМ) / D-9×8 (короб). Чисто
# документационное — не влияет на себестоимость, идёт в наряд (см.
# naryad_generator._base_label_with_value).
_PP_BASE_ITEM_FIELDS = {
    'montaj_ushi': [('montaj_ushi_size_mm', 'Размер, мм', 'number', 150)],
    'zaglushki_anker': [('zaglushki_anker_qty', 'Кол-во, шт', 'number', 6)],
    'protivosjem': [('protivosjem_diameter_mm', 'Диаметр, мм', 'number', 14)],
    'kontur_polotno': [('kontur_polotno_profile', 'Профиль', 'text', 'D-12×10')],
    'kontur_korobka': [('kontur_korobka_profile', 'Профиль', 'text', 'D-9×8')],
    # 2026-10-29 — решение пользователя (сверка с реальным нарядом): у
    # «Вытяжных заклёпок» в наряде ДВЕ отдельные строки с разным кол-вом —
    # «Маляру» (заклёпки под покраску, до сборки) и «Сборщику» (финальная
    # установка) — раньше ни одна из двух ячеек в наряде не заполнялась
    # кодом вообще (шаблон просто нёс статичный текст «8 шт»/«2 шт» от
    # исходного примера, одинаковый для ЛЮБОЙ двери). Теперь редактируемые
    # поля, как и у других пунктов «База изделия» — дефолты 8/2 взяты из
    # присланного реального наряда (ДПМ1_EI60_2070_1070).
    'zaklepki': [
        ('zaklepki_malyar_qty', 'Кол-во у маляра, шт', 'number', 8),
        ('zaklepki_sborka_qty', 'Кол-во у сборщика, шт', 'number', 2),
    ],
}


def _ppw_screen_other(params):
    """Экран «Прочее (БАЗА)» — лист «Блок X-4»: базовая комплектация (галочки,
    все вкл. по умолчанию, в цену не входят — идут в наряд), вент. решётка,
    упаковка; у ДПМ EI60 — терморасширяющая лента и ШИЛЬДА. + короб/отбойник/
    лючки/доп.позиции (в схеме X-4 их нет, но движок считает). Отдельные
    галочки-«подготовки» (герконы/заземление/координатор и т.п.) убраны
    2026-10-25 — теперь через «➕ Доп. позиции» вручную."""
    is_fire = params['door_type'] in ('ei60', 'eis60')
    base_items = dict(params.get('base_items') or {})

    with st.container(border=True):
        st.subheader("🧱 База изделия")
        st.caption("Входит по умолчанию, в цену не влияет, идёт в наряд")
        st.caption("Галочка снята — позиции нет вообще. Под пунктами с характеристикой из "
                   "«Базовой комплектации» — редактируемое поле (решение пользователя 2026-10-24).")
        bc1, bc2 = st.columns(2)
        for i, (key, label) in enumerate(_PP_BASE_ITEMS):
            with (bc1 if i % 2 == 0 else bc2):
                base_items[key] = st.checkbox(label, value=base_items.get(key, True),
                                              key=f"calc_base_{key}")
                fields = _PP_BASE_ITEM_FIELDS.get(key) or []
                if base_items[key]:
                    for fkey, flabel, ftype, fdefault in fields:
                        if ftype == 'number':
                            params[fkey] = st.number_input(
                                flabel, min_value=0, value=int(params.get(fkey, fdefault) or fdefault),
                                key=f"calc_{fkey}")
                        else:
                            params[fkey] = st.text_input(
                                flabel, value=params.get(fkey, fdefault), key=f"calc_{fkey}")
        if is_fire:
            base_items['termo_lenta'] = st.checkbox(
                "Терморасширяющая лента (EI60/EIS60)", value=base_items.get('termo_lenta', True),
                key="calc_base_termo_lenta")
            st.caption("🏷 ШИЛЬДА — номер присваивается при выпуске: «Производство» → «Реестр шильд»")
        params['base_items'] = base_items

    with st.container(border=True):
        st.subheader("🔲 Вент. решётка")
        params['vent_grilles'] = st.number_input(
            "Вент. решётки, шт.", 0, 10, params['vent_grilles'],
            help="2000₽/шт (станд) или 8100₽/м² (нестанд)", key="calc_vent_grilles")
        if params['vent_grilles'] > 0:
            vent_type_options = ['vent_standart', 'vent_nonstand']
            params['vent_grille_type'] = st.selectbox(
                "Тип вент. решётки", vent_type_options,
                index=_idx(vent_type_options, params.get('vent_grille_type', 'vent_standart')),
                format_func=lambda x: "Стандартная (200×600/300×600)" if x == 'vent_standart'
                else "Нестандартный размер",
                help="Стандартная — 2000₽/шт · Нестандартный размер — 8100₽/м²",
                key="calc_vent_grille_type")
            vc1, vc2, vc3 = st.columns(3)
            if params['vent_grille_type'] == 'vent_nonstand':
                with vc1:
                    params['vent_width_mm'] = st.number_input(
                        "Ширина, мм", 100, 2000, params.get('vent_width_mm') or 300, step=10,
                        key="calc_vent_width_mm")
                with vc2:
                    params['vent_height_mm'] = st.number_input(
                        "Высота, мм", 100, 2000, params.get('vent_height_mm') or 600, step=10,
                        key="calc_vent_height_mm")
            with vc3:
                anchor_opts = list(_PP_ANCHOR_LABELS.keys())
                params['vent_anchor'] = st.selectbox(
                    "Привязка", anchor_opts, index=_idx(anchor_opts, params.get('vent_anchor', 'bottom')),
                    format_func=lambda x: _PP_ANCHOR_LABELS[x], key="calc_vent_anchor")

    # Экран «🛠 Подготовки» (Под герконы/Болт заземления/Уши под навесной
    # замок/Координатор закрывания) убран целиком 2026-10-25 — решение
    # пользователя: такие позиции теперь добавляются вручную через «➕ Доп.
    # позиции» (см. ниже, _render_custom_extras) вместо отдельных галочек с
    # фиксированной ценой. params['prep_gerkon']/['prep_grounding']/
    # ['prep_hanging_lock']/['prep_coordinator'] больше не проставляются
    # мастером (остаются в DEFAULT_CALC_PARAMS — читает legacy, см. ниже), и
    # их ветки в calculate_cost() удалены — не считаем дважды, если у старой
    # записи эти флаги остались True.
    with st.container(border=True):
        st.subheader("📦 Короб, упаковка, отбойник")
        st.caption("В схеме X-4 нет — учитывается в расчёте")
        b1, b2 = st.columns(2)
        with b1:
            params['disassemblable_box'] = st.checkbox("Разборная коробка", help="+3000₽",
                                                       value=params['disassemblable_box'],
                                                       key="calc_disassemblable_box")
            params['extended_box'] = st.checkbox("Расширенная коробка", help="+500₽ (1-пол.) / +1000₽ (2-пол.)",
                                                 value=params['extended_box'], key="calc_extended_box")
            params['stainless_threshold'] = st.checkbox(
                "Накладка на порог нерж.", help="+1100₽ (1-пол.) / +2600₽ (2-пол.)",
                value=params['stainless_threshold'], key="calc_stainless_threshold")
        with b2:
            params['nonstand_packaging'] = st.checkbox("Упаковка негабарита", help="+500₽",
                                                       value=params['nonstand_packaging'],
                                                       key="calc_nonstand_packaging")
            params['stretch_film'] = st.checkbox("Стретч-плёнка", help="+200₽ (1-пол.) / +400₽ (2-пол.)",
                                                 value=params['stretch_film'], key="calc_stretch_film")
        # Лючки в полотне — решение пользователя 2026-10-24: только технические
        # двери (на противопожарных лючок нарушает целостность EI60/EIS60).
        if is_fire:
            params['leaf_lukes'] = 0
        else:
            params['leaf_lukes'] = st.number_input("Лючки в полотне, шт.", 0, 10, params['leaf_lukes'],
                                                   help="6100₽/шт", key="calc_leaf_lukes")
        # Отбойник — опции только под реальное кол-во полотен (решение
        # пользователя 2026-10-24: «та же история», что и у порога).
        bumper_options = calc.bumper_options_for(params['panels'])
        params['bumper'] = st.selectbox(
            "Отбойник (нержавейка)", bumper_options, index=_idx(bumper_options, params['bumper']),
            format_func=lambda x: {
                'none': 'Нет', '1side_h300': '1 сторона, h≤300мм',
                '2side_h300': '2 стороны, h≤300мм',
                '2leaf_h300': '2 створки, h≤300мм',
                '2leaf_2side_h300': '2 створки с 2 сторон',
            }.get(x, x),
            help="1 сторона +1500₽ · 2 стороны +3000₽ · 2 створки +3000₽ · "
                 "2 створки с 2 сторон +6000₽")

# ============================================================================
# КАЛЬКУЛЯТОР ПП — СТАРАЯ ОДНОСТРАНИЧНАЯ ФОРМА (запасной выход, ?legacy=1).
# Новый пошаговый мастер — calculator_page() ниже. Тело этой функции оставлено
# без изменений намеренно: если в мастере что-то сломается, ?legacy=1 в адресе
# открывает проверенную версию. Когда мастер устоится — эту функцию можно удалить.
# ============================================================================
def calculator_page_legacy():
    st.title("🚪 Калькулятор противопожарной двери")
    _calc_help_popover('pp')

    if 'calc_params' not in st.session_state:
        st.session_state.calc_params = DEFAULT_CALC_PARAMS.copy()
    params = st.session_state.calc_params

    # Постоянный каталог нестандартной фурнитуры из админки — применяется перед
    # каждым рендером страницы, идемпотентно (см. calculator.py: sync_custom_pp_hardware).
    custom_pp_hw = db.get_custom_hardware()
    calc.sync_custom_pp_hardware(custom_pp_hw)
    custom_pp_hw_by_id = {it['id']: it for it in custom_pp_hw}

    params['custom_name'] = st.text_input(
        "Название двери (необязательно)", value=params.get('custom_name', ''),
        key="calc_custom_name", placeholder="Например: Дверь склад №3",
        help="Если оставить пустым — используется автоназвание по параметрам. "
             "Сохраняется в историю расчётов и переносится в КП.")

    edit_idx = st.session_state.get('kp_edit_index')
    if edit_idx is not None:
        c_edit_info, c_edit_cancel = st.columns([5, 1])
        with c_edit_info:
            st.info(f"✏️ Редактируется позиция №{edit_idx + 1} текущего КП — пересчитайте и нажмите "
                    f"«💾 Сохранить изменения в позиции» ниже, чтобы заменить её.")
        with c_edit_cancel:
            if st.button("✖ Отменить", use_container_width=True):
                st.session_state.pop('kp_edit_index', None)
                st.session_state.pop('kp_inline_edit_idx', None)
                st.rerun()

    c_title, c_reset = st.columns([5, 1])
    with c_title:
        st.caption("Калькулятор всегда считает по формуле; базу «полотна» можно взять из прайса — см. ниже.")
    with c_reset:
        if st.button("🆕 Сброс", use_container_width=True, help="Вернуть все параметры к значениям по умолчанию"):
            st.session_state.calc_params = DEFAULT_CALC_PARAMS.copy()
            st.session_state.pop('last_result', None)
            st.session_state.pop('kp_edit_index', None)
            st.session_state.pop('kp_inline_edit_idx', None)
            st.rerun()

    col_form, col_result = st.columns([3, 2])

    # ========================================================================
    # ЛЕВАЯ КОЛОНКА: ВСЕ ПАРАМЕТРЫ — плотной сеткой карточек, без вкладок
    # ========================================================================
    with col_form:

        # --- Тип и размер (+ быстрый выбор позиции из прайса) ---
        with st.container(border=True):
            st.subheader("📐 Конструкция")

            positions = get_price_list_positions()
            c_pick, c_pick_btn = st.columns([4, 1])
            with c_pick:
                picked_label = st.selectbox(
                    "Быстрый выбор из прайса НГ-ГРУПП",
                    ["— вручную —"] + [p['label'] for p in positions],
                    label_visibility="collapsed"
                )
            with c_pick_btn:
                if st.button("Подставить", use_container_width=True,
                             disabled=(picked_label == "— вручную —"),
                             help="Заполнит тип, полотна и размер по выбранной позиции прайса — "
                                  "фурнитуру, остекление и остальное донастраиваете ниже как обычно"):
                    pos = next(p for p in positions if p['label'] == picked_label)
                    params['door_type'] = pos['door_type']
                    params['panels'] = pos['panels']
                    params['width'] = pos['width']
                    params['height'] = pos['height']
                    st.session_state.calc_params = params
                    st.rerun()

            c1, c2, c3 = st.columns(3)
            with c1:
                door_type_options = ['ei60', 'eis60', 'tech_insulated', 'tech_single', 'tech_double']
                params['door_type'] = st.selectbox(
                    "Тип конструкции",
                    door_type_options,
                    index=_idx(door_type_options, params['door_type']),
                    format_func=lambda x: {
                        'ei60': '🔥 EI-60',
                        'eis60': '💨 EIS-60',
                        'tech_insulated': '🛡 Тех. утеплённая',
                        'tech_single': '📋 Тех. 1-лист.',
                        'tech_double': '📋 Тех. 2-пол.',
                    }[x]
                )
                # tech_single — однолистовая, полости под утеплитель нет вообще;
                # tech_insulated — всегда ДТМ 90кг/м³, без выбора. Оба принудительно
                # проставляются в calculate_cost()/get_auto_params() независимо от
                # того, что тут выбрано, но раз выбора реально нет — честнее
                # отключить сам селектор, а не молча игнорировать его значение.
                if params['door_type'] == 'tech_single':
                    params['minplita_type'] = 'none'
                    st.selectbox("Наполнитель", ['none'], format_func=lambda x: '❌ Без наполнителя (однолистовая)',
                                 disabled=True)
                elif params['door_type'] == 'tech_insulated':
                    params['minplita_type'] = 'dtm'
                    st.selectbox("Наполнитель", ['dtm'], format_func=lambda x: '🧱 Минплита, 90 кг/м³ (всегда)',
                                 disabled=True)
                else:
                    minplita_options = ['dpm', 'dtm', 'none']
                    params['minplita_type'] = st.selectbox(
                        "Наполнитель",
                        minplita_options,
                        index=_idx(minplita_options, params['minplita_type']),
                        format_func=lambda x: {
                            'dpm': '🧱 Минплита, 125 кг/м³',
                            'dtm': '🧱 Минплита, 90 кг/м³',
                            'none': '❌ Без наполнителя',
                        }[x]
                    )
            with c2:
                # min_value=0 — 2026-10-25: в мастере width/height теперь могут
                # прийти 0 (сентинел «не заполнено» до первого ввода) — не крашим
                # виджет, если params скопированы из общего DEFAULT_CALC_PARAMS.
                params['width'] = st.number_input("Ширина, мм", 0, 2500, params['width'], step=10,
                                                  help="Размер по коробке", key="calc_width")
                params['height'] = st.number_input("Высота, мм", 0, 2800, params['height'], step=10,
                                                   help="Размер по коробке", key="calc_height")
            with c3:
                panels_options = [1, 2]
                params['panels'] = st.radio("Полотна", panels_options, horizontal=True,
                                             index=_idx(panels_options, params['panels']),
                                             format_func=lambda x: f"{x}п.")
                params['metal_thickness'] = st.selectbox(
                    "Металл, мм", calc.METAL_THICKNESS_OPTIONS,
                    index=_idx(calc.METAL_THICKNESS_OPTIONS, params['metal_thickness'], 1),
                    help="Для 1.0/1.4/1.5мм надбавка (или скидка — для 1.0мм) справа подставится "
                         "автоматически. Вес готового изделия считается только для 1.2/1.4мм (есть данные).",
                    key="calc_metal_thickness"
                )

            if params['door_type'] in ('ei60', 'eis60'):
                st.caption("Расход металла — по подробной таблице ПП-60 (наличник/толщина полотна/"
                           "ширина рабочей створки меняют кол-во листов)")
                c2, c3 = st.columns(2)
                with c2:
                    if params['panels'] == 1:
                        depth_options = [63, 53]
                        params['leaf_depth'] = st.selectbox(
                            "Толщина полотна, мм", depth_options,
                            index=_idx(depth_options, params['leaf_depth'], 0),
                            disabled=params['with_nalichnik'],
                            help="53мм — только без наличника; с наличником данные только для 63мм")
                    else:
                        params['leaf_depth'] = 63
                        st.caption("Толщина полотна: 63мм (для двупольных данных по 53мм нет)")
                with c3:
                    if params['panels'] == 2 and params['with_nalichnik']:
                        leaf_w_options = [900, 1020]
                        params['active_leaf_width'] = st.radio(
                            "Ширина рабочей створки, мм", leaf_w_options, horizontal=True,
                            index=_idx(leaf_w_options, params['active_leaf_width'], 0))
                    else:
                        params['active_leaf_width'] = 900

            # Автоподстановка должна срабатывать заново КАЖДЫЙ раз, когда меняются
            # толщина/полотна/ширина — а не только один раз при params['metal_surcharge']
            # is None (иначе после первой установки автоподстановка переставала
            # работать при смене толщины, хотя подпись обещает "подставится
            # автоматически" — это и была жалоба "надбавка не считается").
            # 'metal_surcharge' not in params — не только смена толщины/полотен/ширины,
            # но и случай, когда params ЦЕЛИКОМ подменили (открыли позицию на
            # редактирование через ✏️), а _prev_metal_surcharge_key в сессии совпал
            # со старым значением по совпадению — тогда блок ниже не сработал бы,
            # и params['metal_surcharge'] отсутствовал бы вовсе (KeyError на
            # value=int(params['metal_surcharge']) ниже). Обнаружено 2026-08-10 при
            # повторном открытии инлайн-редактора одной и той же позиции.
            _surcharge_key = (params['metal_thickness'], params['panels'], params['width'] > 1500)
            if (st.session_state.get('_prev_metal_surcharge_key') != _surcharge_key
                    or 'metal_surcharge' not in params):
                st.session_state['_prev_metal_surcharge_key'] = _surcharge_key
                if params['metal_thickness'] in calc.METAL_SURCHARGES:
                    _t = calc.METAL_SURCHARGES[params['metal_thickness']]
                    params['metal_surcharge'] = (_t['2p_wide'] if (params['panels'] == 2 and params['width'] > 1500)
                                                  else _t['2p'] if params['panels'] == 2 else _t['1p'])
                else:
                    params['metal_surcharge'] = 0
                # виджет ниже создан с явным key= — раз он уже когда-то отрисовался,
                # Streamlit игнорирует наш value= и показывает СВОЁ сохранённое
                # состояние по этому key; чтобы автоподстановка реально была видна,
                # надо перезаписать именно session_state[key], а не только params
                st.session_state['calc_metal_surcharge'] = int(params['metal_surcharge'])
            params['metal_surcharge'] = st.number_input(
                "Надбавка за металл, ₽", min_value=-10000, step=100,
                help="Автоподстановка для 1.0/1.4/1.5мм (1.0мм — скидка, число отрицательное) — "
                     "для другой толщины впишите сумму сами",
                key="calc_metal_surcharge"
            )
            params['galvanized_steel'] = st.checkbox(
                "🔩 Оцинкованная сталь", value=params.get('galvanized_steel', False),
                help="Ставка «Оцинковка» из прайса НГ-ГРУПП (₽/м², одна на всю категорию "
                     "двери, без разбивки по размеру) — учитывается ТОЛЬКО при базе «Прайс "
                     "НГ-ГРУПП».",
                key="calc_galvanized_steel"
            )

            if params['panels'] == 2:
                c1, c2, c3 = st.columns(3)
            else:
                c1, c2 = st.columns(2)
            with c1:
                opening_options = ['outer', 'inner']
                params['opening'] = st.radio(
                    "Открывание",
                    opening_options,
                    index=_idx(opening_options, params['opening']),
                    format_func=lambda x: '🚪 Наружное' if x == 'outer' else '🚪 Внутр. (+300/500₽)',
                    horizontal=True
                )
            with c2:
                side_options = ['right', 'left']
                params['opening_side'] = st.radio(
                    "Сторона",
                    side_options,
                    index=_idx(side_options, params['opening_side']),
                    format_func=lambda x: '➡️ Правая' if x == 'right' else '⬅️ Левая',
                    horizontal=True
                )
            if params['panels'] == 2:
                with c3:
                    # min_value=0 — 2026-10-25: мастер может прислать 0
                    # (сентинел «не заполнено») через общий DEFAULT_CALC_PARAMS.
                    params['working_leaf_width'] = st.number_input(
                        "Ширина раб. створки, мм", 0, 2000, params['working_leaf_width'], step=10,
                        help="Ширина активного (рабочего) полотна — идёт в КП и наряд-заказ",
                        key="calc_working_leaf_width"
                    )

        # --- Наличник и порог (вынесены в отдельную карточку — логически один
        # узел "проём/обрамление", раньше были разнесены по разным карточкам) ---
        with st.container(border=True):
            st.markdown("**🚪 Наличник и порог**")

            # Наличник — по умолчанию стоит на ВСЕХ типах дверей (стандарт — 3
            # стороны: замковая/верхняя/петлевая; нижний, у порога — опция), но
            # по желанию убирается целиком на любом типе двери, не только
            # ei60/eis60. Способ монтажа (ОБН стандарт/на притворе, в наряде) —
            # НЕ отдельный выбор, а определяется автоматически: на притворе —
            # при внутреннем открывании, иначе стандарт.
            cw1, cw2 = st.columns([1, 3])
            with cw1:
                params['with_nalichnik'] = st.checkbox(
                    "С наличником", value=params['with_nalichnik'], key="calc_with_nalichnik")
            with cw2:
                params['has_nizhnik'] = st.checkbox(
                    "Нижний наличник (у порога)", value=params.get('has_nizhnik', True),
                    disabled=not params['with_nalichnik'], key="calc_has_nizhnik")
            c4a, c4b, c4c, c4d = st.columns(4)
            nalichnik_disabled = not params['with_nalichnik']
            # min_value=0 — 2026-10-25: мастер теперь может прислать 0
            # (сентинел «не заполнено») через общий DEFAULT_CALC_PARAMS.
            with c4a:
                params['nalichnik_width_zamkovaya'] = st.number_input(
                    "Замковая, мм", 0, 100, params.get('nalichnik_width_zamkovaya', 60), step=5,
                    disabled=nalichnik_disabled, key="calc_nalichnik_width_zamkovaya")
            with c4b:
                params['nalichnik_width_verhniy'] = st.number_input(
                    "Верхний, мм", 0, 100, params.get('nalichnik_width_verhniy', 60), step=5,
                    disabled=nalichnik_disabled, key="calc_nalichnik_width_verhniy")
            with c4c:
                params['nalichnik_width_petlevaya'] = st.number_input(
                    "Петлевая, мм", 0, 100, params.get('nalichnik_width_petlevaya', 60), step=5,
                    disabled=nalichnik_disabled, key="calc_nalichnik_width_petlevaya")
            with c4d:
                params['nalichnik_width_nizhniy'] = st.number_input(
                    "Нижний, мм", 0, 100, params.get('nalichnik_width_nizhniy', 60), step=5,
                    disabled=nalichnik_disabled or not params.get('has_nizhnik', True),
                    key="calc_nalichnik_width_nizhniy")

            # 2026-10-28: «Порог»/«Профиль порога» слиты в один список (решение
            # пользователя, см. тот же мерж в мастере ПП выше).
            threshold_options = list(calc.THRESHOLDS.keys())
            params['threshold'] = st.selectbox(
                "Порог",
                threshold_options,
                index=_idx(threshold_options, params['threshold'], 0),
                format_func=lambda x: calc.THRESHOLD_LABELS.get(x, x),
                help="Стандартный/Низкий/Транспортировочная полоса/Порог 14мм — обычный "
                     "порог, 0₽. Авто выпадающий +1400₽ (ворота +5000₽). Подготовка +300/600₽.",
                key="calc_threshold_legacy"
            )
            # ОБН (= обналичник = способ монтажа наличника, "стандарт" или
            # "на притворе") — НЕ отдельный выбор: на притворе — при
            # внутреннем открывании, иначе стандарт; без наличника — "без ОБН".
            # Полностью определяется params['opening']/['with_nalichnik'],
            # см. naryad_generator.py.

        row1_c1, row1_c2 = st.columns(2)

        # --- Фурнитура ---
        with row1_c1:
            with st.container(border=True):
                st.markdown("**🔐 Фурнитура**")
                
                # Переключатель на 1 или 2 стороны для фурнитуры (ручки/накладки)
                hw_sides_options = [1, 2]
                params['hardware_sides'] = st.radio(
                    "Стороны фурнитуры",
                    hw_sides_options,
                    index=0 if params.get('hardware_sides', 1) == 1 else 1,
                    format_func=lambda x: "1 сторона" if x == 1 else "2 стороны (×2 цена ручки)",
                    horizontal=True,
                    key="calc_hardware_sides"
                )

                c1, c2 = st.columns(2)
                with c1:
                    handle_options = list(calc.HANDLES.keys())
                    params['handle'] = st.selectbox(
                        "Ручка",
                        handle_options,
                        index=_idx(handle_options, params['handle']),
                        format_func=lambda x: _pp_hw_label(x, calc.HANDLE_LABELS, custom_pp_hw_by_id)
                    )
                    closer_options = list(calc.CLOSERS.keys())
                    params['closer'] = st.selectbox(
                        "Доводчик",
                        closer_options,
                        index=_idx(closer_options, params['closer']),
                        format_func=lambda x: _pp_hw_label(x, calc.CLOSER_LABELS, custom_pp_hw_by_id)
                    )
                    params['extra_hinges'] = st.number_input("Доп. петли, шт.", 0, 10, params['extra_hinges'],
                                                              help="150₽/шт", key="calc_extra_hinges")
                with c2:
                    lock_options = list(calc.LOCKS.keys())
                    params['lock'] = st.selectbox(
                        "Замок",
                        lock_options,
                        index=_idx(lock_options, params['lock']),
                        format_func=lambda x: _pp_hw_label(x, calc.LOCK_LABELS, custom_pp_hw_by_id)
                    )
                    params['no_cylinder'] = st.checkbox(
                        "Без цилиндра (-100₽)",
                        value=params.get('no_cylinder', False),
                        key="calc_no_cylinder"
                    )
                    params['vent_grilles'] = st.number_input("Вент. решётки, шт.", 0, 10, params['vent_grilles'],
                                                              help="2000₽/шт (станд) или 8100₽/м² (нестанд)", key="calc_vent_grilles")
                    if params['vent_grilles'] > 0:
                        vent_type_options = ['vent_standart', 'vent_nonstand']
                        params['vent_grille_type'] = st.selectbox(
                            "Тип вент. решётки",
                            vent_type_options,
                            index=_idx(vent_type_options, params.get('vent_grille_type', 'vent_standart')),
                            format_func=lambda x: "Стандартная (200×600/300×600 - 2000₽)" if x == 'vent_standart' else "Нестандартный размер (8100 ₽/м²)",
                            key="calc_vent_grille_type"
                        )
                        if params['vent_grille_type'] == 'vent_nonstand':
                            vw_c1, vw_c2 = st.columns(2)
                            with vw_c1:
                                params['vent_width_mm'] = st.number_input("Ширина решётки, мм", 100, 2000, params.get('vent_width_mm') or 300, step=10, key="calc_vent_width_mm")
                            with vw_c2:
                                params['vent_height_mm'] = st.number_input("Высота решётки, мм", 100, 2000, params.get('vent_height_mm') or 600, step=10, key="calc_vent_height_mm")

                params['leaf_lukes'] = st.number_input("Лючки в полотне, шт.", 0, 10, params['leaf_lukes'],
                                                        help="6100₽/шт", key="calc_leaf_lukes")

                c1, c2, c3 = st.columns(3)
                with c1:
                    params['additional_lock'] = st.checkbox(
                        f"Доп. замок (+{calc.get_additional_lock_price():.0f}₽)",
                        value=params['additional_lock'])
                with c2:
                    params['standalone_cylinder'] = st.checkbox(
                        f"Цилиндр отдельно (+{calc.get_standalone_cylinder_price():.0f}₽)",
                        value=params['standalone_cylinder'])
                with c3:
                    params['anti_vandal_frame'] = st.checkbox(
                        f"Антивандальная рамка (+{calc.get_anti_vandal_frame_price():.0f}₽)",
                        value=params['anti_vandal_frame'])

        # --- Остекление и фрамуга ---
        with row1_c2:
            with st.container(border=True):
                st.markdown("**🪟 Остекление и фрамуга**")
                glazing_options = ['none'] + list(calc.GLAZING_PP.keys())[1:] + list(calc.GLAZING_TECH.keys())[1:]
                params['glazing_type'] = st.selectbox(
                    "Тип стеклопакета",
                    glazing_options,
                    index=_idx(glazing_options, params['glazing_type']),
                    format_func=lambda x: {
                        'none': '❌ Без остекления',
                        'pp_small_300x400': 'ПП малое 300×400 — 3500₽/шт',
                        'pp_small_600x400': 'ПП малое 600×400 — 5000₽/шт',
                        'pp_sm3_24': 'ПП СМ3 (24мм) — 13600₽/м²',
                        'pp_sm3_26': 'ПП СМ3 (26мм) — 15000₽/м²',
                        'pp_sm4_26': 'ПП СМ4 закал. (26мм) — 16600₽/м²',
                        'pp_sm4_26_ei60': 'ПП СМ4 закал. EI-60 (26мм) — 18000₽/м²',
                        'pp_round_d400': 'ПП круглое D≤400мм — 7000₽/шт',
                        'tech_small_300x400': 'Тех. малое 300×400 — 3000₽/шт',
                        'tech_small_600x400': 'Тех. малое 600×400 — 3500₽/шт',
                        'tech_nonstand_24': 'Тех. нестандарт (24мм) — 4500₽/м²',
                        'tech_zak_24': 'Тех. закалённое (24мм) — 7400₽/м²',
                        'tech_tripleks_24_33': 'Тех. триплекс 3/3/12/3/3 — 8500₽/м²',
                        'tech_tripleks_24_44': 'Тех. триплекс 4/4/8/4/4 — 10200₽/м²',
                        'tech_tripleks_32': 'Тех. триплекс (32мм) — 16600₽/м²',
                    }.get(x, x)
                )

                if params['glazing_type'] != 'none':
                    is_per_m2 = params['glazing_type'] not in [
                        'pp_small_300x400', 'pp_small_600x400', 'pp_round_d400',
                        'tech_small_300x400', 'tech_small_600x400'
                    ]
                    if not is_per_m2:
                        params['glazing_qty'] = st.number_input("Количество, шт.", 1, 10, params['glazing_qty'],
                                                                 key="calc_glazing_qty")
                    else:
                        gc1, gc2 = st.columns(2)
                        with gc1:
                            params['glass_width'] = st.number_input("Ширина стекла (видимая), мм", 0, 2000,
                                                                    params['glass_width'], step=10,
                                                                    help="+30мм к ширине для заказа (тех. зазор)",
                                                                    key="calc_glass_width")
                        with gc2:
                            params['glass_height'] = st.number_input("Высота стекла (видимая), мм", 0, 3000,
                                                                     params['glass_height'], step=10,
                                                                     key="calc_glass_height")
                        if params['glass_width'] > 0 and params['glass_height'] > 0:
                            glass_info = calc.calculate_glass_order_size(params['glass_width'], params['glass_height'])
                            st.caption(f"📦 Для заказа: **{glass_info['order_w']}×{glass_info['order_h']} мм**, "
                                       f"площадь **{glass_info['order_area_m2']} м²**")

                frame_options = list(calc.FRAMES.keys())
                params['frame'] = st.selectbox(
                    "Доп. рамка к стеклу",
                    frame_options,
                    index=_idx(frame_options, params['frame']),
                    format_func=lambda x: {
                        'none': 'Нет',
                        'simple_no_zinc': 'Простая без цинка (+1500₽)',
                        'simple_zinc': 'Простая оцинк. (+2200₽)',
                        'volume_no_zinc': 'Объёмная без цинка (+1500₽)',
                        'volume_zinc': 'Объёмная оцинк. (+2200₽)',
                        'round_no_zinc': 'Круглая без цинка (+3200₽)',
                        'round_zinc': 'Круглая оцинк. (+5200₽)',
                        'glass_no_zinc': 'На стекло без цинка (+1200₽)',
                        'glass_zinc': 'На стекло оцинк. (+2000₽)',
                        'stainless': 'Обрамление нерж. (+5000₽)',
                    }.get(x, x)
                )

                st.markdown("**Фрамуга над дверью**")
                framuga_options = list(calc.FRAMUGI.keys())
                params['framuga_type'] = st.selectbox(
                    "Тип фрамуги",
                    framuga_options,
                    index=_idx(framuga_options, params['framuga_type']),
                    format_func=lambda x: {
                        'none': '❌ Нет',
                        'deaf_up_to_06': 'Глухая до 0.6м² — 7100₽/шт',
                        'deaf_nonstand': 'Глухая нестандарт — 7100₽/м²',
                        'with_glass': 'Со стеклом — 7100₽/м² + стекло',
                        'with_vent': 'С вент. решёткой — 15500₽/м²',
                    }.get(x, x),
                    label_visibility="collapsed"
                )
                if params['framuga_type'] not in ['none', 'deaf_up_to_06']:
                    fc1, fc2 = st.columns(2)
                    with fc1:
                        params['framuga_width_mm'] = st.number_input(
                            "Ширина фрамуги, мм", 0, 3000, params.get('framuga_width_mm', 0), step=10,
                            key="calc_framuga_width_mm"
                        )
                    with fc2:
                        params['framuga_height_mm'] = st.number_input(
                            "Высота фрамуги, мм", 0, 1500, params.get('framuga_height_mm', 0), step=10,
                            key="calc_framuga_height_mm"
                        )
                    params['framuga_area'] = round(
                        (params['framuga_width_mm'] / 1000) * (params['framuga_height_mm'] / 1000), 3
                    )
                    if params['framuga_width_mm'] > 0 and params['framuga_height_mm'] > 0:
                        st.caption(f"📐 Площадь фрамуги: **{params['framuga_area']} м²**")
                    if params['framuga_type'] == 'with_glass':
                        _render_framuga_glass_price(params, key_prefix='calc_alt')

        row2_c1, row2_c2 = st.columns(2)

        # --- Доп. опции ---
        with row2_c1:
            with st.container(border=True):
                st.markdown("**🛠 Доп. опции**")
                c1, c2 = st.columns(2)
                with c1:
                    bumper_options = list(calc.BUMPERS.keys())
                    params['bumper'] = st.selectbox(
                        "Отбойник (нержавейка)",
                        bumper_options,
                        index=_idx(bumper_options, params['bumper']),
                        format_func=lambda x: {
                            'none': 'Нет',
                            '1side_h300': '1 сторона, h≤300мм (+1500₽)',
                            '2side_h300': '2 стороны, h≤300мм (+3000₽)',
                            '2leaf_h300': '2 створки, h≤300мм (+3000₽)',
                            '2leaf_2side_h300': '2 створки с 2 сторон (+6000₽)',
                        }.get(x, x)
                    )
                    params['dobor_mm'] = st.number_input("Ширина добора, мм", 0, 500, params['dobor_mm'],
                                                         help="25/30/35₽ (без цинка), 45/55/60₽ (оцинк.) за мм",
                                                         key="calc_dobor_mm")
                    if params['dobor_mm'] > 0:
                        params['dobor_zinc'] = st.checkbox("Оцинк. (+20₽/мм)")
                        params['dobor_nonstand'] = st.checkbox("Нестандарт (+10₽/мм)")
                    st.markdown("**Коробка**")
                    params['disassemblable_box'] = st.checkbox("Разборная коробка (+3000₽)",
                                                                value=params['disassemblable_box'])
                    params['extended_box'] = st.checkbox("Расширенная коробка (+500/1000₽)",
                                                          value=params['extended_box'])
                    params['stainless_threshold'] = st.checkbox("Накладка на порог нерж. (+1100/2600₽)",
                                                                 value=params['stainless_threshold'])
                with c2:
                    st.markdown("**Подготовки**")
                    params['prep_antipanik'] = st.checkbox("Под антипанику (+1000₽)", value=params['prep_antipanik'])
                    params['prep_domofon'] = st.checkbox("Под домофон (+1000₽)", value=params['prep_domofon'])
                    params['prep_skud'] = st.checkbox("Под СКУД (+1000₽)", value=params['prep_skud'])
                    params['prep_recessed_closer'] = st.checkbox("Под врезной доводчик (+1500₽)",
                                                                  value=params['prep_recessed_closer'])
                    params['prep_grounding'] = st.checkbox("Болт заземления (+200₽)", value=params['prep_grounding'])
                    params['prep_hanging_lock'] = st.checkbox("Уши под навесной замок (+200₽)",
                                                               value=params['prep_hanging_lock'])
                    params['prep_gerkon'] = st.checkbox("Подготовка под герконы (+600₽)",
                                                         value=params['prep_gerkon'])
                    if params['panels'] == 2:
                        params['prep_coordinator'] = st.checkbox("Координатор закрывания (+3000₽)",
                                                                  value=params['prep_coordinator'])
                    else:
                        params['prep_coordinator'] = False

        # --- Покраска и упаковка ---
        with row2_c2:
            with st.container(border=True):
                st.markdown("**🎨 Покраска и упаковка**")
                c1, c2 = st.columns(2)
                with c1:
                    paint_options = list(calc.PAINT_TYPES)
                    params['paint_type'] = st.selectbox(
                        "Тип покрытия",
                        paint_options,
                        index=_idx(paint_options, params['paint_type'], 0),
                        format_func=lambda x: calc.PAINT_TYPE_LABELS.get(x, x)
                    )
                    if params['paint_type'] == 'ral_custom':
                        params['custom_paint_price'] = st.number_input(
                            "Цена краски, ₽", min_value=0, value=int(params.get('custom_paint_price', 0)), step=100,
                            help="Фиксированная цена краски вместо процентной надбавки",
                            key="calc_custom_paint_price"
                        )
                    params['color_ral'] = st.text_input(
                        "RAL (код цвета, по умолчанию — если ниже ничего не разбито)",
                        value=params.get('color_ral', '7035'))
                    params['diff_colors'] = st.checkbox(
                        "Короб и полотно — разные цвета (+2500/3500₽)", value=params['diff_colors'],
                        help="Доплата за сложность покраски + расход краски считается отдельно "
                             "по площади короба и полотна (см. поля ниже).")
                with c2:
                    params['nonstand_packaging'] = st.checkbox("Упаковка негабарита (+500₽)",
                                                                value=params['nonstand_packaging'])
                    params['stretch_film'] = st.checkbox("Стретч-плёнка (+200/400₽)",
                                                          value=params['stretch_film'])

                if params['diff_colors']:
                    bc1, bc2 = st.columns(2)
                    with bc1:
                        params['box_ral'] = st.text_input(
                            "RAL короба", value=params.get('box_ral') or params.get('color_ral', '7035'),
                            key="pp_box_ral")
                    with bc2:
                        params['box_area_m2'] = st.number_input(
                            "Площадь короба, м²", min_value=0.0,
                            value=float(params.get('box_area_m2', 0.0)), step=0.05, key="pp_box_area_m2",
                            help="Остаток общей площади (ширина×высота) идёт на полотно. Расход "
                                 "краски считается отдельно по каждой площади.")
                    total_area_m2 = (params['width'] / 1000) * (params['height'] / 1000)
                    if params['box_area_m2'] > total_area_m2:
                        st.warning(f"⚠️ Площадь короба ({params['box_area_m2']:.2f} м²) больше общей "
                                   f"площади двери ({total_area_m2:.2f} м²) — на полотно останется 0.")

                params['diff_leaf_sides'] = st.checkbox(
                    "Полотно — наружная/внутренняя сторона разных цветов", value=params.get('diff_leaf_sides', False),
                    help="Расход краски на полотно делится ПОПОЛАМ между 2 RAL (себестоимость не растёт, "
                         "просто относится на 2 цвета) — площадь не удваивается.")
                if params['diff_leaf_sides']:
                    sc1, sc2 = st.columns(2)
                    with sc1:
                        params['leaf_outer_ral'] = st.text_input(
                            "RAL полотна (наружная сторона)",
                            value=params.get('leaf_outer_ral') or params.get('color_ral', '7035'),
                            key="pp_leaf_outer_ral")
                    with sc2:
                        params['leaf_inner_ral'] = st.text_input(
                            "RAL полотна (внутренняя сторона)",
                            value=params.get('leaf_inner_ral') or params.get('color_ral', '7035'),
                            key="pp_leaf_inner_ral")
                elif params['diff_colors']:
                    params['leaf_ral'] = st.text_input(
                        "RAL полотна", value=params.get('leaf_ral') or params.get('color_ral', '7035'),
                        key="pp_leaf_ral")

        with st.container(border=True):
            _render_custom_extras(params, 'calc_params')

    st.session_state.calc_params = params

    # ========================================================================
    # ПРАВАЯ КОЛОНКА: МАРЖА, РАСЧЁТ, РЕЗУЛЬТАТ — всегда на виду, без скролла
    # ========================================================================
    with col_result:
        if params.get('labor') is None:
            params['labor'] = calc.get_default_labor()
        if params.get('overhead') is None:
            params['overhead'] = calc.get_overhead()

        with st.container(border=True):
            st.caption("Правит любой пользователь — под конкретный просчёт")
            c1, c2 = st.columns(2)
            with c1:
                params['labor'] = st.number_input("🔧 Трудозатраты, ₽", min_value=0,
                                                   value=int(params['labor']), step=50, key="calc_labor")
            with c2:
                params['overhead'] = st.number_input("🏢 Накладные, ₽", min_value=0,
                                                      value=int(params['overhead']), step=100, key="calc_overhead")

        # --- Предпросмотр базы "полотна": расчёт калькулятора vs цена по прайсу ---
        _preview = calc.calculate_cost({**params, 'use_pricelist_base': False})
        calc_base = _preview['base_door_cost']
        price_base = _preview['base_price']
        base_options = [True, False]
        params['use_pricelist_base'] = st.radio(
            "База «полотна» (допы добавляются сверху в любом случае)",
            base_options,
            index=_idx(base_options, params['use_pricelist_base'], 0),
            format_func=lambda x: (f"💰 Прайс НГ-ГРУПП ({price_base:,} ₽)".replace(",", " ") if x
                                    else f"🧮 Расчёт калькулятора ({calc_base:,} ₽)".replace(",", " ")),
        )
        if params['galvanized_steel'] and not _preview['has_galvanized_rate']:
            st.warning("⚠️ Для этого типа/кол-ва полотен в прайсе нет отдельной ставки на "
                       "оцинковку — используется цена по обычной стали.")

        new_margin = st.slider(
            "💰 Маржа калькулятора, %", min_value=5, max_value=200,
            value=int(params['margin_percent'] * 100), step=1, key="calc_margin_percent",
            help="Начисляется ТОЛЬКО на себестоимость+накладные ручного расчёта. "
                 "При базе «Прайс НГ-ГРУПП» не применяется — прайсовая цена уже продажная."
        ) / 100
        params['margin_percent'] = new_margin

        new_extra_markup = st.slider(
            "➕ Доп. наценка на итог, %", min_value=0, max_value=30,
            value=int(params['extra_markup_percent'] * 100), step=1, key="calc_extra_markup_percent",
            help="Применяется ВСЕГДА поверх (базы полотна + допов), независимо от того, расчёт это "
                 "или прайс — допы (фурнитура/остекление/фрамуга и т.п.) сами по себе уже продажные "
                 "цены, эта наценка даёт возможность добавить сверху ещё, если нужно."
        ) / 100
        params['extra_markup_percent'] = new_extra_markup
        st.session_state.calc_params = params

        # 2026-10-29 — любое изменение параметров (не только маржи/наценки/
        # трудозатрат/накладных/базы/оцинковки) должно сразу пересчитывать
        # result — иначе «Добавить в КП» уносит СТАРУЮ цену, не учитывающую
        # более позднее изменение (напр. замок/доводчик, добавленные ПОСЛЕ
        # первого «Рассчитать», без повторного нажатия) — подтверждено
        # пользователем 2026-10-29 (жалоба «неправильная цена, как будто
        # замок не вошёл»). Сравниваем ВЕСЬ params (deepcopy при сохранении —
        # base_items/custom_extras мутируются на месте, shallow copy не
        # отличил бы «было/стало»).
        if ('last_result' in st.session_state and 'last_params' in st.session_state
                and params != st.session_state.last_params):
            result = calc.calculate_cost(params)
            st.session_state.last_result = result
            st.session_state.last_params = copy.deepcopy(params)
            st.rerun()

        if st.button("🔄 Рассчитать", type="primary", use_container_width=True):
            result = calc.calculate_cost(params)
            st.session_state.last_result = result
            st.session_state.last_params = copy.deepcopy(params)

        if 'last_result' in st.session_state:
            result = st.session_state.last_result

            c1, c2 = st.columns(2)
            c1.metric("📏 Площадь", f"{result['area_m2']} м²")
            c2.metric("💵 Себестоимость", f"{result['total_with_overhead']:,} ₽".replace(",", " "))
            c1.metric("💰 Цена клиенту", f"{result['selling_price']:,} ₽".replace(",", " "))
            c2.metric("📊 Маржа", f"{result['margin']:,} ₽".replace(",", " "),
                      delta=(f"{int(params['margin_percent']*100)}% калк."
                             + (f" + {int(params['extra_markup_percent']*100)}% наценка"
                                if params['extra_markup_percent'] else "")),
                      delta_color="off")
            c1.metric("⚖️ Вес изделия", f"{result['weight_kg']} кг" if result['weight_kg'] is not None
                      else "нет данных", help="Вес готового изделия (полотно+короб) — только для "
                      "толщин металла 1.2/1.4мм (есть данные), не для однолистовой технической.")

            _base_label = "прайс" if result['use_pricelist_base'] else "расчёт"
            st.caption(f"📋 База полотна: {_base_label} | Прайс НГ-ГРУПП: {result['base_price']:,} ₽ | "
                       f"Допы сверху: {result['addons_cost']:,} ₽".replace(",", " "))
            if result['use_pricelist_base']:
                st.caption("ℹ️ База из прайса — накладные и маржа калькулятора не начисляются "
                           "(уже заложены в прайсовую цену). Доп. наценка на итог, если задана, "
                           "применяется в любом случае.")

            with st.expander("📊 Структура себестоимости"):
                articles_data = []
                for name, data in result['articles'].items():
                    if data['sum'] > 0:
                        pct = data['sum'] / result['total_cost'] * 100 if result['total_cost'] > 0 else 0
                        articles_data.append({
                            'Статья': name,
                            'Сумма, ₽': data['sum'],
                            '% от с/с': f"{pct:.1f}%",
                            'Ед./кол.': data['unit']
                        })
                df = pd.DataFrame(articles_data)
                st.dataframe(df, use_container_width=True, hide_index=True)

            spec_buf = generate_door_spec_excel(
                params, result, "Противопожарная",
                size_label=f"{params.get('height', 0)}×{params.get('width', 0)}")
            spec_name_part = (params.get('custom_name') or '').strip() or (
                f"pp_{params.get('door_type', '')}_{params.get('width', 0)}x{params.get('height', 0)}")
            st.download_button(
                "📥 Скачать Excel (спецификация)", data=spec_buf,
                file_name=f"дверь_{spec_name_part}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True, key="pp_download_spec")

            st.markdown("**Что делаем дальше?**")
            c1, c2 = st.columns(2)
            with c1:
                if st.button("💾 Сохранить расчёт", use_container_width=True):
                    try:
                        calc_data = {**params, **result, 'calc_kind': 'pp'}
                        calc_id = db.save_calculation(st.session_state.user['id'], calc_data)
                        st.success(f"✅ Сохранён (ID: {calc_id})")
                    except Exception as e:
                        st.error(f"Ошибка: {e}")
            with c2:
                edit_idx = st.session_state.get('kp_edit_index')
                # calc_kind тоже нужно проверять (как уже сделано у входных/межкомнатных
                # ниже) — иначе ЛЮБОЙ "зависший" kp_edit_index (открыли на редактирование
                # позицию входной/межкомнатной двери и ушли, не сохранив) заставлял бы ПП
                # калькулятор считать, что он редактирует ЧУЖУЮ позицию — кнопка "Добавить
                # в КП" подменялась бы на "Сохранить изменения", и клик по ней молча
                # заменил бы чужую (входную/межкомнатную) позицию ПП-дверью. Подтверждено
                # пользователем 2026-07-28 ("перекидывает на ПП калькулятор").
                if (edit_idx is not None and 'kp_items' in st.session_state
                        and edit_idx < len(st.session_state.kp_items)
                        and st.session_state.kp_items[edit_idx].get('calc_kind', 'pp') == 'pp'):
                    if st.button("💾 Сохранить изменения в позиции", use_container_width=True, type="primary"):
                        item = {**params, **result}
                        item['calc_kind'] = 'pp'
                        item['quantity'] = st.session_state.kp_items[edit_idx].get('quantity', 1)
                        st.session_state.kp_items[edit_idx] = item
                        st.session_state.pop('kp_edit_index', None)
                        st.session_state.pop('kp_inline_edit_idx', None)
                        st.session_state.kp_flash_message = (
                            f"✅ Позиция №{edit_idx + 1} обновлена в текущем КП. "
                            f"⚠️ Это ещё не сохранено в базу — на странице «Коммерческое предложение» "
                            f"нажмите «💾 Сохранить черновик» (или «📥 Сформировать КП»), иначе наряд/паспорт "
                            f"и Excel-выгрузка будут брать старую версию позиции."
                        )
                        st.session_state._force_menu = (
                            "📁 Заказ" if st.session_state.get('order_detail_id') else "📄 Коммерческое предложение"
                        )
                        st.rerun()
                else:
                    if st.button("➕ Добавить в КП", use_container_width=True):
                        if 'kp_items' not in st.session_state:
                            st.session_state.kp_items = []
                        item = {**params, **result}
                        item['calc_kind'] = 'pp'
                        item['quantity'] = 1
                        st.session_state.kp_items.append(item)
                        st.session_state.kp_flash_message = f"✅ В КП (позиций: {len(st.session_state.kp_items)})"
                        _kp_post_add_dialog(params_key='calc_params', order_mode=bool(st.session_state.get('order_detail_id')))

            c1, c2 = st.columns(2)
            with c1:
                if st.button("🏭 Сформировать наряд", use_container_width=True):
                    st.session_state.naryad_source = {'params': params.copy(), 'result': result}
                    st.success("✅ Передано в «Наряд-заказ»")
            with c2:
                if st.button("🗑 Сбросить результат", use_container_width=True):
                    if 'last_result' in st.session_state:
                        del st.session_state.last_result
                    st.rerun()
        else:
            st.caption("👈 Заполните параметры слева и нажмите «Рассчитать»")


def _pp_result_column(params):
    """Правая колонка ПП-калькулятора (маржа/база/расчёт/результат/кнопки) —
    общая для мастера calculator_page() и старой формы вызывается только из
    мастера. Вызывать внутри `with col_result:`.
    Решение пользователя 2026-10-24: блок трудозатрат/накладных и весь
    остальной правый блок (база полотна, маржа, доп. наценка) скрыты, пока
    расчёт не нажат хотя бы раз — видна только кнопка «Рассчитать». После
    первого расчёта весь блок (включая кнопку для пересчёта) раскрывается."""
    if params.get('labor') is None:
        params['labor'] = calc.get_default_labor()
    if params.get('overhead') is None:
        params['overhead'] = calc.get_overhead()

    # Чек-лист заполненности (решение пользователя 2026-10-25) — ВСЕГДА
    # виден (не зависит от скрыт/раскрыт правый блок), блокирует «Рассчитать».
    _checklist = _pp_checklist(params)
    _missing = [label for label, filled in _checklist if not filled]
    if _missing:
        st.warning(f"Заполнено {len(_checklist) - len(_missing)} из {len(_checklist)} — "
                   f"расчёт станет доступен, когда все обязательные поля будут заполнены.")
    else:
        st.caption(f"✅ Заполнено {len(_checklist)} из {len(_checklist)}")
    status_cols = st.columns(2)
    for index, (label, filled) in enumerate(_checklist):
        with status_cols[index % 2]:
            st.caption(f"{'🟢' if filled else '🔴'} {label}")

    has_result = 'last_result' in st.session_state
    # Решение пользователя 2026-10-25: добавлена возможность СКРЫТЬ блок
    # обратно (трудозатраты/накладные/база/маржа + сам итог), не теряя
    # результат расчёта — отдельно от «🗑 Сбросить результат» (который
    # удаляет расчёт целиком).
    st.session_state.setdefault('calc_panel_collapsed', False)
    panel_collapsed = st.session_state['calc_panel_collapsed']
    show_panel = has_result and not panel_collapsed

    if has_result:
        tc1, tc2 = st.columns([3, 1])
        with tc2:
            if panel_collapsed:
                if st.button("👁 Показать", use_container_width=True, key="calc_panel_show"):
                    st.session_state['calc_panel_collapsed'] = False
                    st.rerun()
            else:
                if st.button("🙈 Скрыть", use_container_width=True, key="calc_panel_hide"):
                    st.session_state['calc_panel_collapsed'] = True
                    st.rerun()

    if show_panel:
        with st.container(border=True):
            st.caption("Правит любой пользователь — под конкретный просчёт")
            c1, c2 = st.columns(2)
            with c1:
                params['labor'] = st.number_input("🔧 Трудозатраты, ₽", min_value=0,
                                                   value=int(params['labor']), step=50, key="calc_labor")
            with c2:
                params['overhead'] = st.number_input("🏢 Накладные, ₽", min_value=0,
                                                      value=int(params['overhead']), step=100, key="calc_overhead")

        _preview = calc.calculate_cost({**params, 'use_pricelist_base': False})
        calc_base = _preview['base_door_cost']
        price_base = _preview['base_price']
        base_options = [True, False]
        params['use_pricelist_base'] = st.radio(
            "База «полотна» (допы добавляются сверху в любом случае)",
            base_options,
            index=_idx(base_options, params['use_pricelist_base'], 0),
            format_func=lambda x: (f"💰 Прайс НГ-ГРУПП ({price_base:,} ₽)".replace(",", " ") if x
                                    else f"🧮 Расчёт калькулятора ({calc_base:,} ₽)".replace(",", " ")),
        )
        if params['galvanized_steel'] and not _preview['has_galvanized_rate']:
            st.warning("⚠️ Для этого типа/кол-ва полотен в прайсе нет отдельной ставки на "
                       "оцинковку — используется цена по обычной стали.")

        new_margin = st.slider(
            "💰 Маржа калькулятора, %", min_value=5, max_value=200,
            value=int(params['margin_percent'] * 100), step=1, key="calc_margin_percent",
            help="Начисляется ТОЛЬКО на себестоимость+накладные ручного расчёта. "
                 "При базе «Прайс НГ-ГРУПП» не применяется — прайсовая цена уже продажная."
        ) / 100
        params['margin_percent'] = new_margin

        new_extra_markup = st.slider(
            "➕ Доп. наценка на итог, %", min_value=0, max_value=30,
            value=int(params['extra_markup_percent'] * 100), step=1, key="calc_extra_markup_percent",
            help="Применяется ВСЕГДА поверх (базы полотна + допов), независимо от того, расчёт это "
                 "или прайс — допы (фурнитура/остекление/фрамуга и т.п.) сами по себе уже продажные "
                 "цены, эта наценка даёт возможность добавить сверху ещё, если нужно."
        ) / 100
        params['extra_markup_percent'] = new_extra_markup
        st.session_state.calc_params = params

    # 2026-10-29 — любое изменение параметров (не только маржи/наценки/
    # трудозатрат/накладных/базы/оцинковки) должно сразу пересчитывать
    # result — иначе «Добавить в КП» уносит СТАРУЮ цену, не учитывающую
    # более позднее изменение (напр. замок/доводчик, добавленные ПОСЛЕ
    # первого «Рассчитать», без повторного нажатия, в т.ч. на других
    # экранах мастера — Конструктив/Фурнитура/Остекление/Прочее) —
    # подтверждено пользователем 2026-10-29 (жалоба «неправильная цена, как
    # будто замок не вошёл»). Сравниваем ВЕСЬ params (deepcopy при
    # сохранении — base_items/custom_extras мутируются на месте, shallow
    # copy не отличил бы «было/стало»). Работает независимо от show_panel —
    # иначе скрытая панель (🙈) пропустила бы пересчёт.
    if ('last_result' in st.session_state and 'last_params' in st.session_state
            and params != st.session_state.last_params):
        result = calc.calculate_cost(params)
        st.session_state.last_result = result
        st.session_state.last_params = copy.deepcopy(params)
        st.rerun()

    if st.button("🔄 Рассчитать", type="primary", use_container_width=True, disabled=bool(_missing),
                 help=("Заполните все пункты выше" if _missing else None)):
        result = calc.calculate_cost(params)
        st.session_state.last_result = result
        st.session_state.last_params = copy.deepcopy(params)
        _was_collapsed = not has_result or panel_collapsed
        st.session_state['calc_panel_collapsed'] = False
        if _was_collapsed:
            st.rerun()

    if has_result and not panel_collapsed:
        result = st.session_state.last_result

        c1, c2 = st.columns(2)
        c1.metric("📏 Площадь", f"{result['area_m2']} м²")
        c2.metric("💵 Себестоимость", f"{result['total_with_overhead']:,} ₽".replace(",", " "))
        c1.metric("💰 Цена клиенту", f"{result['selling_price']:,} ₽".replace(",", " "))
        c2.metric("📊 Маржа", f"{result['margin']:,} ₽".replace(",", " "),
                  delta=(f"{int(params['margin_percent']*100)}% калк."
                         + (f" + {int(params['extra_markup_percent']*100)}% наценка"
                            if params['extra_markup_percent'] else "")),
                  delta_color="off")
        c1.metric("⚖️ Вес изделия", f"{result['weight_kg']} кг" if result['weight_kg'] is not None
                  else "нет данных", help="Вес готового изделия (полотно+короб) — только для "
                  "толщин металла 1.2/1.4мм (есть данные), не для однолистовой технической.")

        _base_label = "прайс" if result['use_pricelist_base'] else "расчёт"
        st.caption(f"📋 База полотна: {_base_label} | Прайс НГ-ГРУПП: {result['base_price']:,} ₽ | "
                   f"Допы сверху: {result['addons_cost']:,} ₽".replace(",", " "))
        if result['use_pricelist_base']:
            st.caption("ℹ️ База из прайса — накладные и маржа калькулятора не начисляются "
                       "(уже заложены в прайсовую цену). Доп. наценка на итог, если задана, "
                       "применяется в любом случае.")

        with st.expander("📊 Структура себестоимости"):
            articles_data = []
            for name, data in result['articles'].items():
                if data['sum'] > 0:
                    pct = data['sum'] / result['total_cost'] * 100 if result['total_cost'] > 0 else 0
                    articles_data.append({
                        'Статья': name,
                        'Сумма, ₽': data['sum'],
                        '% от с/с': f"{pct:.1f}%",
                        'Ед./кол.': data['unit']
                    })
            df = pd.DataFrame(articles_data)
            st.dataframe(df, use_container_width=True, hide_index=True)

        spec_buf = generate_door_spec_excel(
            params, result, "Противопожарная",
            size_label=f"{params.get('height', 0)}×{params.get('width', 0)}")
        spec_name_part = (params.get('custom_name') or '').strip() or (
            f"pp_{params.get('door_type', '')}_{params.get('width', 0)}x{params.get('height', 0)}")
        st.download_button(
            "📥 Скачать Excel (спецификация)", data=spec_buf,
            file_name=f"дверь_{spec_name_part}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True, key="pp_download_spec")

        st.markdown("**Что делаем дальше?**")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("💾 Сохранить расчёт", use_container_width=True):
                try:
                    calc_data = {**params, **result, 'calc_kind': 'pp'}
                    calc_id = db.save_calculation(st.session_state.user['id'], calc_data)
                    st.success(f"✅ Сохранён (ID: {calc_id})")
                except Exception as e:
                    st.error(f"Ошибка: {e}")
        with c2:
            edit_idx = st.session_state.get('kp_edit_index')
            if (edit_idx is not None and 'kp_items' in st.session_state
                    and edit_idx < len(st.session_state.kp_items)
                    and st.session_state.kp_items[edit_idx].get('calc_kind', 'pp') == 'pp'):
                if st.button("💾 Сохранить изменения в позиции", use_container_width=True, type="primary"):
                    item = {**params, **result}
                    item['calc_kind'] = 'pp'
                    item['quantity'] = st.session_state.kp_items[edit_idx].get('quantity', 1)
                    st.session_state.kp_items[edit_idx] = item
                    st.session_state.pop('kp_edit_index', None)
                    st.session_state.pop('kp_inline_edit_idx', None)
                    st.session_state.kp_flash_message = (
                        f"✅ Позиция №{edit_idx + 1} обновлена в текущем КП. "
                        f"⚠️ Это ещё не сохранено в базу — на странице «Коммерческое предложение» "
                        f"нажмите «💾 Сохранить черновик» (или «📥 Сформировать КП»), иначе наряд/паспорт "
                        f"и Excel-выгрузка будут брать старую версию позиции."
                    )
                    st.session_state._force_menu = (
                        "📁 Заказ" if st.session_state.get('order_detail_id') else "📄 Коммерческое предложение"
                    )
                    st.rerun()
            else:
                if st.button("➕ Добавить в КП", use_container_width=True):
                    if 'kp_items' not in st.session_state:
                        st.session_state.kp_items = []
                    item = {**params, **result}
                    item['calc_kind'] = 'pp'
                    item['quantity'] = 1
                    st.session_state.kp_items.append(item)
                    st.session_state.kp_flash_message = f"✅ В КП (позиций: {len(st.session_state.kp_items)})"
                    _kp_post_add_dialog(params_key='calc_params', order_mode=bool(st.session_state.get('order_detail_id')))

        c1, c2 = st.columns(2)
        with c1:
            if st.button("🏭 Сформировать наряд", use_container_width=True):
                st.session_state.naryad_source = {'params': params.copy(), 'result': result}
                st.success("✅ Передано в «Наряд-заказ»")
        with c2:
            if st.button("🗑 Сбросить результат", use_container_width=True):
                if 'last_result' in st.session_state:
                    del st.session_state.last_result
                st.session_state['calc_panel_collapsed'] = False
                st.rerun()
    elif panel_collapsed:
        st.caption("🙈 Панель скрыта. Нажмите «👁 Показать» выше, чтобы увидеть себестоимость/цену, "
                    "или «Рассчитать», чтобы пересчитать и показать её снова.")
    else:
        st.caption("👆 Нажмите «Рассчитать», чтобы увидеть себестоимость, цену, а также "
                    "трудозатраты/накладные/маржу для правки.")


# ============================================================================
# КАЛЬКУЛЯТОР ПП — ПОШАГОВЫЙ МАСТЕР (класс → вариант → экраны).
# ?legacy=1 в адресе → старая одностраничная форма (calculator_page_legacy).
# ============================================================================
def calculator_page():
    if st.query_params.get('legacy'):
        return calculator_page_legacy()

    st.title("🚪 Калькулятор противопожарной двери")
    _calc_help_popover('pp')

    if 'calc_params' not in st.session_state:
        st.session_state.calc_params = DEFAULT_CALC_PARAMS.copy()
    params = st.session_state.calc_params
    params.setdefault('pp_class', None)
    params.setdefault('pp_variant', None)

    custom_pp_hw = db.get_custom_hardware()
    calc.sync_custom_pp_hardware(custom_pp_hw)
    custom_pp_hw_by_id = {it['id']: it for it in custom_pp_hw}

    params['custom_name'] = st.text_input(
        "Название двери (необязательно)", value=params.get('custom_name', ''),
        key="calc_custom_name", placeholder="Например: Дверь склад №3",
        help="Если оставить пустым — используется автоназвание по параметрам. "
             "Сохраняется в историю расчётов и переносится в КП.")

    edit_idx = st.session_state.get('kp_edit_index')
    if edit_idx is not None:
        c_edit_info, c_edit_cancel = st.columns([5, 1])
        with c_edit_info:
            st.info(f"✏️ Редактируется позиция №{edit_idx + 1} текущего КП — пересчитайте и нажмите "
                    f"«💾 Сохранить изменения в позиции» ниже, чтобы заменить её.")
        with c_edit_cancel:
            if st.button("✖ Отменить", use_container_width=True):
                st.session_state.pop('kp_edit_index', None)
                st.session_state.pop('kp_inline_edit_idx', None)
                st.rerun()

    c_title, c_reset = st.columns([5, 1])
    with c_title:
        st.caption("Калькулятор всегда считает по формуле; базу «полотна» можно взять из прайса — см. ниже.")
    with c_reset:
        if st.button("🆕 Сброс", use_container_width=True, help="Вернуть все параметры к значениям по умолчанию"):
            st.session_state.calc_params = DEFAULT_CALC_PARAMS.copy()
            st.session_state.pop('last_result', None)
            st.session_state.pop('kp_edit_index', None)
            st.session_state.pop('kp_inline_edit_idx', None)
            st.rerun()

    cls = params.get('pp_class')
    if not cls or cls not in PP_CLASSES:
        _pp_step_class(params)
        return

    _pp_breadcrumb(params)

    # Комплектующие — позиция без двери: пропускаем выбор варианта и экраны двери.
    if PP_CLASSES[cls].get('components_only'):
        params['pp_variant'] = params.get('pp_variant') or 'single'
        _pp_apply_class_variant(params)
        col_form, col_result = st.columns([4, 2])
        with col_form:
            st.info("Комплектующие — позиция без двери. Добавьте нужные позиции ниже.")
            with st.container(border=True):
                _render_custom_extras(params, 'calc_params')
        st.session_state.calc_params = params
        with col_result:
            _pp_result_column(params)
        return

    if params.get('pp_variant') not in PP_VARIANTS:
        _pp_step_variant(params, cls)
        return

    _pp_apply_class_variant(params)
    panels, has_glazing_tab, has_second_leaf = PP_VARIANTS[params['pp_variant']]

    if PP_CLASSES[cls].get('quote_only'):
        st.warning("⚠️ Для этого класса нет прайс-модели — расчёт предварительный, "
                   "требует индивидуального просчёта технологом.")

    col_form, col_result = st.columns([4, 2])
    with col_form:
        screens = ["📐 Конструктив", "🔐 Фурнитура"] + (["🪟 Остекление"] if has_glazing_tab else []) + ["🛠 Прочее"]
        if st.session_state.get('calc_pp_screen') not in screens:
            st.session_state['calc_pp_screen'] = screens[0]
        screen = st.radio("Раздел", screens, horizontal=True, key="calc_pp_screen",
                          label_visibility="collapsed")
        if screen == "📐 Конструктив":
            _ppw_screen_construction(params)
        elif screen == "🔐 Фурнитура":
            _ppw_screen_hardware(params, custom_pp_hw_by_id)
        elif screen == "🪟 Остекление":
            _ppw_screen_glazing(params, second_leaf=has_second_leaf)
        else:
            _ppw_screen_other(params)
            with st.container(border=True):
                st.markdown("**➕ Доп. позиции**")
                _render_custom_extras(params, 'calc_params')
    st.session_state.calc_params = params

    with col_result:
        _pp_result_column(params)


def _describe_metal_item_name(params):
    """Название позиции входной двери для КП/списка — кэшируется в item['_name']
    при добавлении (см. describe_item_name в excel_generator.py — если _name уже
    задан, используется как есть, без ПП-специфичных таблиц TYPE_NAMES)."""
    door_type = params.get('door_type', '2k')
    label = mcalc.DOOR_TYPES.get(door_type, door_type)
    return f"Входная {label}, {params.get('height', 0)}×{params.get('width', 0)}мм"


def _describe_metal_item_hardware(params):
    """Краткая сводка по позиции входной двери — кэшируется в item['_hardware']."""
    parts = []
    paint_type = params.get('paint_type')
    if paint_type in mcalc.PAINT:
        parts.append(f"Покраска: {mcalc.PAINT[paint_type][0]}")
    fill_label = {'foam': 'Пенопласт', 'izovol': 'Изовол', 'minvata': 'Мин. вата'}.get(params.get('fill_type'))
    if fill_label:
        parts.append(f"Наполнение: {fill_label} {params.get('fill_density', '')}кг/м³")
    if params.get('has_interior_cladding') and params.get('interior_cladding_label'):
        parts.append(f"Отделка: {params['interior_cladding_label']}")
    return '; '.join(parts)


def _describe_interior_item_name(params):
    """Название позиции межкомнатной двери для КП/списка — кэшируется в item['_name']."""
    s = icalc.get_series(params.get('series'))
    if not s:
        return 'Межкомнатная дверь'
    model = icalc.get_model(params.get('series'), params.get('model_id'))
    model_name = model['name'] if model else ''
    extra = ''
    if model and s['type'] == 'variants' and params.get('variant_idx') is not None:
        try:
            extra = f" — {model['variants'][params['variant_idx']][0]}"
        except (IndexError, TypeError):
            extra = ''
    elif s['type'] == 'colors' and params.get('color_idx') is not None:
        try:
            extra = f" — {s['colors'][params['color_idx']]}"
        except (IndexError, TypeError):
            extra = ''
    return f"Межкомнатная {s['label']} {model_name}{extra}"


def _describe_interior_item_hardware(params):
    """Краткая сводка по позиции межкомнатной двери — кэшируется в item['_hardware']."""
    parts = []
    if params.get('leaf900'):
        parts.append('Полотно 900мм')
    if params.get('long_trim'):
        parts.append('Длинный погонаж')
    if params.get('nonstd'):
        parts.append('Нестандартный размер')
    return '; '.join(parts)


# ============================================================================
# КАЛЬКУЛЯТОР ВХОДНОЙ МЕТАЛЛИЧЕСКОЙ ДВЕРИ (2х-контурная)
# ============================================================================
DEFAULT_METAL_PARAMS = {
    'custom_name': '',
    'door_type': '2k',
    'width': mcalc.BASE_WIDTH_MM, 'height': mcalc.BASE_HEIGHT_MM, 'batch_qty': 1,
    'thickness_leaf': 1.2, 'thickness_leaf_inner': 1.2, 'thickness_box': 1.2,
    'leaf_thickness_mm': mcalc.LEAF_THICKNESS_REFERENCE_MM['2k'],
    'box_type': 'closed', 'construction_type': 'bonded',
    'opening_side': 'right', 'opening': 'outer',
    'lock_length': 'длинный', 'second_lock': False,
    'lock_mechanism': 'suvald', 'lock_brand': 'gardian',
    'lock2_mechanism': 'suvald', 'lock2_brand': 'gardian',
    'handle_finish': 'black', 'has_turn_knob': True, 'turn_knob_finish': 'black',
    'armor_plate_finish': 'black', 'has_bolt': True, 'bolt_type': 'standard',
    'cylinder_turntable': 'standard', 'has_peephole': True, 'peephole': 'small',
    'cylinder_mechanism': 'standard', 'cylinder_mechanism_2': 'standard',
    'has_turn_knob_2': False, 'turn_knob_finish_2': 'black', 'armor_plate_finish_2': 'black',
    'hinge_type': 'italy', 'hinge_count': 3, 'mount_ear_qty': 4,
    'contour_count': mcalc.THERMO_DEFAULT_CONTOURS,
    'paint_type': 'shagreen_std', 'paint_kg': 1.2, 'paint_custom_price': 0,
    'fill_type': 'foam', 'fill_density': 10, 'fill_volume_m3': 0.16,
    'lock_area_insulation': True, 'penoplex_volume_m3': 0.01,
    'folgoizol_area_m2': 1.0,
    'mdf_thickness': 6, 'mdf_density': 'standard',
    'mdf_thickness_outer': 6, 'mdf_density_outer': 'standard',
    'mdf_thickness_inner': 6, 'mdf_density_inner': 'standard',
    'has_glazing': False, 'glazing_width_mm': 0, 'glazing_height_mm': 0,
    'glazing_facet': False, 'glazing_kovka': False,
    'filenka_count': 1, 'filenka_glazed_positions': [], 'kovka_position': 'none', 'kovka_overlay': False,
    'pvc_film_name_inner': '', 'pvc_film_name_outer': '', 'mdf_outer_side': False, 'mdf_inner_side': False,
    'has_nalichnik_mdf': False, 'has_inner_steel_leaf': False, 'nalichnik_film_name': '',
    'nalichnik_thickness_mm': 10, 'nalichnik_width_mm': 75, 'has_nalichnik_g_obraznyy': False,
    'has_outer_two_colors': False, 'pvc_film_name_outer_2': '',
    'has_falsh_framuga': False, 'falsh_framuga_width_mm': 0, 'falsh_framuga_height_mm': 0,
    'falsh_framuga_color_source': '',
    'outer_panel_mode': 'single', 'outer_panel_layout': [], '_outer_canvas_version': 0,
    'outer_canvas_mode': 'polygon',
    'box_fold_trim': False, 'bent_plug_extra': False,
    'outer_milling_level': 'none', 'uv_print_patina': False,
    'leaf_pattern': 'stamp', 'leaf_stamp_count': 1,
    'leaf_count': 1, 'width_2': mcalc.BASE_WIDTH_MM, 'hinge_count_2': 2, 'pvc_film_name_outer_leaf2': '',
    'weatherstrip': 'd_10', 'has_ei30': False,
    'kp_quantity': 1, 'kp_qty_same_as_batch': True,
    'packaging_box': '3l_plain', 'peephole': 'small',
    'has_custom_decor': False, 'custom_decor_price': 0,
    'has_interior_cladding': False, 'interior_cladding_series': None,
    'interior_cladding_model_id': None, 'interior_cladding_variant_idx': None,
    'interior_cladding_color_idx': None, 'interior_cladding_cost': 0, 'interior_cladding_label': '',
    'cladding_has_mirror': False, 'cladding_mirror_width_mm': 0, 'cladding_mirror_height_mm': 0,
    'cladding_mirror_edge': 'facet',
    'margin_percent': mcalc.DEFAULT_MARGIN_PERCENT, 'overhead': mcalc.DEFAULT_OVERHEAD,
    'custom_extras': [],
}

# Классификация серий межкомнатных дверей для отделки входной двери "по дизайну" —
# подтверждено пользователем напрямую, серия за серией. Н-1 (тип 'parts') сюда не входит:
# нет единой цены модели, комплект собирается из деталей — не годится как референс дизайна.
# Е-ПЭТ тоже не включена: для входных разница В-ПЭТ (кромка ABS) / Е-ПЭТ (кромка алюминий)
# не имеет значения, а фото Е-ПЭТ в проекте — байт-в-байт копии фото В-ПЭТ (подтверждено
# пользователем); в самом межкомнатном калькуляторе серия Е остаётся как есть. Серия С тоже
# не нужна на входных (подтверждено пользователем 2026-07-18) — в межкомнатном калькуляторе
# остаётся как есть.
CLADDING_STYLE_BY_SERIES = {
    'pet': ('Царговая', 0.70), 'monpet': ('Царговая', 0.70),
    'a': ('Щитовая', 0.40), 'vpet': ('Щитовая', 0.40),
}

# Зеркало 4мм в панели внутренней отделки — подтверждено пользователем 2026-07-18.
# Царговая: цена уже включает обработку кромки, минус фикс. 250₽ (ламинация не нужна).
# Щитовая: цена без кромки — кромка выбирается отдельно (фацет дороже, кромкование дешевле).
CLADDING_MIRROR_PRICE_TSARG_PER_M2 = 750
CLADDING_MIRROR_TSARG_DISCOUNT = 250
CLADDING_MIRROR_PRICE_SHCHIT_PER_M2 = 250
CLADDING_MIRROR_EDGE_PRICES = {'facet': ('Фацет', 12.5), 'edging': ('Кромкование', 4)}


def metal_door_calculator_page():
    st.title("🚪 Калькулятор входной металлической двери")
    _calc_help_popover('metal')
    st.caption("Себестоимость металла считается раскроем листа партией "
               "(см. «Партия для раскроя» ниже), а не поштучно.")

    if 'metal_calc_params' not in st.session_state:
        st.session_state.metal_calc_params = DEFAULT_METAL_PARAMS.copy()
    params = st.session_state.metal_calc_params
    # копится в _ranged_num_input за этот прогон — обнуляем перед отрисовкой формы
    st.session_state['metal_range_errors'] = []

    # Оверрайды цен + постоянный каталог нестандартной фурнитуры из админки —
    # применяются перед каждым рендером страницы, идемпотентно (см.
    # metal_door_calculator.py: apply_price_overrides/sync_custom_hardware).
    mcalc.apply_price_overrides(db.get_metal_price_overrides())
    mcalc.apply_label_overrides(db.get_label_overrides('входные'))
    apply_shared_material_overrides()
    mcalc.sync_custom_hardware(db.get_custom_metal_hardware())
    # Входные читают icalc.get_base_price() для "дизайна под межкомнатную"
    # (облицовка/кладдинг) — тоже нужен свежий каталог межкомнатки.
    icalc.apply_price_overrides(db.get_interior_catalog_overrides())
    icalc.apply_label_overrides(db.get_label_overrides('межкомнатка-каталог'))

    params['custom_name'] = st.text_input(
        "Название двери (необязательно)", value=params.get('custom_name', ''),
        key="metal_custom_name", placeholder="Например: Дверь склад №3",
        help="Если оставить пустым — используется автоназвание по параметрам. "
             "Сохраняется в историю расчётов и переносится в КП.")

    c_title, c_reset = st.columns([5, 1])
    with c_reset:
        if st.button("🆕 Сброс", use_container_width=True, key="metal_reset"):
            # виджеты этой страницы теперь почти все с явным key="metal_*" (чинили
            # "кнопки не везде сразу прожимаются" — без key= Streamlit иногда
            # теряет клики в условно отрисованных блоках); раз значение уже
            # закреплено за виджетом, сам сброс params ничего не даёт, пока не
            # стереть и session_state[key] — иначе виджеты продолжат показывать
            # старое значение поверх сброшенных params.
            for k in list(st.session_state.keys()):
                if k.startswith('metal_') and k != 'metal_reset':
                    del st.session_state[k]
            st.session_state.metal_calc_params = DEFAULT_METAL_PARAMS.copy()
            st.rerun()

    col_form, col_result = st.columns([3, 2])

    with col_form:
        with st.container(border=True):
            st.markdown("**🚪 Тип двери**")
            door_type_keys = list(mcalc.DOOR_TYPES.keys())
            new_door_type = st.radio("Тип конструкции", door_type_keys, horizontal=True,
                                     format_func=lambda x: mcalc.DOOR_TYPES[x],
                                     index=_idx(door_type_keys, params['door_type'], 0),
                                     key="metal_door_type_radio")
            if new_door_type != params['door_type']:
                params['door_type'] = new_door_type
                # длина усилителя под замок может не существовать в новом типе
                # (у 3х-контурной нет "среднего", у терморазрыва выбора нет вообще)
                valid_lengths = mcalc.LOCK_LENGTHS_BY_TYPE[new_door_type]
                if valid_lengths and params.get('lock_length') not in valid_lengths:
                    params['lock_length'] = valid_lengths[0]
                # у терморазрыва только открытая коробка (в исходнике нет закрытой)
                if new_door_type == 'thermo':
                    params['box_type'] = 'open'
                # монтажные уши: опции количества свои под каждый тип двери
                valid_ears = mcalc.MOUNT_EAR_OPTIONS_BY_TYPE[new_door_type]
                if params.get('mount_ear_qty') not in valid_ears:
                    params['mount_ear_qty'] = valid_ears[0]

        with st.container(border=True):
            st.markdown("**📐 Размер и толщина металла**")
            c1, c2 = st.columns(2)
            with c1:
                params['width'] = _ranged_num_input("Ширина, мм", "metal_width",
                                                    100, 5000, params['width'], step=10)
                params['thickness_leaf'] = st.selectbox(
                    "Толщина стали (наружн. лист), мм", mcalc.STEEL_THICKNESS_OPTIONS,
                    index=_idx(mcalc.STEEL_THICKNESS_OPTIONS, params['thickness_leaf'], 2), key="metal_thick_leaf")
                params['thickness_leaf_inner'] = st.selectbox(
                    "Толщина стали (внутр. лист), мм", mcalc.STEEL_THICKNESS_OPTIONS,
                    index=_idx(mcalc.STEEL_THICKNESS_OPTIONS, params.get('thickness_leaf_inner', 1.2), 2),
                    key="metal_thick_leaf_inner",
                    help="Применяется, только если внутренний стальной лист вообще есть "
                         "(см. «Внутреннее оформление» — при наружной МДФ он опционален).")
            with c2:
                params['height'] = _ranged_num_input("Высота, мм", "metal_height",
                                                     100, 5000, params['height'], step=10)
                params['thickness_box'] = st.selectbox(
                    "Толщина короба, мм", mcalc.STEEL_THICKNESS_OPTIONS,
                    index=_idx(mcalc.STEEL_THICKNESS_OPTIONS, params['thickness_box'], 2), key="metal_thick_box")
            st.caption("📏 Жёсткого диапазона размера двери нет — реальное ограничение ниже: "
                       "каждая деталь должна помещаться на выбранный лист (см. «Партия для раскроя»).")
            st.caption(f"Толщина «остальных» деталей (уголки/заглушки/уши): "
                       f"**{max(params['thickness_leaf'], params['thickness_box'])} мм** "
                       f"(берётся максимум из полотна/короба)")

            # Толщина ПОЛОТНА (глубина двери, мм) — реальный ассортимент по типу
            # двери, влияет на длину отреза короба и на объём утеплителя.
            # Подтверждено пользователем 2026-07-23.
            leaf_thick_options = mcalc.LEAF_THICKNESS_OPTIONS_BY_TYPE.get(params['door_type'], [70])
            if len(leaf_thick_options) > 1:
                params['leaf_thickness_mm'] = st.selectbox(
                    "Толщина полотна (глубина двери), мм", leaf_thick_options,
                    index=_idx(leaf_thick_options, params.get('leaf_thickness_mm'), 0),
                    key="metal_leaf_thickness_mm")
            else:
                params['leaf_thickness_mm'] = leaf_thick_options[0]
                st.caption(f"Толщина полотна (глубина двери): **{leaf_thick_options[0]} мм** "
                           f"(фиксирована для этого типа двери)")

            if params['door_type'] in ('2k', '3k'):
                params['leaf_count'] = 2 if st.checkbox(
                    "Двухпольная дверь (2 полотна)", value=params.get('leaf_count', 1) == 2,
                    key="metal_double_leaf",
                    help="Ширина выше — 1-е (основное, рабочее) полотно. 2-е (пассивное) полотно — "
                         "своя ширина ниже. Короб считается на общую ширину. Сварка/сборка/покраска "
                         "заменяются на фикс. ставки для двухстворчатого узла.") else 1
                if params['leaf_count'] == 2:
                    dl1, dl2 = st.columns(2)
                    with dl1:
                        params['width_2'] = _ranged_num_input(
                            "Ширина 2-го полотна, мм", "metal_width_2", 100, 5000,
                            params.get('width_2', params['width']), step=10)
                    with dl2:
                        hinge_options_2 = mcalc.HINGE_COUNTS
                        params['hinge_count_2'] = st.selectbox(
                            "Петли 2-го полотна", hinge_options_2,
                            index=_idx(hinge_options_2, params.get('hinge_count_2', 2), 0),
                            key="metal_hinge_count_2")
                    st.caption("Фурнитура 2-го полотна: шпингалеты верх-низ вместо замка "
                               "(приёмная планка основного замка переезжает на него)")
            else:
                params['leaf_count'] = 1

            if params['door_type'] == 'thermo':
                st.caption("Короб: только открытая коробка (у терморазрыва закрытой не бывает)")
                params['box_type'] = 'open'
            else:
                params['box_type'] = st.radio("Короб", ['closed', 'open'], horizontal=True,
                                              format_func=lambda x: 'Закрытая коробка' if x == 'closed' else 'Открытая коробка',
                                              index=0 if params['box_type'] == 'closed' else 1,
                                              key="metal_box_type_radio")
            bt1, bt2 = st.columns(2)
            with bt1:
                params['box_fold_trim'] = st.checkbox(
                    "Обналичка с перегибом (+12₽)", value=params.get('box_fold_trim', False),
                    key="metal_box_fold_trim")
            with bt2:
                params['bent_plug_extra'] = st.checkbox(
                    "Заглушка гнутая (+2₽)", value=params.get('bent_plug_extra', False),
                    key="metal_bent_plug_extra")
            if params['door_type'] == 'thermo':
                st.caption("Сварка и сборка у терморазрыва — фиксированные технологические операции "
                           "(нет выбора клеевая/сварная/2-сторонний МДФ)")
            elif params['door_type'] == 'termolux':
                st.caption("Сварка и сборка у термолюкса — фиксированные значения, зависят от того, "
                           "остеклена ли хотя бы одна филёнка (см. блок «Филёнки» ниже), а не от "
                           "выбора конструкции")
            else:
                st.caption("⚙️ Конструкция (клеевая/сварная/2-сторонний МДФ) определяется автоматически "
                           "ниже по наполнению и МДФ-панелям — см. итог в блоке «Отделка».")

            oc1, oc2 = st.columns(2)
            with oc1:
                params['opening_side'] = st.radio(
                    "Сторона открывания", ['left', 'right'], horizontal=True,
                    format_func=lambda x: 'Левое' if x == 'left' else 'Правое',
                    index=_idx(['left', 'right'], params.get('opening_side', 'right'), 1),
                    key="metal_opening_side_radio")
            with oc2:
                params['opening'] = st.radio(
                    "Открывание", ['outer', 'inner'], horizontal=True,
                    format_func=lambda x: 'Наружное' if x == 'outer' else 'Внутреннее (+105₽ к сварке)',
                    index=_idx(['outer', 'inner'], params.get('opening', 'outer'), 0),
                    key="metal_opening_radio")

        if params['door_type'] == 'termolux':
            with st.container(border=True):
                st.markdown("**🚪 Филёнки, остекление, ковка**")
                c_ctrl, c_scheme = st.columns([2, 1])
                with c_ctrl:
                    params['filenka_count'] = st.selectbox(
                        "Кол-во филёнок", mcalc.FILENKA_OPTIONS,
                        index=_idx(mcalc.FILENKA_OPTIONS, params.get('filenka_count', 1), 0),
                        key="metal_filenka_count")
                    fdata_ui = mcalc.FILENKA_DATA.get(params['filenka_count'], mcalc.FILENKA_DATA[1])
                    available_positions_ui = fdata_ui['glass_positions']

                    if available_positions_ui:
                        # Остекление — по каждой филёнке НЕЗАВИСИМО (не все филёнки
                        # вообще способны остекляться — напр. у 3х-филёнчатой средняя
                        # всегда глухая, доступных позиций для неё просто нет).
                        st.caption(f"Остекление — по каждой филёнке отдельно (можно оставить часть глухими). "
                                   f"Стекло (2х-камерный стеклопакет, {mcalc.GLAZING_PRICE_PER_M2}₽/м²) считается "
                                   f"автоматически по размеру филёнки — вводить размер отдельно не нужно.")
                        prev_glazed = set(params.get('filenka_glazed_positions', []))
                        glazed_now = []
                        pos_cols = st.columns(len(available_positions_ui))
                        for col, pos_key in zip(pos_cols, available_positions_ui.keys()):
                            with col:
                                checked = st.checkbox(
                                    mcalc.FILENKA_POSITION_LABELS.get(pos_key, pos_key),
                                    value=pos_key in prev_glazed, key=f"filenka_glz_{pos_key}")
                            if checked:
                                glazed_now.append(pos_key)
                        params['filenka_glazed_positions'] = glazed_now
                    else:
                        params['filenka_glazed_positions'] = []
                        st.caption("8-филёнчатая дверь бывает только глухая (без остекления)")

                    if params['filenka_glazed_positions']:
                        st.caption("Ковка (декоративная решётка) — одна на всю дверь, только если хотя бы "
                                   "одна филёнка остеклена")
                        kovka_options = ['none', 'inside', 'outside', 'both']
                        params['kovka_position'] = st.radio(
                            "Ковка", kovka_options, horizontal=True,
                            format_func=lambda x: {'none': 'Нет', 'inside': 'Внутри', 'outside': 'Снаружи',
                                                    'both': 'Внутри и снаружи'}[x],
                            index=_idx(kovka_options, params.get('kovka_position', 'none'), 0),
                            key="metal_kovka_position")
                        if params['filenka_count'] == 10 and params['kovka_position'] != 'none':
                            params['kovka_overlay'] = st.checkbox(
                                "Накладная ковка (лист 5мм, только для 10-филёнчатой)",
                                value=params.get('kovka_overlay', False), key="metal_kovka_overlay")
                        else:
                            params['kovka_overlay'] = False
                    else:
                        params['kovka_position'] = 'none'
                        params['kovka_overlay'] = False
                    st.caption("Цена трубы (40×20/25×25/10×10/15×15) и листа 5мм под накладную ковку "
                               "пока не подтверждена — показывается 0₽, статьи видны в разбивке ниже")
                with c_scheme:
                    # Условная схема — не чертёж, просто наглядно видно, что
                    # выбрано (пока нет настоящих чертежей раскладки филёнок
                    # термолюкса с точной геометрией).
                    scheme_buf = mcalc.render_filenka_scheme(
                        params['filenka_count'], params['filenka_glazed_positions'])
                    st.image(scheme_buf, caption="Схема (условно)", use_container_width=True)

        with st.container(border=True):
            st.markdown("**🔒 Замки**")
            lock_lengths = mcalc.LOCK_LENGTHS_BY_TYPE[params['door_type']]
            c1, c2, c3 = st.columns(3)
            with c1:
                if lock_lengths:
                    params['lock_length'] = st.selectbox("Длина усилителя (осн. замок)", lock_lengths,
                                                         index=_idx(lock_lengths, params['lock_length'], 0),
                                                         key="metal_lock_length")
                else:
                    st.caption("Усилитель под замок — один универсальный вариант "
                               "(не зависит от длины/кол-ва замков)")
            with c2:
                params['lock_mechanism'] = st.selectbox(
                    "Механизм (осн.)", ['suvald', 'cylinder'], key="lock_mech_1",
                    format_func=lambda x: 'Сувальдный' if x == 'suvald' else 'Цилиндровый',
                    index=0 if params['lock_mechanism'] == 'suvald' else 1)
            with c3:
                brands = list((mcalc.LOCKS_SUVALD if params['lock_mechanism'] == 'suvald' else mcalc.LOCKS_CYLINDER).keys())
                params['lock_brand'] = st.selectbox("Бренд (осн.)", brands, key="lock_brand_1",
                                                    index=_idx(brands, params['lock_brand'], 0))
            params['second_lock'] = st.checkbox("Добавить второй (дополнительный) замок — по выбору заказчика",
                                                value=params['second_lock'], key="metal_second_lock")
            if params['second_lock']:
                c1, c2 = st.columns(2)
                with c1:
                    params['lock2_mechanism'] = st.selectbox(
                        "Механизм (доп.)", ['suvald', 'cylinder'], key="lock_mech_2",
                        format_func=lambda x: 'Сувальдный' if x == 'suvald' else 'Цилиндровый',
                        index=0 if params['lock2_mechanism'] == 'suvald' else 1)
                with c2:
                    brands2 = list((mcalc.LOCKS_SUVALD if params['lock2_mechanism'] == 'suvald' else mcalc.LOCKS_CYLINDER).keys())
                    params['lock2_brand'] = st.selectbox("Бренд (доп.)", brands2, key="lock_brand_2",
                                                         index=_idx(brands2, params['lock2_brand'], 0))

        with st.container(border=True):
            st.markdown("**🖐 Фурнитура замка** (ручка, поворотник и т.п. — черновые цены "
                        "из старого прайса, кроме «чёрный», уточняются)")
            c1, c2 = st.columns(2)
            with c1:
                params['handle_finish'] = st.selectbox(
                    "Ручка", list(mcalc.HANDLE_OPTIONS.keys()),
                    format_func=lambda x: f"{mcalc.HANDLE_OPTIONS[x][0]} — {mcalc.HANDLE_OPTIONS[x][1]}₽",
                    index=_idx(list(mcalc.HANDLE_OPTIONS.keys()), params.get('handle_finish', 'black')),
                    key="metal_handle_finish")
            with c2:
                params['has_peephole'] = st.checkbox(
                    "Глазок нужен", value=params.get('has_peephole', True), key="metal_has_peephole",
                    help="Есть не у каждой двери — можно отключить, если глазка нет вообще.")
                if params['has_peephole']:
                    params['peephole'] = st.selectbox(
                        "Глазок", list(mcalc.PEEPHOLE.keys()),
                        format_func=lambda x: f"{mcalc.PEEPHOLE[x][0]} — {mcalc.PEEPHOLE[x][1]}₽",
                        index=_idx(list(mcalc.PEEPHOLE.keys()), params.get('peephole', 'small')),
                        key="metal_peephole")

            params['has_turn_knob'] = st.checkbox(
                "Поворотник нужен", value=params.get('has_turn_knob', True), key="metal_has_turn_knob",
                help="Есть не у каждой двери — можно отключить, если поворотника нет вообще.")
            if params['has_turn_knob']:
                params['turn_knob_finish'] = st.selectbox(
                    "Поворотник", list(mcalc.TURN_KNOB_OPTIONS.keys()),
                    format_func=lambda x: f"{mcalc.TURN_KNOB_OPTIONS[x][0]} — {mcalc.TURN_KNOB_OPTIONS[x][1]}₽",
                    index=_idx(list(mcalc.TURN_KNOB_OPTIONS.keys()), params.get('turn_knob_finish', 'black')),
                    key="metal_turn_knob_finish")

            # Броня/накладка — независимо по сторонам (наружная/внутренняя могут
            # быть броня, накладка или ничего — не обязательно одно и то же).
            # Подтверждено пользователем 2026-07-27, уточняет более раннее
            # "броня и накладка — одно и то же" (2026-07-23). Дефолты
            # (armor:black наружи + decor:black внутри = 200+140=340₽) намеренно
            # совпадают со старой суммарной ценой по умолчанию — чтобы новый
            # расчёт с настройками "по умолчанию" стоил ровно как раньше.
            ac1, ac2 = st.columns(2)
            side_opts = _armor_side_choices()
            with ac1:
                params['armor_outer_choice'] = st.selectbox(
                    "Наружная сторона (броня/накладка)", side_opts, format_func=_armor_side_label,
                    index=_idx(side_opts, params.get('armor_outer_choice', 'armor:black'), 1),
                    key="metal_armor_outer_choice")
            with ac2:
                params['armor_inner_choice'] = st.selectbox(
                    "Внутренняя сторона (броня/накладка)", side_opts, format_func=_armor_side_label,
                    index=_idx(side_opts, params.get('armor_inner_choice', 'decor:black'),
                               len(mcalc.ARMOR_ONLY_OPTIONS) + 1),
                    key="metal_armor_inner_choice")

            if params['lock_mechanism'] == 'cylinder':
                cc1, cc2 = st.columns(2)
                with cc1:
                    params['cylinder_mechanism'] = st.selectbox(
                        "Цилиндровый механизм (ЦМ)", list(mcalc.CYLINDER_MECHANISM_OPTIONS.keys()),
                        format_func=lambda x: f"{mcalc.CYLINDER_MECHANISM_OPTIONS[x][0]} — "
                                              f"{mcalc.CYLINDER_MECHANISM_OPTIONS[x][1]}₽",
                        index=_idx(list(mcalc.CYLINDER_MECHANISM_OPTIONS.keys()),
                                   params.get('cylinder_mechanism', 'standard')),
                        key="metal_cylinder_mechanism")
                with cc2:
                    # Задняя часть ЦМ — ключ-ключ (нет штока/вертушки) / ключ-шток
                    # (нужна отдельная вертушка на шток) / ключ-вертушка (вертушка
                    # уже встроена в сам механизм, как напр. Z3002Knob) —
                    # подтверждено пользователем 2026-07-27.
                    cyl_type_opts = ['key', 'shaft', 'knob']
                    cyl_type_labels = {'key': 'Ключ-ключ', 'shaft': 'Ключ-шток', 'knob': 'Ключ-вертушка'}
                    params['cylinder_mechanism_type'] = st.selectbox(
                        "Тип ЦМ (задняя часть)", cyl_type_opts, format_func=lambda x: cyl_type_labels[x],
                        index=_idx(cyl_type_opts, params.get('cylinder_mechanism_type', 'shaft'), 1),
                        key="metal_cylinder_mechanism_type",
                        help="Ключ-шток — нужна отдельная «Вертушка на шток» ниже. "
                             "Ключ-вертушка — вертушка уже встроена в механизм, отдельно не добавляется. "
                             "Ключ-ключ — ни штока, ни вертушки нет вообще.")
                if params['cylinder_mechanism_type'] == 'shaft':
                    params['cylinder_turntable'] = st.selectbox(
                        "Вертушка на шток", list(mcalc.CYLINDER_TURNTABLE_OPTIONS.keys()),
                        format_func=lambda x: f"{mcalc.CYLINDER_TURNTABLE_OPTIONS[x][0]} — "
                                              f"{mcalc.CYLINDER_TURNTABLE_OPTIONS[x][1]}₽",
                        index=_idx(list(mcalc.CYLINDER_TURNTABLE_OPTIONS.keys()),
                                   params.get('cylinder_turntable', 'standard')),
                        key="metal_cylinder_turntable")

            # Задвижка — независимый переключатель ("третий замок"), не привязана
            # к механизму замка. Подтверждено пользователем 2026-07-23.
            params['has_bolt'] = st.checkbox(
                "Задвижка нужна", value=params.get('has_bolt', True), key="metal_has_bolt",
                help="Независимый доп. запор — как «третий замок», не привязан к механизму замка.")
            if params['has_bolt']:
                params['bolt_type'] = st.selectbox(
                    "Задвижка — тип", list(mcalc.BOLT_OPTIONS.keys()),
                    format_func=lambda x: f"{mcalc.BOLT_OPTIONS[x][0]} — {mcalc.BOLT_OPTIONS[x][1]}₽",
                    index=_idx(list(mcalc.BOLT_OPTIONS.keys()), params.get('bolt_type', 'standard')),
                    key="metal_bolt_type")

            if params['second_lock']:
                st.caption("**Фурнитура доп. замка** (отдельно от основного, без ручки — "
                           "одна ручка на дверь)")
                c1, c2 = st.columns(2)
                with c1:
                    params['has_turn_knob_2'] = st.checkbox(
                        "Поворотник (доп. замок)", value=params.get('has_turn_knob_2', False),
                        key="metal_has_turn_knob_2")
                    if params['has_turn_knob_2']:
                        params['turn_knob_finish_2'] = st.selectbox(
                            "Поворотник — доп. замок", list(mcalc.TURN_KNOB_OPTIONS.keys()),
                            format_func=lambda x: f"{mcalc.TURN_KNOB_OPTIONS[x][0]} — "
                                                  f"{mcalc.TURN_KNOB_OPTIONS[x][1]}₽",
                            index=_idx(list(mcalc.TURN_KNOB_OPTIONS.keys()),
                                       params.get('turn_knob_finish_2', 'black')),
                            key="metal_turn_knob_finish_2")
                with c2:
                    side_opts_2 = _armor_side_choices()
                    params['armor_outer_choice_2'] = st.selectbox(
                        "Наружная сторона — доп. замок", side_opts_2, format_func=_armor_side_label,
                        index=_idx(side_opts_2, params.get('armor_outer_choice_2', 'armor:black'), 1),
                        key="metal_armor_outer_choice_2")
                    params['armor_inner_choice_2'] = st.selectbox(
                        "Внутренняя сторона — доп. замок", side_opts_2, format_func=_armor_side_label,
                        index=_idx(side_opts_2, params.get('armor_inner_choice_2', 'decor:black'),
                                   len(mcalc.ARMOR_ONLY_OPTIONS) + 1),
                        key="metal_armor_inner_choice_2")
                    if params['lock2_mechanism'] == 'cylinder':
                        params['cylinder_mechanism_2'] = st.selectbox(
                            "Цилиндровый механизм — доп. замок", list(mcalc.CYLINDER_MECHANISM_OPTIONS.keys()),
                            format_func=lambda x: f"{mcalc.CYLINDER_MECHANISM_OPTIONS[x][0]} — "
                                                  f"{mcalc.CYLINDER_MECHANISM_OPTIONS[x][1]}₽",
                            index=_idx(list(mcalc.CYLINDER_MECHANISM_OPTIONS.keys()),
                                       params.get('cylinder_mechanism_2', 'standard')),
                            key="metal_cylinder_mechanism_2")
                        cyl_type_opts_2 = ['key', 'shaft', 'knob']
                        cyl_type_labels_2 = {'key': 'Ключ-ключ', 'shaft': 'Ключ-шток', 'knob': 'Ключ-вертушка'}
                        params['cylinder_mechanism_type_2'] = st.selectbox(
                            "Тип ЦМ — доп. замок", cyl_type_opts_2, format_func=lambda x: cyl_type_labels_2[x],
                            index=_idx(cyl_type_opts_2, params.get('cylinder_mechanism_type_2', 'shaft'), 1),
                            key="metal_cylinder_mechanism_type_2")

        with st.container(border=True):
            st.markdown("**🔩 Петли и уплотнитель**")
            c1, c2, c3 = st.columns(3)
            with c1:
                params['hinge_type'] = st.selectbox(
                    "Тип петель", list(mcalc.HINGES.keys()),
                    format_func=lambda x: mcalc.HINGES[x][0],
                    index=_idx(list(mcalc.HINGES.keys()), params['hinge_type']),
                    key="metal_hinge_type")
            with c2:
                params['hinge_count'] = st.selectbox("Кол-во петель", mcalc.HINGE_COUNTS,
                                                      index=_idx(mcalc.HINGE_COUNTS, params['hinge_count'], 1),
                                                      key="metal_hinge_count")
            with c3:
                ear_options = mcalc.MOUNT_EAR_OPTIONS_BY_TYPE[params['door_type']]
                params['mount_ear_qty'] = st.selectbox("Монтажные уши, шт", ear_options,
                                                       index=_idx(ear_options, params['mount_ear_qty'], 0),
                                                       key="metal_mount_ear_qty")
            c1, c2 = st.columns(2)
            with c1:
                params['weatherstrip'] = st.selectbox(
                    "Уплотнитель (на контур)", list(mcalc.WEATHERSTRIP.keys()),
                    format_func=lambda x: f"{mcalc.WEATHERSTRIP[x][0]} — {mcalc.WEATHERSTRIP[x][1]}₽/м",
                    index=_idx(list(mcalc.WEATHERSTRIP.keys()), params['weatherstrip']),
                    key="metal_weatherstrip")
            with c2:
                if params['door_type'] in mcalc.CONTOUR_COUNT_BY_TYPE:
                    st.caption(f"Контуров уплотнителя: **{mcalc.CONTOUR_COUNT_BY_TYPE[params['door_type']]}** "
                               f"(фиксировано для этого типа двери)")
                else:
                    # thermo и termolux — контуров выбор (2/3/4), не фиксировано
                    params['contour_count'] = st.selectbox(
                        "Кол-во контуров", mcalc.THERMO_CONTOUR_OPTIONS,
                        index=_idx(mcalc.THERMO_CONTOUR_OPTIONS, params['contour_count'], 1),
                        help="Стандарт — 3. Редко, по желанию заказчика — 4, но тогда 4-й контур "
                             "всегда П-образный (первые 3 — любой профиль выше по вкусу заказчика).",
                        key="metal_contour_count")
                    if params['contour_count'] == 4:
                        st.caption("4-й контур — П-образный (добавится автоматически)")

            params['has_ei30'] = st.checkbox(
                "Противопожарный вариант EI 30", value=params.get('has_ei30', False),
                key="metal_has_ei30",
                help="Добавляет доп. контур уплотнителя из ППЖ 10×1.5мм поверх обычного "
                     "уплотнителя (не заменяет его).")

        with st.container(border=True):
            st.markdown("**⚙️ Общее (покраска, наполнение)**")
            c1, c2 = st.columns(2)
            with c1:
                params['paint_type'] = st.selectbox(
                    "Порошковая покраска", list(mcalc.PAINT.keys()),
                    format_func=lambda x: mcalc.PAINT[x][0],
                    index=_idx(list(mcalc.PAINT.keys()), params['paint_type']),
                    key="metal_paint_type")
                if params['paint_type'] == 'custom_ral':
                    params['paint_custom_price'] = st.number_input(
                        "Цена по запросу, ₽/кг", 0, 5000, params['paint_custom_price'], step=50,
                        key="metal_paint_custom_price")
            with c2:
                params['paint_kg'] = st.number_input("Расход краски, кг", 0.0, 5.0, params['paint_kg'], step=0.1,
                                                      key="metal_paint_kg")
            c1, c2 = st.columns(2)
            with c1:
                params['fill_type'] = st.radio("Наполнение", ['foam', 'izovol', 'minvata'], horizontal=True,
                                               format_func=lambda x: {'foam': 'Пенопласт', 'izovol': 'Изовол',
                                                                      'minvata': 'Мин. вата'}[x],
                                               index=_idx(['foam', 'izovol', 'minvata'], params['fill_type']),
                                               key="metal_fill_type")
            with c2:
                if params['fill_type'] == 'foam':
                    densities = list(mcalc.FOAM_DENSITY.keys())
                elif params['fill_type'] == 'izovol':
                    densities = list(mcalc.IZOVOL_DENSITY.keys())
                else:
                    densities = [50]
                params['fill_density'] = st.selectbox(
                    "Плотность, кг/м³", densities, index=_idx(densities, params['fill_density'], 0),
                    help="0₽ у части плотностей — цена ещё не прописана, будет добавлена по факту",
                    key="metal_fill_density")

            params['lock_area_insulation'] = st.checkbox(
                "Утепление замковых скважин (пеноплекс 45кг/м³)"
                + (" — ×2 (2 замка)" if params.get('second_lock') else ""),
                value=params['lock_area_insulation'], key="metal_lock_area_insulation")
            if params['door_type'] == 'thermo':
                st.caption("Фольгоизол (терморазрыв) — включён автоматически для этого типа двери")

        # Внутренняя отделка — единый блок, по примеру внешнего: один бордер,
        # выбор наверху (межкомнатка/панель МДФ/голый металл), всё остальное —
        # условно внутри ТОГО ЖЕ блока (используем один и тот же container
        # несколько раз через with — Streamlit объединяет их в одну визуальную
        # рамку). Раньше было 2 независимых чекбокса (дизайн межкомнатной + МДФ)
        # плюс всегда видимый блок «Листов МДФ» даже без единой МДФ-панели —
        # путало. Подтверждено пользователем 2026-07-22.
        inner_box = st.container(border=True)
        with inner_box:
            st.markdown("**🪞 Внутреннее оформление**")
            inner_kind_options = ['interior', 'mdf', 'metal']
            if params.get('inner_finish_kind', 'metal') not in inner_kind_options:
                params['inner_finish_kind'] = 'metal'
            params['inner_finish_kind'] = st.radio(
                "Внутренняя отделка", inner_kind_options, horizontal=True,
                format_func=lambda x: {'interior': 'Межкомнатка (дизайн модели)', 'mdf': 'Панель МДФ',
                                        'metal': 'Металл'}[x],
                index=inner_kind_options.index(params.get('inner_finish_kind', 'metal')),
                key="metal_inner_finish_kind")

        if params['inner_finish_kind'] == 'interior':
          with inner_box:
            st.divider()
            params['has_interior_cladding'] = True
            if True:
                cladding_keys = list(CLADDING_STYLE_BY_SERIES.keys())
                new_cl_series = st.selectbox(
                    "Серия", cladding_keys,
                    format_func=lambda k: f"{icalc.DOOR_SERIES[k]['label']} ({icalc.DOOR_SERIES[k]['tpl']}) — "
                                           f"{CLADDING_STYLE_BY_SERIES[k][0]} {int(CLADDING_STYLE_BY_SERIES[k][1]*100)}%",
                    index=_idx(cladding_keys, params.get('interior_cladding_series'), 0),
                    key="metal_cladding_series")
                if new_cl_series != params.get('interior_cladding_series'):
                    params['interior_cladding_series'] = new_cl_series
                    params['interior_cladding_model_id'] = None
                    params['interior_cladding_variant_idx'] = None
                    params['interior_cladding_color_idx'] = None

                cl_s = icalc.get_series(new_cl_series)
                st.caption(cl_s['hint'])
                cl_ratio = _series_photo_ratio(new_cl_series, [m['id'] for m in cl_s['models']])
                tile_cols = st.columns(4)
                for i, m in enumerate(cl_s['models']):
                    with tile_cols[i % 4]:
                        photo = icalc.get_model_photo(new_cl_series, m['id'])
                        if photo:
                            st.image(_tile_photo(photo, cl_ratio), use_container_width=True)
                        else:
                            st.caption("Фото не найдено")
                        selected = params.get('interior_cladding_model_id') == m['id']
                        price_caption = (f"от {min(p for _, p in m['variants']):,} ₽".replace(",", " ")
                                         if cl_s['type'] == 'variants' else f"{m['price']:,} ₽".replace(",", " "))
                        btn_label = ("✅ " if selected else "") + m['name']
                        if st.button(btn_label, key=f"metal_cladding_modelbtn_{new_cl_series}_{m['id']}",
                                     use_container_width=True, type="primary" if selected else "secondary"):
                            params['interior_cladding_model_id'] = m['id']
                            params['interior_cladding_variant_idx'] = 0
                            params['interior_cladding_color_idx'] = 0
                            st.rerun()
                        st.caption(price_caption)

                if params.get('interior_cladding_model_id') is None and cl_s['models']:
                    params['interior_cladding_model_id'] = cl_s['models'][0]['id']
                    params['interior_cladding_variant_idx'] = 0
                    params['interior_cladding_color_idx'] = 0

                st.divider()
                cl_model = icalc.get_model(new_cl_series, params['interior_cladding_model_id'])
                if cl_s['type'] == 'variants':
                    variant_labels = [f"{name} — {price:,} ₽".replace(",", " ") for name, price in cl_model['variants']]
                    v_idx = params.get('interior_cladding_variant_idx') or 0
                    params['interior_cladding_variant_idx'] = st.radio(
                        "Вариант", range(len(cl_model['variants'])), format_func=lambda i: variant_labels[i],
                        index=v_idx if v_idx < len(cl_model['variants']) else 0,
                        key=f"metal_cladding_variant_{new_cl_series}_{cl_model['id']}")
                else:
                    c_idx = params.get('interior_cladding_color_idx') or 0
                    params['interior_cladding_color_idx'] = st.selectbox(
                        "Цвет плёнки (косметически, на цену не влияет)", range(len(cl_s['colors'])),
                        format_func=lambda i: cl_s['colors'][i], index=c_idx,
                        key=f"metal_cladding_color_{new_cl_series}")

                base = icalc.get_base_price(new_cl_series, params['interior_cladding_model_id'],
                                             params.get('interior_cladding_variant_idx'))
                if base:
                    base_price, base_label = base
                    style_label, pct = CLADDING_STYLE_BY_SERIES[new_cl_series]
                    design_cost = round(base_price * pct)

                    params['cladding_has_mirror'] = st.checkbox(
                        "Добавить зеркало (4мм)", value=params.get('cladding_has_mirror', False),
                        key="metal_cladding_mirror_enabled")
                    mirror_cost = 0
                    mirror_desc = ''
                    if params['cladding_has_mirror']:
                        mc1, mc2 = st.columns(2)
                        with mc1:
                            params['cladding_mirror_width_mm'] = st.number_input(
                                "Ширина зеркала, мм", 0, 3000, params.get('cladding_mirror_width_mm', 0),
                                step=10, key="metal_cladding_mirror_width")
                        with mc2:
                            params['cladding_mirror_height_mm'] = st.number_input(
                                "Высота зеркала, мм", 0, 3000, params.get('cladding_mirror_height_mm', 0),
                                step=10, key="metal_cladding_mirror_height")
                        mirror_area_m2 = (params['cladding_mirror_width_mm'] / 1000) * \
                            (params['cladding_mirror_height_mm'] / 1000)
                        if style_label == 'Царговая':
                            mirror_cost = round(mirror_area_m2 * CLADDING_MIRROR_PRICE_TSARG_PER_M2) \
                                - CLADDING_MIRROR_TSARG_DISCOUNT
                            mirror_desc = (f"зеркало 4мм {round(mirror_area_m2, 3)}м² × "
                                           f"{CLADDING_MIRROR_PRICE_TSARG_PER_M2}₽/м² − "
                                           f"{CLADDING_MIRROR_TSARG_DISCOUNT}₽ (без ламинации)")
                        else:
                            edge_keys = list(CLADDING_MIRROR_EDGE_PRICES.keys())
                            params['cladding_mirror_edge'] = st.radio(
                                "Обработка кромки", edge_keys,
                                format_func=lambda k: f"{CLADDING_MIRROR_EDGE_PRICES[k][0]} "
                                                       f"({CLADDING_MIRROR_EDGE_PRICES[k][1]}₽/пог.м)",
                                index=_idx(edge_keys, params.get('cladding_mirror_edge'), 0),
                                key="metal_cladding_mirror_edge")
                            edge_label, edge_rate = CLADDING_MIRROR_EDGE_PRICES[params['cladding_mirror_edge']]
                            perimeter_m = 2 * (params['cladding_mirror_width_mm'] +
                                                params['cladding_mirror_height_mm']) / 1000
                            edge_cost = perimeter_m * edge_rate
                            mirror_cost = round(mirror_area_m2 * CLADDING_MIRROR_PRICE_SHCHIT_PER_M2 + edge_cost)
                            mirror_desc = (f"зеркало 4мм {round(mirror_area_m2, 3)}м² × "
                                           f"{CLADDING_MIRROR_PRICE_SHCHIT_PER_M2}₽/м² + {edge_label.lower()} "
                                           f"{round(perimeter_m, 2)}пог.м × {edge_rate}₽/пог.м")
                        st.caption(f"Зеркало: {mirror_cost:,} ₽ ({mirror_desc})".replace(",", " "))

                    final_cost = design_cost + mirror_cost
                    params['interior_cladding_cost'] = final_cost
                    label = f"{base_label} ({style_label} {int(pct*100)}%)"
                    if mirror_desc:
                        label += f" + {mirror_desc}"
                    params['interior_cladding_label'] = label
                    st.metric(f"Стоимость облицовки ({style_label}, {int(pct*100)}%)",
                              f"{final_cost:,} ₽".replace(",", " "),
                              help=f"{base_label}: {base_price:,} ₽".replace(",", " ") +
                                   (f" + зеркало {mirror_cost:,} ₽".replace(",", " ") if mirror_desc else ""))
                else:
                    params['interior_cladding_cost'] = 0
                    params['interior_cladding_label'] = ''
            else:
                params['interior_cladding_cost'] = 0
                params['interior_cladding_label'] = ''
        else:
            params['has_interior_cladding'] = False
            params['interior_cladding_cost'] = 0
            params['interior_cladding_label'] = ''

        film_names = ['(не нужна)'] + [n for n, _p, _w in mcalc.PVC_FILM_PRICE_LIST]

        def _film_format(n):
            if n == '(не нужна)':
                return n
            return next(f"{n} — {p}₽/пог.м (рулон {w}мм)" for nm, p, w in mcalc.PVC_FILM_PRICE_LIST if nm == n)

        with st.container(border=True):
            st.markdown("**🎨 Внешнее оформление**")

            # Наружная отделка — взаимоисключающий выбор: узор по металлу (штамп/
            # плоское/тиснение) ЛИБО МДФ-панель — нельзя одновременно (МДФ
            # закрывает металл, узор на нём не виден). Подтверждено пользователем
            # 2026-07-22 (было 2 независимых блока, путало).
            if params['door_type'] != 'termolux':
                outer_kind_options = ['metal', 'mdf']
                if params.get('outer_finish_kind', 'metal') not in outer_kind_options:
                    params['outer_finish_kind'] = 'metal'
                params['outer_finish_kind'] = st.radio(
                    "Наружная отделка", outer_kind_options, horizontal=True,
                    format_func=lambda x: 'Металл (узор)' if x == 'metal' else 'МДФ-панель',
                    index=outer_kind_options.index(params.get('outer_finish_kind', 'metal')),
                    key="metal_outer_finish_kind")
                params['mdf_outer_side'] = (params['outer_finish_kind'] == 'mdf')
            else:
                params['mdf_outer_side'] = False
                params['outer_finish_kind'] = 'metal'
                st.caption("У термолюкса наружная сторона — филёнки, не гладкая МДФ-панель и не узор металла")

            has_outer_mdf = params['door_type'] != 'termolux' and params['mdf_outer_side']

            # Узор полотна: штамп (авто-гибка 32₽) — только на СТАНДАРТНОМ
            # размере короба (ширина 860/960мм, высота 2050мм); плоское/тиснение
            # или нестандартный размер — ручная гибка 103₽. Штампы 1/2/3/6/8/10ф —
            # чисто визуальный узор, сам номер на цену не влияет. Только когда
            # наружная отделка = "Металл" (взаимоисключаемо с МДФ-панелью).
            if params['door_type'] != 'termolux' and params['outer_finish_kind'] == 'metal':
                is_std_size = mcalc.is_standard_leaf_size(params['width'], params['height'])
                lp1, lp2 = st.columns(2)
                with lp1:
                    # Штамп — только на стандартном размере (физически не встаёт
                    # на нестандарте). Плоское гнётся на том же автомате, что и
                    # штамп, если размер стандартный — иначе 103₽ вручную, как и
                    # штамп. Тиснение — всегда вручную (103₽), независимо от
                    # размера (уточнено пользователем 2026-07-22).
                    leaf_pattern_options = ['stamp', 'flat', 'texture'] if is_std_size else ['flat', 'texture']
                    auto_price = mcalc.LABOR_BEND_LEAF_BY_TYPE.get(params['door_type'], 24)

                    def _leaf_pattern_label(x):
                        if x == 'texture':
                            return f'Тиснение ({mcalc.LABOR_LEAF_BEND_MANUAL_TEXTURE}₽)'
                        price = auto_price if is_std_size else mcalc.LABOR_LEAF_BEND_MANUAL_TEXTURE
                        return f"{'Штамп' if x == 'stamp' else 'Плоское'} ({price}₽)"
                    if params.get('leaf_pattern', 'stamp') not in leaf_pattern_options:
                        params['leaf_pattern'] = leaf_pattern_options[0]
                        st.session_state.pop('metal_leaf_pattern', None)
                    params['leaf_pattern'] = st.radio(
                        "Узор полотна", leaf_pattern_options, horizontal=True,
                        format_func=_leaf_pattern_label,
                        index=leaf_pattern_options.index(params.get('leaf_pattern', leaf_pattern_options[0])),
                        key="metal_leaf_pattern")
                    if not is_std_size:
                        st.caption("Нестандартный размер короба — штамп не встаёт (860/960×2050 — стандарт)")
                with lp2:
                    if params['leaf_pattern'] == 'stamp':
                        params['leaf_stamp_count'] = st.selectbox(
                            "Штамп (кол-во филёнок)", mcalc.LEAF_STAMP_PATTERNS,
                            format_func=lambda x: f"{x}ф",
                            index=mcalc.LEAF_STAMP_PATTERNS.index(
                                params.get('leaf_stamp_count', 1) if params.get('leaf_stamp_count', 1)
                                in mcalc.LEAF_STAMP_PATTERNS else 1),
                            key="metal_leaf_stamp_count")

            if has_outer_mdf:
                c1, c2, c3 = st.columns(3)
                with c1:
                    params['mdf_density_outer'] = st.selectbox(
                        "Плотность МДФ (наружн.)", list(mcalc.MDF_DENSITY_OPTIONS.keys()),
                        format_func=lambda x: mcalc.MDF_DENSITY_OPTIONS[x][0],
                        index=_idx(list(mcalc.MDF_DENSITY_OPTIONS.keys()),
                                   params.get('mdf_density_outer', params.get('mdf_density', 'standard'))),
                        key="metal_mdf_density_outer")
                mdf_price_table_outer = mcalc.MDF_DENSITY_OPTIONS[params['mdf_density_outer']][1]
                if params.get('mdf_thickness_outer', params.get('mdf_thickness', 6)) not in mdf_price_table_outer:
                    params['mdf_thickness_outer'] = list(mdf_price_table_outer.keys())[0]
                    st.session_state.pop("metal_mdf_thickness_outer", None)
                else:
                    params['mdf_thickness_outer'] = params.get('mdf_thickness_outer', params.get('mdf_thickness', 6))
                with c2:
                    params['mdf_thickness_outer'] = st.selectbox(
                        "МДФ, мм (наружн.)", list(mdf_price_table_outer.keys()),
                        format_func=lambda x: f"{x}мм — {mdf_price_table_outer[x]}₽/лист",
                        index=list(mdf_price_table_outer.keys()).index(params['mdf_thickness_outer']),
                        key="metal_mdf_thickness_outer")
                with c3:
                    milling_keys = list(mcalc.CNC_MILLING_OUTER_LEVELS.keys())
                    params['outer_milling_level'] = st.selectbox(
                        "Фрезеровка ЧПУ", milling_keys,
                        format_func=lambda x: f"{mcalc.CNC_MILLING_OUTER_LEVELS[x][0]} — "
                                              f"{mcalc.CNC_MILLING_OUTER_LEVELS[x][1]}₽",
                        index=_idx(milling_keys, params.get('outer_milling_level', 'none')),
                        key="metal_outer_milling_level")
            else:
                params['outer_milling_level'] = 'none'

            if has_outer_mdf and params['outer_milling_level'] != 'none':
                params['uv_print_patina'] = st.checkbox(
                    f"УФ печать — патина/чернение (+{mcalc.UV_PRINT_PATINA}₽)",
                    value=params.get('uv_print_patina', False), key="metal_uv_print_patina")
            else:
                params['uv_print_patina'] = False

            # Наружная плёнка — доступна всегда, когда есть наружная панель.
            # Панель может быть в 2 цвета (напр. состоит из 2 физических
            # панелей) — каждый цвет клеится своим press-циклом, расход
            # плёнки удваивается, не делится. Подтверждено 2026-07-20.
            if has_outer_mdf:
                params['outer_panel_mode'] = st.radio(
                    "Раскрой наружной панели", ['single', 'layout'], horizontal=True,
                    format_func=lambda x: 'Один цвет' if x == 'single' else 'Несколько секций (рисовать)',
                    index=_idx(['single', 'layout'], params.get('outer_panel_mode', 'single')),
                    key="metal_outer_panel_mode")

                if params['outer_panel_mode'] == 'single':
                    params['outer_panel_layout'] = []
                    film_outer_choice = st.selectbox(
                        "Плёнка ПВХ (наружная панель)", film_names, format_func=_film_format,
                        index=_idx(film_names, params.get('pvc_film_name_outer') or '(не нужна)', 0),
                        key="metal_pvc_film_name_outer")
                    params['pvc_film_name_outer'] = '' if film_outer_choice == '(не нужна)' else film_outer_choice
                    if params['pvc_film_name_outer']:
                        st.caption(f"Расход: {mcalc.PVC_FILM_OUTER_LENGTH_M}пог.м (фикс., не зависит от размера двери)")

                    params['has_outer_two_colors'] = st.checkbox(
                        "Наружная панель — 2 цвета (2 отдельные панели)",
                        value=params.get('has_outer_two_colors', False), key="metal_has_outer_two_colors",
                        help="Если наружная сторона собрана из 2 разных панелей в разном цвете плёнки — "
                             "каждая клеится отдельным прессом, расход плёнки удваивается (2 фикс. отреза).")
                    if params['has_outer_two_colors']:
                        film_outer_choice_2 = st.selectbox(
                            "Плёнка ПВХ (наружная панель 2)", film_names, format_func=_film_format,
                            index=_idx(film_names, params.get('pvc_film_name_outer_2') or '(не нужна)', 0),
                            key="metal_pvc_film_name_outer_2")
                        params['pvc_film_name_outer_2'] = (
                            '' if film_outer_choice_2 == '(не нужна)' else film_outer_choice_2)
                    else:
                        params['pvc_film_name_outer_2'] = ''
                else:
                    params['pvc_film_name_outer'] = ''
                    params['pvc_film_name_outer_2'] = ''
                    params['has_outer_two_colors'] = False

                    from streamlit_drawable_canvas import st_canvas
                    params['outer_canvas_mode'] = st.radio(
                        "Инструмент рисования", ['polygon', 'rect'], horizontal=True,
                        format_func=lambda x: 'Многоугольник (свободно)' if x == 'polygon' else 'Прямоугольник (ровно)',
                        index=_idx(['polygon', 'rect'], params.get('outer_canvas_mode', 'polygon')),
                        key="metal_outer_canvas_mode",
                        help="«Прямоугольник» — тянуть от одного края до другого, граница получается "
                             "идеально ровной (горизонтальный/вертикальный разрез) — удобно для "
                             "простого деления на уровне.")
                    if params['outer_canvas_mode'] == 'polygon':
                        st.caption("Нарисуйте секции наружной панели мышью — многоугольник: клик по точкам, "
                                   "двойной клик замыкает фигуру. **После этого нажмите значок 💾 (скачать) "
                                   "на панели инструментов холста** — иначе фигура не попадёт в расчёт "
                                   "(режим «многоугольник» не отправляет данные автоматически). Каждой "
                                   "секции затем назначьте свою плёнку.")
                    else:
                        st.caption("Прямоугольник: потяните мышью от одного угла до другого — ровная "
                                   "горизонтальная/вертикальная граница, отправляется в расчёт "
                                   "автоматически. Каждой секции затем назначьте свою плёнку.")
                    door_w = params.get('width', mcalc.BASE_WIDTH_MM)
                    door_h = params.get('height', mcalc.BASE_HEIGHT_MM)
                    canvas_h = 480
                    canvas_w = max(120, int(canvas_h * door_w / door_h))
                    canvas_version = params.get('_outer_canvas_version', 0)
                    # display_toolbar=True — ОБЯЗАТЕЛЬНО для режима "polygon": библиотека
                    # НЕ отправляет данные в Streamlit в реальном времени для этого
                    # режима (realtimeUpdateStreamlit=False), единственный способ
                    # синхронизировать нарисованную фигуру — нажать значок 💾 на этой
                    # самой панели (downloadCallback→forceStreamlitUpdate, см. исходник
                    # DrawableCanvas.tsx/CanvasToolbar.tsx). Раньше был выключен из-за
                    # предположения, что панель мешает сбросу — оказалось наоборот,
                    # без неё многоугольники вообще не долетают до Python. Сброс
                    # по-прежнему делаем только своей кнопкой «Очистить раскрой» ниже
                    # (полностью пересоздаёт виджет), не встроенным значком-корзиной —
                    # у него другой баг: он сбрасывает не в пустое состояние, а в
                    # состояние ПЕРВОЙ нарисованной фигуры (initialState в библиотеке
                    # устанавливается по первому save, а не по факту пустого холста).
                    # Подтверждено пользователем 2026-07-23.
                    canvas_result = st_canvas(
                        fill_color="rgba(180, 180, 180, 0.3)", stroke_width=2, stroke_color="#333333",
                        background_color="#f0f0f0", height=canvas_h, width=canvas_w,
                        drawing_mode=params['outer_canvas_mode'], display_toolbar=True,
                        key=f"metal_outer_canvas_{canvas_version}")

                    # Привязка к границе двери: если точка попадает в узкую
                    # полосу у края canvas (≈2% от размера), «примагничиваем» её
                    # ровно к границе (0.0/1.0) — позволяет надёжно начать/закончить
                    # секцию точно по краю двери, не попадая пикселем точно в угол.
                    # Настоящего визуального магнетизма при самом рисовании
                    # библиотека не даёт (нет такого параметра в st_canvas) — это
                    # снэппинг постфактум, после отрисовки фигуры.
                    EDGE_SNAP_FRAC = 0.02

                    def _snap_edge(v):
                        if v <= EDGE_SNAP_FRAC:
                            return 0.0
                        if v >= 1 - EDGE_SNAP_FRAC:
                            return 1.0
                        return v

                    sections_px = []
                    if canvas_result.json_data is not None:
                        for obj in canvas_result.json_data.get("objects", []):
                            obj_type = obj.get("type")
                            left, top = obj.get("left", 0), obj.get("top", 0)
                            scale_x, scale_y = obj.get("scaleX", 1), obj.get("scaleY", 1)
                            if obj_type in ("polygon", "path"):
                                # ВАЖНО: режим "polygon" этой библиотеки на самом деле
                                # создаёт fabric.Path (SVG-путь: команды "M x y"/"L x y"/
                                # "z"), а не fabric.Polygon — подтверждено чтением
                                # исходника lib/polygon.ts (PolygonTool строит _pathString
                                # и в итоге canvas.add(new fabric.Path(...))). Сериализуется
                                # как type="path" с массивом path=[[cmd, x, y], ...] —
                                # обрабатываем оба варианта на случай будущих версий
                                # библиотеки, где может быть настоящий Polygon (type=
                                # "polygon", points=[{x,y},...]).
                                #
                                # БАГ (найден и исправлен 2026-07-23 по живому репорту —
                                # площадь секции считалась в ~2 раза меньше реальной):
                                # реальный JSON от canvas НЕ содержит ключ "pathOffset"
                                # вообще (проверено через st.json дамп живых данных) —
                                # старый код по умолчанию брал (0,0), что при
                                # originX/Y="center" (у этого Path всегда так, см.
                                # lib/polygon.ts) даёт координаты СО СМЕЩЕНИЕМ на центр
                                # фигуры, из-за чего часть точек вылетала за границу
                                # canvas и обрезалась EDGE_SNAP'ом — визуально фигура
                                # выглядела нормально, но реально считанная площадь
                                # съёживалась. Правильный дефолт при отсутствии
                                # pathOffset — (left, top): для путей, построенных из
                                # абсолютных канвас-координат (как здесь), left/top при
                                # center-origin ВСЕГДА совпадают с pathOffset. Проверено
                                # на реальном перехваченном объекте из браузера — старая
                                # формула давала 0.44м² вместо верных 0.90м² для секции
                                # ровно в половину двери.
                                offset = obj.get("pathOffset", {})
                                ox, oy = offset.get("x", left), offset.get("y", top)
                                if obj_type == "path":
                                    local_pts = [(cmd[1] - ox, cmd[2] - oy)
                                                 for cmd in obj.get("path", []) if len(cmd) >= 3]
                                else:
                                    local_pts = [(p.get("x", 0) - ox, p.get("y", 0) - oy)
                                                 for p in obj.get("points", [])]
                            elif obj_type == "rect":
                                # Прямоугольник — fabric.js хранит только width/height
                                # (originX/originY по умолчанию 'left'/'top', left/top —
                                # уже абсолютный левый верхний угол), 4 угла считаем сами.
                                w, h = obj.get("width", 0), obj.get("height", 0)
                                local_pts = [(0, 0), (w, 0), (w, h), (0, h)]
                            else:
                                continue
                            pts_frac = []
                            for lx, ly in local_pts:
                                ax = left + lx * scale_x
                                ay = top + ly * scale_y
                                pts_frac.append([_snap_edge(ax / canvas_w), _snap_edge(ay / canvas_h)])
                            sections_px.append(pts_frac)

                    existing_layout = params.get('outer_panel_layout') or []
                    door_area_m2 = (door_w / 1000) * (door_h / 1000)
                    st.caption(f"Найдено секций: {len(sections_px)}")
                    new_layout = []
                    drawn_area_total = 0.0
                    for i, pts in enumerate(sections_px):
                        default_film = existing_layout[i]['film_name'] if i < len(existing_layout) else ''
                        section_area_m2 = mcalc._polygon_area_frac(pts) * door_area_m2
                        drawn_area_total += section_area_m2
                        sc1, sc2 = st.columns([3, 1])
                        with sc1:
                            section_film_choice = st.selectbox(
                                f"Секция {i + 1} — плёнка", film_names, format_func=_film_format,
                                index=_idx(film_names, default_film or '(не нужна)', 0),
                                key=f"metal_outer_section_film_{canvas_version}_{i}")
                        with sc2:
                            st.metric("Площадь", f"{section_area_m2:.2f} м²", label_visibility="visible")
                        section_film = '' if section_film_choice == '(не нужна)' else section_film_choice
                        if section_film:
                            new_layout.append({'points': pts, 'film_name': section_film})

                    # Вся дверь — МДФ (подтверждено пользователем 2026-07-23): непокрытый
                    # секциями остаток панели — это тоже реальная секция, просто без
                    # нарисованной формы (геометрию остатка не считаем, только площадь =
                    # площадь двери минус нарисованное). Требует своей плёнки, иначе
                    # покрытие останется неполным.
                    remainder_area_m2 = door_area_m2 - drawn_area_total
                    if drawn_area_total > door_area_m2 * 1.02:
                        st.warning("Сумма площадей секций больше площади двери — проверьте, "
                                   "не пересекаются ли нарисованные фигуры.")
                    elif remainder_area_m2 > 0.01:
                        rem_default = next((s['film_name'] for s in existing_layout if s.get('is_remainder')), '')
                        sc1, sc2 = st.columns([3, 1])
                        with sc1:
                            rem_film_choice = st.selectbox(
                                "Остаток (непокрытая часть панели) — плёнка", film_names,
                                format_func=_film_format,
                                index=_idx(film_names, rem_default or '(не нужна)', 0),
                                key=f"metal_outer_section_film_{canvas_version}_remainder")
                        with sc2:
                            st.metric("Площадь", f"{remainder_area_m2:.2f} м²", label_visibility="visible")
                        rem_film = '' if rem_film_choice == '(не нужна)' else rem_film_choice
                        if rem_film:
                            new_layout.append({'area_m2': remainder_area_m2, 'film_name': rem_film,
                                                'is_remainder': True})
                    params['outer_panel_layout'] = new_layout

                    if st.button("🗑️ Очистить раскрой", key="metal_clear_outer_layout"):
                        # Явно чистим session_state старого canvas и всех его
                        # секций-селектбоксов — подстраховка поверх смены key
                        # (гарантирует чистый старт, а не полагается только на
                        # то, что Streamlit сам приберёт старые ключи).
                        st.session_state.pop(f"metal_outer_canvas_{canvas_version}", None)
                        for i in range(len(sections_px)):
                            st.session_state.pop(f"metal_outer_section_film_{canvas_version}_{i}", None)
                        st.session_state.pop(f"metal_outer_section_film_{canvas_version}_remainder", None)
                        params['outer_panel_layout'] = []
                        params['_outer_canvas_version'] = canvas_version + 1
                        st.rerun()

                st.caption("Жидкие гвозди на наружную МДФ-панель считаются автоматически "
                           "(28г, см. цены в админке)")

                if params.get('leaf_count', 1) == 2:
                    film_outer_leaf2_choice = st.selectbox(
                        "Плёнка ПВХ (2-е полотно)", film_names, format_func=_film_format,
                        index=_idx(film_names, params.get('pvc_film_name_outer_leaf2') or '(не нужна)', 0),
                        key="metal_pvc_film_name_outer_leaf2",
                        help="Тот же тип отделки (МДФ), что и основное полотно — но материал/цвет "
                             "может быть свой.")
                    params['pvc_film_name_outer_leaf2'] = (
                        '' if film_outer_leaf2_choice == '(не нужна)' else film_outer_leaf2_choice)
                else:
                    params['pvc_film_name_outer_leaf2'] = ''
            else:
                params['pvc_film_name_outer'] = ''
                params['pvc_film_name_outer_2'] = ''
                params['has_outer_two_colors'] = False
                params['pvc_film_name_outer_leaf2'] = ''
                params['outer_panel_layout'] = []

            # Наличники из МДФ — независимая опция, доступна ВСЕГДА (не только
            # вместе с наружной МДФ-панелью, подтверждено пользователем
            # 2026-07-24). Если наружная панель того же цвета плёнки уже
            # красится — 1 верх.+1 бок. едут бесплатно на её прессе, это
            # считает calculate_cost сам (см. _nalichnik_articles), UI тут
            # ничего заранее не угадывает.
            params['has_nalichnik_mdf'] = st.checkbox(
                "Наличники из МДФ (1 верхний + 2 боковых на дверь)",
                value=params.get('has_nalichnik_mdf', False), key="metal_has_nalichnik_mdf",
                help="Доступны при любой наружной отделке. Если наружная панель уже того же "
                     "цвета плёнки — 1 верхний + 1 боковой едут бесплатно на её прессе, иначе "
                     "весь комплект считается отдельным прессом партии.")
            if params['has_nalichnik_mdf']:
                nal_film_choice = st.selectbox(
                    "Наличники — плёнка", film_names, format_func=_film_format,
                    index=_idx(film_names, params.get('nalichnik_film_name') or '(не нужна)', 0),
                    key="metal_nalichnik_film_name")
                params['nalichnik_film_name'] = '' if nal_film_choice == '(не нужна)' else nal_film_choice

                nal_thickness_labels = {10: '10мм', 12: '12мм', 22: '22мм'}
                nc1, nc2 = st.columns(2)
                with nc1:
                    params['nalichnik_thickness_mm'] = st.selectbox(
                        "Наличники — толщина МДФ", mcalc.NALICHNIK_THICKNESS_OPTIONS,
                        format_func=lambda t: nal_thickness_labels.get(t, f'{t}мм'),
                        index=_idx(mcalc.NALICHNIK_THICKNESS_OPTIONS,
                                   params.get('nalichnik_thickness_mm', mcalc.NALICHNIK_THICKNESS_OPTIONS[0]), 0),
                        key="metal_nalichnik_thickness_mm",
                        help="Толщина определяет и цену МДФ за м² (своя, не зависит от толщины "
                             "наружной панели), и зазор между деталями в прессе (10/12мм → 100мм, "
                             "22мм → 150мм, подтверждено пользователем 2026-08-03) — а значит и "
                             "вместимость пресса/расход плёнки на партию.")
                with nc2:
                    params['nalichnik_width_mm'] = st.number_input(
                        "Наличники — ширина, мм", 20, 200,
                        params.get('nalichnik_width_mm', mcalc.NALICHNIK_WIDTH_MM), step=5,
                        key="metal_nalichnik_width_mm")
                params['has_nalichnik_g_obraznyy'] = st.checkbox(
                    "Г-образный профиль (закрывает металл вровень с наружной панелью)",
                    value=params.get('has_nalichnik_g_obraznyy', False), key="metal_nalichnik_g_obraznyy",
                    help="Отдельный от толщины признак (подтверждено пользователем 2026-08-03 — "
                         "важно как отдельная позиция, не сворачивать в толщину=22мм) — добавляет "
                         "доп. фрезеровку. Цена фрезеровки пока не задана (0 в спецификации), "
                         "уточняется — задать в админке, когда будет известна.")

            # Фальшфрамуга — накладка на СТЕНУ над дверью (не часть полотна/
            # короба), повторяет дизайн уже выбранной наружной МДФ-панели —
            # поэтому доступна только когда такая панель есть, цвет выбирается
            # из уже используемых на панели (не независимый, в отличие от
            # наличников — подтверждено пользователем 2026-07-24). Настоящая
            # функциональная фрамуга (проём со стеклом/решёткой) — отдельная,
            # более поздняя задача, пользователь пришлёт данные позже.
            if has_outer_mdf:
                params['has_falsh_framuga'] = st.checkbox(
                    "Фальшфрамуга (накладка на стену над дверью, повторяет дизайн панели)",
                    value=params.get('has_falsh_framuga', False), key="metal_has_falsh_framuga",
                    help="Площадь считается по указанным размерам; цвет — тот же, что уже "
                         "выбран на наружной панели (повторяет её дизайн).")
                if params['has_falsh_framuga']:
                    panel_colors = sorted(mcalc._outer_panel_colors_in_use(params))
                    if not panel_colors:
                        st.caption("Выберите плёнку наружной панели выше, чтобы фальшфрамуга могла "
                                   "повторить её цвет.")
                    else:
                        params['falsh_framuga_color_source'] = st.selectbox(
                            "Фальшфрамуга — цвет (в цвет панели)", panel_colors,
                            index=_idx(panel_colors, params.get('falsh_framuga_color_source'), 0),
                            key="metal_falsh_framuga_color_source")
                    fc1, fc2 = st.columns(2)
                    with fc1:
                        params['falsh_framuga_width_mm'] = st.number_input(
                            "Ширина фальшфрамуги, мм", 0, 3000,
                            params.get('falsh_framuga_width_mm', 0), step=10,
                            key="metal_falsh_framuga_width_mm")
                    with fc2:
                        params['falsh_framuga_height_mm'] = st.number_input(
                            "Высота фальшфрамуги, мм", 0, 1500,
                            params.get('falsh_framuga_height_mm', 0), step=10,
                            key="metal_falsh_framuga_height_mm")
            else:
                params['has_falsh_framuga'] = False

            st.divider()
            params['has_custom_decor'] = st.checkbox(
                "Декоративный элемент индивидуально (стекло/зеркало/металл и т.п., "
                "считает тех. отдел под запрос)",
                value=params.get('has_custom_decor', False), key="metal_has_custom_decor")
            if params['has_custom_decor']:
                params['custom_decor_price'] = st.number_input(
                    "Цена декора, ₽", 0, 50000, params.get('custom_decor_price', 0), step=100,
                    key="metal_custom_decor_price")

        # mdf_inner_side/has_interior_cladding — взаимоисключающие, оба
        # выводятся из одного радио выше (interior/mdf/metal).
        params['mdf_inner_side'] = (params['inner_finish_kind'] == 'mdf')

        with inner_box:
            if params['mdf_inner_side']:
                st.divider()
                # Своя плотность/толщина МДФ для внутренней панели, независимая
                # от наружной (подтверждено пользователем 2026-07-27 — раньше
                # был общий mdf_density/mdf_thickness на обе стороны).
                ic0a, ic0b = st.columns(2)
                with ic0a:
                    params['mdf_density_inner'] = st.selectbox(
                        "Плотность МДФ (внутр.)", list(mcalc.MDF_DENSITY_OPTIONS.keys()),
                        format_func=lambda x: mcalc.MDF_DENSITY_OPTIONS[x][0],
                        index=_idx(list(mcalc.MDF_DENSITY_OPTIONS.keys()),
                                   params.get('mdf_density_inner', params.get('mdf_density', 'standard'))),
                        key="metal_mdf_density_inner")
                mdf_price_table_inner = mcalc.MDF_DENSITY_OPTIONS[params['mdf_density_inner']][1]
                if params.get('mdf_thickness_inner', params.get('mdf_thickness', 6)) not in mdf_price_table_inner:
                    params['mdf_thickness_inner'] = list(mdf_price_table_inner.keys())[0]
                    st.session_state.pop("metal_mdf_thickness_inner", None)
                else:
                    params['mdf_thickness_inner'] = params.get('mdf_thickness_inner', params.get('mdf_thickness', 6))
                with ic0b:
                    params['mdf_thickness_inner'] = st.selectbox(
                        "МДФ, мм (внутр.)", list(mdf_price_table_inner.keys()),
                        format_func=lambda x: f"{x}мм — {mdf_price_table_inner[x]}₽/лист",
                        index=list(mdf_price_table_inner.keys()).index(params['mdf_thickness_inner']),
                        key="metal_mdf_thickness_inner")

                film_inner_choice = st.selectbox(
                    "Плёнка ПВХ (внутренняя панель)", film_names, format_func=_film_format,
                    index=_idx(film_names, params.get('pvc_film_name_inner') or '(не нужна)', 0),
                    key="metal_pvc_film_name_inner")
                params['pvc_film_name_inner'] = '' if film_inner_choice == '(не нужна)' else film_inner_choice
                if params['pvc_film_name_inner']:
                    st.caption(f"Расход: {mcalc.PVC_FILM_INNER_LENGTH_M}пог.м (фикс., пресс 2120мм + запас, "
                               f"не зависит от размера двери)")
            else:
                params['pvc_film_name_inner'] = ''

            if has_outer_mdf:
                if not params['mdf_inner_side']:
                    st.divider()
                params['has_inner_steel_leaf'] = st.checkbox(
                    "Внутренний лист металла (доп.)",
                    value=params.get('has_inner_steel_leaf', False), key="metal_has_inner_steel_leaf",
                    help="По стандарту при наружной МДФ-обшивке внутренний стальной лист полотна НЕ "
                         "ставится (МДФ закрывает наружную сторону, второй слой металла не нужен) — "
                         "включайте вручную, если клиент хочет металл с обеих сторон.")
            else:
                params['has_inner_steel_leaf'] = False

            # Конструкция (клеевая/сварная/2-сторонний МДФ) выводится
            # АВТОМАТИЧЕСКИ, не выбирается вручную (подтверждено пользователем
            # 2026-07-21 — по факту это не решение менеджера, а прямое следствие
            # наполнения/МДФ): 2-сторонний МДФ — если выбраны обе панели;
            # сварная — если наполнение мин.плита (минвата ИЛИ изовол, оба —
            # плитный утеплитель, требующий сварки, в отличие от заливного
            # пенопласта); иначе клеевая по умолчанию. Считается ЗДЕСЬ (не в
            # блоке «Внешнее»), т.к. зависит от mdf_inner_side, который задаётся
            # в этом блоке — обе панели уже известны на этот момент. Показывается
            # всегда (даже металл/металл) — полезная информация о сварке/сборке.
            if params['door_type'] not in ('thermo', 'termolux'):
                st.divider()
                if params['mdf_outer_side'] and params['mdf_inner_side']:
                    params['construction_type'] = '2side_mdf'
                elif params.get('fill_type') in ('minvata', 'izovol'):
                    params['construction_type'] = 'welded'
                else:
                    params['construction_type'] = 'bonded'
                construction_labels = {'bonded': 'Клеевая', 'welded': 'Сварная', '2side_mdf': '2-сторонний МДФ'}
                st.caption(f"⚙️ Конструкция: **{construction_labels[params['construction_type']]}**")


        if params['door_type'] != 'termolux':
            # Стеклопакет — 2х-камерный, свой размер. У термолюкса ЭТОГО блока
            # нет вообще — там стекло считается автоматически по размеру
            # остеклённых филёнок (см. блок «Филёнки» выше), раньше это были
            # два несвязанных блока про остекление, что и путало.
            with st.container(border=True):
                st.markdown("**🪟 Стеклопакет (2х-камерный)**")
                params['has_glazing'] = st.checkbox("Есть остекление", value=params.get('has_glazing', False),
                                                     key="metal_has_glazing")
                if params['has_glazing']:
                    c1, c2 = st.columns(2)
                    with c1:
                        params['glazing_width_mm'] = st.number_input(
                            "Ширина стеклопакета, мм", 0, 3000, params.get('glazing_width_mm', 0), step=10,
                            key="metal_glazing_width_mm")
                    with c2:
                        params['glazing_height_mm'] = st.number_input(
                            "Высота стеклопакета, мм", 0, 3000, params.get('glazing_height_mm', 0), step=10,
                            key="metal_glazing_height_mm")
                    raw_area = (params['glazing_width_mm'] / 1000) * (params['glazing_height_mm'] / 1000)
                    if raw_area > mcalc.GLAZING_MAX_AREA_M2:
                        st.warning(f"⚠️ {round(raw_area, 3)}м² больше {mcalc.GLAZING_MAX_AREA_M2}м² — "
                                   f"такие стеклопакеты во входные двери не ставятся, расчёт будет заблокирован")
                    else:
                        billed_area = mcalc._round_glazing_area(raw_area)
                        st.caption(f"{mcalc.GLAZING_PRICE_PER_M2}₽/м² — площадь {round(raw_area, 3)}м² округляется "
                                   f"вверх до **{billed_area}м²** для расчёта (шаг {mcalc.GLAZING_AREA_STEP_M2}м², "
                                   f"максимум {mcalc.GLAZING_MAX_AREA_M2}м²)")
                    c3, c4 = st.columns(2)
                    with c3:
                        params['glazing_facet'] = st.checkbox(
                            f"С фацетом (+{mcalc.GLAZING_FACET_SURCHARGE}₽)", value=params.get('glazing_facet', False),
                            key="metal_glazing_facet")
                    with c4:
                        params['glazing_kovka'] = st.checkbox(
                            f"С внутренней ковкой (+{mcalc.GLAZING_KOVKA_SURCHARGE}₽)",
                            value=params.get('glazing_kovka', False), key="metal_glazing_kovka")

        with st.container(border=True):
            st.markdown("**📦 Упаковка и доп.**")
            params['packaging_box'] = st.selectbox(
                "Гофроящик", list(mcalc.PACKAGING_BOX.keys()),
                format_func=lambda x: f"{mcalc.PACKAGING_BOX[x][0]} — {mcalc.PACKAGING_BOX[x][1]}₽/лист",
                index=_idx(list(mcalc.PACKAGING_BOX.keys()), params['packaging_box']),
                key="metal_packaging_box")

        with st.container(border=True):
            _render_custom_extras(params, 'metal_calc_params', catalog_items=db.get_custom_metal_hardware('other'))

    # ========================================================================
    # ПРАВАЯ КОЛОНКА: ПАРТИЯ, МАРЖА, РАСЧЁТ, РЕЗУЛЬТАТ — всегда на виду, без скролла
    # ========================================================================
    with col_result:
        with st.container(border=True):
            st.markdown("**📦 Партия для раскроя**")
            st.caption("Себестоимость металла на полотно/короб/мелкие детали считается по "
                       "реальным чертежам/счетам раскроя (лист на 1-2 двери для полотна/короба, "
                       "лист на много дверей для мелких деталей). Максимальный физический лист "
                       f"стали — {mcalc.MAX_SHEET_W_MM}×{mcalc.MAX_SHEET_L_MM}мм — используется "
                       "только для проверки «помещается ли деталь» при нестандартном размере двери.")
            params['batch_qty'] = st.number_input("Партия (кол-во одинаковых дверей)", 1, 500,
                                                   params['batch_qty'], key="metal_batch_qty")

            # Кол-во В ЭТОЙ ПОЗИЦИИ КП — отдельно от партии (для раскроя металла).
            # Обычно совпадает (вся партия — одна позиция), но не всегда: напр. одна
            # партия из 29 одинаковых дверей режется НА СТАЛЬ вместе, а в КП это 2
            # позиции — 15 левых + 14 правых открываний (разный расход фурнитуры,
            # но лист режется по партии 29 сразу). Подтверждено пользователем
            # 2026-07-28.
            params['kp_qty_same_as_batch'] = st.checkbox(
                "Кол-во в КП = партии", value=params.get('kp_qty_same_as_batch', True),
                key="metal_kp_qty_same_as_batch",
                help="Выключите, если эта партия делится на несколько разных позиций КП "
                     "(напр. левое/правое открывание одной и той же двери) — тогда сталь "
                     "считается по ОБЩЕЙ партии, а в КП идёт только часть.")
            if params['kp_qty_same_as_batch']:
                params['kp_quantity'] = params['batch_qty']
                st.caption(f"Кол-во в КП: **{params['kp_quantity']}**")
            else:
                params['kp_quantity'] = st.number_input(
                    "Кол-во в этой позиции КП", 1, 500,
                    min(params.get('kp_quantity', params['batch_qty']), params['batch_qty']),
                    key="metal_kp_quantity",
                    help="Может быть меньше партии — остальное уйдёт в другую(ие) позицию(и) КП.")

        with st.container(border=True):
            st.markdown("**💰 Маржа и накладные**")
            params['overhead'] = st.number_input("Накладные, ₽", 0, 20000, params['overhead'], step=100,
                                                  key="metal_overhead")
            params['margin_percent'] = st.slider("Маржа, %", 0, 200,
                                                  int(params['margin_percent'] * 100),
                                                  key="metal_margin_percent") / 100

        range_errors = list(st.session_state.get('metal_range_errors', []))
        range_errors += mcalc.check_parts_fit_sheets(params)
        range_errors += mcalc.check_glazing_area(params)
        range_errors += mcalc.check_max_width(params)
        if range_errors:
            st.error("🛑 **Расчёт заблокирован:**\n\n" +
                     "\n".join(f"- {e}" for e in range_errors) +
                     "\n\nИсправьте размер двери, толщину или размер листа слева.")
            # прошлый результат мог отвечать на другие параметры — не показываем
            # его рядом с блокировкой, иначе выглядит как актуальный ответ
            st.session_state.pop('metal_last_result', None)
        if st.button("🔄 Рассчитать", type="primary", use_container_width=True, key="metal_calc_btn",
                     disabled=bool(range_errors)):
            st.session_state.metal_last_result = mcalc.calculate_cost(params)

        if 'metal_last_result' in st.session_state:
            result = st.session_state.metal_last_result
            c1, c2 = st.columns(2)
            c1.metric("💵 Себестоимость", f"{result['total_with_overhead']:,.0f} ₽".replace(",", " "))
            c2.metric("💰 Цена продажи", f"{result['selling_price']:,.0f} ₽".replace(",", " "))
            st.caption(f"Маржа: {result['margin']:,.0f} ₽ ({result['margin_percent']*100:.0f}%)".replace(",", " "))

            excel_buf = mcalc.export_to_excel(params, result)
            spec_name_part = params.get('custom_name', '').strip() or f"{params['door_type']}_{int(params['width'])}x{int(params['height'])}"
            st.download_button(
                "📥 Скачать Excel (спецификация)", data=excel_buf,
                file_name=f"дверь_{spec_name_part}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
            if st.button("💾 Сохранить расчёт", use_container_width=True, key="metal_save_calc"):
                try:
                    calc_data = {**params, **result, 'calc_kind': 'metal', 'panels': params.get('leaf_count', 1)}
                    calc_id = db.save_calculation(st.session_state.user['id'], calc_data)
                    st.success(f"✅ Сохранён (ID: {calc_id})")
                except Exception as e:
                    st.error(f"Ошибка: {e}")

            metal_edit_idx = st.session_state.get('kp_edit_index')
            if (metal_edit_idx is not None and 'kp_items' in st.session_state
                    and metal_edit_idx < len(st.session_state.kp_items)
                    and st.session_state.kp_items[metal_edit_idx].get('calc_kind') == 'metal'):
                if st.button("💾 Сохранить изменения в позиции", use_container_width=True,
                             type="primary", key="metal_save_edit"):
                    item = {**params, **result}
                    item['calc_kind'] = 'metal'
                    item['quantity'] = st.session_state.kp_items[metal_edit_idx].get('quantity', 1)
                    item['_name'] = _describe_metal_item_name(params)
                    item['_hardware'] = _describe_metal_item_hardware(params)
                    st.session_state.kp_items[metal_edit_idx] = item
                    st.session_state.pop('kp_edit_index', None)
                    st.session_state.pop('kp_inline_edit_idx', None)
                    st.session_state.kp_flash_message = (
                        f"✅ Позиция №{metal_edit_idx + 1} обновлена в текущем КП. "
                        f"⚠️ Это ещё не сохранено в базу — на странице «Коммерческое предложение» "
                        f"нажмите «💾 Сохранить черновик» (или «📥 Сформировать КП»)."
                    )
                    st.session_state._force_menu = (
                        "📁 Заказ" if st.session_state.get('order_detail_id') else "📄 Коммерческое предложение"
                    )
                    st.rerun()
            else:
                if st.button("➕ Добавить в КП", use_container_width=True, key="metal_add_to_kp"):
                    if 'kp_items' not in st.session_state:
                        st.session_state.kp_items = []
                    item = {**params, **result}
                    item['calc_kind'] = 'metal'
                    item['quantity'] = params.get('kp_quantity', 1)
                    item['_name'] = _describe_metal_item_name(params)
                    item['_hardware'] = _describe_metal_item_hardware(params)
                    st.session_state.kp_items.append(item)
                    st.session_state.kp_flash_message = f"✅ В КП (позиций: {len(st.session_state.kp_items)})"
                    _kp_post_add_dialog(params_key='metal_calc_params', order_mode=bool(st.session_state.get('order_detail_id')))

            with st.expander("📊 Раскрой металла по группам толщины", expanded=True):
                steel = result['steel_detail']
                rows = []
                for group_key, group_label in (('leaf', 'Полотно'), ('box', 'Короб'), ('other', 'Остальные')):
                    g = steel[group_key]
                    rows.append({
                        'Группа': group_label, 'Толщина, мм': g['thickness'],
                        'Площадь/дверь, м²': g['area_per_door_m2'],
                        'Листов на партию': g['sheets_needed'],
                        'Себест. металла/дверь, ₽': g['cost_per_door'],
                    })
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

            with st.expander("📋 Структура себестоимости"):
                articles_data = [{'Статья': name, 'Сумма, ₽': data['sum'], 'Прим.': data['unit']}
                                  for name, data in result['articles'].items()]
                st.dataframe(pd.DataFrame(articles_data), use_container_width=True, hide_index=True)
        else:
            st.caption("👈 Заполните параметры слева и нажмите «Рассчитать»")


# ============================================================================
# КАЛЬКУЛЯТОР МЕЖКОМНАТНЫХ ДВЕРЕЙ
# ============================================================================
DEFAULT_INTERIOR_PARAMS = {
    'custom_name': '',
    'series': 's', 'model_id': None, 'variant_idx': None, 'color_idx': None,
    'width_mm': 800, 'height_mm': icalc.imcost.BASE_HEIGHT_MM,
    'height_idx': None, 'leaf900': False, 'long_trim': False, 'nonstd': False,
    'decor_tier_idx': None, 'hw_check': {}, 'hw_radio': None, 'trim_qty': {}, 'batch_qty': 1,
    'kp_quantity': 1, 'kp_qty_same_as_batch': True,
    'n1_cfg': None, 'n1_size': None, 'n1_leaf900': False, 'n1_edge': False,
    'n1_color': False, 'n1_thcolor': False, 'n1_hinge': None, 'n1_latch': False,
    'overhead': icalc.DEFAULT_OVERHEAD, 'margin_percent': icalc.DEFAULT_MARGIN_PERCENT,
    'custom_extras': [],
    'has_stopper': False, 'hinge_ajax_qty': 0, 'has_handle_ajax': False, 'has_latch_ajax': False,
}

# Режим «Только погонаж» (без полотна) — отдельный набор параметров/состояния,
# не смешивается с DEFAULT_INTERIOR_PARAMS, чтобы переключение режима на
# странице не затирало друг другу trim_qty/series. Решение пользователя
# 2026-08-04: иногда приходит готовый заказ клиента, где полотна и погонаж
# заказаны отдельно (возможно в разных цветах) — нужна позиция КП без двери.
MODE_DOOR = "🚪 Дверь (полотно + допы)"
MODE_TRIM_ONLY = "📦 Только погонаж"
DEFAULT_INTERIOR_TRIM_PARAMS = {
    'custom_name': '', 'series': 's', 'decor_tier_idx': None, 'trim_qty': {},
    'decor_color': 'base', 'custom_extras': [], 'kp_quantity': 1,
    'margin_percent': icalc.DEFAULT_MARGIN_PERCENT,
}

# Режим «Конструктор» — свободная сборка полотна из деталей (стоевая/поперечная/
# планка/вставки), не привязано к каталожной модели. Решение пользователя
# 2026-08-05 (толчок — реальный чертёж МГ84.pdf, см. память
# project_interior_mg84_drawing_fix_2026_08_05): отдельный режим РЯДОМ с
# каталогом (не замена), для случаев без подходящей каталожной модели —
# сейчас это «нестандарт» без цены вообще, конструктор даёт реальную цену.
MODE_CONSTRUCT = "🧱 Конструктор"
DEFAULT_INTERIOR_CONSTRUCT_PARAMS = {
    'custom_name': '', 'width_mm': 700, 'height_mm': 2000,
    'sections': [{'type': 'filenka'}, {'type': 'filenka'}, {'type': 'filenka'}],
    'decor_color': 'base', 'production_load_factor': icalc.imcost.PRODUCTION_LOAD_FACTOR,
    'custom_extras': [], 'kp_quantity': 1,
    'has_stopper': False, 'hinge_ajax_qty': 0, 'has_handle_ajax': False, 'has_latch_ajax': False,
    'margin_percent': icalc.DEFAULT_MARGIN_PERCENT, 'overhead': icalc.DEFAULT_OVERHEAD,
}

# Щитовая ветка конструктора (2026-08-05, второй раунд) — принципиально другая
# конструкция (сплошное клеёное полотно, без рамки/вставок), своя форма params
# (нет 'sections') → отдельный calc_kind 'interior_construct_shchitovaya', не
# просто ветка внутри той же формы. См. imcost.calculate_shchitovaya_cost —
# ЧЕРНОВОЙ первый проход по себестоимости (не сверен с реальными ₽-выгрузками,
# см. предупреждение в UI ниже).
SHCHITOVAYA_SERIES_LABELS = {
    "a": "Серия А", "a10": "Серия А-10", "vpet": "Серия В-ПЭТ",
    "epet": "Серия Е-ПЭТ", "n1": "Серия Н-1",
}
DEFAULT_INTERIOR_CONSTRUCT_SHCHITOVAYA_PARAMS = {
    'custom_name': '', 'width_mm': 700, 'height_mm': 2000, 'series': 'a',
    'decor_color': 'base', 'custom_extras': [], 'kp_quantity': 1,
    'has_stopper': False, 'hinge_ajax_qty': 0, 'has_handle_ajax': False, 'has_latch_ajax': False,
    'margin_percent': icalc.DEFAULT_MARGIN_PERCENT, 'overhead': icalc.DEFAULT_OVERHEAD,
}

# ============================================================================
# ЕДИНЫЙ РЕЕСТР ВИДОВ РАСЧЁТА (calc_kind) — раньше 'metal'/'interior'/
# 'interior_trim'/'pp' проверялись вручную россыпью в ~9 разных местах
# (kind_config у кнопки ✏️, CALC_KIND_INFO истории, 7 буквальных кортежей
# ('metal', 'interior', 'interior_trim') для фильтров БДК/наряда-заказа) —
# каждый новый вид (как interior_trim, 2026-08-04) требовал найти и обновить
# их все руками. Решение пользователя 2026-08-05 (аудит архитектурных
# проблем): свести в один источник истины, остальное — производные от него.
# ============================================================================
CALC_KIND_REGISTRY = {
    'pp': {
        'default_params': DEFAULT_CALC_PARAMS, 'params_key': 'calc_params',
        'result_key': 'last_result', 'menu_label': "🚪 Калькулятор",
        'calc_choice': "Противопожарная", 'has_export': True, 'is_pp': True,
    },
    'metal': {
        'default_params': DEFAULT_METAL_PARAMS, 'params_key': 'metal_calc_params',
        'result_key': 'metal_last_result', 'menu_label': "🚪 Калькулятор",
        'calc_choice': "Входная", 'has_export': True, 'is_pp': False,
    },
    'interior': {
        'default_params': DEFAULT_INTERIOR_PARAMS, 'params_key': 'interior_calc_params',
        'result_key': 'interior_last_result', 'menu_label': "🚪 Калькулятор",
        'calc_choice': "Межкомнатная", 'has_export': True, 'is_pp': False,
    },
    'interior_trim': {
        'default_params': DEFAULT_INTERIOR_TRIM_PARAMS, 'params_key': 'interior_trim_params',
        'result_key': 'interior_trim_last_result', 'menu_label': "🚪 Калькулятор",
        'calc_choice': "Межкомнатная", 'has_export': False, 'is_pp': False,
    },
    'interior_construct': {
        'default_params': DEFAULT_INTERIOR_CONSTRUCT_PARAMS, 'params_key': 'interior_construct_params',
        'result_key': 'interior_construct_last_result', 'menu_label': "🚪 Калькулятор",
        'calc_choice': "Межкомнатная", 'has_export': True, 'is_pp': False,
    },
    'interior_construct_shchitovaya': {
        'default_params': DEFAULT_INTERIOR_CONSTRUCT_SHCHITOVAYA_PARAMS,
        'params_key': 'interior_construct_shchitovaya_params',
        'result_key': 'interior_construct_shchitovaya_last_result', 'menu_label': "🚪 Калькулятор",
        'calc_choice': "Межкомнатная", 'has_export': True, 'is_pp': False,
    },
}
# calc_kind, НЕ являющиеся ПП (входные/межкомнатные/только-погонаж) — раньше буквальный
# кортеж ('metal', 'interior', 'interior_trim') повторялся в 7 разных местах (БДК-компания /
# ПП-only фильтры наряда-заказа). Используется как `calc_kind in/not in NON_PP_CALC_KINDS`.
NON_PP_CALC_KINDS = tuple(k for k, v in CALC_KIND_REGISTRY.items() if not v['is_pp'])
# Форма (default_params, params_key, result_key, target_menu, calc_choice) — под кнопку ✏️
# «Редактировать позицию» в _render_kp_draft_editor() и _reopen_calculation() (история).
# calc_choice — значение внутреннего переключателя «Тип двери» на объединённой
# странице «🚪 Калькулятор» (см. main_calculator_page) — само по себе меню теперь
# одно на все 3 типа, поэтому недостаточно просто перейти на menu_label, нужно ещё
# заранее выставить нужный calc_choice, иначе откроется тот тип, что был выбран
# в прошлый раз (или ПП по умолчанию), а не тот, что реально считал позицию.
EDIT_KIND_CONFIG = {k: (v['default_params'], v['params_key'], v['result_key'],
                        v['menu_label'], v['calc_choice'])
                    for k, v in CALC_KIND_REGISTRY.items()}


def _render_trim_picker(s, params, key_prefix=''):
    """Погонаж (короб/наличник/добор/планки) — компактная сетка в 2-3 колонки
    внутри свёрнутого expander'а (решение пользователя 2026-08-04: список до
    11 позиций серии, каждая на всю ширину строки, занимал слишком много места).
    key_prefix различает виджеты в режиме «Дверь» и «Только погонаж» (иначе
    ключи number_input пересекались бы при общей серии/таблице погонажа)."""
    trim_tables = s.get('trim') or []
    if s.get('decor_tiers'):
        decor_tier_idx = params.get('decor_tier_idx')
        trim_tables = ([trim_tables[s['decor_tiers'][decor_tier_idx][2]]]
                        if decor_tier_idx is not None else [])
        if not trim_tables:
            st.caption("Выберите цветовую группу выше, чтобы увидеть подходящий погонаж.")
            return
    if not trim_tables:
        return
    selected_count = sum(1 for v in params.get('trim_qty', {}).values() if v and v > 0)
    label = "📦 Погонаж" + (f" — выбрано: {selected_count}" if selected_count else "")
    with st.expander(label, expanded=False):
        for tbl in trim_tables:
            st.caption(f"**{tbl['title']}**")
            sellable = [(i, name, price) for i, (name, price) in enumerate(tbl['items']) if price is not None]
            cols = st.columns(3)
            for pos, (i, name, price) in enumerate(sellable):
                key = f"{tbl['title']}|{i}"
                with cols[pos % 3]:
                    qty = st.number_input(name, 0.0, 20.0, float(params['trim_qty'].get(key, 0)),
                                           step=0.5, key=f"trim_{key_prefix}{tbl['title']}_{i}",
                                           help=f"{price}₽/шт (цена по прайсу)")
                    params['trim_qty'][key] = qty
            unsellable = [name for i, (name, price) in enumerate(tbl['items']) if price is None]
            if unsellable:
                st.caption("Нет цены: " + ", ".join(unsellable))


def _describe_trim_only_item_name(params):
    """Название позиции «только погонаж» для КП/списка — кэшируется в item['_name']."""
    s = icalc.get_series(params.get('series'))
    series_label = s['label'] if s else ''
    count = sum(1 for v in params.get('trim_qty', {}).values() if v and v > 0)
    color_opts = icalc.imcost.decor_options_for_series(params.get('series'))
    color_label = color_opts.get(params.get('decor_color'))
    color_part = f", цвет: {color_label}" if color_label else ''
    return f"Погонаж {series_label} ({count} поз.{color_part})"


def _render_trim_only_calculator():
    """Режим «Только погонаж» — отдельная позиция КП без полотна: набор
    коробов/наличников/доборов/планок по прайсу выбранной серии, своей ценой,
    опционально со своей цветовой пометкой (для закупки/производства — на
    расчёт цены не влияет, см. calculate_trim_only_cost)."""
    if 'interior_trim_params' not in st.session_state:
        st.session_state.interior_trim_params = DEFAULT_INTERIOR_TRIM_PARAMS.copy()
    params = st.session_state.interior_trim_params

    params['custom_name'] = st.text_input(
        "Название позиции (необязательно)", value=params.get('custom_name', ''),
        key="interior_trim_custom_name", placeholder="Например: Погонаж на склад",
        help="Если оставить пустым — используется автоназвание по параметрам.")

    series_options = list(icalc.DOOR_SERIES.keys())
    params['series'] = st.selectbox(
        "Серия (определяет прайс погонажа)", series_options,
        format_func=lambda k: icalc.DOOR_SERIES[k]['label'],
        index=_idx(series_options, params.get('series', 's')), key="interior_trim_series")
    s = icalc.get_series(params['series'])

    if s.get('decor_tiers'):
        tier_labels = [f"{label} (+{add}₽)" for label, add, _ in s['decor_tiers']]
        t_opts = [-1] + list(range(len(s['decor_tiers'])))
        params['decor_tier_idx'] = st.selectbox(
            "Цветовая группа корпуса (влияет на прайс погонажа)", t_opts,
            format_func=lambda i: "— выбрать —" if i == -1 else tier_labels[i],
            index=t_opts.index(params['decor_tier_idx']) if params['decor_tier_idx'] in t_opts else 0,
            key="interior_trim_decor_tier")
        if params['decor_tier_idx'] == -1:
            params['decor_tier_idx'] = None

    _render_trim_picker(s, params, key_prefix='only_')

    color_opts = icalc.imcost.decor_options_for_series(params['series'])
    color_keys = list(color_opts.keys())
    params['decor_color'] = st.selectbox(
        "Цвет плёнки погонажа", color_keys, format_func=lambda k: color_opts[k],
        index=_idx(color_keys, params.get('decor_color', 'base')), key="interior_trim_decor_color",
        help="Цена погонажа в прайсе от цвета не зависит — это пометка, какой цвет плёнки "
             "нужно использовать при раскрое (для случаев, когда заказан отдельно от полотна, "
             "возможно в другом цвете). Список цветов тот же, что и у полотна этой серии.")

    with st.container(border=True):
        _render_custom_extras(params, 'interior_trim_params',
                               catalog_items=db.get_custom_interior_hardware())

    params['kp_quantity'] = st.number_input(
        "Количество (комплектов позиции)", min_value=1, value=params.get('kp_quantity', 1),
        key="interior_trim_kp_quantity")

    if st.button("🔄 Рассчитать", type="primary", use_container_width=True, key="interior_trim_calc_btn"):
        st.session_state.interior_trim_last_result = icalc.calculate_trim_only_cost(params)

    if 'interior_trim_last_result' in st.session_state:
        result = st.session_state.interior_trim_last_result
        if result.get('blocked'):
            st.warning("⚠️ Выберите хотя бы одну позицию погонажа выше.")
        else:
            c1, c2 = st.columns(2)
            c1.metric("💵 Себестоимость (прайс)", f"{result['total_cost']:,.0f} ₽".replace(",", " "))
            c2.metric("💰 Цена продажи", f"{result['selling_price']:,.0f} ₽".replace(",", " "))
            st.caption(f"Маржа: {result['margin']:,.0f} ₽ ({result['margin_percent']*100:.0f}%)"
                       .replace(",", " "))
            with st.expander("📋 Состав позиции", expanded=True):
                articles_data = [{'Статья': name, 'Сумма, ₽': data['sum'], 'Прим.': data['unit']}
                                  for name, data in result['articles'].items()]
                st.dataframe(pd.DataFrame(articles_data), use_container_width=True, hide_index=True)

            trim_edit_idx = st.session_state.get('kp_edit_index')
            if (trim_edit_idx is not None and 'kp_items' in st.session_state
                    and trim_edit_idx < len(st.session_state.kp_items)
                    and st.session_state.kp_items[trim_edit_idx].get('calc_kind') == 'interior_trim'):
                if st.button("💾 Сохранить изменения в позиции", use_container_width=True,
                             type="primary", key="interior_trim_save_edit"):
                    item = {**params, **result}
                    item['calc_kind'] = 'interior_trim'
                    item['quantity'] = st.session_state.kp_items[trim_edit_idx].get('quantity', 1)
                    item['_name'] = _describe_trim_only_item_name(params)
                    item['_hardware'] = ''
                    st.session_state.kp_items[trim_edit_idx] = item
                    st.session_state.pop('kp_edit_index', None)
                    st.session_state.pop('kp_inline_edit_idx', None)
                    st.session_state.kp_flash_message = (
                        f"✅ Позиция №{trim_edit_idx + 1} обновлена в текущем КП. "
                        f"⚠️ Это ещё не сохранено в базу — на странице «Коммерческое предложение» "
                        f"нажмите «💾 Сохранить черновик» (или «📥 Сформировать КП»)."
                    )
                    st.session_state._force_menu = (
                        "📁 Заказ" if st.session_state.get('order_detail_id') else "📄 Коммерческое предложение"
                    )
                    st.rerun()
            else:
                if st.button("➕ Добавить в КП", use_container_width=True, key="interior_trim_add_to_kp"):
                    if 'kp_items' not in st.session_state:
                        st.session_state.kp_items = []
                    item = {**params, **result}
                    item['calc_kind'] = 'interior_trim'
                    item['quantity'] = params.get('kp_quantity', 1)
                    item['_name'] = _describe_trim_only_item_name(params)
                    item['_hardware'] = ''
                    st.session_state.kp_items.append(item)
                    # rerun+flash — см. комментарий у межкомнатного калькулятора: на странице
                    # заказа КП рисуется выше этого калькулятора в том же прогоне.
                    st.session_state.kp_flash_message = f"✅ В КП (позиций: {len(st.session_state.kp_items)})"
                    st.rerun()

            if st.button("💾 Сохранить расчёт", use_container_width=True, key="interior_trim_save_calc"):
                try:
                    calc_data = {
                        **params, **result, 'calc_kind': 'interior_trim',
                        'door_type': f"trim_{params.get('series', '')}",
                        'width': 0, 'height': 0, 'panels': 1,
                    }
                    calc_id = db.save_calculation(st.session_state.user['id'], calc_data)
                    st.success(f"✅ Сохранён (ID: {calc_id})")
                except Exception as e:
                    st.error(f"Ошибка: {e}")


def _describe_construct_item_name(params):
    """Название позиции «Конструктор» для КП/списка — кэшируется в item['_name']."""
    sections = params.get('sections') or []
    n = len(sections)
    n_filenka = sum(1 for s in sections if s.get('type') == 'filenka')
    n_glass = n - n_filenka
    parts_summary = []
    if n_filenka:
        parts_summary.append(f"филёнка×{n_filenka}")
    if n_glass:
        parts_summary.append(f"стекло×{n_glass}")
    summary = ", ".join(parts_summary) if parts_summary else f"{n} вставок"
    return (f"Конструктор {params.get('width_mm', 0)}×{params.get('height_mm', 0)} "
            f"({summary})")


def _construct_karkas_visual_html(sections, section_heights):
    """Пропорциональная HTML/CSS-схема каркасного полотна (декоративная, не
    кликабельная — в проекте нет custom JS-компонента для клика по пикселю,
    см. план 2026-08-05 второго раунда конструктора). Высоты блоков —
    flex-grow пропорционально реальным section_heights (тот же источник, что
    и расчёт — imcost.construct_section_heights), не отдельная догадка."""
    total_h = sum(section_heights) or 1
    rows = []
    for sec, h in zip(sections, section_heights):
        grow = max(h / total_h * 100, 6)
        if sec['type'] == 'glass':
            bg = "repeating-linear-gradient(135deg,#cfe8f3,#cfe8f3 6px,#eef7fb 6px,#eef7fb 12px)"
            label = "Стекло"
        else:
            bg = "#c9a679"
            label = "Филёнка"
        rows.append(
            f'<div style="flex-grow:{grow};background:{bg};border:1px solid #8a7a68;'
            f'display:flex;align-items:center;justify-content:center;min-height:22px;'
            f'font-size:11px;color:#3a2e1f;">{label}</div>')
    seam = '<div style="height:4px;background:#5a4632;"></div>'
    frame = ('<div style="height:14px;background:#5a4632;display:flex;align-items:center;'
             'justify-content:center;color:#fff;font-size:9px;letter-spacing:.03em;">{}</div>')
    body = seam.join(rows)
    return (
        '<div style="display:flex;flex-direction:column;height:300px;width:130px;'
        'margin:0 auto;border:2px solid #3a2e1f;">'
        + frame.format("ПОПЕРЕЧНАЯ")
        + f'<div style="flex:1;display:flex;flex-direction:column;overflow:hidden;">{body}</div>'
        + frame.format("ПОРОГ")
        + '</div>'
    )


def _construct_shchitovaya_visual_html(width_mm, height_mm):
    """Простой пропорциональный прямоугольник для щитовой ветки — без
    внутренних секций, честно отражает «нет рамки/вставок» в этой
    конструкции (в отличие от каркасной)."""
    scale = 260 / max(height_mm, 1)
    w_px = max(round(width_mm * scale), 40)
    return (
        f'<div style="width:{w_px}px;height:260px;margin:0 auto;background:#c9a679;'
        f'border:2px solid #3a2e1f;display:flex;align-items:center;justify-content:center;'
        f'color:#3a2e1f;font-size:12px;text-align:center;">Щит<br>{width_mm}×{height_mm} мм</div>'
    )


def _render_construct_tail(params, *, calc_kind, key_ns, calc_fn, describe_fn,
                            reason_labels, mc_result_fn=None):
    """Общий хвост обеих веток конструктора (Ajax-фурнитура/доп.позиции/
    кол-во/расчёт/результат/КП/сохранение) — вынесено, чтобы не дублировать
    ~80 строк между _render_construct_karkas_ui и _render_construct_shchitovaya_ui
    (решение пользователя 2026-08-05, второй раунд: обе конструкции в v1)."""
    result_key = f"{key_ns}_last_result"

    st.caption("**Универсальная фурнитура (Ajax)**")
    uf1, uf2 = st.columns(2)
    with uf1:
        params['has_stopper'] = st.checkbox(
            f"{icalc.DOOR_STOPPER_PUNTO[0]} (+{icalc.DOOR_STOPPER_PUNTO[1]}₽)",
            value=params.get('has_stopper', False), key=f"{key_ns}_has_stopper")
        params['has_handle_ajax'] = st.checkbox(
            f"{icalc.HANDLE_AJAX[0]} (+{icalc.HANDLE_AJAX[1]}₽)",
            value=params.get('has_handle_ajax', False), key=f"{key_ns}_has_handle_ajax")
    with uf2:
        params['hinge_ajax_qty'] = st.selectbox(
            f"{icalc.HINGE_AJAX[0]} ({icalc.HINGE_AJAX[1]}₽/шт)", icalc.HINGE_AJAX_QTY_OPTIONS,
            index=icalc.HINGE_AJAX_QTY_OPTIONS.index(params.get('hinge_ajax_qty', 0))
            if params.get('hinge_ajax_qty', 0) in icalc.HINGE_AJAX_QTY_OPTIONS else 0,
            key=f"{key_ns}_hinge_ajax_qty")
        params['has_latch_ajax'] = st.checkbox(
            f"{icalc.LATCH_AJAX[0]} (+{icalc.LATCH_AJAX[1]}₽)",
            value=params.get('has_latch_ajax', False), key=f"{key_ns}_has_latch_ajax")

    with st.container(border=True):
        _render_custom_extras(params, f'{key_ns}_params',
                               catalog_items=db.get_custom_interior_hardware())

    params['kp_quantity'] = st.number_input(
        "Количество (шт)", min_value=1, value=params.get('kp_quantity', 1),
        key=f"{key_ns}_kp_quantity")

    if st.button("🔄 Рассчитать", type="primary", use_container_width=True, key=f"{key_ns}_calc_btn"):
        st.session_state[result_key] = calc_fn(params)

    if result_key in st.session_state:
        result = st.session_state[result_key]
        if result.get('blocked'):
            st.warning(f"⚠️ {reason_labels.get(result.get('reason'), 'Расчёт недоступен.')}")
        else:
            c1, c2 = st.columns(2)
            c1.metric("💵 Себестоимость", f"{result['total_with_overhead']:,.0f} ₽".replace(",", " "))
            c2.metric("💰 Цена продажи", f"{result['selling_price']:,.0f} ₽".replace(",", " "))
            st.caption(f"Маржа: {result['margin']:,.0f} ₽ ({result['margin_percent']*100:.0f}%)"
                       .replace(",", " "))
            with st.expander("📋 Структура себестоимости", expanded=True):
                articles_data = [{'Статья': name, 'Сумма, ₽': data['sum'], 'Прим.': data['unit']}
                                  for name, data in result['articles'].items()]
                st.dataframe(pd.DataFrame(articles_data), use_container_width=True, hide_index=True)

            if mc_result_fn is not None:
                mc_result = mc_result_fn(params)
                if mc_result and mc_result.get('blocked') is False:
                    excel_buf = generate_interior_spec_excel(
                        params, result, mc_result, size_label=describe_fn(params))
                    spec_name_part = (params.get('custom_name') or '').strip() or "constructor"
                    st.download_button(
                        "📥 Скачать Excel (спецификация)", data=excel_buf,
                        file_name=f"дверь_{spec_name_part}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True, key=f"{key_ns}_download_spec")

            edit_idx = st.session_state.get('kp_edit_index')
            if (edit_idx is not None and 'kp_items' in st.session_state
                    and edit_idx < len(st.session_state.kp_items)
                    and st.session_state.kp_items[edit_idx].get('calc_kind') == calc_kind):
                if st.button("💾 Сохранить изменения в позиции", use_container_width=True,
                             type="primary", key=f"{key_ns}_save_edit"):
                    item = {**params, **result}
                    item['calc_kind'] = calc_kind
                    item['quantity'] = st.session_state.kp_items[edit_idx].get('quantity', 1)
                    item['_name'] = describe_fn(params)
                    item['_hardware'] = ''
                    st.session_state.kp_items[edit_idx] = item
                    st.session_state.pop('kp_edit_index', None)
                    st.session_state.pop('kp_inline_edit_idx', None)
                    st.session_state.kp_flash_message = (
                        f"✅ Позиция №{edit_idx + 1} обновлена в текущем КП. "
                        f"⚠️ Это ещё не сохранено в базу — на странице «Коммерческое предложение» "
                        f"нажмите «💾 Сохранить черновик» (или «📥 Сформировать КП»)."
                    )
                    st.session_state._force_menu = (
                        "📁 Заказ" if st.session_state.get('order_detail_id') else "📄 Коммерческое предложение"
                    )
                    st.rerun()
            else:
                if st.button("➕ Добавить в КП", use_container_width=True, key=f"{key_ns}_add_to_kp"):
                    if 'kp_items' not in st.session_state:
                        st.session_state.kp_items = []
                    item = {**params, **result}
                    item['calc_kind'] = calc_kind
                    item['quantity'] = params.get('kp_quantity', 1)
                    item['_name'] = describe_fn(params)
                    item['_hardware'] = ''
                    st.session_state.kp_items.append(item)
                    st.session_state.kp_flash_message = f"✅ В КП (позиций: {len(st.session_state.kp_items)})"
                    st.rerun()

            if st.button("💾 Сохранить расчёт", use_container_width=True, key=f"{key_ns}_save_calc"):
                try:
                    calc_data = {
                        **params, **result, 'calc_kind': calc_kind,
                        'door_type': key_ns, 'width': 0, 'height': 0, 'panels': 1,
                    }
                    calc_id = db.save_calculation(st.session_state.user['id'], calc_data)
                    st.success(f"✅ Сохранён (ID: {calc_id})")
                except Exception as e:
                    st.error(f"Ошибка: {e}")


def _render_construct_karkas_ui(params):
    """Каркасная ветка конструктора — рама (стоевая/поперечная/порог) + N
    вставок (филёнка/стекло) через палитру блоков. Апгрейд 2026-08-05
    (второй раунд): пропорциональная визуальная схема (см.
    _construct_karkas_visual_html) + ручной override высоты на блок вместо
    деления строго поровну (drag-resize мышью недоступен в этом стеке —
    см. план, решение пользователя)."""
    st.info("🧱 Свободная сборка полотна: стоевая + поперечная + N вставок (филёнка/стекло), "
            "разделённых планками. Один проверенный профиль рамки (по реальному чертежу МГ-84) — "
            "для нестандартных размеров/раскладок, которых нет в каталоге.")

    params['custom_name'] = st.text_input(
        "Название позиции (необязательно)", value=params.get('custom_name', ''),
        key="interior_construct_custom_name", placeholder="Например: Дверь по инд. размеру",
        help="Если оставить пустым — используется автоназвание по параметрам.")

    c1, c2 = st.columns(2)
    with c1:
        params['width_mm'] = st.number_input(
            "Ширина полотна, мм", min_value=400, max_value=1500,
            value=params.get('width_mm', 700), step=10, key="interior_construct_width")
    with c2:
        params['height_mm'] = st.number_input(
            "Высота полотна, мм", min_value=1500, max_value=2500,
            value=params.get('height_mm', 2000), step=10, key="interior_construct_height")

    glass_seal_labels = {"contour": "по контуру", "none": "без уплотнителя", "one_edge": "с одной кромки"}
    glass_seal_keys = list(glass_seal_labels.keys())
    glass_color_keys = list(icalc.imcost.GLASS_COLORS.keys())

    # Палитра блоков + сборка сверху вниз (вместо формы «число вставок») —
    # решение пользователя 2026-08-05 (уточнение: «мы планировали схему-
    # конструктор, с блоками, которые я могу выбирать»). Стоевая/поперечная/
    # порог — фиксированная рама, показана как контекст, не блок палитры.
    # Планка — автоматический шов МЕЖДУ соседними вставками (физически не
    # может стоять сама по себе — см. чертёж МГ-84), поэтому в палитре только
    # 2 добавляемых типа. _uid — стабильный ключ виджета на блок (не индекс),
    # список может расти/сжиматься/переставляться — см. память проекта
    # feedback_index_keyed_widget_list_bug.
    sections = list(params.get('sections') or [])
    for sec in sections:
        if '_uid' not in sec:
            sec['_uid'] = uuid.uuid4().hex

    st.markdown("**🧱 Палитра блоков**")
    at_limit = len(sections) >= 4
    pc1, pc2, pc3 = st.columns([1, 1, 2])
    with pc1:
        if st.button("🪟 + Стекло", use_container_width=True, key="interior_construct_add_glass",
                     disabled=at_limit):
            sections.append({'_uid': uuid.uuid4().hex, 'type': 'glass',
                              'glass_color': 'satin', 'glass_seal': 'contour'})
            params['sections'] = sections
            st.rerun()
    with pc2:
        if st.button("🪵 + Филёнка", use_container_width=True, key="interior_construct_add_filenka",
                     disabled=at_limit):
            sections.append({'_uid': uuid.uuid4().hex, 'type': 'filenka'})
            params['sections'] = sections
            st.rerun()
    with pc3:
        st.caption(f"Блоков: {len(sections)} (максимум 4). Планка добавляется автоматически "
                   "швом между соседними вставками.")

    if not sections:
        st.warning("⚠️ Добавьте хотя бы одну вставку из палитры выше.")
    else:
        section_heights, height_blocked_reason = icalc.imcost.construct_section_heights(
            params['height_mm'], sections)
        schema_col, list_col = st.columns([1, 2])
        with schema_col:
            if section_heights:
                st.markdown(_construct_karkas_visual_html(sections, section_heights),
                             unsafe_allow_html=True)
            else:
                st.caption("Схема недоступна — сумма высот секций превышает высоту полотна.")
            st.caption("Пропорции — реальные (по расчёту). Управление — через список справа "
                       "(клик по картинке не поддержан техстеком проекта).")
        with list_col:
            st.caption("**Сборка (сверху вниз)**")
            st.caption("▬ Поперечная (рама)")
            for i, sec in enumerate(sections):
                uid = sec['_uid']
                if i > 0:
                    st.caption("— планка (шов) —")
                icon = "🪟" if sec['type'] == 'glass' else "🪵"
                label = "Стекло" if sec['type'] == 'glass' else "Филёнка"
                bc1, bc2 = st.columns([3, 1])
                with bc1:
                    st.write(f"{icon} **{label}** (блок {i + 1})")
                with bc2:
                    if st.button("✕", key=f"interior_construct_sec_remove_{uid}",
                                 help="Убрать блок", disabled=len(sections) <= 1):
                        sections = [s for s in sections if s['_uid'] != uid]
                        params['sections'] = sections
                        st.rerun()
                if sec['type'] == 'glass':
                    gc1, gc2 = st.columns(2)
                    with gc1:
                        sec['glass_color'] = st.selectbox(
                            "Цвет", glass_color_keys, format_func=lambda k: icalc.imcost.GLASS_COLORS[k][0],
                            index=_idx(glass_color_keys, sec.get('glass_color', 'satin')),
                            key=f"interior_construct_sec_glasscolor_{uid}")
                    with gc2:
                        sec['glass_seal'] = st.selectbox(
                            "Уплотнитель", glass_seal_keys, format_func=lambda k: glass_seal_labels[k],
                            index=_idx(glass_seal_keys, sec.get('glass_seal', 'contour')),
                            key=f"interior_construct_sec_seal_{uid}")
                height_val = st.number_input(
                    "Высота секции, мм (0 = авто, поровну от остатка)", min_value=0,
                    max_value=int(params['height_mm']), value=int(sec.get('height_mm') or 0), step=10,
                    key=f"interior_construct_sec_height_{uid}")
                sec['height_mm'] = height_val or None
            st.caption("▬ Порог (рама)")
            if height_blocked_reason == "section_height_overflow":
                st.error("⚠️ Сумма заданных высот секций превышает доступную высоту полотна — "
                          "уменьшите override-значения или увеличьте высоту двери.")
    params['sections'] = sections

    film_keys = list(icalc.imcost.FILM_COLORS.keys())
    params['decor_color'] = st.selectbox(
        "Цвет плёнки", film_keys, format_func=lambda k: icalc.imcost.FILM_COLORS[k][0],
        index=_idx(film_keys, params.get('decor_color', 'base')), key="interior_construct_decor_color")

    params['production_load_factor'] = st.slider(
        "Коэффициент загрузки производства, %", 10, 100,
        int(params.get('production_load_factor', icalc.imcost.PRODUCTION_LOAD_FACTOR) * 100), step=5,
        key="interior_construct_load_pct",
        help="Труд (Стоевая/Поперечная) считается от ставки «при 100% загрузке» и делится на этот "
             "коэффициент — при неполной загрузке участка реальная стоимость труда выше.") / 100

    reason_labels = {
        "incomplete_params": "Заполните ширину/высоту и хотя бы одну вставку.",
        "width_too_small": "Ширина слишком мала для рамки — увеличьте ширину.",
        "height_too_small_for_sections": "Высота слишком мала для выбранного числа вставок — "
                                          "уменьшите число вставок или увеличьте высоту.",
        "section_height_overflow": "Сумма заданных высот секций превышает высоту полотна — "
                                    "уменьшите override-значения.",
        "geometry_error": "Размеры не подходят для сборки.",
    }
    _render_construct_tail(
        params, calc_kind='interior_construct', key_ns='interior_construct',
        calc_fn=icalc.calculate_construct_cost, describe_fn=_describe_construct_item_name,
        reason_labels=reason_labels,
        mc_result_fn=lambda p: icalc.imcost.calculate_construct_leaf_cost(
            p['width_mm'], p['height_mm'], p['sections'], p.get('decor_color', 'base')))


def _describe_construct_shchitovaya_item_name(params):
    """Название позиции «Конструктор (щитовая)» для КП/списка."""
    series_label = SHCHITOVAYA_SERIES_LABELS.get(params.get('series', 'a'), params.get('series', ''))
    return (f"Конструктор (щит) {params.get('width_mm', 0)}×{params.get('height_mm', 0)}, "
            f"{series_label}")


def _render_construct_shchitovaya_ui(params):
    """Щитовая ветка конструктора — сплошное клеёное полотно (каркас-МДФ +
    пенопласт + 2 ламинированные панели), без рамки/вставок — принципиально
    другая конструкция, чем каркасная. Себестоимость — imcost.
    calculate_shchitovaya_cost(), ЧЕРНОВОЙ первый проход (не сверен ни с
    одной реальной ₽-выгрузкой) — впервые формирует реальную цену клиенту
    (раньше использовался только в справочной панели), поэтому
    предупреждение показано прямо в UI, не только в комментариях кода.
    Решение пользователя 2026-08-05 (второй раунд): включить в v1."""
    st.warning("⚠️ Черновой расчёт себестоимости щитовой двери — материалы/формулы взяты из "
               "тех.карты производства, но НЕ сверены ни с одной реальной ₽-выгрузкой (в отличие "
               "от каталожных моделей серии «М»). Кромка и молдинг не оценены (цена неизвестна).")

    params['custom_name'] = st.text_input(
        "Название позиции (необязательно)", value=params.get('custom_name', ''),
        key="interior_construct_shchitovaya_custom_name", placeholder="Например: Щитовая по инд. размеру",
        help="Если оставить пустым — используется автоназвание по параметрам.")

    width_options = [600, 700, 800, 900]
    c1, c2 = st.columns(2)
    with c1:
        params['width_mm'] = st.selectbox(
            "Ширина полотна, мм", width_options,
            index=_idx(width_options, params.get('width_mm', 700)),
            key="interior_construct_shchitovaya_width",
            help="Ограничено 4 ширинами, подтверждёнными тех.картой — за их пределами расчёт "
                 "пенопласта уходит в грубое приближение.")
    with c2:
        params['height_mm'] = st.number_input(
            "Высота полотна, мм", min_value=1500, max_value=2500,
            value=params.get('height_mm', 2000), step=10, key="interior_construct_shchitovaya_height")

    series_keys = list(SHCHITOVAYA_SERIES_LABELS.keys())
    params['series'] = st.selectbox(
        "Серия (толщина каркаса/щита)", series_keys, format_func=lambda k: SHCHITOVAYA_SERIES_LABELS[k],
        index=_idx(series_keys, params.get('series', 'a')), key="interior_construct_shchitovaya_series")

    st.markdown(_construct_shchitovaya_visual_html(params['width_mm'], params['height_mm']),
                unsafe_allow_html=True)
    st.caption("Сплошное полотно — без внутренних секций (в отличие от каркасной ветки).")

    film_keys = list(icalc.imcost.FILM_COLORS.keys())
    params['decor_color'] = st.selectbox(
        "Цвет плёнки", film_keys, format_func=lambda k: icalc.imcost.FILM_COLORS[k][0],
        index=_idx(film_keys, params.get('decor_color', 'base')), key="interior_construct_shchitovaya_decor_color")

    reason_labels = {
        "incomplete_params": "Заполните ширину/высоту.",
    }
    _render_construct_tail(
        params, calc_kind='interior_construct_shchitovaya', key_ns='interior_construct_shchitovaya',
        calc_fn=icalc.calculate_construct_shchitovaya_cost,
        describe_fn=_describe_construct_shchitovaya_item_name, reason_labels=reason_labels,
        mc_result_fn=lambda p: icalc.construct_shchitovaya_mc_result(
            p['width_mm'], p['height_mm'], p.get('series', 'a'), p.get('decor_color', 'base')))


def _render_construct_calculator():
    """Режим «Конструктор» — переключатель каркасная/щитовая конструкция
    (решение пользователя 2026-08-05, второй раунд: обе ветки в v1), каждая
    со своим calc_kind/params (см. CALC_KIND_REGISTRY)."""
    if 'interior_construct_params' not in st.session_state:
        st.session_state.interior_construct_params = DEFAULT_INTERIOR_CONSTRUCT_PARAMS.copy()
        st.session_state.interior_construct_params['sections'] = [
            dict(s) for s in DEFAULT_INTERIOR_CONSTRUCT_PARAMS['sections']]
    if 'interior_construct_shchitovaya_params' not in st.session_state:
        st.session_state.interior_construct_shchitovaya_params = \
            DEFAULT_INTERIOR_CONSTRUCT_SHCHITOVAYA_PARAMS.copy()

    construction_type = st.radio(
        "Конструкция", ["karkas", "shchitovaya"],
        format_func=lambda k: "🖼️ Каркасная (рама + вставки)" if k == "karkas"
        else "🚪 Щитовая (сплошное полотно)",
        horizontal=True, key="interior_construct_type")

    if construction_type == "karkas":
        _render_construct_karkas_ui(st.session_state.interior_construct_params)
    else:
        _render_construct_shchitovaya_ui(st.session_state.interior_construct_shchitovaya_params)


def interior_door_calculator_page():
    st.title("🚪 Калькулятор межкомнатной двери")
    _calc_help_popover('interior')
    st.caption("Цена берётся из прайса линейки (опт VIP) + допы. Если под ТЗ клиента подходящей "
               "модели нет — можно собрать в «🧱 Конструкторе» (свободные размеры/вставки) вместо "
               "передачи на индивидуальный просчёт технологу.")

    # Оверрайды цен из админки — применяются перед каждым рендером страницы,
    # идемпотентно (см. interior_material_cost.py: apply_price_overrides()),
    # ДО ветвления по режиму — «Только погонаж»/«Конструктор» тоже читают цены прайса.
    icalc.imcost.apply_price_overrides(db.get_interior_price_overrides())
    icalc.apply_price_overrides(db.get_interior_catalog_overrides())
    icalc.apply_label_overrides(db.get_label_overrides('межкомнатка-каталог'))
    apply_shared_material_overrides()

    calc_mode = st.radio("Режим", [MODE_DOOR, MODE_TRIM_ONLY, MODE_CONSTRUCT], horizontal=True,
                          key="interior_calc_mode",
                          help="«Только погонаж» — отдельная позиция КП без полотна, для случаев, "
                               "когда полотна и погонаж заказаны отдельно. «Конструктор» — свободная "
                               "сборка полотна из деталей для нестандартных случаев (см. память проекта).")
    if calc_mode == MODE_TRIM_ONLY:
        _render_trim_only_calculator()
        return
    if calc_mode == MODE_CONSTRUCT:
        _render_construct_calculator()
        return

    if 'interior_calc_params' not in st.session_state:
        st.session_state.interior_calc_params = DEFAULT_INTERIOR_PARAMS.copy()
    params = st.session_state.interior_calc_params

    params['custom_name'] = st.text_input(
        "Название двери (необязательно)", value=params.get('custom_name', ''),
        key="interior_custom_name", placeholder="Например: Дверь склад №3",
        help="Если оставить пустым — используется автоназвание по параметрам. "
             "Сохраняется в историю расчётов и переносится в КП.")

    c_title, c_reset = st.columns([5, 1])
    with c_reset:
        if st.button("🆕 Сброс", use_container_width=True, key="interior_reset"):
            st.session_state.interior_calc_params = DEFAULT_INTERIOR_PARAMS.copy()
            st.session_state.pop('interior_last_result', None)
            st.rerun()

    col_form, col_result = st.columns([3, 2])

    with col_form:
        with st.container(border=True):
            st.markdown("**🚪 Серия**")
            series_keys = list(icalc.DOOR_SERIES.keys())
            new_series = st.radio(
                "Серия", series_keys, horizontal=True,
                format_func=lambda k: f"{icalc.DOOR_SERIES[k]['label']} ({icalc.DOOR_SERIES[k]['tpl']})",
                index=_idx(series_keys, params['series'], 0), key="interior_series_radio")
            if new_series != params['series']:
                params['series'] = new_series
                for k in ('model_id', 'variant_idx', 'color_idx', 'height_idx', 'decor_tier_idx',
                          'hw_radio', 'n1_hinge'):
                    params[k] = None
                params['leaf900'] = params['long_trim'] = params['nonstd'] = False
                params['n1_leaf900'] = params['n1_edge'] = params['n1_color'] = False
                params['n1_thcolor'] = params['n1_latch'] = False
                params['hw_check'] = {}
                params['trim_qty'] = {}
                params['n1_cfg'] = None

        s = icalc.get_series(params['series'])

        with st.container(border=True):
            st.markdown(f"**📐 Модель — серия {s['label']}**")
            st.caption(s['hint'])

            if s['type'] in ('variants', 'colors'):
                # плитка фото по ВСЕЙ серии сразу — искать похожую под ТЗ модель
                # по одному названию за раз в выпадающем списке неудобно и медленно
                # 8 в ряд — компактнее для серий с длинным списком моделей (напр. M,
                # 38 моделей), чтобы не листать долго. st.image по клику открывает
                # полноразмерный просмотр сам (встроенная функция Streamlit), поэтому
                # уменьшение тайла не мешает разглядеть узор двери. Подтверждено
                # пользователем 2026-07-27.
                TILE_COLS = 8
                photo_ratio = _series_photo_ratio(params['series'], [m['id'] for m in s['models']])
                tile_cols = st.columns(TILE_COLS)
                for i, m in enumerate(s['models']):
                    with tile_cols[i % TILE_COLS]:
                        photo = icalc.get_model_photo(params['series'], m['id'])
                        if photo:
                            st.image(_tile_photo(photo, photo_ratio), use_container_width=True)
                        else:
                            st.caption("Фото не найдено")
                        selected = params['model_id'] == m['id']
                        if s['type'] == 'variants':
                            price_caption = (f"от {min(p for _, p in m['variants']):,} ₽"
                                              .replace(",", " "))
                        else:
                            price_caption = f"{m['price']:,} ₽".replace(",", " ")
                        btn_label = ("✅ " if selected else "") + m['name']
                        if st.button(btn_label, key=f"modelbtn_{params['series']}_{m['id']}",
                                     use_container_width=True,
                                     type="primary" if selected else "secondary"):
                            params['model_id'] = m['id']
                            params['variant_idx'] = 0
                            if s['type'] == 'colors' and params['color_idx'] is None:
                                params['color_idx'] = 0
                            # без немедленного rerun плитка визуально "отстаёт" на один
                            # клик — сама кнопка успевает отрисоваться со старым стилем
                            # ДО того, как мы поменяли params в этом же прогоне
                            st.rerun()
                        st.caption(price_caption)

                if params['model_id'] is None and s['models']:
                    params['model_id'] = s['models'][0]['id']

                st.divider()
                if s['type'] == 'variants':
                    model = icalc.get_model(params['series'], params['model_id'])
                    variant_labels = [f"{name} — {price:,} ₽".replace(",", " ") for name, price in model['variants']]
                    v_idx = params['variant_idx'] if params['variant_idx'] is not None else 0
                    params['variant_idx'] = st.radio(
                        "Вариант", range(len(model['variants'])), format_func=lambda i: variant_labels[i],
                        index=v_idx if v_idx < len(model['variants']) else 0,
                        key=f"variant_{params['series']}_{params['model_id']}")
                else:
                    c_idx = params['color_idx'] if params['color_idx'] is not None else 0
                    params['color_idx'] = st.selectbox(
                        "Цвет ПЭТ-плёнки (включено, без наценки)", range(len(s['colors'])),
                        format_func=lambda i: s['colors'][i], index=c_idx,
                        key=f"color_{params['series']}")
            elif s['type'] == 'parts':
                cfg_names = list(s['configs'].keys())
                if params['n1_cfg'] not in cfg_names:
                    params['n1_cfg'] = cfg_names[0]
                params['n1_cfg'] = st.radio("Конфигурация", cfg_names,
                                             index=_idx(cfg_names, params['n1_cfg'], 0))
                cfg = s['configs'][params['n1_cfg']]
                sizes = cfg['leaf']['sizes'] + ['Нестандартный размер']
                size_choice = st.selectbox("Размер полотна", sizes,
                                            index=_idx(sizes, params['n1_size'], 0))
                params['n1_size'] = size_choice
                params['nonstd'] = (size_choice == 'Нестандартный размер')

                c1, c2 = st.columns(2)
                with c1:
                    st.caption(f"{cfg['leaf']['name']} — {cfg['leaf']['price']:,} ₽".replace(",", " "))
                    params['n1_leaf900'] = st.checkbox(f"Полотно 900мм (+{s['leaf900']}₽)",
                                                        value=params['n1_leaf900'])
                    params['n1_edge'] = st.checkbox(f"Кромка чёрная (+{cfg['leaf']['edge_black']}₽)",
                                                     value=params['n1_edge'])
                    st.caption(f"{cfg['box']['name']} — {cfg['box']['price']:,} ₽".replace(",", " "))
                    params['n1_color'] = st.checkbox(f"Цвет профиля чёрный, короб (+{cfg['box']['color_black']}₽)",
                                                      value=params['n1_color'])
                with c2:
                    st.caption(f"{cfg['threshold']['name']} — {cfg['threshold']['price']:,} ₽".replace(",", " "))
                    params['n1_thcolor'] = st.checkbox(
                        f"Цвет профиля чёрный, порог (+{cfg['threshold']['color_black']}₽)",
                        value=params['n1_thcolor'])
                    params['n1_latch'] = st.checkbox(f"{cfg['latch']['name']} (+{cfg['latch']['price']}₽)",
                                                      value=params['n1_latch'])

                hinge_labels = [f"{name} — {price:,} ₽".replace(",", " ") for name, price in cfg['hinges']]
                h_idx = params['n1_hinge'] if params['n1_hinge'] is not None else 0
                params['n1_hinge'] = st.radio("Петли", range(len(cfg['hinges'])),
                                               format_func=lambda i: hinge_labels[i], index=h_idx)

                # У серии "parts" нет своего model_id (нет выбора модели — комплект
                # собирается из позиций) — но для «Себестоимость по материалам»
                # (ищет params['model_id'] в LEAF_RECIPES, см. ниже) нужен какой-то
                # ключ. Используем выбранную конфигурацию НО/ВО — у неё РЕАЛЬНО разная
                # конструкция полотна (см. calculate_n1_no_cost/calculate_n1_vo_cost,
                # 2026-08-11), это не "фиктивный" model_id, а осмысленный выбор.
                params['model_id'] = 'n1_no' if 'НО' in params['n1_cfg'] else 'n1_vo'

        if s['type'] != 'parts':
            with st.container(border=True):
                st.markdown("**📏 Размер**")
                wc1, wc2 = st.columns(2)
                with wc1:
                    params['width_mm'] = st.selectbox(
                        "Ширина полотна, мм", icalc.imcost.STANDARD_WIDTHS_MM,
                        index=_idx(icalc.imcost.STANDARD_WIDTHS_MM, params.get('width_mm', 800), 2),
                        key="interior_width_mm",
                        help="Для стандартных серий на цену не влияет напрямую (наценка — из вилки "
                             "по высоте/«900мм» ниже, если есть) — нужно, чтобы понимать, под какой "
                             "именно размер считается себестоимость по материалам и спецификация.")
                with wc2:
                    params['height_mm'] = st.number_input(
                        "Высота полотна, мм", 1600, 2500,
                        params.get('height_mm', icalc.imcost.BASE_HEIGHT_MM), step=10,
                        key="interior_height_mm",
                        help="Информационно — реальная наценка по высоте берётся из вилки ниже, "
                             "если у серии она есть.")
                if not s.get('size_bracket_set'):
                    st.caption("В прайсе этой серии нет отдельной вилки под нестандартные размеры — "
                               "наценка уточняется у поставщика/менеджера отдельно.")
                else:
                    bset = icalc.SIZE_BRACKET_SETS[s['size_bracket_set']]
                    height_opts = [-1] + list(range(len(bset['heights'])))
                    params['height_idx'] = st.selectbox(
                        "Вилка по высоте (наценка)", height_opts,
                        format_func=lambda i: "— в базовой цене —" if i == -1 else
                        f"{bset['heights'][i][0]} (+{bset['heights'][i][1]}₽)",
                        index=height_opts.index(params['height_idx']) if params['height_idx'] in height_opts else 0)
                    if params['height_idx'] == -1:
                        params['height_idx'] = None
                    # leaf900 больше не отдельный чекбокс — выводится из ширины полотна
                    # выше (900мм = наценка, любая другая ширина = без наценки), чтобы
                    # не приходилось задавать одно и то же дважды (решение пользователя
                    # 2026-08-03 — "поженить" реальный выбор с расчётом).
                    params['leaf900'] = (params['width_mm'] == 900)
                    c1, c2 = st.columns(2)
                    with c1:
                        if params['leaf900']:
                            st.caption(f"✅ Полотно 900мм — наценка +{bset['leaf900']}₽ (из ширины выше)")
                        else:
                            st.caption("Полотно не 900мм — наценки нет")
                    with c2:
                        if bset['trim_over_2400_pct']:
                            params['long_trim'] = st.checkbox(
                                f"Длина погонажа до 2400мм (+{int(bset['trim_over_2400_pct']*100)}%)",
                                value=params['long_trim'])
                        else:
                            params['long_trim'] = False
                    params['nonstd'] = st.checkbox(
                        "🛑 Нестандарт с шагом 10мм (не более 2300×1000) — индивидуальный просчёт",
                        value=params['nonstd'])

        with st.container(border=True):
            st.markdown("**🧩 Допы**")
            if s.get('decor_tiers'):
                tier_labels = [f"{label} (+{add}₽)" for label, add, _ in s['decor_tiers']]
                t_opts = [-1] + list(range(len(s['decor_tiers'])))
                params['decor_tier_idx'] = st.selectbox(
                    "Цветовая группа корпуса", t_opts,
                    format_func=lambda i: "— выбрать —" if i == -1 else tier_labels[i],
                    index=t_opts.index(params['decor_tier_idx']) if params['decor_tier_idx'] in t_opts else 0)
                if params['decor_tier_idx'] == -1:
                    params['decor_tier_idx'] = None

            if s.get('hardware_checks') or s.get('hardware_radio'):
                st.caption("Фурнитура")
                for i, (name, price) in enumerate(s.get('hardware_checks', [])):
                    params['hw_check'][i] = st.checkbox(f"{name} (+{price}₽)",
                                                         value=params['hw_check'].get(i, False), key=f"hwchk_{i}")
                if s.get('hardware_radio'):
                    hw_labels = [f"{name} (+{price}₽)" for name, price in s['hardware_radio']]
                    hw_opts = [-1] + list(range(len(s['hardware_radio'])))
                    params['hw_radio'] = st.selectbox(
                        "Петли", hw_opts, format_func=lambda i: "— не выбрано —" if i == -1 else hw_labels[i],
                        index=hw_opts.index(params['hw_radio']) if params['hw_radio'] in hw_opts else 0)
                    if params['hw_radio'] == -1:
                        params['hw_radio'] = None

            _render_trim_picker(s, params)

            st.caption("**Универсальная фурнитура (Ajax)** — доступна для любой серии")
            uf1, uf2 = st.columns(2)
            with uf1:
                params['has_stopper'] = st.checkbox(
                    f"{icalc.DOOR_STOPPER_PUNTO[0]} (+{icalc.DOOR_STOPPER_PUNTO[1]}₽)",
                    value=params.get('has_stopper', False), key="interior_has_stopper")
                params['has_handle_ajax'] = st.checkbox(
                    f"{icalc.HANDLE_AJAX[0]} (+{icalc.HANDLE_AJAX[1]}₽)",
                    value=params.get('has_handle_ajax', False), key="interior_has_handle_ajax")
            with uf2:
                params['hinge_ajax_qty'] = st.selectbox(
                    f"{icalc.HINGE_AJAX[0]} ({icalc.HINGE_AJAX[1]}₽/шт)", icalc.HINGE_AJAX_QTY_OPTIONS,
                    index=icalc.HINGE_AJAX_QTY_OPTIONS.index(params.get('hinge_ajax_qty', 0))
                    if params.get('hinge_ajax_qty', 0) in icalc.HINGE_AJAX_QTY_OPTIONS else 0,
                    key="interior_hinge_ajax_qty")
                params['has_latch_ajax'] = st.checkbox(
                    f"{icalc.LATCH_AJAX[0]} (+{icalc.LATCH_AJAX[1]}₽)",
                    value=params.get('has_latch_ajax', False), key="interior_has_latch_ajax")

        with st.container(border=True):
            _render_custom_extras(params, 'interior_calc_params',
                                   catalog_items=db.get_custom_interior_hardware())

    with col_result:
        with st.container(border=True):
            st.markdown("**📦 Партия для раскроя**")
            st.caption("Кол-во погонажа выше (короб/наличник/добор) введено НА ОДНУ дверь (может "
                       "быть дробным, напр. 2.5 короба/дверь — короб кроится на несколько дверей "
                       "сразу). Партия — сколько таких дверей реально режется вместе: закупается "
                       "целое число комплектов НА ВСЮ ПАРТИЮ (округление вверх), их себестоимость "
                       "делится поровну на каждую дверь — напр. 29 дверей × 2.5 короба = 72.5 → "
                       "уйдёт 73, а не 72.5×цена на дверь.")
            params['batch_qty'] = st.number_input(
                "Партия (кол-во одинаковых дверей)", 1, 500, params.get('batch_qty', 1),
                key="interior_batch_qty")

            # Кол-во В ЭТОЙ ПОЗИЦИИ КП — отдельно от партии погонажа, по той же логике,
            # что и у входных дверей: обычно совпадает, но не всегда (напр. партия из
            # 29 одинаковых дверей режется вместе, а в КП это 2 позиции — левое/правое
            # открывание). Подтверждено пользователем 2026-07-28.
            params['kp_qty_same_as_batch'] = st.checkbox(
                "Кол-во в КП = партии", value=params.get('kp_qty_same_as_batch', True),
                key="interior_kp_qty_same_as_batch",
                help="Выключите, если эта партия делится на несколько разных позиций КП "
                     "(напр. левое/правое открывание одной и той же двери).")
            if params['kp_qty_same_as_batch']:
                params['kp_quantity'] = params['batch_qty']
                st.caption(f"Кол-во в КП: **{params['kp_quantity']}**")
            else:
                params['kp_quantity'] = st.number_input(
                    "Кол-во в этой позиции КП", 1, 500,
                    min(params.get('kp_quantity', params['batch_qty']), params['batch_qty']),
                    key="interior_kp_quantity",
                    help="Может быть меньше партии — остальное уйдёт в другую(ие) позицию(и) КП.")

        with st.container(border=True):
            st.markdown("**💰 Маржа и накладные**")
            params['overhead'] = st.number_input("Накладные, ₽", 0, 20000, params['overhead'], step=100)
            params['margin_percent'] = st.slider("Маржа, %", 0, 200,
                                                  int(params['margin_percent'] * 100)) / 100

        if params.get('nonstd'):
            st.error("🛑 **Нестандартный размер — фиксированной цены нет.**\n\n"
                     "В прайсе это прямо помечено «индивидуальный просчёт». Не считаем сами — "
                     "передаём бриф технологу на индивидуальный просчёт.")
            st.session_state.pop('interior_last_result', None)
        if st.button("🔄 Рассчитать", type="primary", use_container_width=True, key="interior_calc_btn",
                     disabled=bool(params.get('nonstd'))):
            st.session_state.interior_last_result = icalc.calculate_cost(params)

        if 'interior_last_result' in st.session_state:
            result = st.session_state.interior_last_result
            if result.get('blocked'):
                st.warning("Расчёт недоступен для текущего выбора.")
            else:
                c1, c2 = st.columns(2)
                c1.metric("💵 Себестоимость", f"{result['total_with_overhead']:,.0f} ₽".replace(",", " "))
                c2.metric("💰 Цена продажи", f"{result['selling_price']:,.0f} ₽".replace(",", " "))
                st.caption(f"Маржа: {result['margin']:,.0f} ₽ ({result['margin_percent']*100:.0f}%)"
                           .replace(",", " "))
                with st.expander("📋 Структура себестоимости", expanded=True):
                    articles_data = [{'Статья': name, 'Сумма, ₽': data['sum'], 'Прим.': data['unit']}
                                      for name, data in result['articles'].items()]
                    st.dataframe(pd.DataFrame(articles_data), use_container_width=True, hide_index=True)

                mc_result = None  # заполняется ниже, если у модели есть BOM-рецепт — используется
                # и для справочного экспандера, и для росписи в Excel-спецификации (см. ниже)
                if params.get('model_id') in icalc.imcost.LEAF_RECIPES:
                    with st.expander("📐 Себестоимость по материалам (справочно)"):
                        st.caption("Расчёт «от сырья» (МДФ/фанера/плёнка/клей/стекло) по данным из "
                                   "Межкомнатные/Себесы/ — параллельно прайс-based цене выше, **не "
                                   "влияет на КП**. Только для модели, у которой есть разбор BOM. "
                                   "Пока только стандартные размеры (600/700/800/900×2000мм) — "
                                   "нестандарт не поддерживается.")
                        # Ширина/высота — из блока «📏 Размер» выше (реальный выбор в
                        # калькуляторе), а не отдельным селектором — решение пользователя
                        # 2026-08-03 ("поженить" себестоимость с реальным выбором).
                        mc_width = params.get('width_mm', 800)
                        mc_height = params.get('height_mm', icalc.imcost.BASE_HEIGHT_MM)
                        st.caption(f"Размер (из блока «📏 Размер» выше): {mc_width}×{mc_height}мм")
                        if mc_height != icalc.imcost.BASE_HEIGHT_MM:
                            st.warning(f"⚠️ BOM-расчёт по материалам подтверждён только для высоты "
                                       f"{icalc.imcost.BASE_HEIGHT_MM}мм — при {mc_height}мм ниже "
                                       f"считается ТАК, как будто высота {icalc.imcost.BASE_HEIGHT_MM}мм "
                                       f"(нестандартная высота пока не поддержана в BOM).")
                        mc_load_pct = st.slider(
                            "Коэффициент загрузки производства, %", 10, 100,
                            int(icalc.imcost.PRODUCTION_LOAD_FACTOR * 100), step=5,
                            key="interior_matcost_load_pct",
                            help="Трудозатраты (пока только Стоевая/Поперечная) считаются от ставок "
                                 "«при 100% загрузке» и делятся на этот коэффициент — при неполной "
                                 "загрузке участка реальная стоимость труда на дверь выше. Стартовое "
                                 "значение условное, подлежит корректировке производством.")
                        OPT_LABELS = {"glass_color": "Цвет стекла", "glass_width_mm": "Ширина вставки стекла",
                                      "decor_color": "Цвет плёнки (декор корпуса)",
                                      "stoika_profile": "Профиль стоевой",
                                      "groove": "Конструктив (паз)"}
                        mc_kwargs = {}
                        for opt_name, opt_choices in icalc.imcost.RECIPE_OPTIONS.get(
                                params['model_id'], {}).items():
                            if opt_name == "decor_color" and params['model_id'] not in icalc.imcost.CUSTOM_DECOR_MODEL_IDS:
                                # Разграничение ПВХ/ПЭТ/ПП по серии каталога (2026-07-30) —
                                # серии pet/monpet/vpet/epet продаются только с ПЭТ-плёнкой,
                                # остальные — с обычной плёнкой ПВХ (+ опция ПП внутри той же
                                # серии), см. icalc.imcost.decor_options_for_series(). Модели
                                # из CUSTOM_DECOR_MODEL_IDS (e5/n1_no/n1_vo) используют СВОИ
                                # ключи decor_color (не из FILM_COLORS) — берём их из
                                # RECIPE_OPTIONS как есть, без подмены.
                                opt_choices = icalc.imcost.decor_options_for_series(params['series'])
                            opt_keys = list(opt_choices.keys())
                            mc_kwargs[opt_name] = st.selectbox(
                                OPT_LABELS.get(opt_name, opt_name),
                                opt_keys, format_func=lambda k, _opts=opt_choices: _opts[k],
                                key=f"interior_matcost_{opt_name}")
                        mc_result = icalc.get_material_cost_estimate(
                            params['model_id'], mc_width, icalc.imcost.BASE_HEIGHT_MM,
                            load_factor=mc_load_pct / 100,
                            recipe_overrides=db.get_recipe_overrides(params['model_id']), **mc_kwargs)

                        mc_view = st.radio("Вид", ["По деталям", "По материалам"], horizontal=True,
                                            key="interior_matcost_view",
                                            help="«По деталям» — состав каждой детали (МДФ/клей/плёнка "
                                                 "и т.п.) в раскрывающемся списке. «По материалам» — "
                                                 "общий расход по каждому материалу на всю дверь, без "
                                                 "разбивки по деталям.")

                        if mc_view == "По деталям":
                            mc_rows = [{'Деталь': p['name'], 'Кол-во': p['qty'],
                                        'Себест-ть за ед., ₽': round(p['unit_cost'], 2),
                                        'Себест-ть за комплект, ₽': round(p['line_total'], 2)}
                                       for p in mc_result['parts']]
                            mc_rows += [{'Деталь': h['name'], 'Кол-во': h['qty'],
                                         'Себест-ть за ед., ₽': round(h['unit_cost'], 2),
                                         'Себест-ть за комплект, ₽': round(h['line_total'], 2)}
                                        for h in mc_result['hardware']]
                            mc_rows += [{'Деталь': lb['name'], 'Кол-во': lb['qty'],
                                         'Себест-ть за ед., ₽': round(lb['unit_cost'], 2),
                                         'Себест-ть за комплект, ₽': round(lb['line_total'], 2)}
                                        for lb in mc_result['labor']]
                            st.dataframe(pd.DataFrame(mc_rows), use_container_width=True, hide_index=True)
                            st.caption(f"из них труд (Стоевая/Поперечная, этап 1): "
                                       f"{mc_result['labor_total']:,.2f} ₽ при загрузке {mc_load_pct}%"
                                       .replace(",", " "))
                            for p in mc_result['parts'] + mc_result['hardware']:
                                materials = p.get('materials')
                                if not materials:
                                    continue
                                with st.expander(f"🔽 {p['name']} — состав материалов"):
                                    def _size_str(w, l):
                                        if w is None and l is None:
                                            return "—"
                                        return f"{w}×{l} мм" if w is not None else f"{l} мм"
                                    mat_rows = []
                                    for name, qty, unit, price, dims in materials:
                                        if dims:
                                            gross_w, gross_l, net_w, net_l = dims
                                            gross_str = _size_str(gross_w, gross_l)
                                            net_str = _size_str(net_w, net_l)
                                        else:
                                            gross_str = net_str = "—"
                                        pcs = icalc.imcost.piece_count(qty, unit, dims)
                                        mat_rows.append({
                                            'Материал': name,
                                            'Полный расход': gross_str,
                                            'Готовый размер': net_str,
                                            'шт': round(pcs, 2) if pcs is not None else None,
                                            'Кол-во': round(qty, 4), 'Ед.': unit,
                                            'Цена, ₽': price, 'Сумма, ₽': round(qty * price, 2)})
                                    st.dataframe(pd.DataFrame(mat_rows), use_container_width=True,
                                                 hide_index=True)
                        else:
                            agg_rows = [{'Материал': a['material'], 'Кол-во': round(a['qty'], 3),
                                         'Ед.': a['unit'], 'Цена, ₽': a['unit_price'],
                                         'Сумма, ₽': round(a['total_cost'], 2)}
                                        for a in icalc.imcost.aggregate_materials(mc_result)]
                            st.dataframe(pd.DataFrame(agg_rows), use_container_width=True, hide_index=True)
                        st.metric("Итого себестоимость по материалам",
                                  f"{mc_result['total_cost']:,.2f} ₽".replace(",", " "))
                        opt_price = result.get('total_cost')
                        if opt_price:
                            delta_pct = (opt_price - mc_result['total_cost']) / mc_result['total_cost'] * 100
                            st.caption(f"Опт-цена текущего расчёта: {opt_price:,.0f} ₽ "
                                       f"({delta_pct:+.0f}% к себестоимости по материалам)".replace(",", " "))

                        # Погонаж (короб/добор/наличник/планки) — себестоимость ПО ФАКТУ
                        # количества, реально введённого в «🧩 Допы» выше (не отдельный
                        # выбор) — решение пользователя 2026-08-03.
                        trim_selections = _resolve_trim_selections(params['series'], params.get('trim_qty'))
                        if trim_selections:
                            st.markdown("##### 📦 Погонаж — себестоимость по факту введённого количества")
                            pogonazh_decor = mc_kwargs.get('decor_color', 'base')
                            pog_rows = []
                            for name, (qty, catalog_price) in trim_selections.items():
                                cost_fn = icalc.imcost.POGONAZH_ITEM_COST.get(name)
                                if cost_fn:
                                    unit_cost = cost_fn(pogonazh_decor)['total_cost']
                                    pog_rows.append({
                                        'Позиция': name, 'Кол-во': qty,
                                        'Себест-ть за ед., ₽': round(unit_cost, 2),
                                        'Себест-ть за комплект, ₽': round(unit_cost * qty, 2),
                                        'Цена по прайсу, ₽': catalog_price})
                                else:
                                    pog_rows.append({
                                        'Позиция': name, 'Кол-во': qty,
                                        'Себест-ть за ед., ₽': 'не реализовано',
                                        'Себест-ть за комплект, ₽': 'не реализовано',
                                        'Цена по прайсу, ₽': catalog_price})
                            st.dataframe(pd.DataFrame(pog_rows), use_container_width=True, hide_index=True)
                            st.caption("Себестоимость погонажа реализована пока не для всех позиций "
                                       "(планка соединительная ДВП — нет данных, см. память проекта). "
                                       "Цвет плёнки погонажа = цвет плёнки полотна выше.")

                if mc_result is not None:
                    spec_buf = generate_interior_spec_excel(
                        params, result, mc_result, size_label=_describe_interior_item_name(params))
                    st.caption("В Excel добавлен лист «Роспись по материалам» (BOM-разбор из "
                               "справочного расчёта выше — ширина/цвет берутся из его настроек).")
                else:
                    spec_buf = generate_door_spec_excel(
                        params, result, "Межкомнатная", size_label=_describe_interior_item_name(params))
                spec_name_part = (params.get('custom_name') or '').strip() or f"interior_{params.get('series', '')}"
                st.download_button(
                    "📥 Скачать Excel (спецификация)", data=spec_buf,
                    file_name=f"дверь_{spec_name_part}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True, key="interior_download_spec")

                if st.button("💾 Сохранить расчёт", use_container_width=True, key="interior_save_calc"):
                    try:
                        calc_data = {
                            **params, **result, 'calc_kind': 'interior',
                            'door_type': params.get('series', 'interior'),
                            'width': 0, 'height': 0, 'panels': 2 if params.get('n1_cfg') else 1,
                        }
                        calc_id = db.save_calculation(st.session_state.user['id'], calc_data)
                        st.success(f"✅ Сохранён (ID: {calc_id})")
                    except Exception as e:
                        st.error(f"Ошибка: {e}")

                interior_edit_idx = st.session_state.get('kp_edit_index')
                if (interior_edit_idx is not None and 'kp_items' in st.session_state
                        and interior_edit_idx < len(st.session_state.kp_items)
                        and st.session_state.kp_items[interior_edit_idx].get('calc_kind') == 'interior'):
                    if st.button("💾 Сохранить изменения в позиции", use_container_width=True,
                                 type="primary", key="interior_save_edit"):
                        item = {**params, **result}
                        item['calc_kind'] = 'interior'
                        item['quantity'] = st.session_state.kp_items[interior_edit_idx].get('quantity', 1)
                        item['_name'] = _describe_interior_item_name(params)
                        item['_hardware'] = _describe_interior_item_hardware(params)
                        st.session_state.kp_items[interior_edit_idx] = item
                        st.session_state.pop('kp_edit_index', None)
                        st.session_state.pop('kp_inline_edit_idx', None)
                        st.session_state.kp_flash_message = (
                            f"✅ Позиция №{interior_edit_idx + 1} обновлена в текущем КП. "
                            f"⚠️ Это ещё не сохранено в базу — на странице «Коммерческое предложение» "
                            f"нажмите «💾 Сохранить черновик» (или «📥 Сформировать КП»)."
                        )
                        st.session_state._force_menu = (
                            "📁 Заказ" if st.session_state.get('order_detail_id') else "📄 Коммерческое предложение"
                        )
                        st.rerun()
                else:
                    if st.button("➕ Добавить в КП", use_container_width=True, key="interior_add_to_kp"):
                        if 'kp_items' not in st.session_state:
                            st.session_state.kp_items = []
                        item = {**params, **result}
                        item['calc_kind'] = 'interior'
                        item['quantity'] = params.get('kp_quantity', 1)
                        item['_name'] = _describe_interior_item_name(params)
                        item['_hardware'] = _describe_interior_item_hardware(params)
                        st.session_state.kp_items.append(item)
                        st.session_state.kp_flash_message = f"✅ В КП (позиций: {len(st.session_state.kp_items)})"
                        _kp_post_add_dialog(params_key='interior_calc_params', order_mode=bool(st.session_state.get('order_detail_id')))
        else:
            st.caption("👈 Заполните параметры слева и нажмите «Рассчитать»")


# ============================================================================
# ПРАЙС НГ-ГРУПП
# ============================================================================
def price_page():
    st.title("📋 Прайс-лист НГ-ГРУПП")
    st.caption("Базовые цены без доп. опций")
    
    st.subheader("📋 Техническая однолистовая")
    st.write(f"**1-пол., любая ширина:** 11 000 ₽")
    st.write(f"**2-пол., любая ширина:** 14 200 ₽")
    
    st.divider()
    st.subheader("🛡 Техническая утеплённая")
    df_tech = pd.DataFrame([
        ('1п. ≤800мм', 13950), ('1п. ≤900мм', 14400), ('1п. ≤990мм', 15000),
        ('1п. ≤1050мм', 15600), ('1п. ≤1100мм', 16050),
        ('1п. >1100мм (за м²)', 7600), ('2п. ≤1300мм', 22150),
        ('2п. >1300мм (за м²)', 7700),
    ], columns=['Размер', 'Цена, ₽'])
    st.dataframe(df_tech, use_container_width=True, hide_index=True)
    
    st.divider()
    st.subheader("🔥 Противопожарная EI-60")
    df_ei60 = pd.DataFrame([
        ('1п. ≤800мм', 14250), ('1п. ≤900мм', 14700), ('1п. ≤990мм', 15300),
        ('1п. ≤1050мм', 15900), ('1п. ≤1100мм', 16350),
        ('1п. >1100мм (за м²)', 7700), ('2п. ≤1300мм', 22650),
        ('2п. >1300мм (за м²)', 7800),
    ], columns=['Размер', 'Цена, ₽'])
    st.dataframe(df_ei60, use_container_width=True, hide_index=True)
    
    st.divider()
    st.subheader("💨 Дымогазонепроницаемая EIS-60")
    df_eis60 = pd.DataFrame([
        ('1п. ≤800мм', 14400), ('1п. ≤900мм', 14850), ('1п. ≤990мм', 15450),
        ('1п. ≤1050мм', 16050), ('1п. ≤1100мм', 16500),
        ('1п. >1100мм (за м²)', 7750), ('2п. ≤1300мм', 22850),
        ('2п. >1300мм (за м²)', 7850),
    ], columns=['Размер', 'Цена, ₽'])
    st.dataframe(df_eis60, use_container_width=True, hide_index=True)


def interior_price_page():
    st.title("📋 Прайс межкомнатных (БДК)")
    st.caption("Базовые цены моделей по прайсу производителя — без погонажа, фурнитуры и вилок по "
               "размеру (см. калькулятор межкомнатной двери для полного расчёта под конкретный заказ).")

    for s in icalc.DOOR_SERIES.values():
        st.subheader(f"{s['label']} — {s['tpl']}")
        if s.get('hint'):
            st.caption(s['hint'])

        if s['type'] == 'variants':
            rows = [{'Модель': m['name'], 'Вариант': variant_name, 'Цена, ₽': price}
                    for m in s['models'] for variant_name, price in m['variants']]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        elif s['type'] == 'colors':
            rows = [{'Модель': m['name'], 'Цена, ₽': m['price']} for m in s['models']]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            st.caption(f"Цвет плёнки ({', '.join(s.get('colors', []))}) включён в цену модели.")
        elif s['type'] == 'parts':
            for cfg_name, cfg in s['configs'].items():
                st.write(f"**{cfg_name}**")
                rows = [
                    {'Позиция': cfg['leaf']['name'], 'Цена, ₽': cfg['leaf']['price']},
                    {'Позиция': cfg['box']['name'], 'Цена, ₽': cfg['box']['price']},
                    {'Позиция': cfg['threshold']['name'], 'Цена, ₽': cfg['threshold']['price']},
                    {'Позиция': cfg['latch']['name'], 'Цена, ₽': cfg['latch']['price']},
                ] + [{'Позиция': hinge_name, 'Цена, ₽': hinge_price} for hinge_name, hinge_price in cfg['hinges']]
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
                st.caption(f"Размеры полотна: {', '.join(cfg['leaf']['sizes'])} | "
                           f"чёрный цвет: полотно +{cfg['leaf']['edge_black']}₽, "
                           f"короб +{cfg['box']['color_black']}₽, порог +{cfg['threshold']['color_black']}₽")
        st.divider()


# ============================================================================
# ИСТОРИЯ
# ============================================================================
# calc_kind -> (session_state ключ параметров, ключ результата, страница калькулятора,
# есть ли готовая функция экспорта спецификации) — производное от CALC_KIND_REGISTRY.
# Записи без calc_kind (сохранены до 2026-07-22) — все исторически из ПП-калькулятора,
# других тогда не было.
CALC_KIND_INFO = {k: (v['params_key'], v['result_key'], v['menu_label'], v['has_export'])
                  for k, v in CALC_KIND_REGISTRY.items()}


def _reopen_calculation(full_params):
    """Загружает сохранённый расчёт обратно в соответствующий калькулятор и
    переключает на его страницу. Чистит виджет-специфичный session_state (тот
    же приём, что и у кнопки «Сброс») — иначе старые значения виджетов
    перекроют загруженные параметры."""
    calc_kind = full_params.get('calc_kind', 'pp')
    params_key, result_key, menu_label, _has_export = CALC_KIND_INFO.get(calc_kind, CALC_KIND_INFO['pp'])
    prefix = {'calc_params': 'calc_', 'metal_calc_params': 'metal_',
              'interior_calc_params': 'interior_', 'interior_trim_params': 'interior_trim_',
              'interior_construct_params': 'interior_construct_',
              'interior_construct_shchitovaya_params': 'interior_construct_shchitovaya_'}[params_key]
    # Префиксы межкомнатных режимов вложены друг в друга: 'interior_' (Дверь) ⊃
    # 'interior_trim_'/'interior_construct_' ⊃ 'interior_construct_shchitovaya_'
    # (щитовая ветка конструктора). Без исключений очистка внешнего режима стирала
    # бы ЦЕЛИКОМ session_state вложенных режимов, не только свои виджеты.
    NARROWER_PREFIXES = {
        'interior_': ('interior_trim_', 'interior_construct_'),
        'interior_construct_': ('interior_construct_shchitovaya_',),
    }
    for k in list(st.session_state.keys()):
        if not k.startswith(prefix) or k == params_key:
            continue
        if any(k.startswith(p) for p in NARROWER_PREFIXES.get(prefix, ())):
            continue
        del st.session_state[k]
    st.session_state[params_key] = full_params
    st.session_state.pop(result_key, None)
    # ПП: старые записи (история/черновик КП) не знают про pp_class/pp_variant
    # пошагового мастера — восстанавливаем их из door_type+panels+остекления,
    # чтобы расчёт открылся сразу на экранах, а не на шаге выбора класса.
    if calc_kind == 'pp' and not full_params.get('pp_class'):
        full_params['pp_class'], full_params['pp_variant'] = _derive_pp_class_variant(full_params)
    if calc_kind in ('interior', 'interior_trim', 'interior_construct', 'interior_construct_shchitovaya'):
        st.session_state['interior_calc_mode'] = {
            'interior_trim': MODE_TRIM_ONLY, 'interior_construct': MODE_CONSTRUCT,
            'interior_construct_shchitovaya': MODE_CONSTRUCT,
        }.get(calc_kind, MODE_DOOR)
        if calc_kind == 'interior_construct_shchitovaya':
            st.session_state['interior_construct_type'] = 'shchitovaya'
        elif calc_kind == 'interior_construct':
            st.session_state['interior_construct_type'] = 'karkas'
    # «🚪 Калькулятор» — один пункт меню на все 3 типа (см. CALC_KIND_REGISTRY) —
    # нужно ЕЩЁ выставить внутренний переключатель «Тип двери», иначе откроется
    # тот тип, что был выбран в прошлый раз, а не тот, что реально считал позицию.
    st.session_state['main_calc_choice'] = CALC_KIND_REGISTRY.get(
        calc_kind, CALC_KIND_REGISTRY['pp'])['calc_choice']
    st.session_state._force_menu = menu_label
    st.rerun()


def history_page():
    st.title("📋 История расчётов")

    user = st.session_state.user
    if user['role'] == 'admin':
        calcs = db.get_all_calculations(limit=100)
    else:
        calcs = db.get_user_calculations(user['id'], limit=100)

    if not calcs:
        st.info("📭 Расчётов пока нет.")
        return

    rows = []
    for c in calcs:
        full = _calc_item_from_db_row(c)
        calc_kind = full.get('calc_kind', 'pp')
        rows.append({
            'ID': c['id'],
            'Дата': c['calculation_date'][:16],
            'Менеджер': c['user_name'],
            'Название': full.get('custom_name') or '—',
            'Тип': c['door_type'].upper(),
            'Ств.': c['panels'],
            'Размер': f"{c['width']}×{c['height']}" if calc_kind not in ('interior', 'interior_trim') else '—',
            'Себес.': f"{full.get('total_with_overhead', 0):,.0f} ₽".replace(",", " "),
            'Цена': f"{c['selling_price']:,} ₽".replace(",", " "),
            'Маржа': f"{c['profit']:,} ₽".replace(",", " "),
        })

    df = pd.DataFrame(rows)
    event = st.dataframe(df, use_container_width=True, hide_index=True,
                          on_select="rerun", selection_mode="single-row", key="history_df_select")
    st.caption(f"Всего расчётов: {len(calcs)} — кликните на строку, чтобы вернуться к расчёту, "
               "скачать спецификацию или добавить в КП.")

    selected_rows = event.selection.rows if event and event.selection else []
    if not selected_rows:
        return

    selected_row = calcs[selected_rows[0]]
    selected_full = _calc_item_from_db_row(selected_row)
    selected_kind = selected_full.get('calc_kind', 'pp')

    st.divider()
    c1, c2, c3 = st.columns(3)
    with c1:
        if st.button("↩️ Вернуться к расчёту", use_container_width=True, key="history_reopen"):
            _reopen_calculation(dict(selected_full))
    with c2:
        _params_key, _result_key, _menu_label, has_export = CALC_KIND_INFO.get(selected_kind, CALC_KIND_INFO['pp'])
        if has_export:
            try:
                name_part = (selected_full.get('custom_name') or '').strip()
                if selected_kind == 'metal':
                    fresh_result = mcalc.calculate_cost(selected_full)
                    excel_buf = mcalc.export_to_excel(selected_full, fresh_result)
                    name_part = name_part or (f"{selected_full.get('door_type', '')}_"
                                               f"{int(selected_full.get('width', 0))}x{int(selected_full.get('height', 0))}")
                elif selected_kind == 'pp':
                    fresh_result = calc.calculate_cost(selected_full)
                    excel_buf = generate_door_spec_excel(
                        selected_full, fresh_result, "Противопожарная",
                        size_label=f"{selected_full.get('height', 0)}×{selected_full.get('width', 0)}")
                    name_part = name_part or (f"pp_{selected_full.get('door_type', '')}_"
                                               f"{selected_full.get('width', 0)}x{selected_full.get('height', 0)}")
                else:  # interior
                    fresh_result = icalc.calculate_cost(selected_full)
                    excel_buf = generate_door_spec_excel(
                        selected_full, fresh_result, "Межкомнатная",
                        size_label=_describe_interior_item_name(selected_full))
                    name_part = name_part or f"interior_{selected_full.get('series', '')}"
                st.download_button(
                    "📥 Скачать спецификацию", data=excel_buf, file_name=f"дверь_{name_part}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True, key="history_download_spec")
            except Exception as e:
                st.error(f"Не удалось сформировать спецификацию: {e}")
        else:
            st.caption("Спецификация для этого типа двери пока недоступна")
    with c3:
        if st.button("➕ В КП", use_container_width=True, key="history_add_to_kp"):
            item = dict(selected_full)
            item['quantity'] = item.get('quantity', 1) or 1
            if 'kp_items' not in st.session_state:
                st.session_state.kp_items = []
            st.session_state.kp_items.append(item)
            st.success(f"✅ Добавлено в КП (позиций: {len(st.session_state.kp_items)})")


# ============================================================================
# КП
# ============================================================================
def _calc_item_from_db_row(row):
    """Восстанавливает полный набор params+result из записи calculations: если
    сохранён params_json — один в один (остекление/фрамуга/решётки/подготовки и
    т.п., пригодно для наряда/паспорта/КП), иначе (старые записи до миграции) —
    только то, что есть в плоских колонках (без доп. опций)."""
    if row.get('params_json'):
        try:
            return json.loads(row['params_json'])
        except (ValueError, TypeError):
            pass
    return {
        'door_type': row['door_type'],
        'panels': row['panels'],
        'width': row['width'],
        'height': row['height'],
        'metal_thickness': row.get('metal_thickness') or 1.2,
        'opening': row.get('opening_type') or 'outer',
        'opening_side': row.get('opening_side') or 'right',
        'has_nizhnik': True,
        'total_with_overhead': row.get('total_cost', 0),
        'selling_price': row.get('selling_price', 0),
        'margin': row.get('profit', 0),
    }


def _kp_item_from_db_row(row):
    """Восстанавливает позицию КП из БД: если сохранён полный params_json — разворачивает
    его один в один (с кодами параметров, пригодными для наряда/паспорта), иначе (старые
    записи без params_json) — восстанавливает только то, что есть в плоских колонках."""
    if row.get('params_json'):
        try:
            return json.loads(row['params_json'])
        except (ValueError, TypeError):
            pass
    return {
        '_name': row['door_description'],
        '_hardware': row['hardware'],
        'width': row['width'],
        'height': row['height'],
        'panels': row['panels'],
        'metal_thickness': row['metal_thickness'],
        'opening': row['opening_type'],
        'opening_side': row['opening_side'],
        'has_nizhnik': bool(row['has_nizhnik']),
        'threshold': 'auto_1leaf' if row['has_threshold'] else 'standard',
        'color_ral': row['color_ral'],
        'paint_type': 'shagren',
        'glazing_type': row['glazing'] or 'none',
        'quantity': row['quantity'],
        'selling_price': row['unit_price'],
        'production_days': row['production_days'] or 10,
        'notes': row['notes'] or '',
    }


def _order_all_items(order_id):
    """Все позиции заказа (по всем его КП, любого calc_kind — пп/входная/межкомнатная),
    парами (позиция, id КП-источника) — нужен id источника, чтобы наряд/паспорт логировали
    документ за правильный КП, а не просто за заказ."""
    return [(_kp_item_from_db_row(r), kp['id'])
            for kp in db.get_order_kps(order_id) for r in db.get_kp_items(kp['id'])]


def _ensure_order_kp_document(order_id, user):
    """Гарантирует, что у заказа есть хотя бы один сгенерированный файл КП — вызывается
    кнопкой «📤 Отправить в Bitrix», чтобы не требовать отдельного похода на страницу
    КП/Производство (решение пользователя 2026-08-06: «без формирования документов» —
    кнопка сама собирает КП-Excel в момент отправки, если ничего ещё не сформировано).
    Источник позиций — сначала уже СОХРАНЁННЫЙ КП заказа (_order_all_items); если
    такого нет — текущая живая корзина st.session_state.kp_items (добавлено через
    встроенный калькулятор на этой же странице заказа, но ещё не сохранено кнопкой
    «Сохранить черновик»/«Сформировать КП» на странице КП) — в этом случае КП тоже
    СОХРАНЯЕТСЯ через db.save_kp, не только генерируется файл, чтобы не терять историю
    (та же логика разбивки по компаниям НГ/БДК, что и у «📥 Сформировать КП (Excel)»,
    app.py:6114). Возвращает True, если документ уже был или был сгенерирован сейчас;
    False — если генерировать не из чего (пустой заказ и пустая корзина)."""
    if db.get_order_documents(order_id):
        return True

    order = db.get_order(order_id)
    if not order:
        return False

    items_with_kp = _order_all_items(order_id)
    all_items = [it for it, _kp_id in items_with_kp]
    manager = {'full_name': user['full_name'], 'phone': user.get('phone', ''), 'email': user.get('email', '')}

    if all_items:
        latest_kp = db.get_order_kps(order_id)[0]
        kp_id = latest_kp['id']
        kp_data = {
            'kp_number': latest_kp.get('kp_number', ''), 'customer_name': latest_kp.get('customer_name', ''),
            'contact_person': latest_kp.get('contact_person', ''), 'client_id': order.get('client_id'),
            'order_id': order_id, 'kp_date': datetime.now(), 'valid_until': datetime.now() + timedelta(days=10),
            'payment_terms': latest_kp.get('payment_terms', ''),
            'production_days': latest_kp.get('production_days', 10), 'notes': latest_kp.get('notes', ''),
            'manager': manager, 'company_override': 'auto',
        }
    elif st.session_state.get('kp_items'):
        all_items = st.session_state.kp_items
        customer_name = order.get('client_name', '')
        items_for_save = []
        for it in all_items:
            it2 = dict(it)
            it2['_name'] = it.get('custom_name') or it.get('_name') or describe_item_name(it)
            it2.setdefault('_hardware', describe_item_hardware(it))
            items_for_save.append(it2)
        all_items = items_for_save
        kp_data = {
            'kp_number': _generate_kp_number(customer_name), 'customer_name': customer_name,
            'contact_person': '', 'client_id': order.get('client_id'), 'order_id': order_id,
            'kp_date': datetime.now(), 'valid_until': datetime.now() + timedelta(days=10),
            'payment_terms': '', 'production_days': 10, 'notes': '',
            'manager': manager, 'company_override': 'auto',
        }
        kp_id = db.save_kp(kp_data, all_items, user['id'])
    else:
        return False

    pp_items = [it for it in all_items if it.get('calc_kind', 'pp') not in NON_PP_CALC_KINDS]
    bdk_items = [it for it in all_items if it.get('calc_kind') in NON_PP_CALC_KINDS]
    if pp_items and bdk_items:
        # Смешанная корзина — тот же приём, что у «Сформировать КП»: одним файлом БДК.
        pp_items, bdk_items = [], all_items

    client_id = order.get('client_id')
    if pp_items:
        path_pp = generate_kp_excel({**kp_data, 'items': pp_items})
        db.log_document(client_id, kp_id, 'kp_excel', path_pp, user['id'])
    if bdk_items:
        path_bdk = generate_bdk_kp_excel({**kp_data, 'items': bdk_items})
        db.log_document(client_id, kp_id, 'kp_excel', path_bdk, user['id'])
    return True


KP_STATUS_LABELS = {'draft': '📝 Черновик', 'sent': '📤 Отправлено',
                    'approved': '✅ Утверждено', 'rejected': '❌ Отклонено'}


def _kp_customer_suffix(customer_name):
    """Первое слово названия клиента для номера КП (кавычки/запятые убираем,
    'ООО' и т.п. само по себе не отфильтровываем — коротко и достаточно)."""
    name = (customer_name or "").strip()
    if not name:
        return ""
    return name.split()[0].strip('«»"\',.')


def _generate_kp_number(customer_name):
    """КП-{год}-{порядковый номер за год}[-{клиент}] — вместо метки времени,
    чтобы номер был осмысленным и по нему было видно, чей это КП."""
    year = datetime.now().year
    seq = db.get_next_kp_sequence(year)
    suffix = _kp_customer_suffix(customer_name)
    base = f"КП-{year}-{seq:03d}"
    return f"{base}-{suffix}" if suffix else base


def _kp_reset_fields():
    for key in ('kp_client_id', 'kp_number', 'kp_date',
                'kp_valid_until', 'kp_payment_terms', 'kp_production_days', 'kp_notes',
                'kp_new_client_toggle', 'kp_new_client_name', 'kp_new_client_contact',
                'kp_new_client_phone', 'kp_new_client_email'):
        st.session_state.pop(key, None)
    st.session_state.kp_header = {}
    st.session_state.kp_items = []
    st.session_state.kp_services = []
    st.session_state.current_kp_id = None


DOCUMENT_TYPE_LABELS = {'kp_excel': '📄 КП (Excel)', 'naryad': '🏭 Наряд-заказ', 'pasport': '📘 Паспорт',
                        'steklo_report': '🪟 Отчёт по стеклопакетам'}

ORDER_ATTACHMENTS_DIR = "order_attachments"
# Полный порядок колонок доски — основная цепочка (db.ORDER_STAGE_CHAIN) + "Отменено"
# отдельной колонкой в конце (не часть цепочки "Дальше").
ORDER_STAGE_ORDER = db.ORDER_STAGE_CHAIN + ['cancelled']
ORDER_STAGE_LABELS = {
    'new': '🆕 Новый', 'kp_sent': '📤 КП отправлено', 'approved': '✅ Утверждено',
    'in_production': '🏭 В производстве', 'ready': '📦 Готово/упаковано',
    'shipped': '🚚 Отгружено', 'cancelled': '❌ Отменено',
}
# --- Цветные бейджи (Streamlit 1.59 native :color-badge[]) — единый визуальный
# язык статусов вместо разрозненного текста, по образцу Bitrix24/TickTick.
# Работает только там, где рендер идёт через st.markdown/st.caption/st.info —
# st.dataframe-ячейки и format_func у st.selectbox Markdown не поддерживают,
# там оставлен обычный текст из *_LABELS (см. места применения ниже).
KP_STATUS_BADGE_COLORS = {'draft': 'gray', 'sent': 'blue', 'approved': 'green', 'rejected': 'red'}
DOCUMENT_TYPE_BADGE_COLORS = {'kp_excel': 'blue', 'naryad': 'orange', 'pasport': 'violet',
                              'steklo_report': 'cyan'}
ORDER_STAGE_BADGE_COLORS = {
    'new': 'gray', 'kp_sent': 'violet', 'approved': 'green', 'in_production': 'orange',
    'ready': 'blue', 'shipped': 'primary', 'cancelled': 'red',
}


def _badge_md(label, color):
    return f":{color}-badge[{label}]"


def _kp_status_badge(status):
    return _badge_md(KP_STATUS_LABELS.get(status, status), KP_STATUS_BADGE_COLORS.get(status, 'gray'))


def _doc_type_badge(doc_type):
    return _badge_md(DOCUMENT_TYPE_LABELS.get(doc_type, doc_type), DOCUMENT_TYPE_BADGE_COLORS.get(doc_type, 'gray'))


def _order_stage_badge(stage):
    return _badge_md(ORDER_STAGE_LABELS.get(stage, stage), ORDER_STAGE_BADGE_COLORS.get(stage, 'gray'))


@st.dialog("➕ Новый заказ")
def _new_order_dialog():
    user = st.session_state.user

    order_form_state = st.session_state.setdefault('order_form_state', {})
    clients_list = db.get_clients()
    client_by_id = {c['id']: c for c in clients_list}
    client_options = [None] + [c['id'] for c in clients_list]
    if 'order_new_client_id' not in st.session_state:
        stored = order_form_state.get('order_new_client_id')
        st.session_state['order_new_client_id'] = stored if stored in client_by_id else None

    def _client_label(cid):
        return "➕ Новый клиент" if cid is None else client_by_id[cid]['name']

    oc1, oc2 = st.columns([3, 1])
    with oc1:
        new_order_client_id = st.selectbox("Клиент", client_options, format_func=_client_label,
                                            key="order_new_client_id")
    order_form_state['order_new_client_id'] = new_order_client_id
    with oc2:
        st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        order_new_client_toggle = st.toggle("Новый клиент", key="order_new_client_toggle")

    if new_order_client_id is None or order_new_client_toggle:
        with st.container(border=True):
            st.caption("➕ Новый клиент")
            onc1, onc2 = st.columns(2)
            with onc1:
                on_name = st.text_input("Название / ФИО", key="order_new_client_name")
                on_contact = st.text_input("Контактное лицо", key="order_new_client_contact")
            with onc2:
                on_phone = st.text_input("Телефон", key="order_new_client_phone")
                on_email = st.text_input("Email", key="order_new_client_email")
            if st.button("Создать клиента", key="order_new_client_create"):
                if on_name.strip():
                    new_id = db.create_client(on_name.strip(), on_contact.strip(),
                                               on_phone.strip(), on_email.strip())
                    order_form_state['order_new_client_id'] = new_id
                    st.session_state.pop('order_new_client_id', None)
                    st.session_state.pop('order_new_client_toggle', None)
                    for k in ('order_new_client_name', 'order_new_client_contact',
                              'order_new_client_phone', 'order_new_client_email'):
                        st.session_state.pop(k, None)
                    st.success(f"✅ Клиент «{on_name}» создан")
                    st.rerun()
                else:
                    st.error("❌ Укажите название/ФИО клиента")

    order_title = st.text_input("Название заказа", key="order_new_title")
    order_ts_file = st.file_uploader("ТЗ (файл, необязательно)", key="order_new_ts_file")
    order_notes = st.text_area("Комментарий", key="order_new_notes")

    if st.button("Создать заказ", type="primary", key="order_new_create"):
        if new_order_client_id is None:
            st.error("❌ Выберите или создайте клиента")
        elif not order_title.strip():
            st.error("❌ Укажите название заказа")
        else:
            new_order_id = db.create_order(new_order_client_id, order_title.strip(),
                                            notes=order_notes, user_id=user['id'])
            if order_ts_file is not None:
                if not os.path.exists(ORDER_ATTACHMENTS_DIR):
                    os.makedirs(ORDER_ATTACHMENTS_DIR)
                ts_path = os.path.join(ORDER_ATTACHMENTS_DIR, f"{new_order_id}_{order_ts_file.name}")
                with open(ts_path, "wb") as f:
                    f.write(order_ts_file.getbuffer())
                db.update_order(new_order_id, ts_file_path=ts_path)
            for k in ('order_new_client_id', 'order_new_client_toggle', 'order_new_title',
                      'order_new_ts_file', 'order_new_notes'):
                st.session_state.pop(k, None)
            st.session_state['order_form_state'] = {}
            st.success(f"✅ Заказ «{order_title}» создан")
            st.rerun()


def _parse_order_ts(ts):
    try:
        return datetime.strptime(ts[:19], '%Y-%m-%d %H:%M:%S')
    except (ValueError, TypeError):
        return None




def _order_flash(text):
    """Результат ручного действия над заказом (снятие с производства, отвязка от
    Bitrix, отмена, замена, правка шильды).

    st.success() + st.rerun() гасит сообщение: rerun перерисовывает страницу с
    нуля, и текст, выведенный до него, до пользователя не доходит. Поэтому
    результат кладём в session_state и показываем на следующем прогоне — так же,
    как сделано с kp_flash_message.
    """
    st.session_state['order_flash_message'] = text


def _render_order_flash():
    """Показывает результат последнего ручного действия (см. _order_flash)."""
    if st.session_state.get('order_flash_message'):
        st.success(st.session_state.pop('order_flash_message'))


def _render_order_lifecycle_actions(o):
    """Действия с «внешним» следом заказа: снять с производства, отвязать (или
    удалить) в Bitrix, заменить заказ копией.

    Нужны для ситуации, когда заказ уже ушёл в производство, а исходные данные
    изменились — например, клиент выдал другой счёт. Номер наряда и шильды уже
    выданы и не переигрываются, поэтому старый заказ отменяется и снимается с
    производства, а вместо него создаётся новый (с новым счётом)."""
    user_id = st.session_state.user['id']
    oid = o['id']
    prod_rows = db.get_order_production_schedule(oid)
    in_production = bool(prod_rows) or o.get('stage') in ('in_production', 'ready')
    deal_id = o.get('bitrix_deal_id')

    with st.expander("🏭 Производство / Bitrix / замена", expanded=False):
        if o.get('replaced_by_order_id'):
            st.caption(f"♻️ Этот заказ заменён заказом #{o['replaced_by_order_id']}")
        if o.get('replaces_order_id'):
            st.caption(f"♻️ Заказ-замена для #{o['replaces_order_id']}")

        if in_production:
            st.caption(f"🏭 В производстве: строк в плане — {len(prod_rows)}")
            if st.button("🏭 Снять с производства", key=f"order_unprod_{oid}",
                         use_container_width=True):
                db.remove_order_from_production(oid, user_id)
                _order_flash("✅ Заказ снят с производства, стадия — «согласован»")
                st.rerun()
        if deal_id:
            st.caption(f"🔗 Сделка Bitrix24 #{deal_id}")
            bc1, bc2 = st.columns(2)
            with bc1:
                if st.button("🔗 Отвязать от Bitrix", key=f"order_unbitrix_{oid}",
                             use_container_width=True):
                    db.unlink_order_from_bitrix(oid, user_id)
                    _order_flash("✅ Заказ отвязан от сделки Bitrix")
                    st.rerun()
            with bc2:
                del_key = f"order_bitrix_delete_confirm_{oid}"
                if st.session_state.get(del_key):
                    st.warning("Сделка будет удалена в Bitrix24 — действие необратимо.")
                    if st.button("✅ Да, удалить сделку", key=f"order_bitrix_delete_yes_{oid}",
                                 use_container_width=True):
                        try:
                            bitrix_sync.delete_deal(deal_id)
                            db.unlink_order_from_bitrix(oid, user_id)
                            st.session_state.pop(del_key, None)
                            _order_flash(f"✅ Сделка Bitrix #{deal_id} удалена")
                            st.rerun()
                        except bitrix_sync.BitrixSyncError as e:
                            st.error(f"❌ {e}")
                elif st.button("🗑 Удалить сделку в Bitrix", key=f"order_bitrix_delete_{oid}",
                               use_container_width=True):
                    st.session_state[del_key] = True
                    st.rerun()

        with st.form(f"order_replace_{oid}"):
            st.markdown("**🔁 Заменить заказ** (старый отменяется, новый — копия)")
            new_inv = st.text_input("Номер счёта нового заказа", value=o.get('invoice_num') or '',
                                    key=f"order_replace_inv_{oid}")
            new_title = st.text_input("Название нового заказа", value=o.get('title') or '',
                                      key=f"order_replace_title_{oid}")
            rc1, rc2 = st.columns(2)
            with rc1:
                drop_prod = st.checkbox("Снять старый с производства", value=True,
                                        key=f"order_replace_prod_{oid}")
            with rc2:
                drop_bx = st.checkbox("Отвязать старый от Bitrix", value=True,
                                      key=f"order_replace_bx_{oid}")
            if st.form_submit_button("🔁 Создать замену", key=f"order_replace_submit_{oid}"):
                new_id = db.replace_order(oid, new_invoice_num=new_inv, new_title=new_title,
                                          user_id=user_id, remove_from_production=drop_prod,
                                          unlink_bitrix=drop_bx)
                if new_id:
                    _order_flash(f"✅ Создан заказ-замена #{new_id}")
                    st.rerun()
                else:
                    st.error("❌ Заказ не найден")


def _render_order_stage_controls(o):
    """Кнопки смены стадии / отмены / удаления заказа — общие для карточки на доске и
    страницы заказа, чтобы логика не расходилась в двух местах."""
    stage = o['stage']
    user_id = st.session_state.user['id']
    if stage in db.ORDER_STAGE_CHAIN:
        chain_idx = db.ORDER_STAGE_CHAIN.index(stage)
        if chain_idx + 1 < len(db.ORDER_STAGE_CHAIN):
            next_stage = db.ORDER_STAGE_CHAIN[chain_idx + 1]
            if st.button(f"→ {ORDER_STAGE_LABELS[next_stage]}",
                         key=f"order_advance_{o['id']}", use_container_width=True):
                db.advance_order_stage(o['id'], user_id)
                st.rerun()
        if stage != 'shipped':
            if st.button("❌ Отменить", key=f"order_cancel_{o['id']}",
                         use_container_width=True):
                db.set_order_stage(o['id'], 'cancelled', user_id)
                st.rerun()

    delete_confirm_key = f"order_delete_confirm_{o['id']}"
    if st.session_state.get(delete_confirm_key):
        st.warning("Удалить заказ безвозвратно? КП, привязанные к нему, "
                   "останутся в базе, но отвяжутся от заказа.")
        dc1, dc2 = st.columns(2)
        with dc1:
            if st.button("✅ Да, удалить", key=f"order_delete_yes_{o['id']}",
                         use_container_width=True):
                db.delete_order(o['id'])
                st.session_state.pop(delete_confirm_key, None)
                st.success(f"🗑 Заказ «{o['title']}» удалён")
                st.rerun()
        with dc2:
            if st.button("Отмена", key=f"order_delete_no_{o['id']}",
                         use_container_width=True):
                st.session_state.pop(delete_confirm_key, None)
                st.rerun()
    else:
        if st.button("🗑 Удалить", key=f"order_delete_{o['id']}",
                     use_container_width=True):
            st.session_state[delete_confirm_key] = True
            st.rerun()

    _render_order_lifecycle_actions(o)


def orders_page():
    st.title("🏠 Доска заказов")
    _render_order_flash()
    st.caption("Заказ = клиент + ТЗ + комментарий. КП/наряды/паспорта, сформированные для него, "
               "тянутся сюда автоматически.")

    # Ненавязчивая подсказка на главном экране (решение пользователя 2026-08-10) —
    # НЕ на каждый rerun, а один раз за вход: флаг живёт в session_state (сбрасывается
    # при новом логине, см. login_page()/выход), закрывается кнопкой «✖» так же, как
    # kp_flash_message ниже по коду.
    if not st.session_state.get('_hide_instruction_banner'):
        ib1, ib2, ib3 = st.columns([5, 1.2, 0.5])
        with ib1:
            st.info("📖 Новый в приложении или забыл термин/наценку? Загляните в «Инструкцию» — "
                    "там и глоссарий для новичков, и точные формулы по каждому типу двери.")
        with ib2:
            if st.button("📖 Открыть инструкцию", use_container_width=True, key="orders_open_instruction"):
                st.session_state._force_menu = "📖 Инструкция"
                st.rerun()
        with ib3:
            if st.button("✖", use_container_width=True, key="orders_hide_instruction_banner",
                         help="Скрыть до следующего входа"):
                st.session_state._hide_instruction_banner = True
                st.rerun()

    oc1, oc2 = st.columns([1, 1])
    with oc1:
        if st.button("➕ Новый заказ", type="primary", use_container_width=True):
            _new_order_dialog()
    with oc2:
        if st.button("🔄 Обновить из Bitrix", use_container_width=True,
                      help="Проверить сделки в стадии «Просчёт» и создать новые заказы. "
                           "Без нажатия происходит автоматически, не чаще раза в "
                           f"{bitrix_sync.AUTO_SYNC_THROTTLE_MINUTES} мин."):
            try:
                result = bitrix_sync.force_sync_now(st.session_state.user['id'])
                n_created = len(result['created'])
                if n_created:
                    st.success(f"✅ Создано новых заказов из Bitrix: {n_created}")
                elif result['found_total'] == 0:
                    st.info("В указанной стадии сделок не найдено (проверьте STAGE_ID в "
                            "настройках или права вебхука).")
                else:
                    parts = []
                    if result['already_linked']:
                        parts.append(f"уже привязано ранее: {result['already_linked']}")
                    if result['skipped_no_company']:
                        parts.append(f"без компании (пропущены): {result['skipped_no_company']}")
                    st.info(f"Найдено сделок в стадии: {result['found_total']}, новых заказов не "
                            f"создано ({'; '.join(parts)}).")
                if result['details']:
                    outcome_labels = {'created': '✅ Создан новый заказ',
                                       'already_linked': '🔗 Уже привязана к заказу',
                                       'skipped_no_company': '⚠️ Пропущена (нет компании)'}
                    detail_rows = []
                    for d in result['details']:
                        row = {'ID сделки': d['deal_id'], 'Название': d['title'],
                               'Результат': outcome_labels.get(d['outcome'], d['outcome'])}
                        if d['outcome'] == 'already_linked':
                            linked_order = db.get_order_by_bitrix_deal_id(d['deal_id'])
                            row['Заказ у нас'] = f"#{linked_order['id']}" if linked_order else '—'
                        detail_rows.append(row)
                    with st.expander("Разбор по каждой сделке", expanded=True):
                        st.dataframe(pd.DataFrame(detail_rows), use_container_width=True, hide_index=True)
            except bitrix_sync.BitrixSyncError as e:
                st.error(f"❌ {e}")
    bitrix_sync.maybe_auto_sync(st.session_state.user['id'])

    all_orders = db.get_orders()
    active_orders = [o for o in all_orders if o['stage'] not in ('cancelled', 'shipped')]
    now = datetime.now()

    pipeline_value = 0
    for o in active_orders:
        order_kps = db.get_order_kps(o['id'])
        if order_kps and order_kps[0]['status'] != 'rejected':
            pipeline_value += order_kps[0]['total_amount'] or 0
    orders_30d = sum(1 for o in all_orders
                      if (_parse_order_ts(o.get('created_at')) or now) >= now - timedelta(days=30))
    in_production_count = sum(1 for o in all_orders if o['stage'] == 'in_production')

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Активных заказов", len(active_orders))
    m2.metric("В производстве", in_production_count)
    m3.metric("Сумма КП в пайплайне", f"{pipeline_value:,.0f} ₽".replace(",", " "))
    m4.metric("Заказов за 30 дней", orders_30d)

    stage_counts = pd.Series(
        {ORDER_STAGE_LABELS[s]: sum(1 for o in all_orders if o['stage'] == s) for s in ORDER_STAGE_ORDER})
    st.bar_chart(stage_counts)

    stale = []
    for o in active_orders:
        created = _parse_order_ts(o.get('created_at'))
        if created:
            days = (now - created).days
            if days >= 7:
                stale.append((days, o))
    stale.sort(key=lambda x: -x[0])
    if stale:
        with st.expander(f"⚠️ Требуют внимания — {len(stale)}"):
            for days, o in stale:
                st.write(f"**{o['title']}** — {o.get('client_name') or '—'} — "
                         f"{_order_stage_badge(o['stage'])} — {days} дн. в работе")

    recent_docs = db.get_recent_documents(limit=5)
    if recent_docs:
        with st.expander("🕓 Последние документы"):
            for d in recent_docs:
                st.caption(f"{_doc_type_badge(d['doc_type'])} — "
                           f"{d.get('client_name') or '—'} — {d.get('created_by_name') or '—'} — "
                           f"{(d['created_at'] or '')[:16]}")

    st.divider()
    st.subheader("📋 Доска")
    search = st.text_input("🔍 Поиск по клиенту/названию", key="orders_board_search")

    board_orders = all_orders
    if search.strip():
        needle = search.strip().lower()
        board_orders = [o for o in all_orders if needle in (o['title'] or '').lower()
                         or needle in (o.get('client_name') or '').lower()]

    orders_by_stage = {s: [] for s in ORDER_STAGE_ORDER}
    for o in board_orders:
        orders_by_stage[o['stage']].append(o)

    # Колонки канбана — фиксированная ширина + горизонтальный скролл вместо
    # сжатия в page width (7 колонок в st.columns() иначе тесно на обычном
    # экране). CSS точечно скопирован через st.container(key=...) — стабильный
    # класс st-key-kanban_board, не трогает общий блок стилей (app.py:44).
    st.markdown("""
        <style>
        .st-key-kanban_board [data-testid="stHorizontalBlock"] {
            flex-wrap: nowrap;
            overflow-x: auto;
            padding-bottom: 6px;
        }
        .st-key-kanban_board [data-testid="stColumn"] {
            min-width: 250px;
            flex: 0 0 auto;
            width: 250px;
        }
        </style>
    """, unsafe_allow_html=True)
    with st.container(key="kanban_board"):
        board_cols = st.columns(len(ORDER_STAGE_ORDER))
        for col, stage in zip(board_cols, ORDER_STAGE_ORDER):
            with col:
                st.markdown(f"{_order_stage_badge(stage)} **{len(orders_by_stage[stage])}**")
                for o in orders_by_stage[stage]:
                    with st.container(border=True):
                        st.markdown(f"**{o['title']}**")
                        st.caption(f"👤 {o.get('client_name') or '—'}")
                        st.caption(f"🗓 {(o.get('created_at') or '')[:16]}")

                        if o.get('ts_file_path') and os.path.exists(o['ts_file_path']):
                            with open(o['ts_file_path'], 'rb') as f:
                                st.download_button("📎 ТЗ", data=f.read(),
                                                    file_name=os.path.basename(o['ts_file_path']),
                                                    key=f"order_ts_dl_{o['id']}", use_container_width=True)
                        else:
                            st.caption("📎 ТЗ не приложено")

                        if o.get('notes'):
                            st.caption(f"💬 {o['notes'][:120]}")

                        order_kps = db.get_order_kps(o['id'])
                        if order_kps:
                            latest = order_kps[0]
                            st.caption(f"📄 КП: {len(order_kps)} (посл. — {_kp_status_badge(latest['status'])})")
                        else:
                            st.caption("📄 КП пока нет")

                        _render_order_stage_controls(o)

                        if st.button("📁 Открыть заказ", key=f"order_open_{o['id']}",
                                     type="primary", use_container_width=True):
                            st.session_state['order_detail_id'] = o['id']
                            st.session_state._force_menu = "📁 Заказ"
                            st.rerun()


def order_detail_page():
    """Отдельная страница заказа: история, единое КП и калькулятор — всё в одном окне,
    без переходов на отдельные страницы меню. Переключатель калькулятора/производства —
    st.radio (не st.tabs): st.tabs не имеет программно управляемого состояния и сбрасывается
    на первую вкладку при любом st.rerun() (напр. после «➕ Добавить в КП» или ✏️
    редактирования позиции) — раньше это выглядело как «калькулятор сбрасывается на
    противопожарный»/«позиция не подгружается» (на самом деле подгружалась в правильный
    session_state, просто была не видна на сброшенной вкладке). st.radio с key
    сохраняет выбор через rerun как обычный виджет — тот же приём, что и везде в проекте
    (см. MODE_DOOR/MODE_TRIM_ONLY, ref_module_switch и т.п.). Исправлено 2026-08-05 по
    отчёту пользователя."""
    order_id = st.session_state.get('order_detail_id')
    o = db.get_order(order_id) if order_id else None

    if not o:
        st.warning("⚠️ Заказ не найден или не выбран.")
        if st.button("← Назад к доске"):
            st.session_state.pop('order_detail_id', None)
            st.session_state._force_menu = "🏠 Доска заказов"
            st.rerun()
        return

    _render_order_flash()

    top_l, top_r = st.columns([5, 1])
    with top_l:
        st.title(f"📁 {o['title']}")
    with top_r:
        st.write("")
        if st.button("← Назад к доске", use_container_width=True):
            st.session_state.pop('order_detail_id', None)
            st.session_state._force_menu = "🏠 Доска заказов"
            st.rerun()

    client = db.get_client(o['client_id']) if o.get('client_id') else None
    st.caption(f"👤 {o.get('client_name') or '—'}"
               + (f"   📞 {client.get('phone') or '—'}   ✉️ {client.get('email') or '—'}" if client else ""))
    st.caption(f"🗓 Создан: {(o.get('created_at') or '')[:16]}")
    if o.get('ts_file_path') and os.path.exists(o['ts_file_path']):
        with open(o['ts_file_path'], 'rb') as f:
            st.download_button("📎 ТЗ", data=f.read(), file_name=os.path.basename(o['ts_file_path']),
                                key="order_detail_ts_dl")
    if o.get('notes'):
        st.caption(f"💬 {o['notes']}")

    st.markdown(f"**Стадия:** {_order_stage_badge(o['stage'])}")
    _render_order_stage_controls(o)

    if o.get('bitrix_deal_id'):
        st.caption(f"🔗 Связан со сделкой Bitrix24 #{o['bitrix_deal_id']}")
        if st.button("📤 Отправить в Bitrix (сумма + документы)", key="order_push_bitrix",
                      help="Если КП ещё не формировался — соберёт и сохранит КП-Excel "
                           "автоматически, отдельно ходить в «Производство» не нужно."):
            try:
                has_doc = _ensure_order_kp_document(order_id, st.session_state.user)
                if not has_doc:
                    st.warning("⚠️ В заказе нет ни одной позиции — нечего отправлять. "
                               "Сначала посчитайте и добавьте позицию в КП ниже.")
                else:
                    result = bitrix_sync.push_order_to_bitrix(order_id, st.session_state.user['id'])
                    sum_text = (f"{result['sum_pushed']:,.0f} ₽".replace(",", " ")
                                if result['sum_pushed'] is not None else "—")
                    st.success(f"✅ Отправлено в Bitrix: сумма {sum_text}, файлов: {result['files_count']}")
            except bitrix_sync.BitrixSyncError as e:
                st.error(f"❌ {e}")
    # Заказ мог быть удалён кнопкой выше — без этой проверки страница попытается
    # читать несуществующий заказ дальше и упадёт.
    if not db.get_order(order_id):
        st.session_state.pop('order_detail_id', None)
        st.session_state._force_menu = "🏠 Доска заказов"
        st.rerun()
        return

    with st.expander("🕓 История", expanded=False):
        events = []
        for h in db.get_order_stage_history(order_id):
            events.append((h['changed_at'], f"🔀 Стадия → {_order_stage_badge(h['stage'])} "
                                             f"({h.get('changed_by_name') or '—'})"))
        for kp in db.get_order_kps(order_id):
            events.append((kp['created_at'], f"📄 КП {kp['kp_number']} — "
                                             f"{_kp_status_badge(kp['status'])}, "
                                             f"{kp['total_amount']:,.0f} ₽".replace(",", " ")))
        for d in db.get_order_documents(order_id):
            events.append((d['created_at'], f"{_doc_type_badge(d['doc_type'])} "
                                             f"сформирован ({d.get('created_by_name') or '—'})"))
        events.sort(key=lambda x: x[0] or '')
        if events:
            for ts, text in events:
                st.caption(f"{(ts or '')[:16]} — {text}")
        else:
            st.caption("История пока пуста — начнёт копиться с этого момента "
                       "(старые записи задним числом не восстанавливаются).")

    st.divider()

    # Переключатель разделов страницы заказа — плитками (st.segmented_control), а не
    # чек-листом (st.radio с кружками) — по просьбе пользователя 2026-08-10, но с тем
    # же требованием, что уже приводило к отказу от st.tabs здесь: состояние обязано
    # переживать rerun (после «➕ Добавить в КП», ✏️ редактирования позиции и т.п.).
    # Проверено отдельным тестом (test_segmented_control_state.py) — segmented_control,
    # в отличие от st.tabs, обычный keyed-виджет и НЕ сбрасывается на rerun, только
    # сам НЕ выбирает 1-й вариант при первом рендере без default — задан явно.
    SECTION_KP, SECTION_CALC, SECTION_PROD = "📄 КП", "🚪 Калькулятор", "🏭 Производство"
    section = st.segmented_control(
        "Раздел заказа", [SECTION_KP, SECTION_CALC, SECTION_PROD],
        default=SECTION_KP, key="order_detail_section", label_visibility="collapsed")

    if section == SECTION_KP:
        # Резолвим "единственное" КП заказа при входе на страницу ДЛЯ ЭТОГО order_id —
        # но НЕ "один раз навсегда за сессию" (было раньше, через per-order флаг
        # "_order_kp_resolved_{order_id}"): такой флаг, выставленный один раз, никогда
        # не сбрасывался, поэтому ПОВТОРНЫЙ заход на уже посещённый в этой сессии заказ
        # (после просмотра ДРУГОГО заказа) не перезагружал kp_items/kp_header заново —
        # оставался черновик от заказа, который смотрели последним, что выглядело как
        # "позиции одного заказа тянутся в другой". Подтверждено пользователем
        # 2026-07-28. Правильное условие — сравнивать с ПОСЛЕДНИМ показанным заказом (не
        # просто "было ли когда-то"), а не сравниваем каждый rerun и внутри одного и
        # того же захода (напр. смена кол-ва в позиции) — это не переинициализирует и
        # не затрёт несохранённые правки.
        if st.session_state.get('_order_kp_last_shown') != order_id:
            order_kps = db.get_order_kps(order_id)
            if len(order_kps) == 1:
                _load_kp_into_session(order_kps[0]['id'])
            elif len(order_kps) == 0:
                st.session_state.kp_items = []
                st.session_state.kp_services = []
                st.session_state.current_kp_id = None
                st.session_state['kp_header'] = {'kp_client_id': o['client_id'], 'kp_order_id': order_id}
                # Иначе номер КП/условия оплаты и т.п. виджеты (см. _kp_field) остаются
                # со значениями предыдущего открытого заказа — тот самый баг с
                # "утекающими" позициями/номером КП между заказами.
                _kp_clear_header_widget_keys()
            st.session_state['_order_kp_last_shown'] = order_id

        order_kps = db.get_order_kps(order_id)
        if len(order_kps) > 1:
            kp_options = [(k['id'], f"ID {k['id']} | {k['kp_number']} | "
                                     f"{KP_STATUS_LABELS.get(k['status'], k['status'])} | "
                                     f"{k['total_amount']:,.0f} ₽".replace(",", " ")) for k in order_kps]
            if 'order_detail_kp_select' not in st.session_state:
                st.session_state['order_detail_kp_select'] = kp_options[0]
            selected_kp = st.selectbox("У заказа несколько КП (старые записи) — выберите, с каким работать",
                                        kp_options, format_func=lambda x: x[1], key="order_detail_kp_select")
            if selected_kp and st.session_state.current_kp_id != selected_kp[0]:
                _load_kp_into_session(selected_kp[0])
                st.rerun()

        _render_kp_draft_editor()

    elif section == SECTION_CALC:
        calculator_options = ["Противопожарная"]
        if _legacy_streamlit_allows_entrance_interior(user['id']):
            calculator_options.extend(["Входная", "Межкомнатная"])
        if st.session_state.get('order_calc_choice') not in calculator_options:
            st.session_state['order_calc_choice'] = calculator_options[0]
        calc_choice = st.radio("Калькулятор", calculator_options,
                                horizontal=True, key="order_calc_choice", label_visibility="collapsed")
        if calc_choice == "Противопожарная":
            calculator_page()
        elif calc_choice == "Входная":
            metal_door_calculator_page()
        else:
            interior_door_calculator_page()

    else:  # SECTION_PROD
        has_pp_items = any(it.get('calc_kind', 'pp') not in NON_PP_CALC_KINDS
                            for it, _kp_id in _order_all_items(order_id))
        if not has_pp_items:
            st.caption("Наряд-заказ и паспорт пока поддерживают только позиции ПП — в этом заказе их нет.")
        else:
            prod_choice = st.radio("Производство", ["🏭 Наряды", "📘 Паспорт", "📦 Расход материалов"],
                                    horizontal=True, key="order_prod_choice", label_visibility="collapsed")
            if prod_choice == "🏭 Наряды":
                st.session_state['naryad_active_order'] = order_id
                _naryad_batch_from_order()
            elif prod_choice == "📘 Паспорт":
                st.session_state['pasport_active_order'] = order_id
                pasport_params, pasport_source_kp_id = _pasport_from_order()
                if pasport_params is not None:
                    _render_pasport_form(pasport_params, pasport_source_kp_id)
            else:
                _materials_report_from_order(order_id)


def clients_page():
    st.title("👥 Клиенты")
    st.caption("Все КП и сформированные документы (наряды/паспорта) в одном месте по клиенту.")

    all_clients = db.get_clients()
    all_orders = db.get_orders()
    clients_with_active_order = {o['client_id'] for o in all_orders
                                  if o.get('client_id') and o['stage'] not in ('cancelled', 'shipped')}
    m1, m2 = st.columns(2)
    m1.metric("Всего клиентов", len(all_clients))
    m2.metric("С активным заказом", len(clients_with_active_order))

    search = st.text_input("🔎 Поиск по названию", key="clients_search")
    clients_list = db.get_clients(search=search or None)

    if 'clients_selected_id' not in st.session_state:
        st.session_state['clients_selected_id'] = None

    with st.container(border=True):
        st.subheader("➕ Новый клиент")
        nc1, nc2 = st.columns(2)
        with nc1:
            new_name = st.text_input("Название / ФИО", key="clients_new_name")
            new_contact = st.text_input("Контактное лицо", key="clients_new_contact")
        with nc2:
            new_phone = st.text_input("Телефон", key="clients_new_phone")
            new_email = st.text_input("Email", key="clients_new_email")
        if st.button("Создать клиента", key="clients_new_create"):
            if new_name.strip():
                new_id = db.create_client(new_name.strip(), new_contact.strip(), new_phone.strip(), new_email.strip())
                for k in ('clients_new_name', 'clients_new_contact', 'clients_new_phone', 'clients_new_email'):
                    st.session_state.pop(k, None)
                st.session_state['clients_selected_id'] = new_id
                st.success(f"✅ Клиент «{new_name}» создан")
                st.rerun()
            else:
                st.error("❌ Укажите название/ФИО клиента")

    st.divider()

    if not clients_list:
        st.info("📭 Клиентов пока нет.")
        return

    rows = [{'ID': c['id'], 'Название': c['name'], 'Контактное лицо': c.get('contact_person') or '',
             'Телефон': c.get('phone') or '', 'Email': c.get('email') or ''} for c in clients_list]
    with st.container(border=True):
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    client_options = [c['id'] for c in clients_list]
    client_by_id = {c['id']: c for c in clients_list}
    if st.session_state['clients_selected_id'] not in client_by_id:
        st.session_state['clients_selected_id'] = client_options[0]

    selected_id = st.selectbox("Открыть карточку клиента", client_options,
                                format_func=lambda cid: client_by_id[cid]['name'],
                                key="clients_selected_id")
    client = client_by_id[selected_id]

    client_kps = db.get_client_kps(selected_id)

    with st.container(border=True):
        st.subheader(f"📇 {client['name']}")
        client_orders_count = sum(1 for o in all_orders if o.get('client_id') == selected_id)
        summary = f"Заказов: {client_orders_count}"
        if client_kps:
            summary += f" · последний КП: {_kp_status_badge(client_kps[0]['status'])}"
        st.caption(summary)

        with st.expander("✏️ Редактировать контакты"):
            edit_name = st.text_input("Название / ФИО", value=client.get('name') or '',
                                       key=f"clients_edit_name_{selected_id}")
            ec1, ec2 = st.columns(2)
            with ec1:
                edit_contact = st.text_input("Контактное лицо", value=client.get('contact_person') or '',
                                              key=f"clients_edit_contact_{selected_id}")
                edit_phone = st.text_input("Телефон", value=client.get('phone') or '',
                                            key=f"clients_edit_phone_{selected_id}")
            with ec2:
                edit_email = st.text_input("Email", value=client.get('email') or '',
                                            key=f"clients_edit_email_{selected_id}")
                edit_inn = st.text_input("ИНН", value=client.get('inn') or '',
                                          key=f"clients_edit_inn_{selected_id}")
            edit_notes = st.text_area("Примечание", value=client.get('notes') or '',
                                       key=f"clients_edit_notes_{selected_id}")
            if st.button("💾 Сохранить", key=f"clients_edit_save_{selected_id}"):
                if not edit_name.strip():
                    st.error("❌ Укажите название/ФИО клиента")
                else:
                    db.update_client(selected_id, name=edit_name.strip(), contact_person=edit_contact,
                                      phone=edit_phone, email=edit_email, inn=edit_inn, notes=edit_notes)
                    st.success("✅ Сохранено")
                    st.rerun()

        col_kp, col_docs = st.columns(2)

        with col_kp:
            st.markdown("**📄 КП клиента**")
            if client_kps:
                kp_rows = [{
                    'Номер': k['kp_number'], 'Статус': KP_STATUS_LABELS.get(k['status'], k['status']),
                    'Сумма': f"{k['total_amount']:,.0f} ₽".replace(",", " "),
                    'Создано': (k['created_at'] or '')[:16],
                } for k in client_kps]
                st.dataframe(pd.DataFrame(kp_rows), use_container_width=True, hide_index=True)
            else:
                st.caption("Пока нет КП, привязанных к этому клиенту.")

        with col_docs:
            st.markdown("**🗂 Документы клиента**")
            client_docs = db.get_client_documents(selected_id)
            if client_docs:
                doc_rows = [{
                    'Тип': DOCUMENT_TYPE_LABELS.get(d['doc_type'], d['doc_type']),
                    'Файл': os.path.basename(d['file_path']),
                    'Создано': (d['created_at'] or '')[:16],
                } for d in client_docs]
                st.dataframe(pd.DataFrame(doc_rows), use_container_width=True, hide_index=True)
            else:
                st.caption("Пока нет сформированных документов для этого клиента.")


def _kp_clear_header_widget_keys():
    """Стирает ключи виджетов шапки КП (см. _kp_field) — при value= через kp_header их
    надо пересоздать заново, иначе виджет с уже существующим key= проигнорирует новое
    значение kp_header и покажет своё СТАРОЕ состояние (напр. номер КП от предыдущего
    открытого заказа "утекал" бы в черновик другого заказа и ломал сохранение уникальным
    номером). Общая для _load_kp_into_session и для сброса черновика на пустой заказ."""
    for k in ('kp_client_id', 'kp_number',
              'kp_payment_terms', 'kp_production_days', 'kp_notes',
              'kp_date', 'kp_valid_until', 'kp_new_client_toggle',
              'kp_new_client_name', 'kp_new_client_contact',
              'kp_new_client_phone', 'kp_new_client_email'):
        st.session_state.pop(k, None)


def _load_kp_into_session(kp_id):
    """Загружает сохранённое КП в session_state (kp_items/kp_services/kp_header/
    current_kp_id) для дальнейшего редактирования — общая логика для вкладки «Сохранённые
    КП» на kp_page() и для страницы заказа. Возвращает шапку КП (db.get_kp)."""
    header = db.get_kp(kp_id)
    items_db = db.get_kp_items(kp_id)
    kp_header = st.session_state.setdefault('kp_header', {})
    kp_header['kp_client_id'] = header.get('client_id')
    kp_header['kp_order_id'] = header.get('order_id')
    # КП, сохранённые до появления сущности "клиент", не привязаны (client_id=NULL) —
    # сохраняем исходный текст имени/контакта как запасной вариант, иначе при открытии
    # он бы обнулялся и КП нельзя было бы пересохранить без явного создания клиента.
    kp_header['kp_legacy_customer_name'] = header.get('customer_name') or ''
    kp_header['kp_legacy_contact_person'] = header.get('contact_person') or ''
    kp_header['kp_number'] = header['kp_number']
    kp_header['kp_payment_terms'] = header['payment_terms'] or ''
    kp_header['kp_production_days'] = header['production_days'] or 10
    kp_header['kp_notes'] = header['notes'] or ''
    # kp_date/valid_until хранятся в БД строкой (ISO) — st.date_input ждёт date/datetime;
    # при отсутствии/битой строке просто не трогаем (останется дефолт, как было раньше)
    for db_field, header_key in (('kp_date', 'kp_date'), ('valid_until', 'kp_valid_until')):
        if header.get(db_field):
            try:
                kp_header[header_key] = datetime.fromisoformat(header[db_field]).date()
            except (ValueError, TypeError):
                pass
    _kp_clear_header_widget_keys()
    restored = [_kp_item_from_db_row(r) for r in items_db]
    st.session_state.kp_items = [it for it in restored if it.get('kind') != 'service']
    st.session_state.kp_services = [
        {'name': it.get('_name', 'Услуга'), 'amount': it.get('selling_price', 0), 'mode': 'separate'}
        for it in restored if it.get('kind') == 'service'
    ]
    st.session_state.current_kp_id = kp_id
    return header


def _render_kp_draft_editor():
    """Клиент + шапка КП + позиции + услуги + сохранение/генерация — вынесено из
    kp_page()'s tab2 без изменения логики, чтобы страница заказа могла работать
    с тем же черновиком (kp_items/kp_services/kp_header/current_kp_id) в своём окне."""
    user = st.session_state.user
    # Флеш-сообщение — здесь, а не в kp_page(), т.к. эта функция также рендерится
    # напрямую из order_detail_page() (без обёртки kp_page()). Подтверждено
    # пользователем 2026-07-28.
    if st.session_state.get('kp_flash_message'):
        st.success(st.session_state.pop('kp_flash_message'))
    if st.session_state.current_kp_id:
        current_status = db.get_kp(st.session_state.current_kp_id)['status']
        st.info(f"✏️ Редактируется КП ID {st.session_state.current_kp_id} — статус: "
                f"{_kp_status_badge(current_status)}")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("✅ Клиент утвердил", use_container_width=True):
                db.update_kp_status(st.session_state.current_kp_id, 'approved')
                st.success("✅ КП отмечено как утверждённое")
                st.rerun()
        with c2:
            if st.button("❌ Клиент отклонил", use_container_width=True):
                db.update_kp_status(st.session_state.current_kp_id, 'rejected')
                st.warning("КП отмечено как отклонённое")
                st.rerun()

    st.divider()

    # ========================================================================
    # ДАННЫЕ КЛИЕНТА
    # ========================================================================
    st.subheader("👤 Данные клиента")

    kp_header = st.session_state.setdefault('kp_header', {})
    clients_list = db.get_clients()
    client_by_id = {c['id']: c for c in clients_list}
    client_options = [None] + [c['id'] for c in clients_list]
    if 'kp_client_id' not in st.session_state:
        stored_client_id = kp_header.get('kp_client_id')
        st.session_state['kp_client_id'] = stored_client_id if stored_client_id in client_by_id else None

    def _client_label(cid):
        return "➕ Новый клиент" if cid is None else client_by_id[cid]['name']

    c_client, c_new = st.columns([3, 1])
    with c_client:
        selected_client_id = st.selectbox("Клиент", client_options, format_func=_client_label,
                                           key="kp_client_id")
    kp_header['kp_client_id'] = selected_client_id
    with c_new:
        st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        new_client_toggle = st.toggle("Новый клиент", key="kp_new_client_toggle")

    legacy_customer_name = kp_header.get('kp_legacy_customer_name', '')
    legacy_contact_person = kp_header.get('kp_legacy_contact_person', '')

    if selected_client_id is None or new_client_toggle:
        with st.container(border=True):
            st.caption("➕ Новый клиент")
            if legacy_customer_name:
                st.caption(f"⚠️ Это КП сохранено без карточки клиента (старая запись: "
                           f"«{legacy_customer_name}») — создайте клиента ниже или выберите "
                           f"существующего в списке выше, иначе при сохранении покупатель "
                           f"останется как в старой записи.")
            # Поля предзаполняем текстом старой записи только один раз (при первом
            # показе формы для этого КП) — как обычный text_input с value=, не через
            # session_state напрямую, чтобы пользователь мог их свободно менять.
            if 'kp_new_client_name' not in st.session_state:
                st.session_state['kp_new_client_name'] = legacy_customer_name
            if 'kp_new_client_contact' not in st.session_state:
                st.session_state['kp_new_client_contact'] = legacy_contact_person
            nc1, nc2 = st.columns(2)
            with nc1:
                new_client_name = st.text_input("Название / ФИО", key="kp_new_client_name")
                new_client_contact = st.text_input("Контактное лицо", key="kp_new_client_contact")
            with nc2:
                new_client_phone = st.text_input("Телефон", key="kp_new_client_phone")
                new_client_email = st.text_input("Email", key="kp_new_client_email")
            if st.button("Создать клиента", key="kp_new_client_create"):
                if new_client_name.strip():
                    new_id = db.create_client(new_client_name.strip(), new_client_contact.strip(),
                                               new_client_phone.strip(), new_client_email.strip())
                    kp_header['kp_client_id'] = new_id
                    st.session_state.pop('kp_client_id', None)
                    st.session_state.pop('kp_new_client_toggle', None)
                    for k in ('kp_new_client_name', 'kp_new_client_contact',
                              'kp_new_client_phone', 'kp_new_client_email'):
                        st.session_state.pop(k, None)
                    st.success(f"✅ Клиент «{new_client_name}» создан")
                    st.rerun()
                else:
                    st.error("❌ Укажите название/ФИО клиента")

    if selected_client_id is not None:
        client = client_by_id[selected_client_id]
        customer_name = client['name']
        contact_person = client.get('contact_person') or ''
        st.caption(f"📞 {client.get('phone') or '—'}   ✉️ {client.get('email') or '—'}")
    else:
        # Клиент не выбран/не создан — не обнуляем покупателя, если КП уже было
        # сохранено со старой (текстовой, без карточки клиента) записью.
        customer_name = legacy_customer_name
        contact_person = legacy_contact_person

    c1, c2 = st.columns(2)

    with c1:
        # Виджет kp_number ещё не создан в этом прогоне (он ниже) — можно чистить
        # его session_state, не нарушая запрет Streamlit "нельзя менять state уже
        # инстанциированного виджета". Сам номер обновляем через kp_header, откуда
        # _kp_field возьмёт его как default при пересоздании ключа.
        if st.session_state.pop('_kp_number_regen_pending', False):
            st.session_state.pop('kp_number', None)
        c_num, c_gen = st.columns([4, 1])
        with c_num:
            kp_number = _kp_field(st.text_input, "Номер КП", "kp_number",
                                   _generate_kp_number(customer_name))
        with c_gen:
            st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            if st.button("🔄", key="kp_number_regen", use_container_width=True,
                         help="Перегенерировать номер по текущему клиенту (счётчик за год + имя клиента)"):
                new_number = _generate_kp_number(customer_name)
                st.session_state.setdefault('kp_header', {})['kp_number'] = new_number
                st.session_state['_kp_number_regen_pending'] = True
                st.rerun()

    with c2:
        kp_date = _kp_field(st.date_input, "Дата КП", "kp_date", datetime.now())
        valid_until = _kp_field(st.date_input, "Действительно до", "kp_valid_until",
                                 datetime.now() + timedelta(days=10))
        payment_terms = _kp_field(st.text_input, "Условия оплаты", "kp_payment_terms", "Предоплата 50%")

    production_days = _kp_field(st.number_input, "Срок изготовления, р.д.", "kp_production_days", 10,
                                 min_value=5, max_value=60)
    company_override = _kp_field(
        st.selectbox, "Компания в печатной форме", "kp_company_override", "auto",
        options=["auto", "ng", "bdk"],
        format_func=lambda x: {"auto": "Авто (по типу позиций: ПП→НГ ГРУПП, входные/межкомнатные→БДК)",
                                "ng": "Только НГ ГРУПП", "bdk": "Только БДК"}[x],
        help="«Авто» — как раньше, разбивает КП на 2 файла по типу позиций. Принудительный выбор "
             "собирает ВСЕ позиции в один файл выбранной компании независимо от типа.")
    notes = _kp_field(st.text_area, "Примечание", "kp_notes", "")

    st.divider()
    st.subheader("📦 Позиции КП")

    if not st.session_state.kp_items:
        st.warning("⚠️ Нет позиций. Добавьте из калькулятора.")
    else:
        # Логистика (и другие услуги в режиме "разнести") размазывается по дверям
        # пропорционально их сумме — см. _final_items_with_services() ниже (та же
        # формула). Тут считаем ЗАРАНЕЕ, ДО отрисовки строк, чтобы показать разбивку
        # по каждой позиции прямо в таблице ("сколько логистики пойдёт в эту дверь"),
        # а не только видеть эффект на итоговом ИТОГО. Подтверждено пользователем
        # 2026-07-28. Скидку на всё КП (kp_discount_percent) сюда не подмешиваем — то
        # поле физически объявлено ниже этой таблицы в коде, здесь ещё недоступно;
        # колонка "Сумма" рядом тоже её не учитывает — та же, уже существующая, вилка.
        for item in st.session_state.kp_items:
            if '_uid' not in item:
                item['_uid'] = uuid.uuid4().hex

        distribute_total = sum(s['amount'] for s in st.session_state.kp_services if s['mode'] == 'distribute')

        def _item_unit_price_and_qty(it):
            uid = it['_uid']
            disc_type = st.session_state.get(f"kp_discount_type_{uid}", it.get('discount_type', 'percent'))
            disc_val = st.session_state.get(f"kp_discount_val_{uid}", it.get('discount_value', it.get('discount_percent', 0)))
            qty = st.session_state.get(f"kp_qty_{uid}", it.get('quantity', 1))
            base_p = it.get('selling_price', 0)
            if disc_type == 'rubles':
                up = max(0, base_p - disc_val)
            else:
                up = base_p * (1 - disc_val / 100)
            return up, qty

        doors_sum_for_logistics = sum(
            up * qty for up, qty in (_item_unit_price_and_qty(it) for it in st.session_state.kp_items))
        logistics_per_unit_by_uid = {}
        if distribute_total and doors_sum_for_logistics > 0:
            for it in st.session_state.kp_items:
                up, qty = _item_unit_price_and_qty(it)
                extra_total = distribute_total * ((up * qty) / doors_sum_for_logistics)
                logistics_per_unit_by_uid[it['_uid']] = extra_total / qty if qty else 0

        col_widths = [3, 1, 1.4, 1.3, 1.3, 1.3, 1.3, 1.3, 1, 1]
        h1, h2, h2b, h3, h_log, h3b, h4, h4b, h5, h6 = st.columns(col_widths)
        h1.caption("Позиция")
        h2.caption("Кол-во")
        h2b.caption("Скидка")
        h3.caption("Цена/шт")
        h_log.caption("Логистика")
        h3b.caption("Цена с лог.")
        h4.caption("Сумма")
        h4b.caption("Сумма с лог.")
        for idx, item in enumerate(st.session_state.kp_items):
            if '_uid' not in item:
                item['_uid'] = uuid.uuid4().hex
            uid = item['_uid']
            c1, c2, c2b, c3, c_log, c3b, c4, c4b, c5, c6 = st.columns(col_widths)
            with c1:
                dims = f" — {item.get('width', 0)}×{item.get('height', 0)} мм" \
                    if item.get('width') and item.get('height') else ""
                auto_name = describe_item_name(item)
                custom_name = st.text_input(
                    "Своё название", value=item.get('custom_name', ''),
                    key=f"kp_custom_name_{uid}", placeholder=f"Авто: {auto_name}",
                    label_visibility="collapsed",
                    help="Если оставить пустым — используется автоназвание по параметрам")
                st.session_state.kp_items[idx]['custom_name'] = custom_name
                st.write(f"**{idx + 1}. {custom_name or auto_name}**{dims}")
                st.caption(describe_item_hardware(item))
            with c2:
                new_qty = st.number_input("Кол-во", 1, 100_000, item.get('quantity', 1),
                                          key=f"kp_qty_{uid}", label_visibility="collapsed")
                st.session_state.kp_items[idx]['quantity'] = new_qty
            with c2b:
                dc1, dc2 = st.columns([1.1, 2.0])
                with dc1:
                    disc_type = st.selectbox(
                        "Тип", ['percent', 'rubles'],
                        index=0 if item.get('discount_type', 'percent') == 'percent' else 1,
                        format_func=lambda x: "%" if x == 'percent' else "₽",
                        key=f"kp_discount_type_{uid}", label_visibility="collapsed"
                    )
                    st.session_state.kp_items[idx]['discount_type'] = disc_type
                with dc2:
                    max_disc = 100 if disc_type == 'percent' else 10_000_000
                    disc_val = st.number_input(
                        "Скидка", 0, max_disc, int(item.get('discount_value', item.get('discount_percent', 0))),
                        key=f"kp_discount_val_{uid}", label_visibility="collapsed"
                    )
                    st.session_state.kp_items[idx]['discount_value'] = disc_val
                    st.session_state.kp_items[idx]['discount_percent'] = disc_val if disc_type == 'percent' else 0

            base_price = item.get('selling_price', 0)
            if disc_type == 'rubles':
                unit_price = max(0, base_price - disc_val)
                has_disc = disc_val > 0
            else:
                unit_price = base_price * (1 - disc_val / 100)
                has_disc = disc_val > 0

            with c3:
                if has_disc:
                    st.write(f"~~{base_price:,.0f}~~ **{unit_price:,.0f} ₽**".replace(",", " "))
                else:
                    st.write(f"{unit_price:,.0f} ₽".replace(",", " "))
            logistics_per_unit = logistics_per_unit_by_uid.get(uid)
            with c_log:
                st.write(f"{logistics_per_unit:,.0f} ₽".replace(",", " ") if logistics_per_unit else "—")
            with c3b:
                if logistics_per_unit:
                    st.write(f"**{unit_price + logistics_per_unit:,.0f} ₽**".replace(",", " "))
                else:
                    st.write("—")
            with c4:
                st.write(f"**{unit_price * new_qty:,.0f} ₽**".replace(",", " "))
            with c4b:
                if logistics_per_unit:
                    st.write(f"**{(unit_price + logistics_per_unit) * new_qty:,.0f} ₽**".replace(",", " "))
                else:
                    st.write("—")
            with c5:
                if st.button("✏️", key=f"kp_edit_{uid}", help="Пересчитать в калькуляторе и заменить"):
                    # calc_kind — какой из 3 калькуляторов считал эту позицию (нет
                    # поля = 'pp', старые записи до появления входной/межкомнатной в КП).
                    calc_kind = item.get('calc_kind', 'pp')
                    default_params, params_key, result_key, target_menu, target_calc_choice = (
                        EDIT_KIND_CONFIG.get(calc_kind, EDIT_KIND_CONFIG['pp']))
                    edit_params = {**default_params, **item}
                    # _name/_hardware — кэш описания, посчитанный на момент прошлого
                    # сохранения; если тащить их дальше, название/фурнитура в КП
                    # навсегда останутся старыми даже после смены полотен/фурнитуры.
                    # _uid — идентификатор СТРОКИ в kp_items (виджет-ключ), не параметр
                    # калькулятора; если утащить его в params и потом нажать "Добавить
                    # в КП" (а не "Сохранить изменения" — например, после переключения
                    # режима/типа конструкции, из-за чего calc_kind перестал совпадать)
                    # новая позиция получит ТОТ ЖЕ _uid, что и редактируемая — конфликт
                    # ключей виджетов (StreamlitDuplicateElementKey) на странице КП.
                    edit_params.pop('_name', None)
                    edit_params.pop('_hardware', None)
                    edit_params.pop('_uid', None)
                    st.session_state[params_key] = edit_params
                    st.session_state.pop(result_key, None)
                    # Межкомнатная страница ветвится на 3 режима (см. MODE_DOOR/
                    # MODE_TRIM_ONLY/MODE_CONSTRUCT) — переключатель нужно выставить ДО
                    # открытия страницы, иначе позиция откроется не в том режиме (виджет
                    # ещё не создан в этом прогоне — присвоение безопасно, см. память
                    # проекта про widget state same-run write).
                    if calc_kind in ('interior', 'interior_trim', 'interior_construct',
                                      'interior_construct_shchitovaya'):
                        st.session_state['interior_calc_mode'] = {
                            'interior_trim': MODE_TRIM_ONLY, 'interior_construct': MODE_CONSTRUCT,
                            'interior_construct_shchitovaya': MODE_CONSTRUCT,
                        }.get(calc_kind, MODE_DOOR)
                        if calc_kind == 'interior_construct_shchitovaya':
                            st.session_state['interior_construct_type'] = 'shchitovaya'
                        elif calc_kind == 'interior_construct':
                            st.session_state['interior_construct_type'] = 'karkas'
                    st.session_state.kp_edit_index = idx
                    # Калькулятор раскрывается ПРЯМО ПОД этой строкой (контейнер с
                    # рамкой, не expander — калькуляторы сами используют expander'ы
                    # для разбора себестоимости, а Streamlit не разрешает expander
                    # внутри expander'а). Решение пользователя 2026-08-10: раньше тут
                    # был переход на отдельный раздел/страницу — теперь никакой
                    # навигации, просто разворачиваем нужный калькулятор на месте.
                    st.session_state.kp_inline_edit_idx = idx
                    st.rerun()
            with c6:
                if st.button("🗑", key=f"kp_remove_{uid}", help="Удалить позицию"):
                    st.session_state.kp_items.pop(idx)
                    st.rerun()

            articles = item.get('articles') or {}
            if articles:
                with st.expander(f"📋 Состав позиции №{idx + 1}"):
                    rows = [{'Статья': name, 'Сумма, ₽': data['sum'], 'Прим.': data['unit']}
                            for name, data in articles.items() if data.get('sum', 0)]
                    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

            if st.session_state.get('kp_inline_edit_idx') == idx:
                with st.container(border=True):
                    if st.button("✖ Закрыть редактор", key=f"kp_inline_close_{uid}"):
                        st.session_state.pop('kp_inline_edit_idx', None)
                        st.session_state.pop('kp_edit_index', None)
                        st.rerun()
                    inline_calc_choice = CALC_KIND_REGISTRY.get(
                        item.get('calc_kind', 'pp'), CALC_KIND_REGISTRY['pp'])['calc_choice']
                    if inline_calc_choice == "Противопожарная":
                        calculator_page()
                    elif inline_calc_choice == "Входная":
                        metal_door_calculator_page()
                    else:
                        interior_door_calculator_page()

        # Подтверждение — та же схема, что и у удаления заказа (см. order_delete_confirm):
        # это стирает ВСЕ позиции черновика разом, без возможности отменить, поэтому
        # не должно срабатывать от одного случайного клика (решение пользователя
        # 2026-08-05 после аудита «неудобств» — раньше срабатывало сразу).
        if st.session_state.get('kp_clear_all_confirm'):
            st.warning("Удалить ВСЕ позиции текущего черновика? Отменить это будет нельзя "
                       "(если черновик уже сохранён в базу — сами позиции там останутся, "
                       "пока черновик не пересохранят поверх).")
            cc1, cc2 = st.columns(2)
            with cc1:
                if st.button("✅ Да, очистить всё", key="kp_clear_all_yes", use_container_width=True):
                    st.session_state.kp_items = []
                    st.session_state.pop('kp_clear_all_confirm', None)
                    st.rerun()
            with cc2:
                if st.button("Отмена", key="kp_clear_all_no", use_container_width=True):
                    st.session_state.pop('kp_clear_all_confirm', None)
                    st.rerun()
        else:
            if st.button("🗑 Очистить все позиции"):
                st.session_state['kp_clear_all_confirm'] = True
                st.rerun()

    st.markdown("**🚚 Доп. услуги (логистика, монтаж и т.п.)**")
    if st.session_state.kp_services:
        for sidx, svc in enumerate(st.session_state.kp_services):
            c1, c2, c3, c4 = st.columns([3, 2, 2, 1])
            with c1:
                st.write(svc['name'])
            with c2:
                st.write(f"{svc['amount']:,} ₽".replace(",", " "))
            with c3:
                st.write("📄 Отдельной строкой" if svc['mode'] == 'separate' else "📊 Разнесено по позициям")
            with c4:
                if st.button("🗑", key=f"kp_svc_remove_{sidx}", help="Удалить услугу"):
                    st.session_state.kp_services.pop(sidx)
                    st.rerun()

    with st.container(border=True):
        st.markdown("**➕ Добавить услугу**")
        c1, c2, c3, c4 = st.columns([3, 2, 3, 1])
        with c1:
            svc_name = st.text_input("Название", value="Логистика", key="kp_svc_name",
                                      label_visibility="collapsed")
        with c2:
            svc_amount = st.number_input("Сумма, ₽", min_value=0, value=0, step=500,
                                          key="kp_svc_amount", label_visibility="collapsed")
        with c3:
            svc_mode = st.radio("Показать в КП", ["Отдельной строкой", "Разнести по позициям"],
                                 horizontal=True, key="kp_svc_mode", label_visibility="collapsed")
        with c4:
            if st.button("➕", key="kp_svc_add", help="Добавить услугу"):
                st.session_state.kp_services.append({
                    'name': svc_name, 'amount': svc_amount,
                    'mode': 'separate' if svc_mode == "Отдельной строкой" else 'distribute',
                })
                st.rerun()

    kp_discount_percent = _kp_field(st.number_input, "Скидка на всё КП, %", "kp_discount_percent", 0,
                                     min_value=0, max_value=100,
                                     help="Общая скидка сверх скидок на отдельные позиции — "
                                          "на двери, услуги считаются отдельно и скидку не получают")

    def _final_items_with_services():
        """Позиции для Excel/БД: скидка на позицию — сначала, затем скидка на всё КП —
        обе только на двери (услуги считаются отдельно и скидку не получают), затем
        услуги 'разнести' раскладываются в цены дверей пропорционально их сумме."""
        # ВАЖНО: работаем на КОПИЯХ (door_items), не на самих
        # st.session_state.kp_items — иначе после первого же сохранения/экспорта
        # скидка "впечаталась" бы в selling_price, а discount_percent остался
        # бы прежним (напр. 10%), и при повторном открытии сохранённого
        # черновика/пересчёте применился бы ВТОРОЙ раз поверх уже
        # задисконтированной цены. В копиях, уходящих в Excel/БД, поэтому
        # обнуляем discount_percent — сама скидка уже отражена в selling_price.
        door_items = [dict(it) for it in st.session_state.kp_items]
        for it in door_items:
            disc_type = it.get('discount_type', 'percent')
            disc_val = it.get('discount_value', it.get('discount_percent', 0))
            if disc_type == 'rubles':
                it['selling_price'] = max(0, it.get('selling_price', 0) - disc_val)
            elif disc_val:
                it['selling_price'] = it.get('selling_price', 0) * (1 - disc_val / 100)
            it['discount_percent'] = 0
            it['discount_value'] = 0
        if kp_discount_percent:
            for it in door_items:
                it['selling_price'] = it.get('selling_price', 0) * (1 - kp_discount_percent / 100)
        doors_sum = sum(it.get('selling_price', 0) * it.get('quantity', 1) for it in door_items)
        distribute_total = sum(s['amount'] for s in st.session_state.kp_services if s['mode'] == 'distribute')
        if distribute_total and doors_sum > 0:
            for it in door_items:
                qty = it.get('quantity', 1)
                item_sum = it.get('selling_price', 0) * qty
                extra_total = distribute_total * (item_sum / doors_sum)
                it['selling_price'] = it.get('selling_price', 0) + extra_total / qty
        service_rows = [
            {'kind': 'service', '_name': s['name'], '_hardware': '', 'quantity': 1,
             'selling_price': s['amount'], 'notes': ''}
            for s in st.session_state.kp_services if s['mode'] == 'separate'
        ]
        return door_items + service_rows

    total = sum(r.get('selling_price', 0) * r.get('quantity', 1) for r in _final_items_with_services())
    if st.session_state.kp_items or st.session_state.kp_services:
        discount_note = f" (со скидкой {kp_discount_percent:.0f}%)" if kp_discount_percent else ""
        st.success(f"💰 **ИТОГО{discount_note}:** {total:,.0f} ₽".replace(",", " "))

    st.divider()

    def _items_for_db_save():
        enriched = []
        for it in _final_items_with_services():
            it2 = dict(it)
            # custom_name (введённое вручную) перебивает даже уже закэшированное
            # авто-_name (у входных/межкомнатных позиций оно всегда есть) — иначе
            # setdefault ничего бы не поменял для них.
            it2['_name'] = it.get('custom_name') or it.get('_name') or describe_item_name(it)
            it2.setdefault('_hardware', describe_item_hardware(it))
            enriched.append(it2)
        return enriched

    def _build_kp_data():
        # items — ОБЯЗАТЕЛЬНО через _items_for_db_save(), не «сырой»
        # _final_items_with_services() напрямую: без обогащения _name у
        # позиций ПП (единственный калькулятор, не проставляющий _name уже
        # при «Добавить в КП») в СГЕНЕРИРОВАННЫЙ Excel уходило дефолтное
        # родовое название вместо вписанного вручную custom_name — при этом
        # в БД (которая всегда сохранялась через _items_for_db_save отдельно)
        # название было верным. Баг обнаружен пользователем 2026-08-10.
        return {
            'kp_number': kp_number, 'customer_name': customer_name, 'contact_person': contact_person,
            'client_id': selected_client_id, 'order_id': kp_header.get('kp_order_id'),
            'kp_date': kp_date, 'valid_until': valid_until, 'payment_terms': payment_terms,
            'production_days': production_days, 'notes': notes, 'items': _items_for_db_save(),
            'manager': {'full_name': user['full_name'], 'phone': user.get('phone', ''), 'email': user.get('email', '')},
            'company_override': company_override,
        }

    c1, c2 = st.columns(2)
    with c1:
        if st.button("💾 Сохранить черновик", use_container_width=True):
            if not customer_name:
                st.error("❌ Укажите покупателя!")
            elif not st.session_state.kp_items:
                st.error("❌ Добавьте хотя бы одну позицию!")
            else:
                try:
                    kp_id = db.save_kp(_build_kp_data(), _items_for_db_save(),
                                       user['id'], kp_id=st.session_state.current_kp_id)
                    st.session_state.current_kp_id = kp_id
                    st.session_state.kp_flash_message = f"✅ Черновик сохранён (ID: {kp_id})"
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ Ошибка сохранения: {e}")

    with c2:
        if st.button("📥 Сформировать КП (Excel)", type="primary", use_container_width=True):
            if not customer_name:
                st.error("❌ Укажите покупателя!")
            elif not st.session_state.kp_items:
                st.error("❌ Добавьте хотя бы одну позицию!")
            else:
                try:
                    kp_data = _build_kp_data()
                    kp_id = db.save_kp(kp_data, _items_for_db_save(),
                                       user['id'], kp_id=st.session_state.current_kp_id)
                    st.session_state.current_kp_id = kp_id
                    if db.get_kp(kp_id)['status'] == 'draft':
                        db.update_kp_status(kp_id, 'sent')

                    # Печатная форма разбивается по компаниям (НГ ГРУПП = ПП, БДК =
                    # входные/межкомнатные) — КП в базе остаётся одно, разбивка только
                    # в выгрузке, т.к. это два разных юрлица с разными шаблонами/реквизитами.
                    # company_override позволяет вручную собрать ВСЕ позиции в один файл
                    # выбранной компании, независимо от типа (подтверждено 2026-07-22) —
                    # НГ ГРУПП поверх реального ПП-шаблона, поэтому позиции входных/
                    # межкомнатных в нём могут выглядеть неполно (нет специфичных полей
                    # вроде остекления/фрамуги) — при выборе такого сочетания стоит
                    # свериться с результатом глазами.
                    all_items = kp_data['items']
                    company_override = kp_data.get('company_override', 'auto')
                    if company_override == 'ng':
                        pp_items, bdk_items = all_items, []
                    elif company_override == 'bdk':
                        pp_items, bdk_items = [], all_items
                    else:
                        pp_only = [it for it in all_items if it.get('calc_kind', 'pp') not in NON_PP_CALC_KINDS]
                        bdk_only = [it for it in all_items if it.get('calc_kind') in NON_PP_CALC_KINDS]
                        if pp_only and bdk_only:
                            # Смешанный КП (ПП + входные/межкомнатные) — раньше всегда
                            # разбивался на 2 файла по компаниям; теперь, если типов
                            # позиций 2+, ВСЁ идёт одним файлом БДК (подтверждено
                            # пользователем 2026-07-28).
                            pp_items, bdk_items = [], all_items
                        else:
                            pp_items, bdk_items = pp_only, bdk_only

                    generated_files = []
                    if pp_items:
                        path_pp = generate_kp_excel({**kp_data, 'items': pp_items})
                        db.log_document(selected_client_id, kp_id, 'kp_excel', path_pp, user['id'])
                        generated_files.append(('НГ ГРУПП', path_pp))
                    if bdk_items:
                        path_bdk = generate_bdk_kp_excel({**kp_data, 'items': bdk_items})
                        db.log_document(selected_client_id, kp_id, 'kp_excel', path_bdk, user['id'])
                        generated_files.append(('БДК', path_bdk))

                    st.success(f"✅ КП сформировано и сохранено (ID: {kp_id})!")
                    for company_label, output_path in generated_files:
                        st.code(f"📁 {company_label}: {output_path}")
                        with open(output_path, "rb") as f:
                            st.download_button(
                                f"💾 Скачать КП ({company_label})",
                                data=f.read(),
                                file_name=output_path.split("/")[-1],
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key=f"kp_download_{company_label}_{kp_id}",
                            )
                except Exception as e:
                    st.error(f"❌ Ошибка: {e}")


def kp_page():
    st.title("📄 Формирование коммерческого предложения")

    user = st.session_state.user
    if 'kp_items' not in st.session_state:
        st.session_state.kp_items = []
    if 'kp_services' not in st.session_state:
        st.session_state.kp_services = []
    if 'current_kp_id' not in st.session_state:
        st.session_state.current_kp_id = None

    # Переход "🧮 Перейти к расчёту" с доски заказов — подставляем клиента и заказ в НОВЫЙ
    # черновик (не трогаем, если уже редактируется существующее КП). Потребляем сразу,
    # одноразово — иначе active_order "прилипнет" к следующим несвязанным КП.
    active_order = st.session_state.pop('active_order', None)
    if active_order and st.session_state.current_kp_id is None:
        kp_header = st.session_state.setdefault('kp_header', {})
        kp_header['kp_client_id'] = active_order['client_id']
        kp_header['kp_order_id'] = active_order['order_id']
        st.session_state.pop('kp_client_id', None)
        st.info(f"🗂 Черновик привязан к заказу — клиент подставлен автоматически.")

    # Отложенное переключение вкладки (см. кнопки «📂 Открыть»/«🆕 Новое КП» ниже) —
    # ДО создания самого виджета kp_page_tab в этом прогоне: присвоить
    # st.session_state['kp_page_tab'] НАПРЯМУЮ из кнопки нельзя (кнопка рендерится
    # внутри контента, который выбирается ПОСЛЕ виджета радио — на момент клика виджет
    # этого прогона уже создан, Streamlit запрещает менять его state постфактum, см.
    # память проекта: widget_state_same_run_write). Поэтому кнопки ставят отдельный
    # флаг, а виджет читает и потребляет его ЗДЕСЬ, до своего создания.
    if st.session_state.pop('_kp_page_jump_to_draft', False):
        st.session_state['kp_page_tab'] = "✏️ Текущий черновик"

    # st.radio, не st.tabs — та же причина, что и на странице заказа (см. docstring
    # order_detail_page): st.tabs не сохраняет выбор через st.rerun(), а эта страница
    # только этим и живёт (открыть КП/создать/сохранить черновик/удалить позицию — всё
    # через rerun). С раздельными вкладками открытие КП из «Сохранённые» никогда реально
    # не показывало сам черновик без ручного клика на вторую вкладку — теперь после
    # «📂 Открыть»/«🆕 Новое КП» переключатель сразу показывает черновик.
    kp_page_tab = st.radio("Раздел", ["📂 Сохранённые КП", "✏️ Текущий черновик"],
                            horizontal=True, key="kp_page_tab", label_visibility="collapsed")

    if kp_page_tab == "📂 Сохранённые КП":
        # ========================================================================
        # СПИСОК СОХРАНЁННЫХ КП
        # ========================================================================
        st.subheader("📂 Сохранённые КП")
        kp_list = db.get_kp_list(user_id=None if user['role'] == 'admin' else user['id'], limit=100)

        if kp_list:
            rows = [{
                'ID': k['id'], 'Номер': k['kp_number'], 'Клиент': k['customer_name'],
                'Статус': KP_STATUS_LABELS.get(k['status'], k['status']),
                'Сумма': f"{k['total_amount']:,.0f} ₽".replace(",", " "),
                'Менеджер': k.get('manager_name', ''),
                'Создано': (k['created_at'] or '')[:16],
            } for k in kp_list]
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

            # Открыть можно любое КП, не только черновик — сохранение обновит его
            # содержимое, но не тронет статус (утверждённое останется утверждённым).
            open_options = [(k['id'], f"ID {k['id']} | {k['kp_number']} | {k['customer_name']} | "
                                       f"{KP_STATUS_LABELS.get(k['status'], k['status'])}")
                             for k in kp_list]
            # Тот же класс проблемы, что и с "Данные клиента" (см. _kp_field) — выбор
            # в этом селекте пропадает при любом уходе со страницы КП и возврате
            # (виджет не был отрисован — Streamlit чистит его state), и без явного
            # восстановления он молча откатывается на самый верхний вариант, что и
            # выглядит как "открывается только самое верхнее КП".
            # Также правим статус в самой строке лейбла — если статус поменялся
            # (напр. "Клиент утвердил"), сохранённый в session_state кортеж перестаёт
            # быть равен новому варианту в options и st.selectbox падает; поэтому
            # проверяем не только "ключа нет", но и "текущее значение больше не
            # входит в options", а не только полное отсутствие ключа.
            kp_header = st.session_state.setdefault('kp_header', {})
            if open_options and st.session_state.get('kp_draft_select') not in open_options:
                remembered_id = kp_header.get('kp_draft_select_id')
                st.session_state['kp_draft_select'] = next(
                    (o for o in open_options if o[0] == remembered_id), open_options[0]
                )
            c1, c2, c3 = st.columns([3, 1, 1])
            with c1:
                selected_draft = st.selectbox("Открыть КП для просмотра/редактирования", open_options,
                                              format_func=lambda x: x[1], key="kp_draft_select") if open_options else None
                if selected_draft:
                    kp_header['kp_draft_select_id'] = selected_draft[0]
            with c2:
                if st.button("📂 Открыть", use_container_width=True, disabled=not open_options):
                    header = _load_kp_into_session(selected_draft[0])
                    st.session_state['_kp_page_jump_to_draft'] = True
                    st.success(f"✅ КП «{header['kp_number']}» открыто")
                    st.rerun()
            with c3:
                if st.button("🆕 Новое КП", use_container_width=True):
                    _kp_reset_fields()
                    st.session_state['_kp_page_jump_to_draft'] = True
                    st.rerun()
        else:
            st.info("📭 Сохранённых КП пока нет.")

    else:
        _render_kp_draft_editor()



def _safe_filename_part(text, max_len=80):
    """Убирает символы, недопустимые в именах файлов Windows (\\/:*?"<>|), схлопывает
    пробелы и обрезает до разумной длины. Нужно там, где имя файла строится из
    свободного текста (авто-описание позиции) — напр. describe_item_name() легко
    выдаёт "*" (из "1320*2030") и очень длинные строки, из-за чего wb.save()
    падает с OSError [Errno 22] Invalid argument (реальный сбой пользователя
    2026-08-10, наряд с позицией вида "ДП-2 Ei-60, 1320*2030 по коробке, ...")."""
    cleaned = re.sub(r'[\\/:*?"<>|]', ' ', text)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned[:max_len].rstrip()


# ============================================================================
# НАРЯД-ЗАКАЗ — ПАКЕТНАЯ ГЕНЕРАЦИЯ ПО УТВЕРЖДЁННОМУ КП
# ============================================================================
def _naryad_batch_from_kp():
    user = st.session_state.user
    all_kps = db.get_kp_list(user_id=None if user['role'] == 'admin' else user['id'], limit=100)
    approved = [k for k in all_kps if k['status'] == 'approved']

    if not approved:
        st.warning("⚠️ Нет утверждённых КП. Отметьте КП как утверждённое на странице «Коммерческое предложение».")
        return

    options = [(k['id'], f"ID {k['id']} | {k['kp_number']} | {k['customer_name']}") for k in approved]
    selected = st.selectbox("Утверждённое КП", options, format_func=lambda x: x[1])
    if not selected:
        return

    kp_id = selected[0]
    kp_client_id = db.get_kp(kp_id).get('client_id')
    items_db = db.get_kp_items(kp_id)
    # Наряд-заказ сейчас поддерживает только ПП (свой реальный шаблон/схема раскроя) —
    # входные/межкомнатные позиции (calc_kind) пропускаем, у них наряд-заказа пока нет.
    items = [it for it in (_kp_item_from_db_row(r) for r in items_db)
             if it.get('calc_kind', 'pp') not in NON_PP_CALC_KINDS]

    if not items:
        st.warning("⚠️ В этом КП нет позиций ПП (только входные/межкомнатные — для них "
                   "наряд-заказ пока не поддерживается).")
        return

    st.write(f"**Позиций в КП (только ПП):** {len(items)}")
    rows = [{
        '№': idx + 1, 'Наименование': describe_item_name(it),
        'Размер': f"{it.get('width', 0)}×{it.get('height', 0)}", 'Кол-во': it.get('quantity', 1),
    } for idx, it in enumerate(items)]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("📋 Общие производственные данные (для всех позиций)")
    c1, c2 = st.columns(2)
    with c1:
        ship_date = st.date_input("Дата отгрузки", value=datetime.now(), key="batch_ship_date")
    with c2:
        invoice = st.text_input("№ счёта", value="", key="batch_invoice")
    notes = st.text_area("Примечание", key="batch_notes")

    if st.button("📦 Сформировать наряды на все позиции (ZIP)", type="primary", use_container_width=True):
        try:
            total_doors = sum(max(int(it.get('quantity', 1)), 1) for it in items)
            current_global = 0
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for idx, item in enumerate(items):
                    item_qty = max(int(item.get('quantity', 1)), 1)
                    scheme_image, _ = door_scheme.render_scheme(item)
                    for k in range(1, item_qty + 1):
                        current_global += 1
                        f3_num = f"{current_global}/{total_doors}"
                        h3_num = f"{k}/{item_qty}"
                        naryad_data = {
                            'params': item,
                            'ship_date': ship_date.strftime('%d.%m.%Y'),
                            'invoice': invoice,
                            'f3_door_number': f3_num,
                            'h3_door_number': h3_num,
                            'order_qty': f3_num,
                            'item_qty': h3_num,
                            'shilda_num': '',
                            'notes': notes,
                            'editable': {},
                            'scheme_image': scheme_image,
                        }
                        filename_suffix = f"поз{idx + 1}_дверь{k}" if item_qty > 1 else f"{idx + 1}"
                        output_filename = f"Наряд_{invoice or kp_id}_{filename_suffix}_{_safe_filename_part(describe_item_name(item))}.xlsx"
                        output_path = generate_naryad_excel(
                            _with_naryad_template_overrides(naryad_data),
                            output_filename=output_filename
                        )
                        db.log_document(kp_client_id, kp_id, 'naryad', output_path, user['id'])
                        zf.write(output_path, arcname=os.path.basename(output_path))

            st.success(f"✅ Сформировано нарядов: {current_global} шт. (для {len(items)} позиций)")
            st.download_button(
                "💾 Скачать все наряды (ZIP)",
                data=zip_buffer.getvalue(),
                file_name=f"Наряды_{selected[1].split('|')[1].strip()}.zip",
                mime="application/zip"
            )
        except Exception as e:
            st.error(f"❌ Ошибка: {e}")
            st.exception(e)


def _naryad_batch_from_order():
    """Пакетная генерация нарядов по всем ПП-позициям заказа (может быть несколько
    КП внутри одного заказа) — вход с карточки заказа ("🏭 Перейти к нарядам")."""
    user = st.session_state.user
    all_orders = db.get_orders()

    # Заказ подходит, если хотя бы в одном из его КП есть хотя бы одна позиция ПП.
    eligible = []
    order_pp_pairs = {}
    for o in all_orders:
        pairs = [(it, kp_id) for it, kp_id in _order_all_items(o['id'])
                 if it.get('calc_kind', 'pp') not in NON_PP_CALC_KINDS]
        if pairs:
            eligible.append(o)
            order_pp_pairs[o['id']] = pairs

    if not eligible:
        st.warning("⚠️ Нет заказов с позициями ПП (в привязанных КП).")
        return

    options = [(o['id'], f"ID {o['id']} | {o['title']} | {o.get('client_name') or '—'}") for o in eligible]
    nav_header = st.session_state.setdefault('kp_header', {})
    if 'naryad_order_select' not in st.session_state:
        remembered_id = st.session_state.pop('naryad_active_order', None) or nav_header.get('naryad_order_select_id')
        st.session_state['naryad_order_select'] = next(
            (o for o in options if o[0] == remembered_id), options[0]
        )
    selected_order = st.selectbox("Заказ", options, format_func=lambda x: x[1], key="naryad_order_select")
    if not selected_order:
        return
    nav_header['naryad_order_select_id'] = selected_order[0]

    order_id = selected_order[0]
    order_client_id = db.get_order(order_id).get('client_id')
    item_kp_pairs = order_pp_pairs[order_id]
    items = [p[0] for p in item_kp_pairs]

    st.write(f"**Позиций ПП в заказе:** {len(items)}")
    rows = [{
        '№': idx + 1, 'Наименование': describe_item_name(it),
        'Размер': f"{it.get('width', 0)}×{it.get('height', 0)}", 'Кол-во': it.get('quantity', 1),
    } for idx, it in enumerate(items)]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.divider()
    st.subheader("📋 Общие производственные данные (для всех позиций)")
    c1, c2 = st.columns(2)
    with c1:
        ship_date = st.date_input("Дата отгрузки", value=datetime.now(), key="order_batch_ship_date")
    with c2:
        invoice = st.text_input("№ счёта", value="", key="order_batch_invoice")
    notes = st.text_area("Примечание", key="order_batch_notes")

    if st.button("📦 Сформировать наряды на все позиции заказа (ZIP)", type="primary", use_container_width=True):
        try:
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for idx, (item, src_kp_id) in enumerate(item_kp_pairs):
                    scheme_image, _ = door_scheme.render_scheme(item)
                    naryad_data = {
                        'params': item,
                        'ship_date': ship_date.strftime('%d.%m.%Y'),
                        'invoice': invoice,
                        'order_qty': f"{idx + 1}/{len(items)}",
                        'shilda_num': '',
                        'notes': notes,
                        'editable': {},
                        'scheme_image': scheme_image,
                    }
                    output_path = generate_naryad_excel(
                        _with_naryad_template_overrides(naryad_data),
                        output_filename=f"Наряд_{invoice or order_id}_{idx + 1}_"
                                        f"{_safe_filename_part(describe_item_name(item))}.xlsx"
                    )
                    db.log_document(order_client_id, src_kp_id, 'naryad', output_path, user['id'])
                    zf.write(output_path, arcname=os.path.basename(output_path))

            st.success(f"✅ Сформировано нарядов: {len(items)}")
            st.download_button(
                "💾 Скачать все наряды (ZIP)",
                data=zip_buffer.getvalue(),
                file_name=f"Наряды_заказ_{order_id}.zip",
                mime="application/zip"
            )
        except Exception as e:
            st.error(f"❌ Ошибка: {e}")
            st.exception(e)


# ============================================================================
# НАРЯД-ЗАКАЗ
# ============================================================================
def naryad_page():
    st.title("🏭 Наряд-заказ для производства")
    st.caption("Формирование наряда на основе расчёта из калькулятора")
    
    # Источник данных
    source = None
    if 'naryad_source' in st.session_state and st.session_state.naryad_source:
        source = st.session_state.naryad_source
        st.success(f"✅ Используется расчёт из калькулятора: "
                   f"{source['params'].get('door_type', '').upper()} "
                   f"{source['params'].get('panels', 1)}п. "
                   f"{source['params'].get('width', 0)}×{source['params'].get('height', 0)} мм")
    else:
        st.info("💡 Чтобы создать наряд из расчёта: в калькуляторе нажмите «🏭 Сформировать наряд»")
    
    st.divider()
    
    # Выбор источника: из калькулятора, из истории, одна позиция из утверждённого
    # КП (со схемой и ручной коррекцией) или пакетно из утверждённого КП (только
    # авто-раскладка — там нет отдельного экрана на позицию, чтобы её править)
    naryad_source_options = ["📊 Из текущего расчёта (если есть)", "📋 Из истории расчётов",
                             "🧾 Одна позиция из утверждённого КП", "✅ Из утверждённого КП (пакетно)",
                             "🗂 Из заказа (пакетно)"]
    # Редирект с карточки заказа ("🏭 Перейти к нарядам") — сразу открываем нужный
    # источник, не заставляя выбирать его руками. Через key=, а не index= — иначе
    # после того, как naryad_active_order потребляется (см. _naryad_batch_from_order),
    # index на следующий же рендер вернулся бы к 0 и сбрасывал бы выбор пользователя
    # посреди работы с этим источником.
    if 'naryad_source_type' not in st.session_state:
        st.session_state['naryad_source_type'] = (
            naryad_source_options[4] if st.session_state.get('naryad_active_order') else naryad_source_options[0]
        )
    source_type = st.radio("Источник данных", naryad_source_options, horizontal=True, key='naryad_source_type')

    if source_type == "✅ Из утверждённого КП (пакетно)":
        _naryad_batch_from_kp()
        return
    if source_type == "🗂 Из заказа (пакетно)":
        _naryad_batch_from_order()
        return

    params = None
    source_kp_id = None
    source_item_idx = None
    source_calc_id = None

    if source_type == "📊 Из текущего расчёта (если есть)" and source:
        params = source['params'].copy()
    elif source_type == "🧾 Одна позиция из утверждённого КП":
        user = st.session_state.user
        all_kps = db.get_kp_list(user_id=None if user['role'] == 'admin' else user['id'], limit=100)
        approved = [k for k in all_kps if k['status'] == 'approved']
        if not approved:
            st.warning("⚠️ Нет утверждённых КП. Отметьте КП как утверждённое на странице «Коммерческое предложение».")
            return
        kp_options = [(k['id'], f"ID {k['id']} | {k['kp_number']} | {k['customer_name']}") for k in approved]
        # тот же приём, что и для "Открыть КП" на странице КП (см. _kp_field) —
        # без него выбор сбрасывается на первый вариант при уходе со страницы наряда
        nav_header = st.session_state.setdefault('kp_header', {})
        if 'naryad_single_kp_select' not in st.session_state:
            remembered_kp_id = nav_header.get('naryad_single_kp_select_id')
            st.session_state['naryad_single_kp_select'] = next(
                (o for o in kp_options if o[0] == remembered_kp_id), kp_options[0]
            )
        selected_kp = st.selectbox("Утверждённое КП", kp_options, format_func=lambda x: x[1],
                                    key="naryad_single_kp_select")
        if selected_kp:
            if nav_header.get('naryad_single_kp_select_id') != selected_kp[0]:
                # сменили КП — старый выбор позиции невалиден для нового списка
                # позиций (у st.selectbox упадёт, если state не входит в options)
                st.session_state.pop('naryad_single_kp_item', None)
            nav_header['naryad_single_kp_select_id'] = selected_kp[0]
            items_db = db.get_kp_items(selected_kp[0])
            # Наряд-заказ сейчас поддерживает только ПП — входные/межкомнатные позиции
            # (calc_kind) отфильтровываются, у них своего наряда пока нет.
            kp_items_list = [it for it in (_kp_item_from_db_row(r) for r in items_db)
                              if it.get('calc_kind', 'pp') not in NON_PP_CALC_KINDS]
            if not kp_items_list:
                st.warning("⚠️ В этом КП нет позиций ПП (только входные/межкомнатные).")
                return
            item_options = [(idx, f"{idx + 1}. {describe_item_name(it)} — "
                                   f"{it.get('width', 0)}×{it.get('height', 0)} мм")
                             for idx, it in enumerate(kp_items_list)]
            if 'naryad_single_kp_item' not in st.session_state:
                remembered_idx = nav_header.get('naryad_single_kp_item_idx')
                st.session_state['naryad_single_kp_item'] = next(
                    (o for o in item_options if o[0] == remembered_idx), item_options[0]
                )
            selected_item = st.selectbox("Позиция", item_options, format_func=lambda x: x[1],
                                          key="naryad_single_kp_item")
            if selected_item:
                nav_header['naryad_single_kp_item_idx'] = selected_item[0]
                params = kp_items_list[selected_item[0]].copy()
                source_kp_id = selected_kp[0]
                source_item_idx = selected_item[0]
    elif source_type == "📋 Из истории расчётов":
        user = st.session_state.user
        if user['role'] == 'admin':
            calcs = db.get_all_calculations(limit=50)
        else:
            calcs = db.get_user_calculations(user['id'], limit=50)
        # Наряд-заказ поддерживает только ПП (см. фильтр выше по "Одна позиция из
        # КП"/пакетным источникам) — история расчётов раньше не фильтровалась и
        # позволяла выбрать входной/межкомнатный расчёт, для которого наряд
        # формировался бы с неверными данными (шаблон/поля рассчитаны только на ПП).
        calcs = [c for c in calcs
                 if _calc_item_from_db_row(c).get('calc_kind', 'pp') not in NON_PP_CALC_KINDS]

        if not calcs:
            st.warning("⚠️ В истории нет расчётов ПП. Сначала сделайте расчёт в калькуляторе "
                       "(«Противопожарная»).")
            return

        options = []
        for c in calcs:
            options.append((c['id'], f"ID {c['id']} | {c['door_type'].upper()} {c['panels']}п. "
                                     f"{c['width']}×{c['height']} | {c['calculation_date'][:16]}"))

        selected = st.selectbox(
            "Выберите расчёт из истории",
            options=options,
            format_func=lambda x: x[1]
        )

        if selected:
            calc_id = selected[0]
            # Получаем полный расчёт из БД
            for c in calcs:
                if c['id'] == calc_id:
                    params = _calc_item_from_db_row(c)
                    source_calc_id = calc_id
                    break
    
    if not params:
        st.warning("⚠️ Выберите расчёт")
        return
    
    st.divider()
    
    # Производственные данные
    st.subheader("📋 Производственные данные")
    
    c1, c2, c3 = st.columns(3)
    with c1:
        ship_date = st.date_input("Дата отгрузки", value=datetime.now())
    with c2:
        invoice = st.text_input("№ счёта", value="")
    with c3:
        order_qty = st.text_input("№/об. кол-во", value="")
    
    _naryad_shield_cert_type = _shield_cert_type(params.get('door_type'))
    if _naryad_shield_cert_type is None:
        shilda_help = "У технических дверей нумерация шильд не ведётся."
    else:
        shilda_help = (f"Реестр номеров ведётся на странице паспорта — там же выдаётся и "
                        f"сохраняется официально. Следующий свободный номер типа "
                        f"{_naryad_shield_cert_type} по реестру сейчас: "
                        f"{db.get_next_shield_number(_naryad_shield_cert_type)}.")
    shilda_num = st.text_input("Шильда №", value="", help=shilda_help)
    notes = st.text_area("Примечание", placeholder="Срочный заказ, особые условия и т.д.")
    
    st.divider()
    
    # Автозаполненные параметры наряда
    st.subheader("⚙️ Автозаполненные параметры")

    auto = get_auto_params(params)

    editable = {}

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Основные**")
        st.caption("Зафиксировано просчётом — поменять можно только в КП/калькуляторе")
        st.write(f"Тип открывания: **{auto.get('side', '')}**")
        st.write(f"Позиционирование: **{auto.get('positioning', '')}**")
        st.write(f"Противосъёмы: **{auto.get('antisjem', '')}**")

    with c2:
        st.markdown("**Коробка**")
        st.caption("Зафиксировано просчётом — поменять можно только в КП/калькуляторе")
        st.write(f"Подготовка под доводчик (в коробе): **{auto.get('prep_closer_box', '')}**")
        st.write(f"Подготовка под доводчик (сварка): **{auto.get('prep_closer_weld', '')}**")
        _box_insulated = 'ДА' if auto.get('minplita_density', 0) > 0 else 'НЕТ (однолистовая — утеплителя нет)'
        st.write(f"Утепление коробки: **{_box_insulated}**")

    with c3:
        st.markdown("**Покраска**")
        editable['ral'] = st.text_input("RAL", value=auto.get('ral', '7035'))
        editable['paint_type'] = st.selectbox("Тип покрытия",
                                              ['шагрень', 'муар', 'матовый', 'RAL'],
                                              index=_idx(['шагрень', 'муар', 'матовый', 'RAL'],
                                                         auto.get('paint_type', 'шагрень')))
    
    # Остекление
    if auto.get('has_glazing'):
        st.divider()
        st.subheader("🪟 Остекление")
        # Тип остекления зафиксирован просчётом (КП) и здесь не меняется — схема
        # лишь визуализирует уже посчитанную дверь. Для типов с ценой "за шт"
        # (размер зашит в название и не влиял на цену) высота/ширина не были
        # запрошены в калькуляторе — здесь тот единственный ввод, который питает
        # и текст наряда, и картинку схемы, с потолком по типоразмеру позиции.
        glazing_fixed_size = calc.GLAZING_FIXED_SIZE.get(params.get('glazing_type'))
        is_round = params.get('glazing_type') == 'pp_round_d400'
        _is_per_unit = params.get('glazing_type') in _PP_GLAZING_PER_UNIT
        _visible_w_default = params.get('glass_width') or (
            max(int(auto.get('glass_w', 0) or 0) - (0 if _is_per_unit else calc.GLASS_TECH_GAP), 0))
        _visible_h_default = params.get('glass_height') or (
            max(int(auto.get('glass_h', 0) or 0) - (0 if _is_per_unit else calc.GLASS_TECH_GAP), 0))
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            editable['glass_formula'] = st.text_input("Формула стекла", value=auto.get('glass_formula', ''))
        with c2:
            max_h = glazing_fixed_size[1] if glazing_fixed_size else 3000
            editable['glass_h'] = _capped_num_input(
                "Диаметр / видимая высота, мм" if is_round else "Видимая высота, мм",
                "naryad_editable_glass_h", max_h, _visible_h_default,
                help=f"не более {max_h} мм — зашито в типе позиции" if glazing_fixed_size else None)
        with c3:
            if is_round:
                editable['glass_w'] = editable['glass_h']
                st.caption(f"Ширина = диаметр ({editable['glass_w']} мм)")
            else:
                max_w = glazing_fixed_size[0] if glazing_fixed_size else 2000
                editable['glass_w'] = _capped_num_input(
                    "Видимая ширина, мм", "naryad_editable_glass_w", max_w, _visible_w_default,
                    help=f"не более {max_w} мм — зашито в типе позиции" if glazing_fixed_size else None)
        with c4:
            editable['frame_type'] = st.selectbox("Тип рамки", ['плоская', 'объемная'],
                                                  index=0 if auto.get('frame_type', 'плоская') == 'плоская' else 1)

        # синхронизируем с params, чтобы схема рисовала ровно то же стекло, что уходит в текст наряда
        params['glass_width'] = editable['glass_w']
        params['glass_height'] = editable['glass_h']
        if not _is_per_unit and editable['glass_w'] and editable['glass_h']:
            _actual_glass = calc.calculate_glass_order_size(editable['glass_w'], editable['glass_h'])
            # В Excel пойдут фактические габариты заказа; схема выше строится
            # по исходным видимым размерам из params.
            editable['glass_w'] = _actual_glass['order_w']
            editable['glass_h'] = _actual_glass['order_h']
            st.caption(f"В наряд уйдёт фактический размер: **{_actual_glass['order_w']}×"
                       f"{_actual_glass['order_h']} мм** (+{calc.GLASS_TECH_GAP} мм по ширине и высоте)")

    # --- Схема полотна: авто-раскладка + ручная коррекция ---
    st.divider()
    st.subheader("✏️ Схема полотна")

    # Размеры доп. позиций, у которых цена фиксированная "за шт" и поэтому в
    # калькуляторе для них размеры не запрашивались (на цену не влияют) — но
    # для схемы полотна реальный габарит всё же нужен, чтобы отрисовать верно.
    # Тип позиции (фрамуга/решётка/лючок) зафиксирован просчётом и здесь не
    # меняется — правим только габарит, которого просчёт не касался.
    # (Остекление сведено в один ввод в разделе "🪟 Остекление" выше — тот же
    # источник питает и текст наряда, и схему, без риска разъехаться.)
    needs_dims = (params.get('framuga_type') == 'deaf_up_to_06'
                  or params.get('vent_grilles', 0) > 0 or params.get('leaf_lukes', 0) > 0)
    if needs_dims:
        st.caption("📏 Размеры для схемы (на стоимость не влияют — там цена за шт)")
        dim_cols = st.columns(4)
        col_i = 0
        if params.get('framuga_type') == 'deaf_up_to_06':
            door_width_mm = max(params.get('width', 900), 1)
            max_framuga_h = max(50, min(1500, int(600000 / door_width_mm)))
            with dim_cols[col_i % 4]:
                params['framuga_height_mm'] = _capped_num_input(
                    "Высота фрамуги, мм", "naryad_dim_framuga_h", max_framuga_h,
                    params.get('framuga_height_mm', 0),
                    help=f"не более {max_framuga_h} мм при площади ≤0.6 м² (ширина двери {door_width_mm} мм)")
            col_i += 1
        if params.get('vent_grilles', 0) > 0:
            with dim_cols[col_i % 4]:
                params['vent_width_mm'] = _capped_num_input(
                    "Ширина вент. решётки, мм", "naryad_dim_vent_w", 2000, params.get('vent_width_mm', 0))
            col_i += 1
            with dim_cols[col_i % 4]:
                params['vent_height_mm'] = _capped_num_input(
                    "Высота вент. решётки, мм", "naryad_dim_vent_h", 1000, params.get('vent_height_mm', 0))
            col_i += 1
        if params.get('leaf_lukes', 0) > 0:
            with dim_cols[col_i % 4]:
                params['luke_width_mm'] = _capped_num_input(
                    "Ширина лючка, мм", "naryad_dim_luke_w", 1000, params.get('luke_width_mm', 0))
            col_i += 1
            with dim_cols[col_i % 4]:
                params['luke_height_mm'] = _capped_num_input(
                    "Высота лючка, мм", "naryad_dim_luke_h", 1000, params.get('luke_height_mm', 0))
            col_i += 1

    # 2026-10-29 — context для интерактивного редактора схемы полотна (Фаза
    # 0.5, react-konva, frontend/src/pages/DoorSchemeEditorPage.tsx) и для
    # БД-хранилища коррекций (database.door_scheme_offsets) — ключ строим из
    # того, что реально доступно для этого источника данных (стабильного ID
    # нет только у "текущего расчёта из калькулятора", он ещё нигде не
    # сохранён — для него ссылка не показывается).
    if source_kp_id is not None and source_item_idx is not None:
        door_scheme_context = f"kp_item:{source_kp_id}:{source_item_idx}"
    elif source_calc_id is not None:
        door_scheme_context = f"calc:{source_calc_id}"
    else:
        door_scheme_context = None

    # Сиды из БД-хранилища — тот же механизм, что уже читает/пишет новый
    # React-редактор (strangler fig, общая БД), чтобы коррекция, сделанная
    # ТАМ, была видна и здесь. Только на чтение — слайдеры ниже по-прежнему
    # сохраняют только в session_state (как и раньше), запись в БД делает
    # новый редактор.
    if door_scheme_context and 'naryad_scheme_offsets' not in st.session_state:
        st.session_state['naryad_scheme_offsets'] = db.get_door_scheme_offsets(door_scheme_context)
    scheme_offsets = st.session_state.setdefault('naryad_scheme_offsets', {})
    scheme_params_dict = door_scheme.extract_scheme_params(params)
    active_blocks = door_scheme.get_active_blocks(scheme_params_dict)

    col_img, col_corr = st.columns([2, 1])
    with col_corr:
        if door_scheme_context and active_blocks:
            editor_url = (f"{FRONTEND_BASE_URL}/door-scheme?context={quote(door_scheme_context)}"
                          f"&params={quote(json.dumps(params, ensure_ascii=False))}")
            st.link_button("✏️ Открыть интерактивный редактор схемы", editor_url,
                           help="Перетаскивание блоков мышкой вместо слайдеров ниже — "
                                "коррекция сохраняется за этой конкретной дверью.")
        if not active_blocks:
            st.caption("Нет блоков для коррекции (нет остекления/решётки/лючков/стекла фрамуги).")
        else:
            st.caption("Правит любой пользователь — если авто-раскладка легла не так")
            # первый проход — только чтобы получить актуальные диапазоны (min/max) под текущие параметры
            _, ranges = door_scheme.render_scheme(params, offsets=scheme_offsets)
            for key, label in active_blocks:
                r = ranges.get(key, (-100, 100, -100, 100))
                dx_min, dx_max, dy_min, dy_max = r
                cur = scheme_offsets.get(key, {'dx': 0, 'dy': 0})
                st.markdown(f"**{label}**")
                cdx, cdy = st.columns(2)
                with cdx:
                    if dx_min < dx_max:
                        new_dx = st.slider(f"X ({dx_min}…{dx_max}мм)", dx_min, dx_max,
                                           max(dx_min, min(dx_max, int(cur['dx']))),
                                           key=f"scheme_{key}_dx")
                    else:
                        st.caption("X: сдвигать некуда")
                        new_dx = 0
                with cdy:
                    if dy_min < dy_max:
                        new_dy = st.slider(f"Y ({dy_min}…{dy_max}мм)", dy_min, dy_max,
                                           max(dy_min, min(dy_max, int(cur['dy']))),
                                           key=f"scheme_{key}_dy")
                    else:
                        st.caption("Y: сдвигать некуда")
                        new_dy = 0
                scheme_offsets[key] = {'dx': new_dx, 'dy': new_dy}
            if st.button("↺ Сбросить сдвиги схемы"):
                st.session_state.naryad_scheme_offsets = {}
                # виджеты с key= хранят своё значение отдельно от offsets и игнорируют
                # программные изменения — нужно стереть и их состояние тоже
                for k in list(st.session_state.keys()):
                    if k.startswith("scheme_") and (k.endswith("_dx") or k.endswith("_dy")):
                        del st.session_state[k]
                st.rerun()

    with col_img:
        scheme_img, _ = door_scheme.render_scheme(params, offsets=scheme_offsets)
        st.image(scheme_img, caption="Схема полотна — попадёт в наряд как есть", use_container_width=False)

    st.divider()

    # Генерация
    if st.button("📥 Сформировать наряд-заказ (Excel)", type="primary", use_container_width=True):
        naryad_data = {
            'params': params,
            'ship_date': ship_date.strftime('%d.%m.%Y'),
            'invoice': invoice,
            'order_qty': order_qty,
            'shilda_num': shilda_num,
            'notes': notes,
            'editable': editable,
            'scheme_image': scheme_img,
        }

        try:
            output_path = generate_naryad_excel(_with_naryad_template_overrides(naryad_data))
            source_client_id = db.get_kp(source_kp_id).get('client_id') if source_kp_id else None
            db.log_document(source_client_id, source_kp_id, 'naryad', output_path, st.session_state.user['id'])
            st.success(f"✅ Наряд-заказ сформирован!")
            st.code(f"📁 Файл: {output_path}")

            with open(output_path, "rb") as f:
                st.download_button(
                    "💾 Скачать наряд",
                    data=f.read(),
                    file_name=output_path.split("/")[-1],
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
        except Exception as e:
            st.error(f"❌ Ошибка: {e}")
            st.exception(e)


def _materials_report_from_order(order_id):
    """Сводный расход материалов (металл/минплита/краска) по всем ПП-позициям заказа
    (может быть несколько КП внутри одного заказа) — для снабжения. Решение
    пользователя 2026-08-05: только ПП (у входных/межкомнатных пока нет
    структурированного расхода), только итоговые суммы (без разбивки по позициям)."""
    pp_items = [it for it, _kp_id in _order_all_items(order_id)
                if it.get('calc_kind', 'pp') not in NON_PP_CALC_KINDS]
    if not pp_items:
        st.caption("Нет позиций ПП в этом заказе — расход материалов посчитать не из чего.")
        return

    st.write(f"**Позиций ПП в заказе:** {len(pp_items)}")
    totals = compute_materials_totals(pp_items)
    rows = [{'Материал': t['material'], 'Кол-во': round(t['qty'], 2), 'Ед.': t['unit'],
             'Сумма, ₽': round(t['cost'])} for t in totals]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    st.caption(f"Итого: {round(sum(t['cost'] for t in totals)):,} ₽".replace(",", " "))

    if st.button("📥 Сформировать отчёт по расходу материалов (Excel)", type="primary",
                 use_container_width=True, key="materials_report_generate"):
        order = db.get_order(order_id)
        order_label = f"ID {order_id} | {order.get('title', '')} | {order.get('client_name') or '—'}"
        try:
            output_path = generate_materials_report_excel(pp_items, order_label)
            with open(output_path, 'rb') as f:
                st.download_button(
                    "💾 Скачать отчёт", data=f.read(),
                    file_name=os.path.basename(output_path),
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="materials_report_download")
        except Exception as e:
            st.error(f"❌ Ошибка: {e}")


def _pasport_from_order():
    """Выбор позиции «из заказа» для паспорта — возвращает (params, source_kp_id) или
    (None, None), если выбирать не из чего/ничего ещё не выбрано. Тот же приём «остаточной
    памяти выбора» (kp_header/nav_header), что и в _naryad_batch_from_order()."""
    all_orders = db.get_orders()
    order_pp_pairs = {}
    for o in all_orders:
        pairs = [(it, kp_id) for it, kp_id in _order_all_items(o['id'])
                 if it.get('calc_kind', 'pp') not in NON_PP_CALC_KINDS]
        if pairs:
            order_pp_pairs[o['id']] = pairs
    if not order_pp_pairs:
        st.warning("⚠️ Нет заказов с позициями ПП (в привязанных КП).")
        return None, None
    order_options = [(oid, f"ID {oid} | {next(o['title'] for o in all_orders if o['id'] == oid)}")
                      for oid in order_pp_pairs]
    nav_header = st.session_state.setdefault('kp_header', {})
    if 'pasport_order_select' not in st.session_state:
        remembered_id = (st.session_state.pop('pasport_active_order', None)
                          or nav_header.get('pasport_order_select_id'))
        st.session_state['pasport_order_select'] = next(
            (o for o in order_options if o[0] == remembered_id), order_options[0]
        )
    selected_order = st.selectbox("Заказ", order_options, format_func=lambda x: x[1],
                                   key="pasport_order_select")
    if not selected_order:
        return None, None
    if nav_header.get('pasport_order_select_id') != selected_order[0]:
        st.session_state.pop('pasport_order_item', None)
    nav_header['pasport_order_select_id'] = selected_order[0]
    pairs = order_pp_pairs[selected_order[0]]
    item_options = [(idx, f"{idx + 1}. {describe_item_name(it)} — "
                           f"{it.get('width', 0)}×{it.get('height', 0)} мм")
                     for idx, (it, _kp_id) in enumerate(pairs)]
    if 'pasport_order_item' not in st.session_state:
        remembered_idx = nav_header.get('pasport_order_item_idx')
        st.session_state['pasport_order_item'] = next(
            (o for o in item_options if o[0] == remembered_idx), item_options[0]
        )
    selected_item = st.selectbox("Позиция", item_options, format_func=lambda x: x[1],
                                  key="pasport_order_item")
    if not selected_item:
        return None, None
    nav_header['pasport_order_item_idx'] = selected_item[0]
    return pairs[selected_item[0]][0].copy(), pairs[selected_item[0]][1]


# ============================================================================
# Тип сертификата для реестра шильд — своя независимая последовательность номеров
# на каждый тип (см. shield_numbers в database.py: разбор реального файла
# «Шильды.xlsx» 2026-08-10 показал, что «дубли» номеров между счетами на самом
# деле были номерами разных типов — El (EI60) шли 1..388, ElS (EIS60) отдельно
# 1..89, что совпадает с сеткой на РЕАЛЬНЫХ шильдах). Решение пользователя
# 2026-08-10 (доработка): у технических дверей нумерации шильд НЕТ вообще (не
# "свой бакет", а полное отсутствие) — возвращаем None, и вызывающий код обязан
# это проверять. EIWS и Люк — тоже отдельные типы со своими шильдами, но пока
# не выбираются автоматически по door_type калькулятора (у люков вообще нет
# калькулятора, EIWS не заведён как отдельный door_type) — доступны только
# через ручную выдачу на странице реестра, см. SHIELD_CERT_TYPES.
def _shield_cert_type(door_type):
    return {'ei60': 'El', 'eis60': 'ElS'}.get(door_type)


# ============================================================================
# ПАСПОРТ ИЗДЕЛИЯ
# ============================================================================
def _render_pasport_form(params, source_kp_id):
    """Общая форма паспорта (заводской №, даты, ТУ, предпросмотр, генерация) — одна и
    та же независимо от источника позиции (текущий расчёт / история / заказ). Вынесена
    из pasport_page(), чтобы страница заказа могла звать её напрямую."""
    designation = get_door_designation(params)
    st.success(f"🏷 **Условное обозначение:** `{designation}`")

    st.divider()

    st.subheader("📋 Данные паспорта")

    shield_cert_type = _shield_cert_type(params.get('door_type'))

    c1, c2, c3 = st.columns(3)
    with c1:
        if shield_cert_type is None:
            # У технических дверей (tech_single/tech_insulated/tech_double)
            # нумерации шильд нет вообще — решение пользователя 2026-08-10.
            # Поле остаётся, но чисто свободный ввод, без реестра.
            factory_number = st.text_input(
                "Заводской №", value="",
                help="У технических дверей нумерация шильд не ведётся — поле "
                     "свободное, в реестр не сохраняется.")
        else:
            # Подставляем следующий свободный номер из реестра шильд, В ПРЕДЕЛАХ
            # типа сертификата этой двери (El/ElS — у каждого своя независимая
            # последовательность, см. _shield_cert_type) — но поле остаётся
            # редактируемым: реестр не должен мешать вписать другой номер, если этот
            # конкретный уже занят чем-то ещё. Без key= — значение честно
            # пересчитывается на каждый прогон (иначе виджет "залип" бы на первом
            # увиденном номере и не видел бы, что кто-то другой выдал номера, пока
            # эта форма была открыта).
            _next_shield = db.get_next_shield_number(shield_cert_type)
            factory_number = st.text_input(
                f"Заводской № (шильда, тип {shield_cert_type})", value=str(_next_shield),
                help="Подставлен следующий свободный номер из реестра шильд — при "
                     "необходимости впишите свой.")
            _fn_stripped = factory_number.strip()
            if _fn_stripped.isdigit():
                _existing_shield = db.get_shield_number_by_value(int(_fn_stripped), shield_cert_type)
                if _existing_shield:
                    _who = _existing_shield.get('assigned_by_name') or '—'
                    _for = (f", заказ «{_existing_shield['order_title']}»" if _existing_shield.get('order_title')
                            else f", {_existing_shield['notes']}" if _existing_shield.get('notes') else '')
                    st.caption(f"ℹ️ Номер {_fn_stripped} ({shield_cert_type}) уже в реестре — выдал {_who}"
                               f"{_for}. Формирование не создаст повторную запись, просто "
                               f"перевыпустит документ.")
    with c2:
        manufacture_date = st.date_input("Дата изготовления", value=datetime.now())
    with c3:
        packaging_date = st.date_input("Дата упаковки", value=datetime.now())

    tu_number = st.text_input(
        "Номер ТУ",
        value=f"25.12.10-002-89261609-{datetime.now().year}",
        help="Номер технических условий на изделие — свой для каждой партии/типа дверей"
    )

    st.divider()

    st.subheader("👁 Предпросмотр содержания")
    st.markdown(f"""
    **Тип двери:** {get_door_designation(params, include_dims=False)}
    **Габариты:** {params.get('height')}×{params.get('width')} мм
    **Толщина полотна:** 63 мм
    **Открывание:** {'внутреннее' if params.get('opening') == 'inner' else 'наружное'}
    **Порог:** {'автовыпадающий' if 'auto' in params.get('threshold', '') else 'стандартный'}
    **Предел огнестойкости:** {'EI60' if params.get('door_type') == 'ei60' else 'EIS60' if params.get('door_type') == 'eis60' else '—'}
    **Заводской №:** {factory_number or '___'}
    **Дата изготовления:** {manufacture_date.strftime('%d.%m.%Y')}
    """)

    st.divider()

    if st.button("📥 Сформировать паспорт (Word)", type="primary", use_container_width=True):
        if not factory_number:
            st.error("❌ Укажите заводской номер!")
        else:
            pasport_data = {
                'params': params,
                'factory_number': factory_number,
                'manufacture_date': manufacture_date,
                'packaging_date': packaging_date,
                'tu_number': tu_number,
            }

            try:
                output_path = generate_pasport_word(pasport_data)
                pasport_client_id = db.get_kp(source_kp_id).get('client_id') if source_kp_id else None
                db.log_document(pasport_client_id, source_kp_id, 'pasport', output_path, st.session_state.user['id'])

                # Регистрация в реестре шильд — только если этого номера там ЕЩЁ нет
                # (перевыпуск того же паспорта не должен ни плодить повторную запись,
                # ни падать на проверке уникальности). Свежая проверка прямо тут, а не
                # переиспользование значения, посчитанного при отрисовке формы выше —
                # номер мог быть занят кем-то другим за время между рендером и кликом.
                # У технических дверей (shield_cert_type is None) реестр не трогаем
                # вообще — номер только в самом документе, как решил пользователь.
                if shield_cert_type is None:
                    pass
                else:
                    fn_stripped = factory_number.strip()
                    if fn_stripped.isdigit():
                        fn_int = int(fn_stripped)
                        if not db.get_shield_number_by_value(fn_int, shield_cert_type):
                            try:
                                db.issue_shield_number(
                                    fn_int, shield_cert_type, st.session_state.user['id'],
                                    order_id=st.session_state.get('pasport_active_order'),
                                    item_description=describe_item_name(params), source='pasport')
                            except ValueError as e:
                                st.warning(f"⚠️ {e} — паспорт сформирован, но номер не сохранён в реестре шильд.")
                    else:
                        st.warning("⚠️ Заводской номер не похож на число — не сохранён в реестре шильд "
                                   "(только в самом документе паспорта).")

                st.success(f"✅ Паспорт сформирован!")
                st.code(f"📁 Файл: {output_path}")

                with open(output_path, "rb") as f:
                    st.download_button(
                        "💾 Скачать паспорт",
                        data=f.read(),
                        file_name=output_path.split("/")[-1],
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    )
            except Exception as e:
                st.error(f"❌ Ошибка: {e}")
                st.exception(e)


def pasport_page():
    st.title("📘 Паспорт изделия")
    st.caption("Формирование паспорта на основе расчёта из калькулятора")
    
    # Источник данных
    source = None
    if 'naryad_source' in st.session_state and st.session_state.naryad_source:
        source = st.session_state.naryad_source
    
    st.divider()

    # Выбор источника — редирект с карточки заказа ("📘 Перейти к паспортам") сразу
    # открывает нужный источник, не заставляя выбирать его руками.
    pasport_source_options = ["📊 Из текущего расчёта (если есть)", "📋 Из истории расчётов",
                              "🧾 Одна позиция из заказа"]
    # key=, не index= — та же причина, что и в naryad_page() (см. комментарий там):
    # index, пересчитываемый из одноразового флага, сбрасывал бы выбор после его
    # потребления в середине работы с этим источником.
    if 'pasport_source_type' not in st.session_state:
        st.session_state['pasport_source_type'] = (
            pasport_source_options[2] if st.session_state.get('pasport_active_order') else pasport_source_options[0]
        )
    source_type = st.radio("Источник данных", pasport_source_options, horizontal=True, key='pasport_source_type')

    params = None
    source_kp_id = None

    if source_type == "📊 Из текущего расчёта (если есть)" and source:
        params = source['params'].copy()
    elif source_type == "🧾 Одна позиция из заказа":
        params, source_kp_id = _pasport_from_order()
        if params is None:
            return
    else:
        user = st.session_state.user
        if user['role'] == 'admin':
            calcs = db.get_all_calculations(limit=50)
        else:
            calcs = db.get_user_calculations(user['id'], limit=50)
        # Паспорт поддерживает только ПП (см. фильтр в _pasport_from_order()) —
        # история расчётов раньше не фильтровалась и позволяла выбрать входной/
        # межкомнатный расчёт, для которого get_door_designation() молча подставил
        # бы неверное обозначение ("ДПМ" по умолчанию для нераспознанного door_type).
        calcs = [c for c in calcs
                 if _calc_item_from_db_row(c).get('calc_kind', 'pp') not in NON_PP_CALC_KINDS]

        if not calcs:
            st.warning("⚠️ В истории нет расчётов ПП. Сначала сделайте расчёт в калькуляторе "
                       "(«Противопожарная»).")
            return

        options = []
        for c in calcs:
            options.append((c['id'], f"ID {c['id']} | {c['door_type'].upper()} {c['panels']}п. "
                                     f"{c['width']}×{c['height']} | {c['calculation_date'][:16]}"))

        selected = st.selectbox("Выберите расчёт из истории", options=options, format_func=lambda x: x[1])

        if selected:
            calc_id = selected[0]
            for c in calcs:
                if c['id'] == calc_id:
                    params = _calc_item_from_db_row(c)
                    break

    if not params:
        st.warning("⚠️ Выберите расчёт")
        return

    _render_pasport_form(params, source_kp_id)


# ============================================================================
# РЕЕСТР ШИЛЬД — единая сквозная нумерация ПП-дверей (решение пользователя
# 2026-08-10). Номера, выданные из формы паспорта, попадают сюда автоматически
# (см. _render_pasport_form); здесь — ручная выдача для дверей «мимо
# калькулятора» (не заведены в приложении как заказ) и полный список на сверку.
# ============================================================================
# 'Тех' сюда сознательно НЕ входит — у технических дверей нумерации шильд нет
# вообще (см. _shield_cert_type, возвращает None). EIWS и «Люк» — реальные типы
# со своими шильдами (решение пользователя 2026-08-10), но пока без
# автоматической привязки к door_type калькулятора (EIWS не заведён как
# отдельный door_type, у люков ещё нет калькулятора вообще) — доступны только
# через ручную выдачу здесь, на странице реестра.
SHIELD_CERT_TYPES = ['El', 'ElS', 'EIWS', 'Люк']


def shield_registry_page():
    st.title("🏷 Реестр шильд")
    _render_order_flash()
    st.caption("Нумерация шильд — своя независимая последовательность на каждый тип "
               "сертификата (El/ElS/EIWS/Люк), по порядку заключения договоров внутри типа. У "
               "технических дверей нумерации шильд нет вообще. Номер из формы паспорта попадает "
               "сюда сам (для El/ElS); ниже — выдача для дверей/люков, которые считались не через "
               "это приложение.")

    m_cols = st.columns(len(SHIELD_CERT_TYPES))
    for col, ct in zip(m_cols, SHIELD_CERT_TYPES):
        col.metric(f"Следующий свободный ({ct})", db.get_next_shield_number(ct))

    with st.expander("➕ Выдать номер вручную (дверь мимо калькулятора)", expanded=False):
        manual_cert_type = st.radio("Тип сертификата", SHIELD_CERT_TYPES, horizontal=True,
                                     key="shield_manual_cert_type")
        manual_comment = st.text_input(
            "Комментарий", placeholder="Например: ООО «Ромашка», договор №12 от 05.08.2026",
            help="Заказа/КП в приложении нет — впишите, для кого/чего этот номер, "
                 "чтобы потом можно было найти.")
        if st.button("🏷 Выдать номер", type="primary"):
            if not manual_comment.strip():
                st.error("❌ Впишите комментарий — иначе через полгода никто не вспомнит, чей это номер.")
            else:
                try:
                    issued = db.get_next_shield_number(manual_cert_type)
                    db.issue_shield_number(
                        issued, manual_cert_type, st.session_state.user['id'], order_id=None,
                        item_description='', source='manual', notes=manual_comment.strip())
                    st.success(f"✅ Выдан номер {issued} ({manual_cert_type})")
                    st.rerun()
                except ValueError as e:
                    st.error(f"❌ {e}")

    st.divider()
    st.subheader("📋 Полный реестр")
    search = st.text_input("🔍 Поиск (по номеру, комментарию, контрагенту, названию двери, заказу)", value="")
    rows = db.get_shield_numbers()
    if search.strip():
        s = search.strip().lower()
        rows = [r for r in rows if s in str(r['number']) or s in (r.get('notes') or '').lower()
                or s in (r.get('item_description') or '').lower() or s in (r.get('order_title') or '').lower()
                or s in (r.get('client_name') or '').lower() or s in (r.get('invoice_number') or '').lower()]
    if not rows:
        st.info("Реестр пуст." if not search.strip() else "Ничего не найдено.")
    else:
        table = [{
            'Тип': r['cert_type'],
            'Номер': r['number'],
            'Дата': (r['assigned_at'] or '')[:16],
            'Кто выдал': r.get('assigned_by_name') or '—',
            'Источник': {'pasport': '📘 Паспорт', 'manual': '✍️ Вручную',
                         'import': '📥 Импорт'}.get(r['source'], r['source']),
            'Счёт': r.get('invoice_number') or '—',
            'Контрагент': r.get('client_name') or '—',
            'Заказ': r.get('order_title') or '—',
            'Дверь / комментарий': r.get('item_description') or r.get('notes') or '—',
        } for r in rows]
        st.dataframe(pd.DataFrame(table), use_container_width=True, hide_index=True)

    with st.expander("✏️ Исправить счёт / привязку шильды", expanded=False):
        _shield_rows = db.get_shield_numbers()
        if not _shield_rows:
            st.caption("Реестр пуст.")
        else:
            _by_id = {r['id']: r for r in _shield_rows}
            _sel = st.selectbox(
                "Шильда", list(_by_id.keys()),
                format_func=lambda i: "№ %s (%s) — счёт %s" % (
                    _by_id[i]['number'], _by_id[i]['cert_type'],
                    _by_id[i].get('invoice_number') or '—'),
                key="shield_edit_select")
            _sr = _by_id[_sel]
            st.caption(f"Заказ: {_sr.get('order_title') or '—'} · выдана: {(_sr.get('assigned_at') or '')[:16]}")
            with st.form(f"shield_edit_form_{_sel}"):
                _inv = st.text_input("Счёт", value=_sr.get('invoice_number') or '')
                _cli = st.text_input("Контрагент", value=_sr.get('client_name') or '')
                _desc = st.text_input("Дверь / описание", value=_sr.get('item_description') or '')
                _unlink = st.checkbox("Отвязать от заказа", value=False)
                if st.form_submit_button("💾 Сохранить правку"):
                    db.update_shield_number(_sel, invoice_number=_inv, client_name=_cli,
                                            item_description=_desc, unlink_order=_unlink,
                                            user_id=st.session_state.user['id'])
                    _order_flash("✅ Правка сохранена")
                    st.rerun()
            _hist = db.get_shield_number_changes(_sel)
            if _hist:
                st.caption("История правок:")
                for _h in _hist:
                    st.caption(f"· {(_h['changed_at'] or '')[:16]} — {_h['field']}: "
                               f"{_h['old_value'] or '—'} → {_h['new_value'] or '—'} "
                               f"({_h.get('changed_by_name') or '—'})")



# ============================================================================
# ЗАКАЗ СТЕКЛОПАКЕТОВ (внутренний, НГ-Групп → БДК). Конструктор стеклопакета
# (как steklo31.ru/steklopakety): тип пакета + блоки стекло/дистанция + габариты
# и кол-во → строка сразу в «Отчёт по заполнениям» (образец «Примеры ПП/
# IMG_0431.JPG»). См. steklo_order_generator.py.
# ============================================================================
def _steklo_add_row_cb():
    """on_click кнопки «Добавить в отчёт». В колбэке МОЖНО менять session_state
    виджетов (сброс размеров) — до их повторного инстанцирования. № позиции
    присваивается автоматически при построении отчёта."""
    b = st.session_state.get("_steklo_built") or {}
    h = int(st.session_state.get("steklo_f_h", 0) or 0)
    w = int(st.session_state.get("steklo_f_w", 0) or 0)
    q = int(st.session_state.get("steklo_f_q", 1) or 0)
    if not b.get("formula") or h <= 0 or w <= 0 or q <= 0:
        st.session_state["_steklo_add_warn"] = True
        return
    st.session_state.setdefault("steklo_report_rows", []).append({
        "filling": b["formula"], "nonstd": bool(b["nonstd"]),
        "height_mm": h, "width_mm": w, "qty": q,
        "packet_type": b.get("packet_type"),
        "glasses": list(b.get("glasses") or []),
        "spacers": list(b.get("spacers") or []),
        "tempers": list(b.get("tempers") or []),
        "facets": list(b.get("facets") or []),
        "temper_prices": list(b.get("temper_prices") or []),
        "temper_prices2": list(b.get("temper_prices2") or []),
        "film_types": list(b.get("film_types") or []),
        "gel_type": b.get("gel_type"),
        "order_no": (st.session_state.get("steklo_order_no") or "").strip(),
        "markup_pct": 0.0})
    for kk in ("steklo_f_h", "steklo_f_w", "steklo_f_q"):
        st.session_state.pop(kk, None)                  # размеры/кол-во сбросить


def steklo_order_page():
    st.title("🪟 Калькулятор стеклопакета")
    st.caption("Соберите стеклопакет (или отдельный триплекс) в конструкторе, задайте "
               "габариты и количество — позиция попадёт в «Отчёт по заполнениям» "
               "с себестоимостью и ценой.")

    order_no = st.text_input("№ заказа", value=st.session_state.get("steklo_order_no", ""),
                             key="steklo_order_no", placeholder="напр. 002490-3167")

    # строки отчёта: [{konstr, poz, filling, nonstd, height_mm, width_mm, qty}]
    st.session_state.setdefault("steklo_report_rows", [])
    rows_store = st.session_state["steklo_report_rows"]

    # ---------------- Заказы от продажников (страница «Заказ стеклопакетов»,
    # см. steklo_sales_order_page) — очередь на импорт сюда для просчёта
    # себестоимости/наценки и формирования отчёта. ----------------
    _pending_sales_orders = db.get_pending_steklo_sales_orders()
    if _pending_sales_orders:
        with st.container(border=True):
            st.markdown(f"**📥 Заказы от продажников, ждут импорта: {len(_pending_sales_orders)}**")
            for so in _pending_sales_orders:
                sc1, sc2, sc3 = st.columns([3, 3, 1.3])
                sc1.write(f"№ **{so.get('order_no') or '—'}** · {len(so['items'])} поз.")
                sc2.caption(f"{(so['created_at'] or '')[:16]} · {so.get('created_by_name') or '—'}"
                            + (f" · «{so['note']}»" if so.get('note') else ""))
                if sc3.button("⬇ Импортировать", key=f"steklo_import_so_{so['id']}",
                              use_container_width=True):
                    for item in so['items']:
                        rows_store.append(dict(item, order_no=so.get('order_no') or '',
                                                note=so.get('note') or ''))
                    db.mark_steklo_sales_order_imported(so['id'], st.session_state.user["id"])
                    st.success(f"Заказ № {so.get('order_no') or '—'} импортирован ({len(so['items'])} поз.)")
                    st.rerun()

    # ---------------- Старые заказы (уже переданные в производство) — добавить
    # повторно ---------------- Решение пользователя 2026-09-15: «а если я хочу
    # старые заказы?» — заказ, уже импортированный ранее, пропадает из списка
    # «ждут импорта» выше, но иногда нужно добавить его ПОВТОРНО — например,
    # объединить со свежими заказами в одну общую «Ведомость материалов».
    # Поиск по № заказа (пустое поле — просто последние 50, любой статус).
    # В отличие от «⬇ Импортировать» выше — статус заказа здесь НЕ меняется
    # (он либо уже 'imported', либо остаётся 'new' и всё ещё будет виден в
    # списке «ждут импорта» тоже — возможен повторный/двойной добавление,
    # если нажать оба раза; это сознательный компромисс ради гибкости, лишние
    # строки при необходимости удаляются кнопкой 🗑 в списке позиций ниже).
    with st.expander("🗂 Старые заказы — добавить в текущий список повторно"):
        st.caption("Заказ, уже забранный в производство, пропадает из списка «Заказы "
                   "от продажников» выше. Здесь можно найти его снова и добавить в "
                   "текущий список — например, чтобы объединить с новыми заказами "
                   "для общей ведомости материалов.")
        _old_query = st.text_input("Поиск по № заказа", key="steklo_old_search",
                                   placeholder="оставьте пустым для последних 50")
        _old_orders = db.search_steklo_sales_orders(_old_query.strip(), limit=50)
        if not _old_orders:
            st.caption("Ничего не найдено.")
        else:
            for so in _old_orders:
                oc1, oc2, oc3 = st.columns([3, 3, 1.5])
                _status_badge = "🟢 в очереди" if so["status"] == "new" else "✅ в производстве"
                oc1.write(f"№ **{so.get('order_no') or '—'}** · {len(so['items'])} поз. · {_status_badge}")
                oc2.caption(f"{(so['created_at'] or '')[:16]} · {so.get('created_by_name') or '—'}"
                            + (f" · «{so['note']}»" if so.get('note') else ""))
                if oc3.button("➕ Добавить", key=f"steklo_addold_so_{so['id']}",
                              use_container_width=True):
                    for item in so['items']:
                        rows_store.append(dict(item, order_no=so.get('order_no') or '',
                                                note=so.get('note') or ''))
                    st.success(f"Заказ № {so.get('order_no') or '—'} добавлен ({len(so['items'])} поз.)")
                    st.rerun()

    # ---------------- Восстановление заказа из файла ----------------
    # Два независимых сценария (решение пользователя 2026-09-14 и 2026-09-23):
    # (a) заказ продажника пропал из очереди (БД потеряла запись и т.п.) —
    #     тот же .json уходит вложением в комментарий смарт-процесса Bitrix24
    #     (bitrix_sync.push_steklo_sales_order_to_spa) или скачивается самим
    #     продажником сразу после отправки (см. steklo_sales_order_page);
    # (b) заказ уже был ПРОСЧИТАН здесь и выгружен как «Отчёт по заполнениям»
    #     (.xlsx) — «чтобы я заново его не забивал» — тот же файл можно
    #     загрузить обратно и восстановить позиции для нового пересчёта
    #     (см. steklo_order_generator.import_report_xlsx: новые отчёты несут
    #     скрытый лист с точными данными — восстановление 1-в-1; старые,
    #     сформированные до этого изменения, восстанавливаются разбором
    #     человекочитаемого листа «Калькуляция себестоимости» — тоже надёжно,
    #     но состав отдельных позиций МОЖЕТ не найтись, если лист не сходится
    #     по ключу заполнение+габариты — такие помечаются предупреждением).
    with st.expander("📎 Восстановить заказ из файла (пропал из очереди / уже посчитан)"):
        st.caption("Загрузите .json заказа-страховки (см. выше) ИЛИ уже сформированный "
                   "«Отчёт по заполнениям» (.xlsx) — не нужно вбивать позиции заново.")
        _restore_file = st.file_uploader("Файл (.json или .xlsx)", type=["json", "xlsx"],
                                          key="steklo_restore_uploader")
        if _restore_file is not None:
            _is_xlsx = _restore_file.name.lower().endswith(".xlsx")
            try:
                if _is_xlsx:
                    _r_items, _r_unresolved = _steklo_import_report_xlsx(_restore_file.getvalue())
                    st.write(f"Найдено позиций в отчёте: **{len(_r_items)}**")
                    if _r_unresolved:
                        st.warning(
                            f"⚠️ {len(_r_unresolved)} поз. восстановлены только по габаритам/кол-ву "
                            "— состав (стекло/рамка) не удалось разобрать (отчёт сформирован до "
                            "обновления 2026-09-23), нужно дособрать в конструкторе вручную: "
                            f"поз. {', '.join(str(p) for p in _r_unresolved)}.")
                else:
                    _r_order_no, _r_note, _r_items = _steklo_import_sales_order_json(_restore_file.getvalue())
                    _r_items = [dict(it, order_no=_r_order_no or '') for it in _r_items]
                    st.write(f"Заказ № **{_r_order_no or '—'}** · {len(_r_items)} поз."
                             + (f" · «{_r_note}»" if _r_note else ""))
                if st.button("⬇ Восстановить в текущий расчёт", key="steklo_restore_confirm"):
                    for item in _r_items:
                        rows_store.append(dict(item))
                    st.success(f"Восстановлено {len(_r_items)} поз. из файла.")
                    st.rerun()
            except ValueError as e:
                st.error(f"❌ {e}")

    # ---------------- Конструктор стеклопакета ----------------
    with st.container(border=True):
        st.markdown("**🧩 Конструктор стеклопакета**")
        ptype = st.radio("Тип стеклопакета", _STEKLO_PACKET_TYPES, horizontal=True,
                         index=_idx(_STEKLO_PACKET_TYPES,
                                    st.session_state.get("steklo_c_type", _STEKLO_PACKET_TYPES[0]), 0),
                         key="steklo_c_type")
        g_opts = _steklo_glass_options(ptype)
        s_opts = _steklo_spacer_options(ptype)
        _triplex_only = ptype == _STEKLO_TRIPLEX_ONLY
        _glass_only = ptype == _STEKLO_GLASS_ONLY
        _no_spacer = _triplex_only or _glass_only

        # смена типа — сбрасываем структуру и виджеты конструктора (у нового типа
        # другие допустимые марки/рамки, старое значение в st.session_state[key]
        # уронило бы selectbox)
        if st.session_state.get("_steklo_prev_type") != ptype:
            for k in [k for k in st.session_state
                      if k.startswith(("steklo_cg_", "steklo_cs_", "steklo_ct_", "steklo_cf_", "steklo_ctp_",
                                       "steklo_ctp2_", "steklo_cft_"))]:
                del st.session_state[k]
            if _no_spacer:
                st.session_state["steklo_c_glasses"] = [g_opts[0]]
                st.session_state["steklo_c_spacers"] = []
                st.session_state["steklo_c_tempers"] = [""]
                st.session_state["steklo_c_facets"] = [False]
                st.session_state["steklo_c_temper_prices"] = [None]
                st.session_state["steklo_c_temper_prices2"] = [None]
                st.session_state["steklo_c_film_types"] = [_STEKLO_FILM_TYPE_DEFAULT]
            else:
                st.session_state["steklo_c_glasses"] = [g_opts[0], g_opts[0]]
                st.session_state["steklo_c_spacers"] = [s_opts[0]]
                st.session_state["steklo_c_tempers"] = ["", ""]
                st.session_state["steklo_c_facets"] = [False, False]
                st.session_state["steklo_c_temper_prices"] = [None, None]
                st.session_state["steklo_c_temper_prices2"] = [None, None]
                st.session_state["steklo_c_film_types"] = [_STEKLO_FILM_TYPE_DEFAULT] * 2
            st.session_state["_steklo_prev_type"] = ptype

        _g_def = [g_opts[0]] if _no_spacer else [g_opts[0], g_opts[0]]
        glasses = st.session_state.get("steklo_c_glasses") or _g_def
        spacers = [] if _no_spacer else (st.session_state.get("steklo_c_spacers") or [s_opts[0]])
        tempers = st.session_state.get("steklo_c_tempers") or [""] * len(glasses)
        facets = st.session_state.get("steklo_c_facets") or [False] * len(glasses)
        temper_prices = st.session_state.get("steklo_c_temper_prices") or [None] * len(glasses)
        temper_prices2 = st.session_state.get("steklo_c_temper_prices2") or [None] * len(glasses)
        film_types = st.session_state.get("steklo_c_film_types") or [_STEKLO_FILM_TYPE_DEFAULT] * len(glasses)
        glasses = [g if g in g_opts else g_opts[0] for g in glasses]
        spacers = [s if s in s_opts else s_opts[0] for s in spacers]
        tempers = (list(tempers) + [""] * len(glasses))[:len(glasses)]
        facets = (list(facets) + [False] * len(glasses))[:len(glasses)]
        temper_prices = (list(temper_prices) + [None] * len(glasses))[:len(glasses)]
        temper_prices2 = (list(temper_prices2) + [None] * len(glasses))[:len(glasses)]
        film_types = (list(film_types) + [_STEKLO_FILM_TYPE_DEFAULT] * len(glasses))[:len(glasses)]

        st.caption("Триплекс отдельно — одно стекло (3.1.3 / 4.1.4), без рамки."
                   if _triplex_only else
                   ("Стекло отдельно — один лист стекла в размер (4М1 / 5М1 / 6 мм закалённое / с покрытием / зеркало), без рамки."
                    if _glass_only else
                    "Сверху вниз: стекло — дистанция — стекло … У каждого стекла — вид "
                    "закалки (в формуле «(зак)»/«(энергозак)») и фацет (отдельной галочкой, "
                    "доступен для 6 comfort grey и 5М1); стоимость закалки выберите "
                    "из прайса или задайте вручную. Кнопка "
                    "ниже добавляет ещё одну камеру."))
        new_g, new_s, new_t, new_f, new_tp, new_tp2, new_ft = [], [], [], [], [], [], []
        for i in range(len(glasses)):
            gc1, gc2, gc_facet, gc3 = st.columns([3, 2, 1.2, 2])
            with gc1:
                g_i = st.selectbox(f"Стекло {i + 1}", g_opts,
                                   index=_idx(g_opts, glasses[i], 0), key=f"steklo_cg_{i}")
                new_g.append(g_i)
            with gc2:
                if g_i in _STEKLO_PRETEMPERED_GLASSES:
                    # Этот лист уже приходит закалённым по цене 3206 ₽/м².
                    # Сбрасываем возможную старую настройку, чтобы не начислить
                    # поверх неё обычную закалку или энергозакалку.
                    st.session_state.pop(f"steklo_ct_{i}", None)
                    kind_i = ""
                    st.caption("Уже закалено")
                else:
                    kind_i = st.selectbox(
                        "Закалка", _STEKLO_TEMPER_KINDS, format_func=lambda k: _STEKLO_TEMPER_LABELS[k],
                        index=_idx(_STEKLO_TEMPER_KINDS, tempers[i], 0), key=f"steklo_ct_{i}")
                new_t.append(kind_i)
            with gc_facet:
                can_facet = _steklo_is_facet_eligible(g_i)
                f_val = facets[i] if i < len(facets) else False
                if can_facet:
                    f_i = st.checkbox("Фацет", value=f_val, key=f"steklo_cf_{i}")
                else:
                    st.checkbox("Фацет", value=False, disabled=True, key=f"steklo_cf_{i}",
                                help="Фацет доступен только для 6 comfort grey и 5М1")
                    f_i = False
                new_f.append(f_i)
            _tri_i = _steklo_is_assembled_triplex(g_i)
            with gc3:
                if kind_i:
                    _default_p = temper_prices[i]
                    if _default_p is None:
                        _default_p = _steklo_temper_default_price(kind_i)
                    new_tp.append(_steklo_temper_price_field(
                        kind_i, _default_p, f"steklo_ctp_{i}",
                        label_suffix=" (лист 1/2)" if _tri_i else ""))
                else:
                    st.session_state.pop(f"steklo_ctp_{i}_sel", None)
                    st.session_state.pop(f"steklo_ctp_{i}_manual", None)
                    new_tp.append(None)
            # Сборный триплекс — второй, "неявный" лист (см. cost_breakdown):
            # при энергозакалке он обычный, при обычной закалке — тоже обычный,
            # но раньше цена на него бралась ТОЛЬКО из (обычно пустого)
            # справочника — решение пользователя 2026-09-17 («почему цены на
            # закалку не подставляются») — второе поле ввода, как и на первый
            # лист (тоже выпадающий список известных цен + «указать вручную»).
            if _tri_i and kind_i:
                _default_p2 = temper_prices2[i]
                if _default_p2 is None:
                    _default_p2 = _steklo_temper_default_price("regular")
                st.caption(f"2-й (неявный) лист триплекса «{g_i}» — обычная закалка:")
                new_tp2.append(_steklo_temper_price_field(
                    "regular", _default_p2, f"steklo_ctp2_{i}"))
            else:
                st.session_state.pop(f"steklo_ctp2_{i}_sel", None)
                st.session_state.pop(f"steklo_ctp2_{i}_manual", None)
                new_tp2.append(None)
            # Сборный триплекс (4.1.4) клеится плёнкой у нас — есть выбор вида
            # плёнки (решение пользователя 2026-09-18: добавлена вторая плёнка,
            # сатин/матовая); готовый триплекс 3.1.3 приходит уже ламинированным,
            # выбор плёнки для него не показываем. ЗАКАЛЁННЫЙ сборный триплекс —
            # плёнка ВСЕГДА глянцевая 0.76мм (решение пользователя 2026-10-06:
            # «0,76 плёнка используется в закалке, в обычном триплексе может
            # быть выбран как доп опция») — выбор недоступен, принудительно
            # TRIPLEX_FILM_TYPE_DEFAULT; свободный выбор — только когда стекло
            # НЕ закалено.
            if _tri_i and kind_i:
                st.session_state.pop(f"steklo_cft_{i}", None)
                new_ft.append(_STEKLO_FILM_TYPE_DEFAULT)
                st.caption(f"Плёнка триплекса «{g_i}»: "
                           f"**{_STEKLO_FILM_TYPES[_STEKLO_FILM_TYPE_DEFAULT]['label']}** "
                           "— глянцевая, фиксированно для закалённого триплекса.")
            elif _tri_i:
                ft_opts = list(_STEKLO_FILM_TYPES.keys())
                ft_i = st.selectbox(
                    f"Плёнка триплекса «{g_i}»", ft_opts,
                    format_func=lambda k: _STEKLO_FILM_TYPES[k]["label"],
                    index=_idx(ft_opts, film_types[i], 0), key=f"steklo_cft_{i}")
                new_ft.append(ft_i)
            else:
                st.session_state.pop(f"steklo_cft_{i}", None)
                new_ft.append(_STEKLO_FILM_TYPE_DEFAULT)
            if i < len(spacers):
                new_s.append(st.selectbox(f"↕ Дистанция {i + 1}", s_opts,
                                          index=_idx(s_opts, spacers[i], 0), key=f"steklo_cs_{i}"))
        st.session_state["steklo_c_glasses"] = new_g
        st.session_state["steklo_c_spacers"] = new_s
        st.session_state["steklo_c_tempers"] = new_t
        st.session_state["steklo_c_facets"] = new_f
        st.session_state["steklo_c_temper_prices"] = new_tp
        st.session_state["steklo_c_temper_prices2"] = new_tp2
        st.session_state["steklo_c_film_types"] = new_ft

        bc1, bc2 = st.columns(2)
        with bc1:
            if not _no_spacer and st.button("➕ Добавить камеру", key="steklo_add_cam",
                                               use_container_width=True):
                st.session_state["steklo_c_glasses"] = new_g + [g_opts[0]]
                st.session_state["steklo_c_spacers"] = new_s + [s_opts[0]]
                st.session_state["steklo_c_tempers"] = new_t + [""]
                st.session_state["steklo_c_facets"] = new_f + [False]
                st.session_state["steklo_c_temper_prices"] = new_tp + [None]
                st.session_state["steklo_c_temper_prices2"] = new_tp2 + [None]
                st.session_state["steklo_c_film_types"] = new_ft + [_STEKLO_FILM_TYPE_DEFAULT]
                st.rerun()
        with bc2:
            if not _no_spacer and len(new_g) > 2 and st.button(
                    "➖ Убрать последнюю камеру", key="steklo_del_cam",
                    use_container_width=True):
                st.session_state.pop(f"steklo_cg_{len(new_g) - 1}", None)
                st.session_state.pop(f"steklo_cs_{len(new_s) - 1}", None)
                st.session_state.pop(f"steklo_ct_{len(new_g) - 1}", None)
                st.session_state.pop(f"steklo_cf_{len(new_g) - 1}", None)
                st.session_state.pop(f"steklo_ctp_{len(new_g) - 1}_sel", None)
                st.session_state.pop(f"steklo_ctp_{len(new_g) - 1}_manual", None)
                st.session_state.pop(f"steklo_ctp2_{len(new_g) - 1}_sel", None)
                st.session_state.pop(f"steklo_ctp2_{len(new_g) - 1}_manual", None)
                st.session_state.pop(f"steklo_cft_{len(new_g) - 1}", None)
                st.session_state["steklo_c_glasses"] = new_g[:-1]
                st.session_state["steklo_c_spacers"] = new_s[:-1]
                st.session_state["steklo_c_tempers"] = new_t[:-1]
                st.session_state["steklo_c_facets"] = new_f[:-1]
                st.session_state["steklo_c_temper_prices"] = new_tp[:-1]
                st.session_state["steklo_c_temper_prices2"] = new_tp2[:-1]
                st.session_state["steklo_c_film_types"] = new_ft[:-1]
                st.rerun()

        if ptype == "Противопожарный":
            _gel_opts = list(_STEKLO_FIRE_GELS.keys())
            _cur_gel = _steklo_normalize_fire_gel(st.session_state.get("steklo_c_gel_type"))
            _selected_gel = st.selectbox(
                "Марка противопожарного геля", _gel_opts,
                format_func=lambda k: _STEKLO_FIRE_GELS[k]["label"],
                index=_idx(_gel_opts, _cur_gel, 0),
                key="steklo_c_gel_type",
            )
        else:
            _selected_gel = None

        built = _steklo_build_filling(ptype, new_g, new_s, new_t, facets=new_f, gel_type=_selected_gel)
        built["facets"] = list(new_f)
        built["temper_prices"] = list(new_tp)
        built["temper_prices2"] = list(new_tp2)
        built["film_types"] = list(new_ft)
        built["gel_type"] = _selected_gel
        st.session_state["_steklo_built"] = built   # для колбэка кнопки (см. _steklo_add_row_cb)
        st.markdown(f"**Формула:** `{built['formula']}`  ·  толщина **{built['thickness_mm']} мм**  ·  "
                    + ("⚠️ нестандарт" if built["nonstd"] else "стандарт"))

        st.divider()
        st.markdown("**Габариты и количество** _(№ позиции — автоматически)_")
        d1, d2, d3 = st.columns(3)
        with d1:
            st.number_input("Высота, мм", 0, 6000, value=0, step=10, key="steklo_f_h")
        with d2:
            st.number_input("Ширина, мм", 0, 6000, value=0, step=10, key="steklo_f_w")
        with d3:
            st.number_input("Кол-во", 1, 9999, value=1, step=1, key="steklo_f_q")
        # on_click-колбэк: менять session_state виджетов (сброс размеров) можно
        # только ДО их повторного инстанцирования, т.е. в колбэке.
        st.button("➕ Добавить в отчёт", key="steklo_add_row", type="primary",
                  on_click=_steklo_add_row_cb)
        if st.session_state.pop("_steklo_add_warn", False):
            st.warning("Укажите высоту, ширину и количество (> 0).")

    with st.expander("💰 Справочник цен себестоимости — вписать / изменить цены"):
        st.caption("Все марки стекла, все ширины рамок, расходники и нормативы участка. "
                   "Впишите число в колонку «Значение» и нажмите «Сохранить цены» — "
                   "расчёт обновится сразу, без перезапуска. Пусто = берётся значение по "
                   "умолчанию. Строки «(расчёт)» не редактируются.")
        _ov_now = _steklo_load_prices()
        if _ov_now:
            st.caption(f"↺ вручную задано значений: **{len(_ov_now)}** "
                       "(очистите ячейку и сохраните, чтобы вернуть значение по умолчанию)")
        _price_edits = []   # [(keys, edited_df), ...]
        for si, sec in enumerate(_steklo_price_catalog()):
            st.markdown(f"**{sec['title']}**")
            editable = [r for r in sec["rows"] if r["key"]]
            derived = [r for r in sec["rows"] if not r["key"]]
            df = pd.DataFrame([{
                "Элемент": r["Элемент"], "Ед.": r["Ед."],
                "Значение": (None if r["Значение"] is None else float(r["Значение"])),
                "Примечание": r["Примечание"],
            } for r in editable])
            ed = st.data_editor(
                df, hide_index=True, use_container_width=True,
                key=f"steklo_price_ed_{si}",
                disabled=["Элемент", "Ед.", "Примечание"],
                column_config={"Значение": st.column_config.NumberColumn(
                    "Значение", min_value=0.0, format="%.6g")})   # без step — иначе дробные значения округляются
            _price_edits.append(([r["key"] for r in editable], ed))
            for r in derived:
                st.caption(f"• {r['Элемент']}: **{r['Значение']}** {r['Ед.']}  ({r['Примечание']})")

        cpa, cpb = st.columns(2)
        with cpa:
            if st.button("💾 Сохранить цены", key="steklo_price_save", type="primary",
                         use_container_width=True):
                # Решение пользователя 2026-09-17: «уже второй раз слетают цены на
                # комплектующие» — раньше mapping строился С НУЛЯ из ВСЕХ секций
                # подряд на каждое сохранение: если хоть одна секция вернула
                # структуру, не совпадающую с текущим списком строк каталога
                # (напр. залипшая вкладка браузера переподключилась к серверу
                # ПОСЛЕ рестарта — это самый частый сценарий в этом проекте,
                # деплой = restart процесса, весь session_state сервера
                # обнуляется, но фронтенд иногда досылает старые закэшированные
                # правки виджетов), значения для НЕ тронутых сейчас секций тихо
                # терялись — save_price_overrides полностью ПЕРЕЗАПИСЫВАЕТ файл,
                # не дописывает. Теперь: (1) базой служит уже СОХРАНЁННОЕ
                # состояние (_ov_now), а не пустой словарь — потеря структуры
                # у секции просто пропускает ЕЁ, не стирая остальное; (2) секция
                # с несовпадающим числом строк (надёжный признак порчи) вообще
                # игнорируется, с явной ошибкой пользователю — лучше ничего не
                # сохранить, чем сохранить не туда; (3) после записи читаем файл
                # заново и сверяем — если результат разошёлся с ожидаемым,
                # явная ошибка сразу, а не молчаливая потеря, обнаруженная
                # только "второй раз" спустя время.
                mapping = dict(_ov_now)
                _bad_sections = []
                for si, (keys, ed) in enumerate(_price_edits):
                    vals = list(ed["Значение"])
                    if len(vals) != len(keys):
                        _bad_sections.append(si)
                        continue
                    for k, v in zip(keys, vals):
                        if v is not None and not (isinstance(v, float) and pd.isna(v)):
                            mapping[k] = float(v)
                        elif k in mapping:
                            del mapping[k]   # явно очищенная ячейка -> вернуть дефолт
                if _bad_sections:
                    st.error(f"⚠️ Не удалось прочитать секции {_bad_sections} (структура "
                             f"изменилась под рукой) — они НЕ сохранены, обновите страницу "
                             f"(F5) и повторите. Остальные секции сохранены.")
                path = _steklo_save_prices(mapping)
                _verify = _steklo_load_prices()
                if _verify == mapping:
                    st.success(f"✅ Сохранено ({len(mapping)} позиций) → {os.path.basename(path)}")
                else:
                    st.error("❌ Проверка после сохранения не совпала с тем, что должно было "
                             "сохраниться — сообщите об этом сразу, не полагайтесь на "
                             "результат этого сохранения.")
                st.rerun()
        with cpb:
            if st.button("📥 Скачать как Excel", key="steklo_price_tpl",
                         use_container_width=True):
                st.session_state["_steklo_price_tpl_path"] = _steklo_price_template_xlsx()
        if st.session_state.get("_steklo_price_tpl_path"):
            _p = st.session_state["_steklo_price_tpl_path"]
            with open(_p, "rb") as _f:
                st.download_button(
                    "💾 Скачать «Справочник цен» (.xlsx)", data=_f.read(),
                    file_name=os.path.basename(_p), key="steklo_price_tpl_dl",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    with st.expander("📜 История сформированных отчётов"):
        steklo_docs = db.get_documents_by_type("steklo_report", limit=50)
        if not steklo_docs:
            st.caption("Пока нет сформированных отчётов.")
        else:
            for d in steklo_docs:
                dc1, dc2, dc3 = st.columns([3, 2, 1.5])
                dc1.write(f"`{os.path.basename(d['file_path'])}`")
                dc2.caption(f"{(d['created_at'] or '')[:16]} · {d.get('created_by_name') or '—'}")
                if os.path.exists(d["file_path"]):
                    with open(d["file_path"], "rb") as f:
                        dc3.download_button(
                            "💾 Открыть", data=f.read(), file_name=os.path.basename(d["file_path"]),
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            key=f"steklo_hist_dl_{d['id']}", use_container_width=True)
                else:
                    dc3.caption("файл удалён")

    if not rows_store:
        st.info("Соберите стеклопакет, задайте габариты и количество, нажмите «Добавить в отчёт».")
        return

    st.markdown("**Строки отчёта** _(наценка — в % на себестоимость позиции)_")
    for i, r in enumerate(list(rows_store)):
        c1, c2, c3, c4, c5 = st.columns([1, 4, 3, 2, 1])
        c1.write(f"поз. {i + 1}")
        c2.write(f"`{r['filling']}`" + ("  ⚠️" if r["nonstd"] else ""))
        if r.get("packet_type") == "Противопожарный":
            _gk = _steklo_normalize_fire_gel(r.get("gel_type"))
            _gl = _STEKLO_FIRE_GELS.get(_gk, {}).get("label", _gk)
            c2.caption(f"Гель: {_gl}")
        c3.write(f"{r['height_mm']}×{r['width_mm']} мм × {r['qty']}")
        r["markup_pct"] = c4.number_input(
            "Наценка, %", min_value=0.0, max_value=1000.0,
            value=float(r.get("markup_pct") or 0.0), step=5.0,
            key=f"steklo_mkp_{i}", label_visibility="collapsed")
        if c5.button("🗑", key=f"steklo_delr_{i}"):
            rows_store.pop(i)
            st.rerun()

        # Позиции из старых просчётов (до появления второй ручной цены закалки
        # (18) или вообще без ручной цены) могут остаться с «нет цены» — не
        # обязательно набирать позицию заново, цену закалки можно поправить
        # прямо тут (решение пользователя 2026-09-17: «как мне пересчитать из
        # старых просчётов — там цена не подгрузилась»). Проверяем ИМЕННО эту
        # позицию через cost_breakdown напрямую (а не через общий rows ниже —
        # тот считается ПОСЛЕ этого цикла, а compute_rows пропускает строки с
        # некорректными габаритами, так что позиционное совпадение с
        # rows_store не гарантировано).
        _glasses_i = list(r.get("glasses") or [])
        _tempers_i = [_steklo_temper_kind(t) for t in (r.get("tempers") or [])]
        _tempers_i = (_tempers_i + [""] * len(_glasses_i))[:len(_glasses_i)]
        if any(_tempers_i):
            _bd_i = _steklo_cost_breakdown(
                r.get("packet_type") or "", _glasses_i, r.get("spacers") or [],
                width_mm=r.get("width_mm"), height_mm=r.get("height_mm"),
                tempers=_tempers_i, temper_prices=r.get("temper_prices"),
                temper_prices2=r.get("temper_prices2"), qty=r.get("qty") or 1,
                gel_type=r.get("gel_type"))
            _temper_missing = [m for m in (_bd_i.get("missing") or []) if "закалк" in m]
            if _temper_missing:
                with st.expander(f"⚠️ поз. {i + 1} — нет цены закалки, исправить"):
                    _tp_i = (list(r.get("temper_prices") or []) + [None] * len(_glasses_i))[:len(_glasses_i)]
                    _tp2_i = (list(r.get("temper_prices2") or []) + [None] * len(_glasses_i))[:len(_glasses_i)]
                    for gi, g in enumerate(_glasses_i):
                        kind_gi = _tempers_i[gi]
                        if not kind_gi:
                            continue
                        _tp_i[gi] = _steklo_temper_price_field(
                            kind_gi, _tp_i[gi], f"steklo_fixp_{i}_{gi}",
                            label_suffix=f" — стекло [{g}]"
                                        + (" (лист 1/2)" if _steklo_is_assembled_triplex(g) else ""))
                        if _steklo_is_assembled_triplex(g):
                            st.caption(f"2-й (неявный) лист триплекса «{g}» — обычная закалка:")
                            _tp2_i[gi] = _steklo_temper_price_field(
                                "regular", _tp2_i[gi], f"steklo_fixp2_{i}_{gi}")
                    if st.button("💾 Сохранить цену закалки", key=f"steklo_fixp_save_{i}"):
                        rows_store[i]["temper_prices"] = _tp_i
                        rows_store[i]["temper_prices2"] = _tp2_i
                        st.success("Цена сохранена — пересчитано.")
                        st.rerun()

    raw_rows = list(rows_store)
    nonstd_by_filling = {r["filling"]: r["nonstd"] for r in rows_store}
    rows, by_filling = _steklo_compute_rows(raw_rows, nonstd_by_filling)

    def _rub(x):
        return f"{x:,.0f}".replace(",", " ")

    # «Заказ один и будет делаться вместе» (решение пользователя 2026-09-23) —
    # раскрой стекла и печь триплекса по умолчанию считаются НА КАЖДУЮ ПОЗИЦИЮ
    # ОТДЕЛЬНО (см. cost_breakdown) — округление до целого листа/закладки
    # даже для позиции с кол-вом 1. Переключатель ЗАМЕНЯЕТ построчную
    # стоимость раскроя+печи на её долю от СОВМЕСТНОЙ партии (площадная
    # оценка, см. compute_combined_batch_savings/apply_combined_batch) —
    # себестоимость КАЖДОЙ позиции ниже реально меняется (первая версия
    # показывала только ордерный итог одноразовой кнопкой — пользователь
    # явно попросил «чтобы после пересчёта себес единицы менялся»).
    # «Проверка формул» и «Ведомость материалов» ВСЕГДА остаются построчными
    # (инструменты сверки/закупки — партионный пересчёт там источник
    # путаницы), переключатель на них не влияет.
    _batch_mode = len(rows) > 1 and st.checkbox(
        "📦 Заказ делается одной партией — пересчитать раскрой/печь по заказу целиком",
        key="steklo_batch_mode",
        help="Раскрой стекла и печь триплекса пересчитаются по совокупной площади всего "
             "заказа вместо каждой позиции отдельно — обычно дешевле, особенно когда много "
             "позиций с небольшим кол-вом. Площадная оценка (не настоящая раскладка деталей) "
             "— себестоимость каждой позиции ниже изменится. Плёнка триплекса, «Проверка "
             "формул» и «Ведомость материалов» по-прежнему считаются по каждой позиции "
             "отдельно.")
    if _batch_mode:
        _batch_order_total_before = sum(r.get("cost_sum") or 0 for r in rows)
        _batch_result = _steklo_compute_combined_batch_savings(raw_rows)
        rows = _steklo_apply_combined_batch(rows, _batch_result)
        _batch_order_total_after = sum(r.get("cost_sum") or 0 for r in rows)
        _bdiff = _batch_order_total_before - _batch_order_total_after
        if _bdiff > 0:
            st.caption(f"📦 Партией: себестоимость заказа {_rub(_batch_order_total_before)} ₽ → "
                       f"{_rub(_batch_order_total_after)} ₽ (экономия {_rub(_bdiff)} ₽). "
                       "Себестоимость позиций ниже уже пересчитана.")
        elif _bdiff < 0:
            st.caption(f"📦 Партией: себестоимость заказа {_rub(_batch_order_total_before)} ₽ → "
                       f"{_rub(_batch_order_total_after)} ₽ (дороже на {_rub(-_bdiff)} ₽). "
                       "Себестоимость позиций ниже уже пересчитана.")
        else:
            st.caption("📦 Партионный пересчёт не меняет итог для этого набора позиций.")

    st.markdown("**Предпросмотр отчёта** _(все статьи округлены до рубля вверх)_")
    st.dataframe(pd.DataFrame([{
        "№ поз": d["poz"], "Заполнение": d["filling"],
        "Нестанд.": d["nonstd"], "Высота": d["height_mm"], "Ширина": d["width_mm"],
        "Площадь": d["area"], "Кол-во": d["qty"], "Сумм.площ.": d["sum_area"],
        "Себест. ₽/изд.": (f"{d['cost_unit']:,.2f}".replace(",", " ") if d.get("cost_unit") is not None
                           else (f"~{d['cost_unit_known']:,.2f} (неполн.)".replace(",", " ")
                                 if d.get("cost_unit_known") else "нет данных")),
        "Себест., ₽/м²": (f"{d['cost_m2']:,.2f}".replace(",", " ") if d.get("cost_m2") is not None
                          else (f"~{d['cost_m2_known']:,.2f}".replace(",", " ")
                                if d.get("cost_m2_known") else "—")),
        "Себест. партии, ₽": (_rub(d["cost_sum"]) if d.get("cost_sum") is not None
                             else "см. расшифровку"),
        "Наценка, %": (f"{d['markup_pct']:g}" if d.get("markup_pct") else "—"),
        "Цена с наценкой, ₽": (_rub(d["price_with_markup"]) if d.get("price_with_markup")
                               else "—"),
    } for d in rows]), use_container_width=True, hide_index=True)

    total_all = round(sum(d["sum_area"] for d in rows), 3)
    st.markdown(f"**Итого по заказу{f' № {order_no}' if order_no else ''}:** {total_all} м²")
    st.dataframe(
        pd.DataFrame([{"Заполнение": f, "Сумм. площадь, м²": v} for f, v in by_filling.items()]),
        use_container_width=True, hide_index=True)

    # --- себестоимость: покомпонентный расчёт по фактическому размеру ---
    cost_total = sum(d["cost_sum"] for d in rows if d.get("cost_sum") is not None)
    price_total = sum(d["price_with_markup"] for d in rows
                      if d.get("cost_sum") is not None and d.get("price_with_markup"))
    missing = [d for d in rows if d.get("cost_unit") is None]
    if missing:
        st.warning(f"**Себестоимость по полностью просчитанным позициям: {_rub(cost_total)} ₽** "
                   f"·  цена с наценкой: {_rub(price_total)} ₽"
                   "\n\nНиже нет цены на отдельные составляющие — позиции считаются неполно:")
        for d in missing:
            st.markdown(f"- поз. **{d['poz']}** `{d['filling']}` — {d.get('cost_note') or 'нет данных'}")
    else:
        st.success(f"**Себестоимость по заказу: {_rub(cost_total)} ₽**  ·  "
                   f"**цена с наценкой: {_rub(price_total)} ₽**")

    if st.button("🧮 Выгрузить проверку формул (Excel)", key="steklo_cost_check"):
        try:
            _cp = _steklo_cost_check_xlsx(raw_rows, order_no=order_no or "—")
            with open(_cp, "rb") as _f:
                st.download_button(
                    "💾 Скачать «Себестоимость — проверка формул»", data=_f.read(),
                    file_name=os.path.basename(_cp), key="steklo_cost_check_dl",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        except Exception as e:
            st.error(f"❌ Ошибка: {e}")

    seen_f = set()
    for d in rows:
        key = (d["filling"], d["width_mm"], d["height_mm"])
        if key in seen_f:
            continue
        seen_f.add(key)
        bd = d.get("cost_bd") or {}
        _q = d.get("qty") or 1
        _area = bd.get("area_m2", 0)
        _tot_area = _area * _q
        head = (f"🧮 Поз. №{d.get('poz', '—')}: {d['filling']} · {d['width_mm']}×{d['height_mm']} мм "
                f"({_area:.3f} м²) · Партия: {_q} шт. ({_tot_area:.3f} м²)")
        if bd.get("model_key"):
            _uc = bd.get("unit_cost") if bd.get("unit_cost") is not None else bd.get("unit_cost_known", 0)
            unit_txt = f"{_uc:,.2f} ₽/изд.".replace(",", " ") if bd.get("unit_cost") is not None else f"~{_uc:,.2f} ₽/изд. (неполно)".replace(",", " ")
            head += f"  ·  {bd['model_key']}  ·  {unit_txt}"
        with st.expander(head):
            if not bd.get("lines"):
                st.info("; ".join(bd.get("missing") or []) or "нет данных о составе")
            else:
                rows_data = []
                for ln in bd["lines"]:
                    pu = ln.get("per_unit", True)
                    qv = ln.get("qty")
                    sv = ln.get("sum")
                    if pu:
                        qu = qv
                        su = sv
                        qb = round(qv * _q, 3) if qv is not None else None
                        sb = round(sv * _q, 2) if sv is not None else None
                    else:
                        qb = qv
                        sb = sv
                        qu = round(qv / _q, 4) if qv is not None and _q else None
                        su = round(sv / _q, 2) if sv is not None and _q else None

                    qu_str = f"{qu:g}" if qu is not None else ""
                    qb_str = f"{qb:g}" if qb is not None else ""
                    su_str = f"{su:,.2f}".replace(",", " ") if su is not None else "—"
                    sb_str = f"{sb:,.2f}".replace(",", " ") if sb is not None else "—"
                    pr_str = f"{ln['price']:,.2f}".replace(",", " ") if isinstance(ln.get("price"), (int, float)) else ("нет цены" if not ln.get("priced") else "")

                    rows_data.append({
                        "Статья затрат": ln["name"],
                        "Ед.": ln["unit"],
                        "Цена / тариф, ₽": pr_str,
                        "Расход на 1 шт.": qu_str,
                        "Сумма на 1 шт., ₽": su_str,
                        f"Расход на партию ({_q} шт.)": qb_str,
                        "Сумма на партию, ₽": sb_str,
                    })

                st.dataframe(pd.DataFrame(rows_data), use_container_width=True, hide_index=True)

                _uc = bd.get("unit_cost") if bd.get("unit_cost") is not None else bd.get("unit_cost_known", 0)
                _rc = bd.get("row_cost") if bd.get("row_cost") is not None else bd.get("row_cost_known", 0)
                _m2 = bd.get("cost_m2") or bd.get("cost_m2_known", 0)

                col_u, col_b = st.columns(2)
                with col_u:
                    st.metric("Себестоимость 1 изделия", f"{_uc:,.2f} ₽".replace(",", " "), f"{_m2:,.2f} ₽/м²")
                with col_b:
                    st.metric(f"Себестоимость партии ({_q} шт.)", f"{_rc:,.0f} ₽".replace(",", " "))

                if bd.get("missing"):
                    st.caption("⚠️ нет цены на: " + "; ".join(bd["missing"]))
            st.caption("Стекло / герметики / сито / композиция / постоянные расходы — от площади; "
                       "рамка / лента — от периметра; уголок / прокладка — на изделие. "
                       "Постоянные расходы = (ФОТ + электроэнергия) ÷ (выработка × 22 смены). Без НДС и наценки.")

    # Решение пользователя 2026-09-17: «нужно запрещать формировать просчёт с
    # отсутствием цен» — раньше кнопка работала даже при неполных позициях
    # (просто попадало «см. расшифровку» в отчёт). `missing` — тот же список,
    # что уже выводится предупреждением выше (позиции без cost_unit).
    if missing:
        st.error(f"❌ Формирование отчёта и КП заблокировано — нет цены на составляющие "
                 f"{len(missing)} поз. из {len(rows)} (см. список выше). Цену закалки "
                 f"можно исправить прямо у позиции (раскрывашка «⚠️ … исправить» в "
                 f"списке позиций выше); остальные цены (стекло/рамка/расходники) — "
                 f"в «💰 Справочник цен себестоимости».")
    if st.button("📥 Сформировать отчёт по заполнениям (Excel)", type="primary",
                 use_container_width=True, key="steklo_generate", disabled=bool(missing)):
        try:
            path = generate_steklo_report_excel(order_no or "—", raw_rows, nonstd_by_filling,
                                               combined_batch=_batch_mode)
            db.log_document(None, None, "steklo_report", path, st.session_state.user["id"])
            st.success("✅ Отчёт сформирован и сохранён в историю")
            st.code(f"📁 {path}")
            with open(path, "rb") as f:
                st.download_button(
                    "💾 Скачать отчёт", data=f.read(), file_name=os.path.basename(path),
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="steklo_download")
        except Exception as e:
            st.error(f"❌ Ошибка: {e}")

    # «Объединить несколько заказов и сделать ведомость материалов работ — для
    # производства и закупок» (решение пользователя 2026-09-15). Объединение
    # заказов здесь ничего специально готовить не требует: продажники/менеджер
    # и так набирают несколько заказов в ОДИН рабочий список кнопками
    # «⬇ Импортировать» в блоке «Заказы от продажников» выше на этой же
    # странице — эта кнопка просто агрегирует ТЕКУЩИЙ список позиций (rows,
    # тот же самый, что уже показан выше построчно) по материалу вместо
    # позиции, см. compute_materials_summary.
    st.caption("«Ведомость материалов» ниже объединяет ВСЕ позиции текущего списка "
               "(выше) по материалу — удобно, когда через «Заказы от продажников» "
               "импортировано сразу несколько заказов и нужен один список на закупку. "
               "Файл из 3 листов: свод по материалам (закупки), раскрой стекла по "
               "маркам и размерам, отдельный список на закалку по видам (производство).")
    if st.button("📦 Сформировать ведомость материалов и работ (Excel)",
                 use_container_width=True, key="steklo_materials"):
        try:
            _mp = _steklo_materials_summary_xlsx(rows, raw_rows)
            with open(_mp, "rb") as _f:
                st.download_button(
                    "💾 Скачать «Ведомость материалов»", data=_f.read(),
                    file_name=os.path.basename(_mp), key="steklo_materials_dl",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        except Exception as e:
            st.error(f"❌ Ошибка: {e}")

    # КП на стеклопакеты — по форме ООО «Белгородская дверная компания», тем же
    # генератором, что уже используется для входных/межкомнатных/ПП (решение
    # пользователя 2026-09-23). Клиенту НЕ показываем себестоимость/расшифровку —
    # только позиция (заполнение + габариты) и цена с наценкой (см.
    # steklo_order_generator.build_kp_items / bdk_kp_generator._position_block,
    # kind='steklo'). Заблокировано тем же условием `missing`, что и «Отчёт по
    # заполнениям» выше — клиенту нельзя молча выставить неполную/заниженную цену.
    st.divider()
    with st.expander("📋 Оформить КП (Excel, форма БДК)"):
        st.caption("Коммерческое предложение по форме ООО «Белгородская дверная "
                   "компания» — строится из ТЕКУЩЕГО списка позиций выше. "
                   "Себестоимость клиенту не показывается — только заполнение, "
                   "габариты и цена с наценкой.")
        kpc1, kpc2 = st.columns(2)
        with kpc1:
            kp_customer = st.text_input("Организация", key="steklo_kp_customer")
            kp_contact = st.text_input("Контактное лицо", key="steklo_kp_contact")
            kp_number = st.text_input(
                "№ КП", value=st.session_state.get("steklo_kp_number")
                or _generate_kp_number(kp_customer), key="steklo_kp_number")
        with kpc2:
            kp_valid_days = st.number_input("Действительно, дней", min_value=1, value=10,
                                            key="steklo_kp_valid_days")
            kp_payment = st.text_input(
                "Условия оплаты", value="50% предоплата, остаток по готовности",
                key="steklo_kp_payment")
            kp_prod_days = st.number_input("Срок изготовления, р.д.", min_value=1, value=10,
                                           key="steklo_kp_prod_days")
        kp_notes = st.text_area("Примечание", key="steklo_kp_notes")

        if st.button("📥 Сформировать КП (Excel)", type="primary", use_container_width=True,
                     key="steklo_kp_generate", disabled=bool(missing)):
            kp_items, missing_kp = _steklo_build_kp_items(rows)
            if not kp_items:
                st.error("❌ Ни одна позиция не просчитана полностью — нечего включать в КП.")
            else:
                try:
                    user = st.session_state.user
                    kp_data = {
                        "kp_number": kp_number or "б/н", "customer_name": kp_customer,
                        "contact_person": kp_contact, "kp_date": datetime.now(),
                        "valid_until": datetime.now() + timedelta(days=int(kp_valid_days)),
                        "payment_terms": kp_payment, "production_days": int(kp_prod_days),
                        "notes": kp_notes,
                        "manager": {"full_name": user.get("full_name"),
                                    "phone": user.get("phone", ""), "email": user.get("email", "")},
                        "items": kp_items,
                    }
                    path = generate_bdk_kp_excel(kp_data)
                    db.log_document(None, None, "kp_excel", path, user["id"])
                    if missing_kp:
                        st.warning(f"⚠️ {len(missing_kp)} поз. пропущены (неполная цена): "
                                   + ", ".join(str(p) for p in missing_kp))
                    st.success("✅ КП сформировано и сохранено в историю")
                    st.code(f"📁 {path}")
                    with open(path, "rb") as f:
                        st.download_button(
                            "💾 Скачать КП", data=f.read(), file_name=os.path.basename(path),
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            key="steklo_kp_download")
                except Exception as e:
                    st.error(f"❌ Ошибка: {e}")


# ============================================================================
# ЗАКАЗ СТЕКЛОПАКЕТОВ — СТРАНИЦА ДЛЯ ПРОДАЖНИКОВ. Тот же конструктор, что в
# «Калькуляторе стеклопакета» (steklo_order_page), но БЕЗ себестоимости/цен —
# только сборка позиций и отправка. Отправленный заказ уходит в очередь
# steklo_sales_orders (БД, т.к. session_state — по браузерной сессии и не
# долетит до другого логина production) и ждёт там импорта в
# steklo_order_page (кнопка «⬇ Импортировать» в блоке «Заказы от продажников»
# сверху той страницы). Опционально шлём личное уведомление в Bitrix24
# (bitrix_sync.notify_new_steklo_sales_order) — сбой уведомления НЕ должен
# блокировать сохранение заказа, поэтому только предупреждение, не ошибка.
# Виджеты используют свой префикс steklo_s*/_steklo_s_*, чтобы не конфликтовать
# с виджетами того же конструктора на странице steklo_order_page (обе могут
# использоваться в одной браузерной сессии, напр. админом). 2026-09-14.
# ============================================================================
def _steklo_sales_add_row_cb():
    """on_click кнопки «Добавить в заказ» — см. _steklo_add_row_cb (тот же приём)."""
    b = st.session_state.get("_steklo_s_built") or {}
    h = int(st.session_state.get("steklo_sf_h", 0) or 0)
    w = int(st.session_state.get("steklo_sf_w", 0) or 0)
    q = int(st.session_state.get("steklo_sf_q", 1) or 0)
    if not b.get("formula") or h <= 0 or w <= 0 or q <= 0:
        st.session_state["_steklo_s_add_warn"] = True
        return
    st.session_state.setdefault("steklo_sales_rows", []).append({
        "filling": b["formula"], "nonstd": bool(b["nonstd"]),
        "height_mm": h, "width_mm": w, "qty": q,
        "packet_type": b.get("packet_type"),
        "glasses": list(b.get("glasses") or []),
        "spacers": list(b.get("spacers") or []),
        "tempers": list(b.get("tempers") or []),
        "facets": list(b.get("facets") or []),
        "film_types": list(b.get("film_types") or []),
        "gel_type": b.get("gel_type"),
        "markup_pct": 0.0})
    for kk in ("steklo_sf_h", "steklo_sf_w", "steklo_sf_q"):
        st.session_state.pop(kk, None)


def _steklo_sales_send_cb():
    """on_click кнопки «Отправить заказ на производство» — сохранение в БД +
    сброс полей ОБЯЗАТЕЛЬНО в колбэке: session_state виджета (steklo_sales_order_no/
    steklo_sales_note — оба text_input) нельзя менять после того, как виджет с этим
    key уже создан в этом прогоне (см. _steklo_add_row_cb — тот же приём). Результат
    (успех/предупреждение по чату и по смарт-процессу) кладём в
    _steklo_sales_sent_info — отрисовываем его в теле функции ДО раннего return
    по пустым rows_store (иначе после отправки список позиций пуст и сообщение
    никогда не покажется — тот же баг, что был с историей отчётов на
    steklo_order_page). Чат (notify_new_steklo_sales_order) и элемент
    смарт-процесса (push_steklo_sales_order_to_spa) — НЕЗАВИСИМЫЕ попытки,
    решение пользователя 2026-09-14: оба канала одновременно, сбой одного не
    должен отменять другой или блокировать сохранение заказа."""
    rows_store = st.session_state.get("steklo_sales_rows") or []
    if not rows_store:
        return
    order_no = st.session_state.get("steklo_sales_order_no", "")
    note = st.session_state.get("steklo_sales_note", "")
    items = [{k: v for k, v in r.items() if k != "markup_pct"} for r in rows_store]
    total_area = round(sum(r["height_mm"] / 1000 * r["width_mm"] / 1000 * r["qty"]
                           for r in rows_store), 2)
    order_id = db.create_steklo_sales_order(order_no, items, note, st.session_state.user["id"])
    author = st.session_state.user.get("full_name")

    # «Страховка от потери заказа» (решение пользователя 2026-09-14): файл с
    # точной копией позиций всегда генерируется локально и прикладывается к
    # комментарию элемента смарт-процесса — так заказ можно восстановить из
    # Bitrix24, даже если запись в steklo_sales_orders потеряется/испортится.
    # Сбой самой генерации файла не должен ронять отправку заказа целиком.
    backup_path = None
    try:
        backup_path = _steklo_export_sales_order_json(order_no, items, note=note, author_name=author)
    except OSError:
        pass

    bitrix_result = None
    try:
        bitrix_sync.notify_new_steklo_sales_order(
            order_no, len(items), total_area, author_name=author)
        bitrix_result = ("ok", None)
    except bitrix_sync.BitrixSyncError as e:
        bitrix_result = ("fail", str(e))
    spa_result = None
    try:
        spa = bitrix_sync.push_steklo_sales_order_to_spa(
            order_no, items, note=note, author_name=author, file_path=backup_path)
        spa_result = ("ok", spa)
    except bitrix_sync.BitrixSyncError as e:
        spa_result = ("fail", str(e))
    st.session_state["steklo_sales_rows"] = []
    st.session_state["steklo_sales_order_no"] = ""
    st.session_state["steklo_sales_note"] = ""
    st.session_state["_steklo_sales_sent_info"] = {
        "order_no": order_no or f"#{order_id}", "items": len(items),
        "area": total_area, "bitrix": bitrix_result, "spa": spa_result,
        "backup_path": backup_path,
    }


def _steklo_sales_duplicate_cb(order_row):
    """on_click кнопки «🔁 Дублировать» (см. «Последние заказы» на
    steklo_sales_order_page) — копирует состав старого заказа в текущий рабочий
    список продажника и СБРАСЫВАЕТ номер заказа (пользователь вписывает новый) —
    решение пользователя 2026-09-15: «пришёл заказ, надо сделать ещё два таких
    же под другими номерами» — вместо набора состава заново вручную. Копия
    независимая (dict(it) на каждую позицию) — правки здесь не задевают
    исходный сохранённый заказ. Сброс steklo_sales_order_no/steklo_sales_rows/
    steklo_sales_note ОБЯЗАТЕЛЬНО в колбэке — эти виджеты уже инстанцированы
    выше на странице в этом прогоне (тот же приём, что и в
    _steklo_sales_send_cb)."""
    st.session_state["steklo_sales_rows"] = [dict(it) for it in (order_row.get("items") or [])]
    st.session_state["steklo_sales_order_no"] = ""
    st.session_state["steklo_sales_note"] = order_row.get("note") or ""
    st.session_state["_steklo_sales_dup_done"] = True


def steklo_sales_order_page():
    st.title("📋 Заказ стеклопакетов")
    _render_order_flash()
    st.caption("Соберите стеклопакет (или отдельный триплекс), задайте габариты и "
               "количество, добавьте позиции — и отправьте заказ на производство. "
               "Себестоимость и цену здесь не считаем — этим займётся производство "
               "в «Калькуляторе стеклопакета».")

    order_no = st.text_input("№ заказа", value=st.session_state.get("steklo_sales_order_no", ""),
                             key="steklo_sales_order_no", placeholder="напр. 002490-3167")
    note = st.text_input("Комментарий к заказу (необязательно)",
                         value=st.session_state.get("steklo_sales_note", ""),
                         key="steklo_sales_note", placeholder="напр. срочно, звонить перед выдачей")

    st.session_state.setdefault("steklo_sales_rows", [])
    rows_store = st.session_state["steklo_sales_rows"]

    # ---------------- Дублировать один из недавних заказов ----------------
    # Частый случай: пришёл заказ, и нужно ещё несколько таких же под другими
    # номерами — набирать состав заново не нужно, дублируем и просто вписываем
    # новый № заказа. Список — из БД (steklo_sales_orders), ЛЮБОЙ статус (и уже
    # импортированные в производство тоже, не только ждущие).
    with st.expander("📜 Последние заказы — дублировать под новым номером"):
        _recent_orders = db.get_recent_steklo_sales_orders(limit=20)
        if not _recent_orders:
            st.caption("Пока нет отправленных заказов.")
        else:
            for _o in _recent_orders:
                oc1, oc2, oc3 = st.columns([3, 3, 1.5])
                _status_badge = "🟢 в очереди" if _o["status"] == "new" else "✅ у производства"
                oc1.write(f"№ **{_o.get('order_no') or '—'}** · {len(_o['items'])} поз. · {_status_badge}")
                oc2.caption(f"{(_o['created_at'] or '')[:16]} · {_o.get('created_by_name') or '—'}"
                            + (f" · «{_o['note']}»" if _o.get('note') else ""))
                oc3.button("🔁 Дублировать", key=f"steklo_dup_{_o['id']}", use_container_width=True,
                          on_click=_steklo_sales_duplicate_cb, args=(_o,))
        if st.session_state.pop("_steklo_sales_dup_done", False):
            st.success("✅ Состав скопирован в позиции ниже — впишите новый № заказа "
                       "и нажмите «Отправить заказ на производство».")

    with st.expander("🛠 Управление заказами стеклопакетов (отмена / замена / производство / Bitrix)",
                     expanded=False):
        _so_rows = db.get_recent_steklo_sales_orders(limit=50)
        if not _so_rows:
            st.caption("Заказов пока нет.")
        else:
            _so_by_id = {r['id']: r for r in _so_rows}
            _so_sel = st.selectbox(
                "Заказ", list(_so_by_id.keys()),
                format_func=lambda i: "№ %s · %s · %s" % (
                    _so_by_id[i].get('order_no') or '—',
                    '✅ у производства' if _so_by_id[i].get('status') == 'imported' else '🟢 в очереди',
                    '❌ отменён' if _so_by_id[i].get('cancelled_at') else 'активен'),
                key="steklo_manage_select")
            _so = _so_by_id[_so_sel]
            st.caption(f"Создан {(_so.get('created_at') or '')[:16]} · "
                       f"{_so.get('note') or '—'} · Bitrix-элемент: "
                       f"{_so.get('bitrix_spa_item_id') or '—'}")
            mc1, mc2, mc3 = st.columns(3)
            with mc1:
                if st.button("❌ Отменить", key=f"steklo_cancel_{_so_sel}", use_container_width=True):
                    db.cancel_steklo_sales_order(_so_sel, st.session_state.user['id'])
                    _order_flash("✅ Заказ отменён")
                    st.rerun()
            with mc2:
                if st.button("🏭 В очередь", key=f"steklo_unprod_{_so_sel}", use_container_width=True,
                             help="Убрать из производства: заказ снова ждёт импорта"):
                    db.reset_steklo_sales_order_production(_so_sel, st.session_state.user['id'])
                    _order_flash("✅ Заказ вернулся в очередь на производство")
                    st.rerun()
            with mc3:
                if st.button("🔗 Отвязать от Bitrix", key=f"steklo_unbx_{_so_sel}", use_container_width=True):
                    db.clear_steklo_sales_order_bitrix(_so_sel)
                    _order_flash("✅ Привязка к элементу Bitrix снята")
                    st.rerun()
            with st.form(f"steklo_replace_{_so_sel}"):
                _new_no = st.text_input("Новый № заказа", value=_so.get('order_no') or '')
                if st.form_submit_button("🔁 Заменить заказом-копией", key=f"steklo_replace_submit_{_so_sel}"):
                    _new_id = db.replace_steklo_sales_order(_so_sel, _new_no, st.session_state.user['id'])
                    if _new_id:
                        _order_flash(f"✅ Создан заказ-замена #{_new_id}")
                        st.rerun()
                    else:
                        st.error("❌ Заказ не найден")


    # ---------------- Конструктор стеклопакета (без цен) ----------------
    with st.container(border=True):
        st.markdown("**🧩 Конструктор стеклопакета**")
        ptype = st.radio("Тип стеклопакета", _STEKLO_PACKET_TYPES, horizontal=True,
                         index=_idx(_STEKLO_PACKET_TYPES,
                                    st.session_state.get("steklo_sc_type", _STEKLO_PACKET_TYPES[0]), 0),
                         key="steklo_sc_type")
        g_opts = _steklo_glass_options(ptype)
        s_opts = _steklo_spacer_options(ptype)
        _triplex_only = ptype == _STEKLO_TRIPLEX_ONLY
        _glass_only = ptype == _STEKLO_GLASS_ONLY
        _no_spacer = _triplex_only or _glass_only

        if st.session_state.get("_steklo_s_prev_type") != ptype:
            for k in [k for k in st.session_state
                      if k.startswith(("steklo_scg_", "steklo_scs_", "steklo_sct_", "steklo_scf_", "steklo_scft_"))]:
                del st.session_state[k]
            if _no_spacer:
                st.session_state["steklo_sc_glasses"] = [g_opts[0]]
                st.session_state["steklo_sc_spacers"] = []
                st.session_state["steklo_sc_tempers"] = [""]
                st.session_state["steklo_sc_facets"] = [False]
                st.session_state["steklo_sc_film_types"] = [_STEKLO_FILM_TYPE_DEFAULT]
            else:
                st.session_state["steklo_sc_glasses"] = [g_opts[0], g_opts[0]]
                st.session_state["steklo_sc_spacers"] = [s_opts[0]]
                st.session_state["steklo_sc_tempers"] = ["", ""]
                st.session_state["steklo_sc_facets"] = [False, False]
                st.session_state["steklo_sc_film_types"] = [_STEKLO_FILM_TYPE_DEFAULT] * 2
            st.session_state["_steklo_s_prev_type"] = ptype

        _g_def = [g_opts[0]] if _no_spacer else [g_opts[0], g_opts[0]]
        glasses = st.session_state.get("steklo_sc_glasses") or _g_def
        spacers = [] if _no_spacer else (st.session_state.get("steklo_sc_spacers") or [s_opts[0]])
        tempers = st.session_state.get("steklo_sc_tempers") or [""] * len(glasses)
        facets = st.session_state.get("steklo_sc_facets") or [False] * len(glasses)
        film_types = st.session_state.get("steklo_sc_film_types") or [_STEKLO_FILM_TYPE_DEFAULT] * len(glasses)
        glasses = [g if g in g_opts else g_opts[0] for g in glasses]
        spacers = [s if s in s_opts else s_opts[0] for s in spacers]
        tempers = (list(tempers) + [""] * len(glasses))[:len(glasses)]
        facets = (list(facets) + [False] * len(glasses))[:len(glasses)]
        film_types = (list(film_types) + [_STEKLO_FILM_TYPE_DEFAULT] * len(glasses))[:len(glasses)]

        st.caption("Триплекс отдельно — одно стекло (3.1.3 / 4.1.4), без рамки."
                   if _triplex_only else
                   ("Стекло отдельно — один лист стекла в размер (4М1 / 5М1 / 6 мм закалённое / с покрытием / зеркало), без рамки."
                    if _glass_only else
                    "Сверху вниз: стекло — дистанция — стекло … У каждого стекла — вид "
                    "закалки (в формуле «(зак)»/«(энергозак)»). Кнопка ниже добавляет "
                    "ещё одну камеру."))
        new_g, new_s, new_t, new_f, new_ft = [], [], [], [], []
        for i in range(len(glasses)):
            gc1, gc2, gc_facet = st.columns([4, 2.5, 1.5])
            with gc1:
                g_i = st.selectbox(f"Стекло {i + 1}", g_opts,
                                   index=_idx(g_opts, glasses[i], 0), key=f"steklo_scg_{i}")
                new_g.append(g_i)
            with gc2:
                if g_i in _STEKLO_PRETEMPERED_GLASSES:
                    st.session_state.pop(f"steklo_sct_{i}", None)
                    kind_i = ""
                    st.caption("Уже закалено")
                else:
                    kind_i = st.selectbox(
                        "Закалка", _STEKLO_TEMPER_KINDS, format_func=lambda k: _STEKLO_TEMPER_LABELS[k],
                        index=_idx(_STEKLO_TEMPER_KINDS, tempers[i], 0), key=f"steklo_sct_{i}")
                new_t.append(kind_i)
            with gc_facet:
                can_facet = _steklo_is_facet_eligible(g_i)
                f_val = facets[i] if i < len(facets) else False
                if can_facet:
                    f_i = st.checkbox("Фацет", value=f_val, key=f"steklo_scf_{i}")
                else:
                    st.checkbox("Фацет", value=False, disabled=True, key=f"steklo_scf_{i}",
                                help="Фацет доступен только для 6 comfort grey и 5М1")
                    f_i = False
                new_f.append(f_i)
            # Закалённый сборный триплекс — плёнка ВСЕГДА глянцевая 0.76мм
            # (решение пользователя 2026-10-06: «0,76 плёнка используется в
            # закалке, в обычном триплексе может быть выбран как доп опция») —
            # выбор недоступен; свободный выбор — только когда НЕ закалено.
            if _steklo_is_assembled_triplex(g_i) and kind_i:
                st.session_state.pop(f"steklo_scft_{i}", None)
                new_ft.append(_STEKLO_FILM_TYPE_DEFAULT)
                st.caption(f"Плёнка триплекса «{g_i}»: "
                           f"**{_STEKLO_FILM_TYPES[_STEKLO_FILM_TYPE_DEFAULT]['label']}** "
                           "— глянцевая, фиксированно для закалённого триплекса.")
            elif _steklo_is_assembled_triplex(g_i):
                ft_opts = list(_STEKLO_FILM_TYPES.keys())
                new_ft.append(st.selectbox(
                    f"Плёнка триплекса «{g_i}»", ft_opts,
                    format_func=lambda k: _STEKLO_FILM_TYPES[k]["label"],
                    index=_idx(ft_opts, film_types[i], 0), key=f"steklo_scft_{i}"))
            else:
                st.session_state.pop(f"steklo_scft_{i}", None)
                new_ft.append(_STEKLO_FILM_TYPE_DEFAULT)
            if i < len(spacers):
                new_s.append(st.selectbox(f"↕ Дистанция {i + 1}", s_opts,
                                          index=_idx(s_opts, spacers[i], 0), key=f"steklo_scs_{i}"))
        st.session_state["steklo_sc_glasses"] = new_g
        st.session_state["steklo_sc_spacers"] = new_s
        st.session_state["steklo_sc_tempers"] = new_t
        st.session_state["steklo_sc_facets"] = new_f
        st.session_state["steklo_sc_film_types"] = new_ft

        bc1, bc2 = st.columns(2)
        with bc1:
            if not _no_spacer and st.button("➕ Добавить камеру", key="steklo_s_add_cam",
                                               use_container_width=True):
                st.session_state["steklo_sc_glasses"] = new_g + [g_opts[0]]
                st.session_state["steklo_sc_spacers"] = new_s + [s_opts[0]]
                st.session_state["steklo_sc_tempers"] = new_t + [""]
                st.session_state["steklo_sc_facets"] = new_f + [False]
                st.session_state["steklo_sc_film_types"] = new_ft + [_STEKLO_FILM_TYPE_DEFAULT]
                st.rerun()
        with bc2:
            if not _no_spacer and len(new_g) > 2 and st.button(
                    "➖ Убрать последнюю камеру", key="steklo_s_del_cam",
                    use_container_width=True):
                st.session_state.pop(f"steklo_scg_{len(new_g) - 1}", None)
                st.session_state.pop(f"steklo_scs_{len(new_s) - 1}", None)
                st.session_state.pop(f"steklo_sct_{len(new_g) - 1}", None)
                st.session_state.pop(f"steklo_scf_{len(new_g) - 1}", None)
                st.session_state.pop(f"steklo_scft_{len(new_g) - 1}", None)
                st.session_state["steklo_sc_glasses"] = new_g[:-1]
                st.session_state["steklo_sc_spacers"] = new_s[:-1]
                st.session_state["steklo_sc_tempers"] = new_t[:-1]
                st.session_state["steklo_sc_facets"] = new_f[:-1]
                st.session_state["steklo_sc_film_types"] = new_ft[:-1]
                st.rerun()

        if ptype == "Противопожарный":
            _sgel_opts = list(_STEKLO_FIRE_GELS.keys())
            _scur_gel = _steklo_normalize_fire_gel(st.session_state.get("steklo_sc_gel_type"))
            _s_selected_gel = st.selectbox(
                "Марка противопожарного геля", _sgel_opts,
                format_func=lambda k: _STEKLO_FIRE_GELS[k]["label"],
                index=_idx(_sgel_opts, _scur_gel, 0),
                key="steklo_sc_gel_type",
            )
        else:
            _s_selected_gel = None

        built = _steklo_build_filling(ptype, new_g, new_s, new_t, facets=new_f, gel_type=_s_selected_gel)
        built["facets"] = list(new_f)
        built["film_types"] = list(new_ft)
        built["gel_type"] = _s_selected_gel
        st.session_state["_steklo_s_built"] = built
        st.markdown(f"**Формула:** `{built['formula']}`  ·  толщина **{built['thickness_mm']} мм**  ·  "
                    + ("⚠️ нестандарт" if built["nonstd"] else "стандарт"))

        st.divider()
        st.markdown("**Габариты и количество** _(№ позиции — автоматически)_")
        d1, d2, d3 = st.columns(3)
        with d1:
            st.number_input("Высота, мм", 0, 6000, value=0, step=10, key="steklo_sf_h")
        with d2:
            st.number_input("Ширина, мм", 0, 6000, value=0, step=10, key="steklo_sf_w")
        with d3:
            st.number_input("Кол-во", 1, 9999, value=1, step=1, key="steklo_sf_q")
        st.button("➕ Добавить в заказ", key="steklo_s_add_row", type="primary",
                  on_click=_steklo_sales_add_row_cb)
        if st.session_state.pop("_steklo_s_add_warn", False):
            st.warning("Укажите высоту, ширину и количество (> 0).")

    _sent = st.session_state.pop("_steklo_sales_sent_info", None)
    if _sent:
        st.success(f"✅ Заказ № {_sent['order_no']} отправлен на производство "
                   f"({_sent['items']} поз., {_sent['area']} м²)")
        if _sent.get("bitrix"):
            kind, msg = _sent["bitrix"]
            if kind == "ok":
                st.caption("🔔 Уведомление в чат Bitrix24 отправлено.")
            else:
                st.warning(f"Уведомление в чат Bitrix24 не отправлено (заказ всё равно сохранён): {msg}")
        if _sent.get("spa"):
            kind, val = _sent["spa"]
            if kind == "ok":
                spa_msg = f"📇 Элемент в смарт-процессе Bitrix24 создан (id {val['item_id']})."
                if val.get("file_attached"):
                    spa_msg += " Файл-страховка заказа приложен к нему — можно восстановить оттуда."
                elif val.get("file_error"):
                    spa_msg += f" ⚠️ Файл-страховка не приложился: {val['file_error']}"
                st.caption(spa_msg)
            else:
                st.warning(f"Элемент в смарт-процессе Bitrix24 не создан (заказ всё равно сохранён): {val}")
        if _sent.get("backup_path"):
            with open(_sent["backup_path"], "rb") as f:
                st.download_button(
                    "💾 Скачать файл-страховку заказа (.json)", data=f.read(),
                    file_name=os.path.basename(_sent["backup_path"]),
                    mime="application/json", key="steklo_sales_backup_dl")

    if not rows_store:
        st.info("Соберите стеклопакет, задайте габариты и количество, нажмите «Добавить в заказ».")
        return

    st.markdown("**Позиции заказа**")
    total_area = 0.0
    for i, r in enumerate(list(rows_store)):
        area = round(r["height_mm"] / 1000 * r["width_mm"] / 1000 * r["qty"], 2)
        total_area += area
        c1, c2, c3, c4 = st.columns([1, 4, 3, 1])
        c1.write(f"поз. {i + 1}")
        c2.write(f"`{r['filling']}`" + ("  ⚠️" if r["nonstd"] else ""))
        c3.write(f"{r['height_mm']}×{r['width_mm']} мм × {r['qty']} шт = {area} м²")
        if c4.button("🗑", key=f"steklo_s_delr_{i}"):
            rows_store.pop(i)
            st.rerun()
    st.markdown(f"**Итого:** {len(rows_store)} поз., {round(total_area, 2)} м²")

    st.button("📤 Отправить заказ на производство", type="primary",
             use_container_width=True, key="steklo_sales_send",
             on_click=_steklo_sales_send_cb)


# ============================================================================
# ИНСТРУКЦИЯ
# ============================================================================
def instruction_page():
    if not db.get_user_company_access(st.session_state.user['id'], 'entrance_interior'):
        st.error("Раздел доступен только сотрудникам компании входных и межкомнатных дверей")
        return
    st.title("📖 Инструкция")

    tab_basics, tab_process, tab_pp, tab_metal, tab_interior, tab_docs = st.tabs([
        "🧩 Основы", "🏭 Процесс работы", "🧯 Противопожарные", "🚪 Входные", "🚪 Межкомнатные",
        "📄 КП и документы",
    ])

    with tab_basics:
        st.markdown("""
Этот раздел — для тех, кто раньше с дверями не работал. Объясняет базовые термины простыми
словами, без цифр и наценок (те — в соседних вкладках, по каждому типу двери отдельно).

### Из чего состоит дверь

- **Коробка (короб)** — рама, которая крепится в проём стены; дверь навешивается на неё. Не
  путать с картонной упаковкой — «короб» тут означает именно раму.
- **Полотно** — само подвижное дверное полотно (то, что открывается-закрывается). «Однопольная»
  дверь — одно полотно, «двупольная» (она же «двухстворчатая», в тексте иногда «2-пол.») — два
  полотна в одной коробке, обычно одно рабочее (открывается постоянно) и одно пассивное реже
  используемое.
- **Наличник** — декоративная планка поверх коробки со стороны стены, закрывает технологический
  зазор между коробкой и проёмом (у входных и межкомнатных дверей).
- **Добор** — планка, которая «добирает» глубину, если стена толще стандартной коробки (коробка
  сама не рассчитана на любую толщину стены — добор компенсирует разницу).
- **Порог** — нижняя горизонтальная часть коробки, дверь на неё опирается снизу.
- **Погонаж** — общее название для всех «мерных» деталей, которые продаются не поштучно под
  конкретную дверь, а отрезком нужной длины: сам наличник, добор, плинтус, разные планки.
  Считаются в штуках/метрах, а не «входит в цену двери».
- **Фурнитура** — всё навесное «железо»: замок, ручка, петли, ограничитель, задвижка и т.п.
- **Открывание (сторона/направление)** — «право/лево» — с какой стороны навешены петли, если
  встать лицом к двери со стороны открывания; «наружное/внутреннее» — куда полотно распахивается
  относительно проёма.

### Общие термины КП и процесса

- **Опт VIP** — оптовая цена, по которой сама компания закупает готовую линейку у производителя
  (актуально для межкомнатных); клиенту в КП идёт эта цена + наценка компании — не одно и то же.
- **Нестандарт** — заказ вне стандартных размеров/комплектаций из прайса; калькулятор цену не
  считает сам, уходит на индивидуальный просчёт технологу.
- **КП (коммерческое предложение)** — документ с ценой для клиента, формируется в приложении и
  отправляется клиенту на согласование.
- **Наряд-заказ** — производственное задание цеху (что и как раскроить/собрать) по утверждённому
  КП. **Паспорт изделия** — сопроводительный документ на конкретную дверь.
- **БДК / НГ ГРУПП** — два разных юрлица группы компаний: БДК делает входные и межкомнатные,
  НГ ГРУПП — противопожарные; у каждого свой шаблон КП, печатная форма разделяется автоматически.

### Термины по типам дверей

**Противопожарные (ПП)**
- **EI 15–90 / EIS / EISW** — класс огнестойкости: число — сколько минут дверь держит огонь и
  жар (EI 60 = 60 минут); S — держит ещё и дым; W — держит излучение тепла. Чем выше требования
  заказчика (по нормам пожарной безопасности объекта), тем выше класс нужен.
- **Сувальдный / цилиндровый замок** — два разных типа механизма замка: сувальдный работает на
  плоском фигурном ключе с зубцами (внутри — набор пластин-«сувальд»), цилиндровый — на круглой
  вставке-личинке. Разные бренды и цены, взаимозаменяемо не всегда.
- **Фрамуга** — дополнительная секция НАД дверным полотном (глухая, остеклённая или с решёткой) —
  увеличивает высоту проёма сверх стандартной высоты двери.
- **Терморасширяющаяся лента** — материал по контуру притвора, который при нагреве в пожаре
  сильно увеличивается в объёме и перекрывает щель между полотном и коробкой, не давая огню/дыму
  пройти дальше.
- **Муар / шагрень** — тип текстуры порошковой покраски (визуальный эффект поверхности), не
  цвет — цвет выбирается отдельно (RAL).

**Входные**
- **Контурность (2х-/3х-контурная)** — сколько замкнутых контуров уплотнителя идёт по периметру
  притвора; больше контуров — лучше теплоизоляция и звукоизоляция.
- **Терморазрыв / Термолюкс** — конструкции с разрывом теплового мостика (металл снаружи и
  внутри физически не соприкасается напрямую) — для холодных тамбуров/улицы; Термолюкс —
  филёнчатый премиум-вариант поверх той же идеи.
- **ЦМ (цилиндровый механизм)** — сердцевина замка, которая проворачивается ключом; отдельная
  позиция фурнитуры, продаётся и меняется независимо от корпуса замка.
- **Броня / накладка** — защитная пластина вокруг замочной скважины со стороны улицы: броня —
  толще и прочнее (защита от высверливания), накладка — более лёгкий декоративный вариант.
- **Антивандальная рамка** — усиленная окантовка (обычно вокруг глазка/декоративных элементов),
  защищает от повреждения снаружи.

**Межкомнатные**
- **Серия** — линейка моделей одного прайса/производителя (например «С», «А», «М») — у каждой
  серии свой набор моделей, цветов и цены на погонаж; внутри серии цены единые, между сериями —
  разные.
- **Остекление** — стеклянная вставка в полотне; выбирается тип/цвет стекла отдельно от самой
  модели двери.
- **Декор / плёнка (ПВХ, ПЭТ, ПП)** — отделочное покрытие МДФ-деталей (полотна, короба,
  наличника); три разных материала плёнки с разным набором доступных цветов и ценой — не всегда
  взаимозаменяемы (некоторые серии продаются только с одним типом плёнки).

Дальше — по каждому типу двери подробно, с конкретными наценками и тем, как это выглядит в
калькуляторе.
""")

    with tab_process:
        st.markdown("""
### Заказ — центр всего процесса

Всё начинается и заканчивается на **доске заказов** («🏠 Доска заказов» — теперь домашняя
страница). Заказ = клиент + ТЗ + комментарий; всё остальное (КП, наряды, паспорта) привязывается
к нему автоматически.

```
1. Доска заказов → «+ Новый заказ» → выбрать/создать клиента, название, ТЗ (файл)
2. Открыть заказ → в шапке — клиент, ТЗ, стадия и кнопки; «🕓 История» свёрнута по умолчанию
   (смена стадий, КП, сгенерированные документы — хронологически, разворачивается по клику).
   Ниже — переключатель разделов «📄 КП / 🚪 Калькулятор / 🏭 Производство»: показывает только
   один раздел за раз (не листать всё подряд), выбор сохраняется, пока не переключить вручную:
     • 📄 КП — единое КП заказа (если КП ещё нет — черновик создаётся автоматически)
     • 🚪 Калькулятор — та же тройка калькуляторов (Противопожарная / Входная / Межкомнатная),
       что и в общем меню, только результат сразу добавляется в КП ЭТОГО заказа
     • 🏭 Производство — наряд-заказ и паспорт (пока только для позиций ПП)
3. «→ Следующая стадия» на карточке или на странице заказа продвигает заказ по цепочке:
   Новый → КП отправлено → Утверждено → В производстве → Готово → Отгружено
   («Отменить» — отдельная ветка в любой момент, не часть основной цепочки)
4. Наряд-заказ и паспорт открываются начиная со стадии «Утверждено» (для позиций ПП)
```

### Интеграция с Bitrix24 (если подключена в «📖 Справочник → Bitrix24»)

- **Заказ создаётся автоматически**, когда сделка в Bitrix переходит в стадию «Просчёт» —
  проверяется при каждом заходе на доску заказов (не чаще, чем раз в несколько минут) и вручную
  кнопкой «🔄 Обновить из Bitrix» (там же — разбор по каждой сделке: создан заказ / уже привязана
  / пропущена из-за отсутствия компании в сделке).
- **«📤 Отправить в Bitrix»** — кнопка в шапке заказа (видна, только если заказ связан со
  сделкой): отправляет в сделку текущую сумму и все сгенерированные документы заказа. Если КП
  ещё не сформировано в Excel — при нажатии оно соберётся и сохранится автоматически, отдельно
  жать «Сформировать КП» не нужно.
- Синхронизация **однонаправленная**: стадия/данные в Bitrix определяют создание заказа у нас;
  смена стадии заказа здесь обратно в Bitrix не толкается.

**Если считать не через заказ, а напрямую** — калькуляторы и страница «📄 Коммерческое
предложение» по-прежнему доступны отдельными пунктами меню; в этом случае КП сохраняется без
привязки к заказу (можно привязать позже, открыв нужный заказ).

**👥 Клиенты** и **📋 История расчётов** — отдельные пункты меню («Документы»/«Справка»).
«Клиенты» — карточки контрагентов (телефон/почта/КП/заказы одним списком) вместо старого
свободного текстового поля «Заказчик». «История расчётов» — все посчитанные позиции (не только
добавленные в КП), можно вернуться к расчёту, скачать спецификацию или добавить в КП прямо
оттуда.

### Что можно делать с готовой позицией в КП

- **✏️ Редактировать** — раскрывает нужный калькулятор ПРЯМО ПОД этой строкой (с текущими
  параметрами) — не уходя со страницы КП/заказа; пересчитать и нажать «💾 Сохранить изменения в
  позиции» внутри раскрывшегося блока, либо «✖ Закрыть редактор», если передумали.
- **Своё название** — под каждой позицией есть поле «Своё название»: если оставить пустым,
  используется автоназвание по параметрам, если вписать — оно и покажется в КП/печатной форме.
- **📋 Состав позиции** — раскрывающийся блок под каждой позицией, показывает полную разбивку
  себестоимости по статьям (то же самое, что «Структура себестоимости» на странице калькулятора).
- **🗑 Удалить** — убрать позицию из текущего черновика.
- **Доп. услуги** (логистика, монтаж) и **скидка на позицию/на всё КП** — ниже таблицы позиций.
""")

    with tab_pp:
        st.markdown("""
### Основные принципы расчёта

**1. Размеры указываются по коробке** — ширина и высота двери вводятся по коробке, а не по
проёму; размер полотна считается автоматически.

**2. Технический зазор для стекла (+30мм)** — вводите **видимый** размер стекла (например,
300×400мм), система сама добавляет 30мм к ширине и 30мм к высоте под тех. зазор.
Пример: видимое 300×400мм → для заказа 330×430мм.

**3. Надбавки за металл**
- 1.2мм — базовая комплектация (без надбавки)
- 1.4мм — +1500₽ (1-пол.) / +2000₽ (2-пол.) / +3200₽ (2-пол. >1500мм)
- 1.5мм — +2000₽ (1-пол.) / +2500₽ (2-пол.) / +3000₽ (2-пол. >1500мм)

**4. Внутреннее открывание** — сложнее в изготовлении: +300₽ (1-пол.) / +500₽ (2-пол.)

**5. Покраска**
- RAL классик K7 (шагрень) — без наценки
- RAL нестандарт — +3% к стоимости краски
- Муар — +3% (требует идеальной зачистки)
- Матовый — +10%
- Разные цвета полотно/короб — +2500₽ (1-пол.) / +3500₽ (2-пол.)

**6. Фрамуги**
- Глухая до 0.6м² — 7100₽ за штуку; глухая нестандарт — 7100₽/м²
- Со стеклом — 7100₽/м² + стоимость стекла
- С вент. решёткой — 15500₽/м²

**7. Доборы** (₽ за 1мм ширины): 1-пол. без цинка — 25, 1-пол. оцинк. — 45,
2-пол. без цинка — 30, 2-пол. оцинк. — 55, нестандарт — +10

**8. Доп. позиции** — кнопка «➕ Добавить доп. позицию» (ограничители, стопоры и т.п., которых
нет отдельным полем) — своё название/цена/количество, можно добавить сколько угодно. Если позиция
уже когда-то заводилась в постоянный каталог (админ — «📖 Справочник → ПП») — можно выбрать её
«Из каталога» одним кликом, не вводя название/цену заново.

**9. Толщина металла — фиксированный список**: 0.8 / 1.0 / 1.2 / 1.4 / 1.5 / 1.8мм (свободный
ввод убран, только эти значения — так и в реальном прокате).

**10. Вес изделия** — считается автоматически (кг по площади готовой двери с коробкой) и
показывается в карточке результата и в скачиваемой спецификации; сейчас есть данные только для
1.2мм (23.84 кг/м²) и 1.4мм (28 кг/м²) — при остальных толщинах будет «нет данных». Для
однолистовой технической двери вес не считается вообще (не тот класс изделия).

### Советы

- «Быстрый выбор из прайса» заполнит тип/полотна/размер — остальное донастраивается как обычно.
- База «полотна» справа — расчёт калькулятора или цена по прайсу, допы добавляются сверху в
  любом случае.
- Трудозатраты и накладные можно поправить под конкретный просчёт прямо на странице.
""")

    with tab_metal:
        st.markdown("""
### Основные принципы расчёта

**1. Типы двери** — 2х-контурная, 3х-контурная, Терморазрыв (2/3/4 контура уплотнителя на
выбор), Термолюкс (филёнчатая, премиум).

**2. Себестоимость металла считается реальным раскроем, не поштучно** — сколько листов уходит
на партию берётся из настоящих чертежей/накладных поставщика (соотношение «N дверей на лист»
для полотна/короба/мелких деталей), а не суммой площади деталей на одну дверь. Для 2к это
сверено с реальными счетами и подтверждено с точностью до 0.3%; для 3к/терморазрыва/термолюкса
— по чертежам раскроя (термо дополнительно сверено реальным счётом).

**3. Сторона открывания (лево/право)** — не влияет на цену, нужна для схемы и производства.

**4. Открывание наружное/внутреннее** — внутреннее открывание даёт **+105₽ к сварке**,
не зависит от типа двери/конструкции.

**5. Фурнитура замка — выбирается по отделке**: ручка, поворотник (опционально), задвижка
(опционально). «Чёрный» вариант — подтверждённая актуальная цена, «сатин»/«хром» — черновые цены
из старого прайса, уточняются.

**6. Броня/накладка — отдельно на наружную и внутреннюю сторону**, независимо друг от друга (не
общая пара на дверь) — можно поставить броню снаружи и накладку изнутри, или только с одной
стороны.

**7. Цилиндровый механизм (ЦМ) — выбирается отдельным списком**, свой у основного замка и у
второго (если есть) — раньше был фиксированный набор, теперь это реальный выбор с ценой; при
встроенном в ЦМ поворотнике/вставке они не считаются повторно как отдельная опция.

**8. Второй (дополнительный) замок** — чекбокс «Добавить второй (дополнительный) замок — по
выбору заказчика»: у него свой независимый набор (механизм/бренд/ЦМ/броня-накладка), не копия
основного.

**9. МДФ обшивка — плотность и толщина настраиваются РАЗДЕЛЬНО для наружной и внутренней панели**
(не одна на всю дверь): 3 варианта плотности — средняя (стандарт), высокая (F, без 12мм),
ламинированная белая (FM, только 22мм).

**10. Наружная МДФ-панель — произвольная форма**: вместо одной сплошной панели можно нарисовать
секции прямо на холсте (кнопка переключения «многоугольник»/«прямоугольник» над полем рисования)
— раскрой/расход плёнки считается по нарисованным секциям автоматически.

**11. Наличники из МДФ — независимая опция**, доступна всегда (не только вместе с наружной
МДФ-панелью): 1 верхний + 2 боковых, своя плёнка/толщина (10/12/22мм)/ширина, опционально
Г-образный профиль. Если наружная панель уже того же цвета плёнки — часть наличников едет
бесплатно на её прессе, калькулятор считает это сам. **Фальшфрамуга** (накладка на стену над
дверью) — отдельный доп., своя ширина/высота, доступна после выбора плёнки наружной панели.

**12. Противопожарный вариант EI 30** — отдельный чекбокс, добавляет контур терморасширяющейся
ленты по периметру (доступен для любого типа двери, не только Термо).

**13. Двухпольные (2-створчатые) двери** — сталь/гибка считаются отдельно по каждой створке;
у второй створки свои шпингалеты и петли.

**14. Партия для раскроя** — количество одинаковых дверей влияет только на количество листов
металла (см. п.2), на остальные статьи — нет.

**15. Доп. позиции** — кнопка «➕ Добавить доп. позицию», как и в остальных калькуляторах; для
категории «Прочее» доступен быстрый выбор «Из каталога» — постоянного списка нестандартной
фурнитуры (заводится через «📖 Справочник → Входные» админом, дальше видна всем менеджерам).

### Советы

- Раздел «📊 Раскрой металла по группам толщины» на странице расчёта показывает, сколько именно
  листов и на что уходит — полезно сверять при нестандартных размерах.
- Ошибки вида «деталь не помещается на максимальный лист» — реальное физическое ограничение
  (1250×3000мм), не настройка на глаз.
- Названия отдельных позиций фурнитуры (напр. конкретная модель ручки) может переименовать
  админ через Справочник — если название на экране непривычное, это не ошибка, кто-то обновил
  подпись под реальный артикул.
""")

    with tab_interior:
        st.markdown("""
### Основные принципы расчёта

Межкомнатные двери не считаются «с нуля» из материалов — цена берётся из прайса производителя
на готовую линейку (опт VIP) конкретной серии, к ней добавляются допы (размер, цвет/остекление,
фурнитура, погонаж).

**1. Модель** — ищете в прайсе серии подходящую под ТЗ модель. Если подходящей нет — это
нестандарт, уходит на индивидуальный просчёт технологу (в прайсе так и помечено).

**2. Погонаж (коробка/добор/наличник и т.п.) — свёрнутый блок «📦 Погонаж»**, заголовок
показывает, сколько позиций уже выбрано. Количество вводится **на одну дверь** и принимает
**дробные значения** (шаг 0.5): реальный расход на дверь часто дробный (например, 2.5 коробки
или добора, 5 наличников на дверь — это не ошибка округления, а нормальный расход с учётом того,
как режутся стандартные заготовки). Коэффициенты для разных серий/размеров не унифицированы —
вписывайте то, что нужно именно под эту модель.

**3. Универсальная фурнитура (Ajax)** — ограничитель, петли (0/2/3/4 шт), ручка, защёлка —
доступны для ЛЮБОЙ серии, отдельным блоком под погонажем.

**4. Партия считается на КОЛИЧЕСТВО в самом КП** — калькулятор считает себестоимость и погонаж
на одну дверь; при добавлении в КП умножение на количество дверей в позиции происходит там же,
где и у остальных калькуляторов.

**5. Доп. позиции** — кнопка «➕ Добавить доп. позицию», как и в остальных калькуляторах; для
уже заведённой в постоянный каталог фурнитуры (админ — «📖 Справочник → Межкомнатка») доступен
быстрый выбор «Из каталога».

**6. Режим «📦 Только погонаж» — отдельная позиция КП БЕЗ полотна.** Переключатель режима вверху
страницы («🚪 Дверь» / «📦 Только погонаж»). Нужен для случаев, когда клиент заказывает полотна
и погонаж отдельно (иногда в разных цветах) — выбираете серию (определяет прайс погонажа),
цветовую группу (если у серии она есть), сам погонаж и цвет плёнки (список тот же, что и у
полотна этой серии — влияет только на то, какую плёнку резать, на цену не влияет), и добавляете
как самостоятельную строку в КП.

**7. «📐 Себестоимость по материалам (справочно)»** — сворачиваемый блок под результатом расчёта,
показывает разбор «от сырья» (МДФ/плёнка/клей/фурнитура) для моделей, у которых есть такой
разбор. **Не влияет на цену в КП** — только для внутренней проверки маржи, только стандартные
размеры (600/700/800/900×2000мм).

### Совет

Фото моделей в подборе — те же, что в прайсах серий (извлечены оттуда автоматически). Если фото
нет — значит для этой серии его не было в исходном прайсе (например, Н-1, где нет отдельных
«моделей», комплект собирается из деталей).
""")

    with tab_docs:
        st.markdown("""
### Печатная форма КП — разделяется по компании

Одно КП в базе может содержать и противопожарные, и входные/межкомнатные позиции одновременно —
но печатная форма всегда разбивается на **два отдельных файла**, потому что это два разных
юрлица со своими шаблонами и реквизитами:
- **НГ ГРУПП** — позиции ПП (шаблон-образец реального документа).
- **БДК** — входные и межкомнатные позиции. Печатная форма расписывает каждую позицию **по
  составу** (полотно, коробка, наличник, фурнитура и т.п. — отдельными строками с ценой за
  единицу и количеством), а не одной общей строкой — так же, как в реальных КП компании.
  Позиция «Только погонаж» (без полотна) в этом же файле показывается как обычная строка
  БДК-документа, только без «шапочной» строки-двери — сразу построчный состав погонажа.

При нажатии «📥 Сформировать КП (Excel)» формируются оба файла сразу, если в КП есть позиции
обеих компаний.

### Наряд-заказ и паспорт изделия

Сейчас поддерживают **только позиции ПП** — у входных/межкомнатных пока нет своей формы наряда/
паспорта. Доступны:
- со страницы заказа (вкладки «🏭 Наряды»/«📘 Паспорт», начиная со стадии «Утверждено»);
- отдельными пунктами меню — можно выбрать источник («Из текущего расчёта», «Из истории
  расчётов», «Из заказа»).

Наряд можно сформировать пакетно на все позиции ПП заказа сразу (ZIP-архив); паспорт — по одной
позиции за раз.

### Реестр шильд

Номер шильды (идёт в паспорт изделия) теперь ведётся в общем реестре — «🏭 Производство» →
«🏷 Реестр шильд». **У каждого типа сертификата — своя независимая последовательность номеров**
(El — EI60, ElS — EIS60, EIWS, Люк): номер 5 у El и номер 5 у ElS — это два разных, ничем не
связанных номера, как и было устроено исторически (проверено на реальном архиве шильд). **У
технических дверей нумерации шильд нет вообще** — поле «Заводской №» у них обычное свободное,
в реестр не попадает. Для El/ElS в форме паспорта поле само подставляет следующий свободный
номер СВОЕГО типа (можно вписать другой вручную) — при формировании паспорта номер сохраняется
в реестр автоматически. Для дверей/люков, которые считались НЕ через это приложение («мимо
калькулятора») — на той же странице «🏷 Реестр шильд» есть ручная выдача номера (тип
сертификата выбирается там же, с комментарием, без заказа/КП). Полный список — кто/
когда/для чего получил номер — там же, с поиском.

### История

На странице заказа — реальная хронология: смена стадий (с датой и тем, кто менял), создание КП
со статусом и суммой, факт генерации каждого документа. Для заказов, созданных до появления этой
таблицы, история стадий начнётся только с первой смены стадии после обновления — задним числом
она не восстанавливается.
""")


KNOWLEDGE_BASE_FILES = {
    'pp': os.path.join("Документы", "Регламенты", "Технологический регламент производства противопожарных дверей.docx"),
    'metal': os.path.join("Документы", "Регламенты", "Технологический регламент производства металлических дверей V2.docx"),
    'interior': os.path.join("Документы", "Регламенты", "Технологический регламент производства межкомнатных дверей V2.docx"),
}


def _kb_download_button(kind, label):
    path = KNOWLEDGE_BASE_FILES[kind]
    if os.path.exists(path):
        with open(path, 'rb') as f:
            st.download_button(f"📎 Скачать оригинал ({label})", data=f.read(),
                                file_name=os.path.basename(path), key=f"kb_dl_{kind}")
    else:
        st.caption(f"⚠️ Файл регламента не найден: {path}")


def knowledge_base_page():
    if not db.get_user_company_access(st.session_state.user['id'], 'entrance_interior'):
        st.error("Раздел доступен только сотрудникам компании входных и межкомнатных дверей")
        return
    st.title("📚 База знаний")
    st.caption("Технологические регламенты производства — как физически делается дверь на "
               "производстве (не путать с «Инструкцией», там про то, как считать цену).")

    tab_pp, tab_metal, tab_interior = st.tabs(["🧯 Противопожарные", "🚪 Металлические (входные)", "🚪 Межкомнатные"])

    with tab_pp:
        st.markdown("""
Регламент описывает полный цикл изготовления противопожарных и технических металлических
дверей — единые конструктивные стандарты и требования к огнестойкости (сертификация EI, EIS,
EISW).

### 1. Стандарты качества и конструктивная база
- **Управление качеством** — работает Претензионная комиссия (начальник производства, конструктор,
  менеджер по претензиям) для анализа рекламаций и недопущения системного брака.
- **Толщина полотна** — все полотна (ПП и технические) стандартизированы до **63 мм**.
- **Уплотнение** — в базовой комплектации всегда 2 контура (на полотне и коробке).
- **Усиление** — во все двери обязательно вваривается закладной гнутый профиль под доводчик
  (толщина металла в узле 1.8–3 мм).
- **Ответная планка** — утопленная планка из нержавеющей стали (0.7 мм) в ригельной части,
  защищает ЛКП коробки от повреждений язычком замка.

### 2. Специфика противопожарного исполнения
- **Наполнитель** — базальтовая минеральная плита 125 кг/м³ (в технических — 90 кг/м³).
- **Герметизация притвора** — терморасширяющаяся лента по периметру; при нагреве увеличивается
  в объёме до 7–8 мм, перекрывая технологический зазор в 5 мм.
- **Утопленная фурнитура** — замки и торцевые задвижки строго в одной плоскости с профилем,
  выступающие части недопустимы (мешают ленте).
- **Остекление** — противопожарные стеклопакеты БДК с кристаллизующимся термогелем.

### 3. Технологический маршрут
""")
        st.dataframe(pd.DataFrame([
            {'Этап': '1. Раскрой металла', 'Описание': 'Листовая и рулонная сталь; оцинкованная — для агрессивных сред. Рулоны 1500мм — под нестандартно широкие створки (свет до 1130мм).'},
            {'Этап': '2. Сварка и сборка', 'Описание': 'Сборка закрытых (утеплённых) коробок и полотен. Лазерная сварка — для оцинкованного металла. Посты с аспирацией.'},
            {'Этап': '3. Подготовка узлов под монтаж', 'Описание': 'Монтажные пластины на вытяжных заклёпках, лазерные вырезы под крепёж доборов. Скрытые петли/180° — асимметричное расширение коробки.'},
            {'Этап': '4. Утепление и замковая группа', 'Описание': 'Закладка минплиты 125 кг/м³. Врезка утопленного ПП-замка, огнестойких ручек. Антипаника накладная/врезная (врезная — тяги).'},
            {'Этап': '5. Спецэлементы', 'Описание': 'Вклейка противопожарных картриджей, установка фрамуг (глухих/остеклённых, высота от 60мм), отбойники из нержавейки на низ полотна.'},
            {'Этап': '6. Финальный контроль (ОТК)', 'Описание': 'Сертификационные бирки (EI 15-90, EIS, EISW), зазоры строго 5мм, качество утопленной фурнитуры. Скрытые навесы — регулировка на заводе до упаковки.'},
        ]), use_container_width=True, hide_index=True)
        _kb_download_button('pp', 'ПП')

    with tab_metal:
        st.markdown("""
Полный производственный цикл входных металлических дверей — от планирования расхода сырья до
упаковки. Включает стандарты входного контроля, управления браком и ТО.

**Нормативы производительности сборки/упаковки:** стандартные двери (одно-/двухсторонние) —
**96 шт./смену**; двери с терморазрывом — **64 шт./смену**.

### Управление качеством и процессами
""")
        st.dataframe(pd.DataFrame([
            {'Процесс': 'Входной контроль сырья (ВК)', 'Регламент': 'Проверка рулонной стали (допуски по толщине), качества МДФ, клея и фурнитуры до поступления на линию.'},
            {'Процесс': 'Сквозное штрихкодирование', 'Регламент': 'Штрихкод наряду на этапе лазерной резки, сканирование на каждом этапе (гибка, сварка, ОТК) — контроль такта выпуска.'},
            {'Процесс': 'Управление браком', 'Регламент': 'Дефектные детали — в «Изолятор брака», акт дефектовки для выявления корневой причины.'},
            {'Процесс': 'Техобслуживание (ТО)', 'Регламент': 'Калибровка панелегибов, проверка оптики лазеров, чистка сварочных постов по картам ТО.'},
        ]), use_container_width=True, hide_index=True)
        st.markdown("### Поэтапный процесс")
        st.dataframe(pd.DataFrame([
            {'Этап': '0. Планирование и резка рулонов', 'Оборудование/документы': 'ЛППР Ruscana Engineering, Плановый расход металла (раскрой до 1250мм, сверка остатков)'},
            {'Этап': '1. Лазерная резка', 'Оборудование/документы': 'Оптоволоконные лазеры, Маршрутный лист (листы до 3м, штрихкод)'},
            {'Этап': '2. Пробивная штамповка', 'Оборудование/документы': 'Prima Power Punch Sharp, Наряд-заказ (рёбра жёсткости, отверстия, микроперемычки)'},
            {'Этап': '3. Гибка коробок', 'Оборудование/документы': 'Листогибочные прессы с ЧПУ'},
            {'Этап': '4. Гибка полотен', 'Оборудование/документы': 'Панелегиб Prima Power BCe Smart (нестандарт до 3м — только ручные прессы)'},
            {'Этап': '5. Склад и логистика', 'Оборудование/документы': 'Консольные стеллажи, бирки партий'},
            {'Этап': '6-8. Сварка и сборка', 'Оборудование/документы': 'Свармастер М10, MIG/MAG (обварка швов, усилители под замок, выставление зазоров)'},
            {'Этап': '9-10. Покраска и полимеризация', 'Оборудование/документы': 'Камера напыления, термопечь 180-200°C, задание на окраску (RAL)'},
            {'Этап': '11. Утепление и прессование', 'Оборудование/документы': 'ЧПУ-фрезер, гидропресс (полиуретановый клей, фрезерованный пенопласт)'},
            {'Этап': '12-14. Установка МДФ-панелей', 'Оборудование/документы': 'Роликовые столы (пластиковые профили с пробкой — под терморазрыв)'},
            {'Этап': '15-16. Фурнитура и ОТК', 'Оборудование/документы': 'Стенды фиксации, терминал, стикер ОТК'},
            {'Этап': '17-19. Упаковка и отгрузка', 'Оборудование/документы': 'Стреппинг, погрузчики (СТМ картон: белый/LineDoor/Comandoor, отгрузка на пирамидах)'},
        ]), use_container_width=True, hide_index=True)
        _kb_download_button('metal', 'входные')

    with tab_interior:
        st.markdown("""
Цикл изготовления царговых/МДФ дверей — стандарты входного и климатического контроля, сборка
коробок и финишная упаковка погонажа.

### Стандарты качества и климатического контроля
- **Входной контроль и климат** — обязательная акклиматизация МДФ-плит, строгий
  температурно-влажностный режим в зоне склейки и кромкооблицовки.
- **Сквозное штрихкодирование** — штрихкоды нарядам-заказам для диспетчеризации на всех узлах.
- **Управление браком** — обособленный изолятор брака, журнал контроля дефектов фрезеровки/ламинации.

### Поэтапный процесс
""")
        st.dataframe(pd.DataFrame([
            {'Этап': '1. Раскрой и склейка каркаса', 'Оборудование/документы': 'Holzma HPP 300, Ozen PRO-625, горячий пресс, карты кроя (МДФ 6-16мм, склейка 3 слоёв 16мм в щит 48мм, армирование фанерой)'},
            {'Этап': '2. Фрезеровка филёнок и молдингов', 'Оборудование/документы': 'ЧПУ (KDT), наряд-заказ (пазы под ПВХ — до ламинации, под ПЭТ — строго после)'},
            {'Этап': '3. Окутывание (ламинирование)', 'Оборудование/документы': 'UNIMAK PW 35 F6-P, спецификация покрытия (ПВХ/ПЭТ на клей-расплав, смена роликов 5 мин)'},
            {'Этап': '4. Кромкооблицовка', 'Оборудование/документы': 'KDT 520 (защитная ПВХ-кромка на торцы филёнок)'},
            {'Этап': '5. Производство погонажа', 'Оборудование/документы': 'Проходной фрезерный станок 523, клеевая линия (доборы — из цельного МДФ, коробки/наличники — 2 слоя 22+16мм)'},
            {'Этап': '6. Спецкомпоненты (стекло)', 'Оборудование/документы': 'УФ-принтер BIGPRINTER, отрезной станок (своя резка/сборка/УФ-печать)'},
            {'Этап': '7. Финальная сборка полотна', 'Оборудование/документы': 'Сборочный стол (вайма), сборочный лист (шип-паз, полиуретановая клей-пена, стяжка саморезами)'},
            {'Этап': '8. Контроль качества (ОТК)', 'Оборудование/документы': 'Измерительный инструмент, стикер контроля (геометрия, щели в стыках, адгезия кромки)'},
            {'Этап': '9. Финишная обработка и упаковка', 'Оборудование/документы': 'Woodmaster, орбитальный стрейч-упаковщик (торцевание в размер, стрейч-плёнка, защита картоном)'},
        ]), use_container_width=True, hide_index=True)
        _kb_download_button('interior', 'межкомнатные')


def _with_naryad_template_overrides(naryad_data):
    """Подмешивает в naryad_data настройки редактора шаблона наряда (вкладка
    админки «🏭 Шаблон наряда») — тот же приём, что уже был у
    naryad_data['editable']. Пустые таблицы (никто ничего не настраивал) —
    поведение наряда не меняется (см. naryad_generator._ShiftedSheet)."""
    naryad_data = dict(naryad_data)
    naryad_data['template_rows'] = db.get_naryad_template_rows()
    naryad_data['template_bindings'] = db.get_naryad_template_bindings(active_only=True)
    naryad_data['template_images'] = db.get_naryad_template_images()
    naryad_data['template_labels'] = db.get_label_overrides('naryad_cells')
    return naryad_data


def _naryad_template_row_preview(row):
    """Текст колонок A-D ОРИГИНАЛЬНОГО (пустого) шаблона наряда в заданной
    строке — чтобы при вводе «после какой строки» было видно, что реально
    там сейчас написано, не вслепую по номеру."""
    try:
        import openpyxl
        wb = openpyxl.load_workbook(NARYAD_TEMPLATE_PATH, read_only=True, data_only=True)
        ws = wb[NARYAD_SHEET_NAME] if NARYAD_SHEET_NAME in wb.sheetnames else wb.active
        bits = [str(ws.cell(row=row, column=c).value) for c in range(1, 5)
                if ws.cell(row=row, column=c).value not in (None, '')]
        wb.close()
        return ' | '.join(bits) if bits else '(пусто)'
    except Exception:
        return '(не удалось прочитать шаблон)'


def _patch_canvas_background_image_url():
    """streamlit_drawable_canvas (библиотека для рисования поверх фоновой
    картинки, уже используется в разделе раскроя плёнки входной двери) при
    переданном background_image вызывает streamlit.elements.image.image_to_url
    — эта функция была убрана из внутреннего API Streamlit в установленной
    версии (1.59.1), падает AttributeError (подтверждено трейсом при первой
    попытке использовать background_image в этой сессии — раньше в проекте
    background_image нигде не передавали, поэтому баг не проявлялся).
    Патчим РОВНО эту функцию (которой у Streamlit сейчас нет вообще — не
    переопределяем что-то рабочее) — отдаём картинку как data:-URL (base64)
    напрямую, без прохода через внутреннюю систему раздачи медиа-файлов
    Streamlit; `server.baseUrlPath` (к которому библиотека сама прибавляет
    результат) в этом проекте пустая строка — конкатенация безопасна."""
    import streamlit.elements.image as st_image
    if getattr(st_image, 'image_to_url', None) is not None:
        return
    import base64 as _b64
    import io as _io

    def _image_to_url(image, width, clamp, channels, output_format, image_id):
        buf = _io.BytesIO()
        image.save(buf, format='PNG')
        return 'data:image/png;base64,' + _b64.b64encode(buf.getvalue()).decode('ascii')

    st_image.image_to_url = _image_to_url


def _naryad_cell_picker(key_prefix, session_key, scale=2):
    """Визуальный пикер ячейки/строки блан-шаблона наряда — 2026-10-29,
    решение пользователя: «необходимо, чтобы я видел сам макет и в нём
    работал». Показывает картинку выбранного участка наряда
    (naryad_layout_render.render_sheet_block — переиспользует пиксельную
    геометрию ячеек из naryad_generator) и даёт нарисовать прямоугольник
    мышью (streamlit_drawable_canvas, тот же приём, что уже используется в
    разделе раскроя плёнки входной двери, см. metal_outer_canvas выше в
    файле). После клика «Использовать» кладёт ссылку в
    st.session_state[session_key] ДО создания текстового поля с тем же
    key — тот же приём, что уже применяется для программных переходов
    (_force_menu/current_page)."""
    _patch_canvas_background_image_url()
    import openpyxl
    from streamlit_drawable_canvas import st_canvas
    import naryad_layout_render as nlr

    block_labels = [b[0] for b in nlr.LAYOUT_BLOCKS]
    block_idx = st.selectbox("Участок наряда", list(range(len(block_labels))),
                             format_func=lambda i: block_labels[i], key=f"{key_prefix}_block")
    _, row_from, row_to = nlr.LAYOUT_BLOCKS[block_idx]

    wb = openpyxl.load_workbook(NARYAD_TEMPLATE_PATH)
    ws = wb[NARYAD_SHEET_NAME] if NARYAD_SHEET_NAME in wb.sheetnames else wb.active
    img, geometry = nlr.render_sheet_block(ws, row_from, row_to, scale=scale)

    st.caption("Нарисуйте прямоугольник мышью на нужной ячейке, затем нажмите «Использовать».")
    canvas_result = st_canvas(
        fill_color="rgba(0, 150, 0, 0.25)", stroke_width=2, stroke_color="#009900",
        background_image=img, height=img.height, width=img.width,
        drawing_mode="rect", display_toolbar=True, key=f"{key_prefix}_canvas_{block_idx}")

    resolved = None
    if canvas_result.json_data is not None:
        objects = canvas_result.json_data.get("objects", [])
        if objects:
            obj = objects[-1]
            cx = obj.get("left", 0) + obj.get("width", 0) * obj.get("scaleX", 1) / 2
            cy = obj.get("top", 0) + obj.get("height", 0) * obj.get("scaleY", 1) / 2
            resolved = nlr.resolve_cell_from_xy(geometry, cx, cy)

    if resolved:
        current_val = ws[resolved].value
        c1, c2 = st.columns([3, 1])
        with c1:
            st.info(f"Выбрано: **{resolved}** — сейчас там: {current_val!r}")
        with c2:
            if st.button("✅ Использовать", key=f"{key_prefix}_use"):
                st.session_state[session_key] = resolved
                st.rerun()


def _naryad_sample_params():
    """Условная заполненная дверь — для примеров значений (каталог переменных)
    и для «живого» предпросмотра итогового наряда. Тот же набор параметров,
    что уже использовался для прямых тестов генератора в этой сессии."""
    return {
        'door_type': 'ei60', 'panels': 1, 'width': 900, 'height': 2100,
        'opening': 'outer', 'opening_side': 'right', 'metal_thickness': 1.2,
        'leaf_depth': 63, 'minplita_type': 'dpm', 'color_ral': '7035', 'paint_type': 'shagren',
        'threshold': 'standard', 'closer': 'standard', 'lock': 'apex_1900zn',
        'handle': 'separate_chrome', 'cylinder': 'kl_kl_40_40', 'base_items': {},
    }


def _naryad_variable_example_values():
    """Пример значений переменных для каталога (вкладка «Переменные»)."""
    sample_params = _naryad_sample_params()
    try:
        auto = get_auto_params(sample_params)
    except Exception:
        auto = {}
    return {**sample_params, **auto}


def _naryad_layout_tables():
    """Строит 2 DataFrame для раздела «📋 Макет наряда» — поля с переменной
    и автоматические поля — из naryad_generator.NARYAD_PRINTABLE_FIELDS
    (построен построчным аудитом реального кода generate_naryad_excel, см.
    его комментарий) + текущих переименований (label_overrides namespace
    'naryad_cells') + текущих привязок (naryad_template_bindings) + примера
    значений на условной двери (_naryad_variable_example_values)."""
    label_overrides = db.get_label_overrides('naryad_cells')
    current_bindings = {b['cell_ref']: b['variable_key']
                        for b in db.get_naryad_template_bindings(active_only=True)}
    examples = _naryad_variable_example_values()

    variable_rows, auto_rows = [], []
    for f in NARYAD_PRINTABLE_FIELDS:
        label_cell = f['label_cell']
        current_label = label_overrides.get(label_cell, f['default_label']) if label_cell else f['default_label']
        if f['kind'] == 'variable':
            current_var = current_bindings.get(f['value_cell'], f['variable_key'])
            variable_rows.append({
                'Группа': f['group'], 'Название': current_label,
                'Переменная': current_var, 'Пример': str(examples.get(current_var, '—')),
                '_label_cell': label_cell, '_value_cell': f['value_cell'], '_default_label': f['default_label'],
            })
        else:
            auto_rows.append({
                'Группа': f['group'], 'Название': current_label,
                '_label_cell': label_cell, '_default_label': f['default_label'],
            })
    return pd.DataFrame(variable_rows), pd.DataFrame(auto_rows)


def _naryad_save_layout(edited_var_df, edited_auto_df, user_id):
    """Сохраняет изменения из таблиц «Макет наряда» — переименование подписей
    (label_overrides, namespace 'naryad_cells') и назначение переменных
    (naryad_template_bindings, идемпотентно через
    set_naryad_template_binding_for_cell — таблица сохраняется ЦЕЛИКОМ при
    каждом клике «Сохранить», иначе дубли). Отдельная функция (не инлайн в
    UI) — чтобы можно было протестировать напрямую, без кликов по
    st.data_editor (AppTest не умеет их эмулировать)."""
    def _save_label(row):
        label_cell = row.get('_label_cell')
        if not label_cell:
            return
        new_label = (row.get('Название') or '').strip()
        default_label = row.get('_default_label')
        if new_label and new_label != default_label:
            db.set_label_override('naryad_cells', label_cell, new_label, user_id)
        elif new_label == default_label:
            db.reset_label_override('naryad_cells', label_cell)

    for _, row in edited_var_df.iterrows():
        _save_label(row)
        db.set_naryad_template_binding_for_cell(row['_value_cell'], row.get('Переменная'), user_id)
    for _, row in edited_auto_df.iterrows():
        _save_label(row)


# ============================================================================
# АДМИНКА
# ============================================================================
# ============================================================================
# АДМИНКА (РАСШИРЕННАЯ)
# ============================================================================
def admin_page():
    st.title("👥 Управление системой")
    has_entrance_interior_access = _legacy_streamlit_allows_entrance_interior(st.session_state.user['id'])

    # Оверрайды применяются здесь тоже (не только на страницах калькуляторов) —
    # иначе вкладки цен показывали бы устаревшие значения, если админ зашёл
    # сюда, не открыв ни один калькулятор в этом прогоне. Идемпотентно.
    mcalc.apply_price_overrides(db.get_metal_price_overrides())
    mcalc.apply_label_overrides(db.get_label_overrides('входные'))
    icalc.imcost.apply_price_overrides(db.get_interior_price_overrides())
    icalc.apply_price_overrides(db.get_interior_catalog_overrides())
    icalc.apply_label_overrides(db.get_label_overrides('межкомнатка-каталог'))
    apply_shared_material_overrides()

    # st.radio, не st.tabs — админка перегружена сохраняющими st.rerun()-кнопками
    # (цены/пользователи/каталог/импорт) на каждой вкладке; с st.tabs каждое
    # сохранение сбрасывало текущую вкладку на первую («Пользователи») — та же
    # причина, что и на странице заказа (см. docstring order_detail_page).
    ADMIN_TABS = ["👤 Пользователи", "📖 Справочник", "📊 История изменений",
                  "🔧 Составы дверей (межкомнатка)", "📥 Импорт цен (1С)", "🏭 Шаблон наряда"]
    visible_admin_tabs = ADMIN_TABS if has_entrance_interior_access else [
        ADMIN_TABS[0], ADMIN_TABS[1], ADMIN_TABS[2], ADMIN_TABS[5]
    ]
    if st.session_state.get('admin_tab') not in visible_admin_tabs:
        st.session_state['admin_tab'] = visible_admin_tabs[0]
    admin_tab = st.radio("Раздел", visible_admin_tabs, horizontal=True, key="admin_tab",
                         label_visibility="collapsed")

    # ========================================================================
    # ВКЛАДКА 1: ПОЛЬЗОВАТЕЛИ
    # ========================================================================
    if admin_tab == ADMIN_TABS[0]:
        st.subheader("Список пользователей")
        users = [
            u for u in db.get_all_users()
            if [company['code'] for company in db.get_user_companies(u['id'])] == ['fire_doors']
        ]

        rows = []
        for u in users:
            rows.append({
                'ID': u['id'],
                'Логин': u['username'],
                'ФИО': u['full_name'],
                'Роль': '👑 Админ' if u['role'] == 'admin' else '👤 Менеджер',
                'Телефон': u.get('phone', ''),
                'Email': u.get('email', ''),
                'Создан': u['created_at'][:16]
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("➕ Добавить пользователя")
        c1, c2 = st.columns(2)
        with c1:
            new_username = st.text_input("Логин")
            new_fullname = st.text_input("ФИО")
            new_phone = st.text_input("Телефон", placeholder="8-900-000-00-00",
                                       help="Подставляется в подпись формируемых КП")
        with c2:
            new_password = st.text_input("Пароль", type="password")
            new_role = st.selectbox("Роль", ['manager', 'admin'])
            new_email = st.text_input("Email", placeholder="name@newcity-group.ru")

        if st.button("Создать пользователя"):
            if new_username and new_password and new_fullname:
                if db.create_user(new_username, new_password, new_fullname, new_role, new_phone, new_email):
                    st.success(f"✅ Пользователь {new_username} создан!")
                    st.rerun()
                else:
                    st.error("❌ Логин уже существует!")
            else:
                st.warning("⚠️ Заполните все поля")

        st.divider()
        st.subheader("✏️ Изменить профиль пользователя")
        user_options = [(u['id'], f"{u['full_name']} ({u['username']})") for u in users]
        selected_user = st.selectbox("Пользователь", user_options, format_func=lambda x: x[1],
                                      key="edit_contact_user")
        if selected_user:
            current = next(u for u in users if u['id'] == selected_user[0])
            # ключи виджетов включают ID пользователя — иначе при переключении
            # на другого пользователя поля показывали бы старые значения
            # (виджет с уже существующим key= игнорирует новое value=)
            c1, c2, c3 = st.columns(3)
            with c1:
                edit_full_name = st.text_input("ФИО", value=current.get('full_name', ''),
                                                key=f"edit_full_name_{selected_user[0]}")
            with c2:
                edit_phone = st.text_input("Телефон", value=current.get('phone', '') or '',
                                            key=f"edit_phone_{selected_user[0]}")
            with c3:
                edit_email = st.text_input("Email", value=current.get('email', '') or '',
                                            key=f"edit_email_{selected_user[0]}")
            if st.button("💾 Сохранить профиль"):
                db.update_user_contact(selected_user[0], edit_phone, edit_email, edit_full_name)
                st.success("✅ Профиль обновлён")
                st.rerun()
    
    # ========================================================================
    # ВКЛАДКА 2: СПРАВОЧНИК — единая точка входа вместо 6 отдельных вкладок
    # (было: Базовые цены/Нестандартная фурнитура (ПП)/Материалы/Трудозатраты/
    # Комплектующие: входные/Нестандартная фурнитура: входные). Переключатель
    # модуля сверху, дальше — все позиции этого модуля одним списком (см.
    # _render_price_items) +, где применимо, каталог свободно добавляемой
    # фурнитуры прямо здесь (см. _render_custom_hardware_catalog) — без
    # отдельного экрана, по образцу 1С/Bitrix24 (см. план пересборки).
    # ========================================================================
    elif admin_tab == ADMIN_TABS[1]:
        st.subheader("📖 Справочник")
        st.caption("Материалы, трудозатраты, комплектующие и нестандартная фурнитура — "
                   "всё в одном месте, по модулям.")
        ref_modules = ["ПП", "Bitrix24"]
        if has_entrance_interior_access:
            ref_modules = ["Входные", "Межкомнатка", "ПП", "Общее", "Bitrix24"]
        if st.session_state.get('ref_module_switch') not in ref_modules:
            st.session_state['ref_module_switch'] = ref_modules[0]
        ref_module = st.radio("Модуль", ref_modules,
                               horizontal=True, key="ref_module_switch")

        if ref_module == "Входные":
            metal_items = [('входные', it) for it in mcalc.get_price_registry()
                            if it['key'] not in _SHARED_MDF_METAL_KEYS]

            metal_hw_categories = {
                'handle': '🔑 Ручка', 'turn_knob': '🔄 Поворотник',
                'armor_plate': '🛡 Бронепластины/накладки (старая совмещённая)',
                'armor_only': '🛡 Броня (только, на 1 сторону)',
                'decor_plate': '▫ Накладка (только, на 1 сторону)',
                'bolt': '🔩 Задвижка',
                'lock_cylinder': '🔐 Замок (цилиндровый)', 'lock_suvald': '🔐 Замок (сувальдный)',
                'cylinder_mechanism': '🔧 Цилиндровый механизм (ЦМ)',
            }
            # Нестандартная фурнитура сливается в ТУ ЖЕ регистровую группу, что
            # и её встроенный аналог — они и так становятся опциями одного и
            # того же выпадающего списка в калькуляторе (см.
            # CUSTOM_HW_CONTAINER_BY_CATEGORY/_registry_opt_dict в
            # metal_door_calculator.py — сопоставление 1:1 по общему
            # контейнеру). Решение пользователя 2026-08-04 — раньше это был
            # отдельный раздел «Нестандартная фурнитура: входные».
            METAL_CUSTOM_HW_GROUP_MAP = {
                'handle': 'Фурнитура замка (ручка)',
                'turn_knob': 'Фурнитура замка (поворотник)',
                'armor_plate': 'Фурнитура замка (бронепластины/накладки)',
                'armor_only': 'Фурнитура замка (бронепластины/накладки)',
                'decor_plate': 'Фурнитура замка (бронепластины/накладки)',
                'bolt': 'Фурнитура замка (задвижка)',
                'lock_cylinder': 'Замки (цилиндровый механизм)',
                'lock_suvald': 'Замки (сувальдный механизм)',
                'cylinder_mechanism': 'Фурнитура замка (цилиндровый)',
            }
            group_to_categories = {}
            for cat_key, group_name in METAL_CUSTOM_HW_GROUP_MAP.items():
                group_to_categories.setdefault(group_name, {})[cat_key] = metal_hw_categories[cat_key]

            metal_hw_categories_all = {**metal_hw_categories, 'other': '🔧 Прочее'}
            metal_hw_add_fn = lambda name, cat, price, uid, cur: db.add_custom_metal_hardware(
                name, cat, price, uid, currency=cur)
            metal_hw_update_fn = lambda hw_id, name, cat, price, cur: db.update_custom_metal_hardware(
                hw_id, name, cat, price, currency=cur)
            group_extra_render = {
                group_name: (lambda categories=categories, kp=f"ref_metal_hw_{i}": _render_custom_hw_in_group(
                    categories, db.get_custom_metal_hardware, metal_hw_add_fn,
                    db.delete_custom_metal_hardware, kp, update_fn=metal_hw_update_fn,
                    all_categories=metal_hw_categories_all))
                for i, (group_name, categories) in enumerate(group_to_categories.items())
            }

            _render_price_items(metal_items, key_prefix="ref_metal", search_key="ref_metal_search",
                                 tag_source=False, group_extra_render=group_extra_render)

            # 'other' — без соответствующей регистровой группы (не привязана к
            # конкретному контейнеру опций), показывается отдельно.
            with st.expander("🔧 Прочее (нестандартное, без штатной категории)"):
                _render_custom_hw_in_group({'other': '🔧 Прочее'}, db.get_custom_metal_hardware,
                                            metal_hw_add_fn, db.delete_custom_metal_hardware,
                                            key_prefix="ref_metal_hw_other", update_fn=metal_hw_update_fn,
                                            all_categories=metal_hw_categories_all)

        elif ref_module == "Межкомнатка":
            interior_sub = st.radio(
                "Что редактируем", ["Цены каталога (прайс)", "Себестоимость (справочно)"],
                horizontal=True, key="ref_interior_sub_switch",
                help="«Цены каталога» — реальные продажные цены, видит клиент в КП. "
                     "«Себестоимость» — справочный BOM-расчёт для сверки маржи, на цену "
                     "клиенту НЕ влияет.")
            if interior_sub == "Цены каталога (прайс)":
                catalog_items = [('межкомнатка-каталог', it) for it in icalc.get_price_registry()]
                _render_price_items(catalog_items, key_prefix="ref_interior_catalog",
                                     search_key="ref_interior_catalog_search", tag_source=False)
                st.divider()
                _render_custom_hardware_catalog(
                    categories={'stopper': '🛑 Ограничитель', 'hinge': '🔗 Петля',
                                'handle': '🔑 Ручка', 'latch': '🔒 Защёлка', 'other': '🔧 Прочее'},
                    get_items=db.get_custom_interior_hardware,
                    add_fn=lambda name, cat, price, uid, cur: db.add_custom_interior_hardware(
                        name, cat, price, cur, None, uid),
                    delete_fn=db.delete_custom_interior_hardware, key_prefix="ref_interior_hw",
                    update_fn=db.update_custom_interior_hardware, has_description=True)
            else:
                interior_items = [('межкомнатка', it) for it in icalc.imcost.get_price_registry()
                                   if it['key'] not in _SHARED_MDF_INTERIOR_KEYS]
                _render_price_items(interior_items, key_prefix="ref_interior",
                                     search_key="ref_interior_search", tag_source=False)

        elif ref_module == "ПП":
            st.markdown("##### Базовые параметры")
            st.info("💡 Изменения применяются автоматически ко всем новым расчётам. "
                    "Старые расчёты в истории не меняются.")
            prices = db.get_all_base_prices()
            for p in prices:
                c1, c2, c3 = st.columns([2, 1, 3])
                with c1:
                    st.markdown(f"**{p['display_name']}**")
                    st.caption(p.get('description', ''))
                with c2:
                    if p['key_name'] == 'margin_default':
                        current_val = int(p['value'] * 100)
                        new_val = st.number_input(
                            "Значение, %", min_value=1, max_value=100, value=current_val,
                            key=f"price_{p['id']}", label_visibility="collapsed")
                        new_val = new_val / 100
                    else:
                        new_val = st.number_input(
                            f"Значение, {p['unit']}", min_value=0.0, value=float(p['value']),
                            step=1.0 if p['value'] > 100 else 0.1,
                            key=f"price_{p['id']}", label_visibility="collapsed")
                with c3:
                    st.caption(f"Текущее: **{p['value']} {p['unit']}**")
                    if st.button("💾 Сохранить", key=f"save_{p['id']}"):
                        if new_val != p['value']:
                            db.update_base_price(p['key_name'], new_val, st.session_state.user['id'])
                            st.success(f"✅ Обновлено: {p['display_name']} = {new_val} {p['unit']}")
                            st.rerun()
                st.divider()

            st.markdown("###### ⚡ Быстрое обновление (Наталья из снабжения)")
            st.caption("Если цены изменились — обновите их одним кликом")
            c1, c2, c3 = st.columns(3)
            with c1:
                if st.button("🔄 Металл: 69 ₽/кг", use_container_width=True):
                    db.update_base_price('metal_price', 69, st.session_state.user['id'])
                    st.success("✅ Обновлено")
                    st.rerun()
            with c2:
                if st.button("🔄 Металл: 75 ₽/кг", use_container_width=True):
                    db.update_base_price('metal_price', 75, st.session_state.user['id'])
                    st.success("✅ Обновлено")
                    st.rerun()
            with c3:
                if st.button("🔄 Металл: 80 ₽/кг", use_container_width=True):
                    db.update_base_price('metal_price', 80, st.session_state.user['id'])
                    st.success("✅ Обновлено")
                    st.rerun()

            st.divider()
            _render_custom_hardware_catalog(
                categories={'handle': '🔑 Ручка', 'lock': '🔒 Замок',
                            'closer': '🚪 Доводчик', 'other': '🔧 Прочее'},
                get_items=db.get_custom_hardware,
                add_fn=lambda name, cat, price, uid, cur: db.add_custom_hardware(
                    name, cat, price, cur, None, uid),
                delete_fn=db.delete_custom_hardware, key_prefix="ref_pp_hw",
                update_fn=db.update_custom_hardware, has_description=True)

        elif ref_module == "Общее":
            _render_shared_mdf_editor()

        else:  # Bitrix24
            st.markdown("##### 🔗 Мост синхронизации с Bitrix24")
            st.info("Лёгкий однонаправленный мост (по стадии — только Bitrix → мы): сделки в "
                    "заданной стадии автоматически становятся заказами здесь; отправка суммы и "
                    "документов обратно в Bitrix — вручную, кнопкой на странице заказа. Не требует "
                    "публичного хостинга — работает через входящий вебхук Bitrix24.")
            current_webhook = db.get_integration_setting('bitrix_webhook_url') or ''
            new_webhook = st.text_input(
                "Входящий вебхук Bitrix24 (секрет)", value=current_webhook, type="password",
                key="bitrix_webhook_input",
                help="Формат: https://ваш-портал.bitrix24.ru/rest/1/xxxxxxxxxxxxxxxx/ "
                     "(создаётся в Bitrix24: Приложения → Разработчикам → Входящий вебхук).")
            current_stage = db.get_integration_setting('bitrix_stage_id_proschet') or ''
            new_stage = st.text_input(
                "STAGE_ID стадии «Просчёт»", value=current_stage, key="bitrix_stage_input",
                help="Например C5:UC_XXXXX — найти можно через метод crm.status.list "
                     "или crm.category.stage.list в самом Bitrix24.")
            current_notify_uid = db.get_integration_setting('bitrix_notify_user_id') or ''
            new_notify_uid = st.text_input(
                "ID пользователя Bitrix24 — уведомления о заказах стеклопакетов",
                value=current_notify_uid, key="bitrix_notify_uid_input",
                help="Кому придёт личное уведомление в Bitrix24, когда продажник отправит "
                     "заказ стеклопакетов на производство (страница «Заказ стеклопакетов»). "
                     "Числовой ID пользователя Bitrix24 — видно в адресе его профиля "
                     "(.../company/personal/user/ID/).")
            current_spa_id = db.get_integration_setting('bitrix_steklo_spa_entity_type_id') or ''
            new_spa_id = st.text_input(
                "ID смарт-процесса Bitrix24 — заказы стеклопакетов (entityTypeId)",
                value=current_spa_id, key="bitrix_spa_id_input",
                help="Заказ стеклопакетов от продажника будет попадать элементом в этот "
                     "смарт-процесс (CRM → Смарт-процессы). entityTypeId — число, видно "
                     "в адресе страницы смарт-процесса: .../crm/type/ЧИСЛО/. Пусто = "
                     "элемент в смарт-процесс не создаётся (уйдёт только уведомление в чат).")
            bc1, bc2 = st.columns(2)
            with bc1:
                if st.button("💾 Сохранить настройки", key="bitrix_settings_save"):
                    db.set_integration_setting('bitrix_webhook_url', new_webhook, st.session_state.user['id'])
                    db.set_integration_setting('bitrix_stage_id_proschet', new_stage, st.session_state.user['id'])
                    db.set_integration_setting('bitrix_notify_user_id', new_notify_uid, st.session_state.user['id'])
                    db.set_integration_setting('bitrix_steklo_spa_entity_type_id', new_spa_id, st.session_state.user['id'])
                    st.success("✅ Сохранено")
                    st.rerun()
            with bc2:
                if st.button("🔌 Проверить соединение", key="bitrix_test_connection"):
                    try:
                        profile = bitrix_sync.test_connection()
                        st.success(f"✅ Соединение работает (пользователь вебхука: "
                                   f"{profile.get('NAME', '')} {profile.get('LAST_NAME', '')})".strip())
                    except bitrix_sync.BitrixSyncError as e:
                        st.error(f"❌ {e}")
            last_sync = db.get_integration_setting('bitrix_last_sync_at')
            if last_sync:
                try:
                    minutes_ago = int((datetime.now() - datetime.fromisoformat(last_sync)).total_seconds() / 60)
                    st.caption(f"Последняя проверка: {minutes_ago} мин назад")
                except ValueError:
                    st.caption(f"Последняя проверка: {last_sync}")
            else:
                st.caption("Последняя проверка: ещё не выполнялась")

            st.divider()
            st.markdown("###### 🔍 Диагностика: STAGE_ID реальных сделок")
            st.caption("Если «Обновить из Bitrix» не находит сделки, которые точно есть в нужной "
                       "стадии — скорее всего, STAGE_ID указан неточно (лишний пробел, не та "
                       "воронка). Ниже — последние изменённые сделки со ВСЕХ стадий/воронок как "
                       "есть, чтобы найти и скопировать точное значение.")
            if st.button("Показать последние сделки", key="bitrix_show_recent_deals"):
                try:
                    st.session_state['bitrix_recent_deals'] = bitrix_sync.fetch_recent_deals()
                except bitrix_sync.BitrixSyncError as e:
                    st.error(f"❌ {e}")
                    st.session_state.pop('bitrix_recent_deals', None)
            if 'bitrix_recent_deals' in st.session_state:
                deals = st.session_state['bitrix_recent_deals']
                if not deals:
                    st.caption("Сделок не найдено вообще (пустой портал или права вебхука не видят ни одной).")
                else:
                    rows = [{'ID': d.get('ID'), 'Название': d.get('TITLE'),
                             'STAGE_ID': d.get('STAGE_ID'), 'Воронка (CATEGORY_ID)': d.get('CATEGORY_ID'),
                             'COMPANY_ID': d.get('COMPANY_ID') or '⚠️ нет',
                             'Изменена': (d.get('DATE_MODIFY') or '')[:16]} for d in deals]
                    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
                    st.caption("Скопируйте STAGE_ID нужной сделки (той, что реально в «Просчёте») "
                               "в поле выше — посимвольно, без лишних пробелов. Если у сделки "
                               "COMPANY_ID = «нет» — заказ из неё создан НЕ будет (компания "
                               "обязательна), привяжите компанию к сделке в Bitrix.")

    # ========================================================================
    # ВКЛАДКА 3: ИСТОРИЯ ИЗМЕНЕНИЙ
    # ========================================================================
    elif admin_tab == ADMIN_TABS[2]:
        st.subheader("📊 История изменений цен")
        st.caption("Кто и когда менял цены — по всем системам сразу "
                   "(ПП/входные/межкомнатка/межкомнатка-каталог/общие материалы).")

        # Единая метка — раньше показывался только db.get_price_history() (легаси-таблица
        # ПП), у входных/межкомнатки/общих материалов история копилась (metal_price_history/
        # interior_price_history/shared_material_history), но нигде не отображалась.
        # Объединяем все 5 источников в одну таблицу с колонкой «Система».
        metal_labels = {it['key']: it['label'] for it in mcalc.get_price_registry()}
        interior_labels = {it['key']: it['label'] for it in icalc.imcost.get_price_registry()}
        interior_catalog_labels = {it['key']: it['label'] for it in icalc.get_price_registry()}
        shared_mdf_labels = {f'mdf_{t}': f'МДФ {t}мм (общее)' for t in SHARED_MDF_THICKNESSES}

        rows = []
        for h in db.get_price_history(limit=100):
            rows.append({'Дата': h['changed_at'][:16], 'Система': 'ПП',
                         'Параметр': h['display_name'] or h['key_name'],
                         'Было': h['old_value'], 'Стало': h['new_value'],
                         'Изменение': f"{h['new_value'] - h['old_value']:+.2f}",
                         'Кто': h['user_name'] or 'Система'})
        if has_entrance_interior_access:
            for h in db.get_metal_price_history(limit=100):
                rows.append({'Дата': h['changed_at'][:16], 'Система': 'Входные',
                             'Параметр': metal_labels.get(h['key'], h['key']),
                             'Было': h['old_value'], 'Стало': h['new_value'],
                             'Изменение': f"{h['new_value'] - h['old_value']:+.2f}",
                             'Кто': h['changed_by_name'] or 'Система'})
            for h in db.get_interior_price_history(limit=100):
                rows.append({'Дата': h['changed_at'][:16], 'Система': 'Межкомнатка',
                             'Параметр': interior_labels.get(h['key'], h['key']),
                             'Было': h['old_value'], 'Стало': h['new_value'],
                             'Изменение': f"{h['new_value'] - h['old_value']:+.2f}",
                             'Кто': h['changed_by_name'] or 'Система'})
            for h in db.get_shared_material_history(limit=100):
                rows.append({'Дата': h['changed_at'][:16], 'Система': 'Общее (материалы)',
                             'Параметр': shared_mdf_labels.get(h['key'], h['key']),
                             'Было': h['old_value'], 'Стало': h['new_value'],
                             'Изменение': f"{h['new_value'] - h['old_value']:+.2f}",
                             'Кто': h['changed_by_name'] or 'Система'})
            for h in db.get_interior_catalog_history(limit=100):
                rows.append({'Дата': h['changed_at'][:16], 'Система': 'Межкомнатка (каталог)',
                             'Параметр': interior_catalog_labels.get(h['key'], h['key']),
                             'Было': h['old_value'], 'Стало': h['new_value'],
                             'Изменение': f"{h['new_value'] - h['old_value']:+.2f}",
                             'Кто': h['changed_by_name'] or 'Система'})

        if not rows:
            st.info("📭 История пуста")
        else:
            rows.sort(key=lambda r: r['Дата'], reverse=True)
            df = pd.DataFrame(rows[:150])
            st.dataframe(df, use_container_width=True, hide_index=True)

    # ========================================================================
    # ВКЛАДКА 4: СОСТАВЫ ДВЕРЕЙ МЕЖКОМНАТКИ — ПИЛОТ (геометрия/формулы деталей)
    # ========================================================================
    elif admin_tab == ADMIN_TABS[3]:
        st.subheader("🔧 Составы дверей (межкомнатка) — пилот")
        st.info("💡 Редактирование геометрии/формул отдельных деталей — ПИЛОТ на 3 моделях "
                "разных конструктивных семей (М-1/МГ-22/С-4). Полный раскат на остальные "
                "модели — отдельная задача. Меняет справочный расчёт по материалам (BOM) и "
                "роспись Excel-спецификации для этой модели, НЕ продажную цену из прайса.")

        recipe_model_labels = {"m1": "М-1 (полосатая, филёнка)", "mg22": "МГ-22 (панельная, багет+вставки)",
                                "s4": "С-4 (решётчатая, стекло+планки)"}
        recipe_model_id = st.selectbox(
            "Модель", list(recipe_model_labels.keys()), format_func=lambda k: recipe_model_labels[k],
            key="recipe_override_model")

        recipe_overrides = db.get_recipe_overrides(recipe_model_id)
        editable_parts = icalc.imcost.RECIPE_EDITABLE_FIELDS.get(recipe_model_id, {})

        for part_id, fields in editable_parts.items():
            if not fields:
                continue
            part_overrides = recipe_overrides.get(part_id, {})
            part_label = icalc.imcost.RECIPE_PART_LABELS.get(part_id, part_id)
            expander_label = f"Деталь: {part_label}" + (" 🔶" if part_overrides else "")
            with st.expander(expander_label):
                for field_name, default in fields.items():
                    default_value = default() if callable(default) else default
                    is_overridden = field_name in part_overrides
                    current = part_overrides[field_name] if is_overridden else default_value
                    key_base = f"recipe_ov_{recipe_model_id}_{part_id}_{field_name}"
                    c1, c2, c3 = st.columns([3, 1.3, 1])
                    with c1:
                        field_label = icalc.imcost.RECIPE_FIELD_LABELS.get(field_name, field_name)
                        label = field_label + (" 🔶" if is_overridden else "")
                        st.markdown(f"**{label}**")
                        st.caption(f"по умолчанию: {default_value}")
                    with c2:
                        new_val = st.number_input(
                            "значение", value=float(current), step=0.001, format="%.4f",
                            key=f"{key_base}_input", label_visibility="collapsed")
                    with c3:
                        if st.button("💾", key=f"{key_base}_save", help="Сохранить"):
                            db.set_recipe_override(recipe_model_id, part_id, field_name, new_val,
                                                    st.session_state.user['id'])
                            st.success(f"✅ {part_label} — {field_label} = {new_val}")
                            st.rerun()
                        if is_overridden and st.button("↺", key=f"{key_base}_reset",
                                                        help="Сбросить к умолчанию"):
                            db.reset_recipe_override(recipe_model_id, part_id, field_name)
                            st.success(f"✅ {part_label} — {field_label} сброшено к {default_value}")
                            st.rerun()
                    st.divider()

    # ========================================================================
    # ВКЛАДКА 5: ИМПОРТ ЦЕН ИЗ 1С-ВЫГРУЗКИ
    # ========================================================================
    elif admin_tab == ADMIN_TABS[4]:
        st.subheader("📥 Импорт цен из 1С")
        st.info("💡 Загрузите Excel-выгрузку из 1С (колонки «Наименование»/«Ссылка» + «Цена»/"
                "«Стоимость», плюс опционально единица/валюта/курс — строки-разделы без цены "
                "пропускаются автоматически). Каждая позиция подбирается автоматически по "
                "совпадению названия, но **колонку «Куда записать» можно поменять вручную** — "
                "выбрать другую позицию или направить туда позицию, для которой ничего не "
                "нашлось. **Ничего не применяется автоматически** — отметьте галочкой, что "
                "именно обновить, после проверки.")

        upl = st.file_uploader("Файл 1С (.xlsx или .xls)", type=["xlsx", "xls"], key="price_import_file")
        if upl is not None:
            try:
                parsed_rows = parse_price_import_file(upl.getvalue())
            except Exception as e:
                st.error(f"Не удалось прочитать файл: {e}")
                parsed_rows = []

            if not parsed_rows:
                st.warning("⚠️ В файле не нашлось ни одной строки с числовой ценой.")
            else:
                st.caption(f"Прочитано строк с ценой: {len(parsed_rows)}")
                index = _build_price_match_index()
                targets = _flat_price_targets(index)
                target_options = [PRICE_IMPORT_NO_TARGET] + sorted(targets.keys())

                preview_rows = []
                unmatched_count = 0
                for name_1c, price_1c, unit_1c in parsed_rows:
                    matches = _match_price_name(index, name_1c)
                    if matches:
                        system, key, label, current = matches[0]
                        default_target = f"{label} — {system}"
                    else:
                        default_target = PRICE_IMPORT_NO_TARGET
                        unmatched_count += 1
                    preview_rows.append({
                        'Применить': False,
                        'Позиция в 1С': name_1c, 'Цена в 1С': price_1c, 'Ед. (1С)': unit_1c or '',
                        'Куда записать': default_target,
                    })
                if unmatched_count:
                    st.caption(f"⚠️ Не найдено автоматического соответствия: {unmatched_count} поз. "
                               "— выберите позицию в колонке «Куда записать» вручную, если нужно.")

                preview_df = pd.DataFrame(preview_rows)
                edited_df = st.data_editor(
                    preview_df,
                    column_config={
                        'Применить': st.column_config.CheckboxColumn(required=True),
                        'Цена в 1С': st.column_config.NumberColumn(format="%.2f"),
                        'Куда записать': st.column_config.SelectboxColumn(options=target_options, required=True),
                    },
                    disabled=['Позиция в 1С', 'Цена в 1С', 'Ед. (1С)'],
                    hide_index=True, use_container_width=True, key="price_import_editor")

                to_apply = []
                for _, row in edited_df.iterrows():
                    if not row['Применить'] or row['Куда записать'] == PRICE_IMPORT_NO_TARGET:
                        continue
                    system, key, current = targets[row['Куда записать']]
                    to_apply.append((system, key, row['Цена в 1С'], current, row['Куда записать']))

                if st.button("✅ Применить выбранные", type="primary", disabled=not to_apply,
                             key="price_import_apply_btn"):
                    for system, key, new_val, current, target_label in to_apply:
                        _apply_matched_price(system, key, new_val, current, st.session_state.user['id'])
                    st.success(f"✅ Обновлено позиций: {len(to_apply)}")
                    st.rerun()

    # ========================================================================
    # ВКЛАДКА 6: РЕДАКТОР ШАБЛОНА НАРЯДА — 2026-10-29, решение пользователя:
    # вместо того, чтобы каждый раз просить поправить ссылки на ячейки в
    # naryad_generator.py, админ сам настраивает, какая переменная идёт в
    # какую ячейку, добавляет строки внутрь блоков, привязывает картинки.
    # ========================================================================
    else:
        st.subheader("🏭 Шаблон наряда — редактор")
        st.caption("Таблица-зеркало наряда: строки идут в том же порядке, что и при "
                   "печати. «Название» — редактируемая подпись поля. «Переменная» — "
                   "какое значение из калькулятора туда подставляется.")

        tpl_section = st.radio(
            "Раздел редактора", ["📋 Переменные", "📋 Макет наряда", "🖼 Картинки"],
            horizontal=True, key="naryad_tpl_section", label_visibility="collapsed")
        var_labels = {k: f"{k} — {l}" for k, l, _ in VARIABLE_CATALOG}

        # --- ПЕРЕМЕННЫЕ (только просмотр — полный каталог) ---
        if tpl_section == "📋 Переменные":
            example_values = _naryad_variable_example_values()
            groups = {}
            for key, label, group in VARIABLE_CATALOG:
                groups.setdefault(group, []).append((key, label))
            for group, items in groups.items():
                st.markdown(f"**{group}**")
                df = pd.DataFrame([
                    {'Ключ': key, 'Подпись': label, 'Пример значения': str(example_values.get(key, '—'))}
                    for key, label in items
                ])
                st.dataframe(df, use_container_width=True, hide_index=True)

        # --- МАКЕТ НАРЯДА (таблица-зеркало документа) ---
        elif tpl_section == "📋 Макет наряда":
            st.caption("Разделы и порядок полей внутри — точно как в напечатанном наряде "
                       "(сверху вниз, теми же заголовками блоков). В каждом разделе: слева "
                       "— поля с переменной (можно выбрать, что туда подставляется), справа "
                       "— автоматические поля (только название, логика встроена).")
            var_df, auto_df = _naryad_layout_tables()
            var_options = [k for k, _, _ in VARIABLE_CATALOG]
            # Раньше в выпадающем списке «Переменная» показывался сырой код
            # (напр. "zaglushki_anker_qty") — непонятно без подсказки рядом.
            # format_func у SelectboxColumn подменяет только ОТОБРАЖЕНИЕ, в
            # таблице/при сохранении по-прежнему хранится/читается сырой
            # ключ — т.е. _naryad_save_layout трогать не нужно.
            var_display = {k: f"{l}  [{k}]" for k, l, _ in VARIABLE_CATALOG}

            edited_var_parts, edited_auto_parts = [], []
            for section in NARYAD_SECTION_ORDER:
                sec_var = var_df[var_df['Группа'] == section]
                sec_auto = auto_df[auto_df['Группа'] == section]
                if sec_var.empty and sec_auto.empty:
                    continue
                st.markdown(f"#### {section}")
                col_var, col_auto = st.columns(2)
                with col_var:
                    if not sec_var.empty:
                        with st.container(border=True):
                            edited = st.data_editor(
                                sec_var, key=f"naryad_layout_var_{section}", hide_index=True,
                                use_container_width=True, num_rows="fixed", row_height=34,
                                column_order=['Название', 'Переменная', 'Пример'],
                                column_config={
                                    'Название': st.column_config.TextColumn(width='medium'),
                                    'Переменная': st.column_config.SelectboxColumn(
                                        options=var_options, required=True, width='large',
                                        format_func=lambda k: var_display.get(k, k)),
                                    'Пример': st.column_config.TextColumn(disabled=True, width='small'),
                                })
                        edited_var_parts.append(edited)
                with col_auto:
                    if not sec_auto.empty:
                        with st.container(border=True):
                            edited = st.data_editor(
                                sec_auto, key=f"naryad_layout_auto_{section}", hide_index=True,
                                use_container_width=True, num_rows="fixed", row_height=34,
                                column_order=['Название'],
                                column_config={'Название': st.column_config.TextColumn(width='large')})
                        edited_auto_parts.append(edited)
                st.divider()

            if st.button("💾 Сохранить макет", type="primary", key="naryad_layout_save"):
                edited_var = pd.concat(edited_var_parts) if edited_var_parts else var_df.iloc[0:0]
                edited_auto = pd.concat(edited_auto_parts) if edited_auto_parts else auto_df.iloc[0:0]
                _naryad_save_layout(edited_var, edited_auto, st.session_state.user['id'])
                st.success("✅ Макет сохранён")
                st.rerun()

            with st.expander("🔧 Добавить новое поле (которого в документе ещё нет)"):
                st.caption("Для содержимого, которого среди строк выше нет вообще — "
                           "вставляет новую строку прямо в документ.")
                after_options = [(f['row'], f['default_label']) for f in NARYAD_PRINTABLE_FIELDS]
                after_idx = st.selectbox(
                    "После какого поля вставить", list(range(len(after_options))),
                    format_func=lambda i: f"{after_options[i][1]} (стр. {after_options[i][0]})",
                    key="naryad_new_row_after_idx")
                after_row = after_options[after_idx][0]
                c1, c2 = st.columns(2)
                with c1:
                    row_count = st.number_input("Сколько строк вставить", min_value=1, max_value=10,
                                                value=1, key="naryad_new_row_count")
                with c2:
                    row_label = st.text_input("Название (для списка, необязательно)",
                                              key="naryad_new_row_label")
                st.caption("Что сразу записать в новую строку (необязательно):")
                var_options_with_none = ['—'] + var_options
                new_cells = []
                for i in range(3):
                    cc1, cc2, cc3, cc4 = st.columns([1, 3, 1, 1])
                    with cc1:
                        col_letter = st.text_input("Колонка", key=f"naryad_new_row_col_{i}",
                                                   label_visibility="collapsed", placeholder="напр. B")
                    with cc2:
                        var_key = st.selectbox("Переменная", var_options_with_none,
                                               key=f"naryad_new_row_var_{i}",
                                               format_func=lambda k: '—' if k == '—' else var_labels.get(k, k),
                                               label_visibility="collapsed")
                    with cc3:
                        prefix = st.text_input("Префикс", key=f"naryad_new_row_prefix_{i}",
                                               label_visibility="collapsed", placeholder="префикс")
                    with cc4:
                        suffix = st.text_input("Суффикс", key=f"naryad_new_row_suffix_{i}",
                                               label_visibility="collapsed", placeholder="суффикс")
                    if col_letter.strip() and var_key != '—':
                        new_cells.append({'col': col_letter.strip(), 'variable_key': var_key,
                                          'prefix': prefix, 'suffix': suffix})
                if st.button("➕ Добавить поле", key="naryad_new_row_add"):
                    db.add_naryad_template_row(
                        int(after_row), int(row_count), None,
                        row_label, new_cells, st.session_state.user['id'])
                    st.success("✅ Добавлено")
                    st.rerun()

            existing_rows = db.get_naryad_template_rows()
            if existing_rows:
                st.markdown("**Добавленные ранее поля**")
                for r in existing_rows:
                    c1, c2 = st.columns([5, 1])
                    with c1:
                        cells_txt = ', '.join(f"{c['col']}→{c['variable_key']}" for c in r['cells']) or '—'
                        st.write(f"После «{next((f['default_label'] for f in NARYAD_PRINTABLE_FIELDS if f['row'] == r['after_row']), r['after_row'])}» "
                                 f"(+{r['count']}): {r['label'] or '(без названия)'} — {cells_txt}")
                    with c2:
                        if st.button("🗑", key=f"naryad_row_del_{r['id']}", help="Удалить"):
                            db.delete_naryad_template_row(r['id'])
                            st.rerun()

        # --- КАРТИНКИ ---
        else:
            st.caption("Ссылка на ячейку — в терминах оригинального шаблона. Картинка "
                       "будет центрирована внутри границ этой ячейки при каждой генерации "
                       "наряда (пересчитывается заново, а не берётся из файла шаблона).")
            images = db.get_naryad_template_images()
            image_defs = [('opening_scheme', 'Сторона открывания (одна из 4 готовых в шаблоне)'),
                         ('leaf_scheme', 'Схема полотна (рендерится отдельно под каждую дверь)')]
            for img_key, img_label in image_defs:
                current = images.get(img_key) or {}
                st.markdown(f"**{img_label}**")
                c1, c2 = st.columns([3, 1])
                with c1:
                    new_ref = st.text_input(
                        "Ячейка", value=current.get('cell_ref') or '', key=f"naryad_img_cell_{img_key}",
                        placeholder="напр. E20", label_visibility="collapsed")
                with c2:
                    new_active = st.checkbox("Привязка включена", value=bool(current.get('active')),
                                             key=f"naryad_img_active_{img_key}")
                if st.button("💾 Сохранить", key=f"naryad_img_save_{img_key}"):
                    db.set_naryad_template_image(img_key, new_ref, new_active, st.session_state.user['id'])
                    st.success("✅ Сохранено")
                    st.rerun()
                st.divider()

# ============================================================================
# ТОЧКА ВХОДА
# ============================================================================
if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False

if st.session_state.logged_in:
    session_user = st.session_state.get('user') or {}
    if db.get_user_company_access(session_user.get('id'), db.FIRE_COMPANY_CODE):
        main_app()
    else:
        st.session_state.clear()
        st.error("Доступ к этому рабочему контуру больше не назначен. Войдите под учётной записью с доступом.")
        login_page()
else:
    login_page()
