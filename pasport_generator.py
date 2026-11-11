"""
Генератор паспорта изделия в Word (.docx).
Полностью соответствует официальным образцам паспортов («Примеры ПП/*.docx»):
- Точное условное обозначение (ДПМ1-н-EI60, ДПМО2-н-EIS60, ЛПМ1-н-EI60 и т.д.)
- Точные номера ТУ по типам изделий (EI60, EIS60, EIWS60, ЛПМ)
- Корректные формулировки для глухих дверей, дверей с остеклением (<25% и >25%), люков
- Корректные формулировки порогов (стандартный, 14 мм, без порога, выпадающий, полоса)
- Снятие желтых маркеров (w:highlight) для чистого официального документа
- 100% сохранение заводской верстки, шрифтов и таблиц
"""

import os
import re
from datetime import datetime
from docx import Document

OUTPUT_DIR = "pasport_output"

# Пути к эталонным шаблонам
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DOOR_PATH = os.path.join(BASE_DIR, "Шаблоны", "паспорта", "Шаблон_Дверь.docx")
TEMPLATE_LUKE_PATH = os.path.join(BASE_DIR, "Шаблоны", "паспорта", "Шаблон_Люк.docx")

# Резервные пути в "Примеры ПП"
FALLBACK_DOOR_PATH = os.path.join(BASE_DIR, "Примеры ПП", "Паспорт ДПМО_EIS60.docx")
FALLBACK_LUKE_PATH = os.path.join(BASE_DIR, "Примеры ПП", "Паспорт ЛПМ_EI60.docx")

TEMPLATE_PATH = TEMPLATE_DOOR_PATH  # Экспорт для обратной совместимости

DEFAULT_TU_NUMBER_TEMPLATE = "25.12.10-002-89261609-{year}"
GLASS_TU_NUMBER = "23.12.12-001-10430016-2025"  # ТУ производителя стекла БДК

TU_MAP = {
    'lpm_ei60': '25.12.10-003-89261609-2026',
    'ltm': '25.12.10-003-89261609-2026',
    'eiws60': '25.12.10-004-89261609-2026',
    'eis60': '25.12.10-002-89261609-2026',
    'ei60': '25.12.10-001-89261609-2025',
    'tech_insulated': '25.12.10-001-89261609-2025',
    'tech_single': '25.12.10-001-89261609-2025',
    'tech_double': '25.12.10-001-89261609-2025',
}

GLASS_DESCRIPTIONS = {
    'pp_sm3_24': 'стекло пожаростойкое многослойное марки «БДК» толщиной 24 мм (4м1х16х4м1) толщиной 24 мм',
    'pp_sm3_26': 'стекло пожаростойкое многослойное марки «БДК» толщиной 26 мм (5м1х16х5м1) толщиной 26 мм',
    'pp_sm4_26': 'стекло пожаростойкое закалённое марки «БДК» толщиной 26 мм',
    'pp_sm4_26_ei60': 'стекло пожаростойкое закалённое EI-60 марки «БДК» толщиной 26 мм',
    'pp_small_300x400': 'стекло пожаростойкое многослойное марки «БДК» толщиной 24 мм (4м1х16х4м1) толщиной 24 мм',
    'pp_small_600x400': 'стекло пожаростойкое многослойное марки «БДК» толщиной 24 мм (4м1х16х4м1) толщиной 24 мм',
    'pp_round_d400': 'стекло пожаростойкое круглое марки «БДК» толщиной 24 мм',
    'tech_nonstand_24': 'стекло техническое нестандартное толщиной 24 мм',
    'tech_zak_24': 'стекло техническое закалённое толщиной 24 мм',
    'tech_tripleks_24_33': 'стекло триплекс 3/3/12/3/3 толщиной 24 мм',
    'tech_tripleks_24_44': 'стекло триплекс 4/4/8/4/4 толщиной 24 мм',
    'tech_tripleks_32': 'стекло триплекс толщиной 32 мм',
    'tech_small_300x400': 'стекло техническое (малое остекление) толщиной 24 мм',
    'tech_small_600x400': 'стекло техническое (малое остекление) толщиной 24 мм',
}


# ============================================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ОПРЕДЕЛЕНИЯ ПАРАМЕТРОВ
# ============================================================================

def is_luke_product(params: dict) -> bool:
    """Определяет, является ли изделие люком (ЛПМ/ЛТМ)."""
    door_type = str(params.get('door_type', '')).lower()
    product_type = str(params.get('product_type', '')).lower()
    if 'lpm' in door_type or 'ltm' in door_type or product_type == 'luke':
        return True
    if params.get('is_luke'):
        return True
    return False


def get_tu_number(params: dict) -> str:
    """Возвращает номер ТУ для конкретного типа изделия."""
    if params.get('tu_number'):
        return params['tu_number']
    if is_luke_product(params):
        return TU_MAP['lpm_ei60']
    door_type = str(params.get('door_type', 'ei60')).lower()
    return TU_MAP.get(door_type, '25.12.10-001-89261609-2025')


def get_threshold_strings(params: dict):
    """
    Возвращает (строка_в_текст, строка_в_характеристики) для порога.
    Сверено с образцами:
    - 'со стандартным порогом' / 'стандартный'
    - 'с порогом 14 мм' / '14 мм'
    - 'без порога' / 'без порога'
    - 'с автоматическим выпадающим порогом' / 'автоматический выпадающий'
    """
    th = str(params.get('threshold', 'standard')).lower()
    if th in ('14mm', 'low', 'threshold_14'):
        return 'с порогом 14 мм', '14 мм'
    elif th in ('none', 'no_threshold'):
        return 'без порога', 'без порога'
    elif th in ('auto', 'auto_1leaf', 'auto_2leaf', 'auto_gate'):
        return 'с автоматическим выпадающим порогом', 'автоматический выпадающий'
    elif th in ('strip', 'transport_strip'):
        return 'с транспортировочной полосой', 'транспортировочная полоса'
    else:
        return 'со стандартным порогом', 'стандартный'


# ============================================================================
# ФОРМИРОВАНИЕ УСЛОВНОГО ОБОЗНАЧЕНИЯ ДВЕРИ / ЛЮКА
# ============================================================================

def get_door_designation(params, include_dims=True):
    """
    Формирует точное условное обозначение по ГОСТ/ТУ:
    - ДПМ1-н-EI60-2060х1160
    - ДПМ1-н-EIS60-2080х960
    - ДПМО2-н-EIS60-2030х1260
    - ДПМО2-н-EIWS60-2080х1380
    - ЛПМ1-н-EI60-725х770
    """
    door_type = str(params.get('door_type', 'ei60')).lower()
    pp_class = str(params.get('pp_class', '')).lower()

    if door_type == 'framuga' or pp_class == 'framuga':
        var = str(params.get('pp_variant', 'framuga_deaf'))
        glazing = params.get('glazing_type', 'none')
        has_glazing = glazing not in ('none', '', None)
        if var == 'framuga_glazed' or has_glazing:
            kind_str = "со стеклом"
        elif var == 'framuga_vent':
            kind_str = "с вент. решёткой"
        else:
            kind_str = "глухая"
        w = params.get('width', 900)
        h = params.get('height', 300)
        if include_dims:
            return f"Фрамуга {kind_str} {h}х{w}"
        return f"Фрамуга {kind_str}"

    is_luke = is_luke_product(params)
    glazing = params.get('glazing_type', 'none')
    has_glazing = glazing not in ('none', '', None)
    panels = int(params.get('panels', 1))
    opening = params.get('opening', 'outer')
    op_letter = 'н' if opening == 'outer' else 'в'

    is_tech = door_type in ('tech_insulated', 'tech_single', 'tech_double', 'dtm', 'ltm')

    if is_luke:
        prefix = ('ЛТМО' if has_glazing else 'ЛТМ') if is_tech else ('ЛПМО' if has_glazing else 'ЛПМ')
    else:
        prefix = ('ДТМО' if has_glazing else 'ДТМ') if is_tech else ('ДПМО' if has_glazing else 'ДПМ')

    fire_rating = ''
    if not is_tech:
        fire_rating = {
            'ei60': 'EI60',
            'eis60': 'EIS60',
            'eiws60': 'EIWS60',
            'lpm_ei60': 'EI60',
        }.get(door_type, 'EI60')

    base = f"{prefix}{panels}-{op_letter}"
    if fire_rating:
        base += f"-{fire_rating}"

    if not include_dims:
        return base

    h = params.get('height', 2100)
    w = params.get('width', 900)
    return f"{base}-{h}х{w}"


# ============================================================================
# ФОРМИРОВАНИЕ ОФИЦИАЛЬНЫХ ТЕКСТОВЫХ БЛОКОВ
# ============================================================================

def build_full_description(params, designation=None):
    """
    Раздел 1: Основные сведения об изделии.
    Точно повторяет текст из официальных паспортов.
    """
    if designation is None:
        designation = get_door_designation(params)

    is_luke = is_luke_product(params)
    glazing = params.get('glazing_type', 'none')
    has_glazing = glazing not in ('none', '', None)
    panels = int(params.get('panels', 1))
    door_type = str(params.get('door_type', 'ei60')).lower()

    panels_text = ('однопольный' if panels == 1 else 'двупольный') if is_luke else ('однопольная' if panels == 1 else 'двупольная')
    threshold_clause, _ = get_threshold_strings(params)
    opening_text = 'наружного открывания' if params.get('opening', 'outer') == 'outer' else 'внутреннего открывания'

    fire_rating = {
        'ei60': 'EI60', 'eis60': 'EIS60', 'eiws60': 'EIWS60', 'lpm_ei60': 'EI60'
    }.get(door_type, 'EI60')

    smoke_phrase = ', дыма и газа' if door_type in ('eis60', 'eiws60') else ''

    if is_luke:
        return (f"Люк противопожарный металлический, {panels_text}, {threshold_clause}, {opening_text} "
                f"{designation}, с пределом огнестойкости {fire_rating} предназначен для установки в проёмах "
                f"для блокирования распространения пожара, снаружи и внутри жилых, общественных и производственных "
                f"зданий и помещений. Люк используется как заполнение проемов противопожарной преграды.")

    if has_glazing:
        gw = params.get('glass_width', 300)
        gh = params.get('glass_height', 400)
        pw = params.get('width', 900)
        ph = params.get('height', 2100)
        ratio = (gw * gh) / (pw * ph) if (pw * ph) > 0 else 0.1
        glaze_word = "более" if ratio > 0.25 else "менее"
        glazing_clause = f"со светопрозрачным заполнением площадью {glaze_word} 25 % от площади проема в свету, "
        return (f"Дверь противопожарная металлическая, {glazing_clause}{threshold_clause}, {panels_text}, "
                f"{opening_text} {designation}, с пределом огнестойкости {fire_rating} предназначена для установки "
                f"в проёмах для блокирования распространения пожара{smoke_phrase} снаружи и внутри жилых, общественных "
                f"и производственных зданий и помещений. Дверь используется как заполнение проемов противопожарной преграды.")
    else:
        comma_part = "," if not smoke_phrase else ""
        return (f"Дверь противопожарная металлическая, {panels_text}, {threshold_clause}, {opening_text} "
                f"{designation}, с пределом огнестойкости {fire_rating} предназначена для установки в проёмах "
                f"для блокирования распространения пожара{comma_part}{smoke_phrase} снаружи и внутри жилых, общественных "
                f"и производственных зданий и помещений. Дверь используется как заполнение проемов противопожарной преграды.")


def build_acceptance_text(params, designation=None, height=None, width=None, tu_number=None):
    """
    Раздел 7: Свидетельство о приемке.
    """
    if designation is None:
        designation = get_door_designation(params)
    if height is None:
        height = params.get('height', 2100)
    if width is None:
        width = params.get('width', 900)
    if tu_number is None:
        tu_number = get_tu_number(params)

    is_luke = is_luke_product(params)
    glazing = params.get('glazing_type', 'none')
    has_glazing = glazing not in ('none', '', None)
    panels = int(params.get('panels', 1))
    door_type = str(params.get('door_type', 'ei60')).lower()

    panels_text = ('однопольный' if panels == 1 else 'двупольный') if is_luke else ('однопольная' if panels == 1 else 'двупольная')
    threshold_clause, _ = get_threshold_strings(params)
    opening_text = 'наружного открывания' if params.get('opening', 'outer') == 'outer' else 'внутреннего открывания'
    leaf_depth = params.get('leaf_depth', 60)

    fire_rating = {
        'ei60': 'EI60', 'eis60': 'EIS60', 'eiws60': 'EIWS60', 'lpm_ei60': 'EI60'
    }.get(door_type, 'EI60')

    if is_luke:
        return (f"\tЛюк противопожарный металлический, {panels_text}, {threshold_clause}, {opening_text} "
                f"{designation}, с пределом огнестойкости {fire_rating}, габаритными размерами {height}х{width}, "
                f"толщина полотна {leaf_depth} мм соответствует требованиям ТУ {tu_number} и признана годной к эксплуатации.")

    if has_glazing:
        gw = params.get('glass_width', 300)
        gh = params.get('glass_height', 400)
        ratio = (gw * gh) / (width * height) if (width * height) > 0 else 0.1
        glaze_word = "более" if ratio > 0.25 else "менее"
        glazing_clause = f"со светопрозрачным заполнением площадью {glaze_word} 25 % от площади проема в свету, "
        return (f"\tДверь противопожарная металлическая, {glazing_clause}{threshold_clause}, {panels_text}, "
                f"{opening_text} {designation}, с пределом огнестойкости {fire_rating}, габаритными размерами {height}х{width}, "
                f"толщина полотна {leaf_depth} мм соответствует требованиям ТУ {tu_number}.  и признана годной к эксплуатации.")
    else:
        return (f"\tДверь противопожарная металлическая, {panels_text}, {threshold_clause}, {opening_text} "
                f"{designation}, с пределом огнестойкости {fire_rating}, габаритными размерами {height}х{width}, "
                f"толщина полотна {leaf_depth} мм соответствует требованиям ТУ {tu_number}.  и признана годной к эксплуатации.")


def build_packaging_text(params, designation=None, tu_number=None):
    """
    Раздел 8: Свидетельство об упаковке.
    """
    if designation is None:
        designation = get_door_designation(params)
    if tu_number is None:
        tu_number = get_tu_number(params)

    is_luke = is_luke_product(params)
    panels = int(params.get('panels', 1))
    door_type = str(params.get('door_type', 'ei60')).lower()

    panels_text = ('однопольный' if panels == 1 else 'двупольный') if is_luke else ('однопольная' if panels == 1 else 'двупольная')
    threshold_clause, _ = get_threshold_strings(params)
    opening_text = 'наружного открывания' if params.get('opening', 'outer') == 'outer' else 'внутреннего открывания'
    height = params.get('height', 2100)
    width = params.get('width', 900)
    leaf_depth = params.get('leaf_depth', 60)

    fire_rating = {
        'ei60': 'EI60', 'eis60': 'EIS60', 'eiws60': 'EIWS60', 'lpm_ei60': 'EI60'
    }.get(door_type, 'EI60')

    prefix_item = "Люк противопожарный металлический" if is_luke else "Дверь противопожарная металлическая"

    return (f"{prefix_item}, {panels_text}, {threshold_clause}, {opening_text} "
            f"{designation}, с пределом огнестойкости {fire_rating}, габаритными размерами {height}х{width}, мм, "
            f"толщина полотна {leaf_depth} мм соответствует требованиям ТУ {tu_number}.  "
            f"упакована согласно требованиям технической документации.")


# ============================================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ МОДИФИКАЦИИ DOCX
# ============================================================================

def _set_text(paragraph, new_text):
    """Заменяет текст абзаца, сохраняя форматирование первого run."""
    runs = paragraph.runs
    if not runs:
        paragraph.add_run(new_text)
        return
    runs[0].text = new_text
    for r in runs[1:]:
        r.text = ""


def _set_factory_number(paragraph, factory_number):
    """
    Устанавливает 'Заводской № <номер>', где номер выделен жирным шрифтом,
    сохраняя размер 8pt как в образцах.
    """
    runs = paragraph.runs
    if not runs:
        r1 = paragraph.add_run("Заводской № ")
        r2 = paragraph.add_run(str(factory_number))
        r2.bold = True
        return
    runs[0].text = "Заводской № "
    runs[0].bold = False
    if len(runs) > 1:
        runs[1].text = str(factory_number)
        runs[1].bold = True
        for r in runs[2:]:
            r.text = ""
    else:
        r2 = paragraph.add_run(str(factory_number))
        r2.bold = True


def _remove_highlights(doc):
    """Удаляет все желтые маркеры (w:highlight) из документа."""
    for p in doc.paragraphs:
        for r in p.runs:
            if r.font.highlight_color is not None:
                r.font.highlight_color = None
            if r._r.rPr is not None:
                for node in r._r.rPr.xpath("w:highlight"):
                    r._r.rPr.remove(node)
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                for p in cell.paragraphs:
                    for r in p.runs:
                        if r.font.highlight_color is not None:
                            r.font.highlight_color = None
                        if r._r.rPr is not None:
                            for node in r._r.rPr.xpath("w:highlight"):
                                r._r.rPr.remove(node)


# ============================================================================
# ГЛАВНЫЙ ГЕНЕРАТОР ПАСПОРТА
# ============================================================================

def generate_pasport_word(pasport_data, output_filename=None):
    """
    Генерирует официальный паспорт изделия в Word (.docx).
    """
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR, exist_ok=True)

    factory_number = str(pasport_data.get('factory_number', '000001'))
    if output_filename is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"Паспорт_{factory_number}_{timestamp}.docx"

    output_path = os.path.join(OUTPUT_DIR, output_filename)

    params = pasport_data.get('params', {})
    manufacture_date = pasport_data.get('manufacture_date', datetime.now())
    packaging_date = pasport_data.get('packaging_date', datetime.now())

    is_luke = is_luke_product(params)
    tu_number = pasport_data.get('tu_number') or get_tu_number(params)

    width = int(params.get('width', 900))
    height = int(params.get('height', 2100))
    leaf_depth = int(params.get('leaf_depth') or 60)
    door_type = str(params.get('door_type', 'ei60')).lower()
    glazing = params.get('glazing_type', 'none')
    has_glazing = glazing not in ('none', '', None)
    opening = params.get('opening', 'outer')

    designation = get_door_designation(params)
    designation_base = get_door_designation(params, include_dims=False)
    threshold_clause, threshold_spec = get_threshold_strings(params)

    fire_rating = {
        'ei60': 'EI60', 'eis60': 'EIS60', 'eiws60': 'EIWS60', 'lpm_ei60': 'EI60'
    }.get(door_type, 'EI60')

    manufacture_str = manufacture_date.strftime('%d.%m.%Y') if hasattr(manufacture_date, 'strftime') else str(manufacture_date)
    packaging_str = packaging_date.strftime('%d.%m.%Y') if hasattr(packaging_date, 'strftime') else str(packaging_date)

    # Выбор мастер-шаблона
    if is_luke:
        tmpl = TEMPLATE_LUKE_PATH if os.path.exists(TEMPLATE_LUKE_PATH) else FALLBACK_LUKE_PATH
    else:
        tmpl = TEMPLATE_DOOR_PATH if os.path.exists(TEMPLATE_DOOR_PATH) else FALLBACK_DOOR_PATH

    doc = Document(tmpl)
    paragraphs = doc.paragraphs

    # --- 1. Титульный лист ---
    item_title = "Люк противопожарный" if is_luke else "Дверь противопожарная"
    _set_text(paragraphs[80], f"{item_title} {designation}")

    # Обновление года на титульном листе (P[97])
    if len(paragraphs) > 97 and len(paragraphs[97].runs) > 0:
        year_str = str(datetime.now().year)
        old_p97_first = paragraphs[97].runs[0].text
        paragraphs[97].runs[0].text = re.sub(r'^\d{4}\s*г\.', f'{year_str} г.', old_p97_first)

    # --- 2. Раздел 1. ОСНОВНЫЕ СВЕДЕНИЯ ---
    _set_text(paragraphs[99], build_full_description(params, designation))
    item_word = "Люк" if is_luke else "Дверь"
    _set_text(paragraphs[100], f"{item_word} выпускается в соответствии с ТУ {tu_number}.")
    type_heading = "Тип люка" if is_luke else "Тип двери"
    _set_text(paragraphs[101], f"{type_heading} – {designation_base}.")
    _set_text(paragraphs[102], f"Условное обозначение – {designation},")
    _set_factory_number(paragraphs[103], factory_number)
    _set_text(paragraphs[104], f"Дата изготовления {manufacture_str} г.")

    # --- 3. Раздел 2. ТЕХНИЧЕСКИЕ ХАРАКТЕРИСТИКИ ---
    _set_text(paragraphs[108], f"Габаритные размеры по коробке (высота х ширина): {height}х{width}.")

    if has_glazing:
        gw = params.get('glass_width', 300)
        gh = params.get('glass_height', 400)
        _set_text(paragraphs[109], f"Размеры светопрозрачного заполнения (ширина х высота): - {gw}х{gh}")
        glass_key = params.get('glazing_type', 'pp_sm3_24')
        glass_desc = GLASS_DESCRIPTIONS.get(glass_key, GLASS_DESCRIPTIONS['pp_sm3_24'])
        _set_text(paragraphs[110], f"Светопрозрачное заполнение – {glass_desc} (ТУ {GLASS_TU_NUMBER}, ООО «Белгородская Дверная Компания», Россия).")
    else:
        _set_text(paragraphs[109], "Размеры светопрозрачного заполнения (ширина х высота): - ")
        _set_text(paragraphs[110], "Светопрозрачное заполнение – ")

    _set_text(paragraphs[111], f"Толщина полотна – {leaf_depth} мм.")
    op_spec = "наружный." if opening == 'outer' else "внутренний."
    _set_text(paragraphs[112], f"Тип открывания – {op_spec}")
    _set_text(paragraphs[113], f"Тип порога – {threshold_spec}")
    _set_text(paragraphs[114], f"Предел огнестойкости – {fire_rating}.")

    # --- 4. Разделы 4 и 6: обновление ссылок на ТУ ---
    tu_pattern = re.compile(r'25\.12\.10-\d{3}-\d{8}-\d{4}')
    for i in range(115, len(paragraphs)):
        p = paragraphs[i]
        if tu_pattern.search(p.text):
            # Точечная замена номера ТУ внутри run'ов
            for r in p.runs:
                if tu_pattern.search(r.text):
                    r.text = tu_pattern.sub(tu_number, r.text)

    # --- 5. Раздел 7: СВИДЕТЕЛЬСТВО О ПРИЕМКЕ ---
    acceptance_text = build_acceptance_text(params, designation, height, width, tu_number)
    for i, p in enumerate(paragraphs):
        if 'СВИДЕТЕЛЬСТВО О ПРИЕМКЕ' in p.text:
            for j in range(i + 1, min(i + 5, len(paragraphs))):
                if paragraphs[j].text.strip():
                    _set_text(paragraphs[j], acceptance_text)
                    break
            break

    # --- 6. Раздел 8: СВИДЕТЕЛЬСТВО ОБ УПАКОВКЕ ---
    packaging_text = build_packaging_text(params, designation, tu_number)
    for i, p in enumerate(paragraphs):
        if 'СВИДЕТЕЛЬСТВО ОБ УПАКОВКЕ' in p.text:
            for j in range(i + 1, min(i + 5, len(paragraphs))):
                if paragraphs[j].text.strip():
                    _set_text(paragraphs[j], packaging_text)
                    break
            break

    # --- 7. Дата упаковки ---
    for i in range(len(paragraphs) - 1, max(0, len(paragraphs) - 25), -1):
        if 'Дата упаковки' in paragraphs[i].text:
            _set_text(paragraphs[i], f"Дата упаковки   {packaging_str} г.")
            break

    # --- 8. Удаление всех желтых маркеров (w:highlight) ---
    _remove_highlights(doc)

    # Сохранение документа
    doc.save(output_path)
    return output_path


# ============================================================================
# БЫСТРЫЙ ТЕСТ ПРИ ПРЯМОМ ЗАПУСКЕ
# ============================================================================
if __name__ == "__main__":
    test_data = {
        'params': {
            'door_type': 'eis60',
            'panels': 2,
            'width': 1260,
            'height': 2030,
            'leaf_depth': 60,
            'metal_thickness': 1.2,
            'opening': 'outer',
            'opening_side': 'right',
            'threshold': '14mm',
            'glazing_type': 'pp_sm3_24',
            'glass_width': 300,
            'glass_height': 400,
            'color_ral': '7035',
        },
        'factory_number': '000129',
        'manufacture_date': datetime(2026, 9, 7),
        'packaging_date': datetime(2026, 9, 7),
    }

    out = generate_pasport_word(test_data)
    print(f"Generated passport: {out}")
