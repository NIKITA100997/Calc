"""
Калькулятор себестоимости межкомнатных дверей.

Отличие от calculator.py (противопожарные ПП) и metal_door_calculator.py (входные
металлические): межкомнатные двери не считаются "с нуля" из материалов — цена
берётся из прайса производителя на готовую линейку (опт VIP), к ней добавляются
допы (размер, цвет/остекление, фурнитура, погонаж). Источники: 8 файлов в папке
"Межкомнатные/" (один прайс на серию), у каждой серии свой формат прайса — единой
схемы "деталь+масштаб" тут нет, есть 4 разных шаблона (см. DOOR_SERIES ниже).

Реальный рабочий процесс (подтверждено пользователем): ищем в прайсе серии похожую
под ТЗ модель, донабираем допы, формируем КП; если подходящей модели нет — уходит
на индивидуальный просчёт технологу. Нестандартный размер (шаг 10мм) — это и есть
триггер "нет цены, только по запросу", встречается в прайсе почти всех серий.
"""
import math
import os

import interior_material_cost as imcost

# Фото моделей извлечены из тех же прайсов (openpyxl ws._images, сопоставлены по
# положению картинки относительно строки-заголовка модели) — см. interior_photos/{series}/{model_id}.
PHOTO_DIR = os.path.join(os.path.dirname(__file__), "interior_photos")


def get_model_photo(series_key, model_id):
    """Путь к фото модели, если извлекли из прайса, иначе None (напр. для Н-1 —
    там нет отдельных "моделей", комплект собирается из деталей)."""
    for ext in ("jpg", "png"):
        path = os.path.join(PHOTO_DIR, series_key, f"{model_id}.{ext}")
        if os.path.exists(path):
            return path
    return None


# ============================================================================
# Общие вспомогательные таблицы допов
# ============================================================================
TRIM_C = [
    ("Коробка мдф 75х32х2070 телескоп c уплотнителем", 410),
    ("Коробка сендвич (мдф/фанера/мдф) 75х32х2070 телескоп c уплотнителем", None),
    ("Наличник 8х70х2150 телескоп", 205),
    ("Добор телескоп 100х2070мм", 255),
    ("Добор телескоп 150х2070мм", 335),
    ("Добор телескоп 200х2070мм", 425),
    ("Планка стартовая 22х40х2070", 330),
    ("Планка притворная 40х10х2070", 260),
    ("Планка для дверей купе 130х16х2070", 580),
]
TRIM_PET = [
    ("Коробка мдф 75х32х2070 телескоп c уплотнителем", 410),
    ("Наличник 8х70х2150 телескоп", 205),
    ("Добор телескоп 100х2070мм", 255),
    ("Добор телескоп 150х2070мм", 335),
    ("Добор телескоп 200х2070мм", 425),
    ("Планка стартовая 22х40х2070", 330),
    ("Планка притворная 40х10х2070", 260),
    ("Планка для дверей купе 130х16х2070", 580),
]
TRIM_A_1 = [
    ("Коробка сендвич (мдф/фанера/мдф) 79х36х2070 телескоп c уплотнителем", 565),
    ("Коробка мдф 79х36х2070 телескоп c уплотнителем", 465),
    ("Наличник 8х70х2150 телескоп", 170),
    ("Добор телескоп 100х2070мм", 215),
    ("Добор телескоп 150х2070мм", 275),
    ("Добор телескоп 200х2070мм", 360),
]
TRIM_A_2 = [
    ("Коробка сендвич (мдф/фанера/мдф) 79х36х2070 телескоп c уплотнителем", 595),
    ("Коробка мдф 79х36х2070 телескоп c уплотнителем", 495),
    ("Наличник 8х70х2150 телескоп", 185),
    ("Добор телескоп 100х2070мм", 235),
    ("Добор телескоп 150х2070мм", 305),
    ("Добор телескоп 200х2070мм", 385),
]
TRIM_A_3 = [
    ("Коробка сендвич (мдф/фанера/мдф) 79х36х2070 телескоп c уплотнителем", 625),
    ("Коробка мдф 79х36х2070 телескоп c уплотнителем", 525),
    ("Наличник 8х70х2150 телескоп", 205),
    ("Добор телескоп 100х2070мм", 255),
    ("Добор телескоп 150х2070мм", 335),
    ("Добор телескоп 200х2070мм", 425),
]

PET_COLORS = ["ПЭТ белый (white silk)", "ПЭТ бежевый (cream silk)",
              "ПЭТ светло-серый (grey silk)", "ПЭТ тёмно-серый (strormy silk)"]

# Серия M (экошпон) — 3 ценовых уровня погонажа/короба по группе цвета корпуса
# (см. decor_tiers у самой серии ниже — индекс группы указывает, какая из этих
# 3 таблиц используется). Источник: "Межкомнатные/Прайс межкомнатка_Опт
# VIP_25.11.25 (1).xlsx". Подтверждено пользователем 2026-07-27.
TRIM_M_1 = [
    ("Коробка мдф 75х32х2070 телескоп c уплотнителем", 350),
    ("Коробка сендвич (мдф/фанера/мдф) 75х32х2070 телескоп c уплотнителем", None),
    ("Наличник 8х70х2150 телескоп", 170),
    ("Добор телескоп 100х2070мм", 215),
    ("Добор телескоп 150х2070мм", 275),
    ("Добор телескоп 200х2070мм", 360),
    ("Планка стартовая 22х40х2070", 280),
    ("Планка притворная 40х10х2070", 220),
    ("Планка для дверей купе 130х16х2070", 470),
    ("Плинтус МДФ 16х80х2070", 350),
    ("Планка соединительная двп 4х30х2050", 40),
]
TRIM_M_2 = [
    ("Коробка мдф 75х32х2070 телескоп c уплотнителем", 375),
    ("Коробка сендвич (мдф/фанера/мдф) 75х32х2070 телескоп c уплотнителем", None),
    ("Наличник 8х70х2150 телескоп", 185),
    ("Добор телескоп 100х2070мм", 235),
    ("Добор телескоп 150х2070мм", 305),
    ("Добор телескоп 200х2070мм", 385),
    ("Планка стартовая 22х40х2070", 300),
    ("Планка притворная 40х10х2070", 240),
    ("Планка для дверей купе 130х16х2070", 520),
    ("Плинтус МДФ 16х80х2070", 370),
]
TRIM_M_3 = [
    ("Коробка мдф 75х32х2070 телескоп c уплотнителем", 410),
    ("Коробка сендвич (мдф/фанера/мдф) 75х32х2070 телескоп c уплотнителем", None),
    ("Наличник 8х70х2150 телескоп", 205),
    ("Добор телескоп 100х2070мм", 255),
    ("Добор телескоп 150х2070мм", 335),
    ("Добор телескоп 200х2070мм", 425),
    ("Планка стартовая 22х40х2070", 330),
    ("Планка притворная 40х10х2070", 260),
    ("Планка для дверей купе 130х16х2070", 580),
    ("Плинтус МДФ 16х80х2070", 390),
]

# Вилки высот/наценок — подтверждено, что суммы РАЗНЫЕ у серии А против остальных
SIZE_BRACKET_SETS = {
    "std": {
        "heights": [("1600–1950 мм", 1500), ("2050–2300 мм", 3000)],
        "leaf900": 100, "trim_over_2400_pct": 0.5,
    },
    "a": {
        "heights": [("1600–1950 мм", 4000), ("2050–2300 мм", 5000)],
        "leaf900": 100, "trim_over_2400_pct": None,
    },
}

# ============================================================================
# Серии — 4 разных "формы" прайса, см. docstring выше.
# type: 'variants' (модель + варианты остекления/отделки, своя цена у каждого),
#       'colors'   (модель + цвет ПЭТ-плёнки, цвет включён без наценки),
#       'parts'    (Н-1 — скрытый монтаж, комплект собирается из деталей).
# ============================================================================
DOOR_SERIES = {
    "s": {
        "label": "С", "tpl": "остекление", "type": "variants",
        "hint": "Полипропилен Аляска / Манхэттен / Магнолия — цвет корпуса включён в "
                "базовую цену, отдельно выбирается только остекление.",
        "models": [
            {"id": "s3", "name": "С-3", "variants": [
                ("Стекло прозрачное", 6150), ("Стекло сатин", 6400), ("Стекло сатин бронза/графит", 6950)]},
            {"id": "s4", "name": "С-4", "variants": [
                ("Стекло прозрачное", 6150), ("Стекло сатин", 6400), ("Стекло сатин бронза/графит", 6950)]},
            {"id": "s5", "name": "С-5", "variants": [
                ("Стекло прозрачное", 6650), ("Стекло сатин", 6900), ("Стекло сатин бронза/графит", 7450)]},
            {"id": "s6", "name": "С-6", "variants": [
                ("Стекло прозрачное", 6650), ("Стекло сатин", 6900), ("Стекло сатин бронза/графит", 7450)]},
        ],
        "trim": [{"title": "Полипропилен Аляска / Манхэттен / Магнолия", "items": TRIM_C}],
        "size_bracket_set": "std",
    },
    "a": {
        "label": "А", "tpl": "остекление", "type": "variants",
        "hint": "Кромка хром (или чёрная, доп.). Цвет корпуса и фурнитура — отдельные допы ниже.",
        "models": [
            {"id": "a1", "name": "А-1", "variants": [
                ("Зеркало с фацетом, кромка хром", 8300), ("Стекло монолак с фацетом, кромка хром", 8400),
                ("Зеркало матовое с фацетом (сатин графит/бронза), кромка хром", 8600)]},
            {"id": "a2", "name": "А-2", "variants": [
                ("Зеркало с фацетом, кромка хром", 8700), ("Стекло монолак с фацетом, кромка хром", 8800),
                ("Зеркало матовое с фацетом (сатин графит/бронза), кромка хром", 9000)]},
            {"id": "a3", "name": "А-3", "variants": [
                ("Зеркало с фацетом, кромка хром", 8400), ("Стекло монолак с фацетом, кромка хром", 8500),
                ("Зеркало матовое с фацетом (сатин графит/бронза), кромка хром", 8700)]},
            {"id": "a4", "name": "А-4", "variants": [
                ("Зеркало с фацетом, кромка хром", 8800), ("Стекло монолак с фацетом, кромка хром", 9000),
                ("Зеркало матовое с фацетом (сатин графит/бронза), кромка хром", 9300)]},
            {"id": "a5", "name": "А-5", "variants": [("А-5 ДГ (глухое полотно)", 7600)]},
            {"id": "a6", "name": "А-6", "variants": [
                ("Зеркало с фацетом, кромка хром", 9100), ("Стекло монолак с фацетом, кромка хром", 9500),
                ("Зеркало матовое с фацетом (сатин графит/бронза), кромка хром", 10100)]},
            {"id": "a7", "name": "А-7", "variants": [
                ("Зеркало с фацетом, кромка хром", 8800), ("Стекло монолак с фацетом, кромка хром", 9000),
                ("Зеркало матовое с фацетом (сатин графит/бронза), кромка хром", 9300)]},
            {"id": "a8", "name": "А-8", "variants": [
                ("Зеркало с фацетом, кромка хром", 8700), ("Стекло монолак с фацетом, кромка хром", 8800),
                ("Зеркало матовое с фацетом (сатин графит/бронза), кромка хром", 9000)]},
            {"id": "a9", "name": "А-9 (двухцветное полотно +3000₽ — не входит в допы, учтите отдельно)",
             "variants": [
                ("Зеркало с фацетом, кромка хром", 8300), ("Стекло монолак с фацетом, кромка хром", 8400),
                ("Зеркало матовое с фацетом (сатин графит/бронза), кромка хром", 8600)]},
            {"id": "a10", "name": "А-10", "variants": [
                ("Молдинг хром, кромка хром", 7900), ("Молдинг чёрный, кромка чёрная", 8400)]},
        ],
        "trim": [
            {"title": "Белый Бланко / Дуб Болтон / Бетон светлый-тёмный / Орех (+0₽)", "items": TRIM_A_1},
            {"title": "Ясень Ривьера Айс/Грей / Дуб седой Т / Лиственница Т / Орех тёмный Т / Бетон Снежный (+200₽)",
             "items": TRIM_A_2},
            {"title": "Бетон Краколет / ПП Аляска / ПП Манхэттен (+600₽)", "items": TRIM_A_3},
        ],
        "decor_tiers": [
            ("Белый Бланко / Дуб Болтон / Бетон светлый-тёмный / Орех", 0, 0),
            ("Ясень Ривьера Айс/Грей / Дуб седой Т / Лиственница Т / Орех тёмный Т / Бетон Снежный", 200, 1),
            ("Бетон Краколет / ПП Аляска / ПП Манхэттен", 600, 2),
        ],
        "hardware_checks": [("Кромка чёрная", 300), ("Магнитная защёлка", 600)],
        "hardware_radio": [
            ("Петли AGB ECLIPSE 2.0 мат.хром (2шт) с врезкой", 3600),
            ("Петли AGB ECLIPSE 2.0 чёрные (2шт) с врезкой", 4200),
            ("Врезка под петли AGB ECLIPSE 2.0 (шт)", 500),
        ],
        "size_bracket_set": "a",
    },
    "pet": {
        "label": "ПЭТ", "tpl": "цвет плёнки", "type": "colors",
        "hint": "Цена — за модель, независимо от выбранного цвета ПЭТ-плёнки (включены все 4 без наценки).",
        "colors": PET_COLORS,
        "models": [
            {"id": "m87", "name": "М-87", "price": 3300},
            {"id": "m81", "name": "М-81, стекло чёрный глянец", "price": 3450},
            {"id": "m83", "name": "М-83, стекло сатин", "price": 3500},
            {"id": "mg80", "name": "МГ-80 Нео", "price": 5100},
            {"id": "mg82", "name": "МГ-82", "price": 5300},
            {"id": "mg84", "name": "МГ-84", "price": 5550},
            {"id": "m86", "name": "М-86", "price": 6000},
            {"id": "mg22", "name": "МГ-22", "price": 4700},
            {"id": "mg72", "name": "МГ-72", "price": 6500},
        ],
        "trim": [{"title": "ПЭТ белый / бежевый / светло-серый / тёмно-серый", "items": TRIM_PET}],
        "size_bracket_set": "std",
    },
    "monpet": {
        "label": "МОН-ПЭТ", "tpl": "цвет плёнки", "type": "colors",
        "hint": "Цена — за модель, цвет ПЭТ-плёнки включён. У МОН-23 в прайсе есть доп. апгрейд "
                "«стекло сатин графит» (+500₽) — учитывайте вручную через декоративный элемент при необходимости.",
        "colors": PET_COLORS,
        "models": [
            {"id": "mon36", "name": "МОН-36, стекло сатин", "price": 6500},
            {"id": "mon22", "name": "МОН-22, стекло сатин", "price": 6700},
            {"id": "mon23", "name": "МОН-23, стекло сатин", "price": 6900},
        ],
        "trim": [{"title": "ПЭТ белый / бежевый / светло-серый / тёмно-серый / светло-коричневый",
                  "items": TRIM_PET}],
        "size_bracket_set": "std",
    },
    "vpet": {
        "label": "В-ПЭТ", "tpl": "кромка ABS", "type": "variants",
        "hint": "Кромка ABS чёрная. В прайсе нет отдельной вилки под нестандартные размеры — "
                "уточняйте у поставщика/менеджера отдельно.",
        "models": [
            {"id": "v5", "name": "В-5", "variants": [("ПЭТ", 4300)]},
            {"id": "v9", "name": "В-9, чёрное стекло", "variants": [("ПЭТ", 5100)]},
            {"id": "v10", "name": "В-10, молдинг 5×3 чёрный", "variants": [("ПЭТ", 4500)]},
            {"id": "v11", "name": "В-11, чёрное стекло", "variants": [("ПЭТ", 5100)]},
            {"id": "v13", "name": "В-13, молдинг 5×3 чёрный", "variants": [("ПЭТ", 4500)]},
            {"id": "v14", "name": "В-14, молдинг 5×3 чёрный", "variants": [("ПЭТ", 4500)]},
            {"id": "v15", "name": "В-15, молдинг 5×3 чёрный", "variants": [("ПЭТ", 4500)]},
            {"id": "v16", "name": "В-16, молдинг 5×3+3×3 чёрный", "variants": [("ПЭТ", 4500)]},
            {"id": "v17", "name": "В-17, молдинг 5×3 чёрный", "variants": [("ПЭТ", 4500)]},
            {"id": "v19", "name": "В-19, молдинг 5×3 чёрный", "variants": [("ПЭТ", 4500)]},
            {"id": "v28", "name": "В-28", "variants": [("ПЭТ", 4800)]},
            {"id": "v34", "name": "В-34", "variants": [("ПЭТ", 4800)]},
        ],
        "trim": [{"title": "ПЭТ белый/бежевый/светло-коричневый/светло-серый/тёмно-серый",
                  "items": TRIM_PET}],
        "size_bracket_set": None,
    },
    "epet": {
        "label": "Е-ПЭТ", "tpl": "кромка алюминий", "type": "variants",
        "hint": "Кромка алюминий чёрная (прочнее ABS у серии В, отсюда цена выше). "
                "В прайсе тоже нет вилки под нестандартные размеры.",
        "models": [
            {"id": "e5", "name": "Е-5", "variants": [("ПЭТ", 5600)]},
            {"id": "e9", "name": "Е-9, чёрное стекло", "variants": [("ПЭТ", 6400)]},
            {"id": "e10", "name": "Е-10, молдинг 5×3 чёрный", "variants": [("ПЭТ", 5800)]},
            {"id": "e11", "name": "Е-11, чёрное стекло", "variants": [("ПЭТ", 6400)]},
            {"id": "e13", "name": "Е-13, молдинг 5×3 чёрный", "variants": [("ПЭТ", 5800)]},
            {"id": "e14", "name": "Е-14, молдинг 5×3 чёрный", "variants": [("ПЭТ", 5800)]},
            {"id": "e15", "name": "Е-15, молдинг 5×3 чёрный", "variants": [("ПЭТ", 5800)]},
            {"id": "e16", "name": "Е-16, молдинг 5×3+3×3 чёрный", "variants": [("ПЭТ", 5800)]},
            {"id": "e17", "name": "Е-17, молдинг 5×3 чёрный", "variants": [("ПЭТ", 5800)]},
            {"id": "e19", "name": "Е-19, молдинг 5×3 чёрный", "variants": [("ПЭТ", 5800)]},
            {"id": "e28", "name": "Е-28", "variants": [("ПЭТ", 6100)]},
            {"id": "e34", "name": "Е-34", "variants": [("ПЭТ", 6100)]},
        ],
        "trim": [{"title": "ПЭТ белый/бежевый/светло-коричневый/светло-серый/тёмно-серый",
                  "items": TRIM_PET}],
        "size_bracket_set": None,
    },
    "n1": {
        "label": "Н-1", "tpl": "скрытый монтаж", "type": "parts",
        "hint": "Дверь скрытого монтажа (короб заподлицо со стеной, скрытые петли) — готовой "
                "«модели» нет, комплект собирается из отдельных позиций.",
        "leaf900": 100,
        "configs": {
            "НО (наружное открывание)": {
                "leaf": {"name": "Полотно под покраску, врезка PL410, 40мм, кромка хром",
                         "sizes": ["600×2000", "700×2000", "800×2000"], "price": 5700, "edge_black": 200},
                "box": {"name": "Комплект коробки 74×30, цвет профиля хром", "price": 5500, "color_black": 500},
                "threshold": {"name": "Порог коробки 74×30", "price": 1100, "color_black": 200},
                "hinges": [
                    ("Скрытые AGB ECLIPSE 2.0 мат.хром (2шт) с врезкой", 2600),
                    ("Скрытые AGB ECLIPSE 2.0 чёрные (2шт) с врезкой", 2800),
                    ("Врезка под петли заказчика (1шт)", 500),
                ],
                "latch": {"name": "Магнитная защёлка PL410 SN (или аналог)", "price": 500},
            },
            "ВО (внутреннее открывание)": {
                "leaf": {"name": "Полотно под покраску, врезка PL410, 42мм, кромка хром",
                         "sizes": ["600×2000", "700×2000", "800×2000"], "price": 5700, "edge_black": 200},
                "box": {"name": "Комплект коробки 38×24, цвет профиля хром", "price": 5500, "color_black": 500},
                "threshold": {"name": "Порог коробки 38×24", "price": 1100, "color_black": 200},
                "hinges": [
                    ("Скрытые AGB ECLIPSE 3.0 мат.хром (2шт) с врезкой", 2600),
                    ("Скрытые AGB ECLIPSE 3.0 чёрные (2шт) с врезкой", 2800),
                    ("Врезка под петли заказчика (1шт)", 500),
                ],
                "latch": {"name": "Магнитная защёлка PL410 SN (или аналог)", "price": 500},
            },
        },
    },
    "m": {
        "label": "M (экошпон)", "tpl": "остекление/цвет", "type": "variants",
        "hint": "Цена — за модель+вариант вставки; отдельно выбирается группа цвета корпуса "
                "(влияет на доплату и на тип погонажа/короба ниже).",
        "models": [
            {"id": "m1", "name": "М-1", "variants": [("ДО Стекло Сатин белый", 3200), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3300)]},
            {"id": "m2", "name": "М-2", "variants": [("ДО Стекло Сатин белый", 3400), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3500)]},
            {"id": "m3", "name": "М-3", "variants": [("ДО Стекло Сатин белый", 3500), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3600)]},
            {"id": "m4", "name": "М-4", "variants": [("ДО Стекло Сатин белый", 3500), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3600)]},
            {"id": "m5", "name": "М-5", "variants": [("ДО Стекло Сатин белый", 3600), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3700)]},
            {"id": "m6", "name": "М-6", "variants": [("ДО Стекло Сатин белый", 3400), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3500)]},
            {"id": "m7", "name": "М-7", "variants": [("ДО Стекло Сатин белый", 3500), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3600)]},
            {"id": "m8", "name": "М-8", "variants": [("ДО Стекло Сатин белый", 3600), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3700)]},
            {"id": "m11", "name": "М-11", "variants": [("ДО Стекло Сатин белый", 3200), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3300)]},
            {"id": "m12", "name": "М-12", "variants": [("ДО Стекло Сатин белый", 3600), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3700)]},
            {"id": "m13", "name": "М-13", "variants": [("ДГ", 3200)]},
            {"id": "m14", "name": "М-14", "variants": [("ДО Стекло Сатин белый", 3600), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3700)]},
            {"id": "m20", "name": "М-20", "variants": [("ДО Стекло Сатин белый", 3500), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3600)]},
            {"id": "m21", "name": "М-21", "variants": [("ДГ", 3700)]},
            {"id": "mo21", "name": "МО-21", "variants": [("ДО Стекло Сатин белый", 3900), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 4100)]},
            {"id": "m27", "name": "М-27", "variants": [("Ясень Ривьера Айс Стекло Зеркало", 4000), ("Ясень Ривьера Айс Стекло зеркало сатин, зеркало сатин графит", 4200)]},
            {"id": "m28", "name": "М-28", "variants": [("Дуб Филадельфия Коньяк Стекло Черное", 4000)]},
            {"id": "m30", "name": "М-30", "variants": [("Клен Экрю Стекло Бронза Сатин", 3800)]},
            {"id": "m31", "name": "М-31", "variants": [("Ясень Ривьера Грей Стекло Черное", 3800)]},
            {"id": "m39", "name": "М-39", "variants": [("ДО Стекло Сатин белый", 4200), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 4300)]},
            {"id": "m44", "name": "М-44", "variants": [("ДО Стекло Сатин белый", 3700), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3800)]},
            {"id": "m46", "name": "М-46", "variants": [("ДО Стекло Сатин белый", 3700), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3800)]},
            {"id": "m50", "name": "М-50", "variants": [("ДО Стекло Сатин белый", 3700), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3800)]},
            {"id": "m58", "name": "М-58", "variants": [("ДО Стекло Сатин белый", 3700), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3800)]},
            {"id": "m63_f10", "name": "М-63/ф10", "variants": [("ДО Стекло зеркало ПП Аляска", 5100)]},
            {"id": "m65", "name": "М-65", "variants": [("ДО Стекло Сатин белый", 3500), ("ДО Стекло Лакобель, сатин бронза, сатин графит", 3600)]},
            {"id": "mg22", "name": "МГ-22", "variants": [("ДГ", 4700), ("Полипропилен Аляска, Полипропилен Грей*", 4700)]},
            {"id": "mo22", "name": "МО-22", "variants": [("ДО Стекло Сатин, узор на стекле", 4700), ("ДО Стекло Сатин Бронза, узор на стекле", 5100), ("Полипропилен Аляска, Полипропилен Грей*, стекло сатин, узор У-1*", 4700)]},
            {"id": "mg23", "name": "МГ-23", "variants": [("ДГ", 5000)]},
            {"id": "mo23", "name": "МО-23", "variants": [("ДО Стекло Сатин, узор на стекле", 5000), ("ДО Стекло Сатин Бронза, узор на стекле", 5400)]},
            {"id": "mg25", "name": "МГ-25", "variants": [("Капучино", 4100)]},
            {"id": "mg35", "name": "МГ-35", "variants": [("ДГ", 4500), ("ДГ ПП Аляска, ПП Грей*", 4500)]},
            {"id": "mo35", "name": "МО-35", "variants": [("ДО Стекло Сатин, узор на стекле", 4500), ("ДО Стекло Сатин бронза, узор на стекле", 4800)]},
            {"id": "mg36", "name": "МГ-36", "variants": [("ДГ", 4500), ("ДГ ПП Аляска, ПП Грей*", 4500)]},
            {"id": "mg38", "name": "МГ-38", "variants": [("ДГ", 4500), ("ДГ ПП Аляска, ПП Грей*", 4500)]},
            {"id": "mg72", "name": "МГ-72", "variants": [("Полипропилен Аляска", 6500)]},
            {"id": "mo72", "name": "МО-72", "variants": [("Полипропилен Аляска", 6500)]},
            {"id": "mg76", "name": "МГ-76", "variants": [("Полипропилен Аляска", 6500)]},
        ],
        "trim": [
            {"title": "Бьянко / Белый Бланко / Капучино / Венге / Дуб Болтон / Орех / Дуб дымчатый / "
                      "Дуб золотой / Бетон светлый-тёмный (+0₽)", "items": TRIM_M_1},
            {"title": "Дуб Шале графит / Дуб коньячный / Филадельфия крем-грей / Бетон снежный / "
                      "Ясень Ривьера Айс-Грей / Клён Экрю / Санторини белый / Белое дерево / "
                      "Дуб Арктик-Пацифик горизонт (+200₽)", "items": TRIM_M_2},
            {"title": "Полипропилен Аляска / Грей / Магнолия / Роял вуд белый (+600/+800₽)", "items": TRIM_M_3},
        ],
        "decor_tiers": [
            ("Бьянко, Белый Бланко, Капучино, Венге, Дуб Болтон, Орех, Дуб дымчатый, Дуб золотой, "
             "Бетон светлый, Бетон тёмный", 0, 0),
            ("Дуб Шале графит, Дуб коньячный, Филадельфия крем, Филадельфия грей, Бетон снежный, "
             "Ясень Ривьера Айс, Ясень Ривьера Грей, Клён Экрю, Санторини белый, Белое дерево, "
             "Дуб Арктик горизонт, Дуб Пацифик горизонт", 200, 1),
            ("Полипропилен Аляска, Полипропилен Грей, Полипропилен Магнолия", 600, 2),
            ("Роял вуд белый", 800, 2),
        ],
        "size_bracket_set": "std",
    },
}

DEFAULT_MARGIN_PERCENT = 0.20
DEFAULT_OVERHEAD = 500


def get_series(series_key):
    return DOOR_SERIES.get(series_key)


def get_model(series_key, model_id):
    s = get_series(series_key)
    if not s or "models" not in s:
        return None
    return next((m for m in s["models"] if m["id"] == model_id), None)


def get_material_cost_estimate(model_id, width_mm, height_mm, load_factor=None,
                                recipe_overrides=None, **kwargs):
    """Справочная себестоимость по материалам (см. interior_material_cost.py), если для
    данной модели есть BOM-рецепт — иначе None. НЕ используется в calculate_cost()/КП,
    это отдельный расчёт для сверки маржи с прайс-based ценой. **kwargs — доп. параметры
    рецепта (напр. glass_color для М-1). load_factor — коэффициент загрузки производства
    для трудозатрат (см. imcost.get_labor_cost_estimate/PRODUCTION_LOAD_FACTOR), по
    умолчанию imcost.PRODUCTION_LOAD_FACTOR. Труд пока покрывает только Стоевую/
    Поперечную (этап 1 регламента) — добавляется в total_cost поверх материалов.
    recipe_overrides — {part_id: {field: value}} из database.get_recipe_overrides(model_id)
    (пилот Фазы 4, только m1/mg22/s4, см. imcost.RECIPE_OVERRIDE_SUPPORTED_MODELS) —
    передаётся дальше в рецепт ТОЛЬКО для поддерживаемых моделей, иначе игнорируется
    (остальные ~79 рецептов не принимают этот kwarg)."""
    recipe = imcost.LEAF_RECIPES.get(model_id)
    if not recipe:
        return None
    if recipe_overrides and model_id in imcost.RECIPE_OVERRIDE_SUPPORTED_MODELS:
        kwargs['recipe_overrides'] = recipe_overrides
    result = recipe(width_mm, height_mm, **kwargs)
    labor = imcost.get_labor_cost_estimate(load_factor)
    result["labor"] = labor["parts"]
    result["labor_total"] = labor["total"]
    result["total_cost"] = result["total_cost"] + labor["total"]
    return result


def get_base_price(series_key, model_id, variant_idx=None):
    """Цена конкретной модели/варианта БЕЗ допов (короб, петли, порог, доборы, вилка по
    высоте, наценка за цвет корпуса, погонаж) — для внешних интеграций, которым нужна
    только цена дизайна полотна (напр. отделка входных дверей по дизайну межкомнатной)."""
    s = get_series(series_key)
    model = get_model(series_key, model_id)
    if not s or not model:
        return None
    if s["type"] == "variants":
        if variant_idx is None or not (0 <= variant_idx < len(model["variants"])):
            return None
        name, price = model["variants"][variant_idx]
        return price, f'{model["name"]} — {name}'
    if s["type"] == "colors":
        return model["price"], model["name"]
    return None


# ============================================================================
# Универсальная фурнитура Ajax — доступна для ЛЮБОЙ серии (не завязана на
# hardware_checks/hardware_radio серии А, которые про AGB/магнитную защёлку).
# Цены сверены с реальным КП БДК (07.07, межкомнатные) — подтверждено
# пользователем 2026-07-22. Защёлка — 326.38₽ (устоявшаяся цена по КП,
# встречается 12+ раз; 320₽ была в самой первой позиции того же КП, похоже на
# черновую/раннюю цифру).
DOOR_STOPPER_PUNTO = ("Ограничитель Punto дверной напольный DFIX/F50 (DS PF-50) SN-3 мат.никель", 75.6)
HINGE_AJAX = ("Петля Ajax универсальная без врезки IN4000W SN (100/P-2B 100x2,3) мат.никель", 40)
HANDLE_AJAX = ("Ручка Ajax раздельная K.JK51.IND POLUS SN/CP-3 мат.никель/хром (AL руч.)", 294)
LATCH_AJAX = ("Защёлка Ajax врезная PLASTLP45-8 (LP45-8) SN мат.никель", 326.38)
HINGE_AJAX_QTY_OPTIONS = [0, 2, 3, 4]


def calculate_cost(params):
    """Считает позицию межкомнатной двери. Возвращает dict с 'blocked'=True (нестандарт —
    уходит технологу, цены нет) или полной раскладкой articles/total_cost/selling_price."""
    series_key = params.get("series")
    s = get_series(series_key)
    if not s:
        return {"blocked": True, "reason": "series_not_found", "articles": {}}

    if params.get("nonstd"):
        return {"blocked": True, "reason": "nonstandard_size", "articles": {}}

    articles = {}

    if s["type"] == "variants":
        model = get_model(series_key, params.get("model_id"))
        variant_idx = params.get("variant_idx")
        if model and variant_idx is not None:
            name, price = model["variants"][variant_idx]
            articles[f'{model["name"]} — {name}'] = {"sum": price, "unit": ""}
    elif s["type"] == "colors":
        model = get_model(series_key, params.get("model_id"))
        if model:
            color_idx = params.get("color_idx")
            color = s["colors"][color_idx] if color_idx is not None else ""
            articles[model["name"] + (f" — {color}" if color else "")] = {"sum": model["price"], "unit": ""}
    elif s["type"] == "parts":
        cfg_name = params.get("n1_cfg") or next(iter(s["configs"]))
        cfg = s["configs"][cfg_name]
        articles[cfg["leaf"]["name"]] = {"sum": cfg["leaf"]["price"], "unit": ""}
        if params.get("n1_leaf900"):
            articles["Полотно 900мм"] = {"sum": s["leaf900"], "unit": ""}
        if params.get("n1_edge"):
            articles["Кромка чёрная"] = {"sum": cfg["leaf"]["edge_black"], "unit": ""}
        articles[cfg["box"]["name"]] = {"sum": cfg["box"]["price"], "unit": ""}
        if params.get("n1_color"):
            articles["Цвет профиля чёрный (короб)"] = {"sum": cfg["box"]["color_black"], "unit": ""}
        articles[cfg["threshold"]["name"]] = {"sum": cfg["threshold"]["price"], "unit": ""}
        if params.get("n1_thcolor"):
            articles["Цвет профиля чёрный (порог)"] = {"sum": cfg["threshold"]["color_black"], "unit": ""}
        hinge_idx = params.get("n1_hinge")
        if hinge_idx is not None:
            hname, hprice = cfg["hinges"][hinge_idx]
            articles[hname] = {"sum": hprice, "unit": ""}
        if params.get("n1_latch"):
            articles[cfg["latch"]["name"]] = {"sum": cfg["latch"]["price"], "unit": ""}

    # --- Размерная вилка (высота + полотно 900мм) — не для 'parts' (там 900мм своя логика выше) ---
    bracket_set_key = s.get("size_bracket_set")
    if s["type"] != "parts" and bracket_set_key:
        bset = SIZE_BRACKET_SETS[bracket_set_key]
        height_idx = params.get("height_idx")
        if height_idx is not None:
            label, add = bset["heights"][height_idx]
            articles[f"Высота {label}"] = {"sum": add, "unit": ""}
        if params.get("leaf900"):
            articles["Полотно 900мм"] = {"sum": bset["leaf900"], "unit": ""}

    # --- Цветовая группа корпуса (только там, где есть decor_tiers, напр. серия А) ---
    decor_tier_idx = params.get("decor_tier_idx")
    if s.get("decor_tiers") and decor_tier_idx is not None:
        label, add, _trim_idx = s["decor_tiers"][decor_tier_idx]
        articles["Цветовая группа корпуса"] = {"sum": add, "unit": label}

    # --- Фурнитура (checks + radio, только серия А) ---
    hw_check = params.get("hw_check", {})
    for i, (name, price) in enumerate(s.get("hardware_checks", [])):
        if hw_check.get(i):
            articles[name] = {"sum": price, "unit": ""}
    hw_radio = params.get("hw_radio")
    if s.get("hardware_radio") and hw_radio is not None:
        name, price = s["hardware_radio"][hw_radio]
        articles[name] = {"sum": price, "unit": ""}

    # --- Универсальная фурнитура Ajax — доступна для ЛЮБОЙ серии, не зависит
    # от hardware_checks/hardware_radio (те про AGB/магнитную защёлку серии А).
    # Подтверждено пользователем 2026-07-22 (по реальному КП БДК).
    if params.get("has_stopper"):
        name, price = DOOR_STOPPER_PUNTO
        articles[name] = {"sum": price, "unit": ""}
    hinge_ajax_qty = params.get("hinge_ajax_qty", 0)
    if hinge_ajax_qty:
        name, price = HINGE_AJAX
        articles[f"{name} ×{hinge_ajax_qty}"] = {"sum": round(price * hinge_ajax_qty), "unit": ""}
    if params.get("has_handle_ajax"):
        name, price = HANDLE_AJAX
        articles[name] = {"sum": price, "unit": ""}
    if params.get("has_latch_ajax"):
        name, price = LATCH_AJAX
        articles[name] = {"sum": price, "unit": ""}

    # --- Погонаж (с учётом фильтра по цветовой группе, если она есть) ---
    # Кол-во на дверь может быть дробным (напр. 2.5 короба/дверь — короб кроится
    # на несколько дверей сразу), но закупается ЦЕЛОЕ число комплектов НА ВСЮ
    # ПАРТИЮ (batch_qty дверей на эту модель), округление вверх, себестоимость
    # которых делится обратно поровну на дверь — тот же приём, что раскрой
    # металла партией в metal_door_calculator.py. Пример, подтверждённый
    # пользователем 2026-07-28: 29 дверей × 2.5 короба/дверь = 72.5 → реально
    # уйдёт 73 короба, себестоимость которых размазывается на все 29 дверей
    # (а не считается наивно 2.5×цена на дверь).
    trim_tables = s.get("trim") or []
    if s.get("decor_tiers"):
        trim_tables = [trim_tables[s["decor_tiers"][decor_tier_idx][2]]] if decor_tier_idx is not None else []
    trim_qty = params.get("trim_qty", {})
    batch_qty = max(params.get("batch_qty", 1), 1)
    trim_subtotal = 0
    for tbl in trim_tables:
        for i, (name, price) in enumerate(tbl["items"]):
            qty = trim_qty.get(f"{tbl['title']}|{i}", 0)
            if qty and price is not None:
                units_needed = math.ceil(qty * batch_qty - 1e-9)
                cost_per_door = (units_needed * price) / batch_qty
                unit_note = tbl["title"] if batch_qty == 1 else (
                    f"{tbl['title']} ({units_needed} шт. на партию {batch_qty} дв.)")
                articles[f"{name} ×{qty}"] = {"sum": round(cost_per_door), "unit": unit_note}
                trim_subtotal += cost_per_door

    total_before_trim_pct = sum(a["sum"] for a in articles.values())

    # --- Наценка за длинный погонаж (>2400мм), в % от текущего итога — только 'std' вилка ---
    if params.get("long_trim") and bracket_set_key:
        bset = SIZE_BRACKET_SETS[bracket_set_key]
        pct = bset.get("trim_over_2400_pct")
        if pct and total_before_trim_pct > 0:
            add = round(total_before_trim_pct * pct)
            articles[f"Погонаж до 2400мм (+{int(pct*100)}%)"] = {"sum": add, "unit": ""}

    # --- Доп. позиции (произвольные, ad-hoc — ограничители, стопоры и т.п.) ---
    extras = params.get("custom_extras", [])
    extras_cost = sum(e.get("price", 0) * e.get("qty", 1) for e in extras)
    if extras:
        articles["Доп. позиции"] = {
            "sum": round(extras_cost),
            "unit": "; ".join(f"{e['name']} ×{e.get('qty', 1)}" for e in extras),
        }

    total_cost = sum(a["sum"] for a in articles.values())
    overhead = params.get("overhead", DEFAULT_OVERHEAD)
    total_with_overhead = total_cost + overhead
    margin_percent = params.get("margin_percent", DEFAULT_MARGIN_PERCENT)
    margin = round(total_with_overhead * margin_percent)
    selling_price = total_with_overhead + margin

    return {
        "blocked": False,
        "articles": articles,
        "total_cost": total_cost,
        "overhead": overhead,
        "total_with_overhead": total_with_overhead,
        "margin_percent": margin_percent,
        "margin": margin,
        "selling_price": selling_price,
    }


def calculate_trim_only_cost(params):
    """Отдельная позиция КП «только погонаж» — набор коробов/наличников/доборов/
    планок БЕЗ полотна, по прайсу выбранной серии (цена погонажа в прайсе НЕ
    зависит от цвета плёнки — цвет тут только текстовая пометка для закупки/
    производства, params['trim_color_note'], не влияет на расчёт). Решение
    пользователя 2026-08-04: иногда приходит готовый заказ клиента, где полотна
    и погонаж заказаны отдельно (разными позициями, возможно в разных цветах)
    — нужна возможность добавить в КП/заказ позицию без привязки к двери.
    Без overhead (DEFAULT_OVERHEAD — фиксированная накладная НА ДВЕРЬ, тут
    неприменима к произвольному набору штучных изделий) — только margin_percent
    поверх суммы прайсовых цен, как и у обычной двери."""
    series_key = params.get("series")
    s = get_series(series_key)
    if not s:
        return {"blocked": True, "reason": "series_not_found", "articles": {}}

    trim_tables = s.get("trim") or []
    decor_tier_idx = params.get("decor_tier_idx")
    if s.get("decor_tiers"):
        trim_tables = ([trim_tables[s["decor_tiers"][decor_tier_idx][2]]]
                        if decor_tier_idx is not None else [])

    articles = {}
    trim_qty = params.get("trim_qty", {})
    for tbl in trim_tables:
        for i, (name, price) in enumerate(tbl["items"]):
            qty = trim_qty.get(f"{tbl['title']}|{i}", 0)
            if qty and price is not None:
                articles[f"{name} ×{qty}"] = {"sum": round(qty * price), "unit": tbl["title"]}

    extras = params.get("custom_extras", [])
    extras_cost = sum(e.get("price", 0) * e.get("qty", 1) for e in extras)
    if extras:
        articles["Доп. позиции"] = {
            "sum": round(extras_cost),
            "unit": "; ".join(f"{e['name']} ×{e.get('qty', 1)}" for e in extras),
        }

    if not articles:
        return {"blocked": True, "reason": "no_items_selected", "articles": {}}

    total_cost = sum(a["sum"] for a in articles.values())
    margin_percent = params.get("margin_percent", DEFAULT_MARGIN_PERCENT)
    margin = round(total_cost * margin_percent)
    selling_price = total_cost + margin

    return {
        "blocked": False,
        "articles": articles,
        "total_cost": total_cost,
        "overhead": 0,
        "total_with_overhead": total_cost,
        "margin_percent": margin_percent,
        "margin": margin,
        "selling_price": selling_price,
    }


def calculate_construct_cost(params):
    """Конструктор межкомнатного полотна — свободная сборка из деталей (не
    привязано к каталожной модели), закрывает случай, когда подходящей модели
    в прайсе нет (сейчас это «нестандарт» без цены вообще, уходит на
    индивидуальный просчёт технологу). Решение пользователя 2026-08-05: цена
    = материалы (imcost.calculate_construct_leaf_cost) + известный труд
    (Стоевая/Поперечная, imcost.get_labor_cost_estimate — тот же расчёт, что
    и в справочной BOM-панели, только теперь он ВЛИЯЕТ на цену клиенту, а не
    только на внутреннюю проверку маржи) + overhead + margin — та же формула
    хвоста, что и у обычной каталожной calculate_cost(). params['sections'] —
    список 1-4 словарей {"type": "filenka"} / {"type": "glass", "glass_color":
    ..., "glass_seal": ...} (см. calculate_construct_leaf_cost)."""
    width_mm = params.get("width_mm")
    height_mm = params.get("height_mm")
    sections = params.get("sections") or []
    if not width_mm or not height_mm or not sections:
        return {"blocked": True, "reason": "incomplete_params", "articles": {}}

    mc_result = imcost.calculate_construct_leaf_cost(
        width_mm, height_mm, sections, params.get("decor_color", "base"))
    if mc_result.get("blocked"):
        return {"blocked": True, "reason": mc_result.get("reason", "geometry_error"), "articles": {}}

    articles = {}
    for p in mc_result["parts"]:
        if p["line_total"]:
            articles[p["name"]] = {"sum": round(p["line_total"]), "unit": ""}
    for h in mc_result["hardware"]:
        if h["line_total"]:
            articles[h["name"]] = {"sum": round(h["line_total"]), "unit": ""}

    load_factor = params.get("production_load_factor") or imcost.PRODUCTION_LOAD_FACTOR
    labor = imcost.get_labor_cost_estimate(load_factor)
    articles["Труд (Стоевая/Поперечная)"] = {
        "sum": round(labor["total"]), "unit": f"загрузка {int(load_factor * 100)}%"}

    if params.get("has_stopper"):
        name, price = DOOR_STOPPER_PUNTO
        articles[name] = {"sum": price, "unit": ""}
    hinge_ajax_qty = params.get("hinge_ajax_qty", 0)
    if hinge_ajax_qty:
        name, price = HINGE_AJAX
        articles[f"{name} ×{hinge_ajax_qty}"] = {"sum": round(price * hinge_ajax_qty), "unit": ""}
    if params.get("has_handle_ajax"):
        name, price = HANDLE_AJAX
        articles[name] = {"sum": price, "unit": ""}
    if params.get("has_latch_ajax"):
        name, price = LATCH_AJAX
        articles[name] = {"sum": price, "unit": ""}

    extras = params.get("custom_extras", [])
    extras_cost = sum(e.get("price", 0) * e.get("qty", 1) for e in extras)
    if extras:
        articles["Доп. позиции"] = {
            "sum": round(extras_cost),
            "unit": "; ".join(f"{e['name']} ×{e.get('qty', 1)}" for e in extras),
        }

    total_cost = sum(a["sum"] for a in articles.values())
    overhead = params.get("overhead", DEFAULT_OVERHEAD)
    total_with_overhead = total_cost + overhead
    margin_percent = params.get("margin_percent", DEFAULT_MARGIN_PERCENT)
    margin = round(total_with_overhead * margin_percent)
    selling_price = total_with_overhead + margin

    return {
        "blocked": False,
        "articles": articles,
        "total_cost": total_cost,
        "overhead": overhead,
        "total_with_overhead": total_with_overhead,
        "margin_percent": margin_percent,
        "margin": margin,
        "selling_price": selling_price,
    }


def construct_shchitovaya_mc_result(width_mm, height_mm, series, decor_color="base"):
    """BOM щитового конструктора (материалы + неоценённая кромка ABS/алюминий) —
    общий вызов для calculate_construct_shchitovaya_cost() (цена продажи) и
    Excel-спецификации в app.py (нужен полный BOM, а не свёрнутые articles)."""
    mc_result = imcost.calculate_shchitovaya_cost(width_mm, height_mm, series, decor_color)
    extra = [
        imcost._unpriced_shchitovaya_part("Кромка ABS/алюминий, вертикаль", height_mm, 2),
        imcost._unpriced_shchitovaya_part("Кромка ABS/алюминий, горизонталь", width_mm, 2),
    ]
    return imcost._add_unpriced_parts(mc_result, extra)


def calculate_construct_shchitovaya_cost(params):
    """Конструктор щитового полотна (сплошное клеёное полотно — каркас-МДФ +
    пенопласт + 2 ламинированные панели, БЕЗ рамки/вставок — принципиально
    другая конструкция, чем calculate_construct_cost()). Себестоимость через
    imcost.calculate_shchitovaya_cost() — уже обобщённую по width_mm/height_mm/
    series функцию, ранее использовавшуюся только внутри 40 каталожных щитовых
    моделей (v10/v13/e10/e13/a1 + фабрика _make_shchitovaya_recipe). Решение
    пользователя 2026-08-05: включить щитовую ветку в конструктор — ВАЖНО, это
    первое место, где эти цифры формируют реальную цену клиенту (в коде явно
    помечены как «черновой первый проход», не сверенный ни с одной ₽-выгрузкой
    себестоимости — UI должен показывать это предупреждение). БЕЗ строки
    «Труд» — нет данных по этапу сборки щитовой двери (та же ситуация, что и у
    каталожных щитовых моделей — calculate_cost() труд для них тоже не
    считает). Кромка (ABS/алюминий) добавлена как неоценённые строки, как и у
    calculate_v10_cost/calculate_e10_cost и т.д. — молдинг не добавлен
    (непоследовательное присутствие в тех.карте, не гадаем)."""
    width_mm = params.get("width_mm")
    height_mm = params.get("height_mm")
    series = params.get("series", "a")
    if not width_mm or not height_mm:
        return {"blocked": True, "reason": "incomplete_params", "articles": {}}

    mc_result = construct_shchitovaya_mc_result(
        width_mm, height_mm, series, params.get("decor_color", "base"))

    articles = {}
    for p in mc_result["parts"]:
        if p["line_total"]:
            articles[p["name"]] = {"sum": round(p["line_total"]), "unit": ""}
    for h in mc_result["hardware"]:
        if h["line_total"]:
            articles[h["name"]] = {"sum": round(h["line_total"]), "unit": ""}

    if params.get("has_stopper"):
        name, price = DOOR_STOPPER_PUNTO
        articles[name] = {"sum": price, "unit": ""}
    hinge_ajax_qty = params.get("hinge_ajax_qty", 0)
    if hinge_ajax_qty:
        name, price = HINGE_AJAX
        articles[f"{name} ×{hinge_ajax_qty}"] = {"sum": round(price * hinge_ajax_qty), "unit": ""}
    if params.get("has_handle_ajax"):
        name, price = HANDLE_AJAX
        articles[name] = {"sum": price, "unit": ""}
    if params.get("has_latch_ajax"):
        name, price = LATCH_AJAX
        articles[name] = {"sum": price, "unit": ""}

    extras = params.get("custom_extras", [])
    extras_cost = sum(e.get("price", 0) * e.get("qty", 1) for e in extras)
    if extras:
        articles["Доп. позиции"] = {
            "sum": round(extras_cost),
            "unit": "; ".join(f"{e['name']} ×{e.get('qty', 1)}" for e in extras),
        }

    total_cost = sum(a["sum"] for a in articles.values())
    overhead = params.get("overhead", DEFAULT_OVERHEAD)
    total_with_overhead = total_cost + overhead
    margin_percent = params.get("margin_percent", DEFAULT_MARGIN_PERCENT)
    margin = round(total_with_overhead * margin_percent)
    selling_price = total_with_overhead + margin

    return {
        "blocked": False,
        "articles": articles,
        "total_cost": total_cost,
        "overhead": overhead,
        "total_with_overhead": total_with_overhead,
        "margin_percent": margin_percent,
        "margin": margin,
        "selling_price": selling_price,
    }


# ============================================================================
# РЕЕСТР РЕДАКТИРУЕМЫХ ЦЕН (для админки, app.py) — по тому же паттерну, что
# metal_door_calculator.py/interior_material_cost.py: каждый элемент описывает
# ОДНУ числовую цену, оверрайды из БД мутируют DOOR_SERIES/TRIM_*/SIZE_BRACKET_SETS
# ПО МЕСТУ, calculate_cost() читает эти же объекты по имени при каждом вызове —
# поэтому мутация видна сразу, без переписывания самой calculate_cost().
#
# В отличие от двух других модулей, DOOR_SERIES неоднородна (4 разных "формы"
# прайса) — обычных _registry_opt_dict/_registry_scalar достаточно не везде,
# добавлены новые виды ('model_price'/'model_variant'/'nested_tuple_list'/
# 'n1_leaf900'/'n1_part_field'/'n1_hinge') только там, где формы действительно
# нет. Это РЕАЛЬНЫЕ продажные цены (не справочная себестоимость, как в
# interior_material_cost.py) — редактируется через «📖 Справочник → Межкомнатка
# → Цены каталога (прайс)». Добавлено 2026-08-04.
# ============================================================================

def _registry_scalar(name, label, group, unit='₽'):
    return [{'key': name, 'label': label, 'group': group, 'unit': unit,
             'kind': 'scalar', 'container': name}]


def _registry_tuple_list(container_name, group, unit='₽'):
    """Для модульных списков [(label, price), ...] (TRIM_*) — price=None
    пропускается (нет цены в источнике, позиция не sellable). kind='opt_dict' —
    применяется/читается идентично словарю {key: (label, price)}, т.к.
    container[idx] и container[key] в Python — одна и та же операция что для
    list, что для dict."""
    items = []
    for idx, (label, price) in enumerate(globals()[container_name]):
        if price is None:
            continue
        items.append({'key': f'{container_name}.{idx}', 'label': label, 'group': group,
                       'unit': unit, 'kind': 'opt_dict', 'container': container_name, 'subkey': idx})
    return items


def _registry_labor_tuple(container_name, group, unit='₽'):
    label, _price = globals()[container_name]
    return [{'key': container_name, 'label': label, 'group': group, 'unit': unit,
             'kind': 'labor_tuple', 'container': container_name}]


def _registry_nested_field(container_name, outer_key, field_name, label, group, unit='₽'):
    """Для словарей вида {outer_key: {field_name: значение, ...}, ...}
    (SIZE_BRACKET_SETS) — редактируем одно вложенное числовое поле."""
    return [{'key': f'{container_name}.{outer_key}.{field_name}', 'label': label, 'group': group,
             'unit': unit, 'kind': 'nested_field', 'container': container_name,
             'outer_key': outer_key, 'field_name': field_name}]


def _registry_model_prices(series_key, group, unit='₽'):
    """Тип серии 'colors' — цена лежит прямо в модели (models[i]['price'])."""
    items = []
    for m in DOOR_SERIES[series_key]['models']:
        items.append({'key': f'DOOR_SERIES.{series_key}.{m["id"]}.price', 'label': m['name'],
                       'group': group, 'unit': unit, 'kind': 'model_price',
                       'series_key': series_key, 'model_id': m['id']})
    return items


def _registry_model_variants(series_key, group, unit='₽'):
    """Тип серии 'variants' — у модели список вариантов остекления/отделки,
    у каждого своя цена (models[i]['variants'][j])."""
    items = []
    for m in DOOR_SERIES[series_key]['models']:
        multi = len(m['variants']) > 1
        for idx, (vlabel, _price) in enumerate(m['variants']):
            label = f"{m['name']} — {vlabel}" if multi else m['name']
            items.append({'key': f'DOOR_SERIES.{series_key}.{m["id"]}.variants.{idx}',
                           'label': label, 'group': group, 'unit': unit, 'kind': 'model_variant',
                           'series_key': series_key, 'model_id': m['id'], 'variant_idx': idx})
    return items


def _registry_nested_tuple_list(container_name, outer_key, field_name, group, unit='₽', price_pos=1):
    """Для списков кортежей вида {container}[outer_key][field_name] = [(label, ...), ...],
    где цена — элемент с индексом price_pos (decor_tiers хранит цену вторым
    элементом с доп. полем trim_idx третьим — при apply остальные элементы
    кортежа сохраняются как есть). Покрывает decor_tiers/hardware_checks/
    hardware_radio (внутри DOOR_SERIES[series]) и SIZE_BRACKET_SETS[key]['heights']
    (container_name='SIZE_BRACKET_SETS' в этом случае)."""
    items = []
    outer = globals()[container_name][outer_key]
    for idx, tup in enumerate(outer.get(field_name, [])):
        items.append({'key': f'{container_name}.{outer_key}.{field_name}.{idx}', 'label': tup[0],
                       'group': group, 'unit': unit, 'kind': 'nested_tuple_list',
                       'container': container_name, 'outer_key': outer_key,
                       'field_name': field_name, 'idx': idx, 'price_pos': price_pos})
    return items


_N1_PART_FIELDS = (('leaf', 'price', 'цена'), ('leaf', 'edge_black', 'доплата чёрная кромка'),
                    ('box', 'price', 'цена'), ('box', 'color_black', 'доплата чёрный профиль'),
                    ('threshold', 'price', 'цена'), ('threshold', 'color_black', 'доплата чёрный профиль'),
                    ('latch', 'price', 'цена'))


def _registry_n1_items(group='Н-1 (скрытый монтаж)', unit='₽'):
    """Н-1 — единственная серия типа 'parts' (комплект из деталей, не готовая
    модель) — узкий, специфичный только для этой серии набор видов реестра, не
    обобщаем дальше (одна серия такой формы во всём файле)."""
    items = [{'key': 'DOOR_SERIES.n1.leaf900', 'label': 'Полотно 900мм (Н-1)',
              'group': group, 'unit': unit, 'kind': 'n1_leaf900'}]
    for cfg_name, cfg in DOOR_SERIES['n1']['configs'].items():
        for part_key, field, field_label in _N1_PART_FIELDS:
            if field not in cfg[part_key]:
                continue
            items.append({'key': f'DOOR_SERIES.n1.configs.{cfg_name}.{part_key}.{field}',
                           'label': f'{cfg_name} — {cfg[part_key]["name"]} ({field_label})',
                           'group': group, 'unit': unit, 'kind': 'n1_part_field',
                           'cfg_name': cfg_name, 'part_key': part_key, 'field': field})
        for idx, (hlabel, _price) in enumerate(cfg['hinges']):
            items.append({'key': f'DOOR_SERIES.n1.configs.{cfg_name}.hinges.{idx}',
                           'label': f'{cfg_name} — {hlabel}', 'group': group, 'unit': unit,
                           'kind': 'n1_hinge', 'cfg_name': cfg_name, 'idx': idx})
    return items


def get_price_registry():
    """Полный список редактируемых цен каталога, сгруппированных по 'group' —
    источник правды и для админки, и для apply_price_overrides()/снимка
    дефолтов. Это РЕАЛЬНЫЕ продажные цены (не справочная себестоимость BOM,
    см. interior_material_cost.get_price_registry() — та отдельная, для
    внутренней проверки маржи, сюда не входит)."""
    items = []
    items += _registry_model_variants('s', 'Модели: С')
    items += _registry_model_variants('a', 'Модели: А')
    items += _registry_nested_tuple_list('DOOR_SERIES', 'a', 'decor_tiers', 'Доплата за цвет корпуса (серия А)')
    items += _registry_nested_tuple_list('DOOR_SERIES', 'a', 'hardware_checks', 'Фурнитура (серия А)')
    items += _registry_nested_tuple_list('DOOR_SERIES', 'a', 'hardware_radio', 'Фурнитура (серия А)')
    items += _registry_model_prices('pet', 'Модели: ПЭТ')
    items += _registry_model_prices('monpet', 'Модели: МОН-ПЭТ')
    items += _registry_model_variants('vpet', 'Модели: В-ПЭТ')
    items += _registry_model_variants('epet', 'Модели: Е-ПЭТ')
    items += _registry_model_variants('m', 'Модели: M (экошпон)')
    items += _registry_nested_tuple_list('DOOR_SERIES', 'm', 'decor_tiers', 'Доплата за цвет корпуса (серия M)')
    items += _registry_n1_items()

    items += _registry_tuple_list('TRIM_C', 'Погонаж — серия С')
    items += _registry_tuple_list('TRIM_PET', 'Погонаж — ПЭТ/МОН-ПЭТ/В-ПЭТ/Е-ПЭТ')
    items += _registry_tuple_list('TRIM_A_1', 'Погонаж — серия А (уровень 1)')
    items += _registry_tuple_list('TRIM_A_2', 'Погонаж — серия А (уровень 2)')
    items += _registry_tuple_list('TRIM_A_3', 'Погонаж — серия А (уровень 3)')
    items += _registry_tuple_list('TRIM_M_1', 'Погонаж — серия M (уровень 1)')
    items += _registry_tuple_list('TRIM_M_2', 'Погонаж — серия M (уровень 2)')
    items += _registry_tuple_list('TRIM_M_3', 'Погонаж — серия M (уровень 3)')

    items += _registry_nested_tuple_list('SIZE_BRACKET_SETS', 'std', 'heights', 'Вилка по размеру (std)')
    items += _registry_nested_field('SIZE_BRACKET_SETS', 'std', 'leaf900',
                                     'Полотно 900мм (std)', 'Вилка по размеру (std)')
    items += _registry_nested_field('SIZE_BRACKET_SETS', 'std', 'trim_over_2400_pct',
                                     'Наценка за погонаж >2400мм (std)', 'Вилка по размеру (std)',
                                     unit='доля (0-1)')
    items += _registry_nested_tuple_list('SIZE_BRACKET_SETS', 'a', 'heights', 'Вилка по размеру (А)')
    items += _registry_nested_field('SIZE_BRACKET_SETS', 'a', 'leaf900',
                                     'Полотно 900мм (А)', 'Вилка по размеру (А)')
    # 'a'['trim_over_2400_pct'] = None (не используется у серии А) — не выносим,
    # т.к. поле сейчас не число, редактировать нечего.

    items += _registry_labor_tuple('DOOR_STOPPER_PUNTO', 'Фурнитура Ajax (универсальная)')
    items += _registry_labor_tuple('HINGE_AJAX', 'Фурнитура Ajax (универсальная)')
    items += _registry_labor_tuple('HANDLE_AJAX', 'Фурнитура Ajax (универсальная)')
    items += _registry_labor_tuple('LATCH_AJAX', 'Фурнитура Ajax (универсальная)')

    items += _registry_scalar('DEFAULT_MARGIN_PERCENT', 'Маржа по умолчанию', 'Общие параметры', 'доля (0-1)')
    items += _registry_scalar('DEFAULT_OVERHEAD', 'Накладные расходы по умолчанию', 'Общие параметры')
    return items


def _get_registry_current_value(item):
    kind = item['kind']
    if kind == 'scalar':
        return globals()[item['container']]
    if kind == 'nested_field':
        return globals()[item['container']][item['outer_key']][item['field_name']]
    if kind == 'opt_dict':
        return globals()[item['container']][item['subkey']][1]
    if kind == 'labor_tuple':
        return globals()[item['container']][1]
    if kind == 'model_price':
        model = next(m for m in DOOR_SERIES[item['series_key']]['models'] if m['id'] == item['model_id'])
        return model['price']
    if kind == 'model_variant':
        model = next(m for m in DOOR_SERIES[item['series_key']]['models'] if m['id'] == item['model_id'])
        return model['variants'][item['variant_idx']][1]
    if kind == 'nested_tuple_list':
        outer = globals()[item['container']][item['outer_key']]
        return outer[item['field_name']][item['idx']][item['price_pos']]
    if kind == 'n1_leaf900':
        return DOOR_SERIES['n1']['leaf900']
    if kind == 'n1_part_field':
        return DOOR_SERIES['n1']['configs'][item['cfg_name']][item['part_key']][item['field']]
    if kind == 'n1_hinge':
        return DOOR_SERIES['n1']['configs'][item['cfg_name']]['hinges'][item['idx']][1]
    raise ValueError(f"unknown registry kind: {kind}")


def apply_price_overrides(overrides):
    """Мутирует DOOR_SERIES/TRIM_*/SIZE_BRACKET_SETS/... по месту значениями из
    overrides ({key: value}), полученными из database.get_interior_catalog_overrides().
    Вызывается перед каждым расчётом/рендером страницы калькулятора межкомнатки
    (см. app.py) — идемпотентна, можно звать многократно за один запуск."""
    if not overrides:
        return
    for item in get_price_registry():
        key = item['key']
        if key not in overrides:
            continue
        new_value = overrides[key]
        kind = item['kind']
        if kind == 'scalar':
            globals()[item['container']] = new_value
        elif kind == 'nested_field':
            globals()[item['container']][item['outer_key']][item['field_name']] = new_value
        elif kind == 'opt_dict':
            container = globals()[item['container']]
            label, _old = container[item['subkey']]
            container[item['subkey']] = (label, new_value)
        elif kind == 'labor_tuple':
            label, _old = globals()[item['container']]
            globals()[item['container']] = (label, new_value)
        elif kind == 'model_price':
            model = next(m for m in DOOR_SERIES[item['series_key']]['models'] if m['id'] == item['model_id'])
            model['price'] = new_value
        elif kind == 'model_variant':
            model = next(m for m in DOOR_SERIES[item['series_key']]['models'] if m['id'] == item['model_id'])
            label, _old = model['variants'][item['variant_idx']]
            model['variants'][item['variant_idx']] = (label, new_value)
        elif kind == 'nested_tuple_list':
            outer = globals()[item['container']][item['outer_key']]
            lst = outer[item['field_name']]
            tup = list(lst[item['idx']])
            tup[item['price_pos']] = new_value
            lst[item['idx']] = tuple(tup)
        elif kind == 'n1_leaf900':
            DOOR_SERIES['n1']['leaf900'] = new_value
        elif kind == 'n1_part_field':
            DOOR_SERIES['n1']['configs'][item['cfg_name']][item['part_key']][item['field']] = new_value
        elif kind == 'n1_hinge':
            cfg = DOOR_SERIES['n1']['configs'][item['cfg_name']]
            label, _old = cfg['hinges'][item['idx']]
            cfg['hinges'][item['idx']] = (label, new_value)


# Виды реестра, у которых название — часть структуры И ключ реестра стабилен
# независимо от текущего названия (индекс/id/имя-контейнера, не сам текст
# названия) — см. metal_door_calculator.RENAMABLE_KINDS, тот же принцип.
# 'scalar'/'nested_field'/'n1_leaf900'/'n1_part_field' — голые числа без
# отдельного текстового названия, переименовывать нечего.
RENAMABLE_KINDS = {'opt_dict', 'labor_tuple', 'model_price', 'model_variant', 'nested_tuple_list', 'n1_hinge'}


def _get_registry_current_label(item):
    kind = item['kind']
    if kind == 'opt_dict':
        return globals()[item['container']][item['subkey']][0]
    if kind == 'labor_tuple':
        return globals()[item['container']][0]
    if kind == 'model_price':
        model = next(m for m in DOOR_SERIES[item['series_key']]['models'] if m['id'] == item['model_id'])
        return model['name']
    if kind == 'model_variant':
        model = next(m for m in DOOR_SERIES[item['series_key']]['models'] if m['id'] == item['model_id'])
        return model['variants'][item['variant_idx']][0]
    if kind == 'nested_tuple_list':
        outer = globals()[item['container']][item['outer_key']]
        return outer[item['field_name']][item['idx']][0]
    if kind == 'n1_hinge':
        return DOOR_SERIES['n1']['configs'][item['cfg_name']]['hinges'][item['idx']][0]
    raise ValueError(f"kind {kind} is not renamable")


def apply_label_overrides(overrides):
    """Мутирует НАЗВАНИЯ (не цену) позиций реестра по месту — те же контейнеры,
    что и apply_price_overrides(), только для kind из RENAMABLE_KINDS.
    overrides — {key: label}, из database.get_label_overrides(system)."""
    if not overrides:
        return
    for item in get_price_registry():
        key = item['key']
        if key not in overrides or item['kind'] not in RENAMABLE_KINDS:
            continue
        new_label = overrides[key]
        kind = item['kind']
        if kind == 'opt_dict':
            container = globals()[item['container']]
            _old, price = container[item['subkey']]
            container[item['subkey']] = (new_label, price)
        elif kind == 'labor_tuple':
            _old, price = globals()[item['container']]
            globals()[item['container']] = (new_label, price)
        elif kind == 'model_price':
            model = next(m for m in DOOR_SERIES[item['series_key']]['models'] if m['id'] == item['model_id'])
            model['name'] = new_label
        elif kind == 'model_variant':
            model = next(m for m in DOOR_SERIES[item['series_key']]['models'] if m['id'] == item['model_id'])
            _old, price = model['variants'][item['variant_idx']]
            model['variants'][item['variant_idx']] = (new_label, price)
        elif kind == 'nested_tuple_list':
            outer = globals()[item['container']][item['outer_key']]
            lst = outer[item['field_name']]
            tup = list(lst[item['idx']])
            tup[0] = new_label
            lst[item['idx']] = tuple(tup)
        elif kind == 'n1_hinge':
            cfg = DOOR_SERIES['n1']['configs'][item['cfg_name']]
            _old, price = cfg['hinges'][item['idx']]
            cfg['hinges'][item['idx']] = (new_label, price)


# Снимок цен ПО УМОЛЧАНИЮ (из кода, до применения каких-либо оверрайдов) — нужен
# для отображения "по умолчанию"/кнопки "Сбросить" в админке. Вычисляется РОВНО
# ОДИН РАЗ при первом импорте модуля, до вызова apply_price_overrides.
PRICE_DEFAULTS = {item['key']: _get_registry_current_value(item) for item in get_price_registry()}
# Аналогичный снимок названий ПО УМОЛЧАНИЮ — только для переименовываемых видов.
LABEL_DEFAULTS = {item['key']: _get_registry_current_label(item) for item in get_price_registry()
                   if item['kind'] in RENAMABLE_KINDS}
